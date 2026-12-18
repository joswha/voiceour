import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from regression import INDICES  # noqa: E402
from replay import choose, probe  # noqa: E402


def take(sentence, seconds=5.0, text=None):
    text = text or f"sentence {sentence}"
    return {"id": sentence, "num_samples": int(seconds * 16_000), "transcription": text, "raw_transcription": text}


def test_choose_keeps_one_in_range_take_per_unheld_sentence():
    takes = [
        take(1), take(1),  # two takes of one sentence
        take(2, text="sentence 1"),  # the same words under another provider id
        take(3, seconds=1.99), take(4, seconds=12.01),  # outside 2-12 s
        take(5), take(6, text="held words"),  # held by id, held by text
        take(7, seconds=2.0), take(8, seconds=12.0),
    ]
    chosen = choose(takes, held={5, "held words"}, rows=3)
    assert chosen[1:] == [7, 8] and chosen[0] in (0, 1, 2)
    with pytest.raises(ValueError, match="3 eligible"):
        choose(takes, held={5, "held words"}, rows=4)


def screen():
    rows = [{"id": "jargon-tts-samantha-kubectl", "split": "jargon-tts"}]
    for label, indices in INDICES.items():
        for rank in range(200):
            stem = f"{indices[rank // 10]:06d}" if rank % 10 == 0 else f"rank{rank}"
            rows.append({"id": f"{label}-{stem}", "split": label})
    return rows


def test_probe_takes_the_fifth_row_after_each_h0_row_and_no_jargon():
    rows = probe(screen())
    assert len(rows) == 20 * len(INDICES)
    assert [row["id"] for row in rows[:21]] == [f"ls-clean-rank{r}" for r in range(5, 200, 10)] + ["ls-other-rank5"]


@pytest.mark.parametrize("damage", [lambda rows: rows.pop(), lambda rows: rows.insert(1, rows.pop(6))])
def test_probe_refuses_a_screen_whose_tenth_rows_are_not_h0(damage):
    rows = screen()
    damage(rows)
    with pytest.raises(ValueError, match="not the H0 probe"):
        probe(rows)
