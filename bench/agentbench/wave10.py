"""W10 confirmation: W8's six arms and W9's switched arm for a mean of runs, and the fused arms as product arms.

    RUN="uv --no-config run --project bench python bench/agentbench/wave10.py"
    $RUN stage DIR [--sealed]
    $RUN score DIR --model GGUF --weights FILE --lm FILE --export EXPORT.json --alpha A --beta B --gamma G
        --base-setting A B G [--beam 16] [--tuned DEV.json GENERAL.json] [--sealed] --output RECORD.json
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

`explore` is `wave6.py explore` under this protocol's name. It never reads `sealed`.
"""

import argparse
from pathlib import Path

import wave5
import wave6
import wave7
import wave8
import wave9
from analyze import STOCK
from wave1 import write

from voiceour_bench.report import read_jsonl

PROTOCOL = "research/prereg/agentbench-w10.md"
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
    args = parser.parse_args()
    if args.stage == "stage":
        stage(args.run, args.sealed)
    elif args.stage == "explore":
        rows, unscored = wave6.explore(args.runs, args.notes)
        write(args.output, {"protocol": PROTOCOL, "runs": rows, "unscored": unscored})
    else:
        try:
            write(args.output, score(args.run, args.model, args.weights, args.lm, args.export,
                                     *wave8.settings(args), args.sealed, args.tuned))
        except (wave8.Refused, wave9.Refused) as error:
            parser.exit(2, f"wave10.py: {error}\n")
