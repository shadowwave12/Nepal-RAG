from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query

from .config import get_settings
from .db import Database
from .services.analysis import BudgetAnalysisService

app = FastAPI(
    title="Nepal Budget Intelligence API",
    version="0.1.0",
    description="Prototype: cited search over Ministry of Finance Red Book records.",
)


def get_db() -> Database:
    db = Database(get_settings().database_path)
    db.initialize()
    return db


def get_service(db: Annotated[Database, Depends(get_db)]) -> BudgetAnalysisService:
    return BudgetAnalysisService(db)


@app.get("/health")
def health(db: Annotated[Database, Depends(get_db)]):
    documents = db.fetch_one("SELECT COUNT(*) AS count FROM documents")
    allocations = db.fetch_one("SELECT COUNT(*) AS count FROM allocations")
    return {
        "status": "ok",
        "documents": documents["count"],
        "allocations": allocations["count"],
    }


@app.get("/allocations")
def allocations(
    service: Annotated[BudgetAnalysisService, Depends(get_service)],
    q: str | None = None,
    fiscal_year: str | None = None,
    government_level: str | None = None,
    ministry: str | None = None,
    province: str | None = None,
    district: str | None = None,
    municipality: str | None = None,
    ward: str | None = None,
    sector: str | None = None,
    amount_stage: Literal["proposed", "approved", "released", "revised", "spent"] = "approved",
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    return service.search(
        query=q,
        filters={
            "fiscal_year": fiscal_year,
            "government_level": government_level,
            "ministry": ministry,
            "province": province,
            "district": district,
            "municipality": municipality,
            "ward": ward,
            "sector": sector,
        },
        amount_stage=amount_stage,
        limit=limit,
    )


@app.get("/evidence/search")
def evidence_search(
    service: Annotated[BudgetAnalysisService, Depends(get_service)],
    q: Annotated[str, Query(min_length=2)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return service.search_evidence(q, limit)

