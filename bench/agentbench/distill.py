"""W11 training targets for the same 6,000 general clips as W6. Never use an evaluation transcript.

Run `challenger.py run` for each of TEACHERS on W6's pseudo-a30.jsonl. Name each output ARM.jsonl in
TEACHERS_DIR. Then, from the repository root:

    uv --no-config run --project bench python bench/agentbench/distill.py --teachers TEACHERS_DIR --out NEW_DIR

The anchor is stock Granite's own greedy transcript. Align independent teachers against that anchor, never the
provider's reference. An edit has to win as a complete span, including the words inserted at either boundary.
`vote` needs three independent teachers against the anchor. `supported` needs two plus W7's provider correction.
`provider` uses W7's correction where available, keeping stock elsewhere. Only the latter two see provider text.
Compare each with unchanged pseudo-a30, with identical replay, batches, clips and schedule. The training label
agreement report is not a recognition score. In particular a provider-derived label can agree by construction.
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import challenger
import mix
import pool
from general_errors import digest, regions, slots, span, words
from rapidfuzz.distance import Levenshtein

from voiceour_bench.paired_gate import _audio_manifest_sha256
from voiceour_bench.report import read_jsonl

TEACHERS = ("qwen3-asr-1.7b", "cohere-transcribe-2-nano", "parakeet-tdt-0.6b-v3")
PSEUDO = "fe1c9982461db9778bc946fc59eef97b964028e0fe527969fb39283a3f50fb99"
CORRECTED = "e634fef5b60d43d66ce0f8bfbd5b55fec27730d0c95c3b7212d60c3eb52b61e5"
AB = Path(".build/agentbench")


def teacher(path: Path, name: str, rows: list[dict], manifest_sha256: str) -> list[str | None]:
    """Only a complete pinned challenger run on these exact bytes can vote. A failed clip casts no vote."""
    meta, *results = read_jsonl(path)
    arm = challenger.ARMS[name]
    expected = {
        "type": "bench_meta", "mode": "pipeline", "backend": name, "model_id": arm.repo,
        "model_revision": arm.revision, "model_sha256": {pin.name: pin.sha256 for pin in arm.files},
        "manifest_sha256": manifest_sha256, "audio_manifest_sha256": _audio_manifest_sha256(rows, str(path)),
        "vocabulary_sha256": None, "glossary_sha256": None,
    }
    for key, value in expected.items():
        if meta.get(key) != value:
            raise ValueError(f"{path}: wrong {key}")
    if len(results) != len(rows) or any(
        item.get("type") != "row" or item.get("id") != src["id"] or "error" not in item
        or not isinstance(item.get("raw_transcript"), str) for item, src in zip(results, rows, strict=True)
    ):
        raise ValueError(f"{path}: need one complete result per input in manifest order")
    return [result["raw_transcript"].strip() or None if result["error"] is None else None for result in results]


def lexical(text: str) -> list[str]:
    """Ignore case and sentence punctuation, but distinguish C, C++, .NET and identifiers with leading dashes."""
    return [token.casefold().replace("’", "'").rstrip(".,!?:;") or token for token in text.split()]


def edits(anchor: list[str], text: str | None) -> set[tuple]:
    if not text:
        return set()
    at, gaps = slots(anchor, lexical(text))
    return {(start, end, span(at, gaps, start, end)) for start, end in regions(anchor, at, gaps)}


def consensus(base: str, peers: list[str | None], support: str | None = None) -> str:
    """A strict majority of all recognizers, including the anchor. A tie or missing quorum keeps the anchor."""
    anchor = lexical(base)
    proposals = Counter(edit for text in peers for edit in edits(anchor, text))
    required = (len(peers) + 1) // 2 + 1
    if support is not None:
        allowed = edits(anchor, support)
        required = len(peers) // 2 + 1
        proposals = {edit: n for edit, n in proposals.items() if edit in allowed}
    winners = sorted(edit for edit, n in proposals.items() if n >= required)
    if not winners:
        return base
    # Any two majorities share a voter. Its disjoint edit runs cannot offer overlapping replacements.
    raw, result, previous = base.split(), [], 0
    for start, end, replacement in winners:
        result.extend(raw[previous:start])
        result.extend(replacement)
        previous = end
    result.extend(raw[previous:])
    corrected = mix.correct(base, " ".join(result))
    return corrected[0] if corrected and corrected[1] else base


def matched(pseudo: Path, corrected: Path) -> tuple[list[dict], dict[str, str]]:
    if digest(pseudo) != PSEUDO or digest(corrected) != CORRECTED:
        raise ValueError("requires the W6 even training half and W7's corrections of that half")
    rows = read_jsonl(pseudo)
    corrections = {row["id"]: row["reference"] for row in read_jsonl(corrected)}
    return rows, corrections


def build(pseudo: Path, corrected: Path, teachers: Path, out: Path) -> dict:
    rows, corrections = matched(pseudo, corrected)
    paths = {name: teachers / f"{name}.jsonl" for name in TEACHERS}
    inputs = {name: teacher(path, name, rows, PSEUDO) for name, path in paths.items()}
    references = {row["id"]: row["reference"] for row in pool.pooled()}
    targets = {label: [] for label in ("provider", "vote", "supported")}
    files = {label: out / f"{label}.jsonl" for label in targets}
    summary = out / "labels.json"
    mix.new(*files.values(), summary)
    counts = defaultdict(Counter)
    for index, row in enumerate(rows):
        base = row["reference"]
        provided = corrections.get(row["id"], base)
        predictions = {name: column[index] for name, column in inputs.items()}
        peers = list(predictions.values())
        labels = {"provider": provided, "vote": consensus(base, peers), "supported": consensus(base, peers, provided)}
        for name, text in labels.items():
            targets[name].append({**row, "reference": text})
        reference = words(references[row["id"]])
        counter = counts[row["corpus"]]
        counter.update(clips=1, words=len(reference), provider_fallback=int(row["id"] not in corrections))
        for name, text in {"stock": base, **predictions, **labels}.items():
            if text is None:
                counter[f"{name}_unusable"] += 1
            counter[f"{name}_errors"] += Levenshtein.distance(reference, words(text))
            if name in labels:
                counter[f"{name}_changed"] += int(text != base)
    for name, path in files.items():
        mix.write(path, mix.jsonl(targets[name]))
    record = {
        "scope": "Training agreement with provider labels only. Blank and failed teachers count as empty transcripts.",
        "inputs": {"pool": pool.MANIFEST_SHA256, "pseudo": PSEUDO, "corrected": CORRECTED,
                   **{name: digest(path) for name, path in paths.items()}},
        "outputs": {name: digest(path) for name, path in files.items()},
        "seconds": round(sum(row["audio_s"] for row in rows), 3), "by_corpus": counts,
        "total": {key: sum(c[key] for c in counts.values()) for key in sorted(set().union(*counts.values()))},
    }
    mix.write(summary, json.dumps(record, indent=2, sort_keys=True) + "\n")
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pseudo", type=Path, default=AB / "w6/train/pseudo-a30.jsonl")
    parser.add_argument("--corrected", type=Path, default=AB / "w7/train/pool-corrected-a30.jsonl")
    parser.add_argument("--teachers", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    print(json.dumps(build(**vars(parser.parse_args()))["total"], sort_keys=True))
