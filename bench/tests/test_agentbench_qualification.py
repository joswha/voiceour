import io
import sys
import wave
from dataclasses import replace
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import qualification as q  # noqa: E402


def result():
    return {
        "arm_sha256": "1" * 64, "screen_sha256": q.SCREEN_SHA256, "exclusions_sha256": q.EXCLUSIONS_SHA256,
        "raw": {k: {"rows": 200, "failed": 0, "edits": 50, "words": 1000} for k in q.CORPORA},
    }


def test_threshold_precedes_any_acquisition_and_rejects_ties_and_pooled_wins(tmp_path):
    data = result()
    for _ in range(2):
        with pytest.raises(ValueError, match="strictly below"):
            q.draw(tmp_path, tmp_path, tmp_path, data, tmp_path / "draw")
        data["raw"]["ls-clean"].update(edits=0, words=100_000)
        data["raw"]["ls-other"]["edits"] = 101
    assert not list(tmp_path.iterdir())


def test_threshold_rejects_missing_corpora_and_failed_rows_even_with_low_wer():
    data = result()
    data["raw"]["ami"].update(failed=1, edits=0)
    with pytest.raises(ValueError, match="invalid raw counts"):
        q.qualify(data)
    del data["raw"]["ami"]
    with pytest.raises(ValueError, match="full December"):
        q.qualify(data)


def test_additional_training_blocks_both_ami_microphones_and_talk_groups(tmp_path, monkeypatch):
    path = tmp_path / "sources.jsonl"
    path.write_bytes(
        b'{"audio_sha256":"a","reference":"original label","corpus":"ami-sdm","source_id":"segment",'
        b'"recording_id":"ami:meeting","speaker_id":"ami:reader"}\n'
        b'{"audio_sha256":"b","reference":"conference label","session_id":"talk","speaker_id":"presenter"}\n'
        b'{"audio_sha256":"c","reference":"synthetic label"}\n'
    )
    monkeypatch.setitem(q.INVENTORY, "manifests", {"w11": {path.name: q.sha(path)}})
    assert not q.exclusions(tmp_path, before="expansion")
    held = q.exclusions(tmp_path)["w11"]
    assert set(held["recording"]) == {q.digest(b"ami:meeting"), q.digest(b"talk")}
    assert set(held["speaker"]) == {q.digest(b"ami:reader"), q.digest(b"presenter")}
    assert held["source"] == [q.digest(b"ami:segment")]
    assert held["audio"] == ["a", "b", "c"] and q.prompt(b"synthetic label") in held["prompt"]
    path.write_bytes(b"")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        q.exclusions(tmp_path)


def test_speech_without_a_text_blocks_its_recording_and_no_prompt(tmp_path, monkeypatch):
    path = tmp_path / "speech.jsonl"
    path.write_bytes(
        b'{"audio_sha256":"a","reference":null,"recording_id":"hpr:episode","speaker_id":"hpr:host"}\n'
        b'{"audio_sha256":"b","reference":"fourth of may","formatted_reference":"1987-05-04"}\n'
    )
    monkeypatch.setitem(q.INVENTORY, "manifests", {"w11": {path.name: q.sha(path)}})
    held = q.exclusions(tmp_path)["w11"]
    assert held["audio"] == ["a", "b"] and held["rows"] == 2
    assert held["recording"] == [q.digest(b"hpr:episode")] and held["speaker"] == [q.digest(b"hpr:host")]
    assert set(held["prompt"]) == {q.prompt(b"fourth of may"), q.prompt(b"1987-05-04")}


@pytest.mark.parametrize("later", [
    "twins/takes.jsonl", "timers/evaluation.jsonl", "keyword/recordings.jsonl", "congress/evaluation.jsonl",
    "symbols/recordings.jsonl", "latin-context/evaluation.jsonl", "spoken-tasks/inventory.jsonl",
    "real-speech/evi.jsonl", "real-speech/radio.jsonl", "real-speech/yodas.jsonl", "real-speech/peoples.jsonl",
    "real-speech-2/radio.jsonl", "real-speech-2/yodas.jsonl", "real-speech-2/peoples.jsonl",
    "real-speech-3/yodas.jsonl", "real-speech-3/peoples.jsonl",
    "letter-words/recordings.jsonl",
    "real-speech-4/yodas.jsonl",
    "real-speech-5/yodas.jsonl",
    "real-speech-6/yodas.jsonl",
    "jargon-2/clips.jsonl", "jargon-2/recordings.jsonl",
    "tech-speech/recordings.jsonl",
    "independent/recordings.jsonl",
])
def test_contrast_history_omits_later_speech_and_cannot_authorize_a_draw(tmp_path, monkeypatch, later):
    source = tmp_path / "agentbench/w11" / later
    prior = tmp_path / "other.jsonl"
    prior.write_bytes(q.canonical({"audio_sha256": "a", "reference": "prior recording"}))
    data = q.canonical({"audio_sha256": "b", "reference": "new spoken value"})
    entries = {str(source.relative_to(tmp_path)): q.digest(data), prior.name: q.sha(prior)}
    monkeypatch.setitem(q.INVENTORY, "manifests", {"w11": entries})
    old = q.exclusions(tmp_path, before="contrasts")
    assert old["w11"]["audio"] == ["a"]
    with pytest.raises(FileNotFoundError):
        q.exclusions(tmp_path)
    source.parent.mkdir(parents=True)
    source.write_bytes(data)
    current = q.exclusions(tmp_path)
    assert current["w11"]["audio"] == ["a", "b"]
    assert q.prompt(b"new spoken value") in current["w11"]["prompt"]
    index = tmp_path / "index.json"
    index.write_bytes(q.canonical(old))
    monkeypatch.setattr(q, "EXCLUSIONS_SHA256", q.digest(q.canonical(current)))
    with pytest.raises(ValueError, match="unrecognized exclusion keys"):
        q.load_exclusions(index)


def test_binary_index_and_parquet_reject_whole_bad_groups_and_cross_role_leaks(tmp_path):
    manifest = tmp_path / "synthetic.jsonl"
    manifest.write_bytes(b'{"reference":"Hello\\u00a0there!"}\n')
    [prior] = q.manifest_rows(manifest, ["reference"])
    n = q.CORPORA["ls-clean"]["rows"]
    path = tmp_path / "test.parquet"
    pq.write_table(pa.table({
        "audio": [{"bytes": i.to_bytes(4, "big")} for i in range(n)],
        "id": [f"{i}-1-0" for i in range(n)],
        "text": [f"sample {i}".encode() for i in range(n - 1)] + [b"HELLO_there\xff"],
        "audio_length_s": [30.001] + [1.0] * (n - 1),
    }), path, row_group_size=100)
    rows = list(q.clips("ls-clean", [path]))
    held = {role: {k: set() for k in q.FIELDS} for role in ("screen", "training", "check")}
    for row in rows[100:300]:
        held["screen"]["position"].add(q.position("ls-clean", row.index))
        held["screen"]["source"].add(row.source)
        held["screen"]["prompt"].update(row.prompts)
    held["training"]["prompt"].add(q.prompt(prior["reference"]))
    held["training"]["speaker"].add(rows[300].speaker)
    held["training"]["recording"].add(rows[301].recording)
    eligible, counts = q.inspect_split("ls-clean", rows, held, {rows[302].encoded})
    assert [r.index for r in eligible] == list(range(303, n - 1))
    assert counts["rejected_by_reason"]["duration"] == 100
    held["screen"]["source"].remove(rows[100].source)
    with pytest.raises(ValueError, match="order disagree"):
        q.inspect_split("ls-clean", rows, held, set())


def clip(index, group=0):
    return q.Clip(index, 0, group, index, True, f"audio{index}", f"id{index}", None, None, (f"prompt{index}",))


def test_systematic_draw_spreads_over_physical_groups_and_blocks_duplicate_takes():
    screen = {"speaker": set(), "recording": set()}
    groups = [clip(i, group=i // 20) for i in range(19 * 20)]
    selected = q.select("voxpopuli", groups, b"synthetic", screen, set())
    assert len(selected) == 200 and {row.group for row in selected} == set(range(19))
    rows = [clip(i) for i in range(205)]
    rows[0] = replace(rows[0], prompts=("other", "prompt1"))
    rows[2] = replace(rows[2], source="id3")
    rows[4] = replace(rows[4], encoded="audio5")
    taken = {"prompt6", "audio7"}
    chosen = q.select("fleurs", rows, b"synthetic", screen, taken.copy())
    assert len(chosen) == 200
    assert {row.index for row in chosen}.isdisjoint({6, 7})
    assert len({row.source for row in chosen}) == len({row.encoded for row in chosen}) == 200
    assert sum("prompt1" in row.prompts for row in chosen) == 1
    with pytest.raises(ValueError, match="no replacement"):
        q.select("fleurs", rows, b"synthetic", screen, taken | {"id8"})


def test_fleurs_preserves_independent_takes_of_new_sentences_only():
    screen = {"speaker": set(), "recording": set()}
    rows = [replace(clip(i), source=f"s{i // 2}", prompts=(f"p{i // 2}",)) for i in range(202)]
    chosen = q.select("fleurs", rows, b"synthetic", screen, {"p0"})
    assert {r.index for r in chosen} == set(range(2, 202))
    assert len({r.source for r in chosen}) == 100
    rows[-1] = replace(rows[-1], encoded=rows[-2].encoded)
    with pytest.raises(ValueError, match="no replacement"):
        q.select("fleurs", rows, b"synthetic", screen, {"p0"})


def test_known_prior_speakers_and_sessions_are_avoided_where_separable():
    screen = {"speaker": {"old"}, "recording": {"old"}}
    rows = [
        replace(clip(i, group=i // 30), speaker="old" if i % 3 == 0 else "new",
                recording="old" if i % 3 == 1 else "new") for i in range(600)
    ]
    chosen = q.select("ami", rows, b"synthetic", screen, set())
    assert [r.index for r in chosen] == list(range(2, 600, 3))


def test_container_changes_cannot_hide_a_duplicate_pcm_waveform(tmp_path):
    data = io.BytesIO()
    with wave.open(data, "wb") as writer:
        writer.setparams((1, 2, 16_000, 0, "NONE", ""))
        writer.writeframes(b"\x01\x00" * 16_000)
    containers = [data.getvalue(), data.getvalue()[:-2] + b"\x02\x00", data.getvalue() + b"trailing metadata"]
    path = tmp_path / "test.parquet"
    pq.write_table(pa.table({"id": [7, 7, 8], "audio": [{"bytes": raw} for raw in containers]}), path)
    rows = [replace(clip(i), encoded=q.digest(raw)) for i, raw in enumerate(containers)]
    records = q.identities("fleurs", rows, [path], set(), tmp_path / "scratch.wav")
    first = next(records)
    assert first["audio_s"] == 1 and first["source_audio_sha256"] == q.digest(containers[0])
    second = next(records)
    assert first["gate_cluster"] == second["gate_cluster"] and first["audio_sha256"] != second["audio_sha256"]
    with pytest.raises(ValueError, match="audio overlap"):
        next(records)
