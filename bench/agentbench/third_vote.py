"""Let a third recognizer break the tie between a pair's text and the pair's own second network.

    uv --no-config run --project bench python bench/agentbench/third_vote.py PAIR.jsonl THIRD.jsonl OUT.jsonl

research/prereg/agentbench-w13.md freezes this rule. A place of the pair's text changes only where the second network's
own reading and the third recognizer's reading both have the same other words. So two of three readers must agree, and
a tie keeps the pair's words. There is no score, threshold or fitted weight. Text with spoken structure, which
`render.render` would rewrite, stays as it is: there the pair is the specialist.

PAIR rows hold `id`, `spoken` (the pair's text) and `second` (its second network's reading). THIRD rows hold `id`,
`text` and optionally `cut`, true when the reading did not end by itself; such a reading has no vote. Words are those
of the scorer's normalizer. A change replaces whole raw tokens, and the new ones come from the second network, or from
the third reader where a token of the second would also hold words outside the place. If the built text does not have
exactly the chosen words, the recording keeps the pair's text.
"""

import json
import sys
from functools import lru_cache
from itertools import accumulate
from pathlib import Path
from typing import NamedTuple

import render
from rapidfuzz.distance import Levenshtein

from voiceour_bench.normalizer import english_normalize

GAP = 0.6  # a word without a partner; two different words cost 0.4 and 0.6 times their share of different letters
LONGEST = 8  # words on either side of one change


class Reading(NamedTuple):
    words: tuple[str, ...]
    units: tuple[str, ...]  # raw tokens; several stand together where the normalizer reads them as one
    ends: tuple[int, ...]  # words up to and including each unit


class Path_(NamedTuple):
    steps: tuple[tuple[int, int], ...]  # (words of the pair's text, words of the other), from (0, 0) to the end
    low: tuple[int, ...]  # the first and the last place of the other text at each place of the pair's
    high: tuple[int, ...]


class Change(NamedTuple):
    start: int
    end: int
    words: tuple[str, ...]
    said: tuple[tuple[int, int], ...]  # where each of the two readers has these words


@lru_cache(maxsize=65536)
def normalized(text: str) -> tuple[str, ...]:
    return tuple(english_normalize(text).split())


def read(text: str) -> Reading:
    """The words of a text, and the raw tokens that can be cut out without changing any other word."""
    tokens, full = text.split(), normalized(text)
    alone = [normalized(token) for token in tokens]
    if tuple(word for words in alone for word in words) == full:
        return Reading(full, tuple(tokens), tuple(accumulate(map(len, alone))))
    units, ends, start = [], [], 0
    for k in range(1, len(tokens) + 1):
        left = normalized(" ".join(tokens[:k]))
        if left + normalized(" ".join(tokens[k:])) == full:
            units.append(" ".join(tokens[start:k]))
            ends.append(len(left))
            start = k
    return Reading(full, tuple(units), tuple(ends))


@lru_cache(maxsize=65536)
def cost(a: str, b: str) -> float:
    return 0.0 if a == b else 0.4 + 0.6 * Levenshtein.normalized_distance(a, b)


def align(base: tuple[str, ...], other: tuple[str, ...]) -> Path_:
    """The cheapest alignment. Going back from the end, ties prefer a pair, then a word only the pair's text has."""
    n, m = len(base), len(other)
    best = [[GAP * (i + j) for j in range(m + 1)] for i in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            best[i][j] = min(best[i - 1][j - 1] + cost(base[i - 1], other[j - 1]), best[i - 1][j] + GAP,
                             best[i][j - 1] + GAP)
    i, j, steps = n, m, [(n, m)]
    while i or j:
        here = best[i][j]
        if i and j and abs(best[i - 1][j - 1] + cost(base[i - 1], other[j - 1]) - here) < 1e-9:
            i, j = i - 1, j - 1
        elif i and abs(best[i - 1][j] + GAP - here) < 1e-9:
            i -= 1
        else:
            j -= 1
        steps.append((i, j))
    steps.reverse()
    low, high = [m] * (n + 1), [0] * (n + 1)
    for i, j in steps:
        low[i], high[i] = min(low[i], j), max(high[i], j)
    return Path_(tuple(steps), tuple(low), tuple(high))


def has(new: tuple[str, ...], start: int, end: int, said: tuple[str, ...], path: Path_) -> tuple[int, int] | None:
    """Where a reader has the words `new` for the pair's words from start to end."""
    if start == end:
        places = range(path.low[start], path.high[start] - len(new) + 1)
        return next(((a, a + len(new)) for a in places if said[a:a + len(new)] == new), None)
    for a in range(path.high[start], path.low[start] - 1, -1):
        b = a + len(new)
        if path.low[end] <= b <= path.high[end] and said[a:b] == new:
            return a, b
    return None


def differences(base: Reading, other: Reading, path: Path_) -> set[tuple[int, int, tuple[str, ...]]]:
    """Every part of every stretch where the other text differs, cut only between raw tokens of both."""
    cuts = {0, *base.ends}, {0, *other.ends}
    steps = path.steps
    clean = [i in cuts[0] and j in cuts[1] for i, j in steps]
    same = [b[0] > a[0] and b[1] > a[1] and base.words[a[0]] == other.words[a[1]]
            for a, b in zip(steps, steps[1:], strict=False)]
    found, k = set(), 0
    while k < len(same):
        if same[k]:
            k += 1
            continue
        start = end = k
        while end < len(same) and not same[end]:
            end += 1
        k = end
        while not clean[start]:
            start -= 1
        while not clean[end]:
            end += 1
        nodes = [steps[x] for x in range(start, end + 1) if clean[x]]
        for x, (i, a) in enumerate(nodes):
            for j, b in nodes[x + 1:]:
                if j - i <= LONGEST and b - a <= LONGEST and base.words[i:j] != other.words[a:b]:
                    found.add((i, j, other.words[a:b]))
    return found


def agreed(base: Reading, readers: list[tuple[Reading, Path_]]) -> list[Change]:
    """The changes that both readers have, the longest first, without overlaps. Two that touch are both taken only if
    one reader has them in one run."""
    found = set().union(*(differences(base, reading, path) for reading, path in readers))
    both = []
    for start, end, new in found:
        said = tuple(has(new, start, end, reading.words, path) for reading, path in readers)
        if None not in said:
            both.append(Change(start, end, new, said))
    taken: list[Change] = []
    for change in sorted(both, key=lambda c: (-max(c.end - c.start, len(c.words)), c.start, c.end, c.words)):
        if all(beside(change, other) for other in taken):
            taken.append(change)
    return sorted(taken)


def beside(a: Change, b: Change) -> bool:
    if (b.start, b.end) < (a.start, a.end):
        a, b = b, a
    if b.start < a.end or (a.start, a.end) == (b.start, b.end):
        return False
    return b.start > a.end or any(y[0] == x[1] for x, y in zip(a.said, b.said, strict=True))


def build(text: str, base: Reading, readers: list[Reading], taken: list[Change]) -> str:
    """The pair's text with the changes, or the text itself if the result does not have exactly the chosen words."""
    raw: list[str] = []
    want: list[str] = []
    unit = done = 0
    starts = (0, *base.ends[:-1])
    for change in taken:
        after = (k for k in range(unit, len(base.units)) if starts[k] >= change.start and base.ends[k] > change.start)
        cut = next(after, len(base.units))
        raw += base.units[unit:cut]
        want += base.words[done:change.start]
        unit = cut
        while change.end > change.start and unit < len(base.units) and starts[unit] < change.end:
            unit += 1
        if change.words:
            for reader, (a, b) in zip(readers, change.said, strict=True):
                if a in {0, *reader.ends} and b in reader.ends:
                    raw += [u for u, s, e in zip(reader.units, (0, *reader.ends[:-1]), reader.ends, strict=True)
                            if s >= a and e <= b and e > s]
                    break
        want += change.words
        done = change.end
    out = " ".join((*raw, *base.units[unit:]))
    return out if normalized(out) == (*want, *base.words[done:]) else text


def vote(pair: str, second: str, third: str) -> str:
    """The pair's text after the vote of its second network and the third recognizer."""
    base = read(pair)
    if not base.words or render.render(pair) != pair:
        return pair
    readers = [read(second), read(third)]
    taken = agreed(base, [(reading, align(base.words, reading.words)) for reading in readers])
    return build(pair, base, readers, taken) if taken else pair


def rows(path: str) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line]


def main(pair: str, third: str, out: str) -> None:
    ours, theirs = rows(pair), rows(third)
    if [r["id"] for r in ours] != [r["id"] for r in theirs]:
        raise ValueError("the two files do not hold the same recordings in the same order")
    changed = 0
    with Path(out).open("x", encoding="utf-8") as handle:
        for a, b in zip(ours, theirs, strict=True):
            text = a["spoken"] if b.get("cut") else vote(a["spoken"], a["second"] or "", b["text"])
            changed += text != a["spoken"]
            handle.write(json.dumps({"id": a["id"], "spoken": text}, ensure_ascii=False) + "\n")
    print(f"{len(ours)} recordings, {changed} changed")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
