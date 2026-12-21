"""Offline accelerated search must preserve the order, mass and language rules of beam.search."""

import itertools
import math
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

TOOLS = Path(__file__).resolve().parents[1] / 'agentbench'
sys.path.insert(0, str(TOOLS))
import beam  # noqa: E402
import fast_beam  # noqa: E402
import spelling  # noqa: E402


@pytest.fixture(scope='module')
def kernel(tmp_path_factory):
    lib = tmp_path_factory.mktemp('prefix') / 'prefix.so'
    subprocess.run(['c++', '-std=c++17', '-O3', '-ffp-contract=off', '-fPIC', '-shared', '-Wall', '-Wextra', '-Werror',
                    TOOLS / 'fast_beam.cpp', '-o', lib], check=True)
    return fast_beam.Kernel(lib)


def test_grouping_raw_paths_before_ranking(kernel):
    # Unlike a comparison with another beam this sums raw assignments, with no pruning or rescaling.
    rng = np.random.default_rng(128)
    for n in range(1, 8):
        ids = np.array([rng.permutation(4) for _ in range(n)], dtype=np.int32)
        probabilities = rng.dirichlet(np.ones(4), size=n)
        exact = Counter()
        for path in itertools.product(range(4), repeat=n):
            raw = [ids[i, k] for i, k in enumerate(path)]
            labels = tuple(t for t, _ in itertools.groupby(raw) if t)
            exact[labels] += math.prod(probabilities[i, k] for i, k in enumerate(path))
        assert kernel.search(ids, np.log(probabilities), 4**n, [None]) == [list(max(exact, key=exact.get))]


def test_repeats_blank_and_omitted_columns(kernel):
    ids = np.array([[1, 0], [1, 0], [0, 1], [1, 2], [2, 3]], dtype=np.uint16)
    assert kernel.search(ids, np.log([[.98, .02]] * 5), 3, [None], floor=0.) == [[1, 1, 2]]
    # The second row's weak A can repeat but cannot open a new A. Removing that repeat flips the winner.
    ids = np.array([[1, 2, 0], [2, 1, 0]], dtype=np.uint16)
    scores = np.log([[.609, .39, .001], [.4, .35, .25]])
    assert kernel.search(ids, scores, 4, [None], math.log(.375)) == [[1]]
    assert kernel.search(ids[:0], scores[:0], 4, [None]) == [[]]


def test_equal_scores_retain_arrival_order_not_token_order(kernel):
    ids = np.array([[65535, 1, 3]], dtype=np.int32)
    scores = np.full(ids.shape, -math.log(3))
    for width in (1, 2, 5):
        assert kernel.search(ids, scores, width, [None]) == [[65535]]


def test_muted_piece_does_not_close_a_word(kernel):
    tokens = ['<blank>', '▁work', 'bench', 'benk', '<tag>', '▁now']
    base = beam.Fusion(None, 0., 0., 0., [False] * 6, [True, False, False, False, True, False])
    checked = spelling.Spelling(base, {t: i for i, t in enumerate(tokens)}, {'work', 'bench', 'now'})
    ids = np.array([[1, 0], [4, 0], [3, 2], [5, 0]])
    scores = np.log([[.999, .001], [.999, .001], [.7, .3], [.999, .001]])
    for n in (3, 4):
        suffix = [] if n == 3 else [5]
        assert kernel.search(ids[:n], scores[:n], 4, [base, checked]) == [[1, 4, 3, *suffix], [1, 4, 2, *suffix]]


def test_pruning_matches_python_for_noncontiguous_inputs_and_eos(kernel):
    class History:
        start = (0, 0)

        def extend(self, state, token):
            return (0.25 if token == state[0] else -0.5), (state[1], token)

        def end(self, state):
            return 2.0 if state[1] == 3 else 0.0

    rng = np.random.default_rng(782)
    ids = np.array([rng.choice(12, 6, replace=False) for _ in range(240)], np.uint16)[::-1]
    scores = np.log(rng.dirichlet(np.ones(6), size=len(ids))).astype(np.float16)[::-1]
    scorers = [None, History()]
    for width in (1, 2, 16):
        for floor in (-math.inf, -1.5, 0.):
            expected = [beam.search(beam.frames(ids, scores, floor), width, s) for s in scorers]
            assert kernel.search(ids, scores, width, scorers, floor) == expected


def test_invalid_frames_and_scorer_failures_never_return_partial_text(kernel):
    class Failing:
        start = 0

        def extend(self, state, token):
            raise LookupError('bad transition')

        def end(self, state):
            raise LookupError('bad end')

    ids = np.array([[1]])
    with pytest.raises(LookupError, match='bad transition'):
        kernel.search(ids, np.array([[0.]]), 2, [Failing()])
    with pytest.raises(LookupError, match='bad end'):
        kernel.search(ids * 0, np.array([[0.]]), 2, [Failing()])
    with pytest.raises(beam.Refused, match='frame 0'):
        kernel.search(ids, np.array([[-np.inf]]), 2, [None])
    for token in (-1, 65536):
        with pytest.raises(ValueError, match='uint16'):
            kernel.search(ids * token, np.array([[0.]]), 2, [None])
