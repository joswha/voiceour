"""The wording with the most readers wins, a tie keeps the text, and with two readers the rule is that of third_vote."""

import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import equal_vote  # noqa: E402
import third_vote  # noqa: E402

BEACH, BENCH, PEACH = "We met on the beach.", "we met on the bench", "We met on the peach."


@pytest.mark.parametrize(
    ("text", "others", "expected"),
    [
        (BEACH, [BENCH, BENCH, BEACH, PEACH], BEACH),  # two against two: a tie
        (BEACH, [BENCH, BENCH, PEACH, PEACH], "We met on the bench"),  # two, two and one: the first in order
        (BEACH, [BENCH, BENCH, BENCH, BEACH], "We met on the bench"),
        (BEACH, [BENCH, PEACH, BENCH, ""], "We met on the bench"),  # silence is another wording, not a vote
        (BEACH, [BENCH, BEACH, BEACH, BEACH], BEACH),
        # Left out and added words need a majority as well.
        ("So the the plan is fine.", ["so the plan is fine"] * 3 + ["so the the plan is fine"], "So the plan is fine."),
        ("I think it works.", ["i think that it works"] * 3 + ["i think it works"], "I think that it works."),
        ("I think it works.", ["i think that it works"] * 2 + ["i think it works"] * 2, "I think it works."),
        # Different readers win at different places.
        ("the cat sat here", ["the dog sat here", "the dog sad here", "the cat sad here"], "the cat sat here"),
        ("the cat sat here", ["the dog sad here", "the dog sat here", "the dog sad here", "the cat sad here"],
         "the dog sad here"),
        # Spoken structure and silence stay.
        ("open a dot com slash docks", ["open a dot com slash docs"] * 4, "open a dot com slash docks"),
        ("", ["hello there"] * 4, ""),
    ],
)
def test_vote(text, others, expected):
    assert equal_vote.vote(text, others) == expected


def test_two_readers_are_the_third_vote():
    words = "stone river cloud paper winter garden silver window market candle".split()
    draw = random.Random(20261230)

    def heard(said):
        kept = [draw.choice(words) if draw.random() < 0.25 else w for w in said if draw.random() > 0.15]
        return " ".join(kept)

    for _ in range(400):
        said = [draw.choice(words) for _ in range(draw.randint(1, 9))]
        text, a, b = heard(said), heard(said), heard(said)
        assert equal_vote.vote(text, [a, b]) == third_vote.vote(text, a, b)


def test_files(tmp_path, capsys):
    texts, out, *readers = (tmp_path / f"{name}.jsonl" for name in ("texts", "out", "a", "b"))
    texts.write_text("".join(json.dumps({"id": k, "spoken": BEACH}) + "\n" for k in "xy"))
    for path, second in zip(readers, (BENCH, BEACH), strict=True):
        path.write_text(json.dumps({"id": "x", "text": BENCH}) + "\n" + json.dumps({"id": "y", "text": second}) + "\n")
    equal_vote.main(str(texts), str(out), *map(str, readers))
    assert [json.loads(line)["spoken"] for line in out.read_text().splitlines()] == ["We met on the bench", BEACH]
    assert "2 recordings, 3 readers, 1 changed" in capsys.readouterr().out
    readers[1].write_text(json.dumps({"id": "y", "text": BENCH}) + "\n")
    with pytest.raises(ValueError, match="same recordings"):
        equal_vote.main(str(texts), str(tmp_path / "again.jsonl"), *map(str, readers))
