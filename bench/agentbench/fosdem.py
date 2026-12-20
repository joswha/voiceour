"""W11 FOSDEM 2025 feasibility pilot. Run from the repository root:

    uv --no-config run --no-project --python 3.12 --with imageio-ffmpeg==0.6.0 --with webrtcvad-wheels==2.0.14 \
        python bench/agentbench/fosdem.py --download
    python3 bench/agentbench/fosdem.py --verify

Use eligible-train.jsonl and eligible-dev.jsonl, NOT the unfiltered train/dev pools. eligibility.json lists
the corresponding IDs and the whole sessions excluded on caption review. These are still weak labels.

Omit --download to rebuild from the cached originals. No recognition, playback or speaker identification.
The TSV fixes a purposive software sample by programme ID, including whole-talk partitions chosen before slicing.
One listed presenter and the middle of a talk are proxies for a monologue, not proof: no diarization. VTT labels
are uncorrected Whisper tiny output, never evaluation truth. Keep provenance.json with the clips. Internal only:
the speaker manual mentions share-alike despite the per-recording CC BY tags and archive CC BY 2.0 BE notice.
"""

import argparse
import csv
import hashlib
import html
import io
import json
import re
import subprocess
import time
import wave
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path("benchmarks/data/agentbench/w11/fosdem")
INVENTORY = Path(__file__).with_suffix(".tsv")
ARCHIVE = "https://archive.fosdem.org/2025/"
VIDEO = "https://video.fosdem.org/2025/"
LICENCE = "https://creativecommons.org/licenses/by/2.0/be/"
NOTICE = "This work is licensed under the Creative Commons Attribution 2.0 Belgium Licence."
DOCUMENTS = {
    "schedule.xml": (ARCHIVE + "schedule/xml", "958c70712f080ba4e55a35f9eb6bbec9e00c7e4482f7e2724d894ccc3cb45d94"),
    "archive.html": (VIDEO, "4af27ff736122d47f205cb9c0f6eda187b21e768159f5b69d52e6360cae86fab"),
    "FAQ.txt": (VIDEO + "FAQ.txt", "03ab6c10797319e26b134a6c291c74414f52ac93303028cd5ee1832bf59e4589"),
    "call.html": (ARCHIVE + "news/2024-11-03-call-for-presentations/",
                  "211f7555f5c666c7d6a5223e6728d4e70da6638341d69a44c4c97c2664d45911"),
    "speaker.html": (ARCHIVE + "manuals/program/speaker/",
                     "1af86e57fe837e9e9d02a219323363bb75f638ff38d07981e689afeba7e7bd67"),
}
SPLITS = ("dev", "train")
RATE = 16_000
BYTES_PER_MS = RATE * 2 // 1000
LABEL = "FOSDEM Whisper tiny VTT (provisional)"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def acquire(path, url, download, pin=None):
    """One connection at a time; resume partial media on the next explicit --download, never trust its prefix."""
    if not path.exists():
        if not download:
            raise FileNotFoundError(f"missing {path}; run with --download")
        part = path.with_name(path.name + ".part")
        time.sleep(0.8)
        subprocess.run([
            "curl", "-q", "-fsSL", "--proto", "=https", "--max-redirs", "4", "--connect-timeout", "20",
            "--max-time", "240", "--max-filesize", "480000000" if path.suffix == ".webm" else "5000000",
            "--continue-at", "-", "--output", part, url,
        ], check=True)
        if pin and digest(part) != pin:
            part.unlink()
            raise ValueError(f"download is not the pinned {url}")
        part.replace(path)
    elif pin and digest(path) != pin:
        raise ValueError(f"cached file changed: {path}")
    return path


def programme(event):
    """The schedule must link both files of this exact event, not a talk with a similar title."""
    speakers = event.findall("persons/person")
    slug, eid = event.findtext("slug"), event.get("id")
    if (event.findtext("language") != "en" or event.findtext("type") != "devroom" or len(speakers) != 1
            or not speakers[0].get("id") or not (speakers[0].text or "").strip()
            or not slug.startswith(f"fosdem-2025-{eid}-")):
        raise ValueError(f"{eid}: expected a single named English developer-room presenter")
    if re.search(r"\bCC[- ]BY|creative commons|all rights reserved|no recording|do not record|no derivatives",
                 ET.tostring(event, encoding="unicode"), re.I):
        raise ValueError(f"{eid}: separate rights notice; exclude pending review")
    links = {link.get("href") for link in event.findall("links/link")}
    matches = [url for url in links if re.fullmatch(re.escape(VIDEO) + r"[a-z0-9]+/" + re.escape(slug) + r"\.av1\.webm",
                                                   url)]
    if len(matches) != 1 or (vtt := matches[0].removesuffix(".av1.webm") + ".vtt") not in links:
        raise ValueError(f"{eid}: no unique official recording and VTT pair")
    speaker = speakers[0]
    return {
        "event_id": eid, "session_id": f"fosdem-2025-{eid}", "speaker_id": f"fosdem-2025:{speaker.get('id')}",
        "speaker": speaker.text, "title": event.findtext("title"), "track": event.find("track").get("slug"),
        "scheduled": event.findtext("duration"), "event_page": ARCHIVE + f"schedule/event/{slug}/",
        "source": matches[0], "vtt": vtt, "listing": matches[0].rsplit("/", 1)[0] + "/",
    }


def partition(events, pins):
    """Refuse repeated programme IDs *or* names before looking at any clips or captions."""
    seen, talks = set(), []
    for pin in pins:
        source = programme(events[pin["event_id"]])
        keys = {source["session_id"], source["speaker_id"], " ".join(source["speaker"].casefold().split())}
        if seen & keys:
            raise ValueError(f"{source['session_id']}: repeated talk or programme speaker")
        if pin["split"] not in SPLITS or not all(re.fullmatch("[0-9a-f]{64}", pin[k]) for k in ("webm", "vtt")):
            raise ValueError(f"invalid inventory entry for {source['session_id']}")
        seen.update(keys)
        talks.append({**source, "split": pin["split"], "source_sha256": pin["webm"], "vtt_sha256": pin["vtt"]})
    if {t["split"] for t in talks} != set(SPLITS):
        raise ValueError("need independent development and training talks")
    return talks


def check_listing(talk, listing):
    if (NOTICE not in listing or 'rel="license" href="http://creativecommons.org/licenses/by/2.0/be/deed.en"'
            not in listing or any(f'href="{talk[k].rsplit("/", 1)[1]}"' not in listing for k in ("source", "vtt"))):
        raise ValueError(f"{talk['session_id']}: missing recording, subtitle or archive licence")


def recording_tags(talk, metadata):
    """FFmetadata escapes #, ;, =, backslashes and embedded newlines. Never read a synopsis line as a tag."""
    fields = {}
    for line in metadata.replace("\\\n", " ").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.upper() in {"LICENSE", "EVENT", "URL", "SPEAKERS", "TITLE"}:
            if key.upper() in fields:
                raise ValueError(f"{talk['session_id']}: conflicting {key} tags")
            fields[key.upper()] = re.sub(r"\\([#;=\\])", r"\1", value)
    if fields.get("LICENSE") != "CC BY":
        raise ValueError(f"{talk['session_id']}: no explicit CC BY recording tag; exclude")
    if (fields.get("EVENT") != "FOSDEM 2025" or fields.get("URL") != talk["source"]
            or fields.get("SPEAKERS") != talk["speaker"]):
        raise ValueError(f"{talk['session_id']}: recording does not match the listed event and presenter")
    return fields


def training_hints(event):
    """Possible software spellings, from the programme only. Never put them into a recognition manifest."""
    token = re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:[-._][A-Za-z0-9]+)*(?:\+\+|#)?")
    title = token.findall(event.findtext("title"))
    abstract = html.unescape(re.sub(r"<[^>]*>", " ", event.findtext("abstract", "")))
    track = event.findtext("track")
    counts = Counter(title + token.findall(re.sub(r"https?://\S+", " ", abstract)) + token.findall(track))
    # A title spelling (including a lowercase project name) may recur in a project link. Never visit
    # links or import handles and other names from URLs. Exclude FOSDEM's own title-derived links.
    links = " ".join(link.get("href") for link in event.findall("links/link")
                     if "fosdem.org" not in link.get("href")).casefold()
    linked = {word for word in re.findall("[a-z0-9]+", links) if len(word) >= 4}
    candidates = [s for s in counts if 2 <= len(s) <= 48 and (
        re.search(r"[A-Z\d+#._]", s[1:]) or s == track
        or (s in title and (s.casefold() in linked or (counts[s] > 1 and (s[0].isupper() or "-" in s)))))]
    return sorted(candidates, key=lambda s: (-counts[s], s))[:24]


@dataclass(frozen=True)
class Cue:
    start: int
    end: int
    text: str


def timestamp(value):
    match = re.fullmatch(r"(?:(\d{2,}):)?([0-5]\d):([0-5]\d)\.(\d{3})", value)
    if not match:
        raise ValueError(f"malformed VTT time {value!r}")
    h, m, s, ms = map(int, match.groups("0"))
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def captions(text):
    blocks = re.split(r"\n[ \t]*\n+", text.removeprefix("\ufeff").replace("\r\n", "\n").strip())
    if blocks[0] != "WEBVTT" or len(blocks) < 2:
        raise ValueError("expected a nonempty FOSDEM WebVTT file")
    cues = []
    for block in blocks[1:]:
        lines = block.splitlines()
        if lines[0].isdigit():
            lines = lines[1:]
        start, end = map(timestamp, lines[0].split(" --> "))
        if cues and start < cues[-1].start:
            raise ValueError("out-of-order VTT timestamps")
        cues.append(Cue(start, end, " ".join(" ".join(lines[1:]).split())))
    return cues


QUESTIONS = re.compile(r"\b(?:any questions|time for questions|take (?:some |your )?questions|questions from "
                       r"(?:the )?audience|thank you (?:very much )?for (?:your attention|listening))\b", re.I)
TURN = re.compile(r"(?:^[-–—>]|<v\b|\[|\]|♪|\b(?:speaker \d+|audience|moderator):|\b(?:pass|use) the mic\b)", re.I)


def proposals(cues, duration_ms, excluded):
    """Use complete adjacent cues, dropping both sides of overlaps. Never bridge excluded speech or a long gap."""
    first = max(60_000, duration_ms // 20)
    last = min([4 * duration_ms // 5, *(c.start for c in cues if c.start >= duration_ms // 2
                                      and QUESTIONS.search(c.text))])
    group, previous_end = [], 0
    for i, cue in enumerate(cues):
        reason = None
        if cue.end <= cue.start or cue.end > duration_ms:
            reason = "invalid_time"
        elif cue.start < previous_end or (i + 1 < len(cues) and cue.end > cues[i + 1].start):
            reason = "overlap"
        elif cue.start < first or cue.end > last:
            reason = "opening_or_tail"
        elif not cue.text or TURN.search(cue.text):
            reason = "empty_or_possible_turn"
        elif cue.end - cue.start > 12_000:
            reason = "long_cue"
        previous_end = max(previous_end, cue.end)
        if group and (reason or cue.start - group[-1].end > 400 or cue.end - group[0].start > 12_000):
            yield merged(group)
            group = []
        if reason:
            excluded[reason] += 1
            continue
        group.append(cue)
        elapsed = cue.end - group[0].start
        if elapsed >= 8000 or (elapsed >= 4000 and cue.text.endswith((".", "?", "!"))):
            yield merged(group)
            group = []
    if group:
        yield merged(group)


def merged(group):
    return Cue(group[0].start, group[-1].end, " ".join(c.text for c in group))


def label_issue(cue, words):
    ms = cue.end - cue.start
    if ms < 2500 or len(words) < 5:
        return "short"
    if not 0.8 * ms <= 1000 * len(words) <= 4.8 * ms:
        return "implausible_word_rate"
    if len(set(words)) < 0.4 * len(words) or re.search(r"\b(\w+)(?:\s+\1){3}\b", " ".join(words)):
        return "repetitive"
    if sum(w.isascii() for w in words) < 0.85 * len(words):
        return "non_ascii_heavy"
    return None


def speech_fraction(pcm):
    """Voice activity only, not diarization. Reset the detector between clips."""
    import webrtcvad

    vad, step = webrtcvad.Vad(2), 30 * BYTES_PER_MS
    frames = len(pcm) // step
    active = sum(vad.is_speech(pcm[i:i + step], RATE) for i in range(0, frames * step, step))
    return round(active / frames, 4)


def wav_bytes(pcm):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        w.writeframes(pcm)
    return buf.getbuffer()


def identity(talk):
    return {key: talk[key] for key in ("session_id", "speaker_id", "source", "source_sha256", "track", "split")}


def save(path, data):
    if path.exists():
        if path.stat().st_size != len(data) or digest(path) != hashlib.sha256(data).hexdigest():
            raise ValueError(f"different output already exists: {path}")
        return
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    part.replace(path)


def extract(talk, media, vtt, ffmpeg, seen):
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-threads", "1"]
    tags = subprocess.check_output([*cmd, "-i", media, "-f", "ffmetadata", "-"], text=True)
    talk["recording_tags"] = recording_tags(talk, tags)
    cues = captions(vtt.read_text())
    words = re.findall(r"[a-z]+", " ".join(c.text for c in cues).lower())
    common = set("a an the is that of to it we you and in for on this so".split())
    if len(words) < 600 or sum(w in common for w in words) < 0.12 * len(words):
        raise ValueError(f"{vtt}: sparse or possibly non-English captions")
    raw = memoryview(subprocess.check_output([
        *cmd, "-xerror", "-filter_threads", "1", "-copyts", "-i", media, "-map", "0:a:0", "-vn", "-ac", "1",
        "-af", "aresample=16000:async=1:first_pts=0", "-c:a", "pcm_s16le", "-f", "s16le", "-",
    ]))
    dropped, skipped, rows = Counter(), Counter(), []
    for cue in proposals(cues, len(raw) // BYTES_PER_MS, dropped):
        words = re.findall(r"\w+", cue.text.casefold())
        reason = label_issue(cue, words)
        if reason:
            skipped[reason] += 1
            continue
        pcm = raw[cue.start * BYTES_PER_MS:cue.end * BYTES_PER_MS]
        voice = speech_fraction(pcm)
        if voice < 0.45:
            skipped["low_speech"] += 1
            continue
        audio = wav_bytes(pcm)
        sha = hashlib.sha256(audio).hexdigest()
        if sha in seen:
            raise ValueError(f"repeated audio in {media}")
        seen.add(sha)
        clip = f"{talk['session_id']}-{cue.start:07d}-{cue.end:07d}"
        path = ROOT / "audio" / f"{clip}.wav"
        save(path, audio)
        rows.append({**identity(talk), "id": clip, "start_ms": cue.start, "end_ms": cue.end,
                     "reference": cue.text, "label_source": LABEL, "speech_fraction": voice,
                     "audio_path": str(path), "audio_bytes": len(audio), "audio_sha256": sha,
                     "audio_s": (cue.end - cue.start) / 1000, "target_terms": [], "forbidden_terms": []})
    if not rows:
        raise ValueError(f"no usable speech in {media}")
    talk.update(source_bytes=media.stat().st_size, vtt_bytes=vtt.stat().st_size, source_frames=len(raw) // 2,
                cues=len(cues), last_cue_ms=cues[-1].end, excluded_cues=dropped, excluded_clips=skipped,
                clips=len(rows), retained_ms=sum(r["end_ms"] - r["start_ms"] for r in rows))
    return rows


def summary(talks, split):
    group = [t for t in talks if t["split"] == split]
    return {
        "talks": len(group), "speakers": len({t["speaker_id"] for t in group}),
        "tracks": len({t["track"] for t in group}), "source_s": sum(t["source_frames"] for t in group) / RATE,
        "source_bytes": sum(t["source_bytes"] for t in group),
        "clips": sum(t["clips"] for t in group), "audio_s": sum(t["retained_ms"] for t in group) / 1000,
        "cues": sum(t["cues"] for t in group),
        **{k: dict(sum((Counter(t[k]) for t in group), Counter())) for k in ("excluded_cues", "excluded_clips")},
    }


def originals(download):
    cache = ROOT / "sources"
    if download:
        cache.mkdir(parents=True, exist_ok=True)
    for name, (url, pin) in DOCUMENTS.items():
        acquire(cache / name, url, download, pin)
    events = {e.get("id"): e for e in ET.parse(cache / "schedule.xml").findall(".//event")}
    with INVENTORY.open() as f:
        talks = partition(events, csv.DictReader(f, delimiter="\t"))
    for talk in talks:
        eid, listing = talk["event_id"], talk["listing"]
        room = acquire(cache / (listing.rstrip("/").rsplit("/", 1)[1] + ".html"), listing, download)
        check_listing(talk, room.read_text())
        talk["listing_sha256"] = digest(room)
        vtt = acquire(cache / f"{eid}.vtt", talk["vtt"], download, talk["vtt_sha256"])
        media = acquire(cache / f"{eid}.webm", talk["source"], download, talk["source_sha256"])
        yield talk, events[eid], media, vtt


def publish(split, rows):
    data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode()
    save(ROOT / f"{split}.jsonl", data)
    return hashlib.sha256(data).hexdigest()


def build(download):
    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    proof = {
        "inventory_sha256": digest(INVENTORY), "ffmpeg": imageio_ffmpeg.get_ffmpeg_version(),
        "documents": {file: {"url": url, "sha256": pin} for file, (url, pin) in DOCUMENTS.items()},
        "archive_notice": NOTICE, "archive_licence": LICENCE,
        "rights": "WebM LICENSE=CC BY; call explicitly includes recordings. Speaker manual says CC BY-SA; "
                  "programme DC.Rights points to https://creativecommons.org/licenses/by-sa/2.0/be/. "
                  "Internal research only; resolve conflicting notices before distribution.",
        "changes": "Opus downmixed and resampled; complete adjacent caption cues joined, whitespace collapsed. "
                   "WebRTC VAD mode 2 on 30 ms frames; at least 45% speech. No diarization or speaker verification.",
        "labels": LABEL + "; not human references. See FAQ.txt.", "sources": {}, "training_hints": {},
    }
    manifests, seen = {s: [] for s in SPLITS}, set()
    (ROOT / "audio").mkdir(parents=True, exist_ok=True)
    for talk, event, media, vtt in originals(download):
        split, sid = talk["split"], talk["session_id"]
        manifests[split].extend(extract(talk, media, vtt, ffmpeg, seen))
        talk["attribution"] = (f"{talk['title']} — {talk['speaker']}, FOSDEM 2025, {talk['event_page']} "
                               f"{talk['source']} CC BY (archive: {LICENCE}); excerpts, converted to mono 16 kHz "
                               "PCM16. See rights notice on CC BY-SA in the speaker manual.")
        proof["sources"][sid] = talk
        if split == "train":
            proof["training_hints"][sid] = training_hints(event)
        print(sid, split, talk["clips"], talk["retained_ms"] / 1000, flush=True)
    proof["summary"] = {s: summary(proof["sources"].values(), s) for s in SPLITS}
    proof["manifest_sha256"] = {s: publish(s, rows) for s, rows in manifests.items()}
    save(ROOT / "provenance.json", (json.dumps(proof, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode())
    return eligibility(proof, verify=False)


# Programme ID -> start (ms) of one retained clip prompting exclusion, reason. Caption review, not
# speaker identification: remove the whole session even if a possible exchange isn't certain.
REVIEW = {
    "4034": (984_600, "Possible audience question and interruption during the example"),
    "4135": (205_920, "Previous presentation and live handover captured in the same recording"),
    "4258": (1_317_000, "Request to repeat an audience question"),
    "4406": (1_136_400, "Microphone passed for questions"),
    "4615": (1_016_000, "Microphone check and possible exchange about positioning"),
    "4618": (1_566_000, "Time check and audience giveaway"),
    "4668": (123_000, "Microphone adjustment with another possible speaker"),
    "4749": (434_680, "Audience questions during the talk"),
    "4987": (210_200, "Same looping caption in four consecutive clips"),
    "5140": (1_467_480, "Moderator transition and questions before the tail cut"),
    "5456": (738_240, "Audience questions on linking"),
    "5462": (899_000, "Possible audience exchange during the example"),
    "5471": (985_040, "Explicit invitation to interrupt throughout the talk"),
    "5502": (1_530_000, "Possible audience reply to a room poll"),
    "5515": (397_000, "Microphone check with possible audience reply"),
    "5549": (1_084_200, "Questions after the presentation ended"),
    "5616": (1_111_000, "Another participant invited to speak"),
    "5720": (1_399_640, "Possible exchange with a helper"),
    "6300": (1_145_200, "Audience question after the presentation ended"),
}


def select(lines, exclusions):
    """Keep the original bytes and order. Every review decision must still match its supporting timestamp."""
    data, ids, found = bytearray(), [], set()
    for line in lines:
        row = json.loads(line)
        sid = row["session_id"]
        if sid in exclusions:
            if row["start_ms"] == exclusions[sid]["start_ms"]:
                found.add(sid)
        else:
            data.extend(line)
            ids.append(row["id"])
    if found != exclusions.keys():
        raise ValueError(f"review timestamps no longer present for {sorted(exclusions.keys() - found)}")
    return data, ids


def eligibility(proof, *, verify):
    """A separate receipt: a teacher run on the original pool stays joinable by ID and manifest hash."""
    def artifact(name, data):
        path = ROOT / name
        sha = hashlib.sha256(data).hexdigest()
        if verify:
            if digest(path) != sha:
                raise ValueError(f"changed eligibility output: {name}")
        else:
            save(path, data)
        return sha

    report = {"manifest_sha256": proof["manifest_sha256"], "eligible_sha256": {}, "eligible_ids": {},
              "excluded_sessions": {}, "summary": {},
              "basis": "Provisional VTT review, not diarization. Session exclusions apply to all its clips."}
    for split in SPLITS:
        talks = [t for t in proof["sources"].values() if t["split"] == split]
        excluded = {}
        for talk in talks:
            if talk["event_id"] in REVIEW:
                ms, reason = REVIEW[talk["event_id"]]
                excluded[talk["session_id"]] = {"start_ms": ms, "reason": reason}
        with (ROOT / f"{split}.jsonl").open("rb") as lines:
            data, ids = select(lines, excluded)
        report["excluded_sessions"][split] = excluded
        report["eligible_ids"][split] = ids
        report["summary"][split] = summary([t for t in talks if t["session_id"] not in excluded], split)
        report["eligible_sha256"][split] = artifact(f"eligible-{split}.jsonl", data)
    if sum(map(len, report["excluded_sessions"].values())) != len(REVIEW):
        raise ValueError("reviewed event absent from the source inventory")
    artifact("eligibility.json", (json.dumps(report, sort_keys=True, indent=2) + "\n").encode())
    return {"eligible": report["summary"], "eligible_sha256": report["eligible_sha256"],
            "unfiltered": proof["summary"], "unfiltered_sha256": proof["manifest_sha256"],
            "inventory_sha256": proof["inventory_sha256"]}


def verify_clip(row, talk, previous_end):
    start, end = row["start_ms"], row["end_ms"]
    clip = f"{talk['session_id']}-{start:07d}-{end:07d}"
    path = ROOT / "audio" / f"{clip}.wav"
    if (identity(row) != identity(talk) or clip != row["id"] or str(path) != row["audio_path"]
            or start < previous_end or not 2500 <= end - start <= 12_000 or end * RATE > talk["source_frames"] * 1000
            or row["audio_s"] != (end - start) / 1000 or not row["reference"].strip() or row["label_source"] != LABEL):
        raise ValueError(f"invalid source or interval for {clip}")
    data = path.read_bytes()
    if len(data) != row["audio_bytes"] or hashlib.sha256(data).hexdigest() != row["audio_sha256"]:
        raise ValueError(f"changed audio: {clip}")
    with wave.open(io.BytesIO(data)) as w:
        if w.getparams()[:4] != (1, 2, RATE, (end - start) * RATE // 1000):
            raise ValueError(f"wrong WAV format or length: {clip}")


def verify():
    """Offline audit: rehash all originals and WAVs without re-encoding, recheck splits and sample counts."""
    proof = json.loads((ROOT / "provenance.json").read_bytes())
    sources = proof["sources"]
    if digest(INVENTORY) != proof["inventory_sha256"]:
        raise ValueError("changed source inventory")
    selected = set()
    for talk, event, _, _ in originals(False):
        sid = talk["session_id"]
        selected.add(sid)
        if not talk.items() <= sources[sid].items():
            raise ValueError(f"changed provenance: {sid}")
        if sources[sid]["recording_tags"].get("LICENSE") != "CC BY":
            raise ValueError(f"unverified recording licence: {sid}")
        if talk["split"] == "train" and proof["training_hints"].get(sid) != training_hints(event):
            raise ValueError(f"changed programme spellings: {sid}")
    training = {s for s in selected if sources[s]["split"] == "train"}
    if selected != sources.keys() or proof["training_hints"].keys() != training:
        raise ValueError("source list or training hint leakage")
    seen, ends, counts, durations = set(), Counter(), Counter(), Counter()
    for split in SPLITS:
        path = ROOT / f"{split}.jsonl"
        if (digest(path) != proof["manifest_sha256"][split]
                or proof["summary"][split] != summary(sources.values(), split)):
            raise ValueError(f"changed {split} manifest or counts")
        with path.open() as f:
            for row in map(json.loads, f):
                sid = row["session_id"]
                if row["split"] != split or row["audio_sha256"] in seen:
                    raise ValueError(f"wrong split or duplicate audio: {row['id']}")
                verify_clip(row, sources[sid], ends[sid])
                seen.add(row["audio_sha256"])
                ends[sid] = row["end_ms"]
                counts[sid] += 1
                durations[sid] += row["end_ms"] - row["start_ms"]
    for sid, talk in sources.items():
        if (counts[sid], durations[sid]) != (talk["clips"], talk["retained_ms"]):
            raise ValueError(f"incomplete talk: {sid}")
    return eligibility(proof, verify=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--download", action="store_true", help="allow downloads of missing pinned sources")
    mode.add_argument("--verify", action="store_true", help="offline verification only")
    args = parser.parse_args()
    result = verify() if args.verify else build(args.download)
    print(json.dumps(result, indent=2))
