import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import desktop_decode as decoder  # noqa: E402


def test_contrast_uses_stock_token_identity_and_cutoff_even_for_a_blank():
    ids = np.array([[0, 3, 5], [2, 1, 0]], dtype=np.uint16)
    stock = np.array([[3, 0, 8], [0, 3, 5]], dtype=np.uint16)
    lp = np.array([[-1, -1, -1], [-1, -1, -2]], dtype=np.float16)
    reference = np.array([[0, -3, -18], [0, -2, -3]], dtype=np.float16)
    labels, scores = decoder.contrast((ids, lp), (stock, reference))
    # First frame: old tie broken by stock; absent 5 uses -18, clipped to a -4 nats difference.
    # Second frame: absent 2 and 1 retain their tie and original order.
    assert labels.tolist() == [[3, 0, 5], [2, 1, 0]]
    expected = np.array([[-0.85, -1.3, -1.6], [-1.3, -1.3, -1.7]])
    assert np.allclose(scores - scores[:, :1], expected - expected[:, :1])
    assert np.allclose(np.exp(scores).sum(1), 1.0)


def test_clock_mismatch_and_duplicate_ids_cannot_be_scored_as_real_speech(tmp_path):
    f = tmp_path / "take.npz"
    ids = np.arange(48, dtype=np.uint16).reshape(2, 24)
    lp = np.zeros_like(ids, dtype=np.float16)
    np.savez(f, ids=ids, logp=lp)
    with pytest.raises(ValueError, match="mistimed"):
        decoder.lattice(f, 1)
    ids[0, 0] = ids[0, 1]
    np.savez(f, ids=ids, logp=lp)
    with pytest.raises(ValueError, match="invalid"):
        decoder.lattice(f, 2)
