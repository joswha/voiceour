"""bench/agentbench/general_errors.py: edit regions, their causes, cross-arm evidence and the macro arithmetic."""

import sys
from pathlib import Path

import jiwer
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from general_errors import (  # noqa: E402
    GRANITE,
    NATURAL,
    OH,
    Region,
    Row,
    Scale,
    cased,
    classify,
    confusions,
    counts,
    cut_off,
    piece,
    regions,
    reproduce,
    slots,
    span,
    vote,
)

KNOWN = frozenset(
    "a an and at big cat dog down fence for go he home i in is it its meeting my of on over quarter ran sat see set "
    "she so the then they to up walk was we went will you".split()
)


def row(reference, raw=None, split="ami"):
    ref, raw = reference.split(), raw or reference
    return Row("r", split, "c", ref, bool(OH.search(raw)), cut_off(raw, ref), *cased(raw))


def cause(reference, hypothesis, agree=0, raw=None, said=None):
    """The class and kind of the first region of one hypothesis."""
    item = row(reference, raw)
    at, gaps = slots(item.ref, hypothesis.split())
    start, end = regions(item.ref, at, gaps)[0]
    return classify(item, start, end, span(at, gaps, start, end), counts(item.ref, at, gaps, start, end), agree,
                    bool(OH.search(said or hypothesis)), KNOWN, frozenset(item.ref))


@pytest.mark.parametrize("reference,hypothesis", [
    ("the cat sat on the mat", "a the cat on mat mat down"),
    ("the cat sat", ""),
    ("", "the cat"),
    ("we went home", "so we went home then"),
    ("one two three four five", "one too tree for five"),
    ("go home", "go home"),
])
def test_regions_hold_every_edit_of_a_row_exactly_once(reference, hypothesis):
    ref, hyp = reference.split(), hypothesis.split()
    at, gaps = slots(ref, hyp)
    found = regions(ref, at, gaps)
    total = sum(sum(counts(ref, at, gaps, start, end).values()) for start, end in found)
    scored = jiwer.process_words(reference, hypothesis) if ref else None
    assert total == (scored.substitutions + scored.deletions + scored.insertions if scored else len(hyp))
    assert all(a_end < b_start for (_, a_end), (b_start, _) in zip(found, found[1:], strict=False))
    assert span(at, gaps, 0, len(ref)) == tuple(hyp)


def test_another_arm_is_read_on_the_same_reference_span():
    ref = "we will see you at home".split()
    granite = slots(ref, "we see you at the home".split())
    assert regions(ref, *granite) == [(1, 2), (5, 5)]
    same, right, other = (slots(ref, text.split()) for text in (
        "we see you at home", "we will see you at home", "we shall see you at a home"))
    assert span(*same, 1, 2) == span(*granite, 1, 2) == ()
    assert span(*right, 1, 2) == ("will",) and span(*other, 1, 2) == ("shall",)
    assert span(*granite, 5, 5) == ("the",) and span(*other, 5, 5) == ("a",) and span(*right, 5, 5) == ()
    assert sum(counts(ref, *other, 5, 5).values()) == 1 and not sum(counts(ref, *right, 5, 5).values())


@pytest.mark.parametrize("reference,hypothesis,expected", [
    ("we set up the dog", "we setup the dog", ("compound", "joined")),
    ("my p c is big", "my pc is big", ("number", "letters")),
    ("quarter 2 was big", "quarter ii was big", ("number", "same_digits")),
    ("we went 5 home", "we went 10 home", ("number", "different_digits")),
    ("we ah went home", "we went home", ("disfluency", "hesitation")),
    ("we went home", "we you know went home", ("disfluency", "discourse_marker")),
    ("we we went home", "we went home", ("disfluency", "repetition")),
    ("it is big", "its big", ("function", "contraction")),
    ("she saw kaitlin go", "she saw caitlin go", ("compound", "spelling")),
    ("we went home to the big dog", "we went home", ("burst", "truncated_end")),
    ("we went home", "we went home and the cat ran", ("burst", "inserted_speech")),
    ("she saw zorblat go", "she saw the go", ("rare", "unlisted")),
    ("the meeting ran over", "the meetingings ran over", ("garbled", "non_word")),
    ("the cat ran", "a cat ran", ("function", "article")),
    ("we walk home", "we walked home", ("content", "inflection")),
    ("the cat ran", "the dog ran", ("content", "other")),
])
def test_each_region_gets_the_first_class_that_explains_it(reference, hypothesis, expected):
    assert cause(reference, hypothesis) == expected


def test_consensus_marks_the_reference_only_where_no_written_convention_explains_the_region():
    assert cause("the cat ran", "the dog ran", agree=4) == ("reference", "content")
    assert cause("the cat ran", "the dog ran", agree=3) == ("content", "other")
    assert cause("we set up the dog", "we setup the dog", agree=5) == ("compound", "joined")


def test_reference_text_decides_what_only_it_can_tell():
    assert cause("we 0 went home", "we went home", raw="we oh went home") == ("disfluency", "hesitation")
    assert cause("we 0 went home", "we went home") == ("number", "different_digits")
    assert cause("we w went home", "we went home", raw="we w- went home") == ("disfluency", "partial")
    named = "Then we saw Sardinia. Dog is big"
    assert cause("then we saw sardinia dog is big", "then we saw the dog is big", raw=named) == ("rare", "proper_name")
    assert cased("We saw NASA and Rome. Then I'll go")[0] == {"nasa"}
    assert cased("We saw NASA and Rome. Then I'll go")[1] == {"rome"}


@pytest.mark.parametrize("ref,hyp,expected", [
    (("my", "apartment"), ("myartment",), "dropped"),
    (("meetings",), ("meetingings",), "stuttered"),
    (("coops",), ("coopops",), "stuttered"),
    (("joke",), ("jokepe",), None),
    (("cage",), ("cave",), None),
    (("the",), (), None),
])
def test_piece_recognizes_one_lost_or_doubled_run_of_letters(ref, hyp, expected):
    assert piece(ref, hyp) == expected


def corpus(reference="the cat sat on the big dog and went home"):
    rows = [row(reference, split=name) for name in NATURAL]
    sizes = np.array([len(item.ref) for item in rows], dtype=float)
    return rows, Scale(sizes, {name: np.array([item.split == name for item in rows]) for name in NATURAL})


def test_macro_averages_the_sets_and_a_class_is_worth_its_edits_in_each_set():
    rows, scale = corpus()
    scale.sizes[0] = 100
    edits = np.zeros(len(rows))
    edits[0], edits[1] = 5, 5
    assert scale.macro(edits) == pytest.approx((5 + 50) / 9)
    region = Region(1, ("cat",), ("dog",), 1, 0, 0, "content", "other", None, 0, {"x": 0, "y": 1})
    assert scale.points([region]) == pytest.approx(10 / 9)
    assert scale.points([region], "x") == pytest.approx(10 / 9) and scale.points([region], "y") == 0
    assert region.wrong == 1


def test_vote_follows_the_majority_and_the_first_arm_on_a_tie():
    rows, _ = corpus("the cat sat")
    aligned = {
        "g": [slots(item.ref, "the cat sat down".split()) for item in rows],
        "x": [slots(item.ref, "the cat sat".split()) for item in rows],
        "y": [slots(item.ref, "a cat sat".split()) for item in rows],
    }
    assert vote(rows, aligned, ["g", "x", "y"]).tolist() == [0] * 9
    assert vote(rows, aligned, ["g", "x"]).tolist() == [1] * 9
    assert vote(rows, aligned, ["y", "x"]).tolist() == [1] * 9


def test_a_different_normalizer_or_record_refuses_instead_of_scoring():
    rows, scale = corpus()
    edits = {GRANITE: np.ones(len(rows))}
    published = {"label": GRANITE, "uwer_by_split": dict.fromkeys(NATURAL, 10.0), "uwer_macro_natural": 10.0}
    assert reproduce(edits, scale, {"arms": [published]})["uwer_macro_natural"] == 10.0
    with pytest.raises(SystemExit, match="whisper-normalizer"):
        reproduce(edits, scale, {"arms": [published | {"uwer_macro_natural": 9.99}]})


def test_only_confusions_that_recur_in_three_rows_are_listed():
    rows, _ = corpus()

    def region(index, ref, hyp):
        return Region(index, (ref,), (hyp,), 1, 0, 0, "content", "other", None, 0, {})

    found = [region(0, "cat", "cap"), region(1, "cat", "cap"), region(2, "cat", "cap"),
             region(0, "dog", "dock"), region(0, "dog", "dock"), region(1, "dog", "dock")]
    listed = confusions(found, rows, KNOWN)["recognition"]
    assert [(p["reference"], p["granite"], p["count"], p["rows"]) for p in listed["pairs"]] == [("cat", "cap", 3, 3)]
    assert listed["units"] == 6 and listed["recurring_units"] == 3
