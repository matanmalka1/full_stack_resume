"""The fact lifecycle: create, edit, delete, attach (product-spec.md §17).

A fact is active from the moment it is created, and is attached to a Profile section
before a draft can choose it.

Creating a fact with a caller-chosen ID deliberately has no route: identity is
generated. That is a refusal the specification makes, not a gap.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status

from ...application.commands import FactAttachmentResult
from ..dependencies import Services
from ..schemas.facts import (
    AttachFactRequest,
    CaptureClaimFactRequest,
    DeleteFactRequest,
    EditFactRequest,
    FactAttachmentProfileTargetResponse,
    FactAttachmentResponse,
    FactAttachmentSectionTargetResponse,
    FactAttachmentTargetsResponse,
    FactContentRequest,
    FactDetailResponse,
    FactHistoryResponse,
    FactListItemResponse,
    FactListResponse,
    FactMutationResponse,
    FactResponse,
    FactStatusFilter,
    UseFactRequest,
    fact_event_response,
)
from ..session_cookie import CurrentActor

router = APIRouter(prefix="/facts", tags=["facts"])


def _attachment_response(result: FactAttachmentResult) -> FactAttachmentResponse:
    return FactAttachmentResponse(
        fact=FactResponse.of(result.fact),
        event_id=result.event_id,
        facts_version=result.facts_version,
        lifecycle_version=result.lifecycle_version,
        profile=result.profile,
        section=result.section,
        pinned=result.pinned,
        profile_store_version=result.profile_store_version,
    )


@router.get("", response_model=FactListResponse, summary="List facts and their lifecycle status")
def list_facts(
    services: Services,
    actor: CurrentActor,
    fact_status: Annotated[FactStatusFilter | None, Query(alias="status")] = None,
) -> FactListResponse:
    result = services.knowledge_queries.list_facts(
        actor, fact_status.value if fact_status else None
    )
    return FactListResponse(
        items=[
            FactListItemResponse(
                fact=FactResponse.of(item.fact),
                recorded_status=item.recorded_status,
            )
            for item in result.items
        ]
    )


@router.get(
    "/history",
    response_model=FactHistoryResponse,
    summary="Read the immutable fact lifecycle trail",
)
def read_fact_history(services: Services, actor: CurrentActor) -> FactHistoryResponse:
    """Declared before `/{fact_id}`, so `history` is not read as a fact ID."""
    result = services.knowledge_queries.fact_history(actor, None)
    return FactHistoryResponse(events=[fact_event_response(event) for event in result.events])


@router.get(
    "/attachment-targets",
    response_model=FactAttachmentTargetsResponse,
    summary="List existing Profile sections that may receive a fact",
)
def read_fact_attachment_targets(
    services: Services,
    actor: CurrentActor,
    fact_id: Annotated[str | None, Query()] = None,
) -> FactAttachmentTargetsResponse:
    """A read-only projection; it does not expose or edit Profile documents."""
    result = services.knowledge_queries.fact_attachment_targets(actor, fact_id)
    return FactAttachmentTargetsResponse(
        profiles=[
            FactAttachmentProfileTargetResponse(
                profile=profile.profile,
                label=profile.label,
                sections=[
                    FactAttachmentSectionTargetResponse.model_validate(section.model_dump())
                    for section in profile.sections
                ],
            )
            for profile in result.profiles
        ]
    )


@router.get(
    "/{fact_id}",
    response_model=FactDetailResponse,
    summary="Read one fact and its lifecycle events",
)
def read_fact(fact_id: str, services: Services, actor: CurrentActor) -> FactDetailResponse:
    result = services.knowledge_queries.show_fact(actor, fact_id)
    return FactDetailResponse(
        fact=FactResponse.of(result.fact),
        events=[fact_event_response(event) for event in result.events],
    )


@router.get(
    "/{fact_id}/history",
    response_model=FactHistoryResponse,
    summary="Read one fact's lifecycle trail",
)
def read_one_fact_history(
    fact_id: str, services: Services, actor: CurrentActor
) -> FactHistoryResponse:
    result = services.knowledge_queries.fact_history(actor, fact_id)
    return FactHistoryResponse(events=[fact_event_response(event) for event in result.events])


@router.post(
    "",
    response_model=FactMutationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a fact",
)
def create_fact(
    request: FactContentRequest, services: Services, actor: CurrentActor
) -> FactMutationResponse:
    """`201`: a new fact is active at once.

    The application layer generates the identity and refuses a supplied one, so
    the payload carries content only.
    """
    payload = request.model_dump(mode="json", exclude={"source", "reason"})
    result = services.knowledge.create_fact(
        actor,
        request.source,
        payload,
        reason=request.reason,
    )
    return FactMutationResponse(
        fact=FactResponse.of(result.fact),
        event_id=result.event_id,
        facts_version=result.facts_version,
        lifecycle_version=result.lifecycle_version,
    )


@router.post(
    "/from-claim",
    response_model=FactMutationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a fact from a line of the document",
)
def create_fact_from_claim(
    request: CaptureClaimFactRequest,
    services: Services,
    actor: CurrentActor,
) -> FactMutationResponse:
    """The claim's exact text becomes the fact's rendering, unrewritten."""
    result = services.knowledge.create_fact_from_claim(
        actor,
        request.application_id,
        request.claim_id,
        source=request.source,
        meaning=request.meaning,
        tags=request.tags,
        english=request.english,
        hebrew=request.hebrew,
        effective_dates=request.effective_dates,
        reason=request.reason,
    )
    return FactMutationResponse(
        fact=FactResponse.of(result.fact),
        event_id=result.event_id,
        facts_version=result.facts_version,
        lifecycle_version=result.lifecycle_version,
    )


@router.patch(
    "/{fact_id}",
    response_model=FactMutationResponse,
    summary="Edit a fact in place",
)
def edit_fact(
    fact_id: str,
    request: EditFactRequest,
    services: Services,
    actor: CurrentActor,
) -> FactMutationResponse:
    """Any fact that is not deleted; a document that links it goes outdated."""
    changes = request.model_dump(mode="json", exclude_unset=True, exclude={"reason"})
    result = services.knowledge.edit_fact(actor, fact_id, changes, reason=request.reason)
    return FactMutationResponse(
        fact=FactResponse.of(result.fact),
        event_id=result.event_id,
        facts_version=result.facts_version,
        lifecycle_version=result.lifecycle_version,
    )


@router.post(
    "/{fact_id}/delete",
    response_model=FactMutationResponse,
    summary="Soft-delete a fact through the fact lifecycle",
)
def delete_fact(
    fact_id: str,
    request: DeleteFactRequest,
    services: Services,
    actor: CurrentActor,
) -> FactMutationResponse:
    """One-way; `confirm: false` is refused rather than interpreted.

    Permitted even for a fact a Profile or a document uses; the document goes outdated
    (state-and-use-cases.md §17). Only the candidate's name cannot be deleted.
    """
    result = services.knowledge.delete_fact(
        actor,
        fact_id,
        explicitly_confirmed=request.confirm,
        reason=request.reason,
    )
    return FactMutationResponse(
        fact=FactResponse.of(result.fact),
        event_id=result.event_id,
        facts_version=result.facts_version,
        lifecycle_version=result.lifecycle_version,
    )


@router.post(
    "/{fact_id}/attachments",
    response_model=FactAttachmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Offer a fact to a Profile section",
)
def attach_fact(
    fact_id: str,
    request: AttachFactRequest,
    services: Services,
    actor: CurrentActor,
) -> FactAttachmentResponse:
    """Attachment offers the fact to a pool; it does not select it."""
    result = services.knowledge.attach_fact(
        actor,
        fact_id,
        request.profile,
        request.section,
        pin=request.pin,
    )
    return _attachment_response(result)


@router.post(
    "/{fact_id}/use",
    response_model=FactAttachmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Attach a fact to a section of the document's Profile",
)
def use_fact(
    fact_id: str,
    request: UseFactRequest,
    services: Services,
    actor: CurrentActor,
) -> FactAttachmentResponse:
    """The next draft can choose the fact. The document is not written."""
    result = services.knowledge.use_fact(
        actor,
        fact_id,
        application_id=request.application_id,
        job_analysis_id=request.job_analysis_id,
        profile=request.profile,
        section=request.section,
        reason=request.reason,
    )
    return _attachment_response(result)
