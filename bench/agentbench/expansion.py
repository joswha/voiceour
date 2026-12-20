"""Reproduce W11's additional train-only speech from W5 source pins. No test audio or ASR.

From the repository root, run `expansion.py plan MASK` on the W5–W10 data. Move only that
hash inventory to the storage host. There, `expansion.py acquire MASK` fetches the complete
selected train shards; `expansion.py build MASK` and `expansion.py verify MASK` are offline.
Verify repeats the selection and conversion from the originals and checks every stored WAV.
The selection guard is the one from before this expansion, not a qualification exclusion list.
"""

import argparse
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

import beam
import numpy as np
import pool
import pyarrow.parquet as pq
import qualification as q
import score
import soundfile as sf

ROOT = Path("benchmarks/data/agentbench/w11/expansion")
SOURCE = ROOT / "source"
PROVENANCE = "e60e0f5f6b87ce63d3d9ca987080f5cfab489a0d1c680db62a7495cf5e9a830f"
MASK = "8dff01ec88224951e55febc1336f3ab9c93f81422e1b91e5be52be1c51c1c4e3"
MANIFEST = "d2c2d8ea729d9e01c0c87964dfad514c25ced9f79a0f255717d95c2b98ad772c"
SHARDS = {"ami-ihm": 6, "ami-sdm": 6, "peoples": 8, "voxpopuli": 2}
LIMIT = 5000


def key(text: str) -> str:
    return q.digest(text.encode())


def plan() -> dict:
    provenance = json.loads(q.checked(pool.ROOT / "provenance.json", PROVENANCE).read_bytes())
    pins = provenance["files"]
    sources = {}
    for corpus, count in SHARDS.items():
        hub = pool.HUB[corpus]
        prefix = f"{hub.repo}@{hub.revision}:{hub.prefix}"
        files = [name for name in pins if name.startswith(prefix) and "row_groups" in pins[name]]
        for name in sorted(files, key=lambda x: key("w11-shards:" + x))[:count]:
            sources[name] = {"corpus": corpus, "bytes": pins[name]["bytes"], "sha256": pins[name]["sha256"]}
    previous = pool.pooled()
    index = q.exclusions(Path("benchmarks/data"), before_expansion=True)
    runs = beam.guards(beam.evaluation_texts())
    return {
        "sources": sources,
        "licences": {k: v for k, v in provenance["licences"].items() if k in ("ami", "peoples", "voxpopuli")},
        "word_runs": {str(n): sorted(key(" ".join(t)) for t in values) for n, values in runs.items()},
        "seen_segments": sorted({key(r["source_id"]) for r in previous}),
        "seen_long": sorted({key(r["recording_id"]) for r in previous if r["long"]}),
        "held": sorted(set(index["screen"]["speaker"] + index["screen"]["recording"])),
        "prompts": sorted({p for role in index.values() for p in role["prompt"]}),
        "audio": sorted({h for role in index.values() for h in role["audio"]}),
    }


def files(mask: dict, download: bool):
    """Only a pinned train partition of the named provider, with the original content hashes."""
    for source, spec in mask["sources"].items():
        corpus = spec["corpus"]
        hub = pool.HUB[corpus]
        repo, name = source.split(":")
        if (repo != f"{hub.repo}@{hub.revision}" or not name.startswith(hub.prefix)
                or set(pool.PARTITION.findall(source)) != {"train"}):
            raise ValueError(f"not a training source: {source}")
        path = SOURCE / corpus / Path(name).name
        if download:
            pool.pinned(pool.resolve(hub.repo, hub.revision, name), path, spec["sha256"])
        else:
            q.checked(path, spec["sha256"])
        if path.stat().st_size != spec["bytes"]:
            raise ValueError(f"unexpected size: {source}")
        yield source, corpus, path


def rejection(take: dict, apart: set, previous: set, prompts: set, runs: dict) -> str | None:
    text = take["text"]
    if not text or len(text.split()) < 4:
        return "short_prompt"
    if any(key(x) in apart for x in (take["speaker"], take["group"]) if x):
        return "held_or_long_group"
    if key(take["key"]) in previous:
        return "prior_clip"
    if q.prompt(text.encode()) in prompts:
        return "known_prompt"
    tokens = beam.words(text)
    if any(key(" ".join(tokens[i:i + n])) in held for n, held in runs.items() for i in range(len(tokens) - n + 1)):
        return "disallowed_word_run"
    return None


def records(path: Path, columns=None):
    for batch in pq.ParquetFile(path).iter_batches(64, columns=columns, use_threads=False):
        yield from batch.to_pylist()


def catalog(mask: dict, table: Path) -> tuple[dict, dict]:
    apart = set(mask["held"]) | set(mask["seen_long"])
    vox = pool.speeches(table)
    apart.update(key(x) for split in ("dev", "test") for r in vox[split] for x in (r["speaker"], r["group"]) if x)
    prompts = set(mask["prompts"]) | {q.EMPTY_PROMPT}
    previous = set(mask["seen_segments"])
    runs = {int(n): set(v) for n, v in mask["word_runs"].items()}
    candidates, stats = defaultdict(list), {}
    for name, corpus, path in files(mask, False):
        tally = Counter()
        for index, row in enumerate(records(path)):
            tally["total"] += 1
            take = pool.HUB[corpus].take(row)
            if reason := rejection(take, apart, previous, prompts, runs):
                tally[reason] += 1
                continue
            info = sf.info(io.BytesIO(row["audio"]["bytes"]))
            if info.samplerate != pool.RATE or info.channels != 1:
                raise ValueError(f"unexpected audio format: {name}#{index}")
            if not 2 <= info.duration <= 20:
                tally["duration"] += 1
                continue
            candidates[corpus].append({**take, "origin": f"{name}#{index}", "index": index, "file": path,
                                       "corpus": corpus})
            tally["candidate"] += 1
        stats[name] = tally
    return candidates, stats


def choose(candidates: dict, rejected: Counter) -> dict:
    """Balance first, then de-duplicate across sources, including other microphones of one utterance."""
    segments, prompts, pending = set(), set(), defaultdict(dict)
    for name in SHARDS:
        rows = candidates[name]
        accepted = 0
        for take in pool.balanced(rows, len(rows)):
            prompt = q.prompt(take["text"].encode())
            if take["key"] in segments or prompt in prompts:
                rejected["duplicated_source_or_prompt"] += 1
                continue
            prompts.add(prompt)
            segments.add(take["key"])
            pending[take["file"]][take["index"]] = take
            accepted += 1
            if accepted == LIMIT:
                break
    return pending


def convert(raw: bytes) -> tuple[bytes, float]:
    samples, hz = sf.read(io.BytesIO(raw))
    wav = io.BytesIO()
    sf.write(wav, np.clip(samples, -1.0, 32767 / 32768), hz, subtype="PCM_16", format="WAV")
    return wav.getvalue(), len(samples) / hz


def materialize(pending: dict, blocked: set, rejected: Counter, verify: bool) -> list[dict]:
    rows = []
    for path, takes in pending.items():
        for i, record in enumerate(records(path, ["audio"])):
            if i not in takes:
                continue
            r = takes[i]
            wav, duration = convert(record["audio"]["bytes"])
            sha = q.digest(wav)
            if sha in blocked:
                rejected["known_audio"] += 1
                continue
            blocked.add(sha)
            corpus = r["corpus"]
            uid = f"exp-{corpus}-{key(r['origin'])[:16]}"
            file = ROOT / "audio" / corpus / (uid + ".wav")
            if verify or file.exists():
                q.checked(file, sha)
            else:
                file.parent.mkdir(parents=True, exist_ok=True)
                with file.open("xb") as stream:
                    stream.write(wav)
            rows.append({
                "id": uid, "corpus": corpus, "long": False, "split": "train", "audio_s": duration,
                "audio_bytes": len(wav), "audio_sha256": sha, "audio_path": str(file), "source": r["origin"],
                "source_id": r["key"], "reference": r["text"], "recording_id": r["group"],
                "licence": pool.NOTICES[corpus.partition("-")[0]][0],
                **({"speaker_id": r["speaker"]} if r["speaker"] else {}),
            })
    score.validate_manifest(rows)
    return sorted(rows, key=lambda row: row["id"])


def build(mask: dict, table: Path, verify: bool) -> dict:
    candidates, stats = catalog(mask, table)
    rejected = Counter()
    selected = choose(candidates, rejected)
    rows = materialize(selected, set(mask["audio"]), rejected, verify)
    content = b"".join(q.canonical(r) for r in rows)
    if q.digest(content) != MANIFEST:
        raise ValueError("different train selection, labels or PCM")
    path = ROOT / "train.jsonl"
    report = {
        "rows": pool.summary(rows), "shards": stats, "rejected": rejected, "manifest_sha256": MANIFEST,
        "mask_sha256": MASK, "train_shards": len(stats),
        "train_bytes": sum(s["bytes"] for s in mask["sources"].values()),
        "sources": mask["sources"], "licences": mask["licences"], "voxpopuli_table_sha256": pool.VOX_TABLE_SHA256,
        "changes": "Additional 2–20 s train segments from the listed sources. No concatenation. "
                   "Decoded mono PCM16 WAV, unchanged provider transcripts.",
    }
    for dest, data in ((path, content), (ROOT / "provenance.json", q.canonical(report))):
        if verify or dest.exists():
            q.checked(dest, q.digest(data))
        else:
            with dest.open("xb") as stream:
                stream.write(data)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "acquire", "build", "verify"))
    parser.add_argument("mask", type=Path)
    args = parser.parse_args()
    if args.action == "plan":
        data = q.canonical(plan())
        if q.digest(data) != MASK:
            raise ValueError("different W11 source inventory or exclusions")
        with args.mask.open("xb") as stream:
            stream.write(data)
        print("mask", MASK)
        return
    mask = json.loads(q.checked(args.mask, MASK).read_bytes())
    table = SOURCE / "voxpopuli-sessions/asr_en.tsv.gz"
    if args.action == "acquire":
        pool.pinned(f"{pool.VOX}/annotations/asr/asr_en.tsv.gz", table, pool.VOX_TABLE_SHA256)
        for _, name, path in files(mask, True):
            print("verified", name, path.name, flush=True)
    else:
        result = build(mask, q.checked(table, pool.VOX_TABLE_SHA256), args.action == "verify")
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
