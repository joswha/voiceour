import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import desktop_tasks as tasks  # noqa: E402


def test_one_repeated_recording_or_protected_instruction_excludes_all_five_takes():
    groups = {k: [[f"item-{k}-{n}", f"audio-{k}-{n}", 100] for n in range(5)] for k in "abcde"}
    groups["a"][2][1] = groups["e"][1][1]
    prompts = ["Use the editor here.", "Write the backup now.", "Use the open window.",
               "Remove the trailing spaces.", "Change the desktop background."]
    rows = [{"id": k, "instruction": v} for k, v in zip(groups, prompts, strict=True)]
    found = tasks.select(rows, groups, dict.fromkeys(groups, "os"),
                         {3: {tasks.q.digest(b"write the backup")}}, {2: {tasks.q.digest(b"open window")}})
    assert [item["task"] for item in found] == ["d"]
    assert found[0]["takes"] == groups["d"]


def test_packet_length_padding_and_tags_do_not_hide_a_damaged_final_frame():
    # MPEG-1, 128 kbit/s, 44.1 kHz. A padded frame is one byte longer.
    tag = b"ID3\x04\x00\x00\x00\x00\x00\x03abc"
    plain = b"\xff\xfb\x90\xc4" + bytes(413)
    padded = b"\xff\xfb\x92\xc4" + bytes(414)
    assert tasks.packet_issues(tag + plain + padded + b"TAG" + bytes(125)) == []
    assert tasks.packet_issues(plain + padded[:-24] + padded + plain) == ["gap"]
    assert tasks.packet_issues(tag + plain + padded[:-1]) == ["overrun"]
    assert tasks.packet_issues(plain + plain[:3] + b"\x00" + plain[4:]) == ["format_change"]


def test_failed_decode_and_cross_task_pcm_copies_withhold_siblings_but_preserve_exposures():
    rows = [{"audio_sha256": f"{k}-{j}", "audio_path": "audio", "recording_id": k, "issues": []}
            for k in "abcd" for j in range(5)]
    del rows[0]["audio_path"]
    rows[0]["issues"] = ["decode", "gap"]
    rows[6]["audio_sha256"] = rows[14]["audio_sha256"]
    tasks.admit(rows)
    assert rows[0]["audio_sha256"] == "a-0"
    assert rows[6]["issues"] == rows[14]["issues"] == ["duplicate_pcm"]
    assert [r["admitted"] for r in rows] == [False] * 15 + [True] * 5


def test_offline_verification_never_writes_or_replaces_a_source(tmp_path):
    path = tmp_path / "source.mp3"
    with pytest.raises(FileNotFoundError):
        tasks.source(path, "", 6, False, tasks.q.digest(b"source"))
    path.write_bytes(b"other!")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        tasks.source(path, "", 6, False, tasks.q.digest(b"source"))
    assert path.read_bytes() == b"other!"
