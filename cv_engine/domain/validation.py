"""The content check: what is worth a second look before the document is approved.

Every finding is a warning. The user decides what their CV says, so nothing here - an
unlinked line, a role left without bullets, a headline the Profile does not offer -
withholds approval or a render. Nothing asks whether a line's facts carry its wording.
"""

from __future__ import annotations

from collections.abc import Iterator

from .contracts.drafts import DraftDocument
from .contracts.knowledge import Profile
from .contracts.validation import ValidationIssue, ValidationReport
from .drafts import draft_claims
from .facts import FactStore
from .frame import dangling_heading, misplaced_role_claims
from .writing_style import writing_findings

GROUPS = ("content", "structure", "headline_safety")


def _warning(group: str, code: str, message: str) -> ValidationIssue:
    return ValidationIssue(group=group, code=code, message=message, hard=False)


def _unlinked_lines(draft: DraftDocument) -> Iterator[ValidationIssue]:
    """Lines no fact stands behind: the user's own text, which they may want as a fact."""
    for section in draft.sections:
        for claim in section.claims:
            if not claim.fact_ids:
                yield _warning("content", "unlinked-claim", claim.text)


def _role_blocks(
    draft: DraftDocument, facts: FactStore, profile: Profile
) -> Iterator[ValidationIssue]:
    """A role title nothing follows, and a line sitting under another role's title."""
    specs = {
        (spec.name_he if draft.language == "he" else spec.name_en): spec
        for spec in profile.sections
    }
    for section in draft.sections:
        empty = dangling_heading(section.claims)
        if empty:
            yield _warning(
                "structure",
                "role-block-empty",
                f"{section.name}: heading {empty} has no claims under it",
            )
        spec = specs.get(section.name)
        misplaced = misplaced_role_claims(section.claims, spec, facts) if spec is not None else []
        if misplaced:
            yield _warning(
                "structure",
                "role-claim-misplaced",
                f"{section.name}: claims under a role their facts do not belong to: {misplaced}",
            )


def content_warnings(draft: DraftDocument, facts: FactStore, profile: Profile) -> ValidationReport:
    """The content check's report. It always passes; what it found is in `issues`."""
    issues = [*_unlinked_lines(draft), *_role_blocks(draft, facts, profile)]
    if draft.headline.text not in profile.safe_headlines:
        issues.append(_warning("headline_safety", "unsafe-headline", draft.headline.text))
    issues += [
        _warning("content", finding.code, finding.message) for finding in writing_findings(draft)
    ]
    claims = draft_claims(draft)
    return ValidationReport.from_findings(
        groups=dict.fromkeys(GROUPS, True),
        issues=issues,
        evidence={
            "claim_count": len(claims),
            "fact_count": len({fact_id for claim in claims for fact_id in claim.fact_ids}),
        },
    )
