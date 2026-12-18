"""Rehydrate the stratified H0 regression sample and the December non-speech controls."""

import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf
from datasets import Audio, load_dataset
from huggingface_hub import HfApi, HfFileSystem

from voiceour_bench.datasets_prep import _audio_identity, _hf_cache_env, _write_dataset_audio, _write_jsonl, repo_root

ROOT = Path("benchmarks/data/agentbench/regression")
SCREEN = Path("benchmarks/data/asr-screen-20261212")
SAMPLE_RATE = 16_000
REPO = "hf-audio/open-asr-leaderboard"
REVISION = "de79e57adf9983993bcc72586d7313460825f5eb"
FLEURS = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
# Every tenth row per natural split, in the original order. These are source indices, not ranks.
INDICES = {
    "ls-clean": [
        100, 200, 400, 500, 600, 800, 900, 1000, 1200, 1300,
        1400, 1500, 1700, 1800, 1900, 2100, 2200, 2300, 2500, 2600,
    ],
    "ls-other": [
        100, 300, 400, 600, 700, 800, 1000, 1100, 1300, 1400,
        1600, 1700, 1900, 2000, 2200, 2300, 2400, 2600, 2700, 2900,
    ],
    "ami": [
        200, 700, 1243, 1686, 2186, 2629, 3229, 3672, 4172, 4615,
        5158, 5658, 6101, 6601, 7144, 7587, 8087, 8530, 9130, 9573,
    ],
    "earnings22": [
        100, 300, 400, 500, 649, 749, 849, 1049, 1097, 1197,
        1397, 1497, 1597, 1745, 1845, 1945, 2145, 2193, 2293, 2493,
    ],
    "gigaspeech": [
        500, 1449, 2398, 3347, 4396, 5345, 6294, 7294, 8343, 9292,
        10241, 11190, 12239, 13188, 14137, 15086, 16135, 17084, 18033, 18982,
    ],
    "spgispeech": [
        1000, 2972, 4944, 6916, 8888, 10760, 12731, 14701, 16671, 18641,
        20676, 22646, 24616, 26586, 28556, 30426, 32396, 34366, 36336, 38306,
    ],
    "voxpopuli": [
        100, 190, 281, 372, 435, 515, 606, 697, 788, 871,
        931, 1022, 1122, 1222, 1322, 1382, 1482, 1582, 1682, 1782,
    ],
    "common-voice": [
        500, 1300, 2100, 2900, 3700, 4600, 5400, 6145, 6945, 7745,
        8645, 9445, 10245, 10990, 11790, 12690, 13490, 14290, 15090, 15890,
    ],
    "fleurs": [
        1, 33, 66, 98, 131, 163, 195, 228, 260, 292,
        325, 357, 389, 422, 454, 486, 519, 551, 583, 616,
    ],
}


def cluster(label: str, i: int, source_id: str) -> str:
    if label.startswith("ls-"):
        key = source_id.split("-")[0]
    elif label == "ami":
        key = source_id.split("_")[3]
    elif label in {"earnings22", "spgispeech"}:
        key = source_id.split("/")[0]
    elif label == "gigaspeech":
        key = source_id.split("_")[0]
    elif label == "voxpopuli" and (m := re.match(r"\d{8}-\d{4}-PLENARY-\d+", source_id)):
        key = m[0]
    elif label == "fleurs":
        key = f"sentence-{source_id}"
    else:
        key = f"{label}-{i:06d}"
    return f"{label}|{key}"


def remote_rows():
    fs = HfFileSystem(token=False)
    files = HfApi(token=False).list_repo_files(REPO, repo_type="dataset", revision=REVISION)
    for label, indices in INDICES.items():
        if label == "fleurs":
            ds = load_dataset("google/fleurs", "en_us", split="test", revision=FLEURS, token=False)
            ds = ds.cast_column("audio", Audio(decode=False))
            for i in indices:
                item = ds[i]
                yield label, i, item, item["transcription"]
            continue
        split = "test." + label[3:] if label.startswith("ls-") else "test"
        name = "librispeech" if label.startswith("ls-") else label.replace("-", "_")
        start = 0
        for key in sorted(f for f in files if f.startswith(f"{name}/{split}-") and f.endswith(".parquet")):
            with fs.open(f"datasets/{REPO}@{REVISION}/{key}", "rb") as handle:
                data = pq.ParquetFile(handle)
                for g in range(data.num_row_groups):
                    end = start + data.metadata.row_group(g).num_rows
                    chosen = [i for i in indices if start <= i < end]
                    if chosen:
                        table = data.read_row_group(g, columns=["id", "text", "audio"])
                        for i in chosen:
                            item = table.slice(i - start, 1).to_pylist()[0]
                            yield label, i, item, item["text"]
                    start = end
                    if start > indices[-1]:
                        break
            if start > indices[-1]:
                break


# Same signal definitions and generation order as the 2026-12-12 screen.
def _db(level_dbfs: float) -> float:
    return 10.0 ** (level_dbfs / 20.0)


def _colored(rng: np.random.Generator, n: int, exponent: float) -> np.ndarray:
    spectrum = np.fft.rfft(rng.standard_normal(n))
    freqs = np.fft.rfftfreq(n, 1.0 / SAMPLE_RATE)
    freqs[0] = freqs[1]
    signal = np.fft.irfft(spectrum / freqs ** (exponent / 2.0), n)
    return signal / np.max(np.abs(signal))


def noise_clips() -> dict[str, np.ndarray]:
    rng = np.random.default_rng(20261212)

    def t(seconds):
        return np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE

    def white(seconds, level):
        x = rng.standard_normal(int(seconds * SAMPLE_RATE))
        return x / np.sqrt(np.mean(x**2)) * _db(level)

    def colored(seconds, level, exponent):
        x = _colored(rng, int(seconds * SAMPLE_RATE), exponent)
        return x / np.sqrt(np.mean(x**2)) * _db(level)

    def hum(seconds, base, level):
        x = sum(np.sin(2 * np.pi * base * k * t(seconds)) / k for k in range(1, 6))
        return x / np.max(np.abs(x)) * _db(level)

    def clicks(seconds, rate, level):
        n = int(seconds * SAMPLE_RATE)
        x = np.zeros(n)
        for start in rng.choice(n - 800, size=int(seconds * rate), replace=False):
            burst = rng.standard_normal(800) * np.exp(-np.arange(800) / 60.0)
            x[start : start + 800] += burst
        return x / np.max(np.abs(x)) * _db(level)

    def chord(seconds, freqs, level):
        x = sum(np.sin(2 * np.pi * f * t(seconds)) for f in freqs) * np.minimum(1, t(seconds) * 20)
        return x / np.max(np.abs(x)) * _db(level)

    def arpeggio(seconds, level):
        notes = [261.63, 329.63, 392.0, 523.25]
        step = int(0.25 * SAMPLE_RATE)
        x = np.concatenate(
            [
                np.sin(2 * np.pi * notes[i % 4] * np.arange(step) / SAMPLE_RATE) * np.exp(-np.arange(step) / 2000)
                for i in range(int(seconds / 0.25))
            ]
        )
        return x / np.max(np.abs(x)) * _db(level)

    def breath(seconds, level):
        x = colored(seconds, level, 1.0)
        env = np.clip(np.sin(2 * np.pi * 0.35 * t(seconds)), 0, None) ** 2
        return x * env

    def chirp(seconds, level):
        tt = t(seconds)
        phase = 2 * np.pi * (100 * tt + (3900 / (2 * seconds)) * tt**2)
        return np.sin(phase) * _db(level)

    def metronome(seconds, level):
        x = np.zeros(int(seconds * SAMPLE_RATE))
        tick = np.sin(2 * np.pi * 1500 * np.arange(400) / SAMPLE_RATE) * np.exp(-np.arange(400) / 80)
        for start in range(0, len(x) - 400, SAMPLE_RATE // 2):
            x[start : start + 400] += tick
        return x * _db(level)

    return {
        "silence-0p5s": np.zeros(SAMPLE_RATE // 2),
        "silence-2s": np.zeros(2 * SAMPLE_RATE),
        "silence-8s": np.zeros(8 * SAMPLE_RATE),
        "dither-m80-2s": white(2, -80),
        "white-m60-3s": white(3, -60),
        "white-m40-3s": white(3, -40),
        "white-m30-5s": white(5, -30),
        "pink-m45-4s": colored(4, -45, 1.0),
        "pink-m35-6s": colored(6, -35, 1.0),
        "brown-m40-4s": colored(4, -40, 2.0),
        "hum50-m35-3s": hum(3, 50, -35),
        "hum60-m30-5s": hum(5, 60, -30),
        "keyboard-4s": clicks(4, 6, -20),
        "keyboard-dense-6s": clicks(6, 14, -20),
        "fan-5s": colored(5, -38, 1.6) + hum(5, 120, -50),
        "chord-3s": chord(3, (261.63, 329.63, 392.0), -25),
        "arpeggio-4s": arpeggio(4, -25),
        "dtmf-3s": chord(3, (770.0, 1336.0), -25),
        "breath-4s": breath(4, -40),
        "chirp-3s": chirp(3, -30),
        "metronome-4s": metronome(4, -25),
        "rain-5s": colored(5, -42, 1.0) + clicks(5, 40, -45),
        "beep-1s": np.sign(np.sin(2 * np.pi * 1000 * t(1))) * _db(-30),
        "burst-then-silence-3s": np.concatenate([white(0.4, -30), np.zeros(int(2.6 * SAMPLE_RATE))]),
    }


def row(label: str, stem: str, wav: Path, text: str) -> dict:
    return {
        "id": f"{label}-{stem}",
        "split": label,
        "reference": text,
        "audio_path": str(wav),
        "audio_s": sf.info(wav).duration,
        **_audio_identity(wav),
    }


def prepare(download: bool) -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    natural = []
    if download:
        with _hf_cache_env(repo_root()):
            for label, i, item, text in remote_rows():
                wav = ROOT / label / f"{i:06d}.wav"
                _write_dataset_audio(item["audio"], wav)
                natural.append({
                    **row(label, wav.stem, wav, text),
                    "gate_cluster": cluster(label, i, str(item["id"])),
                    "formatted_reference": item.get("raw_transcription"),
                })
    else:
        source = SCREEN / "speech.manifest.jsonl"
        pins = json.loads(Path("benchmarks/results/20261212-larger-recognizer-screen.json").read_bytes())["corpus"]
        if hashlib.sha256(source.read_bytes()).hexdigest() != pins["manifest_sha256"]["speech"]:
            raise ValueError("different December screen; use --download to rebuild from the public revisions")
        by_id = {r["id"]: r for r in map(json.loads, source.read_text().splitlines())}
        for label, indices in INDICES.items():
            for i in indices:
                r = by_id[f"{label}-{i:06d}"]
                natural.append(
                    {
                        k: r[k]
                        for k in ("id", "split", "reference", "formatted_reference", "gate_cluster",
                                  "audio_path", "audio_s", "audio_bytes", "audio_sha256")
                    }
                )
    noise = []
    for index, (name, samples) in enumerate(noise_clips().items(), 1):
        wav = ROOT / f"{index:02d}-{name}.wav"
        sf.write(wav, np.clip(samples, -1, 1), SAMPLE_RATE, subtype="PCM_16")
        noise.append(row("nonspeech", wav.stem, wav, ""))
    for kind, rows in (("general", natural), ("noise", noise)):
        fields = ("id", "reference", "audio_sha256")
        if kind == "general":
            fields += ("gate_cluster", "formatted_reference")
        content = [[r[k] for k in fields] for r in rows]
        if hashlib.sha256(json.dumps(content).encode()).hexdigest() != CONTENT[kind]:
            raise ValueError(f"different {kind} audio, order or references from the December screen")
        _write_jsonl(ROOT / f"{kind}.jsonl", rows)
        print(kind, len(rows))


# Derived from the original speech and nonspeech manifests, not from regenerated WAVs.
CONTENT = {
    "general": "b571539deaefb5d87177524fb23565b1673fb668f954062267286a9f59607967",
    "noise": "0619874fc423ef509692cea16ecff64520835a8d3a86d42bc3a12a8451c40a37",
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--download", action="store_true", help="fetch natural speech instead of using the local screen"
    )
    prepare(parser.parse_args().download)
