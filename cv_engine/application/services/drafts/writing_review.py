"""`review_writing`: an AI reading of how the document's lines are written.

It reads the document at the hash the command froze, sends its prose lines, and keeps
the findings that name a line of that document (`domain/writing_review.py`). It writes
nothing to the document: the findings are recorded on the succeeded Operation as
advice, and approval never reads them.
"""

from __future__ import annotations

from collections.abc import Callable

from ....domain.contracts.drafts import DraftDocument
from ....domain.writing_review import REVIEWABLE_STYLES, accepted_findings
from ...actor import Actor
from ...commands import ReviewWritingCommand
from ...errors import PreconditionFailed, ProviderNotConfigured
from ...operations import WritingReviewReport
from ...ports import AIProvider, TransactionManager, WritingReviewContext
from ...ports.analysis_plans import AnalysisContextSourceReader, AnalysisKnowledgeSource
from ...ports.documents import DocumentStore
from ...transactions import assert_external_io_allowed
from ..ai_calls import AICallRunner
from ..documents import DocumentSource, load_knowledge, read_document_source, require_hash


def writing_review_lines(draft: DraftDocument) -> list[dict[str, object]]:
    """Each prose line with the section and heading it sits under, in document order."""
    lines: list[dict[str, object]] = []
    for section in draft.sections:
        heading: str | None = None
        for claim in section.claims:
            if claim.style == "heading":
                heading = claim.text
            elif claim.style in REVIEWABLE_STYLES:
                lines.append(
                    {
                        "claim_id": claim.claim_id,
                        "section": section.name,
                        "heading": heading,
                        "style": claim.style,
                        "text": claim.text,
                    }
                )
    return lines


class WritingReviewService:
    def __init__(
        self,
        *,
        transactions: TransactionManager,
        documents: DocumentStore,
        sources: AnalysisContextSourceReader,
        knowledge: AnalysisKnowledgeSource,
        provider: AIProvider | None,
        ai_calls: AICallRunner,
    ):
        self.transactions = transactions
        self.documents = documents
        self.sources = sources
        self._knowledge = knowledge
        self._provider = provider
        self.ai_calls = ai_calls

    @property
    def provider(self) -> AIProvider:
        if self._provider is None:
            raise ProviderNotConfigured("AI mode was requested but no provider is configured")
        return self._provider

    def document_source(self, actor: Actor, application_id: str) -> DocumentSource:
        with self.transactions.read() as tx:
            return read_document_source(tx, self.documents, self.sources, application_id, actor)

    def prepare(
        self,
        actor: Actor,
        command: ReviewWritingCommand,
        *,
        operation_id: str,
        still_owned: Callable[[], bool] = lambda: True,
    ) -> WritingReviewReport:
        assert_external_io_allowed("writing review provider execution")
        source = self.document_source(actor, command.application_id)
        require_hash(source.document, command.expected_document_hash)
        draft = source.document.content
        if draft is None:
            raise PreconditionFailed("the document has no content to review yet")
        lines = writing_review_lines(draft)
        if not lines:
            # Nothing to read; no call is made for an empty answer.
            return WritingReviewReport(document_hash=command.expected_document_hash)
        context = WritingReviewContext(
            language=draft.language, track=draft.track.value, lines=lines
        )
        recorded = self.ai_calls.run(
            operation_id,
            lambda: self.provider.review_writing(
                context, model=command.model, reasoning_effort=command.reasoning_effort
            ),
            knowledge_context_hash=load_knowledge(self._knowledge, actor).context_hash(),
            still_owned=still_owned,
        )
        return WritingReviewReport(
            document_hash=command.expected_document_hash,
            findings=accepted_findings(draft, recorded.proposal),
        )
