"""Render, and the document's files over HTTP.

Two things here are the point, and the rest is scaffolding around them.

**A render failure changes nothing about the approval.** The failure lands on the
Operation and on `last_render_error`; the approval stamp, the active files and the
document's hash are read back and compared, not one status string.

**The PDF is answered for what is Ready now.** The document's rendered files are
mutable working outputs, not registered artifacts, so the download checks the basis
when it answers and refuses anything that is not Ready at that moment.
"""

from __future__ import annotations

import math
from typing import cast
from urllib.parse import unquote

from api_harness import MUTATION_HEADERS
from fake_renderer import PageCountingRenderer, evidence_lines
from helpers import stored_document

from cv_engine.api.app import API_PREFIX
from cv_engine.api.responses import content_disposition
from cv_engine.application.errors import InfrastructureFailure


def _post(harness, path: str, body: dict | None = None, **headers):
    return harness.client.post(
        f"{API_PREFIX}{path}", json=body or {}, headers={**MUTATION_HEADERS, **headers}
    )


def _get(harness, path: str):
    return harness.client.get(f"{API_PREFIX}{path}")


def _render_over_http(harness, application_id: str, token: str) -> dict:
    """Submit a render through HTTP and let the real worker run it."""
    response = _post(
        harness,
        f"/applications/{application_id}/document/render",
        {"expected_document_hash": token},
    )
    assert response.status_code == 202, response.text
    assert response.headers["Location"].endswith(response.json()["id"])
    return harness.wait_for_operation(response.json()["id"])


# --- render ------------------------------------------------------------------


def test_a_failed_render_changes_nothing_and_its_retry_is_new_work(
    api_worker, approved_application, deterministic_renderer, monkeypatch
) -> None:
    """§16: a failure records `last_render_error` and touches nothing else.

    The approval, the active files, `rendered_basis` and the hash are compared, not
    one status field. The retry is a new Operation, and only its activation makes the
    document Ready.
    """
    setup = approved_application("Retry Co")
    before = stored_document(setup.services, setup.application_id)

    def explode(*_args, **_kwargs):
        raise OSError("no browser here")

    with monkeypatch.context() as failure_patch:
        failure_patch.setattr("cv_engine.infrastructure.rendering.render_pdf", explode)
        failed = _render_over_http(api_worker, setup.application_id, before.document_hash)
    assert failed["status"] == "failed", failed
    assert failed["failure_code"] in {"RENDER_FAILED", "BROWSER_START_FAILED"}
    after = stored_document(setup.services, setup.application_id)
    assert after.last_render_error is not None
    assert after.last_render_error["document_hash"] == before.document_hash
    for field in (
        "document_hash",
        "approved_basis",
        "approved_at",
        "rendered_basis",
        "html_path",
        "pdf_path",
        "content",
    ):
        assert getattr(after, field) == getattr(before, field), field
    state = _get(api_worker, f"/applications/{setup.application_id}").json()
    assert state["preparation_state"] == "approved"
    assert state["last_render_error"] is not None

    retried = _post(api_worker, f"/operations/{failed['id']}/retry")
    assert retried.status_code == 202, retried.text
    assert retried.json()["id"] != failed["id"]
    assert retried.headers["Location"].endswith(retried.json()["id"])

    completed = api_worker.wait_for_operation(retried.json()["id"])
    assert completed["status"] == "succeeded", completed
    assert completed["retry_of_operation_id"] == failed["id"]
    state = _get(api_worker, f"/applications/{setup.application_id}").json()
    assert state["preparation_state"] == "ready"
    assert state["last_render_error"] is None


def test_render_is_admitted_only_for_an_approved_document(api_worker, drafted_application) -> None:
    """Admission refuses a draft before anything is queued (§16)."""
    setup = drafted_application("Unapproved Render Co")
    response = _post(
        api_worker,
        f"/applications/{setup.application_id}/document/render",
        {"expected_document_hash": setup.document_hash},
    )
    assert response.status_code == 412, response.text
    # Nothing was queued: this Application has run no Operation at all.
    assert (
        _get(api_worker, f"/applications/{setup.application_id}").json()["latest_operation"] is None
    )


# --- the document's files ------------------------------------------------------


def test_the_ready_pdf_is_the_rendered_file_and_nothing_else_is(
    api_worker, ready_application, approved_application
) -> None:
    """`200` with the active PDF while Ready; `412` naming why for anything else."""
    setup = ready_application("Ready Download Co")
    assert setup.pdf is not None
    response = _get(api_worker, f"/applications/{setup.application_id}/document/pdf")

    assert response.status_code == 200, response.text
    assert response.content == setup.pdf.read_bytes()
    assert response.headers["content-type"] == "application/pdf"
    assert int(response.headers["content-length"]) == len(response.content)
    assert response.headers["ETag"] == f'"{setup.document_hash}"'
    assert response.headers["Cache-Control"] == "no-store"
    assert "attachment" in response.headers["content-disposition"]

    unrendered = approved_application("Approved Only Co")
    refused = _get(api_worker, f"/applications/{unrendered.application_id}/document/pdf")
    assert refused.status_code == 412, refused.text
    assert refused.json()["code"] == "DOCUMENT_NOT_READY"


def test_a_ready_pdf_the_disk_lost_is_made_again_under_its_own_reference(
    api_worker, ready_application
) -> None:
    """A restart or a deploy keeps no rendered file; Ready lives in the database.

    The download makes the files again from the Ready content, puts them back where
    the document's references point, and changes nothing in the database.
    """
    setup = ready_application("Lost Files Co")
    assert setup.pdf is not None
    before = stored_document(setup.services, setup.application_id)
    assert before.html_path is not None
    html = setup.services.paths.root / before.html_path
    original = setup.pdf.read_bytes()
    setup.pdf.unlink()
    html.unlink()
    setup.pdf.parent.rmdir()

    response = _get(api_worker, f"/applications/{setup.application_id}/document/pdf")

    assert response.status_code == 200, response.text
    assert response.content == original
    assert setup.pdf.read_bytes() == original
    assert html.is_file()
    after = stored_document(setup.services, setup.application_id)
    assert after.model_dump() == before.model_dump()
    # Only the document's own directory remains; the rebuild's attempt is gone.
    assert [path.name for path in setup.pdf.parent.parent.iterdir()] == [setup.pdf.parent.name]


def test_a_lost_pdf_whose_rebuild_fails_validation_is_still_refused(
    api_worker, ready_application, monkeypatch
) -> None:
    setup = ready_application("Lost And Invalid Co")
    assert setup.pdf is not None
    setup.pdf.unlink()
    failing = setup.ready_report.model_copy(update={"passed": False})
    monkeypatch.setattr(
        type(setup.services.rendering.renderer),
        "validate_rendered",
        lambda *_args, **_kwargs: failing,
    )

    response = _get(api_worker, f"/applications/{setup.application_id}/document/pdf")

    assert response.status_code == 412, response.text
    assert response.json()["code"] == "ARTIFACT_PAYLOAD_MISSING"
    assert not setup.pdf.exists()
    assert [path.name for path in setup.pdf.parent.parent.iterdir()] == [setup.pdf.parent.name]


def test_the_download_header_cannot_be_broken_by_the_candidate_name() -> None:
    """The candidate half of the filename is Knowledge data, not a trusted string.

    A quote, a backslash, a path separator, a control character or a non-ASCII
    letter in it never reaches the quoted `filename` as is, and `filename*` still
    carries the exact name, percent-encoded.
    """
    name = 'Dana "x"; filename=evil.exe\\/\r\nSet-Cookie: a=b דנה - Sales - CV.pdf'
    header = content_disposition(name)

    quoted = header.split('filename="', 1)[1].split('"', 1)[0]
    assert set(quoted) <= set(map(chr, range(0x20, 0x7F))) - set('"\\/')
    assert header.count('"') == 2
    assert "\r" not in header and "\n" not in header
    encoded = header.split("filename*=UTF-8''", 1)[1]
    assert unquote(encoded) == name
    assert content_disposition("Dana Levi - Sales - CV.pdf") == (
        'attachment; filename="Dana Levi - Sales - CV.pdf"; '
        "filename*=UTF-8''Dana%20Levi%20-%20Sales%20-%20CV.pdf"
    )


def test_the_preview_is_the_current_content_inline_and_safe_to_frame(
    api_worker, document_created, drafted_application
) -> None:
    """Stored nowhere, framed only: the CSP refuses every source but inline style."""
    empty = document_created("Preview Empty Co")
    before_content = _get(api_worker, f"/applications/{empty.application_id}/document/preview")
    assert before_content.status_code == 412, before_content.text

    setup = drafted_application("Preview Co")
    response = _get(api_worker, f"/applications/{setup.application_id}/document/preview")

    assert response.status_code == 200, response.text
    assert response.headers["Content-Type"].startswith("text/html")
    assert response.text.lstrip().lower().startswith("<!doctype html")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    assert "style-src 'unsafe-inline'" in response.headers["Content-Security-Policy"]
    assert "Content-Disposition" not in response.headers
    assert response.headers["ETag"] == f'"{setup.document_hash}"'
    # Nothing was stored: the document is exactly as the draft left it.
    assert stored_document(setup.services, setup.application_id).document_hash == (
        setup.document_hash
    )


def test_decision_markdown_exports_the_documents_provenance(
    api_worker, approved_application
) -> None:
    setup = approved_application("Decision Export Co")

    exported = _get(api_worker, f"/applications/{setup.application_id}/document/decision-markdown")
    unknown = _get(
        api_worker,
        "/applications/00000000-0000-4000-8000-000000000000/document/decision-markdown",
    )

    assert exported.status_code == 200, exported.text
    body = exported.json()
    assert body["application_id"] == setup.application_id
    assert body["document_id"] == stored_document(setup.services, setup.application_id).id
    assert body["markdown"].strip()
    # Nothing in the contract is shaped like a stored location.
    assert set(body) == {"application_id", "document_id", "markdown"}
    assert unknown.status_code == 404, unknown.text


# --- artifact access, by ID and only by ID -----------------------------------


def test_the_template_is_chosen_over_http_and_moves_the_token(
    api_worker, drafted_application
) -> None:
    setup = drafted_application("Template Http Co")
    path = f"/applications/{setup.application_id}/document"
    read = _get(api_worker, path)
    assert read.json()["template"] is None

    refused = _post(
        api_worker,
        f"{path}/template",
        {"expected_document_hash": setup.document_hash, "template": "not-a-template"},
    )
    assert refused.status_code == 422, refused.text

    chosen = _post(
        api_worker,
        f"{path}/template",
        {"expected_document_hash": setup.document_hash, "template": "deedy"},
    )
    assert chosen.status_code == 200, chosen.text
    token = chosen.json()["document_hash"]
    assert token != setup.document_hash
    assert chosen.headers["ETag"] == f'"{token}"'
    read = _get(api_worker, path)
    assert (read.json()["template"], read.json()["document_hash"]) == ("deedy", token)
    assert 'class="page t-deedy"' in _get(api_worker, f"{path}/preview").text

    stale = _post(
        api_worker,
        f"{path}/template",
        {"expected_document_hash": setup.document_hash, "template": None},
    )
    assert stale.status_code == 409, stale.text


def test_the_picker_previews_the_content_in_a_template_without_choosing_it(
    api_worker, drafted_application
) -> None:
    setup = drafted_application("Template Preview Co")
    path = f"/applications/{setup.application_id}/document/preview"
    in_vivid = _get(api_worker, f"{path}?template=vivid")
    assert in_vivid.status_code == 200, in_vivid.text
    assert 'class="page t-vivid"' in in_vivid.text
    assert "default-src 'none'" in in_vivid.headers["Content-Security-Policy"]
    track = _get(api_worker, f"{path}?template=track")
    assert track.status_code == 200 and "t-" not in track.text.split("<main", 1)[1][:40]
    assert _get(api_worker, f"{path}?template=nope").status_code == 422
    # Previewing chose nothing.
    assert stored_document(setup.services, setup.application_id).template is None


def test_every_template_previews_over_the_sample_cv(api_worker) -> None:
    from cv_engine.domain.templates import TEMPLATES

    for language in ("en", "he"):
        for template in TEMPLATES:
            response = _get(api_worker, f"/templates/{template}/sample?language={language}")
            assert response.status_code == 200, (template, language, response.text)
            assert f'class="page t-{template}"' in response.text
            assert f'lang="{language}"' in response.text
            assert "default-src 'none'" in response.headers["Content-Security-Policy"]
        assert _get(api_worker, f"/templates/track/sample?language={language}").status_code == 200
    assert _get(api_worker, "/templates/nope/sample").status_code == 422
    assert _get(api_worker, "/templates/latex/sample?language=fr").status_code == 422


def test_the_page_count_measures_the_current_content_against_its_limit(
    api_worker, document_created, drafted_application
) -> None:
    """The editor's overflow hint: the render's measurement, stored nowhere."""
    empty = document_created("Page Count Empty Co")
    before_content = _get(api_worker, f"/applications/{empty.application_id}/document/page-count")
    assert before_content.status_code == 412, before_content.text

    setup = drafted_application("Page Count Co")
    path = f"/applications/{setup.application_id}/document/page-count"
    renderer = cast(PageCountingRenderer, api_worker.services.rendering.renderer)
    document = stored_document(setup.services, setup.application_id)
    assert document.content is not None
    lines = evidence_lines(document.content)
    renderer.claims_per_page = math.ceil(lines / 3)
    renderer.measured.clear()

    response = _get(api_worker, path)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["maximum"] in {1, 2}
    assert body == {
        "application_id": setup.application_id,
        "document_id": document.id,
        "document_hash": setup.document_hash,
        "template": None,
        "pages": math.ceil(lines / renderer.claims_per_page),
        "maximum": body["maximum"],
    }
    assert response.headers["ETag"] == f'"{setup.document_hash}"'
    assert response.headers["Cache-Control"] == "no-store"
    assert renderer.measured == [lines]
    # Nothing was stored.
    assert stored_document(setup.services, setup.application_id).document_hash == (
        setup.document_hash
    )

    # A measurement that fails is a missing count, not an error.
    renderer.failure = InfrastructureFailure("no browser here")
    unmeasured = _get(api_worker, path)
    assert unmeasured.status_code == 200, unmeasured.text
    assert unmeasured.json()["pages"] is None
