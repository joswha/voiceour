import io
import sys
import wave
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import symbols as s  # noqa: E402


def test_opaque_formula_collision_excludes_every_copy_without_moving_another_reading():
    def item(i, speaker, sentence, text, raw, normalized):
        return s.Reading(0, i, speaker, sentence, text, text, frozenset(map(s.formula, (raw, normalized))))

    rows = [
        item(0, "a", "a", "read p two then t", "one", "shared"),
        item(1, "b", "b", "read p four then t", "Ｓ Hared", "two"),
        item(2, "c", "b", "read p five then t", "three", "shared"),
        item(3, "b", "c", "read p six then t", "four", "different"),
        item(4, "a", "c", "read p seven then t", "five", "crossed"),
        item(5, "b", "c", "read p eight then t", "six", "forbidden"),
        item(6, "b", "c", "read a nine then i", "seven", "ambiguous"),
        item(7, "a", "a", "read t two then p", "eight", "separate"),
        item(8, "b", "c", "read T, two then P.", "nine", "other"),
    ]
    expected = {
        "human": 9, "speakers": 3, "forms": 3,
        "excluded": {"crossed": 1, "protected": 1, "symbol_mix": 1, "repeated": 2},
        "eligible": {"check": {"order": s.key("0/0\n")}, "fit": {"order": s.key("0/1\n0/2\n0/3\n")}},
    }
    assert s.selection(rows, {}, {2: {s.key("p eight")}}, expected) == {(0, 3): (rows[3], "fit")}


def test_separate_prompt_and_automatic_reading_are_not_interchangeable():
    rows = [s.Reading(0, i, "a", "a", "B three C five now", reading, frozenset("x")) for i, reading in enumerate([
        "B 3 C", "B three", "five C three B", "B C D",
    ])]
    expected = {
        "human": 4, "speakers": 1, "forms": 1, "excluded": {"automatic": 3},
        "eligible": {"check": {"order": s.key("0/0\n")}},
    }
    assert s.selection(rows, {}, {}, expected) == {(0, 0): (rows[0], "check")}


def test_group_offsets_and_language_filters_precede_decoding_and_duplicate_pcm_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "ROOT", tmp_path)
    dest = io.BytesIO()
    with wave.open(dest, "wb") as writer:
        writer.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
        writer.writeframes(b"\x05\x00" * 8000)
    media = dest.getvalue()
    shard = tmp_path / "sample.parquet"
    pq.write_table(pa.table({
        "language": ["ru", "eng", "eng", "eng"], "is_tts": [0, 1, 0, 0], "spk": ["speaker"] * 4,
        "sentence_id": [0, 1, 2, 3], "pronunciation": ["B 5 J"] * 4, "whisper_text": ["B 5 K"] * 4,
        "sentence": ["text"] * 4, "sentence_normalized": ["normalized"] * 4,
        "audio_path": [{"bytes": b} for b in (b"wrong language", b"generated", media, media + b"metadata")],
    }), shard, row_group_size=2)
    a, b = s.readings([shard])
    assert (a.index, b.index) == (2, 3)
    rows = s.recordings([shard], {(0, 2): (a, "fit"), (0, 3): (b, "check")}, True)
    first = next(rows)
    assert first["audio_s"] == .5 and not first["automatic_symbols_match"]
    assert first["reference"] == "B 5 J" and first["audio_sha256"] == s.q.digest(media)
    with pytest.raises(ValueError, match="repeated speech"):
        next(rows)
    for i in (0, 1):
        with pytest.raises(ValueError, match="not an English human"):
            next(s.recordings([shard], {(0, i): (a, "fit")}, True))
