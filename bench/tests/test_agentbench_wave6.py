import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import wave6  # noqa: E402


def part(errors, recovered, words=20000, entities=1000):
    wer = {"percent": round(100 * errors / words, 2), "ins": 1, "del": 2, "sub": errors - 3}
    return {"wer": {"leaderboard": wer}, "recovered": recovered, "entities": entities}


def arm(sealed, macro, p95, whole=None):
    return {
        "sealed": sealed, "all": whole or sealed,
        "general": {"raw": {"macro_uwer": macro},
                    "raw_gate": {"decision": "pass", "reasons": [], "new_multiword_deletions": 0}},
        "noise": {"new_raw": 0, "new_final": 0},
        "technical": {name: {"misses": 10} for name in wave6.TECHNICAL},
        "controls": {name: {"new_forbidden": 0} for name in wave6.CONTROLS},
        "latency_ms": {"p95": p95},
    }


B = arm(part(2000, 650), 0.0550, 22.0)
V = arm(part(1000, 760), 0.0559, 24.0)  # 5.00% and half of B's errors; 11 points more entities; +0.09; 1.09 times


def test_a_candidate_inside_every_w6_limit_merits_native_work():
    found = wave6.decide(B, V)
    assert all(found["gates"].values()) and found["merits_native_work"]
    assert not found["local_state_of_the_art_estimate"]


@pytest.mark.parametrize(
    ("gate", "path", "value"),
    [
        ("sealed_wer", ("sealed",), part(1010, 760)),  # 5.05%
        ("sealed_wer", ("sealed",), part(1000, 760, words=30000) | {"wer": {"leaderboard": {
            "percent": 4.0, "ins": 1, "del": 2, "sub": 1198}}}),  # under 5% but only 39.95% fewer errors
        ("sealed_entities", ("sealed",), part(1000, 740)),  # 9 points more
        ("general", ("general", "raw", "macro_uwer"), 0.0561),  # 0.11 points worse
        ("general", ("general", "raw_gate", "decision"), "reject"),
        ("general", ("general", "raw_gate", "new_multiword_deletions"), 1),
        ("noise", ("noise", "new_final"), 1),
        ("first_use", ("technical", "news", "misses"), 11),
        ("controls", ("controls", "syntax", "new_forbidden"), 1),
        ("latency", ("latency_ms", "p95"), 24.5),  # over 1.1 times B's 22.0
    ],
)
def test_one_value_past_its_limit_fails_that_gate_alone(gate, path, value):
    candidate = copy.deepcopy(V)
    holder = candidate
    for key in path[:-1]:
        holder = holder[key]
    holder[path[-1]] = value
    found = wave6.decide(B, candidate)
    assert [name for name, held in found["gates"].items() if not held] == [gate] and not found["merits_native_work"]


def test_latency_also_has_an_absolute_limit_and_the_estimate_needs_both_published_values():
    slow = arm(part(2000, 650), 0.0550, 48.0)
    assert not wave6.decide(slow, V | {"latency_ms": {"p95": 50.5}})["gates"]["latency"]  # under 1.1 times, over 50 ms
    assert wave6.decide(slow, V | {"latency_ms": {"p95": 49.9}})["gates"]["latency"]
    best = part(1143, 1338, words=36900, entities=1482)  # 3.10% rounds to the published value: not below it
    assert not wave6.decide(B, V | {"all": best})["local_state_of_the_art_estimate"]
    assert wave6.decide(B, V | {"all": part(1140, 1338, 36900, 1482)})["local_state_of_the_art_estimate"]
    assert not wave6.decide(B, V | {"all": part(1140, 1337, 36900, 1482)})["local_state_of_the_art_estimate"]


def paired(candidate, *reasons, deletions=0, macro=None):
    general = {"raw": {"macro_uwer": candidate["general"]["raw"]["macro_uwer"] if macro is None else macro},
               "raw_gate": {"decision": "reject", "reasons": list(reasons), "new_multiword_deletions": deletions}}
    return candidate | {"general": general}


def test_the_protocols_wording_rejects_the_incumbent_against_itself_and_the_other_reading_is_only_reported():
    same = wave6.decide(B, paired(V, "BENEFIT_POINT_MISS", macro=0.0550))  # no worse, and no 0.5-point benefit
    assert not same["gates"]["general"] and not same["merits_native_work"] and same["general_not_inferior"]
    assert not wave6.decide(B, paired(V, "BENEFIT_POINT_MISS", "UWER_POINT_INFERIOR"))["general_not_inferior"]
    assert not wave6.decide(B, paired(V, "BENEFIT_POINT_MISS", "DELETION_HAZARD", deletions=1))["general_not_inferior"]
    assert not wave6.decide(B, paired(V, "BENEFIT_POINT_MISS", macro=0.0561))["general_not_inferior"]  # 0.11 points


def test_the_committed_w6_record_keeps_its_decision_and_fails_both_readings():
    path = Path(__file__).resolve().parents[2] / "benchmarks/results/20261219-agentbench-w6.json"
    record = json.loads(path.read_bytes())
    found = wave6.decide(record["arms"]["B"], record["arms"]["V"])
    assert {key: found[key] for key in record["decision"]} == record["decision"]
    assert not found["gates"]["general"] and not found["general_not_inferior"]
