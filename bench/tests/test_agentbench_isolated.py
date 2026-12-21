import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import isolated as probe  # noqa: E402


def test_only_randomized_readings_and_anonymous_pair_numbers_survive(monkeypatch):
    body = ["Response_ID,file_name,Name,Number,Age,Address"]
    for i in range(70):
        for folder in ("Numbers", "Addresses", "Names"):
            body.append(f"private-{i},audio_data/{folder}/{i}.wav,A-Ba,(012) 34-56,990,not-for-use")
    data = "\n".join(body).encode()
    monkeypatch.setattr(probe, "SURVEY", probe.q.digest(data))
    items = probe.selected(data)
    assert {(i, task, value) for i, task, _, value in items} == {
        (i, task, expected) for i in range(70) for task, expected in (("digits", "0123456"), ("spelling", "aba"))
    }
    assert all("private" not in path and "Addresses" not in path for _, _, path, _ in items)
    with pytest.raises(ValueError, match="different spelling survey"):
        probe.selected(data + b"\n")


def test_duplicated_waveform_invalidates_both_labels_and_incomplete_pairs():
    rows = [{"group": i, "id": str(i) + task, "condition": task, "audio_sha256": digest}
            for i, sounds in enumerate((("a", "a"), ("b", "c"), ("b", "d"), ("e", "f")))
            for task, digest in zip(("digits", "spelling"), sounds, strict=True)]
    assert probe.paired(rows[::-1]) == rows[-2:]


def test_value_inside_a_longer_response_is_not_a_complete_reading():
    result = probe.measures("the code is B. C. D.", "bcd", "spelled_sequence")
    assert result["recovered"] == 1 and not result["exact"] and result["errors"] > 0
    assert probe.measures("012-34", "01234", "phone_number")["exact"] == 1
    assert probe.measures("12-34", "01234", "phone_number")["errors"] == 1
    assert probe.measures("", "01234", "phone_number")["errors"] == 5


def test_joint_success_needs_both_tasks_for_the_same_response():
    rows, branches, decisions = [], [], []
    for i in range(2):
        for task, ref in (("digits", "137"), ("spelling", "bcd")):
            uid = f"{i}-{task}"
            rows.append({"group": i, "condition": task, "id": uid, "reference": ref})
            stock = ref if (task == "digits") == bool(i) else ""
            branches.append({"id": uid, "stock": stock, "specialist": ref})
            decisions.append({"id": uid, "early": ref, "early_switch": True, "second": False})
    result = probe.score(rows, branches, decisions)
    assert result["complete"]["stock"] == 0 and result["complete"]["early"] == 2 and result["pass"]
    decisions[0]["early"] = ""
    failed = probe.score(rows, branches, decisions)
    assert failed["complete"]["early"] == 1 and not failed["pass"]
    with pytest.raises(ValueError, match="incomplete paired"):
        probe.score(rows[:-1], branches[:-1], decisions[:-1])
    with pytest.raises(ValueError, match="ordered"):
        probe.score(rows, branches[::-1], decisions)
