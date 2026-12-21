"""`create_draft` proposes how to fit its draft to the page limit (product-spec §10).

The writer's choice is written whole and measured; when it runs over, the Operation
reports the lines the page-fit rule would remove. The user decides, and nothing leaves
the document before that. Pages are
counted by `PageCountingRenderer`, so each test sets how many lines fit on a page.
"""

from __future__ import annotations

import math
from typing import cast

import pytest
from fake_provider import FakeOpenAI
from fake_renderer import PageCountingRenderer, evidence_lines
from foreground import foreground_executor
from helpers import (
    actor_of,
    composed_content,
    seed_analysis_for_command,
    stored_document,
)
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError

from cv_engine.application.commands import (
    AnalyzeCommand,
    DraftCommand,
    IngestCommand,
    UpdateDocumentCommand,
)
from cv_engine.application.errors import InfrastructureFailure
from cv_engine.application.operations import (
    OperationStatus,
    PageFitReport,
)
from cv_engine.application.services.drafts import authoring
from cv_engine.domain.drafts import draft_claims, drop_claims
from cv_engine.domain.page_fit import next_trim
from cv_engine.domain.render_validation import page_limit
from cv_engine.infrastructure.persistence.tables import operations
from cv_engine.util import new_id


def _renderer(services) -> PageCountingRenderer:
    return cast(PageCountingRenderer, services.drafts.renderer)


def _analyzed(services) -> str:
    ingested = services.applications.ingest(
        actor_of(services),
        IngestCommand(
            company=f"Page Fit {new_id()[:8]}",
            target_role="Account Manager",
            job_text=(
                "Account Manager responsible for retention and customer relationships.\n\n"
                "Requirements:\n- Fluent English."
            ),
            acknowledged_duplicates=True,
            client="web",
        ),
    )
    seed_analysis_for_command(
        services,
        AnalyzeCommand(
            application_id=ingested.application_id,
            job_text_hash=ingested.job_text_hash,
        ),
    )
    return ingested.application_id


def _maximum(services, application_id: str) -> int:
    actor = actor_of(services)
    source = services.drafts.document_source(actor, application_id)
    knowledge = services.drafts.load_knowledge(actor)
    return page_limit(knowledge.profiles.get(source.analysis.profile))


def _create_draft(services, application_id: str):
    """Run one `create_draft` whose writer keeps and echoes the whole frame."""
    queued = services.operation_submissions.submit_draft(
        actor_of(services),
        DraftCommand(
            application_id=application_id,
            expected_document_hash=stored_document(services, application_id).document_hash,
            provider="openai",
        ),
        idempotency_key=new_id(),
        draft_service=services.drafts,
    )
    return foreground_executor(services).execute(queued.id)


def _content_ids(services, application_id: str) -> set[str]:
    content = stored_document(services, application_id).content
    assert content is not None
    return {claim.claim_id for claim in draft_claims(content)}


def test_a_draft_within_its_limit_is_written_as_chosen(ai_services, fake_openai) -> None:
    application_id = _analyzed(ai_services)
    frame_lines = evidence_lines(composed_content(ai_services, application_id))
    fake_openai.script_draft()

    completed = _create_draft(ai_services, application_id)

    assert completed.status is OperationStatus.SUCCEEDED, completed.safe_failure_detail
    assert completed.page_fit == PageFitReport(
        status="fits", pages=1, maximum=_maximum(ai_services, application_id)
    )
    assert _renderer(ai_services).measured == [frame_lines]
    content = stored_document(ai_services, application_id).content
    assert content is not None and evidence_lines(content) == frame_lines


def test_an_overflowing_draft_is_written_whole_with_the_lines_to_cut_proposed(
    ai_services, fake_openai: FakeOpenAI
) -> None:
    application_id = _analyzed(ai_services)
    frame_lines = evidence_lines(composed_content(ai_services, application_id))
    maximum = _maximum(ai_services, application_id)
    # Over the limit as chosen, within it two lines shorter.
    _renderer(ai_services).claims_per_page = math.ceil((frame_lines - 2) / maximum)
    fake_openai.script_draft()

    completed = _create_draft(ai_services, application_id)

    assert completed.status is OperationStatus.SUCCEEDED, completed.safe_failure_detail
    report = completed.page_fit
    assert report is not None and report.status == "proposed"
    assert report.maximum == maximum
    assert report.pages is not None and report.pages > maximum
    assert report.pages_after is not None and report.pages_after <= maximum
    assert len(report.proposed) == 2 and report.trimmed == []
    # Page fit changes nothing without approval: every line is still in the document.
    content = stored_document(ai_services, application_id).content
    assert content is not None and evidence_lines(content) == frame_lines
    held = _content_ids(ai_services, application_id)
    for line in report.proposed:
        assert line.claim_id in held
        assert line.text and line.section
    # The report is what the Operation recorded, not something recomputed on read.
    stored = ai_services.operation_lifecycle.get(actor_of(ai_services), completed.id)
    assert stored.page_fit == report


def _drop_order(services, application_id: str) -> int:
    """How many lines the page-fit rule could drop from the frame, one after another."""
    actor = actor_of(services)
    knowledge = services.drafts.load_knowledge(actor)
    profile = knowledge.profiles.get(
        services.drafts.document_source(actor, application_id).analysis.profile
    )
    current, count = composed_content(services, application_id), 0
    while (claim_id := next_trim(current, profile, knowledge.facts)) is not None:
        current = drop_claims(current, profile, {claim_id})
        count += 1
    return count


def _fits_after(services, application_id: str, drops: int) -> None:
    """Set the page size so the frame fits after exactly `drops` lines, and not before."""
    lines = evidence_lines(composed_content(services, application_id))
    maximum = _maximum(services, application_id)
    per_page = math.ceil((lines - drops) / maximum)
    assert math.ceil((lines - drops + 1) / per_page) > maximum
    _renderer(services).claims_per_page = per_page


def test_a_draft_needing_many_cuts_proposes_the_fewest_that_fit(ai_services, fake_openai) -> None:
    application_id = _analyzed(ai_services)
    frame_lines = evidence_lines(composed_content(ai_services, application_id))
    # More drops than one measurement per drop could reach within the cap.
    drops = authoring.MAX_PAGE_MEASUREMENTS + 1
    assert _drop_order(ai_services, application_id) > drops
    _fits_after(ai_services, application_id, drops)
    fake_openai.script_draft()

    completed = _create_draft(ai_services, application_id)

    assert completed.status is OperationStatus.SUCCEEDED, completed.safe_failure_detail
    report = completed.page_fit
    assert report is not None and report.status == "proposed"
    assert len(report.proposed) == drops
    assert report.pages_after is not None and report.pages_after <= report.maximum
    assert len(_renderer(ai_services).measured) <= authoring.MAX_PAGE_MEASUREMENTS
    content = stored_document(ai_services, application_id).content
    assert content is not None and evidence_lines(content) == frame_lines


def test_a_draft_no_proposal_can_fit_is_reported_over_and_written_whole(
    ai_services, fake_openai
) -> None:
    application_id = _analyzed(ai_services)
    frame_lines = evidence_lines(composed_content(ai_services, application_id))
    droppable = _drop_order(ai_services, application_id)
    _renderer(ai_services).claims_per_page = 1
    fake_openai.script_draft()

    completed = _create_draft(ai_services, application_id)

    assert completed.status is OperationStatus.SUCCEEDED, completed.safe_failure_detail
    report = completed.page_fit
    assert report is not None and report.status == "over"
    assert len(_renderer(ai_services).measured) <= authoring.MAX_PAGE_MEASUREMENTS
    assert len(report.proposed) == droppable
    assert (report.pages, report.pages_after) == (frame_lines, frame_lines - droppable)
    content = stored_document(ai_services, application_id).content
    assert content is not None and evidence_lines(content) == frame_lines


def test_a_measurement_failing_after_a_fit_keeps_the_proposal_found(
    ai_services, fake_openai
) -> None:
    application_id = _analyzed(ai_services)
    frame_lines = evidence_lines(composed_content(ai_services, application_id))
    droppable = _drop_order(ai_services, application_id)
    # The search's first probe drops half the order, and fits; the next one fails.
    _fits_after(ai_services, application_id, 1)
    renderer = _renderer(ai_services)
    renderer.failure = InfrastructureFailure("browser crashed")
    renderer.fail_from = 3
    fake_openai.script_draft()

    completed = _create_draft(ai_services, application_id)

    assert completed.status is OperationStatus.SUCCEEDED, completed.safe_failure_detail
    report = completed.page_fit
    assert report is not None and report.status == "proposed"
    assert len(report.proposed) == (droppable + 1) // 2
    assert len(renderer.measured) == 3
    content = stored_document(ai_services, application_id).content
    assert content is not None and evidence_lines(content) == frame_lines


def test_a_draft_with_nothing_to_propose_is_reported_over(
    ai_services, fake_openai, monkeypatch
) -> None:
    application_id = _analyzed(ai_services)
    _renderer(ai_services).claims_per_page = 1
    monkeypatch.setattr(authoring, "next_trim", lambda *_: None)
    fake_openai.script_draft()

    completed = _create_draft(ai_services, application_id)

    assert completed.status is OperationStatus.SUCCEEDED, completed.safe_failure_detail
    report = completed.page_fit
    assert report is not None and report.status == "over" and report.proposed == []
    assert len(_renderer(ai_services).measured) == 1


def test_an_unmeasurable_draft_says_so(ai_services, fake_openai) -> None:
    application_id = _analyzed(ai_services)
    frame_lines = evidence_lines(composed_content(ai_services, application_id))
    _renderer(ai_services).failure = InfrastructureFailure("no browser here")
    fake_openai.script_draft()

    completed = _create_draft(ai_services, application_id)

    assert completed.status is OperationStatus.SUCCEEDED, completed.safe_failure_detail
    assert completed.page_fit == PageFitReport(
        status="unavailable", maximum=_maximum(ai_services, application_id)
    )
    content = stored_document(ai_services, application_id).content
    assert content is not None and evidence_lines(content) == frame_lines


def test_a_measurement_failing_before_a_fit_proposes_nothing(ai_services, fake_openai) -> None:
    application_id = _analyzed(ai_services)
    frame_lines = evidence_lines(composed_content(ai_services, application_id))
    renderer = _renderer(ai_services)
    renderer.claims_per_page = 1
    renderer.failure = InfrastructureFailure("browser crashed")
    renderer.fail_from = 2
    fake_openai.script_draft()

    completed = _create_draft(ai_services, application_id)

    assert completed.status is OperationStatus.SUCCEEDED, completed.safe_failure_detail
    report = completed.page_fit
    assert report is not None
    assert (report.status, report.pages, report.proposed) == ("over", frame_lines, [])
    content = stored_document(ai_services, application_id).content
    assert content is not None and evidence_lines(content) == frame_lines


def test_the_document_offers_what_is_left_of_the_proposal(ai_services, fake_openai) -> None:
    """The user removes one proposed line; the document keeps offering only the other."""
    application_id = _analyzed(ai_services)
    _fits_after(ai_services, application_id, 2)
    fake_openai.script_draft()
    report = _create_draft(ai_services, application_id).page_fit
    assert report is not None and len(report.proposed) == 2
    actor = actor_of(ai_services)

    view = ai_services.queries.document(actor, application_id)
    assert view.page_fit == report

    removed, kept = report.proposed
    ai_services.draft_editing.update_document(
        actor,
        UpdateDocumentCommand(
            application_id=application_id,
            expected_document_hash=view.document_hash,
            claim_removals=[removed.claim_id],
        ),
    )
    after = ai_services.queries.document(actor, application_id).page_fit
    assert after is not None and after.proposed == [kept]


def test_a_draft_that_fits_offers_no_proposal(ai_services, fake_openai) -> None:
    application_id = _analyzed(ai_services)
    fake_openai.script_draft()
    _create_draft(ai_services, application_id)
    assert ai_services.queries.document(actor_of(ai_services), application_id).page_fit is None


def test_a_report_from_when_the_engine_removed_lines_still_reads() -> None:
    stored = {
        "code": "page_fit",
        "status": "trimmed",
        "pages": 1,
        "maximum": 1,
        "trimmed": [{"claim_id": "c1", "section": "Tools", "heading": None, "text": "Excel"}],
    }
    report = PageFitReport.model_validate(stored)
    assert report.proposed == [] and report.trimmed[0].text == "Excel"


def test_a_page_fit_report_is_recorded_only_on_a_succeeded_operation(
    ai_services, database_engine
) -> None:
    application_id = _analyzed(ai_services)
    queued = ai_services.operation_submissions.submit_draft(
        actor_of(ai_services),
        DraftCommand(
            application_id=application_id,
            expected_document_hash=stored_document(ai_services, application_id).document_hash,
            provider="openai",
        ),
        idempotency_key=new_id(),
        draft_service=ai_services.drafts,
    )
    report = PageFitReport(status="fits", pages=1, maximum=1).model_dump(mode="json")
    with pytest.raises(IntegrityError, match="ck_operations_page_fit_status"):
        with database_engine.begin() as connection:
            connection.execute(
                update(operations).where(operations.c.id == queued.id).values(page_fit=report)
            )
