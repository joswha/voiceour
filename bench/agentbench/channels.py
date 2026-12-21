"""Rebuild the W11 AMI headset partners of the expansion's 5,000 distant-microphone training segments.

Use `ab channels plan SOURCES` with the W5 provenance and expansion manifest. On the storage host, after
`expansion.py verify`, use `ab channels acquire SOURCES` then `ab channels verify SOURCES`. Only acquisition
can download training audio or write pairs. Both modes reconstruct the pinned pairing from the original
shards. No additional sentences, test partitions or microphone capture. Never count the two channels as
independent training examples, or use the within-training check as a qualification sample.
"""

import argparse
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import expansion
import pool
import qualification as q
import soundfile as sf

from voiceour_bench.report import read_jsonl

ROOT = expansion.ROOT.parent / "microphones"
HEADSET = pool.HUB["ami-ihm"]
SOURCES = "20ca993e3ad9633511907988d47c7e66e5f61a3de6cae09c5a14156e993101a5"
PAIRS = q.INVENTORY["manifests"]["w11"]["agentbench/w11/microphones/pairs.jsonl"]


def anchors() -> list[dict]:
    rows = read_jsonl(q.checked(expansion.ROOT / "train.jsonl", expansion.MANIFEST))
    return [r for r in rows if r["corpus"] == "ami-sdm"]


def plan() -> dict:
    records = json.loads(q.checked(pool.ROOT / "provenance.json", expansion.PROVENANCE).read_bytes())
    # Both partitions follow meeting order but have different row counts and shard sizes.
    distant = {int(r["source"].split(":sdm/train-")[1].split("-")[0]) for r in anchors()}
    nearby = {int((i + 0.5) * 42 / 27) + d for i in distant for d in (-1, 0, 1)}
    files = {}
    for i in sorted(nearby):
        name = f"ihm/train-{i:05d}-of-00042.parquet"
        pin = records["files"][f"{HEADSET.repo}@{HEADSET.revision}:{name}"]
        files[name] = {k: pin[k] for k in ("bytes", "sha256")}
    return {"files": files, "licence": records["licences"]["ami"], "revision": HEADSET.revision,
            "changes": "Headset train segments as 16 kHz mono PCM16 WAV, paired with the same distant intervals."}


def interval(uid: str) -> tuple[str, str, str, str]:
    """The microphone is not part of the identity. Meeting, participant and both boundaries are."""
    match = re.fullmatch(r"AMI_([^_]+)_(?:H\d\d|sdm)_([^_]+)_(\d+)_(\d+)", uid)
    if not match:
        raise ValueError("unexpected AMI interval")
    return match.groups()


def partition(rows: list[dict]) -> None:
    """Connect every meeting attended by the same participant before assigning any whole component."""
    neighbours = defaultdict(set)
    for row in rows:
        meeting, speaker = row["recording_id"], row["speaker_id"]
        neighbours[meeting].add(speaker)
        neighbours[speaker].add(meeting)
    components = {}
    while neighbours:
        work = [next(iter(neighbours))]
        reached = set()
        while work:
            key = work.pop()
            if key not in reached:
                reached.add(key)
                work.extend(neighbours.pop(key))
        tag = expansion.key("ami-dual:" + ",".join(sorted(reached)))
        components.update(dict.fromkeys(reached, tag))
    for row in rows:
        row["component"] = components[row["recording_id"]]
    counts = Counter(row["component"] for row in rows)
    if len(counts) < 2:
        raise ValueError("no speaker- and meeting-disjoint check possible")
    held = set()
    size = 0
    for label in sorted(counts)[:-1]:
        held.add(label)
        size += counts[label]
        if size * 5 >= len(rows):
            break
    for row in rows:
        row["role"] = "check" if row["component"] in held else "learn"


def counterpart(far: dict, row: dict, source: str, download: bool) -> dict:
    take = pool.ami(row)
    if (take["group"] != far["recording_id"] or take["speaker"] != far["speaker_id"]
            or take["text"] != far["reference"]):
        raise ValueError("mismatched headset speaker, meeting or transcript")
    raw = row["audio"]["bytes"]
    info = sf.info(io.BytesIO(raw))
    if info.samplerate != 16_000 or info.channels != 1 or info.frames / 16_000 != far["audio_s"]:
        raise ValueError("different headset recording duration or format")
    q.checked(Path(far["audio_path"]), far["audio_sha256"])
    wav, _ = expansion.convert(raw)
    uid = "pair-ihm-" + far["id"].rsplit("-", 1)[1]
    target = ROOT / "audio" / (uid + ".wav")
    pin = q.digest(wav)
    if target.exists() or not download:
        q.checked(target, pin)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(wav)
    return {**far, "id": uid, "corpus": "ami-ihm", "source": source, "source_id": take["key"],
            "audio_path": str(target), "audio_bytes": len(wav), "audio_sha256": pin,
            "far_id": far["id"], "far_audio": far["audio_sha256"]}


def build(sources: dict, download: bool) -> list[dict]:
    rows = anchors()
    wanted = {interval(r["source_id"]): r for r in rows}
    if len(wanted) != len(rows):
        raise ValueError("duplicate distant interval")
    hits = {}
    for name, spec in sources["files"].items():
        if not re.fullmatch(r"ihm/train-\d{5}-of-00042\.parquet", name):
            raise ValueError("not an AMI headset train shard")
        existing = expansion.SOURCE / "ami-ihm" / Path(name).name
        file = existing if existing.exists() else ROOT / "source" / Path(name).name
        if download and not file.exists():
            file.parent.mkdir(parents=True, exist_ok=True)
            pool.pinned(pool.resolve(HEADSET.repo, HEADSET.revision, name), file, spec["sha256"])
        q.checked(file, spec["sha256"])
        if file.stat().st_size != spec["bytes"]:
            raise ValueError("unexpected headset shard size")
        for i, row in enumerate(expansion.records(file)):
            key = interval(row["audio_id"])
            if key not in wanted:
                continue
            if key in hits:
                raise ValueError("ambiguous headset match")
            source = f"{HEADSET.repo}@{HEADSET.revision}:{name}#{i}"
            hits[key] = counterpart(wanted[key], row, source, download)
    if hits.keys() != wanted.keys():
        raise ValueError("unmatched distant recordings")
    pairs = [hits[key] for key in wanted]
    partition(pairs)
    data = b"".join(q.canonical(r) for r in pairs)
    if q.digest(data) != PAIRS:
        raise ValueError("changed channel pairing, split or audio")
    manifest = ROOT / "pairs.jsonl"
    if download and not manifest.exists():
        with manifest.open("xb") as stream:
            stream.write(data)
    else:
        q.checked(manifest, PAIRS)
    return pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "acquire", "verify"))
    parser.add_argument("sources", type=Path)
    args = parser.parse_args()
    if args.action == "plan":
        data = q.canonical(plan())
        if q.digest(data) != SOURCES:
            raise ValueError("unrecognized AMI source list")
        with args.sources.open("xb") as stream:
            stream.write(data)
        print(q.digest(data))
    else:
        sources = json.loads(q.checked(args.sources, SOURCES).read_bytes())
        pairs = build(sources, args.action == "acquire")
        print(Counter(r["role"] for r in pairs), PAIRS)


if __name__ == "__main__":
    main()
