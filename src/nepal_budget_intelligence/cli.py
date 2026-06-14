import argparse
import json
from pathlib import Path

import uvicorn

from .config import get_settings
from .db import Database
from .ingestion.pipeline import IngestionPipeline


def pipeline_source() -> dict[str, str]:
    return {
        "id": "mof-redbook",
        "name": "Ministry of Finance - Red Book",
        "government_level": "federal",
        "agency": "Ministry of Finance",
        "discovery_url": "https://www.mof.gov.np/category/redbook/",
    }


def main() -> None:
    parser = argparse.ArgumentParser(prog="nbi")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("init-db")

    discover = subparsers.add_parser("discover")
    discover.add_argument("--sources", type=Path, default=Path("config/sources.yml"))
    discover.add_argument("--source-id", action="append")

    process = subparsers.add_parser("process")
    process.add_argument("--limit", type=int, default=20)

    add_document = subparsers.add_parser("add-document")
    add_document.add_argument("--url", required=True)
    add_document.add_argument("--title", required=True)
    add_document.add_argument("--fiscal-year")

    ingest_file = subparsers.add_parser("ingest-file")
    ingest_file.add_argument("--file", type=Path, required=True)
    ingest_file.add_argument("--source-url", required=True)
    ingest_file.add_argument("--title", required=True)
    ingest_file.add_argument("--fiscal-year")

    serve = subparsers.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)

    args = parser.parse_args()
    settings = get_settings()
    db = Database(settings.database_path)
    db.initialize()

    if args.command == "init-db":
        print(f"Initialized {settings.database_path}")
    elif args.command == "discover":
        pipeline = IngestionPipeline(db, settings)
        count = pipeline.discover(
            args.sources,
            set(args.source_id) if args.source_id else None,
        )
        print(json.dumps({"discovered": count}))
    elif args.command == "process":
        pipeline = IngestionPipeline(db, settings)
        print(json.dumps(pipeline.process_pending(args.limit)))
    elif args.command == "add-document":
        source = pipeline_source()
        db.upsert_source(source)
        document_id = db.add_document(
            {
                "source_id": source["id"],
                "title": args.title,
                "landing_url": source["discovery_url"],
                "file_url": args.url,
                "document_type": "red_book",
                "fiscal_year": args.fiscal_year,
                "published_date": None,
            }
        )
        print(json.dumps({"document_id": document_id}))
    elif args.command == "ingest-file":
        pipeline = IngestionPipeline(db, settings)
        print(
            json.dumps(
                pipeline.ingest_local(
                    path=args.file,
                    source_url=args.source_url,
                    title=args.title,
                    fiscal_year=args.fiscal_year,
                )
            )
        )
    elif args.command == "serve":
        uvicorn.run("nepal_budget_intelligence.api:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
