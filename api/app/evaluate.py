"""Measure extraction accuracy against synthetic faxes with known answers.

    python -m app.evaluate --extractor claude --set all

With --extractor claude this calls the paid API once per document.
"""
import argparse
import json
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from .config import Settings
from .doctypes import SPECS
from .extraction import build_extractor
from .rendering import render, sniff
from .samples import Sample, generate
from .samples_hard import generate_hard
from .validation import normalize

OUTCOMES = ("correct", "wrong", "missing", "invented")


def compare(kind: str, truth: str | None, read: str | None) -> str | None:
    truth, read = ((normalize(kind, v) or "").casefold() for v in (truth, read))
    if not truth and not read:
        return None
    if truth == read:
        return "correct"
    return "missing" if not read else "wrong" if truth else "invented"


def run(sample: Sample, extractor):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "original").write_bytes(sample.data)
        sizes = render(folder / "original", sniff(sample.data), folder, 10)
        return extractor.extract(folder / "original", sniff(sample.data),
                                 [folder / f"page-{i}.png" for i in range(1, len(sizes) + 1)], sizes)


def _group(s: Sample) -> str:
    if s.filename.startswith("hard-"):
        return f"Hard: {s.layout.lower()}"
    return "Standard: scanned" if s.scanned else f"Standard: {s.layout} layout"


def report(samples, results, name) -> tuple[str, dict]:
    by_field, by_group, sure_wrong, types_right, flags_right = defaultdict(Counter), defaultdict(Counter), [], 0, 0
    for s, r in zip(samples, results, strict=True):
        if isinstance(r, Exception):
            by_group["Failed documents"]["missing"] += len(s.fields)
            continue
        types_right += r.doc_type == s.doc_type
        flags_right += r.multiple_items == s.multiple_items
        for spec in SPECS.get(s.doc_type, []):
            got = r.fields.get(spec.name)
            outcome = compare(spec.kind, s.fields.get(spec.name), got and got.value)
            if outcome:
                by_field[spec.label][outcome] += 1
                by_group[_group(s)][outcome] += 1
                if outcome in ("wrong", "invented") and got.confidence == "high":
                    sure_wrong.append(f"{s.filename}: {spec.label}")
    ok = [r for r in results if not isinstance(r, Exception)]
    total = sum(by_group.values(), Counter())
    count = sum(total.values())

    def table(title, rows):
        out = [f"| {title} | Correct | Wrong | Missing | Invented | Accuracy |", "|---|---|---|---|---|---|"]
        return out + [f"| {k} | " + " | ".join(str(c[o]) for o in OUTCOMES) + f" | {c['correct'] / sum(c.values()):.1%} |"
                      for k, c in sorted(rows.items())]

    model = next((r.model for r in ok if r.model), None)
    lines = [f"# Accuracy report: {name}" + (f" ({model})" if model else ""), "",
             f"{date.today()}, {len(samples)} synthetic documents, {count} fields.", "",
             f"- **Fields correct:** {total['correct']}/{count} ({total['correct'] / count:.1%})",
             f"- **Document type correct:** {types_right}/{len(samples)}",
             f"- **One prescription or several, judged correctly:** {flags_right}/{len(samples)}",
             f"- **Wrong but marked high confidence:** {len(sure_wrong)}. "
             "This matters most: the review screen does not ask for these fields to be confirmed one by one.",
             f"- **Documents that failed:** {len(results) - len(ok)}",
             f"- **Estimated cost:** ${sum(r.cost_usd for r in ok) / max(len(ok), 1):.4f} per document", "",
             *table("Input", by_group), "", *table("Field", by_field)]
    if sure_wrong:
        lines += ["", "Wrong with high confidence:", "", *[f"- {x}" for x in sure_wrong]]
    lines += ["", "These are computer-generated faxes. Real faxes, handwriting above all, will score differently."]
    facts = {"extractor": name, "model": model, "date": str(date.today()), "documents": len(samples), "fields": count,
             "correct": total["correct"], "types_right": types_right, "sure_wrong": len(sure_wrong), "failed": len(results) - len(ok)}
    return "\n".join(lines) + "\n", facts


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--extractor", choices=["rules", "claude"], default="rules")
    p.add_argument("--set", choices=["standard", "hard", "all"], default="standard", help="hard is 13 difficult documents")
    p.add_argument("--count", type=int, default=24, help="how many standard documents")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--out", type=Path, help="also write the report here, plus a .json summary beside it")
    args = p.parse_args()
    extractor = build_extractor(Settings(extractor=args.extractor))
    samples = (generate(args.count, args.seed) if args.set != "hard" else []) + (generate_hard() if args.set != "standard" else [])

    def attempt(sample):
        try:
            return run(sample, extractor)
        except Exception as e:
            print(f"{sample.filename} failed: {type(e).__name__}: {e}")
            return e

    with ThreadPoolExecutor(4) as pool:
        text, facts = report(samples, list(pool.map(attempt, samples)), args.extractor)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
        args.out.with_suffix(".json").write_text(json.dumps(facts, indent=2) + "\n")
    print(text)


if __name__ == "__main__":
    main()
