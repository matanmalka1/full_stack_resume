"""allow the Claude models as a user's default AI model

The catalog gains `claude-opus-5-5`, `claude-sonnet-5-5` and `claude-sonnet-5`, served by the Anthropic
provider. The settings check names every catalog model, so it is replaced with one
that names the new ones too.

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-07 13:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NAME = "ck_user_settings_default_ai_model"
_OPENAI = "'gpt-5.6-luna', 'gpt-5.6-terra', 'gpt-5.6-sol'"
_CLAUDE = "'claude-opus-5-5', 'claude-sonnet-5-5', 'claude-sonnet-5'"


def upgrade() -> None:
    op.drop_constraint(op.f(_NAME), "user_settings", type_="check")
    op.create_check_constraint(
        op.f(_NAME),
        "user_settings",
        f"default_ai_model IS NULL OR default_ai_model IN ({_OPENAI}, {_CLAUDE})",
    )


def downgrade() -> None:
    # A user whose default is a Claude model falls back to the runtime default.
    op.execute(
        f"UPDATE user_settings SET default_ai_model = NULL WHERE default_ai_model IN ({_CLAUDE})"
    )
    op.drop_constraint(op.f(_NAME), "user_settings", type_="check")
    op.create_check_constraint(
        op.f(_NAME),
        "user_settings",
        f"default_ai_model IS NULL OR default_ai_model IN ({_OPENAI})",
    )
