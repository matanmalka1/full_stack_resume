from __future__ import annotations

from typing import Any, Protocol

from ..operations import OperationView, PageFitReport, WritingReviewReport
from .transactions import ReadTransaction


class ApplicationProjectionReader(Protocol):
    """Database-only inputs for the API application projections."""

    def application(
        self, tx: ReadTransaction, application_id: str, user_id: str
    ) -> dict[str, Any]: ...
    def applications(self, tx: ReadTransaction, user_id: str) -> list[dict[str, Any]]: ...
    def analyses(self, tx: ReadTransaction, application_id: str) -> list[dict[str, Any]]: ...
    def analysis(
        self, tx: ReadTransaction, analysis_id: str, application_id: str
    ) -> dict[str, Any]: ...
    def audit_records(self, tx: ReadTransaction, application_id: str) -> list[dict[str, Any]]: ...
    def active_operation(
        self, tx: ReadTransaction, application_id: str
    ) -> OperationView | None: ...
    def latest_operation(
        self, tx: ReadTransaction, application_id: str
    ) -> OperationView | None: ...
    def writing_review(
        self, tx: ReadTransaction, application_id: str, document_hash: str
    ) -> WritingReviewReport | None:
        """The newest succeeded `review_writing` of exactly this document, if any."""
        ...

    def page_fit(self, tx: ReadTransaction, application_id: str) -> PageFitReport | None:
        """What the newest succeeded `create_draft` measured, if it recorded it."""
        ...

    def has_active_matching_context_operation(
        self, tx: ReadTransaction, application_id: str
    ) -> bool: ...
