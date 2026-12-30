"""The vote changes a word only when both other readers have the same one, and leaves everything else as it was."""

import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import third_vote  # noqa: E402


@pytest.mark.parametrize(
    ("pair", "second", "third", "expected"),
    [
        # Two against one: replace, leave out, add.
        ("We met on the beach, then left.", "we met on the bench then left", "We met on the bench, then left.",
         "We met on the bench then left."),
        ("So the the plan is fine.", "so the plan is fine", "So the plan is fine.", "So the plan is fine."),
        ("I think it works.", "i think that it works", "I think that it works.", "I think that it works."),
        # Every reader has another word, or only one differs: a tie keeps the pair.
        ("We met on the beach.", "we met on the bench", "We met on the peach.", "We met on the beach."),
        ("We met on the beach.", "we met on the beach", "We met on the bench.", "We met on the beach."),
        ("We met on the beach.", "we met on the bench", "We met on the beach.", "We met on the beach."),
        # The readers agree on a part of a longer difference only.
        ("the cat sat down here", "a dog sat town here", "the dog sat down here", "the dog sat down here"),
        # Same words in another writing are no difference.
        ("It cost twenty dollars.", "it cost $20", "It cost $20.", "It cost twenty dollars."),
        # Spoken structure stays with the pair.
        ("open example dot com slash docks", "open example dot com slash docs", "open example dot com slash docs",
         "open example dot com slash docks"),
        # Silence stays silence, and a reader without words has no word to offer.
        ("", "hello there", "hello there", ""),
        ("Good morning.", "good mourning", "", "Good morning."),
    ],
)
def test_vote(pair, second, third, expected):
    assert third_vote.vote(pair, second, third) == expected


def test_result_has_the_words_of_a_majority():
    """On random texts without structure: agreeing readers win outright, and a reader alone never does."""
    words = "stone river cloud paper winter garden silver window market candle".split()
    draw = random.Random(20261230)
    for _ in range(300):
        pair = [draw.choice(words) for _ in range(draw.randint(1, 9))]
        other = [w for w in pair if draw.random() > 0.15]
        other = [draw.choice(words) if draw.random() < 0.2 else w for w in other]
        a, b = " ".join(pair), " ".join(other)
        assert third_vote.vote(a, a, b) == a
        assert third_vote.vote(a, b, a) == a
        if other:
            assert third_vote.vote(a, b, b).split() == other


def test_files(tmp_path, capsys):
    pair, third, out = (tmp_path / name for name in ("pair.jsonl", "third.jsonl", "out.jsonl"))
    text, heard = "We met on the beach.", "we met on the bench"
    pair.write_text("".join(json.dumps({"id": k, "spoken": text, "second": heard}) + "\n" for k in "ab"))
    third.write_text("".join(json.dumps({"id": k, "text": heard, "cut": k == "b"}) + "\n" for k in "ab"))
    third_vote.main(str(pair), str(third), str(out))
    assert [json.loads(line)["spoken"] for line in out.read_text().splitlines()] == ["We met on the bench", text]
    assert "2 recordings, 1 changed" in capsys.readouterr().out
    third.write_text(json.dumps({"id": "b", "text": heard}) + "\n")
    with pytest.raises(ValueError, match="same recordings"):
        third_vote.main(str(pair), str(third), str(tmp_path / "again.jsonl"))
