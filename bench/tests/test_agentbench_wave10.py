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


PASSES = [{"id": "a", "raw": "reboot node dash 12", "factory": "f1", "decodeUS": 1000, "factoryUS": 10,
           "alternateRaw": "reboot node dash twelve", "alternateFactory": "g1", "alternateDecodeUS": 500,
           "alternateFactoryUS": 30},
          {"id": "b", "raw": "send the notes", "factory": "f2", "decodeUS": 2000, "factoryUS": 20,
           "alternateRaw": "send the note", "alternateFactory": "g2", "alternateDecodeUS": 900,
           "alternateFactoryUS": 40}]


def test_the_measured_switched_row_is_the_alternate_pass_after_both_decodes_where_the_switch_fires():
    assert wave10.delivered(PASSES, [(True, 5.0), (False, 7.0)]) == [
        # both passes' decode time and the switch's; the alternate pass's text stage, not the first pass's
        {"id": "a", "raw": "reboot node dash twelve", "factory": "g1", "decodeUS": 1000 + 500 + 5.0, "factoryUS": 30,
         "switched": True},
        {"id": "b", "raw": "send the notes", "factory": "f2", "decodeUS": 2000 + 7.0, "factoryUS": 20,
         "switched": False}]
    with pytest.raises(ValueError):  # one switch for every row
        wave10.delivered(PASSES, [(True, 5.0)])


def test_each_pass_is_counted_against_the_native_arm_it_stands_for():
    first = {"raw": ["reboot node dash 12", "another text"], "factory": ["f1", "f2"]}
    second = {"raw": ["reboot node dash twelve", "send the note"]}  # no staged text, as the accented check set
    assert wave10.agreement(PASSES, first, second) == {
        "rows": 2, "first_pass_raw": 1, "first_pass_delivered": 2, "alternate_pass_raw": 2}
    silent = [{"id": "c", "raw": "", "factory": "", "decodeUS": 1, "factoryUS": 1}]  # no frame: no alternate pass
    assert wave10.agreement(silent, {"raw": [""]}, {"raw": [""]}) == {
        "rows": 1, "first_pass_raw": 1, "alternate_pass_raw": 0}
    with pytest.raises(ValueError):  # an arm of another length is not this cohort's
        wave10.agreement(PASSES, {"raw": ["one"]}, second)


def test_the_pinned_file_is_compared_only_where_this_build_decoded_and_another_did_before():
    here = {"dev": {"new"}, "fresh": {"new"}, "common": {"new", "old"}, "general": {"old"}, "search": {"new"}}
    there = {"dev": {"old"}, "fresh": {"old", "older"}, "common": {"old"}, "general": {"old"}, "search": {"new"}}
    # `common` holds another build's rows, `general` was not read again, `search` would compare a build with itself
    assert wave10.rebuilt(here, there, "new") == ["dev", "fresh"]
    assert wave10.rebuilt({"dev": {"new"}}, {}, "new") == []  # nothing to compare with


def test_the_rules_time_is_the_least_of_its_runs(monkeypatch):
    runs = iter([[(True, 9.0), (False, 2.0)], [(True, 4.0), (False, 30.0)], [(True, 6.0), (False, 2.5)]])
    monkeypatch.setattr(wave10, "RULE_RUNS", 3)
    monkeypatch.setattr(wave10.wave9, "triggers", lambda texts: next(runs))
    assert wave10.rule(["a", "b"]) == [(True, 4.0), (False, 2.0)]


def test_a_timed_rule_is_read_only_when_it_is_the_renderers_answer_on_these_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(wave10.wave9, "structured", lambda text: "dash" in text)
    stored = {"model_sha256": "model", "runs": wave10.RULE_RUNS,
              "rows": [{"id": "a", "switched": True, "us": 4.0}, {"id": "b", "switched": False, "us": 2.0}]}
    (tmp_path / "dev.rule.json").write_text(json.dumps(stored))
    assert wave10.timed_rule(tmp_path, "dev", PASSES, "model") == [(True, 4.0), (False, 2.0)]
    with pytest.raises(wave8.Refused):  # matching decisions are not evidence of this model's timing
        wave10.timed_rule(tmp_path, "dev", PASSES, "other")
    with pytest.raises(wave8.Refused):  # other rows than the cohort's
        wave10.timed_rule(tmp_path, "dev", PASSES[::-1], "model")
    stored["rows"][1]["switched"] = True  # the renderer leaves "send the notes" as it is
    (tmp_path / "dev.rule.json").write_text(json.dumps(stored))
    with pytest.raises(wave8.Refused):
        wave10.timed_rule(tmp_path, "dev", PASSES, "model")
