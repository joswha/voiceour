"""Measure the delay of each AMI room recording relative to its paired headset, offline.

Positive samples mean the sound reaches the room channel later. A null result is inconclusive,
not a zero delay. No resampling, rewriting of audio or changes to the paired training split.
"""

import argparse
import math
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import channels
import numpy as np
import qualification as q
from train import SAMPLE_RATE, read_clip

from voiceour_bench.report import read_jsonl

HOP = SAMPLE_RATE // 100  # 10 ms
LARGE = 3 * HOP


def _cross(room: np.ndarray, headset: np.ndarray, limit: int, *, phase: bool = False) -> np.ndarray:
    """Linear cross-correlation in lag order, from -limit through +limit inclusive."""
    size = 1 << (2 * len(room) - 2).bit_length()
    spectrum = np.fft.rfft(room, size) * np.fft.rfft(headset, size).conj()
    if phase:
        spectrum[:math.ceil(100 * size / SAMPLE_RATE)] = 0
        spectrum[math.floor(7200 * size / SAMPLE_RATE) + 1:] = 0
        spectrum /= np.maximum(np.abs(spectrum), 1e-12)
    corr = np.fft.irfft(spectrum, size)
    return np.concatenate((corr[-limit:], corr[:limit + 1]))


def _sums(x: np.ndarray, lags: np.ndarray) -> np.ndarray:
    """Accumulate only the portion of x that overlaps its partner at each signed lag."""
    prefix = np.r_[0., x.cumsum()]
    return prefix[len(x) + np.minimum(lags, 0)] - prefix[np.maximum(lags, 0)]


def _power(x: np.ndarray) -> np.ndarray:
    frames = x[:len(x) // HOP * HOP].reshape(-1, HOP)
    return np.log(1e-10 + (frames * frames).mean(axis=1))


def _envelope(room: np.ndarray, headset: np.ndarray, limit: int) -> tuple[int, float]:
    """Pearson correlation of log power, centering both signals separately on each overlap."""
    x, y = _power(room), _power(headset)
    lags = np.arange(-limit, limit + 1)
    n = len(x) - np.abs(lags)
    sx, sy = _sums(x, lags), _sums(y, -lags)
    xx = _sums(x * x, lags) - sx * sx / n
    yy = _sums(y * y, -lags) - sy * sy / n
    xy = _cross(x, y, limit) - sx * sy / n
    valid = (xx > 1e-7) & (yy > 1e-7)
    score = np.zeros_like(xy)
    score[valid] = xy[valid] / np.sqrt(xx[valid] * yy[valid])
    best = int(score.argmax())
    return int(lags[best]) * HOP, float(score[best])


def _section(room: np.ndarray, headset: np.ndarray) -> int | None:
    """Independent local check: normalized raw correlation of sample differences, either polarity."""
    x, y = np.diff(room), np.diff(headset)
    limit = min(len(x) // 2, SAMPLE_RATE)
    lags = np.arange(-limit, limit + 1)
    power = _sums(x * x, lags) * _sums(y * y, -lags)
    if not power.any():
        return None
    score = np.abs(_cross(x, y, limit)) / np.sqrt(np.maximum(power, 1e-24))
    return int(score.argmax()) - limit


def measure(room: np.ndarray, headset: np.ndarray) -> dict:
    """Use a phase peak supported by the energy envelope. Check large offsets in both halves."""
    if room.ndim != 1 or room.shape != headset.shape or len(room) < 3 * HOP:
        raise ValueError("need two matching mono recordings of at least 30 ms")
    room, headset = room.astype(np.float64, copy=False), headset.astype(np.float64, copy=False)
    frames = min(SAMPLE_RATE // HOP, len(room) // (3 * HOP))
    limit = frames * HOP
    signal = np.abs(_cross(room, headset, limit, phase=True))
    peak = int(signal.argmax())
    rms = math.sqrt(float(np.mean(signal * signal)))
    strength = float(signal[peak]) / rms if rms else 0.
    lag = peak - limit if rms else 0
    envelope, correlation = _envelope(room, headset, frames)
    result = {"phase_samples": lag, "peak_rms": strength, "power_samples": envelope,
              "correlation": correlation, "delay_samples": None}
    if strength < 8 or correlation < .25 or abs(lag - envelope) > SAMPLE_RATE // 40:
        return result
    if abs(lag) >= LARGE:
        mid = len(room) // 2
        halves = [_section(room[:mid], headset[:mid]), _section(room[mid:], headset[mid:])]
        result["half_samples"] = halves
        if any(x is None or abs(x - lag) > HOP for x in halves):
            return result
    result["delay_samples"] = lag
    return result


def _pair(pair: tuple[dict, dict]) -> dict:
    room, headset = pair
    if headset["far_id"] != room["id"] or headset["far_audio"] != room["audio_sha256"]:
        raise ValueError("mismatched room and headset recordings")
    return {"far_id": room["id"], "role": headset["role"], **measure(read_clip(room), read_clip(headset))}


def audit() -> dict:
    """Recheck both pinned manifests and every WAV. No meeting-level offset is assumed."""
    headset = read_jsonl(q.checked(channels.ROOT / "pairs.jsonl", channels.PAIRS))
    pairs = zip(channels.anchors(), headset, strict=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(_pair, pairs, chunksize=8))
    counts = defaultdict(Counter)
    for row in rows:
        delay = row["delay_samples"]
        totals = counts[row["role"]]
        totals["pairs"] += 1
        if delay is None:
            totals["unconfirmed"] += 1
        elif abs(delay) >= LARGE:
            totals["large"] += 1
        else:
            totals["small"] += 1
    return {"pairs_sha256": channels.PAIRS, "sample_rate": SAMPLE_RATE, "counts": counts, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    result = audit()
    with args.output.open("xb") as file:
        file.write(q.canonical(result))
    print(dict(result["counts"]))


if __name__ == "__main__":
    main()
