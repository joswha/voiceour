import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from tech import pcm16  # noqa: E402


def tone(hz: float, n: int) -> np.ndarray:
    return np.rint(2**30 * np.sin(2 * np.pi * hz * np.arange(n) / 48_000)).astype(np.int32)


def test_16k_pcm16_passes_through_unchanged():
    pcm = np.array([-32768, -12345, -1, 0, 1, 23456, 32767], dtype=np.int16)
    assert np.array_equal(pcm16(pcm.astype(np.int32) << 16, 16_000), pcm)


def test_48k_keeps_the_speech_band_and_rejects_what_would_alias():
    speech, alias = pcm16(tone(1_000, 48_001), 48_000), pcm16(tone(12_000, 48_001), 48_000)
    assert len(speech) == len(alias) == 16_001
    core = slice(100, -100)  # clear of the filter's zero-padded edges
    assert np.abs(speech[core]).max() == pytest.approx(16_384, abs=4)
    assert np.abs(alias[core]).max() <= 2  # plain decimation folds 12 kHz onto 4 kHz at full amplitude


@pytest.mark.parametrize(("value", "expected"), [(2**31 - 1, 32_767), (-(2**31), -32_768)])
def test_full_scale_saturates_instead_of_wrapping(value, expected):
    assert np.all(pcm16(np.full(4_800, value, dtype=np.int32), 48_000)[100:-100] == expected)


@pytest.mark.parametrize(("shape", "rate"), [(441, 44_100), ((480, 2), 48_000)])
def test_unsupported_rates_and_channel_layouts_are_refused(shape, rate):
    with pytest.raises(ValueError):
        pcm16(np.zeros(shape, dtype=np.int32), rate)
