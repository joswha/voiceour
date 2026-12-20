"""W6 confirmation: one frozen recognizer against shipping Granite, natively, on every cohort.

`measure` runs one arm. `score` reads completed files only, writes no row text and refuses to read a
candidate's `sealed` output without `--sealed`. `explore` lists every configuration tried on the way, by
the floating-point greedy text that `full.py decode` wrote into its run folder, and the configurations
that left no such text, by their note; it never reads `sealed`.
"""

import argparse
import hashlib
import json
import tempfile
from collections import Counter
from pathlib import Path
from statistics import mean

import common
import render
import rescore
import search
import vcb
import vcb_score
from analyze import STOCK, digest, host, identity, paired_gate
from native import DATA, FACTORY, invoke
from regression import SCREEN
from score import term_matches
from wave1 import SETS, load_seed, write
from wave1_score import counts

from voiceour_bench.datasets_prep import _write_jsonl
from voiceour_bench.metrics import percentiles, uwer
from voiceour_bench.report import read_jsonl

VCB = {"dev": vcb.ROOT / "dev.jsonl", "sealed": vcb.ROOT / "sealed.jsonl"}
TECHNICAL = {
    "fresh": SETS["fresh"], "common": common.ROOT / "eval.jsonl", "reserve": common.RESERVE,
    "search": search.SAMPLES["technical"], "rescore": rescore.SAMPLES["technical"],
    "transfer": SETS["transfer"], "speakers": SETS["speakers"], "news": DATA / "w2/news/eval.jsonl",
}
CONTROLS = {"controls": SETS["controls"], "syntax": SETS["syntax"]}
COHORTS = {**VCB, "general": SCREEN / "speech.manifest.jsonl", **TECHNICAL, **CONTROLS, "noise": SETS["noise"]}
SHORT = ("fresh", "common", "search", "rescore")  # short dictation: the latency population
SOTA = {"wer_percent": 3.10, "recovered": 1337}  # best published values; `recovered` reads about 25 low


def measure(run: Path, arm: str, model: Path | None, names: list[str]) -> None:
    folder = run / arm
    folder.mkdir(parents=True, exist_ok=True)
    options = ["--model", model] if model else []
    model_hash = digest(model) if model else STOCK["model_sha256"]
    write(folder / f"{names[0]}.host.json", {"model_sha256": model_hash, "host": host(), "cohorts": names})
    for name in names:
        source = COHORTS[name]
        seed = folder / f"{name}.seed.jsonl"
        invoke(source, seed, "granite-spot", "--glossary", FACTORY, *options)
        empty = folder / f"{name}.empty.jsonl"
        _write_jsonl(empty, [
            {"id": r["id"], "raw_sha256": hashlib.sha256(r["raw_text"].encode()).hexdigest(), "terms": []}
            for r in load_seed(seed, source, model_hash)
        ])
        invoke(source, folder / f"{name}.timed.jsonl", "granite-spot", "--shortlists", empty,
               "--glossary", FACTORY, *options)


def load(folder: Path, name: str, model_hash: str) -> list[dict]:
    """The metadata row, then raw and factory text with microsecond timing, bound to the arm's first pass."""
    source = COHORTS[name]
    seed = load_seed(folder / f"{name}.seed.jsonl", source, model_hash)
    meta, *rows = timed = read_jsonl(folder / f"{name}.timed.jsonl")
    pins = {"type": "granite_shortlist_meta", "model_sha256": model_hash, "manifest_sha256": digest(source),
            "glossary_sha256": digest(FACTORY), "shortlist_sha256": digest(folder / f"{name}.empty.jsonl")}
    if any(meta[key] != value for key, value in pins.items()):
        raise ValueError(f"{folder.name}/{name}: wrong model, manifest or glossary")
    for first, row in zip(seed, rows, strict=True):
        if not (first["id"] == row["id"] and first["raw_text"] == row["raw"]
                and first["factory"] == row["factory"] == row["retrieved"]):
            raise ValueError(f"{folder.name}/{name}: the two passes disagree on {row['id']}")
    return timed


def macro(rows: list[dict], texts: list[str]) -> dict:
    """The nine natural corpora; the synthetic split is reported but never averaged."""
    groups = {}
    for row, text in zip(rows, texts, strict=True):
        refs, hyps = groups.setdefault(row["split"], ([], []))
        refs.append(row["reference"])
        hyps.append(text)
    per = {name: uwer(*pair) for name, pair in sorted(groups.items())}
    return {"macro_uwer": mean(v for k, v in per.items() if k != "jargon-tts"), "split_uwer": per}


def gate(base: list[dict], candidate: list[dict], field: str) -> dict:
    with tempfile.TemporaryDirectory() as scratch:
        paths = []
        for arm, (meta, *rows) in (("B", base), ("V", candidate)):
            paths.append(Path(scratch) / f"{arm}.json")
            paths[-1].write_text(json.dumps({"meta": {**meta, "mode": "granite-shortlist"},
                                             "rows": [{"id": r["id"], field: r[field]} for r in rows]}))
        return paired_gate(*paths, field, manifest=COHORTS["general"])


def decide(b: dict, v: dict) -> dict:
    """The W6 gates. `b` and `v` are the two arms' summaries on the same audio.

    The protocol asks of general speech both a macro U-WER at most 0.10 points above B's and that the paired gate
    passes. That gate is a promotion gate: it rejects without a 0.5-point benefit, so shipping Granite against
    itself is rejected and the two clauses cannot hold together for a candidate that is only not worse. `gates`
    keeps the protocol's wording, and decides. `general_not_inferior` is reported beside it and decides nothing:
    the macro tolerance, no new multiword deletion, and no reason to reject but the missed benefit.
    """
    def errors(arm):
        return sum(arm["sealed"]["wer"]["leaderboard"][kind] for kind in ("ins", "del", "sub"))

    def share(arm):
        return arm["sealed"]["recovered"] / arm["sealed"]["entities"]

    gates = {
        "sealed_wer": v["sealed"]["wer"]["leaderboard"]["percent"] <= 5.0 and 10 * errors(v) <= 6 * errors(b),
        "sealed_entities": share(v) >= share(b) + 0.10,
        "general": (v["general"]["raw"]["macro_uwer"] <= b["general"]["raw"]["macro_uwer"] + 0.001
                    and v["general"]["raw_gate"]["decision"] == "pass"
                    and not v["general"]["raw_gate"]["new_multiword_deletions"]),
        "noise": not v["noise"]["new_raw"] and not v["noise"]["new_final"],
        "first_use": all(v["technical"][name]["misses"] <= b["technical"][name]["misses"] for name in TECHNICAL),
        "controls": not any(v["controls"][name]["new_forbidden"] for name in CONTROLS),
        "latency": v["latency_ms"]["p95"] <= min(50.0, 1.1 * b["latency_ms"]["p95"]),
    }
    best = v["all"]["wer"]["leaderboard"]["percent"] < SOTA["wer_percent"] and v["all"]["recovered"] > SOTA["recovered"]
    paired = v["general"]["raw_gate"]
    not_inferior = (v["general"]["raw"]["macro_uwer"] <= b["general"]["raw"]["macro_uwer"] + 0.001
                    and not paired["new_multiword_deletions"]
                    and not set(paired["reasons"]) - {"BENEFIT_POINT_MISS"})
    return {"gates": gates, "merits_native_work": all(gates.values()), "local_state_of_the_art_estimate": best,
            "general_not_inferior": not_inferior}


def summarize(folder: Path, model_hash: str, base: dict | None, sealed: bool) -> tuple[dict, dict]:
    data = {name: load(folder, name, model_hash) for name in COHORTS if sealed or name != "sealed"}
    return summarized(data, model_hash, json.loads((folder / "dev.host.json").read_bytes())["host"], base), data


def summarized(data: dict, model_hash: str, machine: dict, base: dict | None) -> dict:
    """An arm's summary from its loaded rows of every cohort. `base` holds the incumbent's rows: the paired gates,
    the first-use reference and the new non-speech text are read against them. None for the incumbent itself. Rows
    without a native decode time, a research decoder's, leave the latency out."""
    summary = {"model_sha256": model_hash, "host": machine}
    parts = [name for name in VCB if name in data]
    rows = [r for name in parts for r in read_jsonl(VCB[name])]
    heard = [r for name in parts for r in data[name][1:]]
    summary["vcb"] = {field: vcb_score.score_rows(rows, [r[field] for r in heard]) for field in ("raw", "factory")}
    summary["vcb"]["rendered"] = vcb_score.score_rows(rows, [render.render(r["raw"]) for r in heard])
    for name in parts:
        summary[name] = summary["vcb"]["raw"]["by_part"][name]
    summary["all"] = summary["vcb"]["raw"]["overall"]
    general = read_jsonl(COHORTS["general"])
    for name in ("general", "noise"):  # delivered text is the raw text through the W5 renderer
        for row in data[name][1:]:
            row["rendered"] = render.render(row["raw"])
    summary["general"] = {field: macro(general, [r[field] for r in data["general"][1:]])
                          for field in ("raw", "factory", "rendered")}
    noise = data["noise"][1:]
    summary["noise"] = {"nonblank_raw": sum(bool(r["raw"].strip()) for r in noise),
                        "nonblank_final": sum(bool(r["factory"].strip()) for r in noise),
                        "nonblank_rendered": sum(bool(r["rendered"].strip()) for r in noise)}
    summary["technical"], summary["controls"] = {}, {}
    for name in (*TECHNICAL, *CONTROLS):
        cohort = read_jsonl(COHORTS[name])
        texts = [r["factory"] for r in data[name][1:]]
        reference = [r["factory"] for r in base[name][1:]] if base else texts
        summary["controls" if name in CONTROLS else "technical"][name] = {
            **counts(cohort, reference, texts),
            "raw_uwer": uwer([r["reference"] for r in cohort], [r["raw"] for r in data[name][1:]]),
        }
    timed = [r for name in SHORT for r in data[name][2:]]
    if all("decodeUS" in r for r in timed):
        summary["latency_ms"] = percentiles((r["decodeUS"] + r["factoryUS"]) / 1000 for r in timed)
    if base:
        summary["general"]["raw_gate"] = gate(base["general"], data["general"], "raw")
        summary["general"]["factory_gate"] = gate(base["general"], data["general"], "factory")
        summary["general"]["rendered_gate"] = gate(base["general"], data["general"], "rendered")
        pairs = list(zip(base["noise"][1:], noise, strict=True))
        summary["noise"]["new_raw"] = sum(bool(v["raw"].strip()) and not b["raw"].strip() for b, v in pairs)
        summary["noise"]["new_final"] = sum(bool(v["factory"].strip()) and not b["factory"].strip() for b, v in pairs)
        summary["noise"]["new_rendered"] = sum(
            bool(v["rendered"].strip()) and not b["rendered"].strip() for b, v in pairs)
    return summary


def explore(folder: Path, notes: Path | None) -> tuple[list[dict], dict]:
    """One row per run folder under `folder` that holds `dev.jsonl`: what trained it and its floating-point scores.

    A trained run has `full.py`'s record.json, and the mean of runs `full.py mean`'s, which lists them. A folder
    without one was derived from trained weights or decoded another way, and `notes`, a JSON object by folder
    name, says how. `general.jsonl` and the technical cohorts' `c.NAME.jsonl` are scored when present. A note that
    names no scored folder is a configuration that left no text to score, a run that stopped or a variant reported
    in the note itself: those come back second.
    """
    said = json.loads(notes.read_bytes()) if notes else {}
    dev, general = read_jsonl(VCB["dev"]), read_jsonl(COHORTS["general"])
    rows = []
    for run in sorted(path for path in folder.iterdir() if (path / "dev.jsonl").exists()):
        def texts(name, cohort, run=run):
            found = {r["id"]: r["text"] for r in read_jsonl(run / name)}
            return [found[r["id"]] for r in cohort]

        row = {"run": run.name, **({"note": said[run.name]} if run.name in said else {})}
        record = json.loads((run / "record.json").read_bytes()) if (run / "record.json").exists() else {}
        if "mean_of" in record:  # `full.py mean`: the mean of other runs' trained tensors
            row["mean_of"] = [{"run": Path(part["run"]).name, "weights_sha256": part["weights_sha256"]}
                              for part in record["mean_of"]]
            row["weights_sha256"] = record["weights"]["sha256"]
        elif record:
            status = Counter(r["status"] for r in read_jsonl(run / "rows.jsonl"))
            row["trained"] = {
                "technical": [{"file": Path(m["path"]).name, "sha256": m["sha256"]}
                              for m in record["manifests"]["technical"]],
                "replay": {"file": Path(record["manifests"]["replay"]["path"]).name,
                           "sha256": record["manifests"]["replay"]["sha256"]},
                "clips": dict(status),
                "settings": {key: record["settings"].get(key) for key in (
                    "blocks", "epochs", "lr", "batch", "replay_batch", "kl_weight", "replay_temperature", "seed")},
                "epochs": [{"ctc_per_token": e["ctc_per_token"], "kl_per_frame": e["kl_per_frame"]}
                           for e in record["epochs"]],
                "weights_sha256": record["weights"]["sha256"], "script_sha256": record["script_sha256"],
            }
        score = vcb_score.score_rows(dev, texts("dev.jsonl", dev))["overall"]
        row["dev"] = {"leaderboard_wer": score["wer"]["leaderboard"], "recovered": score["recovered"],
                      "exact": score["exact"], "entities": score["entities"]}
        if (run / "general.jsonl").exists():
            row["general"] = macro(general, texts("general.jsonl", general))
        cohorts = {}
        for name in (*TECHNICAL, *CONTROLS):
            if (run / f"c.{name}.jsonl").exists():
                cohort = read_jsonl(COHORTS[name])
                heard = texts(f"c.{name}.jsonl", cohort)
                hits = [term_matches(text, term) for r, text in zip(cohort, heard, strict=True)
                        for term in r["target_terms"]]
                cohorts[name] = {"raw_uwer": uwer([r["reference"] for r in cohort], heard),
                                 "raw_hits": sum(hits), "targets": len(hits)}
        if cohorts:
            row["cohorts"] = cohorts
        rows.append(row)
    return rows, {name: note for name, note in said.items() if name not in {row["run"] for row in rows}}


def score(run: Path, candidate: str, model: Path, sealed: bool) -> dict:
    b, base = summarize(run / "B", STOCK["model_sha256"], None, sealed)
    v, _ = summarize(run / candidate, digest(model), base, sealed)
    record = {
        "protocol": "research/prereg/agentbench-w6.md", "shipping_model_changed": False, "sealed_opened": sealed,
        "inputs": {name: identity(path) for name, path in COHORTS.items()}, "factory_sha256": digest(FACTORY),
        "scorer_sha256": digest(Path(vcb_score.__file__)), "renderer_sha256": digest(Path(render.__file__)),
        "published_best": SOTA, "arms": {"B": b, candidate: v},
    }
    if sealed:
        record["decision"] = decide(b, v)
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="stage", required=True)
    run = commands.add_parser("measure")
    run.add_argument("run", type=Path)
    run.add_argument("arm")
    run.add_argument("--model", type=Path, help="a research GGUF; omit for shipping Granite (arm B)")
    run.add_argument("--cohorts", nargs="+", choices=COHORTS, default=list(COHORTS))
    scorer = commands.add_parser("score")
    scorer.add_argument("run", type=Path)
    scorer.add_argument("arm")
    scorer.add_argument("--model", type=Path, required=True)
    scorer.add_argument("--sealed", action="store_true", help="open the sealed part for the frozen candidate")
    scorer.add_argument("--output", type=Path, required=True)
    table = commands.add_parser("explore")
    table.add_argument("runs", type=Path, help="the folder of run folders")
    table.add_argument("--notes", type=Path, help="JSON object: run folder name to how it was derived")
    table.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.stage == "measure":
        if (args.arm == "B") != (args.model is None):
            parser.error("arm B is shipping Granite; every other arm needs --model")
        measure(args.run, args.arm, args.model, args.cohorts)
    elif args.stage == "explore":
        rows, unscored = explore(args.runs, args.notes)
        write(args.output, {"protocol": "research/prereg/agentbench-w6.md", "runs": rows, "unscored": unscored})
    else:
        write(args.output, score(args.run, args.arm, args.model, args.sealed))
