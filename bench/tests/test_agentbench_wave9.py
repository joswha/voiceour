import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import wave6  # noqa: E402
import wave9  # noqa: E402


def part(errors, recovered, words=20000, entities=1000):
    wer = {"percent": round(100 * errors / words, 2), "ins": 1, "del": 2, "sub": errors - 3}
    return {"wer": {"leaderboard": wer}, "recovered": recovered, "entities": entities}


def arm(sealed, macro, p95, reasons=()):
    """An arm's summary as `wave6.summarized` shapes it; `reasons` are why the paired gate rejects it."""
    paired = {"decision": "reject" if reasons else "pass", "reasons": list(reasons), "new_multiword_deletions": 0}
    return {
        "sealed": sealed, "dev": sealed, "all": sealed,
        "general": {"raw": {"macro_uwer": macro}, "raw_gate": paired},
        "noise": {"new_raw": 0, "new_final": 0},
        "technical": {name: {"misses": 10} for name in wave6.TECHNICAL},
        "controls": {name: {"new_forbidden": 0} for name in wave6.CONTROLS},
        "latency_ms": {"p95": p95},
    }


B = arm(part(2000, 650), 0.0550, 22.0)
S = arm(part(1000, 760), 0.0553, 22.0, reasons=("BENEFIT_POINT_MISS",))  # no worse, and no 0.5-point benefit
SIZES = {"under_one_gigabyte": True}


def test_a_row_switches_exactly_when_the_renderer_changes_the_incumbents_text():
    base = [{"id": "a", "raw": "reboot node dash 12 tonight", "factory": "f1", "decodeUS": 1000, "factoryUS": 10},
            {"id": "b", "raw": "send the notes tonight", "factory": "f2", "decodeUS": 2000, "factoryUS": 20}]
    candidate = [{"id": "a", "raw": "reboot node dash twelve now", "factory": "g1", "decodeUS": 800, "factoryUS": 30},
                 {"id": "b", "raw": "send the note tonight", "factory": "g2", "decodeUS": 900, "factoryUS": 40}]
    assert [switch for switch, _ in wave9.triggers([row["raw"] for row in base])] == [True, False]
    rows = wave9.switched(base, candidate, [(True, 5.0), (False, 7.0)])
    # the candidate's text and text-stage time, the incumbent's decode, half of the candidate's, and the switch
    assert rows[0] == {**candidate[0], "decodeUS": 1000 + 0.5 * 800 + 5.0, "switched": True}
    assert rows[1] == {**base[1], "decodeUS": 2000 + 7.0, "switched": False}
    assert base[1]["decodeUS"] == 2000  # the arms' own rows are not touched
    with pytest.raises(wave9.Refused, match="disagree on a row: a and b"):
        wave9.switched(base, candidate[::-1], [(True, 5.0), (False, 7.0)])
    with pytest.raises(ValueError):  # one switch for every row
        wave9.switched(base, candidate, [(True, 5.0)])


def test_the_switched_file_is_the_pin_and_a_second_copy_of_the_changed_tensors():
    export = {"changed": {"enc.blocks.8.ff1.linear1.weight": {"bytes": 100},
                          "enc.blocks.8.norm_ff1.bias": {"bytes": 50}}}
    assert wave9.size(1000, export) == {
        "pin_bytes": 1000, "second_upper_bytes": 150, "total_bytes": 1150, "changed_tensors": 2,
        "no_size_change": False, "under_one_gigabyte": True}
    assert not wave9.size(999_999_850, export)["under_one_gigabyte"]  # 1 GB itself is not under it
    assert wave9.size(999_999_849, export)["under_one_gigabyte"]


def test_the_not_inferior_reading_is_reported_beside_the_decision_and_decides_nothing():
    found = wave9.decision(B, S, SIZES)
    assert not found["gates"]["general"] and not found["merits_native_work"]  # the protocol's wording decides
    assert found["general_not_inferior"] and found["holds_if_not_inferior_decides"]
    assert not wave9.decision(B, S, {"under_one_gigabyte": False})["holds_if_not_inferior_decides"]
    for path, value in ((("technical", "news", "misses"), 11), (("controls", "syntax", "new_forbidden"), 1),
                        (("noise", "new_final"), 1), (("latency_ms", "p95"), 24.5),
                        (("general", "raw", "macro_uwer"), 0.0561), (("sealed",), part(1300, 760))):
        worse = copy.deepcopy(S)
        holder = worse
        for key in path[:-1]:
            holder = holder[key]
        holder[path[-1]] = value
        assert not wave9.decision(B, worse, SIZES)["holds_if_not_inferior_decides"], path
    hazard = arm(part(1000, 760), 0.0553, 22.0, reasons=("BENEFIT_POINT_MISS", "DELETION_HAZARD"))
    assert not wave9.decision(B, hazard, SIZES)["holds_if_not_inferior_decides"]


def test_the_open_gates_are_w6s_without_the_gates_that_read_sealed():
    def opened(found):
        return {key: value for key, value in found.items() if key != "sealed"}

    found = wave9.open_gates(opened(B), opened(S))
    assert found == {"gates": {"general": False, "noise": True, "first_use": True, "controls": True, "latency": True},
                     "general_not_inferior": True}
    slow = opened(S) | {"latency_ms": {"p95": 24.5}}
    assert not wave9.open_gates(opened(B), slow)["gates"]["latency"]


def test_sealed_opens_only_for_the_frozen_candidate_and_its_own_export_record(tmp_path, monkeypatch):
    model, export = tmp_path / "candidate.gguf", tmp_path / "export.json"
    model.write_bytes(b"research weights")
    export.write_text(json.dumps({"gguf": {"sha256": "another file"}, "changed": {}}))
    given = wave9.frozen(model)
    assert not given["is_the_frozen_candidate"]  # nothing is frozen for these bytes
    with pytest.raises(wave9.Refused, match="FROZEN names"):
        wave9.score(tmp_path / "no such run", model, export, True)
    monkeypatch.setattr(wave9, "FROZEN", {key: given[key] for key in given if key != "is_the_frozen_candidate"})
    assert wave9.frozen(model)["is_the_frozen_candidate"]
    with pytest.raises(wave9.Refused, match="not the export record"):  # before any arm's file is read
        wave9.score(tmp_path / "no such run", model, export, True)
    monkeypatch.setattr(wave9, "UPPER", 0.4)
    assert not wave9.frozen(model)["is_the_frozen_candidate"]  # another time account is another candidate
