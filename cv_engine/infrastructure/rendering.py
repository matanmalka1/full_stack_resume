from __future__ import annotations

import html
import json
import re
import tempfile
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from markupsafe import Markup
from pdfminer.high_level import extract_text as layout_extract_text
from pypdf import PdfReader

from ..application.errors import InfrastructureFailure
from ..domain.candidate import contact_href
from ..domain.contracts.drafts import ClaimLine, ClaimStyle, DraftDocument, ResumeSection
from ..domain.contracts.knowledge import (
    CandidateContext,
    Profile,
)
from ..domain.contracts.taxonomy import Emphasis, ProfileName, Track
from ..domain.contracts.validation import ValidationReport
from ..domain.date_display import numeric_date
from ..domain.render_validation import (
    RenderEvidence,
    RenderGeometry,
    normalized_role_filename,
    validate_render_evidence,
)
from ..domain.render_validation import (
    _claim_recoverable as _claim_recoverable,
)
from ..domain.templates import (
    SampleLanguage,
    is_side_section,
    section_columns,
    template_spec,
    without_empty_sections,
)
from ..util import sha256_file, sha256_text

MIXED_LTR = re.compile(
    r"(?:https?://\S+|[\w.+-]+@[\w.-]+|\+\d(?:[\d() .-]*\d)?|\b(?:B2B|CRM|ERP|KPIs?|SaaS|"
    r"Full-Stack(?: Development| Developer)?|"
    r"Priority ERP|Excel|WhatsApp|Teams|Python|FastAPI|React|PostgreSQL|API|APIs|PDF|CI/CD|OpenAPI|"
    r"GitHub Actions|Node\.js|TypeScript|JavaScript|Flask|Express|SQL|AWS EC2|LLM)\b|\d+(?:[.-]\d+)*%?)"
)


def _bidi(value: str, rtl: bool) -> Markup:
    escaped = html.escape(value)
    if not rtl:
        return Markup(escaped)
    parts: list[str] = []
    cursor = 0
    for match in MIXED_LTR.finditer(value):
        parts.append(html.escape(value[cursor : match.start()]))
        parts.append(f'<bdi dir="ltr">{html.escape(match.group(0))}</bdi>')
        cursor = match.end()
    parts.append(html.escape(value[cursor:]))
    return Markup("".join(parts))


def _emphasis_config(repo: Path, track: str) -> dict[str, Any]:
    """Read the track's render-time keyword emphasis settings.

    Emphasis is a rendering decision, so it lives here rather than in a fact.
    A track that configures nothing simply gets no emphasis.
    """
    # Tech Sales has its own factual Track, but deliberately shares the Sales
    # rendering schema. Looking for ``tech-sales.yaml`` silently disabled Sales
    # emphasis for the CVs that need commercial and technical terms to scan.
    rules_track = "sales" if track == "tech-sales" else track
    path = repo / "rendering" / "rules" / f"{rules_track}.yaml"
    if not path.is_file():
        return {}
    rules = json.loads(path.read_text(encoding="utf-8"))
    config = rules.get("keyword_emphasis") or {}
    terms = [term for term in config.get("terms", []) if term]
    if not terms:
        return {}
    # Longest first so "Node.js" wins the position that "Node" would also claim.
    pattern = "|".join(
        rf"\b{re.escape(term)}\b" if term[0].isalnum() and term[-1].isalnum() else re.escape(term)
        for term in sorted(terms, key=len, reverse=True)
    )
    return {
        "pattern": re.compile(pattern, re.IGNORECASE),
        "sections": frozenset(config.get("sections", ())),
        "styles": frozenset(config.get("styles", ("bullet",))),
        "max_groups": int(config.get("max_groups_per_line", 2)),
    }


def _layout_class(draft: DraftDocument) -> str:
    """Use a short Sales CV's page without risking dense documents.

    This changes presentation only. It never adds, removes, or rewrites a claim,
    and its thresholds are deterministic from the approved document.
    """
    if draft.track.value not in {"sales", "tech-sales"}:
        return ""
    claims = [claim for section in draft.sections for claim in section.claims]
    character_count = sum(len(claim.text) for claim in claims)
    if len(claims) <= 25 and character_count <= 2_000:
        return "spacious"
    if len(claims) > 32 or character_count > 2_700:
        return "compact"
    return ""


def _emphasis_spans(value: str, config: dict[str, Any]) -> list[tuple[int, int]]:
    """Character spans to emphasize, computed on the plain text.

    Neighbouring terms separated only by punctuation ("React, TypeScript") read
    as one thing to a scanning eye, so they merge into a single group before the
    per-line cap applies - otherwise a cap of two would split a list mid-phrase.
    """
    groups: list[list[int]] = []
    for match in config["pattern"].finditer(value):
        start, end = match.span()
        if groups and start - groups[-1][1] <= 2 and not value[groups[-1][1] : start].strip(" ,/&"):
            groups[-1][1] = end
            continue
        groups.append([start, end])
    return [(start, end) for start, end in groups[: config["max_groups"]]]


def _claim_html(claim: Any, rtl: bool, section_name: str, config: dict[str, Any]) -> Markup:
    """Escape first, then wrap emphasis around already-escaped segments.

    The emphasis never runs as a replacement over generated markup: spans are
    found in the plain text, each segment is escaped independently, and the tags
    are added between segments. A term that happens to look like markup is
    therefore still escaped, never interpreted.
    """
    if (
        not config
        or claim.style not in config["styles"]
        or (config["sections"] and section_name not in config["sections"])
    ):
        return _bidi(claim.text, rtl)
    value = claim.text
    parts: list[Markup] = []
    cursor = 0
    for start, end in _emphasis_spans(value, config):
        parts.append(_bidi(value[cursor:start], rtl))
        parts.append(Markup("<strong>") + _bidi(value[start:end], rtl) + Markup("</strong>"))
        cursor = end
    parts.append(_bidi(value[cursor:], rtl))
    return Markup("").join(parts)


def _section_claim_html(
    claim: Any, language: str, section_name: str, config: dict[str, Any]
) -> Markup:
    """A section line as it is rendered.

    A Hebrew date line that reads whole as dates is shown in its numeric form as one
    isolated left-to-right run, never split per token by `_bidi`: split, a PDF
    extractor scatters the range and an ATS cannot read it (see `date_display`).
    """
    rtl = language == "he"
    if rtl and claim.style == "date":
        numeric = numeric_date(claim.text, language)
        if numeric is not None:
            return Markup(f'<bdi dir="ltr">{html.escape(numeric)}</bdi>')
    return _claim_html(claim, rtl, section_name, config)


def _contact_html(claim: Any, rtl: bool, candidate: CandidateContext) -> Markup:
    text = claim.text
    href = contact_href(candidate, claim.fact_ids[0], text)
    if href is None:
        return _bidi(text, rtl)
    return Markup(f'<a href="{html.escape(href)}">{_bidi(text, rtl)}</a>')


def compose_html(
    draft: DraftDocument, repo: Path, candidate: CandidateContext, template: str | None = None
) -> str:
    """The rendered document itself, before anything decides where it lives.

    Split out of `render_html` so the editor's preview and the approved render
    are the same document produced the same way. A preview that composed its own
    HTML would be a second renderer, and the thing a user checked before
    approving would not be the thing that was approved.
    """
    draft = without_empty_sections(draft)
    rtl = draft.language == "he"
    spec = template_spec(template)
    if spec is not None:
        template_name = f"catalog/{spec.id}.html.j2"
    elif draft.track.value == "development":
        template_name = "development_ltr.html.j2"
    elif rtl:
        template_name = "sales_rtl.html.j2"
    else:
        template_name = "sales_ltr.html.j2"
    environment = Environment(
        loader=FileSystemLoader(repo / "rendering" / "templates"),
        autoescape=select_autoescape(("html", "j2")),
        undefined=StrictUndefined,
    )
    page = environment.get_template(template_name)
    emphasis = _emphasis_config(repo, draft.track.value)

    def section_view(section: Any) -> dict[str, Any]:
        return {
            "name": section.name,
            "claims": [
                {
                    "style": claim.style,
                    "html": _section_claim_html(claim, draft.language, section.name, emphasis),
                }
                for claim in section.claims
            ],
        }

    common = {
        "name": draft.name,
        "headline": _bidi(draft.headline.text, rtl),
        "headline_text": draft.headline.text,
        "contacts": [_contact_html(claim, rtl, candidate) for claim in draft.contacts],
    }
    if spec is None:
        return page.render(
            **common,
            layout_class=_layout_class(draft),
            sections=[section_view(section) for section in draft.sections],
        )
    name_first, _, name_rest = draft.name.partition(" ")
    return page.render(
        **common,
        lang=draft.language,
        dir="rtl" if rtl else "ltr",
        template=spec.id,
        marker=spec.marker,
        name_first=name_first,
        name_rest=name_rest,
        columns=[
            {
                "kind": "side" if column and is_side_section(column[0]) else "main",
                "sections": [section_view(section) for section in column],
            }
            for column in section_columns(draft, spec.id)
        ],
    )


#: Who the sample CV is about: a context with no links, so its contacts are plain text.
_SAMPLE_CANDIDATE = CandidateContext(
    context_version="template-sample",
    name_fact_id="sample.name",
    locale="en-IL",
    timezone="Asia/Jerusalem",
    contact_fact_ids=[],
)
#: The sample's track per language: the English one in the Development wording the
#: emphasis rules know, the Hebrew one in Sales, as the CVs a user writes are.
_SAMPLE_CLASSIFICATION = {
    "en": (Track.DEVELOPMENT, ProfileName.DEVELOPMENT, Emphasis.DEVELOPMENT_BALANCED),
    "he": (Track.SALES, ProfileName.ACCOUNT_MANAGER, Emphasis.ACCOUNT_GROWTH),
}


def sample_draft(repo: Path, language: SampleLanguage) -> DraftDocument:
    """A fictional CV (rendering/samples/template-sample.json) as a document.

    Presentation input for the template picker, not a record: it belongs to no
    Application, cites no fact, and is never stored or validated.
    """
    data = json.loads(
        (repo / "rendering" / "samples" / "template-sample.json").read_text(encoding="utf-8")
    )[language]
    track, profile, emphasis = _SAMPLE_CLASSIFICATION[language]

    def line(index: str, style: ClaimStyle, text: str) -> ClaimLine:
        return ClaimLine(
            claim_id=f"sample-{index}",
            style=style,
            text=text,
            fact_ids=[f"sample.{index}"],
            claim_type="canonical",
            text_hash=sha256_text(text),
        )

    return DraftDocument(
        application_id="template-sample",
        job_text_hash="0" * 64,
        job_analysis_id="template-sample",
        language=language,
        track=track,
        profile=profile,
        emphasis=emphasis,
        name=data["name"],
        headline=line("headline", "headline", data["headline"]),
        contacts=[
            line(f"contact-{index}", "contact", text) for index, text in enumerate(data["contacts"])
        ],
        sections=[
            ResumeSection(
                name=section["name"],
                claims=[
                    line(f"{number}-{index}", claim["style"], claim["text"])
                    for index, claim in enumerate(section["claims"])
                ],
            )
            for number, section in enumerate(data["sections"])
        ],
        fact_store_version="template-sample",
    )


def compose_sample_html(repo: Path, template: str | None, language: SampleLanguage) -> str:
    """The sample CV in one template, for the picker to show before a CV exists."""
    return compose_html(sample_draft(repo, language), repo, _SAMPLE_CANDIDATE, template)


def render_html(
    draft: DraftDocument,
    repo: Path,
    output_path: Path,
    candidate: CandidateContext,
    template: str | None = None,
) -> Path:
    rendered = compose_html(draft, repo, candidate, template)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        raise FileExistsError(f"refusing to overwrite rendered HTML: {output_path}")
    output_path.write_text(rendered, encoding="utf-8")
    return output_path


#: Stamped on every page of a preview PDF, outside the document's flow. A preview is
#: the real layout of content nobody has approved, so it must not be mistaken for -
#: or sent in place of - an approved CV.
PREVIEW_STAMP = "טיוטה — לא מאושרת · DRAFT, NOT APPROVED"
_PREVIEW_STAMP_HTML = (
    '<div aria-hidden="true" style="position:fixed;top:3mm;left:0;right:0;'
    "text-align:center;font:600 8pt sans-serif;color:#b42318;opacity:.7;"
    f'pointer-events:none">{html.escape(PREVIEW_STAMP)}</div>'
)


def stamp_preview(document: str) -> str:
    """The composed document with the draft stamp, which takes no space in the layout."""
    closing = document.rfind("</body>")
    if closing == -1:
        raise ValueError("composed CV document has no </body> to stamp")
    return document[:closing] + _PREVIEW_STAMP_HTML + document[closing:]


class BrowserUnavailableError(InfrastructureFailure):
    """The rendering browser could not be started in this environment."""


SANDBOX_SIGNATURES = (
    "bootstrap_check_in",
    "Permission denied (1100)",
    "kr == KERN_SUCCESS",
    "TransformProcessType",
    "RegisterApplication",
)


def _launch_failure_message(detail: str) -> str:
    lines = [f"Rendering browser failed to start: {detail.strip()}"]
    if any(signature in detail for signature in SANDBOX_SIGNATURES):
        lines.append(
            "The OS sandbox blocked the browser's Mach port registration. Chrome's "
            "--no-sandbox flag does not bypass this; it only disables Chrome's own sandbox."
        )
    else:
        lines.append(
            "Likely causes: browsers are not installed "
            "(./.venv/bin/python -m playwright install chromium), or an OS sandbox is "
            "blocking browser startup."
        )
    lines.append(
        "Run rendering outside the sandboxed session, or select the non-browser test "
        'subset with: pytest -m "not browser".'
    )
    return "\n".join(lines)


def _chrome_path() -> str | None:
    candidates = [
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
    ]
    return str(next((path for path in candidates if path.is_file()), "")) or None


def _isolated_route_handler(allowed_url: str):
    """Allow the one initial document request and abort every request after it."""
    initial_loaded = False

    def handle(route, request) -> None:
        nonlocal initial_loaded
        if not initial_loaded and request.url == allowed_url and request.is_navigation_request():
            initial_loaded = True
            route.continue_()
            return
        route.abort("blockedbyclient")

    return handle


def render_pdf(html_path: Path, pdf_path: Path) -> dict[str, Any]:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is required for PDF rendering") from exc
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_path.exists():
        raise FileExistsError("refusing to overwrite rendered PDF")
    with sync_playwright() as playwright:
        launch_options: dict[str, Any] = {"headless": True}
        chrome = _chrome_path()
        if chrome:
            launch_options["executable_path"] = chrome
        try:
            browser = playwright.chromium.launch(**launch_options)
        except Exception as exc:
            raise BrowserUnavailableError(_launch_failure_message(str(exc))) from exc
        try:
            context = browser.new_context(
                viewport={"width": 1123, "height": 1588}, device_scale_factor=1
            )
            allowed_url = html_path.resolve().as_uri()
            context.route("**/*", _isolated_route_handler(allowed_url))
            try:
                page = context.new_page()
                page.goto(allowed_url, wait_until="networkidle")
                geometry = page.evaluate("""() => {
                  const page = document.querySelector('[data-cv-page]');
                  const rect = page.getBoundingClientRect();
                  const offenders = [...document.querySelectorAll('.claim, h1, h2, .contacts')]
                    .filter(el => { const r = el.getBoundingClientRect(); return r.left < rect.left - 1 || r.right > rect.right + 1 || r.bottom > rect.bottom + 1; })
                    .map(el => el.textContent.trim().slice(0, 100));
                  return {scrollWidth: page.scrollWidth, clientWidth: page.clientWidth,
                          scrollHeight: page.scrollHeight, clientHeight: page.clientHeight,
                          offenders, dir: document.documentElement.dir,
                          links: [...document.querySelectorAll('a')].map(a => a.href)};
                }""")
                page.pdf(
                    path=str(pdf_path),
                    format="A4",
                    print_background=True,
                    prefer_css_page_size=True,
                )
            finally:
                context.close()
        finally:
            browser.close()
    return geometry


def validate_rendered(
    draft: DraftDocument,
    profile: Profile,
    html_path: Path,
    pdf_path: Path,
    geometry: dict[str, Any],
    candidate: CandidateContext,
    delivered_pdf_filename: str | None = None,
    template: str | None = None,
) -> ValidationReport:
    evidence = collect_render_evidence(
        draft,
        profile,
        html_path,
        pdf_path,
        geometry,
        candidate,
        delivered_pdf_filename,
    )
    return validate_render_evidence(draft, profile, evidence, candidate, template)


def collect_render_evidence(
    _draft: DraftDocument,
    _profile: Profile,
    html_path: Path,
    pdf_path: Path,
    geometry: dict[str, Any],
    _candidate: CandidateContext,
    delivered_pdf_filename: str | None = None,
) -> RenderEvidence:
    html_exists = html_path.is_file()
    html_size = html_path.stat().st_size if html_exists else 0
    pdf_exists = pdf_path.is_file()
    pdf_size = pdf_path.stat().st_size if pdf_exists else 0
    page_count = 0
    extracted = ""
    layout_text = ""
    pdf_error = None
    html_text = ""
    pdf_sha256 = None
    if pdf_exists and pdf_size:
        try:
            reader = PdfReader(str(pdf_path))
            page_count = len(reader.pages)
            extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
            layout_text = layout_extract_text(str(pdf_path))
        except Exception as exc:
            pdf_error = str(exc)
        html_text = html_path.read_text(encoding="utf-8")
        pdf_sha256 = sha256_file(pdf_path)

    return RenderEvidence(
        html_path=str(html_path),
        html_exists=html_exists,
        html_size=html_size,
        html_text=html_text,
        pdf_path=str(pdf_path),
        pdf_name=delivered_pdf_filename or pdf_path.name,
        pdf_exists=pdf_exists,
        pdf_size=pdf_size,
        pdf_error=pdf_error,
        page_count=page_count,
        extracted_text=extracted,
        layout_text=layout_text,
        pdf_sha256=pdf_sha256,
        geometry=RenderGeometry(
            scroll_width=geometry.get("scrollWidth", 0),
            client_width=geometry.get("clientWidth", 0),
            scroll_height=geometry.get("scrollHeight", 0),
            client_height=geometry.get("clientHeight", 0),
            offenders=geometry.get("offenders", []),
            direction=geometry.get("dir"),
            links=geometry.get("links", []),
            raw=geometry,
        ),
    )


class PlaywrightRenderer:
    """The real renderer: Jinja templates, managed Chromium, and pypdf checks.

    Wraps the module functions so the application layer depends on a port it
    can substitute, while the rendering rules themselves stay exactly where
    they were.
    """

    def __init__(self, knowledge_root: Path):
        self.knowledge_root = Path(knowledge_root)

    def render_html(
        self,
        draft: DraftDocument,
        output_path: Path,
        candidate: CandidateContext,
        template: str | None = None,
    ) -> Path:
        return render_html(draft, self.knowledge_root, output_path, candidate, template)

    def preview_html(
        self, draft: DraftDocument, candidate: CandidateContext, template: str | None = None
    ) -> str:
        """The same document, returned rather than written.

        No path and no browser: a preview refresh happens on every save, and
        neither a temp file nor Chromium belongs on that path.
        """
        return compose_html(draft, self.knowledge_root, candidate, template)

    def sample_html(self, template: str | None, language: SampleLanguage) -> str:
        """The fictional sample CV in `template`; no browser, nothing stored."""
        return compose_sample_html(self.knowledge_root, template, language)

    def render_pdf(self, html_path: Path, pdf_path: Path) -> dict[str, Any]:
        return render_pdf(html_path, pdf_path)

    def preview_pdf(
        self, draft: DraftDocument, candidate: CandidateContext, template: str | None = None
    ) -> bytes:
        """The same document through the same browser, stamped and never stored.

        On demand only - it starts Chromium, which the HTML preview never does. The
        files live in a temporary directory that is gone when this returns: nothing
        here is an artifact, and no record points at it.
        """
        document = stamp_preview(compose_html(draft, self.knowledge_root, candidate, template))
        with tempfile.TemporaryDirectory(prefix="cv-preview-") as directory:
            html_path = Path(directory) / "preview.html"
            pdf_path = Path(directory) / "preview.pdf"
            html_path.write_text(document, encoding="utf-8")
            render_pdf(html_path, pdf_path)
            return pdf_path.read_bytes()

    def measure_pages(
        self, draft: DraftDocument, candidate: CandidateContext, template: str | None = None
    ) -> int:
        """How many A4 pages the composed document takes, as the approved render lays it out.

        The document as `render_html` writes it - no preview stamp - through the same
        `render_pdf`, in a temporary directory gone when this returns: a measurement,
        not an artifact. Any failure to produce or read the PDF is an
        `InfrastructureFailure`, so the caller can tell "not measured" from a count.
        """
        try:
            document = compose_html(draft, self.knowledge_root, candidate, template)
            with tempfile.TemporaryDirectory(prefix="cv-measure-") as directory:
                html_path = Path(directory) / "measure.html"
                pdf_path = Path(directory) / "measure.pdf"
                html_path.write_text(document, encoding="utf-8")
                render_pdf(html_path, pdf_path)
                return len(PdfReader(str(pdf_path)).pages)
        except InfrastructureFailure:
            raise
        except Exception as exc:
            raise InfrastructureFailure(f"the page count could not be measured: {exc}") from exc

    def validate_rendered(
        self,
        draft: DraftDocument,
        profile: Profile,
        html_path: Path,
        pdf_path: Path,
        geometry: dict[str, Any],
        candidate: CandidateContext,
        delivered_pdf_filename: str | None = None,
        template: str | None = None,
    ) -> ValidationReport:
        return validate_rendered(
            draft,
            profile,
            html_path,
            pdf_path,
            geometry,
            candidate,
            delivered_pdf_filename,
            template,
        )

    def filename_for(self, normalized_role: str, candidate: CandidateContext) -> str:
        return normalized_role_filename(normalized_role, candidate)
