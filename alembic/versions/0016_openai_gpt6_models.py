"""allow the GPT-6 models as a user's default AI model

The catalog gains `gpt-6-luna`, `gpt-6.2-sol` and `gpt-6.2-astra`. The settings
check names every catalog model, so it is replaced with one that names them too.

Revision ID: 0016
Revises: 0015
Create Date: 2026-12-07 19:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NAME = "ck_user_settings_default_ai_model"
_EXISTING = (
    "'gpt-5.6-luna', 'gpt-5.6-terra', 'gpt-5.6-sol', "
    "'claude-opus-5-5', 'claude-sonnet-5-5', 'claude-sonnet-5'"
)
_GPT6 = "'gpt-6-luna', 'gpt-6.2-sol', 'gpt-6.2-astra'"


def upgrade() -> None:
    op.drop_constraint(op.f(_NAME), "user_settings", type_="check")
    op.create_check_constraint(
        op.f(_NAME),
        "user_settings",
        f"default_ai_model IS NULL OR default_ai_model IN ({_EXISTING}, {_GPT6})",
    )


def downgrade() -> None:
    # A user whose default is a GPT-6 model falls back to the runtime default.
    op.execute(
        f"UPDATE user_settings SET default_ai_model = NULL WHERE default_ai_model IN ({_GPT6})"
    )
    op.drop_constraint(op.f(_NAME), "user_settings", type_="check")
    op.create_check_constraint(
        op.f(_NAME),
        "user_settings",
        f"default_ai_model IS NULL OR default_ai_model IN ({_EXISTING})",
    )
