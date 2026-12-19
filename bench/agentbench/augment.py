#!/usr/bin/env python3
"""Write acoustically changed copies of training clips: rooms, microphones, noise and codecs.

    RUN="uv --no-config run --project bench --with soxr==1.0.0 python bench/agentbench/augment.py"
    $RUN --manifest FILE [FILE ...] --output DIR --out-manifest NEW.jsonl --seed N [--copies 1] [--workers W]
        [--limit N] [--replay]

Run from the repository root. A synthesizer speaks into nothing: full band, no room, no noise, one level. A
recording of a person has a room, a microphone, a noise floor and often a codec, and a recognizer trained on the
first kind alone reads the second kind worse. For each row of the manifests this tool writes `--copies` clips that
say the same words through a drawn chain of such changes. It runs no recognizer and plays nothing.

A copy's chain is fixed by `--seed`, the row's `id` and the copy's number, so a run can be repeated and resumed: a
clip already on disk is kept. The draws are independent, and a copy that draws no change takes an `eq`. In the
order applied:

- `speed`, 20% of copies: played 0.9 to 1.12 times as fast, which moves pitch and pace together.
- `reverb`, 30%: a room. Noise that decays by 60 dB in 0.15-0.7 s follows the direct sound and holds 0-12 dB less
  energy than it.
- `noise`, 50%: steady noise 8-35 dB below the clip's power: white, pink, brown, hiss above 3 kHz, or mains hum.
- one channel at most: `lowpass` at 1.8-5 kHz (20%), `telephone`, the band from 300 to 3400 Hz (8%), or `eq`, a
  gain of -9 to +9 dB at each of 125, 500, 2000, 4000 and 8000 Hz, joined by straight lines over the octaves (37%).
- `highpass`, 20%: at 120-500 Hz, as a small microphone cuts.
- `clip`, 15%: the peaks 2-10 dB over full scale, cut flat.
- `codec`, 20%: MP3 or Opus at a low bit rate, encoded and decoded in memory. A codec's delay is taken out again, so
  that only `speed` moves a clip in time or changes its length.
- `level`, always: the peak set 1-20 dB below full scale.

Each output row is its source row with a new `id` (`ID.xSEED-COPY`), `audio_path`, `audio_sha256`, `audio_bytes`
and `audio_s`, and with `source_id` and `source_sha256`, the row it was copied from, and `augment`, the chain with
its drawn values. A real-speech row may hold a `source_id` of its own, its corpus's: the copy's replaces it, and the
clean row still has it. The clips are 16 kHz mono PCM16 WAV in DIR. The manifest appears only when every clip is
written, and an existing one refuses. A row with an `augment` chain is a copy and refuses: changes are drawn once,
from a clean clip.

`--replay` writes copies for the replay side of `full.py train`, where no label is read. It leaves `speed` out, so
a copy has its source's length and timing sample for sample, and each row names its source's audio as `teacher`:
the trainer then holds the new model on the copy to the base's posterior on the clean clip.

Research only. The copies are training data: never give this tool a held-out manifest.
"""

from __future__ import annotations

import argparse
import io
import json
import random
import sys
import zlib
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

from voiceour_bench.datasets_prep import _audio_identity
from voiceour_bench.report import read_jsonl

SAMPLE_RATE = 16_000
COLOURS = ("white", "pink", "brown", "hiss", "hum")
EQ_HERTZ = (125.0, 500.0, 2000.0, 4000.0, 8000.0)
RING = SAMPLE_RATE // 2  # silence after a clip in a filter's transform, so that ringing does not wrap to its start
CODECS = {"mp3": {"format": "MP3", "subtype": "MPEG_LAYER_III", "bitrate_mode": "CONSTANT"},
          "opus": {"format": "OGG", "subtype": "OPUS"}}

Chain = list[tuple[str, dict]]


def recipe(seed: str, speed: bool = True) -> Chain:
    """The chain of changes for the copy that `seed` names, in the order they are applied; without `speed` the
    same draws with that change left out."""
    draw = random.Random(seed)

    def gains() -> dict:
        return {"gains_db": [round(draw.uniform(-9, 9), 1) for _ in EQ_HERTZ]}

    chain: Chain = []
    if draw.random() < 0.2:
        factor = round(draw.uniform(0.9, 1.12), 3)
        if speed:
            chain.append(("speed", {"factor": factor}))
    if draw.random() < 0.3:
        room = {"rt60_s": round(draw.uniform(0.15, 0.7), 2), "direct_db": round(draw.uniform(0, 12), 1)}
        chain.append(("reverb", room))
    if draw.random() < 0.5:
        chain.append(("noise", {"colour": draw.choice(COLOURS), "snr_db": round(draw.uniform(8, 35), 1)}))
    channel = draw.random()
    if channel < 0.2:
        cutoff = round(1800 * (5000 / 1800) ** draw.random())
        chain.append(("lowpass", {"hertz": cutoff, "order": draw.choice((4, 6, 8))}))
    elif channel < 0.28:
        chain.append(("telephone", {}))
    elif channel < 0.65:
        chain.append(("eq", gains()))
    if draw.random() < 0.2:
        chain.append(("highpass", {"hertz": round(draw.uniform(120, 500)), "order": draw.choice((2, 4))}))
    if draw.random() < 0.15:
        chain.append(("clip", {"over_db": round(draw.uniform(2, 10), 1)}))
    if draw.random() < 0.2:
        chain.append(("codec", {"kind": draw.choice(tuple(CODECS)), "compression": round(draw.uniform(0.7, 0.97), 2)}))
    if not chain:
        chain.append(("eq", gains()))
    chain.append(("level", {"peak_db": round(draw.uniform(-20, -1), 1)}))
    return chain


def shaped(samples: np.ndarray, gain: Callable[[np.ndarray], np.ndarray]) -> np.ndarray:
    """`samples` with each frequency scaled by `gain(hertz)`, and none of it moved in time."""
    size = 1 << (len(samples) + RING - 1).bit_length()
    spectrum = np.fft.rfft(samples, size)
    hertz = np.fft.rfftfreq(size, 1 / SAMPLE_RATE)
    return np.fft.irfft(spectrum * gain(hertz), size)[: len(samples)].astype(np.float32)


def lowpass(samples: np.ndarray, hertz: float, order: int) -> np.ndarray:
    return shaped(samples, lambda f: 1 / np.sqrt(1 + (f / hertz) ** (2 * order)))


def highpass(samples: np.ndarray, hertz: float, order: int) -> np.ndarray:
    return shaped(samples, lambda f: 1 / np.sqrt(1 + (hertz / np.maximum(f, 1e-3)) ** (2 * order)))


def telephone(samples: np.ndarray) -> np.ndarray:
    return lowpass(highpass(samples, 300, 4), 3400, 8)


def eq(samples: np.ndarray, gains_db: list[float]) -> np.ndarray:
    """The gains at `EQ_HERTZ`, joined by straight lines over the octaves and held beyond the ends."""
    octaves = np.log2(EQ_HERTZ)
    return shaped(samples, lambda f: 10 ** (np.interp(np.log2(np.maximum(f, 1.0)), octaves, gains_db) / 20))


def power(samples: np.ndarray) -> float:
    return float(np.mean(samples.astype(np.float64) ** 2))


def coloured(colour: str, count: int, rng: np.random.Generator) -> np.ndarray:
    """`count` samples of steady noise of that colour, at any level."""
    white = rng.standard_normal(count).astype(np.float32)
    if colour == "white":
        return white
    if colour == "pink":
        return shaped(white, lambda f: 1 / np.sqrt(np.maximum(f, 20.0)))
    if colour == "brown":
        return shaped(white, lambda f: 1 / np.maximum(f, 20.0))
    if colour == "hiss":
        return highpass(white, 3000, 2)
    mains = rng.choice((50.0, 60.0))
    seconds = np.arange(count) / SAMPLE_RATE
    hum = np.zeros(count)
    for harmonic in range(1, 7):
        phase = rng.uniform(0, 2 * np.pi)
        hum += rng.uniform(0.2, 1.0) / harmonic * np.sin(2 * np.pi * mains * harmonic * seconds + phase)
    floor = shaped(white, lambda f: 1 / np.sqrt(np.maximum(f, 20.0)))
    return (hum + 0.1 * floor * np.sqrt(power(hum) / power(floor))).astype(np.float32)


def noisy(samples: np.ndarray, colour: str, snr_db: float, rng: np.random.Generator) -> np.ndarray:
    """`samples` under steady noise whose power is `snr_db` below theirs."""
    noise = coloured(colour, len(samples), rng)
    scale = np.sqrt(power(samples) / (power(noise) * 10 ** (snr_db / 10)))
    return (samples + scale * noise).astype(np.float32)


def reverberant(samples: np.ndarray, rt60_s: float, direct_db: float, rng: np.random.Generator) -> np.ndarray:
    """`samples` in a room: the direct sound, then noise that decays by 60 dB in `rt60_s` and holds `direct_db`
    less energy than the direct sound. The clip keeps its length."""
    count = round(rt60_s * SAMPLE_RATE)
    tail = rng.standard_normal(count) * np.exp(-6.908 * np.arange(count) / count)
    tail *= np.sqrt(10 ** (-direct_db / 10) / np.sum(tail**2))
    room = np.concatenate([[1.0], np.zeros(round(0.003 * SAMPLE_RATE)), tail])
    size = 1 << (len(samples) + len(room) - 1).bit_length()
    wet = np.fft.irfft(np.fft.rfft(samples, size) * np.fft.rfft(room, size), size)
    return wet[: len(samples)].astype(np.float32)


def sped(samples: np.ndarray, factor: float) -> np.ndarray:
    """`samples` played `factor` times as fast: shorter and higher above 1."""
    import soxr

    return soxr.resample(samples, SAMPLE_RATE * factor, SAMPLE_RATE).astype(np.float32)


def peak(samples: np.ndarray) -> float:
    return float(np.abs(samples).max()) or 1.0


def clipped(samples: np.ndarray, over_db: float) -> np.ndarray:
    return np.clip(samples / peak(samples) * 10 ** (over_db / 20), -1.0, 1.0).astype(np.float32)


def aligned(source: np.ndarray, other: np.ndarray) -> np.ndarray:
    """`other` moved to start where `source` does, and cut or padded to its length. A codec delays what it returns:
    the delay is where the two match best."""
    size = 1 << (len(source) + len(other) - 1).bit_length()
    match = np.fft.irfft(np.fft.rfft(other, size) * np.conj(np.fft.rfft(source, size)), size)
    delay = int(np.argmax(match[: SAMPLE_RATE // 4]))
    moved = other[delay : delay + len(source)]
    return np.pad(moved, (0, len(source) - len(moved))).astype(np.float32)


def coded(samples: np.ndarray, kind: str, compression: float) -> np.ndarray:
    """`samples` through a lossy codec, harsher as `compression` nears 1, with the codec's delay taken out; scaled
    first so that the codec's own overshoot does not clip."""
    packed = io.BytesIO()
    sf.write(packed, samples / peak(samples) * 0.7, SAMPLE_RATE, compression_level=compression, **CODECS[kind])
    packed.seek(0)
    decoded, rate = sf.read(packed, dtype="float32")
    if rate != SAMPLE_RATE:
        raise SystemExit(f"the {kind} codec returned {rate} Hz")
    return aligned(samples, decoded)


def levelled(samples: np.ndarray, peak_db: float) -> np.ndarray:
    return (samples / peak(samples) * 10 ** (peak_db / 20)).astype(np.float32)


def changed(samples: np.ndarray, chain: Chain, seed: str) -> np.ndarray:
    """`samples` through `chain`; the noise and the room are drawn from `seed`."""
    rng = np.random.default_rng(zlib.crc32(seed.encode()))
    steps = {
        "speed": lambda x, p: sped(x, p["factor"]),
        "reverb": lambda x, p: reverberant(x, p["rt60_s"], p["direct_db"], rng),
        "noise": lambda x, p: noisy(x, p["colour"], p["snr_db"], rng),
        "lowpass": lambda x, p: lowpass(x, p["hertz"], p["order"]),
        "telephone": lambda x, p: telephone(x),
        "eq": lambda x, p: eq(x, p["gains_db"]),
        "highpass": lambda x, p: highpass(x, p["hertz"], p["order"]),
        "clip": lambda x, p: clipped(x, p["over_db"]),
        "codec": lambda x, p: coded(x, p["kind"], p["compression"]),
        "level": lambda x, p: levelled(x, p["peak_db"]),
    }
    for name, values in chain:
        samples = steps[name](samples, values)
    return samples


def write(path: Path, samples: np.ndarray) -> None:
    """A PCM16 WAV that exists only once it is complete."""
    partial = path.with_name(path.name + ".partial")
    sf.write(partial, samples, SAMPLE_RATE, subtype="PCM_16", format="WAV")
    partial.replace(path)


def write_copy(task: tuple[dict, str, str, str, bool]) -> dict:
    """Write one copy unless it is on disk already, and return its manifest row."""
    row, name, target, seed, replay = task
    chain = recipe(seed, speed=not replay)
    path = Path(target)
    if not path.exists():
        samples, rate = sf.read(row["audio_path"], dtype="float32")
        if rate != SAMPLE_RATE or samples.ndim != 1:
            raise SystemExit(f"{row['audio_path']} is not {SAMPLE_RATE} Hz mono")
        write(path, changed(samples, chain, seed))
    clip = {**row, "id": name, "audio_path": target, **_audio_identity(path),
            "audio_s": round(sf.info(path).duration, 3), "source_id": row["id"],
            "source_sha256": row["audio_sha256"], "augment": [[step, values] for step, values in chain]}
    if replay:
        if sf.info(path).frames != sf.info(row["audio_path"]).frames:
            raise SystemExit(f"{name} is not as long as its source: a replay copy must be")
        clip["teacher"] = {key: row[key] for key in ("audio_path", "audio_bytes", "audio_sha256")}
    return clip


def copies(tasks: list[tuple], workers: int) -> Iterator[dict]:
    if workers == 1:
        yield from map(write_copy, tasks)
    else:
        with ProcessPoolExecutor(workers) as pool:
            yield from pool.map(write_copy, tasks, chunksize=16)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True, help="the folder for the copies' audio")
    parser.add_argument("--out-manifest", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--copies", type=int, default=1)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--limit", type=int, help="only the first LIMIT rows of the manifests together")
    parser.add_argument("--replay", action="store_true",
                        help="copies for the replay side: no speed change, and each row names its source as teacher")
    args = parser.parse_args(argv)
    if args.out_manifest.exists():
        raise SystemExit(f"{args.out_manifest} exists")
    rows = [row for path in args.manifest for row in read_jsonl(path)][: args.limit]
    if again := [row["id"] for row in rows if "augment" in row]:
        raise SystemExit(f"{len(again)} rows are copies already, first {again[0]}")
    if len({row["id"] for row in rows}) != len(rows):
        raise SystemExit("the manifests repeat an id")
    args.output.mkdir(parents=True, exist_ok=True)
    tasks = []
    for row in rows:
        for n in range(args.copies):
            name = f"{row['id']}.x{args.seed}-{n}"
            task = (row, name, str(args.output / f"{name}.wav"), f"{args.seed}:{row['id']}:{n}", args.replay)
            tasks.append(task)
    partial = args.out_manifest.with_name(args.out_manifest.name + ".partial")
    seconds, steps = 0.0, Counter()
    with partial.open("w", encoding="utf-8") as handle:
        for clip in copies(tasks, args.workers):
            handle.write(json.dumps(clip, ensure_ascii=False) + "\n")
            seconds += clip["audio_s"]
            steps.update(step for step, _ in clip["augment"] if step != "level")
    partial.replace(args.out_manifest)
    shares = ", ".join(f"{step} {count}" for step, count in sorted(steps.items()))
    print(f"{len(tasks)} copies of {len(rows)} clips, {seconds / 3600:.1f} h; {shares}", file=sys.stderr)


if __name__ == "__main__":
    main()
