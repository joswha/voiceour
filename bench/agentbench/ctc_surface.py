"""Find a cheapest raw CTC frame assignment spelling a given byte string, without beam pruning.

This measures the support of an existing shortlist, not whether a recognizer could choose the target.
Pass the bytes each nonblank ID emits *before* whitespace cleanup. A silent nonblank label emits b""
but interrupts a repeat. Split UTF-8 bytes stay separate until the entire path has been assembled.
"""

import math
from collections.abc import Sequence
from typing import NamedTuple

import numpy as np


class SurfacePath(NamedTuple):
    gap: float
    labels: tuple[int, ...]


def _advance(target: bytes, pos: int, piece: bytes) -> int:
    # Consume the first whitespace byte at an interior boundary. Ignore the rest, including
    # leading and trailing whitespace. A space in the middle of a target word is impossible.
    for char in piece:
        if char in b" \t\r\n\v\f":
            if not pos or pos == len(target) or target[pos - 1] == 32:
                continue
            char = 32
        if pos == len(target) or target[pos] != char:
            return -1
        pos += 1
    return pos


def surface_path(ids: np.ndarray, logp: np.ndarray, pieces: Sequence[bytes], target: bytes,
                 floor: float = -math.inf) -> SurfacePath | None:
    """Return the best path's loss in nats against greedy, and its raw IDs, or None if impossible.

    Use `beam.frames` extension rules: each row's first label is maximal and always available;
    other labels below `floor` can only be blank (ID zero) or repeat the previous raw label.
    Whitespace on both sides is folded as by `b" ".join(text.split())`. This does not apply
    Unicode decoding or the no-speech override. Break ties by the sequence of column indices.
    """
    ids = np.asarray(ids)
    logp = np.asarray(logp, dtype=np.float64)
    if ids.ndim != 2 or not ids.shape[1] or ids.shape != logp.shape:
        raise ValueError("need matching frame-by-label tables with at least one column")
    if ids.dtype.kind not in "ui" or np.any(ids < 0) or np.any(ids >= len(pieces)):
        raise ValueError("expected integer IDs within the piece table")
    if not np.isfinite(logp).all() or np.any(logp > logp[:, :1]) or math.isnan(floor):
        raise ValueError("need finite scores with a maximum in the first column and a valid floor")

    goal = b" ".join(target.split())
    bits = (ids.shape[1] - 1).bit_length()
    # All paths in one layer have the same number of frames. Packing the ranks into an integer
    # gives lexicographic ties and a witness without keeping discarded layers of backpointers.
    live = {0: {0: (0.0, 0)}}
    transitions = {}
    for row, scores in zip(ids, logp, strict=True):
        offers = [(int(k), scores[0] - x, not i or x >= floor, i)
                  for i, (k, x) in enumerate(zip(row, scores, strict=True))]
        following = {}
        for pos, ends in live.items():
            # Extending with k can use any previous ending except k itself. Only two minima
            # with different last IDs are needed. Repeating k consumes no additional bytes.
            best = min(ends, key=ends.get)
            first = ends[best]
            second = min((v for k, v in ends.items() if k != best), default=None)
            for k, cost, allowed, rank in offers:
                if k in ends:
                    loss, code = ends[k]
                    key = (pos, k)
                    candidate = (loss + cost, (code << bits) | rank)
                    if key not in following or candidate < following[key]:
                        following[key] = candidate
                prev = second if k == best else first
                if prev is None or (k and not allowed):
                    continue
                if not k:
                    end = pos
                else:
                    edge = (pos, k)
                    if edge not in transitions:
                        transitions[edge] = _advance(goal, pos, pieces[k])
                    end = transitions[edge]
                    if end < 0:
                        continue
                key = (end, k)
                candidate = (prev[0] + cost, (prev[1] << bits) | rank)
                if key not in following or candidate < following[key]:
                    following[key] = candidate
        if not following:
            return None
        live = {}
        for (pos, k), value in following.items():
            live.setdefault(pos, {})[k] = value
    if len(goal) not in live:
        return None
    loss, code = min(live[len(goal)].values())
    mask = (1 << bits) - 1
    path = [0] * len(ids)
    for i in reversed(range(len(ids))):
        path[i] = int(ids[i, code & mask])
        code >>= bits
    return SurfacePath(float(loss), tuple(path))
