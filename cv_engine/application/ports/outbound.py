"""What the application calls out to: files, knowledge, rendering, AI.

These are not repositories. They are the effects the application cannot
perform itself, declared as protocols so each can be substituted at the
composition root.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Generic, Literal, Protocol, TypeVar

from ...domain.contracts.analysis_proposal import AnalysisProposal
from ...domain.contracts.base import StrictModel
from ...domain.contracts.drafts import DraftDocument
from ...domain.contracts.knowledge import (
    CandidateContext,
    Profile,
)
from ...domain.contracts.providers import (
    AICallRecord,
    ClaimProposal,
    ClaimSupportProposal,
    DraftProposal,
    FactDraftProposal,
    GapFollowUpProposal,
    GapQuestionsProposal,
    SectionProposal,
)
from ...domain.contracts.validation import ValidationReport
from ...domain.knowledge import Knowledge
from ...domain.templates import SampleLanguage
from ...domain.writing_review import WritingReviewProposal
from .values import TaskContracts


class KnowledgeStore(Protocol):
    """Knowledge in the installation's file layout: what `import-knowledge` reads.

    The application reads Knowledge from the user's rows (`UserKnowledgeSource`); files
    are import input, and the source of the AI task contracts.
    """

    def load(self) -> Knowledge: ...

    def facts(self) -> Any: ...

    def task_contracts(self) -> TaskContracts: ...


class Renderer(Protocol):
    """HTML, PDF, and rendered-output validation.

    Kept behind a port because the browser is the slowest and least available
    dependency in the system: tests substitute it, and no application rule may
    depend on Playwright being present.
    """

    # `template` names a chosen template (cv_engine/domain/templates.py); `None` is
    # the track's own.
    def render_html(
        self,
        draft: DraftDocument,
        output_path: Path,
        candidate: CandidateContext,
        template: str | None = None,
    ) -> Path: ...

    def preview_html(
        self, draft: DraftDocument, candidate: CandidateContext, template: str | None = None
    ) -> str: ...

    def preview_pdf(
        self, draft: DraftDocument, candidate: CandidateContext, template: str | None = None
    ) -> bytes: ...

    def sample_html(self, template: str | None, language: SampleLanguage) -> str:
        """A fictional CV in `template`, for choosing one before any CV exists."""
        ...

    def measure_pages(
        self, draft: DraftDocument, candidate: CandidateContext, template: str | None = None
    ) -> int:
        """How many pages `draft` renders to, through the same browser; nothing is stored.

        Raises `InfrastructureFailure` when the page count cannot be measured.
        """
        ...

    def render_pdf(self, html_path: Path, pdf_path: Path) -> dict[str, Any]: ...

    def validate_rendered(
        self,
        draft: DraftDocument,
        profile: Profile,
        html_path: Path,
        pdf_path: Path,
        geometry: dict[str, Any],
        candidate: CandidateContext,
        delivered_pdf_filename: str | None = None,
        template: str | None = None,
    ) -> ValidationReport: ...

    def filename_for(self, normalized_role: str, candidate: CandidateContext) -> str: ...


@dataclass(frozen=True)
class FetchedPage:
    """A web page's text, and the address it was finally served from."""

    url: str
    html: str


class WebPageFetcher(Protocol):
    """Reads one public web page, for importing a job posting from its link.

    An implementation refuses an address on this machine or a private network, at
    every redirect, and bounds the time and the size it reads. Every refusal is a
    `JobPostingImportFailed` naming its reason.
    """

    def fetch(self, url: str) -> FetchedPage: ...


ProposalT = TypeVar("ProposalT", bound=StrictModel)


@dataclass(frozen=True)
class AIAttempt(Generic[ProposalT]):
    """One provider call: what the call log records, and the Proposal if there is one.

    Every attempt returns one, whether it succeeded or failed, so the application
    can append the record before it decides anything else. `proposal` is present
    only when `record.outcome` is `succeeded`.
    """

    record: AICallRecord
    proposal: ProposalT | None = None


class AnalysisContext(StrictModel):
    """`propose_analysis`: the job text, the facts it may cite, and the user's choices.

    One context because there is one call. Classification used to run as a
    second task over the first task's output, which cost a second prompt
    version and gave the two halves a way to disagree about the posting they
    had both just read.

    No statement segmentation is supplied. It was sent so completeness could be
    judged against an independently derived denominator, and it became a way
    for a pattern match over bullets and headings to declare that a model which
    had read the language missed something. The engine still counts statements,
    and now discloses a shortfall as a warning instead of a verdict.
    """

    job_text: str
    #: Every canonical fact the reading may cite. Supplied because coverage is
    #: part of what this task proposes: a provider asked which requirements the
    #: candidate meets, and given no facts, could only answer from the posting -
    #: which is how a reading of the employer's wording became a claim about
    #: the candidate.
    candidate_facts: list[dict[str, Any]] = []
    overrides: dict[str, str] = {}


class DraftResumeContext(StrictModel):
    """`draft_resume`: every section's whole pool as claims, and the guidance.

    The writer chooses the facts by keeping claims and words them in the same call.
    Each section carries its claims, the facts it offers, and its guidance (claim
    budget, per-role minimums and ceiling, Profile pins); `guidance` carries what
    spans sections (required and preferred tags, tag weights). `allowed_facts` is
    the Profile's pool, not the fact store: a provider that never sees a fact
    cannot choose it.
    """

    job_analysis: dict[str, Any]
    job_text: str
    requirements: list[dict[str, Any]]
    language: str
    sections: list[dict[str, Any]]
    allowed_facts: list[dict[str, Any]]
    guidance: dict[str, Any] = {}


class AssessClaimSupportContext(StrictModel):
    """Exact proposed wording, document context, and canonical sources only."""

    language: str
    claims: list[dict[str, Any]]
    allowed_facts: list[dict[str, Any]]


class RegenerateSectionContext(StrictModel):
    """`regenerate_section`: one named section of one exact draft version."""

    section: str
    language: str
    job_analysis: dict[str, Any]
    current_claims: list[dict[str, Any]]
    allowed_facts: list[dict[str, Any]]
    instruction: str = ""


class RegenerateClaimContext(StrictModel):
    """`regenerate_claim`: one named claim of one exact draft version."""

    claim_id: str
    section: str
    language: str
    job_analysis: dict[str, Any]
    current_text: str
    allowed_facts: list[dict[str, Any]]
    instruction: str = ""


class GapQuestionsContext(StrictModel):
    """`propose_gap_questions`: the requirements to ask about, and what is already known.

    Each requirement carries its text, importance, coverage, the analysis' account
    of what is missing, and the meaning of the facts the analysis cited for it, so a
    question can ask for what is missing rather than for what the user already said.
    """

    language: str
    track: str
    requirements: list[dict[str, Any]]


class GapFollowUpContext(StrictModel):
    """`follow_up_gap_answer`: the interview on one requirement so far.

    `interview` is `{question, answer}` per turn, in order; `experience` is what the
    user said before the first answer (`yes` or `partial`). `answers_left` is how many
    more answers the interview takes; the engine drafts once it reaches zero.
    """

    language: str
    track: str
    requirement: str
    coverage: str
    experience: str
    interview: list[dict[str, str]]
    answers_left: int


class FactFromAnswerContext(StrictModel):
    """`draft_fact_from_answer`: the interview on one requirement, and the fact shape.

    The answers in `interview` (`{question, answer}` per turn) are the only source of
    content; the questions only say what each answer is about. `tag_vocabulary` is
    every tag the user's facts already use; `examples` show how existing facts in the
    same source are worded, for shape only.
    """

    language: str
    track: str
    requirement: str
    interview: list[dict[str, str]]
    tag_vocabulary: list[str]
    examples: list[dict[str, Any]] = []


class WritingReviewContext(StrictModel):
    """`review_writing`: the document's prose lines, as the user will read them.

    Only wording: no facts, because the review judges how a line is written, never
    whether it is true. That stays with claim review.
    """

    language: str
    track: str
    #: The language every `note` is written in: the app's, whatever the document's.
    note_language: Literal["he"] = "he"
    #: `{claim_id, section, heading, style, text}` per prose line, in document order.
    lines: list[dict[str, Any]]


class AIProvider(Protocol):
    """The contracted AI tasks, as the application declares them.

    One method per task rather than one `run(task, payload)`, because the
    tasks take different inputs and return different Proposal types, and a
    single stringly-typed entry point makes that invisible at the call site.

    Every method makes exactly one provider call and returns its `AIAttempt`,
    successful or not: a classified failure is an outcome in the record, never an
    exception, so the application appends every attempt before deciding whether to
    try again. Nothing here can save state or retry: an implementation is handed no
    repository and no policy, so the call log and the retry decision stay with the
    application (invariant 13).

    Calls are stateless. No method takes a conversation, a prior response ID,
    or anything that would make a second call depend on a first.
    """

    def propose_analysis(
        self,
        context: AnalysisContext,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[AnalysisProposal]: ...

    def draft_resume(
        self,
        context: DraftResumeContext,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[DraftProposal]: ...

    def assess_claim_support(
        self,
        context: AssessClaimSupportContext,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[ClaimSupportProposal]: ...

    def regenerate_section(
        self,
        context: RegenerateSectionContext,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[SectionProposal]: ...

    def regenerate_claim(
        self,
        context: RegenerateClaimContext,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[ClaimProposal]: ...

    def propose_gap_questions(
        self,
        context: GapQuestionsContext,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[GapQuestionsProposal]: ...

    def follow_up_gap_answer(
        self,
        context: GapFollowUpContext,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[GapFollowUpProposal]: ...

    def draft_fact_from_answer(
        self,
        context: FactFromAnswerContext,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[FactDraftProposal]: ...

    def review_writing(
        self,
        context: WritingReviewContext,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[WritingReviewProposal]: ...
