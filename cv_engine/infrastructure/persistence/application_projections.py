from __future__ import annotations

from typing import Any

from sqlalchemy import case, select

from ...application.errors import UnknownRecord
from ...application.operations import (
    MATCHING_CONTEXT_OPERATION_TYPES,
    OperationType,
    OperationView,
    PageFitReport,
    WritingReviewReport,
    as_operation_view,
)
from ...application.ports.transactions import ReadTransaction
from .analysis_sql import _analysis_record
from .base import json_text_record
from .connection import SqlAlchemyTransactionManager
from .operation_sql import _operation_record
from .ownership import owned
from .tables import (
    applications,
    audit_records,
    job_analyses,
    operations,
)


class SqlAlchemyApplicationProjectionReader:
    def __init__(self, transactions: SqlAlchemyTransactionManager):
        self._transactions = transactions

    def _connection(self, tx: ReadTransaction):
        return self._transactions.connection_for(tx)

    @staticmethod
    def _application_projection():
        """Every Application column but the job text itself, which only detail reads."""
        return select(*(column for column in applications.c if column.name != "job_text"))

    def application(self, tx: ReadTransaction, application_id: str, user_id: str) -> dict[str, Any]:
        row = (
            self._connection(tx)
            .execute(select(applications).where(owned(application_id, user_id)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise UnknownRecord(application_id)
        return dict(row)

    def applications(self, tx: ReadTransaction, user_id: str) -> list[dict[str, Any]]:
        rows = (
            self._connection(tx)
            .execute(
                self._application_projection()
                .where(applications.c.user_id == user_id, applications.c.deleted_at.is_(None))
                .order_by(applications.c.created_at, applications.c.id)
            )
            .mappings()
            .all()
        )
        return [dict(row) for row in rows]

    def analyses(self, tx: ReadTransaction, application_id: str) -> list[dict[str, Any]]:
        rows = (
            self._connection(tx)
            .execute(
                select(job_analyses)
                .where(job_analyses.c.application_id == application_id)
                .order_by(job_analyses.c.version_number)
            )
            .mappings()
            .all()
        )
        return [_analysis_record(row) for row in rows]

    def analysis(
        self, tx: ReadTransaction, analysis_id: str, application_id: str
    ) -> dict[str, Any]:
        row = (
            self._connection(tx)
            .execute(
                select(job_analyses).where(
                    job_analyses.c.id == analysis_id,
                    job_analyses.c.application_id == application_id,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise UnknownRecord(f"no job analysis {analysis_id}")
        return _analysis_record(row)

    def audit_records(self, tx: ReadTransaction, application_id: str):
        cols = tuple(c for c in audit_records.c if c.name != "seq")
        rows = (
            self._connection(tx)
            .execute(
                select(*cols)
                .where(audit_records.c.application_id == application_id)
                .order_by(audit_records.c.occurred_at, audit_records.c.seq)
            )
            .mappings()
            .all()
        )
        return [json_text_record(row, "details_json") for row in rows]

    def _operation(self, tx: ReadTransaction, application_id: str, *, active: bool):
        connection = self._connection(tx)
        query = select(operations).where(operations.c.application_id == application_id)
        if active:
            query = query.where(operations.c.status.in_(("queued", "running"))).order_by(
                case((operations.c.status == "running", 0), else_=1),
                operations.c.created_at,
                operations.c.id,
            )
        else:
            query = query.order_by(operations.c.created_at.desc(), operations.c.id.desc())
        row = connection.execute(query.limit(1)).mappings().one_or_none()
        return None if row is None else as_operation_view(_operation_record(row, connection))

    def active_operation(self, tx: ReadTransaction, application_id: str) -> OperationView | None:
        return self._operation(tx, application_id, active=True)

    def latest_operation(self, tx: ReadTransaction, application_id: str) -> OperationView | None:
        return self._operation(tx, application_id, active=False)

    def writing_review(
        self, tx: ReadTransaction, application_id: str, document_hash: str
    ) -> WritingReviewReport | None:
        report = (
            self._connection(tx)
            .execute(
                select(operations.c.writing_review)
                .where(
                    operations.c.application_id == application_id,
                    operations.c.operation_type == OperationType.REVIEW_WRITING.value,
                    operations.c.status == "succeeded",
                    operations.c.writing_review["document_hash"].astext == document_hash,
                )
                .order_by(operations.c.finished_at.desc(), operations.c.id.desc())
                .limit(1)
            )
            .scalar_one_or_none()
        )
        return None if report is None else WritingReviewReport.model_validate(report)

    def page_fit(self, tx: ReadTransaction, application_id: str) -> PageFitReport | None:
        report = (
            self._connection(tx)
            .execute(
                select(operations.c.page_fit)
                .where(
                    operations.c.application_id == application_id,
                    operations.c.operation_type == OperationType.CREATE_DRAFT.value,
                    operations.c.status == "succeeded",
                )
                .order_by(operations.c.finished_at.desc(), operations.c.id.desc())
                .limit(1)
            )
            .scalar_one_or_none()
        )
        return None if report is None else PageFitReport.model_validate(report)

    def has_active_matching_context_operation(
        self, tx: ReadTransaction, application_id: str
    ) -> bool:
        value = (
            self._connection(tx)
            .execute(
                select(operations.c.id)
                .where(
                    operations.c.application_id == application_id,
                    operations.c.status.in_(("queued", "running")),
                    operations.c.operation_type.in_(
                        tuple(kind.value for kind in MATCHING_CONTEXT_OPERATION_TYPES)
                    ),
                )
                .limit(1)
            )
            .scalar_one_or_none()
        )
        return value is not None
