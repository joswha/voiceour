"""W9 confirmation: a switched recognizer, simulated from the two native arms' completed files.

    RUN="uv --no-config run --project bench python bench/agentbench/wave9.py"
    $RUN score DIR --model GGUF --export EXPORT.json [--sealed] --output RECORD.json

Run from the repository root. DIR holds the native arms `B` and `V` as `wave8.py measure` wrote them: shipping
Granite and the candidate's Q8_0 file on every cohort. The switched recognizer `S` is one file: shipping Granite's
tensors, and beside them the tensors the candidate trained. It decodes with IBM's upper blocks first. When the W5
renderer changes that raw text, the dictation holds spoken structure, and S runs the candidate's upper blocks on the
same lower-block states and delivers their text instead. `full.py export` proves that the candidate's file differs
from the pin only in the trained tensors, so every text S delivers is one of the two arms' texts: `score` selects
rows, it decodes nothing.

No switched engine exists, so S's time is an account, not a measurement: the incumbent's decode time on every row,
the renderer's time for the switch as measured while scoring, and on a switched row UPPER of the candidate's decode
time for its upper blocks and the candidate's text-stage time in place of the incumbent's. S's size is the pin's
bytes and the bytes of the tensors that EXPORT.json, `full.py export`'s record, lists as changed.

`score` writes for B, V and S what `wave8.py score` writes for a native arm, the share of every cohort that switched,
and the three endpoints read for each arm. Without `--sealed` it reads no `sealed` file and reports W6's gates that
need none. With it, it refuses unless FROZEN names the candidate and the renderer, and writes W6's decision for S
against B. That decision follows the protocol's wording for general speech; `holds_if_not_inferior_decides` says
whether every gate holds when the not-inferior reading takes the place of that wording, and decides nothing.
"""

import argparse
import json
import time
from pathlib import Path

import render
import vcb_score
import wave5
import wave6
import wave7
import wave8
from analyze import STOCK, digest, identity
from native import FACTORY
from wave1 import write

from voiceour_bench.metrics import percentiles

PROTOCOL = "research/prereg/agentbench-w9.md"
UPPER = 0.5  # the share of a decode that the eight upper blocks of sixteen take: an estimate
FROZEN = {  # the protocol's candidate: V8's Q8_0 file, the W5 renderer as the switch, and the time account
    "gguf_sha256": "4b61bbbd02aae83696d3be1cb2fc158fe9c27f5224b0bbc9423ece143e5e0ea1",
    "renderer_sha256": wave5.RENDERER,
    "upper_share": 0.5,
}


class Refused(ValueError):
    """Files this tool will not score."""


def structured(text: str) -> bool:
    """The switch: the W5 renderer changes the incumbent's raw text, so the dictation holds spoken structure."""
    return render.render(text) != text


def triggers(texts: list[str]) -> list[tuple[bool, float]]:
    """For each of the incumbent's raw texts, whether S switches, and the microseconds the renderer took to tell."""
    found = []
    for text in texts:
        started = time.perf_counter_ns()
        switch = structured(text)
        found.append((switch, (time.perf_counter_ns() - started) / 1000))
    return found


def switched(base: list[dict], candidate: list[dict], found: list[tuple[bool, float]]) -> list[dict]:
    """S's rows of one cohort from the two arms' rows of it, in their order. A switched row is the candidate's with
    the incumbent's decode time and UPPER of its own; every other row is the incumbent's. Both carry the switch's
    time."""
    rows = []
    for first, second, (switch, spent) in zip(base, candidate, found, strict=True):
        if first["id"] != second["id"]:
            raise Refused(f"the two arms disagree on a row: {first['id']} and {second['id']}")
        row = {**second, "decodeUS": first["decodeUS"] + UPPER * second["decodeUS"]} if switch else dict(first)
        rows.append({**row, "decodeUS": row["decodeUS"] + spent, "switched": switch})
    return rows


def size(pin_bytes: int, export: dict) -> dict:
    """The switched file: the pin, and a second copy of every tensor the candidate changed."""
    second = sum(tensor["bytes"] for tensor in export["changed"].values())
    return {"pin_bytes": pin_bytes, "second_upper_bytes": second, "total_bytes": pin_bytes + second,
            "changed_tensors": len(export["changed"]), "no_size_change": second == 0,
            "under_one_gigabyte": pin_bytes + second < wave7.GIGABYTE}


def open_gates(b: dict, v: dict) -> dict:
    """W6's gates that read no `sealed` row, by `wave6.decide` itself: `dev` stands in for the part it lacks, and
    the gates that read that part are dropped."""
    found = wave6.decide({**b, "sealed": b["dev"]}, {**v, "sealed": v["dev"]})
    return {"gates": {name: held for name, held in found["gates"].items() if not name.startswith("sealed")},
            "general_not_inferior": found["general_not_inferior"]}


def decision(b: dict, v: dict, sizes: dict) -> dict:
    """W6's decision for an arm against B, and beside it whether every gate holds under the not-inferior reading."""
    found = wave6.decide(b, v)
    others = all(held for name, held in found["gates"].items() if name != "general")
    return {**found, "under_one_gigabyte": sizes["under_one_gigabyte"],
            "holds_if_not_inferior_decides": others and found["general_not_inferior"] and sizes["under_one_gigabyte"]}


def frozen(model: Path, pinned: dict | None = None) -> dict:
    """The digests of the given candidate and of the renderer, and whether they are the frozen candidate's own:
    `pinned`, another protocol's in FROZEN's shape, or this one's FROZEN."""
    given = {"gguf_sha256": digest(model), "renderer_sha256": digest(Path(render.__file__)), "upper_share": UPPER}
    return {**given, "is_the_frozen_candidate": given == (FROZEN if pinned is None else pinned)}


def score(run: Path, model: Path, export: Path, sealed: bool, pinned: dict | None = None,
          protocol: str = PROTOCOL) -> dict:
    candidate = frozen(model, pinned)
    if sealed and not candidate["is_the_frozen_candidate"]:
        raise Refused("`sealed` opens only for the candidate and the renderer that FROZEN names")
    if candidate["renderer_sha256"] != wave5.RENDERER:
        raise Refused("the switch is the renderer frozen in W5, and render.py is another file")
    exported = json.loads(export.read_bytes())
    if exported["gguf"]["sha256"] != candidate["gguf_sha256"]:
        raise Refused(f"{export} is not the export record of {model}")
    sizes = size(STOCK["model_bytes"], exported)
    b6, b_rows = wave6.summarize(run / "B", STOCK["model_sha256"], None, sealed)
    v6, v_rows = wave6.summarize(run / "V", candidate["gguf_sha256"], b_rows, sealed)
    heard = {"B": wave8.native(run / "B", STOCK["model_sha256"], sealed),
             "V": wave8.native(run / "V", candidate["gguf_sha256"], sealed)}
    found = {name: triggers(texts["raw"]) for name, texts in heard["B"].items()}
    heard["S"] = {name: {field: [second if switch else first for first, second, (switch, _) in zip(
        texts[field], heard["V"][name][field], found[name], strict=True)] for field in texts}
        for name, texts in heard["B"].items()}
    s_rows = {name: [v_rows[name][0], *switched(b_rows[name][1:], v_rows[name][1:], found[name])] for name in b_rows}
    s6 = wave6.summarized(s_rows, candidate["gguf_sha256"], b6["host"], b_rows)
    arms = {"B": wave8.summary(heard["B"]), "V": wave8.summary(heard["V"], heard["B"]),
            "S": wave8.summary(heard["S"], heard["B"])}
    record = {
        "protocol": protocol, "shipping_model_changed": False, "sealed_opened": sealed, "candidate": candidate,
        "simulated": "S's text is selected from the two native arms' rows; no switched engine decoded it",
        "inputs": {name: identity(path) for name, path in wave8.COHORTS.items()}, "factory_sha256": digest(FACTORY),
        "scorer_sha256": digest(Path(vcb_score.__file__)), "size": sizes,
        "switched": {name: {"rows": len(rows), "switched": sum(switch for switch, _ in rows)}
                     for name, rows in found.items()},
        "switch_ms": percentiles(spent / 1000 for name in wave6.SHORT for _, spent in found[name]),
        "arms": arms, "native": {"B": b6, "V": v6, "S": s6},
    }
    gaps = {}
    if sealed:
        counted = {arm: {part: wave8.recordings(part, heard[arm][part]["raw"]) for part in wave6.VCB} for arm in arms}
        for arm in arms:
            dev, held = ([pair for pair in counted[arm][part] if pair] for part in wave6.VCB)
            gaps[arm] = wave7.part_gap(dev, held)
        record["decision"] = {"S": decision(b6, s6, sizes), "V": wave6.decide(b6, v6)}
    else:
        record["open_gates"] = {"S": open_gates(b6, s6), "V": open_gates(b6, v6)}
    record["endpoints"] = {arm: wave8.endpoints(found_arm, gaps.get(arm)) for arm, found_arm in arms.items()}
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="stage", required=True)
    scorer = commands.add_parser("score", help="write the record from the two native arms' completed files")
    scorer.add_argument("run", type=Path)
    scorer.add_argument("--model", type=Path, required=True, help="the candidate's GGUF")
    scorer.add_argument("--export", type=Path, required=True, help="`full.py export`'s record of that file")
    scorer.add_argument("--sealed", action="store_true", help="open the sealed part for the frozen candidate")
    scorer.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        write(args.output, score(args.run, args.model, args.export, args.sealed))
    except Refused as error:
        parser.exit(2, f"wave9.py: {error}\n")
