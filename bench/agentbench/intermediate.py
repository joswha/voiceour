#!/usr/bin/env python3
"""Derive a diagnostic Granite GGUF whose final CTC logits are the pinned model's pre-injection intermediate logits.

    uv --no-config venv --python 3.14 .build/agentbench/mid/venv
    uv --no-config pip install --no-cache --python .build/agentbench/mid/venv/bin/python gguf==0.19.0
    .build/agentbench/mid/venv/bin/python bench/agentbench/intermediate.py build OUT.gguf [--model PINNED.gguf]
    .build/agentbench/mid/venv/bin/python bench/agentbench/intermediate.py verify OUT.gguf [--model PINNED.gguf]

The pinned Q8_0 encoder has 16 blocks and self-conditions after the eighth: the tied CTC head projects that block's
output to intermediate logits, whose softmax re-enters the residual stream through the bypass projection
(Vendor/granite/src/granite-encoder.cpp). The derived file keeps the frontend, the input projection, blocks 0-7, the
tied head and the bypass, which the native loader always binds, byte for byte, and changes only n_layers 16 -> 8 and
self_cond_layer 8 -> 0, so its encoder never injects and its final logits are the intermediate ones.

`build` writes a uniquely named temporary file beside the destination, never replaces an existing file, and publishes
only a file `verify` accepts. `verify` re-reads both files and checks the source digest, the kept tensors and their
data layout, both hyperparameters, every other metadata record and every kept tensor payload. The source is only
ever mapped read-only. --model defaults to the app's Granite cache, as granite-spot does. Diagnostic only: never
shipped or cached; only an explicit `--model` loads it.
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

import numpy as np
from gguf import GGUFReader, GGUFValueType, GGUFWriter

PIN_SHA256 = "fc34cbe71f979a6aeb8bea08bfac88d5c62c1736c0bc845827e37c90f28e336c"
PIN_BYTES = 505_663_136
APP_CACHE = Path("~/Library/Caches/Voiceour/granite-speech-5.0-470m-turboctc-q8_0")
PIN_FILE = "granite-speech-5.0-470m-turboctc-Q8_0.gguf"
N_LAYERS = "stt.granite5_ctc.encoder.n_layers"
SELF_COND = "stt.granite5_ctc.encoder.self_cond_layer"
SUBSAMPLE = "stt.granite5_ctc.encoder.subsample_layers"


def default_model() -> Path:
    """The artifact granite-spot loads without --model: VOICEOUR_MODEL_CACHE, else the app cache."""
    return Path(os.environ.get("VOICEOUR_MODEL_CACHE") or APP_CACHE.expanduser()) / PIN_FILE


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require_pinned(model: Path) -> None:
    if model.stat().st_size != PIN_BYTES or sha256(model) != PIN_SHA256:
        raise ValueError(f"{model} is not the pinned Granite Q8_0 artifact {PIN_SHA256}")


def check(ok: bool, failure: str) -> None:
    if not ok:
        raise ValueError(f"verification failed: {failure}")


def record(field) -> bytes:
    """A metadata record's exact file bytes: key, type and value."""
    return b"".join(part.tobytes() for part in field.parts)


def plan(source: GGUFReader) -> tuple[list, dict]:
    """The source tensors, in file order, that compute the self-conditioning logits, and the two values to change."""
    layers = source.fields[SELF_COND].contents()
    later = tuple(f"enc.blocks.{i}." for i in range(layers, source.fields[N_LAYERS].contents()))
    return [t for t in source.tensors if not t.name.startswith(later)], {N_LAYERS: layers, SELF_COND: 0}


def build(model: Path, output: Path) -> dict:
    if output.exists():  # this also refuses the source itself
        raise FileExistsError(f"refusing to replace {output}")
    require_pinned(model)
    source = GGUFReader(model)
    kept, changed = plan(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=output.parent, prefix=f"{output.name}.", suffix=".partial")
    os.close(handle)
    partial = Path(temp)
    try:
        writer = GGUFWriter(partial, source.fields["general.architecture"].contents())
        writer.data_alignment = source.alignment
        for name, field in source.fields.items():
            if name.startswith("GGUF.") or name == "general.architecture":
                continue  # the writer emits the header counts and the architecture itself, first, as the source does
            kind = field.types[0]
            writer.add_key_value(name, changed.get(name, field.contents()), kind,
                                 sub_type=field.types[-1] if kind == GGUFValueType.ARRAY else None)
        for tensor in kept:
            writer.add_tensor(tensor.name, tensor.data, raw_dtype=tensor.tensor_type)
        writer.write_header_to_file()
        writer.write_kv_data_to_file()
        writer.write_tensors_to_file()
        writer.close()
        summary = verify(model, partial)
        os.link(partial, output)  # unlike a rename, never replaces a file created since the check above
    finally:
        partial.unlink()
    return {**summary, "derived": str(output)}


def verify(model: Path, derived: Path) -> dict:
    require_pinned(model)  # after a build, this also shows the source is unchanged
    source, result = GGUFReader(model), GGUFReader(derived)
    kept, changed = plan(source)
    layers = changed[N_LAYERS]
    check([t.name for t in result.tensors] == [t.name for t in kept],
          f"the tensors are not the source's without blocks {layers} and later, in source order")
    check(list(result.fields) == list(source.fields), "the metadata keys or their order differ from the source")
    for name, field in result.fields.items():
        if name in changed:
            check(field.types == [GGUFValueType.UINT32] and field.contents() == changed[name],
                  f"{name} is not UINT32 {changed[name]}")
        elif name != "GGUF.tensor_count":
            check(record(field) == record(source.fields[name]), f"metadata {name} differs from the source")
    # The native loader rejects subsampling indices beyond n_layers; keeping both keeps frame rate and minimum input.
    check(max(result.fields[SUBSAMPLE].contents()) < layers, "a subsampling block lies beyond the kept blocks")
    offset = 0
    for old, new in zip(kept, result.tensors, strict=True):
        check(new.tensor_type == old.tensor_type and new.shape.tolist() == old.shape.tolist(),
              f"{new.name} type or shape differs")
        # ggml requires each tensor at the padded running offset of its predecessors (gguf_init_from_file_impl).
        check(new.data_offset - result.data_offset == offset, f"{new.name} is not where the native loader expects it")
        check(np.array_equal(new.data.view(np.uint8), old.data.view(np.uint8)), f"{new.name} payload differs")
        offset += -(-new.n_bytes // result.alignment) * result.alignment
    return {
        "model": str(model),
        "model_sha256": PIN_SHA256,
        "derived": str(derived),
        "derived_sha256": sha256(derived),
        "derived_bytes": derived.stat().st_size,
        "n_layers": layers,
        "self_cond_layer": 0,
        "tensors": len(kept),
        "dropped_tensors": len(source.tensors) - len(kept),
        "gguf": version("gguf"),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, purpose in (("build", "derive the model at a new, explicit path"),
                          ("verify", "re-check a derived model against the pinned source")):
        command = commands.add_parser(name, help=purpose)
        command.add_argument("path", type=Path, help="the derived GGUF")
        command.add_argument("--model", type=Path, default=default_model(), help="the pinned Q8_0 GGUF")
    args = parser.parse_args(argv)
    try:
        summary = (build if args.command == "build" else verify)(args.model, args.path)
    except (OSError, ValueError) as exc:
        print(f"intermediate: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
