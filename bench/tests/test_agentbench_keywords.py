import io
import sys
import tarfile
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import keywords as k  # noqa: E402


def test_held_speaker_audio_duplicates_and_quiet_or_short_takes_never_enter_training(tmp_path, monkeypatch):
    path = tmp_path / "sample.tar.gz"
    monkeypatch.setattr(k, "ARCHIVE", path)
    files = [
        ("nine/one_nohash_1.wav", 900, 6400), ("six/one_nohash_2.wav", 901, 6400),
        ("nine/two_nohash_0.wav", 900, 6400), ("four/both_nohash_0.wav", 500, 7000),
        ("one/another_nohash_1.wav", 500, 7000), ("zero/short_nohash_1.wav", 950, 6399),
        ("two/quiet_nohash_0.wav", 327, 16000), ("_background_noise_/noise.wav", 740, 10000),
        ("seven/boundary_nohash_0.wav", -328, 6400), ("yes/long_nohash_3.wav", 600, 16000),
    ]
    with tarfile.open(path, "w:gz") as archive:
        for name, peak, n in files:
            data = io.BytesIO()
            with wave.open(data, "wb") as writer:
                writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
                writer.writeframes(peak.to_bytes(2, "little", signed=True) * n)
            item = tarfile.TarInfo(name)
            item.size = data.tell()
            data.seek(0)
            archive.addfile(item, data)
    selected = k.selection({"one"})
    assert {r["reference"] for r in selected.values()} == {"seven", "yes"}
    assert len({r["audio_sha256"] for r in selected.values()}) == 2


def test_one_repeated_voice_does_not_displace_a_new_speaker():
    groups = {"one": ["a", "b", "c"], "two": ["d"], "three": ["e", "f"]}
    seq = list(k.ordered(groups, "eight"))
    assert "d" in seq[:3]
    assert len(set(seq[:3]) & set("abc")) == len(set(seq[:3]) & set("ef")) == 1
    assert set(seq) == set("abcdef")
