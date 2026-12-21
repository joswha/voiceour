"""The offline transfer must reproduce full.lattice's CPU top-k order, including cutoff ties."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'agentbench'))
import fast_lattice  # noqa: E402
import full  # noqa: E402


@pytest.mark.parametrize(('top', 'ties'), [(1, 1), (3, 3), (6, 4)])
def test_boundaries_and_equal_scores(top, ties):
    torch = pytest.importorskip('torch')
    # The fourth score of the first frame ties at the cutoff for top=3. The second clip is shorter.
    raw = torch.tensor([[[6, 5, 4, 4, 2, 1], [6, 5, 5, 3, 2, 1], [6, 5, 4, 3, 2, 2]],
                        [[6, 6, 4, 3, 2, 1], [6, 5, 4, 3, 2, 1], [0, 0, 0, 0, 0, 0]]], dtype=torch.float32)
    lengths = [3, 2]
    actual, count = fast_lattice.lattices(raw, lengths, top)
    assert count == ties
    for (ids, logp), scores, n in zip(actual, raw, lengths, strict=True):
        expected_ids, expected_logp = full.lattice(scores[:n], top)
        assert ids.dtype == np.uint16 and ids.tobytes() == expected_ids.tobytes()
        assert logp.dtype == np.float16 and logp.tobytes() == expected_logp.tobytes()


def test_strides_and_rounding_dont_change_order():
    torch = pytest.importorskip('torch')
    scores = torch.tensor([[10., 4., 4.0001, 1.], [2., 1., 0., -1.]]).T.contiguous().T.unsqueeze(0)
    [(ids, logp)], count = fast_lattice.lattices(scores, [2], 3)
    assert count == 0
    assert ids[0].tolist() == [0, 2, 1]
    assert logp[0, 1] == logp[0, 2]
    assert np.array_equal(logp, full.lattice(scores[0], 3)[1])


def test_never_truncate_or_wrap_a_clip():
    torch = pytest.importorskip('torch')
    scores = torch.zeros(2, 4, 6)
    for lengths in ([4], [4, -1], [4, 5]):
        with pytest.raises(ValueError, match='length'):
            fast_lattice.lattices(scores, lengths, 3)
    with pytest.raises(ValueError, match='top count'):
        fast_lattice.lattices(scores, [4, 4], 7)
