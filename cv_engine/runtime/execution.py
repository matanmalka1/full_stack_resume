"""Where an Operation actually runs: the worker pool that hosts it.

The runner itself is `application/operation_runner.py`. This is the host it
runs inside, which is why the module is named for the role rather than for
Operations. Its siblings here are named the same way: composition, config,
application paths.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import AbstractContextManager
from threading import Event, Lock
from time import monotonic
from typing import Protocol

from ..application.operation_runner import OperationRunner, WorkerLockLost
from ..application.operations import InterruptedClaim, OperationStatus, PersistedOperation

logger = logging.getLogger("cv_engine.worker")


class WorkerSlot(Protocol):
    """Proof that this worker is still the only one."""

    def held(self) -> bool: ...


class OperationWorker:
    """Small in-process worker pool, hosted by ``python -m cv_engine.worker``."""

    def __init__(
        self,
        runner: OperationRunner,
        *,
        exclusive: Callable[[], AbstractContextManager[WorkerSlot]],
        concurrency: int = 2,
        poll_interval_seconds: float = 0.25,
        slot_check_interval_seconds: float = 5.0,
        maintenance: Callable[[], object] = lambda: None,
        maintenance_interval_seconds: float = 900.0,
        wake: Callable[[], bool] = lambda: False,
        idle_after_seconds: float = 60.0,
        dormant_check_interval_seconds: float = 3600.0,
    ):
        if concurrency < 1:
            raise ValueError("worker concurrency must be positive")
        self.runner = runner
        self._exclusive = exclusive
        self.concurrency = concurrency
        self.poll_interval_seconds = poll_interval_seconds
        self.slot_check_interval_seconds = slot_check_interval_seconds
        self.maintenance = maintenance
        self.maintenance_interval_seconds = maintenance_interval_seconds
        self._next_maintenance = monotonic()
        self._wake = wake
        self.idle_after_seconds = idle_after_seconds
        self.dormant_check_interval_seconds = dormant_check_interval_seconds
        self._active_ids: set[str] = set()
        #: Held when the worker stopped: no longer this runner's to finish.
        self._handed_back: set[str] = set()
        self._active_lock = Lock()

    def recover_startup(self) -> list[InterruptedClaim]:
        return self.runner.recover_previous_runner_claims()

    def run_once(self) -> PersistedOperation | None:
        claimed = self.runner.claim_next()
        if claimed is None:
            return None
        logger.info(
            "operation claimed id=%s type=%s",
            claimed.id,
            claimed.operation_type.value,
        )
        self.runner.record_event(
            "operation.claimed",
            "INFO",
            claimed,
            {"runner_id": self.runner.runner_id},
        )
        started = monotonic()
        with self._active_lock:
            self._active_ids.add(claimed.id)
        try:
            result = self.runner.run_claimed(claimed)
        except Exception as error:
            with self._active_lock:
                handed_back = claimed.id in self._handed_back
            if handed_back:
                # The lease is gone, so the run was refused its last write, as intended.
                logger.info("operation handed back before it finished id=%s", claimed.id)
                return None
            reference = self.runner.record_unexpected_failure(error, claimed)
            duration_ms = round((monotonic() - started) * 1000)
            logger.error(
                "operation crashed id=%s type=%s log=%s",
                claimed.id,
                claimed.operation_type.value,
                reference,
            )
            self.runner.record_event(
                "operation.crashed",
                "ERROR",
                claimed,
                {
                    "runner_id": self.runner.runner_id,
                    "duration_ms": duration_ms,
                    "error_code": "VALIDATION_EXECUTION_FAILED",
                    "technical_log_reference": reference,
                },
            )
            raise
        else:
            self._log_result(result, round((monotonic() - started) * 1000))
            return result
        finally:
            with self._active_lock:
                self._active_ids.discard(claimed.id)

    def _log_result(self, operation: PersistedOperation, duration_ms: int) -> None:
        failure_code = operation.failure_code.value if operation.failure_code is not None else None
        fields = {
            "runner_id": self.runner.runner_id,
            "duration_ms": duration_ms,
            "error_code": failure_code,
            "technical_log_reference": operation.technical_log_reference,
            "output_count": len(operation.outputs),
        }
        if operation.status is OperationStatus.FAILED:
            level = "ERROR"
            logger.error(
                "operation failed id=%s code=%s log=%s",
                operation.id,
                failure_code,
                operation.technical_log_reference,
            )
        elif operation.status is OperationStatus.CANCELLED:
            level = "WARNING"
            logger.warning("operation cancelled id=%s", operation.id)
        elif operation.status is OperationStatus.INTERRUPTED:
            level = "WARNING"
            logger.warning("operation interrupted id=%s", operation.id)
        else:
            level = "INFO"
            logger.info("operation completed id=%s duration_ms=%s", operation.id, duration_ms)
        self.runner.record_event(f"operation.{operation.status.value}", level, operation, fields)

    def serve(self, stop: Event) -> None:
        """Alternate between serving under the worker slot and lying dormant.

        Serving polls the database, so it lasts only while there is work and
        `idle_after_seconds` beyond it. Dormant, the worker sends the database nothing
        and lets it suspend: no poll, no slot check, no maintenance. A local signal
        ends that, or `dormant_check_interval_seconds` for one look at the queue in
        case a signal was lost.

        The slot is given up while dormant, because a suspended database ends the
        session that holds it anyway. Each return takes it again and recovers again, so
        a worker that ran in between and died is cleaned up after, and one that is
        still running refuses this one (`WorkerAlreadyRunning`).
        """
        linger = self.idle_after_seconds
        while not stop.is_set():
            with self._exclusive() as slot:
                self._serve(stop, slot, linger)
            if stop.is_set():
                return
            logger.info("worker dormant")
            signalled = self._lie_dormant(stop)
            linger = self.idle_after_seconds if signalled else 0.0

    def _lie_dormant(self, stop: Event) -> bool:
        """Wait without the database; True when a signal ended it."""
        check_at = monotonic() + self.dormant_check_interval_seconds
        while not stop.is_set() and monotonic() < check_at:
            if self._wake():
                return True
            stop.wait(self.poll_interval_seconds)
        return False

    def _serve(self, stop: Event, slot: WorkerSlot, linger: float) -> None:
        """Recover, then claim until `stop` is set or no work came for `linger` seconds.

        Recovery takes back every claimed Operation, so it runs only inside
        `exclusive`: a second worker is refused before it can touch the first one's
        work. The slot is re-checked while serving; losing it stops claiming, hands
        back held work, and raises `WorkerLockLost`. Until the loss is noticed, a second
        worker that starts can take over this one's Operations, but not corrupt them:
        every runner write, activation included, requires `lease_owner` to still be this
        runner, so interrupted work can no longer activate.
        """
        if monotonic() >= self._next_maintenance:
            self._maintain()
        self._record_interrupted("worker.recovered", self.recover_startup())
        futures: set[Future[PersistedOperation | None]] = set()
        slot_lost = False
        polled = False
        last_work = monotonic()
        next_slot_check = monotonic() + self.slot_check_interval_seconds
        with ThreadPoolExecutor(
            max_workers=self.concurrency, thread_name_prefix="operation-worker"
        ) as pool:
            while not stop.is_set():
                if monotonic() >= self._next_maintenance:
                    self._maintain()
                if monotonic() >= next_slot_check:
                    if not slot.held():
                        slot_lost = True
                        logger.error("worker lost its exclusive slot; stopping")
                        break
                    next_slot_check = monotonic() + self.slot_check_interval_seconds
                completed = {future for future in futures if future.done()}
                worked = [future.result() is not None for future in completed]
                futures -= completed
                with self._active_lock:
                    busy = bool(self._active_ids)
                # Consumed before the claims below, so what it announced is seen by them.
                if self._wake() or busy or any(worked):
                    last_work = monotonic()
                    linger = self.idle_after_seconds
                if polled and monotonic() - last_work >= linger:
                    # Claim nothing more, and leave once the last claims came back empty.
                    if not futures:
                        break
                else:
                    polled = True
                    while len(futures) < self.concurrency and not stop.is_set():
                        future = pool.submit(self.run_once)
                        futures.add(future)
                        # A completed None means the queue is empty; avoid spinning up
                        # the remaining slots until the next poll.
                        if future.done() and future.result() is None:
                            break
                stop.wait(self.poll_interval_seconds)
            with self._active_lock:
                self._handed_back |= self._active_ids
                held = bool(self._active_ids)
            if held:
                self._record_interrupted("worker.handed_back", self.runner.hand_back_claims())
        if slot_lost:
            raise WorkerLockLost("the worker lock session ended while the worker was running")

    def _maintain(self) -> None:
        self.maintenance()
        self._next_maintenance = monotonic() + self.maintenance_interval_seconds

    def _record_interrupted(self, event: str, interrupted: list[InterruptedClaim]) -> None:
        if not interrupted:
            return
        logger.warning(
            "interrupted operations %s",
            ",".join(f"{claim.operation_id}={claim.status.value}" for claim in interrupted),
        )
        self.runner.record_event(
            event,
            "WARNING",
            None,
            {
                "runner_id": self.runner.runner_id,
                "count": len(interrupted),
                "operation_ids": [claim.operation_id for claim in interrupted],
                "requeued_ids": [
                    claim.operation_id
                    for claim in interrupted
                    if claim.status is OperationStatus.QUEUED
                ],
            },
        )
