"""bench/agentbench/vcb_score.py: the leaderboard's WER, the two entity rules and the score command's refusals."""

import hashlib
import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import vcb_score  # noqa: E402
from vcb_score import (  # noqa: E402
    _align,
    _pinned,
    exact,
    leaderboard_normalize,
    leaderboard_wer,
    read_hypotheses,
    recovered,
    score_rows,
)

MARK = "zebraquartz"  # in every transcript given to the command, so a leak shows up in its output


@pytest.mark.parametrize(
    ("text", "normalized"),
    [  # Each differs from the Whisper normalizer the rest of the bench uses.
        ("Oh, I see four oh one", "oh i see 401"),
        ("the B B C sent a 5 G phone to a big cat", "the bbc sent a5g phone to a big cat"),
        ("Meet at 2:00 PM, not 11:30", "meet at 2 pm not 11 30"),
        ("Um, well [laughs] (really) OK then <unk>", "well really okay then"),
        ("Wi-Fi and e-mail, et cetera", "wifi and email etc"),
        ("Jon and Sara's colour", "john and sarah s color"),
        ("uhh hmm mm-hmm yes", "yes"),
    ],
)
def test_normalization_is_the_leaderboards(text, normalized):
    assert leaderboard_normalize(text) == normalized


def _kaldialign(ref, hyp):
    """kaldialign's LevenshteinEditDistanceCompound, transcribed cell by cell: (ins, del, sub)."""
    table = [[None] * (len(hyp) + 1) for _ in range(len(ref) + 1)]
    for i in range(len(ref) + 1):
        table[i][0] = (i, 0, i, 0)
    for j in range(len(hyp) + 1):
        table[0][j] = (j, j, 0, 0)
    for i in range(1, len(ref) + 1):
        for j in range(1, len(hyp) + 1):
            differs = ref[i - 1] != hyp[j - 1]
            sub, dele, ins = table[i - 1][j - 1][0] + differs, table[i - 1][j][0] + 1, table[i][j - 1][0] + 1
            if sub < ins and sub < dele:
                _, a, b, c = table[i - 1][j - 1]
                cell = (sub, a, b, c + differs)
            elif dele < ins:
                _, a, b, c = table[i - 1][j]
                cell = (dele, a, b + 1, c)
            else:
                _, a, b, c = table[i][j - 1]
                cell = (ins, a + 1, b, c)
            merged = ref[i - 1]
            for k in range(2, i + 1):
                merged = ref[i - k] + merged
                if len(merged) > len(hyp[j - 1]):
                    break
                if merged == hyp[j - 1] and table[i - k][j - 1][0] < cell[0]:
                    cell = table[i - k][j - 1]
            merged = hyp[j - 1]
            for k in range(2, j + 1):
                merged = hyp[j - k] + merged
                if len(merged) > len(ref[i - 1]):
                    break
                if merged == ref[i - 1] and table[i - 1][j - k][0] < cell[0]:
                    cell = table[i - 1][j - k]
            table[i][j] = cell
    return table[-1][-1][1:]


def test_alignment_counts_equal_kaldialigns_on_compounds_and_ties():
    rng = random.Random(20261218)
    words = ["a", "b", "ab", "ba", "c", "abc", "bc", "cab"]
    for _ in range(3000):
        ref = rng.choices(words, k=rng.randint(0, 7))
        hyp = rng.choices(words, k=rng.randint(0, 7))
        assert _align(ref, hyp) == _kaldialign(ref, hyp), (ref, hyp)


def test_wer_pools_recordings_merges_compounds_and_leaves_out_empty_references():
    score = leaderboard_wer(
        ["white paper", "alpha bravo charlie delta echo foxtrot golf hotel", "[laughs]"],
        ["whitepaper", "alpha bravo charlie delta echo foxtrot golf india juliet", "anything"],
    )
    assert (score["ins"], score["del"], score["sub"], score["reference_words"]) == (1, 0, 1, 10)
    assert score["percent"] == 20.0  # 2 errors over 10 words, not the mean of 0% and 25%
    assert (score["recordings_scored"], score["recordings_excluded"]) == (2, 1)
    assert leaderboard_wer(["whitepaper"], ["white paper"])["wer"] == 0


def _entity(kind, canonical, acoustic):
    return {"type": kind, "canonical": canonical, "acoustic": acoustic}


PHONE = _entity("phone_number", "314-555-0829", "three one four five five five zero eight two nine")
FLAG = _entity("cli_flag", "--audit", "double dash audit")
EMAIL = _entity("email_address", "jo.rae@oakgrove.net", "J O dot R A E at oak grove dot net")
VARIABLE = _entity("environment_variable", "RATE_LIMIT", "all caps rate underscore limit")
PORT = _entity("port_number", "6160", "port six one six zero")
SERIAL = _entity("reference_id", "BOP-5091-AZ", "B O P dash five oh nine one dash A Z")
AMOUNT = _entity("currency_amount", "$428.07", "four hundred twenty eight dollars and seven cents")
VERSION = _entity("version", "v2.18.0", "v2 dot 18 dot 0")
PATH = _entity("file_path", "cfg/jobs.yaml", "cfg slash jobs dot yaml")
SPELLED = _entity("spelled_sequence", "M E L L A", "M E L L A")
WEIGHT = _entity("measurement", "42.8 lb", "forty two point eight pounds")
DATE = _entity("date", "October 1, 2026", "October 1 2026")
EXTENSION = _entity("phone_extension", "ext7101", "extension seven one oh one")
SYMBOL = _entity("code_symbol", "billingReviewLock", "camel case billing review lock")


@pytest.mark.parametrize(
    ("entity", "transcript", "found"),
    [  # Mostly the synthetic controls of the judge's public prompt.
        (PHONE, "call 3145 550829 first", True),
        (PHONE, "call 3145 5508299", False),  # one digit too many
        (PHONE, "dial 3145550829. Seven people answered", False),  # a sentence mark hides no digit
        (FLAG, "pass dash dash audit", True),
        (FLAG, "pass double-dash audit", True),
        (FLAG, "pass dash audit", False),
        (FLAG, "pass dash dash dash audit", False),
        (FLAG, "include-dash audit", False),  # a joined hyphen is no second dash
        (EMAIL, "write Jo dot Rae at oak grove dot net", True),
        (EMAIL, "write J-O dot R-A-E at oakgrove.net.", True),
        (EMAIL, "write Jo Rae at oak grove dot net", False),  # the dot is never supplied
        (EMAIL, "write Jo dot Ray at oak grove dot net", False),
        (VARIABLE, "set all caps rate underscore limit", True),
        (VARIABLE, "set all caps rate limit", False),
        (PORT, "on port six one six zero", True),
        (PORT, "on port 616. Oh, then the alert changed", False),  # an interjection is no zero
        (PORT, "on port 4 6160", False),
        (SERIAL, "B O P dash five O nine one dash A Z", True),  # a spoken O between digits is a zero
        (SERIAL, "it is bop 5091 az", True),
        (SERIAL, "it is BOP-5O91-AZ", False),  # a written O inside a token is a letter
        (AMOUNT, "four hundred twenty-eight dollars and seven cents", True),
        (AMOUNT, "it is $428.07 cents", True),
        (AMOUNT, "estimated payment 428.07", False),  # no currency
        (AMOUNT, "about 400. $28.07 now", False),
        (VERSION, "use v2 dot 18 dot 0", True),
        (VERSION, "use v2.18.0. Zero", False),
        (VERSION, "on v2.18.0.1 now", False),
        (PATH, "open cfg slash jobs dot yaml", True),
        (PATH, "open cfg. Slash jobs dot yaml", False),  # the mark may be a literal dot
        (SPELLED, "spelled MEL. LA", True),
        (SPELLED, "spelled M E L A", False),
        (SPELLED, "spelled M E L L A N", False),  # part of a longer spelling
        (WEIGHT, "it weighs 42.8 lbs", True),
        (WEIGHT, "it costs £42.8", False),  # a currency is no weight
        (DATE, "due October first, twenty twenty six", True),
        (DATE, "due 2026-10-01", True),
        (DATE, "due October 11, 2026", False),
        (EXTENSION, "extension number seven one O one", True),
        (EXTENSION, "send it to x7101", True),
        (EXTENSION, "extension 71011", False),
        (SYMBOL, "use Camille case billing review lock", True),
        (SYMBOL, "use camel case billing preview lock", False),
    ],
)
def test_recovered_reads_spoken_forms_and_never_repairs_a_value(entity, transcript, found):
    assert recovered(transcript, entity) is found


def test_exact_needs_the_written_value_where_recovered_reads_the_spoken_one():
    spoken, written = "B O P dash five oh nine one dash A Z", "ticket BOP-5091-AZ."
    assert not exact(spoken, SERIAL) and recovered(spoken, SERIAL)
    assert exact(written, SERIAL) and recovered(written, SERIAL)
    assert not exact("ticket bop-5091-az", SERIAL) and not exact("ticket BOP-5091-AZ-2", SERIAL)


ROWS = [
    {"id": "it-1", "split": "it", "part": "dev", "reference": "Run it with --audit now.",
     "acoustic": "Run it with double dash audit now.", "entities": [FLAG]},
    {"id": "it-2", "split": "it", "part": "sealed", "reference": "Open port 6160 on BOP-5091-AZ.",
     "acoustic": "Open port six one six zero on B O P dash five oh nine one dash A Z.", "entities": [PORT, SERIAL]},
    {"id": "pay-1", "split": "pay", "part": "dev", "reference": "Charge $428.07 today.",
     "acoustic": "Charge four hundred twenty eight dollars and seven cents today.", "entities": [AMOUNT]},
]


def test_score_keeps_the_two_references_and_the_two_entity_rules_apart():
    said = score_rows(ROWS, [row["acoustic"] for row in ROWS])
    wrote = score_rows(ROWS, [row["reference"] for row in ROWS])
    assert said["overall"]["wer"]["leaderboard"]["wer"] == 0 < said["overall"]["wer"]["canonical"]["wer"]
    assert wrote["overall"]["wer"]["canonical"]["wer"] == 0 < wrote["overall"]["wer"]["leaderboard"]["wer"]
    assert (said["overall"]["entities"], said["overall"]["exact"], said["overall"]["recovered"]) == (4, 0, 4)
    assert (wrote["overall"]["exact"], wrote["overall"]["recovered"]) == (4, 4)

    mixed = score_rows(ROWS, ["Run it with dash audit now.", "Open port 6160 on bop 5091 az.", ""])
    assert (mixed["overall"]["exact"], mixed["overall"]["recovered"]) == (1, 2)
    assert mixed["overall"]["complete_recordings"] == {"exact": 0, "recovered": 1}
    assert mixed["by_domain"]["it"]["recovered"] == 2 and mixed["by_domain"]["pay"]["recovered"] == 0
    assert mixed["by_part"]["sealed"]["complete_recordings"]["recovered"] == 1
    assert mixed["by_entity_type"]["port_number"] == {"entities": 1, "exact": 1, "recovered": 1}
    assert mixed["by_domain"]["pay"]["wer"]["canonical"]["del"] == 3  # an empty transcript stays in the count


def _jsonl(path, records):
    path.write_text("".join(json.dumps(record) + "\n" for record in records))
    return path


def test_hypotheses_follow_manifest_order_and_skip_a_metadata_row(tmp_path):
    native = _jsonl(tmp_path / "native.jsonl", [
        {"type": "bench_meta", "mode": "pipeline"},
        *({"type": "row", "id": row["id"], "final_text": row["id"].upper(), "error": None} for row in reversed(ROWS)),
    ])
    assert read_hypotheses(native, "final_text", ROWS) == ["IT-1", "IT-2", "PAY-1"]
    published = _jsonl(tmp_path / "published.jsonl", [{"audio_id": row["id"], "pred_text": "x"} for row in ROWS])
    assert read_hypotheses(published, "pred_text", ROWS) == ["x", "x", "x"]


@pytest.mark.parametrize(
    "records",
    [
        [{"id": "it-1", "t": "a"}, {"id": "it-2", "t": "a"}],  # a recording is missing
        [{"id": row["id"], "t": "a"} for row in ROWS] + [{"id": "other", "t": "a"}],
        [{"id": row["id"], "t": "a"} for row in ROWS] + [{"id": "it-1", "t": "b"}],
        [{"id": "it-1", "t": "a"}, {"id": "it-2", "t": None}, {"id": "pay-1", "t": "a"}],
        [{"id": row["id"], "t": "a", "error": "decode failed" if row["id"] == "it-2" else None} for row in ROWS],
    ],
)
def test_hypotheses_that_are_not_this_manifests_complete_run_are_refused(tmp_path, records):
    with pytest.raises(ValueError):
        read_hypotheses(_jsonl(tmp_path / "hyp.jsonl", records), "t", ROWS)


def test_score_command_writes_counts_and_no_transcript_reference_or_value(tmp_path, monkeypatch):
    manifest = _jsonl(tmp_path / "manifest.jsonl", ROWS)
    transcripts = [{"id": row["id"], "raw_transcript": f"{MARK} {row['acoustic']}"} for row in ROWS]
    hyp = _jsonl(tmp_path / "hyp.jsonl", transcripts)
    output = tmp_path / "out" / "score.json"
    argv = ["vcb_score.py", "score", "--manifest", str(manifest), "--hyp", str(hyp), "--field", "raw_transcript",
            "--output", str(output)]
    monkeypatch.setattr(sys, "argv", argv)
    vcb_score.main()
    written = output.read_text()
    assert json.loads(written)["overall"]["recovered"] == 4
    assert not any(leak in written for leak in (MARK, "audit", "BOP", "Charge", "dash"))
    with pytest.raises(FileExistsError):  # evidence is never overwritten
        vcb_score.main()


def test_a_replaced_run_file_is_refused(tmp_path):
    (tmp_path / "run.jsonl").write_text("first\n")
    digest = hashlib.sha256(b"first\n").hexdigest()
    assert _pinned(tmp_path, "run.jsonl", digest) == b"first\n"
    (tmp_path / "run.jsonl").write_text("second\n")
    with pytest.raises(ValueError):
        _pinned(tmp_path, "run.jsonl", digest)
