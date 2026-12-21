"""Score raw speech predictions against English terms inside mixed-language prompts. Not a WER estimate.

Read one ordered {id, arms: {stock: text, ...}} record per waveform. Count each term once per prompt.
Only this post-recognition tool sees the independently documented term list and the publisher prompts.
"""

import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import conference
import embedded
import prior
import qualification as q

from voiceour_bench.report import read_jsonl

TERMS_SHA256 = "a4f4118b5af3a6cdc4f345cd53d992b68c132423217a5b12419d5cf0feb4df69"


def vocabulary() -> set[str]:
    with q.checked(prior.DATA / "forms.jsonl", prior.FORMS_SHA256).open() as stream:
        terms = conference.vocabulary().intersection(
            row["term"].lower() for row in map(json.loads, stream) if row["documents"] >= 3
        )
    if q.digest(q.canonical(sorted(terms))) != TERMS_SHA256:
        raise ValueError("different documented catalogue")
    return terms


def measure(rows: list[dict], predictions: list[dict], terms: set[str]) -> dict:
    if not rows or len(rows) != len(predictions):
        raise ValueError("need one prediction per recording")
    totals = defaultdict(Counter)
    arms = predictions[0].get("arms")
    if not isinstance(arms, dict) or "stock" not in arms:
        raise ValueError("missing stock control")
    coverage = Counter()
    for row, item in zip(rows, predictions, strict=True):
        texts = item.get("arms")
        if (row["id"] != item.get("id") or item.get("error") is not None or not isinstance(texts, dict)
                or texts.keys() != arms.keys() or not all(isinstance(t, str) for t in texts.values())):
            raise ValueError("invalid or unordered recognition result")
        if row["condition"] == "silence":
            for name, text in texts.items():
                totals[name].update(silence=1, nonblank=int(bool(text.strip())))
            continue
        if row["condition"] != "speech":
            raise ValueError("unknown audio condition")
        prompt = unicodedata.normalize("NFKC", row["reference"])
        internal = {w for w in embedded.internal(prompt) if w.lower() in terms}
        expected = {w.lower() for w in internal}
        capitals = {w.lower() for w in internal if re.fullmatch("[A-Z]{2,6}", w)}
        # A word outside the scored span can support an output, but does not add a target.
        supported = {w.lower() for w in embedded.LATIN.findall(prompt)}
        coverage.update(expected)
        seen = {name: set(embedded.LATIN.findall(unicodedata.normalize("NFKC", text)))
                for name, text in texts.items()}
        found = {name: terms.intersection(w.lower() for w in words) for name, words in seen.items()}
        base = found["stock"]
        for name, words in found.items():
            exact = {w.lower() for w in internal & seen[name]}
            totals[name].update(
                speech=1, with_terms=int(bool(expected)), terms=len(expected), missing=len(expected - words),
                exact_case=len(exact), capitals=len(capitals), missing_capitals=len(capitals - words),
                gained=len((expected & words) - base), lost=len((expected & base) - words),
                complete=int(bool(expected) and expected <= words),
                unsupported=len(words - supported), new_unsupported=len(words - supported - base),
                negative_activations=int(not expected and bool(words - supported)),
            )
    return {"counts": totals, "types": len(coverage), "recurrent_types": sum(n >= 3 for n in coverage.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    manifest = q.checked(embedded.ROOT / "evaluation.jsonl", embedded.MANIFEST)
    report = measure(read_jsonl(manifest), read_jsonl(args.predictions), vocabulary())
    report.update(manifest=embedded.MANIFEST, predictions=q.sha(args.predictions), terms_sha256=TERMS_SHA256)
    with args.output.open("xb") as stream:
        stream.write(q.canonical(report))


if __name__ == "__main__":
    main()
