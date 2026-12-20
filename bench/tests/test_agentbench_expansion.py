import io
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import expansion as e  # noqa: E402


def take(corpus, index, text="The sample retains context."):
    return {"key": str(index), "speaker": "s", "group": "g", "text": text, "file": corpus, "corpus": corpus,
            "index": index, "origin": f"{corpus}/train-{index}"}


def test_other_microphones_and_spelling_variants_do_not_create_extra_training_examples():
    candidates = defaultdict(list)
    candidates["ami-ihm"] = [take("ami-ihm", 0)]
    candidates["ami-sdm"] = [take("ami-sdm", 0, "Different transcript for the same segment."),
                            take("ami-sdm", 1, "THE SAMPLE retains context!"),
                            take("ami-sdm", 2, "A second and different sentence.")]
    rejected = Counter()
    result = e.choose(candidates, rejected)
    assert set(result["ami-ihm"]) == {0}
    assert set(result["ami-sdm"]) == {2}
    assert rejected["duplicated_source_or_prompt"] == 2


def test_held_identity_prompt_or_embedded_run_blocks_a_new_recording():
    row = take("peoples", 1, "Please read the sample carefully now")
    runs = {3: {e.key("the sample carefully")}}
    assert e.rejection(row, set(), set(), set(), runs) == "disallowed_word_run"
    assert e.rejection(row, set(), set(), {e.q.prompt(b"please READ the sample carefully now!")}, {}) == "known_prompt"
    for value in ("s", "g"):
        assert e.rejection(row, {e.key(value)}, set(), set(), {}) == "held_or_long_group"
    assert e.rejection(row, set(), {e.key("1")}, set(), {}) == "prior_clip"


def test_only_train_sources_are_allowed_before_download():
    hub = e.pool.HUB["ami-ihm"]
    mask = {"sources": {f"{hub.repo}@{hub.revision}:ihm/test-0.parquet": {"corpus": "ami-ihm"}}}
    with pytest.raises(ValueError, match="not a training source"):
        list(e.files(mask, False))


def test_pcm_identity_survives_new_container_and_verification_never_repairs_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    data = np.arange(32_000, dtype=np.int16)
    blobs = []
    for fmt in ("FLAC", "WAV"):
        buf = io.BytesIO()
        sf.write(buf, data, 16_000, format=fmt, subtype="PCM_16")
        blobs.append({"bytes": buf.getvalue()})
    path = tmp_path / "input.parquet"
    pq.write_table(pa.table({"audio": blobs}), path, row_group_size=1)
    chosen = {path: {i: take("ami-ihm", i) for i in range(2)}}
    rejected = Counter()
    [row] = e.materialize(chosen, set(), rejected, False)
    assert rejected["known_audio"] == 1 and row["source_id"] == "0"
    wav = Path(row["audio_path"])
    assert np.array_equal(sf.read(wav, dtype="int16")[0], data)
    wav.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        e.materialize(chosen, set(), Counter(), True)
    assert wav.read_bytes() == b"corrupt"
