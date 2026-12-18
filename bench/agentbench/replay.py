"""Build the W1 general-speech replay rows and a second general regression probe. Runs no recognizer.

    uv --no-config run --project bench python bench/agentbench/replay.py

Run from the repository root. train.jsonl: 256 google/fleurs en_us train clips (CC BY 4.0) of 2-12 s, one per
sentence in seeded SHA-256 order, with the provider's cased and punctuated transcript. None shares a sentence with the
provider's validation or test split or with the December screen, or audio with the screen. general.jsonl: the screen's
own rows at ranks 5, 15, ..., 195 of each natural split, where H0 took 0, 10, ..., 190; evaluation only, audio left
in place. A different selection or audio fails against the pinned manifest digests and writes no manifest.
"""

import hashlib
import json
from pathlib import Path

import score
import soundfile as sf
from datasets import Audio, load_dataset
from huggingface_hub import hf_hub_download
from regression import FLEURS, INDICES, SCREEN

from voiceour_bench.datasets_prep import _audio_identity, _hf_cache_env, _write_dataset_audio, repo_root

ROOT = Path("benchmarks/data/agentbench/w1/replay")
REPO = "google/fleurs"
CARD_SHA256 = "688f79f2a5c731af3796e9f683eb02f9b3f09d040decd8c5625d0f37098e71c6"  # licence record: cc-by-4.0
ATTRIBUTION = (
    "FLEURS: Few-shot Learning Evaluation of Universal Representations of Speech, Conneau et al., 2022, "
    "https://arxiv.org/abs/2205.12446, from https://huggingface.co/datasets/google/fleurs under CC BY 4.0 "
    "(https://creativecommons.org/licenses/by/4.0/). Changes: en_us train clips selected and converted from "
    "float to 16-bit PCM WAV; transcripts unchanged."
)
SEED = "voiceour-agentbench-w1-replay-v1"
ROWS, MIN_S, MAX_S, RATE = 256, 2.0, 12.0, 16_000
MANIFEST_SHA256 = {
    "train": "4ee9ea094fc60d0644d83afba212247eb8d3b57f6bec50e03e2601a303b8fc5c",
    "general": "f83bf6417bb530f04bf2821099620fd6893cb648f13749abfc903d4a16221f17",
}
# Per the hf-audio/open-asr-leaderboard card at regression.REVISION and the FLEURS card. Evaluation only.
PROBE_LICENCES = {
    "ls-clean": "CC-BY-4.0", "ls-other": "CC-BY-4.0", "ami": "CC-BY-4.0", "earnings22": "CC-BY-SA-4.0",
    "gigaspeech": "Apache-2.0, with the GigaSpeech terms of usage", "spgispeech": "Kensho user agreement",
    "voxpopuli": "CC0-1.0", "common-voice": "CC0-1.0, with the Common Voice terms of usage", "fleurs": "CC-BY-4.0",
}


def sentence(take: dict) -> set:
    """What makes two takes one sentence: the provider's sentence id, its normalized text or its written text."""
    return {take["id"], take["transcription"], take["raw_transcription"]}


def choose(takes: list[dict], held: set, rows: int = ROWS) -> list[int]:
    """Source indices of `rows` takes of 2-12 s in seeded order, one per sentence and none of a held sentence."""
    seen, chosen = set(held), []
    for i in sorted(range(len(takes)), key=lambda i: hashlib.sha256(f"{SEED}:{i}".encode()).digest()):
        if MIN_S <= takes[i]["num_samples"] / RATE <= MAX_S and seen.isdisjoint(sentence(takes[i])):
            seen |= sentence(takes[i])
            chosen.append(i)
    if len(chosen) < rows:
        raise ValueError(f"{len(chosen)} eligible sentences, fewer than {rows}")
    return sorted(chosen[:rows])


def probe(screen: list[dict]) -> list[dict]:
    """The screen's rows at ranks 5, 15, ..., 195 of each natural split, unchanged; the jargon split stays out."""
    rows = []
    for label, indices in INDICES.items():
        split = [row for row in screen if row["split"] == label]
        if len(split) != 200 or [row["id"] for row in split[::10]] != [f"{label}-{i:06d}" for i in indices]:
            raise ValueError(f"{label}: every tenth row is not the H0 probe")
        rows += split[5::10]
    return rows


def build() -> None:
    source = SCREEN / "speech.manifest.jsonl"
    pins = json.loads(Path("benchmarks/results/20261212-larger-recognizer-screen.json").read_bytes())["corpus"]
    if hashlib.sha256(source.read_bytes()).hexdigest() != pins["manifest_sha256"]["speech"]:
        raise ValueError(f"{source} is not the December screen")
    screen = [json.loads(line) for line in source.read_text().splitlines()]
    general = probe(screen)
    for row in general:
        if _audio_identity(Path(row["audio_path"])) != {key: row[key] for key in ("audio_bytes", "audio_sha256")}:
            raise ValueError(f"{row['audio_path']} differs from the screen's size or sha256")
    fleurs = [row for row in screen if row["split"] == "fleurs"]
    held = {key for row in fleurs for key in (int(row["source_id"]), row["reference"], row["formatted_reference"])}
    with _hf_cache_env(repo_root()):
        card = Path(hf_hub_download(REPO, "README.md", repo_type="dataset", revision=FLEURS, token=False)).read_bytes()
        if hashlib.sha256(card).hexdigest() != CARD_SHA256:
            raise ValueError("the FLEURS card is not the pinned CC BY 4.0 licence record")
        splits = load_dataset(REPO, "en_us", revision=FLEURS, token=False)
        takes = {name: split.remove_columns("audio").to_list() for name, split in splits.items()}
        held.update(key for name in ("validation", "test") for take in takes[name] for key in sentence(take))
        audio, gender = splits["train"].cast_column("audio", Audio(decode=False)), splits["train"].features["gender"]
        train = []
        for i in choose(takes["train"], held):
            take, wav = takes["train"][i], ROOT / "audio" / f"{i:06d}.wav"
            _write_dataset_audio(audio[i]["audio"], wav)
            train.append({
                "id": f"replay-fleurs-train-{i:06d}", "split": "train", "reference": take["raw_transcription"],
                "speaker_id": "fleurs-en_us:unlabelled",  # FLEURS publishes a gender, not who speaks
                "gender": gender.int2str(take["gender"]), "target_terms": [], "forbidden_terms": [],
                "source": f"{REPO}@{FLEURS}:en_us/train#{i}", "source_id": str(take["id"]),
                "audio_path": str(wav), "audio_s": sf.info(wav).duration, **_audio_identity(wav),
            })
    digests = {row["audio_sha256"] for row in train}
    if len(digests) != ROWS or digests & {row["audio_sha256"] for row in screen}:
        raise ValueError("replay audio repeats itself or the screen")
    if not all(MIN_S <= row["audio_s"] <= MAX_S for row in train):
        raise ValueError("a replay clip's decoded length is outside the range")
    manifests = {"train": train, "general": general}
    for rows in manifests.values():
        score.validate_manifest(rows)
    contents = {name: "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows).encode()
                for name, rows in manifests.items()}
    digests = {name: hashlib.sha256(content).hexdigest() for name, content in contents.items()}
    if digests != MANIFEST_SHA256:
        raise ValueError(f"manifests would be {digests}, not the pinned {MANIFEST_SHA256}")
    provenance = {
        "train": {
            "dataset": REPO, "config": "en_us", "split": "train", "revision": FLEURS, "licence": "CC-BY-4.0",
            "attribution": ATTRIBUTION, "card_sha256": CARD_SHA256, "card": "fleurs-card.md",
            "selection": {"seed": SEED, "rows": ROWS, "audio_s": [MIN_S, MAX_S], "held_sentence_keys": len(held)},
        },
        "general": {
            "source": str(source), "source_sha256": pins["manifest_sha256"]["speech"], "use": "evaluation only",
            "ranks": "5, 15, ..., 195 of each natural split", "licences": PROBE_LICENCES,
        },
        "manifest_sha256": digests,
    }
    (ROOT / "fleurs-card.md").write_bytes(card)
    (ROOT / "provenance.json").write_text(json.dumps(provenance, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    for name, content in contents.items():
        (ROOT / f"{name}.jsonl").write_bytes(content)
        print(name, len(manifests[name]), digests[name])


if __name__ == "__main__":
    build()
