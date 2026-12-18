"""bench/agentbench/score.py: whole-token term decisions, row accounting and refusals of foreign pipeline runs."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

from voiceour_bench.paired_gate import _audio_manifest_sha256

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from score import Refused, main, read_pipeline, score_rows, target_decision, term_matches  # noqa: E402

MARK = "zebraquartz"  # in every hypothesis written to a results file, so a transcript leak shows up in output


def _row(row_id, reference, split="dev", **labels):
    return {
        "id": row_id,
        "audio_path": f"benchmarks/data/agentbench/test/{row_id}.wav",
        "audio_sha256": hashlib.sha256(row_id.encode()).hexdigest(),
        "audio_bytes": 1000 + len(row_id),
        "audio_s": 1.5,
        "reference": reference,
        "split": split,
        **labels,
    }


ROWS = [
    _row("tech-1", "Use C++ and Redis.", speaker_id="s1", target_terms=["C++", "Redis"], forbidden_terms=["C"]),
    _row("tech-2", "Run pytest now.", speaker_id="s1", target_terms=["pytest"], forbidden_terms=[]),
    _row("ctrl-1", "I am ready.", "controls", speaker_id="s1", target_terms=[], forbidden_terms=["IAM"]),
    _row("ctrl-2", "It is covered in rust.", "controls", speaker_id="s1", forbidden_terms=["Rust"]),
    _row("noise-1", "", "silence"),
]
HYPOTHESES = ["Use C and redis.", "Run pytest now.", "IAM ready.", "It is covered in rust.", "Thanks."]


def _output(row_id, text, error=None):
    return {
        "type": "row",
        "id": row_id,
        "raw_transcript": text,
        "cleaned_text": text,
        "final_text": text,
        "timings_ms": {"asr": 12, "asr_load": None, "asr_inference": 11, "cleanup": 0, "total": 12},
        "audio_s": 1.5,
        "error": error,
    }


OUTPUTS = [_output(row["id"], f"{text} {MARK}") for row, text in zip(ROWS, HYPOTHESES, strict=True)]


def _run(tmp_path, outputs, **meta):
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text("".join(json.dumps(row) + "\n" for row in ROWS), encoding="utf-8")
    header = {
        "type": "bench_meta",
        "mode": "pipeline",
        "backend": "granite",
        "model_id": "granite",
        "model_revision": "revision",
        "model_file": "granite.gguf",
        "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "audio_manifest_sha256": _audio_manifest_sha256(ROWS, "manifest"),
        "started_at": "2026-12-18T00:00:00Z",
        **meta,
    }
    results = tmp_path / "results.jsonl"
    results.write_text("".join(json.dumps(record) + "\n" for record in [header, *outputs]), encoding="utf-8")
    return manifest, results


@pytest.mark.parametrize(
    ("text", "term", "expected"),
    [
        ("Use C++ here", "C", False),
        ("Use C++ here", "C++", True),
        ("C, C++ and C#.", "C", True),
        ("copy .env.local now", ".env", False),
        ("edit the .env.", ".env", True),
        ("open ~/.env", ".env", False),
        ("git push --force-with-lease", "--force", False),
        ("then git push --force.", "--force", True),
        ("skip hooks with --no-verify", "verify", False),
        ("call foo.bar() now", "foo", False),
        ("call foo.bar().", "foo.bar()", True),
        ("install Node.js", "Node", False),
        ("Python 3.12.1", "3.12", False),
        ("Python 3.12, please", "3.12", True),
        ("use std::vector", "vector", False),
        ("listen on localhost:8080", "8080", False),
        ("a Redis-backed cache", "Redis", False),
        ("restart (Redis) now", "Redis", True),
        ("Redis's cache", "Redis", True),
        ("Redis—not Memcached", "Redis", True),
        ("two PRs are open", "PR", False),
        ("push to github", "GitHub", False),
        ("open a pull request.", "pull request", True),
        ("rename myRedis", "Redis", False),
        ("say “kubectl” twice", "kubectl", True),
        ("", "Redis", False),
    ],
)
def test_term_matches_only_whole_tokens(text, term, expected):
    assert term_matches(text, term) is expected


@pytest.mark.parametrize(
    ("text", "term", "decision"),
    [
        ("use Redis", "Redis", "hit"),
        ("push to github", "GitHub", "case_only"),
        ("run --FORCE", "--force", "case_only"),
        ("push to Git Hub", "GitHub", "joined_split"),
        ("open a pullrequest", "pull request", "joined_split"),
        ("a Redis-backed cache", "Redis", "joined_split"),
        ("tune the radius", "Redis", "other"),
        ("write C++", "C", "other"),
        ("copy .env.local", ".env", "other"),
        ("use force", "--force", "other"),
        ("", "Redis", "other"),
    ],
)
def test_target_decision_attributes_each_miss_once(text, term, decision):
    assert target_decision(text, term) == decision


def test_score_rows_counts_positive_negative_and_unlabelled_rows_apart():
    scores = score_rows(ROWS, HYPOTHESES)
    totals = scores["totals"]
    keys = ("rows", "positive_rows", "negative_only_rows", "unlabelled_rows", "all_targets_correct_rows")
    assert [totals[key] for key in keys] == [5, 2, 2, 1, 1]
    assert totals["targets"] == {
        "opportunities": 3,
        "hits": 1,
        "misses": 2,
        "miss_rate": 2 / 3,
        "misses_by_kind": {"case_only": 1, "joined_split": 0, "other": 1},
    }
    assert totals["forbidden"] == {
        "negative_only": {"opportunities": 2, "hits": 1, "rows_with_hit": 1},
        "positive": {"opportunities": 1, "hits": 1, "rows_with_hit": 1},
    }
    assert scores["rows"][0] == {
        "id": "tech-1",
        "targets": {"C++": "other", "Redis": "case_only"},
        "forbidden": {"C": "hit"},
        "all_targets_correct": False,
    }
    assert [(row["id"], row["all_targets_correct"]) for row in scores["rows"]] == [
        ("tech-1", False),
        ("tech-2", True),
        ("ctrl-1", None),
        ("ctrl-2", None),
    ]


def test_score_rows_reports_absent_evidence_as_null():
    scores = score_rows(ROWS, HYPOTHESES)
    by_split = scores["by_split"]
    assert by_split["controls"]["targets"]["miss_rate"] is None
    assert by_split["silence"]["wer"] == {
        "uwer": None,
        "reference_words": 0,
        "empty_reference_rows": 1,
        "empty_reference_nonblank_outputs": 1,
    }
    measured = [by_split[split]["wer"]["uwer"] for split in ("controls", "dev")]
    assert scores["totals"]["wer"]["uwer_split_macro"] == pytest.approx(sum(measured) / 2)


BASE = _row("r", "Use Redis now.", speaker_id="s1", target_terms=["Redis"], forbidden_terms=[])


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"reference": "Use C++ daily.", "target_terms": ["C"]}, "not a whole token"),
        ({"reference": "Rust is fast.", "target_terms": [], "forbidden_terms": ["Rust"]}, "forbidden 'Rust'"),
        ({"target_terms": ["Redis", "Redis"]}, "repeats a term"),
        ({"forbidden_terms": ["Redis"]}, "both"),
        ({"target_terms": [" Redis"]}, "edge whitespace"),
        ({"target_terms": None}, "target_terms"),
        ({"speaker_id": ""}, "speaker_id"),
        ({"split": ""}, "split"),
        ({"audio_path": "/tmp/r.wav"}, "repo-relative"),
        ({"audio_sha256": "A" * 64}, "audio_sha256"),
        ({"audio_bytes": True}, "audio_bytes"),
    ],
)
def test_manifest_labels_are_refused_unless_well_formed(change, reason):
    with pytest.raises(Refused, match=reason):
        score_rows([{**BASE, **change}], ["Use Redis now."])


def test_manifest_ids_must_be_unique():
    with pytest.raises(Refused, match="repeats id"):
        score_rows([BASE, BASE], ["", ""])


def test_read_pipeline_returns_hypotheses_in_manifest_order(tmp_path):
    manifest, results = _run(tmp_path, OUTPUTS[::-1])
    rows, hypotheses, _ = read_pipeline(manifest, results)
    assert [row["id"] for row in rows] == [row["id"] for row in ROWS]
    assert hypotheses == [output["raw_transcript"] for output in OUTPUTS]


OTHER_AUDIO_PIN = _audio_manifest_sha256([{**ROWS[0], "audio_sha256": "0" * 64}, *ROWS[1:]], "other")
FAILED = _output(ROWS[-1]["id"], "", error="ASR timeout")
NO_ERROR = {key: value for key, value in OUTPUTS[-1].items() if key != "error"}


@pytest.mark.parametrize(
    ("outputs", "meta", "reason"),
    [
        (OUTPUTS, {"manifest_sha256": "0" * 64}, "bench_meta manifest_sha256"),
        (OUTPUTS, {"audio_manifest_sha256": OTHER_AUDIO_PIN}, "audio_manifest_sha256"),
        (OUTPUTS[:-1], {}, "miss 1 manifest"),
        ([*OUTPUTS, _output("extra-1", "")], {}, "outside the manifest"),
        ([*OUTPUTS, OUTPUTS[0]], {}, "repeat 1"),
        ([*OUTPUTS[:-1], FAILED], {}, "error"),
        ([*OUTPUTS[:-1], NO_ERROR], {}, "error"),
        (OUTPUTS, {"mode": "granite-spot"}, "mode must be pipeline"),
        (OUTPUTS, {"vocabulary_sha256": "f" * 64}, "vocabulary_sha256"),
        (OUTPUTS, {"glossary_sha256": "e" * 64}, "glossary_sha256"),
    ],
)
def test_read_pipeline_refuses_runs_that_are_not_this_manifests(tmp_path, outputs, meta, reason):
    manifest, results = _run(tmp_path, outputs, **meta)
    with pytest.raises(Refused, match=reason):
        read_pipeline(manifest, results)


def test_read_pipeline_needs_bench_meta_first(tmp_path):
    manifest, results = _run(tmp_path, OUTPUTS)
    lines = results.read_text(encoding="utf-8").splitlines(keepends=True)
    results.write_text("".join(lines[1:] + lines[:1]), encoding="utf-8")
    with pytest.raises(Refused, match="bench_meta"):
        read_pipeline(manifest, results)


@pytest.mark.parametrize("hint", ["vocabulary_sha256", "glossary_sha256"])
def test_cli_scores_a_hinted_run_only_as_disclosed_final_text(tmp_path, capsys, hint):
    manifest, results = _run(tmp_path, OUTPUTS, **{hint: "f" * 64})
    output = tmp_path / "score.json"
    assert main([str(manifest), str(results), "--output", str(output)]) == 1
    assert "refused" in capsys.readouterr().err
    assert not output.exists()
    assert main([str(manifest), str(results), "--field", "final_text", "--output", str(output)]) == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert (report["field"], report[hint]) == ("final_text", "f" * 64)
    assert report["endpoint"] == "other_vocabulary"


def test_unhinted_cleanup_is_not_the_first_use_product(tmp_path):
    manifest, results = _run(tmp_path, OUTPUTS)
    output = tmp_path / "final.json"
    assert main([str(manifest), str(results), "--field", "final_text", "--output", str(output)]) == 0
    assert json.loads(output.read_text())["endpoint"] == "no_vocabulary"


def test_cli_output_and_summary_hold_no_transcript_text(tmp_path, capsys):
    manifest, results = _run(tmp_path, OUTPUTS)
    output = tmp_path / "score.json"
    assert main([str(manifest), str(results), "--output", str(output)]) == 0
    text = output.read_text(encoding="utf-8")
    assert MARK not in text
    assert MARK not in capsys.readouterr().out
    report = json.loads(text)
    assert report["totals"]["targets"]["misses"] == 2
    assert report["inputs"]["results_sha256"] == hashlib.sha256(results.read_bytes()).hexdigest()
