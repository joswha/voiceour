import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import wave6  # noqa: E402
import wave8  # noqa: E402


def arm(percent=3.0, recovered=1400, cohort=0.04, general=0.049, sealed=True, sealed_errors=600, sealed_recovered=950,
        misses=10, new_forbidden=0, new_raw=0):
    """An arm's summary as `wave8.summary` shapes it, with one value for every cohort."""
    cohorts = {name: {"raw_uwer": cohort + 0.01, "rendered_uwer": cohort, "misses": misses,
                      "new_forbidden": new_forbidden} for name in (*wave6.TECHNICAL, *wave6.CONTROLS)}
    part = {"wer": {"leaderboard": {"percent": percent, "ins": 0, "del": 0, "sub": sealed_errors}},
            "recovered": sealed_recovered}
    return {"all": {"wer": {"leaderboard": {"percent": percent}}, "recovered": recovered}, "cohorts": cohorts,
            "general": {"raw": {"macro_uwer": general}}, "noise": {"nonblank_raw": 1, "new_raw": new_raw},
            **({"sealed": part} if sealed else {})}


def test_an_endpoint_is_met_only_below_its_value_and_with_all_300_recordings():
    gap = {"sealed_not_worse": True}
    met = wave8.endpoints(arm(), gap)
    assert met["jargon"]["met"] and met["state_of_the_art"]["met"] and met["general"]["met"]
    assert met["jargon"]["cohorts_under"] == len(wave6.TECHNICAL)
    assert not wave8.endpoints(arm(percent=5.0), gap)["jargon"]["met"]  # below 5.00%, not at it
    assert not wave8.endpoints(arm(cohort=0.05), gap)["jargon"]["met"]
    assert not wave8.endpoints(arm(percent=3.10), gap)["state_of_the_art"]["met"]
    assert not wave8.endpoints(arm(recovered=1337), gap)["state_of_the_art"]["met"]
    assert not wave8.endpoints(arm(), {"sealed_not_worse": False})["state_of_the_art"]["met"]
    assert not wave8.endpoints(arm(general=0.05), gap)["general"]["met"]
    open_only = wave8.endpoints(arm(sealed=False))
    assert not open_only["jargon"]["met"] and not open_only["state_of_the_art"]["met"] and open_only["general"]["met"]
    assert open_only["jargon"]["leaderboard_wer_percent"] is None and open_only["state_of_the_art"]["recovered"] is None


def test_the_fused_decoder_merits_native_work_only_when_every_gate_holds():
    size = {"under_one_gigabyte": True}
    greedy = arm(sealed_errors=1000, sealed_recovered=900, general=0.060, misses=10)
    good = arm(sealed_errors=900, sealed_recovered=900, general=0.060, misses=10)
    assert wave8.fused_gates(greedy, good, size) == {
        "gates": {"sealed": True, "general": True, "technical": True, "size": True}, "merits_a_native_decoder": True}
    for worse, gate in ((arm(sealed_errors=901, sealed_recovered=900, general=0.060), "sealed"),
                        (arm(sealed_errors=900, sealed_recovered=899, general=0.060), "sealed"),
                        (arm(sealed_errors=900, sealed_recovered=900, general=0.061), "general"),
                        (arm(sealed_errors=900, sealed_recovered=900, general=0.060, new_raw=1), "general"),
                        (arm(sealed_errors=900, sealed_recovered=900, general=0.060, misses=11), "technical"),
                        (arm(sealed_errors=900, sealed_recovered=900, general=0.060, new_forbidden=1), "technical")):
        found = wave8.fused_gates(greedy, worse, size)
        assert not found["gates"][gate] and not found["merits_a_native_decoder"]
    assert not wave8.fused_gates(greedy, good, {"under_one_gigabyte": False})["merits_a_native_decoder"]
    unstaged = arm(sealed_errors=900, sealed_recovered=900)
    del unstaged["cohorts"]["fresh"]["misses"]
    with pytest.raises(wave8.Refused, match="need `stage`"):
        wave8.fused_gates(greedy, unstaged, size)


def test_an_arms_text_follows_the_manifest_and_must_hold_every_row(tmp_path, monkeypatch):
    manifest = tmp_path / "cohort.jsonl"
    manifest.write_text("".join(json.dumps({"id": name}) + "\n" for name in ("a", "b", "c")))
    monkeypatch.setitem(wave8.COHORTS, "fresh", manifest)
    (tmp_path / "fresh.jsonl").write_text("".join(
        json.dumps({"id": name, "text": name.upper()}) + "\n" for name in ("c", "a", "b", "extra")))
    assert wave8.texts(tmp_path, "fresh") == ["A", "B", "C"]
    (tmp_path / "fresh.jsonl").write_text(json.dumps({"id": "a", "text": "A"}) + "\n")
    with pytest.raises(wave8.Refused, match="lacks 2 of 3 rows, such as b"):
        wave8.texts(tmp_path, "fresh")


def test_sealed_opens_only_for_the_frozen_candidate_and_before_any_file_is_read(tmp_path, monkeypatch):
    files = [tmp_path / name for name in ("candidate.gguf", "weights.safetensors", "tokens.npz")]
    for n, path in enumerate(files):
        path.write_bytes(bytes([n]) * 8)
    setting = {"alpha": 0.3, "beta": 1.0, "gamma": 1.5, "beam": 16}
    base = {**setting, "beta": 2.0}
    given = wave8.frozen(*files, setting, base)
    assert not given["is_the_frozen_candidate"]  # these are not the frozen files
    with pytest.raises(wave8.Refused, match="FROZEN names"):
        wave8.score(tmp_path / "no such run", *files, setting, base, True, [])
    monkeypatch.setattr(wave8, "FROZEN", {key: given[key] for key in given if key != "is_the_frozen_candidate"})
    assert wave8.frozen(*files, setting, base)["is_the_frozen_candidate"]
    assert not wave8.frozen(*files, {**setting, "alpha": 0.2}, base)["is_the_frozen_candidate"]
    assert not wave8.frozen(*files, setting, setting)["is_the_frozen_candidate"]
    files[2].write_bytes(b"another model")
    with pytest.raises(wave8.Refused, match="FROZEN names"):
        wave8.score(tmp_path / "no such run", *files, setting, base, True, [])


def test_the_sealed_part_is_listed_only_on_request():
    assert "sealed" not in wave8.names(False) and "sealed" in wave8.names(True)
    assert set(wave8.names(True)) - set(wave8.names(False)) == {"sealed"} and "accents" in wave8.names(False)
