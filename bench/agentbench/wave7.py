"""W7 conditions that W6's decision code does not check. Pure functions: they read no file and no recording.

The W7 protocol asks two things of a candidate beyond W6's gates. Its size: the native recognizer keeps the pin's
size, and the recognizer and the language model together stay under 1 GB. And for the state-of-the-art estimate,
that `sealed` is "at least as good as `dev` within the 95% interval of a paired resample of recordings".

The two parts hold different recordings, so nothing pairs a `dev` recording with a `sealed` one, and that sentence
has two readings. `part_gap` is the plain one and decides: recordings are redrawn within each part, and `sealed` is
not worse unless the whole interval of its WER minus `dev`'s lies above zero. `gain_gap` is reported beside it and
decides nothing: it pairs the candidate with the incumbent on each recording and asks whether the share of the
incumbent's word errors that the candidate removes is as large on `sealed` as on `dev`. `sealed` is the easier part
for the incumbent, so the first reading alone can hide a candidate fitted to `dev`.
"""

import random

GIGABYTE = 1_000_000_000
DRAWS = 10_000
SEED = 20261219


def size(pin_bytes: int, candidate_bytes: int, language_model_bytes: int = 0) -> dict:
    """The size conditions: the candidate file is the pin's size, and it and the language model are under 1 GB."""
    total = candidate_bytes + language_model_bytes
    return {"pin_bytes": pin_bytes, "candidate_bytes": candidate_bytes,
            "language_model_bytes": language_model_bytes, "total_bytes": total,
            "no_size_change": candidate_bytes == pin_bytes, "under_one_gigabyte": total < GIGABYTE}


def interval(values: list[float]) -> tuple[float, float]:
    """The 2.5th and 97.5th percentiles of `values`, by nearest rank."""
    ordered = sorted(values)
    return ordered[round(0.025 * (len(ordered) - 1))], ordered[round(0.975 * (len(ordered) - 1))]


def resampled(rows: list, statistic, rng: random.Random, draws: int) -> list[float]:
    return [statistic([rows[rng.randrange(len(rows))] for _ in rows]) for _ in range(draws)]


def wer(rows: list[tuple[int, int]]) -> float:
    """Pooled WER in points of recordings given as (word errors, reference words)."""
    return 100 * sum(errors for errors, _ in rows) / sum(words for _, words in rows)


def gain(rows: list[tuple[int, int]]) -> float:
    """The share of the incumbent's word errors the candidate removes, in points: rows are (incumbent, candidate)."""
    return 100 * (1 - sum(candidate for _, candidate in rows) / sum(incumbent for incumbent, _ in rows))


def gap(dev: list, sealed: list, statistic, draws: int, seed: int) -> dict:
    """`statistic` on `sealed` minus on `dev`, with the 95% interval of recordings redrawn within each part."""
    rng = random.Random(seed)
    low, high = interval([after - before for before, after in zip(
        resampled(dev, statistic, rng, draws), resampled(sealed, statistic, rng, draws), strict=True)])
    return {"dev": statistic(dev), "sealed": statistic(sealed), "difference": statistic(sealed) - statistic(dev),
            "interval95": [low, high], "draws": draws, "seed": seed}


def part_gap(dev: list[tuple[int, int]], sealed: list[tuple[int, int]], draws: int = DRAWS, seed: int = SEED) -> dict:
    """The protocol's plain reading. `sealed` is not worse unless its whole WER interval lies above `dev`'s."""
    found = gap(dev, sealed, wer, draws, seed)
    return {**found, "sealed_not_worse": found["interval95"][0] <= 0}


def gain_gap(dev: list[tuple[int, int]], sealed: list[tuple[int, int]], draws: int = DRAWS, seed: int = SEED) -> dict:
    """The paired reading, reported only. The gain holds unless its whole interval on `sealed` lies below `dev`'s."""
    found = gap(dev, sealed, gain, draws, seed)
    return {**found, "gain_holds": found["interval95"][1] >= 0}


def fused_setting(dev: dict, general: dict) -> dict:
    """The protocol's one decoder setting, from the `beam.py tune` reports of one recognizer on `dev` and on the
    general reference: of the settings both grids hold at their first beam, the one with the lowest sum of two
    ratios on the tuning halves, `dev` leaderboard WER over greedy's and general macro U-WER over greedy's. A tie
    goes to the smaller alpha, then beta, then gamma. A recognizer is not told what kind of speech it hears, so one
    setting serves both; `tune`'s own choice, per instrument, is not this one."""
    def tuned(report: dict) -> tuple[int, float, dict]:
        beam = report["grid"][0]["beam"]
        greedy = next(run for run in report["plain"] if run["beam"] == 0)["halves"][0]["wer"]
        return beam, greedy, {tuple(run["fusion"]): run["halves"][0]["wer"]
                              for run in report["grid"] if run["beam"] == beam}

    (beam, dev_greedy, dev_grid), (other, general_greedy, general_grid) = tuned(dev), tuned(general)
    if beam != other:
        raise ValueError(f"the two grids use beams {beam} and {other}")
    shared = sorted(dev_grid.keys() & general_grid.keys())
    if not shared:
        raise ValueError("the two grids share no setting")
    ratios = {fusion: (dev_grid[fusion] / dev_greedy, general_grid[fusion] / general_greedy) for fusion in shared}
    alpha, beta, gamma = best = min(shared, key=lambda fusion: (sum(ratios[fusion]), fusion))
    return {"alpha": alpha, "beta": beta, "gamma": gamma, "beam": beam, "settings": len(shared),
            "dev_ratio": ratios[best][0], "general_ratio": ratios[best][1]}
