import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from voiceour_bench.paired_gate import _audio_manifest_sha256

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import challenger  # noqa: E402


class Truncated(RuntimeError):
    partial_result = SimpleNamespace(text=" partial text ")


@pytest.fixture
def events(tmp_path, monkeypatch):
    """A fake arm run from a scratch working directory; records each model load and each decode's sample count."""
    monkeypatch.chdir(tmp_path)
    weights = challenger.DATA / "fake" / "model.bin"
    weights.parent.mkdir(parents=True)
    weights.write_bytes(b"weights")
    seen = []

    def engine(folder, arm, threads):
        seen.append("load")

        def transcribe(samples):
            seen.append(len(samples))
            if len(samples) == 1600:
                raise Truncated("token cap")
            return " heard "

        return transcribe, "fake runtime"

    pin = challenger.Pin("model.bin", 7, hashlib.sha256(b"weights").hexdigest())
    monkeypatch.setitem(challenger.ARMS, "fake", challenger.Arm(engine, "org/fake", "rev", (pin,)))
    return seen


def clip(clip_id, samples, **fields):
    path = Path("audio") / f"{clip_id}.wav"
    path.parent.mkdir(exist_ok=True)
    sf.write(path, np.zeros(samples, dtype=np.int16), 16_000, subtype="PCM_16")
    data = path.read_bytes()
    identity = {"audio_bytes": len(data), "audio_sha256": hashlib.sha256(data).hexdigest()}
    return {"id": clip_id, "audio_path": str(path), **identity, "audio_s": samples / 16_000, **fields}


def run(rows):
    manifest = Path("manifest.jsonl")
    manifest.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    challenger.main(["run", "--arm", "fake", "--input", str(manifest), "--output", "out/results.jsonl"])
    return manifest


def test_results_carry_the_paired_gate_pins_and_keep_partial_text_as_an_error(events):
    rows = [clip("a", 8000, reference="kubectl apply", target_terms=["kubectl"], forbidden_terms=[]), clip("b", 1600)]
    manifest = run(rows)
    meta, *results = map(json.loads, Path("out/results.jsonl").read_text(encoding="utf-8").splitlines())
    assert meta["mode"] == "pipeline"
    assert meta["manifest_sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert meta["audio_manifest_sha256"] == _audio_manifest_sha256(rows, "manifest")
    assert [(row["id"], row["raw_transcript"], row["final_text"], row["error"]) for row in results] == [
        ("a", "heard", "heard", None),
        ("b", "partial text", "partial text", "Truncated: token cap"),
    ]
    assert not Path("out/results.jsonl.partial").exists()


def test_altered_audio_stops_the_run_before_the_model_loads(events):
    row = clip("a", 8000)
    path = Path(row["audio_path"])
    path.write_bytes(path.read_bytes()[:-1] + b"\x01")
    with pytest.raises(SystemExit, match="does not match"):
        run([row])
    assert events == []
    assert not Path("out/results.jsonl").exists()


@pytest.mark.parametrize("change", [{"id": "a"}, {"audio_path": "/tmp/b.wav"}, {"audio_path": "audio/../../b.wav"}])
def test_repeated_ids_and_paths_outside_the_working_tree_are_refused(events, change):
    with pytest.raises(SystemExit):
        run([clip("a", 8000), clip("b", 8000) | change])
    assert events == []


def test_unpack_writes_only_pinned_members_and_nothing_that_misses_its_pin(tmp_path):
    archive = tmp_path / "pkg-int8.tar.bz2"
    with tarfile.open(archive, "w:bz2") as tar:
        for name, data in [("tokens.txt", b"evil"), ("pkg-int8/extra.onnx", b"x"), ("pkg-int8/tokens.txt", b"a 0\n")]:
            member = tarfile.TarInfo(name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
    folder = tmp_path / "arm"
    folder.mkdir()
    challenger.unpack(archive, folder, [challenger.Pin("tokens.txt", 4, hashlib.sha256(b"a 0\n").hexdigest())])
    assert [(path.name, path.read_bytes()) for path in folder.iterdir()] == [("tokens.txt", b"a 0\n")]
    (folder / "tokens.txt").unlink()
    with pytest.raises(SystemExit):
        challenger.unpack(archive, folder, [challenger.Pin("tokens.txt", 4, "0" * 64)])
    assert list(folder.iterdir()) == []
