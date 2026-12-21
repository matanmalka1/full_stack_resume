"""The content check: every finding is a warning, and none of them asks for proof."""

from __future__ import annotations

from cv_engine.application.queries.mappers import draft_outline_view
from cv_engine.domain.contracts.drafts import ClaimLine, DraftDocument
from cv_engine.domain.contracts.validation import ValidationReport
from cv_engine.domain.drafts import add_claim, apply_claim_edit
from cv_engine.domain.validation import content_warnings

JOB = "Account Manager retention portfolio customer relationships"


def _codes(report: ValidationReport) -> set[str]:
    assert report.passed, report.model_dump()
    assert not any(issue.hard for issue in report.issues)
    return {issue.code for issue in report.issues}


def test_a_generated_draft_has_nothing_unlinked_or_misplaced(draft_factory) -> None:
    facts, profile, _analysis, draft, _markdown = draft_factory(JOB)

    report = content_warnings(draft, facts, profile)

    assert not _codes(report) & {
        "unlinked-claim",
        "role-block-empty",
        "role-claim-misplaced",
        "unsafe-headline",
    }
    assert report.evidence["claim_count"] > 10
    assert report.report_schema_version == "2.0"
    assert set(report.groups) == {"content", "structure", "headline_safety"}


def test_a_headline_the_profile_does_not_offer_is_a_warning(draft_factory) -> None:
    facts, profile, _analysis, draft, _markdown = draft_factory(
        "Python backend developer API React", profile_override="development"
    )
    links = list(draft.headline.fact_ids)
    edited = apply_claim_edit(
        draft, draft.headline.claim_id, links, facts, text="Invented Executive Seniority"
    )
    assert edited.headline.claim_type == "headline"
    assert "unsafe-headline" in _codes(content_warnings(edited, facts, profile))

    restored = apply_claim_edit(
        edited, draft.headline.claim_id, links, facts, text=profile.safe_headlines[0]
    )
    assert "unsafe-headline" not in _codes(content_warnings(restored, facts, profile))


def test_free_text_is_kept_as_written_and_only_a_missing_link_is_noted(draft_factory) -> None:
    """Wording its facts do not carry is the user's to judge; nothing reports on it."""
    facts, profile, _analysis, draft, _markdown = draft_factory(JOB)
    section = next(s for s in draft.sections if any(c.style == "bullet" for c in s.claims))
    claim = next(claim for claim in section.claims if claim.style == "bullet")
    before = _codes(content_warnings(draft, facts, profile))

    text = "Delivered 300% improvement in direct SaaS sales."
    linked = apply_claim_edit(draft, claim.claim_id, list(claim.fact_ids), facts, text=text)
    [written] = [c for s in linked.sections for c in s.claims if c.claim_id == claim.claim_id]
    assert (written.text, written.claim_type) == (text, "written")
    assert written.fact_ids == claim.fact_ids
    assert _codes(content_warnings(linked, facts, profile)) <= before

    added, claim_id = add_claim(draft, section.name, "A line of my own.")
    [mine] = [c for s in added.sections for c in s.claims if c.claim_id == claim_id]
    assert (mine.claim_type, mine.fact_ids) == ("written", [])
    assert _codes(content_warnings(added, facts, profile)) == before | {"unlinked-claim"}


def test_retyping_a_facts_own_wording_is_canonical_again(draft_factory) -> None:
    facts, _profile, _analysis, draft, _markdown = draft_factory(JOB)
    claim = next(
        claim
        for section in draft.sections
        for claim in section.claims
        if claim.claim_type == "canonical" and claim.style == "bullet"
    )
    links = list(claim.fact_ids)
    edited = apply_claim_edit(draft, claim.claim_id, links, facts, text="Something else")
    restored = apply_claim_edit(edited, claim.claim_id, links, facts, text=claim.text)
    assert claim in [c for section in restored.sections for c in section.claims]


def test_a_bullet_under_another_role_and_an_empty_role_are_warnings(draft_factory) -> None:
    """Budgets, tags and pins are guidance and are not reported at all (product-spec §10)."""
    facts, profile, _analysis, draft, _markdown = draft_factory(
        "Sales Manager team leader coaching forecast"
    )
    budgets = {spec.name_en: spec.max_claims for spec in profile.sections}
    assert any(
        budgets.get(section.name) is not None and len(section.claims) > budgets[section.name]
        for section in draft.sections
    ), "fixture overruns no budget"

    def is_title(claim: ClaimLine) -> bool:
        return claim.style == "heading" and any(
            "historical-title" in facts.get(fact_id).tags for fact_id in claim.fact_ids
        )

    section = next(s for s in draft.sections if sum(is_title(c) for c in s.claims) >= 2)
    first, second = [i for i, claim in enumerate(section.claims) if is_title(claim)][:2]
    bullet = next(i for i in range(first + 1, second) if section.claims[i].style == "bullet")
    moved = section.claims.pop(bullet)
    section.claims.insert(second, moved)

    report = content_warnings(draft, facts, profile)
    assert "role-claim-misplaced" in _codes(report)
    issue = next(issue for issue in report.issues if issue.code == "role-claim-misplaced")
    assert moved.claim_id in issue.message

    section.claims = [c for c in section.claims if c.style in {"heading", "date"}]
    assert "role-block-empty" in _codes(content_warnings(draft, facts, profile))


def test_a_document_saved_while_wording_needed_proof_still_reads(draft_factory) -> None:
    """Its stored lines keep their old types, so its hash and approval stand; a reader
    sees ordinary written lines, and neither blocks nor is reported on."""
    facts, profile, _analysis, draft, _markdown = draft_factory(JOB)
    section = next(s for s in draft.sections if sum(c.style == "bullet" for c in s.claims) >= 2)
    first, second = [i for i, c in enumerate(section.claims) if c.style == "bullet"][:2]
    stored = draft.model_dump(mode="json")
    lines = next(s for s in stored["sections"] if s["name"] == section.name)["claims"]
    lines[first] |= {"claim_type": "pending", "pending_reason": "no fact carries it"}
    lines[second] |= {
        "claim_type": "reviewed",
        "review_evidence": {
            "policy_version": "semantic-claim-support-v1",
            "ai_call_id": "call-1",
            "input_hash": "hash",
            "assertions": [{"claim_quote": "q", "fact_ids": ["f"], "source_quotes": ["q"]}],
        },
    }

    loaded = DraftDocument.model_validate(stored)

    assert loaded.model_dump(mode="json") == stored
    outline = draft_outline_view(loaded)
    shown = next(s for s in outline.sections if s.name == section.name).claims
    assert [shown[first].claim_type, shown[second].claim_type] == ["written", "written"]
    before = _codes(content_warnings(draft, facts, profile))
    assert _codes(content_warnings(loaded, facts, profile)) == before
