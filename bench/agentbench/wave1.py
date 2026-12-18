"""Freeze W1 data, then run each on-device recognizer with and without blind candidate retrieval."""

import argparse
import hashlib
import json
import resource
import time
from collections import Counter
from pathlib import Path

from analyze import STOCK, digest, host, identity, incumbent, rendered
from native import DATA, FACTORY, invoke
from score import validate_manifest

from voiceour_bench.datasets_prep import _write_jsonl
from voiceour_bench.report import read_jsonl

WAVE = DATA / "w1"
CATALOG = WAVE / "catalog/terms.txt"
ORDINARY = Path("Sources/VoiceCore/Resources/ordinary-words.txt")
SETS = {
    "fresh": WAVE / "fresh/eval.jsonl",
    "transfer": WAVE / "fresh/transfer.jsonl",
    "speakers": WAVE / "speakers/eval.jsonl",
    "general": WAVE / "replay/general.jsonl",
    "controls": DATA / "controls/controls.jsonl",
    "syntax": WAVE / "contrasts/controls.jsonl",
    "noise": DATA / "regression/noise.jsonl",
}
TRAIN = {"technical": WAVE / "fresh/train.jsonl", "replay": WAVE / "replay/train.jsonl"}
RIVALS = ("cohere-transcribe-2-nano", "qwen3-asr-1.7b")
K = 16


def write(path: Path, data: dict) -> None:
    with path.open("x") as handle:
        json.dump(data, handle, indent=2, allow_nan=False)
        handle.write("\n")


def inputs() -> dict:
    import fresh
    import replay
    import speakers
    import transfer

    pins = {
        "technical": fresh.MANIFEST_SHA256["train"], "fresh": fresh.MANIFEST_SHA256["eval"],
        "general": replay.MANIFEST_SHA256["general"], "replay": replay.MANIFEST_SHA256["train"],
        "transfer": transfer.MANIFEST_SHA256, "speakers": speakers.MANIFEST_SHA256,
    }
    cohorts = {**TRAIN, **SETS}
    seen = set()
    result = {}
    for name, path in cohorts.items():
        rows = read_jsonl(path)
        validate_manifest(rows)
        for row in rows:
            if row["audio_sha256"] in seen:
                raise ValueError(f"repeated audio in {name}: {row['id']}")
            seen.add(row["audio_sha256"])
        result[name] = identity(path)
        if name in pins and result[name]["manifest_sha256"] != pins[name]:
            raise ValueError(f"{name}: different W1 sample")
        if name == "replay":
            result[name]["speakers"] = None  # The source provides no speaker identities.
        if all(r.get("session_id") for r in rows):
            result[name]["sessions"] = len({r["session_id"] for r in rows})
    return result


def catalogue(ordinary: set[str]) -> list[str]:
    from catalog import TERMS_SHA256

    if digest(CATALOG) != TERMS_SHA256:
        raise ValueError("the public catalogue differs from its pin")
    # Conservative common interchange alphabet for the research index, including technical punctuation.
    terms = CATALOG.read_text().splitlines()
    counts = Counter(t.casefold() for t in terms)
    stock = {r["term"].casefold() for r in json.loads(FACTORY.read_bytes())}
    return [t for t in terms if 2 < len(t) <= 64 and t.isascii() and t.isprintable() and t.strip() == t
            and not any(c in t for c in "<>`") and counts[t.casefold()] == 1
            and t.casefold() not in stock and t.casefold() not in ordinary]


def index():
    from phones import Index

    started = time.perf_counter_ns()
    before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    ordinary = set(ORDINARY.read_text().splitlines())
    terms = catalogue(ordinary)
    matcher = Index(terms, ordinary)
    elapsed = time.perf_counter_ns() - started
    return matcher, {
        "terms": len(terms), "terms_sha256": digest(CATALOG), "ordinary_sha256": digest(ORDINARY),
        "source_bytes": CATALOG.stat().st_size, "build_ms": elapsed / 1e6,
        "process_peak_growth_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before,
        "query_source_sha256": digest(Path(__file__).with_name("phones.py")),
    }


def proposals(matcher, greedy: list[dict]):
    # Deliberately no manifest or labels. Bind every list to both the row and its unnormalized UTF-8 bytes.
    for row in greedy:
        text = row["raw_text"]
        start = time.perf_counter_ns()
        terms = matcher.query(text, k=K) if text else []
        elapsed = (time.perf_counter_ns() - start) // 1_000
        yield {"id": row["id"], "raw_sha256": hashlib.sha256(text.encode()).hexdigest(),
               "terms": terms, "query_us": elapsed}


def load_seed(path: Path, source: Path, model_hash: str) -> list[dict]:
    meta, *rows = read_jsonl(path)
    if (meta["type"] != "granite_spot_meta" or meta["manifest_sha256"] != digest(source)
            or meta["model_sha256"] != model_hash or meta["glossary_sha256"] != digest(FACTORY)):
        raise ValueError(f"{path}: wrong seed provenance")
    if [r["id"] for r in rows] != [r["id"] for r in read_jsonl(source)]:
        raise ValueError(f"{path}: wrong seed order or coverage")
    point = meta["grid"].index([6, 1.5, 1])
    return [{"id": r["id"], "raw_text": r["raw_text"], "factory": rendered(r, point)} for r in rows]


def methods():
    return {p.name: digest(p) for p in (FACTORY, ORDINARY, CATALOG, Path(__file__).with_name("phones.py"),
                                        Path(__file__).with_name("syntax.py"))}


def run_arm(run: Path, upper: bool) -> None:
    if json.loads((run / "inputs.json").read_bytes()) != inputs():
        raise ValueError("different W1 input set")
    if json.loads((run / "methods.json").read_bytes()) != methods():
        raise ValueError("the glossary, index inputs or parser changed since freeze")
    model = run / "upper/candidate.gguf"
    options = ["--model", model] if upper else []
    model_hash = digest(model) if upper else STOCK["model_sha256"]
    folder = run / ("upper-run" if upper else "base-run")
    folder.mkdir()
    matcher, info = index()
    write(folder / "index.json", {**info, "host": host(), "model_sha256": model_hash})
    for name, source in SETS.items():
        if not upper:
            invoke(source, folder / f"{name}.production.jsonl", "pipeline", "--backend", "granite",
                   "--vocabulary", FACTORY)
            if name in ("fresh", "general"):
                invoke(source, folder / f"{name}.raw.jsonl", "pipeline", "--backend", "granite")
        seed = folder / f"{name}.seed.jsonl"
        invoke(source, seed, "granite-spot", "--glossary", FACTORY, *options)
        rows = load_seed(seed, source, model_hash)
        if not upper:
            _, delivered, _ = incumbent(source, folder / f"{name}.production.jsonl", "final_text")
            if delivered != [r["factory"] for r in rows]:
                raise ValueError(f"{name}: factory output differs from production")
        lists = folder / f"{name}.lists.jsonl"
        _write_jsonl(lists, list(proposals(matcher, rows)))
        invoke(source, folder / f"{name}.scored.jsonl", "granite-spot", "--shortlists", lists,
               "--glossary", FACTORY, *options)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "base", "upper"))
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    if args.stage == "freeze":
        args.run.mkdir(parents=True, exist_ok=True)
        write(args.run / "inputs.json", inputs())
        write(args.run / "methods.json", methods())
    else:
        run_arm(args.run, args.stage == "upper")


if __name__ == "__main__":
    main()
