import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import analyze as study  # noqa: E402


def test_spot_results_must_bind_the_right_head_glossary_and_recording_order(tmp_path, monkeypatch):
    manifest = tmp_path / "audio.jsonl"
    manifest.write_text('{"id":"a"}\n{"id":"b"}\n')
    monkeypatch.setitem(study.COHORTS, "dev", manifest)
    glossary = tmp_path / "factory.json"
    glossary.write_text("[]")
    meta = {
        "type": "granite_spot_meta", "manifest_sha256": study.digest(manifest),
        "model_sha256": "middle", "glossary_sha256": study.digest(glossary),
    }
    rows = tmp_path / "arm.jsonl"
    rows.write_text(json.dumps(meta) + "\n" + manifest.read_text())
    with pytest.raises(ValueError, match="mismatch"):
        study.spots(tmp_path, "arm", "dev", "final", glossary)
    rows.write_text(json.dumps(meta) + '\n{"id":"b"}\n{"id":"a"}\n')
    with pytest.raises(ValueError, match="reordered"):
        study.spots(tmp_path, "arm", "dev", "middle", glossary)
    glossary.write_text('[{"term":"Redis"}]')
    with pytest.raises(ValueError, match="mismatch"):
        study.spots(tmp_path, "arm", "dev", "middle", glossary)


def test_never_select_a_more_permissive_spelling_even_when_it_is_correct():
    row = {"id": "cluster", "m0_final": "cube control", "finals": [{"text": "kubectl", "points": [3, 5]}]}
    assert study.rendered(row, 2) == "cube control"
    assert study.rendered(row, 3) == "kubectl"
    row["finals"].append({"text": "kubeadm", "points": [5]})
    with pytest.raises(ValueError, match="ambiguous"):
        study.rendered(row, 5)


def test_general_screen_weights_splits_not_word_count():
    rows = [{"split": "a", "reference": "keep this only"}, {"split": "b", "reference": "ship"}]
    assert study.general(rows, ["keep this only", ""]) == {"macro_uwer": 0.5, "split_uwer": {"a": 0, "b": 1}}


def test_speaker_resampling_keeps_complementary_utterances_together():
    # Each speaker contributes one gain and one loss. Sampling clips independently
    # would report nonzero uncertainty even though neither speaker gained a net hit.
    rows = [{"speaker_id": speaker, "target_terms": ["Redis"]} for speaker in ("a", "a", "b", "b")]
    raw = ["Redis", "radius"] * 2
    other = ["radius", "Redis"] * 2
    assert study.speaker_interval(rows, raw, other) == [0.0, 0.0]


def test_spelling_trial_changes_only_standalone_words():
    from lexicon import recase

    text = "Set couchdb.url to https://couchdb/test with --couchdb using couchdb, not couchdb_backup."
    expected = "Set couchdb.url to https://couchdb/test with --couchdb using CouchDB, not couchdb_backup."
    assert recase(text, {"couchdb": "CouchDB"}) == expected
