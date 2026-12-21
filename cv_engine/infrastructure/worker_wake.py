"""The local signal that wakes a dormant Operation worker.

A dormant worker sends the database nothing, so the API cannot reach it through one.
Both processes run on one machine over one application root, and a marker file there is
the whole signal: the API creates it after queueing work, the worker removes it.
"""

from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_FILE_NAME = "worker.wake"


class WorkerWakeFile:
    """A marker that is present while the worker has been asked to look for work.

    The order of steps is what keeps a signal from being lost: the sender commits its
    Operation before it creates the marker, and the worker removes the marker before it
    reads the queue. A marker the worker removes therefore always stands for work its
    next read can see.
    """

    def __init__(self, directory: Path):
        self._path = directory / _FILE_NAME

    def send(self) -> None:
        """Best effort: the work is already queued, so a failure must not refuse it.

        The dormant worker's hourly check still finds it.
        """
        try:
            self._path.touch()
        except OSError:
            logger.exception("the worker could not be signalled")

    def consume(self) -> bool:
        """Whether a signal arrived since the last call."""
        try:
            self._path.unlink()
        except FileNotFoundError:
            return False
        return True
