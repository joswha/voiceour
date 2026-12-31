"""Long recordings are cut and joined again without losing or moving a word, and a stopped run goes on."""

import json
import os
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import panel_transcribe as panel  # noqa: E402


@pytest.fixture
def speech():
    """Seventy seconds of noise with a pause of half a second in every ten seconds."""
    sound = np.random.default_rng(1).normal(0, 0.1, 70 * panel.RATE).astype(np.float32)
    for second in range(9, 70, 10):
        sound[second * panel.RATE : second * panel.RATE + panel.RATE // 2] = 0
    return sound


def test_cuts_fall_into_pauses_and_lose_nothing(speech):
    pieces = panel.cut(speech)
    assert np.array_equal(np.concatenate(pieces), speech)
    assert all(12 <= len(p) / panel.RATE <= 26 for p in pieces[:-1]) and 5 <= len(pieces[-1]) / panel.RATE <= 26
    borders = np.cumsum([len(p) for p in pieces])[:-1] / panel.RATE
    assert all(b % 10 >= 9 and b % 10 <= 9.5 for b in borders)


@pytest.mark.parametrize("seconds", [0.001, 0.01, 26, 26.01, 30.9, 31, 52.3])
def test_any_length_keeps_the_limits(seconds):
    sound = np.random.default_rng(2).normal(0, 0.1, int(seconds * panel.RATE)).astype(np.float32)
    pieces = panel.cut(sound)
    assert sum(map(len, pieces)) == len(sound)
    assert max(map(len, pieces)) <= 26 * panel.RATE
    assert len(pieces) == 1 or min(map(len, pieces)) >= 5 * panel.RATE - panel.RATE // 100


def test_batches_hold_every_piece_once_and_stay_small():
    sizes = [int(s * panel.RATE) for s in (3, 26, 200, 1, 26, 14, 9)]
    found = list(panel.batches(sizes, 60))
    assert sorted(i for batch in found for i in batch) == list(range(len(sizes)))
    assert all(len(batch) == 1 or len(batch) * max(sizes[i] for i in batch) <= 60 * panel.RATE for batch in found)


def test_texts_return_to_their_recordings_and_a_stopped_run_goes_on(tmp_path, monkeypatch, speech):
    sounds = {"long": speech, "a": speech[: 3 * panel.RATE], "b": speech[panel.RATE : 2 * panel.RATE]}
    files = [tmp_path / f"{name}.wav" for name in ("a", "long", "b")]
    monkeypatch.setattr(panel, "load", lambda path: sounds[path.stem])
    parts = {"a": [sounds["a"]], "b": [sounds["b"]], "long": panel.cut(speech)}
    said = {p.tobytes(): f" {name}{k} " for name, pieces in parts.items() for k, p in enumerate(pieces)}
    heard = []

    def read(batch):
        heard.extend(said[p.tobytes()] for p in batch)
        return [said[p.tobytes()] for p in batch]

    out = tmp_path / "out.jsonl"
    panel.transcribe(files[:1], out, read, 60)
    with out.open("a") as half:
        half.write('{"id": "long", "te')  # stopped in the middle of a line
    panel.transcribe(files, out, read, 60)
    rows = [json.loads(line) for line in out.open()]
    assert [r["id"] for r in rows] == ["a", "long", "b"]
    assert {r["id"]: r["text"] for r in rows} == {"a": "a0", "b": "b0", "long": "long0 long1 long2 long3"}
    assert sorted(heard) == sorted(said.values())


def who(sounds):
    """Stands for a recognizer in another process whose memory is full after two sounds at once."""
    return [str(os.getpid())] * len(sounds), len(sounds) > 1


def test_a_new_process_takes_over_when_the_memory_is_full():
    read = panel.Renewed(who)
    first, again, last, new = (read(sounds) for sounds in ([0], [0], [0, 0], [0]))
    read.close()
    assert first == again == last[:1] and len(last) == 2
    assert len({*first, *new, str(os.getpid())}) == 3


def test_only_readable_recordings_with_their_own_names(tmp_path):
    soundfile.write(tmp_path / "x.wav", np.zeros(5), panel.RATE)
    (tmp_path / "x.txt").write_text("a transcript beside the recording")
    assert [f.name for f in panel.recordings(tmp_path)] == ["x.wav"]
    soundfile.write(tmp_path / "x.flac", np.zeros(5), panel.RATE)
    with pytest.raises(ValueError, match="the name x"):
        panel.recordings(tmp_path)
    (tmp_path / "x.flac").unlink()
    soundfile.write(tmp_path / "y.wav", np.zeros(0), panel.RATE)
    with pytest.raises(ValueError, match="y.wav is empty"):
        panel.recordings(tmp_path)


def test_a_batch_without_length_is_refused(tmp_path):
    soundfile.write(tmp_path / "x.wav", np.zeros(5), panel.RATE)
    for seconds in ("0", "-1", "nan"):
        with pytest.raises(SystemExit):
            panel.main([str(tmp_path), str(tmp_path / "out"), "--seconds", seconds])
