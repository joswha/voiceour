import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import desktop_score as score  # noqa: E402


def test_details_are_contiguous_ordered_and_not_reused():
    targets = [["abc", "log"], ["log"], ["abc", "log"]]
    assert score.contains_all(targets, "read abc log then log and abc log".split())
    assert not score.contains_all(targets, "abc log abc log".split())
    assert not score.contains_all(targets, "abc dated log log abc log".split())
    assert not score.contains_all(targets, "log abc log abc log".split())
    assert not score.contains_all([["abc"]], ["xabcd"])
    assert score.details("Copy the ＰＤＦ, run buildTool and use a.csv twice: a.csv") == [
        score.words(s) for s in ("PDF", "buildTool", "a.csv", "a.csv")
    ]


def predictions(group, original, changed):
    rows, outputs = [], []
    for i, text in enumerate(changed, 1):
        key = f"{group}-{i}"
        rows.append({"id": key, "admitted": True, "recording_id": group, "take": i, "reference": original})
        arms = {name: text if name.endswith("-lm") else original for name in score.ARMS}
        outputs.append({"id": key, "arms": arms})
    return rows, outputs


def test_one_omission_changes_the_five_take_count_and_preserves_a_negative_control():
    prompt = "Do not open the PDF and the XML file"
    first, a = predictions("a", prompt, [prompt] * 4 + ["Open the PDF file"])
    second, b = predictions("b", "Open the file", ["Open the file"] * 5)
    result = score.measure(first + second, a + b)
    trial = result["results"]["raw"]["arms"][score.PRIMARY]
    assert trial["exact_histogram"] == [0, 0, 0, 0, 1, 1]
    assert trial["complete_histogram"] == [0, 0, 0, 0, 1, 0]
    assert trial["counts"]["complete_down"] == trial["counts"]["polarity_up"] == 1
    assert trial["counts"]["new_spans"] == 2
    assert not result["passes"]


def test_missing_or_misrouted_predictions_cannot_improve_the_result():
    rows, outputs = predictions("a", "Select 11 and 12", ["Select 12 and 11"] * 5)
    result = score.measure(rows, outputs)["results"]["raw"]
    assert result["arms"][score.PRIMARY]["counts"]["numbers_up"] == 5
    assert result["paired95"]["complete"] == [-5.0, -5.0]
    with pytest.raises(ValueError, match="incomplete"):
        score.measure(rows[:4], outputs[:4])
    with pytest.raises(ValueError, match="unordered"):
        score.measure(rows, outputs[::-1])
    with pytest.raises(ValueError, match="membership"):
        score.measure([*rows[:-1], {**rows[-1], "take": 1}], outputs)
    outputs[0]["arms"][score.PRIMARY] = "Select 11 and 12"
    with pytest.raises(ValueError, match="switch"):
        score.measure(rows, outputs)
