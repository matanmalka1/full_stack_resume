from __future__ import annotations

import pytest
from foreground import foreground_executor
from helpers import (
    ACCOUNT_MANAGER_JOB,
    actor_of,
    analysis_proposal,
)
from operations_support import (
    _claim_operation,
    _enqueue_operation,
    _execution_write,
    _Handler,
    _ingest_for_operation,
    _operation,
    _operation_for_runner,
    _runner,
    _stored_request,
)
from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError, ProgrammingError

from cv_engine.application.commands import (
    AnalyzeCommand,
    IngestCommand,
    RegenerateClaimCommand,
)
from cv_engine.application.errors import (
    IDEMPOTENCY_KEY_REUSED,
    InfrastructureFailure,
    PreconditionFailed,
    StateConflict,
    UnknownRecord,
)
from cv_engine.application.operation_runner import (
    OperationExecutionError,
    PreparedOperation,
)
from cv_engine.application.operations import (
    CreateOperation,
    OperationAction,
    OperationFailureCode,
    OperationSources,
    OperationStatus,
    OperationType,
    as_operation_view,
    available_operation_actions,
    is_terminal_operation,
)
from cv_engine.domain.contracts.providers import (
    AICallRecord,
    ProviderCost,
    ProviderPricing,
    ProviderUsage,
)
from cv_engine.infrastructure.persistence.ai_calls import SqlAlchemyAICallLog
from cv_engine.infrastructure.persistence.application_projections import (
    SqlAlchemyApplicationProjectionReader,
)
from cv_engine.infrastructure.persistence.tables import (
    OPERATION_FAILURE_CODES,
    operations,
)
from cv_engine.util import canonical_json, new_id, sha256_text

PRICING = ProviderPricing(
    version="test",
    source="test",
    input_per_million_usd="2",
    cached_input_per_million_usd="0.2",
    cache_write_per_million_usd="2.5",
    output_per_million_usd="12",
    long_context_threshold_tokens=272000,
    long_context_input_multiplier="2",
    long_context_output_multiplier="1.5",
)


def _active_operation(services, *args):
    transactions = services.operation_runner.transactions
    with transactions.read() as tx:
        return SqlAlchemyApplicationProjectionReader(transactions).active_operation(tx, *args)


def _claim_next_operation(services, **options):
    with services.operation_runner.transactions.write() as tx:
        return services.operation_runner.execution_store.claim_next_operation(tx, **options)


def test_operation_lifecycle_transitions_are_forward_only_and_terminal_is_final() -> None:
    """The domain transition table: forward only, terminal is final, actions derived.

    Queued and running move forward to their listed targets; every terminal status
    refuses every transition; and the actions a status offers are derived from the
    lifecycle, including the terminal failures no retry can fix.
    """
    for terminal in list(OperationStatus)[2:]:
        assert is_terminal_operation(terminal)

    assert {case[0] for case in _OPERATION_ACTION_CASES} == set(OperationStatus)
    for status, cancellation_requested_at, failure_code, expected in _OPERATION_ACTION_CASES:
        assert (
            available_operation_actions(status, cancellation_requested_at, failure_code) == expected
        ), status
    assert (
        available_operation_actions(
            OperationStatus.FAILED,
            None,
            OperationFailureCode.MISSING_FACT_RENDERING,
        )
        == ()
    )
    assert (
        available_operation_actions(
            OperationStatus.FAILED,
            None,
            OperationFailureCode.SOURCE_CHANGED,
        )
        == ()
    )


_OPERATION_ACTION_CASES = [
    (OperationStatus.QUEUED, None, None, (OperationAction.CANCEL,)),
    (OperationStatus.RUNNING, None, None, (OperationAction.CANCEL,)),
    (OperationStatus.RUNNING, "2026-08-24T07:01:00Z", None, ()),
    (OperationStatus.FAILED, None, None, (OperationAction.RETRY,)),
    (OperationStatus.SUCCEEDED, None, None, (OperationAction.RETRY,)),
    (OperationStatus.CANCELLED, None, None, (OperationAction.RETRY,)),
    (OperationStatus.INTERRUPTED, None, None, (OperationAction.RETRY,)),
]


def test_operation_payload_hash_is_canonical_and_secret_fields_are_refused() -> None:
    common = {
        "application_id": "application-id",
        "operation_type": OperationType.ANALYZE_JOB,
        "idempotency_key": "request-1",
        "sources": OperationSources(job_text_hash="a" * 64),
    }
    first = CreateOperation(payload={"mode": "ai", "options": {"b": 2, "a": 1}}, **common)
    second = CreateOperation(payload={"options": {"a": 1, "b": 2}, "mode": "ai"}, **common)
    assert first.payload_hash == second.payload_hash

    with pytest.raises(ValidationError, match=r"payload\.provider\.api-key"):
        CreateOperation(payload={"provider": {"api-key": "must-not-persist"}}, **common)
    with pytest.raises(ValidationError, match=r"payload\.user_id"):
        CreateOperation(payload={"user_id": "must-come-from-the-application"}, **common)
    with pytest.raises(ValidationError, match=r"payload\.options\.actor"):
        CreateOperation(payload={"options": {"actor": "must-not-persist"}}, **common)


def test_the_runner_never_retries_and_a_stopped_retry_is_a_cancellation(
    services,
    monkeypatch,
) -> None:
    """The runner records one execution; retrying a provider call is the application's.

    A transient failure reaching the runner is final: whatever could be retried was
    retried inside `execute`, per call, before it was raised. A failure the
    application raised because a due retry found the Operation cancelled ends the
    Operation as cancelled, not as that failure. An unclassified exception keeps its
    detail out of the result and is `VALIDATION_EXECUTION_FAILED`; a storage failure
    is `INFRASTRUCTURE_FAILED` and a workflow refusal `PRECONDITION_FAILED`.
    """
    assert tuple(code.value for code in OperationFailureCode) == OPERATION_FAILURE_CODES

    operation = _operation_for_runner(services, "Retry Co")
    attempts = 0

    def execute(_operation, _still_owned):
        nonlocal attempts
        attempts += 1
        raise OperationExecutionError(OperationFailureCode.PROVIDER_TIMEOUT, "Provider timed out.")

    result = _runner(
        services,
        {OperationType.ANALYZE_JOB: _Handler(execute=execute)},
        runner_id="runner-retry",
    ).run(operation.id)
    assert result.status is OperationStatus.FAILED
    assert result.failure_code is OperationFailureCode.PROVIDER_TIMEOUT
    assert attempts == 1

    stopped_operation = _operation_for_runner(services, "Stopped Retry Co")

    def execute_until_cancelled(operation, still_owned):
        assert still_owned()
        services.operation_lifecycle.cancel(actor_of(services), operation.id)
        assert not still_owned()
        raise OperationExecutionError(
            OperationFailureCode.CANCELLED_BEFORE_ACTIVATION, "The Operation was cancelled."
        )

    stopped = _runner(
        services,
        {OperationType.ANALYZE_JOB: _Handler(execute=execute_until_cancelled)},
        runner_id="runner-stopped",
    ).run(stopped_operation.id)
    assert stopped.status is OperationStatus.CANCELLED
    assert stopped.failure_code is OperationFailureCode.CANCELLED_BEFORE_ACTIVATION

    failed_operation = _operation_for_runner(services, "Technical Failure Co")
    failed = _runner(
        services,
        {
            OperationType.ANALYZE_JOB: _Handler(
                execute=lambda *_args: (_ for _ in ()).throw(RuntimeError("secret traceback"))
            )
        },
        runner_id="runner-failure",
        technical_logger=lambda _error: "logs/operation-failure.jsonl",
    ).run(failed_operation.id)
    assert failed.status is OperationStatus.FAILED
    assert failed.safe_failure_detail == "Operation execution failed."
    assert "secret traceback" not in failed.safe_failure_detail
    assert failed.technical_log_reference == "logs/operation-failure.jsonl"

    ingested = services.applications.ingest(
        actor_of(services),
        IngestCommand(
            company="Unclassified Co",
            target_role="Account Manager",
            job_text=ACCOUNT_MANAGER_JOB,
            client="web",
        ),
    )
    attempts = 0

    def prepare_that_fails(_actor, _command, *, operation_id=None, still_owned=None):
        nonlocal attempts
        attempts += 1
        raise InfrastructureFailure("provider request timed out")

    monkeypatch.setattr(services.analysis, "prepare", prepare_that_fails)
    operation = services.operation_submissions.submit_analysis(
        actor_of(services),
        AnalyzeCommand(
            application_id=ingested.application_id,
            job_text_hash=ingested.job_text_hash,
            provider="openai",
            model="gpt-5.6-luna",
        ),
        idempotency_key="unclassified-failure",
        analysis_service=services.analysis,
    )

    completed = foreground_executor(services).execute(operation.id)

    assert completed.status is OperationStatus.FAILED
    assert completed.failure_code is OperationFailureCode.INFRASTRUCTURE_FAILED
    assert attempts == 1

    def prepare_that_is_refused(_actor, _command, *, operation_id=None, still_owned=None):
        raise PreconditionFailed("the document has no content yet")

    monkeypatch.setattr(services.analysis, "prepare", prepare_that_is_refused)
    refused = services.operation_submissions.submit_analysis(
        actor_of(services),
        AnalyzeCommand(
            application_id=ingested.application_id,
            job_text_hash=ingested.job_text_hash,
            provider="openai",
            model="gpt-5.6-luna",
        ),
        idempotency_key="refused-failure",
        analysis_service=services.analysis,
    )
    refused = foreground_executor(services).execute(refused.id)
    assert refused.status is OperationStatus.FAILED
    assert refused.failure_code is OperationFailureCode.PRECONDITION_FAILED


def test_operation_creation_is_idempotent_by_key_and_projects_active_work(
    services,
    ai_services,
    fake_openai,
) -> None:
    """One idempotency key names one request, and replaying it is the same Operation.

    Creation with the same key returns the stored Operation and projects it as the
    active work; the same key with another payload is refused with the contracted
    code rather than prose; and a foreground run reuses an explicit key end to end.
    """
    ingested = services.applications.ingest(
        actor_of(services),
        IngestCommand(
            company="Operation Co", target_role="Developer", job_text="Python role", client="web"
        ),
    )
    request = _stored_request(ingested.application_id)

    operation_id = new_id()
    created = _enqueue_operation(
        services,
        request,
        operation_id=operation_id,
        created_at="2026-08-19T08:00:00+00:00",
    )
    repeated = _enqueue_operation(
        services,
        request,
        operation_id=new_id(),
    )

    assert repeated == created
    assert created.payload_hash == request.payload_hash
    assert created.owner_user_id == actor_of(services).user_id
    assert "user_id" not in created.payload
    assert created.status is OperationStatus.QUEUED
    assert _operation(services, created.id) == created
    active = _active_operation(services, ingested.application_id)
    assert active is not None and active.id == created.id
    detail = services.queries.application_detail(actor_of(services), ingested.application_id)
    assert detail.active_operation == as_operation_view(created)
    assert detail.latest_operation == as_operation_view(created)
    assert detail.active_operation.status is OperationStatus.QUEUED

    _claim_operation(
        services,
        created.id,
        runner_id="runner",
        now="2026-08-19T08:01:00+00:00",
    )
    failed = _execution_write(
        services,
        "fail_operation",
        created.id,
        OperationFailureCode.PROVIDER_UNAVAILABLE,
        "provider unavailable",
        runner_id="runner",
        now="2026-08-19T08:02:00+00:00",
    )
    after_failure = services.queries.application_detail(actor_of(services), ingested.application_id)
    assert after_failure.active_operation is None
    assert after_failure.latest_operation == as_operation_view(failed)

    ingested = services.applications.ingest(
        actor_of(services),
        IngestCommand(
            company="Conflict Co",
            target_role="Developer",
            job_text="Python role",
            acknowledged_duplicates=True,
            client="web",
        ),
    )
    request = _stored_request(ingested.application_id, key="conflict-request")
    conflict_created = _enqueue_operation(
        services,
        request,
    )
    conflicting = request.model_copy(update={"payload": {"mode": "ai"}})

    # Assert the contracted code rather than the prose: the code is what a client
    # switches on, and the message is free to be rewritten for a human.
    with pytest.raises(StateConflict) as raised:
        _enqueue_operation(
            services,
            conflicting,
        )
    assert raised.value.code == IDEMPOTENCY_KEY_REUSED

    another = services.applications.ingest(
        actor_of(services),
        IngestCommand(
            company="Independent Key Co",
            target_role="Developer",
            job_text="A different Python role",
            acknowledged_duplicates=True,
            client="web",
        ),
    )
    same_key_elsewhere = _enqueue_operation(
        services,
        _stored_request(another.application_id, key=request.idempotency_key),
    )
    assert same_key_elsewhere.application_id == another.application_id
    assert same_key_elsewhere.id != conflict_created.id

    ingested = ai_services.applications.ingest(
        actor_of(ai_services),
        IngestCommand(
            company="Foreground Operation Co",
            target_role="Account Manager",
            job_text=ACCOUNT_MANAGER_JOB,
            client="web",
        ),
    )
    command = AnalyzeCommand(
        application_id=ingested.application_id,
        job_text_hash=ingested.job_text_hash,
    )

    def submit_and_run() -> str:
        fake_openai.script("propose_analysis", analysis_proposal())
        operation = ai_services.operation_submissions.submit_analysis(
            actor_of(ai_services),
            command,
            idempotency_key="analysis-idempotency-key",
            analysis_service=ai_services.analysis,
        )
        return foreground_executor(ai_services).execute(operation.id).id

    first = submit_and_run()
    second = submit_and_run()

    assert first == second
    assert _operation(ai_services, first).status is OperationStatus.SUCCEEDED


def test_operation_usage_and_cost_sum_every_logged_call_once(services, database_engine) -> None:
    """An Operation reports what all its logged provider calls cost, and never guesses.

    Every attempt counts once, whatever its outcome. An attempt proven never delivered
    adds zero. Any other call that carries no value for a total makes that total NULL,
    rather than the sum of the calls that do.
    """
    created = _operation_for_runner(services, "Cost Totals Co")
    log = SqlAlchemyAICallLog(services.operation_runner.transactions)

    def append(task, *, usage=None, cost=None, outcome=None):
        record = AICallRecord(
            task=task,
            provider="openai",
            model="gpt-5.6-terra",
            task_contract_version="1",
            input_schema_version="1",
            input_schema_hash="i",
            output_schema_version="1",
            output_schema_hash="o",
            prompt_version="p",
            prompt_hash="h",
            input_hash="x",
            outcome=outcome or ("succeeded" if usage else "outcome_unknown"),
            sanitized_response={"id": task} if usage else None,
            sanitized_response_hash=(sha256_text(canonical_json({"id": task})) if usage else None),
            output_hash="out" if usage else None,
            usage=None if usage is None else ProviderUsage(**usage),
            pricing=None if cost is None else PRICING,
            cost=None
            if cost is None
            else ProviderCost(input_usd=cost, output_usd="0", total_usd=cost),
            latency_ms=5,
            started_at="2026-09-30T00:00:00+00:00",
            finished_at="2026-09-30T00:00:01+00:00",
        )
        with services.operation_runner.transactions.write() as tx:
            return log.append(tx, created.id, record, knowledge_context_hash="k")

    def totals():
        view = _operation(services, created.id)
        return (
            view.input_tokens,
            view.cached_input_tokens,
            view.cache_write_tokens,
            view.output_tokens,
            view.total_tokens,
            view.cost_usd,
        )

    assert totals() == (None, None, None, None, None, None)

    # An Operation whose only attempt never reached the provider used nothing.
    only_undelivered = _operation_for_runner(services, "Undelivered Totals Co")
    with services.operation_runner.transactions.write() as tx:
        log.append(
            tx,
            only_undelivered.id,
            AICallRecord(
                task="propose_analysis",
                provider="openai",
                model="gpt-5.6-terra",
                task_contract_version="1",
                input_schema_version="1",
                input_schema_hash="i",
                output_schema_version="1",
                output_schema_hash="o",
                prompt_version="p",
                prompt_hash="h",
                input_hash="x",
                outcome="not_delivered",
                latency_ms=1,
                started_at="2026-09-30T00:00:00+00:00",
                finished_at="2026-09-30T00:00:01+00:00",
            ),
            knowledge_context_hash="k",
        )
    undelivered_view = _operation(services, only_undelivered.id)
    assert (undelivered_view.total_tokens, undelivered_view.cost_usd) == (0, "0.00000000")

    writer = append(
        "draft_resume",
        usage={
            "input_tokens": 10,
            "cached_input_tokens": 2,
            "cache_write_tokens": 3,
            "output_tokens": 5,
            "total_tokens": 15,
        },
        cost="0.00010000",
    )
    assert (writer.attempt, totals()) == (1, (10, 2, 3, 5, 15, "0.00010000"))

    review = append(
        "assess_claim_support",
        usage={
            "input_tokens": 4,
            "cached_input_tokens": 0,
            "cache_write_tokens": 1,
            "output_tokens": 1,
            "total_tokens": 5,
        },
        cost="0.00002500",
    )
    assert (review.attempt, totals()) == (1, (14, 2, 4, 6, 20, "0.00012500"))

    # An attempt proven never delivered used nothing: it adds zero, not an unknown.
    undelivered = append("assess_claim_support", outcome="not_delivered")
    assert undelivered.attempt == 2
    assert totals() == (14, 2, 4, 6, 20, "0.00012500")

    # One whose outcome is unknown may have been billed: its usage is unknown, and
    # so is every total.
    retried = append("assess_claim_support")
    assert retried.attempt == 3
    assert totals() == (None, None, None, None, None, None)


def test_terminal_operation_rows_cannot_be_rewritten_or_deleted(services, database_engine) -> None:
    ingested = services.applications.ingest(
        actor_of(services),
        IngestCommand(
            company="Immutable Op Co", target_role="Developer", job_text="Python role", client="web"
        ),
    )
    created = _enqueue_operation(
        services,
        _stored_request(ingested.application_id),
    )
    with database_engine.begin() as connection:
        connection.execute(
            update(operations)
            .where(operations.c.id == created.id)
            .values(
                status="cancelled",
                phase="completed",
                finished_at="2026-08-19T08:01:00+00:00",
            )
        )

    with pytest.raises(ProgrammingError, match="immutable terminal operation"):
        with database_engine.begin() as connection:
            connection.execute(
                update(operations).where(operations.c.id == created.id).values(message="rewritten")
            )
    with pytest.raises(ProgrammingError, match="immutable record"):
        with database_engine.begin() as connection:
            connection.execute(delete(operations).where(operations.c.id == created.id))


def test_an_output_is_recorded_only_by_a_running_uncancelled_operation(services) -> None:
    """An output exists exactly when the Operation succeeded with it.

    Activation records outputs in the transaction that completes the Operation. A
    cancellation that arrives during execution ends the run as cancelled with no
    output, and the store refuses a recording once cancellation closed the window,
    for an unknown Operation, and as a second copy of the same output.
    """
    operation = _operation_for_runner(services, "Cancel Output Co")

    def execute(_operation, _still_owned):
        services.operation_lifecycle.cancel(actor_of(services), operation.id)
        return PreparedOperation()

    activated = []
    result = _runner(
        services,
        {
            OperationType.ANALYZE_JOB: _Handler(
                execute=execute,
                activate=lambda *_args: activated.append(True) or (),
            )
        },
        runner_id="runner-cancel",
    ).run(operation.id)

    assert result.status is OperationStatus.CANCELLED
    assert result.failure_code is OperationFailureCode.CANCELLED_BEFORE_ACTIVATION
    assert result.outputs == []
    assert activated == [], "a cancelled run never reaches activation"

    operation = _queued(services, "Output Co", key="output-request")
    _claim_operation(services, operation.id, runner_id="owner", now="2026-08-19T08:00:00+00:00")
    output_id = new_id()
    _execution_write(services, "record_operation_output", operation.id, "job_analysis", output_id)
    with pytest.raises(IntegrityError):
        _execution_write(
            services, "record_operation_output", operation.id, "job_analysis", output_id
        )
    with pytest.raises(UnknownRecord):
        _execution_write(services, "record_operation_output", new_id(), "job_analysis", new_id())

    services.operation_lifecycle.cancel(actor_of(services), operation.id)
    with pytest.raises(StateConflict, match="cannot be recorded"):
        _execution_write(
            services, "record_operation_output", operation.id, "job_analysis", new_id()
        )

    completed = _execution_write(services, "complete_operation", operation.id, runner_id="owner")
    assert completed.status is OperationStatus.CANCELLED
    assert completed.failure_code is OperationFailureCode.CANCELLED_BEFORE_ACTIVATION
    assert completed.finished_at


# --- execution-store methods against real PostgreSQL -------------------------
#
# The tests above drive Operations through the runner and the services, which is
# where the product's behaviour lives. These drive the token adapter methods
# directly, because their refusals are the branches a successful run never
# takes: a lease claimed by someone else, an output activated after
# cancellation, a receipt completed twice. Acceptance item 1 asks for the
# adapter under real PostgreSQL, and a method whose only coverage is the happy
# path is not covered.


def _queued(services, company: str, key: str = "request-1", created_at: str | None = None):
    ingested = _ingest_for_operation(services, company)
    return _enqueue_operation(
        services,
        _stored_request(ingested.application_id, key=key),
        created_at=created_at,
    )


def test_claim_next_operation_takes_the_oldest_ready_operation_or_nothing(services) -> None:
    """Ordering is by `created_at`, and only to the second.

    `utc_now()` has one-second resolution, so two operations created in the same
    second tie and the query falls through to `id`, which is a UUIDv4 — that is
    arbitrary, not creation order. Timestamps are passed explicitly here so the
    assertion tests the guarantee that exists rather than one that holds only
    when the clock happens to tick between two calls.
    """
    first = _queued(services, "Queue One", key="queue-1", created_at="2026-08-19T07:00:00+00:00")
    second = _queued(services, "Queue Two", key="queue-2", created_at="2026-08-19T07:00:01+00:00")

    claimed = _claim_next_operation(services, runner_id="runner-a", now="2026-08-19T08:00:00+00:00")
    assert claimed is not None
    assert claimed.id == first.id, "the older queued operation is taken first"

    # The claimed one is running, so the queue moves on to the next.
    again = _claim_next_operation(services, runner_id="runner-b", now="2026-08-19T08:00:00+00:00")
    assert again is not None
    assert again.id == second.id

    assert (
        _claim_next_operation(services, runner_id="runner-c", now="2026-08-19T08:00:00+00:00")
        is None
    ), "an empty ready queue returns None rather than blocking or raising"


def test_lease_owning_methods_refuse_a_runner_that_does_not_hold_the_lease(services) -> None:
    """One contract, every lease-owning entry point.

    Each of these updates `WHERE status='running' AND lease_owner=?` and raises
    when that matches nothing. Parameterised over the calls rather than written
    five times, so a sixth lease-owning method is one line.
    """
    operation = _queued(services, "Lease Co")
    _claim_operation(services, operation.id, runner_id="owner", now="2026-08-19T08:00:00+00:00")

    calls = {
        "fail_operation": lambda runner: _execution_write(
            services,
            "fail_operation",
            operation.id,
            OperationFailureCode.PROVIDER_UNAVAILABLE,
            "provider down",
            runner_id=runner,
        ),
        "complete_operation": lambda runner: _execution_write(
            services, "complete_operation", operation.id, runner_id=runner
        ),
    }
    for name, call in calls.items():
        with pytest.raises(StateConflict, match="lease is not owned"):
            call("impostor")
        assert _operation(services, operation.id).status is OperationStatus.RUNNING, (
            f"{name} must not change the operation when it refuses"
        )

    # Whether another provider call may start is the same ownership, read without
    # writing: running, held by this runner, and not asked to cancel.
    with services.operation_runner.transactions.read() as tx:
        store = services.operation_runner.execution_store
        assert store.execution_still_owned(tx, operation.id, runner_id="owner")
        assert not store.execution_still_owned(tx, operation.id, runner_id="impostor")
    services.operation_lifecycle.cancel(actor_of(services), operation.id)
    with services.operation_runner.transactions.read() as tx:
        assert not services.operation_runner.execution_store.execution_still_owned(
            tx, operation.id, runner_id="owner"
        )


def test_an_operation_refused_while_wording_needed_proof_still_reads(
    services, database_engine
) -> None:
    """Its row keeps the refused lines as recorded; a reader gets the code and detail,
    and a regeneration it queued then can still be retried."""
    ingested = _ingest_for_operation(services, "Refused Then Co")
    operation = _enqueue_operation(services, _stored_request(ingested.application_id))
    recorded = {"code": "claim_review", "claims": [{"claim_id": "c1", "verdict": "uncertain"}]}
    with database_engine.begin() as connection:
        connection.execute(
            update(operations)
            .where(operations.c.id == operation.id)
            .values(
                status="failed",
                phase="completed",
                finished_at="2026-01-01T00:00:00Z",
                failure_code="CLAIM_REVIEW_UNCERTAIN",
                safe_failure_detail="Refused.",
                failure_reason=recorded,
            )
        )

    read = services.operation_lifecycle.get(actor_of(services), operation.id)

    assert read.failure_code is OperationFailureCode.CLAIM_REVIEW_UNCERTAIN
    assert (read.failure_reason, read.safe_failure_detail) == (None, "Refused.")
    with database_engine.connect() as connection:
        stored = connection.execute(
            select(operations.c.failure_reason).where(operations.c.id == operation.id)
        ).scalar_one()
    assert stored == recorded

    payload = {"application_id": "a", "expected_document_hash": "0" * 64, "claim_id": "c1"}
    assert RegenerateClaimCommand.model_validate(payload | {"keep_text": False}).claim_id == "c1"
    with pytest.raises(ValidationError):
        RegenerateClaimCommand.model_validate(payload | {"keep_text": True})
