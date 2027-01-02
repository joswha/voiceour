"""The measured results of the paper, read from the committed evidence. The text names a key for each of them.

    python3 research/answer-key/numbers.py            writes research/answer-key/numbers.json
    python3 research/answer-key/numbers.py --check    fails if the committed file is not what the evidence gives

Run from the repository root; standard library only.
"""

import json
import sys
from pathlib import Path

RESULTS, OUT = Path("benchmarks/results"), Path(__file__).resolve().parent / "numbers.json"
HALVES = ("first half", "second half")
SETS = {
    "ls-clean": "LibriSpeech clean", "ls-other": "LibriSpeech other", "ami": "AMI", "giga": "GigaSpeech",
    "spgi": "SPGISpeech", "e22-corrected": "Earnings22, corrected", "vox-corrected": "VoxPopuli, corrected",
    "vox-corrected/original key": "VoxPopuli, original",
}
ORDER = ("ls-other", "e22-corrected", "vox-corrected", "ls-clean", "ami", "spgi", "giga", "vox-corrected/original key")
FIVE = ("ami", "giga", "spgi", "e22-corrected", "vox-corrected")


def load(name: str) -> dict:
    return json.loads((RESULTS / f"20261231-agentbench-{name if name == 'w15' else 'w14-' + name}.json").read_bytes())


def num(x: float, digits: int = 2) -> str:
    text = f"{x:.{digits}f}"
    return (text[1:] if float(text) == 0 and text.startswith("-") else text).replace("-", "−")


def signed(x: float, digits: int = 2) -> str:
    text = f"{x:+.{digits}f}"
    return text[1:] if float(text) == 0 else text.replace("-", "−")


def with_range(v: list[float], digits: int = 2, show=num) -> str:
    """A value and its interval: 0.92 (0.89 to 0.95)."""
    return f"{show(v[0], digits)} ({show(v[1], digits)} to {show(v[2], digits)})"


def pct(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}%"


def halves(make) -> dict:
    return {"first": make(HALVES[0]), "second": make(HALVES[1])}


def order_without_key(d: dict) -> dict:
    def vox(h: str) -> dict:
        rank, judges = d["voxpopuli"][h]["rank correlation with the corrected key"], d["voxpopuli"][h]["judges"]
        whole = lambda x: x["full_sample_panels_mean"] if isinstance(x, dict) else x[0]  # noqa: E731
        return {
            "crowd": with_range(rank["under5"]["judge"]), "official": with_range(rank["under5"]["official"]),
            "gain": with_range(rank["under5"]["gain"]), "crowd_all": num(rank["all"]["judge"][0]),
            "official_all": num(rank["all"]["official"][0]),
            "best20_crowd": num(rank["aa_20"]["judge"][0]), "best20_official": num(rank["aa_20"]["official"][0]),
            "best20_gain": with_range(rank["aa_20"]["gain"], show=signed),
            "families": num(whole(judges["equal_external_families"]["judge"])),
            "weak": num(whole(judges["weak"]["judge"])), "old": num(whole(judges["old"]["judge"])),
            "single": num(judges["best_disjoint"]["judge"][0]),
            "random": {k: num(judges[f"random_{k}"]["judge"]["panel_percentiles"][1]) for k in ("3", "5", "10", "20")},
            "random_low": {k: num(judges[f"random_{k}"]["judge"]["panel_percentiles"][0]) for k in ("3", "5", "10", "20")},
        }

    six, new = d["earnings22"]["second half"]["six calls"], d["gates"]["A2"]["found"]
    earnings = {
        "rev": num(six["pooled"]["rev_rho"]), "crowd": num(six["pooled"]["crowd_rho"]),
        "gain": with_range(new["six calls, blocks"], show=signed), "new": signed(new["second half"]),
        "calls": " to ".join(signed(x) for x in new["six calls, whole calls redrawn (not a gate)"]),
        "rev_error": pct(d["earnings22"]["second half"]["pooled"]["rev_wer_pct"]),
        "rev_place": d["earnings22"]["second half"]["pooled"]["rev_crowd_place"],
        "aa_place": d["earnings22"]["second half"]["pooled"]["aa_crowd_place"],
    }

    def private(h: str) -> dict:
        x = d["private scores"][h]
        one = x["one yardstick from all five sets"]
        row = lambda s: {  # noqa: E731
            "key": num(s["key"][0]), "crowd": num(s["crowd"][0]),
            "gain": with_range([s["crowd minus key"][0], *s["crowd minus key"][1]], show=signed)}
        return {
            "rows": {SETS[k]: row(x["sets"][k]) for k in FIVE},
            "vox_original": row(x["sets"]["vox-corrected with the original key"]),
            "mean_gain": with_range([x["mean of the five differences"][0], *x["mean of the five differences"][1]], show=signed),
            "all_key": num(one["key"][0], 3), "all_crowd": num(one["crowd"][0], 3),
            "all_gain": with_range([one["crowd minus key"][0], *one["crowd minus key"][1]], 3, signed),
        }

    m = d["multilingual"]["M1"]["crowd"]
    languages = {
        "key": num(d["multilingual"]["M1"]["mean key"], 3), "crowd": num(d["multilingual"]["M1"]["mean crowd"], 3),
        "gain": with_range([m["mean difference"], *m["interval, languages redrawn"]], 3, signed),
        "pairs": m["of"], "languages": len(m["per language"]), "sets": len(d["multilingual"]["sets"]),
    }
    return {"vox": halves(vox), "earnings": earnings, "private": halves(private), "languages": languages}


def contestants(d: dict) -> dict:
    place = {(p["set"], p["half"]): p for p in d["exploratory"]["place of every key by crowd distance"]}
    half = {"first half": "explore", "second half": "confirm"}
    rows = []
    for s in ORDER:
        both = [place[s, half[h]] for h in HALVES]
        rows.append({
            "name": SETS[s], "of": both[0]["of"], "places": [p["place of the key"] for p in both],
            "intervals": [p["interval"] for p in both], "nearest": [p["place by the nearest ten"] for p in both],
            "clips": [p["clips"] for p in both], "words": [p["words"] for p in both], "hours": [p["hours"] for p in both],
            "models": both[0]["models"], "best": [num(p["best by key"]) for p in both],
        })
    old = place["vox-corrected/original key", "confirm"]

    def audit(h: str) -> dict:
        v = d["voxpopuli"][h]
        w, x = v["audit"]["words"], v["official and corrected key against each other"]
        return {
            "precision": pct(100 * w["precision"][0], 0), "recall": pct(100 * w["recall"][0], 0),
            "flagged": int(w["flagged"][0]), "right": int(w["found"][0]), "changed": int(w["changed"][0]),
            "exact": pct(100 * w["exact_precision"][0], 0),
            "official_error": pct(x["official_vs_aa_pct"][0]), "perfect_error": pct(x["aa_vs_official_pct"][0]),
            "perfect_place": int(x["aa_place_vs_official"][0]), "beat": int(x["models_beating_aa_on_official"][0]),
            "official_place": int(v["official and corrected key against each other"]["official_place_vs_aa"][0]),
        }

    contradicted = []
    for s in ("ls-clean", "ls-other", "spgi", "e22-corrected", "vox-corrected", "ami", "giga", "vox-original-key"):
        both = [d["contradicted places"][h][s]["places per 100 key words"] for h in HALVES]
        contradicted.append({
            "name": SETS.get(s, "VoxPopuli, original"),
            "half": [num(b["50"][0]) for b in both], "strong": [num(b["80"][0]) for b in both],
            "strong_range": [f"{num(b['80'][1])} to {num(b['80'][2])}" for b in both]})
    repaired = d["exploratory"]["repaired VoxPopuli key"]
    return {
        "rows": rows, "audit": halves(audit), "contradicted": contradicted,
        "top20": num(old["20th by key"] - old["best by key"], 1),
        "repaired": {h.split()[0]: {k: {"wrong": None if v[0] is None else pct(v[0]), "rho": num(v[2])}
                                    for k, v in repaired[h].items()} for h in HALVES},
        "repair_curve": {h.split()[0]: [[t, repaired[h][f"{t}%"][0], repaired[h][f"{t}%"][2]] for t in (50, 65, 80)] for h in HALVES},
    }


def level_and_order(d: dict) -> dict:
    rows, short = [], {"explore": "first", "confirm": "second"}
    parts = {(p["set"], p["half"]): p for p in d["exploratory"]["wrong, dropped and added words against the private scores"]}
    for p in d["exploratory"]["level and order of every key"]:
        q = parts[p["set"], p["half"]]
        rows.append({
            "name": SETS[p["set"]], "half": short[p["half"]], "level": p["level, percent of the key's words"],
            "key": p["key~private"], "crowd": p["crowd~private"], "models": p["private models"], "L": p["L"], "B": p["B"],
            "best": p["best by key"], "best_repaired": p["best by repaired key"], "no_added": q["without added words"]})
    at = lambda name, half: next(r for r in rows if r["name"] == name and r["half"] == half)  # noqa: E731
    c = d["credit"]["second half"]["voxpopuli"]
    first = d["credit"]["first half"]["voxpopuli"]
    return {
        "rows": rows,
        "text": {n.split(",")[0].lower().replace(" ", "_") + ("_original" if "original" in n else ""): {
            h: {"level": pct(at(n, h)["level"]), "key": num(at(n, h)["key"]), "crowd": num(at(n, h)["crowd"]),
                "L": num(at(n, h)["L"]), "B": num(at(n, h)["B"]), "best": pct(at(n, h)["best"]),
                "best_repaired": pct(at(n, h)["best_repaired"]), "no_added": num(at(n, h)["no_added"])}
            for h in ("first", "second")} for n in SETS.values()},
        "credit": {
            "L": with_range(c["L"]), "B": with_range(c["B"]), "observed": with_range(c["original_rho"]),
            "random": num(c["random_6_rho"][0], 3), "random_first": num(first["random_6_rho"][0], 3),
            "L_first": num(first["L"][0]), "B_first": num(first["B"][0]), "observed_first": with_range(first["original_rho"]),
            "predicted": num(d["gates"]["C4"]["found"]["predicted"])},
    }


def who_writes(d: dict, models: dict) -> dict:
    col = models["columns"]
    rows = [dict(zip(col, r, strict=True)) for r in models["rows"] if r[1] == HALVES[1]]
    share = lambda r: 100 * r["of these written like the key"] / r["places where 80% contradict the key"]  # noqa: E731

    def row(name: str, model: str) -> dict:
        r = next(x for x in rows if x["set"] == name and x["model"] == model)
        rest = sorted(share(x) for x in rows if x["set"] == name and x["kind"] == "single")
        return {"share": pct(share(r)), "median": pct(rest[len(rest) // 2]), "by_key": int(r["place by key"]),
                "by_crowd": int(r["place by crowd"]), "error": pct(r["error rate by key"]), "of": len(rest)}

    im = d["imitation"]["second half"]["across"]
    twins = {s: [row(s, f"ibm-granite/granite-speech-5.0-470m-turboctc{x}") for x in ("", "-nc")] for s in ("spgi", "giga", "ls-clean", "ls-other", "ami")}
    kind = models["SPGISpeech by kind of error"]
    points = [dict(zip(kind["columns"], r, strict=True)) for r in kind["rows"] if r[0] == HALVES[1]]
    pick = lambda m: next(p for p in points if p["model"] == m)  # noqa: E731
    return {
        "hojo": row("giga", "HojoAI/Hojo-ASR-V1"), "cohere": row("vox-original", "CohereLabs/cohere-transcribe-03-2026"),
        "twins": twins, "rank_gain": with_range(im["median_advantage_rho"]), "between_sets": with_range(im["median_pair_rho"]),
        "disjoint": with_range(im["median_disjoint_advantage_rho_exploratory"]),
        "spgi_points": [[p["wrong"] + p["dropped"], p["added"], p["private"] is not None, p["error by key"]] for p in points],
        "spgi_twins": [[pick(f"ibm-granite/granite-speech-5.0-470m-turboctc{x}")[k] for k in ("wrong", "dropped", "added", "error by key")] for x in ("", "-nc")],
    }


def votes(d: dict) -> dict:
    v = d["votes"]["second half"]
    single = sorted(([k, *x] for k, x in v["single models"].items()), key=lambda x: x[3])
    name = {"AISpeech-aispeech-ASR-pro-1212-hf": "AISpeech pro", "ishiki-labs-ishiki-asr-1.0": "Ishiki 1.0", "SperoAI-odesa-1-pro": "Odesa 1 pro"}
    f = d["votes"]["first half"]
    return {
        "singles": [[x[1] / 1000, x[3]] for x in single], "best_single": {"error": num(single[0][3]), "size": num(single[0][1] / 1000, 1), "first": num(f["single models"][single[0][0]][2])},
        "committees": [{"key": k, "size": x["millions"] / 1000, "error": x["mean of five"][0], "rate": num(x["mean of five"][0]), "n": len(x["runs"]), "text": with_range(x["mean of five"]), "first": num(f["committees"][k]["mean of five"][0])} for k, x in v["committees"].items()],
        "ensembles": [{"name": name[k], "size": x["millions"] / 1000, "error": x["mean of five"][0], "rate": num(x["mean of five"][0]), "text": with_range(x["mean of five"]), "first": num(f["published ensembles"][k]["mean of five"][0])} for k, x in v["published ensembles"].items()],
        "voters": with_range(d["gates"]["F1"]["found"]["second half"]), "voters_first": with_range(d["gates"]["F1"]["found"]["first half"]),
        "third": {k: with_range(d["gates"][k]["found"]["second half"], show=signed) for k in ("E1", "E2", "D1", "D2", "D3", "D4") if isinstance(d["gates"][k]["found"]["second half"], list)}
        | {"D1": with_range(d["gates"]["D1"]["found"]["second half"]["best_of_fixed_members"], show=signed), "D1_single": with_range(d["gates"]["D1"]["found"]["second half"]["milk-labs-one-percent_cohere-transcribe-2.0"], show=signed)},
        "wrong_key": {k: with_range(x, show=signed) for k, x in d["gates"]["D5"]["found"]["second half"].items()},
    }


def choosing(d: dict) -> dict:
    p = d["exploratory"]["choosing a recognizer without a key"]
    half = {"first": "explore", "second": "confirm"}

    def row(h: str, n: int) -> dict:
        at = [p[f"{half[h]}/{s}/60 best elsewhere/{n}"] for s in FIVE]
        mean = lambda k: sum(x[k] - x["best of N"] for x in at) / len(at)  # noqa: E731
        vox = p[f"{half[h]}/vox-corrected/60 best elsewhere/{n}"]
        return {"closest": num(mean("closest to the others")), "public": num(mean("best elsewhere")), "random": num(mean("mean of N")),
                "vox_key": num(vox["best by the original key"] - vox["best of N"]), "vox_closest": num(vox["closest to the others"] - vox["best of N"])}

    return {h: {str(n): row(h, n) for n in (3, 5, 10, 20)} for h in half}


def figure_vox(models: dict) -> list:
    """The 99 models that had less than 5% true errors on the first half, as they are on the second."""
    c = models["corrected sets"]
    rows = [dict(zip(c["columns"], r, strict=True)) for r in c["rows"] if r[0] == "vox-corrected"]
    frozen = {r["run"] for r in rows if r["half"] == HALVES[0] and r["error by corrected key"] < 5}
    return [[r["error by original key"], r["distance to crowd"], r["error by corrected key"], r["model"]] for r in rows if r["half"] == HALVES[1] and r["run"] in frozen]


def arbiter(a: dict) -> dict:
    at = {tuple(r[:4]): dict(zip(a["columns"], r, strict=True)) for r in a["rows"]}
    names = {**SETS, "five": "Mean of the five"}
    rows = []
    for s in (*FIVE, "five", "ls-clean", "ls-other"):
        start, own = at[s, "present", "7", "start"], at[s, "present", "7", "OWN"]
        rows.append({"name": names[s], "start": num(start["error rate"][0]), "own": num(own["error rate"][0]), "gain": with_range([-own["gain by key"][i] for i in (0, 2, 1)], show=signed),
                     "crowd": with_range([-own["gain in crowd distance"][i] for i in (0, 2, 1)], show=signed)})
    five = lambda arm: num(at["five", "present", "7", arm]["error rate"][0])  # noqa: E731
    vox = {arm: {k: {"error": pct(at["vox-corrected", k, "7", arm]["error rate"][0]), "errors": at["vox-corrected", k, "7", arm]["errors"], "place": int(at["vox-corrected", k, "7", arm]["place"]),
                     "of": at["vox-corrected", k, "7", arm]["of"], "point": at["vox-corrected", k, "7", arm]["error rate"][0]} for k in ("original", "present")} for arm in ("start", "ORIGINAL", "ORIGINAL_WORDS", "OWN")}
    own, giga = at["five", "present", "7", "OWN"], [at["giga", "present", "7", k] for k in ("start", "OWN")]
    best = at["five", "present", "public", "AISpeech-aispeech-ASR-pro-1212-hf"]
    written = at["vox-corrected", "original", "7", "ORIGINAL"]
    few = a["few readers"]
    shares = few["share of offered and of accepted wordings, percent"]
    return {
        "rows": rows, "five": {k: five(k) for k in ("start", "OWN", "FOREIGN", "WORDS", "MODELS")}, "best": num(best["error rate"][0]), "lead": with_range(own["lead over best public"]),
        "range": f"{num(own['error rate'][1])} to {num(own['error rate'][2])}", "three": num(at["five", "present", "3", "OWN"]["error rate"][0]), "of": own["of"],
        "gain": with_range(own["gain by key"]), "away": with_range([-own["gain in crowd distance"][i] for i in (0, 2, 1)]), "vox": vox,
        "vox_key_gain": with_range(written["gain by key"]), "vox_lead": with_range(written["lead over best public"], show=signed),
        "giga": [pct(100 * g["of these written like the key"] / g["places where 80% contradict the key"]) for g in giga], "giga_places": giga[0]["places where 80% contradict the key"],
        "vox_written": [written["of these written like the key"], written["places where 80% contradict the key"]],
        "few": {k: {"error": num(few["five sets, present keys"][k]["error rate"][0]), "lead": with_range(few["five sets, present keys"][k]["lead over AISpeech pro"]), "size": num(few["five sets, present keys"][k]["million parameters"] / 1000, 1),
                    "point": [few["five sets, present keys"][k]["million parameters"] / 1000, few["five sets, present keys"][k]["error rate"][0]]} for k in ("k3", "k7", "plus1", "full")},
        "shares": {k: {"offered": num(shares[name][0], 1), "accepted": num(shares[name][1], 0)} for k, name in {"giga": "giga, present key, HojoAI-Hojo-ASR-V1", "spgi": "spgi, present key, ibm-granite-granite-speech-5.0-470m-turboctc-nc", "vox": "vox-corrected, original key, CohereLabs-cohere-transcribe-03-2026"}.items()},
        "trust": {"accuracy": num(few["trust, median over sets"]["present"]["accuracy"][0]), "likeness": num(few["trust, median over sets"]["present"]["imitation"][0]),
                  "giga_accuracy": num(few["trust"]["giga"]["present"]["rank correlation with"]["accuracy"][0]), "giga_likeness": num(few["trust"]["giga"]["present"]["rank correlation with"]["imitation"][0])},
    }


def checks(c: dict, models: dict) -> dict:
    """Analyses that reviews of the draft asked for, and the same question on another benchmark."""
    s = {h.split()[0]: c["sensitivity"][h] for h in HALVES}
    two = s["second"]
    cohere = two["Cohere Transcribe 03-2026 on the paired VoxPopuli clips"]
    repair = {h: s[h]["repaired VoxPopuli key, order of the frozen 99"] for h in s}
    minutes = two["minutes of audio, frozen 99"]
    giga = two["GigaSpeech repaired"]
    hojo = giga["scores"]["HojoAI-Hojo-ASR-V1"]
    kind = models["SPGISpeech by kind of error"]
    added = sorted(dict(zip(kind["columns"], r, strict=True))["added"] for r in kind["rows"] if r[0] == HALVES[1])
    at = lambda q: added[round(q * (len(added) - 1))]  # noqa: E731
    found, mmlu = c["edits of the human correction found by contradicted words and gaps, VoxPopuli second half"], c["MMLU"]["groups of subjects"]["all"]
    private, style, credit = two["private scores, mean gain"], two["judges by style, same quality"], two["credit on VoxPopuli"]
    return {
        "overlap": {k: with_range(v) for k, v in two["C2 and C3 without speeches of the other panel's first half"].items()},
        "family_private": with_range(private["judged families redrawn too"], show=signed),
        "equal_judges": with_range(private["equal voice per judge family, own family left out"], show=signed),
        "duplicate": {k: with_range(v, show=signed if "gain" in k else num) for k, v in two["without the second Serval/Rumble run, private scores given to Rumble"].items()},
        "one_entrant": {k: with_range(v) for k, v in two["VoxPopuli, one random model per family among the 99, median and 95% range of choices"].items() if k != "entrants"},
        "repair": {h: {k: num(v[0]) for k, v in repair[h].items()} for h in repair},
        "cohere": {"share": pct(100 * cohere["like the key"] / cohere["of"]), "of": int(cohere["of"]), "median": pct(cohere["median model, percent"][0])},
        "hojo": {"original": num(hojo["original"]["errors, percent of the original words"], 1), "repaired": num(hojo["50"]["errors, percent of the original words"], 1), "strict": num(hojo["80"]["errors, percent of the original words"], 1)},
        "flatter": {"giga": num(giga["50"]["median drop in points"][0], 1), "vox": num(two["corrected VoxPopuli repaired"]["50"]["median drop in points"][0], 1)},
        "audio": {name: {m: [num(minutes[m][k][q]) for q in ("median", "p025")] for m in ("7", "15", "30")} for name, k in (("five", "5"), ("all", "all"))},
        "style": {n: {"mutual": num(v["mutual"][0]), "shift": num(v["median_abs_shift"][0], 0)} for n, v in style.items()},
        "credit": {"rest": num(credit["rest of the alignment, SD in points"][0] if isinstance(credit["rest of the alignment, SD in points"], list) else credit["rest of the alignment, SD in points"]),
                   "second_formula": signed(credit["spearman_normal"][0])},
        "spgi_added": {"median": num(at(0.5)), "low": num(at(0.1)), "high": num(at(0.9))},
        "recall_all": pct(100 * found["found"] / found["of"], 0),
        "mmlu": {"precision": pct(100 * mmlu["precision"], 0), "key": num(mmlu["rho_official"], 4), "crowd": num(mmlu["rho_crowd"]), "L": num(mmlu["L"])},
    }


def ears(c: dict) -> dict:
    """Recognizers that cannot know the keys: verdicts at contradicted places and on the arbiter's changes."""
    e = c["ears"]
    share = lambda v: pct(100 * v["share"][0], 0)  # noqa: E731
    wide = lambda v: f"{pct(100 * v[0], 0)} ({num(100 * v[1], 0)} to {num(100 * v[2], 0)})"  # noqa: E731
    out = {}
    for n in ("vox-corrected", "giga", "ami", "spgi", "ls-clean", "ls-other"):
        at = {k: e["sets"][f"{n} | {k} | both"] for k in ("50 to 65%", "65 to 80%", "80% and more", "all from 50%")}
        out[n.split("-corrected")[0].replace("-", "_")] = {
            "name": SETS["vox-corrected/original key"] if n.startswith("vox") else SETS[n],
            "strong": share(at["80% and more"]), "strong_wide": wide(at["80% and more"]["share"]), "strong_wrong": wide(at["80% and more"]["wrong keys that explain it"]),
            "weak": share(at["50 to 65%"]), "weak_wide": wide(at["50 to 65%"]["share"]), "middle": share(at["65 to 80%"]), "all": share(at["all from 50%"]), "all_wide": wide(at["all from 50%"]["share"]),
            "all_wrong": wide(at["all from 50%"]["wrong keys that explain it"]), "n": at["all from 50%"]["for the crowd"][1], "n_strong": at["80% and more"]["for the crowd"][1]}
    for n in ("vox-corrected", "giga", "ami", "spgi"):
        yes, of = e["sets"][f"{n} | 80% and more | both"]["by kind"]["other"]
        out[n.split("-corrected")[0]]["strong_other"] = pct(100 * yes / of, 0)
    turned = [v["by kind, backwards"]["other"] for v in e["backwards"].values()]
    longer = [v["by kind, backwards"]["lacks"] for v in e["backwards"].values()]
    shorter = [v["by kind, backwards"]["too many"] for v in e["backwards"].values()]
    sure = c["ears on undoubted places"]["sets"]
    out["control"] = {n.split("-corrected")[0].replace("-", "_"): {"share": pct(100 * v["share"][0], 0), "other": pct(100 * v["by kind"]["other"][0] / v["by kind"]["other"][1], 0), "n": v["for the key"][1]} for n, v in sure.items()}
    out["turned"] = {"low": pct(100 * min(y / of for y, of in turned), 0), "high": pct(100 * max(y / of for y, of in turned), 0), "shorter": pct(100 * (sum(y for y, _ in shorter) + sum(of - y for y, of in longer)) / sum(of for _, of in shorter + longer), 0)}
    k = e["calibration"]
    both = lambda name: k[f"{name}, both"]  # noqa: E731
    out["right"], out["kept"], out["wrong"] = (wide(both(x)["share"]) for x in ("human took the crowd's wording", "human kept the key's wording", "known wrong wording"))
    out["counts"] = {x: both(y)[z][1] for x, y, z in (("right", "human took the crowd's wording", "for the crowd"), ("kept", "human kept the key's wording", "for the crowd"), ("wrong", "known wrong wording", "for the wrong one"))}
    out["single"] = [pct(100 * min(v[x] for v in k["single ears"].values()), 0) for x in ("crowd right", "wrong wording")] + [pct(100 * max(v[x] for v in k["single ears"].values()), 0) for x in ("crowd right", "wrong wording")]
    out["arbiter"] = {n.replace(" | ", "_").replace("-corrected", ""): {"share": wide(v["share"]), "point": share(v), "n": v["for the arbiter"][1], "right": wide(v["right changes that explain it"])} for n, v in e["arbiter"].items()}
    bar = lambda name, v, n: {"name": name, "share": 100 * v[0], "low": 100 * v[1], "high": 100 * v[2], "n": n}  # noqa: E731
    known = lambda name, x, z: bar(name, k[x]["share"], k[x][z][1])  # noqa: E731
    strong = lambda n: e["sets"][f"{n} | 80% and more | both"]  # noqa: E731
    out["figure"] = [
        {"kind": "known", "title": "Known cases", "rows": [
            known("reviewers took the crowd's wording, VoxPopuli", "human took the crowd's wording, both", "for the crowd"),
            known("reviewers kept the key, VoxPopuli", "human kept the key's wording, both", "for the crowd"),
            known("popular wordings that the correction rejects, VoxPopuli", "known wrong wording, vox-corrected", "for the wrong one"),
            known("the same, Earnings-22", "known wrong wording, e22-corrected", "for the wrong one")]},
        {"kind": "places", "title": "80% of the crowd contradict the key", "rows": [
            bar(SETS.get(n, n) if n != "vox-corrected" else SETS["vox-corrected/original key"], strong(n)["share"], strong(n)["for the crowd"][1]) for n in ("vox-corrected", "giga", "spgi", "ami", "ls-clean", "ls-other")]}]
    out["giga"]["counts"] = [f"{x:,}" for x in strong("giga")["for the crowd"]] + [f"{strong('giga')['all five for the crowd']:,}"]
    rare = c["how common the wordings of the arbiter are"]["sets"]
    g, low, high = rare["giga | OWN"], "new wording below 5%", "vote's wording 80% and more"
    per = lambda x, y: pct(100 * x / y, 0)  # noqa: E731
    lacks = e["sets"]["spgi | all from 50% | both"]["by kind"]["lacks"]
    out["spgi_lacks"] = {"share": per(*lacks), "n": lacks[1]}
    out["rare"] = {
        "share": per(g[low]["changes"], g["all"]["changes"]), "gain": per(g[low]["saved by the present key"], g["all"]["saved by the present key"]), "ears": per(g[low]["ears for it"], g[low]["judged"]),
        "against": per(g[high]["changes"], g["all"]["changes"]), "against_gain": per(g[high]["saved by the present key"], g["all"]["saved by the present key"]), "against_ears": per(g[high]["ears for it"], g[high]["judged"]),
        "corrected": sum(rare[k][low]["changes"] for k in ("e22-corrected | OWN", "vox-corrected | OWN")), "changes": {k.split(" |")[0].replace("-corrected", "") + ("_original" if "ORIGINAL" in k else ""): v["all"]["changes"] for k, v in rare.items()}}
    v = e["arbiter"]["vox-corrected | ORIGINAL"]["errors saved by the present key"]
    judged = sum(v[x]["changes"] for x in ("the key gains", "the key loses", "no difference"))
    own, worse = (e["arbiter"]["vox-corrected | OWN"]["errors saved by the present key"][x] for x in ("the key gains", "the key loses"))
    out["human"] = {"right": per(v["the key gains"]["changes"], judged), "worse": per(v["the key loses"]["changes"], judged), "own_right_supported": own["ears for the arbiter"], "own_right": own["changes"], "own_wrong_supported": worse["ears for the arbiter"], "own_wrong": worse["changes"]}
    return out


def hearing(c: dict) -> dict:
    """A vote in which the ears decide close places. It ended on the first half: the gain was below the planned limit."""
    r = c["hearing vote, first half"]["seven"]
    mean = lambda v: sum(v[n] for n in FIVE) / len(FIVE)  # noqa: E731
    start, best = mean(r["start"]), min(mean(v) for v in r["grid"].values())
    return {"start": num(start, 3), "best": num(best, 3), "gain": num(start - best), "worst": num(max(mean(v) for v in r["grid"].values()))}


def progress(c: dict) -> dict:
    """What each yardstick says about the years after 2023, on the 628 recordings of VoxPopuli with two keys."""
    d = c["progress over the years"]
    rows = [dict(zip(d["columns"], m, strict=True)) for m in d["models"]]
    names = ("errors by the original key", "errors by the human correction", "distance to the models released by December 2023")
    runs, without = d["all runs"], d["without"]
    chosen = d["chosen on one half, compared on the other"]
    less = lambda v: with_range([-v[0], -v[2], -v[1]])  # noqa: E731
    share = lambda v, k: pct(100 * v[k], 0)  # noqa: E731
    month = lambda t: int(t[:4]) + (int(t[5:7]) - 1) / 12  # noqa: E731
    year = d["runs below 5% by the correction on the first half, at least a year apart: the newer one is better"]["second half"]
    trend = d["rank correlation of month and error, later runs"]
    whole = d["original key, whole public test"]
    nvidia = without["the models of NVIDIA"]
    rest = without["both Milk Labs runs and the second run of one model"]["corrected"]
    drawn = d["speeches redrawn: share of draws in which a later run is ahead of every earlier one"]
    later = [m for m in rows if m["released"] >= "2024"]
    first = min(later, key=lambda m: m[names[1]])
    return {
        "past_place": 1 + sum(m[names[2]] < first[names[2]] for m in later),
        "old": runs["original"]["runs old, new"][0], "new": runs["original"]["runs old, new"][1], "both_groups": d["groups of 99"]["in both"],
        "best": {k: [num(x) for x in runs[v]["best old and new"]] for k, v in (("original", "original"), ("corrected", "corrected"), ("past", "distance to the old models"))},
        "ahead": {"original": runs["original"]["ahead"], "corrected": runs["corrected"]["ahead"], "past": d["ahead by the distance to the old models, same judges for both"]},
        "more": [with_range(r["new minus old, points"]) for r in chosen if r["key"] == "original"], "fewer": [less(r["new minus old, points"]) for r in chosen if r["key"] == "corrected"],
        "drawn": {k: share(drawn, k) for k in ("original", "corrected")}, "trend": {k: [num(trend[h][k]) for h in ("first half", "second half")] for k in ("original", "corrected")},
        "year": {"pairs": f"{year['pairs']:,}", "original": share(year, "original"), "corrected": share(year, "corrected")}, "past_order": num(d["order of the later runs"]["distance to the old models and correction"]),
        "whole": {k: {"n": f"{v['recordings']:,}", "runs": sum(v["runs old, new"]), "best": [num(x) for x in v["best old and new"]], "ahead": v["ahead"]} for k, v in (("all", whole["all"]), ("rest", whole["without a correction"]))},
        "nvidia": {"of": nvidia["original"]["runs old, new"][1], "original": nvidia["original"]["ahead"], "corrected": nvidia["corrected"]["ahead"]},
        "rest": {"of": rest["runs old, new"][1], "ahead": rest["ahead"], "best": num(rest["best old and new"][1])},
        "sets": {k.replace("-", "_"): {"ahead": v["ahead by key and by crowd"], "of": v["runs old, new"][1]} for k, v in d["sets with their present keys"].items()},
        "points": sorted([[round(month(r["released"]), 3), *(r[v] for v in names)] for r in rows])}


def verdicts(c: dict) -> dict:
    """What a significant difference between two recognizers is worth, by yardstick: the share that the human correction confirms or reverses."""
    d = c["verdicts on pairs of recognizers"]
    share = lambda v, k: pct(100 * v[k] / v["decided"], 0 if not v[k] or v[k] / v["decided"] >= 0.01 else 1)  # noqa: E731
    row = lambda v: {"decided": f"{v['decided']:,}", "same": share(v, "same"), "opposite": share(v, "opposite"), "open": share(v, "open"), "reversed": v["opposite"]}  # noqa: E731
    out = {"second": {y: row(d["pairs"][f"{y} | 99 better models | confirm"]) for y in ("original", "crowd", "past")}, "pairs": f"{d['pairs']['original | 99 better models | confirm']['pairs']:,}"}
    out["second"]["panel"] = row(c["a panel of five as judge"]["second half"]["vox"]["pairs, panel"])
    one = d["one model of each family, 500 draws"]["confirm"]
    out["families"] = {"n": one["families"]} | {y: {k: pct(100 * one[y][k], 0 if one[y][k] >= 0.01 else 1) for k in ("same", "opposite")} for y in ("original", "crowd")}
    calls = c["verdicts on pairs of recognizers, Earnings-22"]
    out["earnings"] = {y: row(calls[f"47 better models | {y}"]) for y in ("original", "crowd")} | {"pairs": f"{calls['47 better models | original']['pairs']:,}"}
    return out


def panel(c: dict) -> dict:
    """The five recognizers closest to the crowd elect a text; the distance to it as a yardstick."""
    out = {"points": [r[1:] for r in c["a panel of five as judge"]["accurate recognizers, second half of VoxPopuli"]["rows"]]}
    for h in ("first", "second"):
        d = c["a panel of five as judge"][f"{h} half"]
        both = lambda v: {k: with_range(v[k]) for k in ("crowd", "panel")} | {"gain": with_range(v["panel minus crowd"], show=signed), "point": {k: num(v[k][0]) for k in ("crowd", "panel")}}  # noqa: E731
        out[h] = {"all": both(d["vox"]["99"]), "best20": both(d["vox"]["20"]), "earnings": both(d["earnings"]), "private": {SETS[k]: num(v["panel"][0]) for k, v in d["private"].items() if isinstance(v, dict)},
                  "less": with_range([-d["private"]["mean of five, panel minus crowd"][i] for i in (0, 2, 1)]), "more": with_range(d["private"]["mean of five, panel minus key"])}
    return out


def named(c: dict) -> dict:
    """Models whose cards or papers name VoxPopuli among the training data against the others, 99 better models, second half."""
    v = c["models that name VoxPopuli among their training data"]["confirm"]
    less = lambda x: with_range([-x[0], -x[2], -x[1]])  # noqa: E731
    half_up = lambda x: int(x + 0.5)  # noqa: E731
    return {
        "models": v["models that name it, others"], "original": [half_up(x) for x in v["median place by the original key"]], "corrected": [half_up(x) for x in v["median place by the correction"]],
        "points": less(v["points at equal errors by the correction"]), "later": less(v["the same, released since 2024"][2:]), "inside": less(v["the same, compared inside families"]), "mixed": v["families of both kinds"]}


def careless(w: dict) -> dict:
    """LibriSpeech with keys typed by crowd workers: how well they order the accurate recognizers, beside random errors and judges without a key."""
    d, l, short = w["planned"]["careless keys of LibriSpeech"], w["later"], {"majority of seven": "seven", "one worker": "one"}
    share = lambda v, k: pct(100 * v[k] / v["decided"], 0 if v[k] / v["decided"] >= 0.01 else 1)  # noqa: E731
    out = {}
    for part in ("clean", "other"):
        row = out[part] = {"recordings": f"{d[part]['recordings']:,}", "wrong": {k: num(v, 1) for k, v in d[part]["word errors of the keys"].items()}}
        for k in ("seven", "one"):
            o, q = d[part][k]["order, accurate"], d[part][k]["pairs of accurate recognizers"]
            row[k] = {"runs": d[part][k]["accurate"], "key": with_range(o[k]), "point": num(o[k][0]), "decided": f"{q[k]['decided']:,}", "same": share(q[k], "same"), "opposite": share(q[k], "opposite"), "open": share(q[k], "open"),
                      "beats": d[part][k]["the better text scored by the flawed key"]["recognizers with fewer"], "of": d[part][k]["runs"]}
            row[k]["first"] = num(l["careless keys as first run, before the files were read correctly"][part][k]["order, accurate"][k][0], 3)
        o, q = d[part]["seven"]["order, accurate"], d[part]["seven"]["pairs of accurate recognizers"]
        row |= {"crowd": with_range(o["crowd"]), "five": with_range(o["five"]), "point": {k: num(o[k][0]) for k in ("crowd", "five")}, "gain": with_range(o["crowd minus key"]), "pairs": f"{q['pairs']:,}",
                "verdicts": {k: {"decided": f"{q[k]['decided']:,}", "same": share(q[k], "same"), "opposite": share(q[k], "opposite"), "open": share(q[k], "open")} for k in ("crowd", "five")}}
        row["random"] = {short[k.split(", ")[1]]: num(v["the same number at random places, mean of 20"]) for k, v in l["as many random errors as careless ones"].items() if k.startswith(part)}
        row["others"] = with_range(l["judges that do not name LibriSpeech"][part]["judges that do not"]["rank correlation with the order by the book, accurate runs"])
        why = l["who shares the careless errors"][part]
        more = l["more amateurs, and words that people and recognizers miss"][part]
        miss = more["share of workers that miss a word, by the share of recognizers that miss it"]
        mended = l["a book mended where recognizers and workers agree"][f"LibriSpeech {part}, seven amateurs"]
        row |= {"more": {k: {"wrong": pct(v["wrong words"], 0), "order": num(v["order"])} for k, v in more["majority of"].items()}, "miss": [pct(miss["none"]["workers"], 0), pct(miss["50 to 100%"]["workers"], 0)],
                "mended": {"places": num(mended["per 100 words"]), "key": num(mended["order, mended book against the careless key"]), "crowd": num(mended["order, mended book against the crowd"]), "five": num(mended["order, mended book against the vote of five"])}}
        row |= {"shares": num(why["rank correlation of that share with the errors by the book"]), "forgiven": pct(-100 * why["slope of the difference between the keys on the errors by the book"], 0), "commons": pct(100 * why["share of recognizers with the workers' version, mean"], 0)}
    return out


def own_places(d: dict, run: str, key: str) -> list[int]:
    """The place of a recognizer in its verbatim and in its edited mode among the accurate recognizers, not counting the recognizer itself. (The scoring programs count its own verbatim run too.)"""
    runs = [dict(zip(d["per run"]["columns"], r)) for r in d["per run"]["rows"]]
    others = [r[key] for r in runs if r["accurate"] and r["run"] != run]
    return [1 + sum(x < d["switch"][run][key][mode] for x in others) for mode in ("verbatim mode", "clean mode")]


def switch(w: dict) -> dict:
    """Recognizers with a switch between verbatim and edited text: word errors and places by two keys of the same recordings."""
    short = {"OpenWhispr/ribbon-1": "ribbon", "qvac/TranscribePsy2-0.6B": "psy", "FluidVoice-Labs/fluid-speech-pro": "fluid"}
    row = lambda v: {"modes": [num(v["verbatim mode"]), num(v["clean mode"])], "raw": [v["verbatim mode"], v["clean mode"]], "change": with_range(v["clean minus verbatim"], show=signed), "places": v["place in verbatim mode, in clean mode"]}  # noqa: E731
    return {short[k]: {"name": k.split("/")[1], "original": row(v["original"]), "corrected": row(v["corrected"]), "differ": num(v["words that differ between the modes, per 100"], 1), "of": v["original"]["of"]} for k, v in w["planned"]["switch on VoxPopuli"].items()}


def second_corpus(w: dict) -> dict:
    """Europarl-ASR: the published predictions, on recordings and texts that other people made."""
    d = w["planned"].get("Europarl-ASR")
    if d is None:
        return {}
    acc, prog, pairs, told, named_ = d["order, accurate"], d["progress"], d["pairs of accurate recognizers"], d["contradicted words of the flawed key"], d["runs that name VoxPopuli"]
    share = lambda v, k: pct(100 * v[k] / v["decided"], 0 if not v[k] or v[k] / v["decided"] >= 0.01 else 1)  # noqa: E731
    columns = d["per run"]["columns"]
    less = lambda x: with_range([-x[0], -x[2], -x[1]])  # noqa: E731
    out = {"runs": d["runs"], "planned": 65, "words": f"{d['key words']['verbatim']:,}", "edits": f"{d['the better text scored by the flawed key']['word errors'] / 100 * d['key words']['official']:,.0f}", "old": d["earlier, later"][0], "new": d["earlier, later"][1], "accurate": d["accurate"], "families": d["families"], "speeches": d["units"], "speakers": d["groups redrawn"], "own": pct(d["the better text scored by the flawed key"]["word errors"]),
           "beat": d["the better text scored by the flawed key"]["recognizers with fewer"], "all": {k: num(v[0]) for k, v in d["order, all"].items()},
           "order": {k: with_range(acc[v]) for k, v in (("key", "official"), ("crowd", "crowd"), ("five", "five"), ("past", "past"), ("gain", "crowd minus key"))}, "point": {k: num(acc[v][0]) for k, v in (("key", "official"), ("crowd", "crowd"), ("five", "five"))},
           "best": {k: [num(prog[k]["best earlier"][1]), num(prog[k]["best later"][1])] for k in ("official", "verbatim")}, "holders": {k: [prog[k]["best earlier"][0], prog[k]["best later"][0]] for k in ("official", "verbatim")},
           "ahead": {k: prog[k]["later ones ahead of every earlier one"] for k in ("official", "verbatim", "crowd", "past", "five")}, "diff": {k: with_range(prog[k]["best later minus best earlier"], show=signed) for k in ("official", "verbatim")}, "fewer": less(prog["verbatim"]["best later minus best earlier"]),
           "verdicts": {k: {"decided": f"{pairs[k]['decided']:,}", "same": share(pairs[k], "same"), "opposite": share(pairs[k], "opposite"), "open": share(pairs[k], "open")} for k in ("official", "crowd", "five")}, "pairs": f"{pairs['pairs']:,}",
           "told": {k: {"words": f"{told[f'at least {k}']['words']:,}", "changed": pct(100 * told[f"at least {k}"]["changed"][0]), "exact": pct(100 * told[f"at least {k}"]["exactly the crowd's"][0], 0), "of_all": pct(100 * told[f"at least {k}"]["share of all changed words"], 0)} for k in ("50%", "80%")},
           "credit": with_range(d["official minus verbatim, and original minus corrected on VoxPopuli, accurate runs"]), "named": less(named_["points more by the flawed key at equal errors by the better text"]),
           "places": {"named": [int(named_["median places by the flawed key"][0] + 0.5), int(named_["by the better text"][0] + 0.5)], "others": [int(named_["median places by the flawed key"][1] + 0.5), int(named_["by the better text"][1] + 0.5)], "models": named_["named, others among the accurate"]},
           "points": [[r[columns.index(c)] for c in ("released", "official", "verbatim", "past")] for r in sorted(d["per run"]["rows"], key=lambda r: r[columns.index("released")])]}
    seen, fresh = (v for k, v in d["parts"].items() if "seen" in k)
    key = "points more by the official text for runs that name VoxPopuli, equal errors"
    out["memory"] = {"seen": less(seen[key]), "unseen": less(fresh[key]), "speeches": [seen["speeches"], fresh["speeches"]], "difference": with_range(d["naming VoxPopuli: advantage on seen minus unseen speeches"], show=signed)}
    if a := w["planned"].get("Europarl-ASR, the alarm"):
        out["alarm"] = {k: with_range(a[f"{k} and five"]) for k in ("official", "verbatim")}
    if a := w["planned"].get("Europarl-ASR, place or words"):
        out["closed"], out["closed_kept"] = (pct(a["recovered, percent"][k], 0) for k in ("same places, other words", "same places, other words, left-out words stay left out"))
    out["parts"] = {k: {"speeches": v["speeches"], "key": num(v["official and verbatim"]), "crowd": num(v["crowd and verbatim"])} for k, v in d["parts"].items()}
    short = {"OpenWhispr-ribbon-1": "ribbon", "qvac-TranscribePsy2-0.6B": "psy", "FluidVoice-Labs-fluid-speech-pro": "fluid"}
    out["switch"] = {short[r]: {k: {"modes": [num(v[k]["verbatim mode"]), num(v[k]["clean mode"])], "change": with_range(v[k]["clean minus verbatim"], show=signed), "places": own_places(d, r, k)} for k in ("official", "verbatim")} for r, v in d["switch"].items()}
    return out


def no_key_twice(d: dict | None) -> dict:
    """The recordings with two transcripts, used as if they had no key: the listener writes the words of the verbatim or of the edited one."""
    if d is None:
        return {}

    def one(v: dict) -> dict:
        start, vote = v["measures"]["mended from " + v["closest to the other six"]], v["measures"]["vote of five"]
        fifth, m = start["20%"], v["margins"]
        ways = {"part": "nothing", "vote": "vote of five", "list": "mended from a transcript"}
        ends = lambda x: [signed(y, 1) for y in x]  # noqa: E731
        return {"start": v["closest to the other six"], "hear": num(start["heard per 100 words"], 1), "alone": num(fifth["alone"]["order"][0]), "own": num(fifth["own"]["order"][0], 3), "vote_alone": num(vote["20%"]["alone"]["order"][0]), "vote_own": num(vote["20%"]["own"]["order"][0], 3),
                "off_alone": ends(fifth["alone"]["rates off"]), "off": [signed(y) for y in fifth["own"]["rates off"]], "favor": [signed(fifth[k]["seven minus outsiders"]) for k in ("alone", "own")],
                "margin": {k: num(m[x]["20%"]["margin, points, median"]) for k, x in ways.items()}, "holds": {k: pct(m[x]["20%"]["right rate within the margin, percent"], 0) for k, x in ways.items()},
                "pairs": pct(m[ways["list"]]["20%"]["pairs decided, percent"], 0), "wrong": pct(m[ways["list"]]["20%"]["of them the wrong way, percent: median and 95%"][0])}

    return {"blocks": f"{d['blocks']:,}", "verbatim": one(d["careful text: verbatim"]), "edited": one(d["careful text: nonverbatim"])}


def progress_twice(d: dict | None) -> dict:
    """The better versions of the ten best recognizers, and a perfect one, by the verbatim and by the edited transcript."""
    if not d:
        return {}

    def one(v: dict) -> dict:
        half, place, second = v["the ten best"]["50% repaired"], v["place of a perfect recognizer"], v.get("if the crowd is right wherever 80% agree")
        count = lambda kind: "{} of {}".format(round(half["seen, percent"][kind] * half["recognizers"] / 100), half["recognizers"])  # noqa: E731
        return {"of": v["accurate"] + 1, "place": {"vote": place["vote of five"], "crowd": place["distance to all others"], "list": place["shorter list"]}, "vote": count("vote of five"), "crowd": count("distance to all others"), "list": count("shorter list"),
                "same": pct(v["errors of the ten best, percent"]["the vote makes the same"], 0), "fifth": [pct(x, 0) for x in half["decided right and wrong, percent"]["vote with a fifth"]],
                "pairs": "{} of {}".format(v["pairs of the ten best"]["vote of five"]["of the decided"], v["pairs of the ten best"]["decided"]),
                **({"conceded": one(second) | {"places": num(second["places in 100 words"], 1)}} if second else {})}
    return {"verbatim": one(d["careful text: verbatim"]), "edited": one(d["careful text: nonverbatim"])}


def word_rules(w: dict) -> dict:
    """The main findings under other rules for words, on the first half of VoxPopuli and on Europarl-ASR."""
    d = w["later"].get("main findings under other rules for words")
    if not d:
        return {}
    vox, euro = d["VoxPopuli, first half"], d["Europarl-ASR"]
    names = {"rules of the leaderboard": "leaderboard", "hesitations kept": "hesitations kept", "contractions not expanded": "contractions as written", "numbers as written": "numbers as written", "lowercase, no punctuation": "only lowercase, no punctuation"}
    gain = lambda v, k: num(v["progress"][k]["best earlier"][1] - v["progress"][k]["best later"][1], 1)  # noqa: E731
    ahead = lambda v, k: v["progress"][k]["later ones ahead of every earlier one"]  # noqa: E731
    wrong = lambda v, k="flawed": 100 * v["pairs"][k]["opposite"] / v["pairs"][k]["decided"]  # noqa: E731
    return {"rows": [{"name": name, "vox": [num(vox[r]["order"][0]), num(vox[r]["five"][0]), pct(wrong(vox[r]), 0), f"{ahead(vox[r], 'flawed')}, {ahead(vox[r], 'careful')}"],
                      "euro": [num(euro[r]["order"][0]), num(euro[r]["five"][0]), pct(wrong(euro[r]), 0), f"{gain(euro[r], 'flawed')}, {gain(euro[r], 'careful')}"]} for r, name in names.items()],
            "vox": {"order": [num(f(v["order"][0] for v in vox.values())) for f in (min, max)], "five": [num(f(v["five"][0] for v in vox.values())) for f in (min, max)], "old": max(ahead(v, "flawed") for v in vox.values()), "new": [f(ahead(v, "careful") for v in vox.values()) for f in (min, max)], "wrong": [pct(f(wrong(v) for v in vox.values()), 0) for f in (min, max)]},
            "euro": {"order": [num(f(v["order"][0] for v in euro.values())) for f in (min, max)], "wrong": [pct(f(wrong(v) for v in euro.values()), 0) for f in (min, max)], "five": {k: num(euro[r]["five"][0]) for k, r in (("numbers", "numbers as written"), ("plain", "lowercase, no punctuation"), ("fillers", "hesitations kept"))}, "gain": [gain(euro["numbers as written"], k) for k in ("flawed", "careful")]},
            "digits": [f"{x:,}" for x in d["digits in the texts of Europarl-ASR, official and verbatim"]]}


def two_again(w: dict) -> dict:
    """The two transcripts by Rev under other rules for words, and counted again with other programs."""
    rules, own, sets = (w["later"].get(k) for k in ("two transcripts by Rev, other rules for words", "two transcripts by Rev, independent recount", "margins by two formulas"))
    if not (rules and own and sets):
        return {}
    r = rules["rules"]
    first = r["rules of the leaderboard"]
    rest = [v["order"][0] for k, v in r.items() if k in ("contractions not expanded", "lowercase words only", "without solitary punctuation")]
    ways = [(v["per word of the recognizers"], v["per careful word"]) for d in sets.values() for v in d.values() if isinstance(v, dict)]
    apart = lambda key: max(abs(a[key] - b[key]) for a, b in ways)  # noqa: E731
    mine = own["own vote and own mended key"]
    some = w["later"]["two transcripts by Rev, without recognizers that name Earnings-22 as training data"]
    return {"unnamed": {"n": some["all 26"][2] - some["all 26"][3], **{k: num(some[q][1]) for k, q in (("all", "all 26"), ("calls", "calls"))}}, "fillers": num(r["hesitations kept"]["order"][0]), "numbers": num(r["numbers as written"]["order"][0]), "rest": [num(min(rest)), num(max(rest))], "left": [num(x) for x in first["one recording left out"]],
            "lower": r["hesitations kept"]["fewer errors in 100 words by the verbatim transcript"], "dots": num(r["without solitary punctuation"]["order"][0]),
            "order": num(first["order"][0]), "both": first["pairs decided by both"], "opposite": first["opposite"], "vote": [num(mine[k]["vote alone, order"]) for k in ("verbatim", "edited")],
            "holds": pct(min(v["formula of the paper"]["right rate within the margin, percent"] for v in own["margins of the scoring program by both formulas"].values()), 0),
            "formula": {"holds": num(apart("right rate within the margin, percent"), 1), "margin": num(apart("margin, points, median"))}}


def two_transcripts(w: dict) -> dict:
    """Podcasts and earnings calls with two professional transcripts, verbatim and edited for readers: what the choice between them does to the order."""
    d = w["planned"].get("two transcripts by Rev")
    if d is None:
        return {}
    acc, q, prog = d["order, accurate"], d["pairs decided by both transcripts"], d["progress"]
    columns = d["per run"]["columns"]
    best = lambda k: prog[k]["best later"] if prog[k]["best later"][1] < prog[k]["best earlier"][1] else prog[k]["best earlier"]  # noqa: E731
    return {"again": two_again(w), "checked": no_key_twice(w["planned"].get("two transcripts by Rev, no key and a fifth checked completely")), "progress": progress_twice(w["planned"].get("two transcripts by Rev, progress at the top")), "runs": d["runs"], "accurate": d["accurate"], "recordings": d["groups redrawn"], "own": pct(d["the better text scored by the flawed key"]["word errors"]), "beat": d["the better text scored by the flawed key"]["recognizers with fewer"],
            "order": with_range(acc["nonverbatim"]), "crowd": {k: with_range(acc[k]) for k in ("crowd", "five")}, "all": num(d["order, all"]["nonverbatim"][0]), "both": f"{q['both']:,}", "opposite": pct(100 * q["opposite"] / q["both"], 0 if q["opposite"] / q["both"] >= 0.01 else 1),
            "best": {k: [best(k)[0], num(best(k)[1])] for k in ("verbatim", "nonverbatim")}, "parts": {k: with_range(v["order, accurate"]["nonverbatim"]) for k, v in d["parts"].items()}, "lower": sum(r[columns.index("verbatim")] < r[columns.index("nonverbatim")] for r in d["per run"]["rows"] if r[columns.index("accurate")]),
            "points": [[r[columns.index("nonverbatim")], r[columns.index("verbatim")]] for r in d["per run"]["rows"] if r[columns.index("accurate")]],
            "switch": {r: {k: {"modes": [num(v[k]["verbatim mode"]), num(v[k]["clean mode"])], "change": with_range(v[k]["clean minus verbatim"], show=signed), "places": own_places(d, r, k)} for k in ("nonverbatim", "verbatim")} for r, v in d["switch"].items()}}


# The flawed keys that also have a careful text, by their names in the evidence and in the paper.
FLAWED = {
    "VoxPopuli, record of the parliament": "VoxPopuli, record of the parliament",
    "LibriSpeech clean, seven amateurs": "LibriSpeech clean, seven crowd workers",
    "LibriSpeech clean, one amateur": "LibriSpeech clean, one crowd worker",
    "LibriSpeech other, seven amateurs": "LibriSpeech other, seven crowd workers",
    "LibriSpeech other, one amateur": "LibriSpeech other, one crowd worker",
    "Earnings-22, transcript by Rev, three calls": "Earnings-22, transcript by Rev, three calls",
}

SECOND = "Europarl-ASR, official text"


def alarm(w: dict) -> dict:
    """Does the order by a key agree with the order by a vote of five, which needs no key?"""
    l = w["later"]
    known = l["an alarm for flawed keys"]
    present = l["the present keys and the named panel"]
    sure = {who: {k: v["six of seven agree"] for k, v in keys.items()} for who, keys in l["places where six of seven recognizers agree against a key"].items()}
    same = {"LibriSpeech clean, one amateur": "LibriSpeech clean, seven amateurs", "LibriSpeech other, one amateur": "LibriSpeech other, seven amateurs"}  # one book for both keys
    rows = [{"name": name, "sure": num(sure["flawed"][k]), "sure_careful": num(sure["careful"][same.get(k, k)]), "flawed": with_range(known[k]["flawed and five"]), "careful": with_range(known[k]["careful and five"])}
            for k, name in FLAWED.items()]
    # Published as predictions T8 and T11 before the scoring, so it stands apart from the six that were found later.
    second, exact, told = [], w["planned"].get("Europarl-ASR, exact counts"), w["planned"].get("Europarl-ASR, places where six of seven recognizers agree")
    if exact and told:
        second = [{"name": SECOND, **{k: num(told[v]["six of seven agree"]) for k, v in (("sure", "official"), ("sure_careful", "verbatim"))}, **{k: with_range(exact["T8"][v]) for k, v in (("flawed", "official"), ("careful", "verbatim"))}}]
    today = [{"name": f"{k}, present key", "sure": num(sure["present"][k]), "flawed": num(present[k]["key and vote of five"])} for k in ("AMI", "GigaSpeech", "SPGISpeech")]
    ends = lambda keys: [num(min(keys.values()), 1), num(max(keys.values()), 1)]  # noqa: E731
    tool = l["an alarm for flawed keys, the public tool"].values()
    few = l["an alarm for flawed keys, few recognizers"]
    blind = l["an alarm for flawed keys, without knowing who is accurate"]
    values = lambda who, key: [v[who][key] for k, v in blind.items()]  # noqa: E731
    return {"rows": rows, "second": second, "today": today, "tool": {k: [num(f(v[k] for v in tool)) for f in (min, max)] for k in ("flawed", "careful")}, "sure": {"flawed": ends(sure["flawed"]), "careful": ends(sure["careful"]), "giga": num(sure["present"]["GigaSpeech"], 1), "vox": num(sure["flawed"]["VoxPopuli, record of the parliament"], 1)},
            "highest": num(max(v["flawed and five"][0] for v in known.values() if isinstance(v, dict))), "lowest": num(min([v["careful and five"][0] for v in known.values() if isinstance(v, dict)] + ([exact["T8"]["verbatim"][0]] if exact else [])), 3),
            "half": {"flawed": num(max(values("closest half", "flawed"))), "careful": num(min(values("closest half", "careful")))}, "all": {"flawed": num(max(values("all", "flawed"))), "careful": num(min(values("all", "careful")))}, "present": {k: num(v["key and vote of five"], 3) for k, v in present.items()},
            "work": {k: {"places": f"{v['places']:,}", "per": num(v["per 100 words"], 1), "hours": num(v["hours"], 1)} for k, v in present.items()},
            "few": {name: {n: {k: [num(x) for x in v[k]] for k in ("flawed", "careful")} for n, v in few[name].items()} for name in few}, "draws": f"{few['VoxPopuli, record of the parliament']['40']['draws']:,}"}


def sheet(w: dict) -> dict:
    """The listening tool on VoxPopuli, answered with the words of the correction."""
    draws = w["later"]["the listening sheet on VoxPopuli"]["six of seven agree: taken unheard"]
    lowest = lambda k: min(d[k] for d in draws)  # noqa: E731
    return {"draws": len(draws), "offered": pct(lowest("right words offered, percent")), "order": num(lowest("order"), 3),
            "words": f"{pct(min(d['words to hear, percent'] for d in draws))} to {pct(max(d['words to hear, percent'] for d in draws))}", "unheard": draws[0]["places taken unheard"], "whole": draws[0]["recordings checked completely"],
            "hear": round(sum(d["places to hear"] for d in draws) / len(draws))}


def covered(sets: list, start: str) -> list[str]:
    """How much of each set a complete transcript must cover. Earnings-22 has 35 blocks of three calls and no recordings to count."""
    return [pct(v[start]["percent of the recordings"], 0) if v["recordings"] > 100 else f"{v[start]['recordings needed']} of {v['recordings']}" for v in sets]


def shorter(w: dict) -> dict:
    """Where six of seven recognizers agree against a key, nobody listens."""
    l, rows = w["later"], []
    exact, heard = w["planned"].get("Europarl-ASR, exact counts"), w["planned"].get("Europarl-ASR, a shorter list for the listener")
    for k, name in FLAWED.items():
        v = l["a shorter list for the listener"][k]
        every, short = v["all heard"], v["6 or more of seven agree: their words"]
        rows.append({"name": name, "before": num(v["nothing corrected"]), "marked": num(every["heard per 100 words"]), "hear": num(short["heard per 100 words"]),
                     "every": num(every["order"], 3), "short": num(short["order"], 3), "kept": num(v["6 or more of seven agree: the key stays"]["order"])})
    favor = l["a shorter list for the listener, whom it favors"]
    gains, usual = ([v[label]["outsiders"] - v[label]["the seven"] for v in favor.values()] for label in ("shorter list", "all heard"))
    first = l["the best recognizer by a flawed and by a mended key"]
    behind = [[v[label]["points behind the best"] for v in first.values()] for label in ("the flawed key", "mended, shorter list")]
    places = [[v[label]["place by the careful text"] for v in first.values()] for label in ("the flawed key", "mended, shorter list")]
    good = list(l["the shorter list on keys that are right already"].values())
    luck = [v["shorter list"] for v in l["the best recognizer by a mended key, random panels"].values()]
    for row, k in zip(rows, FLAWED, strict=True):
        row["first"] = [first[k][label]["place by the careful text"] for label in ("the flawed key", "mended, shorter list")]
    wrong = {k: v["taken unheard"]["not as in the careful text, percent"] for k, v in favor.items()}
    others = [x for k, x in wrong.items() if not k.startswith("Earnings")]
    drawn = l["a shorter list for the listener, random panels"]
    part = l["a shorter list against a complete transcript of a part"].values()
    worth = [v["from the flawed key"]["percent of the recordings"] for v in part]
    tenths = [l["a shorter list for the listener"][k]["6 or more of seven agree: their words"]["level with a tenth checked completely, 5% to 95%"] for k in FLAWED] + ([heard["six or more agree: their words"]["level with a tenth checked completely, 5% to 95%"]] if heard else [])
    vox = drawn["VoxPopuli, record of the parliament"]["drawn from all"]
    second = []
    if exact and heard:  # predictions T6, T9 and T10
        second = [{"name": SECOND, "marked": num(heard["all heard"]["heard per 100 words"]), "hear": num(heard["six or more agree: their words"]["heard per 100 words"]), "every": num(exact["T6"]["order"], 3), "short": num(exact["T9"]["order"], 3),
                   "first": [exact["T10"][k]["place by the verbatim text"] for k in ("official text", "key of T9")]}]
    return {"rows": rows, "second": second, "vox": rows[0], "earnings": rows[-1], "lowest": min(r["short"] for r in rows), "lowest_all": min(r["short"] for r in rows + second),
            "worth_sets": covered(part, "from the flawed key"), "tenth": [signed(min(t[0] for t in tenths)), signed(max(t[1] for t in tenths))],
            "first": [[min(p), max(p)] for p in places], "behind": [num(max(behind[0]), 1), num(max(behind[1]))],
            "luck": {"median": [min(v["place"][0] for v in luck), max(v["place"][0] for v in luck)], "worst": max(v["place"][2] for v in luck), "behind": num(max(v["points behind"][2] for v in luck))},
            "good": {"places": [num(min(v["taken unheard"] for v in good), 1), num(max(v["taken unheard"] for v in good), 1)], "order": num(min(v["order"] for v in good), 3),
                     "level": [num(min(-v["level, median"] for v in good), 1), num(max(-v["level, median"] for v in good), 1)]},
            "favor": [num(min(gains)), num(max(gains))], "usual": [num(min(usual)), num(max(usual))], "wrong": [pct(min(others)), pct(max(others))], "wrong_earnings": pct(max(wrong.values())), "worth": [pct(min(worth), 0), pct(max(worth), 0)],
            "level": [num(f(-l["a shorter list for the listener"][k]["6 or more of seven agree: their words"]["level, median"] for k in FLAWED), 1) for f in (min, max)],
            "winner_part": num(max(v["winner's points behind: median, 95%"]["30%"][1] for v in l["a shorter list against a complete transcript of a part"].values())),
            "drawn": {k: [num(x, 3) for x in vox[label]["order"][:2]] for k, label in (("every", "all heard"), ("short", "6 or more of seven agree: their words"))}}


def no_key(w: dict) -> dict:
    """The transcript of one of the seven is the key, and the listener gets the shorter list."""
    l, calls = w["later"], "Earnings-22, transcript by Rev, three calls"
    sets = l["no key, one transcript as the start"]
    starts, best = [r for v in sets.values() for r in v["from"].values()], [v["from"][v["closest"]] for v in sets.values()]
    favor = lambda rows: num(max(r["level"]["outsiders"] - r["level"]["start"] for r in rows))  # noqa: E731
    careless = {name: [v[f"{share}% kept"] for v in l["no key, a careless listener"].values()] for name, share in (("fifth", 20), ("half", 50))}
    ends = lambda values: [f(values) for f in (min, max)]  # noqa: E731
    miss = {name: {"wins": [pct(x, 0) for x in ends([r["the start wins, percent of the trials"] for r in rows])], "gain": [num(x, 1) for x in ends([r["points that the start gains more than outsiders: mean, lowest and highest start"][0] for r in rows])],
                   "without": ends([r["start and family taken out: winner's place, median, 95%, worst"][0] for r in rows])} for name, rows in careless.items()}
    paid = list(sets[calls]["from"].values())
    worth = [v["from a transcript"]["percent of the recordings"] for v in l["a shorter list against a complete transcript of a part"].values()]
    itself = [r for v in l["no key, who wins"].values() for r in v.values() if r["it is the start"]]
    low = [l["no key, random panels"][calls]["drawn from all"]["order"][1], l["a shorter list for the listener, random panels"][calls]["drawn from all"]["6 or more of seven agree: their words"]["order"][1]]
    return {"order": [num(f(r["order"] for r in starts), 3) for f in (min, max)], "hear": [num(f(r["heard per 100 words"] for r in best), 0) for f in (min, max)], "miss": miss, "starts": len(starts),
            "first": [f(r["winner's place"] for r in starts) for f in (min, max)], "behind": num(max(r["points behind"] for r in starts)),
            "favor": favor([r for r in starts if r not in paid]), "favor_earnings": favor(paid), "low": [num(x) for x in low],
            "itself": len(itself), "itself_place": [f(r["winner's place by the careful text"] for r in itself) for f in (min, max)], "worth": [pct(f(worth), 0) for f in (min, max)], "worth_sets": covered(l["a shorter list against a complete transcript of a part"].values(), "from a transcript")}


def fifth(w: dict) -> dict:
    """A random fifth of the recordings is checked completely, and each recognizer gets its own correction."""
    d, ways = w["later"]["a fifth of the recordings checked completely"], w["later"]["a part checked completely, four corrections"]
    kinds, large = {"part": "the part alone", "vote": "vote of five", "list": "list"}, [k for k in d if not k.startswith("Earnings")]
    names = FLAWED | {"Europarl-ASR": SECOND}
    cell = lambda k, kind, label: d[k]["a fifth"][kinds[kind]][label]  # noqa: E731
    span = lambda values, show=num, **more: [show(f(values), **more) for f in (min, max)]  # noqa: E731
    starts = [r for v in d.values() for r in v["a fifth, from a transcript"].values()]
    wrong = [r for r in starts if r["start wins without the correction"] and r["right place of the start"] > 1]
    ten = [cell(k, "list", "ten best: pairs decided, of them wrong, percent") for k in d]
    vox, second = d["VoxPopuli, record of the parliament"], d["Europarl-ASR"]

    def line(v: dict) -> dict:  # the margin against the share of the words that a person checks, with the list also at the marked places of the other recordings
        shares, places = [100 * k / v["recordings"] for k in v["recordings checked"]], v["words at the places to hear, percent"]
        return {"x": [round(x, 2) for x in shares], "xl": [round(x + (100 - x) * places / 100, 2) for x in shares], "fifth": v["recordings checked"].index(max(2, round(0.2 * v["recordings"]))), **{kind: v["margin by number of recordings"][long] for kind, long in kinds.items()}}

    need = lambda k, kind: 100 * d[k]["recordings that give the margin of the list and a fifth"][kinds[kind]] / d[k]["recordings"]  # noqa: E731
    curve = {name: line(d[k]) for name, k in (("vox", "VoxPopuli, record of the parliament"), ("europarl", "Europarl-ASR"), ("earnings", "Earnings-22, transcript by Rev, three calls"))}
    short = [k for k in d if d[k]["recordings"] > 500]  # sets of short recordings: the row with 60 to 80 of them
    some = {k: next(i for i, x in enumerate(d[k]["recordings checked"]) if 60 <= x <= 80) for k in short}
    times = [(line(v)["part"][line(v)["fifth"]] / line(v)["vote"][line(v)["fifth"]]) ** 2 for v in d.values()]  # how many times the checked recordings, for a small part
    early = {k: [ways[k]["mended from the flawed key"]["5%"][kind]["order"][0] for kind in ("alone", "own")] for k in ways}
    tried = w["later"]["the public commands for a part checked completely, on VoxPopuli"]
    few = w["later"]["a fifth checked completely, who elects the text"]
    typed = {k: v["the flawed text"] for k, v in w["later"]["a fifth written by typists"].items()}
    fresh = w["later"]["recordings that nobody transcribes"]
    tried_ = w["later"]["the public commands on two hours of sound"]
    crew0 = [v["whole groups"]["N = 1 n"] for v in fresh.values() if 30 < v["groups"] < 100 and v["groups"] < v["recordings"]]
    lone, crew = ([v[k]["N = 5 n"] for v in fresh.values() if few(v)] for k, few in (("single recordings", bool), ("whole groups", lambda v: 30 < v["groups"] < 100 and v["groups"] < v["recordings"])))
    others = [v["the others"] for v in w["later"]["a fifth checked completely, weak recognizers"].values()]
    weak = [(v["five of the seven farthest from the crowd"], v["the fifth alone"]) for v in few.values() if v["five of the seven farthest from the crowd"]]
    return {
        "rows": [{"name": names[k], **{f"order_{kind}": num(cell(k, kind, "order")[0], 3) for kind in kinds}, **{f"margin_{kind}": num(cell(k, kind, "margin")) for kind in kinds}, "needed": pct(need(k, "vote"), 0)} for k in d],
        "order": {kind: span([cell(k, kind, "order")[0] for k in d], digits=3) for kind in kinds},
        "off": num(max(abs(x) for k in large for x in cell(k, "list", "rates off, 5% and 95%"))), "off_earnings": num(max(abs(x) for x in cell("Earnings-22, transcript by Rev, three calls", "list", "rates off, 5% and 95%")), 1),
        "holds": span([cell(k, "list", "margin holds, percent") for k in large], pct, digits=0), "holds_earnings": pct(cell("Earnings-22, transcript by Rev, three calls", "list", "margin holds, percent"), 0), "ruined": pct(min(r["margin holds, percent"] for r in starts), 0),
        "margin": span([cell(k, "list", "margin") for k in large]), "favor": num(max(-cell(k, "list", "without the correction")["seven minus outsiders"] for k in d)), "favor_after": num(max(abs(cell(k, "list", "seven minus outsiders")[0]) for k in d)),
        "starts": len(starts), "wrong": len(wrong), "wins": span([r["start wins, percent"] for r in wrong], pct, digits=0),
        "pairs": pct(vox["a fifth"]["list"]["pairs decided, percent"], 0), "pairs_wrong": pct(vox["a fifth"]["list"]["of them wrong, percent"]),
        "ten": span([x[0] for x in ten], pct, digits=0), "ten_wrong": pct(max(x[1] for x in ten)), "found": span([cell(k, "list", "best one found, percent") for k in d], pct, digits=0), "behind": num(max(cell(k, "list", "winner behind, 95%") for k in d)),
        "words": span([d[k]["words at the places to hear, percent"] for k in d], pct, digits=0), "needed": {kind: span([need(k, kind) for k in d], pct, digits=0) for kind in ("part", "vote")},
        "careless": {k.split("%")[0]: {"off": num(-v["rates off, median"]), "favor": num(-v["seven minus outsiders"])} for k, v in second["careless complete check"].items()}, "worse": sum(b < a for a, b in early.values()), "of": len(early),
        "seven": {"order": span([v["five of the named seven"]["order"][0] for v in few.values()], digits=3), "apart": num(max(abs(few[k]["five of the named seven"]["margin"] - few[k]["five of all, one of a family"]["margin"]) for k in large)), "earnings": num(few["Earnings-22, transcript by Rev, three calls"]["five of the named seven"]["margin"])},
        "weak": {"wider": span([v["margin"] / alone["margin"] for v, alone in weak], digits=1), "holds": pct(min(v["margin holds, percent"] for v, _ in weak), 0), "sets": len(weak)},
        "typed": {"order": span([v["order"][0] for k, v in typed.items() if k.startswith("LibriSpeech")]), "vox": num(typed["VoxPopuli, record of the parliament"]["order"][0]), "holds": pct(max(v["margin holds, percent"] for v in typed.values()))},
        "tool": {name: {"order": span([r["order"] for r in tried[label]], digits=3), "margin": span([r["margin, median"] for r in tried[label]])} for name, label in (("estimate", "answer_key.py estimate"), ("score", "listen_sheet.py score"))},
        "try": {"minutes": round(sum(tried_["seconds on a Mac Studio with 96 GB"].values()) / 60), "off": num(tried_["error of the rates, points, median"], 1), "margin": num(tried_["margin, median"], 1), "holds": round(2 * tried_["margin holds, percent"]), "order": num(tried_["order, median and lowest"][0])},
        "new": {"worth": span([v["worth"] for v in lone], digits=1), "holds": span([v["holds, percent"] for v in lone], pct, digits=0), "speakers": span([v["holds, percent"] for v in crew], pct, digits=0), "speakers_without": span([v["holds, percent"] for v in crew0], pct, digits=0), "sets": len(crew)},
        "small": {n: span([v[n]["pair held"] for k, v in w["later"]["how many recordings must be checked"].items() if not k.startswith("Earnings")], pct, digits=0) for n in ("5", "20", "50", "70")} | {"top_wrong": pct(max(v["50"]["ten best: of them wrong"] for k, v in w["later"]["how many recordings must be checked"].items() if "50" in v), 0)},
        "times": span(times, digits=1), "others": {"narrower": span([100 * (1 - v["vote of five"]["margin"] / v["the fifth alone"]["margin"]) for v in others], pct, digits=0), "holds": span([v["vote of five"]["holds, percent"] for v in others], pct, digits=0)},
        "some": {"recordings": [f(d[k]["recordings checked"][i] for k, i in some.items()) for f in (min, max)], "vote": span([d[k]["margin by number of recordings"]["vote of five"][i] for k, i in some.items()], digits=1), "part": span([d[k]["margin by number of recordings"]["the part alone"][i] for k, i in some.items()], digits=1)},
        "curve": curve}


def unseen(w: dict) -> dict:
    """Would a yardstick notice progress? Better versions of the accurate recognizers, and a perfect one."""
    d, crowd, names, half = w["later"]["progress at the top"], w["later"]["progress at the top, if the crowd is right wherever 80% agree"], FLAWED | {"Europarl-ASR": SECOND}, "50% repaired"
    span = lambda values, show=pct, **more: [show(f(values), **({"digits": 0} | more)) for f in (min, max)]  # noqa: E731

    def seen(v: dict, group: str, kind: str, part: str = half) -> float:  # the evidence rounds the shares, the counts give them back
        n = v[group][part]["recognizers"]
        return 100 * round(v[group][part]["seen, percent"][kind] * n / 100) / n

    again = w["later"]["progress at the top, independent recount"]
    last, four = crowd["Europarl-ASR"], [v for k, v in crowd.items() if k != "Europarl-ASR"]
    count = lambda v, group: f"{round(seen(v, group, 'vote of five') * v[group][half]['recognizers'] / 100)} of {v[group][half]['recognizers']}"  # noqa: E731
    both = lambda v: sum(round(seen(v, g, "first key") * v[g][half]["recognizers"] / 100) for g in ("the ten best", "the others"))  # noqa: E731
    calls, bad = next(k for k in d if k.startswith("Earnings")), w["later"]["what flawed keys make of better versions"]
    rest, near, tuned = [v for k, v in d.items() if k != calls], [v for k, v in d.items() if k != "Europarl-ASR"], w["later"]["a tuned weight for the cheap count"]
    pairs = lambda v: (v["pairs of the ten best"]["vote of five"]["of the decided"], v["pairs of the ten best"]["decided"])  # noqa: E731
    fifth_ = [v["the ten best"][half]["decided right and wrong, percent"]["vote with a fifth"] for v in d.values()]
    small = {k: [v["the ten best"]["10% repaired"]["decided right and wrong, percent"][k][0] for v in d.values()] for k in ("the fifth alone", "vote with a fifth")}
    best = lambda label: [v[label]["ten best: decided"] for v in tuned.values()]  # noqa: E731
    return {
        "rows": [{"flawed": f"{bad[k][half]['fewer errors by the flawed key']} of {bad[k][half]['recognizers']}", "name": names[k].split(", seven")[0].split(", transcript")[0].split(", record")[0].split(", official")[0], "of": v["accurate"] + 1, **({"vote2": crowd[k]["place of a perfect recognizer"]["vote of five"], "top2": count(crowd[k], "the ten best")} if k in crowd else {"vote2": "", "top2": ""}), **{short: v["place of a perfect recognizer"][long] for short, long in (("key", "first key"), ("crowd", "distance to all others"), ("vote", "vote of five"), ("list", "shorter list"))},
                  "same": pct(v["errors of the ten best, percent"]["the vote makes the same"], 0), "right": pct(v["errors of the ten best, percent"]["the vote is right"], 0),
                  "top": count(v, "the ten best"), "others": count(v, "the others"), "pairs": "{} of {}".format(*pairs(v))} for k, v in d.items()],
        "top_rest": max(seen(v, "the ten best", kind, part) for v in rest for kind in ("vote of five", "distance to all others") for part in v["the ten best"]), "top_calls": pct(seen(d[calls], "the ten best", "vote of five"), 0),
        "others": span([seen(v, "the others", "vote of five") for v in d.values()]), "crowd_others": span([seen(v, "the others", "distance to all others") for v in d.values()]),
        "list": span([seen(v, "the ten best", "shorter list") for v in d.values()]), "same": span([v["errors of the ten best, percent"]["the vote makes the same"] for v in rest]), "same_calls": pct(d[calls]["errors of the ten best, percent"]["the vote makes the same"], 0),
        "open": [f(pairs(v)[1] for v in d.values()) for f in (min, max)],
        "punish": {short: {"n": v["recognizers"], "fewer": v["fewer errors by the flawed key"], "more": v["more"], "key": num(abs(v["change by the flawed key, points, median"])), "careful": num(-v["change by the careful text, points, median"], 1), "conceded": both(crowd[k])}
                   for short, k in (("vox", "VoxPopuli, record of the parliament"), ("clean", "LibriSpeech clean, seven amateurs"), ("other", "LibriSpeech other, seven amateurs"), ("earnings", calls), ("europarl", "Europarl-ASR")) for v in [bad[k][half]]},
        "near": "{} of {}".format(*(sum(x) for x in zip(*map(pairs, near), strict=True))), "second": "{} of {}".format(*pairs(d["Europarl-ASR"])), "second_key": d["Europarl-ASR"]["pairs of the ten best"]["first key"]["of the decided"],
        "fifth": span([x[0] for x in fifth_]), "fifth_wrong": pct(max(x[1] for x in fifth_)), "small": {"alone": span(small["the fifth alone"]), "vote": span(small["vote with a fifth"])},
        "families": {"n": [f(v["families among the ten best"] for v in again.values()) for f in (min, max)], "seen": [again[k]["the best of each of ten families, seen by the vote"] for k in d if k != calls], "calls": again[calls]["the best of each of ten families, seen by the vote"]},
        "conceded": {"places": span([v["places conceded in 100 words"] for v in four], num, digits=1), "top": span([seen(v, "the ten best", "vote of five") for v in four]), "place": [f([v["place of a perfect recognizer"]["vote of five"] for v in four]) for f in (min, max)],
                     "second": {"places": num(last["places conceded in 100 words"], 1), "top": count(last, "the ten best"), "place": last["place of a perfect recognizer"]["vote of five"], "of": last["accurate"] + 1}},
        "ten": {"alone": span(best("fifth alone")), "vote": span(best("vote of five, weight 1")), "tuned": span(best("vote of five, weight tuned")), "held": [pct(tuned[calls][f"vote of five, weight {k}"]["holds, percent"], 0) for k in ("1", "tuned")], "narrower": pct(max(100 * (1 - v["vote of five, weight tuned"]["margin"] / v["vote of five, weight 1"]["margin"]) for v in tuned.values()), 0), "list": span(best("list, weight 1"))},
    }


def why(w: dict) -> dict:
    """What harms an order, the places of a key's errors or its words? A recognizer profits only by making the same error at the same place."""
    d = w["later"]["place or words, what harms the order"]
    row = lambda name, v: {"name": name, "wrong": pct(v["wrong words, percent"]), "as_is": num(v["as it is"]), "words": num(v["same places, other words"][0]), "places": num(v["same words, other places"][1], 3)}  # noqa: E731
    back = lambda label, keys: [pct(f(d[k]["recovered, percent"][label] for k in keys), 0) for f in (min, max)]  # noqa: E731
    calls = "Earnings-22, transcript by Rev, three calls"
    five = [k for k in FLAWED if k != calls]
    typed = [d[k]["same places, other words"][0] for k in five if k.startswith("LibriSpeech")]
    kept = "same places, other words, left-out words stay left out"
    return {"rows": [row(name, d[k]) for k, name in FLAWED.items()], "second": [row(SECOND, v) for k, v in w["planned"].items() if k == "Europarl-ASR, place or words"], "typed": [num(min(typed)), num(max(typed))], "vox": num(d[five[0]]["same places, other words"][0]),
            "places": num(min(v["same words, other places"][1] for v in d.values())), "back": back("same places, other words", five), "back_calls": back("same places, other words", [calls])[0], "kept_vox": back(kept, five[:1])[0]}


def machine(w: dict) -> dict:
    """The flawed keys mended at the marked places by the crowd, by the ears, and by somebody who always takes the better of two wordings."""
    keys = w["hashed"]["five letter recognizers as the listener"]["keys"]
    short = {"VoxPopuli, record of the parliament": "vox", "Earnings-22, transcript by Rev, three calls": "earnings"}
    rows = {short.get(name, name): {who: num(row[label]["order"]) for who, label in (("crowd", "the crowd's words"), ("ears", "the ears' choice"), ("best", "a perfect chooser"))}
            | {"right": pct(row["ears right, percent"], 0)} for name, row in keys.items()}
    typed = [row["the ears' choice"]["order"] for name, row in keys.items() if name.startswith("LibriSpeech")]
    kept = [row["ears keep it there, percent"] for row in keys.values()]
    asked = w["hashed"].get("audio language models as the listener") or {"judges": {}, "keys": {}}
    tidy = lambda name: "voxtral" if "Voxtral" in name else "gemma"  # noqa: E731
    judges = {tidy(k): {"flips": pct(100 - v["both orders give one answer, percent"])} | {short[key]: num(rows_[k]["order"], 3) for key, rows_ in asked["keys"].items()} for k, v in asked["judges"].items()}
    judges |= {"crowd": {short[key]: num(rows_["the crowd's words"]["order"], 3) for key, rows_ in asked["keys"].items()}, "questions": f"{max((v['questions'] for v in asked['judges'].values()), default=0) // 2:,}"}
    return rows | {"judges": judges, "typed": [num(min(typed)), num(max(typed))], "kept": [pct(min(kept), 0), pct(max(kept), 0)],
                   "coin": num(w["later"]["a coin as the listener"]["Earnings-22, transcript by Rev, three calls"]["order"][0])}


def second_gates(w: dict) -> dict:
    """The predictions of the second protocol, judged by the limits that were published with them. A part that has not been scored yet is missing."""
    p, out = w["planned"], {}

    def put(name: str, result: str, holds: bool) -> None:
        out[name] = {"result": result, "holds": bool(holds)}

    def signs(name: str, rows: list, edited: str, verbatim: str) -> None:
        right = sum((r[edited]["clean minus verbatim"][0] < 0) + (r[verbatim]["clean minus verbatim"][0] > 0) for r in rows)
        put(name, f"{right} of {2 * len(rows)} signs", len(rows) == 3 and right == 6)

    c = p["careless keys of LibriSpeech"]
    for name, key, limit in (("C1", "seven", 0.85), ("C2", "one", 0.75)):
        found = [c[part][key]["order, accurate"][key][0] for part in ("clean", "other")]
        put(name, "; ".join(map(num, found)), min(found) >= limit)
    signs("S1", list(p["switch on VoxPopuli"].values()), "original", "corrected")
    if d := p.get("Europarl-ASR"):
        o, prog, q, told = d["order, accurate"], d["progress"], d["pairs of accurate recognizers"], d["contradicted words of the flawed key"]["at least 50%"]["changed"]
        put("E1", with_range(o["official"]), o["official"][0] <= 0.5)
        put("E2", f"{num(o['crowd'][0])}; {with_range(o['crowd minus key'], show=signed)}", o["crowd"][0] >= 0.8 and o["crowd minus key"][0] >= 0.3 and o["crowd minus key"][1] > 0)
        put("E3", with_range(o["five"]), o["five"][0] >= 0.9)
        old, new = (prog[k]["best later minus best earlier"] for k in ("official", "verbatim"))
        put("E4", f"{with_range(old, show=signed)}; {with_range(new, show=signed)}", old[2] >= 0 and new[0] <= -0.5 and new[2] < 0)
        back = [q[k]["opposite"] / q[k]["decided"] for k in ("official", "crowd")]
        put("E5", f"{pct(100 * back[0], 0)}; {pct(100 * back[1], 1)}", back[0] >= 0.2 and back[1] <= 0.05)
        put("E6", with_range([100 * x for x in told], 1, pct), told[0] >= 0.8)
        credit = d["official minus verbatim, and original minus corrected on VoxPopuli, accurate runs"]
        put("E7", with_range(credit), credit[0] >= 0.7)
        less = d["runs that name VoxPopuli"]["points more by the flawed key at equal errors by the better text"]
        put("E8", with_range(less, show=signed), less[2] < 0)
        seen, fresh = (v["points more by the official text for runs that name VoxPopuli, equal errors"][0] for k, v in d["parts"].items() if "seen" in k)
        put("M1", f"{signed(seen)}; {signed(fresh)}", seen < 0 and fresh <= seen / 2)
        signs("S2", list(d["switch"].values()), "official", "verbatim")
    if v := p.get("Europarl-ASR, where to listen"):
        v = v["30%"]
        put("T1", with_range(v["order"]), v["order"][0] >= 0.95)
        put("T2", num(v["order after as many random places, mean of draws"]), v["order"][0] - v["order after as many random places, mean of draws"] >= 0.3)
        put("T3", num(v["places per 100 words"], 1), v["places per 100 words"] <= 15)
    if v := p.get("Europarl-ASR, few recognizers point"):
        middle, low, _ = v["5 recognizers, at least 2 agree"]["order, middle and range"]
        put("T4", f"{num(middle)}; {num(low)}", middle >= 0.95 and low >= 0.8)
    if v := p.get("Europarl-ASR, exact counts"):
        t5, t7, t9, t10, (rings, silent) = v["T5"], v["T7"], v["T9"], v["T10"], v["T8"].values()
        put("T5", f"{num(t5['median'])}; {t5['reach 0.90']}", t5["median"] >= 0.97 and t5["reach 0.90"] >= 95)
        put("T6", num(v["T6"]["order"]), v["T6"]["order"] >= 0.95)
        put("T7", pct(t7["within half a point, percent"]), t7["within half a point, percent"] >= 90)
        put("T8", f"{with_range(rings)}; {num(silent[0])}", rings[0] < 0.9 and rings[2] < 0.9 and silent[0] >= 0.9)
        put("T9", f"{num(t9['order'])}; {pct(t9['share heard, percent'])}", t9["order"] >= 0.95 and t9["share heard, percent"] <= 70)
        first = [t10[k]["place by the verbatim text"] for k in ("official text", "key of T9")]
        put("T10", f"{first[0]}; {first[1]}", first[0] >= 10 and first[1] <= 3)
    if v := p.get("Europarl-ASR, places where six of seven recognizers agree"):
        many, few_ = v["official"]["six of seven agree"], v["verbatim"]["six of seven agree"]
        put("T11", f"{num(many)}; {num(few_)}", many >= 2 and few_ <= 1)
    if v := p.get("Europarl-ASR, no key, one transcript as the start"):
        new, old = v["from"][v["start"]], p["Europarl-ASR, a shorter list for the listener"]["six or more agree: their words"]
        put("T12", f"{num(new['order'])}; {num(new['heard per 100 words'], 1)} and {num(old['heard per 100 words'], 1)}", new["order"] >= 0.95 and new["heard per 100 words"] <= old["heard per 100 words"])
    if v := p.get("Europarl-ASR, place or words"):
        back, moved = v["recovered, percent"]["same places, other words"], v["same words, other places"][0]
        put("T13", f"{pct(back, 0)}; {num(moved)}", back >= 50 and moved >= 0.95)
    if d := p.get("two transcripts by Rev"):
        o, q = d["order, accurate"]["nonverbatim"], d["pairs decided by both transcripts"]
        put("R1", with_range(o), o[0] <= 0.9)
        put("R2", pct(100 * q["opposite"] / q["both"]), q["opposite"] / q["both"] >= 0.03)
        signs("R3", list(d["switch"].values()), "nonverbatim", "verbatim")
    if d := p.get("two transcripts by Rev, no key and a fifth checked completely"):
        r4, r5, r6, r7, r8 = d["predictions"].values()
        put("R4", f"{num(r4[0])}; {num(r4[1])}", r4[0] >= 0.95 > r4[1])
        put("R5", f"{num(r5[0], 3)}; {num(r5[1], 3)}", min(r5) >= 0.98)
        put("R6", f"{signed(r6[1][0])} to {signed(r6[1][1])}; {signed(r6[0][1], 1)}", max(map(abs, r6[1])) <= 1 and r6[0][1] < -2)
        held, reversed_ = r7["right rate within the margin, percent"], r7["of them the wrong way, percent: median and 95%"][0]
        put("R7", f"{pct(held, 0)}; {pct(reversed_)}", held >= 90 and reversed_ <= 1)
        put("R8", f"{num(r8[0])}; {num(r8[1])}", r8[0] >= 0.9 and r8[0] - r8[1] >= 0.05)
    if d := p.get("two transcripts by Rev, progress at the top"):
        r9, r10, r11, r12, (decided, same) = d["predictions"].values()
        put("R9", pct(r9[0], 0), r9[0] <= 20)
        put("R10", f"{r10[0]}; {r10[1]}", r10[0] >= 10 and r10[1] >= 2)
        put("R11", f"{pct(min(x[0] for x in r11), 0)}; {pct(max(x[1] for x in r11), 0)}", min(x[0] for x in r11) >= 95 and max(x[1] for x in r11) <= 1)
        put("R12", pct(r12, 0), r12 >= 80)
        put("R13", f"{same} of {decided}", same <= 0.75 * decided)
    return out


def keys_table(w: dict) -> list:
    """Every flawed key with a careful text of the same recordings: wrong words, and the order of the accurate recognizers by five yardsticks."""
    later = w["later"]
    rows = later["one row for every flawed key"] | later.get("one row for every flawed key, second part", {})
    typed = lambda k: k.replace("seven amateurs", "seven crowd workers").replace("one amateur", "one crowd worker")  # noqa: E731
    return [{"name": typed(k), "runs": v["accurate recognizers"], "wrong": pct(v["wrong words"]), "key": with_range(v["key"]), "crowd": num(v["crowd"][0]), "five": num(v["five"][0]), "random": num(v["random"][1], 3)} for k, v in rows.items()]


def where(w: dict) -> dict:
    """How much of a flawed key a careful listener has to check, if recognizers point to the places."""
    names = {"VoxPopuli, original key": "vox", "LibriSpeech clean, majority of seven": "clean", "LibriSpeech other, majority of seven": "other"}
    steps = ("80%", "50%", "30%", "20%", "10%")

    def curve(v: dict) -> dict:
        at = v["30%"]
        return {"x": [0] + [v[k]["places per 100 words"] for k in steps], "y": [v["nothing corrected"]["order"][0]] + [v[k]["order"][0] for k in steps], "random": [v["nothing corrected"]["order"][0]] + [v[k]["order after as many random places, mean of draws"] for k in steps],
                "before": num(v["nothing corrected"]["order"][0]), "after": with_range(at["order"]), "point": num(at["order"][0]), "places": num(at["places per 100 words"], 1), "chance": num(at["order after as many random places, mean of draws"]),
                "crowd": num(at["order if the crowd's words are taken instead"]), "tight": num(v["80%"]["order"][0])}

    def panel(v: dict) -> dict:
        return {"order": num(v["order"], 3), "places": num(v["places per 100 words"], 1), "touched": pct(v["words touched, percent"], 0)}

    l, p = w["later"], w["planned"]
    def many(v: dict) -> dict:
        rows = {k: v[f"{k} recognizers, at least 2 agree"] for k in ("5", "7")}
        return {k: {"exact": [num(r["order"]["median"], 3), num(r["order"]["5% of draws below"], 3)], "reach": pct(100 - r["draws below 0.95, percent"]), "places": num(r["places per 100 words"], 1), "touched": pct(r["words touched, percent"], 0),
                    "wide": pct(r["with one word of context on each side"], 0)} for k, r in rows.items()}

    out = {short: curve(l["where to listen, open keys"][name]) for name, short in names.items()}
    paid = l["where to listen, a professional key"]
    out["earnings"] = curve(paid["thresholds"]) | {"draws": many(paid["draws"]), "fixed": panel(paid["named panel"]), "words": f"{paid['thresholds']['words of the flawed key']:,}"}
    for name, short in {"VoxPopuli, record of the parliament": "vox", "LibriSpeech clean, seven amateurs": "clean", "LibriSpeech other, seven amateurs": "other"}.items():
        c = l["stricter controls of where to listen"][name]
        out[short]["strict"] = {k: num(c[v][0]) for k, v in (("mended", "mended"), ("outsiders", "outsiders"), ("forty", "best forty"), ("random", "random"), ("near", "near"), ("misses", "misses"))} | {"next": pct(c["words next to a difference between recognizers, percent"], 0)}
        out[short]["draws"] = many(l["few recognizers point, open keys, 400 draws"][name])
        c = l["where to listen, two practical questions"][name]
        level = c["error of the level, points"]
        out[short]["low"] = num(-level["no recording checked completely"][0], 1)
        out[short]["tenth"] = [num(x, 1) for x in level["10% of the recordings checked completely"][1:]]
        out[short]["free"] = {k: {"exact": [num(x, 3) for x in c[v]["order"][:2]]} for k, v in (("all", "drawn from all"), ("near", "drawn from the half closest to all others"))}
        out[short]["fixed"] = panel(l["the named panel, open keys"][name])
    for part in ("clean", "other"):
        c = l["stricter controls of where to listen"][f"LibriSpeech {part}, crowd workers as listeners"]
        out[part]["workers"] = {k: num(c[v][0]) for k, v in (("key", "the key of three workers"), ("one", "mended by one other worker"), ("three", "mended by three other workers"), ("book", "mended by the book"))}
    seven = l["a named panel of seven, chosen without a key"]
    out["panel"] = {"runs": [r["hub"] for r in seven["panel"]], "size": num(seven["parameters, billion"], 1)}
    if "Europarl-ASR, where to listen" in p:
        out["europarl"] = curve(p["Europarl-ASR, where to listen"]) | {"draws": many(p["Europarl-ASR, few recognizers point, 100 draws"])}
        if "Europarl-ASR, the named panel" in p:
            seat = p["Europarl-ASR, the named panel"]
            out["europarl"] |= {"fixed": panel(seat), "level": [signed(x) for x in seat["level"]], "tenth": [signed(x) for x in seat["level with a tenth checked completely"][1:]]}
        if "Europarl-ASR, a shorter list for the listener" in p:
            v = p["Europarl-ASR, a shorter list for the listener"]
            every, short = v["all heard"], v["six or more agree: their words"]
            sure = p["Europarl-ASR, places where six of seven recognizers agree"]
            out["europarl"]["sure"] = [num(sure[k]["six of seven agree"]) for k in ("official", "verbatim")]
            out["europarl"]["lowest"] = num(p["Europarl-ASR, few recognizers point, 100 draws"]["7 recognizers, at least 2 agree"]["order"]["lowest"], 3)
            if left := l.get("Europarl-ASR, what the shorter list leaves wrong"):
                change, rates = [r[3] for r in left["best by the verbatim text"]], [r[1] for r in left["best by the mended text"]]
                out["europarl"] |= {"lacking": f"{left['still lacking']:,}", "verbose": num(sum(change[:5]) / 5 - sum(change[5:10]) / 5, 1), "top": num(rates[5] - rates[0], 1), "within": pct(p["Europarl-ASR, exact counts"]["T7"]["within half a point, percent"])}
            if gain := l.get("Europarl-ASR, whom the shorter list favors"):
                alone = gain["without recognizers that name VoxPopuli"]
                out["europarl"] |= {"unheard_wrong": pct(gain["taken unheard"]["not as in the verbatim text, percent"], 0), "favor": num(gain["shorter list"]["outsiders"] - gain["shorter list"]["the seven"]), "usual": num(gain["all heard"]["outsiders"] - gain["all heard"]["the seven"]),
                                    "alone": {"n": alone["accurate"], "key": num(alone["official and verbatim"]), "crowd": num(alone["distance to all others of this group and verbatim, plain word distance"])}}
            out["europarl"]["short"] = {"low": num(-short["level, median"], 1), "order": num(short["order"], 3), "marked": num(every["heard per 100 words"], 1), "hear": num(short["heard per 100 words"], 1)}
        if "Europarl-ASR, no key, one transcript as the start" in p:
            v = p["Europarl-ASR, no key, one transcript as the start"]
            new, starts = v["from"][v["start"]], [r["order"] for r in v["from"].values()]
            out["europarl"]["nokey"] = {"order": num(new["order"], 3), "hear": num(new["heard per 100 words"], 1), "first": new["winner's place"], "starts": [num(min(starts), 3), num(max(starts), 3)]}
    return out


def gates(d: dict) -> dict:
    return {k: g["holds"] for k, g in d["gates"].items()}


def build() -> dict:
    d, models, general, later, second = load("keys"), load("models"), load("general"), load("checks"), load("w15")
    g = gates(d)
    four, nine = general["present"]["four"], general["present"]["nine"]["percent"]
    more = second_gates(second)
    return {
        "gates": g, "held": sum(g.values()), "gate_count": len(g),
        "order": order_without_key(d), "contestants": contestants(d), "level": level_and_order(d), "writes": who_writes(d, models),
        "votes": votes(d), "choosing": choosing(d), "figure_vox": figure_vox(models), "arbiter": arbiter(load("arbiter")),
        "checks": checks(later, models), "ears": ears(later) if "ears" in later else {}, "hearing": hearing(later), "progress": progress(later), "verdicts": verdicts(later), "named": named(later), "panel": panel(later),
        "unseen": unseen(second), "careless": careless(second), "where": where(second), "flawed": keys_table(second), "switch": switch(second), "second": second_corpus(second), "second_gates": more, "second_held": sum(g["holds"] for g in more.values()), "second_count": len(more), "two": two_transcripts(second), "rules": word_rules(second), "alarm": alarm(second), "sheet": sheet(second), "shorter": shorter(second), "machine": machine(second), "nokey": no_key(second), "fifth": fifth(second), "why": why(second),
        "languages_table": [{"set": k, **{a: v[a] for a in ("models", "words", "best", "median", "place of the key", "flagged at 80%", "flagged at 50%", "key against crowd")}} for k, v in d["multilingual"]["sets"].items()],
        "general": {"four": {k: with_range([four["percent"][k]["estimate"], *four["percent"][k]["ci95"]]) for k in "PTB"}, "nine": {k: with_range([nine[k]["estimate"], *nine[k]["ci95"]]) for k in "PT"}},
    }


if __name__ == "__main__":
    text = json.dumps(build(), indent=1, ensure_ascii=False) + "\n"
    if "--check" in sys.argv:
        sys.exit(0 if OUT.exists() and OUT.read_text(encoding="utf-8") == text else "numbers.json is not what the evidence gives")
    OUT.write_text(text, encoding="utf-8")
