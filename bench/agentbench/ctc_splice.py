"""Sum complete CTC alignments for many independent edits to one token sequence."""

from collections.abc import Sequence
from operator import index

import numpy as np
from ctc_gap import _scan

Splice = tuple[int, int, Sequence[int]]


def _enter(ends, repeated):
    # All scores are relative to the all-blank path, so extending with a blank costs zero.
    # At t we can enter from a run ending before t, or before t-1 for an equal label.
    sums = np.empty(len(ends) + 2)
    sums[:2] = -np.inf
    np.logaddexp.accumulate(ends, out=sums[2:])
    return sums[:-2] if repeated else sums[1:-1]


def splice_scores(logp: np.ndarray, base: Sequence[int], edits: Sequence[Splice]) -> np.ndarray:
    """Return the base log mass, then the mass after each separate (start, stop, replacement).

    Offsets index the collapsed base labels, stop exclusive. Inputs are finite frame log scores.
    Column 0 is blank. Columns not used in any target can be omitted without renormalizing.
    Impossible sequences get -inf. No language scores, search cutoffs or token rewriting apply.
    """
    logp = np.asarray(logp, dtype=np.float64)
    if logp.ndim != 2 or not logp.shape[1] or not np.isfinite(logp).all():
        raise ValueError("expected a finite frame-by-label table with a blank column")
    frames, width = logp.shape
    size = len(base)
    for start, stop, _ in edits:
        if not 0 <= index(start) <= index(stop) <= size:
            raise ValueError("splice outside the base sequence")
    blank = logp[:, 0]
    initial = np.zeros(frames)

    def enter(ends, same):
        return initial if ends is None else _enter(ends, same)

    def step(ends, previous, label, reverse=False):
        if not 0 < index(label) < width:
            raise ValueError("expected a nonblank label in the score table")
        odds = logp[:, label] - blank
        if reverse:
            odds = odds[::-1]
        # End the current nonblank run exactly at t, either starting now or continuing.
        return _scan(enter(ends, previous == label) + odds, odds)[1:]

    def finish(ends):
        return 0.0 if ends is None else np.logaddexp.reduce(ends)

    # Keep only requested cuts. A cached suffix starts on its first nonblank frame;
    # all preceding blanks belong to the prefix. This gives every raw path one cut.
    left = {start: None for start, _, _ in edits}
    right = {stop: None for _, stop, _ in edits if stop < size}
    current = None
    for i, label in enumerate(base):
        if i in left:
            left[i] = current
        current = step(current, base[i - 1] if i else None, label)
    if size in left:
        left[size] = current
    scores = np.empty(len(edits) + 1)
    scores[0] = finish(current)
    current = None
    for i in range(size - 1, min(right, default=size) - 1, -1):
        current = step(current, base[i + 1] if i + 1 < size else None, base[i], reverse=True)
        if i in right:
            right[i] = current[::-1]

    for j, (start, stop, replacement) in enumerate(edits, 1):
        current = left[start]
        previous = base[start - 1] if start else None
        for label in replacement:
            current = step(current, previous, label)
            previous = label
        if stop == size:
            scores[j] = finish(current)
        else:
            scores[j] = np.logaddexp.reduce(enter(current, previous == base[stop]) + right[stop])
    scores += blank.sum()
    return scores
