import json
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from train import Refused  # noqa: E402
from upper import PEAK_LR, inputs, learning_rate, plan  # noqa: E402


def line(row_id, split, sha, **fields):
    row = {"id": row_id, "split": split, "audio_sha256": sha * 64, "audio_path": f"a/{row_id}.wav", "audio_bytes": 44,
           "reference": "Run kubectl apply.", **fields}
    return json.dumps(row)


def bare(row_id, sha):
    return json.dumps({"id": row_id, "split": "eval", "audio_sha256": sha * 64})


def test_only_train_rows_train_and_the_rest_count_as_held_out():
    technical, replay, held_out = inputs(
        [line("t1", "train", "a"), line("t2", "eval", "b")],
        [line("r1", "train", "c"), "", line("r2", "general", "d")],
        [bare("e1", "e"), line("e2", "train", "f")],
    )
    assert [row["id"] for row in technical] == ["t1"] and [row["id"] for row in replay] == ["r1"] and held_out == 4


@pytest.mark.parametrize("technical,replay,held_out,message", [
    ([line("t1", "train", "a")], [line("r1", "train", "b")], [bare("e1", "a")], "share audio"),
    ([line("t1", "train", "a")], [line("r1", "train", "b")], [bare("e1", "b")], "share audio"),
    ([line("t1", "train", "a")], [line("r1", "train", "a")], [bare("e1", "c")], "share audio"),
    ([line("t1", "train", "a")], [line("r1", "train", "b"), line("r2", "general", "a")], [bare("e1", "c")],
     "share audio"),
    ([line("t1", "train", "a")], [line("t1", "train", "b")], [bare("e1", "c")], "repeats id"),
    ([line("t1", "train", "a")], [line("r1", "train", "b")], [bare("r1", "c")], "repeats id"),
    ([line("t1", "train", "a")], [line("r1", "train", "b")], [], "no held-out rows"),
    ([line("t1", "train", "a")], [line("r1", "general", "b")], [bare("e1", "c")], "no 'train' rows"),
    ([line("t1", "train", "a")], [line("r1", "train", "b")], [json.dumps({"id": "e1", "split": "eval"})],
     "audio_sha256 for the leak check"),
])
def test_inputs_refuse_leaks_between_training_and_held_out_audio(technical, replay, held_out, message):
    with pytest.raises(Refused, match=message):
        inputs(technical, replay, held_out)


def test_plan_passes_once_over_technical_clips_and_wraps_a_short_replay_set():
    steps = plan(19, 5, random.Random(7))
    assert [len(technical) for technical, _ in steps] == [8, 8, 3]
    assert sorted(i for technical, _ in steps for i in technical) == list(range(19))
    assert [replay for _, replay in steps] == [[0, 1], [2, 3], [4, 0]]
    assert steps == plan(19, 5, random.Random(7)) != plan(19, 5, random.Random(8))


@pytest.mark.parametrize("steps", [1, 2, 9, 128])
def test_learning_rate_warms_up_to_the_peak_and_never_reaches_zero(steps):
    rates = [learning_rate(step, steps) for step in range(steps)]
    warmup = max(1, round(0.1 * steps))
    assert rates[warmup - 1] == max(rates) == PEAK_LR and min(rates) > 0
    assert rates[:warmup] == sorted(rates[:warmup]) and rates[warmup:] == sorted(rates[warmup:], reverse=True)
