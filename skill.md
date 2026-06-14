# SKILL.md

## Nepal Budget Intelligence

### Mission

Nepal Budget Intelligence is an evidence-first budget ingestion system.

The purpose of the project is to extract budget allocations from Nepal government financial documents and store them as structured, traceable records linked to source evidence.

The system is not a chatbot, knowledge graph, forecasting system, semantic search engine, analytics platform, or autonomous research agent.

Its primary responsibility is:

1. Discover budget documents.
2. Extract text and tables.
3. Create evidence records.
4. Normalize budget information.
5. Store allocations linked to evidence.
6. Make the data searchable.

Everything else is secondary.

---

## Core Principle

Evidence comes first.

Every allocation must be traceable to:

- a document
- a page
- a table row or text passage

If a value cannot be traced to evidence, it should not be stored as a fact.

Never invent:

- project names
- municipalities
- wards
- ministries
- fiscal years
- budget amounts
- locations

Missing information is acceptable.

Hallucinated information is not.

---

## Current Project Scope

The current system supports:

- Document discovery
- PDF/Excel/CSV/HTML extraction
- Evidence storage
- Allocation normalization
- SQLite persistence
- Search API

The current system does NOT support:

- OCR-heavy workflows
- LLM extraction pipelines
- Semantic search
- Knowledge graphs
- Vector databases
- Agent workflows
- Forecasting
- Budget prediction
- Geographic analysis
- Dashboard generation
- Cross-document entity resolution

Do not introduce these unless explicitly requested.

---

## Development Philosophy

Prefer simple solutions.

Before adding a dependency, ask:

"Can this be solved with existing code?"

Before adding a service, ask:

"Can SQLite handle this?"

Before adding AI, ask:

"Can deterministic code handle this?"

Before redesigning architecture, ask:

"Does this solve a current problem or an imagined future problem?"

Avoid premature optimization.

Avoid speculative architecture.

Avoid microservices.

Avoid distributed systems.

Avoid introducing infrastructure that is not currently required.

---

## Data Rules

### Evidence

Evidence is the source of truth.

Allocations are derived from evidence.

Evidence records must never be discarded simply because normalization failed.

Store raw evidence whenever possible.

### Allocations

An allocation may be incomplete.

Valid example:

- project_name
- fiscal_year
- amount

Invalid assumption:

- inferred municipality
- guessed district
- guessed ministry

Store NULL instead.

### Confidence

Confidence reflects extraction quality.

Confidence does not make information true.

Evidence determines truth.

---

## Database Rules

SQLite is the primary datastore.

Assume SQLite remains sufficient unless proven otherwise.

Do not introduce:

- PostgreSQL
- Elasticsearch
- Neo4j
- Redis
- Kafka

without explicit approval.

---

## API Rules

The API exists to expose stored data.

Keep endpoints simple.

Prefer:

- filtering
- pagination
- sorting

Avoid:

- autonomous analysis
- generated narratives
- speculative insights

Return evidence whenever possible.

---

## Testing Priorities

When adding tests, prioritize:

1. Normalization correctness
2. Amount parsing
3. Nepali digit handling
4. Extraction reliability
5. Pipeline integrity
6. Database writes

Do not spend significant effort on UI testing.

The project's value is data quality, not interface complexity.

---

## Metadata Normalization Strategy

### Current State Diagnosis

From API response analysis of 398 extracted allocations:

| Field | Status | Issue | Impact |
|-------|--------|-------|--------|
| `approved_amount` | ✓ Extracted | Good | HIGH: Primary value |
| `project_name` | ✓ Extracted | Nepali text + corruption | MEDIUM: Searchable but garbled |
| `fiscal_year` | ✗ NULL | Not extracted from source | HIGH: Critical filter missing |
| `ministry` | ✗ NULL | Not mapped from budget codes | HIGH: Essential filter missing |
| `sector` | ✓ Extracted | Placeholder text "Economic classification" | LOW: Generic, not useful |
| `government_level` | ✓ Extracted | Hard-coded to "federal" | MEDIUM: Needs validation |
| `responsible_agency` | ✗ NULL | Not extracted | MEDIUM: Useful but not critical |
| `confidence` | ✓ Extracted | Always 0.55 | MEDIUM: Needs calibration |

**Rule: Store NULL, never guess.**

### Phase 1: Fiscal Year Extraction (HIGHEST PRIORITY)

**Objective:** Extract fiscal year from evidence without hallucination.

**Source of Truth:**
- Document title contains fiscal year (e.g., "२०८०-०८१" = 2080-2081 Nepali years)
- Devanagari numerals must be normalized to standard Arabic numerals
- Fiscal year must match source document, never inferred from context

**Implementation Rule:**

```
1. Parse document.fiscal_year (already available from source metadata)
2. Normalize Nepali digits to Arabic: २०८० → 2080
3. Format as "YYYY/YY" (e.g., "2080/81")
4. Link allocation.fiscal_year = extracted fiscal_year
5. If document.fiscal_year is NULL, leave allocation.fiscal_year as NULL
```

**Testing Gate:**
- Allocations with extracted fiscal_year must have document.fiscal_year ≠ NULL
- Fiscal year format must match regex: `\d{4}/\d{2}`
- Never infer fiscal year from allocation table content

### Phase 2: Ministry Extraction (HIGH PRIORITY)

**Objective:** Map budget codes to ministry names using deterministic rules.

**Data Model:**

Nepal budget codes follow a structure in the Red Book:
- First 2-3 digits = Ministry/Department code
- Remaining digits = Expenditure classification

**Existing Evidence:**
- Budget code `20400` appears as "सवUVच अदालत" (Supreme Court) in project_name
- Budget code `20200` appears as "संघीय संसद" (Federal Parliament)

**Implementation Rule:**

```
1. Create budget_code_map.json:
   {
     "10300": {"ministry": "Office of Prime Minister", "nepali": "प्रधानमन्त्रीको कार्यालय"},
     "20200": {"ministry": "Federal Parliament", "nepali": "संघीय संसद"},
     "20400": {"ministry": "Supreme Court", "nepali": "सर्वोच्च अदालत"},
     ...
   }

2. Extract first 3-5 digits from project_name
3. Look up ministry in budget_code_map
4. If found: allocation.ministry = mapped_ministry
5. If NOT found: allocation.ministry = NULL
```

**Testing Gate:**
- Never map unless code exists in budget_code_map
- Store evidence: allocation.extraction_method should indicate "budget_code_mapping_v1"
- Review extracted vs. source for accuracy before deployment

### Phase 3: Confidence Calibration (MEDIUM PRIORITY)

**Current Issue:** All allocations have confidence=0.55, which is meaningless.

**Confidence Rules (Evidence-Based):**

```
High Confidence (0.80+):
  - Amount extracted from structured table cell
  - Fiscal year present in source document
  - Budget code recognized in mapping

Medium Confidence (0.60-0.79):
  - Amount inferred from text context
  - Fiscal year normalized from Nepali digits
  - Budget code requires partial matching

Low Confidence (<0.60):
  - Table parsing failed partially
  - Amount requires OCR correction
  - Fiscal year inferred from adjacent cells
```

**Implementation Rule:**

```
confidence = base_score * fiscal_year_factor * ministry_factor * amount_extraction_factor

Where:
  base_score = 0.50 (table extraction baseline)
  fiscal_year_factor = 1.3 if extracted, 0.8 if NULL
  ministry_factor = 1.2 if found in mapping, 0.9 if unmapped
  amount_extraction_factor = 1.2 if direct, 0.9 if normalized
```

### Phase 4: Project Name Cleaning (MEDIUM PRIORITY)

**Current Issue:** Project names contain Nepali text and Unicode corruption.

**Rule: Store raw evidence, normalize for display only.**

```
1. Keep original project_name in database (for audit trail)
2. Create project_name_normalized field:
   - Remove control characters
   - Normalize Nepali diacritics
   - Flag corrupted text with [CORRUPTED] marker
3. Never alter source text for searchability
```

### Testing Checklist (Scientific Approach)

Before deploying each phase:

- [ ] Unit tests verify mapping rules (no hallucination)
- [ ] Integration tests confirm no NULL allocation.fiscal_year when document.fiscal_year exists
- [ ] Sample of 20 allocations manually reviewed
- [ ] Confidence scores audited against extraction method
- [ ] Database constraints prevent invalid data

### Implementation Order

1. **Add fiscal year extraction** (data already available, easy win)
2. **Build budget code mapping** (deterministic lookup, no ML)
3. **Calibrate confidence scoring** (formula-based, testable)
4. **Normalize project names** (display layer, no data corruption)

## When Unsure

If a proposed change does not directly improve:

- discovery
- extraction
- normalization
- evidence quality
- allocation quality
- searchability

it is probably outside the current scope.

Favor small, incremental improvements over large architectural changes.
