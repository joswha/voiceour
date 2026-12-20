import hashlib
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import fosdem as f  # noqa: E402


def event(eid, person, name):
    slug = f"fosdem-2025-{eid}-topic"
    return ET.fromstring(f"""
        <event id="{eid}"><language>en</language><type>devroom</type><slug>{slug}</slug>
          <persons><person id="{person}">{name}</person></persons><track slug="testing"/>
          <links><link href="{f.VIDEO}room/{slug}.av1.webm"/><link href="{f.VIDEO}room/{slug}.vtt"/></links>
        </event>""")


@pytest.mark.parametrize("person,name", [(10, "Another spelling"), (20, "  ALEX  Developer ")])
def test_programme_collisions_cannot_cross_the_split(person, name):
    events = {"1": event(1, 10, "Alex Developer"), "2": event(2, person, name)}
    pins = [{"event_id": str(i), "split": split, "webm": "a" * 64, "vtt": "b" * 64}
            for i, split in enumerate(("dev", "train"), 1)]
    with pytest.raises(ValueError, match="repeated talk or programme speaker"):
        f.partition(events, pins)


def test_refuses_a_second_presenter_or_a_caption_from_another_talk():
    talk = event(1, 10, "Alex")
    ET.SubElement(talk.find("persons"), "person", id="20").text = "Taylor"
    with pytest.raises(ValueError, match="single named"):
        f.programme(talk)
    talk = event(1, 10, "Alex")
    talk.findall("links/link")[1].set("href", f"{f.VIDEO}room/fosdem-2025-2-topic.vtt")
    with pytest.raises(ValueError, match="recording and VTT pair"):
        f.programme(talk)


def test_recording_licence_is_not_the_site_footer_or_a_line_in_the_synopsis():
    talk = f.programme(event(1, 10, "Alex"))
    tags = f"EVENT=FOSDEM 2025\nURL={talk['source']}\nSPEAKERS=Alex\n"
    for suffix in ("", "LICENSE=CC BY-SA", "LICENSE=CC BY\nLICENSE=CC BY-NC", "SYNOPSIS=Example\\\nLICENSE=CC BY"):
        with pytest.raises(ValueError, match="LICENSE|CC BY"):
            f.recording_tags(talk, tags + suffix)
    with pytest.raises(ValueError, match="listed event"):
        f.recording_tags(talk, tags.replace("Alex", "Taylor") + "LICENSE=CC BY")
    ET.SubElement(t := event(1, 10, "Alex"), "abstract").text = "Recording licensed under CC-BY-NC"
    with pytest.raises(ValueError, match="rights notice"):
        f.programme(t)


def test_partial_overlap_and_possible_dialogue_break_a_run_without_spanning_unlabelled_audio():
    cues = f.captions("""WEBVTT

01:02.000 --> 01:05.000
We run the first
part

01:05.000 --> 01:08.500
two voices

01:08.000 --> 01:10.000
overlapping

01:10.000 --> 01:12.000
we start again

00:01:12.000 --> 00:01:15.800
on this machine.

01:15.800 --> 01:16.400
- A question!

01:16.400 --> 01:19.000
next steps

02:07.000 --> 02:10.000
Any questions?

02:10.000 --> 02:18.000
I'm in the audience and I wanted to know...
""")
    excluded = Counter()
    assert list(f.proposals(cues, 240_000, excluded)) == [
        f.Cue(62_000, 65_000, "We run the first part"),
        f.Cue(70_000, 75_800, "we start again on this machine."),
        f.Cue(76_400, 79_000, "next steps"),
    ]
    assert excluded == {"overlap": 2, "empty_or_possible_turn": 1, "opening_or_tail": 2}


def test_verification_binds_interval_to_pcm_frame_count_and_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(f, "ROOT", tmp_path)
    (tmp_path / "audio").mkdir()
    talk = dict(f.programme(event(1, 10, "Alex")), split="dev", source_sha256="1" * 64, source_frames=120 * 16_000)
    clip = "fosdem-2025-1-0060000-0063000"
    path = tmp_path / "audio" / f"{clip}.wav"
    row = {**f.identity(talk), "id": clip, "audio_path": str(path), "start_ms": 60_000, "end_ms": 63_000,
           "audio_s": 3, "reference": "five words here in all", "label_source": f.LABEL}
    for n in (48_000, 47_999):
        data = f.wav_bytes(bytes(n * 2))
        path.write_bytes(data)
        row.update(audio_bytes=len(data), audio_sha256=hashlib.sha256(data).hexdigest())
        if n == 48_000:
            f.verify_clip(row, talk, 60_000)
            with pytest.raises(ValueError, match="interval"):
                f.verify_clip(row, talk, 60_001)
            with path.open("r+b") as changed:
                changed.seek(-1, 2)
                changed.write(b"1")
            with pytest.raises(ValueError, match="changed audio"):
                f.verify_clip(row, talk, 0)
        else:
            with pytest.raises(ValueError, match="length"):
                f.verify_clip(row, talk, 0)


def test_programme_spelling_does_not_import_a_repository_owners_handle():
    talk = event(1, 10, "Alex")
    ET.SubElement(talk, "title").text = "Using mytool: a Ceph overview"
    ET.SubElement(talk, "abstract").text = "<p>Building with Ceph and its API.</p>"
    ET.SubElement(talk.find("links"), "link", href="https://github.com/TestOwner/mytool")
    hints = f.training_hints(talk)
    assert {"mytool", "Ceph", "API"} <= set(hints)
    assert "TestOwner" not in hints and "Alex" not in hints


def test_resume_cannot_replace_clips_already_used_in_another_pass(tmp_path):
    clip = tmp_path / "clip.wav"
    original = f.wav_bytes(bytes(48_000 * 2))
    f.save(clip, original)
    with pytest.raises(ValueError, match="different output"):
        f.save(clip, f.wav_bytes(b"01" * 48_000))
    assert clip.read_bytes() == original


def test_caption_review_removes_the_entire_session_and_preserves_other_row_bytes():
    lines = [
        b'{"id":"a", "session_id":"same", "start_ms":0}\n',
        b'{"id": "b", "session_id": "other", "start_ms":5000}\n',
        b'{"id":"c", "session_id":"same", "start_ms":5000}\n',
        b'{"id":"d", "session_id":"same", "start_ms":8000}\n',
    ]
    excluded = {"same": {"start_ms": 5000, "reason": "possible microphone handover"}}
    data, ids = f.select(lines, excluded)
    assert ids == ["b"] and data == lines[1]
    with pytest.raises(ValueError, match="timestamps"):
        f.select(lines[:2], excluded)
