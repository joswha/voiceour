"""W1 diagnostic: can a new user benefit when a term occurred during adaptation?

Use a new utterance and recording session, not a held-out term. Take at most 64 distinct
families by hash order without inspecting any ASR output. Never pool with the primary screen.
"""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import tech
from native import DATA
from score import validate_manifest

from voiceour_bench.datasets_prep import _audio_identity
from voiceour_bench.report import read_jsonl

FRESH = DATA / "w1/fresh"
MANIFEST_SHA256 = "cf7d28aa3d6c285f6808acce351f94fe1d535b8e74740b672f1ddad2eaf6f750"


def write_pinned(path, rows, pin):
    """Verify the exact manifest before replacing any previously verified sample."""
    data = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows).encode()
    if hashlib.sha256(data).hexdigest() != pin:
        raise ValueError(f"{path} differs from the frozen sample")
    path.write_bytes(data)


def prepare() -> None:
    earlier = json.loads((tech.ROOT / "provenance.json").read_bytes())["rows"]
    train = read_jsonl(FRESH / "train.jsonl")
    known = {t for r in train for t in r["target_terms"]}
    used = train + read_jsonl(FRESH / "eval.jsonl")
    used.extend(r for name in ("train", "dev", "requests") for r in read_jsonl(tech.ROOT / f"{name}.jsonl"))
    audio = {r["audio_sha256"] for r in used}
    sessions = {r.get("session_id") or earlier[r["id"]]["session_id"] for r in used}
    sentences = {" ".join(tech.ALNUM.findall(r["reference"].casefold())) for r in used}
    sentences.update(r.get("sentence_id") or earlier.get(r["id"], {}).get("sentence_id") for r in used)
    requests = {r["id"].removeprefix("request-") for r in used if r["id"].startswith("request-")}
    pool = []
    for subset in ("train", "test"):
        for line in tech.pinned(f"meta/{subset}.jsonl").splitlines():
            take = json.loads(line)
            if take["id"] in requests:
                sentences.add(take["sentence_id"])
            if not take.get("session_id") or take["session_id"] in sessions or tech.exclusion(take):
                continue
            labels = tech.usable_terms(take)
            if len(labels) == 1 and labels[0] in known:
                pool.append(take)
    selected, claimed = [], set()
    for take in sorted(pool, key=lambda x: hashlib.sha256(f"transfer-v1:{x['id']}".encode()).digest()):
        keys = tech.family(tech.usable_terms(take))
        sentence = tech.sentence(take)
        if claimed.isdisjoint(keys) and sentence.isdisjoint(sentences):
            selected.append(take)
            claimed.update(keys)
            sentences.update(sentence)
        if len(selected) == 64:
            break
    rows = []
    with ThreadPoolExecutor(max_workers=6) as executor:
        for take, source in zip(selected, executor.map(tech.source_audio, selected), strict=True):
            wav = FRESH / "transfer" / f"{take['id']}.wav"
            row = {
                "id": f"transfer-{take['id']}", "split": "transfer", "reference": take["text"],
                "speaker_id": f"tech-sentences:{take['speaker_id']}", "session_id": take["session_id"],
                "target_terms": tech.usable_terms(take), "forbidden_terms": [],
                "audio_path": str(wav), "audio_s": tech.convert(take, source, wav), **_audio_identity(wav),
                "prompt_source": take["prompt_source"], "source_sha256": tech.sha256(source),
            }
            if row["audio_sha256"] in audio:
                raise ValueError(f"duplicate transfer recording: {row['id']}")
            audio.add(row["audio_sha256"])
            rows.append(row)
    validate_manifest(rows)
    write_pinned(FRESH / "transfer.jsonl", rows, MANIFEST_SHA256)
    print(f"transfer: {len(rows)} distinct families from {len(pool)} eligible clips before deduplication")


if __name__ == "__main__":
    prepare()
