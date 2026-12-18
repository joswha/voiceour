"""Run the frozen AgentBench native arms from the repository root, one model at a time."""

import argparse
import json
import os
import subprocess
from pathlib import Path

from voiceour_bench.datasets_prep import _write_jsonl
from voiceour_bench.report import read_jsonl

BENCH = Path(".build/release/voiceour-bench")
FACTORY = Path("bench/agentbench/factory.json")
DATA = Path("benchmarks/data/agentbench")
PRIMARY = {
    "technical": DATA / "vcb/technical.jsonl",
    "dev": DATA / "tech/dev.jsonl",
    "controls": DATA / "controls/controls.jsonl",
    "general": DATA / "regression/general.jsonl",
    "noise": DATA / "regression/noise.jsonl",
}
COHORTS = {**PRIMARY, "requests": DATA / "tech/requests.jsonl"}
LABELLED = ("dev", "controls", "requests")


def invoke(source: Path, output: Path, command: str, *args: str | Path) -> None:
    if output.exists():
        raise FileExistsError(output)
    env = os.environ.copy()
    for key in ("VOICEOUR_POLISH_MODEL", "VOICEOUR_POLISH_PROMPT"):
        env.pop(key, None)
    env["GGML_METAL_NO_RESIDENCY"] = "1"
    with output.with_suffix(".log").open("w") as log:
        subprocess.run(
            [BENCH, command, "--input", source, "--output", output, *args],
            env=env, stdout=log, stderr=subprocess.STDOUT, check=True,
        )
    print(output, flush=True)


def paired(run: Path, name: str, model: Path | None) -> None:
    source = COHORTS[name]
    if model is None:
        invoke(source, run / f"{name}.pipeline.jsonl", "pipeline", "--backend", "granite")
        if name == "technical":
            return  # The public protocol excludes custom vocabulary and postprocessing.
        if name in LABELLED:
            invoke(source, run / f"{name}.factory.jsonl", "pipeline", "--vocabulary", FACTORY)
    arm = "fit" if model else "stock"
    options = ["--model", model] if model else []
    invoke(source, run / f"{name}.{arm}.jsonl", "granite-spot", "--glossary", FACTORY, *options)


def diagnose(run: Path, middle: Path) -> None:
    # The isolation boundary is deliberate: this diagnostic has the answers, never a scored transcript.
    source = COHORTS["dev"]
    rows = read_jsonl(source)
    refs = run / "references.jsonl"
    _write_jsonl(refs, ({"id": r["id"], "text": r["reference"]} for r in rows))
    invoke(refs, run / "tokens.jsonl", "granite-tokenize")
    terms = sorted({term for row in rows for term in row["target_terms"]})
    glossary = run / "oracle.json"
    with glossary.open("x") as handle:
        json.dump([{"term": term} for term in terms], handle)
    for label, args in (("final", []), ("mid", ["--model", middle])):
        invoke(source, run / f"{label}.oracle.jsonl", "granite-spot", "--glossary", glossary, *args)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fit", type=Path, help="evaluate a research GGUF instead of the incumbent")
    mode.add_argument("--diagnose", type=Path, help="compare intermediate GGUF and final CTC candidate coverage only")
    parser.add_argument("--cohorts", nargs="+", choices=COHORTS)
    args = parser.parse_args()
    if (args.diagnose and args.cohorts) or (args.fit and "technical" in (args.cohorts or [])):
        parser.error("diagnostics use dev only; the public technical cohort is for the frozen incumbent only")
    args.run.mkdir(parents=True, exist_ok=True)
    if args.diagnose:
        diagnose(args.run, args.diagnose)
    else:
        names = args.cohorts or [key for key in PRIMARY if not args.fit or key != "technical"]
        for name in names:
            paired(args.run, name, args.fit)


if __name__ == "__main__":
    main()
