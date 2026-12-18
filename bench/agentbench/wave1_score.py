"""Score the frozen W1 first-use comparison. No scoring output feeds retrieval or training."""

import argparse
import difflib
import hashlib
import json
from pathlib import Path

from analyze import STOCK, digest, general, incumbent, paired_gate, targets
from challenger import ARMS
from native import FACTORY
from score import read_pipeline, score_rows
from train import CHECKPOINT_SHA256, IBM_REVISION
from upper import TENSORS
from wave1 import CATALOG, ORDINARY, RIVALS, SETS, K, index, inputs, load_seed, write

from voiceour_bench.metrics import percentiles
from voiceour_bench.paired_gate import _candidate_deletion_hazards
from voiceour_bench.report import read_jsonl


def changed(a, b):
    return sum(x != y for x, y in zip(a, b, strict=True))


def unsupported(reference: str, original: str, candidate: str) -> bool:
    """Flag deletion or replacement without the exact new surface in the reference, including case."""
    if original == candidate:
        return False
    def normalized(text):
        return [word.strip(".,!?;:\"“”()") for word in text.split()]

    def coverage(words):
        alignment = difflib.SequenceMatcher(None, normalized(reference), words, autojunk=False)
        blocks = alignment.get_matching_blocks()
        return ({i for a, _, n in blocks for i in range(a, a + n)},
                {i for _, b, n in blocks for i in range(b, b + n)})

    before, after = normalized(original), normalized(candidate)
    old_matches, _ = coverage(before)
    new_matches, supported = coverage(after)
    if old_matches - new_matches:
        return True
    edits = difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
    return any(kind == "delete" or any(i not in supported for i in range(start, end))
               for kind, _, _, start, end in edits if kind != "equal")


def check_replay(folder, name, model_hash, frozen, matcher):
    """Pair every measured response with its own audio, retrieved list, and pre-retrieval text."""
    path = SETS[name]
    seed = load_seed(folder / f"{name}.seed.jsonl", path, model_hash)
    queries = folder / f"{name}.lists.jsonl"
    meta, *data = read_jsonl(folder / f"{name}.scored.jsonl")
    for key, expected in {
        "type": "granite_shortlist_meta", "model_sha256": model_hash, "shortlist_sha256": digest(queries),
        "glossary_sha256": digest(FACTORY), "manifest_sha256": frozen["manifest_sha256"],
        "audio_manifest_sha256": frozen["audio_manifest_sha256"],
    }.items():
        if meta[key] != expected:
            raise ValueError(f"{name}: invalid replay pin {key}")
    for before, query, after in zip(seed, read_jsonl(queries), data, strict=True):
        if not (before["id"] == query["id"] == after["id"] and before["raw_text"] == after["raw"]
                and before["factory"] == after["factory"]
                and hashlib.sha256(after["raw"].encode()).hexdigest() == query["raw_sha256"]):
            raise ValueError(f"{name}: replay changed the control for {before['id']}")
        if (len(query["terms"]) > K or len(set(query["terms"])) != len(query["terms"])
                or query["terms"] != (matcher.query(after["raw"], k=K) if after["raw"] else [])
                or not set(after["candidates"]).issubset(query["terms"])
                or any(after[key] < 0 for key in ("decodeUS", "factoryUS", "retrievedUS")) or query["query_us"] < 0
                or (not query["terms"] and after["retrieved"] != after["factory"])):
            raise ValueError(f"{name}: unverified retrieval for {before['id']}")
        after["terms"], after["query_us"] = query["terms"], query["query_us"]
    return data


def counts(rows, base, candidate):
    before, after = targets(rows, base), targets(rows, candidate)
    bad = targets(rows, candidate, "forbidden_terms") - targets(rows, base, "forbidden_terms")
    report = score_rows(rows, candidate)
    scores = report["totals"]
    return {
        "hits": len(after), "misses": scores["targets"]["misses"], "miss_types": scores["targets"]["misses_by_kind"],
        "fixed": len(after - before), "lost": len(before - after), "new_forbidden": len(bad),
        "forbidden": sum(v["hits"] for v in scores["forbidden"].values()),
        **({"forbidden_by_role": scores["forbidden"]} if any(r["forbidden_terms"] for r in rows) else {}),
        **({"by_split": {s: v["targets"] for s, v in report["by_split"].items()}}
           if len(report["by_split"]) > 1 else {}),
        "positive_rows": scores["positive_rows"],
        "all_targets_correct_rows": scores["all_targets_correct_rows"], "uwer": scores["wer"]["uwer"],
        "changed_rows": changed(base, candidate),
    }


def steps(rows, data, known):
    eligible = {(r["id"], t) for r in rows for t in r["target_terms"]}
    misses = eligible - targets(rows, [r["factory"] for r in data])
    found = {(r["id"], t) for r in data for t in r["terms"]}
    spotted = {(r["id"], t) for r in data for t in r["candidates"]}
    return {
        "base_misses": len(misses), "catalogue": sum(t in known for _, t in misses),
        "all_catalogue": sum(t in known for _, t in eligible), "all_top16": len(eligible & found),
        "top16": len(misses & found), "renderable_spot": len(misses & spotted),
        "recovered": len(misses & targets(rows, [r["retrieved"] for r in data])),
    }


def timing(data, lookup):
    warm = data[1:]
    stage = [r["retrievedUS"] + r["query_us"] if lookup else r["factoryUS"] for r in warm]
    return {
        "total_ms": percentiles((r["decodeUS"] + s) / 1000 for r, s in zip(warm, stage, strict=True)),
        "text_and_search_ms": percentiles(s / 1000 for s in stage),
        "decode_ms": percentiles(r["decodeUS"] / 1000 for r in warm),
        "lookup_ms": percentiles(r["query_us"] / 1000 for r in warm) if lookup else None,
    }


def new_deletions(rows, base, candidate):
    return sum(bool(_candidate_deletion_hazards(r["id"], r["reference"], x, y))
               for r, x, y in zip(rows, base, candidate, strict=True) if x != y)


def decision(baseline, candidate):
    misses, left = baseline["fresh"]["misses"], candidate["fresh"]["misses"]
    maximum = min(50, 2 * baseline["timing"]["total_ms"]["p95"])
    p95 = candidate["timing"]["total_ms"]["p95"]
    passed = {
        "quarter_fewer_misses": bool(misses) and 4 * left <= 3 * misses,
        "no_new_forbidden": not any(candidate[k]["new_forbidden"] for k in SETS if k not in ("general", "noise")),
        "no_new_noise": not candidate["new_noise"],
        "no_new_deletion": not candidate["new_deletions"] and not candidate["raw_gate"]["new_multiword_deletions"],
        "no_syntax_loss": not candidate["syntax"]["lost"],
        "no_unsupported_general_change_from_retrieval": not candidate["unsupported"],
        "general_wer": all(candidate[k] - baseline[k] <= 0.0035 for k in ("macro_raw", "macro_final")),
        "latency": p95 <= maximum and (p95 <= 1.1 * baseline["timing"]["total_ms"]["p95"] or 2 * left <= misses),
        "size": candidate["model_and_terms_bytes"] <= 1_000_000_000,
    }
    return {"merits_replication": all(passed.values()), "gates": passed,
            "point_factors_met": [k for k in (2, 3, 5, 10) if misses and left * k <= misses]}


def syntax_trial(data):
    from syntax import render

    rows = read_jsonl(SETS["syntax"])
    raw = [r["raw"] for r in data["syntax"]]
    factory = [r["factory"] for r in data["syntax"]]
    parsed = [render(text) for text in raw]
    general_changes = sum(render(r["raw"]) != r["raw"] for r in data["general"])
    scores = counts(rows, factory, parsed)
    baseline = counts(rows, factory, factory)["misses"]
    by_kind = {}
    for kind in sorted({r["pair_id"].split("-")[0] for r in rows}):
        indices = [i for i, r in enumerate(rows) if r["pair_id"].startswith(kind + "-")]
        by_kind[kind] = {
            stage: len(targets([rows[i] for i in indices], [texts[i] for i in indices]))
            for stage, texts in (("raw", raw), ("factory", factory), ("parsed", parsed))
        }
    return {
        "hits_by_kind": by_kind, "parser_sha256": digest(Path(__file__).with_name("syntax.py")),
        "raw": counts(rows, raw, raw), "parsed_vs_factory": scores, "general_edits": general_changes,
        "merits_replication": bool(baseline and scores["misses"] * 4 <= baseline * 3 and not scores["lost"]
                                   and not scores["new_forbidden"] and not general_changes),
    }


def raw_gate(run, folder):
    paths = []
    for current in (run / "base-run", folder):
        meta, *items = read_jsonl(current / "general.scored.jsonl")
        out = current / "paired.json"
        out.write_text(json.dumps({"meta": {**meta, "mode": "granite-shortlist"},
                                   "rows": [{"id": r["id"], "raw": r["raw"]} for r in items]}))
        paths.append(out)
    return paired_gate(*paths, "raw", manifest=SETS["general"])


def training(model, frozen):
    directory = model.parent
    result = json.loads((directory / "record.json").read_bytes())
    manifests = result["manifests"]
    held = {frozen[key]["manifest_sha256"] for key in SETS if key != "speakers"}
    # The independent speaker proxy was acquired separately. inputs() checks all audio identities
    # including that proxy, in addition to the trainer's own exclusion check on these six sets.
    if ({m["sha256"] for m in manifests["held_out"]} != held
            or any(manifests[key]["sha256"] != frozen[key]["manifest_sha256"] for key in ("technical", "replay"))):
        raise ValueError("the training record is from different partitions")
    if (result["checkpoint"]["revision"] != IBM_REVISION or result["checkpoint"]["sha256"] != CHECKPOINT_SHA256
            or result["candidate_gguf"]["sha256"] != digest(model)
            or result["base_gguf"]["sha256"] != STOCK["model_sha256"]
            or model.stat().st_size != STOCK["model_bytes"]
            or result["script_sha256"] != digest(Path(__file__).with_name("upper.py"))
            or result["weights"]["sha256"] != digest(directory / "upper.safetensors")
            or set(result["settings"]["trained"]) != TENSORS.keys() or set(result["drift"]) != set(TENSORS.values())):
        raise ValueError("the exported model differs from the frozen recipe")
    return {
        **{k: result[k] for k in ("checkpoint", "settings", "rows", "loss", "drift", "environment", "script_sha256",
                                  "seconds", "split_forward_max_abs_difference", "cache_bytes")},
        "trained_weights_sha256": result["weights"]["sha256"], "record_sha256": digest(directory / "record.json"),
        "candidate_sha256": result["candidate_gguf"]["sha256"],
    }


def summarize(run, model):
    frozen = json.loads((run / "inputs.json").read_bytes())
    if frozen != inputs():
        raise ValueError("different manifest or audio pins")
    matcher, _ = index()
    known = set(matcher.terms)
    tables, sources, grids = {}, {}, {}
    for label, model_hash in (("B", STOCK["model_sha256"]), ("U", digest(model))):
        folder = run / ("base-run" if label == "B" else "upper-run")
        info = json.loads((folder / "index.json").read_bytes())
        if (info["model_sha256"] != model_hash or info["terms_sha256"] != digest(CATALOG)
                or info["ordinary_sha256"] != digest(ORDINARY) or info["terms"] != len(known)
                or info["query_source_sha256"] != digest(Path(__file__).with_name("phones.py"))):
            raise ValueError(f"{label}: incompatible index or model")
        if label == "U" and sources["B"]["index"]["host"] != info["host"]:
            raise ValueError("unmatched binaries or machine for upper-block evaluation")
        if info["source_bytes"] != CATALOG.stat().st_size:
            raise ValueError(f"{label}: incompatible index or model")
        sources[label] = {"index": info, "files": {p.name: digest(p) for p in sorted(folder.glob("*.jsonl"))}}
        data = {n: check_replay(folder, n, model_hash, frozen[n], matcher) for n in SETS}
        grids[label] = data
        if label == "B":
            for name, path in SETS.items():
                _, output, _ = incumbent(path, folder / f"{name}.production.jsonl", "final_text")
                if output != [r["factory"] for r in data[name]]:
                    raise ValueError(f"{name}: different stock decisions")
                if name in ("general", "fresh"):
                    _, output, _ = incumbent(path, folder / f"{name}.raw.jsonl")
                    if output != [r["raw"] for r in data[name]]:
                        raise ValueError(f"{name}: different stock raw output")
        for name in ("fresh", "transfer", "speakers"):
            sources[label][name] = steps(read_jsonl(SETS[name]), data[name], known)
        speech = read_jsonl(SETS["general"])
        raw = general(speech, [r["raw"] for r in data["general"]])
        gate = raw_gate(run, folder) if label == "U" else {"new_multiword_deletions": 0}
        for variant, field in ((label, "factory"), ("C" if label == "B" else "U+C", "retrieved")):
            stats = tables[variant] = {"timing": timing(data["fresh"], field == "retrieved"),
                                       "macro_raw": raw["macro_uwer"], "raw_gate": gate}
            stats["model_and_terms_bytes"] = (STOCK["model_bytes"] if label == "B" else model.stat().st_size)
            if field == "retrieved":
                stats["model_and_terms_bytes"] += info["source_bytes"]
            for name, path in SETS.items():
                rows = read_jsonl(path)
                base = [r["factory"] for r in grids["B"][name]]
                texts = [r[field] for r in data[name]]
                if name == "general":
                    stats["macro_final"] = general(rows, texts)["macro_uwer"]
                    stats["new_deletions"] = new_deletions(rows, base, texts)
                    stats["unsupported"] = sum(
                        unsupported(r.get("formatted_reference") or r["reference"], a["factory"], b)
                        for r, a, b in zip(rows, data[name], texts, strict=True))
                    stats["general_lookup_edits"] = changed([a["factory"] for a in data[name]], texts)
                    stats["general_changed"] = changed(base, texts)
                elif name == "noise":
                    stats["new_noise"] = sum(bool(t.strip()) and not b.strip()
                                             for b, t in zip(base, texts, strict=True))
                else:
                    stats[name] = counts(rows, base, texts)
            if variant != "B":
                stats["decision"] = decision(tables["B"], stats)
    context = {}
    primary = read_jsonl(SETS["fresh"])
    exact = {(r["id"], term) for r in primary for term in r["target_terms"]}
    union = set()
    for data in grids.values():
        for field in ("raw", "factory", "retrieved"):
            union.update(targets(primary, [r[field] for r in data["fresh"]]))
    missed = exact - targets(primary, [r["factory"] for r in grids["B"]["fresh"]])
    all_names = set(CATALOG.read_text().splitlines())
    folded = {name.casefold() for name in all_names}
    for arm in RIVALS:
        pins = ARMS[arm]
        results = {}
        for name in ("fresh", "transfer", "speakers", "general"):
            path = run / f"{arm}.{name}.jsonl"
            rows, texts, meta = read_pipeline(SETS[name], path)
            if (meta["backend"] != arm or meta["model_revision"] != pins.revision or meta["model_id"] != pins.repo
                    or meta["model_file"] != pins.files[0].name
                    or meta["model_sha256"] != {p.name: p.sha256 for p in pins.files}):
                raise ValueError(f"{arm}: wrong model")
            results[name] = general(rows, texts) if name == "general" else counts(
                rows, [r["raw"] for r in grids["B"][name]], texts)
            results[name]["output_sha256"] = digest(path)
            if name == "fresh":
                union.update(targets(rows, texts))
                results["runtime"] = meta["runtime"]
                results["warm_ms"] = percentiles(r["timings_ms"]["asr"] for r in read_jsonl(path)[2:])
                results["model"] = {k: meta[k] for k in ("model_id", "model_revision", "model_file", "model_sha256")}
            elif meta["runtime"] != results["runtime"]:
                raise ValueError(f"{arm}: different runtimes")
        results["gate"] = paired_gate(run / "base-run/general.raw.jsonl", run / f"{arm}.general.jsonl",
                                      "raw_transcript", manifest=SETS["general"])
        context[arm] = results
    for label in ("B", "U"):
        context[label] = {name: counts(read_jsonl(SETS[name]), [r["raw"] for r in grids["B"][name]],
                                       [r["raw"] for r in grids[label][name]])
                          for name in ("fresh", "transfer", "speakers")}
        context[label]["general"] = general(read_jsonl(SETS["general"]), [r["raw"] for r in grids[label]["general"]])
        context[label]["warm_ms"] = tables[label]["timing"]["decode_ms"]
    return {
        "training": training(model, frozen), "factory_sha256": digest(FACTORY),
        "baseline_miss_limits": {f"{k}x": tables["B"]["fresh"]["misses"] // k for k in (2, 3, 5, 10)},
        "scope": "Development screen. Transfer shares labels with technical training. No population inference.",
        "protocol": "research/prereg/agentbench-w1.md", "shipping_model_changed": False,
        "inputs": frozen, "sources": sources, "first_use": tables, "raw": context,
        "posthoc_fresh_ceiling_not_an_arm": {
            "exact_opportunities": len(exact), "union_hits_raw_and_delivered": len(union),
            "no_arm_emitted_target": len(exact - union),
            "baseline_misses_present_before_filter": sum(t in all_names for _, t in missed),
            "baseline_misses_present_before_filter_ignore_case": sum(t.casefold() in folded for _, t in missed),
        },
        "syntax_trial": syntax_trial(grids["B"]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    record = summarize(args.run, args.run / "upper/candidate.gguf")
    write(args.output, record)
    for arm, metrics in record["first_use"].items():
        print(arm, metrics["fresh"], metrics.get("decision"))
