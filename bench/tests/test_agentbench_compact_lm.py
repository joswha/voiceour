"""Packed scorers must agree after pruning, across block boundaries, and through repeated backoff."""

import itertools
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'agentbench'))
import beam  # noqa: E402
import compact_lm  # noqa: E402
import spelling  # noqa: E402


def files(tmp_path, arrays):
    source, notice, packed = tmp_path / 'lm.npz', tmp_path / 'NOTICE', tmp_path / 'small.npz'
    with source.open('xb') as f:
        np.savez(f, **arrays)
    notice.write_text('Source attribution and terms.\n')
    return source, notice, packed


def estimate(lines, vocab, cutoffs):
    tokens = np.array([t for row in lines for t in (1, *row, 2)], dtype=np.uint16)
    return beam.estimate(tokens, len(cutoffs), cutoffs, vocab, bos=1, eos=2)


@pytest.mark.parametrize('cutoffs', [[1, 1], [1, 2, 2, 3], [1, 1, 2, 3, 5]])
def test_exact_transitions_include_unseen_tokens_and_pruned_histories(tmp_path, cutoffs):
    lines = [[3, 4, 5, 6, 3], [3, 3, 4, 5], [4, 3, 4, 5], [5, 6, 4]] * 3 + [[6, 6, 6, 6], [3, 6, 5]]
    arrays = estimate(lines, 8, cutoffs)
    paths = files(tmp_path, arrays)
    compact_lm.pack(*paths)
    compact_lm.verify(*paths)
    paths[0].unlink()  # No original table at inference.
    old, new = beam.LM(arrays), compact_lm.CompactLM(paths[-1])
    for chain in itertools.product((3, 4, 5, 6, 7), repeat=5):
        left, right = old.start, new.start
        for token in (*chain, old.eos):
            a, left = old.score(left, token)
            b, right = new.score(right, token)
            assert a == b
            assert left == right[-1]
            for i, node in enumerate(right):
                assert arrays['back'][node] == (right[i - 1] if i else 0)


def test_large_fanout_and_first_and_last_parents_of_neighboring_blocks(tmp_path):
    lines = [[prefix, token] for prefix in (3, 270) for token in range(3, 300)]
    arrays = estimate(lines, 301, [1, 1])
    paths = files(tmp_path, arrays)
    compact_lm.pack(*paths)
    compact_lm.verify(*paths)
    old, new = beam.LM(arrays), compact_lm.CompactLM(paths[-1])
    for parent in range(1, old.inner):
        for token in (0, 2, 3, 63, 64, 127, 256, 299, 300):
            p, a = old.score(parent, token)
            q, b = new.score((parent,), token)
            assert (p, a) == (q, b[-1])


def test_packed_history_survives_muted_labels_and_spelling(tmp_path):
    arrays = estimate([[3, 4, 5], [3, 4, 3, 4], [3, 6, 5], [6, 4]] * 4, 8, [1, 1, 2, 3])
    paths = files(tmp_path, arrays)
    compact_lm.pack(*paths)
    pieces = ['<blank>', '<bos>', '<eos>', '▁read', 'ing', '▁now', 'er', '<mute>']
    ids = np.array([[3, 0], [7, 0], [6, 4], [0, 5], [3, 5], [4, 6]])
    probs = np.log([[.999, .001], [.99, .01], [.51, .49], [.7, .3], [.6, .4], [.51, .49]])

    def decode(model):
        fusion = beam.Fusion(model, .3, 1., 1.5, [s.startswith('▁') for s in pieces], [s[0] == '<' for s in pieces])
        scorer = spelling.Spelling(fusion, {s: i for i, s in enumerate(pieces)}, {'read', 'reader', 'now'})
        return beam.search(beam.frames(ids, probs), 16, scorer)

    assert decode(compact_lm.CompactLM(paths[-1])) == decode(beam.LM(arrays))


def test_broken_suffix_is_not_silently_discarded(tmp_path):
    arrays = estimate([[3, 4, 5], [4, 5, 6]] * 4, 8, [1, 1, 2])
    arrays['back'][-1] = 0
    paths = files(tmp_path, arrays)
    with pytest.raises(ValueError, match='suffix'):
        compact_lm.pack(*paths)
    assert not paths[-1].exists()


@pytest.mark.parametrize('damage', ['notice', 'logp', 'child'])
def test_verify_rejects_lost_provenance_or_changed_scores(tmp_path, damage):
    paths = files(tmp_path, estimate([[3, 4], [4, 5], [5, 4]] * 4, 8, [1, 1]))
    compact_lm.pack(*paths)
    with np.load(paths[-1]) as archive:
        data = dict(archive)
    if damage == 'notice':
        paths[1].write_text('Different licence\n')
    elif damage == 'logp':
        data['logp'][-1] -= 1
    else:
        data['delta'][0, 1] += 1
    np.savez(paths[-1], **data)
    with pytest.raises(ValueError, match='different'):
        compact_lm.verify(*paths)


def sparse_table():
    # The first and last bits of adjacent blocks are set, with empty blocks between other histories.
    lines = [[prefix, token] for prefix in (62, 63, 190, 191, 959) for token in range(3, 303)] * 2
    arrays = estimate(lines, 2049, [1, 1, 1])
    arrays['bow'][512] = -0.0
    arrays['bow'][384] = -1.25
    return arrays


def test_sparse_leaf_keeps_its_suffix_and_exact_backoff(tmp_path):
    arrays = sparse_table()
    paths = files(tmp_path, arrays)
    compact_lm.pack(*paths)
    compact_lm.verify(*paths)
    old, new = beam.LM(arrays), compact_lm.CompactLM(paths[-1])
    assert new.mask is not None
    assert new.bow[new._slot(384)] == -1.25
    assert new._slot(512) >= 0 and np.signbit(new.bow[new._slot(512)])
    for parent in range(1, old.inner):
        suffix = int(old.back[parent])
        state = (suffix, parent) if suffix else (parent,)
        for token in (0, 2, 3, 63, 190, 302, 959, 1024):
            p, a = old.score(parent, token)
            q, b = new.score(state, token)
            assert (p, a) == (q, b[-1])


@pytest.mark.parametrize('damage', ['mask', 'rank', 'bow'])
def test_sparse_index_cannot_lose_child_or_backoff_bits(tmp_path, damage):
    paths = files(tmp_path, sparse_table())
    compact_lm.pack(*paths)
    with np.load(paths[-1]) as archive:
        data = dict(archive)
    if damage == 'mask':
        data['mask'][-1] ^= np.uint64(1 << 63)
    elif damage == 'rank':
        data['rank'][1] += 1
    else:
        data['bow'][-1] -= 1
    np.savez(paths[-1], **data)
    with pytest.raises(ValueError, match='different'):
        compact_lm.verify(*paths)
