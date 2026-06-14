import csv
import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from openpyxl import load_workbook
import pdfplumber
from pypdf import PdfReader


@dataclass
class ExtractedPage:
    page_number: int | None
    text: str


@dataclass
class ExtractedTable:
    table_number: int
    headers: list[str]
    rows: list[list[Any]]
    sheet_name: str | None = None


@dataclass
class ExtractionResult:
    pages: list[ExtractedPage] = field(default_factory=list)
    tables: list[ExtractedTable] = field(default_factory=list)


def extract_document(
    path: Path,
    mime_type: str | None = None,
    *,
    max_pdf_pages: int | None = None,
) -> ExtractionResult:
    suffix = path.suffix.lower()
    if suffix == ".pdf" or mime_type == "application/pdf":
        return extract_pdf(path, max_pages=max_pdf_pages)
    if suffix in {".xlsx", ".xlsm"}:
        return extract_xlsx(path)
    if suffix == ".csv" or mime_type == "text/csv":
        return extract_csv(path)
    if suffix in {".html", ".htm"} or mime_type == "text/html":
        return extract_html(path)
    return ExtractionResult(pages=[ExtractedPage(None, path.read_text(errors="replace"))])


def extract_pdf(path: Path, max_pages: int | None = None) -> ExtractionResult:
    reader = PdfReader(path)
    page_count = min(len(reader.pages), max_pages or len(reader.pages))
    pages = [
        ExtractedPage(index, page.extract_text() or "")
        for index, page in enumerate(reader.pages[:page_count], start=1)
    ]
    tables: list[ExtractedTable] = []
    table_number = 0
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[:page_count]:
            for raw_table in page.extract_tables():
                rows = [[_clean_cell(value) for value in row] for row in raw_table if row]
                if len(rows) < 2:
                    continue
                header_index = _guess_header_index(rows)
                table_number += 1
                tables.append(
                    ExtractedTable(
                        table_number,
                        rows[header_index],
                        rows[header_index + 1 :],
                        sheet_name=f"PDF page {page.page_number}",
                    )
                )
    return ExtractionResult(pages=pages, tables=tables)


def extract_xlsx(path: Path) -> ExtractionResult:
    workbook = load_workbook(path, read_only=True, data_only=True)
    tables: list[ExtractedTable] = []
    for table_number, sheet in enumerate(workbook.worksheets, start=1):
        rows = [list(row) for row in sheet.iter_rows(values_only=True)]
        if not rows:
            continue
        header_index = _guess_header_index(rows)
        headers = [_clean_cell(value) for value in rows[header_index]]
        data_rows = [row for row in rows[header_index + 1 :] if any(v is not None for v in row)]
        tables.append(ExtractedTable(table_number, headers, data_rows, sheet.title))
    return ExtractionResult(tables=tables)


def extract_csv(path: Path) -> ExtractionResult:
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return ExtractionResult()
    return ExtractionResult(tables=[ExtractedTable(1, rows[0], rows[1:])])


def extract_html(path: Path) -> ExtractionResult:
    soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="replace"), "html.parser")
    text = "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
    tables = []
    for index, table in enumerate(soup.select("table"), start=1):
        rows = [
            [cell.get_text(" ", strip=True) for cell in row.select("th,td")]
            for row in table.select("tr")
        ]
        if rows:
            tables.append(ExtractedTable(index, rows[0], rows[1:]))
    return ExtractionResult(pages=[ExtractedPage(None, text)], tables=tables)


def _guess_header_index(rows: list[list[Any]]) -> int:
    candidates = rows[:20]
    return max(
        range(len(candidates)),
        key=lambda index: sum(
            value is not None and bool(str(value).strip()) for value in candidates[index]
        ),
    )


def _clean_cell(value: Any) -> str:
    return " ".join(str(value or "").split())
