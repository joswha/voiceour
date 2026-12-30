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
    return json.loads((RESULTS / f"20261231-agentbench-w14-{name}.json").read_bytes())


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
        | {"D1": with_range(d["gates"]["D1"]["found"]["second half"]["best_of_fixed_members"], show=signed)},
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
                     "of": at["vox-corrected", k, "7", arm]["of"], "point": at["vox-corrected", k, "7", arm]["error rate"][0]} for k in ("original", "present")} for arm in ("start", "ORIGINAL", "OWN")}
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
        "few": {k: {"error": num(few["five sets, present keys"][k]["error rate"][0]), "lead": with_range(few["five sets, present keys"][k]["lead over AISpeech pro"]), "size": num(few["five sets, present keys"][k]["million parameters"] / 1000, 1)} for k in ("k3", "k7", "plus1", "full")},
        "shares": {k: {"offered": num(shares[name][0], 1), "accepted": num(shares[name][1], 0)} for k, name in {"giga": "giga, present key, HojoAI-Hojo-ASR-V1", "spgi": "spgi, present key, ibm-granite-granite-speech-5.0-470m-turboctc-nc", "vox": "vox-corrected, original key, CohereLabs-cohere-transcribe-03-2026"}.items()},
        "trust": {"accuracy": num(few["trust, median over sets"]["present"]["accuracy"][0]), "likeness": num(few["trust, median over sets"]["present"]["imitation"][0]),
                  "giga_accuracy": num(few["trust"]["giga"]["present"]["rank correlation with"]["accuracy"][0]), "giga_likeness": num(few["trust"]["giga"]["present"]["rank correlation with"]["imitation"][0])},
    }


def gates(d: dict) -> dict:
    return {k: g["holds"] for k, g in d["gates"].items()}


def build() -> dict:
    d, models, general = load("keys"), load("models"), load("general")
    g = gates(d)
    four, nine = general["present"]["four"], general["present"]["nine"]["percent"]
    return {
        "gates": g, "held": sum(g.values()), "gate_count": len(g),
        "order": order_without_key(d), "contestants": contestants(d), "level": level_and_order(d), "writes": who_writes(d, models),
        "votes": votes(d), "choosing": choosing(d), "figure_vox": figure_vox(models), "arbiter": arbiter(load("arbiter")),
        "languages_table": [{"set": k, **{a: v[a] for a in ("models", "words", "best", "median", "place of the key", "flagged at 80%", "flagged at 50%", "key against crowd")}} for k, v in d["multilingual"]["sets"].items()],
        "general": {"four": {k: with_range([four["percent"][k]["estimate"], *four["percent"][k]["ci95"]]) for k in "PTB"}, "nine": {k: with_range([nine[k]["estimate"], *nine[k]["ci95"]]) for k in "PT"}},
    }


if __name__ == "__main__":
    text = json.dumps(build(), indent=1, ensure_ascii=False) + "\n"
    if "--check" in sys.argv:
        sys.exit(0 if OUT.exists() and OUT.read_text(encoding="utf-8") == text else "numbers.json is not what the evidence gives")
    OUT.write_text(text, encoding="utf-8")
