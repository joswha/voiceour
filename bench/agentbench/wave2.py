"""Run W2 in order: freeze, B, N, Q, then score. Score reads only completed local evidence."""

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import challenger
from analyze import STOCK, digest, general, host, identity, incumbent, paired_gate, targets
from common import RESERVE, ROOT
from native import DATA, FACTORY, invoke
from orthography import FORMS, Spelling, key
from score import read_pipeline, validate_manifest
from wave1 import CATALOG, ORDINARY, SETS, write
from wave1_score import changed, counts, new_deletions, unsupported

from voiceour_bench.datasets_prep import _write_jsonl
from voiceour_bench.metrics import percentiles
from voiceour_bench.paired_gate import _audio_manifest_sha256
from voiceour_bench.report import read_jsonl

MODELS = {"B": "granite", "N": "cohere-transcribe-2-nano", "Q": "qwen3-asr-0.6b"}
COHORTS = {
    "common": ROOT / "eval.jsonl", "news": DATA / "w2/news/eval.jsonl",
    "reserve": RESERVE, "general": ROOT / "general.jsonl",
    **{k: SETS[k] for k in ("controls", "syntax", "noise")},
}


def inputs():
    import ai_news
    import catalog
    import common
    import prior
    import reserve

    if digest(CATALOG) != catalog.TERMS_SHA256 or digest(FORMS) != prior.FORMS_SHA256:
        raise ValueError("the independent spelling sources differ from their pins")
    pins = {"common": common.PINS["eval"], "general": common.PINS["general"],
            "news": ai_news.MANIFEST_SHA256, "reserve": reserve.MANIFEST_SHA256}
    seen = set()
    manifests = {}
    for name, path in COHORTS.items():
        rows = read_jsonl(path)
        validate_manifest(rows)
        for row in rows:
            if row["audio_sha256"] in seen:
                raise ValueError(f"repeated W2 audio: {row['id']}")
            seen.add(row["audio_sha256"])
        manifests[name] = identity(path)
        if name in pins and manifests[name]["manifest_sha256"] != pins[name]:
            raise ValueError(f"{name}: different W2 sample")
        if name in ("common", "reserve"):
            manifests[name]["sessions"] = len({r["session_id"] for r in rows})
    return {
        "manifests": manifests, "factory_sha256": digest(FACTORY), "catalogue_sha256": catalog.TERMS_SHA256,
        "forms_sha256": prior.FORMS_SHA256, "ordinary_sha256": digest(ORDINARY),
        "decoder_sha256": digest(Path(__file__).with_name("orthography.py")),
    }


def freeze(run):
    run.mkdir(parents=True, exist_ok=True)
    record = inputs()
    start = time.perf_counter_ns()
    decoder = Spelling.load()
    elapsed = time.perf_counter_ns() - start
    table = run / "table.json"
    write(table, decoder.names)
    record["table"] = {"bytes": table.stat().st_size, "sha256": digest(table),
                       "entries": len(decoder.names), "build_ms": elapsed / 1e6}
    write(run / "inputs.json", record)
    print(record["table"], flush=True)


def load(run):
    record = json.loads((run / "inputs.json").read_bytes())
    table = run / "table.json"
    if (record != {**inputs(), "table": record["table"]} or record["table"]["sha256"] != digest(table)
            or record["table"]["bytes"] != table.stat().st_size):
        raise ValueError("different W2 inputs or table")
    decoder = Spelling(json.loads(table.read_bytes()), set(ORDINARY.read_text().splitlines()),
                       {key(t["term"]) for t in json.loads(FACTORY.read_bytes())})
    return record, decoder


def recognize(arm, source, prefix):
    path = prefix.with_suffix(".raw.jsonl")
    if arm == "B":
        invoke(source, path, "pipeline", "--backend", "granite")
        rows, raw, _ = incumbent(source, path)
        invoke(source, prefix.with_suffix(".prod.jsonl"), "pipeline", "--vocabulary", FACTORY)
        empty = prefix.with_suffix(".empty.jsonl")
        _write_jsonl(empty, [{"id": r["id"], "raw_sha256": hashlib.sha256(t.encode()).hexdigest(), "terms": []}
                             for r, t in zip(rows, raw, strict=True)])
        invoke(source, prefix.with_suffix(".native.jsonl"), "granite-spot",
               "--shortlists", empty, "--glossary", FACTORY)
    else:
        challenger.run(MODELS[arm], source, path, 4)
        rows, raw, _ = read_pipeline(source, path)
    return rows, raw


def measure(run, arm):
    os.environ["GGML_METAL_NO_RESIDENCY"] = "1"
    _, decoder = load(run)
    folder = run / arm
    folder.mkdir()
    write(folder / "host.json", {**host(), "GGML_METAL_NO_RESIDENCY": os.environ["GGML_METAL_NO_RESIDENCY"],
                                 "component_resolution_us": 1})
    for name, source in COHORTS.items():
        prefix = folder / name
        rows, raw = recognize(arm, source, prefix)
        spelling_pass(prefix, rows, raw, decoder)


def spelling_pass(prefix, rows, raw, decoder):
    spellings = []
    for row, text in zip(rows, raw, strict=True):
        start = time.perf_counter_ns()
        spelling = decoder.render(text)
        elapsed = (time.perf_counter_ns() - start) // 1_000
        spellings.append({"id": row["id"], "text": text, "spelling": spelling, "lookup_us": elapsed})
    path = prefix.with_suffix(".spellings.jsonl")
    _write_jsonl(path, spellings)
    invoke(path, prefix.with_suffix(".stage.jsonl"), "text-stage", "--glossary", FACTORY)


def native(rows, raw, source, prefix):
    _, prod, _ = incumbent(source, prefix.with_suffix(".prod.jsonl"), "final_text")
    meta, *data = read_jsonl(prefix.with_suffix(".native.jsonl"))
    if meta != {"type": "granite_shortlist_meta", "model_sha256": STOCK["model_sha256"],
                "manifest_sha256": digest(source), "audio_manifest_sha256": _audio_manifest_sha256(rows, str(source)),
                "glossary_sha256": digest(FACTORY), "shortlist_sha256": digest(prefix.with_suffix(".empty.jsonl"))}:
        raise ValueError("wrong Granite decoder")
    for r, t, expected, actual in zip(rows, raw, prod, data, strict=True):
        if not (r["id"] == actual["id"] and t == actual["raw"]
                and actual["factory"] == expected == actual["retrieved"]):
            raise ValueError(f"different stock or raw decisions for {r['id']}")
    return data


def observations(arm, source, prefix, decoder):
    path = prefix.with_suffix(".raw.jsonl")
    if arm == "B":
        rows, raw, header = incumbent(source, path)
        acoustic = native(rows, raw, source, prefix)
    else:
        rows, raw, header = read_pipeline(source, path)
        pins = challenger.ARMS[MODELS[arm]]
        if (header["backend"] != MODELS[arm] or header["model_id"] != pins.repo
                or header["model_revision"] != pins.revision or header["model_file"] != pins.files[0].name
                or header["model_sha256"] != {p.name: p.sha256 for p in pins.files}):
            raise ValueError(f"{arm}: different recognizer")
        acoustic = read_jsonl(path)[1:]
    spellings = prefix.with_suffix(".spellings.jsonl")
    meta, *stages = read_jsonl(prefix.with_suffix(".stage.jsonl"))
    if meta != {"type": "text_stage_meta", "input_sha256": digest(spellings), "glossary_sha256": digest(FACTORY)}:
        raise ValueError("different text-stage input or terms")
    factory, variants, costs, extra, variant_raw = [], [], [], [], []
    for r, text, engine, s, stage in zip(rows, raw, acoustic, read_jsonl(spellings), stages, strict=True):
        if not (r["id"] == engine["id"] == stage["id"] == s["id"] and text == s["text"]
                and stage["recognition"] in (text, s["spelling"])
                and (stage["recognition"] != text or stage["variant"] == stage["factory"])
                and min(stage["factoryUS"], stage["variantUS"]) >= 0
                and decoder.render(text) == s["spelling"] and s["lookup_us"] >= 0):
            raise ValueError(f"inconsistent spelling input on {r['id']}")
        if arm == "B":
            base, cost = engine["factory"], engine["decodeUS"] + engine["factoryUS"]
        else:
            base, cost = stage["factory"], engine["asr_us"] + stage["factoryUS"]
        factory.append(base)
        costs.append(cost / 1000)
        keep = base != stage["factory"]  # Never override an actual factory spot.
        variants.append(base if keep else stage["variant"])
        variant_raw.append(text if keep else stage["recognition"])
        # B pays for the actual factory stage even when O needs a second render. Other arms run one stage.
        stage_cost = 0 if keep or s["spelling"] == text else stage["variantUS"]
        if arm != "B":
            stage_cost = stage["variantUS"] - stage["factoryUS"]
        extra.append((cost + s["lookup_us"] + stage_cost) / 1000)
    return header, [(raw, factory, costs), (variant_raw, variants, extra)]


def decision(b, c):
    misses, left = b["common"]["misses"], c["common"]["misses"]
    gates = {
        "half_the_misses": bool(misses) and 2 * left <= misses,
        "news": c["news"]["misses"] <= b["news"]["misses"],
        "no_new_forbidden": not any(c[k]["new_forbidden"] for k in COHORTS if k not in ("general", "noise")),
        "syntax": not c["syntax"]["lost"], "noise": not c["noise"]["new"] and not c["noise"]["new_raw"],
        "deletions": not c["general"]["new_raw_deletions"] and not c["general"]["new_final_deletions"],
        "unsupported": not c["general"]["unsupported"],
        "general_wer": all(c["general"][k]["macro_uwer"] - b["general"][k]["macro_uwer"] <= .0035
                           for k in ("raw", "final")),
        "size": c["bytes"] <= 1_000_000_000, "speed": c["warm_ms"]["p95"] <= min(50, 2 * b["warm_ms"]["p95"]),
    }
    return {"gates": gates, "merits_replication": all(gates.values()),
            "point_factors_met": [k for k in (2, 3, 5, 10) if misses and left * k <= misses]}


def spelling_diagnostic(rows, data, decoder):
    """Generous ceiling, not a recognizer: ignore all boundaries but retain letter/digit order."""
    factory = targets(rows, data[0][1])
    variant = targets(rows, data[1][1])
    missing = {(r["id"], term) for r in rows for term in r["target_terms"]} - factory
    available = {(rid, t) for rid, t in missing if decoder.names.get(key(t)) == t}
    compact = {r["id"]: "".join(c for c in text.casefold() if c.isalnum())
               for r, text in zip(rows, data[0][0], strict=True)}
    possible = {(rid, t) for rid, t in missing
                if (letters := "".join(c for c in t.casefold() if c.isalnum())) and letters in compact[rid]}
    return {
        "factory_misses": len(missing), "order_preserved_in_raw": len(possible),
        "canonical_in_table": len(available), "both": len(available & possible),
        "fixed_by_spelling": len(variant - factory), "lost_by_spelling": len(factory - variant),
    }


def score(run):
    frozen, decoder = load(run)
    if decoder.names != Spelling.load().names:
        raise ValueError("the table is not reproducible from the independent sources")
    arms, models, baseline = {}, {}, {}
    machine = json.loads((run / "B/host.json").read_bytes())
    for arm, name in MODELS.items():
        folder = run / arm
        if json.loads((folder / "host.json").read_bytes()) != machine:
            raise ValueError("incompatible W2 native hosts")
        size = STOCK["model_bytes"] if arm == "B" else sum(p.size for p in challenger.ARMS[name].files)
        for label, path in COHORTS.items():
            rows = read_jsonl(path)
            header, data = observations(arm, path, folder / label, decoder)
            if label == "common":
                models[arm] = {k: header[k] for k in ("backend", "model_id", "model_revision", "model_file")}
                models[arm].update(model_sha256=header.get("model_sha256", STOCK["model_sha256"]),
                                   runtime=header.get("runtime"), bytes=size)
                models[arm]["common_spelling"] = spelling_diagnostic(rows, data, decoder)
            elif header.get("runtime") != models[arm]["runtime"]:
                raise ValueError(f"{arm}: changed runtime")
            if arm == "B":
                baseline[label] = data[0][:2]
            b_raw, b_final = baseline[label]
            for i, (raw, final, cost) in enumerate(data):
                key = arm + ("+O" if i else "")
                metrics = arms.setdefault(key, {})
                if label == "general":
                    metrics[label] = {
                        "raw": general(rows, raw), "final": general(rows, final),
                        "new_raw_deletions": new_deletions(rows, b_raw, raw),
                        "new_final_deletions": new_deletions(rows, b_final, final),
                        "changed_from_factory": changed(data[0][1], final),
                        "raw_changes_from_factory": changed(data[0][0], raw),
                        "unsupported": sum(unsupported(r.get("formatted_reference") or r["reference"], x, y)
                                           for r, x, y in zip(rows, data[0][1], final, strict=True)),
                    }
                elif label == "noise":
                    metrics[label] = {
                        "nonblank": sum(bool(t.strip()) for t in final),
                        "new": sum(bool(y.strip()) and not x.strip() for x, y in zip(b_final, final, strict=True)),
                        "new_raw": sum(bool(y.strip()) and not x.strip() for x, y in zip(b_raw, raw, strict=True)),
                    }
                else:
                    metrics[label] = counts(rows, b_final, final)
                    metrics[label]["raw"] = counts(rows, b_raw, raw)
                    metrics[label]["changes_from_factory"] = changed(data[0][1], final)
                    if label == "common":
                        metrics["warm_ms"] = percentiles(cost[1:])
                        metrics["bytes"] = size + (frozen["table"]["bytes"] if i else 0)
                    if label == "news":
                        hits = targets(rows, final)
                        named = {(r["id"], t) for r in rows
                                 for t, k in zip(r["target_terms"], r["target_categories"], strict=True)
                                 if k != "technical"}
                        metrics[label]["named_hits"] = len(hits & named)
                        metrics[label]["named_targets"] = len(named)
        if arm != "B":
            models[arm]["raw_gate"] = paired_gate(run / "B/general.raw.jsonl", folder / "general.raw.jsonl",
                                                  "raw_transcript", manifest=COHORTS["general"])
        models[arm]["outputs"] = {p.name: digest(p) for p in sorted(folder.glob("*.jsonl"))}
    for label, metrics in arms.items():
        if label != "B":
            metrics["decision"] = decision(arms["B"], metrics)
            if label[0] != "B":
                metrics["decision"]["paired_raw_model_gate"] = models[label[0]]["raw_gate"]["decision"]
    provenance = json.loads(FORMS.with_name("provenance.json").read_bytes())
    if provenance["forms"]["sha256"] != frozen["forms_sha256"]:
        raise ValueError("W2 prior was built with different source data")
    return {
        "protocol": "research/prereg/agentbench-w2.md", "shipping_model_changed": False,
        "inputs": frozen, "models": models, "arms": arms, "host": machine,
        "public_documentation": {k: provenance[k] for k in ("corpus", "forms", "builder_sha256")},
        "common_selection": json.loads((ROOT / "provenance.json").read_bytes())["technical"],
        "baseline_miss_limits": {f"{k}x": arms["B"]["common"]["misses"] // k for k in (2, 3, 5, 10)},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["freeze", *MODELS, "score"])
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.stage == "freeze":
        freeze(args.run)
    elif args.stage == "score":
        if not args.output:
            parser.error("score requires --output")
        write(args.output, score(args.run))
    else:
        measure(args.run, args.stage)
