r"""Run one pinned challenger recognizer over a pipeline manifest, writing `voiceour-bench pipeline` results.

    uv --no-config run --project bench python bench/agentbench/challenger.py fetch [--arm ARM]...
    uv --no-config run --project bench --with sherpa-onnx==2.0.4 --with transcribe-cpp==0.6.0 \
        python bench/agentbench/challenger.py run --arm ARM --input MANIFEST --output RESULTS [--threads 4]

Run from the repository root: like the Swift runner, it resolves paths against the working directory. `fetch`
downloads each arm's files from Hugging Face at the pinned revision into
`benchmarks/data/agentbench/challengers/<arm>/`, checking every byte count and SHA-256. It rehashes files already
present and downloads only what is missing or altered. Ribbon 1 ships as an archive: its digest is checked before its
four pinned members are unpacked and checked, and it is deleted afterwards.

`run` rehashes the arm's files and every row's audio before loading anything. It then loads the model once,
decodes the first clip once to warm it, and decodes every row in manifest order in the model's default language
mode, with no vocabulary, prompt or other per-row input: sherpa-onnx arms greedy on the CPU, transcribe.cpp arms on
Metal. It reads only `id`, `audio_path`, `audio_bytes`, `audio_sha256` and `audio_s`, so references and term lists
never reach a recognizer. Each clip's audio is checked again immediately before its decode; a mismatch stops the run.

The output is one `bench_meta` record, carrying the manifest and audio-manifest SHA-256 the paired gate checks, then
one `row` per manifest row. No text stage runs, so `cleaned_text` and `final_text` repeat `raw_transcript`: compare
arms with production on `raw_transcript`. `timings_ms.asr` is the in-process decode of already verified samples, in
whole milliseconds floored like the Swift runner's; production's figure also covers its sidecar round trip. A
recognizer error, including transcribe.cpp's output cap, becomes the row's `error` and keeps any partial text. Rows
go to `RESULTS.partial`, renamed to RESULTS after the last row, so an interrupted run never passes for a finished one.
"""

import argparse
import hashlib
import io
import json
import tarfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO
from urllib.request import urlopen

import numpy as np
import soundfile as sf

from voiceour_bench.paired_gate import _audio_manifest_sha256

DATA = Path("benchmarks/data/agentbench/challengers")
SAMPLE_RATE = 16_000
Transcribe = Callable[[np.ndarray], str]


@dataclass(frozen=True)
class Pin:
    name: str
    size: int
    sha256: str


@dataclass(frozen=True)
class Arm:
    engine: Callable[..., tuple[Transcribe, str]]
    repo: str
    revision: str
    files: tuple[Pin, ...]
    # A repository `.tar.bz2` whose top directory, named after it, holds `files`.
    archive: Pin | None = None


@dataclass(frozen=True)
class Clip:
    id: str
    audio_path: str
    audio_bytes: int
    audio_sha256: str
    audio_s: Any


def sherpa_engine(folder: Path, arm: Arm, threads: int) -> tuple[Transcribe, str]:
    import sherpa_onnx

    recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(folder / "encoder.int8.onnx"),
        decoder=str(folder / "decoder.int8.onnx"),
        joiner=str(folder / "joiner.int8.onnx"),
        tokens=str(folder / "tokens.txt"),
        num_threads=threads,
        provider="cpu",
        model_type="nemo_transducer",
        decoding_method="greedy_search",
    )

    def transcribe(samples: np.ndarray) -> str:
        stream = recognizer.create_stream()
        stream.accept_waveform(SAMPLE_RATE, samples)
        recognizer.decode_stream(stream)
        return stream.result.text

    runtime = (
        f"sherpa-onnx {sherpa_onnx.__version__} ({sherpa_onnx.git_sha1}), onnxruntime "
        f"{sherpa_onnx.onnxruntime_version}, cpu, {threads} threads, greedy_search"
    )
    return transcribe, runtime


def transcribe_cpp_engine(folder: Path, arm: Arm, threads: int) -> tuple[Transcribe, str]:
    import transcribe_cpp

    model = transcribe_cpp.Model(str(folder / arm.files[0].name), backend="metal")
    session = model.session()

    def transcribe(samples: np.ndarray) -> str:
        return session.run(samples, timestamps="none").text

    device = model.device
    runtime = (
        f"transcribe.cpp {transcribe_cpp.__version__} (native {transcribe_cpp.native_version()} "
        f"{transcribe_cpp.native_commit()}), {device.kind} {device.description}, family defaults"
    )
    return transcribe, runtime


ARMS = {
    # AGPL-3.0; fine-tuned from nvidia/parakeet-tdt-0.6b-v3 (CC-BY-4.0). Verbatim mode, hybrid-8bit sherpa-onnx
    # export; member pins are the publisher's onnx/manifest.json at this revision.
    "ribbon-1": Arm(
        sherpa_engine,
        "OpenWhispr/ribbon-1",
        "54e728bc1eaa755c71c825240fd751088f534d08",
        (
            Pin("encoder.int8.onnx", 653_577_477, "d38a080073022f4a68680afda4dbdf145b04948a74ccfadee41c0c4e971ee032"),
            Pin("decoder.int8.onnx", 11_921_134, "95a3cc2e4e6188c24cd51995de12683c7f37865d9c8373981065188d90e8180a"),
            Pin("joiner.int8.onnx", 6_393_839, "f95b9cd7934ca580a2d8fe5f9ee3eaa2258cd05170321aa2828ba2ab5a927745"),
            Pin("tokens.txt", 93_982, "3fba64a109a97f2bbf093c69c7e8f2ba3ab768f37ce34bfadc53f6190ddcbf25"),
        ),
        Pin(
            "onnx/sherpa-onnx-ribbon-1-int8.tar.bz2",
            508_471_871,
            "fddc7856f0d0bba14ce162963c0cb56001d0f1358c6fb56eb475161bf5e1c39c",
        ),
    ),
    # NVIDIA's CC-BY-4.0 weights in the sherpa-onnx project's int8 export (Apache-2.0).
    "parakeet-tdt-0.6b-v3": Arm(
        sherpa_engine,
        "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
        "47ae16ffe8296c615b38407145d645adf5f9e8c0",
        (
            Pin("encoder.int8.onnx", 653_312_901, "269c3819b33395c9a85b68afa6378d76cb52ccb2f38cb9e657285c23e0a1ebe8"),
            Pin("decoder.int8.onnx", 11_845_274, "0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5"),
            Pin("joiner.int8.onnx", 6_355_277, "cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98"),
            Pin("tokens.txt", 93_939, "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d"),
        ),
    ),
    # Apache-2.0 GGUF of CohereLabs/cohere-transcribe-2.0-nano; the 2026-12-12 screen's file.
    "cohere-transcribe-2-nano": Arm(
        transcribe_cpp_engine,
        "handy-computer/cohere-transcribe-2.0-nano-gguf",
        "e964315c3683c5c767418452ccce0819f455ac11",
        (
            Pin(
                "cohere-transcribe-2.0-nano-Q8_0.gguf",
                527_797_280,
                "2afb16bce03e75f2c25aefc3dbc0eaba8734a98a6ddb3bba50147d6b6fcbcd89",
            ),
        ),
    ),
    # Apache-2.0 GGUF of Qwen/Qwen3-ASR-1.7B; the 2026-12-12 screen's file, from the repository's current name.
    "qwen3-asr-1.7b": Arm(
        transcribe_cpp_engine,
        "handy-computer/Qwen3-ASR-1.7B-gguf",
        "0e0a596e3959c3f3f2ab7d443a5b6f0f4a4bba6f",
        (
            Pin(
                "Qwen3-ASR-1.7B-Q8_0.gguf",
                2_185_030_624,
                "9a0d81792dfea2d5f278b8a63deb3ea6e02139ce42c2301f32ea19c4f77526b7",
            ),
        ),
    ),
    # Apache-2.0. The largest Qwen3-ASR 0.6B quantization within the 750 MB target.
    "qwen3-asr-0.6b": Arm(
        transcribe_cpp_engine,
        "handy-computer/Qwen3-ASR-0.6B-gguf",
        "7e7c69a577fa2725dfedbe34b5e999336e30a19b",
        (
            Pin(
                "Qwen3-ASR-0.6B-Q6_K.gguf",
                690_417_824,
                "3b051f108f03c0c91bbe1a3b2c1ee15e3ed51e4caec2a48751b01f2a21441cc3",
            ),
        ),
    ),
}


def intact(path: Path, pin: Pin) -> bool:
    if not path.is_file() or path.stat().st_size != pin.size:
        return False
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest() == pin.sha256


def write_verified(source: BinaryIO, target: Path, pin: Pin, origin: str) -> None:
    """Streams `source` into `target`, which exists afterwards only if its byte count and SHA-256 match `pin`."""
    partial = target.with_name(target.name + ".partial")
    digest = hashlib.sha256()
    with partial.open("wb") as handle:
        while chunk := source.read(1 << 20):
            digest.update(chunk)
            handle.write(chunk)
    size = partial.stat().st_size
    if size != pin.size or digest.hexdigest() != pin.sha256:
        partial.unlink()
        raise SystemExit(f"{origin}: {size} bytes with SHA-256 {digest.hexdigest()}, pinned {pin.size} {pin.sha256}")
    partial.replace(target)


def download(arm: Arm, path: str, target: Path, pin: Pin) -> None:
    url = f"https://huggingface.co/{arm.repo}/resolve/{arm.revision}/{path}"
    with urlopen(url, timeout=60) as response:
        write_verified(response, target, pin, url)


def unpack(archive: Path, folder: Path, pins: list[Pin]) -> None:
    """Writes the archive's pinned members, and nothing else, into `folder`, each checked as a download is."""
    top = archive.name.removesuffix(".tar.bz2")
    wanted = {f"{top}/{pin.name}": pin for pin in pins}
    with tarfile.open(archive, "r:bz2") as members:
        for member in members:
            if member.isfile() and (pin := wanted.pop(member.name, None)):
                write_verified(members.extractfile(member), folder / pin.name, pin, f"{archive.name}:{member.name}")
    if wanted:
        raise SystemExit(f"{archive.name} lacks {', '.join(wanted)}")


def fetch(names: list[str]) -> None:
    for name in names:
        arm, folder = ARMS[name], DATA / name
        folder.mkdir(parents=True, exist_ok=True)
        missing = [pin for pin in arm.files if not intact(folder / pin.name, pin)]
        if missing and arm.archive:
            archive = folder / PurePosixPath(arm.archive.name).name
            if not intact(archive, arm.archive):
                download(arm, arm.archive.name, archive, arm.archive)
            unpack(archive, folder, missing)
            archive.unlink()
        else:
            for pin in missing:
                download(arm, pin.name, folder / pin.name, pin)
        print(f"{name}: {arm.repo}@{arm.revision}: {len(arm.files)} files verified, {len(missing)} fetched")


def read_clips(rows: list[dict[str, Any]]) -> list[Clip]:
    """The audio identity of each row; no other manifest field is read."""
    clips = [
        Clip(row.get("id"), row.get("audio_path"), row.get("audio_bytes"), row.get("audio_sha256"), row.get("audio_s"))
        for row in rows
    ]
    for line, clip in enumerate(clips, 1):
        path = clip.audio_path
        if not isinstance(path, str) or not path or PurePosixPath(path).is_absolute() or ".." in path.split("/"):
            raise SystemExit(f"manifest line {line}: audio_path {path!r} is not repository-relative")
    if not clips or len({clip.id for clip in clips}) != len(clips):
        raise SystemExit("the manifest is empty or repeats an id")
    return clips


def load_audio(clip: Clip) -> np.ndarray:
    """The clip's samples, decoded only once its bytes match the manifest pin."""
    data = Path(clip.audio_path).read_bytes()
    if len(data) != clip.audio_bytes or hashlib.sha256(data).hexdigest() != clip.audio_sha256.lower():
        raise SystemExit(f"{clip.id}: {clip.audio_path} does not match its manifest size and SHA-256")
    samples, rate = sf.read(io.BytesIO(data), dtype="float32")
    if rate != SAMPLE_RATE or samples.ndim != 1:
        raise SystemExit(f"{clip.id}: expected 16 kHz mono audio, got {rate} Hz with shape {samples.shape}")
    return samples


def decode(transcribe: Transcribe, samples: np.ndarray) -> tuple[str, str | None]:
    try:
        return transcribe(samples).strip(), None
    except RuntimeError as error:  # transcribe.cpp errors subclass it and may carry the partial transcript
        partial = getattr(error, "partial_result", None)
        return (partial.text.strip() if partial else ""), f"{type(error).__name__}: {error}"


def elapsed_ms(begin: int) -> int:
    return (time.perf_counter_ns() - begin) // 1_000_000


def run(name: str, manifest: Path, output: Path, threads: int) -> None:
    arm, folder = ARMS[name], DATA / name
    if altered := [pin.name for pin in arm.files if not intact(folder / pin.name, pin)]:
        raise SystemExit(f"{name}: {', '.join(altered)} missing or altered in {folder}; run fetch")
    data = manifest.read_bytes()
    rows = [json.loads(line) for line in data.decode("utf-8").splitlines()]
    audio_manifest_sha256 = _audio_manifest_sha256(rows, str(manifest))
    clips = read_clips(rows)
    for clip in clips:
        load_audio(clip)

    begin = time.perf_counter_ns()
    transcribe, runtime = arm.engine(folder, arm, threads)
    load_ms = elapsed_ms(begin)
    warm = load_audio(clips[0])
    begin = time.perf_counter_ns()
    decode(transcribe, warm)
    meta = {
        "type": "bench_meta",
        "mode": "pipeline",
        "backend": name,
        "model_id": arm.repo,
        "model_revision": arm.revision,
        "model_file": arm.archive.name if arm.archive else arm.files[0].name,
        "model_sha256": {pin.name: pin.sha256 for pin in arm.files},
        "runtime": runtime,
        "load_ms": load_ms,
        "warmup_ms": elapsed_ms(begin),
        "manifest_sha256": hashlib.sha256(data).hexdigest(),
        "audio_manifest_sha256": audio_manifest_sha256,
        "started_at": datetime.now(UTC).isoformat(),
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_name(output.name + ".partial")
    errors = 0
    with partial.open("w", encoding="utf-8") as handle:
        handle.write(json.dumps(meta, ensure_ascii=False) + "\n")
        for clip in clips:
            samples = load_audio(clip)
            begin = time.perf_counter_ns()
            text, error = decode(transcribe, samples)
            asr_us = (time.perf_counter_ns() - begin) // 1_000
            asr_ms = asr_us // 1_000
            errors += error is not None
            row = {
                "type": "row",
                "id": clip.id,
                "raw_transcript": text,
                "cleaned_text": text,
                "final_text": text,
                "asr_us": asr_us,
                "timings_ms": {"asr": asr_ms, "asr_load": None, "asr_inference": asr_ms, "cleanup": 0, "total": asr_ms},
                "audio_s": clip.audio_s,
                "error": error,
            }
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    partial.replace(output)
    print(f"{name}: {len(clips)} rows, {errors} errors -> {output}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    fetch_parser = commands.add_parser("fetch", help="download missing or altered pinned files, then verify all")
    fetch_parser.add_argument("--arm", choices=ARMS, action="append", help="repeatable; every arm when omitted")
    run_parser = commands.add_parser("run", help="transcribe one manifest with one arm")
    run_parser.add_argument("--arm", choices=ARMS, required=True)
    run_parser.add_argument("--input", type=Path, required=True, help="pipeline JSONL manifest")
    run_parser.add_argument("--output", type=Path, required=True, help="pipeline results JSONL")
    run_parser.add_argument("--threads", type=int, default=4, help="sherpa-onnx CPU threads; transcribe.cpp ignores it")
    args = parser.parse_args(argv)
    if args.command == "fetch":
        fetch(args.arm or list(ARMS))
    else:
        run(args.arm, args.input, args.output, args.threads)


if __name__ == "__main__":
    main()
