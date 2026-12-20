"""W11 FOSDEM pilot: teacher agreement, parallel real/synthesized speech, and independent proxy metrics.

The first 24 training talks of fosdem.py and the 10 development talks were decoded before the caption
review. Verify the original full files first, then exclude every unapproved session from both splits.
The VTT text is a diagnostic only, never a target. Nothing here measures human WER or reads sealed data.
For each partition, DIR holds stock.jsonl from full.py decode and ARM.jsonl from challenger.py run.

    ab conference prepare DIR OUT
    ab conference pair OUT/accepted.jsonl SYNTHESIZED.jsonl PAIRS
    ab conference compare DEV_DIR REPORT.json [--run NAME DECODE.jsonl]...

`prepare` uses only the training partition to create targets. `compare` accepts a model's greedy text on the
eligible-dev.jsonl; the references are machine readings independent of Granite. Only Qwen is also
independent of label preparation. A failed teacher never supplies a reference or a training label.
"""

import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import beam
import catalog
import distill
import fosdem
import mix
import pool
import voices
from general_errors import digest, words
from phones import WORDS
from rapidfuzz.distance import Levenshtein

from voiceour_bench.report import read_jsonl

QWEN, COHERE, PARAKEET = distill.TEACHERS
MANIFESTS = {
    "train": ("early.jsonl", "89a88a85496e53e9d25d862d52184a93f64c1774639e3a95338d5f5a2c0faee2"),
    "dev": ("dev.jsonl", "54f8f9e78acbd511919ffa55555b881483fc195fa8c4f6ec29af44fd96df45fd"),
}
REVIEW_SHA256 = "cfe261fa5c841ba4bc049250d874d92a01c2a564605a335593cbba5bd5d0e63b"
LIMIT = 2048
SMALL = 512


def inputs(split):
    name, pin = MANIFESTS[split]
    path = fosdem.ROOT / name
    if digest(path) != pin:
        raise ValueError(f"not the pinned {split} recordings")
    return read_jsonl(path)


def predictions(path, rows):
    found = read_jsonl(path)
    if len(found) != len(rows) or any(t["id"] != r["id"] for t, r in zip(found, rows, strict=True)):
        raise ValueError(f"{path}: missing, extra or reordered predictions")
    return [t["text"] for t in found]


def vocabulary():
    """Single-token W1 catalogue spellings of at least three letters, excluding ordinary English headwords."""
    path = catalog.ROOT / "terms.txt"
    if digest(path) != catalog.TERMS_SHA256:
        raise ValueError("unrecognized W1 catalogue")
    return {s.lower() for s in path.read_text().splitlines() if s.isascii() and s.isalpha() and len(s) >= 3} - set(
        WORDS.read_text().split())


def eligible(rows, texts, allowed):
    """Keep approved inputs and all their readings in lockstep, preserving the original order."""
    keep = [i for i, row in enumerate(rows) if row["id"] in allowed]
    return [rows[i] for i in keep], {name: [column[i] for i in keep] for name, column in texts.items()}


def readings(split, folder):
    rows = inputs(split)
    names = (COHERE, PARAKEET) if split == "train" else distill.TEACHERS
    files = {name: folder / f"{name}.jsonl" for name in (*names, "stock")}
    pin = MANIFESTS[split][1]
    texts = {name: distill.teacher(files[name], name, rows, pin) for name in names}
    texts["stock"] = predictions(files["stock"], rows)
    texts["vtt"] = [row["reference"] for row in rows]
    review = fosdem.ROOT / "eligibility.json"
    if digest(review) != REVIEW_SHA256:
        raise ValueError("unrecognized conference review")
    approved = json.loads(review.read_bytes())["eligible_ids"][split]
    rows, texts = eligible(rows, texts, set(approved))
    tokens = {name: [words(t) for t in column] for name, column in texts.items()}
    lexicon = vocabulary()
    summary = {
        "scope": "Machine disagreement only. The first reading supplies the denominator; blank or failed is empty.",
        "manifest_sha256": pin, "decodes": {k: digest(v) for k, v in files.items()},
        "eligibility_sha256": REVIEW_SHA256,
        "catalog_sha256": catalog.TERMS_SHA256, "ordinary_sha256": digest(WORDS),
        "clips": len(rows), "seconds": round(sum(r["audio_s"] for r in rows), 3),
        "programme_speakers": len({r["speaker_id"] for r in rows}), "readings": {}, "pairs": {},
    }
    for name, column in tokens.items():
        terms = Counter(t for ts in column for t in ts if t in lexicon)
        summary["readings"][name] = {
            "words": sum(map(len, column)), "empty": column.count([]), "catalog_tokens": terms.total(),
            "catalog_types": len(terms), "clips_with_catalog_token": sum(not lexicon.isdisjoint(ts) for ts in column),
        }
    for a, b in combinations(("vtt", "stock", *names), 2):
        costs = [Levenshtein.distance(x, y) for x, y in zip(tokens[a], tokens[b], strict=True)]
        summary["pairs"][f"{a}/{b}"] = {"edits": sum(costs), "same": costs.count(0),
                                       "words": summary["readings"][a]["words"]}
    return rows, texts, tokens, summary


def agrees(a, b, tenths):
    return 10 * Levenshtein.distance(a, b) <= tenths * max(len(a), len(b))


def label(row, texts, tokens, guards):
    if row["split"] != "train":
        raise ValueError("only training talks may supply speech targets")
    anchor, left, right = (tokens[k] for k in ("stock", COHERE, PARAKEET))
    if not (anchor and left and right):
        return None, "no_reading"
    if not agrees(left, right, 2):
        return None, "independent_disagreement"
    if not agrees(anchor, left, 3) or not agrees(anchor, right, 3):
        return None, "anchor_disagreement"
    text = distill.consensus(texts["stock"], [texts[COHERE], texts[PARAKEET]])
    size = len(text.split())
    if size < 4 or row["audio_s"] > 12 or not 0.8 <= size / row["audio_s"] <= 4.8:
        return None, "rate_or_length"
    if beam.leaks(text, guards):
        return None, "held_text"
    return {**row, "reference": text, "label_source": "stock with agreement of two independent teachers"}, None


def prepare(folder, out):
    rows, texts, tokens, report = readings("train", folder)
    accepted, scripts, summary = out / "accepted.jsonl", out / "scripts.jsonl", out / "agreement.json"
    mix.new(accepted, scripts, summary)
    guards = beam.guards(beam.evaluation_texts())
    dev = inputs("dev")
    for key in ("speaker_id", "session_id", "audio_sha256"):
        if not {r[key] for r in dev}.isdisjoint(r[key] for r in rows):
            raise ValueError(f"development overlap: {key}")
    selected, reasons, corrected = [], Counter(), 0
    for i, row in enumerate(rows):
        result, reason = label(row, {k: v[i] for k, v in texts.items()}, {k: v[i] for k, v in tokens.items()}, guards)
        if reason:
            reasons[reason] += 1
        else:
            corrected += result["reference"] != texts["stock"][i]
            selected.append({"key": row["id"], "speaker": row["speaker_id"], "row": result})
    if not selected:
        raise ValueError("no usable training labels")
    ordered = [item["row"] for item in pool.balanced(selected, min(len(selected), LIMIT + 128))]
    mix.write(accepted, mix.jsonl(ordered))
    mix.write(scripts, mix.jsonl([{"id": "tts-" + r["id"], "reference": r["reference"]} for r in ordered]))
    report["selection"] = {
        "accepted": len(selected), "excluded": reasons, "for_synthesis": len(ordered),
        "speakers": len({r["speaker_id"] for r in ordered}), "seconds": round(mix.hours(ordered) * 3600, 3),
        "accepted_sha256": digest(accepted), "scripts_sha256": digest(scripts),
        "corrected_among_accepted": corrected,
    }
    mix.write(summary, json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report["selection"]


def paired(real, synthesized):
    """One common list, pruned by pairs before taking nested prefixes. Avoid repeats or oversized batches."""
    seen, pairs, dropped = set(), [], Counter()
    for a, b in zip(real, synthesized, strict=True):
        if (a["split"] != "train" or b["split"] != "train" or b["id"] != "tts-" + a["id"]
                or b["reference"] != a["reference"] or b["voice"] not in voices.VOICES
                or voices.VOICES[b["voice"]].backend not in voices.MODELS):
            raise ValueError("unmatched scripts, non-training split or disallowed voice")
        if not 0 < b["audio_s"] <= 15.6:
            dropped["duration"] += 1
            continue
        keys = {a["audio_sha256"], b["audio_sha256"]}
        if len(keys) != 2 or not seen.isdisjoint(keys):
            dropped["repeat"] += 1
            continue
        seen.update(keys)
        pairs.append((a, b))
    return pairs, dropped


def pair(accepted, synthetic, out):
    pins = json.loads(accepted.with_name("agreement.json").read_bytes())["selection"]
    if digest(accepted) != pins["accepted_sha256"]:
        raise ValueError("changed source labels")
    pairs, dropped = paired(read_jsonl(accepted), read_jsonl(synthetic))
    large = min(LIMIT, len(pairs) // 8 * 8)
    small = SMALL if large > SMALL else large // 16 * 8
    if not small:
        raise ValueError("too few complete batches for two sizes")
    arms = {}
    turns = Counter()
    mixed = []
    for a, b in pairs[:large]:
        speaker = a["speaker_id"]
        mixed.append(b if turns[speaker] % 2 else a)
        turns[speaker] += 1
    for n in (small, large):
        arms[f"real-{n}"], arms[f"synthetic-{n}"] = zip(*pairs[:n], strict=True)
    arms[f"mixed-{large}"] = mixed
    files = {name: out / f"{name}.jsonl" for name in arms}
    summary = out / "pairs.json"
    mix.new(*files.values(), summary)
    report = {"source": digest(accepted), "synthesis": digest(synthetic), "excluded_pairs": dropped, "arms": {}}
    for name, rows in arms.items():
        mix.write(files[name], mix.jsonl(rows))
        report["arms"][name] = {"clips": len(rows), "real": sum("voice" not in r for r in rows),
                                "seconds": round(3600 * mix.hours(rows), 3), "sha256": digest(files[name])}
    mix.write(summary, json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def proxy(rows, ref, hyp):
    """Only usable references count. An empty hypothesis on such a row is all deletions."""
    by_talk = defaultdict(Counter)
    total = Counter()
    for r, a, b in zip(rows, ref, hyp, strict=True):
        if not a:
            continue
        counts = {"clips": 1, "words": len(a), "edits": Levenshtein.distance(a, b)}
        total.update(counts)
        by_talk[r["session_id"]].update(counts)
    if not total:
        raise ValueError("no independent proxy references")
    return {"total": total, "by_talk": by_talk}


def compare(folder, output, run):
    mix.new(output)
    rows, _, tokens, summary = readings("dev", folder)
    refs = {"qwen": tokens[QWEN], "agreement": [a if a == b else []
            for a, b in zip(tokens[COHERE], tokens[PARAKEET], strict=True)]}
    summary["proxies"] = {"stock": {name: proxy(rows, ref, tokens["stock"]) for name, ref in refs.items()}}
    for name, path in run:
        if name in summary["decodes"]:
            raise ValueError("duplicate or reserved run name")
        hyp = [words(text) for text in predictions(Path(path), rows)]
        summary["decodes"][name] = digest(Path(path))
        summary["proxies"][name] = {key: proxy(rows, ref, hyp) for key, ref in refs.items()}
    mix.write(output, json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return {name: {k: v["total"] for k, v in arm.items()} for name, arm in summary["proxies"].items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="action", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("folder", type=Path)
    prep.add_argument("out", type=Path)
    pairing = commands.add_parser("pair")
    for arg in ("accepted", "synthetic", "out"):
        pairing.add_argument(arg, type=Path)
    score = commands.add_parser("compare")
    score.add_argument("folder", type=Path)
    score.add_argument("output", type=Path)
    score.add_argument("--run", nargs=2, action="append", default=[])
    options = vars(parser.parse_args())
    command = {"prepare": prepare, "pair": pair, "compare": compare}[options.pop("action")]
    print(json.dumps(command(**options), sort_keys=True))
