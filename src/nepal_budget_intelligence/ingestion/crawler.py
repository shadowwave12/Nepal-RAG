import re
import ssl
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

import certifi
import httpx
from bs4 import BeautifulSoup

from .normalizer import canonical_text, normalize_fiscal_year

DOCUMENT_EXTENSIONS = (".pdf", ".csv", ".xlsx", ".xls", ".docx")


@dataclass(frozen=True)
class DiscoveredDocument:
    title: str
    landing_url: str
    file_url: str
    fiscal_year: str | None


class Crawler:
    def __init__(self, user_agent: str, timeout: float, ca_bundle: Path | None = None, verify_ssl: bool = True):
        # Use provided ca_bundle, fall back to certifi, then disable if verify_ssl is False
        if not verify_ssl:
            verify = False
        elif ca_bundle:
            verify = ssl.create_default_context(cafile=str(ca_bundle))
        else:
            verify = ssl.create_default_context(cafile=certifi.where())
        self.client = httpx.Client(
            headers={"User-Agent": user_agent},
            timeout=timeout,
            follow_redirects=True,
            verify=verify,
        )

    def discover(self, source: dict) -> list[DiscoveredDocument]:
        response = self.client.get(source["discovery_url"])
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        allowed = set(source["allowed_domains"])
        discovered: dict[str, DiscoveredDocument] = {}

        for anchor in soup.select("a[href]"):
            title = " ".join(anchor.get_text(" ", strip=True).split())
            href = urljoin(str(response.url), anchor["href"])
            domain = urlparse(href).hostname or ""
            if domain not in allowed or not self._looks_like_document(anchor, href):
                continue
            discovered[href] = DiscoveredDocument(
                title=title or href.rsplit("/", 1)[-1],
                landing_url=source["discovery_url"],
                file_url=href,
                fiscal_year=normalize_fiscal_year(f"{title} {href}"),
            )
        return list(discovered.values())

    @staticmethod
    def _looks_like_document(anchor, href: str) -> bool:
        path = urlparse(href).path.lower()
        if path.endswith(DOCUMENT_EXTENSIONS):
            return True
        attributes = " ".join(
            str(anchor.get(key, "")) for key in ("class", "title", "download")
        ).lower()
        host = urlparse(href).hostname or ""
        return (
            any(token in attributes for token in ("download", "file", "pdf"))
            or host == "giwmscdnone.gov.np"
        )
