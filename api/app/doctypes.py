"""What each document type contains. Extraction, validation and the UI all read this."""
from dataclasses import dataclass


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    kind: str  # text | date | phone | npi | ndc | quantity | integer | rx
    required: bool
    hint: str


_PATIENT = [
    FieldSpec("patient_name", "Patient name", "text", True, "Full name of the patient"),
    FieldSpec("patient_dob", "Date of birth", "date", True, "Patient date of birth"),
    FieldSpec("patient_phone", "Patient phone", "phone", False, "Patient phone number"),
]
_PRESCRIBER = [
    FieldSpec("prescriber_name", "Prescriber", "text", True, "Name of the prescriber, with credentials if shown"),
    FieldSpec("prescriber_npi", "Prescriber NPI", "npi", True, "10-digit NPI of the prescriber, not of a clinic or pharmacy"),
    FieldSpec("prescriber_phone", "Prescriber phone", "phone", False, "Prescriber or clinic phone, not the fax number"),
]
_DRUG = [
    FieldSpec("drug_name", "Drug", "text", True, "Drug name only, without strength or form"),
    FieldSpec("strength", "Strength", "text", True, "Strength with units, e.g. 10 mg"),
    FieldSpec("dosage_form", "Form", "text", False, "Dosage form, e.g. tablet"),
    FieldSpec("ndc", "NDC", "ndc", False, "National Drug Code, keeping its dashes"),
    FieldSpec("quantity", "Quantity", "quantity", True, "Quantity to dispense, the number only"),
]

SPECS: dict[str, list[FieldSpec]] = {
    "new_prescription": [
        *_PATIENT,
        FieldSpec("patient_address", "Patient address", "text", False, "Patient address on one line"),
        *_PRESCRIBER,
        *_DRUG,
        FieldSpec("directions", "Directions (sig)", "text", True, "Directions exactly as written; do not expand abbreviations"),
        FieldSpec("days_supply", "Days supply", "integer", False, "Days supply, only if written; do not calculate it"),
        FieldSpec("refills", "Refills", "integer", True, "Number of refills authorized; 0 only if the document says none or 0"),
        FieldSpec("date_written", "Date written", "date", True, "Date the prescription was written, not the fax date"),
    ],
    "refill_request": [
        FieldSpec("rx_number", "Rx number", "rx", True, "Existing prescription number"),
        *_PATIENT,
        *_PRESCRIBER,
        *_DRUG,
        FieldSpec("last_filled", "Last filled", "date", False, "Date last filled"),
        FieldSpec("date_requested", "Date requested", "date", True, "Date of this refill request"),
    ],
}

TYPE_LABELS = {
    "new_prescription": "New prescription",
    "refill_request": "Refill request",
    "prior_authorization": "Prior authorization",
    "insurance_card": "Insurance card",
    "junk": "Junk fax",
    "other": "Other",
}
