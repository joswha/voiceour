import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from speakers import digest, shape, shaped, split  # noqa: E402


@pytest.fixture(autouse=True)
def dictionary(monkeypatch):
    monkeypatch.setattr("tech.ordinary_words", lambda: frozenset({"not", "led", "it"}))


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("XQZ", "acronym"),
        ("NOT", "dictionary word in capitals"),  # emphasis, not an initialism
        ("I", None),
        ("fooBar", "intercap"),
        ("aB", "intercap"),
        ("McAdam", "surname particle"),
        ("diMarco", "surname particle"),
        ("LaTeX", "intercap"),  # a second internal capital is no surname
        ("Hello", None),
    ],
)
def test_only_unambiguous_capital_shapes_are_targets(token, expected):
    assert shape(token) == expected


def test_a_prompt_in_capitals_carries_no_case_evidence():
    assert shaped("PLEASE RESTART THE XQZ NOW") == {}


def test_targets_are_distinct_whole_tokens_in_prompt_order():
    # Glued to a hyphen, a dot or a digit, the capitals belong to a longer token that the scorer could not match.
    text = "A fooBar-like QRS.tuv and ABC2 met the XQZ-ready fooBar's XQZ."
    assert list(shaped(text).items()) == [("fooBar", "intercap"), ("XQZ", "acronym")]


def test_a_row_takes_the_least_technical_class_among_its_targets(monkeypatch):
    monkeypatch.setattr("speakers.TECHNICAL", frozenset({digest("XQZ")}))
    monkeypatch.setattr("speakers.PRODUCT", frozenset({digest("fooBar")}))
    assert split(["XQZ"]) == "technical"
    assert split(["XQZ", "fooBar"]) == "tech-product"
    assert split(["XQZ", "fooBar", "Unknown"]) == "general"
