"""Compare raw and rendered readings to written computer tasks, not to verified speech.

Input is one {id, arms: {stock: text, ...}} per recording, in the order of speech.jsonl. Only this
post-recognition comparison sees the instruction, grouping and details. Resample whole tasks together.
"""

import argparse
import re
import unicodedata
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path

import desktop_tasks as tasks
import numpy as np
import qualification as q
import render
from general_errors import words
from rapidfuzz.distance import Levenshtein

from voiceour_bench.paired_gate import _candidate_deletion_hazards
from voiceour_bench.report import read_jsonl

ARMS = ("stock", "specialist", "switch", "stock-lm", "specialist-lm", "switch-lm")
PRIMARY = "switch-lm"
SPAN = re.compile(r"[A-Za-z0-9]+(?:[./:_-][A-Za-z0-9]+)*")
POLARITY = frozenset("never not no without unless except neither nor cannot".split())
DRAWS, SEED = 10_000, 20261221


def details(prompt: str) -> list[list[str]]:
    """Keep every occurrence, even if a repeated value normalizes to the same words."""
    return [value for part in SPAN.findall(unicodedata.normalize("NFKC", prompt))
            if tasks.CUE.search(part) and (value := words(part))]


def contains_all(targets: list[list[str]], output: list[str]) -> bool:
    """Earliest nonoverlapping exact phrase matches leave the most room for remaining targets."""
    cursor = 0
    for target in targets:
        for start in range(cursor, len(output) - len(target) + 1):
            if output[start:start + len(target)] == target:
                cursor = start + len(target)
                break
        else:
            return False
    return True


def markers(tokens: list[str]) -> tuple[list[str], list[str]]:
    return ([w for w in tokens if w in POLARITY or w.endswith("n't")],
            [w for w in tokens if any(c.isdigit() for c in w)])


def compare(row: dict, readings: dict[str, str], targets: list[list[str]], ref: list[str]) -> dict[str, Counter]:
    expected = markers(ref)
    stock = readings["stock"]
    results = {}
    for text in dict.fromkeys(readings.values()):
        tokens = words(text)
        signs, numbers = markers(tokens)
        spans = _candidate_deletion_hazards(row["id"], row["reference"], stock, text) if text != stock else ()
        results[text] = Counter(
            readings=1, words=len(ref), edits=Levenshtein.distance(ref, tokens), exact=int(tokens == ref),
            detail_readings=int(bool(targets)), complete=int(bool(targets) and contains_all(targets, tokens)),
            polarity=int(signs != expected[0]), numbers=int(numbers != expected[1]), new_spans=len(spans),
            changed=int(text != stock),
        )
    for value in results.values():
        for key in ("exact", "complete", "polarity", "numbers"):
            delta = value[key] - results[stock][key]
            value[key + "_up"] = int(delta > 0)
            value[key + "_down"] = int(delta < 0)
    return {arm: results[text] for arm, text in readings.items()}


def paired(groups: list[dict[str, Counter]]) -> dict:
    """Candidate minus stock, resampling tasks, never treating five takes as independent."""
    keys = ("edit_points", "exact", "all_five_exact", "complete", "all_five_complete")
    deltas = []
    for group in groups:
        old, new = group["stock"], group[PRIMARY]
        deltas.append([old["words"], new["edits"] - old["edits"], *(new[k] - old[k] for k in keys[1:])])
    data = np.asarray(deltas)
    rng = np.random.default_rng(SEED)
    draws = np.empty((DRAWS, len(keys)), dtype=np.float64)
    for i in range(0, DRAWS, 200):
        batch = draws[i:i + 200]
        counts = data[rng.integers(len(groups), size=(len(batch), len(groups)))].sum(axis=1)
        batch[:] = counts[:, 1:]
        batch[:, 0] *= 100 / counts[:, 0]
    return dict(zip(keys, np.percentile(draws, (2.5, 97.5), axis=0).T.tolist(), strict=True))


def summary(groups: list[dict[str, Counter]]) -> dict:
    arms = {}
    for name in ARMS:
        exact, complete = [0] * 6, [0] * 6
        total = Counter()
        for group in groups:
            counts = group[name]
            exact[counts["exact"]] += 1
            if counts["detail_readings"]:
                complete[counts["complete"]] += 1
            counts["all_five_exact"] = int(counts["exact"] == 5)
            counts["all_five_complete"] = int(counts["complete"] == 5)
            total.update(counts)
        arms[name] = {"counts": total, "edit_percent": 100 * total["edits"] / total["words"],
                      "exact_histogram": exact, "complete_histogram": complete}
    return {"arms": arms, "paired95": paired(groups)}


def measure(rows: list[dict], predictions: list[dict]) -> dict:
    if not rows or len(rows) != len(predictions):
        raise ValueError("need one prediction per recording")
    seen, takes, prompts = set(), defaultdict(set), {}
    groups = {mode: defaultdict(lambda: {arm: Counter() for arm in ARMS}) for mode in ("raw", "rendered")}
    for row, item in zip(rows, predictions, strict=True):
        if row["id"] in seen or row["id"] != item.get("id") or item.get("error") is not None:
            raise ValueError("duplicate, missing, failed or unordered prediction")
        seen.add(row["id"])
        raw = item.get("arms")
        if not isinstance(raw, dict) or raw.keys() != set(ARMS) or not all(isinstance(v, str) for v in raw.values()):
            raise ValueError("invalid prediction arms")
        group, take = row["recording_id"], row["take"]
        if not row["admitted"] or take in takes[group] or take not in range(1, 6):
            raise ValueError("invalid task membership")
        takes[group].add(take)
        if group not in prompts:
            prompts[group] = row["reference"], details(row["reference"]), words(row["reference"])
        prompt, targets, ref = prompts[group]
        if row["reference"] != prompt or not ref:
            raise ValueError("inconsistent or empty task reference")
        staged = {text: render.render(text) for text in set(raw.values())}
        branch = "specialist" if staged[raw["stock"]] != raw["stock"] else "stock"
        if any(raw["switch" + suffix] != raw[branch + suffix] for suffix in ("", "-lm")):
            raise ValueError("switch did not follow stock text")
        for mode, readings in (("raw", raw), ("rendered", {k: staged[t] for k, t in raw.items()})):
            for arm, counts in compare(row, readings, targets, ref).items():
                groups[mode][group][arm].update(counts)
    if any(len(ids) != 5 for ids in takes.values()):
        raise ValueError("incomplete five-take group")
    results = {mode: summary([data[k] for k in sorted(takes)]) for mode, data in groups.items()}
    raw_arms = results["raw"]["arms"]
    base, trial = raw_arms["stock"]["counts"], raw_arms[PRIMARY]["counts"]
    checks = {
        "edit_reduction": 20 * trial["edits"] <= 19 * base["edits"],
        "exact_readings": trial["exact"] >= base["exact"],
        "exact_tasks": trial["all_five_exact"] >= base["all_five_exact"],
    }
    for mode, result in results.items():
        counts = result["arms"][PRIMARY]["counts"]
        for key in ("complete_down", "polarity_up", "numbers_up", "new_spans"):
            checks[mode + "_no_" + key] = counts[key] == 0
    return {"tasks": len(takes), "detail_tasks": sum(bool(t) for _, t, _ in prompts.values()),
            "details": sum(len(t) for _, t, _ in prompts.values()), "draws": DRAWS, "seed": SEED,
            "results": results, "primary": PRIMARY, "checks": checks, "passes": all(checks.values())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    plan = tasks.plan()
    if version("whisper-normalizer") != "0.1.12":
        raise ValueError("wrong word normalization version")
    q.checked(Path(render.__file__), plan["pins"]["renderer"])
    path = q.checked(tasks.ROOT / "evaluation.jsonl", tasks.EVALUATION)
    result = measure(read_jsonl(path), read_jsonl(args.predictions))
    result.update(manifest=tasks.EVALUATION, predictions=q.sha(args.predictions), renderer=plan["pins"]["renderer"])
    with args.output.open("xb") as stream:
        stream.write(q.canonical(result))


if __name__ == "__main__":
    main()
