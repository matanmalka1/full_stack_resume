"""writing review: a `review_writing` Operation and the report it records

Whether a CV line opens weakly, speaks in the first person, states a duty without a
result, or says nothing specific is a semantic reading, so the regex checks that
guessed at it (English only) are replaced by an AI review. It runs as its own
Operation, calls the new `review_writing` task, and records its findings on the
succeeded Operation the way `page_fit` records a draft's fitting. Nullable: every
Operation already recorded keeps NULL; nothing is rewritten.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-07 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OPERATION_TYPES_BEFORE = (
    "analyze_job",
    "create_draft",
    "regenerate_section",
    "regenerate_claim",
    "render_document",
    "ask_gap_questions",
    "draft_gap_fact",
)
_OPERATION_TYPES_AFTER = (*_OPERATION_TYPES_BEFORE, "review_writing")
_AI_TASKS_BEFORE = (
    "propose_analysis",
    "draft_resume",
    "assess_claim_support",
    "regenerate_section",
    "regenerate_claim",
    "propose_gap_questions",
    "draft_fact_from_answer",
)
_AI_TASKS_AFTER = (*_AI_TASKS_BEFORE, "review_writing")


def _values(names: tuple[str, ...]) -> str:
    return ", ".join(f"'{name}'" for name in names)


def _replace_checks(operation_types: tuple[str, ...], tasks: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_operations_operation_type"), "operations", type_="check")
    op.create_check_constraint(
        op.f("ck_operations_operation_type"),
        "operations",
        f"operation_type IN ({_values(operation_types)})",
    )
    op.drop_constraint(op.f("ck_ai_calls_task"), "ai_calls", type_="check")
    op.create_check_constraint(op.f("ck_ai_calls_task"), "ai_calls", f"task IN ({_values(tasks)})")


def upgrade() -> None:
    _replace_checks(_OPERATION_TYPES_AFTER, _AI_TASKS_AFTER)
    op.add_column(
        "operations",
        sa.Column("writing_review", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_operations_writing_review_status"),
        "operations",
        "writing_review IS NULL OR status = 'succeeded'",
    )
    op.create_check_constraint(
        op.f("ck_operations_writing_review_shape"),
        "operations",
        "writing_review IS NULL OR "
        "(jsonb_typeof(writing_review) = 'object' AND writing_review ? 'code')",
    )


def downgrade() -> None:
    # Refused while a review is on record: a downgrade never discards what an
    # Operation recorded, nor an AI call made for it.
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM operations WHERE operation_type = 'review_writing')
             OR EXISTS (SELECT 1 FROM ai_calls WHERE task = 'review_writing') THEN
            RAISE EXCEPTION 'writing reviews are on record; they are not dropped';
          END IF;
        END; $$;
        """
    )
    op.drop_constraint(op.f("ck_operations_writing_review_shape"), "operations", type_="check")
    op.drop_constraint(op.f("ck_operations_writing_review_status"), "operations", type_="check")
    op.drop_column("operations", "writing_review")
    _replace_checks(_OPERATION_TYPES_BEFORE, _AI_TASKS_BEFORE)
