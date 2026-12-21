"""Storage-neutral contracts and lifecycle rules for persisted Operations.

Operations coordinate application services; they are not domain aggregates.  This
module therefore owns the values shared by the persistence adapter, runner, and query
projection without importing any of those hosts.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..domain.gap_questions import FactDraftProblem
from ..domain.writing_review import WritingReviewFinding
from ..util import canonical_json, sha256_text
from .ai_configuration import ReasoningEffort


class OperationContractError(ValueError):
    """An Operation request or lifecycle transition violates the shared contract."""


class OperationStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INTERRUPTED = "interrupted"


class OperationAction(StrEnum):
    CANCEL = "cancel"
    RETRY = "retry"


TERMINAL_OPERATION_STATUSES = frozenset(
    {
        OperationStatus.SUCCEEDED,
        OperationStatus.FAILED,
        OperationStatus.CANCELLED,
        OperationStatus.INTERRUPTED,
    }
)


def available_operation_actions(
    status: OperationStatus,
    cancellation_requested_at: str | None,
    failure_code: OperationFailureCode | None = None,
) -> tuple[OperationAction, ...]:
    """Derive the commands the Operation API currently accepts.

    The client must not reproduce lifecycle policy from status strings. A queued
    or running Operation can be cancelled until cancellation has been requested.
    Terminal Operations can normally be retried as new immutable Operations;
    a permanent error in their frozen sources is excluded explicitly.
    """
    if status in {OperationStatus.QUEUED, OperationStatus.RUNNING}:
        return (OperationAction.CANCEL,) if cancellation_requested_at is None else ()
    if status is OperationStatus.FAILED and failure_code in {
        OperationFailureCode.MISSING_FACT_RENDERING,
        OperationFailureCode.SOURCE_CHANGED,
    }:
        return ()
    if status in TERMINAL_OPERATION_STATUSES:
        return (OperationAction.RETRY,)
    raise OperationContractError(f"operation action policy does not cover status {status}")


class OperationType(StrEnum):
    ANALYZE_JOB = "analyze_job"
    CREATE_DRAFT = "create_draft"
    REGENERATE_SECTION = "regenerate_section"
    REGENERATE_CLAIM = "regenerate_claim"
    RENDER_DOCUMENT = "render_document"
    #: Ask one question per unsupported or partial requirement of one analysis.
    ASK_GAP_QUESTIONS = "ask_gap_questions"
    #: Draft one fact from the user's answer to one gap question.
    DRAFT_GAP_FACT = "draft_gap_fact"
    #: Read the document's prose lines and report weak writing; writes nothing.
    REVIEW_WRITING = "review_writing"


#: Operations whose successful activation replaces the analysis a
#: matching-configuration decision is taken against.  Kept beside the closed
#: OperationType vocabulary so both the action projection and the persistence
#: CAS use one definition of "competing with this context".
MATCHING_CONTEXT_OPERATION_TYPES = frozenset(
    {
        OperationType.ANALYZE_JOB,
    }
)


class OperationPhase(StrEnum):
    QUEUED = "queued"
    WAITING_FOR_APPLICATION = "waiting_for_application"
    WAITING_FOR_RENDER_SLOT = "waiting_for_render_slot"
    EXECUTING = "executing"
    COMPLETED = "completed"


#: What a row stores. The two waiting phases are never written: a queued Operation is
#: read as waiting while what it waits for is running, so the phase cannot go stale.
STORED_OPERATION_PHASES = (
    OperationPhase.QUEUED,
    OperationPhase.EXECUTING,
    OperationPhase.COMPLETED,
)


class OperationFailureCode(StrEnum):
    SOURCE_CHANGED = "SOURCE_CHANGED"
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    PROVIDER_RATE_LIMITED = "PROVIDER_RATE_LIMITED"
    #: The account has no credit or hit a spend or usage limit: fixed in billing, not
    #: by waiting. Never retried automatically; a manual retry stays available.
    PROVIDER_QUOTA_EXHAUSTED = "PROVIDER_QUOTA_EXHAUSTED"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    PROVIDER_REFUSED = "PROVIDER_REFUSED"
    INVALID_OUTPUT = "INVALID_OUTPUT"
    #: Written only while a semantic review could refuse wording. Operations that failed
    #: then keep their code; nothing writes these any more.
    CLAIM_REVIEW_UNCERTAIN = "CLAIM_REVIEW_UNCERTAIN"
    CLAIM_REVIEW_UNSUPPORTED = "CLAIM_REVIEW_UNSUPPORTED"
    RENDER_FAILED = "RENDER_FAILED"
    BROWSER_START_FAILED = "BROWSER_START_FAILED"
    MISSING_FACT_RENDERING = "MISSING_FACT_RENDERING"
    #: The engine itself failed while executing: an unexpected exception, or no
    #: handler for the Operation's type. Not a refusal and not a dependency failure.
    VALIDATION_EXECUTION_FAILED = "VALIDATION_EXECUTION_FAILED"
    CANCELLED_BEFORE_ACTIVATION = "CANCELLED_BEFORE_ACTIVATION"
    #: No AI provider was configured for a run that needs one. Distinct from
    #: PROVIDER_REFUSED, which means a provider answered and refused: the fix for
    #: this one is configuration, and nothing was ever sent.
    PROVIDER_NOT_CONFIGURED = "PROVIDER_NOT_CONFIGURED"
    #: The workflow refused the run: the document, the Application, or Knowledge is
    #: not in a state the action accepts. Fixed by changing that state, not by waiting.
    PRECONDITION_FAILED = "PRECONDITION_FAILED"
    #: Storage the run needed failed: the database, the payload store, or the
    #: Knowledge files. Nothing was activated; a retry may succeed once it recovers.
    INFRASTRUCTURE_FAILED = "INFRASTRUCTURE_FAILED"
    #: The worker stopped while running it, twice. The first time it was requeued.
    INTERRUPTED_TWICE = "INTERRUPTED_TWICE"


class OperationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class InterruptedClaim(OperationModel):
    """A running Operation whose worker stopped, and the status it was given."""

    operation_id: str
    status: OperationStatus


class OperationSources(OperationModel):
    """Exact optimistic inputs frozen when an Operation is created.

    An Operation that mutates the document carries `expected_document_hash`; at
    activation it locks the document row and a mismatch discards the result
    (state-and-use-cases.md §11). Analysis is bound to the exact job text instead.
    """

    job_text_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    job_analysis_id: str | None = None
    expected_document_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    knowledge_context_hash: str | None = None


_SECRET_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "authorization",
        "access_token",
        "refresh_token",
        "password",
        "secret",
    }
)
#: Identity a payload must never carry: an Operation's owner is read from the database,
#: through its Application, when it is claimed (architecture §18.3).
_IDENTITY_KEYS = frozenset({"user_id", "owner_user_id", "actor"})


def _key_path(value: Any, keys: frozenset[str], path: str = "payload") -> str | None:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).strip().casefold().replace("-", "_")
            child_path = f"{path}.{key}"
            if normalized in keys:
                return child_path
            found = _key_path(child, keys, child_path)
            if found is not None:
                return found
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            found = _key_path(child, keys, f"{path}[{index}]")
            if found is not None:
                return found
    return None


class CreateOperation(OperationModel):
    application_id: str
    operation_type: OperationType
    payload: dict[str, Any]
    idempotency_key: str = Field(min_length=1)
    sources: OperationSources
    provider: str | None = None
    model: str | None = None
    reasoning_effort: ReasoningEffort | None = None
    retry_of_operation_id: str | None = None

    @model_validator(mode="after")
    def payload_is_secret_and_identity_free(self) -> CreateOperation:
        secret_path = _key_path(self.payload, _SECRET_KEYS)
        if secret_path is not None:
            raise ValueError(f"Operation payload contains a secret field: {secret_path}")
        identity_path = _key_path(self.payload, _IDENTITY_KEYS)
        if identity_path is not None:
            raise ValueError(f"Operation payload names an identity: {identity_path}")
        return self

    @property
    def payload_hash(self) -> str:
        return sha256_text(canonical_json(self.payload))


#: What an Operation can own as an output. Closed: analysis activates a JobAnalysis,
#: document-mutating operations name the CVDocument they changed, `ask_gap_questions`
#: names each question it asked, and `draft_gap_fact` the fact it created.
#: Provider calls are not outputs: they are in the AI call log, keyed by the Operation.
OperationOutputType = Literal["job_analysis", "cv_document", "gap_question", "fact"]


class OperationOutputReference(OperationModel):
    output_type: OperationOutputType
    output_id: str


class PdfPageLimitReason(OperationModel):
    """The rendered PDF ran past the profile's page limit."""

    code: Literal["pdf_page_limit"] = "pdf_page_limit"
    pages: int = Field(ge=1)
    maximum: int = Field(ge=1)


class MissingFactRenderingReason(OperationModel):
    """A selected canonical fact has no wording in the document language."""

    code: Literal["missing_fact_rendering"] = "missing_fact_rendering"
    fact_id: str
    language: str


RenderCheckCode = Literal[
    "pdf_text_coverage",
    "pdf_date_range",
    "pdf_link_targets",
    "content_overflow",
    "document_direction",
    "direction_isolation",
    "pdf_filename",
    "html_missing",
    "pdf_missing",
    "pdf_corrupt",
    "render_validation",
]


class RenderCheckReason(OperationModel):
    """A render validation check that failed and carries no parameters."""

    code: RenderCheckCode


class FactDraftReason(OperationModel):
    """A fact drafted from a gap answer said something the answer does not.

    `problems` are the failed checks (`domain/gap_questions.py`); `unsupported` the
    numbers and named terms the wording carried and the answer did not. Nothing was
    saved; the answer is kept in the Operation, so a retry asks again.
    """

    code: Literal["fact_draft"] = "fact_draft"
    problems: list[FactDraftProblem]
    unsupported: list[str] = Field(default_factory=list)


class TrimmedClaim(OperationModel):
    """One line the page-fit rule named, as it read then."""

    claim_id: str
    section: str
    heading: str | None = None
    text: str


PageFitStatus = Literal["fits", "proposed", "over", "unavailable", "trimmed"]


class PageFitReport(OperationModel):
    """How a new draft stands against its page limit (product-spec §10).

    The draft is always written as the writer chose it; `pages` is its count. `fits`: it
    is within the limit. `proposed`: it is over, and removing the `proposed` lines would
    bring it to `pages_after`, within the limit. `over`: it is over, and removing every
    line the rule may name (`proposed`, possibly none) was not found to be enough.
    `unavailable`: the page count could not be measured.

    Reports from when the engine removed the lines itself list them in `trimmed`, under
    `trimmed` (it then fit) or `over`; their `pages` is the count after the removal.
    """

    code: Literal["page_fit"] = "page_fit"
    status: PageFitStatus
    pages: int | None = Field(default=None, ge=1)
    maximum: int = Field(ge=1)
    proposed: list[TrimmedClaim] = Field(default_factory=list)
    pages_after: int | None = Field(default=None, ge=1)
    trimmed: list[TrimmedClaim] = Field(default_factory=list)


class WritingReviewReport(OperationModel):
    """What a succeeded `review_writing` found in the document it read (advice only).

    `document_hash` names that document: once the document changes, the findings
    describe a version that no longer exists. Empty `findings` is a real answer.
    """

    code: Literal["writing_review"] = "writing_review"
    document_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    findings: list[WritingReviewFinding] = Field(default_factory=list)


#: Why a failed Operation failed, in a closed vocabulary with typed parameters.
#: `safe_failure_detail` is the safe English diagnostic for logs and generic
#: failures; this structured value lets a client explain supported failures in
#: its own words without parsing that sentence. Both are written with the failure.
FailureReason = Annotated[
    PdfPageLimitReason | MissingFactRenderingReason | RenderCheckReason | FactDraftReason,
    Field(discriminator="code"),
]


class OperationView(OperationModel):
    id: str
    application_id: str
    operation_type: OperationType
    status: OperationStatus
    phase: OperationPhase
    message: str = ""
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
    cancellation_requested_at: str | None = None
    failure_code: OperationFailureCode | None = None
    safe_failure_detail: str | None = None
    failure_reason: FailureReason | None = None
    #: How a succeeded `create_draft` was fitted to its Profile's page limit.
    page_fit: PageFitReport | None = None
    #: What a succeeded `review_writing` found.
    writing_review: WritingReviewReport | None = None
    retry_of_operation_id: str | None = None
    provider: str | None = None
    model: str | None = None
    reasoning_effort: ReasoningEffort | None = None
    input_tokens: int | None = None
    cached_input_tokens: int | None = None
    cache_write_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cost_usd: str | None = None
    outputs: list[OperationOutputReference] = []


class PersistedOperation(OperationView):
    """Runner-facing record; query clients receive the narrower OperationView."""

    payload: dict[str, Any]
    payload_hash: str
    idempotency_key: str
    sources: OperationSources
    #: Who the Operation acts for: its Application's owner, read from the database with
    #: the record, never from the payload (architecture §18.3). A runner field: it does
    #: not reach a query client.
    owner_user_id: str
    lease_owner: str | None = None
    technical_log_reference: str | None = None


def as_operation_view(record: OperationView) -> OperationView:
    """Narrow a runner record to what a query client is allowed to see.

    `PersistedOperation` carries the payload, the frozen sources, the lease, and
    the idempotency key. None of that belongs to a client: the payload is the
    command the caller already sent, the lease is a runner concern, and the
    idempotency key is a credential for replaying a write. Narrowing happens in
    one function so a new runner-facing field cannot reach a client merely by
    being added to the subclass.

    The field set is read from `OperationView` rather than listed here, so the
    two cannot drift. Passing the record straight to `model_validate` does
    **not** narrow it: a `PersistedOperation` already is an `OperationView`, and
    pydantic returns the instance untouched instead of building a new one. That
    silent no-op is what shipped the whole runner record inside
    `active_operation`.
    """
    return OperationView.model_validate(
        {name: getattr(record, name) for name in OperationView.model_fields}
    )


def is_terminal_operation(status: OperationStatus) -> bool:
    return status in TERMINAL_OPERATION_STATUSES
