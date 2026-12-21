import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import band_order as band  # noqa: E402


def bands(values):
    return np.repeat(np.array(values, dtype=np.float32)[:, None], 80, axis=1)


@pytest.mark.parametrize(("lag", "expected"), [
    (None, [8, 2, 6, 1, 5]),
    (0, [2, 8, 5, 6, 1]),
    (1, [8, 1, 6, 2, 5]),
    (-1, [8, 2, 6, 1, 5]),
])
def test_shift_preserves_each_band_and_uncovered_edges(lag, expected):
    room = bands([8, 2, 6, 1, 5])
    guide = bands([2, 5, 3, 4, 1])
    guide[:, 1] *= -1
    output = band.variants(room, guide, lag)
    np.testing.assert_array_equal(output["order"][:, 0], expected)
    for k in ("order", "groups", "broadband"):
        np.testing.assert_array_equal(np.sort(output[k], axis=0), np.sort(room, axis=0))
    if lag == -1:
        np.testing.assert_array_equal(output["order"][:, 1], [1, 6, 2, 8, 5])
    np.testing.assert_array_equal(room, bands([8, 2, 6, 1, 5]))


def test_tied_guide_keeps_room_order_and_amplitude_uses_chronological_ties():
    room = bands([9, 3, 3, 7])
    peer = bands([0, 0, 0, 0])
    peer[:, 4] = [3, 1, 4, 2]
    out = band.variants(room, peer, 0)
    np.testing.assert_array_equal(out["order"][:, 0], room[:, 0])
    np.testing.assert_array_equal(out["order"][:, 4], [7, 3, 9, 3])
    np.testing.assert_array_equal(out["amplitude"][:, 4], [4, 1, 2, 3])
    np.testing.assert_array_equal(out["groups"][:, 0], out["order"][:, 4])
    np.testing.assert_array_equal(out["groups"][:, 10], room[:, 10])
    np.testing.assert_array_equal(out["broadband"][:, 10], out["order"][:, 4])


def test_stacking_recomputes_deltas_across_pairs_and_repeats_endpoints():
    frames = band.stack(bands([3, 5, 2, 8]))
    np.testing.assert_array_equal(frames[0, :, ::80], [[3, 1, 5, -.5], [2, 1.5, 8, 3]])
    with pytest.raises(ValueError, match="pairs"):
        band.stack(bands([3, 5, 2]))


def test_rejects_mismatched_clips_and_absent_overlap():
    x = bands([1, 2])
    with pytest.raises(ValueError, match="matching"):
        band.variants(x, x[:1], None)
    with pytest.raises(ValueError, match="simultaneous"):
        band.variants(x, x, -len(x))


def test_score_separates_new_losses_and_gains_and_rejects_training_or_missing_clips():
    rows = [{"role": "check", "far_id": k, "recording_id": "same", "reference": "keep this"} for k in (1, 2)]
    a = {"id": 1, "arms": {**dict.fromkeys(band.ARMS, "keep"), "order": "keep this"}}
    b = {"id": 2, "arms": {**dict.fromkeys(band.ARMS, "keep this"), "order": ""}}
    result = band.measure(rows, [a, b])
    assert result["arms"]["order"] == {"words": 4, "rows": 2, "edits": 2, "complete": 1, "lost": 1,
                                         "restored": 1, "saved": 1, "added": 2}
    assert result["improved_meetings"]["order"] == 0
    for decisions in ([a], [b, a], [a, {**b, "error": "failed"}], [a, {**b, "arms": {"room": ""}}]):
        with pytest.raises(ValueError):
            band.measure(rows, decisions)
    rows[0]["role"] = "learn"
    with pytest.raises(ValueError, match="check"):
        band.measure(rows, [a, b])
