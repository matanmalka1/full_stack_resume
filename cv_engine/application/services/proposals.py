"""What an AI Proposal must survive before any of it becomes state.

Invariant 13 says AI output is a Proposal and deterministic policy decides what becomes
state. The policy is about where wording comes from, not about how it reads: a line the
AI writes is linked to facts it was given, in a slot whose wording is the AI's to
write. A line that breaks this leaves the document as it was - the AI call log keeps
what was answered - and a Proposal none of whose lines can be used is refused whole.

Whether the facts carry the wording is for the user to read. Nothing here asks.
"""

from __future__ import annotations

from ...domain.contracts.drafts import DraftDocument
from ...domain.contracts.knowledge import FactStatus
from ...domain.contracts.providers import ProposedClaim
from ...domain.drafts import EDITABLE_STYLES, apply_claim_edit, draft_claims
from ...domain.facts import FactStore
from ..errors import ProposalRejected


def fact_context(facts: FactStore, fact_ids: list[str], language: str) -> list[dict[str, object]]:
    """The minimal description of one fact a task needs to write about it.

    Meaning, rendering, tags, and the ID. Not provenance, not lifecycle status,
    not the source file - a task that does not need them cannot leak them, and
    architecture §11 gives each task minimal allowed context rather than the
    fact store.
    """
    context: list[dict[str, object]] = []
    for fact_id in fact_ids:
        try:
            fact = facts.get(fact_id, canonical_only=True)
        except ValueError:
            continue
        context.append(
            {
                "fact_id": fact.fact_id,
                "meaning": fact.meaning,
                "rendering": facts.rendering(fact.fact_id, language),
                "tags": list(fact.tags),
                "style": fact.resume_style,
            }
        )
    return context


def analysis_fact_context(facts: FactStore) -> list[dict[str, object]]:
    """Every canonical fact an extraction may cite, as little of it as possible.

    Meaning, tags, and the one structured numeric field a threshold can be
    traced to (`effective_dates`) - no renderings, because analysis writes no
    wording, and no provenance or lifecycle, for the reason `fact_context`
    gives. The pool is the whole canonical fact store rather than a Profile's
    allowed facts: which requirements the candidate meets is decided before
    and independently of which Profile presents them, exactly as
    `verify_and_cover_extraction` decides it against the whole store.
    """
    return [
        {
            "fact_id": fact.fact_id,
            "meaning": fact.meaning,
            "tags": list(fact.tags),
            "effective_dates": fact.effective_dates,
        }
        for fact in facts.facts.values()
        if fact.status is FactStatus.CANONICAL
    ]


def apply_proposed_claims(
    draft: DraftDocument,
    proposed: list[ProposedClaim],
    facts: FactStore,
    allowed: set[str],
    *,
    task: str,
) -> tuple[DraftDocument, list[str]]:
    """The draft with every usable proposed line applied, and those lines' IDs.

    A line is usable when it names a line of this draft, links at least one fact and
    none outside `allowed` - the plan and the Profile decide what this document may
    contain, not the provider - and says something. A line returned unchanged is
    usable and changes nothing. Two kinds of line are never the AI's to reword:
    structure (headings, dates, contacts, the headline), and a line the user wrote
    without linking a fact, since AI wording could not be linked to what it was
    written from. One unusable line costs only itself.
    """
    held = {claim.claim_id: claim for claim in draft_claims(draft)}
    updated = draft
    used: list[str] = []
    for claim in proposed:
        current = held.get(str(claim.claim_id))
        if current is None:
            continue
        if claim.text == current.text and list(claim.fact_ids) == current.fact_ids:
            used.append(current.claim_id)
            continue
        if (
            current.style not in EDITABLE_STYLES
            or not current.fact_ids
            or not claim.fact_ids
            or not set(claim.fact_ids) <= allowed
            or not claim.text.strip()
        ):
            continue
        updated = apply_claim_edit(
            updated, current.claim_id, list(claim.fact_ids), facts, text=claim.text
        )
        used.append(current.claim_id)
    if not used:
        raise ProposalRejected(f"{task} proposed no line this document can use")
    return updated, used
