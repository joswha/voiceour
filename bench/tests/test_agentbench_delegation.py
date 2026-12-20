import io
import json
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import delegation as pilot  # noqa: E402


def test_sessions_cover_every_case_once_without_concentrating_a_stack():
    decks = pilot.load_decks()
    pilot.audit(decks)
    used = set()
    for split, slots in pilot.SLOTS.items():
        cases = {pilot.card(pack, case) for pack in decks[split] for case in pack["cases"]}
        assert cases.isdisjoint(used)
        used.update(cases)
        for slot in slots:
            hand = list(pilot.assignments(decks[split], slot))
            assert {text for _, _, text in hand} == cases
            for session in (1, 2):
                spread = Counter(text.partition("  |")[0] for s, _, text in hand if s == session)
                assert sorted(spread.values()) == [2] * 5 + [3] * 5


@pytest.mark.parametrize("field", ["repo", "task", "terms", "unlabelled", "duplicate case"])
def test_cross_split_leaks_including_aliases_and_prose(field):
    decks = pilot.load_decks()
    source, dest = decks["train"][0], decks["qualification"][0]
    if field == "terms":
        dest["terms"].append("RABBIT-mq")
    elif field == "unlabelled":
        dest["cases"][0][2] += " Rabbit M.Q."
    elif field == "duplicate case":
        dest["cases"][0][1:] = source["cases"][0][1:]
    else:
        dest[field] = source[field].upper().replace(" ", "_")
    with pytest.raises(ValueError):
        pilot.audit(decks)


@pytest.fixture
def decks():
    return pilot.load_decks()


def observation(decks, index=0, split="train"):
    slot = pilot.SLOTS[split].start
    code = list(pilot.assignments(decks[split], slot))[index][1]
    return {
        "id": code, "scope": split, "opt_in": True, "sandbox_screened": True,
        "verbatim_verified": True, "intended_confirmed": True, "asr_error": False,
        "verbatim": "rabbit M Q dash dash ack five no four without duplicate labels",
        "intended": "RabbitMQ --ack 4 without duplicate labels", "self_repair": True,
        "critical_values": ["RabbitMQ", "--ack", "4"], "candidate_sha256": pilot.digest("fixture"),
        "raw_transcript": "rabbit M Q dash dash ack five no four without duplicate labels",
        "final_text": "RabbitMQ --ack-mode 40 with duplicate labels", "polarity": {"without": "reversed"},
        "constraints": {"without duplicate labels": "lost"}, "unsupported": False,
        "correction_needed": True, "correction_ms": 730, "sandbox_pair": None,
    }


def paired(row, typed="pass", recognized="fail"):
    def arm(field, outcome):
        return {"input_sha256": pilot.digest(row[field]), "setup_sha256": pilot.digest("sandbox"), "outcome": outcome}

    return {**row, "sandbox_pair": {"reset_verified": True, "typed": arm("intended", typed),
                                   "recognized": arm("final_text", recognized)}}


def measure(decks, *rows):
    return pilot.score(map(json.dumps, rows), decks, "train")


def test_speaker_and_session_coverage_are_not_instruction_counts(decks):
    result = measure(decks, observation(decks), observation(decks, 1), observation(decks, 25))
    assert result["submitted"] == 3
    assert result["speaker_slots_submitted"] == 1
    assert result["sessions_submitted"] == 2


def test_preserving_speech_is_not_preserving_intent_and_terms_are_literal(decks):
    row = observation(decks)
    report = measure(decks, row)
    assert report["word_errors"]["raw_vs_verbatim"]["uwer"] == 0
    assert report["word_errors"]["raw_vs_intended"]["uwer"] > 0
    assert report["critical_values"]["raw_transcript"]["misses"] == 3
    assert report["critical_values"]["final_text"] == {"misses": 2, "rows_with_miss": 1}
    assert report["delivery_review"]["polarity"]["reversed"] == 1
    assert report["delivery_review"]["constraints"]["lost"] == 1
    assert report["correction"] == {"spoken_repairs_submitted": 1, "needed": 1, "timed": 1, "total_ms": 730}
    assert "RabbitMQ" not in json.dumps(report)
    assert report["sandbox"]["pairs"] == 0


def test_asr_failure_is_not_an_empty_recognition_or_a_sandbox_loss(decks):
    failed = {**observation(decks), **dict.fromkeys(pilot.OUTPUTS), "asr_error": True}
    empty = {**observation(decks, 1), "raw_transcript": "", "final_text": "", "polarity": {"without": "lost"},
             "correction_ms": None}
    report = measure(decks, failed, empty)
    assert report["scored"] == report["asr_errors"] == 1
    assert report["word_errors"]["delivered_vs_intended"]["uwer"] == 1
    assert report["critical_values"]["opportunities"] == 3
    assert report["critical_values"]["final_text"]["misses"] == 3
    assert report["correction"]["total_ms"] is None
    assert report["sandbox"]["not_run"] == 1


def test_joint_instruction_success_counts_each_failure_once_and_keeps_failed_asr_in_denominator(decks):
    def kept(i):
        row = observation(decks, i)
        return {**row, "final_text": row["intended"], "polarity": {"without": "kept"},
                "constraints": {"without duplicate labels": "kept"}, "correction_needed": False, "correction_ms": None}

    failed = {**kept(5), **dict.fromkeys(pilot.OUTPUTS), "asr_error": True}
    report = measure(decks, kept(0), {**kept(1), "unsupported": True}, observation(decks, 2),
                     {**kept(3), "polarity": {"without": "unclear"}}, {**kept(4), "correction_needed": True}, failed)
    assert report["instructions"] == {
        "with_obligations": 5, "all_obligations_kept": 3, "no_correction": 3, "intact": 1,
        "intact_share_of_submissions": 1 / 6,
    }


def test_sandbox_matrix_keeps_discordant_pairs_and_execution_errors_separate(decks):
    result = measure(decks, paired(observation(decks)), paired(observation(decks, 1), "fail", "pass"),
                     paired(observation(decks, 2), "pass", "error"), observation(decks, 3))["sandbox"]
    assert result["pairs"] == 3 and result["not_run"] == 1
    assert result["typed_by_recognized"]["pass"] == {"pass": 0, "fail": 1, "error": 1}
    assert result["typed_by_recognized"]["fail"]["pass"] == 1


@pytest.mark.parametrize("fault", ["missing", "reset", "setup", "corrected"])
def test_only_reset_matched_runs_on_the_two_correct_inputs_can_pair(decks, fault):
    row = paired(observation(decks))
    pair = row["sandbox_pair"]
    if fault == "missing":
        del pair["recognized"]
    elif fault == "reset":
        pair["reset_verified"] = False
    elif fault == "setup":
        pair["recognized"]["setup_sha256"] = pilot.digest("changed checks")
    else:
        pair["recognized"]["input_sha256"] = pair["typed"]["input_sha256"]
    with pytest.raises(ValueError, match="sandbox"):
        measure(decks, row)


@pytest.mark.parametrize("change", [
    {"opt_in": 1}, {"sandbox_screened": False}, {"verbatim_verified": None}, {"intended_confirmed": False},
    {"history": []}, {"vocabulary": []}, {"audio_path": "sandbox.wav"}, {"verbatim": "demo@example.invalid"},
    {"intended": "~/private/work"}, {"raw_transcript": "ghp_example"}, {"final_text": "API_KEY=example"},
    {"critical_values": ["Rabbit"]}, {"critical_values": ["4", "4"]}, {"polarity": {"never": "kept"}},
    {"polarity": {"with": "kept"}},
    {"constraints": {"without duplicate labels": True}}, {"verbatim": "Open Telemetry"},
    {"scope": "dev"}, {"correction_needed": False}, {"asr_error": True},
])
def test_unverified_unsafe_or_unanchored_inputs_are_not_scored(decks, change):
    with pytest.raises(ValueError):
        measure(decks, {**observation(decks), **change})


def test_duplicate_foreign_and_mixed_candidate_rows_cannot_inflate_coverage(decks):
    first = observation(decks)
    for other in (first, {**observation(decks, split="dev"), "scope": "train"},
                  {**observation(decks, 1), "candidate_sha256": pilot.digest("other")}):
        with pytest.raises(ValueError):
            measure(decks, first, other)
    with pytest.raises(ValueError, match="duplicate field"):
        pilot.score(['{"opt_in":false,' + json.dumps(first)[1:]], decks, "train")


def test_qualification_requires_frozen_candidate_and_complete_allocation(decks):
    row = {**observation(decks, split="qualification"), "verbatim": "cannot move", "intended": "Cannot move",
           "critical_values": [], "polarity": {"Cannot": "changed"}, "constraints": {}}
    with pytest.raises(ValueError, match="frozen"):
        pilot.score([json.dumps(row)], decks, "qualification")
    with pytest.raises(ValueError, match="incomplete"):
        pilot.score([json.dumps(row)], decks, "qualification", row["candidate_sha256"])


def test_rejection_does_not_echo_input_or_publish_partial_scores(decks, monkeypatch, capsys):
    rows = [observation(decks), {**observation(decks, 1), "raw_transcript": "private@example.invalid"}]
    monkeypatch.setattr(sys, "argv", ["delegation", "score", "--split", "train"])
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(map(json.dumps, rows))))
    with pytest.raises(SystemExit) as stopped:
        pilot.main()
    assert stopped.value.code != 0
    output = capsys.readouterr()
    assert not output.out and "private@example.invalid" not in output.err
