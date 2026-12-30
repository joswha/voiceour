"""Let any number of recognizers vote on the words of one text. The general form of third_vote.py.

    uv --no-config run --project bench python bench/agentbench/equal_vote.py TEXTS.jsonl OUT.jsonl READER.jsonl ...

research/prereg/agentbench-w13-vote.md freezes this rule. At a place of the text, other words win if more readers have
them than have the text's own words, the text itself counted; a tie keeps the text. A reader with a third wording
counts for neither side. No reader has a weight, and there is no threshold. Text with spoken structure, which
`render.render` would rewrite, stays as it is. New words are written as the first reader that has them writes them.

TEXTS rows hold `id` and `spoken`; READER rows hold `id` and `text`, the same recordings in the same order.
"""

import json
import sys
from pathlib import Path

import render
from third_vote import Change, Path_, Reading, align, build, differences, has, read, rows


def keeps(old: tuple[str, ...], new: tuple[str, ...], start: int, end: int, said: tuple[str, ...], path: Path_) -> bool:
    """Whether a reader has the text's own words `old` there and not `new`."""
    if start == end:
        return path.low[start] >= path.high[start]  # it has no word either
    widest, narrowest = said[path.low[start]:path.high[end]], said[path.high[start]:path.low[end]]
    return widest == old or (narrowest == old and len(new) <= len(old))


def apart(a: Change, b: Change) -> bool:
    """Two changes that touch are both taken only if one reader has them in one run."""
    if (b.start, b.end) < (a.start, a.end):
        a, b = b, a
    if b.start < a.end or (a.start, a.end) == (b.start, b.end):
        return False
    return b.start > a.end or any(x and y and y[0] == x[1] for x, y in zip(a.said, b.said, strict=True))


def elected(base: Reading, readers: list[tuple[Reading, Path_]]) -> list[Change]:
    """The changes with more readers for them than against them: the widest lead first, then the longest."""
    found = []
    for start, end, new in set().union(*(differences(base, reading, path) for reading, path in readers)):
        said = tuple(has(new, start, end, reading.words, path) for reading, path in readers)
        old = base.words[start:end]
        against = sum(where is None and keeps(old, new, start, end, reading.words, path)
                      for where, (reading, path) in zip(said, readers, strict=True))
        lead = sum(where is not None for where in said) - 1 - against
        if lead > 0:
            found.append((-lead, -max(end - start, len(new)), Change(start, end, new, said)))
    taken: list[Change] = []
    for _, _, change in sorted(found, key=lambda x: (x[0], x[1], x[2][:3])):
        if all(apart(change, other) for other in taken):
            taken.append(change)
    return sorted(taken, key=lambda c: c[:3])


def vote(text: str, others: list[str]) -> str:
    base = read(text)
    if not base.words or render.render(text) != text:
        return text
    readers = [read(other) for other in others]
    taken = elected(base, [(reading, align(base.words, reading.words)) for reading in readers])
    if not taken:
        return text
    # build() copies from a reader only at a place inside its text, so (-1, -1) stands for a reader without the words.
    marked = [c._replace(said=tuple(where or (-1, -1) for where in c.said)) for c in taken]
    return build(text, base, readers, marked)


def main(texts: str, out: str, *others: str) -> None:
    ours, theirs = rows(texts), [rows(other) for other in others]
    ids = [r["id"] for r in ours]
    if any([r["id"] for r in reader] != ids for reader in theirs):
        raise ValueError("the files do not hold the same recordings in the same order")
    changed = 0
    with Path(out).open("x", encoding="utf-8") as handle:
        for row, *said in zip(ours, *theirs, strict=True):
            text = vote(row["spoken"], [r["text"] for r in said])
            changed += text != row["spoken"]
            handle.write(json.dumps({"id": row["id"], "spoken": text}, ensure_ascii=False) + "\n")
    print(f"{len(ours)} recordings, {len(others) + 1} readers, {changed} changed")


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
