"""W11 training-only Speech Commands v0.02 control. Do not identify speakers or use held audio to learn.

Pete Warden, Speech Commands: A Dataset for Limited-Vocabulary Speech Recognition, arXiv:1804.03209.
The original archive is CC BY 4.0. Preserve README.md and LICENSE. `acquire` downloads the pinned source
and writes canonical WAVs. `verify` repeats selection offline. Before training, compare the new IDs and
audio hashes with all held identities on the Mac and use the full qualification exclusion index.
"""

import argparse
import shutil
import tarfile
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

import numeric
import numpy as np
import qualification as q

ROOT = Path("benchmarks/data/agentbench/w11/keyword")
ARCHIVE = ROOT / "speech_commands_v0.02.tar.gz"
URL = f"https://storage.googleapis.com/download.tensorflow.org/data/{ARCHIVE.name}"
ARCHIVE_SHA256 = "af14739ee7dc311471de98f5f9d2c9191b18aedfe957f4a6ff791c709868ff58"
MANIFEST = q.INVENTORY["manifests"]["w11"]["agentbench/w11/keyword/recordings.jsonl"]
NOTICES = {
    "README.md": "b415da1f2d880bcce33b2958fcba9bba46013c1bc5592fa4aaa85759d9308b6f",
    "LICENSE": "fd3a263fe19ed8faa9068b43abaebafc02c77897b0c6fc09abc04bb592e5f16e",
    "validation_list.txt": "5747407275538b4056e823982f0db1fc993776ab532048196a19be701bdc87d2",
    "testing_list.txt": "2d17c6b3faf63be43eda93cfeb0c747cfd79b7b236282039dbac65a2cb5f1df5",
}
DIGITS = frozenset("zero one two three four five six seven eight nine".split())


def speaker(name: str) -> str:
    return Path(name).stem.split("_nohash_")[0]


def prepare_source(acquire: bool) -> set[str]:
    if acquire and not ARCHIVE.exists():
        ROOT.mkdir(parents=True, exist_ok=True)
        partial = ARCHIVE.with_suffix(".part")
        with partial.open("xb") as out:
            try:
                with urllib.request.urlopen(URL, timeout=90) as response:
                    shutil.copyfileobj(response, out, length=1 << 20)
                out.flush()
                q.checked(partial, ARCHIVE_SHA256).rename(ARCHIVE)
            finally:
                partial.unlink(missing_ok=True)
    else:
        q.checked(ARCHIVE, ARCHIVE_SHA256)
    if acquire:
        with tarfile.open(ARCHIVE, "r|gz") as archive:
            for item in archive:
                name = str(Path(item.name))
                if item.isfile() and name in NOTICES:
                    data = archive.extractfile(item).read()
                    if q.digest(data) != NOTICES[name]:
                        raise ValueError("different licence or speaker partition")
                    numeric.checked_file(ROOT / name, data, acquire)
    for name, pin in NOTICES.items():
        q.checked(ROOT / name, pin)
    return {speaker(name) for split in ("testing", "validation")
            for name in (ROOT / f"{split}_list.txt").read_text().splitlines()}


def recordings():
    """Never extract to archive names. Return original speech only, without the noise directory."""
    with tarfile.open(ARCHIVE, "r|gz") as archive:
        for item in archive:
            name = Path(item.name)
            if (item.isfile() and len(name.parts) == 2 and name.suffix == ".wav"
                    and name.parent.name != "_background_noise_"):
                yield str(name), archive, item


def ordered(groups: dict, word: str):
    """One take per available speaker per round; do not overweight speakers with many repetitions."""
    speakers = sorted(groups, key=lambda sp: q.digest(f"digit-round:{word}:{sp}".encode()))
    series = [sorted(groups[sp], key=lambda s: q.digest(f"digit-item:{s}".encode())) for sp in speakers]
    for i in range(max(map(len, series), default=0)):
        for takes in series:
            if i < len(takes):
                yield takes[i]


def selection(blocked: set[str]) -> dict[str, dict]:
    held = set()
    seen = Counter()
    candidates = {}
    for name, archive, item in recordings():
        wav = numeric.audio(archive.extractfile(item).read())
        checksum = q.digest(wav)
        if speaker(name) in blocked:
            held.add(checksum)  # identity check only, no evaluation or features
            continue
        seen[checksum] += 1
        samples = np.frombuffer(wav, "<i2", offset=44)
        if 6400 <= len(samples) <= 16_000 and max(int(samples.max()), -int(samples.min())) >= 328:
            candidates[name] = checksum, len(samples)
    groups = defaultdict(lambda: defaultdict(list))
    for name, (checksum, _) in candidates.items():
        if seen[checksum] != 1 or checksum in held:
            continue
        sp = speaker(name)
        role = "check" if int(q.digest(f"digit-split:{sp}".encode())[:8], 16) % 5 == 0 else "fit"
        groups[role, name.split("/")[0]][sp].append(name)
    selected = {}
    labels = sorted({word for _, word in groups})
    for role in ("fit", "check"):
        for word in labels:
            limit = (1536 if word in DIGITS else 256) // (8 if role == "check" else 1)
            for i, name in enumerate(ordered(groups[role, word], word)):
                if i == limit:
                    break
                uid = f"keyword-{len(selected):05d}"
                checksum, count = candidates[name]
                selected[name] = {
                    "id": uid, "role": role, "corpus": "speech-commands", "split": "train", "reference": word,
                    "speaker_id": "speech-commands:" + q.digest(f"speaker:{speaker(name)}".encode()),
                    "audio_path": str(ROOT / "audio" / f"{uid}.wav"), "audio_sha256": checksum,
                    "audio_bytes": 44 + 2 * count, "audio_s": count / 16_000,
                }
    return selected


def prepare(acquire: bool) -> None:
    selected = selection(prepare_source(acquire))
    content = b"".join(q.canonical(row) for row in selected.values())
    if q.digest(content) != MANIFEST:
        raise ValueError("keyword selection differs from the frozen speakers or recordings")
    if acquire:
        for name, archive, item in recordings():
            if name in selected:
                row = selected[name]
                wav = numeric.audio(archive.extractfile(item).read())
                numeric.checked_file(Path(row["audio_path"]), wav, True)
    for row in selected.values():
        q.checked(Path(row["audio_path"]), row["audio_sha256"])
    numeric.checked_file(ROOT / "recordings.jsonl", content, acquire)
    print(dict(Counter(row["role"] for row in selected.values())), MANIFEST)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("acquire", "verify"))
    prepare(parser.parse_args().action == "acquire")


if __name__ == "__main__":
    main()
