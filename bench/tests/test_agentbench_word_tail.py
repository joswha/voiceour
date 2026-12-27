"""Check the W11 word-count gate against enumerated raw paths, not a second recurrence."""

import itertools
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from voiceour_bench.paired_gate import _deletion_tokens

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import full  # noqa: E402
import word_tail as wt  # noqa: E402

VOCAB = ("<unk>", "<|nospeech|>", "▁can", "’", "t", "▁go", "▁a_b", "<0x41>", "<0xC3>", "<0xA9>", "▁3.14", "'")
TOKENIZER = {
    "model": {"vocab": {piece: i for i, piece in enumerate(VOCAB)}},
    "added_tokens": [{"special": True, "id": i} for i in (0, 1)],
}
TABLE = wt.transitions(TOKENIZER)
TEXT = full.detokenizer(TOKENIZER)


@pytest.mark.parametrize("ids", [
    [[2, 0, 5], [0, 5, 2], [5, 2, 4], [4, 0, 1]],  # repeat moves columns; blank and silent labels reset it
    [[2, 6], [3, 11], [4, 0], [11, 3], [4, 10]],  # apostrophe inside a word or after a suffix
    [[6, 1], [7, 8], [0, 9], [10, 5]],  # known ASCII byte and unresolved UTF-8 bytes
    [[5], [5], [0], [5]],
])
def test_tail_matches_collapsed_word_counts(ids):
    ids = np.asarray(ids)
    logits = np.random.default_rng(42).normal(size=ids.shape)
    prob = np.exp(logits)
    prob /= prob.sum(axis=1, keepdims=True)
    distribution = []
    for path in itertools.product(range(ids.shape[1]), repeat=len(ids)):
        raw = [ids[i, k] for i, k in enumerate(path)]
        n = math.inf if {8, 9}.intersection(raw) else len(_deletion_tokens(TEXT(full.collapse(raw, 0))))
        distribution.append((n, math.prod(prob[i, k] for i, k in enumerate(path))))
    for cutoff in range(1, 8):
        expected = sum(p for count, p in distribution if count >= cutoff)
        assert wt.upper_tail(ids, logits, TABLE, cutoff) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize(("chance", "selected"), [(0.009, "go"), (0.011, "can")])
def test_risk_changes_only_the_whole_transcript(chance, selected):
    ids = np.array([[2, 0], [5, 0], [0, 6]])
    scores = np.array([[0, -np.inf], [0, -np.inf], [math.log(1 - chance), math.log(chance)]])
    actual, risk = wt.choose("can", "go", ids, scores, TABLE)
    assert risk == pytest.approx(chance)
    assert actual == selected


@pytest.mark.parametrize(("before", "after"), [
    ("move all files", "move files"), ("do not push", "do now push"), ("run job 12", "run job 13"),
    ("don't send it", "do send it"), ("save it", "never save it"),
])
def test_low_count_risk_does_not_authorize_protected_changes(before, after):
    assert wt.choose(before, after, np.array([[5]]), np.zeros((1, 1)), TABLE) == (before, None)


def test_equivalent_tokenization_needs_no_count_veto():
    assert wt.choose("Don’t run.", "don't run!", np.array([[6], [10]]), np.zeros((2, 1)), TABLE) == ("don't run!", None)
