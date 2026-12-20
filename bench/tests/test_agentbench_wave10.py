import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import wave5  # noqa: E402
import wave6  # noqa: E402
import wave8  # noqa: E402
import wave9  # noqa: E402
import wave10  # noqa: E402
from analyze import digest  # noqa: E402


def part(errors, recovered, words=20000, entities=1000):
    wer = {"percent": round(100 * errors / words, 2), "ins": 1, "del": 2, "sub": errors - 3}
    return {"wer": {"leaderboard": wer}, "recovered": recovered, "entities": entities}


def arm(sealed, macro, reasons=(), **more):
    """An arm's summary as `wave6.summarized` shapes it; `reasons` are why the paired gate rejects it."""
    paired = {"decision": "reject" if reasons else "pass", "reasons": list(reasons), "new_multiword_deletions": 0}
    return {
        "sealed": sealed, "dev": sealed, "all": sealed,
        "general": {"raw": {"macro_uwer": macro}, "raw_gate": paired},
        "noise": {"new_raw": 0, "new_final": 0},
        "technical": {name: {"misses": 10} for name in wave6.TECHNICAL},
        "controls": {name: {"new_forbidden": 0} for name in wave6.CONTROLS},
        **more,
    }


B = arm(part(2000, 650), 0.0550, latency_ms={"p95": 22.0})
FUSED = arm(part(1000, 760), 0.0556, reasons=("BENEFIT_POINT_MISS",))  # a research decoder's arm: no latency
SIZES = {"under_one_gigabyte": True}


def test_a_research_arm_is_read_by_w6s_gates_without_the_latency_it_does_not_have():
    found = wave10.research_gates(B, FUSED, SIZES, True)
    assert found["gates"] == {"sealed_wer": True, "sealed_entities": True, "general": False, "noise": True,
                              "first_use": True, "controls": True}  # the wording decides general; no latency gate
    assert found["general_not_inferior"] and found["holds_if_not_inferior_decides"]
    assert not wave10.research_gates(B, FUSED, {"under_one_gigabyte": False}, True)["holds_if_not_inferior_decides"]
    for path, value in ((("technical", "news", "misses"), 11), (("controls", "syntax", "new_forbidden"), 1),
                        (("noise", "new_final"), 1), (("general", "raw", "macro_uwer"), 0.0561),
                        (("sealed",), part(1300, 760)), (("sealed",), part(1000, 740))):
        worse = copy.deepcopy(FUSED)
        holder = worse
        for key in path[:-1]:
            holder = holder[key]
        holder[path[-1]] = value
        assert not wave10.research_gates(B, worse, SIZES, True)["holds_if_not_inferior_decides"], path
    hazard = arm(part(1000, 760), 0.0556, reasons=("BENEFIT_POINT_MISS", "DELETION_HAZARD"))
    assert not wave10.research_gates(B, hazard, SIZES, True)["holds_if_not_inferior_decides"]


def test_before_sealed_is_read_the_gates_that_read_it_are_left_out():
    def opened(found):
        return {key: value for key, value in found.items() if key != "sealed"}

    found = wave10.research_gates(opened(B), opened(FUSED), SIZES, False)
    assert found == {"gates": {"general": False, "noise": True, "first_use": True, "controls": True},
                     "general_not_inferior": True}


def test_the_fused_arms_rows_carry_its_text_and_the_staged_text_bound_to_it(tmp_path, monkeypatch):
    manifest = tmp_path / "cohort.jsonl"
    manifest.write_text("".join(json.dumps({"id": name}) + "\n" for name in ("a", "b")))
    monkeypatch.setattr(wave6, "COHORTS", {"dev": manifest, "sealed": manifest})
    monkeypatch.setattr(wave8, "COHORTS", {"dev": manifest, "sealed": manifest})
    glossary = tmp_path / "factory.json"
    glossary.write_text("{}")
    monkeypatch.setattr(wave8, "FACTORY", glossary)
    folder = tmp_path / "V+LM"
    folder.mkdir()
    said = [{"id": "a", "text": "git push"}, {"id": "b", "text": "send it"}]
    (folder / "dev.jsonl").write_text("".join(json.dumps(row) + "\n" for row in said[::-1]))
    (folder / "dev.stage.jsonl").write_text("".join(json.dumps(row) + "\n" for row in said))
    meta = {"type": "text_stage_meta", "input_sha256": digest(folder / "dev.stage.jsonl"),
            "glossary_sha256": digest(glossary)}
    staged = [{"id": "a", "factory": "Git push"}, {"id": "b", "factory": "Send it"}]
    (folder / "dev.factory.jsonl").write_text("".join(json.dumps(row) + "\n" for row in (meta, *staged)))
    base = {"dev": [{"type": "granite_shortlist_meta"}, {"id": "a", "raw": "get push"}]}
    assert wave10.fused_rows(folder, base, False) == {"dev": [
        {"type": "granite_shortlist_meta"}, {"id": "a", "raw": "git push", "factory": "Git push"},
        {"id": "b", "raw": "send it", "factory": "Send it"}]}  # `sealed` is not read unless asked
    (folder / "dev.jsonl").write_text("".join(json.dumps({**row, "text": "another"}) + "\n" for row in said))
    with pytest.raises(wave8.Refused, match="does not follow the arm's text"):
        wave10.fused_rows(folder, base, False)


def test_a_switched_arm_takes_the_second_arms_row_only_where_the_renderer_changes_the_incumbents_text():
    first = [{"id": "a", "raw": "reboot node dash 12 tonight", "factory": "f1", "decodeUS": 1000},
             {"id": "b", "raw": "send the notes tonight", "factory": "f2", "decodeUS": 2000}]
    second = [{"id": "a", "raw": "reboot node dash twelve now", "factory": "g1"},
              {"id": "b", "raw": "send the note tonight", "factory": "g2"}]
    rows = wave10.switched_rows({"fresh": [{"meta": "B"}, *first]}, {"fresh": [{"meta": "V+LM"}, *second]})
    assert rows == {"fresh": [{"meta": "B"}, second[0], first[1]]}  # the incumbent's metadata row and its plain row
    heard = wave10.switched_text(
        {"fresh": {"raw": [row["raw"] for row in first], "factory": ["f1", "f2"]},
         "accents": {"raw": ["plain words", "reboot node dash 12 tonight"]}},
        {"fresh": {"raw": [row["raw"] for row in second], "factory": ["g1", "g2"]},
         "accents": {"raw": ["other words", "reboot node-12 tonight"], "factory": ["never read", "never read"]}})
    assert heard == {"fresh": {"raw": ["reboot node dash twelve now", "send the notes tonight"],
                               "factory": ["g1", "f2"]},
                     "accents": {"raw": ["plain words", "reboot node-12 tonight"]}}  # only the incumbent's fields
    with pytest.raises(ValueError):  # one row of the second arm for every row
        wave10.switched_rows({"fresh": [{}, *first]}, {"fresh": [{}, second[0]]})


def test_sealed_opens_only_for_this_protocols_frozen_candidate(tmp_path, monkeypatch):
    files = [tmp_path / name for name in ("candidate.gguf", "weights.safetensors", "tokens.npz", "export.json")]
    for n, path in enumerate(files):
        path.write_bytes(bytes([n]) * 8)
    setting = {"alpha": 0.2, "beta": 1.0, "gamma": 1.0, "beam": 16}
    base = {**setting, "beta": 2.0}
    given = wave8.frozen(*files[:3], setting, base, {})
    pinned = {key: given[key] for key in given if key != "is_the_frozen_candidate"}
    monkeypatch.setattr(wave10, "FROZEN", {})
    monkeypatch.setattr(wave8, "FROZEN", pinned)  # W8's candidate does not open `sealed` under W10
    monkeypatch.setattr(wave9, "FROZEN", {"gguf_sha256": pinned["gguf_sha256"], "renderer_sha256": wave5.RENDERER,
                                          "upper_share": wave9.UPPER})  # and neither does W9's
    with pytest.raises(wave8.Refused, match="FROZEN names"):
        wave10.score(tmp_path / "no such run", *files, setting, base, True, [])
    monkeypatch.setattr(wave10, "FROZEN", pinned)
    with pytest.raises(FileNotFoundError):  # past the refusal: the arms' files are read next
        wave10.score(tmp_path / "no such run", *files, setting, base, True, [])
