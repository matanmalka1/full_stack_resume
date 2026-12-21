"""Mappers from domain and repository records to application query DTOs."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from ...domain.analysis.projection import fit_level, fit_score
from ...domain.analysis.projection import gaps as project_gaps
from ...domain.contracts.analysis import JobAnalysis
from ...domain.contracts.document import CVDocument
from ...domain.contracts.drafts import DraftDocument
from ...domain.document import ContentCheck, PreparationState, current_approved_at
from ...domain.drafts import draft_claims
from ...domain.facts import FactStore
from ..operations import PageFitReport, WritingReviewReport
from .views_prep import (
    BuiltWithView,
    DocumentView,
    DraftClaimView,
    DraftFactView,
    DraftOutlineView,
    DraftSectionView,
    JobAnalysisView,
    JobPostingView,
)
from .views_shared import ApplicationListItemView, ApplicationStateView, ApplicationView


def _fit_projection(analysis: JobAnalysis | None) -> dict[str, Any]:
    """Fit as the requirements make it, for a record that no longer stores it."""
    if analysis is None:
        return {"fit_level": None, "fit_score": None}
    return {
        "fit_level": fit_level(analysis.requirements).value,
        "fit_score": fit_score(analysis.requirements),
    }


#: The job posting's own columns: detail reads them as `JobPostingView`, and the
#: state projection carries `job_text_hash`, so the Application view leaves them out.
_JOB_POSTING_COLUMNS = frozenset(
    {
        "user_id",
        "job_text",
        "job_text_hash",
        "job_normalized_hash",
        "job_text_updated_at",
    }
)


def _application_fields(record: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in record.items() if key not in _JOB_POSTING_COLUMNS}


def application_view(
    record: dict[str, Any], analysis: JobAnalysis | None = None
) -> ApplicationView:
    return ApplicationView.model_validate(
        {**_application_fields(record), **_fit_projection(analysis)}
    )


def _claim_view(claim: Any) -> DraftClaimView:
    return DraftClaimView(
        claim_id=claim.claim_id,
        style=claim.style,
        text=claim.text,
        claim_type=claim.current_type,
        fact_ids=list(claim.fact_ids),
    )


def draft_outline_view(draft: DraftDocument) -> DraftOutlineView:
    """Build the editable outline from the draft rather than storing a second copy."""
    return DraftOutlineView(
        headline=_claim_view(draft.headline),
        contacts=[_claim_view(claim) for claim in draft.contacts],
        sections=[
            DraftSectionView(
                name=section.name,
                claims=[_claim_view(claim) for claim in section.claims],
            )
            for section in draft.sections
        ],
    )


def _rendering(facts: FactStore, fact_id: str, language: str) -> str | None:
    try:
        return facts.rendering(fact_id, language)
    except (KeyError, ValueError):
        return None


def document_facts_view(
    content: DraftDocument | None, facts: FactStore, language: str
) -> list[DraftFactView]:
    """§20: every fact the content links, with the claims that link it."""
    if content is None:
        return []
    linked: dict[str, list[str]] = {}
    section_of: dict[str, str] = {}
    for claim in draft_claims(content):
        for fact_id in claim.fact_ids:
            linked.setdefault(fact_id, []).append(claim.claim_id)
    for section in content.sections:
        for claim in section.claims:
            for fact_id in claim.fact_ids:
                section_of.setdefault(fact_id, section.name)
    return [
        DraftFactView(
            fact_id=fact_id,
            text=_rendering(facts, fact_id, language),
            linked_claim_ids=linked[fact_id],
            section=section_of.get(fact_id),
        )
        for fact_id in sorted(linked)
    ]


def _open_page_fit(document: CVDocument, report: PageFitReport | None) -> PageFitReport | None:
    """The proposal the user can still act on: what is left of it in the document."""
    if document.content is None or report is None or report.status not in ("proposed", "over"):
        return None
    held = {claim.claim_id for claim in draft_claims(document.content)}
    remaining = [line for line in report.proposed if line.claim_id in held]
    return report.model_copy(update={"proposed": remaining})


def document_view(
    document: CVDocument,
    *,
    language: str,
    facts: FactStore,
    preparation_state: PreparationState,
    content_check: ContentCheck,
    writing_review: WritingReviewReport | None = None,
    page_fit: PageFitReport | None = None,
) -> DocumentView:
    """Build the public document view field by field, so no stored path can leak."""
    return DocumentView(
        id=document.id,
        application_id=document.application_id,
        analysis_id=document.analysis_id,
        document_hash=document.document_hash,
        template=document.template,
        built_with=BuiltWithView(profile_version=document.built_with.profile_version),
        language=language,
        content=document.content,
        outline=None if document.content is None else draft_outline_view(document.content),
        facts=document_facts_view(document.content, facts, language),
        preparation_state=preparation_state,
        content_check=content_check,
        # A report from when a check could fail says nothing about the document now.
        content_report=document.content_report if document.passed else None,
        approved_at=current_approved_at(document, preparation_state),
        last_render_error=document.last_render_error,
        writing_review=writing_review,
        page_fit=_open_page_fit(document, page_fit),
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


def application_list_item_view(
    record: dict[str, Any], state: ApplicationStateView, analysis: JobAnalysis | None = None
) -> ApplicationListItemView:
    return ApplicationListItemView.model_validate(
        {
            **_application_fields(record),
            **state.model_dump(mode="python"),
            **_fit_projection(analysis),
        }
    )


def job_posting_view(record: dict[str, Any]) -> JobPostingView:
    return JobPostingView(
        job_text=record["job_text"],
        source_url=record.get("source_url"),
        job_text_hash=record["job_text_hash"],
        job_text_updated_at=record["job_text_updated_at"],
    )


def analysis_view(record: dict[str, Any], facts: FactStore) -> JobAnalysisView:
    analysis: JobAnalysis = record["analysis"]
    projected = {"fit_level", "fit_score", "gaps", "analysis"}
    return JobAnalysisView.model_validate(
        {
            **{
                key: record.get(key) for key in JobAnalysisView.model_fields if key not in projected
            },
            "analysis": analysis,
            "fit_level": fit_level(analysis.requirements).value,
            "fit_score": fit_score(analysis.requirements),
            "gaps": [asdict(gap) for gap in project_gaps(analysis.requirements, facts)],
        }
    )
