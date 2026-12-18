#!/usr/bin/env python3
"""Adapt Granite Speech 5.0 TurboCTC's last two blocks to technical dictation with general replay; export a Q8_0 GGUF.

    OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 $ENV python bench/agentbench/upper.py --technical TECHNICAL.jsonl \
        --replay REPLAY.jsonl --held-out HELD_OUT.jsonl... --base-gguf PINNED.gguf --out NEW_DIR

$ENV is `train.py`'s, from the repository root, after `train.py fetch`. PINNED.gguf is the README's pinned Q8_0 file
and is only read. The recipe is fixed here, before any training, and takes no options.

Rows of TECHNICAL.jsonl and REPLAY.jsonl whose `split` is `train` train. Their other rows and every row of the
held-out manifests are held out: of those only `id`, `split` and `audio_sha256` are read. The run refuses a repeated
id, a run without held-out rows, and a train clip whose audio is held out or sits in both training manifests. Clips
and CTC targets are `train.py`'s: 16 kHz mono PCM16 with the manifest's size and digest, and the reference as written
in the checkpoint's tokens. A technical row that does not decode, has an empty or special-token target or cannot be
aligned, and a replay row that does not decode, stays out of training and is named with its reason in `rows.jsonl`.
Replay rows beyond the schedule's need are marked unused and never decoded.

Recipe. The model stays in eval mode and frozen, the tied CTC head included, except the second feed-forward module
of blocks 14 and 15 (0-based, the last two): both linear weights and biases, eight tensors. With the head frozen no
update reaches the state entering block 14, so each clip's is cached from an unpadded single-clip forward, after the
original self-conditioning, and training runs only blocks 14-15 and the head. One pass takes the technical clips in
seeded order (seed 20261218), eight a step, each step with the next two replay clips, shuffled by the same seed and
repeating only once they run out. The objective is 0.8 x CTC negative log-likelihood per technical target token
+ 0.2 x KL(base || new) per replay frame, base being the checkpoint's own posterior on that clip. AdamW without weight
decay, peak learning rate 2e-5 with 10% linear warmup and linear decay, gradient norm clipped to 1, one CPU thread,
deterministic algorithms. A non-finite loss or gradient refuses.

NEW_DIR, new or empty, receives `upper.safetensors` (the eight F32 tensors, written before the final scoring),
`candidate.gguf`, `rows.jsonl` (each train row's status and losses) and, last, `record.json`: inputs, digests,
settings, counts, per-step losses, package versions and drift. Only `record.json` marks a complete run.
`candidate.gguf` is a byte copy of the pin in which only those eight tensors are rewritten in place, weights as Q8_0
and biases as F32. The export refuses unless encoding IBM's eight tensors reproduces the pin's bytes, every byte
outside them is the pin's, and each stored value is within Q8_0 rounding of its trained F32 value. The record's
`exported` loss is the training loss with those stored values. Research only: never ship or cache the result.
"""
import argparse
import hashlib
import json
import math
import os
import platform
import random
import shutil
import sys
import time
import wave
from collections import Counter
from importlib.metadata import version
from pathlib import Path

import numpy as np
from train import (
    CHECKPOINT_SHA256,
    DEFAULT_CHECKPOINT,
    IBM_REPO,
    IBM_REVISION,
    SAMPLE_RATE,
    Refused,
    ctc_min_frames,
    ctc_nll,
    file_sha256,
    lower_half,
    read_clip,
    self_conditioning_depth,
    train_rows,
    verify_checkpoint,
)

SEED = 20261218
BLOCKS = (14, 15)  # 0-based: the last two of sixteen
TENSORS = {  # IBM's name -> the GGUF's
    f"encoder.layers.{block}.feed_forward2.linear{n}.{kind}": f"enc.blocks.{block}.ff2.linear{n}.{kind}"
    for block in BLOCKS for n in (1, 2) for kind in ("weight", "bias")
}
TECHNICAL_BATCH, REPLAY_BATCH = 8, 2
PEAK_LR, WARMUP, MAX_GRAD_NORM = 2e-5, 0.1, 1.0
CTC_WEIGHT, KL_WEIGHT = 0.8, 0.2
SPLIT_TOLERANCE = 1e-4  # train.py's: largest logit difference allowed between the split and Hugging Face forwards
Q8_0_BLOCK = 32  # weights sharing one F16 scale
CANDIDATE, WEIGHTS = "candidate.gguf", "upper.safetensors"


def inputs(technical, replay, held_out):
    """Technical and replay train rows and the held-out row count; a train clip is never held out or in both sets."""
    technical_rows, others = train_rows(technical, [*held_out, *replay])
    replay_rows, _ = train_rows(replay, [*held_out, *technical])
    if others == len(replay_rows):
        raise Refused("the manifests hold no held-out rows to check train audio against")
    return technical_rows, replay_rows, others - len(replay_rows)


def learning_rate(step, steps):
    """Linear warmup over the first tenth of `steps`, then linear decay; `step` counts from 0."""
    warmup = max(1, round(WARMUP * steps))
    return PEAK_LR * min((step + 1) / warmup, (steps - step) / max(steps - warmup, 1))


def plan(technical, replay, shuffler):
    """Each step's clip indices: one shuffled pass over `technical` clips, eight a step, each step with the next two
    of `replay` clips in their given order, starting over when they run out."""
    order = list(range(technical))
    shuffler.shuffle(order)
    return [(order[start : start + TECHNICAL_BATCH],
             [(REPLAY_BATCH * step + offset) % replay for offset in range(REPLAY_BATCH)])
            for step, start in enumerate(range(0, technical, TECHNICAL_BATCH))]


def block14_input(encoder, features):
    """The state entering block 14: blocks 0-13 with the self-conditioning after block 7, as Hugging Face runs them."""
    x = lower_half(encoder, features)
    x = x + encoder.out_mid(encoder.out(x).softmax(-1))
    for layer in encoder.layers[self_conditioning_depth(encoder) : BLOCKS[0]]:
        x = layer(x, position_embeddings=encoder.attention_dists)
    return x


def last_hidden(encoder, state):
    """The final hidden state from the state entering block 14; `encoder.out`, the tied head, reads its logits."""
    for layer in encoder.layers[BLOCKS[0] :]:
        state = layer(state, position_embeddings=encoder.attention_dists)
    return state


def replay_kl(encoder, state, base):
    """Summed KL(base || new) over one replay clip's frames; `base` is the checkpoint's final hidden state."""
    import torch

    new = encoder.out(last_hidden(encoder, state)).log_softmax(-1)
    return torch.nn.functional.kl_div(new, encoder.out(base).log_softmax(-1), reduction="sum", log_target=True)


def adapt(encoder, parameters, technical, replay, blank, shuffler):
    """Run the recipe's single pass over the cached clips, updating `parameters` in place; returns each step's losses.

    `technical` holds (target ids, block-14 input, row report) and `replay` (block-14 input, base final hidden
    state, row report). Only `parameters` require gradients.
    """
    import torch

    optimizer = torch.optim.AdamW(parameters, lr=PEAK_LR, weight_decay=0.0)
    schedule, progress = plan(len(technical), len(replay), shuffler), []
    for step, (technical_batch, replay_batch) in enumerate(schedule):
        lr = learning_rate(step, len(schedule))
        for group in optimizer.param_groups:
            group["lr"] = lr
        optimizer.zero_grad(set_to_none=True)
        tokens = sum(len(technical[i][0]) for i in technical_batch)
        frames = sum(replay[i][0].shape[1] for i in replay_batch)
        nll_sum = kl_sum = 0.0
        for i in technical_batch:
            ids, state, _ = technical[i]
            nll = ctc_nll(encoder.out(last_hidden(encoder, state)), ids, blank)
            (CTC_WEIGHT / tokens * nll).backward()
            nll_sum += nll.item()
        for i in replay_batch:
            state, base, entry = replay[i]
            kl = replay_kl(encoder, state, base)
            (KL_WEIGHT / frames * kl).backward()
            kl_sum += kl.item()
            entry["draws"] += 1
        norm = torch.nn.utils.clip_grad_norm_(parameters, MAX_GRAD_NORM).item()
        ctc, kl = nll_sum / tokens, kl_sum / frames
        if not all(map(math.isfinite, (ctc, kl, norm))):
            raise Refused(f"step {step + 1} of {len(schedule)}: the loss or its gradient is not finite")
        optimizer.step()
        progress.append({"step": step + 1, "lr": lr, "ctc_per_token": ctc, "kl_per_frame": kl,
                         "objective": CTC_WEIGHT * ctc + KL_WEIGHT * kl, "grad_norm": norm})
        print(f"step {step + 1}/{len(schedule)}: {ctc:.4f} nats/token, KL {kl:.6f} nats/frame, gradient norm "
              f"{norm:.3f}", file=sys.stderr)
    return progress


def losses(encoder, technical, replay, blank, key):
    """CTC nats per technical token and KL nats per replay frame under the current weights, noted per row as `key`."""
    import torch

    nll_sum = kl_sum = 0.0
    with torch.no_grad():
        for ids, state, entry in technical:
            nll = ctc_nll(encoder.out(last_hidden(encoder, state)), ids, blank).item()
            entry[f"{key}_nll_per_token"] = nll / len(ids)
            nll_sum += nll
        for state, base, entry in replay:
            kl = replay_kl(encoder, state, base).item()
            entry[f"{key}_kl_per_frame"] = kl / state.shape[1]
            kl_sum += kl
    result = {"ctc_per_token": nll_sum / sum(len(ids) for ids, _, _ in technical),
              "kl_per_frame": kl_sum / sum(state.shape[1] for state, _, _ in replay)}
    if not all(map(math.isfinite, result.values())):
        raise Refused(f"the {key} loss is not finite")
    return result


def encoded(values):
    """Each of the eight tensors' GGUF type and payload as the pin stores them: Q8_0 weights, F32 biases."""
    from gguf import GGMLQuantizationType
    from gguf.quants import quantize

    kinds, payloads = {"weight": GGMLQuantizationType.Q8_0, "bias": GGMLQuantizationType.F32}, {}
    for source, name in TENSORS.items():
        kind = kinds[name.rpartition(".")[2]]
        payloads[name] = kind, quantize(values[source], kind)
    return payloads


def pinned_tensors(base_gguf, base):
    """The pinned GGUF's tensors by name, once encoding the checkpoint's eight tensors reproduces their bytes."""
    from export import PIN_SHA256
    from gguf import GGUFReader

    if file_sha256(base_gguf) != PIN_SHA256:
        raise Refused(f"{base_gguf} is not the pinned Granite Q8_0 GGUF")
    pinned = {tensor.name: tensor for tensor in GGUFReader(base_gguf).tensors}
    for name, (kind, payload) in encoded(base).items():
        if pinned[name].tensor_type != kind or not np.array_equal(payload, pinned[name].data):
            raise Refused(f"encoding IBM's {name} does not reproduce the pinned tensor")
    return pinned


def write_candidate(base_gguf, out, base, trained):
    """Write `out`, the pin with the eight tensors re-encoded from `trained`; returns their drift and stored values.

    `base` and `trained` map IBM's names to F32 arrays. Nothing is published unless the copy differs from the pin
    only inside those tensors and each stored value is within Q8_0 rounding of its trained value.
    """
    from gguf import GGMLQuantizationType, GGUFReader
    from gguf.quants import dequantize

    if not all(np.isfinite(value).all() for value in trained.values()):
        raise Refused("a trained tensor holds non-finite values")
    pinned, payloads = pinned_tensors(base_gguf, base), encoded(trained)
    part = out.with_name(out.name + ".part")
    with base_gguf.open("rb") as source_file, part.open("xb") as destination:
        shutil.copyfileobj(source_file, destination, length=1 << 20)
    writer = GGUFReader(part, "r+")
    edits = {tensor.name: tensor for tensor in writer.tensors}
    for name, (_, payload) in payloads.items():
        edits[name].data[...] = payload
    writer.data.flush()
    del writer, edits

    source, written = np.memmap(base_gguf, mode="r"), np.memmap(part, mode="r")
    edges = [0, *sorted(x for name in payloads for x in (pinned[name].data_offset,
                                                         pinned[name].data_offset + pinned[name].n_bytes)), len(source)]
    check = {tensor.name: tensor for tensor in GGUFReader(part).tensors}
    exact = len(written) == len(source) and all(
        np.array_equal(source[a:z], written[a:z]) for a, z in zip(edges[::2], edges[1::2], strict=True))
    drift, stored = {}, {}
    for source_name, name in TENSORS.items():
        kind, payload = payloads[name]
        value, delta = trained[source_name], trained[source_name] - base[source_name]
        kept = np.array(dequantize(check[name].data, kind), dtype=np.float32).reshape(value.shape)
        error = np.abs(kept - value).reshape(-1, Q8_0_BLOCK)
        limit = np.zeros((1, 1), dtype=np.float32)  # F32 is stored as is
        if kind == GGMLQuantizationType.Q8_0:  # half a step, plus the F16 rounding of the block's scale
            scale = np.abs(value).reshape(-1, Q8_0_BLOCK).max(axis=1, keepdims=True) / 127
            limit = 1.001 * (scale / 2 + 127 * np.abs(scale.astype(np.float16) - scale))
        exact = exact and np.array_equal(check[name].data, payload) and bool((error <= limit).all())
        stored[source_name] = kept
        drift[name] = {
            "type": kind.name,
            "l2": float(np.linalg.norm(delta)),
            "relative_l2": float(np.linalg.norm(delta) / np.linalg.norm(base[source_name])),
            "max_abs": float(np.abs(delta).max()),
            "exported_l2": float(np.linalg.norm(kept - dequantize(pinned[name].data, kind).reshape(value.shape))),
            "bytes": int(pinned[name].n_bytes),
            "changed_bytes": int((check[name].data.view(np.uint8) != pinned[name].data.view(np.uint8)).sum()),
            "max_abs_requantization_error": float(error.max()),
        }
    if not exact:
        part.unlink()
        raise Refused("the written GGUF is not the pin with exactly the eight trained tensors re-encoded")
    part.replace(out)
    return drift, stored


def run(args):
    import torch
    from safetensors.torch import save_file
    from transformers import AutoProcessor, GraniteSpeech5ForCTC

    threads = {name: os.environ.get(name) for name in ("OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")}
    if set(threads.values()) != {"1"}:
        raise Refused("the recipe runs on one CPU thread: set OMP_NUM_THREADS=1 and VECLIB_MAXIMUM_THREADS=1")
    if args.out.exists() and any(args.out.iterdir()):
        raise Refused(f"{args.out} is not empty")
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(SEED)
    started = time.perf_counter()
    manifests = {path: path.read_bytes() for path in (args.technical, args.replay, *args.held_out)}
    lines = {path: data.decode().splitlines() for path, data in manifests.items()}
    technical_rows, replay_rows, held_out = inputs(
        lines[args.technical], lines[args.replay], [line for path in args.held_out for line in lines[path]])
    verify_checkpoint(DEFAULT_CHECKPOINT)

    processor = AutoProcessor.from_pretrained(DEFAULT_CHECKPOINT, local_files_only=True)
    model = GraniteSpeech5ForCTC.from_pretrained(
        DEFAULT_CHECKPOINT, local_files_only=True, dtype=torch.float32, attn_implementation="eager"
    )
    model.eval().requires_grad_(False)
    encoder, tokenizer, blank = model.encoder, processor.tokenizer, model.config.pad_token_id
    if model.ctc_head.weight is not encoder.out.weight or model.ctc_head.bias is not encoder.out.bias:
        raise Refused("the checkpoint's CTC head is not tied to its self-conditioning projection")
    parameters = {name: model.get_parameter(name) for name in TENSORS}
    base = {name: parameter.detach().clone().numpy() for name, parameter in parameters.items()}
    pinned_tensors(args.base_gguf, base)  # an export that cannot succeed refuses before any audio is read
    special = {blank, *tokenizer.all_special_ids}
    special.update(i for i, token in tokenizer.added_tokens_decoder.items() if token.special)

    def cache(row, entry):
        """The clip's features and block-14 input, or None once `entry` says why its audio is unusable."""
        try:
            samples = read_clip(row)
        except (wave.Error, EOFError, ValueError) as error:
            entry.update(status="skipped", reason=f"audio: {error}")
            return None
        features = processor.feature_extractor(samples, sampling_rate=SAMPLE_RATE, return_tensors="pt")
        return features["input_features"], block14_input(encoder, features["input_features"])

    report, technical, replay, base_nll, split_difference = [], [], [], 0.0, None
    shuffler = random.Random(SEED)
    shuffler.shuffle(replay_rows)
    with torch.no_grad():  # not inference_mode: the cached states feed autograd later
        for row in technical_rows:
            entry = {"id": row["id"], "role": "technical"}
            report.append(entry)
            ids = tokenizer(" ".join(row["reference"].split()), add_special_tokens=False)["input_ids"]
            entry["tokens"] = len(ids)
            if not ids or special.intersection(ids):
                entry.update(status="skipped", reason="reference holds a special token" if ids else "empty reference")
                continue
            if (cached := cache(row, entry)) is None:
                continue
            features, state = cached
            logits = encoder.out(last_hidden(encoder, state))
            if split_difference is None:  # the split graph must be the Hugging Face forward
                split_difference = (logits - model(input_features=features).logits).abs().max().item()
                if not split_difference <= SPLIT_TOLERANCE:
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
            technical.append((ids, state, entry))
            base_nll += nll
        if not technical:
            raise Refused("no technical row has a usable nonempty target")
        steps = math.ceil(len(technical) / TECHNICAL_BATCH)
        for row in replay_rows:
            entry = {"id": row["id"], "role": "replay"}
            report.append(entry)
            if len(replay) == REPLAY_BATCH * steps:
                entry["status"] = "unused"
            elif (cached := cache(row, entry)) is not None:
                entry.update(status="replayed", frames=cached[1].shape[1], draws=0)
                replay.append((cached[1], last_hidden(encoder, cached[1]), entry))
    if not replay:
        raise Refused("no replay row decodes")
    cached_at = time.perf_counter()
    print(f"cached {len(technical)} of {len(technical_rows)} technical and {len(replay)} of {len(replay_rows)} "
          f"replay clips in {cached_at - started:.0f}s", file=sys.stderr)

    for parameter in parameters.values():
        parameter.requires_grad_(True)
    progress = adapt(encoder, list(parameters.values()), technical, replay, blank, shuffler)
    for parameter in parameters.values():
        parameter.requires_grad_(False)
    trained_at = time.perf_counter()

    # Commit the weights before the final scoring. Only record.json marks a complete run.
    args.out.mkdir(parents=True, exist_ok=True)
    weights, candidate = args.out / WEIGHTS, args.out / CANDIDATE
    save_file({name: parameter.detach() for name, parameter in parameters.items()}, weights,
              metadata={"ibm_repo": IBM_REPO, "ibm_revision": IBM_REVISION})
    final = losses(encoder, technical, replay, blank, "final")
    drift, stored = write_candidate(
        args.base_gguf, candidate, base, {name: parameter.numpy() for name, parameter in parameters.items()})
    with torch.no_grad():  # score the values the native decoder will read for these tensors
        for name, parameter in parameters.items():
            parameter.copy_(torch.from_numpy(stored[name]))
    exported = losses(encoder, technical, replay, blank, "exported")
    (args.out / "rows.jsonl").write_text("".join(json.dumps(entry) + "\n" for entry in report))

    def pin(path, data=None):
        return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest() if data else file_sha256(path)}

    def skipped(role):
        return dict(Counter(entry["reason"].split(":")[0] for entry in report
                            if entry["role"] == role and entry["status"] == "skipped"))

    summary = {
        "research_only": True,
        "command": sys.argv,
        "base_gguf": pin(args.base_gguf),
        "candidate_gguf": {**pin(candidate), "bytes": candidate.stat().st_size},
        "weights": pin(weights),
        "manifests": {"technical": pin(args.technical, manifests[args.technical]),
                      "replay": pin(args.replay, manifests[args.replay]),
                      "held_out": [pin(path, manifests[path]) for path in args.held_out]},
        "rows": {"held_out": held_out,
                 "technical": {"train": len(technical_rows), "trained": len(technical),
                               "skipped": skipped("technical")},
                 "replay": {"train": len(replay_rows), "replayed": len(replay), "draws": REPLAY_BATCH * steps,
                            "unused": sum(entry["status"] == "unused" for entry in report),
                            "skipped": skipped("replay")}},
        "checkpoint": {"repo": IBM_REPO, "revision": IBM_REVISION, "sha256": CHECKPOINT_SHA256},
        "script_sha256": file_sha256(__file__),
        "environment": {"python": platform.python_version(), "platform": platform.platform(), "threads": 1, **threads,
                        **{name: version(name) for name in ("torch", "transformers", "numpy", "gguf", "safetensors")}},
        "settings": {"trained": list(TENSORS), "frozen": "everything else, including the tied CTC head",
                     "cached": "the state entering block 14, after the original self-conditioning",
                     "objective": "ctc_weight * CTC NLL per technical token + kl_weight * KL(base || new) per "
                                  "replay frame",
                     "ctc_weight": CTC_WEIGHT, "kl_weight": KL_WEIGHT, "passes": 1,
                     "technical_batch": TECHNICAL_BATCH, "replay_batch": REPLAY_BATCH, "seed": SEED,
                     "optimizer": "adamw", "weight_decay": 0.0, "peak_lr": PEAK_LR, "schedule": "linear",
                     "warmup_steps": max(1, round(WARMUP * steps)), "steps": steps,
                     "max_grad_norm": MAX_GRAD_NORM},
        "split_forward_max_abs_difference": split_difference,
        "cache_bytes": sum(state.nbytes for _, state, _ in technical)
                       + sum(state.nbytes + hidden.nbytes for state, hidden, _ in replay),
        "loss": {"base": {"ctc_per_token": base_nll / sum(len(ids) for ids, _, _ in technical), "kl_per_frame": 0.0},
                 "final": final, "exported": exported},
        "steps": progress,
        "drift": drift,
        "seconds": {"cache": cached_at - started, "train": trained_at - cached_at,
                    "total": time.perf_counter() - started},
    }
    (args.out / "record.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {candidate} and {args.out / 'record.json'}", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--technical", type=Path, required=True, help="technical training manifest (CTC)")
    parser.add_argument("--replay", type=Path, required=True, help="general replay training manifest (KL to base)")
    parser.add_argument("--held-out", type=Path, nargs="+", required=True, help="every held-out manifest")
    parser.add_argument("--base-gguf", type=Path, required=True, help="the pinned Granite Q8_0 GGUF")
    parser.add_argument("--out", type=Path, required=True, help="run directory; must be new or empty")
    args = parser.parse_args(argv)
    try:
        run(args)
    except Refused as error:
        print(f"upper.py: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
