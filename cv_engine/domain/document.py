"""The CV document's basis and the states derived from it (state-and-use-cases.md §3–§5).

Everything here is computed on read. `document_hash` is the one value that is also
stored, because commands compare it as the document's concurrency token; the basis
and every state are derived from the stored document and the Knowledge loaded with it,
so a change to either is visible on the next read without any write.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Any

from ..util import canonical_json, sha256_text
from .contracts.document import CVDocument
from .contracts.drafts import DraftDocument
from .contracts.knowledge import Fact


class PreparationState(StrEnum):
    NEEDS_ANALYSIS = "needs_analysis"
    READY_TO_DRAFT = "ready_to_draft"
    DRAFT_IN_PROGRESS = "draft_in_progress"
    APPROVED = "approved"
    READY = "ready"


class DocumentState(StrEnum):
    NONE = "none"
    DRAFT = "draft"
    APPROVED = "approved"
    READY = "ready"


class ContentCheck(StrEnum):
    NONE = "none"
    OUTDATED = "outdated"
    PASSED = "passed"


def document_hash(
    analysis_id: str, content: DraftDocument | None, template: str | None = None
) -> str:
    """The document's concurrency token.

    A chosen template is part of it, so a command that read the document before a
    template change is refused; the track's own template (`None`) adds nothing, so a
    document that never chose one keeps the hash it had before templates could be
    chosen. Without a template it is also the part of the basis the document owns.
    """
    hashed: dict[str, object] = {
        "analysis_id": analysis_id,
        "content": None if content is None else content.model_dump(mode="json"),
    }
    if template is not None:
        hashed["template"] = template
    return sha256_text(canonical_json(hashed))


def dependent_fact_ids(content: DraftDocument | None) -> frozenset[str]:
    """The facts the document depends on: every fact its claims link.

    The same set decides `facts_hash` and the fact review reasons (§7), so a fact can
    never block a document without also being able to change its basis. A document
    without content depends on no fact.
    """
    if content is None:
        return frozenset()
    claims = [
        content.headline,
        *content.contacts,
        *(claim for section in content.sections for claim in section.claims),
    ]
    return frozenset(fact_id for claim in claims for fact_id in claim.fact_ids)


def facts_hash(fact_ids: Iterable[str], facts: Mapping[str, Fact]) -> str:
    """Hash the current state of every named fact, including its lifecycle status.

    Where the fact is stored (`source_file`) is not part of it; everything the fact
    says is. A fact that no longer resolves is entered as missing rather than skipped,
    so losing a fact changes the hash.
    """
    entries: list[dict[str, Any]] = []
    for fact_id in sorted(set(fact_ids)):
        fact = facts.get(fact_id)
        if fact is None:
            entries.append({"fact_id": fact_id, "missing": True})
        else:
            entries.append(fact.model_dump(mode="json", exclude={"source_file"}))
    return sha256_text(canonical_json(entries))


def basis(document: CVDocument, facts: Mapping[str, Fact]) -> str:
    """What the content check and approval vouch for: the content, its analysis pin,
    and its facts. The template is not part of it, since neither reads it."""
    content = document_hash(document.analysis_id, document.content)
    dependent = dependent_fact_ids(document.content)
    return sha256_text(f"{content}:{facts_hash(dependent, facts)}")


def render_basis(document: CVDocument, current_basis: str) -> str:
    """What a render vouches for: the basis in the document's template.

    The track's own template (`None`) adds nothing, so a document that never chose
    one keeps the stamps it had before the template left the basis.
    """
    if document.template is None:
        return current_basis
    return sha256_text(f"{current_basis}:{document.template}")


def document_state(document: CVDocument | None, current_basis: str | None) -> DocumentState:
    if document is None:
        return DocumentState.NONE
    if current_basis is None or document.approved_basis != current_basis:
        return DocumentState.DRAFT
    if document.rendered_basis == render_basis(document, current_basis):
        return DocumentState.READY
    return DocumentState.APPROVED


def current_approved_at(document: CVDocument | None, state: PreparationState) -> str | None:
    """When the approval in force was given; null when no approval is in force (§9).

    `approved_at` stays stored after the basis moves on, but an outdated approval
    approves nothing, so a read does not report its time as if it did.
    """
    if document is None or state not in {PreparationState.APPROVED, PreparationState.READY}:
        return None
    return document.approved_at


def content_check(document: CVDocument | None, current_basis: str | None) -> ContentCheck:
    if document is None or document.content is None or document.checked_basis is None:
        return ContentCheck.NONE
    # A check reports warnings and never fails, so a stored failure is a report from when
    # it could: it no longer says anything about the document, and is checked again.
    if document.checked_basis != current_basis or not document.passed:
        return ContentCheck.OUTDATED
    return ContentCheck.PASSED


def preparation_state(document: CVDocument | None, current_basis: str | None) -> PreparationState:
    if document is None:
        return PreparationState.NEEDS_ANALYSIS
    if document.content is None:
        return PreparationState.READY_TO_DRAFT
    state = document_state(document, current_basis)
    if state is DocumentState.READY:
        return PreparationState.READY
    if state is DocumentState.APPROVED:
        return PreparationState.APPROVED
    return PreparationState.DRAFT_IN_PROGRESS
