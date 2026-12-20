"""A training vote needs independent support for the whole edit, not just individual words."""

import json
import sys
from pathlib import Path

import pytest

from voiceour_bench.paired_gate import _audio_manifest_sha256

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import distill  # noqa: E402


def test_a_tie_or_one_failed_teacher_cannot_delete_a_negation():
    base, omitted = "Do not remove the folder.", "Do remove the folder."
    assert distill.consensus(base, [omitted, omitted, None]) == base
    assert distill.consensus(base, [omitted, omitted, base], base) == base
    assert distill.consensus(omitted, [base, base, None], base) == base


def test_replacement_and_gap_must_win_together():
    base = "Open the file."
    peers = ["Open a new file.", "Open a log file.", "Open a new file."]
    assert distill.consensus(base, peers) == base
    assert distill.consensus(base, peers, "open a new file") == "Open a new file."
    assert distill.consensus(base, peers, "open a log file") == base


def test_disjoint_changes_keep_unchanged_formatting():
    base = "Update the packet, then open the tax."
    peers = ["update the package then open the task", "UPDATE THE PACKAGE, THEN OPEN THE TASK!",
             "Update the package then open the task."]
    assert distill.consensus(base, peers) == "Update the package, then open the task."
    provided = "Update the package then open the tax."
    assert distill.consensus(base, peers, provided) == "Update the package, then open the tax."


def test_a_teacher_cannot_vote_twice_or_supply_partial_text(tmp_path):
    name = distill.TEACHERS[0]
    arm = distill.challenger.ARMS[name]
    path = tmp_path / "result.jsonl"
    rows = [{"id": str(i), "audio_sha256": str(i) * 64, "audio_bytes": 2000} for i in range(2)]
    meta = {"type": "bench_meta", "mode": "pipeline", "backend": name, "model_id": arm.repo,
            "model_revision": arm.revision, "model_sha256": {pin.name: pin.sha256 for pin in arm.files},
            "manifest_sha256": "a" * 64, "audio_manifest_sha256": _audio_manifest_sha256(rows, str(path))}
    good = {"type": "row", "id": "0", "raw_transcript": "keep the changes", "error": None}
    partial = {**good, "id": "1", "raw_transcript": "discard", "error": "cap"}

    def read(header, tail):
        path.write_text("".join(json.dumps(r) + "\n" for r in [header, good, tail]))
        return distill.teacher(path, name, rows, "a" * 64)

    assert read(meta, partial) == ["keep the changes", None]
    with pytest.raises(ValueError, match="manifest order"):
        read(meta, good)
    for key in ("backend", "model_revision", "manifest_sha256", "audio_manifest_sha256", "vocabulary_sha256"):
        with pytest.raises(ValueError, match=key):
            read({**meta, key: "other"}, partial)


def test_other_audio_cannot_replace_the_pinned_training_split(tmp_path):
    path = tmp_path / "test.jsonl"
    path.write_text('{"id":"unused","split":"train"}\n')
    with pytest.raises(ValueError, match="even training half"):
        distill.matched(path, path)
