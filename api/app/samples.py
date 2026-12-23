"""Synthetic pharmacy faxes with known answers.

Everyone here is invented. Phones use the reserved 555-01xx range, NDCs use a
made-up labeler, and NPIs start with 2: they pass the check digit, but that
range has not been issued to real providers.
"""
import io
import random
from dataclasses import dataclass
from datetime import date, timedelta

import pdfplumber
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from .validation import npi_is_valid

FIRST = "Avery Jordan Maya Theo Priya Samuel Lena Marcus Ines Caleb Nora Victor Amara Felix Rosa Dmitri".split()
LAST = "Fennimore Okoye Lindqvist Barrow Castellan Whitlock Adeyemi Marsh Petrov Quill Ramires Thorne Ueda Vance".split()
STREETS = ["Alder Street", "Quarry Road", "Mill Lane", "Harbor Avenue", "Juniper Court"]
DRUGS = [("Lisinopril", "10 mg", "tablet", "Take 1 tablet by mouth once daily", 30),
         ("Metformin", "500 mg", "tablet", "Take 1 tablet by mouth twice daily with meals", 60),
         ("Atorvastatin", "20 mg", "tablet", "Take 1 tablet by mouth at bedtime", 30),
         ("Amoxicillin", "500 mg", "capsule", "Take 1 capsule by mouth three times daily", 30),
         ("Levothyroxine", "75 mcg", "tablet", "1 tab PO QAM on an empty stomach", 90),
         ("Omeprazole", "20 mg", "capsule", "1 cap PO daily before breakfast", 30),
         ("Sertraline", "50 mg", "tablet", "Take 1 tablet by mouth every morning", 30)]
LAYOUTS = ("form", "grid", "letter")


@dataclass
class Sample:
    filename: str
    data: bytes
    doc_type: str
    fields: dict[str, str]
    layout: str
    scanned: bool
    multiple_items: bool = False


def _npi(rng):
    while True:
        npi = f"2{rng.randrange(10**9):09d}"
        if npi_is_valid(npi):
            return npi


def _facts(rng: random.Random, doc_type: str, today: date) -> dict[str, str]:
    drug, strength, form, sig, qty = rng.choice(DRUGS)
    written = today - timedelta(days=rng.randrange(1, 20))
    facts = {
        "patient_name": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
        "patient_dob": (date(1938, 1, 1) + timedelta(days=rng.randrange(25000))).isoformat(),
        "patient_phone": f"(555) 555-01{rng.randrange(100):02d}",
        "prescriber_name": f"Dr. {rng.choice(FIRST)} {rng.choice(LAST)}",
        "prescriber_npi": _npi(rng),
        "prescriber_phone": f"(555) 555-01{rng.randrange(100):02d}",
        "drug_name": drug, "strength": strength, "dosage_form": form,
        "ndc": f"99999-{rng.randrange(1000, 9999)}-{rng.randrange(10, 99)}", "quantity": str(qty),
    }
    if doc_type == "new_prescription":
        facts |= {"patient_address": f"{rng.randrange(10, 999)} {rng.choice(STREETS)}, Springfield",
                  "directions": sig, "days_supply": "30", "refills": str(rng.randrange(6)),
                  "date_written": written.isoformat()}
    else:
        facts |= {"rx_number": str(rng.randrange(6_000_000, 7_999_999)),
                  "last_filled": (written - timedelta(days=30)).isoformat(), "date_requested": written.isoformat()}
    return facts


_LABEL = {
    "patient_name": "Patient", "patient_dob": "DOB", "patient_phone": "Patient phone", "patient_address": "Address",
    "prescriber_name": "Prescriber", "prescriber_npi": "NPI", "prescriber_phone": "Prescriber phone",
    "drug_name": "Drug", "strength": "Strength", "dosage_form": "Form", "ndc": "NDC", "quantity": "Qty",
    "directions": "Sig", "days_supply": "Days supply", "refills": "Refills", "date_written": "Date written",
    "rx_number": "Rx number", "last_filled": "Last filled", "date_requested": "Date requested",
}
_ORDER = ["rx_number", *[k for k in _LABEL if k != "rx_number"]]


def _us(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{m}/{d}/{y}"


def _draw(facts: dict, doc_type: str, layout: str) -> bytes:
    shown = {k: _us(v) if k in ("patient_dob", "date_written", "last_filled", "date_requested") else v
             for k, v in facts.items()}
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter, invariant=1)
    c.setFont("Courier", 8)
    c.drawString(40, 770, "FAX  FROM 555-555-0100  TO 555-555-0199  PAGE 1 OF 1")
    title = "NEW PRESCRIPTION" if doc_type == "new_prescription" else "REFILL REQUEST"
    c.setFont("Helvetica-Bold", 17)
    c.drawString(60, 725, f"Cedar Hollow Clinic: {title}" if layout != "letter" else "Cedar Hollow Clinic")
    if layout == "form":
        y = 685
        for key in filter(shown.get, _ORDER):
            c.setFont("Helvetica-Bold", 11)
            c.drawString(60, y, f"{_LABEL[key]}:")
            c.setFont("Helvetica", 11)
            c.drawString(190, y, shown[key])
            c.setLineWidth(0.4)
            c.line(186, y - 4, 540, y - 4)
            y -= 29
    elif layout == "grid":
        keys = [k for k in _ORDER if k in shown and k not in ("directions", "patient_address")]
        for i, key in enumerate(keys):
            x, y = 60 + 250 * (i % 2), 675 - 44 * (i // 2)
            c.rect(x - 6, y - 12, 244, 36, stroke=1)
            c.setFont("Helvetica", 10)
            c.drawString(x, y, f"{_LABEL[key]}: {shown[key]}")
        y = 675 - 44 * ((len(keys) + 1) // 2) - 10
        for key in ("patient_address", "directions"):
            if key in shown:
                c.drawString(60, y, f"{_LABEL[key]}: {shown[key]}")
                y -= 26
    else:
        s = shown
        if doc_type == "new_prescription":
            lines = [s["date_written"], "", "To the pharmacist,", "",
                     f"Please dispense the following prescription for {s['patient_name']}, born {s['patient_dob']},",
                     f"of {s['patient_address']} (tel. {s['patient_phone']}).", "",
                     f"    {s['drug_name']} {s['strength']} {s['dosage_form']}   #{s['quantity']}   (NDC {s['ndc']})",
                     f"    {s['directions']}", f"    {s['days_supply']} day supply, refill x{s['refills']}", ""]
        else:
            lines = [s["date_requested"], "", "To the prescriber,", "",
                     f"Our patient {s['patient_name']}, born {s['patient_dob']} (tel. {s['patient_phone']}),",
                     f"asks to refill prescription no. {s['rx_number']}, last filled {s['last_filled']}:", "",
                     f"    {s['drug_name']} {s['strength']} {s['dosage_form']}   #{s['quantity']}   (NDC {s['ndc']})", ""]
        lines += [f"Prescriber {s['prescriber_name']}, NPI {s['prescriber_npi']}", f"Telephone {s['prescriber_phone']}"]
        c.setFont("Times-Roman", 12)
        for i, line in enumerate(lines):
            c.drawString(60, 685 - 22 * i, line)
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(60, 40, "Synthetic document for testing. Every person and number is invented.")
    c.save()
    return buf.getvalue()


def _degrade(pdf: bytes, rng: random.Random) -> bytes:
    """Make it look faxed: low resolution, skew, blur, speckle, black and white."""
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        image = doc.pages[0].to_image(resolution=130).original.convert("L")
    image = image.rotate(rng.uniform(-1.6, 1.6), fillcolor=255, resample=Image.Resampling.BICUBIC)
    image = image.filter(ImageFilter.GaussianBlur(0.6))
    px = image.load()
    for _ in range(1500):
        px[rng.randrange(image.width), rng.randrange(image.height)] = rng.choice((0, 0, 255))
    image = image.point(lambda v: 255 if v > 150 else 0).convert("1")
    out = io.BytesIO()
    image.save(out, "TIFF", compression="group4", dpi=(130, 130))
    return out.getvalue()


def generate(count: int, seed: int = 7, today: date | None = None) -> list[Sample]:
    rng, today = random.Random(seed), today or date.today()
    samples = []
    for i in range(count):
        doc_type = "new_prescription" if i % 2 == 0 else "refill_request"
        layout, scanned = LAYOUTS[i % 3], i % 4 == 3
        facts = _facts(rng, doc_type, today)
        data = _draw(facts, doc_type, layout)
        if scanned:
            data = _degrade(data, rng)
        samples.append(Sample(f"fax-{seed:02d}{i + 1:03d}.{'tiff' if scanned else 'pdf'}", data, doc_type, facts, layout, scanned))
    return samples


def bad_npi_sample(today: date | None = None) -> Sample:
    """A clean form with one wrong NPI digit, to show the check digit catching it."""
    facts = _facts(random.Random(99), "new_prescription", today or date.today())
    facts["prescriber_npi"] = facts["prescriber_npi"][:-1] + str((int(facts["prescriber_npi"][-1]) + 3) % 10)
    return Sample("fax-npi-typo.pdf", _draw(facts, "new_prescription", "form"), "new_prescription", facts, "form", False)
