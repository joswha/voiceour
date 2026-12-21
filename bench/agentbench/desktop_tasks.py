"""Rebuild the five-take AudioPrompts comparison. Original Apache-2.0 data, evaluation only.

Use the pinned Linux imageio-ffmpeg 0.6.0 binary. Only `acquire` may fetch files or write outputs.
Keep all exposures in inventory.jsonl, including unusable files and their siblings. Only speech.jsonl
is for recognition. Instructions are written tasks, not verified transcripts. Nothing executes them.
"""

import argparse
import hashlib
import json
import re
import subprocess
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen

import beam
import fosdem
import numeric
import qualification as q
import symbols

ROOT = Path("benchmarks/data/agentbench/w11/spoken-tasks")
SOURCE = ROOT / "source"
SUPPLY = Path("benchmarks/results/20261221-agentbench-w11-desktop-supply.json")
SUPPLY_SHA256 = "491df0a8abd907729b165a94a43a3c40d67ebda29bdd65c84de598abe51c29e8"
INVENTORY = q.INVENTORY["manifests"]["w11"]["agentbench/w11/spoken-tasks/inventory.jsonl"]
EVALUATION = "666fb30b5ac006f6e662fe9b71151e22972c69680506a005f76fc0562be97327"
SPEECH = "3555077c1aa4f33b14171cd823aea04728d20276916aa3cd4ff6b217ac840c64"
FFMPEG = "e7e7fb30477f717e6f55f9180a70386c62677ef8a4d4d1a5d948f4098aa3eb99"
HUB = "https://huggingface.co/datasets/ElocinZhan/AudioPrompts"
GIT = "https://raw.githubusercontent.com/xlang-ai/OSWorld/"
AUDIO = re.compile(r"All Recordings/([A-Za-z0-9_-]+)_([1-5])\.mp3")
CUE = re.compile(r"[0-9]|(?<![A-Za-z0-9])[A-Z]{2,8}(?![A-Za-z0-9])|[a-zA-Z]\.[a-zA-Z]|[a-z][A-Z]")
PRIVATE = re.compile(
    r"\b(passwords?|passphrases?|credentials?|login|log(?:ging)? in|sign(?:ing)? in|my account|api[ _-]?key|secret|"
    r"authentication|credit card|bank account|access token|private key|social security|ssn|exploit|malware|"
    r"vulnerability|phishing|ransomware)\b|\S+@\S+", re.I,
)
MIC = ("id", "audio_path", "audio_sha256", "audio_bytes", "audio_s")


def plan() -> dict:
    return json.loads(q.checked(SUPPLY, SUPPLY_SHA256).read_bytes())


def fetch(url: str, limit: int) -> bytes:
    with urlopen(url, timeout=90) as response:
        data = response.read(limit + 1)
        if not response.url.startswith("https://") or not 0 < len(data) <= limit:
            raise ValueError("unexpected task source or length")
    return data


def source(path: Path, url: str, limit: int, acquire: bool, pin: str | None = None) -> bytes:
    if acquire and not path.exists():
        data = fetch(url, limit)
        if pin is not None and q.digest(data) != pin:
            raise ValueError("wrong source digest")
        numeric.checked_file(path, data, True)
        return data
    return (q.checked(path, pin) if pin is not None else path).read_bytes()


def recordings(metadata: dict, spec: dict) -> dict[str, list]:
    if (metadata["id"] != "ElocinZhan/AudioPrompts" or metadata["sha"] != spec["recording_revision"]
            or metadata["cardData"]["license"] != "apache-2.0"
            or any(metadata[k] for k in ("private", "disabled", "gated"))):
        raise ValueError("unexpected recording release or terms")
    files = []
    groups = defaultdict(list)
    for item in metadata["siblings"]:
        path = item["rfilename"]
        if path in {"README.md", ".gitattributes"}:
            continue
        match = AUDIO.fullmatch(path)
        if not match or item["lfs"]["size"] != item["size"]:
            raise ValueError("invalid recording name or size")
        entry = (path, item["lfs"]["sha256"], item["size"])
        files.append(entry)
        groups[match[1]].append(entry)
    if q.digest(q.canonical(sorted(files))) != spec["publisher"]["audio_inventory"]:
        raise ValueError("recording inventory changed")
    for task, entries in groups.items():
        entries.sort()
        if [x[0] for x in entries] != [f"All Recordings/{task}_{i}.mp3" for i in range(1, 6)]:
            raise ValueError("missing or repeated take")
    return groups


def instruction(task: str, category: str, base: str, acquire: bool) -> dict:
    # Never retain or run the task setup, external links, graders or agent scripts.
    path = SOURCE / "instructions" / (task + ".json")
    if acquire and not path.exists():
        raw = fetch(f"{base}evaluation_examples/examples/{category}/{task}.json", 1 << 20)
        obj = json.loads(raw)
        blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        record = {"id": obj["id"], "instruction": obj["instruction"], "blob": blob, "sha256": q.digest(raw)}
        numeric.checked_file(path, q.canonical(record), True)
    item = json.loads(path.read_bytes())
    if item["id"] != task:
        raise ValueError("instruction belongs to another task")
    return item


def select(items: list[dict], groups: dict, categories: dict, runs: dict, values: dict) -> list[dict]:
    """Filter whole tasks. The frozen selection digest also binds the prior-prompt exclusion check."""
    copies = Counter(pin for takes in groups.values() for _, pin, _ in takes)
    texts = [unicodedata.normalize("NFKC", item["instruction"]).strip() for item in items]
    repeats = Counter(q.prompt(text.encode()) for text in texts)
    chosen = []
    for obj, text in zip(items, texts, strict=True):
        key = obj["id"]
        tokens = [s.lower() for s in re.findall("[A-Za-z0-9]+", text)]
        if (any(copies[pin] != 1 for _, pin, _ in groups[key]) or repeats[q.prompt(text.encode())] != 1
                or PRIVATE.search(text) or len(tokens) < 4 or symbols.overlaps(beam.words(text), runs)
                or symbols.overlaps(tokens, values)):
            continue
        chosen.append({"task": key, "group": categories[key], "prompt": text, "takes": groups[key]})
    return chosen


def inputs(spec: dict, acquire: bool, mask: Path, guard: Path) -> list[dict]:
    pub = spec["publisher"]
    base = GIT + spec["task_revision"] + "/"
    source(SOURCE / "LICENSE", base + "LICENSE", 16000, acquire, pub["task_licence"])
    source(SOURCE / "audio-licence.txt", "https://www.apache.org/licenses/LICENSE-2.0.txt",
           16000, acquire, pub["audio_licence"])
    source(SOURCE / "card.md", f"{HUB}/raw/{spec['recording_revision']}/README.md", 200, acquire, pub["card"])
    groups = recordings(json.loads(source(SOURCE / "upstream.json", pub["source_metadata"], 2 << 20, acquire)), spec)
    test = source(SOURCE / "test_all.json", base + "evaluation_examples/test_all.json",
                  100000, acquire, pub["task_manifest"])
    categories = {key: name for name, keys in json.loads(test).items() for key in keys}
    items = [instruction(k, categories[k], base, acquire) for k in sorted(groups.keys() & categories.keys())]
    if q.digest(q.canonical(items)) != spec["instructions_digest"]:
        raise ValueError("instruction projection changed")
    masks = spec["masks"]
    runs = json.loads(q.checked(mask, masks["expansion/mask.json"]).read_bytes())["word_runs"]
    values = json.loads(q.checked(guard, masks["tools/call-guard.json"]).read_bytes())
    selected = select(items, groups, categories, {int(k): set(v) for k, v in runs.items()},
                      {int(k): set(v) for k, v in values.items()})
    if not spec["pass"] or q.digest(q.canonical(selected)) != spec["admitted"]:
        raise ValueError("not the frozen task selection")
    note = "\n".join([
        pub["attribution"], pub["recordings"], pub["instructions"], "https://arxiv.org/abs/2609.38867", pub["mapping"],
        "Apache License 2.0. See source/LICENSE and source/audio-licence.txt.",
        "Evaluation only. Selected original MP3 files decoded to mono 16 kHz PCM16. "
        "Task instructions normalized to NFKC, surrounding whitespace removed.",
        "Written tasks are not verified verbatim transcripts. Take numbers do not identify speakers. "
        "Do not train on this data.", "",
    ])
    numeric.checked_file(ROOT / "NOTICE", note.encode(), acquire)
    return selected


def packet_issues(raw: bytes) -> list[str]:
    """Do not let a decoder's resynchronization hide a truncated or missing MPEG Layer III frame."""
    rates = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
    half = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
    offset = 0
    formats = set()
    while offset < len(raw):
        header = raw[offset:offset + 10]
        if header.startswith(b"ID3") and len(header) == 10 and max(header[6:]) < 128:
            offset += 10 + sum(n << (7 * i) for i, n in enumerate(reversed(header[6:])))
            continue
        if header.startswith(b"TAG") and len(raw) - offset == 128:
            break
        if len(header) < 4 or header[0] != 255 or header[1] & 0xE6 != 0xE2:
            return ["gap"]
        version, rate, band = (header[1] >> 3) & 3, header[2] >> 4, (header[2] >> 2) & 3
        if version == 1 or rate in (0, 15) or band == 3:
            return ["gap"]
        hz = (44100, 48000, 32000)[band] // {0: 4, 2: 2, 3: 1}[version]
        formats.add((hz, header[3] >> 6 == 3))
        size = 144000 * rates[rate] if version == 3 else 72000 * half[rate]
        offset += size // hz + ((header[2] >> 1) & 1)
    return (["overrun"] if offset > len(raw) else []) + (["format_change"] if len(formats) != 1 else [])


def convert(file: Path, ffmpeg: str) -> tuple[bytes | None, list[str]]:
    command = [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-cpuflags", "0", "-threads", "1",
               "-bitexact", "-f", "mp3", "-i", file, "-filter_threads", "1", "-vn", "-map", "0:a:0", "-ac", "1",
               "-ar", "16000", "-c:a", "pcm_s16le", "-t", "181", "-f", "s16le", "-"]
    result = subprocess.run(command, capture_output=True, timeout=40, check=False)
    if result.returncode or result.stderr:
        if result.returncode < 0 or not any(msg in result.stderr for msg in (b"Invalid data found", b"Header missing")):
            raise ValueError("unexpected MP3 decoder failure")
        return None, ["decode"]
    pcm = result.stdout
    if not 2240 <= len(pcm) <= 180 * 32000 or len(pcm) % 2 or not any(pcm):
        return None, ["unusable"]
    return pcm, []


def recording(item: dict, take: int, base: str, ffmpeg: str, acquire: bool) -> dict:
    name, pin, size = item["takes"][take - 1]
    path = SOURCE / "mp3" / Path(name).name
    raw = source(path, base + quote(name), size, acquire, pin)
    key = "desktop-" + q.digest(("audioprompts:" + pin).encode())[:24]
    pcm, issues = convert(path, ffmpeg)
    row = {
        "id": key, "corpus": "audioprompts", "split": "evaluation", "take": take, "source_id": path.stem,
        "recording_id": "audioprompts:" + item["task"], "category": item["group"], "reference": item["prompt"],
        "source_audio_sha256": pin, "audio_sha256": pin, "licence": "Apache-2.0", "issues": issues + packet_issues(raw),
    }
    if pcm is not None:
        data = fosdem.wav_bytes(pcm)
        wav = ROOT / "audio" / (key + ".wav")
        numeric.checked_file(wav, data, acquire)
        row.update(audio_path=str(wav), audio_bytes=len(data), audio_s=len(pcm) / 32000, audio_sha256=q.digest(data))
    return row


def admit(rows: list[dict]) -> None:
    """One rejected take withholds its whole task, never its exposure fingerprint."""
    copies = Counter(r["audio_sha256"] for r in rows if "audio_path" in r)
    withheld = set()
    for row in rows:
        if copies[row["audio_sha256"]] > 1:
            row["issues"].append("duplicate_pcm")
        if row["issues"]:
            withheld.add(row["recording_id"])
    for row in rows:
        row["admitted"] = row["recording_id"] not in withheld


def prepare(mask: Path, guard: Path, acquire: bool) -> None:
    import imageio_ffmpeg

    if imageio_ffmpeg.get_ffmpeg_version() != "7.0.2-static":
        raise ValueError("need the pinned Linux FFmpeg release")
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    q.checked(Path(ffmpeg), FFMPEG)
    spec = plan()
    selected = inputs(spec, acquire, mask, guard)
    base = f"{HUB}/resolve/{spec['recording_revision']}/"

    def process(pair):
        task, take = pair
        return recording(task, take, base, ffmpeg, acquire)

    with ThreadPoolExecutor(4) as pool:
        rows = sorted(pool.map(process, ((t, k) for t in selected for k in range(1, 6))), key=lambda r: r["id"])
    admit(rows)
    body = b"".join(map(q.canonical, rows))
    evaluation = b"".join(q.canonical(r) for r in rows if r["admitted"])
    speech = b"".join(q.canonical({k: r[k] for k in MIC}) for r in rows if r["admitted"])
    if (q.digest(body), q.digest(evaluation), q.digest(speech)) != (INVENTORY, EVALUATION, SPEECH):
        raise ValueError("unexpected speech inventory or task membership")
    numeric.checked_file(ROOT / "inventory.jsonl", body, acquire)
    numeric.checked_file(ROOT / "evaluation.jsonl", evaluation, acquire)
    numeric.checked_file(ROOT / "speech.jsonl", speech, acquire)
    print(len(rows), "exposures;", sum(r["admitted"] for r in rows), "recordings;", q.digest(speech))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("acquire", "verify"))
    parser.add_argument("mask", type=Path)
    parser.add_argument("values", type=Path)
    args = parser.parse_args()
    prepare(args.mask, args.values, args.action == "acquire")


if __name__ == "__main__":
    main()
