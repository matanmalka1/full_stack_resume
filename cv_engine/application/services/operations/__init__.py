"""Durable Operation submission, lifecycle, and execution handlers."""

from __future__ import annotations

from .failures import (
    FAILURE_CODE_BY_ERROR,
    failure_code_for,
    failure_reason_for,
    safe_failure_detail_for,
)
from .handlers import (
    AITaskHandler,
    AnalysisOperationHandler,
    DraftOperationHandler,
    GapFactOperationHandler,
    GapQuestionsOperationHandler,
    RegenerationOperationHandler,
    RenderOperationHandler,
    WritingReviewOperationHandler,
)
from .lifecycle import OperationLifecycleService
from .service import OperationSubmissionService

__all__ = [
    "FAILURE_CODE_BY_ERROR",
    "AITaskHandler",
    "AnalysisOperationHandler",
    "DraftOperationHandler",
    "GapFactOperationHandler",
    "GapQuestionsOperationHandler",
    "OperationLifecycleService",
    "OperationSubmissionService",
    "RegenerationOperationHandler",
    "RenderOperationHandler",
    "WritingReviewOperationHandler",
    "failure_code_for",
    "failure_reason_for",
    "safe_failure_detail_for",
]
