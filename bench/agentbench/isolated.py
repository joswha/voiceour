"""W11 isolated spelling and digits. Evaluation only, no addresses, playback, speaker inference or training.

Use `ab isolated acquire` on the storage host with soxr==1.0.0. The source protocol specifies randomized
prompts. Never persist the survey, demographics or source response identifiers. Keep the licence, card,
collection protocol and description with the anonymous controls. `verify` and `score BOTH EARLY OUT` are
offline. Both prediction files must be complete, in the order of paired.jsonl. Only audio goes to recognition.
"""

import argparse
import csv
import io
import re
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import qualification as q
import soundfile as sf
from rapidfuzz.distance import Levenshtein

from voiceour_bench.report import read_jsonl

ROOT = Path("benchmarks/data/agentbench/w11/randomized")
SOURCE = "sakshee05/alphanumeric-audio-dataset"
REVISION = "5d6afe2c9525e14dc93b1638818d5dfa85e36d3d"
SURVEY = "d39f8a761512c929d3e076220467493c54491674928573f0e8d7b2af77b7dd8c"
MANIFEST = "755132a43b4930cb0d7089e0c9c71760fb6d2e859b6718eab9822e38fe9600f2"
NOTICES = {
    "LICENSE": "696da3aaea2f44f88b6bf9c38a058593fe4fbc55dab2d76be6ba152ee0e01013",
    "README.md": "6faac53e03db87e3f2a6f812304d3f098bcf32e7c957451d54d1dbb679d0859b",
    "docs/collection_protocol.md": "7ab109edeea4e845edb2cef6bdca06d08130fd11127e4439df726ca6bead36f5",
    "docs/dataset_description.md": "2b7cda47d727e58746eadf98189d39db4547afc6f25722dd3b7ce7c82696ffd3",
}
KINDS = {"digits": "phone_number", "spelling": "spelled_sequence"}
ARMS = ("stock", "specialist", "late", "early")


def fetch(name: str) -> bytes:
    url = f"https://huggingface.co/datasets/{SOURCE}/resolve/{REVISION}/{urllib.parse.quote(name)}"
    with urllib.request.urlopen(url, timeout=90) as response:
        return response.read(12_000_001)


def selected(survey: bytes) -> list[tuple[int, str, str, str]]:
    if q.digest(survey) != SURVEY:
        raise ValueError("different spelling survey")
    groups = {}
    for row in csv.DictReader(io.StringIO(survey.decode("utf-8-sig"))):
        file = row["file_name"]
        match = re.fullmatch(r"audio_data/(Names|Numbers)/[^/]+\.wav", file)
        if not match:
            continue
        key = q.digest(("random-group:" + row["Response_ID"]).encode())
        if match[1] == "Names":
            task, value = "spelling", re.sub(r"[.'’ -]", "", row["Name"].lower())
            valid = re.fullmatch("[a-z]+", value)
        else:
            task, value = "digits", re.sub(r"[+(). -]", "", row["Number"])
            valid = re.fullmatch("[0-9]+", value)
        tasks = groups.setdefault(key, {})
        if not valid or task in tasks:
            raise ValueError("ambiguous or unsupported randomized prompt")
        tasks[task] = (file, value)
    if len(groups) != 70 or any(tasks.keys() != KINDS.keys() for tasks in groups.values()):
        raise ValueError("expected one spelling and one digit string per response")
    return [(i, task, *groups[key][task]) for i, key in enumerate(sorted(groups)) for task in KINDS]


def recording(item: tuple[int, str, str, str]) -> dict:
    import soxr

    group, task, file, reference = item
    raw = fetch(file)
    audio, rate = sf.read(io.BytesIO(raw), dtype="float32", always_2d=True)
    if not len(audio) or not np.isfinite(audio).all() or rate < 8000 or audio.shape[1] > 2:
        raise ValueError("unsupported recording")
    samples = audio.mean(axis=1)
    if rate != 16_000:
        samples = soxr.resample(samples, rate, 16_000, quality="HQ")
    wav = io.BytesIO()
    sf.write(wav, samples, 16_000, subtype="PCM_16", format="WAV")
    data = wav.getvalue()
    uid = f"letters-{group:03d}-{task}"
    path = ROOT / "audio" / (uid + ".wav")
    digest = q.digest(data)
    if path.exists():
        q.checked(path, digest)
    else:
        with path.open("xb") as stream:
            stream.write(data)
    return {
        "id": uid, "group": group, "condition": task, "reference": reference, "split": "evaluation",
        "audio_path": str(path), "audio_sha256": digest, "audio_bytes": len(data), "audio_s": len(samples) / 16_000,
        "source_sha256": q.digest(raw), "source_hz": rate, "source_channels": audio.shape[1],
    }


def paired(rows: list[dict]) -> list[dict]:
    """Reject every binding of a repeated recording, then retain only complete response groups."""
    copies = Counter(r["audio_sha256"] for r in rows)
    usable = [r for r in rows if copies[r["audio_sha256"]] == 1]
    by_group = defaultdict(Counter)
    for row in usable:
        by_group[row["group"]][row["condition"]] += 1
    expected = Counter(KINDS.keys())
    return sorted((r for r in usable if by_group[r["group"]] == expected), key=lambda r: r["id"])


def prepare(download: bool) -> list[dict]:
    for name, pin in NOTICES.items():
        path = ROOT / name
        if download and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            data = fetch(name)
            if q.digest(data) != pin:
                raise ValueError("different licence, card or collection protocol")
            with path.open("xb") as stream:
                stream.write(data)
        q.checked(path, pin)
    manifest = ROOT / "paired.jsonl"
    if download and not manifest.exists():
        items = selected(fetch("metadata.csv"))
        (ROOT / "audio").mkdir(exist_ok=True)
        with ThreadPoolExecutor(4) as executor:
            rows = paired(list(executor.map(recording, items)))
        data = b"".join(q.canonical(r) for r in rows)
        if q.digest(data) != MANIFEST:
            raise ValueError("recordings, paired assignment or prompts differ from the frozen source")
        with manifest.open("xb") as stream:
            stream.write(data)
    rows = read_jsonl(q.checked(manifest, MANIFEST))
    for row in rows:
        q.checked(Path(row["audio_path"]), row["audio_sha256"])
    return rows


def measures(text: str, reference: str, kind: str) -> Counter:
    import vcb_score as v

    value = "".join(atom for atom in v._atoms(text, kind) if atom != v._BREAK)
    entity = {"canonical": reference, "acoustic": reference, "type": kind}
    return Counter(clips=1, characters=len(reference), errors=Levenshtein.distance(reference, value),
                   exact=int(reference == value), recovered=int(v.recovered(text, entity)), blank=int(not text.strip()))


def changes(results: list[dict]) -> dict:
    rng = np.random.default_rng(20261221)
    paired_changes = {}
    for arm in ("stock", "late"):
        net = np.array([[r["early"][k] - r[arm][k] for k in ("exact", "errors")] for r in results])
        draws = net[rng.integers(len(net), size=(10_000, len(net)))].sum(axis=1)
        exact, edits = np.percentile(draws, [2.5, 97.5], axis=0).T.tolist()
        paired_changes[arm] = {
            "gains": int((net[:, 0] > 0).sum()), "losses": int((net[:, 0] < 0).sum()),
            "net95_exact": exact, "net95_edits": edits,
        }
    return paired_changes


def score(rows: list[dict], branches: list[dict], choices: list[dict]) -> dict:
    import wave9

    counts = {k: {arm: Counter() for arm in ARMS} for k in KINDS}
    switches = defaultdict(Counter)
    groups = defaultdict(dict)
    for r, b, c in zip(rows, branches, choices, strict=True):
        if (b.get("id") != r["id"] or c.get("id") != r["id"] or any(p.get("error") is not None for p in (b, c))
                or not all(isinstance(s, str) for s in (b.get("stock"), b.get("specialist"), c.get("early")))
                or not all(isinstance(c.get(k), bool) for k in ("early_switch", "second"))):
            raise ValueError("need complete, ordered hypotheses and routing decisions")
        late = wave9.structured(b["stock"])
        early = c["early_switch"]
        task = r["condition"]
        switches[task].update(early=int(early), late=int(late), second=int(c["second"]),
                              graph_text_difference=int(c["early"] != b["specialist" if early else "stock"]))
        texts = {"stock": b["stock"], "specialist": b["specialist"], "early": c["early"],
                 "late": b["specialist" if late else "stock"]}
        values = {s: measures(s, r["reference"], KINDS[task]) for s in set(texts.values())}
        group = groups[r["group"]]
        if task in group:
            raise ValueError("duplicate task for response")
        group[task] = {arm: values[text] for arm, text in texts.items()}
        for arm, metrics in group[task].items():
            counts[task][arm].update(metrics)
    if not groups or any(items.keys() != KINDS.keys() for items in groups.values()):
        raise ValueError("incomplete paired responses")
    results = {task: changes([items[task] for items in groups.values()]) for task in KINDS}
    complete = {arm: sum(all(items[k][arm]["exact"] for k in KINDS) for items in groups.values()) for arm in ARMS}
    passed = all(not results[k]["late"]["losses"] and counts[k]["early"]["exact"] > counts[k]["stock"]["exact"]
                 for k in KINDS)
    return {"counts": counts, "switches": switches, "paired": results, "complete": complete, "pass": passed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("acquire")
    commands.add_parser("verify")
    command = commands.add_parser("score")
    for field in ("both", "early", "out"):
        command.add_argument(field, type=Path)
    args = parser.parse_args()
    rows = prepare(args.action == "acquire")
    if args.action == "score":
        result = score(rows, read_jsonl(args.both), read_jsonl(args.early))
        result.update(manifest=MANIFEST, prediction_sha256={"both": q.sha(args.both), "early": q.sha(args.early)})
        with args.out.open("xb") as stream:
            stream.write(q.canonical(result))
    print(len(rows), "recordings", len(rows) // 2, "pairs")


if __name__ == "__main__":
    main()
