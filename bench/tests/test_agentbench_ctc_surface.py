import itertools
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from ctc_surface import SurfacePath, surface_path  # noqa: E402


def spell(pieces, path):
    emitted = b"".join(pieces[k] for k, _ in itertools.groupby(path) if k)
    return b" ".join(emitted.split())


@pytest.mark.parametrize("floor", [-np.inf, -12, 0])
def test_minimum_loss_and_witness_match_every_short_path(floor):
    pieces = [b"", b"ab", b"a", b"b", b"\t", b" a", b""]
    ids = np.array([[1, 2, 0, 5], [3, 5, 6, 1], [4, 3, 0, 6], [1, 2, 0, 4], [1, 3, 5, 0]])
    scores = np.array([[-1, -1, -2, -13], [-2, -2, -3, -20], [-1, -2, -15, -16],
                       [-3, -4, -5, -17], [-13, -13, -14, -15]], dtype=np.float16)
    best = {}
    for ranks in itertools.product(range(4), repeat=len(ids)):
        labels = tuple(ids[np.arange(len(ids)), ranks])
        if any(k and j and k != prev and scores[i, j] < floor
               for i, (k, j, prev) in enumerate(zip(labels, ranks, (0, *labels[:-1]), strict=True))):
            continue
        text = spell(pieces, labels)
        gap = sum(float(scores[i, 0]) - float(scores[i, j]) for i, j in enumerate(ranks))
        best[text] = min((gap, ranks, labels), best.get(text, (np.inf,)))
    for text, (gap, _, labels) in best.items():
        assert surface_path(ids, scores, pieces, text, floor) == SurfacePath(gap, labels)
    assert surface_path(ids, scores, pieces, b"unavailable", floor) is None


def test_repeat_is_not_a_new_extension_below_floor():
    ids = np.array([[1, 0], [2, 1], [0, 1], [1, 2]])
    scores = np.array([[0, -13], [0, -13], [0, -14], [-15, -15]])
    assert surface_path(ids, scores, [b"", b"q", b"x"], b"qq", -12) == SurfacePath(13, (1, 1, 0, 1))
    assert surface_path(ids[:2], scores[:2], [b"", b"q", b"x"], b"qq", -12) is None


def test_silent_nonblank_and_split_bytes_do_not_merge_adjacent_occurrences():
    labels = (1, 2, 3, 4, 3, 5, 6)
    pieces = [b"", b"\xc3", b"\xa9", b"t", b"", b"\n ", b" x\t"]
    ids = np.array(labels)[:, None]
    scores = np.zeros_like(ids)
    assert surface_path(ids, scores, pieces, " étt  x ".encode()) == SurfacePath(0, labels)
    assert surface_path(ids, scores, pieces, "ét x".encode()) is None
    assert surface_path(ids, scores, pieces, "éttx".encode()) is None


def test_more_expensive_predecessor_may_be_the_only_valid_extension():
    ids = np.array([[1, 2], [1, 0]])
    scores = np.array([[0, -4], [0, -10]])
    assert surface_path(ids, scores, [b"", b"z", b"z"], b"zz") == SurfacePath(4, (2, 1))


def test_empty_input_and_absent_blank():
    ids = np.empty((0, 1), dtype=int)
    assert surface_path(ids, ids, [b""], b"") == SurfacePath(0, ())
    assert surface_path(ids, ids, [b""], b"a") is None
    assert surface_path([[1]], [[-900]], [b"", b"a"], b"") is None


@pytest.mark.parametrize(("ids", "scores"), [([[0, 1]], [[-2, -1]]), ([[1]], [[np.nan]]),
                                            ([[2]], [[0]]), ([[-1]], [[0]]), ([[0.5]], [[0]]),
                                            ([[0]], [[]]), ([[]], [[]])])
def test_refuse_malformed_shortlists(ids, scores):
    with pytest.raises(ValueError):
        surface_path(ids, scores, [b"", b"a"], b"a")
