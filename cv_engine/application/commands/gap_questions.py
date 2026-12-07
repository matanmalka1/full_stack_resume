"""Gap questions: asking about unmet requirements and turning answers into pending facts.

Commands name their sources (state-and-use-cases.md §1): a question set is asked
about one named analysis, and an answer is given to one named question.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from ...domain.contracts.knowledge import Fact
from ...domain.gap_questions import ANSWER_MAX_CHARACTERS, GapExperience
from ..ai_configuration import AIProviderName
from ..operations import OperationView
from ._base import BoundaryDTO


class AskGapQuestionsCommand(BoundaryDTO):
    """`ask_gap_questions`: one question per unmet requirement of the newest analysis."""

    application_id: str
    job_analysis_id: str = Field(min_length=1)
    #: Frozen at submission from the model; a client value is overwritten.
    provider: AIProviderName = "openai"
    model: str | None = None
    reasoning_effort: str | None = None


class DraftGapFactCommand(BoundaryDTO):
    """`draft_gap_fact`: one turn of the interview on one question.

    `answer` is the user's next answer, in their words. The Operation either asks one
    follow-up question or drafts a pending fact from every answer so far. `finish`
    asks for the fact now; with it `answer` may be empty when an earlier turn has one.
    `experience` is what the user said before the first answer, required there and
    ignored after. `turn` is the ordinal this answer takes, set at submission from the
    turns on record; a client value is overwritten.
    """

    application_id: str
    gap_question_id: str = Field(min_length=1)
    answer: str = Field(default="", max_length=ANSWER_MAX_CHARACTERS)
    experience: GapExperience | None = None
    finish: bool = False
    turn: int = Field(default=1, ge=1)
    #: Frozen at submission from the model; a client value is overwritten.
    provider: AIProviderName = "openai"
    model: str | None = None
    reasoning_effort: str | None = None


GapQuestionState = Literal["open", "drafting", "answered", "skipped"]


class GapInterviewTurnView(BoundaryDTO):
    """One turn of an interview: the question that was asked, and the user's answer."""

    question: str
    answer: str


class GapQuestionView(BoundaryDTO):
    """One question, the interview on it, and what has become of it.

    `open`: no outcome and nothing drafting; `current_question` is what the user is
    asked now - the opening question, or the AI's newest follow-up. `drafting`: a
    `draft_gap_fact` for it is queued or running. `answered`: the answers became
    `fact`, pending until the user confirms it (or already confirmed, or deleted -
    `fact.status` says which). `skipped`: the user declined to answer.
    `draft_operation` is the newest `draft_gap_fact` for the question, live or
    terminal, so a failed turn can be explained and retried. `answers_left` is how many
    more answers the interview takes before the fact is drafted.
    """

    id: str
    ordinal: int
    requirement_id: str
    requirement_text: str
    importance: str
    coverage: str
    question: str
    current_question: str
    experience: GapExperience | None = None
    turns: list[GapInterviewTurnView] = []
    answers_left: int
    state: GapQuestionState
    answer: str | None = None
    fact: Fact | None = None
    draft_operation: OperationView | None = None


class GapQuestionSetView(BoundaryDTO):
    """The questions asked about the Application's newest analysis, newest set only.

    Empty `questions` with a null `operation_id`: none were asked about that analysis.
    """

    application_id: str
    job_analysis_id: str | None = None
    operation_id: str | None = None
    language: str | None = None
    asked_at: str | None = None
    questions: list[GapQuestionView] = []
