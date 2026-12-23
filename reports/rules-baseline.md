# Accuracy report: rules

2026-12-23, 61 synthetic documents, 859 fields.

- **Fields correct:** 368/859 (42.8%)
- **Document type correct:** 32/61
- **One prescription or several, judged correctly:** 60/61
- **Wrong but marked high confidence:** 0. This matters most: the review screen does not ask for these fields to be confirmed one by one.
- **Documents that failed:** 0
- **Estimated cost:** $0.0000 per document

| Input | Correct | Wrong | Missing | Invented | Accuracy |
|---|---|---|---|---|---|
| Hard: bad line, low resolution | 0 | 0 | 13 | 0 | 0.0% |
| Hard: handwritten | 0 | 0 | 12 | 0 | 0.0% |
| Hard: handwritten correction | 0 | 0 | 15 | 0 | 0.0% |
| Hard: phone photo, handwritten form | 0 | 0 | 15 | 0 | 0.0% |
| Hard: required fields left blank | 0 | 0 | 13 | 0 | 0.0% |
| Hard: second page after a cover sheet | 0 | 0 | 13 | 0 | 0.0% |
| Hard: sideways scan | 0 | 0 | 13 | 0 | 0.0% |
| Hard: two drugs on one page | 0 | 0 | 15 | 0 | 0.0% |
| Hard: two prescribers, one ticked | 0 | 0 | 15 | 0 | 0.0% |
| Hard: two-digit birth year | 0 | 0 | 15 | 0 | 0.0% |
| Standard: form layout | 184 | 0 | 0 | 0 | 100.0% |
| Standard: grid layout | 184 | 0 | 0 | 0 | 100.0% |
| Standard: letter layout | 0 | 0 | 184 | 0 | 0.0% |
| Standard: scanned | 0 | 0 | 168 | 0 | 0.0% |

| Field | Correct | Wrong | Missing | Invented | Accuracy |
|---|---|---|---|---|---|
| Date of birth | 24 | 0 | 34 | 0 | 41.4% |
| Date requested | 8 | 0 | 19 | 0 | 29.6% |
| Date written | 16 | 0 | 15 | 0 | 51.6% |
| Days supply | 16 | 0 | 14 | 0 | 53.3% |
| Directions (sig) | 16 | 0 | 15 | 0 | 51.6% |
| Drug | 24 | 0 | 34 | 0 | 41.4% |
| Form | 24 | 0 | 34 | 0 | 41.4% |
| Last filled | 8 | 0 | 19 | 0 | 29.6% |
| NDC | 24 | 0 | 24 | 0 | 50.0% |
| Patient address | 16 | 0 | 14 | 0 | 53.3% |
| Patient name | 24 | 0 | 34 | 0 | 41.4% |
| Patient phone | 24 | 0 | 33 | 0 | 42.1% |
| Prescriber | 24 | 0 | 34 | 0 | 41.4% |
| Prescriber NPI | 24 | 0 | 33 | 0 | 42.1% |
| Prescriber phone | 24 | 0 | 34 | 0 | 41.4% |
| Quantity | 24 | 0 | 34 | 0 | 41.4% |
| Refills | 16 | 0 | 14 | 0 | 53.3% |
| Rx number | 8 | 0 | 19 | 0 | 29.6% |
| Strength | 24 | 0 | 34 | 0 | 41.4% |

These are computer-generated faxes. Real faxes, handwriting above all, will score differently.
