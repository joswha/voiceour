"""W2 common-term screen. No evaluated model trains on these recordings or their neighbours."""

import hashlib
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import tech
from native import DATA
from regression import INDICES, SCREEN
from score import validate_manifest
from transfer import write_pinned
from wave1 import SETS, TRAIN

from voiceour_bench.datasets_prep import _audio_identity
from voiceour_bench.report import read_jsonl

ROOT = DATA / "w2/common"
RESERVE = DATA / "w2/reserve/eval.jsonl"
SEED = "common-v1"


def choose(takes, seen, tested):
    """Frequency counts distinct eligible sessions, not repeated takes of one prompt in one session."""
    seen_text = set().union(*(tech.sentence(r) for r in seen))
    held_sessions = {r["session_id"] for r in tested}
    claimed = tech.family([t for r in tested for t in tech.usable_terms(r)])
    frequencies = defaultdict(set)
    eligible = []
    for r in takes:
        if r.get("session_id") and not tech.exclusion(r) and len(terms := tech.usable_terms(r)) == 1:
            frequencies[terms[0]].add(r["session_id"])
            if r["session_id"] not in held_sessions and tech.sentence(r).isdisjoint(seen_text):
                eligible.append(r)
    selected = []
    for r in sorted(eligible, key=lambda x: hashlib.sha256(f"{SEED}:{x['id']}".encode()).digest()):
        names = tech.usable_terms(r)
        sessions, keys = len(frequencies[names[0]]), tech.family(names)
        if sessions >= 5 and keys.isdisjoint(claimed) and tech.sentence(r).isdisjoint(seen_text):
            selected.append((r, sessions))
            claimed.update(keys)
            seen_text.update(tech.sentence(r))
        if len(selected) == 192:
            break
    return selected


def common():
    provider = {r["id"]: r for name in ("train", "test")
                for r in map(json.loads, tech.pinned(f"meta/{name}.jsonl").splitlines())}
    train, tested, audio = [], [], set()
    sources = [(tech.ROOT / f"{name}.jsonl", f"tech-{name}-", name == "train") for name in ("train", "dev")]
    sources.extend([(tech.ROOT / "requests.jsonl", "request-", False), (TRAIN["technical"], "fresh-train-", True),
                    (SETS["fresh"], "fresh-eval-", False), (SETS["transfer"], "transfer-", False),
                    (RESERVE, "reserve-", False)])
    for path, prefix, trained in sources:
        for row in read_jsonl(path):
            take = provider[row["id"].removeprefix(prefix)]
            (train if trained else tested).append(take)
            audio.add(row["audio_sha256"])
    chosen = choose(provider.values(), train + tested, tested)
    rows = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        for (r, count), path in zip(chosen, pool.map(tech.source_audio, (r for r, _ in chosen)), strict=True):
            wav = ROOT / "audio" / f"{r['id']}.wav"
            row = {
                "id": f"common-{r['id']}", "reference": r["text"], "audio_path": str(wav), "split": "common",
                "session_id": r["session_id"], "speaker_id": f"tech-sentences:{r['speaker_id']}",
                "sentence_id": r["sentence_id"], "label_sessions": count, "prompt_source": r["prompt_source"],
                "target_terms": tech.usable_terms(r), "forbidden_terms": [], "source_sha256": tech.sha256(path),
                "audio_s": tech.convert(r, path, wav), **_audio_identity(wav),
            }
            if row["audio_sha256"] in audio:
                raise ValueError(f"duplicate recording {row['id']}")
            audio.add(row["audio_sha256"])
            rows.append(row)
    validate_manifest(rows)
    write_pinned(ROOT / "eval.jsonl", rows, PINS["eval"])
    trained_labels = {t for r in train for t in tech.usable_terms(r)}
    trained_sessions = {r.get("session_id") for r in train}
    return {
        "source": json.loads((tech.ROOT / "provenance.json").read_bytes())["source"],
        "seed": SEED, "evaluation_rows": len(rows), "minimum_sessions": min(r["label_sessions"] for r in rows),
        "rows_with_earlier_training_label": sum(r["target_terms"][0] in trained_labels for r in rows),
        "sessions_in_earlier_training": len({r["session_id"] for r in rows} & trained_sessions),
        "manifests_excluded": {str(path): tech.sha256(path) for path, _, _ in sources},
    }


def general():
    original = SCREEN / "speech.manifest.jsonl"
    record = json.loads((DATA / "w1/replay/provenance.json").read_bytes())["general"]
    if tech.sha256(original) != record["source_sha256"]:
        raise ValueError("different December screen")
    screen = read_jsonl(original)
    rows = [r for key in INDICES for r in [r for r in screen if r["split"] == key][2::10]]
    validate_manifest(rows)
    earlier = {r["audio_sha256"] for path in (DATA / "regression/general.jsonl", SETS["general"])
               for r in read_jsonl(path)}
    if len(rows) != 180 or any(r["audio_sha256"] in earlier for r in rows):
        raise ValueError("incomplete or overlapping general probe")
    write_pinned(ROOT / "general.jsonl", rows, PINS["general"])
    return {**record, "ranks": "2, 12, ..., 192 of each natural split"}


PINS = {
    "eval": "8b970ef31118308ee515a6719372fea946a976b73b96954d967fac2ff7d3684d",
    "general": "27c34a6fcdf66f53f796efa8ee10f4f7e1395beacaf6b6e133d865cf82a47fa7",
}


if __name__ == "__main__":
    result = {"technical": common(), "general": general()}
    result["sha256"] = PINS
    (ROOT / "provenance.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result["technical"]["evaluation_rows"], result["sha256"])
