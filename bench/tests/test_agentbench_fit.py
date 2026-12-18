import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from train import Refused, ctc_min_frames, train_rows  # noqa: E402


def line(row_id, split, sha="a", **fields):
    row = {"id": row_id, "split": split, "audio_sha256": sha * 64, "audio_path": f"a/{row_id}.wav", "audio_bytes": 44,
           "reference": "Run kubectl apply.", **fields}
    return json.dumps(row)


@pytest.mark.parametrize("ids,frames", [([7], 1), ([7, 7], 3), ([7, 8, 7], 3), ([7, 7, 7], 5), ([7, 7, 8, 8], 6)])
def test_ctc_alignment_needs_a_blank_between_adjacent_repeats(ids, frames):
    assert ctc_min_frames(ids) == frames


def test_held_out_rows_need_only_id_split_and_audio_digest_and_never_train():
    bare = json.dumps({"id": "e1", "split": "dev", "audio_sha256": "b" * 64})
    rows, held_out = train_rows([line("t1", "train"), "", line("t2", "dev", "c")], [bare, line("t3", "train", "d")])
    assert [row["id"] for row in rows] == ["t1"] and held_out == 3


@pytest.mark.parametrize("lines,held_out,message", [
    ([line("t1", "train")], [line("e1", "dev")], "share audio"),
    ([line("t1", "train")], [json.dumps({"id": "e1", "split": "dev"})], "audio_sha256 for the leak check"),
    ([line("t1", "train")], [line("e1", "dev", "A")], "audio_sha256 for the leak check"),
    ([line("t1", "train")], [], "no held-out rows"),
    ([line("t1", "train")], [line("t1", "dev", "b")], "repeats id"),
    ([line("e1", "dev")], [line("e2", "dev", "b")], "no 'train' rows"),
    ([line("t1", "train", audio_bytes=True)], [line("e1", "dev", "b")], "audio_bytes"),
])
def test_train_rows_refuse_leaks_and_malformed_rows(lines, held_out, message):
    with pytest.raises(Refused, match=message):
        train_rows(lines, held_out)
