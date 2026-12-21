"""§14 document content: AI generation and targeted regeneration.

The user's own edits (autosave) are `editing.py`; nothing there reaches a provider.

Every command names the document by its Application and carries the
`expected_document_hash` the client last read. Generation and regeneration are
Operations: they prepare outside any transaction and activate only while the hash
still matches, so work landing on a document the user changed meanwhile is
discarded rather than written over it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from ....domain.contracts.analysis import JobAnalysis
from ....domain.contracts.base import StrictModel
from ....domain.contracts.drafts import DraftDocument
from ....domain.contracts.knowledge import EmphasisPolicy, Profile, ResumeSectionSpec
from ....domain.contracts.providers import ProposedClaim
from ....domain.drafts import (
    drop_claims,
    keep_frame_claims,
)
from ....domain.frame import dangling_heading
from ....domain.knowledge import Knowledge
from ....domain.page_fit import next_trim, trimmed_line
from ....domain.render_validation import page_limit
from ...actor import Actor
from ...commands import (
    DraftCommand,
    RegenerateClaimCommand,
    RegenerateSectionCommand,
)
from ...errors import (
    InfrastructureFailure,
    PreconditionFailed,
    ProposalRejected,
    ProviderNotConfigured,
    StateConflict,
    UnknownRecord,
)
from ...operations import PageFitReport, PageFitStatus, TrimmedClaim
from ...ports import (
    AIAttempt,
    AIProvider,
    DraftResumeContext,
    RegenerateClaimContext,
    RegenerateSectionContext,
    Renderer,
    TransactionManager,
)
from ...ports.analysis_plans import AnalysisContextSourceReader, AnalysisKnowledgeSource
from ...ports.documents import DocumentStore
from ...transactions import assert_external_io_allowed
from ..ai_calls import AICallRunner, RecordedCall
from ..documents import (
    DocumentSource,
    compose_content,
    load_knowledge,
    read_document_source,
    refuse_deleted,
    require_hash,
)
from ..proposals import apply_proposed_claims, fact_context
from .inputs import PreparedDraft, PreparedRegeneration

ProposalT = TypeVar("ProposalT", bound=StrictModel)

#: How many times one draft's pages are measured while it is fitted: the first count
#: and up to five more, each one step of the search for the fewest lines to drop. Each
#: one starts a browser.
MAX_PAGE_MEASUREMENTS = 6


def _owned() -> bool:
    """A direct call outside the Operation runner has no lease to lose."""
    return True


def _section_guidance(spec: ResumeSectionSpec) -> dict:
    """What a section's Profile prefers; the writer weighs it, nothing enforces it.

    The page limit is the one length rule that is enforced, and not through this: the
    draft the writer chose is measured afterwards and trimmed to fit (`_fit_to_pages`).
    """
    return {
        "max_claims": spec.max_claims,
        "min_claims_per_role": spec.min_claims_per_role,
        "min_quantitative_per_role": spec.min_quantitative_per_role,
        "max_claims_per_role": spec.max_claims_per_role,
        "pinned_fact_ids": list(spec.pinned_fact_ids),
    }


def _document_guidance(profile: Profile, policy: EmphasisPolicy) -> dict:
    """What the Profile and Emphasis prefer across sections; guidance only."""
    weights = dict(profile.tag_weights)
    for tag, weight in policy.tag_weights.items():
        weights[tag] = weights.get(tag, 0) + weight
    return {
        "required_tags": list(profile.required_tags),
        "preferred_tags": list(policy.preferred_tags),
        "tag_weights": weights,
        "minimum_preferred_tags": policy.minimum_coverage,
    }


class DraftAuthoringService:
    def __init__(
        self,
        *,
        transactions: TransactionManager,
        documents: DocumentStore,
        sources: AnalysisContextSourceReader,
        knowledge: AnalysisKnowledgeSource,
        provider: AIProvider | None,
        ai_calls: AICallRunner,
        renderer: Renderer,
    ):
        self.transactions = transactions
        self.documents = documents
        self.sources = sources
        self._knowledge = knowledge
        self._provider = provider
        self.ai_calls = ai_calls
        self.renderer = renderer

    @property
    def provider(self) -> AIProvider:
        if self._provider is None:
            raise ProviderNotConfigured("AI mode was requested but no provider is configured")
        return self._provider

    def load_knowledge(self, actor: Actor) -> Knowledge:
        return load_knowledge(self._knowledge, actor)

    @staticmethod
    def assert_provider_io_allowed() -> None:
        assert_external_io_allowed("draft provider execution")

    def document_source(self, actor: Actor, application_id: str) -> DocumentSource:
        with self.transactions.read() as tx:
            return read_document_source(tx, self.documents, self.sources, application_id, actor)

    def _target(
        self, actor: Actor, application_id: str, expected_document_hash: str
    ) -> DocumentSource:
        source = self.document_source(actor, application_id)
        refuse_deleted(application_id, source.deleted_at)
        require_hash(source.document, expected_document_hash)
        return source

    def job_text(self, actor: Actor, application_id: str, job_text_hash: str) -> str:
        """The job text the document's analysis read, while it is still the current one.

        An edited job text replaces the earlier one in place, so a document whose
        analysis read the earlier text cannot be drafted from it: analyze the new
        text and build from that analysis first.
        """
        with self.transactions.read() as tx:
            source = self.sources.job_text_source(tx, application_id, actor.user_id)
        if source.job_text_hash != job_text_hash:
            raise StateConflict(
                "the job text changed after the document's analysis; analyze the "
                "current text and build from that analysis before drafting"
            )
        return source.job_text

    def _call(
        self,
        operation_id: str,
        invoke: Callable[[], AIAttempt[ProposalT]],
        knowledge: Knowledge,
        still_owned: Callable[[], bool],
    ) -> RecordedCall[ProposalT]:
        """One provider call, every attempt logged against the Operation as it ends."""
        return self.ai_calls.run(
            operation_id,
            invoke,
            knowledge_context_hash=knowledge.context_hash(),
            still_owned=still_owned,
        )

    def prepare(
        self,
        actor: Actor,
        command: DraftCommand,
        *,
        operation_id: str,
        still_owned: Callable[[], bool] = _owned,
    ) -> PreparedDraft:
        """Compose the document's content without changing durable state.

        The engine lays out every section's whole pool as canonical claims, and
        `draft_resume` chooses among them and words the ones it keeps, in one call
        (product-spec §10). Every provider attempt is logged against
        `operation_id`; `still_owned` must hold before any retry.
        """
        source = self._target(actor, command.application_id, command.expected_document_hash)
        document = source.document
        if document.content is not None:
            raise PreconditionFailed(
                "the document already has content; edit or regenerate it, or build it "
                "again from its analysis"
            )
        knowledge = self.load_knowledge(actor)
        frame = compose_content(
            command.application_id,
            document.analysis_id,
            source.job_text_hash,
            source.analysis,
            knowledge,
        )
        content, page_fit = self._propose_draft(
            actor,
            operation_id,
            frame,
            source,
            knowledge,
            still_owned=still_owned,
            model=command.model,
            reasoning_effort=command.reasoning_effort,
        )
        return PreparedDraft(
            application_id=command.application_id,
            expected_document_hash=command.expected_document_hash,
            content=content,
            page_fit=page_fit,
        )

    def _propose_draft(
        self,
        actor: Actor,
        operation_id: str,
        frame: DraftDocument,
        source: DocumentSource,
        knowledge: Knowledge,
        *,
        still_owned: Callable[[], bool],
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> tuple[DraftDocument, PageFitReport]:
        """`draft_resume`: choose from the frame and word the choice, then fit it to its pages.

        The provider keeps the claims it wants and words them; a claim it leaves out
        is a fact the document does not use. The engine then narrows the frame to the
        kept claims plus every heading, date and contact, in pool order, so each role
        keeps its title, dates and bullets together. A heading left with no bullet
        is refused. Every line stays linked to the facts it was written from; a line
        that cannot be (`apply_proposed_claims`) keeps its frame wording. What is left
        is fitted to the Profile's page limit (`_fit_to_pages`).
        """
        analysis = source.analysis
        profile = knowledge.profiles.get(analysis.profile)
        specs = {
            (spec.name_he if frame.language == "he" else spec.name_en): spec
            for spec in profile.sections
        }
        pool = sorted(
            {
                fact_id
                for section in frame.sections
                for claim in section.claims
                for fact_id in claim.fact_ids
            }
        )
        job_text = self.job_text(actor, frame.application_id, frame.job_text_hash)
        context = DraftResumeContext(
            job_analysis={
                "track": analysis.track.value,
                "profile": analysis.profile.value,
                "emphasis": frame.emphasis.value,
                "language": analysis.language,
                "keywords": list(analysis.keywords),
            },
            job_text=job_text,
            requirements=[item.model_dump(mode="json") for item in analysis.requirements],
            language=frame.language,
            sections=[
                {
                    "section": section.name,
                    "allowed_fact_ids": sorted(
                        {fact_id for claim in section.claims for fact_id in claim.fact_ids}
                    ),
                    "guidance": _section_guidance(specs[section.name]),
                    "claims": [
                        {
                            "claim_id": claim.claim_id,
                            "style": claim.style,
                            "text": claim.text,
                            "fact_ids": list(claim.fact_ids),
                        }
                        for claim in section.claims
                    ],
                }
                for section in frame.sections
            ],
            allowed_facts=fact_context(knowledge.facts, pool, frame.language),
            guidance=_document_guidance(profile, knowledge.policies.get(frame.emphasis)),
        )
        written = self._call(
            operation_id,
            lambda: self.provider.draft_resume(
                context, model=model, reasoning_effort=reasoning_effort
            ),
            knowledge,
            still_owned,
        )
        proposed = written.proposal.claims
        kept = {str(claim.claim_id) for claim in proposed if claim.claim_id is not None}
        chosen = keep_frame_claims(frame, profile, kept)
        for section in chosen.sections:
            empty = dangling_heading(section.claims)
            if empty is not None:
                raise ProposalRejected(
                    f"draft_resume kept no bullet under {empty!r} in {section.name}"
                )
        updated, _used = apply_proposed_claims(
            chosen, proposed, knowledge.facts, set(pool), task="draft_resume"
        )
        demanded = frozenset(
            fact_id
            for requirement in analysis.requirements
            if requirement.importance == "mandatory"
            for fact_id in requirement.supporting_fact_ids
        )
        return self._fit_to_pages(updated, profile, knowledge, source.document.template, demanded)

    def _fit_to_pages(
        self,
        draft: DraftDocument,
        profile: Profile,
        knowledge: Knowledge,
        template: str | None,
        demanded_fact_ids: frozenset[str],
    ) -> tuple[DraftDocument, PageFitReport]:
        """Measure the draft and drop the fewest lines that make it fit its page limit.

        Measured in the document's template, the one its render will use.

        Section budgets are guidance the writer weighs; the page limit is enforced here,
        before anything is written, so approval does not discover an overflow only when
        the PDF is rendered. `next_trim` names each line to drop (domain/page_fit.py),
        holding back the evidence for the posting's mandatory requirements, and
        needs no measurement, so the whole drop order is known up front. The number of
        lines to drop is then binary-searched, assuming the page count never rises as
        more lines go, within `MAX_PAGE_MEASUREMENTS` in all; the draft written is the
        one dropping the fewest lines found to fit.

        Nothing changes silently: the report lists every dropped line. A draft still
        over the limit with nothing left to drop - or when the measurements run out
        before any trim was found to fit - is written as the most trimmed draft measured,
        and reported `over`. A measurement that fails (no browser, say) never fails the
        draft: a trim already found to fit is kept; otherwise the draft is written
        untrimmed and reported `unavailable`.
        """
        assert_external_io_allowed("draft page measurement")
        maximum = page_limit(profile)
        candidate = knowledge.candidate

        def measure(document: DraftDocument) -> int | None:
            try:
                pages = self.renderer.measure_pages(document, candidate, template)
            except InfrastructureFailure:
                return None
            return pages if pages >= 1 else None

        first = measure(draft)
        if first is None:
            return draft, PageFitReport(status="unavailable", maximum=maximum)
        if first <= maximum:
            return draft, PageFitReport(status="fits", pages=first, maximum=maximum)

        # The whole drop order: `trims[k - 1]` is the draft with `order[:k]` dropped.
        order: list[TrimmedClaim] = []
        trims: list[DraftDocument] = []
        current = draft
        while (
            claim_id := next_trim(current, profile, knowledge.facts, demanded_fact_ids)
        ) is not None:
            line = trimmed_line(current, claim_id)
            order.append(
                TrimmedClaim(
                    claim_id=line.claim_id,
                    section=line.section,
                    heading=line.heading,
                    text=line.text,
                )
            )
            current = drop_claims(current, profile, {claim_id})
            trims.append(current)

        # `over` is the most lines dropped and measured still over the limit; `fit` the
        # fewest dropped and measured within it. The answer lies in (over, fit], or in
        # (over, len(order)] while no trim has been found to fit.
        over, over_pages = 0, first
        fit: tuple[int, int] | None = None
        measurements = 1
        while measurements < MAX_PAGE_MEASUREMENTS:
            if fit is None:
                if over == len(order):
                    break
                # The upper end is unproven, so the midpoint rounds up and the search
                # measures it last rather than not at all.
                k = (over + len(order) + 1) // 2
            else:
                if fit[0] - over <= 1:
                    break
                k = (over + fit[0]) // 2
            pages = measure(trims[k - 1])
            measurements += 1
            if pages is None:
                if fit is None:
                    return (
                        draft,
                        PageFitReport(status="unavailable", pages=first, maximum=maximum),
                    )
                break
            if pages <= maximum:
                fit = (k, pages)
            else:
                over, over_pages = k, pages

        status: PageFitStatus
        if fit is None:
            status, count, pages = "over", over, over_pages
        else:
            status, (count, pages) = "trimmed", fit
        fitted = trims[count - 1] if count else draft
        trimmed = order[:count]
        report = PageFitReport(status=status, pages=pages, maximum=maximum, trimmed=trimmed)
        return fitted, report

    def _regeneration_target(
        self, actor: Actor, application_id: str, expected_document_hash: str
    ) -> tuple[DocumentSource, DraftDocument, Knowledge]:
        """The exact document a regeneration named, or the refusal that says why."""
        source = self._target(actor, application_id, expected_document_hash)
        if source.document.content is None:
            raise PreconditionFailed("the document has no content to regenerate yet")
        return source, source.document.content, self.load_knowledge(actor)

    def prepare_section_regeneration(
        self,
        actor: Actor,
        command: RegenerateSectionCommand,
        *,
        operation_id: str,
        still_owned: Callable[[], bool] = _owned,
    ) -> PreparedRegeneration:
        """§14 `regenerate_section`: propose replacement wording for one section."""
        source, draft, knowledge = self._regeneration_target(
            actor, command.application_id, command.expected_document_hash
        )
        analysis = source.analysis
        section = next((item for item in draft.sections if item.name == command.section), None)
        if section is None:
            raise UnknownRecord(f"unknown section in the document: {command.section}")
        # A line that links no fact is the user's own text, not the AI's to reword.
        linked = [claim for claim in section.claims if claim.fact_ids]
        if not linked:
            raise PreconditionFailed(f"no line in {section.name} is linked to a fact")
        allowed = sorted({fact_id for claim in linked for fact_id in claim.fact_ids})
        context = RegenerateSectionContext(
            section=section.name,
            language=draft.language,
            job_analysis=self._analysis_context(analysis),
            current_claims=[
                {
                    "claim_id": claim.claim_id,
                    "text": claim.text,
                    "fact_ids": list(claim.fact_ids),
                }
                for claim in linked
            ],
            allowed_facts=fact_context(knowledge.facts, allowed, draft.language),
            instruction=command.instruction,
        )
        written = self._call(
            operation_id,
            lambda: self.provider.regenerate_section(
                context, model=command.model, reasoning_effort=command.reasoning_effort
            ),
            knowledge,
            still_owned,
        )
        proposed = written.proposal
        if proposed.section != section.name:
            raise ProposalRejected(
                f"regenerate_section answered for section {proposed.section!r}, not {section.name!r}"
            )
        updated, used = apply_proposed_claims(
            draft, proposed.claims, knowledge.facts, set(allowed), task="regenerate_section"
        )
        return PreparedRegeneration(
            application_id=command.application_id,
            expected_document_hash=command.expected_document_hash,
            content=updated,
            claim_ids=used,
            ai_call_id=written.ai_call_id,
        )

    def prepare_claim_regeneration(
        self,
        actor: Actor,
        command: RegenerateClaimCommand,
        *,
        operation_id: str,
        still_owned: Callable[[], bool] = _owned,
    ) -> PreparedRegeneration:
        """§14 `regenerate_claim`: propose replacement wording for one claim."""
        source, draft, knowledge = self._regeneration_target(
            actor, command.application_id, command.expected_document_hash
        )
        analysis = source.analysis
        located = next(
            (
                (section, claim)
                for section in draft.sections
                for claim in section.claims
                if claim.claim_id == command.claim_id
            ),
            None,
        )
        if located is None:
            raise UnknownRecord(f"unknown claim in the document: {command.claim_id}")
        section, claim = located
        allowed = sorted(claim.fact_ids)
        if not allowed:
            raise PreconditionFailed("only a line linked to a fact can be written again")
        context = RegenerateClaimContext(
            claim_id=claim.claim_id,
            section=section.name,
            language=draft.language,
            job_analysis=self._analysis_context(analysis),
            current_text=claim.text,
            allowed_facts=fact_context(knowledge.facts, allowed, draft.language),
            instruction=command.instruction,
        )
        written = self._call(
            operation_id,
            lambda: self.provider.regenerate_claim(
                context, model=command.model, reasoning_effort=command.reasoning_effort
            ),
            knowledge,
            still_owned,
        )
        proposed = written.proposal
        if proposed.claim_id != claim.claim_id:
            raise ProposalRejected(
                f"regenerate_claim answered for claim {proposed.claim_id!r}, not {claim.claim_id!r}"
            )
        updated, used = apply_proposed_claims(
            draft,
            [
                ProposedClaim(
                    section=section.name,
                    claim_id=proposed.claim_id,
                    text=proposed.text,
                    fact_ids=list(proposed.fact_ids),
                )
            ],
            knowledge.facts,
            set(allowed),
            task="regenerate_claim",
        )
        return PreparedRegeneration(
            application_id=command.application_id,
            expected_document_hash=command.expected_document_hash,
            content=updated,
            claim_ids=used,
            ai_call_id=written.ai_call_id,
        )

    @staticmethod
    def _analysis_context(analysis: JobAnalysis) -> dict:
        """The narrow analysis view a wording task needs.

        Requirements are relevant writing context; Fit and approval routing remain policy.
        """
        return {
            "track": analysis.track.value,
            "profile": analysis.profile.value,
            "emphasis": analysis.emphasis.value,
            "language": analysis.language,
            "keywords": list(analysis.keywords),
            "requirements": [item.model_dump(mode="json") for item in analysis.requirements],
        }
