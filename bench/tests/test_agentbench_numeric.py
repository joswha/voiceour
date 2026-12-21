import io
import sys
import wave
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import numeric as n  # noqa: E402


@pytest.mark.parametrize(("text", "expected"), [
    ("Start a timer for eight minutes and forty-two seconds.", ("SetTimer", 0, 8, 42)),
    ("Set the timer for 125 seconds!", ("SetTimer", 0, 0, 125)),
    ("Set my alarm for six oh five P. M.", ("SetAlarm", 6, 5, "pm")),
    ("Set an alarm for 12:05AM", ("SetAlarm", 12, 5, "am")),
    ("Convert minus nine point 05 degrees Celsius to Fahrenheit.",
     ("UnitConversion", Decimal("-9.05"), "celsius", "fahrenheit")),
    ("How many inches are there in two and two-thirds feet?",
     ("UnitConversion", Decimal("2.67"), "foot", "inch")),
    ("What’s three and one-half fluid ounces in teaspoons?",
     ("UnitConversion", Decimal("3.5"), "fluid ounce", "teaspoon")),
    ("Compute one hundred and two divided by 3.2", ("SimpleMath", 102, Decimal("3.2"), "divided by")),
    ("Calculate 16 - 4", ("SimpleMath", 16, 4, "minus")),
])
def test_parse_all_operands_time_markers_and_units(text, expected):
    assert n.meaning(text) == expected


@pytest.mark.parametrize("text", [
    "set timer for 7 hours and 3 hours", "start timer for five", "set alarm for 7:66 pm", "set my alarm for 7",
    "set alarm for eight oh twenty am", "convert 9 feet to", "convert minus minus six feet to inches",
    "convert twelve cups to minutes and then stop", "compute 4 + 8 + 1", "what is 10 minus", "cancel timer for 3 hours",
])
def test_ambiguous_partial_or_extra_commands_are_not_completed(text):
    assert n.meaning(text) is None


def command():
    ref = "set a timer for 3 minutes"
    row = {"id": "example", "reference": ref, "intent": "SetTimer", "slots": {"hours": 0, "minutes": 3, "seconds": 0},
           "session_id": "group", "subset": "test-real"}
    hyp = {"id": row["id"], "stock": ref, "late": ref, "late_switch": False,
           "early": "set a timer for 3 seconds", "specialist": "set a timer for 3 seconds", "early_switch": True}
    return row, hyp


def test_same_number_but_wrong_time_unit_loses_the_command():
    row, hyp = command()
    result = n.score([row], [hyp])
    counts = result["counts"]["all"]["early"]
    assert counts["all_slots"] == counts["complete"] == 0
    assert counts["wrong_slots"] == counts["all_slots_losses"] == 1
    assert result["paired95"]["early"]["all_slots"] == [-1, -1]
    assert not result["passed"]["early"]


def test_silence_costs_the_whole_command_and_invalid_branches_are_refused():
    row, hyp = command()
    result = n.score([row], [dict(hyp, early="", specialist="")])
    counts = result["counts"]["all"]["early"]
    assert counts["unparsed"] == 1 and counts["errors"] == counts["words"] > 0
    assert counts["all_slots_losses"] == 1
    for bad in (dict(hyp, early_switch=False), dict(hyp, late_switch=True, late=hyp["specialist"]),
                dict(hyp, id="another"), dict(hyp, early_switch=1), dict(hyp, error="timeout")):
        with pytest.raises(ValueError):
            n.score([row], [bad])
    with pytest.raises(ValueError):
        n.score([row, row], [hyp])


def test_voice_file_cannot_change_sample_rate_or_lose_the_last_sample():
    def clip(hz):
        blob = io.BytesIO()
        with wave.open(blob, "wb") as writer:
            writer.setparams((1, 2, hz, 0, "NONE", "not compressed"))
            writer.writeframes(b"\x05\x00\x07\x00")
        return blob.getvalue()

    with pytest.raises(ValueError, match="16 kHz"):
        n.audio(clip(8000))
    with pytest.raises(ValueError, match="truncated"):
        n.audio(clip(16000)[:-2])


def test_offline_verification_rejects_replaced_extent(tmp_path, monkeypatch):
    monkeypatch.setattr(n, "ROOT", tmp_path)
    path = tmp_path / "blocks" / "10-12.bin"
    path.parent.mkdir()
    path.write_bytes(b"abc")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        n.block(10, 12, n.q.digest(b"abd"), False)
