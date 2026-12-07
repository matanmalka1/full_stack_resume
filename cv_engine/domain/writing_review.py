"""Semantic writing review: what the AI reviewer may say, and what the engine keeps.

Whether a line opens weakly, speaks in the first person, lists a duty instead of a
result, or says nothing specific is a reading of meaning, in English and in Hebrew
alike, so a provider makes that call (`review_writing`). The mechanical checks - em
dashes, line length, repeated openers, date formats - stay in `writing_style.py`.

A finding is advice only, like every writing-style finding: it never blocks approval
and never changes the document. The engine keeps a finding only when it names a prose
line the reviewed document holds, with a code from the closed vocabulary below, and
keeps one finding per line and code.
"""

from __future__ import annotations

from typing import Literal

from .contracts.base import StrictModel
from .contracts.drafts import ClaimLine, DraftDocument

#: What a reviewer may find. Closed, so a client can explain each in its own words.
WritingReviewCode = Literal[
    # Opens with proximity to the work ("responsible for", "עזרתי ב...") instead of an act.
    "weak-opener",
    # Written in the first person ("I", "my", "ניהלתי") where a CV line has no subject.
    "first-person",
    # States a duty or a role's scope without what came of it.
    "duty-not-result",
    # Generic wording a reader cannot picture or check ("various tasks", "many projects").
    "vague",
]

#: The claim styles a reviewer reads. Headings, dates and contacts are structure.
REVIEWABLE_STYLES = frozenset({"paragraph", "bullet", "item"})

#: The longest note kept; a longer one is cut, not dropped.
NOTE_MAX_CHARACTERS = 300


class ProposedWritingFinding(StrictModel):
    claim_id: str
    code: WritingReviewCode
    #: One short sentence on what to change, in Hebrew.
    note: str


class WritingReviewProposal(StrictModel):
    """`review_writing`: findings about the document's prose lines; empty when none."""

    findings: list[ProposedWritingFinding]


class WritingReviewFinding(StrictModel):
    claim_id: str
    code: WritingReviewCode
    note: str
    #: The line as it read when it was reviewed.
    text: str


def reviewable_claims(draft: DraftDocument) -> list[ClaimLine]:
    """The prose lines a reviewer is sent, in document order."""
    return [
        claim
        for section in draft.sections
        for claim in section.claims
        if claim.style in REVIEWABLE_STYLES
    ]


def accepted_findings(
    draft: DraftDocument, proposal: WritingReviewProposal
) -> list[WritingReviewFinding]:
    """The proposal's findings the engine can stand behind, in document order.

    A finding about a line that is not a prose line of this document is dropped; so is
    a repeat of a line and code already kept, and a finding with an empty note.
    """
    lines = {claim.claim_id: claim for claim in reviewable_claims(draft)}
    order = {claim_id: index for index, claim_id in enumerate(lines)}
    kept: dict[tuple[str, str], WritingReviewFinding] = {}
    for proposed in proposal.findings:
        claim = lines.get(proposed.claim_id)
        note = " ".join(proposed.note.split())[:NOTE_MAX_CHARACTERS]
        key = (proposed.claim_id, proposed.code)
        if claim is None or not note or key in kept:
            continue
        kept[key] = WritingReviewFinding(
            claim_id=claim.claim_id, code=proposed.code, note=note, text=claim.text
        )
    return sorted(kept.values(), key=lambda finding: order[finding.claim_id])
