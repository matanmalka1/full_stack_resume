"""Gap questions: interview the user on unmet requirements, word each as a pending fact.

product-spec §9.1 and §17, state-and-use-cases.md §13a. Two Operations and two
synchronous commands:

- `ask_gap_questions` reads one analysis, picks its unsupported and partial
  requirements (`domain/gap_questions.py`), and asks the provider for one opening
  question each. Activation records the questions; they are immutable.
- `draft_gap_fact` is one turn of the interview on one question. The user's answer
  and the turns before it go to `follow_up_gap_answer`, which asks one more question
  or says enough was said; the turn is then recorded with that question. Once enough
  was said, the user asks for the fact, or the interview reaches its last answer,
  `draft_fact_from_answer` words one fact from the answers alone. The engine refuses
  wording with a number or a named term the answers lack, then activation creates
  the fact as `pending` and records the answers beside it, in one transaction.
  Nothing becomes canonical here: the user edits (`edit_pending_fact`) and confirms
  it like any other pending fact.
- `skip_gap_question` records that the user declined to answer.
- `read` is the newest question set of the newest analysis, with each outcome.

Provider calls run outside every scope; each attempt is logged by `AICallRunner`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ...domain.contracts.analysis import JobAnalysis, Requirement
from ...domain.contracts.knowledge import Fact, FactStatus
from ...domain.facts import source_name_of
from ...domain.gap_questions import (
    GAP_FACT_SOURCE,
    GAP_INTERVIEW_MAX_ANSWERS,
    QUESTION_MAX_CHARACTERS,
    fact_draft_problems,
    fact_tags,
    gap_requirements,
    interview_answers,
)
from ...domain.knowledge import Knowledge
from ...util import new_id, utc_now
from ..actor import Actor
from ..commands import (
    AskGapQuestionsCommand,
    DraftGapFactCommand,
    GapInterviewTurnView,
    GapQuestionSetView,
    GapQuestionView,
)
from ..errors import (
    FactDraftRejected,
    LineageBroken,
    PreconditionFailed,
    ProviderInvalidOutput,
    ProviderNotConfigured,
    StateConflict,
)
from ..operations import FactDraftReason, OperationStatus, as_operation_view
from ..ports import (
    AIProvider,
    FactFromAnswerContext,
    GapFollowUpContext,
    GapQuestionsContext,
    TransactionManager,
)
from ..ports.analysis_plans import (
    AnalysisContextSource,
    AnalysisContextSourceReader,
    AnalysisKnowledgeSource,
)
from ..ports.gap_questions import (
    GapAnswerRecord,
    GapInterviewTurnRecord,
    GapQuestionRecord,
    GapQuestionStore,
)
from ..ports.transactions import ReadTransaction, WriteTransaction
from ..transactions import assert_external_io_allowed
from .ai_calls import AICallRunner
from .documents import load_knowledge
from .knowledge import FactLifecycleService

#: How many existing facts are sent as wording examples for a drafted fact.
_EXAMPLE_COUNT = 3


@dataclass(frozen=True)
class PreparedGapQuestions:
    """One question set, computed but not written."""

    job_analysis_id: str
    language: str
    questions: tuple[tuple[Requirement, str], ...]


@dataclass(frozen=True)
class PreparedGapTurn:
    """One interview turn read by the provider and checked, but not written.

    `follow_up` set: the AI asks one more question, and nothing else is written but
    the turn. Otherwise `payload` is the fact drafted from `answers`, every answer the
    user gave. `answer` is this turn's answer; empty when the user asked for the fact
    without adding one.
    """

    question: GapQuestionRecord
    answer: str
    follow_up: str | None
    answers: str | None = None
    payload: dict[str, object] | None = None


def _current_question(question: GapQuestionRecord, turns: list[GapInterviewTurnRecord]) -> str:
    """What the user is asked now: the newest follow-up, or the opening question."""
    for turn in reversed(turns):
        if turn.follow_up is not None:
            return turn.follow_up
    return question.question


def _interview(
    question: GapQuestionRecord, turns: list[GapInterviewTurnRecord], answer: str
) -> list[dict[str, str]]:
    """Each turn as `{question, answer}`, with this turn's answer last when it has one."""
    asked = question.question
    interview: list[dict[str, str]] = []
    for turn in turns:
        interview.append({"question": asked, "answer": turn.answer})
        if turn.follow_up is not None:
            asked = turn.follow_up
    if answer:
        interview.append({"question": asked, "answer": answer})
    return interview


def _admitted_turn(
    command: DraftGapFactCommand, turns: list[GapInterviewTurnRecord]
) -> DraftGapFactCommand:
    """The command as this turn takes it, or `PreconditionFailed`.

    The first answer says something and follows the user's yes or partial; a later
    one may be empty only when it asks for the fact from the answers already given.
    """
    answer = command.answer.strip()
    if not turns:
        if command.experience is None:
            raise PreconditionFailed("the first answer follows whether the experience exists")
        if not answer:
            raise PreconditionFailed("the first answer must say something")
    elif not answer and not command.finish:
        raise PreconditionFailed("an answer must say something")
    return command.model_copy(
        update={
            "answer": answer,
            "turn": len(turns) + 1,
            "experience": command.experience if not turns else None,
        }
    )


def _analysis_source(
    tx: ReadTransaction,
    analyses: AnalysisContextSourceReader,
    actor: Actor,
    application_id: str,
    job_analysis_id: str,
) -> AnalysisContextSource:
    """The analysis, refused unless it is this Application's and the Application is live."""
    source = analyses.analysis_context_source(tx, job_analysis_id, actor.user_id)
    if source.application_id != application_id:
        raise LineageBroken(
            f"job analysis {job_analysis_id} does not belong to application {application_id}"
        )
    if source.deleted_at is not None:
        raise StateConflict(f"application is deleted: {application_id}")
    return source


def _canonical_tags(knowledge: Knowledge) -> list[str]:
    return sorted(
        {
            tag
            for fact in knowledge.facts.facts.values()
            if fact.status is FactStatus.CANONICAL
            for tag in fact.tags
        }
    )


def _examples(knowledge: Knowledge) -> list[dict[str, object]]:
    """A few canonical facts from the source a drafted fact is filed in, for shape."""
    picked: list[dict[str, object]] = []
    for fact in knowledge.facts.facts.values():
        if fact.status is not FactStatus.CANONICAL or fact.resume_style not in {"bullet", "item"}:
            continue
        try:
            if source_name_of(fact) != GAP_FACT_SOURCE:
                continue
        except ValueError:
            continue
        picked.append(
            {
                "meaning": fact.meaning,
                "renderings": dict(fact.renderings),
                "tags": list(fact.tags),
                "resume_style": fact.resume_style,
            }
        )
        if len(picked) == _EXAMPLE_COUNT:
            break
    return picked


class GapQuestionActivation:
    """What the two Operations write, in the runner's activation scope.

    Opens no scope of its own: the runner locked the Application and owns the
    transaction, so the questions, or the fact and the answer beside it, commit
    with the Operation's completion or not at all.
    """

    def __init__(
        self,
        store: GapQuestionStore,
        analyses: AnalysisContextSourceReader,
        facts: FactLifecycleService,
    ):
        self.store = store
        self.analyses = analyses
        self.facts = facts

    def verify_question_sources(
        self, tx: ReadTransaction, owner: Actor, command: AskGapQuestionsCommand
    ) -> None:
        _analysis_source(tx, self.analyses, owner, command.application_id, command.job_analysis_id)

    def verify_answer_sources(
        self, tx: ReadTransaction, owner: Actor, command: DraftGapFactCommand
    ) -> tuple[GapQuestionRecord, list[GapInterviewTurnRecord]]:
        """The question and its turns, refused once it has an outcome or a newer turn."""
        question = self.store.question(
            tx, command.application_id, owner.user_id, command.gap_question_id
        )
        _analysis_source(tx, self.analyses, owner, command.application_id, question.job_analysis_id)
        answers = self.store.answers(tx, command.application_id, owner.user_id, [question.id])
        if question.id in answers:
            raise StateConflict(f"gap question already has an outcome: {question.id}")
        turns = self.store.turns(tx, command.application_id, owner.user_id, [question.id]).get(
            question.id, []
        )
        if len(turns) != command.turn - 1:
            raise StateConflict(f"gap question {question.id} moved past turn {command.turn}")
        return question, turns

    def activate_questions(
        self,
        tx: WriteTransaction,
        owner: Actor,
        command: AskGapQuestionsCommand,
        prepared: PreparedGapQuestions,
        operation_id: str,
    ) -> list[str]:
        now = utc_now()
        records = [
            GapQuestionRecord(
                id=new_id(),
                application_id=command.application_id,
                job_analysis_id=prepared.job_analysis_id,
                operation_id=operation_id,
                ordinal=ordinal,
                requirement_id=requirement.requirement_id,
                requirement_text=requirement.text,
                importance=requirement.importance,
                coverage=requirement.coverage,
                language=prepared.language,
                question=question,
                created_at=now,
            )
            for ordinal, (requirement, question) in enumerate(prepared.questions, start=1)
        ]
        self.store.insert_questions(tx, command.application_id, owner.user_id, records)
        return [record.id for record in records]

    def activate_turn(
        self,
        tx: WriteTransaction,
        owner: Actor,
        command: DraftGapFactCommand,
        prepared: PreparedGapTurn,
        operation_id: str,
    ) -> str | None:
        """Record the turn, and the fact when one was drafted; its id, or None."""
        question, _turns = self.verify_answer_sources(tx, owner, command)
        if prepared.answer:
            self.store.record_turn(
                tx,
                command.application_id,
                owner.user_id,
                GapInterviewTurnRecord(
                    gap_question_id=question.id,
                    ordinal=command.turn,
                    experience=command.experience if command.turn == 1 else None,
                    answer=prepared.answer,
                    follow_up=prepared.follow_up,
                    operation_id=operation_id,
                    created_at=utc_now(),
                ),
            )
        if prepared.payload is None or prepared.answers is None:
            return None
        fact_id = new_id()
        self.facts.add_fact_in(
            tx,
            owner,
            GAP_FACT_SOURCE,
            {**prepared.payload, "fact_id": fact_id},
            reason=f"drafted from the answers to gap question {question.id}",
            application_id=command.application_id,
        )
        self.store.record_answer(
            tx,
            command.application_id,
            owner.user_id,
            GapAnswerRecord(
                gap_question_id=question.id,
                outcome="answered",
                answer=prepared.answers,
                fact_id=fact_id,
                operation_id=operation_id,
                created_at=utc_now(),
            ),
        )
        return fact_id


class GapQuestionService:
    """Queue-time checks, provider preparation, the read, and the skip command."""

    def __init__(
        self,
        *,
        transactions: TransactionManager,
        store: GapQuestionStore,
        analyses: AnalysisContextSourceReader,
        knowledge: AnalysisKnowledgeSource,
        ai_calls: AICallRunner,
        provider: AIProvider | None,
        activation: GapQuestionActivation,
    ):
        self.transactions = transactions
        self.store = store
        self.analyses = analyses
        self._knowledge = knowledge
        self.ai_calls = ai_calls
        self._provider = provider
        self.activation = activation

    @property
    def provider(self) -> AIProvider:
        if self._provider is None:
            raise ProviderNotConfigured("AI mode was requested but no provider is configured")
        return self._provider

    # Queue-time checks.

    def question_targets(
        self, actor: Actor, application_id: str, job_analysis_id: str
    ) -> list[Requirement]:
        """The requirements a new set would ask about; refused unless there are any.

        The analysis must be the Application's newest: the read shows the newest
        analysis's questions, so a set asked about an older one would be invisible.
        """
        with self.transactions.read() as tx:
            source = _analysis_source(tx, self.analyses, actor, application_id, job_analysis_id)
            latest = self.store.latest_analysis_id(tx, application_id, actor.user_id)
        if latest != job_analysis_id:
            raise StateConflict(
                f"a newer analysis exists: expected {job_analysis_id}, found {latest}"
            )
        targets = gap_requirements(source.analysis)
        if not targets:
            raise PreconditionFailed(
                "the analysis has no unsupported or partial requirement to ask about"
            )
        return targets

    def turn_source(
        self, actor: Actor, command: DraftGapFactCommand
    ) -> tuple[GapQuestionRecord, DraftGapFactCommand]:
        """The question an answer is for, and the command as its next turn.

        Refused once the question has an outcome, and unless the answer fits the turn
        it would take (`_admitted_turn`).
        """
        with self.transactions.read() as tx:
            question = self.store.question(
                tx, command.application_id, actor.user_id, command.gap_question_id
            )
            answers = self.store.answers(tx, command.application_id, actor.user_id, [question.id])
            turns = self.store.turns(tx, command.application_id, actor.user_id, [question.id]).get(
                question.id, []
            )
        if question.id in answers:
            raise StateConflict(f"gap question already has an outcome: {question.id}")
        return question, _admitted_turn(command, turns)

    # Preparation, outside every scope.

    def prepare_questions(
        self,
        actor: Actor,
        command: AskGapQuestionsCommand,
        *,
        operation_id: str,
        still_owned: Callable[[], bool] = lambda: True,
    ) -> PreparedGapQuestions:
        assert_external_io_allowed("gap question preparation")
        with self.transactions.read() as tx:
            source = _analysis_source(
                tx, self.analyses, actor, command.application_id, command.job_analysis_id
            )
        analysis: JobAnalysis = source.analysis
        targets = gap_requirements(analysis)
        if not targets:
            raise PreconditionFailed(
                "the analysis has no unsupported or partial requirement to ask about"
            )
        knowledge = load_knowledge(self._knowledge, actor)
        facts = knowledge.facts.facts
        context = GapQuestionsContext(
            language=analysis.language,
            track=analysis.track.value,
            requirements=[
                {
                    "requirement_id": requirement.requirement_id,
                    "text": requirement.text,
                    "importance": requirement.importance,
                    "coverage": requirement.coverage,
                    "shortfall_reason": requirement.shortfall_reason,
                    "known_facts": [
                        {"fact_id": fact_id, "meaning": facts[fact_id].meaning}
                        for fact_id in requirement.supporting_fact_ids
                        if fact_id in facts and facts[fact_id].status is FactStatus.CANONICAL
                    ],
                }
                for requirement in targets
            ],
        )
        recorded = self.ai_calls.run(
            operation_id,
            lambda: self.provider.propose_gap_questions(
                context, model=command.model, reasoning_effort=command.reasoning_effort
            ),
            knowledge_context_hash=knowledge.context_hash(),
            still_owned=still_owned,
        )
        asked: dict[str, str] = {}
        for proposed in recorded.proposal.questions:
            text = proposed.question.strip()
            if proposed.requirement_id in asked or not text or len(text) > QUESTION_MAX_CHARACTERS:
                continue
            asked[proposed.requirement_id] = text
        questions = tuple(
            (requirement, asked[requirement.requirement_id])
            for requirement in targets
            if requirement.requirement_id in asked
        )
        if not questions:
            raise ProviderInvalidOutput("the provider asked no usable question")
        return PreparedGapQuestions(
            job_analysis_id=command.job_analysis_id,
            language=analysis.language,
            questions=questions,
        )

    def prepare_turn(
        self,
        actor: Actor,
        command: DraftGapFactCommand,
        *,
        operation_id: str,
        still_owned: Callable[[], bool] = lambda: True,
    ) -> PreparedGapTurn:
        """Ask one follow-up question, or draft the fact from every answer.

        A follow-up is asked unless the user asked for the fact, this is the
        interview's last answer, or the provider says enough was said; a follow-up
        the provider leaves empty or overlong counts as enough.
        """
        assert_external_io_allowed("gap interview preparation")
        with self.transactions.read() as tx:
            question, turns = self.activation.verify_answer_sources(tx, actor, command)
            source = _analysis_source(
                tx, self.analyses, actor, command.application_id, question.job_analysis_id
            )
        command = _admitted_turn(command, turns)
        answer = command.answer
        interview = _interview(question, turns, answer)
        experience = turns[0].experience if turns else command.experience
        if experience is None:
            raise PreconditionFailed("the interview has no answer to whether the experience exists")
        track = source.analysis.track.value
        knowledge = load_knowledge(self._knowledge, actor)

        if not command.finish and len(interview) < GAP_INTERVIEW_MAX_ANSWERS:
            follow_up_context = GapFollowUpContext(
                language=question.language,
                track=track,
                requirement=question.requirement_text,
                coverage=question.coverage,
                experience=experience,
                interview=interview,
                answers_left=GAP_INTERVIEW_MAX_ANSWERS - len(interview),
            )
            followed = self.ai_calls.run(
                operation_id,
                lambda: self.provider.follow_up_gap_answer(
                    follow_up_context,
                    model=command.model,
                    reasoning_effort=command.reasoning_effort,
                ),
                knowledge_context_hash=knowledge.context_hash(),
                still_owned=still_owned,
            )
            follow_up = (followed.proposal.question or "").strip()
            if (
                not followed.proposal.enough
                and follow_up
                and len(follow_up) <= QUESTION_MAX_CHARACTERS
            ):
                return PreparedGapTurn(question=question, answer=answer, follow_up=follow_up)

        evidence = interview_answers([item["answer"] for item in interview])
        vocabulary = _canonical_tags(knowledge)
        context = FactFromAnswerContext(
            language=question.language,
            track=track,
            requirement=question.requirement_text,
            interview=interview,
            tag_vocabulary=vocabulary,
            examples=_examples(knowledge),
        )
        recorded = self.ai_calls.run(
            operation_id,
            lambda: self.provider.draft_fact_from_answer(
                context, model=command.model, reasoning_effort=command.reasoning_effort
            ),
            knowledge_context_hash=knowledge.context_hash(),
            still_owned=still_owned,
        )
        proposal = recorded.proposal
        meaning = proposal.meaning.strip()
        english = proposal.english.strip()
        hebrew = (proposal.hebrew or "").strip() or None
        wording = [meaning, english, *([hebrew] if hebrew else [])]
        problems, unsupported = fact_draft_problems(evidence, wording)
        if question.language == "he" and hebrew is None:
            problems.append("missing-rendering")
        if problems:
            raise FactDraftRejected(
                "the drafted fact says something the answers do not",
                reason=FactDraftReason(problems=problems, unsupported=unsupported),
            )
        renderings = {"en": english, **({"he": hebrew} if hebrew else {})}
        return PreparedGapTurn(
            question=question,
            answer=answer,
            follow_up=None,
            answers=evidence,
            payload={
                "meaning": meaning,
                "renderings": renderings,
                "tags": fact_tags(proposal.tags, vocabulary, track),
                "resume_style": proposal.resume_style,
                "effective_dates": None,
                "replaces": None,
            },
        )

    # The read and the skip.

    def read(self, actor: Actor, application_id: str) -> GapQuestionSetView:
        """The newest question set of the newest analysis, with each question's outcome."""
        with self.transactions.read() as tx:
            analysis_id = self.store.latest_analysis_id(tx, application_id, actor.user_id)
            questions = (
                self.store.latest_question_set(tx, application_id, actor.user_id, analysis_id)
                if analysis_id is not None
                else []
            )
            ids = [question.id for question in questions]
            answers = self.store.answers(tx, application_id, actor.user_id, ids)
            turns = self.store.turns(tx, application_id, actor.user_id, ids)
            drafts = self.store.draft_operations(tx, application_id, actor.user_id, ids)
            knowledge = load_knowledge(self._knowledge, actor, tx) if answers else None
        facts: dict[str, Fact] = knowledge.facts.facts if knowledge is not None else {}
        views = []
        for question in questions:
            outcome = answers.get(question.id)
            draft = drafts.get(question.id)
            live = draft is not None and draft.status in {
                OperationStatus.QUEUED,
                OperationStatus.RUNNING,
            }
            if outcome is not None:
                state = outcome.outcome
            elif live:
                state = "drafting"
            else:
                state = "open"
            interview = turns.get(question.id, [])
            views.append(
                GapQuestionView(
                    id=question.id,
                    ordinal=question.ordinal,
                    requirement_id=question.requirement_id,
                    requirement_text=question.requirement_text,
                    importance=question.importance,
                    coverage=question.coverage,
                    question=question.question,
                    current_question=_current_question(question, interview),
                    experience=interview[0].experience if interview else None,  # type: ignore[arg-type]
                    turns=[
                        GapInterviewTurnView(question=item["question"], answer=item["answer"])
                        for item in _interview(question, interview, "")
                    ],
                    answers_left=max(GAP_INTERVIEW_MAX_ANSWERS - len(interview), 0),
                    state=state,
                    answer=outcome.answer if outcome is not None else None,
                    fact=(
                        facts.get(outcome.fact_id)
                        if outcome is not None and outcome.fact_id is not None
                        else None
                    ),
                    draft_operation=as_operation_view(draft) if draft is not None else None,
                )
            )
        first = questions[0] if questions else None
        return GapQuestionSetView(
            application_id=application_id,
            job_analysis_id=analysis_id,
            operation_id=first.operation_id if first is not None else None,
            language=first.language if first is not None else None,
            asked_at=first.created_at if first is not None else None,
            questions=views,
        )

    def skip(self, actor: Actor, application_id: str, gap_question_id: str) -> GapQuestionSetView:
        """Record that the user declined to answer; final, like an answer."""
        with self.transactions.write() as tx:
            question = self.store.question(tx, application_id, actor.user_id, gap_question_id)
            _analysis_source(tx, self.analyses, actor, application_id, question.job_analysis_id)
            self.store.record_answer(
                tx,
                application_id,
                actor.user_id,
                GapAnswerRecord(
                    gap_question_id=question.id,
                    outcome="skipped",
                    answer=None,
                    fact_id=None,
                    operation_id=None,
                    created_at=utc_now(),
                ),
            )
        return self.read(actor, application_id)


__all__ = [
    "GapQuestionActivation",
    "GapQuestionService",
    "PreparedGapTurn",
    "PreparedGapQuestions",
]
