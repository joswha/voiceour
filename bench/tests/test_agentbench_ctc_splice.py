import itertools
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from ctc_splice import splice_scores  # noqa: E402


@pytest.mark.parametrize("frames", [0, 1, 4, 7])
def test_splices_count_each_complete_alignment_once(frames):
    # Column 4 is omitted, not redistributed. Include repeated labels on either side of cuts.
    prob = np.random.default_rng(42).dirichlet(np.ones(5), size=frames)[:, :4]
    mass = Counter()
    for raw in itertools.product(range(4), repeat=frames):
        target = tuple(k for k, _ in itertools.groupby(raw) if k)
        mass[target] += np.prod(prob[np.arange(frames), raw])
    for base in [(), (2,), (1, 2, 1), (2, 2, 3, 3), (3, 2, 2, 1, 1)]:
        edits = [(i, j, seq) for i in range(len(base) + 1) for j in range(i, len(base) + 1)
                 for seq in [(), (2,), (1, 2), (3, 3)]]
        targets = [base, *(base[:i] + seq + base[j:] for i, j, seq in edits)]
        actual = splice_scores(np.log(prob), base, edits)
        for score, target in zip(actual, targets, strict=True):
            if target in mass:
                assert score == pytest.approx(np.log(mass[target]), abs=1e-11)
            else:
                assert np.isneginf(score)


def test_deleting_a_separator_requires_a_new_blank_between_equal_labels():
    logits = [[-800, -900, -820], [-810, -870, -840], [-800, -850, -890]]
    original, joined, removed = splice_scores(logits, (1, 2, 1), [(1, 2, ()), (0, 3, ())])
    assert (original, joined, removed) == (-2590, -2560, -2410)


@pytest.mark.parametrize(("base", "edits"), [([0], []), ([3], []), ([1], [(1, 0, [])]),
                                           ([1], [(-1, 0, [1])]), ([], [(0, 1, [])]), ([], [(0, 0, [-1])])])
def test_refuses_invalid_labels_and_offsets(base, edits):
    with pytest.raises(ValueError):
        splice_scores(np.zeros((2, 3)), base, edits)


@pytest.mark.parametrize("table", [[], [[]], [[0, -np.inf]], [[np.nan, 0]]])
def test_refuses_incomplete_frame_tables(table):
    with pytest.raises(ValueError, match="finite"):
        splice_scores(table, [1], [])
