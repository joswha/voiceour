#!/usr/bin/env python3
"""Supervised CTC adaptation of Granite Speech 5.0 TurboCTC's tied projection on AgentBench training speech.

    $ENV python bench/agentbench/train.py fetch [--checkpoint DIR]
    $ENV python bench/agentbench/train.py fit --manifest TRAIN.jsonl --held-out HELD_OUT.jsonl... --out RUN_DIR
        [--checkpoint DIR] [--epochs 3] [--batch 8] [--lr 0.005] [--momentum 0.9] [--warmup 0.1] [--l2 0.1]
        [--max-grad-norm 5] [--seed 0] [--threads 8]

From the repository root, $ENV is `HF_HOME=benchmarks/data/hf-cache HF_HUB_OFFLINE=1 uv --no-config run --no-project
--python 3.14 --exclude-newer 2026-12-18T00:00:00Z --with torch==2.11.0 --with torchaudio==2.11.1
--with transformers==5.27.1 --with gguf==0.19.0`, shared with `export.py`. For `fit`, also set OMP_NUM_THREADS and
VECLIB_MAXIMUM_THREADS to the `--threads` value so the Accelerate BLAS keeps to the same CPU limit.

`fetch` downloads IBM's October 21, 2026 multilingual checkpoint at the revision the pinned Q8_0 GGUF was converted
from and checks every file against the digests that conversion published. `fit` runs offline on the CPU from that
directory, with the native Hugging Face implementation and no remote code.

`fit` trains on the TRAIN.jsonl rows whose `split` is `train`. Its other rows and every row of the held-out manifests
are held out: of those it reads only `id`, `split` and `audio_sha256`, which it requires, and it refuses when there
are none or when train rows share audio with them. Each train clip must be the 16 kHz mono 16-bit PCM WAV the sidecar
accepts, with the manifest's size and digest. Its CTC target is the reference as written, cased and punctuated, with
whitespace runs collapsed, in the checkpoint's own tokens. A row whose audio does not decode, whose reference is empty
or holds a special token, or whose tokens need more CTC frames than the encoder yields (one per token plus a blank
between adjacent repeats) is skipped and reported; a run with no row left refuses.

The trunk stays frozen in eval mode; only the CTC projection and its bias train. That projection is tied: one matrix
reads the self-conditioning logits after block 8 and the final logits after block 16. The fit therefore caches each
clip's block-8 output, which the projection cannot change, and backpropagates through the mid-layer softmax, the
frozen bypass and the frozen upper eight blocks. The native decoder uses the same topology with quantized
weights and a different frontend. The objective is CTC negative log-likelihood per target token plus
`l2 / 2 * |θ - θ_base|²`. SGD with momentum uses linear warmup and decay. The CPU run uses deterministic
algorithms; record the package set, thread count and machine.

RUN_DIR receives `head.safetensors` (the F32 projection and bias for `export.py`), `rows.jsonl` (each train row's
status and per-token NLL before and after) and, last, `fit.json` (inputs, environment, settings, losses and drift).
Research only: nothing here ships.
"""
import argparse
import hashlib
import io
import json
import math
import os
import platform
import random
import re
import sys
import time
import urllib.request
import wave
from collections import Counter
from itertools import chain, pairwise
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[2]
IBM_REPO = "ibm-granite/granite-speech-5.0-470m-turboctc"
IBM_REVISION = "1dd23f46f6d4e6eae2531982ba2e33220086dd97"
DEFAULT_CHECKPOINT = REPO_ROOT / "benchmarks/data/agentbench/ibm/granite-speech-5.0-470m-turboctc" / IBM_REVISION
# conversion/SOURCE.sha256 of vladers/granite-speech-5.0-470m-turboctc-GGUF at bd7db273, which built the pinned GGUF.
CHECKPOINT_SHA256 = {
    "config.json": "aabd64a2da736a1a1c21237c896b71628f6dd7364f1f5ec8a77f5e04b3ef1011",
    "generation_config.json": "ad32e8b87734e621ede4a52e64072a90b42b1599973a7c008efc1268541ea034",
    "model.safetensors": "5b569c3744c42a9172ac976881539926b66176d03fbaaa3c51b5d2960067f6fc",
    "processor_config.json": "3d7c14d3ed7a5218b2fd6797eaa5b3aa615c681938bd1734a510d7a6f8c1b9fb",
    "tokenizer.json": "a1c3ca763ce0690faf0df3456365358547acfdf766122c9e4a69be8e8708042e",
    "tokenizer_config.json": "2f61ece3468bf7ca7a1b6dd3fd5b809814315bea9c298feea035fda4931b9f02",
}
HEAD_WEIGHT, HEAD_BIAS = "encoder.out.weight", "encoder.out.bias"  # IBM's names; `ctc_head` is tied to them
TRAIN_SPLIT = "train"
SAMPLE_RATE = 16000
TRAIN_FIELDS = {"id": str, "audio_path": str, "audio_sha256": str, "audio_bytes": int, "reference": str}


class Refused(Exception):
    """An input this tool will not train or export from."""


def file_sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(checkpoint):
    checkpoint.mkdir(parents=True, exist_ok=True)
    for name, expected in CHECKPOINT_SHA256.items():
        path = checkpoint / name
        if path.exists() and file_sha256(path) == expected:
            continue
        url = f"https://huggingface.co/{IBM_REPO}/resolve/{IBM_REVISION}/{name}"
        part = path.with_name(name + ".part")
        digest = hashlib.sha256()
        with urllib.request.urlopen(url, timeout=60) as response, part.open("wb") as out:
            while chunk := response.read(1 << 20):
                digest.update(chunk)
                out.write(chunk)
        if digest.hexdigest() != expected:
            part.unlink()
            raise Refused(f"{url} has sha256 {digest.hexdigest()}, expected {expected}")
        part.replace(path)
        print(f"fetched {name}", file=sys.stderr)


def verify_checkpoint(checkpoint):
    for name, expected in CHECKPOINT_SHA256.items():
        if not (checkpoint / name).is_file() or file_sha256(checkpoint / name) != expected:
            raise Refused(f"{checkpoint / name} is missing or not the pinned file; run `train.py fetch`")


def train_rows(lines, held_out_lines):
    """Train rows of the training manifest and the held-out row count; of held-out rows only id and audio are read."""
    rows, ids, held_out_audio = [], set(), set()
    tagged = chain(((line, False) for line in lines), ((line, True) for line in held_out_lines))
    for n, (line, held_out) in enumerate(tagged, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise Refused(f"manifest line {n} is not JSON") from None
        if not (isinstance(row, dict) and isinstance(row.get("id"), str) and isinstance(row.get("split"), str)):
            raise Refused(f"manifest line {n} needs a string id and split")
        if row["id"] in ids:
            raise Refused(f"manifest line {n} repeats id {row['id']!r}")
        ids.add(row["id"])
        sha = row.get("audio_sha256")
        if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha):
            raise Refused(f"row {row['id']!r} needs lowercase audio_sha256 for the leak check")
        if held_out or row["split"] != TRAIN_SPLIT:
            held_out_audio.add(row["audio_sha256"])
            continue
        for key, kind in TRAIN_FIELDS.items():
            if not isinstance(row.get(key), kind) or isinstance(row[key], bool):
                raise Refused(f"train row {row['id']!r} needs a {kind.__name__} {key}")
        rows.append(row)
    if not rows:
        raise Refused(f"the manifests hold no {TRAIN_SPLIT!r} rows")
    if not held_out_audio:
        raise Refused("the manifests hold no held-out rows to check train audio against")
    shared = [row["id"] for row in rows if row["audio_sha256"] in held_out_audio]
    if shared:
        raise Refused(f"{len(shared)} train rows share audio with held-out rows, first {shared[0]!r}")
    return rows, len(ids) - len(rows)


def ctc_min_frames(ids):
    """Frames a CTC alignment of `ids` needs: one per token, plus a blank between adjacent repeats."""
    return len(ids) + sum(a == b for a, b in pairwise(ids))


def read_clip(row):
    """The row's samples, decoded as the sidecar decodes them, once its size and digest match the manifest."""
    data = (REPO_ROOT / row["audio_path"]).read_bytes()
    if len(data) != row["audio_bytes"] or hashlib.sha256(data).hexdigest() != row["audio_sha256"]:
        raise Refused(f"train row {row['id']!r}: audio differs from the manifest's size or sha256")
    with wave.open(io.BytesIO(data)) as clip:
        if (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) != (1, 2, SAMPLE_RATE):
            raise ValueError("not 16 kHz mono 16-bit PCM")
        pcm = clip.readframes(clip.getnframes())
    return np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768


def self_conditioning_depth(encoder):
    return encoder.config.num_hidden_layers // 2  # where GraniteSpeech5Encoder.forward feeds the CTC posteriors back


def lower_half(encoder, features):
    """The block-8 output before self-conditioning, which no projection change can alter."""
    x = encoder.input_linear(features)
    for layer in encoder.layers[: self_conditioning_depth(encoder)]:
        x = layer(x, position_embeddings=encoder.attention_dists)
    return x


def upper_logits(encoder, mid):
    """Final logits from the block-8 output: tied mid readout, softmax through the bypass, blocks 9-16, tied readout."""
    x = mid + encoder.out_mid(encoder.out(mid).softmax(-1))
    for layer in encoder.layers[self_conditioning_depth(encoder) :]:
        x = layer(x, position_embeddings=encoder.attention_dists)
    return encoder.out(x)


def ctc_nll(logits, ids, blank):
    """Summed CTC negative log-likelihood of `ids` under one clip's (1, T, V) logits."""
    import torch

    log_probs = logits.log_softmax(-1).transpose(0, 1)
    targets = torch.tensor(ids, dtype=torch.long)
    return torch.nn.functional.ctc_loss(
        log_probs, targets, (log_probs.shape[0],), (len(ids),), blank=blank, reduction="sum", zero_infinity=False
    )


def fit(args):
    import torch
    import transformers
    from safetensors.torch import save_file
    from transformers import AutoProcessor, GraniteSpeech5ForCTC

    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(args.seed)
    started = time.perf_counter()
    if args.out.exists() and any(args.out.iterdir()):
        raise Refused(f"{args.out} is not empty")
    manifest = args.manifest.read_bytes()
    held_out_manifests = [(path, path.read_bytes()) for path in args.held_out]
    rows, held_out = train_rows(
        manifest.decode().splitlines(), [line for _, data in held_out_manifests for line in data.decode().splitlines()]
    )
    verify_checkpoint(args.checkpoint)

    processor = AutoProcessor.from_pretrained(args.checkpoint, local_files_only=True)
    model = GraniteSpeech5ForCTC.from_pretrained(
        args.checkpoint, local_files_only=True, dtype=torch.float32, attn_implementation="eager"
    )
    model.eval().requires_grad_(False)
    encoder, tokenizer, blank = model.encoder, processor.tokenizer, model.config.pad_token_id
    weight, bias = encoder.out.weight, encoder.out.bias
    if model.ctc_head.weight is not weight or model.ctc_head.bias is not bias:
        raise Refused("the checkpoint's CTC head is not tied to its self-conditioning projection")
    special = {blank, *tokenizer.all_special_ids}
    special.update(i for i, token in tokenizer.added_tokens_decoder.items() if token.special)

    report, examples, base_nll = [], [], 0.0
    with torch.no_grad():  # not inference_mode: the cached block-8 outputs feed autograd later
        for row in rows:
            entry = {"id": row["id"]}
            report.append(entry)
            try:
                samples = read_clip(row)
            except (wave.Error, EOFError, ValueError) as error:
                entry.update(status="skipped", reason=f"audio: {error}")
                continue
            ids = tokenizer(" ".join(row["reference"].split()), add_special_tokens=False)["input_ids"]
            entry["tokens"] = len(ids)
            if not ids or special.intersection(ids):
                entry.update(status="skipped", reason="reference holds a special token" if ids else "empty reference")
                continue
            features = processor.feature_extractor(samples, sampling_rate=SAMPLE_RATE, return_tensors="pt")
            mid = lower_half(encoder, features["input_features"])
            logits = upper_logits(encoder, mid)
            if not examples:  # the split graph must be the Hugging Face forward
                reference = model(input_features=features["input_features"]).logits
                if not torch.allclose(logits, reference, rtol=0, atol=1e-4):
                    raise Refused("the split forward does not reproduce the Hugging Face forward")
            entry.update(frames=logits.shape[1], ctc_frames_needed=ctc_min_frames(ids))
            if entry["ctc_frames_needed"] > entry["frames"]:
                entry.update(status="skipped", reason="unalignable: needs more CTC frames than the encoder yields")
                continue
            nll = ctc_nll(logits, ids, blank).item()
            if not math.isfinite(nll):
                entry.update(status="skipped", reason="unalignable: the base model gives the reference no probability")
                continue
            entry.update(status="trained", base_nll_per_token=nll / len(ids))
            examples.append((ids, mid, entry))
            base_nll += nll
    if not examples:
        raise Refused("no train row has a usable nonempty target")
    cached = time.perf_counter()
    print(f"cached {len(examples)} of {len(rows)} train clips in {cached - started:.0f}s", file=sys.stderr)

    base_weight, base_bias = weight.detach().clone(), bias.detach().clone()
    weight.requires_grad_(True)
    bias.requires_grad_(True)
    optimizer = torch.optim.SGD([weight, bias], lr=args.lr, momentum=args.momentum)
    total = args.epochs * math.ceil(len(examples) / args.batch)
    warmup = max(1, round(args.warmup * total))
    shuffler, order, step, epochs = random.Random(args.seed), list(range(len(examples))), 0, []
    for epoch in range(1, args.epochs + 1):
        shuffler.shuffle(order)
        nll_sum, token_sum, clipped, max_norm = 0.0, 0, 0, 0.0
        for start in range(0, len(order), args.batch):
            batch = [examples[i] for i in order[start : start + args.batch]]
            lr = args.lr * min((step + 1) / warmup, (total - step) / max(total - warmup, 1))
            for group in optimizer.param_groups:
                group["lr"] = lr
            optimizer.zero_grad(set_to_none=True)
            tokens = sum(len(ids) for ids, _, _ in batch)
            for ids, mid, _ in batch:
                nll = ctc_nll(upper_logits(encoder, mid), ids, blank)
                (nll / tokens).backward()
                nll_sum += nll.item()
            penalty = args.l2 / 2 * ((weight - base_weight).square().sum() + (bias - base_bias).square().sum())
            penalty.backward()
            norm = torch.nn.utils.clip_grad_norm_([weight, bias], args.max_grad_norm, error_if_nonfinite=True).item()
            optimizer.step()
            step, token_sum, max_norm = step + 1, token_sum + tokens, max(max_norm, norm)
            clipped += norm > args.max_grad_norm
        epochs.append({"epoch": epoch, "nll_per_token": nll_sum / token_sum, "penalty": penalty.item(),
                       "last_lr": lr, "max_grad_norm": max_norm, "clipped_steps": clipped})
        print(f"epoch {epoch}/{args.epochs}: {epochs[-1]['nll_per_token']:.4f} nats/token, "
              f"penalty {penalty.item():.4f}, {clipped} clipped steps", file=sys.stderr)
    trained = time.perf_counter()

    weight.requires_grad_(False)
    bias.requires_grad_(False)
    # Commit the weights before the expensive final loss sweep. Only fit.json marks a complete run.
    args.out.mkdir(parents=True, exist_ok=True)
    head = args.out / "head.safetensors"
    save_file({HEAD_WEIGHT: weight.detach(), HEAD_BIAS: bias.detach()}, head,
              metadata={"ibm_repo": IBM_REPO, "ibm_revision": IBM_REVISION})
    final_nll = 0.0
    with torch.no_grad():
        for ids, mid, entry in examples:
            nll = ctc_nll(upper_logits(encoder, mid), ids, blank).item()
            entry["final_nll_per_token"] = nll / len(ids)
            final_nll += nll
    (args.out / "rows.jsonl").write_text("".join(json.dumps(entry) + "\n" for entry in report))

    delta = weight - base_weight
    moved = delta.norm(dim=1).topk(20)
    moved_ids = moved.indices.tolist()
    reasons = Counter(entry["reason"].split(":")[0] for entry in report if entry["status"] == "skipped")
    target_tokens = sum(len(ids) for ids, _, _ in examples)
    summary = {
        "research_only": True,
        "command": sys.argv,
        "manifest": {"path": str(args.manifest), "sha256": hashlib.sha256(manifest).hexdigest()},
        "held_out_manifests": [{"path": str(path), "sha256": hashlib.sha256(data).hexdigest()}
                               for path, data in held_out_manifests],
        "rows": {"train": len(rows), "held_out": held_out, "trained_nonempty_targets": len(examples),
                 "skipped": dict(reasons)},
        "checkpoint": {"repo": IBM_REPO, "revision": IBM_REVISION, "sha256": CHECKPOINT_SHA256},
        "script_sha256": file_sha256(__file__),
        "environment": {"python": platform.python_version(), "torch": torch.__version__,
                        "transformers": transformers.__version__, "numpy": np.__version__,
                        "platform": platform.platform(), "threads": args.threads,
                        **{name: os.environ.get(name) for name in ("OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")}},
        "settings": {"trained": "tied encoder.out (= ctc_head) weight and bias", "frozen": "everything else",
                     "optimizer": "sgd", "momentum": args.momentum, "peak_lr": args.lr, "schedule": "linear",
                     "warmup_steps": warmup, "steps": total, "epochs": args.epochs, "batch_clips": args.batch,
                     "l2_to_base": args.l2, "max_grad_norm": args.max_grad_norm, "seed": args.seed},
        "speakers": sorted({str(row.get("speaker_id")) for row in rows}),
        "train_terms": sorted({term for row in rows for term in row.get("target_terms") or []}),
        "train_nll_per_token": {"base": base_nll / target_tokens, "final": final_nll / target_tokens},
        "epochs": epochs,
        "drift": {"weight_frobenius": delta.norm().item(), "weight_max_abs": delta.abs().max().item(),
                  "bias_l2": (bias - base_bias).norm().item(), "bias_max_abs": (bias - base_bias).abs().max().item(),
                  "top_rows": [{"id": i, "token": token, "l2": value} for i, token, value in zip(
                      moved_ids, tokenizer.convert_ids_to_tokens(moved_ids), moved.values.tolist(), strict=True)]},
        "head": {"path": str(head), "sha256": file_sha256(head)},
        "seconds": {"cache": cached - started, "train": trained - cached, "total": time.perf_counter() - started},
    }
    (args.out / "fit.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {args.out / 'fit.json'}", file=sys.stderr)


def positive(text):
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a positive integer")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    fetch_command = commands.add_parser("fetch", help="download and verify the pinned IBM checkpoint")
    fit_command = commands.add_parser("fit", help="adapt the tied CTC projection on the manifest's train rows")
    for command in (fetch_command, fit_command):
        command.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT)
    fit_command.add_argument("--manifest", type=Path, required=True, help="training manifest")
    fit_command.add_argument("--held-out", type=Path, nargs="+", required=True, help="every held-out manifest")
    fit_command.add_argument("--out", type=Path, required=True, help="run directory; must be new or empty")
    fit_command.add_argument("--epochs", type=positive, default=3)
    fit_command.add_argument("--batch", type=positive, default=8, help="clips per optimizer step")
    fit_command.add_argument("--lr", type=float, default=0.005, help="peak SGD learning rate")
    fit_command.add_argument("--momentum", type=float, default=0.9)
    fit_command.add_argument("--warmup", type=float, default=0.1, help="fraction of steps spent warming up")
    fit_command.add_argument("--l2", type=float, default=0.1, help="pull toward the base projection and bias")
    fit_command.add_argument("--max-grad-norm", type=float, default=5.0)
    fit_command.add_argument("--seed", type=int, default=0)
    fit_command.add_argument("--threads", type=positive, default=8, help="PyTorch CPU threads")
    args = parser.parse_args(argv)
    try:
        if args.command == "fetch":
            fetch(args.checkpoint)
        else:
            fit(args)
    except Refused as error:
        print(f"train.py: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
