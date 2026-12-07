"""Importing a job posting from its link: reading the page, guarding the fetch, the route."""

from __future__ import annotations

import gzip
import json
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from api_harness import sign_in
from fastapi.testclient import TestClient

from cv_engine.api.app import API_PREFIX, DEFAULT_PORT, create_app
from cv_engine.application.errors import JobPostingImportFailed
from cv_engine.application.ports import FetchedPage
from cv_engine.application.services.applications.intake import (
    JOB_TEXT_MAX_BYTES,
    LABEL_MAX_CHARACTERS,
)
from cv_engine.application.services.applications.posting_import import (
    JobPostingImportService,
)
from cv_engine.domain.job_postings import (
    extract_posting,
    html_to_text,
    linkedin_job_id,
    parse_linkedin_guest,
    parse_structured_posting,
)
from cv_engine.infrastructure.web_pages import SafeWebPageFetcher
from cv_engine.runtime.composition import build_api_services

HEADERS = {"Origin": f"http://127.0.0.1:{DEFAULT_PORT}"}
IMPORT_PATH = f"{API_PREFIX}/applications/posting-import"

LINKEDIN_GUEST_PAGE = """
<section class="top-card-layout">
  <h2 class="top-card-layout__title font-sans topcard__title">Senior Python Engineer</h2>
  <a class="topcard__org-name-link topcard__flavor--black-link" href="#">
    Acme Data
  </a>
</section>
<div class="description__text description__text--rich">
  <section class="show-more-less-html" data-max-lines="5">
    <div class="show-more-less-html__markup">
      <strong>About the role</strong><br><br>We build pipelines.
      <ul><li><p>5+ years of Python</p></li><li>PostgreSQL &amp; Kafka</li></ul>
    </div>
    <button class="show-more-less-html__button">Show more</button>
  </section>
</div>
"""


def _json_ld(payload: object) -> str:
    return f'<script type="application/ld+json">{json.dumps(payload)}</script>'


# Reading the page.


@pytest.mark.parametrize(
    ("url", "job_id"),
    [
        ("https://www.linkedin.com/jobs/view/4498146916", "4498146916"),
        ("https://il.linkedin.com/jobs/view/python-dev-at-acme-4498146916/?trk=x", "4498146916"),
        ("https://www.linkedin.com/comm/jobs/view/4498146916/", "4498146916"),
        ("https://www.linkedin.com/jobs/search/?keywords=py&currentJobId=4437000878", "4437000878"),
        (
            "https://www.linkedin.com/jobs/collections/recommended/?currentJobId=4437000878",
            "4437000878",
        ),
        ("https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4437000878", "4437000878"),
        ("https://www.linkedin.com/in/someone/", None),
        ("https://www.linkedin.com/jobs/search/?keywords=python", None),
        ("https://example.com/jobs/view/4498146916", None),
        ("https://linkedin.com.evil.example/jobs/view/4498146916", None),
    ],
)
def test_linkedin_job_id_reads_job_search_and_guest_links(url: str, job_id: str | None) -> None:
    assert linkedin_job_id(url) == job_id


def test_linkedin_guest_page_gives_role_company_and_description() -> None:
    posting = parse_linkedin_guest(LINKEDIN_GUEST_PAGE)

    assert posting is not None
    assert posting.source == "linkedin"
    assert posting.company == "Acme Data"
    assert posting.target_role == "Senior Python Engineer"
    assert posting.job_text == (
        "About the role\n\nWe build pipelines.\n\n- 5+ years of Python\n- PostgreSQL & Kafka"
    )
    assert "Show more" not in posting.job_text


def test_linkedin_page_without_description_is_no_posting() -> None:
    assert parse_linkedin_guest("<html><body>Sign in to LinkedIn</body></html>") is None


def test_structured_posting_is_found_in_a_graph_with_a_listed_type() -> None:
    page = _json_ld({"@type": "Organization", "name": "Not this"}) + _json_ld(
        {
            "@context": "https://schema.org",
            "@graph": [
                {"@type": "WebPage", "name": "Careers"},
                {
                    "@type": ["JobPosting"],
                    "title": "Data Engineer &amp; Analyst",
                    "hiringOrganization": [{"@type": "Organization", "name": "Globex"}],
                    "description": "<p>Own the warehouse.</p><ul><li>SQL</li><li>dbt</li></ul>",
                },
            ],
        }
    )

    posting = parse_structured_posting(page)

    assert posting is not None
    assert posting.source == "structured_data"
    assert (posting.company, posting.target_role) == ("Globex", "Data Engineer & Analyst")
    assert posting.job_text == "Own the warehouse.\n\n- SQL\n- dbt"


def test_structured_posting_skips_broken_blocks_and_reads_twice_escaped_html() -> None:
    page = '<script type="application/ld+json">{not json</script>' + _json_ld(
        {
            "@type": "JobPosting",
            "title": "QA",
            "hiringOrganization": "Initech",
            "description": "&lt;p&gt;Test things&lt;/p&gt;&lt;p&gt;Break things&lt;/p&gt;",
        }
    )

    posting = parse_structured_posting(page)

    assert posting is not None
    assert posting.company == "Initech"
    assert posting.job_text == "Test things\n\nBreak things"


def test_page_without_structured_data_falls_back_to_its_main_text() -> None:
    page = """
    <html><head><title>Backend Engineer | Hooli Careers</title>
    <meta property="og:site_name" content="Hooli Careers"><style>p{}</style></head>
    <body><nav>Home Jobs About</nav><header>Hooli</header>
    <main><h1>Backend Engineer</h1><p>Scale the platform.</p><script>track()</script></main>
    <footer>Privacy</footer></body></html>
    """

    posting = extract_posting(page)

    assert posting is not None
    assert posting.source == "page_text"
    assert posting.target_role == "Backend Engineer"
    assert posting.company == "Hooli Careers"
    assert posting.job_text == "Backend Engineer\n\nScale the platform."


def test_page_body_text_leaves_out_navigation_header_and_footer() -> None:
    page = (
        "<html><head><title>Job</title></head><body><nav>Menu</nav><header>Logo</header>"
        "<div>Do the work.</div><footer>Legal</footer></body></html>"
    )

    posting = extract_posting(page)

    assert posting is not None
    assert posting.job_text == "Do the work."
    assert posting.target_role == "Job"


def test_an_application_form_page_names_role_and_company_and_leaves_the_form_out() -> None:
    page = """
    <html><head><title>Job Application for Data Scientist at Wayne Enterprises</title></head>
    <body><main class="job-post"><header><h1>Data Scientist</h1></header>
    <p>Model the city.</p>
    <form id="application-form"><label>First name</label><input name="first">
    <select><option>Select...</option><option>Yes</option></select></form>
    <aside>Similar jobs</aside></main></body></html>
    """

    posting = extract_posting(page)

    assert posting is not None
    assert (posting.company, posting.target_role) == ("Wayne Enterprises", "Data Scientist")
    assert posting.job_text == "Data Scientist\n\nModel the city."


def test_page_with_no_text_holds_no_posting() -> None:
    assert extract_posting("<html><head><title>Empty</title></head><body></body></html>") is None


def test_html_to_text_keeps_hebrew_and_paragraphs() -> None:
    assert html_to_text("<p>דרושה מפתחת</p><p>ניסיון של 3 שנים</p>") == (
        "דרושה מפתחת\n\nניסיון של 3 שנים"
    )


# The service.


@dataclass
class StubFetcher:
    pages: dict[str, str]
    requested: list[str]
    redirects: dict[str, str] | None = None

    def fetch(self, url: str) -> FetchedPage:
        self.requested.append(url)
        served = (self.redirects or {}).get(url, url)
        if served not in self.pages:
            raise JobPostingImportFailed("not_found", "no page")
        return FetchedPage(url=served, html=self.pages[served])


def test_a_linkedin_link_is_read_through_the_guest_view_and_kept_canonical() -> None:
    guest = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/4498146916"
    fetcher = StubFetcher({guest: LINKEDIN_GUEST_PAGE}, [])

    imported = JobPostingImportService(fetcher).import_posting(
        " https://www.linkedin.com/jobs/search/?currentJobId=4498146916&keywords=python "
    )

    assert fetcher.requested == [guest]
    assert imported.source_url == "https://www.linkedin.com/jobs/view/4498146916/"
    assert imported.company == "Acme Data"
    assert imported.source == "linkedin"


@pytest.mark.parametrize(
    "url", ["", "jobs.example/1", "ftp://jobs.example/1", "https://", "javascript:alert(1)"]
)
def test_an_address_that_is_not_http_is_refused_before_any_fetch(url: str) -> None:
    fetcher = StubFetcher({}, [])

    with pytest.raises(JobPostingImportFailed) as refused:
        JobPostingImportService(fetcher).import_posting(url)

    assert refused.value.reason == "invalid_url"
    assert fetcher.requested == []


def test_a_posting_link_that_lands_on_the_home_page_is_not_found() -> None:
    fetcher = StubFetcher(
        {"https://jobs.example/": "<main>Welcome to our careers site</main>"},
        [],
        redirects={"https://jobs.example/jobs/removed-123": "https://jobs.example/"},
    )

    with pytest.raises(JobPostingImportFailed) as refused:
        JobPostingImportService(fetcher).import_posting("https://jobs.example/jobs/removed-123")

    assert refused.value.reason == "not_found"


def test_a_home_page_link_itself_is_read() -> None:
    url = "https://careers.example"
    fetcher = StubFetcher({url: "<main>We hire engineers</main>"}, [])

    imported = JobPostingImportService(fetcher).import_posting(url)

    assert imported.job_text == "We hire engineers"


def test_a_page_with_nothing_to_read_is_no_posting() -> None:
    url = "https://jobs.example/empty"
    with pytest.raises(JobPostingImportFailed) as refused:
        JobPostingImportService(StubFetcher({url: "<html></html>"}, [])).import_posting(url)

    assert refused.value.reason == "no_posting"


def test_a_reading_is_cut_to_what_intake_accepts() -> None:
    url = "https://jobs.example/huge"
    page = _json_ld(
        {
            "@type": "JobPosting",
            "title": "R" * (LABEL_MAX_CHARACTERS + 50),
            "hiringOrganization": {"name": "C" * (LABEL_MAX_CHARACTERS + 50)},
            "description": "א" * JOB_TEXT_MAX_BYTES,
        }
    )

    imported = JobPostingImportService(StubFetcher({url: page}, [])).import_posting(url)

    assert len(imported.company) == LABEL_MAX_CHARACTERS
    assert len(imported.target_role) == LABEL_MAX_CHARACTERS
    assert len(imported.job_text.encode("utf-8")) <= JOB_TEXT_MAX_BYTES
    assert imported.job_text == "א" * (JOB_TEXT_MAX_BYTES // 2)


# The fetch.


def _resolver(table: dict[str, list[str]]) -> Callable[[str, int], list[str]]:
    def resolve(host: str, port: int) -> list[str]:
        del port
        if host not in table:
            raise OSError("no such host")
        return table[host]

    return resolve


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "0.0.0.0",
        "100.64.0.1",
        "::1",
        "fe80::1",
        "fd00::1",
        "::ffff:127.0.0.1",
        "224.0.0.1",
    ],
)
def test_a_private_address_is_refused_without_connecting(address: str) -> None:
    fetcher = SafeWebPageFetcher(resolver=_resolver({"inside.example": [address]}))

    with pytest.raises(JobPostingImportFailed) as refused:
        fetcher.fetch("http://inside.example/job")

    assert refused.value.reason == "blocked_address"


def test_a_name_resolving_to_any_private_address_is_refused() -> None:
    fetcher = SafeWebPageFetcher(
        resolver=_resolver({"mixed.example": ["93.184.216.34", "10.0.0.1"]})
    )

    with pytest.raises(JobPostingImportFailed) as refused:
        fetcher.fetch("http://mixed.example/")

    assert refused.value.reason == "blocked_address"


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("http://user:pw@jobs.example/", "invalid_url"),
        ("file:///etc/passwd", "invalid_url"),
        ("http://jobs.example:99999/", "invalid_url"),
        ("http://nowhere.example/", "unreachable"),
    ],
)
def test_a_link_the_fetcher_cannot_use_is_refused(url: str, reason: str) -> None:
    fetcher = SafeWebPageFetcher(resolver=_resolver({"jobs.example": ["93.184.216.34"]}))

    with pytest.raises(JobPostingImportFailed) as refused:
        fetcher.fetch(url)

    assert refused.value.reason == reason


Route = tuple[int, dict[str, str], bytes]


@contextmanager
def _site(routes: dict[str, Route]) -> Generator[int]:
    """A local HTTP site; the fetcher reaches it through names the test resolves."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            status, headers, body = routes.get(self.path, (404, {}, b"missing"))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            del format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _local_fetcher(**limits: int) -> SafeWebPageFetcher:
    """`public.example` is the local site; `inside.example` stays a private address.

    The local site listens on loopback, which the real fetcher refuses, so this one
    treats exactly that address as public - and nothing else.
    """
    fetcher = SafeWebPageFetcher(
        resolver=_resolver({"public.example": ["127.0.0.1"], "inside.example": ["10.0.0.7"]}),
        sleep=lambda _seconds: None,
        **limits,
    )
    return replace(fetcher, address_allowed=lambda address: address == "127.0.0.1")


HTML = {"Content-Type": "text/html; charset=utf-8"}


def test_a_page_is_read_through_redirects_and_decoded() -> None:
    body = gzip.compress("<p>משרה</p>".encode())
    routes: dict[str, Route] = {
        "/start": (302, {"Location": "/job?id=1"}, b""),
        "/job?id=1": (200, {**HTML, "Content-Encoding": "gzip"}, body),
    }
    with _site(routes) as port:
        page = _local_fetcher().fetch(f"http://public.example:{port}/start")

    assert page.html == "<p>משרה</p>"
    assert page.url == f"http://public.example:{port}/job?id=1"


def test_an_address_that_does_not_answer_gives_way_to_the_next() -> None:
    with _site({"/job": (200, HTML, b"<p>ok</p>")}) as port:
        fetcher = replace(
            _local_fetcher(),
            # 127.0.0.2 is loopback too, but nothing listens on the site's port there.
            resolver=_resolver({"public.example": ["127.0.0.2", "127.0.0.1"]}),
            address_allowed=lambda address: address in ("127.0.0.1", "127.0.0.2"),
            timeout_seconds=1.0,
        )
        page = fetcher.fetch(f"http://public.example:{port}/job")

    assert page.html == "<p>ok</p>"


def test_a_redirect_to_a_private_address_is_refused() -> None:
    with _site({"/start": (302, {"Location": "http://inside.example/admin"}, b"")}) as port:
        with pytest.raises(JobPostingImportFailed) as refused:
            _local_fetcher().fetch(f"http://public.example:{port}/start")

    assert refused.value.reason == "blocked_address"


def test_a_redirect_loop_is_cut_off() -> None:
    with _site({"/loop": (302, {"Location": "/loop"}, b"")}) as port:
        with pytest.raises(JobPostingImportFailed) as refused:
            _local_fetcher(max_redirects=3).fetch(f"http://public.example:{port}/loop")

    assert refused.value.reason == "site_error"


@pytest.mark.parametrize(
    ("route", "reason"),
    [
        ((404, HTML, b"gone"), "not_found"),
        ((410, HTML, b"gone"), "not_found"),
        ((403, HTML, b"no"), "refused"),
        ((429, HTML, b"slow down"), "refused"),
        ((999, HTML, b"linkedin says no"), "refused"),
        ((500, HTML, b"oops"), "site_error"),
        ((200, {"Content-Type": "application/pdf"}, b"%PDF"), "not_html"),
        ((200, HTML, b"x" * 2048), "too_large"),
        ((200, {**HTML, "Content-Encoding": "gzip"}, gzip.compress(b"x" * 4096)), "too_large"),
        ((200, {**HTML, "Content-Encoding": "br"}, b"..."), "not_html"),
    ],
)
def test_an_answer_that_is_not_a_readable_page_is_refused(route: Route, reason: str) -> None:
    with _site({"/job": route}) as port:
        with pytest.raises(JobPostingImportFailed) as refused:
            _local_fetcher(max_bytes=1024).fetch(f"http://public.example:{port}/job")

    assert refused.value.reason == reason


def test_a_rate_limit_is_asked_again_and_then_refused() -> None:
    answers = iter([(429, HTML, b"slow"), (200, HTML, b"<p>ok</p>")])

    class Flaky:
        def __getitem__(self, _path: str) -> Route:
            return next(answers)

        def get(self, path: str, default: Route) -> Route:
            return self[path]

    with _site(Flaky()) as port:  # type: ignore[arg-type]
        page = _local_fetcher().fetch(f"http://public.example:{port}/job")
    assert page.html == "<p>ok</p>"

    with _site({"/job": (429, HTML, b"slow")}) as port:
        with pytest.raises(JobPostingImportFailed) as refused:
            _local_fetcher().fetch(f"http://public.example:{port}/job")
    assert refused.value.reason == "refused"


def test_a_page_in_a_declared_legacy_charset_is_decoded() -> None:
    body = "<meta charset='windows-1255'><p>שלום</p>".encode("windows-1255")
    with _site({"/job": (200, {"Content-Type": "text/html"}, body)}) as port:
        page = _local_fetcher().fetch(f"http://public.example:{port}/job")

    assert "שלום" in page.html


# The route.


def test_the_route_returns_the_reading_and_refuses_with_a_reason(services) -> None:
    url = "https://jobs.example/posting"
    page = _json_ld(
        {
            "@type": "JobPosting",
            "title": "Platform Engineer",
            "hiringOrganization": {"name": "Umbrella"},
            "description": "<p>Run the platform.</p>",
        }
    )
    wired = replace(services, posting_import=JobPostingImportService(StubFetcher({url: page}, [])))
    with TestClient(create_app(build_api_services(wired))) as client:
        anonymous = client.post(IMPORT_PATH, json={"url": url}, headers=HEADERS)
        assert anonymous.status_code == 401

        sign_in(client, wired)
        found = client.post(IMPORT_PATH, json={"url": url}, headers=HEADERS)
        missing = client.post(
            IMPORT_PATH, json={"url": "https://jobs.example/other"}, headers=HEADERS
        )
        invalid = client.post(IMPORT_PATH, json={"url": "not a link"}, headers=HEADERS)

    assert found.status_code == 200
    assert found.json() == {
        "source_url": url,
        "company": "Umbrella",
        "target_role": "Platform Engineer",
        "job_text": "Run the platform.",
        "source": "structured_data",
    }
    assert missing.status_code == 422
    assert missing.json()["context"]["reason"] == "not_found"
    assert invalid.status_code == 422
    assert invalid.json()["context"]["reason"] == "invalid_url"
