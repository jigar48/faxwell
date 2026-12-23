"""Difficult synthetic faxes: handwriting, corrections, photos, bad lines, mixed documents.

Each one tests something specific that goes wrong in a real fax queue. As in
samples.py, every person and number is invented.
"""
import io
import random
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .samples import Sample, _facts, _npi, _us

FONTS = Path(__file__).parent / "fonts"
W, H = 1275, 1650  # US letter at 150 dpi
INK = (25, 40, 110)


def _font(name: str, size: int):
    # The basic layout engine draws the same on every machine, so test files are identical everywhere.
    return ImageFont.truetype(str(FONTS / f"{name}.woff"), size, layout_engine=ImageFont.Layout.BASIC)


class Page:
    def __init__(self, rng: random.Random):
        self.rng, self.image = rng, Image.new("RGB", (W, H), "white")
        self.draw = ImageDraw.Draw(self.image)

    def text(self, x, y, text, size=24, font="sans"):
        self.draw.text((x, y), text, "black", _font(font, size))

    def hand(self, x, y, text, size=46, font="caveat"):
        """Handwriting: each word tilts and drifts a little."""
        f = _font(font, size)
        for word in text.split(" "):
            w = int(f.getlength(word))
            layer = Image.new("L", (w + 40, size * 2), 0)
            ImageDraw.Draw(layer).text((20, size // 3), word, 255, f)
            layer = layer.rotate(self.rng.uniform(-3, 3), resample=Image.Resampling.BICUBIC)
            self.image.paste(INK, (int(x) - 20, int(y - size // 3 + self.rng.randint(-4, 4))), layer)
            x += w + size * 0.28

    def line(self, x0, y0, x1, y1, width=2, fill="black"):
        self.draw.line((x0, y0, x1, y1), fill, width)

    def row(self, y, label, value="", hand=False, x=100, to=1150, gap=270):
        self.text(x, y, label, 24, "sans-bold")
        self.line(x + gap, y + 34, to, y + 34, 1)
        if value:
            self.hand(x + gap + 10, y - 12, value) if hand else self.text(x + gap + 10, y, value)

    def header(self, title, clinic="Cedar Hollow Clinic"):
        self.text(100, 40, "FAX  FROM 555-555-0100  TO 555-555-0199", 18)
        self.text(100, 95, clinic, 40, "serif")
        self.text(100, 155, title, 26, "sans-bold")
        self.line(100, 200, 1175, 200, 3)
        self.text(100, 1600, "Synthetic document for testing. Every person and number is invented.", 16)


def _fax(image: Image.Image, rng, *, skew=1.5, speckle=2500, scale=1.0, threshold=165, streaks=0) -> Image.Image:
    g = image.convert("L").rotate(rng.uniform(-skew, skew), fillcolor=255, resample=Image.Resampling.BICUBIC)
    if scale != 1:
        g = g.resize((int(g.width * scale), int(g.height * scale)), Image.Resampling.BILINEAR)
    g = g.filter(ImageFilter.GaussianBlur(0.7))
    px = g.load()
    for _ in range(speckle):
        px[rng.randrange(g.width), rng.randrange(g.height)] = rng.choice((0, 0, 255))
    d = ImageDraw.Draw(g)
    for _ in range(streaks):
        y = rng.randrange(g.height)
        d.line((0, y, g.width, y), rng.choice((0, 255, 255)), 1)
    return g.point(lambda v: 255 if v > threshold else 0).convert("1")


def _photo(image: Image.Image, rng) -> Image.Image:
    """A phone photo: angled page on a desk, uneven light, shadow in one corner."""
    size = (1500, 1900)
    corners = [(120, 90), (60, 1800), (1440, 1840), (1330, 150)]
    coeffs = _perspective(corners, [(0, 0), (0, H), (W, H), (W, 0)])
    page = image.transform(size, Image.Transform.PERSPECTIVE, coeffs, Image.Resampling.BICUBIC)
    mask = Image.new("L", image.size, 255).transform(size, Image.Transform.PERSPECTIVE, coeffs)
    out = Image.new("RGB", size, (112, 84, 60))
    out.paste(page, mask=mask)
    light = Image.linear_gradient("L").rotate(35, expand=True).crop((90, 90, 266, 266)).resize(size).point(lambda v: 130 + v // 2)
    out = ImageChops.multiply(out, Image.merge("RGB", (light, light.point(lambda v: int(v * .97)), light.point(lambda v: int(v * .88)))))
    return out.filter(ImageFilter.GaussianBlur(0.9))


def _perspective(target, source):
    """Solve for the 8 perspective coefficients with Gaussian elimination."""
    rows = []
    for (x, y), (u, v) in zip(target, source, strict=True):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v]]
    for i in range(8):
        pivot = max(range(i, 8), key=lambda r: abs(rows[r][i]))
        rows[i], rows[pivot] = rows[pivot], rows[i]
        rows[i] = [v / rows[i][i] for v in rows[i]]
        for r in range(8):
            if r != i:
                rows[r] = [a - rows[r][i] * b for a, b in zip(rows[r], rows[i], strict=True)]
    return [r[8] for r in rows]


def _save(*pages: Image.Image, kind="TIFF") -> bytes:
    out = io.BytesIO()
    if kind == "JPEG":
        pages[0].save(out, "JPEG", quality=72)
    elif kind == "PDF":
        pages[0].convert("L").save(out, "PDF", save_all=True, append_images=[p.convert("L") for p in pages[1:]], resolution=150)
    else:
        pages[0].save(out, "TIFF", compression="group4", save_all=True, append_images=pages[1:])
    return out.getvalue()


_RX = [("Patient", "patient_name"), ("Date of birth", "patient_dob"), ("Patient phone", "patient_phone"), ("Address", "patient_address"),
       ("Drug", "drug_name"), ("Strength", "strength"), ("Form", "dosage_form"), ("Quantity", "quantity"), ("Directions", "directions"),
       ("Days supply", "days_supply"), ("Refills", "refills"), ("Date written", "date_written"),
       ("Prescriber", "prescriber_name"), ("Prescriber NPI", "prescriber_npi"), ("Prescriber phone", "prescriber_phone")]
_REFILL = [("Rx number", "rx_number"), *_RX[:3], *_RX[4:8], ("Last filled", "last_filled"), ("Date requested", "date_requested"), *_RX[12:]]


def _shown(facts, key):
    value = facts.get(key, "")
    return _us(value) if len(value) == 10 and value[4:5] == "-" and value[7:8] == "-" else value


def _form(rng, facts, rows, title, hand=False, skip=()):
    p = Page(rng)
    p.header(title)
    for i, (label, key) in enumerate(rows):
        p.row(250 + i * 82, label, "" if key in skip else _shown(facts, key), hand)
    return p


def generate_hard(seed: int = 21, today: date | None = None) -> list[Sample]:
    rng, today = random.Random(seed), today or date.today()
    out: list[Sample] = []

    def facts(kind="new_prescription", **changes):
        f = {**_facts(rng, kind, today), **changes}
        f.pop("ndc")
        return f

    def add(name, what, data, kind, truth, ext="tiff", multiple=False):
        out.append(Sample(f"{name}.{ext}", data, kind, truth, what, True, multiple))

    # 1. Handwritten prescription pad with Latin abbreviations.
    f = facts(directions="1 tab po bid with meals", dosage_form="tab", drug_name="Metformin", strength="500 mg", quantity="60")
    for key in ("patient_address", "patient_phone", "days_supply"):
        f.pop(key)
    p = Page(rng)
    p.header(f"{f['prescriber_name']}     NPI {f['prescriber_npi']}     Tel {f['prescriber_phone']}")
    p.row(260, "Name", f["patient_name"], True)
    p.row(350, "DOB", _us(f["patient_dob"]), True, to=640)
    p.row(350, "Date", _us(f["date_written"]), True, x=680, gap=90)
    p.text(100, 460, "Rx", 90, "serif")
    p.hand(270, 560, f"{f['drug_name']} {f['strength']} {f['dosage_form']}", 72)
    p.hand(270, 690, f"Sig: {f['directions']}", 64)
    p.hand(270, 810, f"Disp: #{f['quantity']}", 64)
    p.hand(270, 930, f"Refills: {f['refills']}", 64)
    p.line(640, 1240, 1150, 1240)
    p.hand(690, 1150, f["prescriber_name"].split()[-1], 90, "reenie")
    p.text(640, 1250, "Signature", 20)
    add("hard-handwritten", "Handwritten", _save(_fax(p.image, rng)), "new_prescription", f)

    # 2. A quantity crossed out and corrected by hand. The correction is what counts.
    f = facts(quantity="30")
    p = _form(rng, f, _RX, "NEW PRESCRIPTION", skip=("quantity",))
    y = 250 + 7 * 82
    p.text(380, y, "90")
    p.line(370, y + 18, 425, y + 14, 4, INK)
    p.hand(460, y - 16, "30", 56)
    p.hand(600, y - 8, f"corrected {f['prescriber_name'].split()[1][0]}{f['prescriber_name'].split()[2][0]}", 38, "reenie")
    add("hard-corrected", "Handwritten correction", _save(_fax(p.image, rng)), "new_prescription", f)

    # 3. Two prescribers printed on the form, one ticked.
    f = facts()
    p = _form(rng, f, _RX[:12], "NEW PRESCRIPTION")
    p.text(100, 1250, "Prescriber (tick one)", 24, "sans-bold")
    for i, (name, npi, tel) in enumerate([("Dr. Harriet Olmstead", _npi(rng), "(555) 555-0177"),
                                          (f["prescriber_name"], f["prescriber_npi"], f["prescriber_phone"])]):
        yy = 1310 + i * 70
        p.draw.rectangle((100, yy, 130, yy + 30), outline="black", width=3)
        p.text(155, yy - 2, f"{name}    NPI {npi}    Tel {tel}", 23)
    p.line(98, 1392, 114, 1412, 6, INK)
    p.line(114, 1412, 144, 1362, 6, INK)
    add("hard-two-prescribers", "Two prescribers, one ticked", _save(_fax(p.image, rng)), "new_prescription", f)

    # 4. Two drugs on one page. Must be flagged, or the second is lost.
    f = facts(drug_name="Lisinopril", strength="10 mg", dosage_form="tablet", quantity="30", refills="2", days_supply="30",
              directions="Take 1 tablet by mouth once daily")
    p = Page(rng)
    p.header("PRESCRIPTION ORDER")
    for i, (label, key) in enumerate([*_RX[:4], _RX[11], *_RX[12:]]):
        p.row(250 + i * 70, label, _shown(f, key))
    for i, lines in enumerate(([f"1.  {f['drug_name']} {f['strength']} {f['dosage_form']}   Qty {f['quantity']}   Refills {f['refills']}",
                                f"Directions: {f['directions']}    Days supply: 30"],
                               ["2.  Atorvastatin 20 mg tablet   Qty 90   Refills 3",
                                "Directions: Take 1 tablet by mouth at bedtime    Days supply: 90"])):
        yy = 900 + i * 190
        p.draw.rectangle((100, yy, 1175, yy + 160), outline="black", width=2)
        p.text(125, yy + 30, lines[0], 27, "sans-bold")
        p.text(125, yy + 90, lines[1], 24)
    add("hard-two-drugs", "Two drugs on one page", _save(_fax(p.image, rng)), "new_prescription", f, multiple=True)

    # 5. The request is on page 2, behind a cover sheet.
    f = facts("refill_request")
    cover = Page(rng)
    cover.header("FAX COVER SHEET")
    for i, (label, value) in enumerate([("To", "Pharmacy intake"), ("From", "Front desk"), ("Pages", "2 including cover"),
                                        ("Date", _us((today - timedelta(days=1)).isoformat()))]):
        cover.row(280 + i * 90, label, value)
    cover.hand(140, 760, "Pt is almost out, please rush. Thx!", 64, "reenie")
    add("hard-cover-sheet", "Second page after a cover sheet",
        _save(_fax(cover.image, rng), _fax(_form(rng, f, _REFILL, "REFILL REQUEST").image, rng), kind="PDF"), "refill_request", f, "pdf")

    # 6. Fed into the machine sideways.
    f = facts("refill_request")
    page = _form(rng, f, _REFILL, "REFILL REQUEST").image.rotate(90, expand=True)
    add("hard-sideways", "Sideways scan", _save(_fax(page, rng)), "refill_request", f)

    # 7. A phone photo of a handwritten form.
    f = facts()
    add("hard-phone-photo", "Phone photo, handwritten form",
        _save(_photo(_form(rng, f, _RX, "NEW PRESCRIPTION", hand=True).image, rng), kind="JPEG"), "new_prescription", f, "jpg")

    # 8. A birth date with a two-digit year. It should be copied, not guessed.
    f = facts(patient_dob="03/04/26")
    add("hard-two-digit-year", "Two-digit birth year", _save(_fax(_form(rng, f, _RX, "NEW PRESCRIPTION").image, rng)), "new_prescription", f)

    # 9. NPI and refills left blank. They should stay blank.
    f = facts()
    page = _form(rng, f, _RX, "NEW PRESCRIPTION", skip=("prescriber_npi", "refills")).image
    f = {k: v for k, v in f.items() if k not in ("prescriber_npi", "refills")}
    add("hard-blanks", "Required fields left blank", _save(_fax(page, rng)), "new_prescription", f)

    # 10. Low resolution over a bad phone line.
    f = facts("refill_request")
    page = _form(rng, f, _REFILL, "REFILL REQUEST").image
    add("hard-bad-line", "Bad line, low resolution", _save(_fax(page, rng, scale=.62, speckle=9000, streaks=26, threshold=185)), "refill_request", f)

    # 11-13. Things that are not prescriptions.
    p = Page(rng)
    p.header("PRIOR AUTHORIZATION REQUEST")
    for i, (label, value) in enumerate([("Member", "Rosa Ueda"), ("Member ID", "XZQ 000 111 222"), ("Drug requested", "Atorvastatin 20 mg"),
                                        ("Diagnosis", "See attached notes"), ("Previously tried", "Diet change"), ("Requested by", "Dr. Theo Marsh")]):
        p.row(280 + i * 100, label, value)
    add("hard-prior-auth", "Not a prescription", _save(_fax(p.image, rng)), "prior_authorization", {})
    p = Page(rng)
    p.draw.rounded_rectangle((180, 420, 1100, 980), 30, outline="black", width=4)
    for (x, y, size, font, t) in [(230, 460, 44, "serif", "Juniper Mutual Health"), (230, 580, 26, "sans", "Member: Felix Thorne"),
                                  (230, 640, 26, "sans", "Member ID: JMH 000 555 010"), (230, 700, 26, "sans", "RxBIN 000000   RxPCN TEST   RxGRP DEMO"),
                                  (230, 880, 22, "sans", "Customer service (555) 555-0111")]:
        p.text(x, y, t, size, font)
    add("hard-insurance-card", "Not a prescription", _save(_fax(p.image, rng)), "insurance_card", {})
    p = Page(rng)
    p.text(130, 260, "SPECIAL OFFER!!!", 96, "sans-bold")
    p.text(130, 420, "Beach resort, 3 nights from $99", 54, "serif")
    p.text(130, 540, "Call now (555) 555-0123. To be removed from this list, reply STOP.", 28)
    add("hard-junk", "Not a prescription", _save(_fax(p.image, rng)), "junk", {})
    return out
