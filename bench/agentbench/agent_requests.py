"""Supplement H0 with unseen terms tagged ai_interactions by the same public speaker.

This descriptive check was specified after inspecting H0's 96 rare terms: only two takes carried
`ai_interactions`. Keep the recognizers and settings fixed. No training, model selection or pooling
with the primary screen. Select before decoding; exact labels and session IDs never reach inference.
"""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import tech
from score import validate_manifest

from voiceour_bench.datasets_prep import _audio_identity, _write_jsonl
from voiceour_bench.report import read_jsonl

MANIFEST_SHA256 = "bf586834e72158ad32979c4b781a8eb205f6fef76b9819ce102cf588db88fa33"


def select() -> list[dict]:
    previous = []
    for split, expected in tech.MANIFEST_SHA256.items():
        path = tech.ROOT / f"{split}.jsonl"
        if tech.sha256(path) != expected:
            raise ValueError(f"different H0 sample: {path}")
        previous.extend(read_jsonl(path))
    prior = json.loads((tech.ROOT / "provenance.json").read_bytes())["rows"]
    sessions = {prior[row["id"]]["session_id"] for row in previous}
    sentences = {prior[row["id"]]["sentence_id"] for row in previous}
    sentences.update(" ".join(tech.ALNUM.findall(r["reference"].casefold())) for r in previous)
    terms = [t for r in previous for t in r["target_terms"]]
    seen = tech.family(terms)
    text = "\n".join(r["reference"] for r in previous)
    used_audio = {r["audio_sha256"] for r in previous}
    pool = []
    for subset in ("train", "test"):
        for line in tech.pinned(f"meta/{subset}.jsonl").splitlines():
            take = json.loads(line)
            if "ai_interactions" not in take["categories"] or tech.exclusion(take):
                continue
            if not take.get("session_id") or take["session_id"] in sessions:
                continue
            if any(tech.mentions(text, label) for label in tech.usable_terms(take)):
                continue
            pool.append(take)
    selected = []
    for take in sorted(pool, key=lambda r: hashlib.sha256(f"agent-requests-v1:{r['id']}".encode()).digest()):
        keys = tech.family(tech.usable_terms(take))
        if seen.isdisjoint(keys) and sentences.isdisjoint(tech.sentence(take)):
            selected.append(take)
            seen |= keys
            sentences |= tech.sentence(take)
    rows = []
    with ThreadPoolExecutor(max_workers=6) as executor:
        for take, source in zip(selected, executor.map(tech.source_audio, selected), strict=True):
            path = tech.ROOT / "audio" / "requests" / f"{take['id']}.wav"
            row = {
                "id": f"request-{take['id']}", "split": "requests", "audio_path": str(path),
                "audio_s": tech.convert(take, source, path), **_audio_identity(path),
                "source_sha256": tech.sha256(source), "prompt_source": take["prompt_source"],
                "speaker_id": f"tech-sentences:{take['speaker_id']}", "session_id": take["session_id"],
                "reference": take["text"], "target_terms": tech.usable_terms(take), "forbidden_terms": [],
            }
            if row["audio_sha256"] in used_audio:
                raise ValueError(f"repeated audio: {row['id']}")
            used_audio.add(row["audio_sha256"])
            rows.append(row)
    validate_manifest(rows)
    return rows


if __name__ == "__main__":
    rows = select()
    manifest = tech.ROOT / "requests.jsonl"
    _write_jsonl(manifest, rows)
    if tech.sha256(manifest) != MANIFEST_SHA256:
        raise ValueError(f"{manifest} differs from the frozen agent request cohort")
    print(manifest, len(rows), "rows;", len({r["session_id"] for r in rows}), "sessions;", tech.sha256(manifest))
