from nepal_budget_intelligence.ingestion.normalizer import (
    map_headers,
    normalize_fiscal_year,
    normalize_redbook_page,
    normalize_row,
    parse_amount,
)


def test_normalize_fiscal_year_nepali_digits():
    # Nepali format: २०८०-०८१
    assert normalize_fiscal_year("२०८०-०८१") == "2080/81"


def test_normalize_fiscal_year_english_format():
    # English format: 2080-81
    assert normalize_fiscal_year("2080-81") == "2080/81"


def test_normalize_fiscal_year_mixed_format():
    # Mixed format: 2080-0081
    assert normalize_fiscal_year("2080-0081") == "2080/81"


def test_normalize_fiscal_year_slash_separator():
    # Alternative separator: 2080/81
    assert normalize_fiscal_year("2080/81") == "2080/81"


def test_normalize_fiscal_year_invalid_format():
    # Invalid: no year range
    assert normalize_fiscal_year("2080") is None
    assert normalize_fiscal_year("invalid") is None
    assert normalize_fiscal_year(None) is None
    assert normalize_fiscal_year("") is None


def test_normalize_fiscal_year_invalid_year_range():
    # Invalid: year range doesn't match sequential years
    assert normalize_fiscal_year("2080-85") is None


def test_parse_nepali_digits_and_crore_scale():
    assert parse_amount("१,२५.५", "करोड") == 1_255_000_000


def test_header_mapping_distinguishes_budget_stages():
    mapping = map_headers(["कार्यक्रम", "प्रस्तावित बजेट", "स्वीकृत बजेट", "खर्च"])
    assert mapping == {
        0: "project_name",
        1: "proposed_amount",
        2: "approved_amount",
        3: "spent_amount",
    }


def test_normalize_structured_row():
    result = normalize_row(
        ["Project Name", "District", "Municipality", "Approved Budget (NPR lakh)"],
        ["Health Post Construction", "Kaski", "Pokhara", "25"],
        context={"fiscal_year": "2082/83", "government_level": "federal"},
    )
    assert result is not None
    assert result.values["project_name"] == "Health Post Construction"
    assert result.values["approved_amount"] == 2_500_000
    assert result.values["district"] == "Kaski"
    assert result.confidence >= 0.7


def test_rows_without_project_are_ignored():
    assert (
        normalize_row(
            ["District", "Approved Budget"],
            ["Kaski", 10],
            context={"government_level": "federal"},
        )
        is None
    )


def test_redbook_page_parser_uses_only_current_year_approved_amount():
    rows = normalize_redbook_page(
        """
        21121
        पोशाक
        नेपाल सरकार
        नगद
        0
        1
        25
        25
        0
        0
        """,
        context={"fiscal_year": "2081/82", "government_level": "federal"},
    )
    assert len(rows) == 1
    assert rows[0].values["project_name"] == "21121 पोशाक"
    assert rows[0].values["approved_amount"] == 25
    assert rows[0].values["amount_scale"] == "source_unit_unverified"
    assert rows[0].values["funding_source"] == "Government of Nepal"
