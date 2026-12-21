import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import congress as c  # noqa: E402
import congress_score as score  # noqa: E402

CREDIT = "AUTHOR=Speaker\\; One\nARTIST=Speaker\\; One\nLANGUAGE=eng\nTITLE=A lecture\n"
GRANT = "COPYRIGHT=Licensed to the public under https://creativecommons.org/licenses/by/4.0/\n"


def test_licence_in_description_or_conflicting_stream_metadata_cannot_clear_a_recording():
    assert c.credits(CREDIT + GRANT)["AUTHOR"] == "Speaker; One"
    for tags in ("", "description=Synopsis\\\n" + GRANT, GRANT * 2, GRANT.replace("/by/", "/by-nc/"),
                 GRANT + "LICENSE=CC BY-SA\n"):
        with pytest.raises(ValueError):
            c.credits(CREDIT + tags)
    for tags in (CREDIT.replace("eng", "deu"), CREDIT.replace("ARTIST=Speaker", "ARTIST=Translator")):
        with pytest.raises(ValueError):
            c.credits(tags + GRANT)


def test_srt_runs_stop_at_handover_and_leave_a_buffer_around_dialogue():
    lines = ["In the first section", "we <i>read</i>\nthe example & test.", "Next comes the diagram.",
             "*applause*", "We check the chart.", "This example is independent.", "Herald: Time to stop.",
             "An unmarked audience response."]
    text = "\n\n".join(f"{i + 1}\n00:02:{i * 4:02d},000 --> 00:02:{i * 4 + 4:02d},000\n{line}"
                       for i, line in enumerate(lines))
    cues = c.captions(text.replace("\n", "\r\n"))
    assert list(c.windows(cues, 600_000, Counter())) == [
        c.f.Cue(120_000, 128_000, "In the first section we read the example & test."),
    ]


def test_empty_first_text_line_preserves_the_following_speaker_mark():
    first = "1\n00:04:00,000 --> 00:04:03,000\n\nHerald: One more thing."
    more = "00:04:03,000 --> 00:04:08,000\nThis is the next speaker."
    cues = c.captions(f"{first}\n\n2\n{more}")
    assert cues[0] == c.f.Cue(240_000, 243_000, "Herald: One more thing.")
    assert not list(c.windows(cues, 500_000, Counter()))
    with pytest.raises(ValueError, match="invalid or unordered"):
        c.captions(f"{first}\n\n{more}")


def test_omitted_video_intro_shifts_excerpts_but_not_speaker_turn_checks():
    pin = {"event": "test", "video_s": 520, "opus_s": 505, "offset_ms": -15_043}
    cues = [c.f.Cue(121_000, 126_000, "The next item is a graph."), c.f.Cue(130_000, 135_000, "Any questions?")]
    assert list(c.aligned(cues, pin, 505_012, Counter())) == [c.f.Cue(105_957, 110_957, cues[0].text)]
    with pytest.raises(ValueError, match="Opus listing"):
        list(c.aligned(cues, pin, 520_000, Counter()))
    with pytest.raises(ValueError, match="outside recording"):
        list(c.aligned(cues, {**pin, "offset_ms": -125_000}, 505_012, Counter()))


def test_failed_timing_cannot_be_bridged_by_the_adjacent_cues():
    cues = [c.f.Cue(122_000, 125_000, "This is the first"), c.f.Cue(125_000, 125_300, "short"),
            c.f.Cue(125_300, 128_300, "This is the last")]
    assert list(c.windows(cues, 500_000, Counter())) == [cues[0], cues[2]]
    with pytest.raises(ValueError):
        c.captions("1\n00:02:01,000 --> 00:02:00,000\nReversed timestamps")


def test_offline_check_never_repairs_missing_or_corrupted_excerpts(tmp_path):
    path = tmp_path / "audio.wav"
    with pytest.raises(FileNotFoundError):
        c.publish(path, b"expected", False)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="different extraction"):
        c.publish(path, b"expected", False)
    assert path.read_bytes() == b"changed"


def test_repeated_terms_only_count_once_per_clip_and_first_use_resets_between_talks():
    rows = [
        {"id": "a", "session_id": "one", "start_ms": 0, "end_ms": 5000, "reference": "Try LLVM and LLVM again."},
        {"id": "b", "session_id": "one", "start_ms": 5000, "end_ms": 9000, "reference": "Use LLVM with glibc."},
        {"id": "c", "session_id": "two", "start_ms": 0, "end_ms": 3000, "reference": "Try LLVM."},
    ]
    results = [
        {"id": "a", "arms": {"stock": "Try the compiler.", "new": "Try llvm and Redis."}},
        {"id": "b", "arms": {"stock": "Use LLVM with glibc.", "new": "Use LLVM."}},
        {"id": "c", "arms": {"stock": "Try llvm and Redis.", "new": "Try llvmx and Redis."}},
    ]
    terms = {"llvm", "glibc", "redis"}
    table = score.tally(rows, results, terms, {"glibc"})
    assert table["by_talk"]["one"]["new"]["first"] == 2
    counts = table["counts"]["new"]
    assert (counts["distinctive"], counts["missed_distinctive"]) == (4, 2)
    assert (counts["first"], counts["missed_first"]) == (3, 2)
    assert (counts["gained"], counts["lost"]) == (1, 2)
    assert (counts["unsupported"], counts["new_unsupported"]) == (2, 1)
    for bad in (results[:-1], results[::-1], [*results[:2], {"id": "c", "arms": {"stock": ""}}]):
        with pytest.raises(ValueError):
            score.tally(rows, bad, terms, {"glibc"})
