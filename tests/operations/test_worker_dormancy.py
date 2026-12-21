"""A worker with no work leaves the database alone, and a local signal brings it back.

architecture.md §10. The database suspends only while nothing queries it, so "no poll"
is asserted on the statements the engine actually sends.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from threading import Event, Thread
from time import monotonic

from fastapi.testclient import TestClient
from helpers import actor_of
from operations_support import (
    _Handler,
    _ingest_for_operation,
    _operation,
    _operation_for_runner,
    _runner,
    _stored_request,
)
from sqlalchemy import event

from cv_engine.api.app import create_app
from cv_engine.application.operation_runner import WorkerAlreadyRunning
from cv_engine.application.operations import OperationStatus, OperationType
from cv_engine.infrastructure.persistence.worker_lock import worker_exclusivity
from cv_engine.infrastructure.worker_wake import WorkerWakeFile
from cv_engine.runtime.composition import build_api_services
from cv_engine.runtime.execution import OperationWorker


def _wait_until(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = monotonic() + timeout
    while not condition():
        assert monotonic() < deadline, "the condition never held"
        Event().wait(0.01)


@contextmanager
def _statements(engine) -> Iterator[list[str]]:
    sent: list[str] = []

    def record(_connection, _cursor, statement, *_rest):
        sent.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield sent
    finally:
        event.remove(engine, "before_cursor_execute", record)


class _Host:
    """One worker on its own thread, with the dormant wait made visible."""

    def __init__(self, services, engine, **options):
        self.dormant = Event()
        self.maintained: list[bool] = []
        self.errors: list[BaseException] = []
        self.wake = WorkerWakeFile(services.paths.temp_root)
        self.worker = OperationWorker(
            _runner(services, {OperationType.ANALYZE_JOB: _Handler()}, runner_id="dormancy-worker"),
            exclusive=lambda: worker_exclusivity(engine),
            concurrency=1,
            poll_interval_seconds=0.01,
            slot_check_interval_seconds=0,
            maintenance=lambda: self.maintained.append(True),
            wake=self.wake.consume,
            **{"idle_after_seconds": 0.05, **options},
        )
        lie_dormant = self.worker._lie_dormant

        def visible(stop: Event) -> bool:
            self.dormant.set()
            try:
                return lie_dormant(stop)
            finally:
                self.dormant.clear()

        self.worker._lie_dormant = visible  # type: ignore[method-assign]
        self._stop = Event()
        self._thread = Thread(target=self._serve)

    def _serve(self) -> None:
        try:
            self.worker.serve(self._stop)
        except BaseException as error:
            self.errors.append(error)

    def __enter__(self) -> _Host:
        self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        # Never leave a worker behind: it would claim the next tests' Operations.
        self._stop.set()
        self._thread.join(timeout=5)
        assert not self._thread.is_alive()


def test_a_dormant_worker_sends_no_query_and_a_signal_wakes_it(services, database_engine) -> None:
    with _Host(services, database_engine, maintenance_interval_seconds=0) as host:
        assert host.dormant.wait(timeout=5)
        maintained = len(host.maintained)
        with _statements(database_engine) as sent:
            Event().wait(0.3)
        assert sent == []
        assert len(host.maintained) == maintained
        # The slot is free: a suspended database would have ended its session anyway.
        with worker_exclusivity(database_engine):
            pass

        operation = _operation_for_runner(services, "Woken Co")
        host.wake.send()

        _wait_until(lambda: _operation(services, operation.id).status is OperationStatus.SUCCEEDED)
        assert host.dormant.wait(timeout=5)
    assert host.errors == []


def test_a_lost_signal_is_made_up_for_by_the_periodic_check(services, database_engine) -> None:
    with _Host(services, database_engine, dormant_check_interval_seconds=0.3) as host:
        assert host.dormant.wait(timeout=5)
        first = _operation_for_runner(services, "Unsignalled Co")
        second = _operation_for_runner(services, "Unsignalled Too Co")

        # Both, though the check itself is a single look: finding work keeps it serving.
        for operation in (first, second):
            _wait_until(
                lambda operation=operation: (
                    _operation(services, operation.id).status is OperationStatus.SUCCEEDED
                )
            )
    assert host.errors == []


def test_a_signal_sent_while_serving_keeps_the_worker_serving(services, database_engine) -> None:
    with _Host(services, database_engine, idle_after_seconds=0.5) as host:
        for _ in range(8):
            host.wake.send()
            assert not host.dormant.wait(timeout=0.1)
        assert host.dormant.wait(timeout=5)
    assert host.errors == []


def test_a_woken_worker_is_refused_while_another_serves(services, database_engine) -> None:
    with _Host(services, database_engine) as host:
        assert host.dormant.wait(timeout=5)
        with worker_exclusivity(database_engine):
            host.wake.send()
            _wait_until(lambda: bool(host.errors))
    assert isinstance(host.errors[0], WorkerAlreadyRunning)


def test_queueing_and_retrying_signal_the_worker_after_the_commit(services, monkeypatch) -> None:
    ingested = _ingest_for_operation(services, "Signalled Co")
    cancelled = _operation_for_runner(services, "Retried Co")
    services.operation_lifecycle.cancel(actor_of(services), cancelled.id)
    claimed_on_signal = []

    def claim() -> None:
        # Another transaction: it sees the Operation only if the signal followed the commit.
        claimed_on_signal.append(services.operation_runner.claim_next())

    monkeypatch.setattr(services.operation_submissions, "_wake_worker", claim)
    monkeypatch.setattr(services.operation_lifecycle, "_wake_worker", claim)

    submitted = services.operation_submissions._enqueue(
        actor_of(services), _stored_request(ingested.application_id, "signal-submit")
    )
    retried = services.operation_lifecycle.retry(
        actor_of(services), cancelled.id, idempotency_key="signal-retry"
    )

    assert [operation and operation.id for operation in claimed_on_signal] == [
        submitted.id,
        retried.id,
    ]


def test_an_unwritable_marker_does_not_refuse_the_request(tmp_path) -> None:
    WorkerWakeFile(tmp_path / "missing").send()


def test_health_reaches_no_database(services, database_engine) -> None:
    """The uptime pinger calls it every ten minutes, which must not wake the database."""
    client = TestClient(create_app(build_api_services(services)), base_url="http://127.0.0.1:8765")
    with _statements(database_engine) as sent:
        assert client.get("/api/v1/health").status_code == 200
    assert sent == []
