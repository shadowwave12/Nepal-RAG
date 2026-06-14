import hashlib
import mimetypes
import ssl
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import certifi
import httpx
import yaml

from ..config import Settings
from ..db import Database
from .crawler import Crawler
from .extractors import extract_document
from .normalizer import allocation_fingerprint, normalize_redbook_page, normalize_row


class IngestionPipeline:
    def __init__(self, db: Database, settings: Settings):
        self.db = db
        self.settings = settings
        self.crawler = Crawler(
            settings.user_agent,
            settings.request_timeout,
            settings.ca_bundle,
            settings.verify_ssl,
        )
        # Use provided ca_bundle, fall back to certifi, then disable if verify_ssl is False
        if not settings.verify_ssl:
            verify = False
        elif settings.ca_bundle:
            verify = ssl.create_default_context(cafile=str(settings.ca_bundle))
        else:
            verify = ssl.create_default_context(cafile=certifi.where())
        self.client = httpx.Client(
            headers={"User-Agent": settings.user_agent},
            timeout=settings.request_timeout,
            follow_redirects=True,
            verify=verify,
        )

    def load_sources(self, path: Path) -> list[dict]:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        return payload["sources"]

    def discover(self, source_path: Path, source_ids: set[str] | None = None) -> int:
        count = 0
        for source in self.load_sources(source_path):
            if source_ids and source["id"] not in source_ids:
                continue
            self.db.upsert_source(source)
            documents = self.crawler.discover(source)
            for document in documents:
                self.db.add_document(
                    {
                        "source_id": source["id"],
                        "title": document.title,
                        "landing_url": document.landing_url,
                        "file_url": document.file_url,
                        "document_type": source["document_types"][0],
                        "fiscal_year": document.fiscal_year,
                        "published_date": None,
                    }
                )
                count += 1
        return count

    def process_pending(self, limit: int = 20) -> dict[str, int]:
        documents = self.db.fetch_all(
            "SELECT * FROM documents WHERE status IN ('discovered', 'failed') ORDER BY id LIMIT ?",
            (limit,),
        )
        result = {"processed": 0, "failed": 0, "allocations": 0}
        for document in documents:
            try:
                result["allocations"] += self._process_document(document)
                result["processed"] += 1
            except Exception as exc:
                self.db.update_document(document["id"], status="failed", error=str(exc)[:2000])
                result["failed"] += 1
        return result

    def ingest_local(
        self,
        *,
        path: Path,
        source_url: str,
        title: str,
        fiscal_year: str | None,
    ) -> dict[str, int]:
        source = {
            "id": "mof-redbook",
            "name": "Ministry of Finance - Red Book",
            "government_level": "federal",
            "agency": "Ministry of Finance",
            "discovery_url": "https://www.mof.gov.np/category/redbook/",
        }
        self.db.upsert_source(source)
        document_id = self.db.add_document(
            {
                "source_id": source["id"],
                "title": title,
                "landing_url": source["discovery_url"],
                "file_url": source_url,
                "document_type": "red_book",
                "fiscal_year": fiscal_year,
                "published_date": None,
            }
        )
        document = self.db.fetch_one("SELECT * FROM documents WHERE id = ?", (document_id,))
        if not document:
            raise ValueError(f"Document {document_id} was not created")
        allocation_count = self._extract_and_store(
            document,
            path,
            mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        return {"document_id": document_id, "allocations": allocation_count}

    def _process_document(self, document: dict) -> int:
        path, mime_type, digest = self._download(document)
        return self._extract_and_store(document, path, mime_type, digest)

    def _extract_and_store(
        self,
        document: dict,
        path: Path,
        mime_type: str,
        digest: str,
    ) -> int:
        extraction = extract_document(
            path,
            mime_type,
            max_pdf_pages=self.settings.max_pdf_pages,
        )
        allocation_count = 0

        for page in extraction.pages:
            if not page.text.strip():
                continue
            citation = _citation(document, page_number=page.page_number)
            evidence_id = self.db.add_evidence(
                document["id"],
                page.text,
                citation,
                page_number=page.page_number,
            )
            for normalized in normalize_redbook_page(
                page.text,
                context={
                    "fiscal_year": document["fiscal_year"],
                    "government_level": self._government_level(document["source_id"]),
                    "evidence_id": evidence_id,
                    "extraction_method": "redbook_economic_line_v1",
                },
            ):
                values = {**normalized.values, "confidence": normalized.confidence}
                values["fingerprint"] = allocation_fingerprint(values)
                allocation_count += int(self.db.add_allocation(values))

        for table in extraction.tables:
            for row_number, row in enumerate(table.rows, start=1):
                row_data = {
                    header: row[index] if index < len(row) else None
                    for index, header in enumerate(table.headers)
                }
                row_text = " | ".join(str(value or "") for value in row)
                citation = _citation(
                    document,
                    table_number=table.table_number,
                    row_number=row_number,
                    sheet_name=table.sheet_name,
                )
                evidence_id = self.db.add_evidence(
                    document["id"],
                    row_text,
                    citation,
                    table_number=table.table_number,
                    row_number=row_number,
                    data=row_data,
                )
                normalized = normalize_row(
                    table.headers,
                    row,
                    context={
                        "fiscal_year": document["fiscal_year"],
                        "government_level": self._government_level(document["source_id"]),
                        "evidence_id": evidence_id,
                        "extraction_method": "table_header_mapping",
                    },
                )
                if not normalized:
                    continue
                values = {**normalized.values, "confidence": normalized.confidence}
                values["fingerprint"] = allocation_fingerprint(values)
                allocation_count += int(self.db.add_allocation(values))

        self.db.update_document(
            document["id"],
            status="processed",
            error=None,
            mime_type=mime_type,
            sha256=digest,
            local_path=str(path),
            retrieved_at=datetime.now(UTC).isoformat(),
        )
        return allocation_count

    def _download(self, document: dict) -> tuple[Path, str, str]:
        response = self.client.get(document["file_url"])
        response.raise_for_status()
        size = len(response.content)
        if size > self.settings.max_download_mb * 1024 * 1024:
            raise ValueError(f"Document exceeds {self.settings.max_download_mb} MB limit")

        mime_type = response.headers.get("content-type", "").split(";")[0]
        suffix = _suffix(document["file_url"], mime_type)
        digest = hashlib.sha256(response.content).hexdigest()
        directory = self.settings.raw_dir / document["source_id"]
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{document['id']}-{digest[:12]}{suffix}"
        path.write_bytes(response.content)
        return path, mime_type, digest

    def _government_level(self, source_id: str) -> str:
        source = self.db.fetch_one("SELECT government_level FROM sources WHERE id = ?", (source_id,))
        return source["government_level"] if source else "unknown"


def _suffix(url: str, mime_type: str) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix:
        return suffix
    return mimetypes.guess_extension(mime_type) or ".bin"


def _citation(
    document: dict,
    *,
    page_number: int | None = None,
    table_number: int | None = None,
    row_number: int | None = None,
    sheet_name: str | None = None,
) -> str:
    location = []
    if page_number:
        location.append(f"page {page_number}")
    if sheet_name:
        location.append(f"sheet {sheet_name}")
    if table_number:
        location.append(f"table {table_number}")
    if row_number:
        location.append(f"row {row_number}")
    suffix = f", {', '.join(location)}" if location else ""
    return f"{document['title']} ({document['file_url']}{suffix})"
