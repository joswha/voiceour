"""Speech2LaTeX: English human readings from equations_train only, for speech recognition research.

Generate the negative-only value guard on the Mac. Use it with the original expansion mask on the
storage host. Keep the card, notice and original containers. Never execute, render or interpret source
expressions. Only role=fit may supply training data, after the separate identity and exclusion checks.
Pronunciation prompts are weak labels. The second text is an automatic reading, not ground truth.
"""

import argparse
import io
import json
import re
import subprocess
import unicodedata
import wave
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import beam
import numeric
import numpy as np
import pyarrow.parquet as pq
import qualification as q
import soundfile as sf
from rapidfuzz.distance import LCSseq

ROOT = Path("benchmarks/data/agentbench/w11/symbols")
SUPPLY = Path("benchmarks/results/20261221-agentbench-w11-symbol-supply.json")
SUPPLY_SHA256 = "db46f05f4a2e2ffea080b622ab92b15922d8a373e10390d6693824249ad87e28"
MANIFEST = q.INVENTORY["manifests"]["w11"]["agentbench/w11/symbols/recordings.jsonl"]
HUB = "https://huggingface.co/datasets/marsianin500/Speech2Latex"
FIELDS = ["spk", "sentence_id", "pronunciation", "whisper_text", "sentence", "sentence_normalized"]
DIGITS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789", strict=True))
UNIT = re.compile("[a-z]+|[0-9]")


def key(value: str) -> str:
    return q.digest(value.encode())


def guard(path: Path, expected: str) -> None:
    """Export only hashes of alphabetic value sequences, never a recognition vocabulary."""
    blocked = defaultdict(set)
    with beam.DEV.open() as stream:
        for line in stream:
            for item in json.loads(line)["entities"]:
                for name in ("acoustic", "canonical"):
                    words = re.findall("[a-z0-9]+", item[name].lower())
                    if words and all(w.isalpha() for w in words):
                        blocked[str(len(words))].add(key(" ".join(words)))
    data = json.dumps({n: sorted(v) for n, v in blocked.items()}, sort_keys=True).encode()
    if q.digest(data) != expected:
        raise ValueError("different development exclusions")
    with path.open("xb") as stream:
        stream.write(data)


def source(name: str, release: dict, pin: str, size: int, acquire: bool) -> Path:
    path = ROOT / "source" / name
    if acquire and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(path.suffix + ".part")
        subprocess.run([
            "curl", "-q", "-fsSL", "--proto", "=https", "--connect-timeout", "30", "--max-time", "3600",
            "--max-filesize", str(size), "--continue-at", "-", "--output", partial,
            f"{HUB}/resolve/{release['revision']}/{name}",
        ], check=True)
        q.checked(partial, pin).rename(path)
        return path
    return q.checked(path, pin)


def sources(release: dict, acquire: bool) -> list[Path]:
    if release["license"] != "CC BY 4.0" or release["split"] != "equations_train":
        raise ValueError("unexpected licence or partition")
    source("README.md", release, release["card"], 50_000, acquire)
    note = "\n".join([
        release["authors"], release["source"], release["license"] + " " + release["license_url"],
        "First five original equations_train shards only. For internal speech recognition research.",
        "Use English human speech only. Selected recordings converted to 16 kHz mono PCM16; "
        "pronunciation prompts are not verified speech.", "",
    ])
    numeric.checked_file(ROOT / "source/NOTICE", note.encode(), acquire)
    paths = []
    for i, (name, size, pin) in enumerate(release["shards"][:5]):
        if name != f"data/equations_train-{i:05d}-of-00030.parquet":
            raise ValueError("not an approved training shard")
        path = source(name, release, pin, size, acquire)
        if path.stat().st_size != size:
            raise ValueError("wrong training shard size")
        paths.append(path)
    return paths


def formula(value: str) -> str:
    folded = "".join(unicodedata.normalize("NFKC", value).casefold().split())
    if not folded:
        raise ValueError("missing formula key")
    return key(folded)


@dataclass(frozen=True, slots=True)
class Reading:
    shard: int
    index: int
    speaker: str
    sentence: str
    prompt: str
    automatic: str
    formulas: frozenset[str]


def readings(paths: list[Path]):
    for shard, path in enumerate(paths):
        with pq.ParquetFile(path) as src:
            table = src.read(columns=["language", "is_tts", *FIELDS], use_threads=False)
        for i in range(len(table)):
            if table["language"][i].as_py() != "eng" or table["is_tts"][i].as_py() != 0:
                continue
            speaker, sentence, prompt, auto, raw, normalized = (table[k][i].as_py() for k in FIELDS)
            if speaker is None or sentence is None:
                raise ValueError("missing partition identity")
            yield Reading(shard, i, key(f"source:{speaker}"), key(f"symbol:{sentence}"), prompt or "", auto or "",
                          frozenset((formula(raw), formula(normalized))))


def events(tokens: list[str]) -> str:
    return "".join(DIGITS.get(t, t) for t in tokens if t in DIGITS or (len(t) == 1 and t not in ("a", "i")))


def overlaps(tokens: list[str], mask: dict[int, set[str]]) -> bool:
    return any(key(" ".join(tokens[i:i + n])) in blocked
               for n, blocked in mask.items() for i in range(len(tokens) - n + 1))


def shared(items: list[tuple[Reading, str]], keys) -> set[str]:
    roles = {"fit": set(), "check": set()}
    for row, role in items:
        roles[role].update(keys(row))
    return roles["fit"] & roles["check"]


def selection(rows: list[Reading], runs: dict, values: dict, expected: dict) -> dict:
    """Reproduce the two ordered lists before removing shared expressions. Never reassign a row."""
    speakers = sorted({r.speaker for r in rows})
    forms = sorted({r.sentence for r in rows})
    if (len(rows), len(speakers), len(forms)) != (expected["human"], expected["speakers"], expected["forms"]):
        raise ValueError("different human training population")
    held, reserved = set(speakers[::4]), set(forms[::4])
    candidates = []
    rejected = Counter()
    for r in rows:
        words = UNIT.findall(r.prompt.lower())
        y = events(words)
        z = events(UNIT.findall(r.automatic.lower()))
        if not r.prompt or not r.automatic:
            rejected["missing"] += 1
        elif not 5 <= len(words) <= 60 or not re.fullmatch(r"[A-Za-z0-9 ,.'?!-]+", r.prompt):
            rejected["format"] += 1
        elif sum(c.isalpha() for c in y) < 2 or not any(c.isdigit() for c in y):
            rejected["symbol_mix"] += 1
        elif not z or z.isalpha() or z.isdigit() or 4 * LCSseq.similarity(y, z) < 3 * len(y):
            rejected["automatic"] += 1
        elif overlaps(beam.words(r.prompt), runs) or overlaps(words, values):
            rejected["protected"] += 1
        elif (r.speaker in held) != (r.sentence in reserved):
            rejected["crossed"] += 1
        else:
            candidates.append((r, "check" if r.speaker in held else "fit"))
    repeated = shared(candidates, lambda r: (q.prompt(r.prompt.encode()),))
    original = [(r, role) for r, role in candidates if q.prompt(r.prompt.encode()) not in repeated]
    rejected["repeated"] = len(candidates) - len(original)
    if rejected != Counter(expected["excluded"]):
        raise ValueError("annotation exclusions changed")
    for role, record in expected["eligible"].items():
        order = "".join(f"{r.shard}/{r.index}\n" for r, k in original if k == role)
        if key(order) != record["order"]:
            raise ValueError("annotation order changed")
    duplicates = shared(original, lambda r: r.formulas)
    return {(r.shard, r.index): (r, role) for r, role in original if duplicates.isdisjoint(r.formulas)}


def convert(raw: bytes) -> tuple[bytes, int]:
    with wave.open(io.BytesIO(raw)) as src:
        hz = src.getframerate()
        if src.getnchannels() != 1 or src.getsampwidth() != 2 or hz not in (16_000, 44_100, 48_000):
            raise ValueError("unexpected source PCM")
        pcm = np.frombuffer(src.readframes(src.getnframes()), dtype="<i2")
        if not pcm.any() or len(pcm) != src.getnframes():
            raise ValueError("silent or truncated reading")
    if hz == 16_000:
        return numeric.audio(raw), len(pcm)
    import soxr

    samples = soxr.resample(pcm.astype(np.float32) / 32768, hz, 16_000, quality="HQ")
    dst = io.BytesIO()
    sf.write(dst, samples, 16_000, subtype="PCM_16", format="WAV")
    return dst.getvalue(), len(samples)


def recordings(paths: list[Path], selected: dict, acquire: bool):
    seen = set()
    for shard, path in enumerate(paths):
        offset = 0
        with pq.ParquetFile(path, pre_buffer=False) as src:
            for group in range(src.num_row_groups):
                size = src.metadata.row_group(group).num_rows
                positions = [i for i in range(offset, offset + size) if (shard, i) in selected]
                if positions:
                    table = src.read_row_group(group, columns=["language", "is_tts", "audio_path.bytes"],
                                               use_threads=False)
                    for i in positions:
                        j = i - offset
                        if table["language"][j].as_py() != "eng" or table["is_tts"][j].as_py() != 0:
                            raise ValueError("not an English human recording")
                        raw = table["audio_path"][j]["bytes"].as_py()
                        data, n = convert(raw)
                        pin = q.digest(data)
                        if pin in seen:
                            raise ValueError("repeated speech waveform")
                        seen.add(pin)
                        r, role = selected[shard, i]
                        uid = f"symbol-{shard}-{i:04d}"
                        dest = ROOT / "audio" / (uid + ".wav")
                        numeric.checked_file(dest, data, acquire)
                        match = events(UNIT.findall(r.prompt.lower())) == events(UNIT.findall(r.automatic.lower()))
                        yield {
                            "id": uid, "corpus": "speech2latex", "split": "train", "role": role,
                            "speaker_id": "speech2latex:" + r.speaker, "source_id": r.sentence,
                            "reference": r.prompt, "automatic_symbols_match": match, "licence": "CC BY 4.0",
                            "audio_sha256": pin, "audio_bytes": len(data), "audio_path": str(dest),
                            "audio_s": n / 16_000, "source_audio_sha256": q.digest(raw),
                        }
                offset += size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("guard").add_argument("values", type=Path)
    for action in ("acquire", "verify"):
        command = commands.add_parser(action)
        command.add_argument("mask", type=Path)
        command.add_argument("values", type=Path)
    args = parser.parse_args()
    plan = json.loads(q.checked(SUPPLY, SUPPLY_SHA256).read_bytes())
    pins = plan["exclusions"]
    if args.action == "guard":
        guard(args.values, pins["tools/call-guard.json"])
        return
    mask = json.loads(q.checked(args.mask, pins["expansion/mask.json"]).read_bytes())
    values = json.loads(q.checked(args.values, pins["tools/call-guard.json"]).read_bytes())
    acquire = args.action == "acquire"
    paths = sources(plan["release"], acquire)
    runs = {int(k): set(v) for k, v in mask["word_runs"].items()}
    selected = selection(list(readings(paths)), runs, {int(k): set(v) for k, v in values.items()}, plan["counts"])
    content = b"".join(q.canonical(row) for row in recordings(paths, selected, acquire))
    if q.digest(content) != MANIFEST:
        raise ValueError("speech selection, labels or waveform changed")
    numeric.checked_file(ROOT / "recordings.jsonl", content, acquire)
    print(dict(Counter(role for r, role in selected.values())), MANIFEST)


if __name__ == "__main__":
    main()
