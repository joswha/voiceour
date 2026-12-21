import sys
from collections import Counter
from itertools import groupby, product
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from ctc_gap import gap_scores  # noqa: E402


def enumerate_paths(prob):
    masses = Counter()
    for raw in product(range(prob.shape[1]), repeat=len(prob)):
        text = tuple(k for k, _ in groupby(raw) if k)
        masses[text] += np.prod(prob[np.arange(len(prob)), raw])
    return masses


@pytest.mark.parametrize("frames", [0, 1, 4, 7])
def test_extra_word_sums_only_complete_paths(frames):
    # The discarded fifth column is not redistributed over accepted paths.
    prob = np.random.default_rng(16).dirichlet(np.ones(5), size=frames)[:, :4]
    reference = enumerate_paths(prob)
    candidates = ((2,), (3,), (2, 2), (3, 2))
    for words in [(), ((2,),), ((3, 3),), ((2,), (3,)), ((2,), (2,))]:
        target = sum((word + (1,) for word in words), ())
        cuts = [0, *(i + 1 for i, t in enumerate(target) if t == 1)]
        actual = gap_scores(np.log(prob), words, product(range(len(cuts)), candidates))
        assert np.exp(actual.original) == pytest.approx(reference[target])
        for pos, cut in enumerate(cuts):
            before, after = target[:cut], target[cut:]
            mass = 0
            for text, value in reference.items():
                k = len(text) - len(after) - 1
                if k > cut and text[:cut] == before and text[k:] == (1, *after) and 1 not in text[cut:k]:
                    mass += value
            assert np.exp(actual.any_word[pos]) == pytest.approx(mass)
            for probe in candidates:
                expected = reference[before + probe + (1,) + after]
                assert np.exp(actual.specified[pos, probe]) == pytest.approx(expected)


def test_impossible_repeat_and_adjacent_duplicate_gaps():
    probs = np.log(np.full((4, 3), 1 / 3))
    result = gap_scores(probs, [(2,)], [(0, (2,)), (1, (2,)), (1, (2, 2))])
    assert np.isneginf(result.specified[1, (2, 2)])
    # Both gaps describe the same collapsed sequence, with exactly one feasible raw path.
    np.testing.assert_allclose(result.any_word, [-4 * np.log(3)] * 2)
    assert result.specified[0, (2,)] == pytest.approx(result.specified[1, (2,)])


def test_log_mass_does_not_underflow_on_quiet_frames():
    logp = np.array([[-800.0, -900.0, -850.0], [-801.0, -880.0, -900.0]])
    result = gap_scores(logp, [], [(0, (2,))])
    assert result.original == -1601
    assert result.any_word[0] == result.specified[0, (2,)] == -1730


@pytest.mark.parametrize(("words", "probes"), [([(0,)], []), ([(2, 1)], []), ([()], []),
                                              ([], [(1, (2,))]), ([], [(0, (3,))])])
def test_invalid_lexical_geometry(words, probes):
    with pytest.raises(ValueError):
        gap_scores(np.zeros((2, 3)), words, probes)


def test_nonfinite_emissions_are_not_missing_paths():
    with pytest.raises(ValueError, match="finite"):
        gap_scores(np.array([[0, -np.inf, -100]]), [])
