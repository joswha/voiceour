import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import public_probe as probe  # noqa: E402


def line(key, text, condition="build"):
    return {"id": key, "speaker_id": "public:coding" if condition == "build" else "public:stream",
            "condition": condition, "reference": text}


def heard(key, original, alternate, lm, alternate_lm):
    return {"id": key, "stock": original, "specialist": alternate, "stock-lm": lm, "specialist-lm": alternate_lm}


@pytest.mark.parametrize("source,name", [
    ("coding", "../test/build.wav"), ("coding", "/tmp/private.wav"), ("coding", "train/file.wav"),
    ("stream", "verbatim/file.wav"), ("stream", "en-dictation/../../clip.wav"), ("stream", "en-dictation/note.txt"),
])
def test_other_splits_and_non_recording_material_are_out_of_scope(source, name):
    with pytest.raises(ValueError):
        probe.location(source, {"file_name": name, "category": "build"})


def test_only_accepted_edits_reach_the_spoken_reference_and_a_correction_by_hand_replaces_them():
    clip = {"script": ["Ship", "the", "old", "build", "today."], "proposals": [
        {"type": "ins", "at": 1, "words": "it, ship"}, {"type": "del", "at": 2, "words": ""},
        {"type": "sub", "at": 3, "words": "builds"}, {"type": "sub", "at": 0, "words": "Skip"},
        {"type": "ins", "at": 5, "words": "Please."},
    ]}
    decision = {"override": None, "accepted": {"0": True, "1": True, "2": True, "3": False, "4": True}}
    assert probe.compose(clip, decision) == "Ship it, ship the builds today. Please."
    assert probe.compose(clip, {**decision, "override": "Ship nothing."}) == "Ship nothing."


@pytest.mark.parametrize("option,edits", [([], 0), (["--reference", "script"], 2)])
def test_the_stream_is_scored_against_speech_unless_the_script_is_asked_for(tmp_path, monkeypatch, option, edits):
    text = "ship it ship the build"
    monkeypatch.setattr(probe, "prepare", lambda key, _: [line("a", text)] if key == "coding"
                        else [line("b", "ship the build", "quiet")])
    monkeypatch.setattr(probe, "spoken", lambda rows, _: [{**row, "reference": text} for row in rows])
    monkeypatch.setattr(probe.conference, "vocabulary", set)
    source, output = tmp_path / "predictions.jsonl", tmp_path / "report.json"
    source.write_text("".join(json.dumps(heard(key, text, text, text, text)) + "\n" for key in "ab"))
    monkeypatch.setattr(sys, "argv", ["public_probe", "score", str(source), str(output), *option])
    probe.main()
    counts = json.loads(output.read_bytes())["counts"]
    assert counts["quiet"]["stock"]["edits"] == edits and counts["coding"]["stock"]["edits"] == 0


def test_stock_text_alone_selects_the_branch_for_both_decoders():
    phrase = "add double dash dry dash run so nothing ships"
    rows = [line("a", phrase), line("b", "Leave the branch alone.")]
    actual = [heard("a", phrase, "wrong", "wrong", phrase),
              heard("b", "Leave the branch alone.", "wrong", "Leave the branch alone.", phrase)]
    report = probe.score(rows, actual, set())
    coding = report["counts"]["coding"]
    assert coding["switch"]["intact"] == 1 and coding["switch-lm"]["intact"] == 2
    assert coding["specialist-lm"]["intact"] == 1 and coding["stock-lm"]["intact"] == 1
    assert report["selection"] == {"build": 1}


def test_lost_negation_and_repeated_term_counts_are_not_hidden_by_noise_or_other_conditions():
    source = "never replace redis with redis"
    rows = [line("a", source), line("b", "", "nonspeech"), line("c", source, "whisper")]
    actual = [heard("a", source, source, "replace kafka with redis", source),
              heard("b", "", "", "extra speech", ""), heard("c", source, source, source, source)]
    counts = probe.score(rows, actual, {"redis", "kafka"})["counts"]
    arm = counts["coding"]["switch-lm"]
    assert arm["catalog"] == 2 and arm["misses"] == arm["unsupported"] == arm["polarity_mismatch"] == 1
    assert arm["intact"] == 0 and counts["whisper"]["switch-lm"]["intact"] == 1
    assert counts["nonspeech"]["switch-lm"]["added"] == 1
    assert "words" not in counts["nonspeech"]["switch-lm"]


def test_missing_or_wrong_predictions_cannot_improve_the_result():
    row = line("a", "Please keep the latest version")
    item = heard("a", "", "", "", "")
    for predictions in ([], [item, item], [dict(item, id="b")], [dict(item, error="failed")],
                        [dict(item, specialist=None)]):
        with pytest.raises(ValueError):
            probe.score([row], predictions, set())
    scores = probe.score([row], [item], set())["counts"]["build"]["stock"]
    assert scores["edits"] == scores["words"] == 5
