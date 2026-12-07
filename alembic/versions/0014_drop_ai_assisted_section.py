"""drop the AI-Assisted Engineering section from development bindings

The development Profile template no longer has an "AI-Assisted Engineering" section:
AI-assisted work is not a CV heading of its own. A stored binding that still names
the section would fail to join with the template, so its entry is removed. The facts
it listed stay in the user's Knowledge; only their placement under that heading goes.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-07 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE profile_bindings
        SET binding = jsonb_set(
              binding, '{sections}', (binding -> 'sections') - 'AI-Assisted Engineering'
            ),
            binding_version = binding_version + 1
        WHERE profile_id = 'development.v1'
          AND binding -> 'sections' ? 'AI-Assisted Engineering'
        """
    )


def downgrade() -> None:
    # Nothing to restore: a binding without the section joins with the old template too,
    # the section then simply listing no facts.
    pass
