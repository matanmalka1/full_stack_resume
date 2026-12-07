"""Reading a public web page for a job posting, without reaching anything private.

A user names the address, and the server fetches it - the shape of a server-side request
forgery. So every address, the first and each redirect's, is resolved here and refused
if any of its addresses is not a public one (loopback, private, link-local - which holds
cloud metadata at 169.254.169.254 - multicast, reserved, or unspecified). The connection
is then made to the address that was checked, not to the name again, so a DNS answer
that changes between the check and the connect cannot point it inward.

The read is bounded: a connect and read timeout, a total deadline, a redirect count,
and a byte limit on the body.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from ..application.errors import JobPostingImportFailed
from ..application.ports import FetchedPage

#: Browsers' own headers: several hiring sites answer an unknown client with a refusal.
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_CHARSET = re.compile(r"charset=[\"']?([\w.:-]+)", re.IGNORECASE)
_META_CHARSET = re.compile(rb"<meta[^>]+charset=[\"']?([\w.:-]+)", re.IGNORECASE)

Resolver = Callable[[str, int], list[str]]


def _resolve(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


@dataclass(frozen=True)
class SafeWebPageFetcher:
    timeout_seconds: float = 10.0
    deadline_seconds: float = 20.0
    max_bytes: int = 5 * 1024 * 1024
    max_redirects: int = 5
    resolver: Resolver = _resolve
    #: Whether a resolved address may be connected to. Tests serving a local site
    #: widen it to that one loopback address; nothing else changes it.
    address_allowed: Callable[[str], bool] = _is_public
    #: Waits before asking again after a rate limit (429). LinkedIn's guest view answers
    #: a burst with an intermittent 429 that a second ask a moment later does not get.
    rate_limit_backoff: tuple[float, ...] = (1.0, 2.5)
    sleep: Callable[[float], None] = time.sleep

    def fetch(self, url: str) -> FetchedPage:
        started = time.monotonic()
        current = url
        backoff = list(self.rate_limit_backoff)
        hops = 0
        while True:
            if time.monotonic() - started > self.deadline_seconds:
                raise JobPostingImportFailed("unreachable", "the site took too long to answer")
            status, headers, body = self._request(current)
            if status == 429 and backoff:
                wait = backoff.pop(0)
                if time.monotonic() - started + wait > self.deadline_seconds:
                    raise JobPostingImportFailed("refused", "the site refused to serve the page")
                self.sleep(wait)
                continue
            if status in _REDIRECTS:
                hops += 1
                if hops > self.max_redirects:
                    raise JobPostingImportFailed("site_error", "the site redirected too many times")
                location = headers.get("location")
                if not location:
                    raise JobPostingImportFailed("site_error", "a redirect named no address")
                current = urljoin(current, location)
                continue
            return FetchedPage(url=current, html=self._page(status, headers, body))

    def _request(self, url: str) -> tuple[int, dict[str, str], bytes]:
        parts = urlsplit(url)
        scheme = (parts.scheme or "").lower()
        host = parts.hostname
        if scheme not in ("http", "https") or not host:
            raise JobPostingImportFailed("invalid_url", "the link is not a web address")
        if parts.username is not None or parts.password is not None:
            raise JobPostingImportFailed("invalid_url", "the link carries credentials")
        try:
            port = parts.port or (443 if scheme == "https" else 80)
        except ValueError as exc:
            raise JobPostingImportFailed("invalid_url", "the link names no valid port") from exc
        try:
            addresses = self.resolver(host, port)
        except (OSError, UnicodeError) as exc:
            raise JobPostingImportFailed("unreachable", "the site's name did not resolve") from exc
        if not addresses:
            raise JobPostingImportFailed("unreachable", "the site's name did not resolve")
        if not all(self.address_allowed(address) for address in addresses):
            raise JobPostingImportFailed("blocked_address", "the link names a private address")

        path = parts.path or "/"
        if parts.query:
            path = f"{path}?{parts.query}"
        connection = self._connect(scheme, host, port, addresses)
        try:
            connection.request(
                "GET",
                path,
                headers={
                    "Host": parts.netloc.rsplit("@", 1)[-1],
                    "User-Agent": _USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
                    "Accept-Language": "he,en;q=0.8",
                    "Accept-Encoding": "gzip, deflate",
                },
            )
            response = connection.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            if response.status in _REDIRECTS:
                return response.status, headers, b""
            declared = headers.get("content-length", "")
            if declared.isdigit() and int(declared) > self.max_bytes:
                raise JobPostingImportFailed("too_large", "the page is too large to read")
            body = response.read(self.max_bytes + 1)
            if len(body) > self.max_bytes:
                raise JobPostingImportFailed("too_large", "the page is too large to read")
            return response.status, headers, _decoded(body, headers, self.max_bytes)
        except (OSError, http.client.HTTPException) as exc:
            raise JobPostingImportFailed("unreachable", "the site did not answer") from exc
        finally:
            connection.close()

    def _connect(
        self, scheme: str, host: str, port: int, addresses: list[str]
    ) -> http.client.HTTPConnection:
        """A connection to the first checked address that answers, as a browser would try
        a name's addresses in turn."""
        failure: OSError | None = None
        for address in dict.fromkeys(addresses):
            connection = _pinned_connection(scheme, host, port, address, self.timeout_seconds)
            try:
                connection.connect()
            except OSError as exc:
                connection.close()
                failure = exc
                continue
            return connection
        raise JobPostingImportFailed("unreachable", "the site did not answer") from failure

    @staticmethod
    def _page(status: int, headers: dict[str, str], body: bytes) -> str:
        if status in (404, 410):
            raise JobPostingImportFailed("not_found", "the site has no page at this link")
        if status in (401, 403, 429, 999):
            raise JobPostingImportFailed("refused", "the site refused to serve the page")
        if not 200 <= status < 300:
            raise JobPostingImportFailed("site_error", f"the site answered {status}")
        content_type = headers.get("content-type", "text/html").lower()
        if "html" not in content_type and not content_type.startswith("text/"):
            raise JobPostingImportFailed("not_html", "the link is not a web page")
        return body.decode(_charset(content_type, body), errors="replace")


def _decoded(body: bytes, headers: dict[str, str], max_bytes: int) -> bytes:
    encoding = headers.get("content-encoding", "").lower().strip()
    if encoding in ("", "identity"):
        return body
    if encoding not in ("gzip", "deflate"):
        raise JobPostingImportFailed("not_html", "the page is in an encoding not read here")
    wbits = 16 + zlib.MAX_WBITS if encoding == "gzip" else zlib.MAX_WBITS
    try:
        decoder = zlib.decompressobj(wbits)
        out = decoder.decompress(body, max_bytes + 1)
    except zlib.error as exc:
        raise JobPostingImportFailed("site_error", "the page could not be decoded") from exc
    if len(out) > max_bytes:
        raise JobPostingImportFailed("too_large", "the page is too large to read")
    return out


def _charset(content_type: str, body: bytes) -> str:
    match = _CHARSET.search(content_type) or _META_CHARSET.search(body[:4096])
    if match:
        name = match.group(1)
        charset = name.decode("ascii", "ignore") if isinstance(name, bytes) else name
        try:
            "".encode(charset)
        except LookupError:
            return "utf-8"
        return charset
    return "utf-8"


def _pinned_connection(
    scheme: str, host: str, port: int, address: str, timeout: float
) -> http.client.HTTPConnection:
    """A connection to the checked `address`, speaking to `host` - for TLS, by SNI and
    certificate name."""
    if scheme == "https":
        return _PinnedHTTPSConnection(host, port, address, timeout)
    return _PinnedHTTPConnection(host, port, address, timeout)


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, address: str, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, address: str, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._address = address

    def connect(self) -> None:
        raw = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)  # type: ignore[attr-defined]
