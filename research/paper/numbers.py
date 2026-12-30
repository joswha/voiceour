"""The measured results of the paper, read from the committed evidence. The text names a key for each of them.

    python3 research/paper/numbers.py            writes research/paper/numbers.json
    python3 research/paper/numbers.py --check    fails if the committed file is not what the evidence gives

Run from the repository root; standard library only. Numbers of other publications stand in `CITED` with their source.
"""

import json
import re
import sys
from pathlib import Path

RESULTS, RECORD = Path("benchmarks/results"), Path("docs/benchmarks.md")
OUT = Path(__file__).resolve().parent / "numbers.json"
KINDEST, RENDERED = "cheaper form of each entity, lead", "written text, both through the research renderer, lead"
EXACT = "exact written form, case counts"
CITED = {  # https://besimple.ai/blogs/inkling-post-training and the abstract of https://arxiv.org/abs/2608.28916
    "inkling_values": "1,405",
    "inkling_complete": "237",
    "paper_values": "91.8%",
    "paper_complete": "68.7%",
    "paper_wer": "5.9%",
    "paper_best_wer": "4.3%",
}
MONSOON = "8c503bf1caf44bcc137dc1841d14a6d03584e29a"  # the commit that registered this test


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_bytes())


def recorded(pattern: str) -> str:
    """A number that only the running record states; the pattern must fit exactly one place."""
    (found,) = re.findall(pattern, " ".join(RECORD.read_text(encoding="utf-8").split()))
    return found


def pct(x: float, digits: int = 2) -> str:
    return f"{x:.{digits}f}%"


def signed(x: float, digits: int = 2) -> str:
    text = f"{x:+.{digits}f}"
    return text[1:] if float(text) == 0 else text.replace("-", "−")


def span(ends: list[float], digits: int = 2) -> str:
    """An interval of a rate."""
    return f"{ends[0]:.{digits}f} to {ends[1]:.{digits}f}"


def change(ends: list[float], digits: int = 2) -> str:
    """An interval of a difference."""
    return f"{signed(ends[0], digits)} to {signed(ends[1], digits)}"


def power(x: float) -> str:
    digits, exponent = f"{x:.1e}".split("e-")
    return f"{digits} × 10⁻{'⁰¹²³⁴⁵⁶⁷⁸⁹'[int(exponent)]}"


def count(x: int) -> str:
    return f"{x:,}"


def developer() -> dict:
    doc = load("20261225-agentbench-w11-second-confirmation")
    parts, controls = doc["voicecodebench"], load("20261230-agentbench-w13-controls")
    out = {}
    for key, name in (("all", "all 300"), ("sealed", "sealed"), ("dev", "developer part, chosen on")):
        part = parts[name]
        for who in ("pair", "shipping"):
            x, ends = part[who], part.get("ci95", {})
            out[f"{key}_{who}"] = {
                "wer": pct(x["word_error_percent"]),
                "edits": count(x["word_edits"]),
                "words": count(x["reference_words"]),
                "values": count(x["values"]),
                "of": count(x["of"]),
                "values_percent": pct(x["values_percent"]),
                "complete": x["complete_recordings"],
                "recordings": part["recordings"],
                "complete_percent": pct(100 * x["complete_recordings"] / part["recordings"], 1),
                **(
                    {"wer_ci": span(ends["word_error"][who]), "values_ci": span(ends["values_percent"][who])}
                    if ends
                    else {}
                ),
            }
    sealed = parts["sealed"]
    out["share_of_shipping"] = pct(100 * sealed["pair"]["word_edits"] / sealed["shipping"]["word_edits"], 0)
    gain = sealed["pair"]["values_percent"] - sealed["shipping"]["values_percent"]
    out["values_gain"] = f"{gain:.1f}"
    out["values_gain_ci"] = span(sealed["ci95"]["values_percent"]["difference"], 1)
    alone = parts["the pair without its judges, sealed"]
    out["no_judges"] = {
        "edits": alone["word_edits"],
        "wer": pct(alone["word_error_percent"]),
        "values": alone["values"],
    }

    field = controls["public_field"]["runs"]
    small = [r for r in field if r["parameters"] and r["parameters"] <= 1.3e9]

    def best(runs: list[dict]) -> dict:
        return {
            "wer": pct(min(r["word_error_percent"] for r in runs)),
            "values": count(max(r["values"] for r in runs)),
            "complete": max(r["complete"] for r in runs),
            "runs": len(runs),
        }

    out["field"], out["small"] = best(field), best(small)
    out["unknown_size"] = sum(r["parameters"] is None for r in field)

    def row(r: dict) -> dict:
        return {
            "run": r["run"],
            "wer": pct(r["word_error_percent"]),
            "values": count(r["values"]),
            "complete": r["complete"],
            "parameters": None if r["parameters"] is None else f"{r['parameters'] / 1e9:.2f}",
        }

    named = {r["run"]: r for r in field}
    out["lowest"], out["most_values"] = (
        row(min(field, key=lambda r: r["word_error_percent"])),
        row(max(field, key=lambda r: r["values"])),
    )
    out["start"], out["public_shipping"] = (
        row(named["qvac-TranscribePsy2-0.6B"]),
        row(named["ibm-granite-granite-speech-5.0-470m-turboctc"]),
    )
    staged = parts["sealed, after the app's repaired text stages"]
    out["after_stages"] = {
        who: {"wer": pct(staged[who]["word_error_percent"]), "values": staged[who]["values"]}
        for who in ("pair", "shipping")
    }
    first = load("20261222-agentbench-w11-transducer-language")["base"]["report"]["developer"]["scores"]
    whole_lists = controls["whole_text_lists"]["dev"]
    steps = [
        (first[1]["errors"], first[1]["recovered"]),
        (first[13]["errors"], first[13]["recovered"]),
        *((x["edits"], x["values"]) for x in (whole_lists["lists"]["1"], whole_lists["local, no families"])),
        (
            parts["developer part, chosen on"]["pair"]["word_edits"],
            parts["developer part, chosen on"]["pair"]["values"],
        ),
    ]
    out["steps"] = [
        {"edits": int(a), "values": int(b), "less": int(steps[k - 1][0] - a) if k else None}
        for k, (a, b) in enumerate(steps)
    ]
    tech = load("20261230-agentbench-w13-rescoring")["open_part_by_domain"]["technical_it_dev"]
    out["technical"] = {
        "recordings": tech["recordings"],
        "values": tech["values"],
        **{
            who: {"wer": pct(100 * tech[who][0] / tech["words"]), "values": tech[who][1]}
            for who in ("pair", "shipping")
        },
    }
    head = load("20261230-agentbench-w12-selection")["headroom"]["dev"]
    out["answers"] = {
        "edits": int(head["hindsight"]["edits"]),
        "missed": 440 - int(head["hindsight"]["values"]),
        "from_edits": int(head["replay"]["edits"]),
        "from_missed": 440 - int(head["replay"]["values"]),
    }
    out["judges_less"] = alone["word_edits"] - sealed["pair"]["word_edits"]
    out["judges_values"] = sealed["pair"]["values"] - alone["values"]
    out["lost_before"], out["held_before"] = (
        recorded(r"For \d+ of the (\d+) values that this search loses"),
        recorded(r"For (\d+) of the \d+ values that this search loses"),
    )
    sounds = doc["made_sounds_with_words"]
    out["sounds"] = {
        "pair": sum(sounds["pair"].values()),
        "shipping": sum(sounds["shipping"].values()),
        "of": sum(sounds["of"].values()),
    }
    points = [
        [r["word_error_percent"], r["values"], 0 if r["parameters"] is None else 1 if r["parameters"] <= 1.3e9 else 2]
        for r in field
    ]
    out["points"] = points
    out["pair_point"] = [parts["all 300"]["pair"]["word_error_percent"], parts["all 300"]["pair"]["values"]]
    out["shipping_point"] = [parts["all 300"]["shipping"]["word_error_percent"], parts["all 300"]["shipping"]["values"]]

    speakers = controls["speakers_and_intervals"]["word errors"]
    whole = parts["all 300"]
    ratio, top = speakers["half width ratio, upper"], whole["ci95"]["word_error"]["pair"][1]
    out["speaker"] = {
        "ratio": f"{ratio:.2f}",
        "upper": pct(whole["pair"]["word_error_percent"] + ratio * (top - whole["pair"]["word_error_percent"])),
    }
    ours, judge = controls["values_in_public_runs"]["stand_in"], controls["values_in_public_runs"]["official_judge"]
    out["coverage"] = {
        "runs": ours["public runs"],
        "misses": ours["native pair misses"],
        "in_no_run": judge["of them in no run by the stand-in"],
        "judged_runs": judge["runs"],
        "none_by_judge": judge["values that no run holds: judge, stand-in, both"][0],
        "any_run": judge["held by any run, judge"],
        "best_run": judge["best run by the judge"],
        "agreement": pct(100 * judge["agreement of stand-in and judge"], 1),
        "agreement_sealed": recorded(r"where it was tuned, and on ([\d.]+%) of `sealed` decisions"),
        "best_by_our_rules": recorded(r"the best published run counts ([\d,]+) against an official 1,337"),
    }
    script, other = controls["scoring_choices"]["script"], controls["scoring_choices"]["other references"]

    def fewer(x: dict) -> dict:
        return {
            "value": pct(x["fewer errors, %"]["value"], 0),
            "ci": span(x["fewer errors, %"]["speakers redrawn 95%"], 0),
        }

    raw, cheap, rendered = (other[k] for k in ("written text, lead", KINDEST, RENDERED))
    out["ways"] = {
        "script": fewer(script["lead, joined"]),
        "kindest": fewer(cheap),
        **{
            f"{name}_{who}": pct(row[f"{key} %"]["value"])
            for name, row in (("written", raw), ("rendered", rendered))
            for who, key in (("pair", "P"), ("shipping", "B"))
        },
    }
    missed = controls["scoring_choices"]["entities missed"]
    out["exact"] = {
        f"{name}_{who}": missed[key]["denominator"] - missed[key]["errors"][arm]
        for name, key in (("raw", EXACT), ("rendered", f"{EXACT}, both through the research renderer"))
        for who, arm in (("pair", "P"), ("shipping", "B"))
    }
    harm = doc["do_the_judges_earn_their_place"]["exact_misses"]["reserve"]
    out["harm"] = [harm["without"], harm["with_judges"]]
    return out


def lists() -> dict:
    """Whole texts, each scored completely, against the local choice."""
    doc = load("20261230-agentbench-w13-rescoring")
    dev, short, given = doc["developer"], doc["december"], doc["alternatives_that_the_local_choice_scores"]
    found = load("20261230-agentbench-w13-controls")["whole_text_lists"]
    whole, local = dev["whole texts"], dev["local choice"]
    return {
        "line": [[int(n), x["edits"]] for n, x in whole.items()],
        **{f"n{n}": {"edits": int(whole[n]["edits"]), "values": int(whole[n]["values"])} for n in ("1", "64", "1024")},
        "edits": int(local["edits"]),
        "values": int(local["values"]),
        "scored": f"{given['developer'] / dev['recordings']:.0f}",
        "spans": f"{found['dev']['places']['mean']:.0f}",
        "open": f"{dev['places with a choice']['mean']:.0f}",
        "millions": f"{dev['places with a choice']['median combinations'] / 1e6:.0f}",
        "short_open": f"{short['places with a choice']['mean']:.0f}",
        "short_local": pct(short["local choice"]["december"]),
        "short_64": pct(short["whole texts"]["64"]["december"]),
        "short_changed": short["whole texts"]["64"]["texts other than local"],
        "short_clips": count(short["recordings"]),
        "again": {k: int(dev["the 64 best by local totals, scored whole"][k]) for k in ("edits", "values")},
    }


def judges() -> dict:
    rules = load("20261224-agentbench-w11-native-pair")["rules, one taken away at a time"]["P"]
    names = (
        ("granite", "without Granite as judge"),
        ("model", "without the language model"),
        ("charge", "without the charge for lost words"),
    )
    out = {}
    for key, name in names:
        a, b = (
            rules["dev"][name]["minus the complete system"]["cost"],
            rules["general"][name]["minus the complete system"]["december"],
        )
        out[key] = {
            "cost": signed(a[0], 0),
            "cost_ci": change(a[1:], 0),
            "december": signed(b[0]),
            "december_ci": change(b[1:]),
        }
    return out


def gap(x: dict) -> dict:
    """A paired difference: the number, its interval and both for a plot."""
    ends = x["ci95"]
    return {
        "change": signed(x["difference"]),
        "ci": change(ends),
        "less": pct(-x["difference"])[:-1],
        "bar": [x["difference"], *ends],
    }


def ordinal(k: int) -> str:
    return f"{k}{'th' if 10 < k % 100 < 14 else {1: 'st', 2: 'nd', 3: 'rd'}.get(k % 10, 'th')}"


def general() -> dict:
    w11 = load("20261225-agentbench-w11-second-confirmation")["independent_general_test"]["nine, decides"]
    monsoon = load("20261230-agentbench-w12-transfer")["monsoon"]["scores"]
    cohorts = load("20261225-agentbench-w11-final-confirmation")
    public = load("20261230-agentbench-w12-selection")["public"]
    third = load("20261230-agentbench-w13-third-reader")["test"]
    against = monsoon["P"]["vs_B"]
    out = {
        "nine": {
            "pair": pct(w11["arm"]),
            "shipping": pct(w11["B"]),
            **gap({"difference": w11["difference"], "ci95": w11["difference_ci95"]}),
        },
        "monsoon": {
            "pair": pct(monsoon["P"]["percent"]),
            "shipping": pct(monsoon["B"]["percent"]),
            "best": pct(public["monsoon_leader"]["mons"]["wer"]),
            "runs": public["monsoon_scores"],
            **gap({"difference": against["delta"], "ci95": against["ci95"]}),
        },
        "six": {
            "pair": pct(third["systems"]["P"]["mean of six"]),
            "shipping": pct(third["systems"]["B"]["mean of six"]),
            "clips": count(third["clips"]),
            **gap(third["P - B"]["six"]),
        },
    }
    for key, name in (
        ("eight", "mean_of_the_eight"),
        ("known", "six_cohorts_of_the_known_speaker"),
        ("others", "two_cohorts_of_other_voices"),
    ):
        x = cohorts[name]
        out[key] = {
            "pair": pct(x["pair"]),
            "shipping": pct(x["shipping"]),
            **gap({"difference": x["difference"], "ci95": x["difference_ci95"]}),
        }
    goal = load("20261230-agentbench-w13-general-goal")["systems"]
    out["goal"] = {
        **{k: pct(goal[v]["full"]) for k, v in (("pair", "P"), ("shipping", "B"), ("vote", "T"), ("four", "small"))},
        "rise": f"{w11['arm'] - goal['P']['full']:.2f}",
    }
    ami = {k: third["systems"][k]["by corpus"]["ami"] for k in "PB"}
    out["ami"] = {
        "pair": count(ami["P"]["dropped"]),
        "shipping": count(ami["B"]["dropped"]),
        "words": count(ami["P"]["words"]),
    }
    return out


def votes() -> dict:
    """The two registered tests: a third reader on six corpora, then votes of four and five on LibriSpeech and AMI."""
    doc, second = load("20261230-agentbench-w13-third-reader"), load("20261230-agentbench-w13-vote")
    one, two = doc["test"], second["test"]
    names = {
        "ls-clean": "LibriSpeech clean",
        "ls-other": "LibriSpeech other",
        "ami": "AMI, headsets",
        "earnings22": "Earnings-22",
        "voxpopuli": "VoxPopuli",
        "fleurs": "FLEURS",
    }
    who = (("shipping", "B"), ("nano", "O"), ("pair", "P"), ("vote", "T"))
    first = {
        "clips": count(one["clips"]),
        "asked": pct(100 * doc["open"]["recordings_that_need_the_third_reader"]["general"]["share"], 0),
        "rows": [
            {
                "name": label,
                **{k: pct(one["systems"][v]["by corpus"][c]["percent"]) for k, v in who},
                **gap(one["T - P"]["by corpus"][c]),
            }
            for c, label in names.items()
        ],
        "mean": {
            "name": "Mean of six",
            **{k: pct(one["systems"][v]["mean of six"]) for k, v in who},
            **gap(one["T - P"]["six"]),
        },
        "shipping_five": gap(one["T - B"]["five"]),
        "pair_shipping": gap(one["P - B"]["six"]),
        "pair_three": pct(sum(one["P - B"]["by corpus"][c]["difference"] for c in ("ls-clean", "ls-other", "ami")) / 3)[
            :-1
        ],
        "dropped": one["changes"]["passages of two or more words dropped, new"],
        "restored": one["changes"]["removed"],
    }
    public, ami, d = two["public runs, three"], two["public runs, ami"], two["differences"]
    best = next(iter(public["best"]))
    rates = {**{k: two["systems"][k] for k in ("V", "small", "B", "T", "P")}, "best": two["systems"]["C03"]}
    if best != "CohereLabs-cohere-transcribe-03-2026" or next(iter(ami["best"])) != "ishiki-labs-ishiki-asr-1.0":
        sys.exit("the best public run is another one: change the text")
    members = second["members"]["half_a"]
    return {
        "first": first,
        "second": {
            "clips": count(two["clips with all voters"]),
            "runs": public["runs"],
            "ami_runs": ami["runs"],
            "clips_read": count(two["clips read"]),
            "rows": {
                k: {
                    "mean": pct(v["mean"]),
                    "corpora": [pct(x) for x in v["by corpus"].values()],
                    "place": ordinal(public["place"][k]) if k in public["place"] else "",
                }
                for k, v in rates.items()
            },
            "without_pair": pct(two["systems"]["V without P"]["mean"]),
            "best": gap(d["V - C03"]["three"]),
            "best_ami": gap(ami["V - best"]),
            "best_ami_wer": pct(next(iter(ami["best"].values()))),
            "small": gap(d["small - B"]["three"]),
            "small_best": gap(d["small - C03"]["three"]),
            "third": gap(d["T - P"]["three"]),
            "pair": gap(d["P - B"]["three"]),
            "small_best_less": f"{-d['small - C03']['three']['difference']:.3f}",
            "without_change": signed(-d["V - V without P"]["three"]["difference"]),
            "sets_least": pct(members["least"], 1),
            "sets_most": pct(members["most"], 1),
            "sets": second["members"]["sets"],
            "sets_ahead": members["sets_below_it"],
            "speakers": two["groups"]["ami"],
        },
    }


def references() -> dict:
    doc = load("20261230-agentbench-w13-vote")["references"]
    places = doc["places on corrected references of the ten best on original ones"]
    systems = {
        k: {
            **{r: pct(doc["systems"][v][r]["percent"]) for r in ("original", "corrected")},
            **{f"{r}_place": ordinal(doc["systems"][v][r]["place"]) for r in ("original", "corrected")},
            "point": [doc["systems"][v][r]["percent"] for r in ("original", "corrected")],
        }
        for k, v in (("pair", "P"), ("shipping", "B"), ("nano", "O"), ("vote", "V"))
    }
    points = list(doc["runs"].values())
    return {
        "clips": doc["clips"],
        "apart": pct(doc["original against corrected references, percent"], 1),
        "runs": doc["public runs"],
        "correlation": f"{doc['rank correlation of the public runs, original and corrected']:.2f}",
        "systems": systems,
        "from": min(places),
        "to": max(places),
        "points": points,
        "outside": sum(a > 10 or b > 8 for a, b in points),
        "inside": sum(a <= 10 and b <= 8 for a, b in points),
        "original": gap(doc["differences"]["P - B"]["original"]),
        "corrected": gap(doc["differences"]["P - B"]["corrected"]),
    }


def cuts() -> dict:
    w12, w13 = load("20261230-agentbench-w12-stream"), load("20261230-agentbench-w13-earliest-cut")
    by = w12["by length"]
    rows = [
        {
            "length": k[0].upper() + k[1:],
            "recordings": by[k]["recordings"],
            "whole": f"{by[k]['stop p50 ms']['whole']:,.0f}",
            "early": f"{by[k]['stop p50 ms']['early']:,.0f}",
        }
        for k in ("up to 90 s", "90 to 112.5 s", "112.5 to 480 s", "480 s and more")
    ]
    gpu, long = w13["gpu"], by["480 s and more"]
    cutting = load("20261224-agentbench-w11-long-dictations")["developer set"]
    real = w13["real_ends"]["kinds"]["real"]["certain after, s"]
    certain = real["all"]
    return {
        "rows": rows,
        "edits_whole": cutting["P-third-mean, whole"]["edits"],
        "edits_cut": cutting["P-third-mean, cut"]["edits"],
        "long_wall": pct(100 * (long["all work, early over whole"]["wall"] - 1), 0),
        "long_cpu": pct(100 * (long["all work, early over whole"]["cpu"] - 1), 0),
        "fixed": f"{gpu['stop p50 ms over recordings']['fixed']:.0f}",
        "sure": f"{gpu['stop p50 ms over recordings']['sure']:.0f}",
        "best": f"{gpu['stop, new over W12']['best']:.2f}",
        "worst": f"{gpu['stop, new over W12']['worst']:.2f}",
        "certain_before": gpu["certain before the stop"],
        "wall": pct(100 * (gpu["all work, new over W12"]["wall"] - 1), 0),
        "cpu": pct(100 * (gpu["all work, new over W12"]["cpu"] - 1), 0),
        "late": len(gpu["by recording"]),
        "late_natural": sum(not k.startswith("stream-") for k in gpu["by recording"]),
        "late_joined": sum(k.startswith("stream-") for k in gpu["by recording"]),
        "recordings": sum(r["recordings"] for r in rows),
        "ends_tried": recorded(r"Every one of ([\d,]+) stops on short pieces"),
        "certificate_ms": recorded(r"One certificate takes ([\d.]+) ms"),
        "rows_same": gpu["rows"],
        "stored": certain["pieces"],
        "average": f"{certain['mean']:.1f}",
        "at_once": certain["at 90 s + 1 sample"],
        "joined": real["joined"]["pieces"],
    }


def training() -> dict:
    a = load("20261230-agentbench-w12-training")["cuda"]
    b = load("20261230-agentbench-w12-gradient")["profile"]
    c = load("20261230-agentbench-w12-updates")
    sets = load("20261230-agentbench-w13-rescoring")["training_sets"]
    hours, second = sets["transducer"], sets["granite_specialist"]
    worst = max(x["mixed-linear"]["loss"] for x in a["accuracy"].values())
    raw = max(x["mixed-raw"]["loss"] for x in a["accuracy"].values())
    nodes, kept = (sum(x[k] for x in a["accuracy"].values()) for k in ("nodes", "kept"))
    seconds = {k: sum(v["seconds"]) for k, v in c["scores"].items()}
    return {
        "first_pass": f"{a['joint']['mixed']['speedup']:.2f}",
        "step": pct(100 * a["step_gain"], 1),
        "nodes": count(nodes),
        "kept": count(kept),
        "kept_percent": pct(100 * kept / nodes, 1),
        "loss_error": power(worst),
        "loss_error_raw": power(raw),
        "both": pct(100 * (1 - b["timing"]["backward"]["seconds"] / b["timing"]["original"]["seconds"]), 1),
        "loss_alone": pct(100 * (1 - b["timing"]["control"]["seconds"] / b["timing"]["original"]["seconds"]), 1),
        "layout": f"{a['joint']['lean']['speedup']:.2f}",
        "original_seconds": f"{seconds['original']:.2f}",
        "both_seconds": f"{seconds['both']:.2f}",
        "saved": pct(100 * (1 - c["time_ratio"]), 1),
        "held_gap": pct(100 * abs(1 - c["held_ratio"]), 3),
        "cosine": f"{c['cosine']:.6f}",
        "hours": f"{hours['hours']:.0f}",
        "hours_real": f"{hours['real_speech_collections']:.0f}",
        "hours_made": f"{hours['synthesized_scripts']:.0f}",
        "hours_technical": f"{hours['real_technical_sentences']:.1f}",
        "hours_general": f"{hours['general_training_partitions']:.1f}",
        "hours_silent": f"{hours['sounds_without_speech']:.1f}",
        "hours_granite": f"{second['ctc_hours']:.0f}",
        "hours_replay": f"{second['replay_hours']:.0f}",
    }


def size_and_speed() -> dict:
    doc = load("20261225-agentbench-w11-second-confirmation")
    slow = load("20261225-agentbench-w11-older-macs-timing")["by length of the clips in seconds"]
    files = load("20261224-agentbench-w11-native-pair")["candidates"]["P"]["files"]
    long = load("20261224-agentbench-w11-long-dictations")
    held, work = long["memory"], long["multiply-adds of the matrix products for a second of speech, thousand millions"]
    off = {k: v for k, v in slow.items() if k.endswith("-off")}
    out = {
        "files": {k: f"{v['bytes'] / 1e6:.1f}" for k, v in files.items()},
        "memory": {
            "whole": f"{held['P without a cut, by minutes']['5.46']:.1f}",
            "cut": f"{held['P on 32.2 minutes, by the length limit in seconds']['90']:.1f}",
            "shipping": f"{held['shipping Granite, by minutes']['32.2']:.1f}",
        },
        "work": f"{work['pair against Granite']:.2f}",
        "off95": f"{off['5-off']['p95'][0] / off['5-off']['p95'][1]:.2f}",
        "total": f"{doc['size']['total_bytes'] / 1e6:.1f}",
        "p95": [f"{doc['latency_ms'][k]['p95']:.1f}" for k in ("pair", "shipping")],
        "clips": doc["latency_ms"]["clips"],
        "rest": [
            f"{doc['latency_ms']['after_300_ms_of_rest_reported_only'][k]['p95']:.1f}" for k in ("pair", "shipping")
        ],
    }
    out["lengths"] = [
        {
            "seconds": f"{v['median_s']:.1f}",
            "p50": [f"{x:.0f}" for x in v["p50"]],
            "p95": [f"{x:.0f}" for x in v["p95"]],
            "ratio50": f"{v['p50'][0] / v['p50'][1]:.2f}",
            "ratio95": f"{v['p95'][0] / v['p95'][1]:.2f}",
        }
        for k, v in slow.items()
        if k.endswith("-on")
    ]
    return out


def failures() -> dict:
    w12, more = load("20261230-agentbench-w12-transfer"), load("20261230-agentbench-w13-controls")
    chosen = load("20261230-agentbench-w12-selection")["selection"]
    pick, wide = chosen["dev"], chosen["general"]
    remix = load("20261230-agentbench-w12-remix")["evaluation"]["arms"]
    panel, names = more["panel_of_public_recognizers"]["systems"], more["decoy_names"]["sets"]
    dev, fit = w12["native"]["dev"], w12["calibration"]["dev"]

    def strings(arm: dict) -> int:
        spoken = arm["randomized"]
        return arm["callers"]["postcode"][0] + spoken["digits"]["exact"] + spoken["spelling"]["exact"]

    won = [names[k]["winners, names and decoys"]["score at least -1000000000.0"] for k in ("tech", "dev")]
    first, best = panel["P"]["synthetic"]["missed"], panel["witness"]["synthetic"]["missed"]
    return {
        "continuation": [dev["base spoken"]["values"], dev["pilot spoken"]["values"]],
        "calibration": [fit["replay"]["edits"], fit["calibrated"]["edits"]],
        "code_model": [
            pick["replay"]["cost"] - pick["code"]["cost"],
            f"{wide['replay']['without_vox'] - wide['code']['without_vox']:.2f}",
        ],
        "cohere": [pick["replay"]["values"], pick["witness"]["values"]],
        "remix": [strings(remix["base"]), strings(remix["sham"]), strings(remix["remix"])],
        "panel": [
            signed(panel["witness"]["minus pair"]["old"]["delta"]),
            signed(panel["equal"]["minus pair"]["old"]["delta"]),
            first,
            best,
        ],
        "decoys": [sum(x[0] for x in won), sum(x[1] for x in won)],
        "names": f"{w12['name_writing']['stop rules']['primary gain at least 2.5'][0]:.1f}",
        "hindsight": pct(more["panel_of_public_recognizers"]["with_the_answers"]["local places, greedy"]["macro"]),
        "equal": pct(panel["equal"]["macros"]["old"]),
    }


def labels() -> dict:
    """Words that the labels of the training speech drop with nothing in their place, on open sets with a reference."""
    sets = load("20261223-agentbench-w11-joint-teacher")["lost_words"]["open_sets"].values()
    return {
        "dropped": sum(x["lost"]["other"] for x in sets),
        "said": sum(x["of_them_in_reference"]["other"] for x in sets),
    }


def commits() -> dict:
    return {
        "w11": load("20261225-agentbench-w11-second-confirmation")["inputs"]["commit_of_both"],
        "monsoon": MONSOON,
        "third": load("20261230-agentbench-w13-third-reader")["protocol"]["commit"],
        "votes": load("20261230-agentbench-w13-vote")["protocol"]["commit"],
    }


def build() -> dict:
    return {
        "developer": developer(),
        "lists": lists(),
        "judges": judges(),
        "general": general(),
        "votes": votes(),
        "references": references(),
        "cuts": cuts(),
        "training": training(),
        "speed": size_and_speed(),
        "failures": failures(),
        "labels": labels(),
        "cited": CITED,
        "commits": commits(),
    }


if __name__ == "__main__":
    text = json.dumps(build(), indent=1, ensure_ascii=False) + "\n"
    if "--check" in sys.argv:
        if OUT.read_text(encoding="utf-8") != text:
            sys.exit("numbers.json is not what the evidence gives: run research/paper/numbers.py")
        print("numbers.json matches the evidence")
    else:
        OUT.write_text(text, encoding="utf-8")
        print(f"wrote {OUT.name}, {len(text)} bytes")
