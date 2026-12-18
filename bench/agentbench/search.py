"""W3 unhinted acoustic beam diagnostic. Only score sees both hypotheses and target labels."""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import common
import reserve
import tech
from analyze import STOCK, digest, general, host, identity, incumbent, paired_gate
from native import DATA, invoke
from regression import INDICES, SCREEN
from score import term_matches, validate_manifest
from train import CHECKPOINT_SHA256, DEFAULT_CHECKPOINT
from transfer import write_pinned
from wave1 import SETS, write
from wave1_score import counts

from voiceour_bench.datasets_prep import _audio_identity
from voiceour_bench.metrics import percentiles
from voiceour_bench.report import read_jsonl

ROOT = DATA / "w3"
SAMPLES = {"technical": ROOT / "technical.jsonl", "general": ROOT / "general.jsonl", "noise": SETS["noise"]}
TOKENIZER = DEFAULT_CHECKPOINT / "tokenizer.json"
PINS = {
    "technical": "a1ad1d77f74d84426728616c2c739a090a3f5e5b49cc852b441d0ffe78e2ebef",
    "general": "3bf0b443efaf72e6ed7cb76889d9b14f0a4a1544d6a07bb885caf1dd162e0723",
    "noise": "8eeb8a0107dfd4447c9c2518a20c197a35a3fcade48f5554c8b644dcfb3526f4",
}


def sample(root, tag, offset, *, limit=None, after_search=False):
    previous = {**reserve.USED, "reserve": (common.RESERVE, "reserve-", reserve.MANIFEST_SHA256),
                "common": (common.ROOT / "eval.jsonl", "common-", common.PINS["eval"])}
    earlier_general = [DATA / "regression/general.jsonl", SETS["general"], common.ROOT / "general.jsonl"]
    if after_search:
        previous["search"] = (SAMPLES["technical"], "search-", PINS["technical"])
        earlier_general.append(SAMPLES["general"])
    seed = f"{tag}-v1"
    provider = {r["id"]: r for name in ("train", "test")
                for r in map(json.loads, tech.pinned(f"meta/{name}.jsonl").splitlines())}
    sessions, trained, sentences, families, audio = set(), set(), set(), set(), set()
    for name, (path, prefix, pin) in previous.items():
        if digest(path) != pin:
            raise ValueError(f"different partition: {name}")
        for row in read_jsonl(path):
            take = provider[row["id"].removeprefix(prefix)]
            (trained if name.endswith("train") else sessions).add(take.get("session_id"))
            sentences.update(tech.sentence(take))
            families.update(tech.family(take["target_terms"]))
            audio.add(row["audio_sha256"])
    selected = []
    for r in sorted(provider.values(), key=lambda r: hashlib.sha256(f"{seed}:{r['id']}".encode()).digest()):
        if not r.get("session_id") or r["session_id"] in sessions or tech.exclusion(r):
            continue
        keys = tech.family(r["target_terms"])
        if len(tech.usable_terms(r)) == 1 and keys.isdisjoint(families) and tech.sentence(r).isdisjoint(sentences):
            selected.append(r)
            sentences.update(tech.sentence(r))
            families.update(keys)
        if len(selected) == limit:
            break
    rows = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for r, source in zip(selected, pool.map(tech.source_audio, selected), strict=True):
            path = root / "audio" / f"{r['id']}.wav"
            row = {
                "id": f"{tag}-{r['id']}", "reference": r["text"], "split": "technical",
                "audio_path": str(path), "audio_s": tech.convert(r, source, path), **_audio_identity(path),
                "target_terms": tech.usable_terms(r), "forbidden_terms": [], "source_sha256": digest(source),
                "speaker_id": f"tech-sentences:{r['speaker_id']}", "session_id": r["session_id"],
            }
            if row["audio_sha256"] in audio:
                raise ValueError("repeated speech recording")
            audio.add(row["audio_sha256"])
            rows.append(row)
    validate_manifest(rows)
    screen = SCREEN / "speech.manifest.jsonl"
    record = json.loads((common.ROOT / "provenance.json").read_bytes())["general"]
    if digest(screen) != record["source_sha256"]:
        raise ValueError("different December screen")
    full = read_jsonl(screen)
    regression = [r for key in INDICES for r in [r for r in full if r["split"] == key][offset::10]]
    validate_manifest(regression)
    for path in earlier_general:
        audio.update(r["audio_sha256"] for r in read_jsonl(path))
    if len(regression) != 180 or not audio.isdisjoint(r["audio_sha256"] for r in regression):
        raise ValueError(f"incomplete or overlapping {tag} controls")
    used = {r["session_id"] for r in rows}
    ranks = f"{offset}, {10 + offset}, ..., {190 + offset} per split"
    receipt = {"seed": seed, "sessions": len(used), "shared_training_sessions": len(used & trained),
               "attribution": tech.ATTRIBUTION, "general": {**record, "ranks": ranks}}
    return rows, regression, receipt


def prepare():
    rows, regression, receipt = sample(ROOT, "search", 7, limit=128)
    write_pinned(SAMPLES["technical"], rows, PINS["technical"])
    write_pinned(SAMPLES["general"], regression, PINS["general"])
    receipt["sha256"] = PINS
    (ROOT / "provenance.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(len(rows), receipt["sessions"], PINS)


def decoder():
    if digest(TOKENIZER) != CHECKPOINT_SHA256["tokenizer.json"]:
        raise ValueError("not the pinned IBM tokenizer")
    config = json.loads(TOKENIZER.read_bytes())
    special = {item["id"] for item in config["added_tokens"] if item["special"]}
    vocab = config["model"]["vocab"]
    pieces = {}
    for token, tid in vocab.items():
        if tid in special:
            pieces[tid] = b""
        elif len(token) == 6 and token.startswith("<0x") and token.endswith(">"):
            pieces[tid] = bytes.fromhex(token[3:5])
        else:
            pieces[tid] = token.replace("▁", " ").encode()
    no_speech = vocab["<|nospeech|>"]

    def text(ids):
        data = b"".join(pieces[i] for i in ids)
        result = b" ".join(data.split()).decode("utf-8", "replace")
        return "" if no_speech in ids and not any(c.isalnum() for c in result) else result

    return text


def measure(run):
    record = json.loads((ROOT / "provenance.json").read_bytes())
    if not record["sha256"] == PINS == {name: digest(path) for name, path in SAMPLES.items()}:
        raise ValueError("different W3 sample")
    run.mkdir(parents=True, exist_ok=True)
    write(run / "inputs.json", {"host": host(), "selection": record})
    for name, path in SAMPLES.items():
        invoke(path, run / f"{name}.raw.jsonl", "pipeline", "--backend", "granite")
        invoke(path, run / f"{name}.beam.jsonl", "granite-beam")


def coverage(rows, greedy, paths, match):
    misses = added = 0
    for row, text, choices in zip(rows, greedy, paths, strict=True):
        term, = row["target_terms"]
        if not match(text, term):
            misses += 1
            added += any(match(option, term) for option in choices)
    return {"greedy_misses": misses, "added_by_any_path": added, "still_missing": misses - added}


def letters(text, term):
    def key(value):
        return "".join(c for c in value.casefold() if c.isalnum())

    needle = key(term)
    return bool(needle) and needle in key(text)


def read_beam(beam, path, rows, greedy, text):
    meta, *items = read_jsonl(beam)
    pins = identity(path)
    if meta != {"type": "granite_beam_meta", "model_sha256": STOCK["model_sha256"], "blank": "0",
                "width": "32", "symbols": "8", "manifest_sha256": pins["manifest_sha256"],
                "audio_manifest_sha256": pins["audio_manifest_sha256"]}:
        raise ValueError(f"{beam}: incorrect beam inputs")
    for row, original, item in zip(rows, greedy, items, strict=True):
        if not (row["id"] == item["id"] and original == item["text"] == text(item["greedy"])):
            raise ValueError(f"{beam}: unmatched greedy path for {row['id']}")
        paths = item["paths"]
        if not 1 <= len(paths) <= 32 or len({tuple(ids) for ids in paths}) != len(paths) or any(0 in p for p in paths):
            raise ValueError(f"{beam}: malformed CTC paths")
    return pins, meta, items


def evidence(run, name, path, text):
    raw, beam = run / f"{name}.raw.jsonl", run / f"{name}.beam.jsonl"
    rows, greedy, _ = incumbent(path, raw)
    pins, meta, items = read_beam(beam, path, rows, greedy, text)
    choices = [[text(ids) for ids in item["paths"]] for item in items]
    top = [c[0] for c in choices]
    result = {"inputs": pins, "raw_sha256": digest(raw), "beam_sha256": digest(beam),
              "changed_rows": sum(a != b for a, b in zip(greedy, top, strict=True))}
    if name == "technical":
        result.update(greedy=counts(rows, greedy, greedy), top=counts(rows, greedy, top),
                      exact=coverage(rows, greedy, choices, term_matches),
                      letters=coverage(rows, greedy, choices, letters),
                      decode_ms=percentiles(r["decodeUS"] / 1000 for r in items[1:]),
                      search_ms=percentiles(r["searchUS"] / 1000 for r in items[1:]),
                      total_ms=percentiles((r["decodeUS"] + r["searchUS"]) / 1000 for r in items[1:]))
    elif name == "general":
        reports = []
        for label, outputs in (("greedy", greedy), ("top", top)):
            result[label] = general(rows, outputs)
            report = run / f"{label}.gate.json"
            reports.append(report)
            report.write_text(json.dumps({"meta": {**meta, "mode": "granite-beam"}, "rows": [
                {"id": r["id"], "text": t} for r, t in zip(rows, outputs, strict=True)]}))
        result["gate"] = paired_gate(*reports, "text", manifest=path)
    else:
        result["new_nonblank"] = sum(bool(t.strip()) and not g.strip() for g, t in zip(greedy, top, strict=True))
    return result


def score(run):
    receipt = json.loads((run / "inputs.json").read_bytes())
    if not receipt["selection"]["sha256"] == PINS == {n: digest(p) for n, p in SAMPLES.items()}:
        raise ValueError("sample changed after measurement")
    text = decoder()
    results = {n: evidence(run, n, p, text) for n, p in SAMPLES.items()}
    t, g = results["technical"], results["general"]
    exact, gaps = t["exact"], t["letters"]
    misses = t["greedy"]["misses"]
    left = t["top"]["misses"]
    p95, base = t["total_ms"]["p95"], t["decode_ms"]["p95"]
    potential = (misses > 0 and 10 * exact["added_by_any_path"] >= misses and gaps["greedy_misses"] > 0
                 and 4 * gaps["added_by_any_path"] >= gaps["greedy_misses"])
    direct = (misses > 0 and 4 * left <= 3 * misses and not results["noise"]["new_nonblank"]
              and not g["gate"]["new_multiword_deletions"]
              and g["top"]["macro_uwer"] - g["greedy"]["macro_uwer"] <= .0035
              and p95 <= min(50, 2 * base) and (p95 <= 1.1 * base or 2 * left <= misses))
    return {"protocol": "research/prereg/agentbench-w3.md", "shipping_model_changed": False,
            "model_sha256": STOCK["model_sha256"], "tokenizer_sha256": digest(TOKENIZER), **receipt, **results,
            "decision": {"pursue_rescoring": potential, "test_top_prefix_with_factory": direct}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="stage", required=True)
    commands.add_parser("prepare")
    commands.add_parser("measure").add_argument("run", type=Path)
    scorer = commands.add_parser("score")
    scorer.add_argument("run", type=Path)
    scorer.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.stage == "prepare":
        prepare()
    elif args.stage == "measure":
        measure(args.run)
    else:
        write(args.output, score(args.run))
