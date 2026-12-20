"""W10 confirmation: W8's six arms and W9's switched arm for a mean of runs, and the fused arms as product arms.

    RUN="uv --no-config run --project bench python bench/agentbench/wave10.py"
    $RUN stage DIR [--sealed]
    $RUN score DIR --model GGUF --weights FILE --lm FILE --export EXPORT.json --alpha A --beta B --gamma G
        --base-setting A B G [--beam 16] [--tuned DEV.json GENERAL.json] [--sealed] --output RECORD.json
    $RUN switch DIR --model SWITCHED.gguf [--cohorts NAME ...]
    $RUN rule DIR --model SWITCHED.gguf [--cohorts NAME ...]
    $RUN native DIR --model SWITCHED.gguf --built SWITCHED.json [--before DIR] --output RECORD.json
    $RUN explore RUNS [--notes NOTES.json] --output RECORD.json

Run from the repository root. DIR holds the six arm folders that `wave8.py` documents, written by its `measure` and
`stage`, by `full.py decode` and by `beam.py decode`. `stage` here runs the app's text stages over `V+LM`'s text of
every cohort of W6 that has no staged text yet, `sealed` only when asked: `wave8.py stage` covers the technical
cohorts, the control sets and the noise set alone.

`score` writes `wave8.py score`'s record for this protocol's FROZEN candidate and adds three arms to it. `S` is
`wave9.py`'s switched recognizer for the same file, with its size from `full.py export`'s record: B's text unless
the W5 renderer changes it, and then V's. `S+LM` takes `V+LM`'s text on those rows instead. Under `research`,
`V+LM` and `S+LM` are read as product arms against `B` by `wave6.py`'s own summary and gates, the fused text as the
raw text and its staged text as the delivered text. The Python decoder has no native latency, so the gate that reads
it is left out; without `--sealed` so are the gates that read `sealed`. With `--sealed`,
`holds_if_not_inferior_decides` says whether every gate left holds when the not-inferior reading of general speech
decides and the arm's files stay under 1 GB. `--sealed` refuses unless FROZEN names the candidate and the given
files have its digests: the protocol asks that they are committed before the opening. `S` and `S+LM` are selected
from the other arms' rows, and no number of a fused arm is the native engine's.

`switch` and `native` read the engine that W9 and W10 simulated. `full.py switched` writes one file with the pin's
tensors and the candidate's trained ones; `switch` decodes every open cohort with it into DIR's folder `N`, by
`voiceour-bench granite-switch`: the file's own blocks, then its alternate upper blocks over the states that pass
kept. `rule` runs the W5 renderer on each first pass's raw text and writes beside those rows whether the row
switches and what telling took: the least of RULE_RUNS runs, since one run of a rule that takes a tenth of a
millisecond in Python reads the machine's other work as much as the rule. Run both on a machine with no other
work. `native` times nothing. It compares each pass with the native arm it stands for, `B` and `V` in DIR, and
reads the switched recognizer from those rows: the alternate pass where the rule switched, with both passes' time
and the rule's. It writes how many rows agree, W6's open gates with the measured latency, and what each pass
costs: `every_row_switched` is the short cohorts' time if each clip took both passes. With `--before`, the folder
of an earlier build's decodes, it also writes how many rows of shipping Granite's own file this build decodes as
that one did, over the cohorts of `B` that this build read again. None of the three reads `sealed`.

`explore` is `wave6.py explore` under this protocol's name. It never reads `sealed`.
"""

import argparse
import json
from pathlib import Path

import wave5
import wave6
import wave7
import wave8
import wave9
from analyze import STOCK, digest, host
from native import FACTORY, invoke
from wave1 import write

from voiceour_bench.metrics import percentiles
from voiceour_bench.report import read_jsonl

PROTOCOL = "research/prereg/agentbench-w10.md"
NATIVE = "N"  # the folder of the switched file's own decodes
RULE_RUNS = 5  # of the switch rule over each cohort: a row's time is the least of them
FROZEN = {  # the protocol's candidate: the mean of five runs, tokens-routes.npz, and each recognizer's setting
    "gguf_sha256": "dc82d17fec32cb5abf20e2dd220e91771eb23122f9adebabd45f88bab4f32352",
    "weights_sha256": "3d9590d7bda2a60ee29d51fbdf6a3b980b5424755b4d2a1673aa7be721d4f5ba",
    "lm_sha256": "d5ab083cc89c8e3c2287283550fdfde35864fefe1428e496759228312df6a2ae",
    "setting": {"alpha": 0.2, "beta": 1.0, "gamma": 1.0, "beam": 16},
    "base_setting": {"alpha": 0.3, "beta": 2.0, "gamma": 1.5, "beam": 16},
}


def cohorts(sealed: bool) -> list[str]:
    return [name for name in wave6.COHORTS if sealed or name != "sealed"]


def stage(run: Path, sealed: bool) -> None:
    """The app's text stages over `V+LM`'s text of every cohort that has no staged text yet."""
    wave8.stage(run, "V+LM", [name for name in cohorts(sealed)
                              if not (run / "V+LM" / f"{name}.factory.jsonl").exists()])


def fused_rows(folder: Path, base: dict, sealed: bool) -> dict:
    """The fused arm's rows of every cohort as `wave6.summarized` reads an arm: the fused text as the raw text and
    its staged text as the delivered text, under the incumbent's metadata row. They carry no decode time."""
    rows = {}
    for name in cohorts(sealed):
        ids = [row["id"] for row in read_jsonl(wave8.COHORTS[name])]
        rows[name] = [base[name][0], *(
            {"id": key, "raw": raw, "factory": staged} for key, raw, staged in zip(
                ids, wave8.texts(folder, name), wave8.staged(folder, name), strict=True))]
    return rows


def switched_rows(base: dict, second: dict) -> dict:
    """A switched arm's rows of every cohort: the second arm's row where the switch fires on the incumbent's raw
    text, and the incumbent's row everywhere else."""
    return {name: [rows[0], *(other if wave9.structured(row["raw"]) else row
                              for row, other in zip(rows[1:], second[name][1:], strict=True))]
            for name, rows in base.items()}


def switched_text(base: dict, second: dict) -> dict:
    """The same selection on two arms' text as `wave8.py` holds it: each field that both arms have of a cohort."""
    heard = {}
    for name, texts in base.items():
        switch = [wave9.structured(text) for text in texts["raw"]]
        heard[name] = {field: [other if fired else text
                               for text, other, fired in zip(texts[field], second[name][field], switch, strict=True)]
                       for field in texts if field in second[name]}
    return heard


def research_gates(b: dict, arm: dict, sizes: dict, sealed: bool) -> dict:
    """W6's gates for a research decoder's arm against B, by `wave6.decide` itself.

    That arm has no native latency: B's stands in and the gate that reads it is dropped. Without `sealed`, `dev`
    stands in for the part the arms lack and the gates that read it are dropped. With it, beside the protocol's
    wording: whether every other gate holds under the not-inferior reading, with the arm's files under 1 GB.
    """
    stand_in = {"latency_ms": b["latency_ms"]}
    if not sealed:
        b, stand_in = {**b, "sealed": b["dev"]}, {**stand_in, "sealed": arm["dev"]}
    found = wave6.decide(b, {**arm, **stand_in})
    gates = {name: held for name, held in found["gates"].items()
             if name != "latency" and (sealed or not name.startswith("sealed"))}
    out = {"gates": gates, "general_not_inferior": found["general_not_inferior"]}
    if sealed:
        others = all(held for name, held in gates.items() if name != "general")
        out |= {"under_one_gigabyte": sizes["under_one_gigabyte"],
                "holds_if_not_inferior_decides": others and found["general_not_inferior"]
                and sizes["under_one_gigabyte"]}
    return out


def score(run: Path, model: Path, weights: Path, lm: Path, export: Path, setting: dict, base_setting: dict,
          sealed: bool, tuned: list[Path]) -> dict:
    record = wave8.score(run, model, weights, lm, setting, base_setting, sealed, tuned, FROZEN, PROTOCOL)
    switch = {"gguf_sha256": FROZEN.get("gguf_sha256"), "renderer_sha256": wave5.RENDERER,
              "upper_share": wave9.UPPER}
    plain = wave9.score(run, model, export, sealed, switch, PROTOCOL)
    record["switch"] = {key: plain[key] for key in ("simulated", "size", "switched", "switch_ms")}
    record["candidate"] |= {"renderer_sha256": switch["renderer_sha256"], "upper_share": switch["upper_share"]}
    record["arms"]["S"], record["native"]["S"] = plain["arms"]["S"], plain["native"]["S"]
    record["endpoints"]["S"] = plain["endpoints"]["S"]
    if sealed:
        record["decision"]["S"] = plain["decision"]["S"]
    else:
        record["open_gates"] = {"S": plain["open_gates"]["S"]}
    b, base = wave6.summarize(run / "B", STOCK["model_sha256"], None, sealed)
    fused = fused_rows(run / "V+LM", base, sealed)
    heard_b = wave8.native(run / "B", STOCK["model_sha256"], sealed)
    heard = switched_text(heard_b, wave8.floating(run / "V+LM", sealed))
    record["arms"]["S+LM"] = wave8.summary(heard, heard_b)
    gap = None
    if sealed:
        dev, held = ([pair for pair in wave8.recordings(part, heard[part]["raw"]) if pair] for part in wave6.VCB)
        gap = wave7.part_gap(dev, held)
    record["endpoints"]["S+LM"] = wave8.endpoints(record["arms"]["S+LM"], gap)
    with_lm = plain["size"]["total_bytes"] + lm.stat().st_size
    sizes = {"V+LM": record["size"], "S+LM": {"total_bytes": with_lm, "under_one_gigabyte": with_lm < wave7.GIGABYTE}}
    record["switch"]["size_with_language_model"] = sizes["S+LM"]
    record["research"] = {}
    for arm, rows in (("V+LM", fused), ("S+LM", switched_rows(base, fused))):
        summary = wave6.summarized(rows, record["candidate"]["weights_sha256"], b["host"], base)
        record["research"][arm] = {"summary": summary, **research_gates(b, summary, sizes[arm], sealed)}
    return record


def switch(run: Path, model: Path, names: list[str]) -> None:
    """Both passes of the switched file on each cohort, natively."""
    folder = run / NATIVE
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / f"{names[0]}.host.json", {"model_sha256": digest(model), "host": host(), "cohorts": names})
    for name in names:
        invoke(wave8.COHORTS[name], folder / f"{name}.switch.jsonl", "granite-switch", "--glossary", FACTORY,
               "--model", model)


def passes(folder: Path, name: str, model_hash: str) -> list[dict]:
    """The switched file's rows of one cohort, bound to that file, the manifest and the glossary."""
    meta, *rows = read_jsonl(folder / f"{name}.switch.jsonl")
    pins = {"type": "granite_switch_meta", "model_sha256": model_hash,
            "manifest_sha256": digest(wave8.COHORTS[name]), "glossary_sha256": digest(FACTORY)}
    if any(meta.get(key) != value for key, value in pins.items()):
        raise wave8.Refused(f"{folder / name}.switch.jsonl: another model, manifest or glossary")
    if [row["id"] for row in rows] != [row["id"] for row in read_jsonl(wave8.COHORTS[name])]:
        raise wave8.Refused(f"{folder / name}.switch.jsonl does not follow the manifest")
    return rows


def rule(texts: list[str]) -> list[tuple[bool, float]]:
    """`wave9.triggers`, each row's time the least of RULE_RUNS runs."""
    runs = [wave9.triggers(texts) for _ in range(RULE_RUNS)]
    return [(row[0][0], min(spent for _, spent in row)) for row in zip(*runs, strict=True)]


def switched_hash(model: Path) -> str:
    files = wave9.frozen(model)
    if files["renderer_sha256"] != wave5.RENDERER:
        raise wave8.Refused("the switch requires the renderer frozen in W5")
    return files["gguf_sha256"]


def time_rule(run: Path, model: Path, names: list[str]) -> None:
    """The switch rule on the first pass's text of each cohort: whether a row switches, and what telling took."""
    model_hash = switched_hash(model)
    for name in names:
        rows = passes(run / NATIVE, name, model_hash)
        write(run / NATIVE / f"{name}.rule.json", {"model_sha256": model_hash, "runs": RULE_RUNS, "rows": [
            {"id": row["id"], "switched": fired, "us": spent}
            for row, (fired, spent) in zip(rows, rule([row["raw"] for row in rows]), strict=True)]})


def timed_rule(folder: Path, name: str, rows: list[dict], model_hash: str) -> list[tuple[bool, float]]:
    """`time_rule`'s answers for one cohort's rows, held to the frozen renderer's answer on the same text."""
    timing = json.loads((folder / f"{name}.rule.json").read_bytes())
    if timing["model_sha256"] != model_hash or timing["runs"] != RULE_RUNS:
        raise wave8.Refused(f"{folder / name}.rule.json: another model or timing procedure")
    found = timing["rows"]
    if [item["id"] for item in found] != [row["id"] for row in rows] or any(
            item["switched"] != wave9.structured(row["raw"]) for item, row in zip(found, rows, strict=True)):
        raise wave8.Refused(f"{folder / name}.rule.json is not the renderer's answer on these rows")
    return [(item["switched"], item["us"]) for item in found]


def delivered(rows: list[dict], found: list[tuple[bool, float]]) -> list[dict]:
    """What the switched recognizer delivers for each row of both passes, as `wave6.py` reads an arm's row: the
    alternate pass's text where the switch fires, after both passes' decode time, and the first pass's row
    elsewhere. `found` holds each row's switch and the microseconds it took to tell."""
    out = []
    for row, (fired, spent) in zip(rows, found, strict=True):
        pass_ = {"raw": row["alternateRaw"], "factory": row["alternateFactory"],
                 "decodeUS": row["decodeUS"] + row["alternateDecodeUS"],
                 "factoryUS": row["alternateFactoryUS"]} if fired else {
            key: row[key] for key in ("raw", "factory", "decodeUS", "factoryUS")}
        out.append({"id": row["id"], **pass_, "decodeUS": pass_["decodeUS"] + spent, "switched": fired})
    return out


def agreement(rows: list[dict], first: dict, second: dict) -> dict:
    """How many rows of one cohort each pass writes as its native arm wrote them: `first` and `second` hold those
    arms' text of the cohort as `wave8.native` reads it."""
    found = {"rows": len(rows)}
    for label, arm, raw, staged in (("first_pass", first, "raw", "factory"),
                                    ("alternate_pass", second, "alternateRaw", "alternateFactory")):
        found[f"{label}_raw"] = sum(row.get(raw) == text for row, text in zip(rows, arm["raw"], strict=True))
        if "factory" in arm:
            found[f"{label}_delivered"] = sum(
                row.get(staged) == text for row, text in zip(rows, arm["factory"], strict=True))
    return found


TIMES = ("decode_ms", "spot_us", "decodeUS", "factoryUS", "retrievedUS")  # all that two decodes of one build differ in


def rebuilt(here: dict, there: dict, build: str) -> list[str]:
    """The open cohorts that `build` alone decoded in one folder and that only other builds decoded in another.
    Each argument maps a cohort to the builds that the folder's host files name for it."""
    return [name for name in wave8.names(False)
            if here.get(name) == {build} and build not in there.get(name, {build})]


def unchanged(run: Path, before: Path, build: str) -> dict:
    """Shipping Granite's file under this build of the engine and under an earlier one: how many rows both wrote
    the same but for their times, text, frames and every term spot with its scores."""
    def builds(folder: Path) -> dict:
        found: dict = {}
        for path in sorted(folder.glob("*.host.json")):
            record = json.loads(path.read_bytes())
            for name in record["cohorts"]:
                found.setdefault(name, set()).add(record["host"]["sha256"]["voiceour-bench"])
        return found

    def plain(folder: Path, name: str) -> list[dict]:
        timed = wave6.load(folder, name, STOCK["model_sha256"])[1:]
        seed = read_jsonl(folder / f"{name}.seed.jsonl")[1:]
        return [{key: value for key, value in (first | row).items() if key not in TIMES}
                for first, row in zip(seed, timed, strict=True)]

    earlier = builds(before / "B")
    names = rebuilt(builds(run / "B"), earlier, build)
    pairs = [pair for name in names for pair in zip(plain(run / "B", name), plain(before / "B", name), strict=True)]
    return {"build_sha256": build, "earlier_build_sha256": sorted({item for name in names for item in earlier[name]}),
            "cohorts": names, "rows": len(pairs), "equal": sum(mine == theirs for mine, theirs in pairs),
            "rows_with_a_term_spot": sum(bool(mine["spots"]) for mine, _ in pairs)}


def native(run: Path, model: Path, built: Path, before: Path | None = None) -> dict:
    """The switched file's own decodes of the open cohorts, against the two native arms it was simulated from."""
    record = json.loads(built.read_bytes())
    model_hash = switched_hash(model)
    if record["gguf"]["sha256"] != model_hash or record["base_gguf"]["sha256"] != STOCK["model_sha256"]:
        raise wave8.Refused(f"{built} is not `full.py switched`'s record of {model}")
    candidate = record["candidate_gguf"]["sha256"]
    file = {"sha256": model_hash, "bytes": record["gguf"]["bytes"], "base_gguf_sha256": record["base_gguf"]["sha256"],
            "candidate_gguf_sha256": candidate,
            **{key: record[key] for key in ("first_block", "pinned_tensors", "alternate_tensors", "alternate_bytes")}}
    heard = {"B": wave8.native(run / "B", STOCK["model_sha256"], False),
             "V": wave8.native(run / "V", candidate, False)}
    rows = {name: passes(run / NATIVE, name, model_hash) for name in wave8.names(False)}
    found = {name: timed_rule(run / NATIVE, name, cohort, model_hash) for name, cohort in rows.items()}
    chosen = {name: delivered(cohort, found[name]) for name, cohort in rows.items()}
    b, base = wave6.summarize(run / "B", STOCK["model_sha256"], None, False)
    machine = json.loads((run / NATIVE / "dev.host.json").read_bytes())["host"]
    mine = {name: [base[name][0], *chosen[name]] for name in base}
    n = wave6.summarized(mine, model_hash, machine, base)
    arm = wave8.summary({name: {field: [row[field] for row in cohort] for field in heard["B"][name]}
                         for name, cohort in chosen.items()}, heard["B"])
    agreed = {name: agreement(cohort, heard["B"][name], heard["V"][name]) for name, cohort in rows.items()}
    simulated = switched_text(heard["B"], heard["V"])  # W9's selection from the two arms' own files
    kept = {name: {"rows": len(cohort)} | {
        field: sum(row[field] == text for row, text in zip(cohort, texts, strict=True))
        for field, texts in simulated[name].items()} for name, cohort in chosen.items()}
    short = [row for name in wave6.SHORT for row in rows[name][1:]]  # as W6's latency: without each first row
    forced = [row for name in wave6.SHORT
              for row in delivered(rows[name][1:], [(True, spent) for _, spent in found[name][1:]])]

    def milliseconds(cohort, *keys):
        return percentiles(sum(row[key] for key in keys) / 1000 for row in cohort)

    return {
        "protocol": PROTOCOL, "shipping_model_changed": False, "sealed_opened": False, "file": file,
        "under_one_gigabyte": file["bytes"] < wave7.GIGABYTE, "renderer_sha256": wave5.RENDERER,
        **({"pinned_file": unchanged(run, before, machine["sha256"]["voiceour-bench"])} if before else {}),
        "agreement": agreed,
        "every_pass_agrees": all(value == cohort["rows"] for cohort in agreed.values() for value in cohort.values()),
        "delivered_as_simulated": kept,
        "every_row_is_the_simulations": all(value == cohort["rows"] for cohort in kept.values()
                                            for value in cohort.values()),
        "switched": {name: {"rows": len(cohort), "switched": sum(fired for fired, _ in cohort)}
                     for name, cohort in found.items()},
        "arm": arm, "endpoints": wave8.endpoints(arm), "native": {"B": b, "N": n},
        "open_gates": wave9.open_gates(b, n),
        "latency_ms": {
            "short_dictation": {"B": b["latency_ms"], "N": n["latency_ms"],
                                "first_pass": milliseconds(short, "decodeUS", "factoryUS"),
                                "alternate_pass": milliseconds(short, "alternateDecodeUS", "alternateFactoryUS"),
                                "switch": percentiles(spent / 1000 for name in wave6.SHORT
                                                      for _, spent in found[name][1:]),
                                "every_row_switched": milliseconds(forced, "decodeUS", "factoryUS")},
            "dev": {"B": milliseconds(base["dev"][2:], "decodeUS", "factoryUS"),
                    "N": milliseconds(mine["dev"][2:], "decodeUS", "factoryUS"),
                    "first_decode": milliseconds(rows["dev"][1:], "decodeUS"),
                    "alternate_decode": milliseconds(rows["dev"][1:], "alternateDecodeUS"),
                    "switch": percentiles(spent / 1000 for _, spent in found["dev"][1:])},
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="stage", required=True)
    stager = commands.add_parser("stage", help="the app's text stages over V+LM's text of every cohort")
    stager.add_argument("run", type=Path)
    stager.add_argument("--sealed", action="store_true", help="also the sealed part")
    scorer = commands.add_parser("score", help="write the record from completed files")
    wave8.score_arguments(scorer)
    scorer.add_argument("--export", type=Path, required=True, help="`full.py export`'s record of the candidate")
    table = commands.add_parser("explore", help="list every exploration run's floating-point scores")
    table.add_argument("runs", type=Path, help="the folder of run folders")
    table.add_argument("--notes", type=Path, help="JSON object: run folder name to how it was derived")
    table.add_argument("--output", type=Path, required=True)
    decoder = commands.add_parser("switch", help="decode cohorts natively with both halves of the switched file")
    decoder.add_argument("run", type=Path)
    decoder.add_argument("--model", type=Path, required=True, help="`full.py switched`'s file")
    decoder.add_argument("--cohorts", nargs="+", choices=wave8.names(False), default=wave8.names(False))
    timer = commands.add_parser("rule", help="time the switch rule on each cohort's first-pass text")
    timer.add_argument("run", type=Path)
    timer.add_argument("--model", type=Path, required=True, help="`full.py switched`'s file")
    timer.add_argument("--cohorts", nargs="+", choices=wave8.names(False), default=wave8.names(False))
    reader = commands.add_parser("native", help="read the switched file's decodes against the two native arms")
    reader.add_argument("run", type=Path)
    reader.add_argument("--model", type=Path, required=True, help="`full.py switched`'s file")
    reader.add_argument("--built", type=Path, required=True, help="`full.py switched`'s record of that file")
    reader.add_argument("--before", type=Path, help="a folder whose `B` an earlier build of the engine decoded")
    reader.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.stage == "stage":
        stage(args.run, args.sealed)
    elif args.stage == "explore":
        rows, unscored = wave6.explore(args.runs, args.notes)
        write(args.output, {"protocol": PROTOCOL, "runs": rows, "unscored": unscored})
    elif args.stage == "switch":
        switch(args.run, args.model, args.cohorts)
    else:
        try:
            if args.stage == "rule":
                time_rule(args.run, args.model, args.cohorts)
            elif args.stage == "native":
                write(args.output, native(args.run, args.model, args.built, args.before))
            else:
                write(args.output, score(args.run, args.model, args.weights, args.lm, args.export,
                                         *wave8.settings(args), args.sealed, args.tuned))
        except (wave8.Refused, wave9.Refused) as error:
            parser.exit(2, f"wave10.py: {error}\n")
