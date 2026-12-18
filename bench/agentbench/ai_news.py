#!/usr/bin/env python3
"""Rehydrate the public AI-Terms news clips as an evaluation-only first-use manifest. Runs no recognizer.

    uv --no-config run --project bench python bench/agentbench/ai_news.py

Run from the repository root. Downloads the pinned card and the one audio parquet of Trelis/ai-terms-public (CC BY
4.0, read by Ronan McGovern) and writes every row's embedded 16 kHz mono PCM16 WAV byte for byte, eval.jsonl and
provenance.json under benchmarks/data/agentbench/w2/news/.

Nothing is selected and no other data is read: all 12 clips stay whole, in provider order, with every annotation
category. A row's targets are its distinct annotated surfaces in annotation order, each beside its category. An
annotation is left out, and counted, when its offsets do not spell its text in the reference or when
score.term_matches does not find the surface as a whole token there; a surface annotated again in the same row
stays one target and counts as a repeat. A different parquet, labelling or audio fails against the pins and writes
no manifest.
"""

import argparse
import hashlib
import io
import json
import statistics
from collections import Counter, defaultdict
from itertools import pairwise
from pathlib import Path

import pyarrow.parquet as pq
import score
import soundfile as sf
import tech

from voiceour_bench.datasets_prep import _audio_identity

REPO = "Trelis/ai-terms-public"
REVISION = "915efc056342fe4566e07b88b909b17acb9bb479"
SOURCE_URL = f"https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/"
CARD, PARQUET = "README.md", "data/test-00000-of-00001.parquet"
SOURCE_SHA256 = {
    CARD: "3e196c925af7ca2bccc6e0ee7d85cdf0b53013b208e506d61cdad522012f7c02",  # the card: licence record
    PARQUET: "fa0cc5c03e4772afb7a92478fbf36d270ca199c66753030a48f2a36afad9bd1a",
}
ROOT = Path("benchmarks/data/agentbench/w2/news")
MANIFEST_SHA256 = "e333c8aa65b585b8e77e1b31efc1a4a98938bd4c7d0a72f1df5d23f81cf2623f"
RATE = 16_000
CATEGORIES = ("companies", "models", "products", "benchmarks", "people", "technical")  # the card's six
LEFT_OUT = ("offsets do not spell the text", "not a whole token", "repeated in the row")
SPEAKER = "ai-terms:ronan-mcgovern"
ATTRIBUTION = (
    "AI-Terms (Public) (https://huggingface.co/datasets/Trelis/ai-terms-public) by Ronan McGovern, Trelis Research, "
    "2026, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Every clip is Ronan McGovern's voice. Per the "
    "card, the topics come from smol.ai news (https://news.smol.ai, with thanks to Swyx) and the scripts were "
    "synthetically rewritten. Changes: none to audio or transcripts; each embedded 16 kHz mono PCM16 WAV is written "
    "out byte for byte, and the entity annotations become per-clip target terms, a repeated surface once."
)


def pinned(name: str) -> bytes:
    path = ROOT / "source" / name
    if not path.exists():
        tech.fetch(SOURCE_URL + name, path)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256[name]:
        raise ValueError(f"{path} is not {name} at revision {REVISION}")
    return data


def labels(reference: str, entities: list[dict]) -> tuple[dict[str, str], Counter]:
    """A row's distinct verified surfaces with their category, in annotation order, and why the rest were left out."""
    kept, left_out = {}, Counter()
    for entity in entities:
        surface = entity["text"]
        if reference[entity["char_start"] : entity["char_end"]] != surface:
            left_out[LEFT_OUT[0]] += 1
        elif not score.term_matches(reference, surface):
            left_out[LEFT_OUT[1]] += 1
        elif surface in kept:
            left_out[LEFT_OUT[2]] += 1
        else:
            kept[surface] = entity["category"]
    return kept, left_out


def overlapping(entities: list[dict]) -> int:
    """How many annotations start inside the span of the annotation before them."""
    spans = sorted((entity["char_start"], entity["char_end"]) for entity in entities)
    return sum(later[0] < earlier[1] for earlier, later in pairwise(spans))


def clock(stamp: str) -> float:
    hours, minutes, seconds = stamp.split(":")
    return 3600 * int(hours) + 60 * int(minutes) + float(seconds)


def recordings(takes: list[dict]) -> list[int]:
    """Each row's source recording, inferred: the provider's segment clock starts over with a new recording."""
    index, previous_end, found = 0, 0.0, []
    for take in takes:
        index += clock(take["start_time"]) < previous_end
        previous_end = clock(take["end_time"])
        found.append(index)
    return found


def dictionary(term: str) -> bool:
    """Spelled entirely in lowercase dictionary words: what tech.py drops from its pilots and this slice keeps."""
    return not tech.usable_terms({"target_terms": [term]})


def tally(terms: list[str]) -> dict[str, int]:
    return {
        "targets": len(terms),
        "distinct_targets": len(set(terms)),
        "lowercase_targets": sum(map(str.islower, terms)),
        "dictionary_word_targets": sum(map(dictionary, terms)),
    }


def build() -> None:
    pinned(CARD)
    takes = pq.read_table(io.BytesIO(pinned(PARQUET))).to_pylist()
    manifest, rows, annotations, left_out, nested = [], {}, Counter(), Counter(), 0
    for index, (take, recording) in enumerate(zip(takes, recordings(takes), strict=True)):
        data, reference, entities = take["audio"]["bytes"], take["text"], json.loads(take["entities"])
        info = sf.info(io.BytesIO(data))
        plain = (info.format, info.subtype, info.samplerate, info.channels) == ("WAV", "PCM_16", RATE, 1)
        if not plain or len(data) != 44 + 2 * info.frames:
            raise ValueError(f"row {index} does not embed a plain 16 kHz mono PCM16 WAV")
        seconds = info.frames / RATE
        if abs(seconds - take["speech_duration"]) >= 0.001:
            raise ValueError(f"row {index} holds {seconds:.3f} s, not the provider's {take['speech_duration']:.3f} s")
        kept, dropped = labels(reference, entities)
        wav = ROOT / "audio" / f"{index:02d}.wav"
        wav.parent.mkdir(parents=True, exist_ok=True)
        wav.write_bytes(data)
        row = {
            "id": f"news-{index:02d}",
            "audio_path": str(wav),
            "audio_s": seconds,
            "reference": reference,
            "speaker_id": SPEAKER,
            "split": "eval",
            "target_terms": list(kept),
            "target_categories": list(kept.values()),
            "categories": [category for category in CATEGORIES if category in kept.values()],
            "forbidden_terms": [],
            **_audio_identity(wav),
        }
        manifest.append(row)
        annotations.update(entity["category"] for entity in entities)
        left_out.update(dropped)
        nested += overlapping(entities)
        rows[row["id"]] = {
            "provider_row": index,
            "provider_segment": {field: take[field] for field in ("start_time", "end_time", "speech_duration")},
            "language": take["language"],
            "inferred_recording": recording,
            "annotations": len(entities),
            "left_out": dict(dropped),
            "dictionary_word_targets": list(filter(dictionary, kept)),
        }

    score.validate_manifest(manifest)
    if len({row["audio_sha256"] for row in manifest}) != len(manifest):
        raise ValueError("two rows share audio bytes")
    content = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in manifest).encode()
    digest = hashlib.sha256(content).hexdigest()
    if digest != MANIFEST_SHA256:
        raise ValueError(f"manifest would be {digest}, not the pinned {MANIFEST_SHA256}")

    terms, lengths = [term for row in manifest for term in row["target_terms"]], [row["audio_s"] for row in manifest]
    spellings, by_category = defaultdict(set), defaultdict(list)
    for row in manifest:
        for term, category in zip(row["target_terms"], row["target_categories"], strict=True):
            spellings[term.casefold()].add(term)
            by_category[category].append(term)
    provenance = {
        "source": {
            "dataset": REPO,
            "revision": REVISION,
            "provider_split": "test",
            "licence": "CC-BY-4.0",
            "attribution": ATTRIBUTION,
            "speaker": "Ronan McGovern, the dataset author: one Irish-accented speaker reading scripted AI news",
            "use": "evaluation only",
            "card": str(ROOT / "source" / CARD),
            "source_sha256": SOURCE_SHA256,
        },
        "builder": {Path(path).name: tech.sha256(Path(path)) for path in (__file__, tech.__file__, score.__file__)},
        "selection": {"rule": "every row, whole, in provider order; every category", "manifest_sha256": digest},
        "counts": {
            "provider_rows": len(takes),
            "rows": len(manifest),
            "inferred_recordings": len({row["inferred_recording"] for row in rows.values()}),
            "annotations": sum(annotations.values()),
            "left_out": {reason: left_out[reason] for reason in LEFT_OUT},
            "overlapping_annotations": nested,
            "target_terms": len(terms),
            "distinct_target_terms": len(set(terms)),
            "terms_in_several_rows": sum(count > 1 for count in Counter(terms).values()),
            "case_variants": sorted(sorted(group) for group in spellings.values() if len(group) > 1),
            "categories": {
                category: {"annotations": annotations[category], **tally(by_category[category])}
                for category in dict.fromkeys((*CATEGORIES, *annotations))
            },
            "reference_words": sum(len(row["reference"].split()) for row in manifest),
            "audio_bytes": sum(row["audio_bytes"] for row in manifest),
            "audio_s": {
                "total": round(sum(lengths), 3),
                "min": min(lengths),
                "median": statistics.median(lengths),
                "max": max(lengths),
                f"rows_over_{tech.MAX_S:g}_s": sum(length > tech.MAX_S for length in lengths),
            },
        },
        "rows": rows,
    }
    (ROOT / "eval.jsonl").write_bytes(content)
    (ROOT / "provenance.json").write_text(json.dumps(provenance, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print("eval", len(manifest), digest)
    print(json.dumps({key: value for key, value in provenance["counts"].items() if key != "case_variants"}))


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    build()
