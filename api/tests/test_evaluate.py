from app.doctypes import SPECS, TYPE_LABELS
from app.evaluate import compare, report
from app.extraction import ExtractedField, Extraction, RulesExtractor
from app.rendering import render, sniff
from app.samples import generate
from app.samples_hard import generate_hard
from app.validation import normalize


def perfect(s, **changes):
    values = {**s.fields, **changes}
    return Extraction(s.doc_type, "high", s.multiple_items, {k: ExtractedField(v, "high") for k, v in values.items()})


def test_hard_samples_are_readable_and_labelled(tmp_path):
    samples = generate_hard()
    assert len(samples) == 13 and len({s.filename for s in samples}) == 13
    assert sum(s.multiple_items for s in samples) == 1
    for s in samples:
        assert s.doc_type in TYPE_LABELS
        assert set(s.fields) <= {f.name for f in SPECS.get(s.doc_type, [])}
        (tmp_path / "f").write_bytes(s.data)
        assert len(render(tmp_path / "f", sniff(s.data), tmp_path, 10)) == (2 if "cover" in s.filename else 1)
        assert RulesExtractor().extract(tmp_path / "f", sniff(s.data), [], []).fields == {}


def test_compare():
    assert compare("date", "2026-01-02", "01/02/2026") == "correct"
    assert compare("text", "Metformin", "metformin ") == "correct"
    assert compare("text", "a", "b") == "wrong"
    assert compare("text", "a", None) == "missing"
    assert compare("text", None, "a") == "invented"
    assert compare("text", None, None) is None
    assert normalize("date", "03/04/26") == "03/04/26"


def test_report_counts_confident_mistakes_and_failures():
    samples = [*generate(2), *generate_hard()]
    results = [perfect(s) for s in samples]
    text, facts = report(samples, results, "x")
    assert facts["correct"] == facts["fields"] == sum(len(s.fields) for s in samples)
    assert facts["sure_wrong"] == 0 and facts["types_right"] == len(samples)
    results[0] = perfect(samples[0], quantity="999")
    results[1] = TimeoutError()
    text, facts = report(samples, results, "x")
    assert facts["sure_wrong"] == 1 and facts["failed"] == 1 and "fax-07001.pdf: Quantity" in text
    assert facts["fields"] - facts["correct"] == 1 + len(samples[1].fields)
