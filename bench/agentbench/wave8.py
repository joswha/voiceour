"""W8 confirmation: one frozen triple of weights, language model and decoder setting, in six arms.

    RUN="uv --no-config run --project bench python bench/agentbench/wave8.py"
    $RUN cohorts [--sealed]
    $RUN setting --dev TUNE.json --general TUNE.json
    $RUN measure DIR ARM [--model GGUF] [--cohorts NAME ...]
    $RUN stage DIR ARM [--cohorts NAME ...]
    $RUN score DIR --model GGUF --weights FILE --lm FILE --alpha A --beta B --gamma G --base-setting A B G
        [--beam 16] [--tuned DEV.json GENERAL.json] [--sealed] --output RECORD.json
    $RUN explore RUNS [--notes NOTES.json] --output RECORD.json

Run from the repository root. DIR holds one folder per arm. `B` and `V` are native: shipping Granite and the
candidate's Q8_0 file through `voiceour-bench`, as `wave6.py measure` writes them, and here also on the accented
check set. `B.float` and `V.float` hold the greedy text of the floating-point stock checkpoint and of the candidate's
weights, `B+LM` and `V+LM` the same posteriors through `beam.py decode` with the frozen language model, each at its
own recognizer's setting: one `NAME.jsonl` of `{"id", "text"}` per cohort, which `full.py decode` and `beam.py
decode` write. `cohorts` prints
each cohort's name and manifest for that loop, `sealed` only when asked. `stage` runs the app's text stages over a
floating-point arm's text of the technical cohorts and the control sets, with `voiceour-bench text-stage`: that arm
has no term spotting, so its misses are compared with another floating-point arm's only. `setting` prints the
protocol's one decoder setting from the `beam.py tune` reports of one recognizer on `dev` and on general speech.

`score` reads completed files and writes counts and rates, never a row's text. Without `--sealed` it reads no
`sealed` file. With it, it refuses unless FROZEN names the candidate and the given files have its digests: the
protocol asks that they are committed before the opening. The record holds, for every arm, the leaderboard's scores
on `dev`, `sealed` and all 300 recordings, general macro U-WER, each technical cohort's U-WER raw and through the W5
renderer, and the accented check set; for the native arms W6's summary and gates; for `V+LM` the protocol's gates
against `V.float`; and the three endpoints read for each arm. An endpoint that only a `+LM` arm reaches is met in
research decoding only: that decoder is Python over the floating-point model.

`explore` is `wave6.py explore` under this protocol's name: every run folder's floating-point scores on `dev`, the
general reference and the technical cohorts, what trained it, and the configurations that left no text, by their
note. It never reads `sealed`.
"""

import argparse
import json
import re
from pathlib import Path

import render
import vcb_score
import wave6
import wave7
from analyze import STOCK, digest, identity
from native import DATA, FACTORY, invoke
from wave1 import write
from wave1_score import counts

from voiceour_bench.datasets_prep import _write_jsonl
from voiceour_bench.metrics import uwer
from voiceour_bench.report import read_jsonl

PROTOCOL = "research/prereg/agentbench-w8.md"
ACCENTS = DATA / "pool/accents-check.jsonl"
COHORTS = {**wave6.COHORTS, "accents": ACCENTS}
STAGED = (*wave6.TECHNICAL, *wave6.CONTROLS, "noise")  # the cohorts whose text also goes through the app's stages
FLOAT = {"B.float": "B+LM", "V.float": "V+LM"}  # a greedy arm and the fused arm of the same posteriors
GOALS = {"wer_percent": 5.0, "cohort_uwer": 0.05, "general_macro_uwer": 0.05}  # each endpoint lies below its value
TAG = re.compile(r"<[^<>\s]+>")  # a noise mark in a reference of the accented check set
FROZEN = {  # the protocol's candidate: the run x1k8, tokens-routes.npz, and each recognizer's setting by its rule
    "gguf_sha256": "4b61bbbd02aae83696d3be1cb2fc158fe9c27f5224b0bbc9423ece143e5e0ea1",
    "weights_sha256": "70af098e1176029c3ef17c0d293362ab521a8f58c91836827c26269d345d61a9",
    "lm_sha256": "d5ab083cc89c8e3c2287283550fdfde35864fefe1428e496759228312df6a2ae",
    "setting": {"alpha": 0.2, "beta": 1.0, "gamma": 1.0, "beam": 16},
    "base_setting": {"alpha": 0.3, "beta": 2.0, "gamma": 1.5, "beam": 16},
}


class Refused(ValueError):
    """Files this tool will not score."""


def names(sealed: bool) -> list[str]:
    return [name for name in COHORTS if sealed or name != "sealed"]


def measure(run: Path, arm: str, model: Path | None, cohorts: list[str]) -> None:
    """A native arm: `wave6.measure` on W6's cohorts, and one pass over the accented check set."""
    wave6.measure(run, arm, model, [name for name in cohorts if name != "accents"])
    if "accents" in cohorts:
        invoke(ACCENTS, run / arm / "accents.seed.jsonl", "granite-spot", "--glossary", FACTORY,
               *(["--model", model] if model else []))


def texts(folder: Path, name: str) -> list[str]:
    """A floating-point arm's text of one cohort, in the manifest's order."""
    found = {row["id"]: row["text"] for row in read_jsonl(folder / f"{name}.jsonl")}
    rows = read_jsonl(COHORTS[name])
    if missing := [row["id"] for row in rows if row["id"] not in found]:
        raise Refused(f"{folder / name}.jsonl lacks {len(missing)} of {len(rows)} rows, such as {missing[0]}")
    return [found[row["id"]] for row in rows]


def stage(run: Path, arm: str, cohorts: list[str]) -> None:
    folder = run / arm
    for name in cohorts:
        source = folder / f"{name}.stage.jsonl"
        _write_jsonl(source, [{"id": row["id"], "text": text, "spelling": text}
                              for row, text in zip(read_jsonl(COHORTS[name]), texts(folder, name), strict=True)])
        invoke(source, folder / f"{name}.factory.jsonl", "text-stage", "--glossary", FACTORY)


def staged(folder: Path, name: str) -> list[str]:
    """A floating-point arm's text of one cohort after the app's text stages, bound to that text."""
    meta, *rows = read_jsonl(folder / f"{name}.factory.jsonl")
    pins = {"type": "text_stage_meta", "input_sha256": digest(folder / f"{name}.stage.jsonl"),
            "glossary_sha256": digest(FACTORY)}
    if any(meta.get(key) != value for key, value in pins.items()):
        raise Refused(f"{folder / name}.factory.jsonl is not the staged text of this arm and glossary")
    said = list(zip((row["id"] for row in read_jsonl(COHORTS[name])), texts(folder, name), strict=True))
    if [(row["id"], row["text"]) for row in read_jsonl(folder / f"{name}.stage.jsonl")] != said or (
            [row["id"] for row in rows] != [row_id for row_id, _ in said]):
        raise Refused(f"{folder / name}.factory.jsonl does not follow the arm's text")
    return [row["factory"] for row in rows]


def native(folder: Path, model_hash: str, sealed: bool) -> dict:
    """A native arm's raw and factory text of every cohort, read as `wave6.py` reads it."""
    heard = {}
    for name in names(sealed):
        if name == "accents":
            seed, *rows = read_jsonl(folder / "accents.seed.jsonl")
            if seed["model_sha256"] != model_hash or seed["manifest_sha256"] != digest(ACCENTS) or (
                    [row["id"] for row in rows] != [row["id"] for row in read_jsonl(ACCENTS)]):
                raise Refused(f"{folder}/accents.seed.jsonl: another model, manifest or order")
            heard[name] = {"raw": [row["raw_text"] for row in rows]}
        else:
            rows = wave6.load(folder, name, model_hash)[1:]
            heard[name] = {"raw": [row["raw"] for row in rows], "factory": [row["factory"] for row in rows]}
    return heard


def floating(folder: Path, sealed: bool) -> dict:
    """A floating-point arm's raw text of every cohort, and its staged text where `stage` wrote it."""
    heard = {}
    for name in names(sealed):
        heard[name] = {"raw": texts(folder, name)}
        if name in STAGED and (folder / f"{name}.factory.jsonl").exists():
            heard[name]["factory"] = staged(folder, name)
    return heard


def recordings(part: str, raw: list[str]) -> list[tuple[int, int] | None]:
    """Each recording's word errors and reference words under the leaderboard's scorer; None when it scores none."""
    found = [vcb_score.word_errors(row["acoustic"], text)
             for row, text in zip(read_jsonl(wave6.VCB[part]), raw, strict=True)]
    return [None if counted is None else (sum(counted[:3]), counted[3]) for counted in found]


def summary(heard: dict, reference: dict | None = None) -> dict:
    """What every arm reports from its text. `reference` is the arm that the technical cohorts' misses and the
    non-speech controls are compared with: shipping Granite for a native arm, the greedy text for a fused one."""
    parts = [name for name in wave6.VCB if name in heard]
    rows = [row for name in parts for row in read_jsonl(wave6.VCB[name])]
    raw = [text for name in parts for text in heard[name]["raw"]]
    vcb = {"raw": vcb_score.score_rows(rows, raw),
           "rendered": vcb_score.score_rows(rows, [render.render(text) for text in raw])}
    out = {"vcb": vcb, "all": vcb["raw"]["overall"], **{name: vcb["raw"]["by_part"][name] for name in parts}}
    general = read_jsonl(COHORTS["general"])
    out["general"] = {"raw": wave6.macro(general, heard["general"]["raw"]),
                      "rendered": wave6.macro(general, [render.render(text) for text in heard["general"]["raw"]])}
    noise = heard["noise"]["raw"]
    out["noise"] = {"nonblank_raw": sum(bool(text.strip()) for text in noise)}
    if reference:
        out["noise"]["new_raw"] = sum(bool(text.strip()) and not before.strip()
                                      for before, text in zip(reference["noise"]["raw"], noise, strict=True))
    out["cohorts"] = {}
    for name in (*wave6.TECHNICAL, *wave6.CONTROLS):
        cohort = read_jsonl(COHORTS[name])
        written, said = [row["reference"] for row in cohort], heard[name]["raw"]
        out["cohorts"][name] = {"raw_uwer": uwer(written, said),
                                "rendered_uwer": uwer(written, [render.render(text) for text in said])}
        if "factory" in heard[name] and "factory" in (reference or heard)[name]:
            staged_text = heard[name]["factory"]
            found = counts(cohort, (reference or heard)[name]["factory"], staged_text)
            out["cohorts"][name] |= {key: found[key] for key in ("hits", "misses", "new_forbidden", "forbidden")}
    accents, groups = read_jsonl(ACCENTS), {}
    for row, text in zip(accents, heard["accents"]["raw"], strict=True):
        for key in (row["corpus"], "all"):
            pair = groups.setdefault(key, ([], []))
            pair[0].append(TAG.sub(" ", row["reference"]))
            pair[1].append(text)
    out["accents"] = {key: uwer(*pair) for key, pair in sorted(groups.items())}
    return out


def endpoints(arm: dict, gap: dict | None = None) -> dict:
    """The three endpoints of the protocol read on one arm's summary. The parts that need all 300 recordings are
    None until `sealed` is read; `gap` is `wave7.part_gap` of the arm's recordings."""
    whole = "sealed" in arm
    technical = {name: arm["cohorts"][name]["rendered_uwer"] for name in wave6.TECHNICAL}
    percent, recovered = arm["all"]["wer"]["leaderboard"]["percent"], arm["all"]["recovered"]
    best = wave6.SOTA
    return {
        "jargon": {
            "leaderboard_wer_percent": percent if whole else None, "cohort_rendered_uwer": technical,
            "cohorts_under": sum(value < GOALS["cohort_uwer"] for value in technical.values()),
            "met": whole and percent < GOALS["wer_percent"] and all(
                value < GOALS["cohort_uwer"] for value in technical.values()),
        },
        "state_of_the_art": {
            "leaderboard_wer_percent": percent if whole else None, "recovered": recovered if whole else None,
            "published_best": best, "sealed_against_dev": gap,
            "met": whole and percent < best["wer_percent"] and recovered > best["recovered"]
            and bool(gap and gap["sealed_not_worse"]),
        },
        "general": {"raw_macro_uwer": arm["general"]["raw"]["macro_uwer"],
                    "met": arm["general"]["raw"]["macro_uwer"] < GOALS["general_macro_uwer"]},
    }


def fused_gates(greedy: dict, fused: dict, size: dict) -> dict:
    """The protocol's gates for the fused decoder against the greedy text of the same posteriors, with `sealed`."""
    def errors(arm):
        return sum(arm["sealed"]["wer"]["leaderboard"][kind] for kind in ("ins", "del", "sub"))

    cohorts = [fused["cohorts"][name] for name in (*wave6.TECHNICAL, *wave6.CONTROLS)]
    if any("misses" not in cohort for cohort in cohorts):
        raise Refused("the fused arm and its greedy arm need `stage` on every technical cohort and control set")
    gates = {
        "sealed": 10 * errors(fused) <= 9 * errors(greedy)
        and fused["sealed"]["recovered"] >= greedy["sealed"]["recovered"],
        "general": fused["general"]["raw"]["macro_uwer"] <= greedy["general"]["raw"]["macro_uwer"]
        and not fused["noise"]["new_raw"],
        "technical": all(fused["cohorts"][name]["misses"] <= greedy["cohorts"][name]["misses"]
                         for name in wave6.TECHNICAL)
        and not any(fused["cohorts"][name]["new_forbidden"] for name in wave6.CONTROLS),
        "size": size["under_one_gigabyte"],
    }
    return {"gates": gates, "merits_a_native_decoder": all(gates.values())}


def frozen(model: Path, weights: Path, lm: Path, setting: dict, base_setting: dict,
           pinned: dict | None = None) -> dict:
    """The digests and settings of the given candidate, and whether they are the frozen candidate's own: `pinned`,
    another protocol's in FROZEN's shape, or this one's FROZEN."""
    given = {"gguf_sha256": digest(model), "weights_sha256": digest(weights), "lm_sha256": digest(lm),
             "setting": setting, "base_setting": base_setting}
    return {**given, "is_the_frozen_candidate": given == (FROZEN if pinned is None else pinned)}


def score(run: Path, model: Path, weights: Path, lm: Path, setting: dict, base_setting: dict, sealed: bool,
          tuned: list[Path], pinned: dict | None = None, protocol: str = PROTOCOL) -> dict:
    candidate = frozen(model, weights, lm, setting, base_setting, pinned)
    if sealed and not candidate["is_the_frozen_candidate"]:
        raise Refused("`sealed` opens only for the candidate that FROZEN names, with its files and its settings")
    size = wave7.size(STOCK["model_bytes"], model.stat().st_size, lm.stat().st_size)
    heard = {"B": native(run / "B", STOCK["model_sha256"], sealed), "V": native(run / "V", digest(model), sealed)}
    heard |= {arm: floating(run / arm, sealed) for pair in FLOAT.items() for arm in pair}
    b, base = wave6.summarize(run / "B", STOCK["model_sha256"], None, sealed)
    v, _ = wave6.summarize(run / "V", digest(model), base, sealed)
    arms = {"B": summary(heard["B"]), "V": summary(heard["V"], heard["B"])}
    for greedy, fused in FLOAT.items():
        arms[greedy] = summary(heard[greedy])
        arms[fused] = summary(heard[fused], heard[greedy])
    record = {
        "protocol": protocol, "shipping_model_changed": False, "sealed_opened": sealed, "candidate": candidate,
        "inputs": {name: identity(path) for name, path in COHORTS.items()}, "factory_sha256": digest(FACTORY),
        "scorer_sha256": digest(Path(vcb_score.__file__)), "renderer_sha256": digest(Path(render.__file__)),
        "size": size, "arms": arms, "native": {"B": b, "V": v},
    }
    if tuned:  # the `beam.py tune` reports of the candidate's posteriors on `dev` and on general speech
        dev, general = (json.loads(path.read_bytes()) for path in tuned)
        record["decoder"] = {
            "rule": wave7.fused_setting(dev, general),
            "search_seconds_per_audio_second": {report["instrument"]: report["seconds_per_audio_second"]
                                                for report in (dev, general)},
        }
    gaps = {}
    if sealed:
        counted = {arm: {part: recordings(part, heard[arm][part]["raw"]) for part in wave6.VCB} for arm in arms}
        for arm in arms:
            dev, held = ([pair for pair in counted[arm][part] if pair] for part in wave6.VCB)
            gaps[arm] = wave7.part_gap(dev, held)
            if arm != "B":  # reported only: the share of shipping Granite's word errors that the arm removes
                paired = [[(old[0], new[0]) for old, new in zip(counted["B"][part], counted[arm][part], strict=True)
                           if old and new] for part in wave6.VCB]
                gaps[arm]["gain_against_B"] = wave7.gain_gap(*paired)
        record["decision"] = {
            "native": {**wave6.decide(b, v), "no_size_change": size["no_size_change"]},
            "fused_decoder": fused_gates(arms["V.float"], arms["V+LM"], size),
        }
    record["endpoints"] = {arm: endpoints(found, gaps.get(arm)) for arm, found in arms.items()}
    return record


def score_arguments(scorer: argparse.ArgumentParser) -> None:
    """The `score` command's arguments; a later protocol's tool takes the same."""
    scorer.add_argument("run", type=Path)
    scorer.add_argument("--model", type=Path, required=True, help="the candidate's GGUF")
    scorer.add_argument("--weights", type=Path, required=True, help="the candidate's weights.safetensors")
    scorer.add_argument("--lm", type=Path, required=True, help="the language model of the +LM arms")
    for key in ("alpha", "beta", "gamma"):
        scorer.add_argument(f"--{key}", type=float, required=True)
    scorer.add_argument("--base-setting", type=float, nargs=3, required=True, metavar=("ALPHA", "BETA", "GAMMA"),
                        help="the stock checkpoint's setting, of the B+LM arm")
    scorer.add_argument("--beam", type=int, default=16)
    scorer.add_argument("--tuned", type=Path, nargs=2, default=[], metavar=("DEV", "GENERAL"),
                        help="the candidate's `beam.py tune` reports: the record tells the rule's setting")
    scorer.add_argument("--sealed", action="store_true", help="open the sealed part for the frozen candidate")
    scorer.add_argument("--output", type=Path, required=True)


def settings(args: argparse.Namespace) -> tuple[dict, dict]:
    """The candidate's decoder setting and the stock checkpoint's, as `score` was given them."""
    chosen = {key: getattr(args, key) for key in ("alpha", "beta", "gamma", "beam")}
    return chosen, {**dict(zip(("alpha", "beta", "gamma"), args.base_setting, strict=True)), "beam": args.beam}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="stage", required=True)
    listing = commands.add_parser("cohorts", help="print each cohort's name and manifest")
    listing.add_argument("--sealed", action="store_true", help="also the sealed part")
    chooser = commands.add_parser("setting", help="the one decoder setting from two `beam.py tune` reports")
    chooser.add_argument("--dev", type=Path, required=True)
    chooser.add_argument("--general", type=Path, required=True)
    run = commands.add_parser("measure", help="decode cohorts natively for arm B or V")
    run.add_argument("run", type=Path)
    run.add_argument("arm", choices=("B", "V"))
    run.add_argument("--model", type=Path, help="the candidate's GGUF; omit for shipping Granite (arm B)")
    run.add_argument("--cohorts", nargs="+", choices=COHORTS, default=list(COHORTS))
    stager = commands.add_parser("stage", help="the app's text stages over a floating-point arm's text")
    stager.add_argument("run", type=Path)
    stager.add_argument("arm", choices=[arm for pair in FLOAT.items() for arm in pair])
    stager.add_argument("--cohorts", nargs="+", choices=STAGED, default=list(STAGED))
    score_arguments(commands.add_parser("score", help="write the record from completed files"))
    table = commands.add_parser("explore", help="list every exploration run's floating-point scores")
    table.add_argument("runs", type=Path, help="the folder of run folders")
    table.add_argument("--notes", type=Path, help="JSON object: run folder name to how it was derived")
    table.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.stage == "cohorts":
        for name in names(args.sealed):
            print(name, COHORTS[name])
    elif args.stage == "setting":
        print(json.dumps(wave7.fused_setting(json.loads(args.dev.read_bytes()), json.loads(args.general.read_bytes()))))
    elif args.stage == "measure":
        if (args.arm == "B") != (args.model is None):
            parser.error("arm B is shipping Granite; arm V needs --model")
        measure(args.run, args.arm, args.model, args.cohorts)
    elif args.stage == "stage":
        stage(args.run, args.arm, args.cohorts)
    elif args.stage == "explore":
        rows, unscored = wave6.explore(args.runs, args.notes)
        write(args.output, {"protocol": PROTOCOL, "runs": rows, "unscored": unscored})
    else:
        try:
            write(args.output, score(args.run, args.model, args.weights, args.lm, *settings(args), args.sealed,
                                     args.tuned))
        except Refused as error:
            parser.exit(2, f"wave8.py: {error}\n")
