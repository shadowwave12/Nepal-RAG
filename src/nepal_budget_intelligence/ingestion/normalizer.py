import hashlib
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import unquote
from typing import Any

NEPALI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
NON_NUMERIC = re.compile(r"[^0-9.\-]")
CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
ECONOMIC_CODE = re.compile(r"^\d{5}$")
PLAIN_AMOUNT = re.compile(r"^-?\d[\d,]*(?:\.\d+)?$")

FIELD_ALIASES = {
    "project_name": (
        "project",
        "project name",
        "program",
        "programme",
        "activity",
        "आयोजना",
        "कार्यक्रम",
        "क्रियाकलाप",
        "शीर्षक",
    ),
    "ministry": ("ministry", "मन्त्रालय", "मंत्रालय"),
    "department": ("department", "विभाग"),
    "province": ("province", "प्रदेश"),
    "district": ("district", "जिल्ला"),
    "municipality": (
        "municipality",
        "local level",
        "local government",
        "पालिका",
        "स्थानीय तह",
        "नगरपालिका",
        "गाउँपालिका",
    ),
    "ward": ("ward", "वडा"),
    "sector": ("sector", "क्षेत्र"),
    "funding_source": ("funding source", "source", "स्रोत", "वित्तीय स्रोत"),
    "responsible_agency": ("responsible agency", "implementing agency", "कार्यान्वयन निकाय"),
    "status": ("status", "progress", "स्थिति", "प्रगति"),
    "proposed_amount": ("proposed", "proposal", "प्रस्तावित"),
    "approved_amount": (
        "approved",
        "appropriation",
        "allocation",
        "budget",
        "विनियोजन",
        "स्वीकृत",
        "बजेट",
    ),
    "released_amount": ("released", "release", "निकासा"),
    "revised_amount": ("revised", "संशोधित"),
    "spent_amount": ("spent", "expenditure", "actual", "खर्च", "यथार्थ"),
}

SCALE_MULTIPLIERS = {
    "unit": 1,
    "thousand": 1_000,
    "हजार": 1_000,
    "lakh": 100_000,
    "लाख": 100_000,
    "crore": 10_000_000,
    "करोड": 10_000_000,
    "million": 1_000_000,
    "billion": 1_000_000_000,
}


@dataclass(frozen=True)
class NormalizedAllocation:
    values: dict[str, Any]
    confidence: float


def canonical_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).translate(NEPALI_DIGITS)
    return " ".join(text.casefold().split())


def parse_amount(value: Any, scale: str | None = None) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        text = canonical_text(value).replace(",", "")
        if text in {"", "-", "—", "na", "n/a"}:
            return None
        cleaned = NON_NUMERIC.sub("", text)
        if cleaned in {"", "-", ".", "-."}:
            return None
        try:
            number = float(cleaned)
        except ValueError:
            return None
    return number * SCALE_MULTIPLIERS.get(canonical_text(scale), 1)


def normalize_fiscal_year(value: Any) -> str | None:
    """
    Normalize fiscal year to YYYY/YY format.
    
    Handles:
    - Nepali digits: २०८०-०८१ → 2080/81
    - Mixed formats: 2080-0081 → 2080/81
    - English: 2080-81 → 2080/81
    
    Returns None if invalid.
    Scientific principle: Never infer, only normalize.
    """
    if value is None or value == "":
        return None
    
    # Convert to string and normalize Nepali digits
    text = unquote(canonical_text(value).strip())
    
    # Extract year range (handle - or / separator)
    match = re.search(r"(\d{4})[-/:](\d{2,4})", text)
    if not match:
        return None
    
    start_year = match.group(1)
    end_year_part = match.group(2)
    
    # If end year is 3 or 4 digits, take last 2 digits
    if len(end_year_part) >= 3:
        end_year = end_year_part[-2:]
    else:
        # If 2 digits, use as-is
        end_year = end_year_part
    
    # Validate: end year should be start_year + 1 (last 2 digits)
    try:
        start_int = int(start_year)
        end_int = int(end_year)
        expected_end = (start_int + 1) % 100
        # Allow 1-2 year difference for fiscal year variations
        if not (end_int == expected_end or end_int == expected_end + 1):
            return None
    except ValueError:
        return None
    
    return f"{start_year}/{end_year}"


def map_headers(headers: list[str]) -> dict[int, str]:
    result: dict[int, str] = {}
    for index, header in enumerate(headers):
        normalized = canonical_text(header)
        matches = [
            (field, alias)
            for field, aliases in FIELD_ALIASES.items()
            for alias in aliases
            if canonical_text(alias) in normalized
        ]
        if matches:
            result[index] = max(matches, key=lambda item: len(item[1]))[0]
    return result


def normalize_row(
    headers: list[str],
    row: list[Any],
    *,
    context: dict[str, Any],
) -> NormalizedAllocation | None:
    mapping = map_headers(headers)
    values = {field: row[index] for index, field in mapping.items() if index < len(row)}
    project_name = str(values.get("project_name") or "").strip()
    if not project_name:
        return None

    scale = detect_scale(" ".join(headers))
    for amount_field in (
        "proposed_amount",
        "approved_amount",
        "released_amount",
        "revised_amount",
        "spent_amount",
    ):
        values[amount_field] = parse_amount(values.get(amount_field), scale)

    normalized = {
        **context,
        **{key: _clean(value) for key, value in values.items() if not key.endswith("_amount")},
        **{key: values.get(key) for key in values if key.endswith("_amount")},
        "project_name": project_name,
        "currency": "NPR",
        "amount_scale": scale,
    }
    meaningful = sum(
        normalized.get(field) not in (None, "")
        for field in ("ministry", "province", "district", "municipality", "sector")
    )
    amount_present = any(
        normalized.get(field) is not None
        for field in (
            "proposed_amount",
            "approved_amount",
            "released_amount",
            "revised_amount",
            "spent_amount",
        )
    )
    confidence = min(0.98, 0.45 + meaningful * 0.06 + (0.2 if amount_present else 0))
    return NormalizedAllocation(normalized, confidence)


def detect_scale(text: str) -> str:
    normalized = canonical_text(text)
    for scale in SCALE_MULTIPLIERS:
        if scale != "unit" and scale in normalized:
            return scale
    return "unit"


def allocation_fingerprint(values: dict[str, Any]) -> str:
    identity = "|".join(
        canonical_text(values.get(field))
        for field in (
            "project_name",
            "fiscal_year",
            "government_level",
            "ministry",
            "province",
            "district",
            "municipality",
            "ward",
            "approved_amount",
            "spent_amount",
            "evidence_id",
        )
    )
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def normalize_redbook_page(text: str, *, context: dict[str, Any]) -> list[NormalizedAllocation]:
    lines = [
        CONTROL_CHARACTERS.sub("", line).strip()
        for line in text.splitlines()
        if CONTROL_CHARACTERS.sub("", line).strip()
    ]
    starts = [index for index, line in enumerate(lines) if ECONOMIC_CODE.fullmatch(line)]
    allocations: list[NormalizedAllocation] = []

    fiscal_year = normalize_fiscal_year(context.get("fiscal_year"))

    for position, start in enumerate(starts):
        end = starts[position + 1] if position + 1 < len(starts) else len(lines)
        chunk = lines[start:end]
        amount_index = next(
            (index for index, value in enumerate(chunk[1:], start=1) if PLAIN_AMOUNT.fullmatch(value)),
            None,
        )
        if amount_index is None:
            continue
        amounts = [
            parse_amount(value)
            for value in chunk[amount_index:]
            if PLAIN_AMOUNT.fullmatch(value)
        ]
        if len(amounts) < 3 or amounts[2] is None:
            continue

        label_parts = [
            value
            for value in chunk[1:amount_index]
            if value not in {"नेपाल सरकार", "नगद"} and not PLAIN_AMOUNT.fullmatch(value)
        ]
        label = " ".join(label_parts).strip()
        if not label:
            continue

        values = {
            **context,
            "project_name": f"{chunk[0]} {label}",
            "sector": "Economic classification",
            "approved_amount": amounts[2],
            "currency": "NPR",
            "amount_scale": "source_unit_unverified",
            "funding_source": _funding_source(chunk),
            "fiscal_year": fiscal_year,
        }
        allocations.append(NormalizedAllocation(values, 0.55))

    return allocations


def _funding_source(chunk: list[str]) -> str | None:
    joined = " ".join(chunk)
    if "नेपाल सरकार" in joined:
        return "Government of Nepal"
    if "वैदेशिक अनुदान" in joined:
        return "Foreign grant"
    if "ऋण" in joined:
        return "Loan"
    return None


def _clean(value: Any) -> str | None:
    text = " ".join(str(value or "").split())
    return text or None
