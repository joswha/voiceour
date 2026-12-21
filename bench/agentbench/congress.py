"""Evaluation only: original English CCC recordings and the corresponding edited C3Subtitles captions.

Run `acquire` or `verify` on the storage host with imageio-ffmpeg 0.6.0 and webrtcvad-wheels 2.0.14.
Keep the originals, attribution and CC BY 4.0 notice. Verification repeats extraction from the pinned
sources without downloading or writing anything. Neither one presenter credit nor turn exclusions
prove a single voice. Captions are not verbatim labels. Do not train on these files or use recording
metadata, text or terms as recognition hints. See docs/benchmarks.md for the identity checks.
"""

import argparse
import csv
import hashlib
import html
import json
import re
import subprocess
import unicodedata
from collections import Counter
from pathlib import Path

import fosdem as f

ROOT = Path("benchmarks/data/agentbench/w11/congress")
INVENTORY = Path(__file__).with_suffix(".tsv")
INDEX_SHA256 = "3304873d7e05f946748483160691cf7f8922d30669a1b60951173b29d338f19c"
MIRROR = "https://mirror.selfnet.de/c3subtitles/congress/"
NOTICE = "LICENSE_CC-BY-4.0.txt"
NOTICE_SHA256 = "cce5d01fa4a83b794271bd2c28cffdf99afd43c803e6ddefddae39b591ea7448"
LICENSE = "https://creativecommons.org/licenses/by/4.0/"
HANDOVER = re.compile(
    r"\b(?:herald|moderator|audience\w*|questioner|translator|interpreter|angel|microphone|mic[ .#]*\d*|q\d*)"
    r"\s*\d*\s*:|\b(?:your questions|any questions|questions from the|time (?:for|to take) questions|"
    r"thank you (?:so |very )?much for (?:your attention|listening))\b", re.I,
)
MARKED = re.compile(r"\*|\?|^.{0,30}:\s|\[|\]|\ufffd|\(.*?\)|^[-–—>]|\b(?:music|applause|laughter)\b", re.I)


def source(name: str, url: str, expected: str, download: bool) -> Path:
    path = ROOT / "sources" / name
    if download and not path.exists():
        part = path.with_suffix(path.suffix + ".part")
        subprocess.run([
            "curl", "-q", "-fsSL", "--proto", "=https", "--max-redirs", "4", "--connect-timeout", "20",
            "--max-time", "240", "--max-filesize", "64000000", "--continue-at", "-", "--output", part, url,
        ], check=True)
        if f.digest(part) != expected:
            part.unlink()
            raise ValueError(f"different release: {name}")
        part.rename(path)
    elif f.digest(path) != expected:
        raise ValueError(f"changed source: {name}")
    return path


def credits(metadata: str) -> dict[str, str]:
    """Use the first audio stream's tags, not licence text inside a synopsis or on a landing page."""
    fields = {}
    for line in metadata.replace("\\\n", " ").splitlines():
        name, sep, value = line.partition("=")
        name = name.upper()
        if not sep or name not in {"AUTHOR", "ARTIST", "TITLE", "LANGUAGE", "COPYRIGHT", "LICENSE", "LICENCE"}:
            continue
        if name in fields:
            raise ValueError(f"repeated {name} field")
        fields[name] = re.sub(r"\\([#;=\\])", r"\1", value).strip()
    if fields.get("COPYRIGHT") != f"Licensed to the public under {LICENSE}" or fields.keys() & {"LICENSE", "LICENCE"}:
        raise ValueError("unconfirmed recording licence")
    if (fields.get("LANGUAGE") != "eng" or not fields.get("TITLE") or not fields.get("AUTHOR")
            or fields["AUTHOR"] != fields.get("ARTIST")):
        raise ValueError("missing English recording or conflicting credits")
    return fields


def captions(text: str) -> list[f.Cue]:
    cues = []
    # A blank first line of caption text is not a separator. Require a new numbered timing block.
    for block in re.split(r"\n[ \t]*\n+(?=\d+\n[^\n]*-->)", text.replace("\r", "").strip()):
        index, timing, *lines = block.splitlines()
        start, end = (f.timestamp(t.strip().replace(",", ".")) for t in timing.split("-->"))
        if (not index.isdigit() or not lines or any("-->" in line for line in lines)
                or (cues and start < cues[-1].start) or start >= end):
            raise ValueError("invalid or unordered SRT cue")
        value = html.unescape(re.sub(r"<[^>]*>", "", " ".join(lines)))
        cues.append(f.Cue(start, end, " ".join(value.split())))
    return cues


def windows(cues: list[f.Cue], duration: int, excluded: Counter):
    """Leave empty barriers in place. Otherwise joining adjacent captions could bridge another voice."""
    stop = duration - 120_000
    for cue in cues:
        if cue.start >= 90_000 and (HANDOVER.search(cue.text) or f.QUESTIONS.search(cue.text)):
            stop = min(stop, cue.start - 2500)
            break
    marked = [c for c in cues if MARKED.search(c.text) or f.TURN.search(c.text)]
    filtered = []
    i = 0
    for c in cues:
        while i < len(marked) and marked[i].end + 2500 <= c.start:
            i += 1
        rate = 1000 * len(c.text.split()) / (c.end - c.start)
        if (c.start < 120_000 or c.end > stop or (i < len(marked) and c.end > marked[i].start - 2500)
                or not 900 <= c.end - c.start <= 12_000 or not 0.8 <= rate <= 4.8):
            c = f.Cue(c.start, c.end, "")
        filtered.append(c)
    yield from f.proposals(filtered, duration, excluded)


def aligned(cues: list[f.Cue], pin: dict, duration: int, excluded: Counter):
    """The SRT follows the video, not necessarily the Opus file. Cut in the audio clock."""
    if not 0 <= duration - int(pin["opus_s"]) * 1000 <= 1000:
        raise ValueError(f"duration differs from the Opus listing: {pin['event']}")
    delta = int(pin["offset_ms"])
    for cue in windows(cues, int(pin["video_s"]) * 1000, excluded):
        start, end = cue.start + delta, cue.end + delta
        if not 0 <= start < end <= duration:
            raise ValueError("corrected cue outside recording")
        yield f.Cue(start, end, cue.text)


def publish(path: Path, content: bytes | bytearray | memoryview, download: bool) -> None:
    if download:
        f.save(path, content)
    elif f.digest(path) != hashlib.sha256(content).hexdigest():
        raise ValueError(f"different extraction: {path.name}")


def extract(pin: dict, ffmpeg: str, download: bool, seen: set[str]) -> tuple[list[dict], dict]:
    event = pin["event"]
    media = source(event + ".opus", pin["audio"], pin["opus"], download)
    subtitle = source(event + ".en.srt", pin["subtitle"], pin["captions"], download)
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-threads", "1", "-xerror", "-i", media]
    tags = credits(subprocess.check_output([*cmd, "-map_metadata", "0:s:a:0", "-f", "ffmetadata", "-"], text=True))
    person = re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", tags["AUTHOR"].casefold()))
    speaker = "congress:" + hashlib.sha256(person.encode()).hexdigest()
    raw = memoryview(subprocess.check_output([
        *cmd, "-filter_threads", "1", "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-",
    ]))
    duration = len(raw) // f.BYTES_PER_MS
    cues = captions(subtitle.read_text(encoding="utf-8-sig"))
    excluded = Counter()
    rows = []
    for cue in aligned(cues, pin, duration, excluded):
        reason = f.label_issue(cue, re.findall(r"\w+", cue.text.casefold()))
        if reason:
            excluded[reason] += 1
            continue
        pcm = raw[cue.start * f.BYTES_PER_MS:cue.end * f.BYTES_PER_MS]
        if f.speech_fraction(pcm) < 0.45:
            excluded["low_speech"] += 1
            continue
        data = f.wav_bytes(pcm)
        checksum = hashlib.sha256(data).hexdigest()
        if checksum in seen:
            raise ValueError("repeated speech excerpt")
        seen.add(checksum)
        uid = f"congress-{event}-{cue.start:07d}-{cue.end:07d}"
        path = ROOT / "audio" / (uid + ".wav")
        publish(path, data, download)
        rows.append({
            "id": uid, "session_id": "congress:" + event, "speaker_id": speaker, "split": "evaluation",
            "start_ms": cue.start, "end_ms": cue.end, "audio_s": (cue.end - cue.start) / 1000,
            "audio_path": str(path), "audio_bytes": len(data), "audio_sha256": checksum, "reference": cue.text,
        })
    if not rows:
        raise ValueError(f"no eligible speech: {event}")
    return rows, {**pin, "metadata": tags, "bytes": media.stat().st_size, "speaker_id": speaker,
                  "duration_ms": duration, "cues": len(cues), "excluded": excluded, "clips": len(rows)}


def prepare(download: bool) -> None:
    import imageio_ffmpeg

    if f.digest(INVENTORY) != INDEX_SHA256:
        raise ValueError("different lecture inventory")
    if download:
        for name in ("sources", "audio"):
            (ROOT / name).mkdir(parents=True, exist_ok=True)
    source(NOTICE, MIRROR + NOTICE, NOTICE_SHA256, download)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    seen, speakers, sources = set(), set(), []
    content = bytearray()
    with INVENTORY.open() as stream:
        for pin in csv.DictReader(stream, delimiter="\t"):
            rows, note = extract(pin, ffmpeg, download, seen)
            if note["speaker_id"] in speakers:
                raise ValueError("repeated presenter credit")
            speakers.add(note["speaker_id"])
            sources.append(note)
            for row in rows:
                content.extend((json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode())
    proof = {
        "inventory": INDEX_SHA256, "ffmpeg": imageio_ffmpeg.get_ffmpeg_version(), "sources": sources,
        "attribution": "Chaos Computer Club e.V. and the credited presenters. Captions: C3Subtitles contributors. "
                       "See the original tags, source links, DOIs and captions for individual credits.",
        "license": LICENSE, "notice": NOTICE_SHA256, "subtitle_project": "https://c3subtitles.de/",
        "changes": "Mono 16 kHz PCM16 excerpts, caption times mapped to the Opus clock, adjacent cues joined, "
                   "markup removed and whitespace folded. "
                   "Editorial captions only. Use for evaluation, not training.",
        "clips": len(seen), "manifest": hashlib.sha256(content).hexdigest(),
    }
    publish(ROOT / "evaluation.jsonl", content, download)
    publish(ROOT / "provenance.json", (json.dumps(proof, sort_keys=True, indent=2) + "\n").encode(), download)
    print(len(speakers), "programme credits;", len(seen), "evaluation clips;", proof["manifest"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("acquire", "verify"))
    prepare(parser.parse_args().action == "acquire")
