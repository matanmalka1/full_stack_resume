"""Importing a job posting from its link, to fill the intake form before anything is saved.

The page is read here, in the request, and nothing is stored: the user sees what was
read, corrects it, and creates the Application as they would from a pasted posting. So
there is no Operation, no audit record, and no AI call - the posting text is the page's
own words, which is what the analysis must read.
"""

from __future__ import annotations

import re

from ....domain.job_postings import (
    ExtractedPosting,
    extract_posting,
    linkedin_guest_url,
    linkedin_job_id,
    linkedin_job_url,
    parse_linkedin_guest,
)
from ...commands import ImportedJobPosting
from ...commands.prep import SOURCE_URL_MAX_CHARACTERS
from ...errors import DependencyUnavailable, JobPostingImportFailed
from ...ports import WebPageFetcher
from ...transactions import assert_external_io_allowed
from .intake import JOB_TEXT_MAX_BYTES, LABEL_MAX_CHARACTERS

_HTTP_URL = re.compile(r"\Ahttps?://[^\s/?#]+[^\s]*\Z", re.IGNORECASE)
_PATH = re.compile(r"\A[a-z][a-z0-9+.-]*://[^/?#]*(?P<path>[^?#]*)", re.IGNORECASE)


def _path(url: str) -> str:
    match = _PATH.match(url)
    return (match.group("path") if match else "") or "/"


class JobPostingImportService:
    def __init__(self, fetcher: WebPageFetcher | None) -> None:
        self._fetcher = fetcher

    def import_posting(self, url: str) -> ImportedJobPosting:
        url = url.strip()
        if len(url) > SOURCE_URL_MAX_CHARACTERS or not _HTTP_URL.match(url):
            raise JobPostingImportFailed("invalid_url", "the link is not a web address")
        if self._fetcher is None:
            raise DependencyUnavailable("reading web pages is not configured")
        assert_external_io_allowed("job posting import")

        job_id = linkedin_job_id(url)
        if job_id is not None:
            page = self._fetcher.fetch(linkedin_guest_url(job_id))
            posting = parse_linkedin_guest(page.html)
            source_url = linkedin_job_url(job_id)
        else:
            page = self._fetcher.fetch(url)
            if _path(page.url) == "/" and _path(url) != "/":
                # A posting's address that lands on the site's home page is a posting the
                # site no longer has: many boards redirect a removed job there.
                raise JobPostingImportFailed("not_found", "the link led to the site's home page")
            posting = extract_posting(page.html)
            source_url = url
        if posting is None:
            raise JobPostingImportFailed("no_posting", "the page holds no posting text")
        return _bounded(posting, source_url)


def _bounded(posting: ExtractedPosting, source_url: str) -> ImportedJobPosting:
    """The reading cut to what intake accepts, so the form can submit what it was given."""
    job_text = posting.job_text
    encoded = job_text.encode("utf-8")
    if len(encoded) > JOB_TEXT_MAX_BYTES:
        job_text = encoded[:JOB_TEXT_MAX_BYTES].decode("utf-8", errors="ignore")
    return ImportedJobPosting(
        source_url=source_url,
        company=posting.company[:LABEL_MAX_CHARACTERS],
        target_role=posting.target_role[:LABEL_MAX_CHARACTERS],
        job_text=job_text,
        source=posting.source,
    )
