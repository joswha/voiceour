#!/usr/bin/env python3
"""Build the AgentBench real-speaker technical pilot from the public danielrosehill/Tech-Sentences dataset.

    uv --no-config run --project bench python bench/agentbench/tech.py

Run from the repository root. Downloads the pinned metadata index, then only the chosen takes' byte ranges inside the
pinned revision's parquet shards, and writes PCM16 mono 16 kHz WAVs, train.jsonl, dev.jsonl and provenance.json under
benchmarks/data/agentbench/tech/. It reads no recognition output and runs no recognizer.

Dev takes come from the provider's test split, train takes from its train split. A dev term family is absent from
every provider-train text and label; train takes come from other recording sessions, and no train label occurs in a
dev reference. Within each split, seeded SHA-256 order alternates prompt genres and keeps at most one take per term
family. A different selection or audio fails against the pinned manifest digests and writes no manifest.
"""

import argparse
import functools
import hashlib
import json
import re
import urllib.request
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import score
import soundfile as sf
from score import term_matches

from voiceour_bench.datasets_prep import _audio_identity

REPO = "danielrosehill/Tech-Sentences"
REVISION = "b18245e5b815294c168264a52b89f430fdc38e4c"
SOURCE_URL = f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/"
SOURCE_SHA256 = {
    "README.md": "3ea57325b8b633cb886c52339fcf9d6afcf75eba65626945bebd80f0415e7a11",  # the card: licence record
    "meta/test.jsonl": "d2128205f33d1777367bac1bafd6ed4a24f2fd2a329fcc19e5963fbf8e9c29da",
    "meta/train.jsonl": "fcfa217349af6046df5e4793a70abf99dfda59061cfcaa0d6c5d797cb7ad8c5a",
}
ROOT = Path("benchmarks/data/agentbench/tech")
SPLITS = {"dev": ("test", 96), "train": ("train", 256)}  # pilot split: (provider split, rows)
MANIFEST_SHA256 = {
    "dev": "91915a40ba9948e1a97a7c401c5d97b6ba4e70663f94b70ee2194ef2364d1cc0",
    "train": "dc765578594ecb3f5e00626d4b6bdcee55aebc4e5ee7c801d260fd5711f6fc81",
}
SEED = "voiceour-agentbench-tech-v1"
MIN_S, MAX_S = 2.0, 15.0
RATE = 16_000
TAP_BITS = 20
ALNUM = re.compile(r"[0-9A-Za-z]+")
# Prompt sources whose sentence text the master card licenses with the dataset. Third-party text (mined:, book:,
# enron:, tatoeba:), the MIT tech-sentences-for-asr-training text and unresolved reuse (reused:, asr-bank:) stay out.
CC_BY_SOURCES = ("on-demand", "generated:", "handwritten:")
EXCLUDED_CATEGORIES = {"long", "medical", "personal", "story"}
TRANSCRIPT_FLAGS = (
    "text_before_normalization",
    "edited",
    "written_form_uncertain",
    "variant_spelling",
    "variant_groups",
    "pronunciation",
    "noise_flags",
    "conditions",
)
VOCABULARY = Path("bench/autoresearch/repair.vocabulary.json")
ORDINARY_SHA256 = "77d73723bd06ae5b848d8c7fc66347fb4347719a74fa35e531a0ff1c8e3e7ea9"
ATTRIBUTION = (
    "Tech Sentences (https://huggingface.co/datasets/danielrosehill/Tech-Sentences, DOI 10.57967/hf/11380) by Daniel "
    "Rosehill, CC BY 4.0, a split-out of danielrosehill/Read-Aloud-Voice-Sentences. Every take is Daniel Rosehill's "
    "voice; the sentence text was written for the dataset (prompt sources on-demand, generated:, handwritten:). "
    "Changes: selected takes decoded, low-passed and decimated to 16 kHz mono PCM16; target terms filtered."
)


@functools.cache
def ordinary_words() -> frozenset[str]:
    words = json.loads(VOCABULARY.read_bytes())["ordinary_words"]
    if hashlib.sha256(("\n".join(words) + "\n").encode()).hexdigest() != ORDINARY_SHA256:
        raise ValueError(f"{VOCABULARY} no longer holds the pinned /usr/share/dict/words snapshot")
    return frozenset(words)


def sha256(path: Path) -> str:
    return _audio_identity(path)["audio_sha256"]


def fetch(url: str, path: Path, offset: int | None = None, length: int | None = None) -> None:
    request = urllib.request.Request(url)
    if offset is not None:
        request.add_header("Range", f"bytes={offset}-{offset + length - 1}")
    with urllib.request.urlopen(request, timeout=60) as response:
        if offset is not None and response.status != 206:
            raise ValueError(f"{url}: range request answered with HTTP {response.status}")
        data = response.read()
    if offset is not None and len(data) != length:
        raise ValueError(f"{url}: wanted {length} bytes at {offset}, got {len(data)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    part.replace(path)


def pinned(name: str) -> bytes:
    path = ROOT / "source" / name
    if not path.exists():
        fetch(SOURCE_URL + name, path)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256[name]:
        raise ValueError(f"{path} is not {name} at revision {REVISION}")
    return data


def source_audio(take: dict) -> Path:
    path = ROOT / "source" / take["audio_path"]
    if not path.exists() or path.stat().st_size != take["audio_length"]:
        fetch(SOURCE_URL + take["shard"], path, take["audio_offset"], take["audio_length"])
    return path


def usable_terms(take: dict) -> list[str]:
    """Provider terms minus those spelled entirely in lowercase dictionary words, which test no first-use spelling."""
    words = ordinary_words()
    return [term for term in take["target_terms"] if not all(word in words for word in term.split(" "))]


def family(terms: list[str]) -> set[str]:
    """Casefolded alphanumeric runs naming each term's family: its first named run plus every non-dictionary run."""
    words, keys = ordinary_words(), set()
    for term in terms:
        parts = [part.casefold() for part in ALNUM.findall(term)]
        named = [part for part in parts if len(part) > 1 and not part.isdigit()]
        keys |= {named[0], *(part for part in named[1:] if part not in words)} if named else set(parts) or {term}
    return keys


def sentence(take: dict) -> set[str]:
    """The take's sentence id and casefolded word sequence; ids carry an underscore, word sequences never do."""
    return {take["sentence_id"], " ".join(ALNUM.findall(take["text"].casefold()))}


def mentions(text: str, term: str) -> bool:
    """Case-insensitive occurrence between alphanumeric boundaries, deliberately looser than term_matches."""
    return re.search(rf"(?<![0-9A-Za-z]){re.escape(term)}(?![0-9A-Za-z])", text, re.IGNORECASE) is not None


def genre(take: dict) -> str:
    return "target-word" if take["prompt_source"] == "on-demand" else "composed"


def exclusion(take: dict) -> str | None:
    """The first provider-side reason a take cannot be a pilot row."""
    text, terms = take["text"], take["target_terms"]
    if take["mode"] != "bank" or take.get("capture_mode") not in ("stt", None):
        return "capture protocol"
    if not (take.get("prompt_source") or "").startswith(CC_BY_SOURCES):
        return "text licence"
    if EXCLUDED_CATEGORIES.intersection(take["categories"]):
        return "category"
    if not MIN_S <= take["duration_s"] <= MAX_S:
        return "duration"
    if take.get("clipped") is not False:
        return "clipped or unmeasured"
    if (
        text != " ".join(text.split())
        or take.get("spoken_text") not in (None, text)
        or take.get("transcript_status") != "script"
        or any(take.get(flag) for flag in TRANSCRIPT_FLAGS)
    ):
        return "transcript flags"
    if len(set(terms)) < len(terms) or not all(
        term and term == term.strip() and term_matches(text, term) for term in terms
    ):
        return "invalid provider term"
    if not usable_terms(take):
        return "no usable term"
    return None


def select(candidates: list[dict], size: int) -> list[dict]:
    """Alternate prompt genres in seeded SHA-256 order, keeping at most one take per term family."""
    queues = defaultdict(deque)
    for take in sorted(candidates, key=lambda take: hashlib.sha256(f"{SEED}\0{take['id']}".encode()).digest()):
        queues[genre(take)].append(take)
    chosen, claimed = [], set()
    while len(chosen) < size and any(queues.values()):
        for name in sorted(queues):
            while queues[name]:
                take = queues[name].popleft()
                keys = family(usable_terms(take))
                if claimed.isdisjoint(keys):
                    claimed |= keys
                    chosen.append(take)
                    break
            if len(chosen) == size:
                break
    if len(chosen) < size:
        raise ValueError(f"only {len(chosen)} of {size} takes satisfy the selection rules")
    return chosen


def lowpass(factor: int, taps: int = 241, beta: float = 8.6) -> np.ndarray:
    """Integer Kaiser-windowed sinc taps with unity DC gain at 2**TAP_BITS, cutting off at 7.5 kHz."""
    k = np.arange(taps) - (taps - 1) / 2
    h = np.sinc(2 * 7_500 / (RATE * factor) * k) * np.kaiser(taps, beta)
    return np.rint(h / h.sum() * (1 << TAP_BITS)).astype(np.int64)


def pcm16(samples: np.ndarray, rate: int) -> np.ndarray:
    """Convert full-scale int32 mono samples to 16 kHz PCM16 in exact integer arithmetic, low-passing first."""
    factor, remainder = divmod(rate, RATE)
    if remainder or samples.ndim != 1:
        raise ValueError(f"expected mono audio at a multiple of {RATE} Hz, got shape {samples.shape} at {rate} Hz")
    signal, shift = samples.astype(np.int64), 16
    if factor > 1:
        taps = lowpass(factor)
        signal = np.convolve(signal, taps)[len(taps) // 2 :: factor][: -(-len(samples) // factor)]
        shift += TAP_BITS
    return np.clip((signal + (1 << (shift - 1))) >> shift, -32768, 32767).astype(np.int16)


def convert(take: dict, source: Path, wav: Path) -> float:
    info = sf.info(source)
    if (info.format, info.samplerate, info.channels) != (take["audio_format"].upper(), take["sample_rate"], 1):
        raise ValueError(f"{source} does not hold the declared {take['audio_format']} take")
    audio = pcm16(*sf.read(source, dtype="int32"))
    seconds = len(audio) / RATE
    if not MIN_S <= seconds <= MAX_S:
        raise ValueError(f"{source} lasts {seconds:.3f} s, outside {MIN_S}-{MAX_S} s")
    wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(wav, audio, RATE, subtype="PCM_16")
    return seconds


def summary(takes: list[dict], rows: list[dict]) -> dict:
    terms = [term for row in rows for term in row["target_terms"]]
    seconds = [row["audio_s"] for row in rows]
    return {
        "rows": len(rows),
        "target_terms": len(terms),
        "distinct_target_terms": len(set(terms)),
        "dropped_dictionary_terms": sum(len(take["target_terms"]) for take in takes) - len(terms),
        "audio_s": {"total": round(sum(seconds), 3), "min": min(seconds), "max": max(seconds)},
        "recording_sessions": len({take.get("session_id") for take in takes}),
        **{
            field: dict(Counter(map(key, takes)).most_common())
            for field, key in (
                ("genres", genre),
                ("prompt_sources", lambda take: take["prompt_source"].split(":")[0]),
                ("devices", lambda take: take["device"]),
                ("microphones", lambda take: take["microphone"]),
                ("environments", lambda take: take["environment"]),
                ("months", lambda take: take["recorded_at"][:7]),
            )
        },
    }


def overlap(chosen: dict[str, list[dict]], manifests: dict[str, list[dict]]) -> dict:
    """Train/dev overlap of every identity the selection separates, plus what one speaker necessarily shares."""
    dev, train = chosen["dev"], chosen["train"]
    dev_terms, train_terms = ({term for row in manifests[split] for term in row["target_terms"]} for split in SPLITS)
    dev_text, train_text = ("\n".join(take["text"] for take in chosen[split]) for split in SPLITS)

    def shared(key) -> int:
        return len(set(map(key, dev)) & set(map(key, train)))

    return {
        "take_ids": shared(lambda take: take["id"]),
        "sentences": len(set().union(*map(sentence, dev)) & set().union(*map(sentence, train))),
        "recording_sessions": shared(lambda take: take.get("session_id")),
        "audio_sha256": len(set.intersection(*({row["audio_sha256"] for row in manifests[s]} for s in SPLITS))),
        "term_family_keys": len(family(sorted(dev_terms)) & family(sorted(train_terms))),
        "dev_terms_mentioned_in_train_references": sum(mentions(train_text, term) for term in dev_terms),
        "train_terms_mentioned_in_dev_references": sum(mentions(dev_text, term) for term in train_terms),
        "speakers": shared(lambda take: take["speaker_id"]),
        "devices": shared(lambda take: take["device"]),
        "microphones": shared(lambda take: take["microphone"]),
    }


def build() -> None:
    pinned("README.md")
    provider = {split: list(map(json.loads, pinned(f"meta/{split}.jsonl").splitlines())) for split in ("train", "test")}
    reasons = {split: [exclusion(take) for take in takes] for split, takes in provider.items()}
    eligible = {
        split: [take for take, reason in zip(takes, reasons[split], strict=True) if reason is None]
        for split, takes in provider.items()
    }
    seen = {
        part.casefold()
        for take in provider["train"]
        for text in (take["text"], *take["target_terms"])
        for part in ALNUM.findall(text)
    }
    train_sentences = set().union(*map(sentence, provider["train"]))
    dev_pool, dev_rejects = [], Counter()
    for take in eligible["test"]:
        if not family(usable_terms(take)).isdisjoint(seen):
            dev_rejects["term family in provider-train text or labels"] += 1
        elif not sentence(take).isdisjoint(train_sentences):
            dev_rejects["sentence in provider train"] += 1
        else:
            dev_pool.append(take)
    dev = select(dev_pool, SPLITS["dev"][1])

    dev_sessions = {take.get("session_id") for take in dev}
    dev_text = "\n".join(take["text"] for take in dev)
    test_sentences = set().union(*map(sentence, provider["test"]))
    train_pool, train_rejects = [], Counter()
    for take in eligible["train"]:
        if take.get("session_id") in dev_sessions:
            train_rejects["dev recording session"] += 1
        elif any(mentions(dev_text, term) for term in usable_terms(take)):
            train_rejects["label mentioned in a dev reference"] += 1
        elif not sentence(take).isdisjoint(test_sentences):
            train_rejects["sentence in provider test"] += 1
        else:
            train_pool.append(take)
    chosen = {"dev": dev, "train": select(train_pool, SPLITS["train"][1])}

    takes = [take for split in SPLITS for take in chosen[split]]
    with ThreadPoolExecutor(max_workers=8) as pool:
        sources = dict(zip((take["id"] for take in takes), pool.map(source_audio, takes), strict=True))
    manifests, rows = {}, {}
    for split, (provider_split, _) in SPLITS.items():
        manifests[split] = []
        for take in sorted(chosen[split], key=lambda take: take["id"]):
            source, wav = sources[take["id"]], ROOT / "audio" / split / f"{take['id']}.wav"
            row = {
                "id": f"tech-{split}-{take['id']}",
                "audio_path": str(wav),
                "audio_s": convert(take, source, wav),
                "reference": take["text"],
                "speaker_id": f"tech-sentences:{take['speaker_id']}",
                "split": split,
                "target_terms": usable_terms(take),
                "forbidden_terms": [],
                **_audio_identity(wav),
            }
            manifests[split].append(row)
            rows[row["id"]] = {
                "take_id": take["id"],
                "provider_split": provider_split,
                **{field: take.get(field) for field in ("sentence_id", "prompt_source", "categories", "session_id")},
                **{field: take[field] for field in ("recorded_at", "device", "microphone", "environment")},
                "provider_target_terms": take["target_terms"],
                "source_audio": {
                    "shard": take["shard"],
                    "offset": take["audio_offset"],
                    "length": take["audio_length"],
                    "format": take["audio_format"],
                    "sample_rate": take["sample_rate"],
                    "bit_depth": take["bit_depth"],
                    "sha256": sha256(source),
                },
            }

    for split_rows in manifests.values():
        score.validate_manifest(split_rows)
    if len({row["audio_sha256"] for split_rows in manifests.values() for row in split_rows}) != len(takes):
        raise ValueError("two pilot rows share audio bytes")
    contents = {
        split: "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in split_rows).encode()
        for split, split_rows in manifests.items()
    }
    digests = {split: hashlib.sha256(content).hexdigest() for split, content in contents.items()}
    if digests != MANIFEST_SHA256:
        raise ValueError(f"manifests would be {digests}, not the pinned pilot {MANIFEST_SHA256}")
    test_terms = {term for take in provider["test"] for term in take["target_terms"]}
    test_sessions = {take.get("session_id") for take in provider["test"]}
    provenance = {
        "source": {
            "dataset": REPO,
            "revision": REVISION,
            "doi": "10.57967/hf/11380",
            "licence": "CC-BY-4.0",
            "attribution": ATTRIBUTION,
            "speaker": "Daniel Rosehill, the dataset author: one Irish-accented male speaker, read speech",
            "source_sha256": SOURCE_SHA256,
            "ordinary_words_sha256": ORDINARY_SHA256,
        },
        "builder": {Path(path).name: sha256(Path(path)) for path in (__file__, score.__file__)},
        "selection": {"seed": SEED, "splits": SPLITS, "audio_s": [MIN_S, MAX_S], "manifest_sha256": digests},
        "counts": {
            "provider_takes": {split: len(takes) for split, takes in provider.items()},
            "provider_test_terms_also_train_labels": [
                len(test_terms & {term for take in provider["train"] for term in take["target_terms"]}),
                len(test_terms),
            ],
            "provider_test_sessions_also_train": [
                len(test_sessions & {take.get("session_id") for take in provider["train"]}),
                len(test_sessions),
            ],
            "exclusions": {split: dict(Counter(filter(None, found)).most_common()) for split, found in reasons.items()},
            "eligible": {split: len(takes) for split, takes in eligible.items()},
            "dev_pool": {"candidates": len(dev_pool), **dev_rejects},
            "train_pool": {"candidates": len(train_pool), **train_rejects},
            "fetched_audio_bytes": sum(take["audio_length"] for take in takes),
            "selected": {split: summary(chosen[split], manifests[split]) for split in SPLITS},
            "overlap": overlap(chosen, manifests),
        },
        "rows": rows,
    }
    for split, content in contents.items():
        (ROOT / f"{split}.jsonl").write_bytes(content)
        print(split, len(manifests[split]), digests[split])
    (ROOT / "provenance.json").write_text(json.dumps(provenance, ensure_ascii=False, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    build()
