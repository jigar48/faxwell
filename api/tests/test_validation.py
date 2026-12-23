from datetime import date

import pytest

from app.samples import generate
from app.validation import ndc_is_valid, normalize, npi_is_valid, parse_date, validate

TODAY = date(2026, 6, 1)
GOOD = generate(1, today=TODAY)[0].fields


def codes(changes=None, doc_type="new_prescription", **kw):
    return {(i.field, i.code) for i in validate(doc_type, {**GOOD, **(changes or {})}, today=TODAY, **kw)}


def test_clean_document_has_no_issues():
    assert codes() == set()


@pytest.mark.parametrize("npi,ok", [("1234567893", True), ("1234567890", False), ("3234567893", False), ("123456789", False)])
def test_npi(npi, ok):
    assert npi_is_valid(npi) is ok


def test_npi_catches_every_single_digit_error():
    good = "1234567893"
    for i, ch in enumerate(good):
        assert not any(npi_is_valid(good[:i] + d + good[i + 1:]) for d in "0123456789" if d != ch)


@pytest.mark.parametrize("ndc,ok", [("12345-6789-01", True), ("1234-5678-90", True), ("12345-678-90", True), ("12345-6789-0", True),
                                    ("12345678901", True), ("1234567890", False), ("1234-567-89", False), ("abcde-6789-01", False)])
def test_ndc(ndc, ok):
    assert ndc_is_valid(ndc) is ok


def test_two_digit_years_are_not_guessed():
    assert parse_date("03/04/26") is None
    assert normalize("date", "03/04/26") == "03/04/26"
    assert ("patient_dob", "bad_date") in codes({"patient_dob": "03/04/26"})


def test_normalize():
    assert normalize("date", "03/04/2026") == "2026-03-04"
    assert normalize("date", "March 4, 2026") == "2026-03-04"
    assert normalize("phone", "1-555-555-0142") == "(555) 555-0142"
    assert normalize("npi", "1234 567 893") == "1234567893"
    assert normalize("text", "  a \n b ") == "a b"
    assert normalize("text", "   ") is None


@pytest.mark.parametrize("change,expected", [
    ({"patient_name": None}, ("patient_name", "missing")),
    ({"prescriber_npi": "2000000000"}, ("prescriber_npi", "bad_npi")),
    ({"date_written": "2026-06-02"}, ("date_written", "future_date")),
    ({"date_written": "2025-01-01"}, ("date_written", "old_date")),
    ({"patient_dob": "2026-05-30", "date_written": "2026-05-01"}, ("date_written", "written_before_birth")),
    ({"patient_dob": "1880-01-01"}, ("patient_dob", "implausible_dob")),
    ({"quantity": "0"}, ("quantity", "bad_quantity")),
    ({"quantity": "thirty"}, ("quantity", "bad_quantity")),
    ({"refills": "PRN"}, ("refills", "bad_number")),
    ({"patient_phone": "555-0100"}, ("patient_phone", "bad_phone")),
])
def test_rules(change, expected):
    assert codes(change) == {expected}


def test_multiple_items_blocks():
    assert codes(multiple_items=True) == {(None, "multiple_items")}


def test_unsupported_types_have_no_field_checks():
    assert validate("junk", {}, today=TODAY) == []
