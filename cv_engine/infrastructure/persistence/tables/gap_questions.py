"""Gap questions, the interview on each, and its outcome: all immutable records.

`gap_questions` is what one `ask_gap_questions` Operation asked about one analysis;
`gap_interview_turns` is each answer the user gave in the interview on one question,
and the follow-up question the AI asked after it, if any; `gap_answers` is the user's
one outcome per question - the answers turned into a pending fact, or a skip. No row
changes once written (the shared guard triggers), and every one reaches its user
through its Application.
"""

from __future__ import annotations

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID

from ._helpers import IsoTimestamp
from ._metadata import metadata

gap_questions = Table(
    "gap_questions",
    metadata,
    Column("id", UUID(as_uuid=False), primary_key=True),
    Column("application_id", UUID(as_uuid=False), ForeignKey("applications.id"), nullable=False),
    Column("job_analysis_id", UUID(as_uuid=False), nullable=False),
    # The Operation that asked; one question set per Operation.
    Column("operation_id", UUID(as_uuid=False), ForeignKey("operations.id"), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("requirement_id", Text, nullable=False),
    # The requirement as the analysis read it, copied so the question reads alone.
    Column("requirement_text", Text, nullable=False),
    Column("importance", Text, nullable=False),
    Column("coverage", Text, nullable=False),
    Column("language", Text, nullable=False),
    Column("question", Text, nullable=False),
    Column("created_at", IsoTimestamp(), nullable=False),
    # The analysis is one of this Application's own.
    ForeignKeyConstraint(
        ["application_id", "job_analysis_id"],
        ["job_analyses.application_id", "job_analyses.id"],
    ),
    CheckConstraint("ordinal > 0", name="ordinal_positive"),
    CheckConstraint("coverage IN ('partial', 'unsupported')", name="coverage"),
    CheckConstraint("importance IN ('mandatory', 'preferred', 'unknown')", name="importance"),
    CheckConstraint("language IN ('en', 'he')", name="language"),
    CheckConstraint("length(trim(question)) > 0", name="question_nonempty"),
    UniqueConstraint("operation_id", "ordinal"),
    UniqueConstraint("application_id", "id"),
)

gap_interview_turns = Table(
    "gap_interview_turns",
    metadata,
    Column("id", UUID(as_uuid=False), primary_key=True),
    Column("application_id", UUID(as_uuid=False), ForeignKey("applications.id"), nullable=False),
    Column("gap_question_id", UUID(as_uuid=False), nullable=False),
    Column("ordinal", Integer, nullable=False),
    # What the user said before the first answer; only the first turn has it.
    Column("experience", Text),
    # The user's answer, verbatim.
    Column("answer", Text, nullable=False),
    # The question the AI asked next; NULL on the turn the fact was drafted from.
    Column("follow_up", Text),
    # The `draft_gap_fact` Operation that read this answer.
    Column("operation_id", UUID(as_uuid=False), ForeignKey("operations.id"), nullable=False),
    Column("created_at", IsoTimestamp(), nullable=False),
    ForeignKeyConstraint(
        ["application_id", "gap_question_id"],
        ["gap_questions.application_id", "gap_questions.id"],
    ),
    CheckConstraint("ordinal > 0", name="ordinal_positive"),
    CheckConstraint("(ordinal = 1) = (experience IS NOT NULL)", name="experience_on_first_turn"),
    CheckConstraint("experience IS NULL OR experience IN ('yes', 'partial')", name="experience"),
    CheckConstraint("length(trim(answer)) > 0", name="answer_nonempty"),
    CheckConstraint("follow_up IS NULL OR length(trim(follow_up)) > 0", name="follow_up_nonempty"),
    UniqueConstraint("gap_question_id", "ordinal"),
)

gap_answers = Table(
    "gap_answers",
    metadata,
    Column("id", UUID(as_uuid=False), primary_key=True),
    Column("application_id", UUID(as_uuid=False), ForeignKey("applications.id"), nullable=False),
    # One outcome per question, ever.
    Column("gap_question_id", UUID(as_uuid=False), nullable=False, unique=True),
    Column("outcome", Text, nullable=False),
    # The user's answers, verbatim and joined; NULL for a skip.
    Column("answer", Text),
    # The pending fact drafted from the answer, and the Operation that drafted it.
    Column("fact_id", String),
    Column("operation_id", UUID(as_uuid=False), ForeignKey("operations.id")),
    Column("created_at", IsoTimestamp(), nullable=False),
    ForeignKeyConstraint(
        ["application_id", "gap_question_id"],
        ["gap_questions.application_id", "gap_questions.id"],
    ),
    CheckConstraint("outcome IN ('answered', 'skipped')", name="outcome"),
    CheckConstraint(
        "(outcome = 'answered') = "
        "(answer IS NOT NULL AND fact_id IS NOT NULL AND operation_id IS NOT NULL)",
        name="answered_has_fact",
    ),
    CheckConstraint(
        "outcome = 'answered' OR (answer IS NULL AND fact_id IS NULL AND operation_id IS NULL)",
        name="skipped_is_empty",
    ),
)
