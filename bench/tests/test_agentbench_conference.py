"""Weak label guardrails. No media or external model needed."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import conference as c  # noqa: E402

SOURCE = {"split": "train", "audio_s": 4, "reference": "these captions are entirely incorrect"}
GOOD = "Restore the missing token to this class."
BASE = "Restore the missing taken to this class."


def choose(left, right, row=SOURCE, guard=None):
    readings = {"stock": BASE, c.COHERE: left, c.PARAKEET: right}
    return c.label(row, readings, {k: c.words(v) for k, v in readings.items()}, guard or {})


def test_a_caption_cannot_decide_the_target_or_override_a_disagreement():
    assert choose(GOOD, GOOD)[0]["reference"] == GOOD
    assert choose(BASE, GOOD)[0]["reference"] == BASE
    assert choose(None, GOOD) == (None, "no_reading")
    assert choose(GOOD, "Completely different words in this class.")[0] is None
    assert choose(GOOD, GOOD, guard=c.beam.guards([GOOD])) == (None, "held_text")
    with pytest.raises(ValueError, match="training talks"):
        choose(GOOD, GOOD, row={**SOURCE, "split": "dev"})


def pair(i):
    real = {**SOURCE, "id": str(i), "speaker_id": str(i % 3), "audio_sha256": f"{i:064x}", "reference": f"case {i}"}
    fake = {**real, "id": f"tts-{i}", "voice": "kokoro-af_alloy", "audio_sha256": f"{i+1000:064x}"}
    return real, fake


@pytest.mark.parametrize("change", [{"reference": "other words"}, {"split": "dev"}, {"id": "tts-2"},
                                    {"voice": "kokoro-unknown"}, {"voice": "say-Alex"}])
def test_unpaired_or_unlicensed_audio_cannot_enter_synthesis_comparison(change):
    real, fake = pair(1)
    with pytest.raises(ValueError, match="disallowed voice"):
        c.paired([real], [{**fake, **change}])


def test_filter_removes_whole_pairs_before_balancing_and_preserves_every_target(tmp_path):
    real, synth = zip(*(pair(i) for i in range(34)), strict=True)
    synth[2]["audio_s"] = 16.0
    synth[3]["audio_sha256"] = real[0]["audio_sha256"]
    a, b = tmp_path / "real", tmp_path / "synth"
    c.mix.write(a, c.mix.jsonl(real))
    c.mix.write(b, c.mix.jsonl(synth))
    (tmp_path / "agreement.json").write_text(json.dumps({"selection": {"accepted_sha256": c.digest(a)}}))
    out = tmp_path / "out"
    report = c.pair(a, b, out)
    assert report["excluded_pairs"] == {"duration": 1, "repeat": 1}
    expected = [r["reference"] for i, r in enumerate(real) if i not in (2, 3)]
    for tag in ("real-16", "synthetic-16", "real-32", "synthetic-32", "mixed-32"):
        observations = c.read_jsonl(out / f"{tag}.jsonl")
        assert [r["reference"] for r in observations] == expected[:int(tag.split("-")[1])]
        if tag == "mixed-32":
            for i in range(3):
                audio = ["voice" in r for r in observations if r["speaker_id"] == str(i)]
                assert audio == [bool(k % 2) for k in range(len(audio))]


def test_excluding_a_session_cannot_shift_its_teacher_readings_into_another():
    rows = [{"id": name} for name in ("left", "excluded", "right")]
    data = {"anchor": ["a", "x", "b"], "other": ["one", "bad", None]}
    selected, readings = c.eligible(rows, data, {"right", "left", "outside-prefix"})
    assert selected == [rows[0], rows[2]]
    assert readings == {"anchor": ["a", "b"], "other": ["one", None]}


def test_empty_recognition_is_a_loss_but_an_unavailable_proxy_has_no_vote():
    rows = [{"session_id": k} for k in ("first", "first", "second")]
    result = c.proxy(rows, [["fix", "it"], [], ["go"]], [[], ["other"], ["go"]])
    assert result["total"] == {"clips": 2, "words": 3, "edits": 2}
    assert result["by_talk"]["first"] == {"clips": 1, "words": 2, "edits": 2}
    with pytest.raises(ValueError, match="no independent"):
        c.proxy(rows, [[], [], []], [[], [], []])
