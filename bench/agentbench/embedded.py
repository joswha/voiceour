"""Evaluation only: English technical words in manually recorded Nepali-English interview prompts.

Use the original train shard only. Do not fetch validation, test or any speaker information. The scripts
are generated prompts, not verified verbatim speech. Include the silent source in the exclusion index and
score it separately. Only speech.jsonl goes to recognition, without the prompt or the silence marker.
"""

import argparse
import io
import json
import re
import subprocess
import unicodedata
import wave
from collections import Counter
from pathlib import Path

import beam
import numeric
import numpy as np
import pyarrow.parquet as pq
import qualification as q
import soundfile as sf
import symbols

ROOT = Path("benchmarks/data/agentbench/w11/latin-context")
SUPPLY = Path("benchmarks/results/20261221-agentbench-w11-embedded-supply.json")
SUPPLY_SHA256 = "f81f03113aeb1c45c74c07e19ec057531a74f2f20bd8f2f6feae70a0a01ff4fc"
MANIFEST = q.INVENTORY["manifests"]["w11"]["agentbench/w11/latin-context/evaluation.jsonl"]
SPEECH = "8f0abeca0930f15758f21937cfef880ce6c16dea3fc61574081a72b70b4c5ee8"
AUDIO_FIELDS = ("id", "audio_path", "audio_sha256", "audio_bytes", "audio_s")
LATIN = re.compile("[a-zA-Z0-9]+")
DEVANAGARI = re.compile("[\u0900-\u097f]")


def source(url: str, dest: Path, pin: str, size: int, acquire: bool) -> Path:
    if acquire and not dest.exists():
        partial = dest.with_suffix(dest.suffix + ".part")
        subprocess.run([
            "curl", "-q", "-fsSL", "--proto", "=https", "--connect-timeout", "30", "--max-time", "900",
            "--max-filesize", str(size), "--continue-at", "-", "--output", partial, url,
        ], check=True)
        q.checked(partial, pin).rename(dest)
        return dest
    return q.checked(dest, pin)


def sources(plan: dict, acquire: bool) -> Path:
    pub = plan["publisher"]
    if pub["file"] != "data/train-00000-of-00001.parquet":
        raise ValueError("unexpected training partition")
    if acquire:
        ROOT.mkdir(parents=True, exist_ok=True)
    base = pub["publisher"].replace("/tree/", "/resolve/") + "/"
    source(base + "README.md", ROOT / "README.md", pub["card"], 5000, acquire)
    source(pub["url"], ROOT / "LICENSE", pub["licence"], 16_000, acquire)
    note = "\n".join([
        pub["author"] + ": Nepali-English Code-Switching ASR Technical Interview", pub["publisher"], pub["url"],
        "Selected original training-partition readings for evaluation only. Audio converted to mono 16 kHz PCM16.",
        "Generated prompts are not verified transcripts. No speaker information is inferred.", "",
    ])
    numeric.checked_file(ROOT / "NOTICE", note.encode(), acquire)
    path = source(base + pub["file"], ROOT / Path(pub["file"]).name, pub["upstream_sha256"], pub["size"], acquire)
    if path.stat().st_size != pub["size"]:
        raise ValueError("wrong training shard size")
    with path.open("rb") as stream:
        for start, end, pin in plan["inputs"]["ranges"]:
            stream.seek(start)
            if q.digest(stream.read(end - start)) != pin:
                raise ValueError("annotation range changed")
    return path


def internal(text: str) -> list[str]:
    """Complete ASCII runs between the first and last Devanagari characters of the prompt."""
    edges = list(DEVANAGARI.finditer(text))
    return LATIN.findall(text, edges[0].end(), edges[-1].start()) if len(edges) > 1 else []


def selection(lines: list[str], runs: dict, values: dict) -> tuple[dict, Counter]:
    seen, selected, counts = set(), {}, Counter()
    for i, line in enumerate(lines):
        text = unicodedata.normalize("NFKC", line).strip()
        fold = " ".join(text.casefold().split())
        if not internal(text):
            counts["no_internal_run"] += 1
        elif fold in seen:
            counts["repeat"] += 1
        elif (symbols.overlaps(beam.words(text), runs)
              or symbols.overlaps([w.lower() for w in LATIN.findall(text)], values)):
            counts["protected"] += 1
        else:
            counts["eligible"] += 1
            selected[i] = line
        seen.add(fold)
    return selected, counts


def convert(raw: bytes) -> tuple[bytes, str]:
    with wave.open(io.BytesIO(raw)) as src:
        width = src.getsampwidth()
        if src.getframerate() != 16_000 or src.getnchannels() != 1 or width not in (2, 4):
            raise ValueError("unexpected mixed-prompt PCM format")
        samples = np.frombuffer(src.readframes(src.getnframes()), dtype=f"<i{width}")
        if not len(samples) or len(samples) != src.getnframes():
            raise ValueError("empty or truncated mixed prompt")
    if width == 2:
        data = numeric.audio(raw)
    else:
        dst = io.BytesIO()
        sf.write(dst, samples.astype(np.float32) / 2**31, 16_000, subtype="PCM_16", format="WAV")
        data = dst.getvalue()
    audible = np.frombuffer(data, dtype="<i2", offset=44).any()
    if audible != samples.any():
        raise ValueError("conversion changed silence status")
    return data, "speech" if audible else "silence"


def records(src: pq.ParquetFile, selected: dict, acquire: bool):
    seen = set()
    i = 0
    for batch in src.iter_batches(32, columns=["audio.bytes"], use_threads=False):
        for cell in batch["audio"]:
            pos = i
            i += 1
            if pos not in selected:
                continue
            raw = cell["bytes"].as_py()
            wav, condition = convert(raw)
            pin = q.digest(wav)
            if pin in seen:
                raise ValueError("duplicate mixed-prompt waveform")
            seen.add(pin)
            uid = f"embedded-{pos:04d}"
            dest = ROOT / "audio" / (uid + ".wav")
            numeric.checked_file(dest, wav, acquire)
            yield {
                "id": uid, "corpus": "mixedinterview", "split": "evaluation", "condition": condition,
                "audio_path": str(dest), "audio_sha256": pin, "source_audio_sha256": q.digest(raw),
                "audio_bytes": len(wav), "audio_s": (len(wav) - 44) / 32_000,
                "reference": selected[pos], "licence": "Apache-2.0",
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("acquire", "verify"))
    parser.add_argument("mask", type=Path)
    parser.add_argument("values", type=Path)
    args = parser.parse_args()
    acquire = args.action == "acquire"
    plan = json.loads(q.checked(SUPPLY, SUPPLY_SHA256).read_bytes())
    pins = plan["masks"]
    mask = json.loads(q.checked(args.mask, pins["expansion/mask.json"]).read_bytes())
    values = json.loads(q.checked(args.values, pins["tools/call-guard.json"]).read_bytes())
    with pq.ParquetFile(sources(plan, acquire), pre_buffer=False) as src:
        lines = src.read(columns=["transcript"], use_threads=False)["transcript"].to_pylist()
        selected, counts = selection(lines, {int(k): set(v) for k, v in mask["word_runs"].items()},
                                     {int(k): set(v) for k, v in values.items()})
        if counts != plan["score"]["filters"]:
            raise ValueError("different mixed-prompt exclusions")
        rows = list(records(src, selected, acquire))
    manifest = b"".join(map(q.canonical, rows))
    speech = b"".join(q.canonical({k: r[k] for k in AUDIO_FIELDS}) for r in rows)
    if q.digest(manifest) != MANIFEST or q.digest(speech) != SPEECH:
        raise ValueError("different evaluation recordings or prompts")
    numeric.checked_file(ROOT / "evaluation.jsonl", manifest, acquire)
    numeric.checked_file(ROOT / "speech.jsonl", speech, acquire)
    print(dict(Counter(r["condition"] for r in rows)), MANIFEST, SPEECH)


if __name__ == "__main__":
    main()
