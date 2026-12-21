"""Measure term overlap with edited C3Subtitles captions, not accuracy against a verbatim transcript.

Input: one JSON object per clip in manifest order, with id and arms mapping labels to raw recognizer
text. Every row must have the same arms, including stock. No recognition or model selection here.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path

import conference
import congress
import prior
import qualification as q
from general_errors import words
from rapidfuzz.distance import Levenshtein

from voiceour_bench.report import read_jsonl

LEXICAL = re.compile("[A-Za-z0-9]+")
MARKED = re.compile("[A-Z0-9]")


def vocabulary() -> tuple[set[str], set[str]]:
    """Use W1 nonordinary terms with three W2 document votes; do not use any evaluation words."""
    import wordfreq

    if version("wordfreq") != "3.1.1":
        raise ValueError("need wordfreq 3.1.1")
    path = q.checked(prior.DATA / "forms.jsonl", prior.FORMS_SHA256)
    terms = conference.vocabulary()
    with path.open() as stream:
        documented = {row["term"].lower() for row in map(json.loads, stream) if row["documents"] >= 3}
    terms.intersection_update(documented)
    frequency = wordfreq.get_frequency_dict("en", "large")
    return terms, {word for word in terms if frequency.get(word, 0) < 1e-5}


def tally(rows: list[dict], predictions: list[dict], terms: set[str], rare: set[str]) -> dict:
    """One opportunity per clip and spelling. First means first in retained captions of this talk."""
    if not rows or len(rows) != len(predictions):
        raise ValueError("need one prediction per clip")
    arms = predictions[0].get("arms")
    if not isinstance(arms, dict) or "stock" not in arms:
        raise ValueError("missing stock control")
    seen = defaultdict(set)
    ends = Counter()
    totals = defaultdict(Counter)
    talks = defaultdict(lambda: defaultdict(Counter))
    for row, item in zip(rows, predictions, strict=True):
        outputs = item.get("arms")
        if (row["id"] != item.get("id") or item.get("error") is not None or not isinstance(outputs, dict)
                or outputs.keys() != arms.keys() or not all(isinstance(t, str) for t in outputs.values())):
            raise ValueError("missing, unordered or invalid recognition result")
        key = row["session_id"]
        if row["start_ms"] < ends[key]:
            raise ValueError("overlapping or unordered excerpts")
        ends[key] = row["end_ms"]
        caption = row["reference"]
        expected = set()
        selected = set()
        for token in LEXICAL.findall(caption):
            lower = token.lower()
            if lower in terms:
                expected.add(lower)
                if lower in rare or MARKED.search(token, 1):
                    selected.add(lower)
        first = selected - seen[key]
        seen[key].update(expected)
        ref = words(caption)
        lookup = {text: (terms.intersection(LEXICAL.findall(text.lower())), Levenshtein.distance(ref, words(text)))
                  for text in set(outputs.values())}
        base, _ = lookup[outputs["stock"]]
        for arm, text in outputs.items():
            read, edits = lookup[text]
            counts = Counter(
                clips=1, caption_words=len(ref), caption_edits=edits, changed=int(text != outputs["stock"]),
                terms=len(expected), missing=len(expected - read), unsupported=len(read - expected),
                new_unsupported=len(read - expected - base), distinctive=len(selected),
                missed_distinctive=len(selected - read),
                gained=len(selected & (read - base)), lost=len(selected & (base - read)),
                first=len(first), missed_first=len(first - read),
            )
            totals[arm].update(counts)
            talks[key][arm].update(counts)
    return {"counts": totals, "by_talk": talks}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    manifest = congress.ROOT / "evaluation.jsonl"
    pin = q.INVENTORY["manifests"]["w11"][str(manifest.relative_to("benchmarks/data"))]
    rows = read_jsonl(q.checked(manifest, pin))
    terms, rare = vocabulary()
    result = tally(rows, read_jsonl(args.predictions), terms, rare)
    result.update(manifest=pin, predictions=q.sha(args.predictions), vocabulary=len(terms), rare=len(rare),
                  terms_sha256=q.digest(q.canonical(sorted(terms))), rare_sha256=q.digest(q.canonical(sorted(rare))))
    with args.output.open("xb") as output:
        output.write(q.canonical(result))


if __name__ == "__main__":
    main()
