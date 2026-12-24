"""Two independent public, single-speaker transfer probes. Evaluation only, never training data.

From the repository root run `ab public_probe acquire` on the storage host and `ab public_probe verify`
offline. Keep both cards and the original recordings. No provider outputs or additional splits are needed.
`ab public_probe score PREDICTIONS NEW_REPORT` accepts the two greedy and two fused hypotheses in manifest
order, coding then stream. It computes the fixed W5 selection itself. No scoring input reaches recognition.
The stream is scored against what was said, or with `--reference script` against the text the reader was given.
"""

import argparse
import csv
import json
import re
import wave
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import conference
import pool
import qualification as q
import render
import tech
import wave9
from general_errors import words
from rapidfuzz.distance import Levenshtein

from voiceour_bench.paired_gate import _candidate_deletion_hazards
from voiceour_bench.report import read_jsonl

ROOT = Path("benchmarks/data/agentbench/w11/public")
SOURCES = {
    "coding": {
        "repo": "Impact1337/moroccan-accent-coding-english-speech", "licence": "Apache-2.0",
        "revision": "57fec85c107b74080b2db492fa3fd160b0e47fea", "csv": "data/train/metadata.csv",
        "card": "4999998523e2c00f19ae9e81b9498122bdb536e02fe0dd4ab0a04f497ee0220c",
        "metadata": "b351986796f3a916463d65e95a58eb1fc3dd30ba57208d8946f5b76d5a7ff0a7",
        "manifest": "fe344ac70ea71064ca4f59b243a9859bb54532439bc765ec8008609dba95bb10",
    },
    "stream": {
        "repo": "hey-lemon/streaming-dictation-asr", "licence": "CC-BY-4.0",
        "revision": "1aa347ee84acd5f8c83e8d0e23532c2e170062b6", "csv": "data/metadata.csv",
        "card": "2d86193c19831dcb21237dd326b770353cd9ac17c280ca7c896032cf845df88a",
        "metadata": "0412d8c57f46e834c3ab83895a9c26c101e1fb2ec51cb9ce426b7cc1d2672488",
        "manifest": "697174f3295677570c9f3010f19ba562636ee669e41691c3b83fdf23e417df5c",
        "spoken": {
            "draft": "c8bd8822b42b448e6de9bff9689a83da8195d4bded3d96737609c4923f623c08",
            "decisions": "419da42dabe0be4639b514e50c333dddf32e5e40bcaeb5a4c2b7f6af2d8fb11b",
            "manifest": "93fe91425c063ffc3c9bfd662f3eeb4cee28f0619ce4dc057a2a4548fc91863e",
        },
    },
}
CONDITIONS = {
    "en-dictation": "quiet", "en-dictation-noise": "fan", "en-dictation-whisper": "whisper", "nonspeech": "nonspeech",
}
REQUIRED = ("stock", "specialist", "stock-lm", "specialist-lm")


def location(key: str, item: dict) -> tuple[str, str]:
    name = Path(item["file_name"])
    if not re.fullmatch(r"[A-Za-z0-9._-]+\.wav", name.name):
        raise ValueError("unexpected audio filename")
    if key == "coding" and len(name.parts) == 1:
        return "data/train/" + name.name, item["category"]
    if key == "stream" and len(name.parts) == 2 and name.parts[0] in CONDITIONS:
        return "data/" + str(name), CONDITIONS[name.parts[0]]
    raise ValueError("outside the selected recording directories")


def source(key: str, name: str, download: bool) -> Path:
    dest = ROOT / key / name
    if download and not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        tech.fetch(pool.resolve(SOURCES[key]["repo"], SOURCES[key]["revision"], name), dest)
    return dest


def keep(name: str, rows: list[dict], expected: str, download: bool) -> None:
    data = "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows).encode()
    if q.digest(data) != expected:
        raise ValueError(f"{name}: different recording, reference or split")
    dest = ROOT / f"{name}.jsonl"
    if download and not dest.exists():
        with dest.open("xb") as stream:
            stream.write(data)
    else:
        q.checked(dest, expected)


def prepare(key: str, download: bool) -> list[dict]:
    spec = SOURCES[key]

    def recording(pair: tuple[int, dict]) -> dict:
        i, item = pair
        name, condition = location(key, item)
        path = source(key, name, download)
        with wave.open(str(path)) as clip:
            if (clip.getframerate(), clip.getnchannels(), clip.getsampwidth()) != (16_000, 1, 2):
                raise ValueError(f"unexpected recording format at {key} {i}")
            n = clip.getnframes()
            pcm = clip.readframes(n)
            if not n or len(pcm) != 2 * n:
                raise ValueError(f"truncated audio at {key} {i}")
        reference = item["text" if key == "coding" else "script"].strip()
        return {
            "id": f"w11-{key}-{i:03d}", "speaker_id": f"public:{key}", "split": "evaluation", "condition": condition,
            "reference": "" if condition == "nonspeech" else reference, "audio_path": str(path),
            "audio_bytes": path.stat().st_size, "audio_s": n / 16_000, "audio_sha256": q.sha(path),
            "samples_sha256": q.digest(pcm),
        }

    q.checked(source(key, "README.md", download), spec["card"])
    metadata = q.checked(source(key, spec["csv"], download), spec["metadata"])
    with metadata.open(encoding="utf-8-sig", newline="") as stream, ThreadPoolExecutor(4) as executor:
        rows = list(executor.map(recording, enumerate(csv.DictReader(stream))))
    keep(key, rows, spec["manifest"], download)
    return rows


def compose(clip: dict, decision: dict) -> str:
    """The script with the edits a listener accepted, by the rule of the publisher's paper/analysis/verbatim.ts."""
    if decision["override"] is not None:
        return decision["override"]
    added, changed = defaultdict(list), {}
    for i, edit in enumerate(clip["proposals"]):
        if not decision["accepted"].get(str(i)):
            continue
        if edit["type"] == "ins":
            added[edit["at"]].append(edit["words"])
        else:  # a dropped word has no new words
            changed[edit["at"]] = edit["words"]
    said = []
    for i, word in enumerate([*clip["script"], ""]):
        said += [*added[i], changed.get(i, word)]
    return " ".join(filter(None, said))


def spoken(rows: list[dict], download: bool) -> list[dict]:
    """The stream's rows with what was said as the reference."""
    spec = SOURCES["stream"]["spoken"]
    draft, decisions = (
        json.loads(q.checked(source("stream", f"data/verbatim/{name}.json", download), spec[name]).read_bytes())
        for name in ("draft", "decisions")
    )
    clips = {clip["id"]: clip for clip in draft["clips"]}
    said = []
    for row in rows:
        if row["condition"] != "nonspeech":
            key = Path(row["audio_path"]).relative_to(ROOT / "stream/data").with_suffix("").as_posix()
            row = {**row, "reference": compose(clips[key], decisions[key])}
        said.append(row)
    kept = [{k: row[k] for k in ("id", "audio_sha256", "reference")} for row in said]
    keep("stream-spoken", kept, spec["manifest"], download)
    return said


def polarity(tokens: list[str]) -> list[str]:
    return [w for w in tokens if w in {"never", "not", "no", "without", "unless", "except", "neither", "nor", "cannot"}
            or w.endswith("n't")]


def metrics(row: dict, texts: set[str], base: str, catalog: set[str] | None) -> dict[str, Counter]:
    """Score each distinct text only once, including where both decoders choose the same words."""
    staged = {text: render.render(text) for text in texts}
    if row["condition"] == "nonspeech":
        return {
            text: Counter(rows=1, nonempty=int(bool(text.strip())), added=int(bool(text.strip()) and not base.strip()),
                          rendered_nonempty=int(bool(delivered.strip())))
            for text, delivered in staged.items()
        }

    def losses(before: str, after: str) -> int:
        if before == after:
            return 0
        return len(_candidate_deletion_hazards(row["id"], row["reference"], before, after))

    ref = words(row["reference"])
    markers = polarity(ref)
    expected = Counter(w for w in ref if w in catalog) if catalog is not None else None
    result = {}
    for text, delivered in staged.items():
        raw = words(text)
        final = raw if text == delivered else words(delivered)
        values = Counter(
            rows=1, words=len(ref), edits=Levenshtein.distance(ref, raw), intact=int(ref == raw),
            rendered_edits=Levenshtein.distance(ref, final), rendered_intact=int(ref == final),
            polarity_rows=int(bool(markers)), polarity_mismatch=int(markers != polarity(raw)),
            new_deletion_spans=losses(base, text), rendered_new_deletion_spans=losses(staged[base], delivered),
        )
        if expected is not None:
            heard = Counter(t for t in raw if t in catalog)
            values.update(catalog=expected.total(), misses=(expected - heard).total(),
                          unsupported=(heard - expected).total())
        result[text] = values
    return result


def score(rows: list[dict], predictions: list[dict], catalog: set[str]) -> dict:
    """Keep exact utterance, word, terminology and safety outcomes distinct. Never pool speakers."""
    counts = defaultdict(Counter)
    switched = Counter()
    for row, item in zip(rows, predictions, strict=True):
        if (item.get("id") != row["id"] or item.get("error") is not None
                or any(not isinstance(item.get(k), str) for k in REQUIRED)):
            raise ValueError("need complete, ordered, error-free hypotheses for both branches and decoders")
        condition, base = row["condition"], item["stock"]
        coding = row["speaker_id"] == "public:coding"
        arm = "specialist" if wave9.structured(base) else "stock"
        if arm == "specialist":
            switched[condition] += 1
        results = {k: item[k] for k in REQUIRED}
        results.update({"switch": item[arm], "switch-lm": item[arm + "-lm"]})
        totals = metrics(row, set(results.values()), base, catalog if coding else None)
        for key, text in results.items():
            values = totals[text]
            if coding:
                counts["coding", key].update(values)
            counts[condition, key].update(values)
    report = defaultdict(dict)
    for (condition, arm), value in counts.items():
        report[condition][arm] = dict(value)
    return {"counts": dict(report), "selection": dict(switched)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("acquire")
    commands.add_parser("verify")
    command = commands.add_parser("score")
    command.add_argument("predictions", type=Path)
    command.add_argument("output", type=Path)
    command.add_argument("--reference", choices=("spoken", "script"), default="spoken", help="the stream's reference")
    args = parser.parse_args()
    acquire = args.action == "acquire"
    coding, script = (prepare(key, acquire) for key in ("coding", "stream"))
    said = spoken(script, acquire)
    rows = coding + said
    if args.action == "score":
        scored = coding + (said if args.reference == "spoken" else script)
        report = score(scored, read_jsonl(args.predictions), conference.vocabulary())
        report.update(sources=SOURCES, reference=args.reference, predictions_sha256=q.sha(args.predictions))
        with args.output.open("xb") as stream:
            stream.write(q.canonical(report))
    print(dict(Counter(r["condition"] for r in rows)))


if __name__ == "__main__":
    main()
