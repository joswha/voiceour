"""Prepare the complete technical domain of VoiceCodeBench for literal, not CTEM, diagnosis."""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
import soundfile as sf

from voiceour_bench.datasets_prep import _audio_identity, _write_jsonl

REPO = "besimple-ai/voice-code-bench"
REVISION = "8edfa398aa5575816d940793e4e2b8c6430184da"
ROOT = Path("benchmarks/data/agentbench/vcb")
PINS = {
    "LICENSE": "a1a83db8616a54ecbf84f1fb8ea552e6e6405fc6b41ddc34bf0a5af62dcf4812",
    "metadata.jsonl": "a69c40387303ea70fe46160239266cdb64b6ad9a68ca160c7e12640b4afb74f5",
    "openai_gpt_live_transcribe_streaming.json": "5ff4c4f4ab3a355f14700e67cbba382db05df37a0db92d959ff9c3729e1bf6e9",
    "whisper_large_v3.json": "42b6cc48c9c510ba297c608a1a1915399ffff58610d05ca864cbcf6b7eb73684",
    "elevenlabs_scribe_v2.json": "ff478e269cf875b3f6f0f96ea5da04a9b77bba89d13f90baf61b38fd93c93e60",
}


def acquire(name: str, url: str, download: bool, digest: str | None = None) -> Path:
    path = ROOT / name
    if not path.exists():
        if not download:
            raise FileNotFoundError(f"missing {path}; specify --download to acquire the public test files")
        response = requests.get(url, timeout=60)
        response.raise_for_status()
        if digest and hashlib.sha256(response.content).hexdigest() != digest:
            raise ValueError(f"wrong download digest: {name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(response.content)
    elif digest and _audio_identity(path)["audio_sha256"] != digest:
        raise ValueError(f"wrong local digest: {name}")
    return path


def published(name: str, download: bool = False) -> Path:
    if name == "LICENSE":
        remote = name
    elif name == "metadata.jsonl":
        remote = f"data/{name}"
    else:
        remote = f"baselines/predictions/{name}"
    return acquire(name, f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/{remote}", download, PINS[name])


def predictions(name: str, ids: list[str]) -> tuple[dict, list[str]]:
    """Published transcripts only. Never assign local runtime or audio hashes to external runs."""
    data = json.loads(published(name).read_bytes())
    by_id = {item["audio_id"]: item["model_transcript"] for item in data["items"]}
    if len(by_id) != len(data["items"]) or len(by_id) != 300:
        raise ValueError(f"unexpected prediction coverage: {name}")
    meta = data["run_metadata"]
    return {key: meta[key] for key in ("model_id", "mode", "evaluation_date")}, [by_id[i] for i in ids]


def prepare(download: bool) -> None:
    import soxr

    for name in PINS:
        published(name, download)
    url = f"https://huggingface.co/api/datasets/{REPO}/tree/{REVISION}/data/audio"
    inventory = json.loads(acquire("files.json", url, download).read_bytes())
    hashes = {item["path"]: item["lfs"]["oid"] for item in inventory}
    items = [json.loads(line) for line in (ROOT / "metadata.jsonl").read_text().splitlines()]
    selected = [item for item in items if item["domain"] == "technical_it_dev"]
    (ROOT / "pcm").mkdir(parents=True, exist_ok=True)

    def convert(item: dict) -> dict:
        remote = "data/" + item["file_name"]
        url = f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/{remote}"
        source = acquire(item["file_name"], url, download, hashes[remote])
        samples, rate = sf.read(source, dtype="float32")
        if samples.ndim != 1:
            raise ValueError(f"not mono: {source}")
        wav = ROOT / "pcm" / source.name
        pcm = soxr.resample(samples, rate, 16_000, quality="HQ")
        sf.write(wav, pcm, 16_000, subtype="PCM_16")
        return {
            "id": item["audio_id"], "speaker_id": item["speaker"]["id"], "split": item["domain"],
            "audio_path": str(wav), "audio_s": len(pcm) / 16_000, **_audio_identity(wav),
            "reference": item["transcripts"]["canonical"], "source_sha256": hashes[remote],
            "target_terms": [e["canonical"] for e in item["entities"]],
            "target_types": [e["type"] for e in item["entities"]], "forbidden_terms": [],
        }

    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(convert, selected))
    _write_jsonl(ROOT / "technical.jsonl", rows)
    print(len(rows), "recordings;", len({r["speaker_id"] for r in rows}), "speakers;")
    print(sum(len(r["target_terms"]) for r in rows), "canonical values")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="allow downloads, including 355 MiB of test audio")
    prepare(parser.parse_args().download)
