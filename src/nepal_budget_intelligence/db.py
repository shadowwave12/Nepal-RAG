import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    government_level TEXT NOT NULL,
    agency TEXT NOT NULL,
    discovery_url TEXT NOT NULL,
    last_crawled_at TEXT
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL REFERENCES sources(id),
    title TEXT NOT NULL,
    landing_url TEXT,
    file_url TEXT NOT NULL UNIQUE,
    document_type TEXT,
    fiscal_year TEXT,
    published_date TEXT,
    mime_type TEXT,
    sha256 TEXT,
    local_path TEXT,
    status TEXT NOT NULL DEFAULT 'discovered',
    error TEXT,
    retrieved_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_number INTEGER,
    table_number INTEGER,
    row_number INTEGER,
    text TEXT NOT NULL,
    data_json TEXT,
    citation_label TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS allocations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_name TEXT NOT NULL,
    fiscal_year TEXT,
    government_level TEXT NOT NULL,
    ministry TEXT,
    department TEXT,
    province TEXT,
    district TEXT,
    municipality TEXT,
    ward TEXT,
    sector TEXT,
    proposed_amount REAL,
    approved_amount REAL,
    released_amount REAL,
    revised_amount REAL,
    spent_amount REAL,
    currency TEXT NOT NULL DEFAULT 'NPR',
    amount_scale TEXT,
    funding_source TEXT,
    responsible_agency TEXT,
    status TEXT,
    location_text TEXT,
    latitude REAL,
    longitude REAL,
    evidence_id INTEGER NOT NULL REFERENCES evidence(id),
    confidence REAL NOT NULL DEFAULT 0.5,
    extraction_method TEXT NOT NULL,
    fingerprint TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_allocations_fy ON allocations(fiscal_year);
CREATE INDEX IF NOT EXISTS idx_allocations_location
    ON allocations(province, district, municipality, ward);
CREATE INDEX IF NOT EXISTS idx_allocations_org ON allocations(ministry, department);
CREATE INDEX IF NOT EXISTS idx_allocations_sector ON allocations(sector);
CREATE INDEX IF NOT EXISTS idx_evidence_document ON evidence(document_id);
"""


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def upsert_source(self, source: dict[str, Any]) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO sources(id, name, government_level, agency, discovery_url)
                VALUES (:id, :name, :government_level, :agency, :discovery_url)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name,
                    government_level=excluded.government_level,
                    agency=excluded.agency,
                    discovery_url=excluded.discovery_url
                """,
                source,
            )

    def add_document(self, document: dict[str, Any]) -> int:
        payload = {**document, "metadata_json": json.dumps(document.get("metadata", {}))}
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO documents(
                    source_id, title, landing_url, file_url, document_type,
                    fiscal_year, published_date, metadata_json
                ) VALUES (
                    :source_id, :title, :landing_url, :file_url, :document_type,
                    :fiscal_year, :published_date, :metadata_json
                )
                ON CONFLICT(file_url) DO UPDATE SET
                    title=excluded.title,
                    landing_url=excluded.landing_url,
                    document_type=COALESCE(excluded.document_type, documents.document_type),
                    fiscal_year=COALESCE(excluded.fiscal_year, documents.fiscal_year),
                    published_date=COALESCE(excluded.published_date, documents.published_date)
                """,
                payload,
            )
            row = connection.execute(
                "SELECT id FROM documents WHERE file_url = ?", (document["file_url"],)
            ).fetchone()
            return int(row["id"])

    def update_document(self, document_id: int, **fields: Any) -> None:
        if not fields:
            return
        assignments = ", ".join(f"{key} = ?" for key in fields)
        with self.connect() as connection:
            connection.execute(
                f"UPDATE documents SET {assignments} WHERE id = ?",
                (*fields.values(), document_id),
            )

    def add_evidence(
        self,
        document_id: int,
        text: str,
        citation_label: str,
        *,
        page_number: int | None = None,
        table_number: int | None = None,
        row_number: int | None = None,
        data: dict[str, Any] | None = None,
    ) -> int:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO evidence(
                    document_id, page_number, table_number, row_number,
                    text, data_json, citation_label
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    page_number,
                    table_number,
                    row_number,
                    text,
                    json.dumps(data, ensure_ascii=False) if data else None,
                    citation_label,
                ),
            )
            return int(cursor.lastrowid)

    def add_allocation(self, allocation: dict[str, Any]) -> bool:
        columns = ", ".join(allocation)
        placeholders = ", ".join("?" for _ in allocation)
        with self.connect() as connection:
            cursor = connection.execute(
                f"INSERT OR IGNORE INTO allocations({columns}) VALUES ({placeholders})",
                tuple(allocation.values()),
            )
            return cursor.rowcount == 1

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self.connect() as connection:
            return [dict(row) for row in connection.execute(sql, params).fetchall()]

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self.connect() as connection:
            row = connection.execute(sql, params).fetchone()
            return dict(row) if row else None

