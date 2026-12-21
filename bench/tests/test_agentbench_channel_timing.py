import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import channel_timing as timing  # noqa: E402


def signal():
    rng = np.random.default_rng(42)
    levels = np.repeat(rng.uniform(.01, 1, 200), 480)
    return levels * rng.standard_normal(len(levels))


def delayed(source, samples):
    return np.pad(source[:-samples], (samples, 0))


@pytest.mark.parametrize("delay", [0, 41, 2761, 16_000])
def test_channel_order_polarity_gain_and_partial_frame(delay):
    original = signal()[:-37]
    room = -.2 * (delayed(original, delay) if delay else original)
    assert timing.measure(room, original)["delay_samples"] == delay
    assert timing.measure(original, room)["delay_samples"] == -delay


def test_unconfirmed_is_not_a_zero_lag_or_a_waveform_match_alone():
    silence = np.zeros(48_000)
    assert timing.measure(silence, silence)["delay_samples"] is None
    # The waveform provides a sharp match but every frame has exactly the same power.
    constant_power = np.random.default_rng(113).choice([-1., 1.], size=len(silence))
    assert timing.measure(constant_power, constant_power)["delay_samples"] is None


def test_disagreement_between_halves_refuses_a_large_global_shift():
    original = signal()
    half = len(original) // 2
    room = delayed(original, 2800)
    room[half:] = .45 * original[half:]
    found = timing.measure(room, original)
    assert found["half_samples"] == [2800, 0]
    assert found["delay_samples"] is None


def test_unmatched_recording_lengths_do_not_wrap_or_truncate():
    original = signal()
    with pytest.raises(ValueError, match="matching"):
        timing.measure(original, original[:-1])
