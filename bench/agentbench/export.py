#!/usr/bin/env python3
"""Write a research-only Q8_0 Granite GGUF carrying the CTC projection of one `train.py fit` run.

    $ENV python bench/agentbench/export.py --run RUN_DIR --base-gguf PINNED.gguf [--checkpoint DIR]

$ENV is `train.py`'s. PINNED.gguf must be the README's pinned Q8_0 file, such as the app cache's copy; it is only read.
The output, RUN_DIR/granite-speech-5.0-470m-turboctc-research-Q8_0.gguf, is a byte copy of it in which only
`enc.ctc_proj.weight` (quantized to Q8_0 from the run's F32 values) and `enc.ctc_proj.bias` (F32) are rewritten in
place: metadata, tensor order, offsets and every other byte stay the pin's, which the export checks after writing.
It refuses unless the run's `fit.json` names this head's digest and the pinned checkpoint, the head has the base
tensors' shapes and finite values, and quantizing IBM's untrained projection reproduces the pinned tensor bytes, so the
new tensor is quantized the way the published conversion quantized the original. RUN_DIR/export.json binds the output
digest to the pin, the head, `fit.json` and the training manifest. Research only: never ship or cache the result.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from gguf import GGMLQuantizationType, GGUFReader
from gguf.quants import quantize
from safetensors import safe_open
from train import DEFAULT_CHECKPOINT, HEAD_BIAS, HEAD_WEIGHT, IBM_REVISION, Refused, file_sha256, verify_checkpoint

PIN_SHA256 = "fc34cbe71f979a6aeb8bea08bfac88d5c62c1736c0bc845827e37c90f28e336c"  # README › Model and network contract
OUTPUT = "granite-speech-5.0-470m-turboctc-research-Q8_0.gguf"
WEIGHT, BIAS = "enc.ctc_proj.weight", "enc.ctc_proj.bias"
Q8_0 = GGMLQuantizationType.Q8_0
Q8_0_BLOCK_BYTES = 34  # one F16 scale and 32 int8 weights


def read_projection(path):
    """The tied projection and bias under IBM's names, as F32 arrays."""
    with safe_open(path, framework="pt") as tensors:
        return [tensors.get_tensor(name).float().numpy() for name in (HEAD_WEIGHT, HEAD_BIAS)]


def export(run, base_gguf, checkpoint):
    out, record = run / OUTPUT, run / "export.json"
    if out.exists() or record.exists():
        raise Refused(f"{run} already holds an export")
    fit_path, head_path = run / "fit.json", run / "head.safetensors"
    fit, head_sha256 = json.loads(fit_path.read_text()), file_sha256(head_path)
    if fit["head"]["sha256"] != head_sha256 or fit["checkpoint"]["revision"] != IBM_REVISION:
        raise Refused(f"{fit_path} does not name {head_path} trained from the pinned checkpoint")
    if file_sha256(base_gguf) != PIN_SHA256:
        raise Refused(f"{base_gguf} is not the pinned Granite Q8_0 GGUF")
    verify_checkpoint(checkpoint)
    weight, bias = read_projection(head_path)
    base_weight, base_bias = read_projection(checkpoint / "model.safetensors")
    if weight.shape != base_weight.shape or bias.shape != base_bias.shape:
        raise Refused(f"{head_path} holds shapes {weight.shape} and {bias.shape}, not the base projection's")
    if not (np.isfinite(weight).all() and np.isfinite(bias).all()):
        raise Refused(f"{head_path} holds non-finite values")

    pinned = {tensor.name: tensor for tensor in GGUFReader(base_gguf).tensors}
    if not (np.array_equal(quantize(base_weight, Q8_0), pinned[WEIGHT].data)
            and np.array_equal(base_bias, pinned[BIAS].data)):
        raise Refused("quantizing IBM's untrained projection does not reproduce the pinned tensors")
    weight_q8 = quantize(weight, Q8_0)
    differs = weight_q8 != pinned[WEIGHT].data  # (vocabulary rows, Q8_0 bytes per row)

    part = out.with_name(out.name + ".part")
    with base_gguf.open("rb") as source_file, part.open("xb") as destination:
        shutil.copyfileobj(source_file, destination, length=1 << 20)
    writer = GGUFReader(part, "r+")
    edits = {tensor.name: tensor for tensor in writer.tensors}
    edits[WEIGHT].data[...] = weight_q8
    edits[BIAS].data[...] = bias
    writer.data.flush()
    del writer, edits

    source, written = np.memmap(base_gguf, mode="r"), np.memmap(part, mode="r")
    edges = [0, *sorted(x for t in (pinned[WEIGHT], pinned[BIAS]) for x in (t.data_offset, t.data_offset + t.n_bytes))]
    edges.append(len(source))
    check = {tensor.name: tensor for tensor in GGUFReader(part).tensors}
    if not (len(written) == len(source)
            and all(np.array_equal(source[a:z], written[a:z]) for a, z in zip(edges[::2], edges[1::2], strict=True))
            and np.array_equal(check[WEIGHT].data, weight_q8) and np.array_equal(check[BIAS].data, bias)):
        part.unlink()
        raise Refused("the written GGUF is not the pin with exactly the two projection tensors replaced")
    part.replace(out)

    summary = {
        "research_only": True,
        "gguf": {"path": str(out), "sha256": file_sha256(out), "bytes": out.stat().st_size},
        "base_gguf": {"path": str(base_gguf), "sha256": PIN_SHA256},
        "head": {"path": str(head_path), "sha256": head_sha256},
        "fit": {"path": str(fit_path), "sha256": file_sha256(fit_path)},
        "manifest": fit["manifest"],
        "ibm_revision": IBM_REVISION,
        "replaced_tensors": [WEIGHT, BIAS],
        "changed_rows": int(differs.any(axis=1).sum()),
        "changed_q8_0_blocks": int(differs.reshape(-1, Q8_0_BLOCK_BYTES).any(axis=1).sum()),
        "changed_bias_entries": int((bias != base_bias).sum()),
    }
    record.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {out} and {record}", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", type=Path, required=True, help="a `train.py fit` run directory")
    parser.add_argument("--base-gguf", type=Path, required=True, help="the pinned Granite Q8_0 GGUF")
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT)
    args = parser.parse_args(argv)
    try:
        export(args.run, args.base_gguf, args.checkpoint)
    except Refused as error:
        print(f"export.py: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
