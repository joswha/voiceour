"""All 300 VoiceCodeBench recordings at the leaderboard's scoring revision, split by speaker.

Design on `dev` only. Open `sealed` once per frozen candidate. The dataset is test-only: never train on it.
"""

import argparse
import hashlib
import json
import shutil
from concurrent.futures import ThreadPoolExecutor

import requests
import soundfile as sf
from native import DATA
from score import validate_manifest
from transfer import write_pinned

from voiceour_bench.datasets_prep import _audio_identity

REPO = "besimple-ai/voice-code-bench"
REVISION = "bef2824f83ef1c796f3e79731a3b0741708730df"
SOURCE = f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}"
ROOT = DATA / "vcb300"
EARLIER = DATA / "vcb/audio"  # H0 fetched the same 55 technical files by content hash.
FILES = {
    "LICENSE": "a1a83db8616a54ecbf84f1fb8ea552e6e6405fc6b41ddc34bf0a5af62dcf4812",
    "DATASET_CARD.md": "3f3a830accd0b4d699272d119b122c79bcbf834c5fc45b997bd2bd3ca238b272",
    "data/metadata.jsonl": "a69c40387303ea70fe46160239266cdb64b6ad9a68ca160c7e12640b4afb74f5",
    "files.json": "282aca86bc2ba1211365e363154924ca7006e9e17676b30810eaf10098803a89",
}
MANIFESTS = {
    "dev": "0995c3594ee1890c413408ac86ebca1b4341bedf9dfc8cdbf8fdfc7cec1208ca",
    "sealed": "8920a5b78a2d1ab5f6f782f978a983f71b36ff46de18202226f8f4708a3e440d",
}


def part(speaker_id: str) -> str:
    """About one third of the speakers, fixed before any row was read."""
    digest = hashlib.sha256(f"vcb-split-v1:{speaker_id}".encode()).digest()
    return "dev" if int.from_bytes(digest[:4], "big") % 3 == 0 else "sealed"


def sha256(path) -> str:
    return _audio_identity(path)["audio_sha256"]


def acquire(name: str, digest: str, download: bool):
    path = ROOT / name
    if path.exists():
        if sha256(path) != digest:
            raise ValueError(f"wrong local digest: {path}")
        return path
    earlier = EARLIER / path.name
    path.parent.mkdir(parents=True, exist_ok=True)
    if earlier.exists() and sha256(earlier) == digest:
        shutil.copyfile(earlier, path)
        return path
    if not download:
        raise FileNotFoundError(f"missing {path}; specify --download to acquire the public test files")
    url = f"https://huggingface.co/api/datasets/{REPO}/tree/{REVISION}/data/audio" if name == "files.json" else None
    response = requests.get(url or f"{SOURCE}/{name}", timeout=120)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != digest:
        raise ValueError(f"wrong download digest: {name}")
    path.write_bytes(response.content)
    return path


def build(download: bool) -> dict[str, list[dict]]:
    import soxr

    for name, digest in FILES.items():
        acquire(name, digest, download)
    hashes = {item["path"]: item["lfs"]["oid"] for item in json.loads((ROOT / "files.json").read_bytes())}
    items = [json.loads(line) for line in (ROOT / "data/metadata.jsonl").read_text().splitlines()]
    (ROOT / "pcm").mkdir(exist_ok=True)

    def convert(item: dict) -> dict:
        remote = "data/" + item["file_name"]
        source = acquire(remote, hashes[remote], download)
        samples, rate = sf.read(source, dtype="float32")
        if samples.ndim == 2:
            samples = samples.mean(axis=1)  # The public loaders average channels.
        wav = ROOT / "pcm" / source.name
        pcm = soxr.resample(samples, rate, 16_000, quality="HQ")
        sf.write(wav, pcm, 16_000, subtype="PCM_16")
        entities = [{k: e[k] for k in ("id", "type", "canonical", "acoustic")} for e in item["entities"]]
        return {
            "id": item["audio_id"], "speaker_id": item["speaker"]["id"], "split": item["domain"],
            "part": part(item["speaker"]["id"]), "difficulty": item["difficulty"],
            "accent": item["speaker"]["accent"], "audio_path": str(wav), "audio_s": len(pcm) / 16_000,
            **_audio_identity(wav), "source_sha256": hashes[remote],
            "reference": item["transcripts"]["canonical"], "acoustic": item["transcripts"]["acoustic"],
            "entities": entities, "target_terms": list(dict.fromkeys(e["canonical"] for e in entities)),
            "forbidden_terms": [],
        }

    with ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(convert, items))
    validate_manifest(rows)
    if len(rows) != 300 or sum(len(r["entities"]) for r in rows) != 1482:
        raise ValueError("not the complete scoring revision")
    parts = {name: [r for r in rows if r["part"] == name] for name in MANIFESTS}
    if not {r["speaker_id"] for r in parts["dev"]}.isdisjoint(r["speaker_id"] for r in parts["sealed"]):
        raise ValueError("a speaker crosses the split")
    return parts


def prepare(download: bool) -> None:
    for name, rows in build(download).items():
        write_pinned(ROOT / f"{name}.jsonl", rows, MANIFESTS[name])
        print(name, len(rows), "recordings;", len({r["speaker_id"] for r in rows}), "speakers;",
              sum(len(r["entities"]) for r in rows), "entities")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="allow downloads, including 1.96 GB of test audio")
    prepare(parser.parse_args().download)
