from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ..util import normalized_text
from .candidate import contact_href
from .contracts.drafts import DraftDocument
from .contracts.knowledge import CandidateContext, Profile, filing_role
from .contracts.validation import ValidationIssue, ValidationReport
from .date_display import displayed_claim_text
from .templates import section_columns, without_empty_sections

RENDER_VALIDATION_GROUPS = (
    "render",
    "page_count",
    "pdf",
    "ats",
    "links",
    "visual",
    "direction",
    "filename",
)

# What an extractor emits for a glyph whose font maps to no character.
GARBLED_GLYPH = re.compile(r"\(cid:\d+\)|\ufffd")


@dataclass(frozen=True, slots=True)
class RenderGeometry:
    scroll_width: int | float
    client_width: int | float
    scroll_height: int | float
    client_height: int | float
    offenders: list[str]
    direction: str | None
    links: list[str]
    raw: dict[str, Any]


@dataclass(frozen=True, slots=True)
class RenderEvidence:
    html_path: str
    html_exists: bool
    html_size: int
    html_text: str
    pdf_path: str
    pdf_name: str
    pdf_exists: bool
    pdf_size: int
    pdf_error: str | None
    page_count: int
    extracted_text: str
    # The same PDF read by pdfminer's layout analysis, which groups glyphs into words
    # by their spacing, as ATS parsers do; pypdf reads the text runs as drawn.
    layout_text: str
    pdf_sha256: str | None
    geometry: RenderGeometry


def page_limit(profile: Profile) -> int:
    """How many pages a CV built for `profile` may run to."""
    return 2 if profile.allow_two_pages else 1


def normalized_role_filename(role: str, candidate: CandidateContext) -> str:
    """The delivered PDF's filename. A Profile refuses a role that cleans to nothing."""
    cleaned = filing_role(role)
    if not cleaned:
        raise ValueError(f"role {role!r} leaves no filename once cleaned")
    return f"{candidate.resolved_filename_name} - {cleaned} - CV.pdf"


def validate_render_evidence(
    draft: DraftDocument,
    profile: Profile,
    evidence: RenderEvidence,
    candidate: CandidateContext,
    template: str | None = None,
) -> ValidationReport:
    draft = without_empty_sections(draft)
    groups: dict[str, bool] = dict.fromkeys(RENDER_VALIDATION_GROUPS, True)
    issues: list[ValidationIssue] = []
    if not evidence.html_exists or evidence.html_size == 0:
        groups["render"] = False
        issues.append(
            ValidationIssue(group="render", code="html-missing", message=evidence.html_path)
        )
    if not evidence.pdf_exists or evidence.pdf_size == 0:
        groups["pdf"] = False
        issues.append(ValidationIssue(group="pdf", code="pdf-missing", message=evidence.pdf_path))
        return ValidationReport.from_findings(groups=groups, issues=issues)

    if evidence.pdf_error is not None:
        groups["pdf"] = False
        issues.append(ValidationIssue(group="pdf", code="pdf-corrupt", message=evidence.pdf_error))

    maximum = page_limit(profile)
    if evidence.page_count < 1 or evidence.page_count > maximum:
        groups["page_count"] = False
        issues.append(
            ValidationIssue(
                group="page_count",
                code="page-count",
                message=f"{evidence.page_count} pages; maximum {maximum}",
            )
        )

    # A claim is looked for as it is displayed: a Hebrew date line shows its numeric
    # form, never the month names its claim holds (see `date_display`).
    section_claims = [claim for section in draft.sections for claim in section.claims]
    claim_texts = [draft.headline.text, *(claim.text for claim in draft.contacts)]
    claim_texts.extend(
        displayed_claim_text(claim.style, claim.text, draft.language) for claim in section_claims
    )
    normalized_pdf = normalized_text(evidence.extracted_text)
    found = sum(
        _claim_recoverable(text, normalized_pdf, draft.language == "he") for text in claim_texts
    )
    coverage = found / len(claim_texts) if claim_texts else 0
    if coverage < 0.9:
        groups["ats"] = False
        issues.append(
            ValidationIssue(
                group="ats",
                code="text-coverage",
                message=f"PDF text coverage is {coverage:.1%}",
            )
        )

    # A section heading must come out of both readings as a line of its own: spaced
    # letters ("E D U C AT I O N") pass pypdf but leave an ATS without the section.
    extractions = (evidence.extracted_text, evidence.layout_text)
    broken_headings = [
        section.name
        for section in draft.sections
        if not all(_heading_line_found(section.name, text) for text in extractions)
    ]
    if broken_headings:
        groups["ats"] = False
        issues.append(
            ValidationIssue(
                group="ats",
                code="section-headings",
                message="Headings not extracted as one line: " + "; ".join(broken_headings),
            )
        )
    garbled = sum(len(GARBLED_GLYPH.findall(text)) for text in extractions)
    if garbled:
        groups["ats"] = False
        issues.append(
            ValidationIssue(
                group="ats",
                code="garbled-text",
                message=f"{garbled} glyphs extracted without a character",
            )
        )

    # An ATS assigns a line to the heading read before it, so the body must come out
    # in document order: each heading, then its lines. pdfminer's default layout
    # clusters a short right-aligned Hebrew heading after the full-width lines below
    # it, and no CSS changes that, so a Hebrew document is ordered by pypdf alone.
    # A heading already reported as broken has no place to be ordered from. In a
    # two-column template each column reads in its own order; the two may interleave.
    columns = [
        [
            line
            for section in column
            for line in (
                *([] if section.name in broken_headings else [section.name]),
                *(
                    displayed_claim_text(claim.style, claim.text, draft.language)
                    for claim in section.claims
                ),
            )
        ]
        for column in section_columns(draft, template)
    ]
    readings = extractions[:1] if draft.language == "he" else extractions
    out_of_order = list(
        dict.fromkeys(
            line
            for text in readings
            for column in columns
            for line in _lines_out_of_order(column, text)
        )
    )
    if out_of_order:
        groups["ats"] = False
        issues.append(
            ValidationIssue(
                group="ats",
                code="reading-order",
                message="Read before the line above it: " + "; ".join(out_of_order),
            )
        )

    # Coverage tolerates bidi reordering, which is right for prose and fatal for a
    # date range: an ATS reads experience from the range as one run. Each date line
    # must be extracted whole, differing at most in whitespace.
    compact_pdf = _without_whitespace(normalized_pdf)
    dates = [
        displayed_claim_text(claim.style, claim.text, draft.language)
        for claim in section_claims
        if claim.style == "date"
    ]
    broken_dates = [
        date for date in dates if _without_whitespace(normalized_text(date)) not in compact_pdf
    ]
    if broken_dates:
        groups["ats"] = False
        issues.append(
            ValidationIssue(
                group="ats",
                code="date-range",
                message="Dates not extracted as one run: " + "; ".join(broken_dates),
            )
        )

    expected_links = {
        href
        for claim in draft.contacts
        if (href := contact_href(candidate, claim.fact_ids[0], claim.text)) is not None
    }
    actual_links = {value.rstrip("/") for value in evidence.geometry.links}
    if not {value.rstrip("/") for value in expected_links}.issubset(actual_links):
        groups["links"] = False
        issues.append(
            ValidationIssue(
                group="links",
                code="link-targets",
                message=f"found {sorted(actual_links)}",
            )
        )

    if (
        evidence.geometry.scroll_width > evidence.geometry.client_width + 1
        or evidence.geometry.offenders
    ):
        groups["visual"] = False
        issues.append(
            ValidationIssue(
                group="visual",
                code="overflow",
                message=str(evidence.geometry.offenders),
            )
        )
    expected_dir = "rtl" if draft.language == "he" else "ltr"
    if evidence.geometry.direction != expected_dir:
        groups["direction"] = False
        issues.append(
            ValidationIssue(
                group="direction",
                code="document-direction",
                message=str(evidence.geometry.direction),
            )
        )
    if draft.language == "he" and '<bdi dir="ltr">' not in evidence.html_text:
        groups["direction"] = False
        issues.append(
            ValidationIssue(
                group="direction",
                code="mixed-direction-isolation",
                message="No LTR isolation was rendered.",
            )
        )

    expected_filename = normalized_role_filename(profile.normalized_role, candidate)
    if evidence.pdf_name != expected_filename:
        groups["filename"] = False
        issues.append(
            ValidationIssue(
                group="filename",
                code="filename",
                message=f"expected {expected_filename}",
            )
        )

    return ValidationReport.from_findings(
        groups=groups,
        issues=issues,
        evidence={
            "page_count": evidence.page_count,
            "ats_claim_coverage": coverage,
            "pdf_sha256": evidence.pdf_sha256,
            "geometry": evidence.geometry.raw,
        },
    )


def _claim_recoverable(text: str, normalized_pdf: str, rtl: bool) -> bool:
    if not rtl:
        return normalized_text(text) in normalized_pdf
    # PDF extractors commonly reorder adjacent RTL narrative and isolated LTR tokens
    # (dates, percentages, B2B, product names). Requiring phrase order would reject a
    # readable tagged PDF. Require nearly every meaningful source token instead.
    tokens = [
        token.casefold()
        for token in re.findall(r"[\u0590-\u05ff]+|[A-Za-z]+|\d+", text)
        if len(token) > 1 or token.isdigit()
    ]
    if not tokens:
        return False
    recovered = sum(token in normalized_pdf for token in tokens)
    return recovered / len(tokens) >= 0.9


def _heading_line_found(heading: str, extracted: str) -> bool:
    # pdfminer applies no bidi algorithm, so a Hebrew line comes out in visual order,
    # its characters reversed; that is still the whole heading on one line.
    expected = normalized_text(heading)
    lines = {normalized_text(line) for line in extracted.splitlines()}
    return expected in lines or expected[::-1] in lines


_ORDER_TOKEN = re.compile(r"[֐-׿]+|[^\W_֐-׿]+")


def _order_tokens(value: str) -> list[str]:
    return [
        token
        for token in _ORDER_TOKEN.findall(value.casefold())
        if len(token) > 1 or token.isdigit()
    ]


def _lines_out_of_order(lines: list[str], extracted: str) -> list[str]:
    """The lines found in `extracted` only before the line expected above them.

    A line is located by its rarest token, at its first occurrence after the line
    before it; bidi reordering within a line moves no token past a neighbour line.
    A line with no token in the text is skipped: coverage reports a missing line.
    """
    positions: dict[str, list[int]] = {}
    for index, token in enumerate(_order_tokens(extracted)):
        positions.setdefault(token, []).append(index)
    late: list[str] = []
    last = -1
    for line in lines:
        present = [token for token in _order_tokens(line) if token in positions]
        if not present:
            continue
        anchor = min(present, key=lambda token: len(positions[token]))
        following = next((index for index in positions[anchor] if index > last), None)
        if following is None:
            late.append(line)
        else:
            last = following
    return late


def _without_whitespace(value: str) -> str:
    return re.sub(r"\s+", "", value)
