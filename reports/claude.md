# Accuracy report: claude (claude-opus-5-6)

2026-12-23, 37 synthetic documents, 499 fields.

- **Fields correct:** 499/499 (100.0%)
- **Document type correct:** 37/37
- **One prescription or several, judged correctly:** 37/37
- **Wrong but marked high confidence:** 0. This matters most: the review screen does not ask for these fields to be confirmed one by one.
- **Documents that failed:** 0
- **Estimated cost:** $0.0414 per document

| Input | Correct | Wrong | Missing | Invented | Accuracy |
|---|---|---|---|---|---|
| Hard: bad line, low resolution | 13 | 0 | 0 | 0 | 100.0% |
| Hard: handwritten | 12 | 0 | 0 | 0 | 100.0% |
| Hard: handwritten correction | 15 | 0 | 0 | 0 | 100.0% |
| Hard: phone photo, handwritten form | 15 | 0 | 0 | 0 | 100.0% |
| Hard: required fields left blank | 13 | 0 | 0 | 0 | 100.0% |
| Hard: second page after a cover sheet | 13 | 0 | 0 | 0 | 100.0% |
| Hard: sideways scan | 13 | 0 | 0 | 0 | 100.0% |
| Hard: two drugs on one page | 15 | 0 | 0 | 0 | 100.0% |
| Hard: two prescribers, one ticked | 15 | 0 | 0 | 0 | 100.0% |
| Hard: two-digit birth year | 15 | 0 | 0 | 0 | 100.0% |
| Standard: form layout | 92 | 0 | 0 | 0 | 100.0% |
| Standard: grid layout | 92 | 0 | 0 | 0 | 100.0% |
| Standard: letter layout | 92 | 0 | 0 | 0 | 100.0% |
| Standard: scanned | 84 | 0 | 0 | 0 | 100.0% |

| Field | Correct | Wrong | Missing | Invented | Accuracy |
|---|---|---|---|---|---|
| Date of birth | 34 | 0 | 0 | 0 | 100.0% |
| Date requested | 15 | 0 | 0 | 0 | 100.0% |
| Date written | 19 | 0 | 0 | 0 | 100.0% |
| Days supply | 18 | 0 | 0 | 0 | 100.0% |
| Directions (sig) | 19 | 0 | 0 | 0 | 100.0% |
| Drug | 34 | 0 | 0 | 0 | 100.0% |
| Form | 34 | 0 | 0 | 0 | 100.0% |
| Last filled | 15 | 0 | 0 | 0 | 100.0% |
| NDC | 24 | 0 | 0 | 0 | 100.0% |
| Patient address | 18 | 0 | 0 | 0 | 100.0% |
| Patient name | 34 | 0 | 0 | 0 | 100.0% |
| Patient phone | 33 | 0 | 0 | 0 | 100.0% |
| Prescriber | 34 | 0 | 0 | 0 | 100.0% |
| Prescriber NPI | 33 | 0 | 0 | 0 | 100.0% |
| Prescriber phone | 34 | 0 | 0 | 0 | 100.0% |
| Quantity | 34 | 0 | 0 | 0 | 100.0% |
| Refills | 18 | 0 | 0 | 0 | 100.0% |
| Rx number | 15 | 0 | 0 | 0 | 100.0% |
| Strength | 34 | 0 | 0 | 0 | 100.0% |

These are computer-generated faxes. Real faxes, handwriting above all, will score differently.
