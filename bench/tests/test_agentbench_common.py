import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import common  # noqa: E402
from transfer import write_pinned  # noqa: E402


def test_five_takes_in_one_session_do_not_establish_a_frequent_name(monkeypatch):
    monkeypatch.setattr(common.tech, "ordinary_words", lambda: frozenset())

    def takes(label, sessions):
        return [
            {"id": f"{label}-{i}", "session_id": session, "sentence_id": f"{label}_{i}",
             "mode": "bank", "prompt_source": "on-demand", "categories": [], "clipped": False,
             "duration_s": 4, "transcript_status": "script", "text": f"Use {label} on device {i}.",
             "target_terms": [label]}
            for i, session in enumerate(sessions)
        ]

    frequent = takes("MapKit", "abcde")
    repeated = takes("CodeKit", "aaaaa")
    held = takes("FooKit", "a")
    conflict = takes("FooKit Pro", "fghij")
    rows = frequent + repeated + conflict
    picked = common.choose(rows, held + frequent[1:4], held)
    # The only eligible MapKit take is in a new sentence and outside the held evaluation session.
    assert picked == [(frequent[4], 5)]
    assert common.choose(reversed(rows), held + frequent[1:4], held) == picked


def test_bad_rebuild_must_not_overwrite_the_frozen_sample(tmp_path):
    path = tmp_path / "eval.jsonl"
    path.write_bytes(b"previous selection\n")
    with pytest.raises(ValueError, match="frozen sample"):
        write_pinned(path, [{"id": "replacement"}], "0" * 64)
    assert path.read_bytes() == b"previous selection\n"
