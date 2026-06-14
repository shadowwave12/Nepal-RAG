# Nepal Budget Intelligence Prototype

This prototype answers one question first:

> Can we turn the Ministry of Finance Red Book into searchable budget records
> where every result links back to government evidence?

It intentionally covers only the federal Red Book source. Provincial and local
budgets, fiscal transfers, expenditure tracking, geospatial search, trends, and
accountability indicators are deferred until this ingestion loop works reliably.

## Prototype scope

- Discover Red Book files from the Ministry of Finance publication page
- Download and hash official documents
- Extract PDF text and tables, plus CSV and Excel rows
- Normalize common project, location, ministry, and amount columns
- Parse current-year approved values for five-digit Red Book economic lines
- Keep proposed, approved, released, revised, and spent amounts separate
- Attach each structured record to its source URL and table row
- Search structured records and cited source passages

## Architecture

```mermaid
flowchart LR
    A[MoF Red Book page] --> B[Document discovery]
    B --> C[Raw document archive]
    C --> D[PDF HTML spreadsheet extraction]
    D --> E[Evidence rows and pages]
    E --> F[Finance normalizer]
    F --> G[(SQLite MVP)]
    G --> H[Cited search API]
```

The `evidence` table is the audit spine. Every normalized allocation references
one evidence record, which references the original document and exact page or
table row where available.

## Quick start

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
nbi init-db
nbi discover
nbi process --limit 10
nbi serve
```

For development environments with a custom TLS setup, download with the system
client and ingest the file while retaining its official URL:

```powershell
nbi ingest-file `
  --file data/raw/redbook.pdf `
  --source-url "https://official-government-host/redbook.pdf" `
  --title "Red Book 2081/82" `
  --fiscal-year "2081/82"
```

Open `http://127.0.0.1:8000/docs` for the interactive API.

For networks that intercept TLS, set `NBI_CA_BUNDLE` to the organization's CA
certificate. Certificate verification remains enabled.

## Prototype API

Projects in a municipality:

```text
GET /allocations?municipality=Pokhara&fiscal_year=2082/83
```

Search by project text:

```text
GET /allocations?q=road&amount_stage=approved
```

Search extracted source passages when a PDF table has not normalized cleanly:

```text
GET /evidence/search?q=कृषि
```

Evidence search is deliberately labeled as source text, not structured budget
data.

The first source-specific parser labels Red Book economic-line amounts with
`amount_scale=source_unit_unverified`. The prototype does not multiply or compare
those values until the document's unit label is reliably extracted.

## Data integrity rules

1. A result without an evidence record is not inserted.
2. Original and landing-page URLs are retained.
3. Allocation stages are never silently combined.
4. Missing geography remains unknown; it is not inferred from project names.
5. Low-confidence rows are returned with an explicit warning.
## Not in this prototype

- Provincial or local government sources
- OCR for scanned documents
- Maps or distance queries
- Cross-year trends
- Duplicate-project or corruption claims
- Automated natural-language answers
- Production scheduling, monitoring, or PostgreSQL

The next milestone is determined by actual extraction quality on recent Red
Books, not by adding more endpoints.

## Official seed sources

- [Ministry of Finance](https://www.mof.gov.np/)
- [MoF Red Books](https://www.mof.gov.np/category/redbook/)
