"""The AI writing review: what the engine keeps of a reading, and the Operation around it.

Whether a line opens weakly or speaks in the first person is the provider's reading;
what is asserted here is what the engine does with it - only prose lines of the
reviewed document, one finding per line and code - and that the review runs as an
Operation that records advice and writes nothing.
"""

from __future__ import annotations

from types import SimpleNamespace

from api_harness import MUTATION_HEADERS, analyze_offline
from fake_provider import FakeOpenAI
from helpers import ACCOUNT_MANAGER_JOB, actor_of, stored_document

from cv_engine.api.app import API_PREFIX
from cv_engine.application.commands import IngestCommand
from cv_engine.domain.writing_review import (
    ProposedWritingFinding,
    WritingReviewProposal,
    accepted_findings,
)


def _draft(*lines: tuple[str, str, str]) -> SimpleNamespace:
    """A duck-typed draft of one section: (claim_id, style, text) lines."""
    return SimpleNamespace(
        sections=[
            SimpleNamespace(
                claims=[
                    SimpleNamespace(claim_id=claim_id, style=style, text=text)
                    for claim_id, style, text in lines
                ]
            )
        ]
    )


def _finding(claim_id: str, code: str = "weak-opener", note: str = "פתחו בפועל פעולה."):
    return ProposedWritingFinding(claim_id=claim_id, code=code, note=note)  # type: ignore[arg-type]


def test_only_findings_on_prose_lines_of_the_document_are_kept_in_document_order() -> None:
    draft = _draft(
        ("h", "heading", "Account Manager"),
        ("a", "bullet", "Responsible for renewals"),
        ("b", "bullet", "הייתי אחראי על לקוחות"),
        ("d", "date", "2020 - 2022"),
    )
    proposal = WritingReviewProposal(
        findings=[
            _finding("b", "first-person", "  בלי גוף   ראשון. "),
            _finding("a"),
            _finding("a"),  # a repeat of a line and code
            _finding("h"),  # a heading is structure
            _finding("d"),  # so is a date
            _finding("missing"),  # not a line of this document
            _finding("a", "vague", " "),  # nothing to say
        ]
    )

    kept = accepted_findings(draft, proposal)  # type: ignore[arg-type]

    assert [(item.claim_id, item.code, item.note, item.text) for item in kept] == [
        ("a", "weak-opener", "פתחו בפועל פעולה.", "Responsible for renewals"),
        ("b", "first-person", "בלי גוף ראשון.", "הייתי אחראי על לקוחות"),
    ]


def test_several_codes_on_one_line_are_each_kept() -> None:
    draft = _draft(("a", "bullet", "I was responsible for various tasks"))
    proposal = WritingReviewProposal(
        findings=[_finding("a", "first-person"), _finding("a"), _finding("a", "vague")]
    )
    assert [item.code for item in accepted_findings(draft, proposal)] == [  # type: ignore[arg-type]
        "first-person",
        "weak-opener",
        "vague",
    ]


# Through HTTP, the queue, the worker and the runner.


def _post(harness, path: str, body: dict):
    return harness.client.post(f"{API_PREFIX}{path}", json=body, headers=MUTATION_HEADERS)


def _detail(harness, application_id: str) -> dict:
    return harness.client.get(f"{API_PREFIX}/applications/{application_id}").json()


def _document(harness, application_id: str) -> dict:
    response = harness.client.get(f"{API_PREFIX}/applications/{application_id}/document")
    assert response.status_code == 200, response.text
    return response.json()


def _drafted(harness) -> str:
    application_id = harness.services.applications.ingest(
        actor_of(harness.services),
        IngestCommand(
            company="Writing Review Co",
            target_role="Account Manager",
            job_text=ACCOUNT_MANAGER_JOB,
            acknowledged_duplicates=True,
            client="web",
        ),
    ).application_id
    analyze_offline(harness, application_id, ACCOUNT_MANAGER_JOB)
    assert "review_writing" not in _detail(harness, application_id)["available_actions"]
    harness.fake_openai.script_draft()
    response = _post(
        harness,
        f"/applications/{application_id}/document/draft",
        {"expected_document_hash": _document(harness, application_id)["document_hash"]},
    )
    assert response.status_code == 202, response.text
    assert harness.wait_for_operation(response.json()["id"])["status"] == "succeeded"
    return application_id


def _bullet(content):
    return next(
        claim for section in content.sections for claim in section.claims if claim.style == "bullet"
    )


def test_review_writing_records_findings_for_exactly_the_document_it_read(
    ai_api_worker, fake_openai: FakeOpenAI
) -> None:
    application_id = _drafted(ai_api_worker)
    assert "review_writing" in _detail(ai_api_worker, application_id)["available_actions"]
    document = stored_document(ai_api_worker.services, application_id)
    bullet = _bullet(document.content)
    path = f"/applications/{application_id}/document/review-writing"

    stale = _post(ai_api_worker, path, {"expected_document_hash": "0" * 64})
    assert stale.status_code == 409, stale.text
    assert fake_openai.calls_for("review_writing") == []

    fake_openai.script(
        "review_writing",
        WritingReviewProposal(
            findings=[_finding(bullet.claim_id), _finding("not-a-line", "vague")]
        ),
    )
    response = _post(ai_api_worker, path, {"expected_document_hash": document.document_hash})
    assert response.status_code == 202, response.text
    finished = ai_api_worker.wait_for_operation(response.json()["id"])

    assert finished["status"] == "succeeded", finished
    assert finished["operation_type"] == "review_writing"
    assert finished["outputs"] == []
    review = finished["writing_review"]
    assert review["document_hash"] == document.document_hash
    assert [(item["claim_id"], item["code"]) for item in review["findings"]] == [
        (bullet.claim_id, "weak-opener")
    ]
    sent = fake_openai.calls_for("review_writing")[0].payload
    assert {line["claim_id"] for line in sent["lines"]} >= {bullet.claim_id}
    assert all(line["style"] in {"paragraph", "bullet", "item"} for line in sent["lines"])
    # Notes are for the reader, whose interface is Hebrew, whatever the document's language.
    assert sent["note_language"] == "he"

    # The document is untouched, and its view carries the review of exactly it.
    after = _document(ai_api_worker, application_id)
    assert after["document_hash"] == document.document_hash
    assert after["writing_review"] == review

    # An edit makes it a different document, which no review has read.
    edited = ai_api_worker.client.patch(
        f"{API_PREFIX}/applications/{application_id}/document",
        json={
            "claim_edits": [
                {
                    "claim_id": bullet.claim_id,
                    "fact_ids": list(bullet.fact_ids),
                    "text": bullet.text + " for customers",
                }
            ]
        },
        headers={**MUTATION_HEADERS, "If-Match": f'"{document.document_hash}"'},
    )
    assert edited.status_code == 200, edited.text
    assert _document(ai_api_worker, application_id)["writing_review"] is None
