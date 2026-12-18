#!/usr/bin/env python3
"""Build a broader Tech Sentences training set and a fresh pilot, both apart from the frozen H0 sample.

    uv --no-config run --project bench python bench/agentbench/fresh.py

Run from the repository root after tech.py and agent_requests.py. Reuses tech.py's pinned revision, eligibility,
range downloads, conversion and attribution, and writes WAVs, eval.jsonl, train.jsonl and provenance.json under
benchmarks/data/agentbench/w1/fresh/. It reads no recognition output and runs no recognizer.

Eval takes come from the provider's test split, outside every H0 recording session and sentence; no eval term or
term-family key occurs in an H0 reference or label. Train takes come from the provider's train split, outside every
H0 and eval sentence and outside the recording sessions of H0 dev, H0 requests and the eval; no held-out term or
family key occurs in a train reference or label, and no train label in a held-out reference. Seeded SHA-256 order
keeps one eval take per term family; train takes families new to H0 train first, then backfills in the same order.
An actual cross-over, or a selection or audio other than the pinned manifests, writes no manifest.
"""

import argparse
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import agent_requests
import score
import tech

from voiceour_bench.datasets_prep import _audio_identity
from voiceour_bench.report import read_jsonl

ROOT = Path("benchmarks/data/agentbench/w1/fresh")
SEED = "voiceour-fresh-v1"
SPLITS = {"eval": ("test", 128), "train": ("train", 1024)}  # fresh split: (provider split, rows aimed for)
H0 = {"train": "tech-train-", "dev": "tech-dev-", "requests": "request-"}  # frozen cohort: manifest id prefix
H0_SHA256 = {**tech.MANIFEST_SHA256, "requests": agent_requests.MANIFEST_SHA256}
MANIFEST_SHA256 = {
    "eval": "2d79c1c7115a73c05e7ed8d29d08bb5ff90427b3730484a1f9c056ae661b6168",
    "train": "1ce5f7ada97b2c9a8bf6e412cbf8073621be37445852787173e3ab8ee1fa36a3",
}


def source_audio(take: dict) -> Path:
    """tech.source_audio, cached beside this slice's manifests."""
    path = ROOT / "source" / take["audio_path"]
    if not path.exists() or path.stat().st_size != take["audio_length"]:
        tech.fetch(tech.SOURCE_URL + take["shard"], path, take["audio_offset"], take["audio_length"])
    return path


def terms(takes: Iterable[dict]) -> list[str]:
    return sorted({term for take in takes for term in tech.usable_terms(take)})


def labelled(take: dict) -> str:
    """The take's reference and every provider label, one per line."""
    return "\n".join((take["text"], *take["target_terms"]))


def matcher(takes: Iterable[dict]) -> re.Pattern:
    """One pattern for every usable term and term-family key of the takes, bounded the way tech.mentions bounds."""
    needles = "|".join(sorted(map(re.escape, {*(found := terms(takes)), *tech.family(found)})))
    return re.compile(rf"(?<![0-9A-Za-z])(?:{needles})(?![0-9A-Za-z])", re.IGNORECASE)


def eligible(takes: list[dict], sessions: set, sentences: set[str], rejects: Counter) -> Iterator[dict]:
    """Takes tech.py accepts that have a recording session, sharing neither a session nor a sentence given."""
    for take in takes:
        if reason := tech.exclusion(take):
            rejects[reason] += 1
        elif not take.get("session_id") or take["session_id"] in sessions:
            rejects["recording session unknown or kept apart"] += 1
        elif not tech.sentence(take).isdisjoint(sentences):
            rejects["sentence kept apart"] += 1
        else:
            yield take


def select(candidates: list[dict], size: int, claimed: Iterable[str] = (), backfill: bool = False) -> list[dict]:
    """Seeded SHA-256 order: one take per unclaimed term family first, then, as backfill only, the takes passed over."""
    claimed, first, rest = set(claimed), [], []
    for take in sorted(candidates, key=lambda take: hashlib.sha256(f"{SEED}\0{take['id']}".encode()).digest()):
        keys = tech.family(tech.usable_terms(take))
        if claimed.isdisjoint(keys):
            claimed |= keys
            first.append(take)
        else:
            rest.append(take)
    return (first + rest * backfill)[:size]


def shared(left: list[dict], right: list[dict]) -> dict[str, int]:
    """How many take ids, sentences and recording sessions two groups of takes have in common."""
    keys = {
        "take_ids": lambda take: {take["id"]},
        "sentences": tech.sentence,
        "recording_sessions": lambda take: {take.get("session_id")},
    }
    return {name: len(set().union(*map(key, left)) & set().union(*map(key, right))) for name, key in keys.items()}


def naming(takes: list[dict], others: list[dict]) -> int:
    """How many takes carry, in their reference or provider labels, a usable term or family key of the others."""
    found = matcher(others)
    return sum(1 for take in takes if found.search(labelled(take)))


def build() -> None:
    provider = {
        split: list(map(json.loads, tech.pinned(f"meta/{split}.jsonl").splitlines())) for split in ("train", "test")
    }
    by_id = {take["id"]: take for takes in provider.values() for take in takes}
    h0_rows = {}
    for cohort in H0:
        path = tech.ROOT / f"{cohort}.jsonl"
        if tech.sha256(path) != H0_SHA256[cohort]:
            raise ValueError(f"different H0 sample: {path}")
        h0_rows[cohort] = read_jsonl(path)
    h0 = {cohort: [by_id[row["id"].removeprefix(H0[cohort])] for row in rows] for cohort, rows in h0_rows.items()}
    frozen = [take for takes in h0.values() for take in takes]

    pools, rejects = {split: [] for split in SPLITS}, {split: Counter() for split in SPLITS}
    frozen_text, sentences = "\n".join(map(labelled, frozen)), set().union(*map(tech.sentence, frozen))
    for take in eligible(provider["test"], {take.get("session_id") for take in frozen}, sentences, rejects["eval"]):
        if matcher([take]).search(frozen_text):
            rejects["eval"]["term or family key in an H0 reference or label"] += 1
        else:
            pools["eval"].append(take)
    claimed = {"eval": set(), "train": tech.family(terms(h0["train"]))}
    chosen = {"eval": select(pools["eval"], SPLITS["eval"][1])}

    held = [*h0["dev"], *h0["requests"], *chosen["eval"]]
    held_terms, held_text = matcher(held), "\n".join(take["text"] for take in held)
    sentences |= set().union(*map(tech.sentence, chosen["eval"]))
    for take in eligible(provider["train"], {take["session_id"] for take in held}, sentences, rejects["train"]):
        if held_terms.search(labelled(take)):
            rejects["train"]["held-out term or family key in the reference or labels"] += 1
        elif any(tech.mentions(held_text, term) for term in tech.usable_terms(take)):
            rejects["train"]["label mentioned in a held-out reference"] += 1
        else:
            pools["train"].append(take)
    chosen["train"] = select(pools["train"], SPLITS["train"][1], claimed["train"], backfill=True)

    takes = [take for split in SPLITS for take in chosen[split]]
    with ThreadPoolExecutor(max_workers=8) as executor:
        sources = dict(zip((take["id"] for take in takes), executor.map(source_audio, takes), strict=True))
    manifests, rows = {}, {}
    for split, (provider_split, _) in SPLITS.items():
        manifests[split] = []
        for take in sorted(chosen[split], key=lambda take: take["id"]):
            source, wav = sources[take["id"]], ROOT / "audio" / split / f"{take['id']}.wav"
            row = {
                "id": f"fresh-{split}-{take['id']}",
                "audio_path": str(wav),
                "audio_s": tech.convert(take, source, wav),
                "reference": take["text"],
                "speaker_id": f"tech-sentences:{take['speaker_id']}",
                "session_id": take["session_id"],
                "sentence_id": take["sentence_id"],
                "split": split,
                "target_terms": tech.usable_terms(take),
                "forbidden_terms": [],
                **_audio_identity(wav),
            }
            manifests[split].append(row)
            rows[row["id"]] = {
                "take_id": take["id"],
                "provider_split": provider_split,
                **{field: take.get(field) for field in ("prompt_source", "categories", "recorded_at", "device")},
                "source_audio": {field: take[field] for field in ("shard", "audio_offset", "audio_length")},
                "source_sha256": tech.sha256(source),
            }
        score.validate_manifest(manifests[split])

    audio = [row["audio_sha256"] for group in (*h0_rows.values(), *manifests.values()) for row in group]
    h0_train = shared(chosen["train"], h0["train"])
    permitted = {"train_sessions_also_h0_train": h0_train.pop("recording_sessions")}
    crossover = {
        "eval_vs_h0": {**shared(chosen["eval"], frozen), "h0_takes_naming_eval_terms": naming(frozen, chosen["eval"])},
        "train_vs_held_out": {
            **shared(chosen["train"], held),
            "train_takes_naming_held_out_terms": naming(chosen["train"], held),
            "train_labels_in_held_out_text": sum(tech.mentions(held_text, term) for term in terms(chosen["train"])),
        },
        "train_vs_h0_train": h0_train,
        "audio": {"repeated_sha256": len(audio) - len(set(audio))},
    }
    if any(count for check in crossover.values() for count in check.values()):
        raise ValueError(f"cross-over between partitions: {crossover}")
    contents = {
        split: "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in split_rows).encode()
        for split, split_rows in manifests.items()
    }
    digests = {split: hashlib.sha256(content).hexdigest() for split, content in contents.items()}
    if digests != MANIFEST_SHA256:
        raise ValueError(f"manifests would be {digests}, not the pinned sample {MANIFEST_SHA256}")
    provenance = {
        "source": json.loads((tech.ROOT / "provenance.json").read_bytes())["source"],  # rights as H0 records them
        "builder": {Path(path).name: tech.sha256(Path(path)) for path in (__file__, tech.__file__, score.__file__)},
        "selection": {"seed": SEED, "splits": SPLITS, "h0_manifest_sha256": H0_SHA256, "manifest_sha256": digests},
        "counts": {
            "pools": {split: {"candidates": len(pools[split]), **rejects[split]} for split in SPLITS},
            "selected": {
                split: {
                    **tech.summary(chosen[split], manifests[split]),
                    "term_family_keys": len(tech.family(terms(chosen[split]))),
                    "one_per_family_candidates": len(select(pools[split], len(pools[split]), claimed[split])),
                }
                for split in SPLITS
            },
            "fetched_audio_bytes": sum(take["audio_length"] for take in takes),
            "crossover": crossover,
            "permitted_sharing": permitted,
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
