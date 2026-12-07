"""Reading a job posting out of a web page: the company, the role, and the posting text.

Pure functions over HTML the application already fetched. Nothing here reaches the
network, and nothing here asks a model: the posting text is evidence the analysis reads,
so it is taken from what the page says, never reworded.

Three readings, tried in order of how much they can be trusted:

1. A LinkedIn job, read from the guest view LinkedIn serves without a sign-in. The
   ordinary job page answers a server with a sign-in wall or a rate limit, so the
   application asks for the guest view instead (`linkedin_guest_url`).
2. A schema.org `JobPosting` in a JSON-LD block - what most hiring systems (Greenhouse,
   Lever, Comeet, Workday, SmartRecruiters, Indeed, ...) publish for search engines.
3. The page's main text, with the page title as the role. The weakest reading: a page
   with no structured posting may still be one, and the user edits what is wrong.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from typing import Literal, cast

PostingSource = Literal["linkedin", "structured_data", "page_text"]


@dataclass(frozen=True)
class ExtractedPosting:
    company: str
    target_role: str
    job_text: str
    source: PostingSource


# LinkedIn.

# `scheme://[user@]host[:port]/path?query#fragment`, read without `urllib`: the domain
# layer holds no transport library, and only the host, path, and one query value matter.
_URL = re.compile(
    r"\A[a-z][a-z0-9+.-]*://(?:[^/?#@]*@)?(?P<host>[^/?#:]+)(?::\d+)?"
    r"(?P<path>/[^?#]*)?(?:\?(?P<query>[^#]*))?",
    re.IGNORECASE,
)
_LINKEDIN_HOST = re.compile(r"(?:\A|\.)linkedin\.com\Z", re.IGNORECASE)
# `/jobs/view/4498146916`, `/jobs/view/python-developer-at-comblack-4498146916/`, and the
# same under `/comm/`: the id is the path segment's trailing digits.
_LINKEDIN_VIEW_PATH = re.compile(r"/(?:comm/)?jobs/view/(?:[^/]*?-)?(\d{6,})/?\Z")
_LINKEDIN_GUEST_PATH = re.compile(r"/jobs-guest/jobs/api/jobPosting/(\d{6,})/?\Z")
_CURRENT_JOB_ID = re.compile(r"(?:\A|&)currentJobId=(\d{6,})(?:&|\Z)")


def linkedin_job_id(url: str) -> str | None:
    """The LinkedIn job a link names, or None if it names none.

    A search or feed link carries the job it has open as `currentJobId`; a job's own
    link carries it in the path.
    """
    parts = _URL.match(url.strip())
    if parts is None or not _LINKEDIN_HOST.search(parts.group("host")):
        return None
    path = parts.group("path") or ""
    for pattern in (_LINKEDIN_VIEW_PATH, _LINKEDIN_GUEST_PATH):
        match = pattern.search(path)
        if match:
            return match.group(1)
    current = _CURRENT_JOB_ID.search(parts.group("query") or "")
    return current.group(1) if current else None


def linkedin_guest_url(job_id: str) -> str:
    return f"https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/{job_id}"


def linkedin_job_url(job_id: str) -> str:
    """The canonical address of a LinkedIn job: what is kept as the posting's source."""
    return f"https://www.linkedin.com/jobs/view/{job_id}/"


def parse_linkedin_guest(page: str) -> ExtractedPosting | None:
    reader = _ClassReader(
        {
            "title": "top-card-layout__title",
            "company": "topcard__org-name-link",
            "description": "show-more-less-html__markup",
        }
    )
    reader.feed(page)
    reader.close()
    text = reader.text("description")
    if not text:
        return None
    return ExtractedPosting(
        company=_one_line(reader.text("company")),
        target_role=_one_line(reader.text("title")),
        job_text=text,
        source="linkedin",
    )


# Structured data.


def parse_structured_posting(page: str) -> ExtractedPosting | None:
    """The first schema.org `JobPosting` in the page's JSON-LD that has a description."""
    reader = _JsonLdReader()
    reader.feed(page)
    reader.close()
    for block in reader.blocks:
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for posting in _job_postings(data):
            description = posting.get("description")
            if not isinstance(description, str):
                continue
            text = html_to_text(description)
            if not text:
                continue
            return ExtractedPosting(
                company=_one_line(_organization_name(posting.get("hiringOrganization"))),
                target_role=_one_line(_string(posting.get("title"))),
                job_text=text,
                source="structured_data",
            )
    return None


def _job_postings(data: object) -> list[dict[str, object]]:
    """Every `JobPosting` object in a JSON-LD value, at any depth (lists, `@graph`)."""
    found: list[dict[str, object]] = []
    stack: list[object] = [data]
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            stack.extend(reversed(cast(list[object], item)))
        elif isinstance(item, dict):
            node = cast(dict[str, object], item)
            kind = node.get("@type")
            kinds = cast(list[object], kind) if isinstance(kind, list) else [kind]
            if "JobPosting" in kinds:
                found.append(node)
            else:
                stack.extend(reversed(list(node.values())))
    return found


def _organization_name(value: object) -> str:
    if isinstance(value, list):
        items = cast(list[object], value)
        value = items[0] if items else None
    if isinstance(value, dict):
        return _string(cast(dict[str, object], value).get("name"))
    return _string(value)


def _string(value: object) -> str:
    return unescape(value) if isinstance(value, str) else ""


# The page's own text.


def parse_page_text(page: str) -> ExtractedPosting | None:
    """The page's main text, with its title as the role.

    The company is named only where the page names it plainly: a hiring system's own
    title pattern, or the site's `og:site_name`.
    """
    reader = _MainTextReader()
    reader.feed(page)
    reader.close()
    text = reader.text()
    if not text:
        return None
    application = _APPLICATION_TITLE.match(_one_line(reader.title))
    if application:
        role, company = application.group("role"), application.group("company")
    else:
        role, company = _title_role(reader.title, reader.site_name), reader.site_name
    return ExtractedPosting(
        company=_one_line(company),
        target_role=_one_line(role),
        job_text=text,
        source="page_text",
    )


# Greenhouse's job boards title every posting `Job Application for <role> at <company>`.
_APPLICATION_TITLE = re.compile(r"\AJob Application for (?P<role>.+) at (?P<company>[^|]+?)\s*\Z")


_TITLE_SEPARATORS = re.compile(r"\s+[|–—-]\s+")


def _title_role(title: str, site_name: str) -> str:
    """A page title without its site suffix: `Backend Engineer | Acme` -> `Backend Engineer`."""
    title = _one_line(title)
    parts = _TITLE_SEPARATORS.split(title)
    if len(parts) > 1 and (not site_name or site_name.casefold() in parts[-1].casefold()):
        return parts[0].strip()
    return title


def extract_posting(page: str) -> ExtractedPosting | None:
    """The best reading a non-LinkedIn page offers, or None if it holds no text at all."""
    return parse_structured_posting(page) or parse_page_text(page)


# HTML to text.

_BLOCK_TAGS = frozenset(
    {
        "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
        "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4",
        "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section",
        "table", "tr", "ul",
    }
)  # fmt: skip
_SKIPPED_TAGS = frozenset(
    {"script", "style", "noscript", "template", "svg", "head", "button", "select"}
)
_VOID_TAGS = frozenset({"br", "hr", "img", "input", "meta", "link", "source", "wbr"})
_SPACES = re.compile(r"[ \t\r\f\v ]+")
_BLANK_LINES = re.compile(r"\n{3,}")


def html_to_text(markup: str) -> str:
    """Readable text from an HTML fragment: blocks on their own lines, list items marked.

    A JSON-LD description is sometimes HTML escaped twice; it is unescaped once more when
    the first pass leaves tags behind as text.
    """
    if "&lt;" in markup and "<" not in markup:
        markup = unescape(markup)
    writer = _TextWriter()
    writer.feed(markup)
    writer.close()
    return writer.text()


class _TextWriter(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    # `attrs` is HTMLParser's signature; the plain writer reads only the tag.
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:  # noqa: ARG002
        if tag in _SKIPPED_TAGS:
            self._skip_depth += 1
            return
        if tag in _BLOCK_TAGS:
            self._parts.append("\n")
        if tag == "li":
            self._parts.append("- ")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:  # noqa: ARG002
        if tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def text(self) -> str:
        return _tidy("".join(self._parts))


def _tidy(text: str) -> str:
    """One space between words, at most one blank line, and list items kept together.

    A list item's own paragraph (`<li><p>...</p></li>`) leaves its marker on a line of its
    own; the marker is joined to the text it marks.
    """
    lines: list[str] = []
    for raw in text.split("\n"):
        line = _SPACES.sub(" ", raw).strip()
        if lines and lines[-1] == "-" and line:
            lines[-1] = f"- {line}"
        elif line or (lines and lines[-1]):
            lines.append(line)
    # A blank line between two items of one list is the markup's, not the writer's.
    kept = [
        line
        for index, line in enumerate(lines)
        if line
        or not (
            0 < index < len(lines) - 1
            and lines[index - 1].startswith("- ")
            and lines[index + 1].startswith("- ")
        )
    ]
    return _BLANK_LINES.sub("\n\n", "\n".join(kept)).strip()


def _one_line(text: str) -> str:
    return _SPACES.sub(" ", text.replace("\n", " ")).strip()


class _ClassReader(_TextWriter):
    """The text of the first element carrying each named CSS class."""

    def __init__(self, wanted: dict[str, str]) -> None:
        super().__init__()
        self._wanted = wanted
        self._found: dict[str, str] = {}
        self._open: tuple[str, str, int, int] | None = None  # key, tag, depth, start
        self._depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _VOID_TAGS:
            self._depth += 1
        if self._open is None:
            classes = (dict(attrs).get("class") or "").split()
            for key, css_class in self._wanted.items():
                if key not in self._found and css_class in classes:
                    self._open = (key, tag, self._depth, len(self._parts))
                    break
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        super().handle_endtag(tag)
        if self._open is not None:
            key, open_tag, depth, start = self._open
            if tag == open_tag and self._depth == depth:
                self._found[key] = _tidy("".join(self._parts[start:]))
                self._open = None
        if tag not in _VOID_TAGS:
            self._depth = max(0, self._depth - 1)

    def text(self, key: str | None = None) -> str:  # type: ignore[override]
        if key is None:
            return super().text()
        return self._found.get(key, "")


class _JsonLdReader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self._current: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script" and (dict(attrs).get("type") or "").lower() == "application/ld+json":
            self._current = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._current is not None:
            self.blocks.append("".join(self._current))
            self._current = None

    def handle_data(self, data: str) -> None:
        if self._current is not None:
            self._current.append(data)


# Page chrome a posting is never in, wherever it sits: an application form, menus, side
# panels, and footers. A `<header>` is chrome only outside the posting's own element - in
# an `<article>` it is where the job's title usually is.
_CHROME_TAGS = frozenset({"nav", "footer", "aside", "form"})


class _MainTextReader(_TextWriter):
    """The text of `<main>` or the page's first `<article>`, else of `<body>` less its
    navigation, header, footer, and side panels; and the page's title and site name."""

    def __init__(self) -> None:
        super().__init__()
        self.title = ""
        self.site_name = ""
        self._og_title = ""
        self._in_title = False
        self._chrome: list[str] = []
        self._main_start: int | None = None
        self._main_end: int | None = None
        self._main_tag: str | None = None
        self._main_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            prop = (attributes.get("property") or attributes.get("name") or "").lower()
            content = attributes.get("content") or ""
            if prop == "og:title":
                self._og_title = content
            elif prop == "og:site_name":
                self.site_name = content
        if tag in ("main", "article") and self._main_start is None:
            self._main_tag = tag
            self._main_start = len(self._parts)
        if tag == self._main_tag and self._main_end is None:
            self._main_depth += 1
        if tag in _CHROME_TAGS or (tag == "header" and self._main_start is None):
            self._chrome.append(tag)
        super().handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        super().handle_endtag(tag)
        if self._chrome and self._chrome[-1] == tag:
            self._chrome.pop()
        if tag == self._main_tag and self._main_end is None:
            self._main_depth -= 1
            if self._main_depth == 0:
                self._main_end = len(self._parts)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
            return
        if self._chrome:
            return
        super().handle_data(data)

    def text(self) -> str:
        if self._og_title:
            self.title = self._og_title
        if self._main_start is not None:
            return _tidy("".join(self._parts[self._main_start : self._main_end]))
        return super().text()
