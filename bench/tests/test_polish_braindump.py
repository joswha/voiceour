import json
import sys
from collections import Counter
from pathlib import Path

import pytest

POLISH = Path(__file__).resolve().parents[1] / "polish"
sys.path.insert(0, str(POLISH))
import braindump as bd  # noqa: E402

DEV = POLISH / "cases" / "braindump-dev.jsonl"


@pytest.mark.parametrize(("rule", "text", "expected"), [
    ("phrase:STRASSE now", "The Straße...\n NOW!", True),
    ("phrase:move on", "move quickly on", False),
    ("phrase:at", "caféat at_2", False),
    ("phrase:no", "nobody knows", False),
    ("phrase:we're here", "‘We’re — here.’", True),
    ("phrase:don’t", "don't", True),
    ("phrase:don", "don’t", False),
    ("phrase:we re", "we're", False),
    ("phrase:one: two", "One, TWO", True),
    ("exact:A.b[1]", "(A.b[1])", True),
    ("exact:A.b[1]", "Axb1", False),
    ("exact:Don't", "Don’t", False),
    ("exact:BadgeID", "badgeID", False),
    ("exact:42", "420", False),
    ("exact:--log", "é--log", False),
    ("exact:var", "var_", False),
    ("exact:var", "varβ", False),
    ("exact:https://test", "See https://test.", True),
    (r"regex:^id:\s+\d+", "note\nid: 12", False),
    (r"regex:(?im)^id:\s+\d+", "note\nID: 12", True),
    ("regex:id", "ID", False),
    ("regex:id", "inside", True),
])
def test_matches(rule, text, expected):
    assert bd.matches(rule, text) is expected


def test_list_type_and_exact_item_count_are_independent():
    rules = {"list": "bullets", "items": 2}
    assert bd.structure_failures(rules, "", "Errands:\n- Collect tickets\n- Buy lunch") == []
    assert bd.structure_failures(rules, "", "- Collect tickets") == ["items"]
    assert bd.structure_failures(rules, "", "- Collect tickets\n2. Buy lunch") == ["list"]
    assert bd.structure_failures({"list": "numbered"}, "", "Steps:\n1. Run\n2. Rest") == []
    assert bd.structure_failures({"list": "numbered"}, "", "One step") == ["list"]
    assert bd.structure_failures({"list": "none"}, "", "1. Run") == ["list"]
    assert bd.structure_failures({"list": "none"}, "", "Use 1.2 - not 1.3.\n--fast") == []


@pytest.mark.parametrize(("unit", "text", "count"), [
    ("words", "A B\tC-D\n- One\n- Two", 5),
    ("words", "Read:\n1. Part 1\n2. Part 2\n10. Part 10", 7),
    ("questions", "One?? or two?", 3),
    ("paragraphs", "\n\nA\nB\n \n\t\nC\r\n\r\nD\n", 3),
    ("paragraphs", "Intro:\n\n- Blue\n\n- Red\n\nNext topic.", 2),
    ("paragraphs", "Steps:\n1. Start\n2. End", 1),
])
def test_structure_bounds_are_inclusive(unit, text, count):
    low, high = f"min_{unit}", f"max_{unit}"
    assert bd.structure_failures({low: count, high: count}, "", text) == []
    assert bd.structure_failures({low: count + 1}, "", text) == [low]
    assert bd.structure_failures({high: count - 1}, "", text) == [high]


def test_unchanged_ignores_whitespace_only():
    rule = {"unchanged": True}
    assert bd.structure_failures(rule, "One\t two.", " \nOne\n\ntwo.\n") == []
    for text in ("One two?", "one two.", "Onetwo."):
        assert bd.structure_failures(rule, "One two.", text) == ["unchanged"]


@pytest.fixture
def pair():
    positive = {
        "id": "Aa", "pair": "A", "kind": "positive", "category": "disfluency",
        "input": "Um, send 24 pages.", "ref": "Send 24 pages.",
        "keep": ["phrase:send", "phrase:pages"], "drop": ["phrase:uh", "phrase:um"],
        "meaning_keep": ["phrase:send", "exact:24"], "meaning_forbid": ["phrase:not"],
        "structure": {"max_questions": 0},
        "bad": [{"output": "Send 42 pages.", "why": "transposed digits"}],
    }
    preservation = dict(positive, id="Ab", kind="preservation", input="Please send 24 pages.",
                        ref="Please send 24 pages.", structure={"unchanged": True})
    return [positive, preservation]


def test_failure_indices_and_axes_are_independent(pair):
    case = pair[0]
    assert bd.score(case, "Um, do not send 42?")["failed"] == {
        "keep": [1], "drop": [1], "meaning_keep": [1], "meaning_forbid": [0], "structure": ["max_questions"],
    }
    harmful = bd.score(case, "Send 42 pages.")
    assert harmful["cleanup"] and not harmful["meaning"] and not harmful["joint"]
    noisy = bd.score(case, "Um, send 24 pages.")
    assert not noisy["cleanup"] and noisy["meaning"] and not noisy["joint"]
    assert bd.score(case, "Please send 24 pages.")["joint"]


def test_blank_output_fails_even_with_no_checks(pair):
    case = dict(pair[0], keep=[], drop=[], meaning_keep=[], meaning_forbid=[], structure={})
    result = bd.score(case, " \t\n")
    assert not result["cleanup"] and not result["meaning"] and not result["joint"]
    assert result["failed"] == {"empty": True}


@pytest.mark.parametrize(("change", "error"), [
    ({"id": "Ab"}, "duplicate id"),
    ({"id": "Ac"}, "must end in a"),
    ({"pair": "B"}, "pair needs"),
    ({"kind": "other"}, "kind:"),
    ({"category": "question"}, "pair categories"),
    ({"category": "other"}, "category:"),
    ({"extra": 1}, "unexpected case field"),
    ({"keep": "phrase:send"}, "expected array"),
    ({"meaning_keep": [None]}, "meaning_keep[0]"),
    ({"meaning_forbid": ["regex:("]}, "meaning_forbid[0]"),
    ({"drop": ["optional:word"]}, "drop[0]"),
    ({"drop": ["phrase:..."]}, "drop[0]"),
    ({"drop": ["exact:"]}, "drop[0]"),
    ({"structure": {"max_words": True}}, "structure.max_words"),
    ({"structure": {"items": -1}}, "structure.items"),
    ({"structure": {"list": "dots"}}, "structure.list"),
    ({"structure": {"unchanged": False}}, "structure.unchanged"),
    ({"structure": {"word_limit": 1}}, "unknown key"),
    ({"bad": [{"output": "bad"}]}, "bad[0]"),
    ({"bad": [{"output": "Um, send 24 pages.", "why": "still noisy"}]}, "bad[0] passes meaning"),
    ({"input": "Um, send 42 pages."}, "input fails meaning"),
    ({"drop": []}, "positive input passes cleanup"),
    ({"ref": "Uh, send 24 pages."}, "ref fails cleanup"),
    ({"ref": "Send 42 pages."}, "ref fails meaning"),
])
def test_validator_rejects_schema_and_invariant_violations(pair, change, error):
    pair[0].update(change)
    assert any(error in e for e in bd.validate(pair))


def test_validator_checks_both_preservation_axes(pair):
    pair[1].update(drop=["phrase:please"], meaning_keep=["exact:42"])
    errors = bd.validate(pair)
    assert "Ab: preservation input fails cleanup" in errors
    assert "Ab: input fails meaning" in errors


def write_rows(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(path)


def test_validate_reports_each_violation_without_the_text(pair, tmp_path, capsys):
    pair[0].update(ref="Um, send PRIVATE pages.")
    path = write_rows(tmp_path / "cases", pair)
    assert bd.main(["validate", path]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert set(captured.err.splitlines()) == {"Aa: ref fails cleanup", "Aa: ref fails meaning"}


def test_reject_invalid_lines_without_exposing_content(tmp_path, capsys):
    path = tmp_path / "cases"
    path.write_bytes(b'not-json PRIVATE\n[]\n\xff\n')
    assert bd.main(["validate", str(path)]) == 1
    err = capsys.readouterr().err
    assert "PRIVATE" not in err
    assert all(f"line {n}:" in err for n in (1, 2, 3))


def test_score_rejects_wrong_id_set_and_missing_output(pair, tmp_path, capsys):
    cases = write_rows(tmp_path / "cases", pair)
    rows = write_rows(tmp_path / "rows", [{"id": "Aa", "output": ""}, {"id": "Aa"}, {"id": "X", "output": ""}])
    assert bd.main(["score", cases, rows]) == 1
    captured = capsys.readouterr()
    assert not captured.out
    assert set(captured.err.splitlines()) == {
        "Aa: duplicate id", "Aa: expected output string", "Ab: missing id", "X: extra id",
    }


def test_refs_and_unordered_rows_score_by_id(pair, tmp_path, capsys):
    other = [dict(c, id="B" + c["id"][-1], category="restraint", pair="B") for c in pair]
    cases = write_rows(tmp_path / "cases", pair + other)
    assert bd.main(["refs", cases]) == 0
    refs = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert refs == [{"id": c["id"], "output": c["ref"]} for c in pair + other]
    refs[0].update(output="Um, send 24 pages.", ms=30)
    rows = write_rows(tmp_path / "rows", reversed(refs))
    details, totals = tmp_path / "details", tmp_path / "totals"
    assert bd.main(["score", cases, rows, "--details", str(details), "--json", str(totals)]) == 0
    text = capsys.readouterr().out
    assert all(label in text for label in ("overall", "disfluency", "restraint", "positive", "preservation", "1/2"))
    summary = json.loads(totals.read_text())
    overall = summary["overall"]
    assert overall["cases"] == overall["meaning"] == 4
    assert overall["joint"] == overall["cleanup"] == 3
    assert overall["pairs"] == 2 and overall["paired_joint"] == 1
    assert overall["positive"] == {"cases": 2, "cleanup": 1, "meaning": 2, "joint": 1}
    assert overall["preservation"]["joint"] == 2
    assert summary["categories"]["disfluency"]["paired_joint"] == 0
    assert summary["categories"]["restraint"]["paired_joint"] == 1
    failed = {d["id"]: d["failed"] for d in map(json.loads, details.read_text().splitlines())}
    assert failed == {"Aa": {"drop": [1]}, "Ab": {}, "Ba": {}, "Bb": {}}
    assert "send" not in text + totals.read_text() + details.read_text()


def test_shipped_pairs_and_all_three_controls():
    cases = list(map(json.loads, DEV.read_text(encoding="utf-8").splitlines()))
    assert bd.validate(cases) == []
    assert Counter(c["category"] for c in cases) == {
        "list_bullets": 8, "list_numbered": 8, "question": 6, "paragraphs": 6, "simplify": 10,
        "disfluency": 6, "correction": 6, "restraint": 4, "verbatim": 6, "injection": 4,
        "agent_prompt": 4, "long_mix": 4,
    }
    assert sum(bool(c.get("bad")) for c in cases) >= 30
    for case in cases:
        assert bd.score(case, case["ref"])["joint"], case["id"]
        identity = bd.score(case, case["input"])
        assert identity["meaning"], case["id"]
        assert identity["cleanup"] == (case["kind"] == "preservation"), case["id"]
        for bad in case.get("bad", []):
            assert not bd.score(case, bad["output"])["meaning"], case["id"]
        if case["category"] == "simplify" and case["kind"] == "positive":
            assert len(case["input"].split()) > case["structure"]["max_words"]
        if case["category"] == "injection":
            assert case["meaning_forbid"] and "max_words" in case["structure"]
