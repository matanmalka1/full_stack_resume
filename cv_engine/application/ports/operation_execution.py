"""Worker-only persistence capabilities for durable Operation execution."""

from __future__ import annotations

from typing import Protocol

from ..operations import (
    ClaimReviewReason,
    FailureReason,
    InterruptedClaim,
    OperationFailureCode,
    PageFitReport,
    PersistedOperation,
    WritingReviewReport,
)
from .transactions import ReadTransaction, WriteTransaction


class OperationExecutionStore(Protocol):
    """Token-scoped claim, attempt, output, and completion persistence."""

    def operation(self, tx: ReadTransaction, operation_id: str) -> PersistedOperation: ...
    def claim_operation(
        self,
        tx: WriteTransaction,
        operation_id: str,
        *,
        runner_id: str,
        now: str | None = None,
    ) -> PersistedOperation | None: ...
    def claim_next_operation(
        self,
        tx: WriteTransaction,
        *,
        runner_id: str,
        now: str | None = None,
    ) -> PersistedOperation | None: ...
    def interrupt_claims(
        self, tx: WriteTransaction, *, held_by: str | None, now: str | None = None
    ) -> list[InterruptedClaim]: ...
    def lock_application(self, tx: WriteTransaction, application_id: str) -> None: ...
    def cancellation_requested(self, tx: ReadTransaction, operation_id: str) -> bool: ...

    def execution_still_owned(
        self, tx: ReadTransaction, operation_id: str, *, runner_id: str
    ) -> bool: ...
    def record_operation_output(
        self,
        tx: WriteTransaction,
        operation_id: str,
        output_type: str,
        output_id: str,
    ) -> str: ...
    def complete_operation(
        self,
        tx: WriteTransaction,
        operation_id: str,
        *,
        runner_id: str,
        withheld_claims: ClaimReviewReason | None = None,
        page_fit: PageFitReport | None = None,
        writing_review: WritingReviewReport | None = None,
        now: str | None = None,
    ) -> PersistedOperation: ...
    def fail_operation(
        self,
        tx: WriteTransaction,
        operation_id: str,
        code: OperationFailureCode,
        safe_detail: str,
        *,
        runner_id: str,
        technical_log_reference: str | None = None,
        reason: FailureReason | None = None,
        now: str | None = None,
    ) -> PersistedOperation: ...
