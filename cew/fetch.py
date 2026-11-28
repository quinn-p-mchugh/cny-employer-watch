"""Download the current edition from DOL's report page."""

from __future__ import annotations

import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urljoin

from cew import __version__

REPORT_PAGE = "https://dol.ny.gov/statistics-central-ny-expansions-contractions-and-labor-disputes"
"""DOL's report page. It usually redirects straight to the current PDF."""

USER_AGENT = (
    f"Mozilla/5.0 (compatible; cny-employer-watch/{__version__}; +https://github.com/quinn-p-mchugh/cny-employer-watch)"
)
TIMEOUT_SECONDS = 60
RETRY_DELAYS_SECONDS = (10, 60)
"""Waits before the second and third attempts. DOL's site has brief outages."""
_PDF_LINK = re.compile(r'href="([^"]+\.pdf[^"]*)"', re.IGNORECASE)


class DownloadError(RuntimeError):
    """Raised when the report PDF cannot be downloaded."""


@dataclass(frozen=True)
class Response:
    """A fetched URL.

    Attributes:
        body: Response bytes.
        content_type: The Content-Type header, or "".
        url: The final URL after redirects.
    """

    body: bytes
    content_type: str
    url: str

    @property
    def is_pdf(self) -> bool:
        """Whether the body is a PDF."""
        return self.body.startswith(b"%PDF-")


def fetch_once(url: str) -> Response:
    """GET a URL once, following redirects.

    Args:
        url: The URL.

    Returns:
        The response.
    """
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/pdf,text/html;q=0.9,*/*;q=0.8"}
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as r:
        return Response(body=r.read(), content_type=r.headers.get("Content-Type", ""), url=r.geturl())


def fetch(url: str, delays: tuple[float, ...] = RETRY_DELAYS_SECONDS) -> Response:
    """GET a URL, retrying after network errors and server errors.

    Client errors such as 404 are not retried, since waiting will not fix them.

    Args:
        url: The URL.
        delays: Seconds to wait before each retry.

    Returns:
        The response.

    Raises:
        urllib.error.URLError: If every attempt fails.
    """
    for delay in (*delays, None):
        try:
            return fetch_once(url)
        except urllib.error.HTTPError as e:
            if e.code < 500 or delay is None:
                raise
        except (urllib.error.URLError, TimeoutError):
            if delay is None:
                raise
        print(f"Fetching {url} failed; retrying in {delay:g}s.")
        time.sleep(delay)
    raise AssertionError("unreachable")


def find_pdf_link(html: str, base_url: str) -> str | None:
    """Find the report PDF link in an HTML page.

    Prefers links containing "expcont" (DOL's file name for this report).

    Args:
        html: Page HTML.
        base_url: URL of the page, for resolving relative links.

    Returns:
        An absolute PDF URL, or None if the page has no PDF links.

    Examples:
        >>> find_pdf_link('<a href="/files/2026/11/expcont_0.pdf">x</a>', "https://dol.ny.gov/p")
        'https://dol.ny.gov/files/2026/11/expcont_0.pdf'
    """
    links = _PDF_LINK.findall(html)
    preferred = [link for link in links if "expcont" in link.lower()] or links
    return urljoin(base_url, preferred[0]) if preferred else None


def download_current(url: str = REPORT_PAGE) -> Response:
    """Download the current edition's PDF.

    Args:
        url: The report page.

    Returns:
        The PDF response.

    Raises:
        DownloadError: If no PDF can be found or the PDF link returns
            something else.
    """
    page = fetch(url)
    if page.is_pdf:
        return page
    pdf_url = find_pdf_link(page.body.decode("utf-8", "replace"), page.url)
    if not pdf_url:
        raise DownloadError(f"No PDF link found at {page.url} (content-type {page.content_type!r}).")
    pdf = fetch(pdf_url)
    if not pdf.is_pdf:
        raise DownloadError(f"{pdf_url} did not return a PDF (content-type {pdf.content_type!r}).")
    return pdf
