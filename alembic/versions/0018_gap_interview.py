"""gap interview: follow-up questions until one fact can be worded

A gap question no longer expects a finished answer. The user answers in turns, and
after each the new `follow_up_gap_answer` AI task either asks one more question or
says enough was said; the fact is then drafted from all the answers. The task joins
the closed vocabulary, and `gap_interview_turns` records each answer and the question
asked after it, immutable like the other gap records. Nothing existing is rewritten.

Revision ID: 0018
Revises: 0017
Create Date: 2026-12-07 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_AI_TASKS_BEFORE = (
    "propose_analysis",
    "draft_resume",
    "assess_claim_support",
    "regenerate_section",
    "regenerate_claim",
    "propose_gap_questions",
    "draft_fact_from_answer",
    "review_writing",
)
_AI_TASKS_AFTER = (*_AI_TASKS_BEFORE, "follow_up_gap_answer")
_TABLE = "gap_interview_turns"


def _replace_task_check(tasks: tuple[str, ...]) -> None:
    values = ", ".join(f"'{name}'" for name in tasks)
    op.drop_constraint(op.f("ck_ai_calls_task"), "ai_calls", type_="check")
    op.create_check_constraint(op.f("ck_ai_calls_task"), "ai_calls", f"task IN ({values})")


def upgrade() -> None:
    _replace_task_check(_AI_TASKS_AFTER)
    op.create_table(
        _TABLE,
        sa.Column("id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("application_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("gap_question_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("experience", sa.Text(), nullable=True),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("follow_up", sa.Text(), nullable=True),
        sa.Column("operation_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("ordinal > 0", name=op.f(f"ck_{_TABLE}_ordinal_positive")),
        sa.CheckConstraint(
            "(ordinal = 1) = (experience IS NOT NULL)",
            name=op.f(f"ck_{_TABLE}_experience_on_first_turn"),
        ),
        sa.CheckConstraint(
            "experience IS NULL OR experience IN ('yes', 'partial')",
            name=op.f(f"ck_{_TABLE}_experience"),
        ),
        sa.CheckConstraint("length(trim(answer)) > 0", name=op.f(f"ck_{_TABLE}_answer_nonempty")),
        sa.CheckConstraint(
            "follow_up IS NULL OR length(trim(follow_up)) > 0",
            name=op.f(f"ck_{_TABLE}_follow_up_nonempty"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id"],
            ["applications.id"],
            name=op.f(f"fk_{_TABLE}_application_id_applications"),
        ),
        sa.ForeignKeyConstraint(
            ["operation_id"],
            ["operations.id"],
            name=op.f(f"fk_{_TABLE}_operation_id_operations"),
        ),
        sa.ForeignKeyConstraint(
            ["application_id", "gap_question_id"],
            ["gap_questions.application_id", "gap_questions.id"],
            name=op.f(f"fk_{_TABLE}_application_id_gap_question_id_gap_questions"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{_TABLE}")),
        sa.UniqueConstraint(
            "gap_question_id", "ordinal", name=op.f(f"uq_{_TABLE}_gap_question_id_ordinal")
        ),
    )
    op.execute(
        f"CREATE TRIGGER no_update_{_TABLE} BEFORE UPDATE ON {_TABLE} "
        "FOR EACH ROW EXECUTE FUNCTION cv_reject_immutable_change()"
    )
    op.execute(
        f"CREATE TRIGGER no_delete_{_TABLE} BEFORE DELETE ON {_TABLE} "
        "FOR EACH ROW EXECUTE FUNCTION cv_reject_immutable_change()"
    )


def downgrade() -> None:
    # Refused while an interview is on record: a downgrade never discards an answer
    # the user gave, nor an AI call of the new kind.
    op.execute(
        f"""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM {_TABLE})
             OR EXISTS (SELECT 1 FROM ai_calls WHERE task = 'follow_up_gap_answer') THEN
            RAISE EXCEPTION 'gap interviews are on record; they are not dropped';
          END IF;
        END; $$;
        """
    )
    op.drop_table(_TABLE)
    _replace_task_check(_AI_TASKS_BEFORE)
