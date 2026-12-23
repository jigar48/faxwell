"""Deterministic checks. No AI here: every rule can be read, tested and explained.

These are data-entry checks (format, presence, dates, duplicates). They make no
clinical judgement about whether a prescription is appropriate.
"""
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime

from .doctypes import SPECS, FieldSpec


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str  # error: must be fixed. warning: a person must confirm it.
    message: str
    field: str | None = None

    def as_dict(self):
        return asdict(self)


_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%m.%d.%Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y")
_NDC_SHAPES = {(5, 4, 2), (4, 4, 2), (5, 3, 2), (5, 4, 1)}


def parse_date(text: str) -> date | None:
    """Two-digit years are refused on purpose: 03/04/26 could be a birth year of 1926 or 2026."""
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def npi_is_valid(npi: str) -> bool:
    """Luhn check with the 80840 prefix that CMS assigns to NPIs."""
    if not re.fullmatch(r"[12]\d{9}", npi):
        return False
    total = 0
    for i, ch in enumerate(reversed("80840" + npi)):
        d = int(ch) * (2 if i % 2 else 1)
        total += d - 9 if d > 9 else d
    return total % 10 == 0


def ndc_is_valid(ndc: str) -> bool:
    if re.fullmatch(r"\d{11}", ndc):
        return True
    parts = ndc.split("-")
    return all(p.isascii() and p.isdigit() for p in parts) and tuple(map(len, parts)) in _NDC_SHAPES


def normalize(kind: str, value: str | None) -> str | None:
    """Put a value in its standard form. Text that can't be parsed is kept as is, so validation flags it."""
    if value is None:
        return None
    value = " ".join(value.split())
    if not value:
        return None
    if kind == "date":
        parsed = parse_date(value)
        return parsed.isoformat() if parsed else value
    if kind == "phone":
        digits = re.sub(r"\D", "", value)
        if len(digits) == 11 and digits.startswith("1"):
            digits = digits[1:]
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}" if len(digits) == 10 else value
    if kind == "npi":
        compact = re.sub(r"[\s-]", "", value)
        return compact if compact.isdigit() else value
    return value


def _check(spec: FieldSpec, value: str, today: date) -> Issue | None:
    def issue(code, severity, message):
        return Issue(code, severity, message, spec.name)

    if spec.kind == "date":
        d = parse_date(value)
        if not d:
            return issue("bad_date", "error", "Enter a full date with a four-digit year.")
        if d > today:
            return issue("future_date", "error", "This date is in the future.")
        if spec.name == "patient_dob" and today.year - d.year > 120:
            return issue("implausible_dob", "error", "This date of birth is more than 120 years ago.")
        if spec.name in ("date_written", "date_requested") and (today - d).days > 365:
            return issue("old_date", "warning", "This date is more than a year ago.")
    elif spec.kind == "phone" and len(re.sub(r"\D", "", value)) != 10:
        return issue("bad_phone", "error", "A US phone number has 10 digits.")
    elif spec.kind == "npi" and not npi_is_valid(value):
        return issue("bad_npi", "error", "This NPI fails its check digit, so at least one digit is wrong.")
    elif spec.kind == "ndc" and not ndc_is_valid(value):
        return issue("bad_ndc", "error", "An NDC has 10 digits with dashes, or 11 digits.")
    elif spec.kind == "quantity":
        if not re.fullmatch(r"\d{1,5}(\.\d{1,3})?", value) or float(value) == 0:
            return issue("bad_quantity", "error", "Enter the quantity as a number above zero.")
    elif spec.kind == "integer" and not re.fullmatch(r"\d{1,3}", value):
        return issue("bad_number", "error", "Enter a whole number.")
    elif spec.kind == "rx" and not re.search(r"\d", value):
        return issue("bad_rx_number", "error", "A prescription number contains digits.")
    return None


def validate(doc_type: str | None, values: dict[str, str | None], *, today: date,
             multiple_items: bool = False, duplicates: list[dict] | None = None) -> list[Issue]:
    if doc_type not in SPECS:
        return []
    issues = []
    if multiple_items:
        issues.append(Issue("multiple_items", "error",
                            "This document lists more than one prescription. Split it and upload each one, or the rest would be lost."))
    for spec in SPECS[doc_type]:
        value = values.get(spec.name)
        if not value:
            if spec.required:
                issues.append(Issue("missing", "error", f"{spec.label} is required.", spec.name))
            continue
        if found := _check(spec, value, today):
            issues.append(found)
    dob, written = (parse_date(values.get(n) or "") for n in ("patient_dob", "date_written"))
    if dob and written and written < dob:
        issues.append(Issue("written_before_birth", "error", "Written before the patient was born.", "date_written"))
    for dup in duplicates or []:
        why = "is the same file" if dup["same_file"] else "has the same patient, drug, strength and date"
        issues.append(Issue(f"duplicate:{dup['id']}", "warning", f"Possible duplicate: {dup['filename']} {why}."))
    return issues
