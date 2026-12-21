import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import contrasts as c  # noqa: E402


def test_spelling_without_an_acoustic_change_is_not_a_substitution():
    found = c.substitutions({"sea": ("S", "IY"), "see": ("S", "IY"), "tea": ("T", "IY"), "too": ("T", "UW")})
    assert found == [("sea", "tea"), ("see", "tea"), ("tea", "too")]


def readings(kind="boundary"):
    tag, pair = c.alternatives(kind, random.Random(12), ("lock", "log"))
    return [{
        "id": f"demo-{i}", "pair": "demo", "role": "check", "member": i, "voice": "speaker-a", "kind": kind,
        "rate": 1.0, "audio_s": 1.0 if i == 0 else 22.0, "phonemes": said,
        "reference": c.CARRIERS[tag][0].format(said), "entity": {"canonical": value, "acoustic": said, "type": tag},
    } for i, (value, said) in enumerate(pair)]


@pytest.mark.parametrize("kind", c.KINDS)
def test_each_single_spoken_difference_selects_a_different_complete_value(kind):
    rows = readings(kind)
    a, b = [r["reference"].split() for r in rows]
    assert sum(x != y for x, y in zip(a, b, strict=True)) == 1
    assert c.distinct([r["reference"] for r in rows], [r["entity"] for r in rows])


def test_durations_are_inclusive_and_an_outlier_drops_its_partner():
    first, second = readings()
    assert c.retained([first, second]) == [first, second]
    assert c.retained([first, dict(second, audio_s=22.001)]) == []
    assert c.retained([dict(first, audio_s=0.999), second]) == []
    with pytest.raises(ValueError, match="unmatched"):
        c.retained([first, dict(second, voice="speaker-b")])
    with pytest.raises(ValueError, match="unmatched"):
        c.retained([first, dict(second, phonemes=first["phonemes"])])


def test_mentioning_both_critical_values_cannot_count_as_success():
    rows = readings()
    pred = [{"id": r["id"], "text": r["reference"]} for r in rows]
    assert c.score(rows, pred)["total"]["pair_success"] == 1
    pred[0]["text"] += " Also " + pred[1]["text"]
    result = c.score(rows, pred)["total"]
    assert result["correct"] == result["opposite"] == result["both_detected"] == 1
    assert not result["pair_success"]
    pred[0]["text"] = ""
    assert c.score(rows, pred)["total"]["neither"] == 1
    with pytest.raises(ValueError, match="ordered"):
        c.score(rows, pred[::-1])


def test_identical_and_swapped_answers_are_not_complete_pairs():
    rows = readings()
    pred = [{"id": r["id"], "text": rows[0]["reference"]} for r in rows]
    result = c.score(rows, pred)["total"]
    assert result["same_text"] == result["correct"] == result["opposite"] == 1
    assert result["pair_success"] == result["reversal"] == 0
    pred[0]["text"] = rows[1]["reference"]
    result = c.score(rows, pred)["total"]
    assert result["reversal"] == 1 and result["opposite"] == 2 and not result["correct"]
