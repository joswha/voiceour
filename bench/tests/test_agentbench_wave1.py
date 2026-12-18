import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from wave1_score import counts, decision, new_deletions, timing, unsupported  # noqa: E402


def test_scoring_keeps_losses_and_false_activations_even_if_net_hits_do_not_change():
    examples = [
        ("Check ZigKit", ["ZigKit"], []), ("Ship DotKit", ["DotKit"], []), ("the dot kit", [], ["DotKit"]),
    ]
    rows = [
        {"id": str(n), "audio_path": "a.wav", "audio_sha256": "0" * 64, "audio_bytes": 16, "split": "dev",
         "reference": text, "target_terms": wanted, "forbidden_terms": bad}
        for n, (text, wanted, bad) in enumerate(examples)
    ]
    result = counts(rows, ["ZigKit", "dot kit", "the dot kit"], ["zigkit", "DotKit", "the DotKit"])
    assert result["fixed"] == result["lost"] == result["new_forbidden"] == 1
    assert result["forbidden_by_role"]["negative_only"]["hits"] == 1
    assert result["miss_types"]["case_only"] == 1


def test_warm_latency_sums_the_same_clips_before_taking_percentiles():
    rows = [{"decodeUS": d, "factoryUS": 1000, "retrievedUS": 2000, "query_us": q}
            for d, q in [(90000, 0), (20000, 1000), (1000, 20000)]]
    assert timing(rows, True)["total_ms"]["p95"] == 23
    assert timing(rows, False)["total_ms"]["p95"] <= 21


def arm(misses, p95):
    return {
        "fresh": {"misses": misses, "new_forbidden": 0}, "syntax": {"lost": 0, "new_forbidden": 0},
        "controls": {"new_forbidden": 0}, "speakers": {"new_forbidden": 0}, "transfer": {"new_forbidden": 0},
        "timing": {"total_ms": {"p95": p95}}, "new_noise": 0, "new_deletions": 0,
        "raw_gate": {"new_multiword_deletions": 0}, "unsupported": 0, "macro_raw": .05, "macro_final": .05,
        "model_and_terms_bytes": 700_000_000,
    }


@pytest.mark.parametrize(("misses", "ms", "allowed"), [
    (61, 20, False), (60, 22, True), (60, 22.1, False), (40, 40, True), (8, 40.1, False),
])
def test_matched_speed_limit_is_stricter_above_ten_percent(misses, ms, allowed):
    assert decision(arm(80, 20), arm(misses, ms))["merits_replication"] is allowed


def test_even_a_tenfold_point_score_cannot_override_a_safety_failure_or_absolute_time_limit():
    baseline, candidate = arm(79, 32), arm(7, 50.1)
    measured = decision(baseline, candidate)
    assert 10 in measured["point_factors_met"] and not measured["merits_replication"]
    assert 10 not in decision(baseline, arm(8, 32))["point_factors_met"]
    assert not decision(arm(0, 15), arm(0, 15))["point_factors_met"]
    for key in ("macro_raw", "macro_final", "new_deletions", "unsupported", "new_noise"):
        assert not decision(baseline, {**arm(7, 32), key: 1})["merits_replication"]


def test_case_sensitive_reference_and_multiword_deletion_protections():
    assert unsupported("Take the next exit.", "Take the next exit.", "Take the NeXT exit.")
    assert unsupported("Update SDK2.", "Update S D K.", "Update SDK.")
    assert unsupported("Use SDK, then sdk", "Use SDK, then sdk", "Use SDK, then SDK")
    assert unsupported("Never use SDK.", "Never use S D K.", "SDK.")
    assert not unsupported("Update SDK.", "Update S D K.", "Update SDK.")
    assert new_deletions([{"id": "x", "reference": "keep both lines"}], ["keep both lines"], ["keep"]) == 1
