"""Pure Application state and action-policy projection (state-and-use-cases.md §4–§9).

The query service captures one consistent read - the Application with its job text,
its analyses, the CV document, the Operations, and the Knowledge the basis is computed
from. This module interprets it once: the basis feeds the states, the states feed the
actions, and nothing here writes.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..domain.analysis.document_coverage import requirements_missing_from_document
from ..domain.contracts.analysis import JobAnalysis
from ..domain.contracts.document import CVDocument
from ..domain.document import (
    ContentCheck,
    PreparationState,
    basis,
    content_check,
    current_approved_at,
    preparation_state,
)
from ..domain.gap_questions import gap_requirements
from ..domain.knowledge import Knowledge
from .operations import OperationType, OperationView
from .queries import ApplicationStateView, BlockedActionView, WarningView

PREPARATION_ACTIONS = (
    "analyze",
    "edit_matching_configuration",
    "ask_gap_questions",
    "build_from_analysis",
    "create_draft",
    "edit",
    "regenerate_section",
    "regenerate_claim",
    "review_writing",
    "check",
    "approve",
    "render",
    "download_pdf",
)

#: Commands that change the document. While an Operation that mutates the document
#: is queued or running, none of them is offered (§9).
DOCUMENT_MUTATING_ACTIONS = frozenset(
    {
        "build_from_analysis",
        "create_draft",
        "edit",
        "regenerate_section",
        "regenerate_claim",
        "check",
        "approve",
        "render",
    }
)

#: Commands that act on existing content, offered only while the document has it (§9).
CONTENT_ACTIONS = frozenset({"edit", "regenerate_section", "regenerate_claim", "review_writing"})

#: Operations that carry `expected_document_hash` and write the document (§11).
DOCUMENT_OPERATION_TYPES = frozenset(
    {
        OperationType.CREATE_DRAFT,
        OperationType.REGENERATE_SECTION,
        OperationType.REGENERATE_CLAIM,
        OperationType.RENDER_DOCUMENT,
    }
)


@dataclass(frozen=True)
class ProjectionContext:
    application: dict[str, Any]
    #: The Application's current job text.
    job_text_hash: str
    #: Every analysis of the Application, oldest first.
    analyses: tuple[dict[str, Any], ...]
    document: CVDocument | None
    knowledge: Knowledge
    active_operation: OperationView | None = None
    latest_operation: OperationView | None = None
    matching_context_operation_active: bool = False


def current_render_error(document: CVDocument | None) -> dict[str, Any] | None:
    """The stored render failure, only while the document is the one that failed (§9).

    A render records the hash it failed against inside the error; once the document
    changes, the failure describes content that no longer exists and is not shown.
    """
    if document is None or document.last_render_error is None:
        return None
    error = document.last_render_error
    if error.get("document_hash") not in {None, document.document_hash}:
        return None
    return error


def _analysis_job_text(context: ProjectionContext, analysis_id: str) -> str | None:
    return next(
        (row["job_text_hash"] for row in context.analyses if row["id"] == analysis_id), None
    )


def _pinned_analysis(context: ProjectionContext, analysis_id: str) -> JobAnalysis | None:
    return next((row.get("analysis") for row in context.analyses if row["id"] == analysis_id), None)


def _requirement_not_in_document(
    context: ProjectionContext, document: CVDocument
) -> WarningView | None:
    """One warning for every covered mandatory requirement the written CV dropped.

    Aggregated rather than one per requirement: clients list warnings by code - the
    preparation alerts key a callout by it and the board counts titles - so N copies
    of one code would print the same title N times. The references name the first
    requirement and one of its supporting facts; the message lists them all.
    """
    analysis = _pinned_analysis(context, document.analysis_id)
    if analysis is None or document.content is None:
        return None
    missing = requirements_missing_from_document(analysis, document.content)
    if not missing:
        return None
    first = missing[0]
    listed = "; ".join(requirement.text for requirement in missing)
    return WarningView(
        code="REQUIREMENT_NOT_IN_DOCUMENT",
        message=(
            f"{len(missing)} mandatory requirement(s) the analysis covered are not "
            f"evidenced by any fact the document cites: {listed}"
        ),
        entity_references={
            "document_id": document.id,
            "job_analysis_id": document.analysis_id,
            "requirement_id": first.requirement_id,
            "fact_id": first.supporting_fact_ids[0],
            "requirement_count": str(len(missing)),
        },
    )


def derive_warnings(context: ProjectionContext) -> list[WarningView]:
    warnings: list[WarningView] = []
    document = context.document
    knowledge = context.knowledge
    latest = context.analyses[-1] if context.analyses else None
    if document is not None:
        on_older = (latest is not None and latest["id"] != document.analysis_id) or (
            _analysis_job_text(context, document.analysis_id) != context.job_text_hash
        )
        if on_older:
            warnings.append(
                WarningView(
                    code="DOCUMENT_ON_OLDER_ANALYSIS",
                    message="The document was built on an older analysis or job text.",
                    entity_references={
                        "document_id": document.id,
                        "job_analysis_id": document.analysis_id,
                    },
                )
            )
        else:
            # On an older analysis the warning above already says the reading moved;
            # comparing against it would judge the CV by requirements it no longer serves.
            missing = _requirement_not_in_document(context, document)
            if missing is not None:
                warnings.append(missing)
        if document.built_with.profile_version != knowledge.profiles.version:
            warnings.append(
                WarningView(
                    code="PROFILE_CHANGED",
                    message="The document was built with an older Profile version.",
                    entity_references={"document_id": document.id},
                )
            )
    return warnings


def derive_actions(
    context: ProjectionContext,
    preparation: PreparationState,
    check: ContentCheck,
) -> tuple[list[str], list[BlockedActionView], str | None]:
    """§9: the actions the stage allows, split into available and blocked.

    An action the stage does not allow yet appears in neither list: the stage already
    says why. `blocked_actions` holds only an action the stage allows and a blocker
    withholds, with that blocker's code - live work or a failed check.
    """
    document = context.document
    if context.application.get("deleted_at") is not None:
        return [], [], None
    active = context.active_operation
    analyze_active = active is not None and active.operation_type is OperationType.ANALYZE_JOB
    document_operation_active = (
        active is not None and active.operation_type in DOCUMENT_OPERATION_TYPES
    )
    job_text_analysed = any(
        row["job_text_hash"] == context.job_text_hash for row in context.analyses
    )

    allowed: set[str] = set()
    if not job_text_analysed:
        allowed.add("analyze")
    if context.analyses:
        allowed.add("edit_matching_configuration")
        newest = context.analyses[-1].get("analysis")
        if newest is not None and gap_requirements(newest):
            allowed.add("ask_gap_questions")
    if document is not None:
        has_content = document.content is not None
        latest = context.analyses[-1] if context.analyses else None
        if latest is not None and latest["id"] != document.analysis_id:
            versions = {row["id"]: row.get("version_number", 0) for row in context.analyses}
            if versions.get(latest["id"], 0) > versions.get(document.analysis_id, 0):
                allowed.add("build_from_analysis")
        if not has_content:
            allowed.add("create_draft")
        else:
            allowed |= CONTENT_ACTIONS
            if check is not ContentCheck.PASSED:
                allowed.add("check")
            if preparation is PreparationState.DRAFT_IN_PROGRESS:
                allowed.add("approve")
        if preparation is PreparationState.APPROVED:
            allowed.add("render")
        if preparation is PreparationState.READY:
            allowed.add("download_pdf")

    blockers: dict[str, list[str]] = {}

    def block(actions: Iterable[str], code: str) -> None:
        for action in actions:
            if action in allowed:
                blockers.setdefault(action, []).append(code)

    if analyze_active:
        block(["analyze"], "ANALYSIS_IN_PROGRESS")
    if active is not None and active.operation_type is OperationType.ASK_GAP_QUESTIONS:
        block(["ask_gap_questions"], "GAP_QUESTIONS_IN_PROGRESS")
    if active is not None and active.operation_type is OperationType.REVIEW_WRITING:
        block(["review_writing"], "WRITING_REVIEW_IN_PROGRESS")
    if context.matching_context_operation_active:
        block(["edit_matching_configuration"], "MATCHING_CONTEXT_OPERATION_IN_PROGRESS")
    if document_operation_active:
        block([*DOCUMENT_MUTATING_ACTIONS, "review_writing"], "DOCUMENT_OPERATION_IN_PROGRESS")
    if (
        document is not None
        and _analysis_job_text(context, document.analysis_id) != context.job_text_hash
    ):
        # Drafting reads the job text the analysis read, and an edit replaced it.
        block(["create_draft"], "JOB_TEXT_CHANGED")
    if check is ContentCheck.FAILED:
        block(["approve"], "VALIDATION_FAILED")

    available = [action for action in PREPARATION_ACTIONS if action in allowed - blockers.keys()]
    blocked = [
        BlockedActionView(action=action, reasons=blockers[action])
        for action in PREPARATION_ACTIONS
        if action in blockers
    ]

    # §9 recommendation order, first match wins.
    recommended: str | None = None
    if document is None:
        recommended = "analyze"
    elif document.content is None:
        recommended = "create_draft" if job_text_analysed else "analyze"
    elif check in {ContentCheck.NONE, ContentCheck.OUTDATED}:
        recommended = "check"
    else:
        recommended = next(
            (action for action in ("approve", "render", "download_pdf") if action in available),
            None,
        )
    if recommended not in available:
        recommended = None
    return available, blocked, recommended


def project_application_state(context: ProjectionContext) -> ApplicationStateView:
    document = context.document
    current_basis = basis(document, context.knowledge.facts.facts) if document is not None else None
    check = content_check(document, current_basis)
    preparation = preparation_state(document, current_basis)
    available, blocked, recommended = derive_actions(context, preparation, check)
    latest = context.analyses[-1] if context.analyses else None
    return ApplicationStateView(
        preparation_state=preparation,
        content_check=check,
        warnings=derive_warnings(context),
        active_operation=context.active_operation,
        latest_operation=context.latest_operation,
        job_text_hash=context.job_text_hash,
        latest_analysis_id=latest["id"] if latest is not None else None,
        document_id=document.id if document is not None else None,
        document_hash=document.document_hash if document is not None else None,
        document_analysis_id=document.analysis_id if document is not None else None,
        approved_at=current_approved_at(document, preparation),
        last_render_error=current_render_error(document),
        available_actions=available,
        blocked_actions=blocked,
        recommended_action=recommended,
    )
