"""requeue an interrupted Operation once

An Operation whose worker stopped mid-run goes back to the queue the first time and
fails with INTERRUPTED_TWICE the second. `requeued_at` is what tells the two apart.
Rows already `interrupted` keep that status; nothing is rewritten.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-21 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BEFORE = (
    "SOURCE_CHANGED",
    "PROVIDER_TIMEOUT",
    "PROVIDER_RATE_LIMITED",
    "PROVIDER_QUOTA_EXHAUSTED",
    "PROVIDER_UNAVAILABLE",
    "PROVIDER_REFUSED",
    "INVALID_OUTPUT",
    "CLAIM_REVIEW_UNCERTAIN",
    "CLAIM_REVIEW_UNSUPPORTED",
    "RENDER_FAILED",
    "BROWSER_START_FAILED",
    "MISSING_FACT_RENDERING",
    "VALIDATION_EXECUTION_FAILED",
    "CANCELLED_BEFORE_ACTIVATION",
    "PROVIDER_NOT_CONFIGURED",
    "PRECONDITION_FAILED",
    "INFRASTRUCTURE_FAILED",
)
_AFTER = (*_BEFORE, "INTERRUPTED_TWICE")


def _replace_check(codes: tuple[str, ...]) -> None:
    values = ", ".join(f"'{code}'" for code in codes)
    op.drop_constraint(op.f("ck_operations_failure_code"), "operations", type_="check")
    op.create_check_constraint(
        op.f("ck_operations_failure_code"),
        "operations",
        f"failure_code IS NULL OR failure_code IN ({values})",
    )


def upgrade() -> None:
    op.add_column("operations", sa.Column("requeued_at", sa.DateTime(timezone=True)))
    _replace_check(_AFTER)


def downgrade() -> None:
    # The check is refused by PostgreSQL while a row carries the new code: a downgrade
    # never rewrites a recorded failure to make it fit.
    _replace_check(_BEFORE)
    op.drop_column("operations", "requeued_at")
