"""W4: try one change from the ranked acoustic paths when spelling alone abstains."""

import argparse
import json
import re
import time
from pathlib import Path

import search
import wave2
from analyze import STOCK, digest, general, host, identity, targets
from native import DATA, FACTORY, invoke
from orthography import Spelling, key
from score import validate_manifest
from transfer import write_pinned
from wave1 import SETS, write
from wave1_score import changed, counts, new_deletions, unsupported

from voiceour_bench.datasets_prep import _write_jsonl
from voiceour_bench.metrics import percentiles
from voiceour_bench.report import read_jsonl

ROOT = DATA / "w4"
SAMPLES = {"technical": ROOT / "technical.jsonl", "general": ROOT / "general.jsonl",
           **{name: SETS[name] for name in ("noise", "controls", "syntax")}}
PINS = {
    "technical": "349b0512df4b1009d4f1d1163bdab92a029ae90f4add8ca549187537fac9abe6",
    "general": "4ec6b43dfd11311501c09a18939c3c09783b37f761da3a1214baf64a7ac0dca5",
}
TABLE = "98bfe4f5f2378b59e86d6d65217c57d2d5a795b90245613df756b716241a3c45"
SPAN = re.compile(r'''(["'“‘(]*)([A-Za-z0-9]+(?: [A-Za-z0-9]+){0,4})([.,!?;:"'”’)]*)''')
NEGATION = {"no", "non", "not", "nor", "never", "none", "cannot", "without", "neither", "nothing", "dont"}


def replacement(before, after, prior):
    """One whole difference only. A path is not a licence to change another part of the utterance."""
    left, right = SPAN.fullmatch(before), SPAN.fullmatch(after)
    if not left or not right or left[1] != right[1] or left[3] != right[3]:
        return None
    a, b = key(left[2]), key(right[2])
    if a == b or a in prior.names or a in prior.reserved or b not in prior.names:
        return None
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return None
    words = left[2].split()
    if any(w.lower() in NEGATION or w.lower() in prior.reserved for w in words + right[2].split()):
        return None
    if any(w.lower() in prior.names or (not w.isupper() and any(c.isupper() for c in w[1:])) for w in words):
        return None
    if not any(w.lower() not in prior.ordinary or (w.isupper() and w not in ("I", "A")) for w in words):
        return None
    return left[1] + prior.names[b] + left[3]


def select(raw: str, spelling: str, paths: list[str], prior: Spelling) -> str:
    if spelling != raw or not raw:
        return spelling
    original = raw.split(" ")
    for path in paths:
        if raw == path:
            continue
        candidate = path.split(" ")
        start = 0
        while start < min(len(original), len(candidate)) and original[start] == candidate[start]:
            start += 1
        end, stop = len(original), len(candidate)
        while end > start and stop > start and original[end - 1] == candidate[stop - 1]:
            end -= 1
            stop -= 1
        before, after = original[start:end], candidate[start:stop]
        if not (1 <= len(before) <= 5 and 1 <= len(after) <= 5) or not set(before).isdisjoint(after):
            continue
        name = replacement(" ".join(before), " ".join(after), prior)
        if name:
            return " ".join([*original[:start], name, *original[end:]])
    return raw


def prepare():
    rows, regression, receipt = search.sample(ROOT, "rescore", 3, after_search=True)
    write_pinned(SAMPLES["technical"], rows, PINS["technical"])
    write_pinned(SAMPLES["general"], regression, PINS["general"])
    (ROOT / "provenance.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(len(rows), receipt["sessions"])


def inputs():
    selection = json.loads((ROOT / "provenance.json").read_bytes())
    seen, manifests = set(), {}
    for name, path in SAMPLES.items():
        rows = read_jsonl(path)
        validate_manifest(rows)
        manifests[name] = identity(path)
        if name in PINS and manifests[name]["manifest_sha256"] != PINS[name]:
            raise ValueError(f"different W4 cohort: {name}")
        for r in rows:
            if r["audio_sha256"] in seen:
                raise ValueError(f"duplicate audio in {name}")
            seen.add(r["audio_sha256"])
    return {"selection": selection, "manifests": manifests, "table_sha256": TABLE,
            "selector_sha256": digest(Path(__file__)), "model_sha256": STOCK["model_sha256"],
            "factory_sha256": digest(FACTORY), "tokenizer_sha256": digest(search.TOKENIZER)}


def proposals(prefix, source, rows, raw, prior):
    text = search.decoder()
    _, _, beam = search.read_beam(prefix.with_suffix(".beam.jsonl"), source, rows, raw, text)
    spellings = read_jsonl(prefix.with_suffix(".spellings.jsonl"))
    for entry, baseline, greedy in zip(beam, spellings, raw, strict=True):
        if entry["id"] != baseline["id"] or baseline["text"] != greedy or baseline["spelling"] != prior.render(greedy):
            raise ValueError("different spelling control")
        start = time.perf_counter_ns()
        paths = [text(tokens) for tokens in entry["paths"]]
        chosen = select(greedy, baseline["spelling"], paths, prior)
        elapsed = (time.perf_counter_ns() - start) // 1_000
        yield {"id": entry["id"], "text": greedy, "spelling": chosen, "selection_us": elapsed,
               "search_us": entry["searchUS"]}


def measure(run, prior):
    run.mkdir(parents=True, exist_ok=True)
    write(run / "inputs.json", {"host": host(), "inputs": inputs()})
    for name, source in SAMPLES.items():
        prefix = run / name
        rows, raw = wave2.recognize("B", source, prefix)
        wave2.spelling_pass(prefix, rows, raw, prior)
        invoke(source, prefix.with_suffix(".beam.jsonl"), "granite-beam")
        path = prefix.with_suffix(".selected.jsonl")
        _write_jsonl(path, proposals(prefix, source, rows, raw, prior))
        invoke(path, prefix.with_suffix(".result.jsonl"), "text-stage", "--glossary", FACTORY)


def replay(prefix, source, rows, prior):
    _, (base, control) = wave2.observations("B", source, prefix, prior)
    path = prefix.with_suffix(".selected.jsonl")
    meta, *rendered = read_jsonl(prefix.with_suffix(".result.jsonl"))
    if meta != {"type": "text_stage_meta", "input_sha256": digest(path), "glossary_sha256": digest(FACTORY)}:
        raise ValueError("wrong selector result")
    raw, final, cost = [], [], []
    expected = proposals(prefix, source, rows, base[0], prior)
    for i, (p, q, stage) in enumerate(zip(expected, read_jsonl(path), rendered, strict=True)):
        if (p | {"selection_us": q["selection_us"]} != q or q["selection_us"] < 0 or stage["id"] != q["id"]
                or stage["recognition"] not in (q["text"], q["spelling"])):
            raise ValueError("choice is not reproducible from the beam")
        keep = stage["factory"] != base[1][i]
        raw.append(base[0][i] if keep else stage["recognition"])
        final.append(base[1][i] if keep else stage["variant"])
        # O has already paid for the extra text stage when it changes the recognition.
        extra = stage["variantUS"] if not keep and raw[-1] != control[0][i] else 0
        cost.append(control[2][i] + (q["search_us"] + q["selection_us"] + extra) / 1000)
    return {"B": base, "O": control, "R": (raw, final, cost)}


def score(run, prior):
    record = json.loads((run / "inputs.json").read_bytes())
    if record["inputs"] != inputs():
        raise ValueError("the W4 inputs changed")
    arms = {k: {} for k in ("B", "O", "R")}
    for name, source in SAMPLES.items():
        rows = read_jsonl(source)
        data = replay(run / name, source, rows, prior)
        for arm, (raw, final, times) in data.items():
            metrics = arms[arm]
            if name in ("technical", "syntax", "controls"):
                metrics[name] = counts(rows, data["B"][1], final)
                if name == "technical":
                    metrics["warm_ms"] = percentiles(times[1:])
                    metrics["raw"] = counts(rows, data["B"][0], raw)
                    before, after = targets(rows, data["O"][1]), targets(rows, final)
                    metrics["versus_spelling"] = {"fixed": len(after - before), "lost": len(before - after),
                                                  "changes": changed(data["O"][1], final)}
            elif name == "general":
                for i, (label, texts) in enumerate((("raw_general", raw), ("final_general", final))):
                    original = data["B"][i]
                    metrics[label] = {
                        **general(rows, texts), "new_deletions": new_deletions(rows, original, texts),
                        "changed": changed(original, texts),
                        "unsupported": sum(unsupported(r.get("formatted_reference") or r["reference"], x, y)
                                           for r, x, y in zip(rows, original, texts, strict=True)),
                    }
            else:
                metrics["new_noise"] = sum(
                    (not old_raw.strip() and bool(new_raw.strip())) or (not old.strip() and bool(new.strip()))
                    for old_raw, new_raw, old, new in zip(data["B"][0], raw, data["B"][1], final, strict=True))
    b, o, r = arms.values()
    m, old, left = (arm["technical"]["misses"] for arm in (b, o, r))
    p95, base = r["warm_ms"]["p95"], b["warm_ms"]["p95"]
    gates = {
        "incremental": bool(old) and 20 * (old - left) >= old and not r["versus_spelling"]["lost"],
        "absolute": bool(m) and 4 * left <= 3 * m,
        "safety": not (r["new_noise"] or r["syntax"]["lost"] or r["syntax"]["new_forbidden"]
                       or r["controls"]["new_forbidden"]),
        "general": all(r[k]["macro_uwer"] - b[k]["macro_uwer"] <= .0035 and not r[k]["new_deletions"]
                       and not r[k]["unsupported"] for k in ("raw_general", "final_general")),
        "latency": p95 <= min(50, 2 * base) and (p95 <= 1.1 * base or 2 * left <= m),
    }
    return {"protocol": "research/prereg/agentbench-w4.md", "shipping_model_changed": False,
            **record, "arms": arms, "baseline_miss_limits": {f"{k}x": m // k for k in (2, 3, 5, 10)},
            "outputs": {p.name: digest(p) for p in sorted(run.glob("*.jsonl"))},
            "decision": {"gates": gates, "pursue": all(gates.values())}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="stage", required=True)
    commands.add_parser("prepare")
    for stage in ("measure", "score"):
        command = commands.add_parser(stage)
        command.add_argument("run", type=Path)
        command.add_argument("--w2", type=Path, required=True)
        if stage == "score":
            command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.stage == "prepare":
        prepare()
    else:
        frozen, prior = wave2.load(args.w2)
        if frozen["table"]["sha256"] != TABLE:
            raise ValueError("not the W2 table")
        if args.stage == "measure":
            measure(args.run, prior)
        else:
            write(args.output, score(args.run, prior))
