import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import channels  # noqa: E402


def test_match_ignores_only_microphone_not_speaker_or_boundaries():
    value = channels.interval("AMI_session_H01_reader_00012_00078")
    assert value == channels.interval("AMI_session_sdm_reader_00012_00078")
    assert value != channels.interval("AMI_session_sdm_reader_00012_00079")
    assert value != channels.interval("AMI_session_sdm_other_00012_00078")
    with pytest.raises(ValueError, match="interval"):
        channels.interval("AMI_session_H01_reader_00012")


def test_repeated_speakers_connect_meetings_across_an_indirect_bridge():
    connected = [{"recording_id": meeting, "speaker_id": speaker}
                 for meeting, speaker in [("m1", "a"), ("m3", "b"), ("m2", "a"), ("m2", "b")]]
    with pytest.raises(ValueError, match="disjoint"):
        channels.partition(connected)
    rows = [*connected, {"recording_id": "m4", "speaker_id": "c"}]
    channels.partition(rows)
    assert len({r["component"] for r in connected}) == 1
    assert {r["role"] for r in connected} == {"learn", "check"} - {rows[-1]["role"]}
    previous = [r["role"] for r in rows]
    channels.partition(rows[::-1])
    assert previous == [r["role"] for r in rows]


def test_mismatched_training_transcripts_are_not_paired():
    far = {"recording_id": "ami:m", "speaker_id": "ami:s", "reference": "keep this setting"}
    close = {"meeting_id": "m", "speaker_id": "s", "audio_id": "AMI_m_H00_s_10_20", "text": "change this setting"}
    with pytest.raises(ValueError, match="transcript"):
        channels.counterpart(far, close, "train", False)
