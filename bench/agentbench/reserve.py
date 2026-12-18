#!/usr/bin/env python3
"""Build the W2 reserve: Tech Sentences takes apart from every technical row H0 and W1 used. Evaluation only.

    uv --no-config run --project bench python bench/agentbench/reserve.py

Run from the repository root after tech.py, agent_requests.py, fresh.py and transfer.py. Reuses tech.py's pinned
revision, eligibility, range downloads, conversion and attribution, and writes WAVs, eval.jsonl and provenance.json
under benchmarks/data/agentbench/w2/reserve/. It reads no recognition output and no term catalogue, runs no
recognizer, and its rows are never a training, tuning or selection input.

Takes come from either provider split. A reserve take is none of the used takes and shares no recording session,
sentence id, normalized sentence or stored recording with one; none of its usable terms or term-family keys occurs
in a used reference or provider label. Seeded SHA-256 order keeps one take per term family and sentence, up to 128;
nothing backfills a shorter reserve, and provenance.json counts what kept the other takes apart. A used manifest
other than the pinned ones or unknown to the pinned metadata, an actual cross-over, or a selection or audio other
than the pinned manifest writes no manifest.
"""

import argparse
import functools
import hashlib
import json
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import agent_requests
import fresh
import score
import tech
import transfer

from voiceour_bench.datasets_prep import _audio_identity
from voiceour_bench.report import read_jsonl

ROOT = Path("benchmarks/data/agentbench/w2/reserve")
SEED = "voiceour-reserve-v1"
SIZE = 128
# Every technical manifest H0 and W1 drew from this dataset: path, row-id prefix before the take id, pinned digest.
USED = {
    "h0_train": (tech.ROOT / "train.jsonl", "tech-train-", tech.MANIFEST_SHA256["train"]),
    "h0_dev": (tech.ROOT / "dev.jsonl", "tech-dev-", tech.MANIFEST_SHA256["dev"]),
    "h0_requests": (tech.ROOT / "requests.jsonl", "request-", agent_requests.MANIFEST_SHA256),
    "w1_train": (fresh.ROOT / "train.jsonl", "fresh-train-", fresh.MANIFEST_SHA256["train"]),
    "w1_eval": (fresh.ROOT / "eval.jsonl", "fresh-eval-", fresh.MANIFEST_SHA256["eval"]),
    "w1_transfer": (transfer.FRESH / "transfer.jsonl", "transfer-", transfer.MANIFEST_SHA256),
}
MANIFEST_SHA256 = "8d8fa9d3f50830c8e8c05dae6a1f392cdc7573c61490263c50d33e21f9661aa4"


def source_audio(take: dict) -> Path:
    """tech.source_audio, cached beside this slice's manifest."""
    path = ROOT / "source" / take["audio_path"]
    if not path.exists() or path.stat().st_size != take["audio_length"]:
        tech.fetch(tech.SOURCE_URL + take["shard"], path, take["audio_offset"], take["audio_length"])
    return path


def recording(take: dict) -> tuple[str, int, int]:
    """Where the provider stores the take's audio bytes."""
    return take["shard"], take["audio_offset"], take["audio_length"]


def described(row: dict, prefix: str, by_id: dict[str, dict]) -> dict:
    """The pinned provider take a used row was built from, which must still give its reference and usable terms."""
    take = by_id.get(row["id"].removeprefix(prefix))
    if take is None or (row["reference"], row["target_terms"]) != (take["text"], tech.usable_terms(take)):
        raise ValueError(f"used row {row['id']} is not a take of the pinned metadata")
    return take


def finder(text: str) -> Callable[[str], bool]:
    """tech.mentions over one text, answered once per term, skipping the scan when plain containment rules it out."""
    lowered = text.lower() if text.isascii() else None

    @functools.cache
    def found(term: str) -> bool:
        if lowered is not None and term.isascii() and term.lower() not in lowered:
            return False
        return tech.mentions(text, term)

    return found


def separation(used: list[dict]) -> Callable[[dict], list[str]]:
    """A function naming every way an H0-eligible take meets the used takes, in the order counted first."""
    sessions = {take.get("session_id") for take in used}
    sentences = set().union(*map(tech.sentence, used))
    recordings = set(map(recording, used))
    families = tech.family([term for take in used for term in take["target_terms"]])
    mentioned = finder("\n".join(take["text"] for take in used))
    named = finder("\n".join(map(fresh.labelled, used)))

    def reasons(take: dict) -> list[str]:
        session, terms = take.get("session_id"), tech.usable_terms(take)
        keys = tech.family(terms)
        met = {
            "recording session unknown": not session,
            "recording session used": bool(session) and session in sessions,
            "sentence id or normalized sentence used": not tech.sentence(take).isdisjoint(sentences),
            "stored recording used": recording(take) in recordings,
            "term family labelled in a used row": not keys.isdisjoint(families),
            "target mentioned in a used reference": any(map(mentioned, terms)),
            "term or family key in a used reference or label": any(map(named, {*terms, *keys})),
        }
        return [reason for reason, found in met.items() if found]

    return reasons


def select(candidates: Iterable[dict]) -> list[dict]:
    """Seeded SHA-256 order, keeping the first take of each term family and sentence; the takes passed over stay out."""
    families, sentences, kept = set(), set(), []
    for take in sorted(candidates, key=lambda take: hashlib.sha256(f"{SEED}\0{take['id']}".encode()).digest()):
        keys, said = tech.family(tech.usable_terms(take)), tech.sentence(take)
        if families.isdisjoint(keys) and sentences.isdisjoint(said):
            families |= keys
            sentences |= said
            kept.append(take)
    return kept


def build() -> None:
    tech.pinned("README.md")
    provider = {
        split: list(map(json.loads, tech.pinned(f"meta/{split}.jsonl").splitlines())) for split in ("train", "test")
    }
    origin = {take["id"]: split for split, takes in provider.items() for take in takes}
    by_id = {take["id"]: take for takes in provider.values() for take in takes}
    if len(by_id) != sum(map(len, provider.values())):
        raise ValueError("the pinned metadata repeats a take id")
    used_rows, used = {}, {}
    for cohort, (path, prefix, digest) in USED.items():
        if tech.sha256(path) != digest:
            raise ValueError(f"different used sample: {path}")
        used_rows[cohort] = read_jsonl(path)
        used[cohort] = [described(row, prefix, by_id) for row in used_rows[cohort]]
    frozen = [take for takes in used.values() for take in takes]
    frozen_ids = {take["id"] for take in frozen}

    reasons = separation(frozen)
    candidates, ineligible, first, every, together = [], Counter(), Counter(), Counter(), Counter()
    for take in by_id.values():
        if reason := tech.exclusion(take):
            ineligible[reason] += 1
        elif take["id"] in frozen_ids:
            continue
        elif met := reasons(take):
            first[met[0]] += 1
            every.update(met)
            together[" + ".join(met)] += 1
        else:
            candidates.append(take)
    kept = select(candidates)
    chosen = sorted(kept[:SIZE], key=lambda take: take["id"])

    with ThreadPoolExecutor(max_workers=8) as executor:
        sources = list(executor.map(source_audio, chosen))
    manifest, rows = [], {}
    for take, source in zip(chosen, sources, strict=True):
        wav = ROOT / "audio" / f"{take['id']}.wav"
        row = {
            "id": f"reserve-{take['id']}",
            "audio_path": str(wav),
            "audio_s": tech.convert(take, source, wav),
            "reference": take["text"],
            "speaker_id": f"tech-sentences:{take['speaker_id']}",
            "session_id": take["session_id"],
            "sentence_id": take["sentence_id"],
            "split": "eval",
            "target_terms": tech.usable_terms(take),
            "forbidden_terms": [],
            **_audio_identity(wav),
        }
        manifest.append(row)
        rows[row["id"]] = {
            "take_id": take["id"],
            "provider_split": origin[take["id"]],
            **{field: take.get(field) for field in ("prompt_source", "categories", "recorded_at", "device")},
            "source_audio": {field: take[field] for field in ("shard", "audio_offset", "audio_length")},
            "source_sha256": tech.sha256(source),
        }
    score.validate_manifest(manifest)

    used_text = "\n".join(take["text"] for take in frozen)
    used_audio = {row["audio_sha256"] for cohort in used_rows.values() for row in cohort}
    own_terms, own_sentences = fresh.terms(chosen), [key for take in chosen for key in tech.sentence(take)]
    own_keys = [key for take in chosen for key in tech.family(tech.usable_terms(take))]
    crossover = {
        "reserve_vs_used": {
            **fresh.shared(chosen, frozen),
            "stored_recordings": len(set(map(recording, chosen)) & set(map(recording, frozen))),
            "term_family_keys": len(set(own_keys) & tech.family([t for take in frozen for t in take["target_terms"]])),
            "reserve_targets_in_used_references": sum(tech.mentions(used_text, term) for term in own_terms),
            "used_takes_naming_reserve_terms": fresh.naming(frozen, chosen),
        },
        "within_reserve": {
            "repeated_sentences": len(own_sentences) - len(set(own_sentences)),
            "repeated_term_family_keys": len(own_keys) - len(set(own_keys)),
        },
        "audio": {"repeated_sha256": len(manifest) - len({row["audio_sha256"] for row in manifest} - used_audio)},
    }
    if any(count for check in crossover.values() for count in check.values()):
        raise ValueError(f"cross-over between the reserve and used rows: {crossover}")
    content = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in manifest).encode()
    digest = hashlib.sha256(content).hexdigest()
    if digest != MANIFEST_SHA256:
        raise ValueError(f"manifest would be {digest} with {len(manifest)} rows, not the pinned sample")

    def common(field: str) -> int:
        return len({take[field] for take in chosen} & {take[field] for take in frozen})

    def mentioning(needles: list[str], text: Callable[[dict], str]) -> int:
        return sum(any(map(finder(text(take)), needles)) for take in chosen)

    used_terms = fresh.terms(frozen)
    used_rare_keys = sorted(tech.family(used_terms) - tech.ordinary_words())

    provenance = {
        "source": json.loads((tech.ROOT / "provenance.json").read_bytes())["source"],  # rights as H0 records them
        "builder": {
            Path(path).name: tech.sha256(Path(path))
            for path in (__file__, fresh.__file__, tech.__file__, score.__file__)
        },
        "selection": {
            "seed": SEED,
            "size": SIZE,
            "use": "evaluation only: never a training, tuning or selection input",
            "used_manifest_sha256": {cohort: digest for cohort, (_, _, digest) in USED.items()},
            "manifest_sha256": digest,
        },
        "counts": {
            "pool": {
                "provider_takes": {split: len(takes) for split, takes in provider.items()},
                "h0_ineligible": dict(ineligible.most_common()),
                "used": {cohort: len(takes) for cohort, takes in used.items()},
                "recording_sessions": {
                    "known": len({take["session_id"] for take in by_id.values() if take.get("session_id")}),
                    "used": len({take["session_id"] for take in frozen if take.get("session_id")}),
                },
                "kept_apart": {
                    "takes": sum(first.values()),
                    "first_reason": dict(first.most_common()),
                    "each_reason": dict(every.most_common()),
                    "reasons_together": dict(together.most_common()),
                },
                "candidates": len(candidates),
                "candidate_provider_splits": dict(Counter(origin[take["id"]] for take in candidates).most_common()),
                "one_per_family_candidates": len(kept),
            },
            "selected": {
                **tech.summary(chosen, manifest),
                "term_family_keys": len(set(own_keys)),
                "provider_splits": dict(Counter(origin[take["id"]] for take in chosen).most_common()),
            },
            "fetched_audio_bytes": sum(take["audio_length"] for take in chosen),
            "crossover": crossover,
            "permitted_sharing": {
                "reserve_takes_naming_used_terms": fresh.naming(chosen, frozen),
                "reserve_takes_naming_used_non_dictionary_family_keys": mentioning(used_rare_keys, fresh.labelled),
                "reserve_references_mentioning_used_targets": mentioning(used_terms, lambda take: take["text"]),
                "speakers": common("speaker_id"),
                "devices": common("device"),
                "microphones": common("microphone"),
            },
        },
        "rows": rows,
    }
    (ROOT / "eval.jsonl").write_bytes(content)
    (ROOT / "provenance.json").write_text(json.dumps(provenance, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print("eval", len(manifest), digest)


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    build()
