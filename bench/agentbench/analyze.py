"""Rebuild the aggregate AgentBench H0 record from complete, pinned local outputs."""

import argparse
import hashlib
import json
import platform
import subprocess
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import numpy as np
from agent_requests import MANIFEST_SHA256 as REQUESTS_SHA256
from challenger import ARMS
from native import BENCH, COHORTS, DATA, FACTORY, LABELLED
from score import endpoint, read_pipeline, score_rows, term_matches
from structured import PINS, REVISION, predictions, published
from tech import MANIFEST_SHA256
from train import ctc_min_frames

from voiceour_bench.metrics import percentiles, uwer
from voiceour_bench.paired_gate import GateConfig, _audio_manifest_sha256, evaluate_files
from voiceour_bench.report import read_jsonl

STOCK = json.loads(
    (Path(__file__).resolve().parents[2] / "benchmarks/results/20261212-larger-recognizer-screen.json").read_bytes()
)["arms"][0]


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def identity(path: Path) -> dict:
    rows = read_jsonl(path)
    return {
        "manifest_sha256": digest(path),
        "audio_manifest_sha256": _audio_manifest_sha256(rows, str(path)),
        "rows": len(rows),
        "speakers": len({r["speaker_id"] for r in rows}) if all("speaker_id" in r for r in rows) else None,
        "seconds": round(sum(r["audio_s"] for r in rows), 3),
        **({"voices": sorted({r["voice"] for r in rows})} if path == COHORTS["controls"] else {}),
    }


def spots(run: Path, label: str, cohort: str, model_hash: str, glossary: Path = FACTORY) -> tuple[dict, list[dict]]:
    meta, *observations = read_jsonl(run / f"{label}.jsonl")
    path = COHORTS[cohort]
    if (meta["type"] != "granite_spot_meta" or meta["manifest_sha256"] != digest(path)
            or meta["model_sha256"] != model_hash or meta["glossary_sha256"] != digest(glossary)):
        raise ValueError(f"{label}: model, manifest or glossary mismatch")
    ids = [row["id"] for row in read_jsonl(path)]
    if len(set(ids)) != len(ids) or [r["id"] for r in observations] != ids:
        raise ValueError(f"{label}: incomplete, duplicate or reordered rows")
    return meta, observations


def rendered(row: dict, point: int) -> str:
    choices = [f["text"] for f in row["finals"] if point in f["points"]]
    if len(choices) > 1:
        raise ValueError(f"ambiguous operating point for {row['id']}")
    return choices[0] if choices else row["m0_final"]


def targets(rows: list[dict], texts: list[str], key: str = "target_terms") -> set[tuple[str, str]]:
    return {(r["id"], t) for r, text in zip(rows, texts, strict=True) for t in r[key] if term_matches(text, t)}


def probe(run: Path, base_hash: str, mid_hash: str, raw: list[str]) -> dict:
    rows = read_jsonl(COHORTS["dev"])
    marks = {(r["id"], term) for r in rows for term in r["target_terms"]}
    glossary = run / "oracle.json"
    if json.loads(glossary.read_bytes()) != [{"term": t} for t in sorted({t for _, t in marks})]:
        raise ValueError("different diagnostic vocabulary")
    meta, last = spots(run, "final.oracle", "dev", base_hash, glossary)
    mid_meta, middle = spots(run, "mid.oracle", "dev", mid_hash, glossary)
    if [r["raw_text"] for r in last] != raw or meta["patterns"] != mid_meta["patterns"]:
        raise ValueError("oracle changed greedy output or tokenizer patterns differ")
    pressure = []
    for r, a, b, tok in zip(rows, last, middle, read_jsonl(run / "tokens.jsonl"), strict=True):
        if a["frames"] != b["frames"] or tok["id"] != r["id"] or tok["text"] != r["reference"]:
            raise ValueError(f"unpaired frame budget: {r['id']}")
        pressure.append(ctc_min_frames(tok["ids"]) / a["frames"])
    final_hits = targets(rows, raw)
    mid_hits = targets(rows, [r["raw_text"] for r in middle])
    misses = marks - final_hits

    def candidates(observations):
        return {(r["id"], s["canonical"]) for r in observations for s in r["spots"]}

    final_spots, mid_spots = candidates(last), candidates(middle)
    added = misses & (mid_spots - final_spots)
    return {
        "mid_model_sha256": mid_hash, "oracle_glossary_sha256": digest(glossary),
        "greedy_both": len(final_hits & mid_hits), "greedy_final_only": len(final_hits - mid_hits),
        "greedy_middle_only": len(mid_hits - final_hits), "greedy_neither": len(misses - mid_hits),
        "final_misses": len(misses), "spotter_eligible_misses": sum(t in meta["targets"] for _, t in misses),
        "oracle_final_candidates_on_misses": len(misses & final_spots),
        "oracle_additional_mid_candidates": len(added),
        "oracle_additional_mid_renderable": len(added & {
            (r["id"], s["canonical"]) for r in middle for s in r["spots"] if s.get("first_word") is not None
        }),
        "pursue_intermediate_selector": bool(misses) and 10 * len(added) >= len(misses),
        "min_frames_over_available": {**percentiles(pressure), "max": max(pressure)},
        "unalignable_references": sum(p > 1 for p in pressure),
    }


def speaker_interval(rows: list[dict], raw: list[str], external: list[str]) -> list[float]:
    """Descriptive 95% paired percentile interval on these speakers, not a population test."""
    counts = defaultdict(Counter)
    for row, left, right in zip(rows, raw, external, strict=True):
        counts[row["speaker_id"]]["n"] += len(row["target_terms"])
        for term in row["target_terms"]:
            counts[row["speaker_id"]]["delta"] += int(term_matches(right, term)) - int(term_matches(left, term))
    pairs = np.array([(c["delta"], c["n"]) for c in counts.values()])
    draws = np.random.default_rng(20261218).integers(len(pairs), size=(10_000, len(pairs)))
    differences, totals = pairs[draws].sum(axis=1).T
    return np.quantile(differences / totals, [0.025, 0.975]).tolist()


def technical(run: Path) -> dict:
    rows, raw, _ = incumbent(COHORTS["technical"], run / "technical.pipeline.jsonl")
    ids = [r["id"] for r in rows]
    if len(rows) != 55 or sum(len(r["target_terms"]) for r in rows) != 260:
        raise ValueError("incomplete VoiceCodeBench technical split")
    items = [item for item in read_jsonl(published("metadata.jsonl")) if item["domain"] == "technical_it_dev"]
    for r, item in zip(rows, items, strict=True):
        if (r["id"] != item["audio_id"] or r["speaker_id"] != item["speaker"]["id"]
                or r["reference"] != item["transcripts"]["canonical"]
                or r["target_terms"] != [e["canonical"] for e in item["entities"]]
                or r["target_types"] != [e["type"] for e in item["entities"]]):
            raise ValueError(f"{r['id']}: not the published technical annotation")

    def literal(texts):
        totals, hits, spoken = Counter(), Counter(), Counter()
        for item, text in zip(items, texts, strict=True):
            folded = text.casefold()
            for entity in item["entities"]:
                kind = entity["type"]
                totals[kind] += 1
                hit = term_matches(text, entity["canonical"])
                hits[kind] += hit
                if not hit and term_matches(folded, entity["acoustic"].casefold()):
                    spoken[kind] += 1
        stats = score_rows(rows, texts)["totals"]
        return {
            "targets": stats["targets"], "perfect_rows": stats["all_targets_correct_rows"],
            "misses_containing_spoken_form_casefolded": sum(spoken.values()),
            "by_type": {k: {"hits": hits[k], "total": n, "spoken_only": spoken[k]} for k, n in sorted(totals.items())},
        }

    providers = {}
    for filename, pin in PINS.items():
        if filename.endswith(".json"):
            meta, texts = predictions(filename, ids)
            providers[filename] = {
                **meta, "source_sha256": pin, **literal(texts),
                "speaker_interval_hit_rate_minus_local": speaker_interval(rows, raw, texts),
            }
    return {"revision": REVISION, "local_raw": literal(raw), "published_raw_by_audio_id": providers}


def no_speech(rows: list[dict], texts: list[str]) -> set[str]:
    return {r["id"] for r, text in zip(rows, texts, strict=True) if any(c.isalnum() for c in text)}


def general(rows: list[dict], texts: list[str]) -> dict:
    groups = defaultdict(list)
    for r, text in zip(rows, texts, strict=True):
        groups[r["split"]].append((r["reference"], text))
    scores = {k: uwer(*zip(*pairs, strict=True)) for k, pairs in groups.items()}
    return {"macro_uwer": mean(scores.values()), "split_uwer": scores}


def paired_gate(incumbent: Path, candidate: Path, field: str, *, manifest: Path = COHORTS["general"]) -> dict:
    config = GateConfig(
        cluster_fields=("gate_cluster",), stratum_fields=("split",),
        incumbent_text_field=field, candidate_text_field=field,
    )
    gate = evaluate_files(manifest, incumbent, candidate, config=config)
    return {
        "clusters": gate["counts"]["clusters"],
        "decision": gate["decision"]["status"],
        "reasons": [reason["code"] for reason in gate["decision"]["reasons"]],
        "pooled_uwer_delta": gate["accuracy"]["delta_candidate_minus_incumbent"],
        "new_multiword_deletions": len(gate["diagnostics"]["deletion_hazards"]),
    }


def general_gate(run: Path, rows: list[dict]) -> dict:
    # Both files come from the same native granite-spot mode. The digest of the complete
    # manifest and the exact row sequence have already been checked by spots().
    path = COHORTS["general"]
    reports = []
    for arm in ("stock", "fit"):
        meta, *observations = read_jsonl(run / f"general.{arm}.jsonl")
        report = run / f"general.{arm}.gate.json"
        report.write_text(json.dumps({
            "meta": {"mode": "granite-spot", "manifest_sha256": meta["manifest_sha256"],
                     "audio_manifest_sha256": _audio_manifest_sha256(rows, str(path)),
                     "model_sha256": meta["model_sha256"]},
            "rows": [{"id": r["id"], "raw_text": r["raw_text"]} for r in observations],
        }))
        reports.append(report)
    return paired_gate(*reports, field="raw_text")


def incumbent(path: Path, result: Path, field: str = "raw_transcript") -> tuple[list[dict], list[str], dict]:
    rows, texts, meta = read_pipeline(path, result, field)
    keys = ("model_id", "model_revision", "model_file")
    if meta["backend"] != "granite" or any(meta.get(k) != STOCK[k] for k in keys):
        raise ValueError(f"{result}: not the frozen production recognizer")
    if field == "final_text" and endpoint(field, meta) != "first_use":
        raise ValueError(f"{result}: unexpected first-use glossary")
    return rows, texts, meta


def compare(run: Path, base_hash: str, fit_hash: str) -> tuple[dict, list[str]]:
    groups, new_noise, new_false = {}, set(), set()
    for cohort in (*LABELLED, "general", "noise"):
        path = COHORTS[cohort]
        rows, raw, _ = incumbent(path, run / f"{cohort}.pipeline.jsonl")
        labelled = cohort in LABELLED
        if labelled:
            _, delivered, _ = incumbent(path, run / f"{cohort}.factory.jsonl", "final_text")
        arms = groups[cohort] = {}
        if labelled:
            arms["warm_sidecar_ms"] = percentiles(
                r["timings_ms"]["asr"] for r in read_jsonl(run / f"{cohort}.pipeline.jsonl")[2:]
            )
        for arm, model_hash in (("stock", base_hash), ("fit", fit_hash)):
            meta, data = spots(run, f"{cohort}.{arm}", cohort, model_hash)
            texts = [r["raw_text"] for r in data]
            if arm == "stock" and raw != texts:
                raise ValueError(f"{cohort}: in-process/sidecar raw mismatch")
            result = arms[arm] = {"warm_decode_ms": percentiles(r["decode_ms"] for r in data[1:])}
            if labelled:
                point = meta["grid"].index([6, 1.5, 1])
                final = [rendered(r, point) for r in data]
                if arm == "stock" and final != delivered:
                    raise ValueError(f"{cohort}: first-use replay differs from production")
                result["raw"] = score_rows(rows, texts)["totals"]
                result["first_use"] = score_rows(rows, final)["totals"]
            elif cohort == "noise":
                result["with_text"] = sorted(no_speech(rows, texts))
            else:
                result.update(general(rows, texts))
        if labelled:
            before, after = targets(rows, delivered), targets(rows, final)
            arms["term_changes"] = {"fixed": len(after - before), "lost": len(before - after)}
            if cohort == "controls":
                new_false |= targets(rows, final, "forbidden_terms") - targets(rows, delivered, "forbidden_terms")
            if cohort == "dev":
                dev_raw = raw
        elif cohort == "noise":
            new_noise = set(arms["fit"]["with_text"]) - set(arms["stock"]["with_text"])
        else:
            arms["paired_gate"] = general_gate(run, rows)
    misses = [groups["dev"][arm]["first_use"]["targets"]["misses"] for arm in ("stock", "fit")]
    delta = groups["general"]["fit"]["macro_uwer"] - groups["general"]["stock"]["macro_uwer"]
    passed = misses[0] > 0 and 4 * misses[1] <= 3 * misses[0] and not new_false and not new_noise and delta <= 0.0035
    groups["screen"] = {"advance": passed, "new_forbidden_hits": len(new_false), "new_noise_rows": len(new_noise),
                        "macro_uwer_change": delta, "first_use_misses_stock_fit": misses}
    return groups, dev_raw


def technical_source() -> dict:
    if digest(COHORTS["requests"]) != REQUESTS_SHA256:
        raise ValueError("the supplemental agent request sample differs from the freeze")
    provenance = json.loads((DATA / "tech/provenance.json").read_bytes())
    if provenance["selection"]["manifest_sha256"] != MANIFEST_SHA256 or any(
        digest(DATA / f"tech/{split}.jsonl") != pin for split, pin in MANIFEST_SHA256.items()
    ):
        raise ValueError("the technical pilot does not match the frozen selection")
    train, dev = (read_jsonl(DATA / f"tech/{split}.jsonl") for split in ("train", "dev"))
    for key in ("id", "audio_sha256", "reference"):
        if {r[key] for r in train} & {r[key] for r in dev}:
            raise ValueError(f"shared {key} across train and evaluation")
    labels = [{t.casefold() for row in rows for t in row["target_terms"]} for rows in (train, dev)]
    if labels[0] & labels[1]:
        raise ValueError("training and evaluation labels overlap")
    return {"source": provenance["source"], "counts": provenance["counts"]}


def training(model: Path, base_hash: str, fit_hash: str) -> dict:
    directory = model.parent
    log = directory / "fit.json"
    fit = json.loads(log.read_bytes())
    export = json.loads((directory / "export.json").read_bytes())
    if not (
        export["gguf"]["sha256"] == fit_hash
        and export["base_gguf"]["sha256"] == base_hash
        and export["fit"]["sha256"] == digest(log)
        and export["head"]["sha256"] == fit["head"]["sha256"] == digest(directory / "head.safetensors")
        and fit["manifest"]["sha256"] == digest(DATA / "tech/train.jsonl")
        and {m["sha256"] for m in fit["held_out_manifests"]} == {digest(p) for p in COHORTS.values()}
    ):
        raise ValueError("the candidate does not match the recorded training inputs and export")
    return {
        "sha256": fit_hash, "bytes": model.stat().st_size,
        "head_sha256": fit["head"]["sha256"], "fit_sha256": digest(log),
        "training_script_sha256": fit["script_sha256"],
        **{k: fit[k] for k in ("checkpoint", "environment", "settings", "rows", "epochs", "train_nll_per_token")},
        **{k: export[k] for k in ("replaced_tensors", "changed_rows", "changed_q8_0_blocks", "changed_bias_entries")},
    }


def host() -> dict:
    # Score on the measurement host, before rebuilding either native product.
    hardware = subprocess.check_output(
        ["sysctl", "-n", "hw.model", "machdep.cpu.brand_string", "hw.memsize"], text=True
    ).splitlines()
    return {
        "model": hardware[0], "chip": hardware[1], "memory_bytes": int(hardware[2]),
        "os": platform.mac_ver()[0], "python": platform.python_version(),
        "build": subprocess.check_output(["sw_vers", "-buildVersion"], text=True).strip(),
        "sha256": {p.name: digest(p) for p in (BENCH, BENCH.with_name("voiceour-asr"), Path("bench/uv.lock"))},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--fit", type=Path, required=True)
    parser.add_argument("--middle", type=Path, required=True)
    parser.add_argument("--challengers", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run = args.run
    stock = STOCK
    spelling = json.loads((run / "lexicon.json").read_bytes())
    if any(spelling["inputs"][name] != digest(run / name)
           for name in ("dev.factory.jsonl", "controls.factory.jsonl", "general.stock.jsonl")):
        raise ValueError("stale spelling control")
    fit_hash = digest(args.fit)
    source = technical_source()
    candidate = training(args.fit, stock["model_sha256"], fit_hash)
    paired, raw = compare(run, stock["model_sha256"], fit_hash)
    challengers = {}
    # Upper bound for an oracle that can copy an exact surface from any measured raw
    # hypothesis. It cannot invent spellings or reconstruct a target from fragments.
    dev = read_jsonl(COHORTS["dev"])
    before = targets(dev, raw)
    union = before.copy()
    for arm in ("ribbon-1", "parakeet-tdt-0.6b-v3", "cohere-transcribe-2-nano", "qwen3-asr-1.7b"):
        pins = ARMS[arm]
        path = args.challengers / f"{arm}.dev.jsonl"
        general_path = args.challengers / f"{arm}.general.jsonl"
        agent_path = args.challengers / f"{arm}.requests.jsonl"
        requests, transcripts, request_meta = read_pipeline(COHORTS["requests"], agent_path)
        rows, hypotheses, meta = read_pipeline(COHORTS["dev"], path)
        speech, outputs, general_meta = read_pipeline(COHORTS["general"], general_path)
        for header in (meta, general_meta, request_meta):
            if (header["model_id"] != pins.repo or header["model_revision"] != pins.revision
                    or header["model_sha256"] != {p.name: p.sha256 for p in pins.files}):
                raise ValueError(f"{arm}: unexpected challenger artifact")
        if meta["runtime"] != general_meta["runtime"] or meta["runtime"] != request_meta["runtime"]:
            raise ValueError(f"{arm}: different runtimes")
        after = targets(rows, hypotheses)
        union.update(after)
        times = [r["timings_ms"]["asr"] for r in read_jsonl(path) if r["type"] == "row"]
        challengers[arm] = {
            "raw": score_rows(rows, hypotheses)["totals"], "fixed_vs_raw": len(after - before),
            "lost_vs_raw": len(before - after), "runtime_ms_excluding_first": percentiles(times[1:]),
            "model": {k: meta[k] for k in ("model_id", "model_revision", "model_file", "model_sha256", "runtime")},
            "dev_sha256": digest(path), "general_sha256": digest(general_path),
            "requests_sha256": digest(agent_path),
            "requests_raw": score_rows(requests, transcripts)["totals"],
            "general": general(speech, outputs),
            "paired_gate": paired_gate(run / "general.pipeline.jsonl", general_path, "raw_transcript"),
        }
    evidence = {
        "schema_version": 1, "shipping_model_changed": False, "hardware": host(), "technical_prose": source,
        "protocol": "research/prereg/agentbench-h0.md", "scope": "exploratory; no promotion or population inference",
        "inputs": {name: identity(path) for name, path in {**COHORTS, "train": DATA / "tech/train.jsonl"}.items()},
        "incumbent_sha256": stock["model_sha256"], "factory_sha256": digest(FACTORY),
        "candidate": candidate,
        "raw_surface_union": {
            "systems": 1 + len(challengers),
            "opportunities": sum(len(r["target_terms"]) for r in dev),
            "incumbent_hits": len(before),
            "hits": len(union),
        },
        "native_results_sha256": {p.name: digest(p) for p in sorted(run.glob("*.jsonl"))},
        "supplemental_spelling_control": spelling,
        "granite": paired, "challengers": challengers,
        "probe": probe(run, stock["model_sha256"], digest(args.middle), raw),
        "voice_code_bench_technical_literal_not_ctem": technical(run),
    }
    with args.output.open("x") as handle:
        json.dump(evidence, handle, indent=2, allow_nan=False)
        handle.write("\n")
    print(json.dumps(paired["screen"]))


if __name__ == "__main__":
    main()
