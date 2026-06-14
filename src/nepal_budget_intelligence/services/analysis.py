from typing import Any

from ..db import Database

AMOUNT_COLUMNS = {
    "proposed": "proposed_amount",
    "approved": "approved_amount",
    "released": "released_amount",
    "revised": "revised_amount",
    "spent": "spent_amount",
}

FILTER_COLUMNS = {
    "fiscal_year",
    "government_level",
    "ministry",
    "department",
    "province",
    "district",
    "municipality",
    "ward",
    "sector",
    "status",
}


class BudgetAnalysisService:
    def __init__(self, db: Database):
        self.db = db

    def search(
        self,
        *,
        query: str | None = None,
        filters: dict[str, str | None] | None = None,
        amount_stage: str = "approved",
        limit: int = 100,
    ) -> dict[str, Any]:
        amount_column = _amount_column(amount_stage)
        conditions, params = _conditions(filters or {})
        if query:
            conditions.append(
                "(a.project_name LIKE ? OR a.responsible_agency LIKE ? OR e.text LIKE ?)"
            )
            term = f"%{query}%"
            params.extend((term, term, term))
        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        rows = self.db.fetch_all(
            f"""
            SELECT a.*, d.title AS document_title, d.file_url AS source_url,
                   e.citation_label, e.page_number, e.table_number, e.row_number
            FROM allocations a
            JOIN evidence e ON e.id = a.evidence_id
            JOIN documents d ON d.id = e.document_id
            {where}
            ORDER BY COALESCE(a.{amount_column}, 0) DESC, a.project_name
            LIMIT ?
            """,
            (*params, min(limit, 500)),
        )
        return {
            "amount_stage": amount_stage,
            "count": len(rows),
            "results": rows,
            "uncertainty": _uncertainty(rows, amount_column),
        }

    def search_evidence(self, query: str, limit: int = 20) -> dict[str, Any]:
        term = f"%{query}%"
        rows = self.db.fetch_all(
            """
            SELECT e.text, e.citation_label, e.page_number,
                   e.table_number, e.row_number,
                   d.title AS document_title, d.fiscal_year, d.file_url AS source_url
            FROM evidence e
            JOIN documents d ON d.id = e.document_id
            WHERE e.text LIKE ?
            ORDER BY d.fiscal_year DESC, e.page_number, e.table_number, e.row_number
            LIMIT ?
            """,
            (term, min(limit, 100)),
        )
        return {
            "query": query,
            "count": len(rows),
            "results": rows,
            "notice": (
                "Evidence search returns source passages. "
                "Amounts are not treated as structured allocations unless normalized."
            ),
        }

def _amount_column(stage: str) -> str:
    try:
        return AMOUNT_COLUMNS[stage]
    except KeyError as exc:
        raise ValueError(f"Unknown amount stage: {stage}") from exc


def _conditions(filters: dict[str, str | None]) -> tuple[list[str], list[str]]:
    conditions: list[str] = []
    params: list[str] = []
    for field, value in filters.items():
        if value is None:
            continue
        if field not in FILTER_COLUMNS:
            raise ValueError(f"Unsupported filter: {field}")
        conditions.append(f"a.{field} = ?")
        params.append(value)
    return conditions, params


def _uncertainty(rows: list[dict[str, Any]], amount_column: str) -> list[str]:
    notes = []
    if any(row.get(amount_column) is None for row in rows):
        notes.append(f"Some records do not report {amount_column.replace('_', ' ')}.")
    if any((row.get("confidence") or 0) < 0.7 for row in rows):
        notes.append("Some rows were extracted with confidence below 0.70 and need review.")
    if any(not row.get("municipality") for row in rows):
        notes.append("Some source rows do not identify a municipality.")
    return notes
