"""Offline exact CTC sums for one extra word at a specified gap. No decoding or rewriting.

Supply the log scores from one utterance: column 0 is blank, 1 is the word delimiter and
2 onward are letters. Omit unsupported labels without renormalizing. Each word, including
the last, ends in exactly one delimiter after CTC collapse. Scores for different gaps may
cover the same output (e.g. inserting an adjacent copy); do not add them as disjoint events.
"""

from collections.abc import Iterable, Sequence
from itertools import chain
from operator import index
from typing import NamedTuple

import numpy as np

Word = tuple[int, ...]


class GapScores(NamedTuple):
    original: float
    any_word: np.ndarray
    specified: dict[tuple[int, Word], float]


def _scan(enter, stay):
    """Log-space x[t+1] = enter[t] + x[t] * stay[t], with zero mass before the first frame."""
    prefix = np.cumsum(stay)
    result = np.empty(len(stay) + 1)
    result[0] = -np.inf
    np.subtract(enter, prefix, out=result[1:])
    np.logaddexp.accumulate(result[1:], out=result[1:])
    result[1:] += prefix
    return result


def _spell(logp, start, labels):
    """Start at an utterance edge or after a different label. Track blank and nonblank endings."""
    previous = None
    total = blank = start
    for label in labels:
        incoming = blank if previous == label else total
        score = logp[:, label]
        letter = _scan(incoming[:-1] + score, score)
        blank = _scan(letter[:-1] + logp[:, 0], logp[:, 0])
        total = np.logaddexp(letter, blank)
        previous = label
    return total, letter


def _boundaries(logp, words, reverse):
    mass = np.empty(len(logp) + 1)
    mass[0] = 0
    np.cumsum(logp[:, 0], out=mass[1:])
    yield mass
    for word in words:
        labels = chain((1,), reversed(word)) if reverse else chain(word, (1,))
        mass, _ = _spell(logp, mass, labels)
        yield mass


def gap_scores(logp: np.ndarray, words: Sequence[Word], probes: Iterable[tuple[int, Word]] = ()) -> GapScores:
    """Return log masses for the original, every single wildcard gap and requested exact insertions.

    Cut each path immediately before the first letter of the inserted word and immediately after
    its last nonblank delimiter frame. Blank runs at either cut belong to the unchanged neighbors.
    These cuts are unique: the preceding prefix ends in a delimiter or is empty, while the suffix
    begins with a letter or is empty. Between those cuts, a wildcard must start with a letter,
    may continue with any letters or blanks, and must finish with a contiguous delimiter run.
    """
    logp = np.asarray(logp, dtype=np.float64)
    if logp.ndim != 2 or logp.shape[1] < 3 or not np.isfinite(logp).all():
        raise ValueError("need finite frame scores for blank, delimiter and at least one letter")

    def checked(word):
        if not word or any(not 2 <= index(label) < logp.shape[1] for label in word):
            raise ValueError("expected a nonempty word of letter IDs")
        return word

    for word in words:
        checked(word)
    queries = {}
    for pos, probe in probes:
        if not 0 <= index(pos) <= len(words):
            raise ValueError("gap outside the transcript")
        queries.setdefault(pos, set()).add(checked(probe))

    suffixes = list(_boundaries(logp[::-1], reversed(words), True))
    letters = np.logaddexp.reduce(logp[:, 2:], axis=1)
    continuation = np.logaddexp(letters, logp[:, 0])
    delimiter = logp[:, 1]
    any_word = np.empty(len(words) + 1)
    specified = {}
    for pos, start in enumerate(_boundaries(logp, words, False)):
        suffix = suffixes.pop()[::-1]
        inside = _scan(start[:-1] + letters, continuation)
        end = _scan(inside[:-1] + delimiter, delimiter)
        any_word[pos] = np.logaddexp.reduce(end + suffix)
        for probe in queries.get(pos, ()):
            _, end = _spell(logp, start, chain(probe, (1,)))
            specified[pos, probe] = float(np.logaddexp.reduce(end + suffix))
    return GapScores(float(start[-1]), any_word, specified)
