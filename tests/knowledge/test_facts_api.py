"""The fact lifecycle over HTTP.

What these pin is the specification's refusals, not just the happy path: a
new fact is usable at once, identity must not be caller-chosen, and only a
canonical fact may enter a Profile pool. Each of
those previously lacked an API surface.
"""

from __future__ import annotations

from api_harness import MUTATION_HEADERS
from helpers import actor_of

from cv_engine.api.app import API_PREFIX


def _content(**overrides) -> dict:
    return {
        "source": "situational_skills.json",
        "meaning": "candidate has production PostgreSQL experience",
        "renderings": {"en": "PostgreSQL"},
        "tags": ["database"],
        "resume_style": "item",
        **overrides,
    }


def _post(harness, path: str, body: dict):
    return harness.client.post(f"{API_PREFIX}{path}", json=body, headers=MUTATION_HEADERS)


def _patch(harness, fact_id: str, body: dict):
    return harness.client.patch(
        f"{API_PREFIX}/facts/{fact_id}", json=body, headers=MUTATION_HEADERS
    )


def _create(harness, **overrides) -> dict:
    response = _post(harness, "/facts", _content(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def test_fact_attachment_targets_are_read_only_and_report_existing_membership(api_worker) -> None:
    before = api_worker.client.get(f"{API_PREFIX}/facts/attachment-targets")
    assert before.status_code == 200, before.text
    profiles = before.json()["profiles"]
    assert profiles
    target_profile = next(item for item in profiles if item["profile"] == "tech-sales")
    target_section = target_profile["sections"][0]
    assert {"section", "label", "attached", "pinned"} <= target_section.keys()
    assert target_section["attached"] is False

    created = _create(api_worker)
    fact_id = created["fact"]["fact_id"]
    attached = _post(
        api_worker,
        f"/facts/{fact_id}/attachments",
        {
            "profile": target_profile["profile"],
            "section": target_section["section"],
            "pin": True,
        },
    )
    assert attached.status_code == 201, attached.text

    after = api_worker.client.get(
        f"{API_PREFIX}/facts/attachment-targets", params={"fact_id": fact_id}
    )
    assert after.status_code == 200, after.text
    profile = next(item for item in after.json()["profiles"] if item["profile"] == "tech-sales")
    section = next(
        item for item in profile["sections"] if item["section"] == target_section["section"]
    )
    assert section["attached"] is True
    assert section["pinned"] is True

    missing = api_worker.client.get(
        f"{API_PREFIX}/facts/attachment-targets", params={"fact_id": "does-not-exist"}
    )
    assert missing.status_code == 404, missing.text


def test_fact_http_refusals_preserve_the_fact(api_worker) -> None:
    """Transport and lifecycle refusals leave the source fact unchanged."""
    # product-spec.md §17: the UI never creates fact IDs.
    chosen_identity = _post(
        api_worker,
        "/facts",
        _content(fact_id="situational.postgres"),
    )
    assert chosen_identity.status_code == 422, chosen_identity.text

    created = _create(api_worker)
    fact_id = created["fact"]["fact_id"]

    refusals = [
        (_post(api_worker, f"/facts/{fact_id}/delete", {}), 412),
        (_patch(api_worker, fact_id, {}), 412),
        (_patch(api_worker, fact_id, {"meaning": None}), 422),
        (_patch(api_worker, fact_id, {"fact_id": "chosen"}), 422),
        (api_worker.client.get(f"{API_PREFIX}/facts/does-not-exist"), 404),
    ]
    for response, expected_status in refusals:
        assert response.status_code == expected_status, response.text
    assert (
        api_worker.services.knowledge_queries.show_fact(
            actor_of(api_worker.services), fact_id
        ).fact.status.value
        == "canonical"
    )


def test_an_edit_changes_only_the_fields_sent_and_clears_a_nulled_date(api_worker) -> None:
    created = _create(api_worker, effective_dates="2024")["fact"]

    reworded = _patch(api_worker, created["fact_id"], {"renderings": {"en": "PostgreSQL 17"}})
    assert reworded.status_code == 200, reworded.text
    assert reworded.json()["fact"] == {**created, "renderings": {"en": "PostgreSQL 17"}}

    cleared = _patch(api_worker, created["fact_id"], {"effective_dates": None})
    assert cleared.json()["fact"]["effective_dates"] is None
