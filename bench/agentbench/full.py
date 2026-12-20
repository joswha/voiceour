#!/usr/bin/env python3
"""Train any upper range of Granite Speech 5.0 TurboCTC's encoder blocks; write GGUFs that differ only where trained.

    $ENV python bench/agentbench/full.py map [--base-gguf PINNED.gguf] [--table TABLE.jsonl]
    $ENV python bench/agentbench/full.py train --technical FILE... --replay FILE --held-out FILE... --blocks K-15
        --epochs N --lr X --batch B --device cpu|mps|cuda --out NEW_DIR [--head | --head-rows MAP.json
        [--head-rows-bias -6] [--head-rows-late]] [--self-conditioning] [--replay-batch 2] [--kl-weight 0.2]
        [--replay-temperature 1] [--warmup 0.1] [--weight-decay 0] [--max-grad-norm 1] [--seed 20261218]
        [--threads 4] [--no-bucket] [--max-frames N] [--half-cache] [--cache-dir DIR [--on-disk]] [--progress 50]
        [--word-risk N] [--initial-run DIR] [--resume]
    $ENV python bench/agentbench/full.py mean --runs DIR DIR... --out NEW_DIR
    $ENV python bench/agentbench/full.py export --run DIR --base-gguf PINNED.gguf
    $ENV python bench/agentbench/full.py switched --run DIR --base-gguf PINNED.gguf
    $ENV python bench/agentbench/full.py decode --manifest FILE --output OUT.jsonl (--run DIR | --stock)
        [--device cpu|mps|cuda] [--batch 8] [--threads 4] [--half] [--lattice NEW_DIR [--top 24]]

$ENV is `train.py`'s, from the repository root, after `train.py fetch`. PINNED.gguf is the README's pinned Q8_0 file
and is only read; `map` defaults to the app cache's copy.

`map` is the proof behind the other two. It regenerates every tensor of the pin from IBM's checkpoint and compares
bytes: a GGUF tensor is its one checkpoint tensor cast to F32, or for `attn.kv.weight` the rows of `k_proj` over
those of `v_proj`; the GGUF dimensions are the shape reversed over the same row-major bytes, never a transpose;
every checkpoint matrix is Q8_0 (32 weights and one F16 scale per block along a row) and every other tensor F32. The
two `frontend.*` tensors have no checkpoint tensor: the published conversion computes them in float64 from the
processor's settings, and so does `map`. The checkpoint's `num_batches_tracked` counters have no GGUF tensor. It
prints the counts as JSON, writes one row per GGUF tensor to TABLE.jsonl and exits 1 unless every tensor is exact
and on that type rule.

`train` takes rows as `upper.py` does: `train` rows of the technical and replay manifests train, every other row
and every held-out manifest row is held out and read only for `id`, `split` and `audio_sha256`, and a train clip
whose audio is held out or sits in both roles refuses. Clips and CTC targets are `train.py`'s. The model stays in
eval mode, so batch-norm statistics never move, and frozen except every parameter of blocks K-15 (0-based), with
`--head` the tied CTC projection `encoder.out` and with `--self-conditioning` the bypass `encoder.out_mid`. Both act
between blocks 7 and 8, so training either caches no later than block 8's input.

`--head-rows MAP.json` trains single rows of that projection instead of all of it. IBM's training never moved some
3,300 of its 16,384 rows, among them every capital letter that continues a word but `C`: whatever the upper blocks
learn, the model cannot write `API`. MAP is an object from such a token to the token it starts from, both as the
vocabulary spells them; `head_rows.json` maps those 25 capitals to their lowercase letters and `▁Q` to `▁que`. After
the start-up checks, which see the untouched model, each target takes its source's row of `encoder.out.weight`, its
column of `encoder.out_mid.weight` and its entry of `encoder.out.bias` plus `--head-rows-bias`, -6 unless given. A
target so starts with exp(-6) of its source's probability. With an equal bias it would take half, in the final
posterior and in the one the self-conditioning reads, and move the base on every frame where a source has mass. The
record holds what the edit still moves: the replay KL per frame after it and before any step. Then the blocks train
and, of the projection, only the targets' rows and bias entries: every other row's gradient is set to zero, and the
run refuses unless those rows, and the bypass outside the copied columns, end with IBM's bytes. The replay's base
posterior stays the untouched projection's. The option excludes `--head`, `--self-conditioning` and weight decay,
which would move every row.

The projection also feeds the self-conditioning, so a head-rows run is `exact` by default: the cached block is 8 at
the latest, as with `--head`, and the rows learn from both uses. `--head-rows-late`, for K above 8, is the `late`
mode: the cache stays at block K, where a run without head rows has it and can share it on disk, and a step runs
blocks K-15 instead of 8-15. It is an approximation. The rows learn from the final projection alone, and the
self-conditioning is held as the untouched model's while training, although the trained rows and the copied columns
act there once the run is decoded or exported. A late run's losses, the KL after the edit included, are that
approximation's. The record's `head_rows.mode` names the mode.

Each clip's input to the first block a trained tensor can reach is cached once, in RAM, from an unpadded single-clip
forward. From block 2 on the cache takes 184 MB per hour of audio, or 92 MB with `--half-cache`, which holds it as F16
and widens it on use; a replay clip also keeps the base's final hidden state, 184 MB per hour more. `--cache-dir`
keeps both on disk for later runs, one file per clip under a folder for the block, type, device, IBM's files and
this code's version of the computation. An entry is used only if it was written under that key and this clip's
audio digest and holds the frame counts the clip's length implies and the bytes whose digest it recorded; anything
else is computed again and written whole. Every clip's audio is still checked against its manifest row. `--on-disk`
leaves the cached tensors in those files and reads a clip's at each use, so a run's memory no longer grows with its
hours of audio: the start-up pass verifies every entry once, and a later read refuses an entry that is gone or holds
another shape or type.

A step forwards a zero-padded batch of `--batch` technical clips and then one of `--replay-batch` replay clips, each
with a mask of real frames: Hugging Face's blocks keep padded frames out of every real frame's attention and
convolution, CTC reads each clip's real frames only and KL sums over them. No batch's log-probabilities outlive its
backward pass. Every start recomputes up to eight technical clips, spread over the lengths, from their audio: their
logits through the cached split must equal the Hugging Face forward's, their cached block inputs the recomputed
ones, and their losses alone the losses of all of them padded into one batch. Every replay clip's cached block input
must also give back its cached base posterior in training's batches. The base loss of every technical clip comes
from those batches too. The objective is (1 - kl_weight) x CTC negative log-likelihood per technical target token +
kl_weight x KL(base || new) per replay frame, base being the checkpoint's posterior on that clip. A
`--replay-temperature` below 1 divides the base's logits by it in that term, so training holds the base's choice in
each frame with a margin; the start-up check and every reported KL keep the untouched posterior. CTC runs over the
whole vocabulary, on the CPU unless the device is CUDA: MPS has no CTC kernel. AdamW, linear warmup then linear
decay, gradient norm clipping. A non-finite loss or gradient refuses.

With `--word-risk N` also give uv `--with rapidfuzz==3.14.5 --with whisper-normalizer==0.1.12`.
Add N times the expected number of normalized word edits over a pair of full CTC sequences to the technical
loss before dividing by target tokens. The pair is the training target and the current greedy prediction, not
the best path of a prior epoch. Score both by summing alignments of the same unpadded frames. The prediction
and edit count are fixed in the backward pass; both sequence masses receive gradients. A temperature of 2
keeps close alternatives in competition. This two-sequence approximation is not a full lattice expectation.
The plain CTC and KL diagnostics keep their meanings.

`--initial-run DIR` starts a new optimizer from a completed upper-block run or mean over the identical
blocks. The checkpoint, cache tests, replay teacher, reported base loss and drift reference remain stock.
Install the verified tensors only after these inputs are fixed, before comparing gradients. A resumed
optimizer must have the same starting weights. Keep the parent run's training exclusions with the new ones.

Off the CPU, `train` first holds the device's gradient to the CPU's by its own step, without taking it: for each of
the run's first CHECK_STEPS batches, the gradient the step accumulates, from the encoder where it is and from a copy
on the CPU. Below a cosine of GRADIENT_TOLERANCE in any of them it refuses and names the tensor that differs most;
the record tells every cosine and norm. The check exists because PyTorch 2.11.0's Metal layer norm gives wrong
weight and bias gradients when its input needs no gradient, as a cached block input does not: `posteriors` asks for
that gradient on Metal, and with it Metal and CUDA both give the CPU's gradient.

A replay row may name a `teacher`: an object with the `audio_path`, `audio_bytes` and `audio_sha256` of another
clip. Such a row is a changed copy of that clip, as `augment.py --replay` writes them: the row's own audio gives the
block input, and the base's posterior on the teacher's audio is what the new model is held to. So the model learns
to read a noisy, band-limited or coded recording as the base reads the clean one, from speech that needs no label.
The two clips must give the same number of frames, and a teacher whose audio is held out refuses. A taught clip is
away from its teacher's posterior before any step, so the start-up check of the replay cache reads the plain clips
only; the record counts the taught clips and gives their KL before training as `taught_kl_per_frame`.

On MPS, `train` and `decode` hold memory in three ways. They cap the Metal allocator at 0.3 of the memory macOS
recommends for it, with a soft limit at 0.2, unless PYTORCH_MPS_HIGH_WATERMARK_RATIO or PYTORCH_MPS_LOW_WATERMARK_RATIO
is set. They free its idle buffers after every clip and batch. And they pad every clip and batch behind its mask to a
multiple of FRAME_STEP final frames: the backend compiles and keeps a graph for every tensor shape, 8 MB a length
for four blocks and outside every limit, and clips come in thousands of lengths. Unrounded, one decode of 4,000
clips took over 100 GB and stopped the machine. The start-up recheck alone runs its few clips unpadded.

On CUDA none of the three applies: the allocator keeps no graph per shape, so a batch is padded to its longest clip
only, as on the CPU. CTC runs on the card, and the start-up recheck holds it to the CPU's value clip by clip. A
device's disk cache is its own, and a run's record names the CUDA version and the card.

Batches are cut once from each kind's clips sorted by cached frame count, so a batch pads little. `--max-frames N`
also closes a batch before its clips times its longest clip's frames would pass N, so long clips ride in smaller
batches: a batch's memory grows with that product, and its attention with the square of its length. An epoch shuffles
the order of the technical batches by seed and epoch; the replay batches are taken in turn, across epochs, in an
order reshuffled each time they run out. `--no-bucket` instead reshuffles the technical clips themselves each epoch
and takes the replay clips in their one shuffled order. Either way replay clips beyond the schedule's need are never
decoded. `state.pt` holds the tensors, optimizer and losses after every epoch until the run completes; `--resume`
recomputes the caches and continues from it under the same settings and inputs. On the CPU the algorithms are
deterministic.

NEW_DIR, new or empty unless resumed, receives `weights.safetensors` (the trained F32 tensors under IBM's names, and
a head-rows run's copied bypass), `rows.jsonl` (each train row's status and losses) and, last, `record.json`: inputs,
digests, settings, losses per epoch, drift per tensor and the loss with every trained matrix rounded as Q8_0 stores
it. A head-rows run's record also holds the map, how often each target occurs in the technical targets and how far
its row ended from its source's. Only `record.json` marks a complete run.

`export` writes DIR/candidate.gguf, a byte copy of the pin in which exactly the tensors whose encoding changed are
rewritten in place, and DIR/export.json. It refuses unless encoding IBM's own values of those tensors reproduces the
pin, and unless the file read back holds each new encoding and the pin's bytes everywhere else. Unchanged weights
give the pin byte for byte. For a head-rows run it also proves, from the file read back, that every projection row
and bias entry outside the map holds the pin's bytes. The bypass is Q8_0 along rows of one value per token, 32 tokens
to a scale, so a copied column can move the stored values of the other columns in its block: export.json counts the
blocks changed and gives the largest such move.

`switched` writes DIR/switched.gguf and DIR/switched.json from an exported run, for an engine that holds two upper
halves: every key and tensor of the pin as it is, then the key `stt.granite5_ctc.alternate.first_block` and, under
`alt.` before its name, a second copy of each tensor that training changed, as DIR/candidate.gguf encodes it. It
refuses unless those are the 30 trained tensors of every block from the first changed one to the last, and unless the
file read back holds the pin's keys and tensors and the candidate's copies.

`mean` writes NEW_DIR as a run whose trained tensors are the mean of several complete runs' tensors: runs of the
same blocks from IBM's checkpoint, whatever their data, seed or host. Its record names each run's record and weights
by digest, and `export` and `decode` take the folder as any run's. Two runs of one recipe differ on the `dev`
recordings by a tenth of a point of WER; their mean scored between them there and below both on general speech. A
run that trained head rows has no mean here.

`decode` writes `{"id", "text"}` for every manifest row, in the manifest's order: the greedy CTC path of the stock
checkpoint, or of a run's `weights.safetensors` over it, from padded batches of clips of similar length under the same
masking. Each clip must have the manifest's size and digest. The text is the native sidecar's detokenization of the
collapsed path. The model is the F32 Hugging Face one with its own frontend, not the Q8_0 native decoder: measure an
exported GGUF with `native.py --model`. `--half` runs the model in F16: its logits move by a few hundredths, more
than the closest calls between two tokens, so its text can differ from F32's. `--lattice NEW_DIR` also writes each
row's NEW_DIR/ID.npz for `beam.py`: `ids`, the `--top` most probable tokens of every frame, the most probable first,
as uint16, and `logp`, their natural-log probabilities, as float16. Research only: never ship or cache any result.
"""
import argparse
import copy
import hashlib
import json
import math
import os
import platform
import random
import re
import shutil
import sys
import time
import wave
from collections import Counter
from functools import cache
from importlib.metadata import version
from itertools import chain, groupby
from pathlib import Path

import numpy as np
from train import (
    CHECKPOINT_SHA256,
    DEFAULT_CHECKPOINT,
    HEAD_BIAS,
    HEAD_WEIGHT,
    IBM_REPO,
    IBM_REVISION,
    SAMPLE_RATE,
    TRAIN_FIELDS,
    Refused,
    ctc_min_frames,
    ctc_nll,
    file_sha256,
    positive,
    read_clip,
    self_conditioning_depth,
    verify_checkpoint,
)
from upper import SPLIT_TOLERANCE, inputs

DEFAULT_GGUF = (Path.home() / "Library/Caches/Voiceour/granite-speech-5.0-470m-turboctc-q8_0"
                / "granite-speech-5.0-470m-turboctc-Q8_0.gguf")
BLOCKS = 16
BLOCK_MODULES = {  # the GGUF's module under enc.blocks.N -> IBM's under encoder.layers.N
    "norm_ff1": "norm_feed_forward1", "ff1.linear1": "feed_forward1.linear1", "ff1.linear2": "feed_forward1.linear2",
    "norm_attn": "norm_self_att", "attn.q": "self_attn.q_proj", "attn.out": "self_attn.o_proj",
    "attn.rel_pos_emb": "self_attn.rel_pos_emb", "norm_conv": "norm_conv", "conv.pointwise1": "conv.pointwise_lin1",
    "conv.depthwise": "conv.depthwise_conv", "conv.bn": "conv.norm", "conv.pointwise2": "conv.pointwise_lin2",
    "norm_ff2": "norm_feed_forward2", "ff2.linear1": "feed_forward2.linear1", "ff2.linear2": "feed_forward2.linear2",
    "norm_out": "norm_out",
}
TOP_MODULES = {"enc.input_linear": "encoder.input_linear", "enc.ctc_proj": "encoder.out",
               "enc.ctc_bypass": "encoder.out_mid"}
BYPASS = "encoder.out_mid.weight"  # one column per token; HEAD_WEIGHT and HEAD_BIAS are the tied projection
# Nats per token or frame allowed between padded batches and unpadded clips of the untouched model. A leaked padded
# frame costs far more; four CPU threads differ by under 1e-6, and MPS is unmeasured.
BATCH_TOLERANCE = 1e-3
COMPARE_BYTES = 1 << 26
PROGRESS_STEPS, PROGRESS_CLIPS = 50, 500  # between progress lines while training and while caching
DEVICES = ("cpu", "mps", "cuda")
METAL_SHARES = (0.2, 0.3)  # the Metal allocator's soft and hard limits, of the memory macOS recommends for it
FRAME_STEP = 16  # final-rate frames to whose multiple a clip or batch is padded on MPS
HEAD_ROWS_BIAS = -6.0  # a head-rows target's bias starts this far under its source's: exp(-6) of its probability
CHECK_CLIPS = 8  # technical clips recomputed from their audio at every start
CACHE_VERSION = 1  # of how cached tensors are computed: a change here leaves every older disk entry unread
CACHE_TOLERANCE = 1e-2  # largest relative difference allowed between a cached block input and its recomputation
GRADIENT_TOLERANCE = 0.9999  # the least cosine between a device's gradient and the CPU's that a run trains with
CHECK_STEPS = 3  # batches whose accumulated gradient is compared with the CPU's before a run off the CPU
AUDIO_FIELDS = {key: kind for key, kind in TRAIN_FIELDS.items() if key != "reference"}
WEIGHTS, STATE, RECORD, CANDIDATE = "weights.safetensors", "state.pt", "record.json", "candidate.gguf"
LAYERS_KEY = "stt.granite5_ctc.encoder.n_layers"
FIRST_ALTERNATE_KEY = "stt.granite5_ctc.alternate.first_block"  # the first encoder block that has an alternate
ALTERNATE = "alt."  # before a tensor's name: the second copy of it that a switched file holds
ALTERNATE_TENSORS = (  # of enc.blocks.N: every tensor but conv.bn.running_mean and conv.bn.running_var
    "norm_ff1.weight norm_ff1.bias ff1.linear1.weight ff1.linear1.bias ff1.linear2.weight ff1.linear2.bias "
    "norm_attn.weight norm_attn.bias attn.q.weight attn.kv.weight attn.out.weight attn.out.bias "
    "attn.rel_pos_emb.weight norm_conv.weight norm_conv.bias conv.pointwise1.weight conv.pointwise1.bias "
    "conv.depthwise.weight conv.bn.weight conv.bn.bias conv.pointwise2.weight conv.pointwise2.bias "
    "norm_ff2.weight norm_ff2.bias ff2.linear1.weight ff2.linear1.bias ff2.linear2.weight ff2.linear2.bias "
    "norm_out.weight norm_out.bias").split()


def sources(name):
    """IBM's tensors behind GGUF tensor `name`, in the order their rows are stacked; none for the frontend's two."""
    if name.startswith("enc.blocks."):
        block, rest = name.removeprefix("enc.blocks.").split(".", 1)
        if rest == "attn.kv.weight":
            return [f"encoder.layers.{block}.self_attn.{projection}_proj.weight" for projection in "kv"]
        module, _, leaf = rest.rpartition(".")
        return [f"encoder.layers.{block}.{BLOCK_MODULES[module]}.{leaf}"]
    module, _, leaf = name.rpartition(".")
    return [f"{TOP_MODULES[module]}.{leaf}"] if module in TOP_MODULES else []


def frontend_tensors(settings):
    """The GGUF's mel filterbank and STFT window from the feature extractor's settings.

    They follow the published conversion: torchaudio's HTK filterbank without normalization, as (mels, bins), and
    its periodic Hann window, evaluated in float64 and rounded once to F32, with negative zeros made positive.
    """
    rate, n_fft, mels, length = (settings[key] for key in ("sampling_rate", "n_fft", "num_mel_bins", "win_length"))
    bins = np.linspace(0.0, float(rate // 2), n_fft // 2 + 1)
    edges = 700.0 * (10.0 ** (np.linspace(0.0, 2595.0 * np.log10(1.0 + rate / 2 / 700.0), mels + 2) / 2595.0) - 1.0)
    edges[0], edges[-1] = 0.0, rate / 2
    slopes, widths = edges[np.newaxis, :] - bins[:, np.newaxis], np.diff(edges)
    bank = np.maximum(0.0, np.minimum(-slopes[:, :-2] / widths[:-1], slopes[:, 2:] / widths[1:]))
    window = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(length, dtype=np.float64) / length)
    return {"frontend.mel_filterbank": np.ascontiguousarray(bank.T).astype(np.float32) + np.float32(0.0),
            "frontend.window": window.astype(np.float32) + np.float32(0.0)}


def same_bytes(a, b):
    """Whether two contiguous arrays hold the same bytes, compared in bounded pieces."""
    a, b = a.reshape(-1).view(np.uint8), b.reshape(-1).view(np.uint8)
    return len(a) == len(b) and all(
        np.array_equal(a[start : start + COMPARE_BYTES], b[start : start + COMPARE_BYTES])
        for start in range(0, len(a), COMPARE_BYTES))


def field_bytes(field):
    """A GGUF key/value as its file stores it: the key, the value's type and the value."""
    return b"".join(part.tobytes() for part in field.parts)


def stored(value):
    """`value` as a decoder reads it from the Q8_0 file: matrices rounded to Q8_0, anything else kept."""
    from gguf import GGMLQuantizationType
    from gguf.quants import dequantize, quantize

    if value.ndim != 2:
        return value
    return dequantize(quantize(value, GGMLQuantizationType.Q8_0), GGMLQuantizationType.Q8_0)


def proof(base_gguf, checkpoint):
    """One row per tensor of `base_gguf`, saying whether `checkpoint` regenerates its bytes, and IBM's unread names."""
    from gguf import GGMLQuantizationType, GGUFReader
    from gguf.quants import quantize
    from safetensors import safe_open

    frontend = frontend_tensors(json.loads((checkpoint / "processor_config.json").read_text())["feature_extractor"])
    rows = []
    with safe_open(checkpoint / "model.safetensors", framework="pt") as tensors:
        unread = set(tensors.keys())
        for tensor in GGUFReader(base_gguf).tensors:
            names = sources(tensor.name)
            unread.difference_update(names)
            parts = [tensors.get_tensor(name).float().numpy() for name in names]
            steps = ["computed in float64 from processor_config.json, rounded once to F32"]
            value = frontend.get(tensor.name)
            if parts:
                value = parts[0] if len(parts) == 1 else np.concatenate(parts)
                steps = ["rows of k_proj over rows of v_proj"] * (len(parts) > 1) + ["cast to F32"]
            steps.append("GGUF dimensions are the shape reversed over the same row-major bytes")
            if tensor.tensor_type == GGMLQuantizationType.Q8_0:
                steps.append("Q8_0 in blocks of 32 along each row")
            rows.append({
                "gguf": tensor.name,
                "type": tensor.tensor_type.name,
                "dimensions": [int(n) for n in tensor.shape],
                "sources": names,
                "source_dtypes": sorted({tensors.get_slice(name).get_dtype() for name in names}),
                "transform": "; ".join(steps),
                "bytes": int(tensor.n_bytes),
                "exact": value is not None and value.shape[::-1] == tuple(tensor.shape)
                         and same_bytes(quantize(value, tensor.tensor_type), tensor.data),
                "matrix_from_checkpoint": bool(parts) and value.ndim == 2,
            })
    return rows, sorted(unread)


def prove(args):
    from export import PIN_SHA256

    if file_sha256(args.base_gguf) != PIN_SHA256:
        raise Refused(f"{args.base_gguf} is not the pinned Granite Q8_0 GGUF")
    verify_checkpoint(DEFAULT_CHECKPOINT)
    rows, unread = proof(args.base_gguf, DEFAULT_CHECKPOINT)
    if args.table:
        args.table.parent.mkdir(parents=True, exist_ok=True)
        args.table.write_text("".join(json.dumps(row) + "\n" for row in rows))
    exact = [row for row in rows if row["exact"]]

    def origin(row):
        return ("processor settings", "one checkpoint tensor", "k_proj and v_proj rows")[len(row["sources"])]

    summary = {
        "base_gguf": {"path": str(args.base_gguf), "sha256": PIN_SHA256},
        "checkpoint": {"repo": IBM_REPO, "revision": IBM_REVISION},
        "gguf_tensors": len(rows),
        "regenerated_exactly": dict(Counter(row["type"] for row in exact)),
        "regenerated_exactly_by_origin": dict(Counter(f"{origin(row)}, {row['type']}" for row in exact)),
        "regenerated_exactly_by_source_dtype": dict(Counter(
            f"{'+'.join(row['source_dtypes']) or 'none'} to {row['type']}" for row in exact)),
        "not_regenerated": [row["gguf"] for row in rows if not row["exact"]],
        "tensors_off_the_type_rule": [
            row["gguf"] for row in rows if (row["type"] == "Q8_0") != row["matrix_from_checkpoint"]],
        "checkpoint_tensors_read": sum(len(row["sources"]) for row in rows),
        "checkpoint_tensors_without_gguf_tensor": unread,
    }
    print(json.dumps(summary, indent=2))
    return not (summary["not_regenerated"] or summary["tensors_off_the_type_rule"])


def payloads(tensors, weights):
    """The base file's encodings, by GGUF name, of the tensors that `weights` changes; `tensors` are the base's.

    `weights` maps IBM's names to arrays. A tensor whose encoding is the base's bytes is not changed. Refuses a name
    no GGUF tensor reads, a fused tensor without all its sources, a shape other than the base's and non-finite values.
    """
    from gguf.quants import quantize

    read = {name for tensor in tensors for name in sources(tensor.name)}
    if unread := sorted(set(weights) - read):
        raise Refused(f"no GGUF tensor reads {unread[0]}")
    changed = {}
    for tensor in tensors:
        names = sources(tensor.name)
        if not any(name in weights for name in names):
            continue
        if missing := [name for name in names if name not in weights]:
            raise Refused(f"{tensor.name} also needs {missing[0]}")
        parts = [np.ascontiguousarray(weights[name], dtype=np.float32) for name in names]
        value = parts[0] if len(parts) == 1 else np.concatenate(parts)
        if value.shape[::-1] != tuple(tensor.shape):
            raise Refused(f"{tensor.name} needs shape {tuple(int(n) for n in tensor.shape)[::-1]}, not {value.shape}")
        if not np.isfinite(value).all():
            raise Refused(f"{tensor.name} would hold non-finite values")
        payload = quantize(value, tensor.tensor_type)
        if not same_bytes(payload, tensor.data):
            changed[tensor.name] = payload
    return changed


def export(base_gguf, weights, out):
    """Write `out`: a byte copy of `base_gguf` in which each tensor that `weights` changes is re-encoded in place.

    `weights` maps IBM's names to arrays, as `payloads` takes them. Returns each changed tensor's type, size and
    changed bytes; unchanged weights give a byte copy. Nothing is published unless the file read back holds each
    changed tensor's encoding and the base's bytes everywhere else.
    """
    from gguf import GGUFReader

    base = {tensor.name: tensor for tensor in GGUFReader(base_gguf).tensors}
    changed = payloads(base.values(), weights)
    part = out.with_name(out.name + ".part")
    with base_gguf.open("rb") as source, part.open("xb") as destination:
        shutil.copyfileobj(source, destination, length=1 << 20)
    writer = GGUFReader(part, "r+")
    for tensor in writer.tensors:
        if tensor.name in changed:
            tensor.data[...] = changed[tensor.name]
    writer.data.flush()
    del writer, tensor

    written = {tensor.name: tensor for tensor in GGUFReader(part).tensors}
    stock, copied = np.memmap(base_gguf, mode="r"), np.memmap(part, mode="r")
    edges = [0, *sorted(edge for name in changed
                        for edge in (base[name].data_offset, base[name].data_offset + base[name].n_bytes)), len(stock)]
    if not (len(copied) == len(stock)
            and all(same_bytes(stock[a:z], copied[a:z]) for a, z in zip(edges[::2], edges[1::2], strict=True))
            and all(same_bytes(written[name].data, payload) for name, payload in changed.items())):
        part.unlink()
        raise Refused("the written GGUF is not the base with exactly the changed tensors re-encoded")
    part.replace(out)
    return {name: {"type": base[name].tensor_type.name, "bytes": int(base[name].n_bytes),
                   "changed_bytes": int((written[name].data.view(np.uint8) != base[name].data.view(np.uint8)).sum())}
            for name in changed}


def switched(base_gguf, candidate_gguf, changed, out):
    """Write `out`: every key and tensor of `base_gguf`, then `candidate_gguf`'s copy of each tensor `changed` names.

    A copy is named `alt.` and the tensor's name, and the copies follow the base's tensors in the base's order; one
    more key holds the first block that has them. Refuses unless `changed` is exactly ALTERNATE_TENSORS of every
    block from its least to the base's last, and unless the candidate holds each in the base's shape. Returns the
    first block and the counts. Nothing is published unless the file read back holds the base's keys and tensors and
    the candidate's copies.
    """
    from gguf import GGUFReader, GGUFValueType, GGUFWriter, Keys

    pinned, trained = GGUFReader(base_gguf), {tensor.name: tensor for tensor in GGUFReader(candidate_gguf).tensors}
    base = {tensor.name: tensor for tensor in pinned.tensors}
    last = pinned.fields[LAYERS_KEY].contents() - 1
    blocks = {f"enc.blocks.{block}.{leaf}": block for block in range(last + 1) for leaf in ALTERNATE_TENSORS}
    if not changed:
        raise Refused(f"{candidate_gguf} changed no tensor")
    if stray := [name for name in changed if name not in blocks]:
        raise Refused(f"{stray[0]} changed, and no block's alternate holds it")
    first = min(blocks[name] for name in changed)
    if missing := [name for name, block in blocks.items() if block >= first and name not in changed]:
        raise Refused(f"an alternate of blocks {first}-{last} needs {missing[0]}, which did not change")
    for name in changed:
        if name not in trained:
            raise Refused(f"{candidate_gguf} lacks {name}")
        if not np.array_equal(trained[name].shape, base[name].shape):
            raise Refused(f"{name} has shape {trained[name].shape.tolist()} in {candidate_gguf}, not the base's "
                          f"{base[name].shape.tolist()}")
    alternates = [trained[tensor.name] for tensor in pinned.tensors if tensor.name in changed]
    tensors = [*((tensor.name, tensor) for tensor in pinned.tensors),
               *((ALTERNATE + tensor.name, tensor) for tensor in alternates)]
    keys = [name for name in pinned.fields if not name.startswith("GGUF.")]  # the rest are the reader's own

    part = out.with_name(out.name + ".part")
    writer = GGUFWriter(part, pinned.fields[Keys.General.ARCHITECTURE].contents())  # which writes that key itself
    for field in (pinned.fields[name] for name in keys):
        kind = field.types[0]
        if field.name == Keys.General.ALIGNMENT:
            writer.add_custom_alignment(field.contents())  # the writer pads every tensor to it
        elif field.name != Keys.General.ARCHITECTURE:
            writer.add_key_value(field.name, field.contents(), kind,
                                 field.types[-1] if kind == GGUFValueType.ARRAY else None)
    writer.add_uint32(FIRST_ALTERNATE_KEY, first)
    for name, tensor in tensors:
        writer.add_tensor_info(name, tensor.data.shape, tensor.data.dtype, tensor.data.nbytes, tensor.tensor_type)
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_ti_data_to_file()
    for _, tensor in tensors:
        writer.write_tensor_data(tensor.data)
    writer.close()

    written = GGUFReader(part)
    if not ([name for name in written.fields if not name.startswith("GGUF.")] == [*keys, FIRST_ALTERNATE_KEY]
            and all(field_bytes(written.fields[name]) == field_bytes(pinned.fields[name]) for name in keys)
            and written.fields[FIRST_ALTERNATE_KEY].types == [GGUFValueType.UINT32]
            and written.fields[FIRST_ALTERNATE_KEY].contents() == first
            and [tensor.name for tensor in written.tensors] == [name for name, _ in tensors]
            and all(found.tensor_type == tensor.tensor_type and np.array_equal(found.shape, tensor.shape)
                    and same_bytes(found.data, tensor.data)
                    for found, (_, tensor) in zip(written.tensors, tensors, strict=True))):
        part.unlink()
        raise Refused("the written GGUF is not the base followed by the candidate's changed tensors")
    part.replace(out)
    return {"first_block": first, "pinned_tensors": len(pinned.tensors), "alternate_tensors": len(alternates),
            "alternate_bytes": sum(int(tensor.n_bytes) for tensor in alternates)}


def projection_proof(pinned, written, targets):
    """What a head-rows export did to the projection's three tensors; both arguments hold a GGUF's tensors by name.

    The projection's rows and bias entries are stored one by one, so those outside `targets` must hold the pin's
    bytes. The bypass is Q8_0 along rows of one value per token: a block of neighbouring tokens shares a scale, so a
    copied column can move the stored values of the others in its block, and of no column elsewhere.
    """
    from gguf.constants import GGML_QUANT_SIZES
    from gguf.quants import dequantize

    weight, bias, bypass = ([tensors[name] for tensors in (pinned, written)]
                            for name in ("enc.ctc_proj.weight", "enc.ctc_proj.bias", "enc.ctc_bypass.weight"))
    keep = np.ones(len(bias[0].data), dtype=bool)
    keep[targets] = False
    entries = bias[0].data.view(np.uint32) != bias[1].data.view(np.uint32)
    tokens, size = GGML_QUANT_SIZES[bypass[0].tensor_type]
    old, new = (tensor.data.reshape(len(tensor.data), -1, size) for tensor in bypass)
    changed, mapped = (old != new).any(-1), sorted({target // tokens for target in targets})
    before, after = (dequantize(tensor.data, tensor.tensor_type)[:, keep] for tensor in bypass)
    return {
        "unmapped_weight_rows_identical": bool(np.array_equal(weight[0].data[keep], weight[1].data[keep])),
        "changed_weight_rows": int((weight[0].data != weight[1].data).any(1).sum()),
        "unmapped_bias_entries_identical": not entries[keep].any(),
        "changed_bias_entries": int(entries.sum()),
        "bypass": {"blocks": changed.size,
                   "blocks_with_a_mapped_column": len(mapped) * len(changed),
                   "changed_blocks": int(changed.sum()),
                   "changed_blocks_without_a_mapped_column": int(np.delete(changed, mapped, axis=1).sum()),
                   "rescaled_blocks": int((old[..., :2] != new[..., :2]).any(-1).sum()),
                   "max_abs_change_of_an_unmapped_column": float(np.abs(after - before).max())},
    }


def run_weights(run):
    """A complete run's record and its trained tensors under IBM's names, once the record vouches for them."""
    from safetensors.torch import load_file

    record_path, weights_path = run / RECORD, run / WEIGHTS
    record = json.loads(record_path.read_text())
    if record["weights"]["sha256"] != file_sha256(weights_path) or record["checkpoint"]["revision"] != IBM_REVISION:
        raise Refused(f"{record_path} does not name {weights_path} trained from the pinned checkpoint")
    return record, load_file(weights_path)


def initialize_blocks(run, parameters):
    """Use only the exact block set; changing anything earlier would invalidate cached inputs."""
    import torch

    record, weights = run_weights(run)
    if weights.keys() != parameters.keys() or any(
        not name.startswith("encoder.layers.") or source.shape != parameters[name].shape
        or source.dtype != parameters[name].dtype for name, source in weights.items()
    ):
        raise Refused("the initial run must contain exactly the same upper encoder blocks")
    with torch.no_grad():
        for name, source in weights.items():
            parameters[name].copy_(source)
    return record["weights"]["sha256"]


def mean_runs(runs, out):
    """Write `out`: a run whose trained tensors are the mean of the complete `runs`' tensors."""
    from safetensors.torch import save_file

    if out.exists():
        raise Refused(f"{out} exists")
    if len(runs) < 2:
        raise Refused("a mean needs two runs or more")
    found = [run_weights(run) for run in runs]
    names = list(found[0][1])
    if any(set(weights) != set(names) or any(weights[name].shape != found[0][1][name].shape for name in names)
           for _, weights in found):
        raise Refused("the runs trained other tensors")
    if any(record.get("head_rows") for record, _ in found):
        raise Refused("a run that trained head rows has no mean here")
    out.mkdir(parents=True)
    save_file({name: (sum(weights[name].double() for _, weights in found) / len(found)).float() for name in names},
              out / WEIGHTS, metadata={"ibm_checkpoint": f"{IBM_REPO}@{IBM_REVISION}"})
    summary = {
        "research_only": True,
        "mean_of": [{"run": str(run), "record_sha256": file_sha256(run / RECORD),
                     "weights_sha256": record["weights"]["sha256"], "settings": record.get("settings")}
                    for run, (record, _) in zip(runs, found, strict=True)],
        "weights": {"path": str(out / WEIGHTS), "sha256": file_sha256(out / WEIGHTS)},
        "checkpoint": {"repo": IBM_REPO, "revision": IBM_REVISION, "sha256": CHECKPOINT_SHA256},
        "script_sha256": file_sha256(__file__),
    }
    (out / RECORD).write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {out / WEIGHTS} and {out / RECORD}: the mean of {len(runs)} runs", file=sys.stderr)


def export_run(run, base_gguf):
    from export import PIN_SHA256
    from gguf import GGUFReader
    from safetensors import safe_open

    out, note = run / CANDIDATE, run / "export.json"
    if out.exists() or note.exists():
        raise Refused(f"{run} already holds an export")
    record, trained = run_weights(run)
    if file_sha256(base_gguf) != PIN_SHA256:
        raise Refused(f"{base_gguf} is not the pinned Granite Q8_0 GGUF")
    verify_checkpoint(DEFAULT_CHECKPOINT)
    weights = {name: value.numpy() for name, value in trained.items()}
    with safe_open(DEFAULT_CHECKPOINT / "model.safetensors", framework="pt") as tensors:
        ibm = {name: tensors.get_tensor(name).float().numpy() for name in weights}
    pinned = GGUFReader(base_gguf).tensors
    if payloads(pinned, ibm):
        raise Refused("encoding IBM's own tensors does not reproduce the pinned GGUF; see `full.py map`")
    changed = export(base_gguf, weights, out)
    head = record.get("head_rows")
    proof = head and projection_proof({tensor.name: tensor for tensor in pinned},
                                      {tensor.name: tensor for tensor in GGUFReader(out).tensors},
                                      [row["target_id"] for row in head["rows"]])
    if proof and not (proof["unmapped_weight_rows_identical"] and proof["unmapped_bias_entries_identical"]
                      and proof["bypass"]["changed_blocks_without_a_mapped_column"] == 0):
        out.unlink()
        raise Refused(f"the export changed the projection outside the head-rows map: {proof}")
    summary = {
        "research_only": True,
        "gguf": {"path": str(out), "sha256": file_sha256(out), "bytes": out.stat().st_size},
        "base_gguf": {"path": str(base_gguf), "sha256": PIN_SHA256},
        "weights": {"path": str(run / WEIGHTS), "sha256": record["weights"]["sha256"]},
        "record": {"path": str(run / RECORD), "sha256": file_sha256(run / RECORD)},
        "ibm_revision": IBM_REVISION,
        "trained_gguf_tensors": sum(any(name in weights for name in sources(tensor.name)) for tensor in pinned),
        "changed_gguf_tensors": dict(Counter(entry["type"] for entry in changed.values())),
        "changed_bytes": sum(entry["changed_bytes"] for entry in changed.values()),
        "head_rows": proof,
        "changed": changed,
    }
    note.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {out} and {note}: {len(changed)} of {summary['trained_gguf_tensors']} trained tensors changed",
          file=sys.stderr)


def switched_run(run, base_gguf):
    candidate, note, out, record = run / CANDIDATE, run / "export.json", run / "switched.gguf", run / "switched.json"
    if out.exists() or record.exists():
        raise Refused(f"{run} already holds a switched file")
    if not (candidate.exists() and note.exists()):
        raise Refused(f"{run} holds no export: `full.py export` writes one")
    exported = json.loads(note.read_text())
    if exported["gguf"]["sha256"] != file_sha256(candidate):
        raise Refused(f"{note} does not name {candidate}")
    if exported["base_gguf"]["sha256"] != file_sha256(base_gguf):
        raise Refused(f"{base_gguf} is not the GGUF that {candidate} was exported from")
    counts = switched(base_gguf, candidate, exported["changed"], out)
    summary = {
        "research_only": True,
        "gguf": {"path": str(out), "sha256": file_sha256(out), "bytes": out.stat().st_size},
        **counts,
        "base_gguf": {"path": str(base_gguf), "sha256": exported["base_gguf"]["sha256"]},
        "candidate_gguf": {"path": str(candidate), "sha256": exported["gguf"]["sha256"]},
    }
    record.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {out} and {record}: {counts['alternate_tensors']} alternate tensors from block "
          f"{counts['first_block']} after the base's {counts['pinned_tensors']}", file=sys.stderr)


def block_range(text):
    """`K-15` as K: a range of blocks always ends at the last one."""
    match = re.fullmatch(rf"(\d+)-{BLOCKS - 1}", text)
    if not match or int(match[1]) >= BLOCKS:
        raise argparse.ArgumentTypeError(f"{text} is not K-{BLOCKS - 1} with K from 0 to {BLOCKS - 1}")
    return int(match[1])


def fraction(text):
    value = float(text)
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError(f"{text} is not between 0 and 1")
    return value


def temperature(text):
    value = float(text)
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError(f"{text} is not above 0 and at most 1")
    return value


def not_positive(text):
    value = float(text)
    if not -math.inf < value <= 0:
        raise argparse.ArgumentTypeError(f"{text} is not a finite number at most 0")
    return value


def trains(name, first, head, self_conditioning):
    """Whether a run that trains blocks `first`-15 trains IBM's parameter `name`."""
    _, module, *rest = name.split(".")
    if module == "layers":
        return int(rest[0]) >= first
    return (head and module == "out") or (self_conditioning and module == "out_mid")


def cached_block(first, head, self_conditioning, depth):
    """The block whose input a run caches: the first that a trained tensor can change the input of.

    The tied projection and the bypass act just before block `depth`, so training either reaches every later block.
    """
    return min(first, depth) if head or self_conditioning else first


def head_rows(text, vocab, special):
    """The (target id, source id) pairs of a head-rows map, in target order; `text` is the map's JSON.

    The map is an object from each token to the token it starts from, both as `vocab`, token to id, spells them.
    Refuses a token the vocabulary lacks, one of the `special` ids, a target given twice and a target that is also
    a source: its row would be both copied and overwritten.
    """
    try:
        items = json.loads(text, object_pairs_hook=tuple)
    except ValueError:
        raise Refused("the head-rows map is not JSON") from None
    if not isinstance(items, tuple) or not items or not all(isinstance(source, str) for _, source in items):
        raise Refused("the head-rows map must be a JSON object from each token to the token it starts from")
    for token in chain.from_iterable(items):
        if token not in vocab:
            raise Refused(f"the vocabulary has no token {token!r}")
        if vocab[token] in special:
            raise Refused(f"{token!r} is a special token")
    targets = Counter(target for target, _ in items)
    if repeated := [target for target, count in targets.items() if count > 1]:
        raise Refused(f"the head-rows map gives {repeated[0]!r} twice")
    if both := sorted(targets.keys() & {source for _, source in items}):
        raise Refused(f"{both[0]!r} is both a target and a source")
    return sorted((vocab[target], vocab[source]) for target, source in items)


def twin(encoder, pairs, offset):
    """Start each target token of `pairs` from its source: it takes the source's row of the tied projection, its
    bypass column and its bias entry plus `offset`.

    The target's logit so starts `offset` under its source's: at -6 it holds exp(-6) of the source's probability,
    in the final posterior and in the one the self-conditioning reads, and the model stays the base to within that
    leak. With equal bypass columns the self-conditioning reads the two tokens' summed probability however
    training later splits it.
    """
    import torch

    weight, bias, bypass = encoder.out.weight, encoder.out.bias, encoder.out_mid.weight
    with torch.no_grad():
        for target, source in pairs:
            weight[target] = weight[source]
            bias[target] = bias[source] + offset
            bypass[:, target] = bypass[:, source]


def only_rows(parameter, rows):
    """Let only `rows` of `parameter` train: every other row's gradient becomes exact zero, which AdamW without
    weight decay turns into no change at all."""
    import torch

    mask = torch.zeros(len(parameter), *[1] * (parameter.dim() - 1))
    mask[rows] = 1
    mask = mask.to(parameter.device)
    parameter.register_hook(lambda gradient: gradient * mask)


def rows_kept(value, base, rows):
    """Whether every row of the array `value` outside `rows` holds the bytes of `base`'s."""
    keep = np.ones(len(value), dtype=bool)
    keep[rows] = False
    return same_bytes(value[keep], base[keep])


def head_report(pairs, trained, base, counts, names):
    """A head-rows run's account of the projection: each target's use and drift, and what kept IBM's bytes.

    `trained` and `base` hold the run's and IBM's projection, bias and bypass by name, `counts` how often each
    token id occurs in the technical targets and `names` the tokens by id. A target's drift is its row's distance
    from its source's, where it started; its bias is given against its source's, where the start's offset shows.
    """
    weight, bias, bypass = (trained[name] for name in (HEAD_WEIGHT, HEAD_BIAS, BYPASS))
    targets, sources = ([pair[n] for pair in pairs] for n in (0, 1))
    rows = []
    for target, source in pairs:
        delta = weight[target] - weight[source]
        rows.append({"target": names[target], "target_id": target, "source": names[source], "source_id": source,
                     "occurrences": counts[target],
                     "drift_from_source": {"l2": float(np.linalg.norm(delta)),
                                           "relative_l2": float(np.linalg.norm(delta) / np.linalg.norm(weight[source])),
                                           "max_abs": float(np.abs(delta).max())},
                     "bias_minus_source": float(bias[target] - bias[source])})
    check = {"unmapped_weight_rows_identical": rows_kept(weight, base[HEAD_WEIGHT], targets),
             "unmapped_bias_entries_identical": rows_kept(bias, base[HEAD_BIAS], targets),
             "unmapped_bypass_columns_identical": rows_kept(bypass.T, base[BYPASS].T, targets),
             "mapped_bypass_columns_are_their_sources": same_bytes(bypass.T[targets], base[BYPASS].T[sources])}
    return {"map": {names[target]: names[source] for target, source in pairs}, "rows": rows, "check": check}


def learning_rate(step, steps, peak, warmup):
    """Linear warmup over the first `warmup` of `steps`, then linear decay short of zero; `step` counts from 0."""
    rise = max(1, round(warmup * steps))
    return peak * min((step + 1) / rise, (steps - step) / max(steps - rise, 1))


def by_length(frames, size, bucket, budget=0):
    """Clip indices cut into batches of at most `size`: by ascending frame count when `bucket`, so a batch pads little.

    With a `budget`, a bucketed batch also closes before its clips times its longest clip's frames would pass it:
    long clips ride in smaller batches, and a clip over the budget rides alone.
    """
    order = sorted(range(len(frames)), key=frames.__getitem__) if bucket else range(len(frames))
    if not (bucket and budget):
        return [list(order[start : start + size]) for start in range(0, len(frames), size)]
    batches = []
    for index in order:  # ascending, so the clip that arrives is its batch's longest
        if not batches or len(batches[-1]) == size or (len(batches[-1]) + 1) * frames[index] > budget:
            batches.append([])
        batches[-1].append(index)
    return batches


def shuffled(items, key):
    """A copy of `items` in the order the string `key` seeds."""
    items = list(items)
    random.Random(key).shuffle(items)
    return items


def epoch_plan(epoch, technical, replay, batch, replay_batch, seed, bucket, budget=0):
    """Each step's technical and replay clip indices in epoch `epoch`, counted from 0.

    `technical` and `replay` hold each clip's cached frame count. With `bucket`, each kind is sorted by frame count
    and cut into batches once, within `budget` frames a batch if one is given: the epoch shuffles the order of the
    technical batches by `seed`, and the replay batches are taken in turn, across epochs, in an order reshuffled
    each time they run out. Without it, the technical clips are shuffled by `seed` and the epoch and taken `batch`
    a step, and each step takes the next `replay_batch` replay clips in their order, across epochs, starting over
    when they run out.
    """
    if not bucket:
        steps = math.ceil(len(technical) / batch)
        order = shuffled(range(len(technical)), f"{seed}:{epoch}")
        return [(order[batch * step : batch * (step + 1)],
                 [(replay_batch * (epoch * steps + step) + offset) % len(replay) for offset in range(replay_batch)])
                for step in range(steps)]
    technical_batches = by_length(technical, batch, True, budget)
    replay_batches, rounds, plan = by_length(replay, replay_batch, True, budget), {}, []
    for step, clips in enumerate(shuffled(technical_batches, f"{seed}:{epoch}")):
        turn, position = divmod(epoch * len(technical_batches) + step, len(replay_batches))
        if turn not in rounds:
            rounds[turn] = shuffled(replay_batches, f"{seed}:replay:{turn}")
        plan.append((clips, rounds[turn][position]))
    return plan


def real(state):
    """The mask of an unpadded batch: every frame is real."""
    import torch

    return torch.ones(state.shape[:2], dtype=torch.bool, device=state.device)


def blocks(encoder, state, mask, first, last):
    """Run blocks `first` to `last - 1` on a padded batch; returns the state and the mask at its frame rate.

    `state` is the output of block `first - 1`, before the self-conditioning when that comes next, and `mask` marks
    its real frames. The blocks keep padded frames out of every real frame's attention and convolution, so a clip's
    real frames come out as they do from the clip alone; its padded frames hold no meaning.
    """
    from transformers.models.granite_speech5.modeling_granite_speech5 import downsample_attention_mask

    for index in range(first, last):
        if index == self_conditioning_depth(encoder):
            state = state + encoder.out_mid(encoder.out(state).softmax(-1))
        state = encoder.layers[index](state, attention_mask=mask, position_embeddings=encoder.attention_dists)
        if index in encoder.config.subsample_layers:
            mask = downsample_attention_mask(mask)
    return state, mask


def stride(encoder, first, device):
    """Frames, at the rate entering block `first`, to whose multiple a clip or batch on `device` is padded.

    A multiple of it leaves the last block as a multiple of FRAME_STEP frames. The CPU keeps nothing per shape, so
    there the stride is 1: no padding beyond a batch's longest clip.
    """
    if str(device) != "mps":
        return 1
    return FRAME_STEP << sum(layer >= first for layer in encoder.config.subsample_layers)


def widen(batch, step, frames=0):
    """A (B, T, H) batch zero-padded along T to a multiple of `step` frames, and to `frames` if that is more.

    It pads on the CPU and returns to the batch's device: on MPS even a padding compiles a graph per shape.
    """
    import torch

    spare = max(-batch.shape[1] % step, frames - batch.shape[1])
    return torch.nn.functional.pad(batch.cpu(), (0, 0, 0, spare)).to(batch.device) if spare > 0 else batch


def block_input(encoder, features, first, step=1):
    """One clip's state entering block `first`, as the Hugging Face forward computes it.

    A `step` above 1 first pads the clip to a multiple of that many frames behind a mask, which moves its real
    frames by rounding error only.
    """
    import torch

    state = encoder.input_linear(widen(features, step))
    mask = torch.arange(state.shape[1], device=state.device)[None, :] < features.shape[1]
    state, mask = blocks(encoder, state, mask, 0, first)
    return state[:, : int(mask.sum())]


def clip_hidden(encoder, state, first, device, step=1):
    """One clip's final hidden state from its cached block-`first` input, padded to `step` as `block_input` pads."""
    import torch

    frames = state.shape[1]
    state = widen(held(state), step).to(device, torch.float32)
    mask = torch.arange(state.shape[1], device=device)[None, :] < frames
    hidden, mask = blocks(encoder, state, mask, first, len(encoder.layers))
    return hidden[:, : int(mask.sum())]


def collate(states, device, step=1, frames=0):
    """The zero-padded F32 (B, T, H) batch of per-clip (1, t, H) states on `device`, and its (B, T) mask of real frames.

    T is the longest clip's length rounded up to a multiple of `step`, or `frames` if that is more. States cached as
    F16 cross to the device at that size and widen there.
    """
    import torch

    counts = torch.tensor([state.shape[1] for state in states], device=device)
    clips = [held(state)[0] for state in states]
    batch = widen(torch.nn.utils.rnn.pad_sequence(clips, batch_first=True), step, frames)
    return batch.to(device, torch.float32), torch.arange(batch.shape[1], device=device)[None, :] < counts[:, None]


def posteriors(encoder, states, first, device):
    """Log-probabilities (B, T, V) and the frame mask of a padded batch of cached block-`first` inputs.

    On Metal the batch asks for a gradient whenever one is taken: PyTorch 2.11.0's Metal layer norm gives wrong
    weight and bias gradients when its input needs none, and block `first` opens with a layer norm.
    """
    import torch

    batch, mask = collate(states, device, stride(encoder, first, device))
    if batch.device.type == "mps":
        batch.requires_grad_(torch.is_grad_enabled())
    hidden, mask = blocks(encoder, batch, mask, first, len(encoder.layers))
    return encoder.out(hidden).log_softmax(-1), mask


def base_posteriors(base_head, hidden, device, temperature=1.0, frames=0):
    """The untouched model's log-probabilities for a padded batch of its cached final hidden states.

    A `temperature` below 1 sharpens them: the logits are divided by it before the softmax. `frames` pads the batch
    to the length of the posteriors it is compared with.
    """
    import torch

    with torch.no_grad():
        return (base_head(collate(hidden, device, frames=frames)[0]) / temperature).log_softmax(-1)


def ctc_sums(log_probs, frames, targets, blank):
    """Each clip's summed CTC negative log-likelihood over its first `frames` of padded (B, T, V) log-probabilities.

    The loss runs where the batch is on CUDA, and otherwise on the CPU: MPS has no CTC kernel, and there the
    gradient returns through the copy. Every column goes: PyTorch's CTC gradient is right only under a softmax over
    all the classes it is given.
    """
    import torch

    place = log_probs.device if log_probs.device.type == "cuda" else torch.device("cpu")
    return torch.nn.functional.ctc_loss(
        log_probs.transpose(0, 1).to(place),
        torch.tensor(list(chain.from_iterable(targets)), device=place, dtype=torch.long),
        frames.to(place), torch.tensor([len(ids) for ids in targets], device=place), blank=blank, reduction="none",
        zero_infinity=False)


def kl_sums(log_probs, mask, base):
    """Each clip's KL(base || new) summed over its real frames; `base` holds the base's padded log-probabilities."""
    import torch

    return (torch.nn.functional.kl_div(log_probs, base, reduction="none", log_target=True).sum(-1) * mask).sum(1)


def technical_nll(encoder, clips, first, blank, device):
    """Each technical clip's summed CTC negative log-likelihood, from one padded batch of (ids, block input, report)."""
    log_probs, mask = posteriors(encoder, [state for _, state, _ in clips], first, device)
    return ctc_sums(log_probs, mask.sum(1), [ids for ids, _, _ in clips], blank)


def replay_kl(encoder, base_head, clips, first, device, temperature=1.0):
    """Each replay clip's summed KL(base || new), from one padded batch of (block input, base hidden state, report).

    `temperature` sharpens the base side as `base_posteriors` tells.
    """
    log_probs, mask = posteriors(encoder, [state for state, _, _ in clips], first, device)
    base = base_posteriors(base_head, [hidden for _, hidden, _ in clips], device, temperature, log_probs.shape[1])
    return kl_sums(log_probs, mask, base).cpu()


def descend(losses, scale):
    """Add the gradient of `scale` x the clips' summed `losses` and return that sum; the batch's graph ends here."""
    total = losses.sum()
    (scale * total).backward()
    return total.item()


@cache
def word_distance():
    """Construct the training-only word counter after the checkpoint has been verified."""
    from rapidfuzz.distance import Levenshtein
    from whisper_normalizer.english import EnglishTextNormalizer

    text = detokenizer(json.loads((DEFAULT_CHECKPOINT / "tokenizer.json").read_bytes()))
    normalize = EnglishTextNormalizer()

    def distance(target, prediction):
        return Levenshtein.distance(normalize(text(target)).split(), normalize(text(prediction)).split())

    return distance


def paired_risk(log_probs, frames, targets, blank, nll, distance):
    """Summed expected word edits under a temperature-2 posterior on {target, greedy} per clip.

    A greedy blank run is a legal empty rival. An alternative tokenization with identical words costs
    zero, so it needs no second CTC. Never take the greedy path's mass as its transcript's mass.
    """
    import torch

    indices, rivals, costs = [], [], []
    paths = log_probs.detach().argmax(-1).tolist()
    for i, (path, length, target) in enumerate(zip(paths, frames.tolist(), targets, strict=True)):
        rival = collapse(path[:length], blank)
        if rival != target and (cost := distance(target, rival)):
            indices.append(i)
            rivals.append(rival)
            costs.append(cost)
    if not rivals:
        return nll.new_zeros(())
    other = ctc_sums(log_probs[indices], frames[indices], rivals, blank)
    probability = torch.sigmoid((nll[indices] - other) / 2)
    return probability @ probability.new_tensor(costs)


def technical_step(encoder, clips, first, blank, device, scale, weight):
    """Accumulate the technical gradient for both the optimizer and the CPU agreement check."""
    if not weight:
        return descend(technical_nll(encoder, clips, first, blank, device), scale), 0.0
    log_probs, mask = posteriors(encoder, [state for _, state, _ in clips], first, device)
    if log_probs.device.type == "mps":  # both CTC passes run on the CPU
        log_probs, mask = log_probs.cpu(), mask.cpu()
    frames, targets = mask.sum(1), [ids for ids, _, _ in clips]
    nll = ctc_sums(log_probs, frames, targets, blank)
    risk = paired_risk(log_probs, frames, targets, blank, nll, word_distance())
    total = nll.sum()
    (scale * (total + weight * risk)).backward()
    return total.item(), risk.item()


def fit(encoder, base_head, parameters, technical, replay, settings, state_path, device, progress=PROGRESS_STEPS):
    """Train `parameters` in place as `settings` say; returns each epoch's losses.

    `technical` holds (target ids, block input, row report) and `replay` (block input, base final hidden state, row
    report), kept on the CPU. A step forwards its technical batch and then its replay batch, each padded only to its
    own longest clip and gone before the next. `state_path` is rewritten after every epoch and read first when it
    exists: a run with the same settings continues after its last finished epoch. Every `progress` steps a line
    tells the losses and speed since the last one.
    """
    import torch

    values = list(parameters.values())
    optimizer = torch.optim.AdamW(values, lr=settings["lr"], weight_decay=settings["weight_decay"])
    epochs = []
    if state_path.exists():
        state = torch.load(state_path, map_location=device)
        if state["settings"] != settings:
            raise Refused(f"{state_path} belongs to a run with other settings or inputs")
        with torch.no_grad():
            for name, value in parameters.items():
                value.copy_(state["parameters"][name])
        optimizer.load_state_dict(state["optimizer"])
        epochs = state["epochs"]
    first, blank, kl_weight = settings["cached_block"], settings["blank"], settings["kl_weight"]
    temperature = settings["replay_temperature"]
    weight = settings.get("word_risk", 0)
    frames = [state.shape[1] for _, state, _ in technical], [state.shape[1] for state, _, _ in replay]
    budget = settings.get("max_frames", 0)
    per_epoch = len(by_length(frames[0], settings["batch"], settings["bucket"], budget))
    steps = settings["epochs"] * per_epoch
    for epoch in range(len(epochs), settings["epochs"]):
        started = since = time.perf_counter()
        total, recent, largest = Counter(), Counter(), 0.0
        plan = epoch_plan(epoch, *frames, settings["batch"], settings["replay_batch"], settings["seed"],
                          settings["bucket"], budget)
        for n, (technical_batch, replay_batch) in enumerate(plan):
            lr = learning_rate(epoch * per_epoch + n, steps, settings["lr"], settings["warmup"])
            for group in optimizer.param_groups:
                group["lr"] = lr
            optimizer.zero_grad(set_to_none=True)
            spoken = [technical[i] for i in technical_batch]
            tokens = sum(len(ids) for ids, _, _ in spoken)
            nll, risk = technical_step(encoder, spoken, first, blank, device, (1 - kl_weight) / tokens, weight)
            clips = [replay[i] for i in replay_batch]
            kl_frames = sum(hidden.shape[1] for _, hidden, _ in clips)
            kl = descend(replay_kl(encoder, base_head, clips, first, device, temperature), kl_weight / kl_frames)
            norm = torch.nn.utils.clip_grad_norm_(values, settings["max_grad_norm"]).item()
            if not all(map(math.isfinite, (nll, risk, kl, norm))):
                raise Refused(
                    f"epoch {epoch + 1}, step {n + 1}: the loss or its gradient is not finite: "
                    f"CTC {nll}, risk {risk}, KL {kl}, "
                    f"gradient norm {norm}; technical clips {[entry['id'] for _, _, entry in spoken]}, "
                    f"replay clips {[entry['id'] for _, _, entry in clips]}")
            optimizer.step()
            release(device)
            step = {"nll": nll, "kl": kl, "tokens": tokens, "frames": kl_frames,
                    "clips": len(technical_batch) + len(replay_batch),
                    "clipped": int(norm > settings["max_grad_norm"])}
            total.update(step)
            total["risk"] += risk
            recent.update(step)
            largest = max(largest, norm)
            if (n + 1) % progress == 0:
                now = time.perf_counter()
                print(f"epoch {epoch + 1} step {n + 1}/{per_epoch}: {recent['nll'] / recent['tokens']:.4f} "
                      f"nats/token, KL {recent['kl'] / recent['frames']:.6f} nats/frame, lr {lr:.3g}, "
                      f"{recent['clips'] / (now - since):.2f} clips/s", file=sys.stderr)
                recent.clear()
                since = now
        ctc, kl, seconds = total["nll"] / total["tokens"], total["kl"] / total["frames"], time.perf_counter() - started
        epochs.append({"epoch": epoch + 1, "ctc_per_token": ctc, "kl_per_frame": kl,
                       "objective": (1 - kl_weight) * ctc + kl_weight * kl, "last_lr": lr,
                       "max_grad_norm": largest, "clipped_steps": total["clipped"],
                       "clips_per_second": total["clips"] / seconds, "seconds": seconds})
        if weight:
            epochs[-1]["risk_per_token"] = total["risk"] / total["tokens"]
            epochs[-1]["objective"] += (1 - kl_weight) * weight * epochs[-1]["risk_per_token"]
        part = state_path.with_name(state_path.name + ".part")
        torch.save({"settings": settings, "parameters": {name: value.detach() for name, value in parameters.items()},
                    "optimizer": optimizer.state_dict(), "epochs": epochs}, part)
        part.replace(state_path)
        print(f"epoch {epoch + 1}/{settings['epochs']}: {ctc:.4f} nats/token, KL {kl:.6f} nats/frame, "
              f"{total['clipped']} of {per_epoch} steps clipped, {total['clips'] / seconds:.2f} clips/s",
              file=sys.stderr)
    return epochs


def by_clip(losses, clips, frames, settings):
    """Each clip's loss under the current weights: `losses` over training's padded batches of `clips`."""
    import torch

    values = [0.0] * len(clips)
    with torch.no_grad():
        for indices in by_length(frames, settings["batch"], settings["bucket"], settings.get("max_frames", 0)):
            for i, value in zip(indices, losses([clips[i] for i in indices]).tolist(), strict=True):
                values[i] = value
            release(settings.get("device"))
    return values


def technical_losses(encoder, technical, settings, device):
    """Each technical clip's summed CTC negative log-likelihood under the current weights."""
    return by_clip(lambda clips: technical_nll(encoder, clips, settings["cached_block"], settings["blank"], device),
                   technical, [state.shape[1] for _, state, _ in technical], settings)


def replay_losses(encoder, base_head, replay, settings, device):
    """Each replay clip's summed KL(base || new) under the current weights."""
    return by_clip(lambda clips: replay_kl(encoder, base_head, clips, settings["cached_block"], device),
                   replay, [state.shape[1] for state, _, _ in replay], settings)


def score(encoder, base_head, technical, replay, settings, device, key):
    """CTC nats per technical token and KL nats per replay frame under the current weights, in training's batches.

    Each row's report gets its own value under `key`.
    """
    nll = technical_losses(encoder, technical, settings, device)
    kl = replay_losses(encoder, base_head, replay, settings, device)
    for (ids, _, entry), value in zip(technical, nll, strict=True):
        entry[f"{key}_nll_per_token"] = value / len(ids)
    for (_, hidden, entry), value in zip(replay, kl, strict=True):
        entry[f"{key}_kl_per_frame"] = value / hidden.shape[1]
    result = {"ctc_per_token": sum(nll) / sum(len(ids) for ids, _, _ in technical),
              "kl_per_frame": sum(kl) / sum(hidden.shape[1] for _, hidden, _ in replay)}
    if not all(map(math.isfinite, result.values())):
        raise Refused(f"the {key} loss is not finite")
    return result


def drift(trained, base):
    """How far each of the `trained` arrays moved from its `base`, by name, and all of them together."""
    tensors, moved, size = {}, 0.0, 0.0
    for name, value in trained.items():
        delta = value - base[name]
        l2, base_l2 = float(np.linalg.norm(delta)), float(np.linalg.norm(base[name]))
        tensors[name] = {"l2": l2, "relative_l2": l2 / base_l2, "max_abs": float(np.abs(delta).max())}
        moved, size = moved + l2**2, size + base_l2**2
    return {"l2": math.sqrt(moved), "relative_l2": math.sqrt(moved / size),
            "max_abs": max(entry["max_abs"] for entry in tensors.values()), "tensors": tensors}


def bound_metal(environ):
    """Cap the Metal allocator at `METAL_SHARES` of the memory macOS recommends, unless the caller set either limit.

    PyTorch's own limit is 1.7 times that memory, more than the machine has, so an unbounded job swaps until the
    machine stops. Above the soft limit the allocator frees idle buffers; at the hard one the job fails.
    """
    names = ("PYTORCH_MPS_LOW_WATERMARK_RATIO", "PYTORCH_MPS_HIGH_WATERMARK_RATIO")
    if not any(name in environ for name in names):
        environ.update(zip(names, map(str, METAL_SHARES), strict=True))


def device_for(name, threads):
    """The torch device `name` with `threads` CPU threads; the CPU computes deterministically."""
    if name == "mps":
        bound_metal(os.environ)  # read when the first Metal tensor is made
    import torch

    if name == "mps" and not torch.backends.mps.is_available():
        raise Refused("this machine offers no MPS device")
    if name == "cuda" and not torch.cuda.is_available():
        raise Refused("this machine offers no CUDA device")
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    torch.use_deterministic_algorithms(name == "cpu")
    return torch.device(name)


def release(device):
    """Hand the Metal allocator's idle buffers back. It keeps a pool for every tensor shape it has served, and clips
    and batches come in thousands of shapes: unreleased, the pools alone outgrow the machine."""
    import torch

    if str(device) == "mps":
        torch.mps.empty_cache()


def accelerator(name):
    """What a record tells of the card a CUDA run used: the CUDA version and the card's name. Nothing elsewhere."""
    import torch

    return {"cuda": torch.version.cuda, "gpu": torch.cuda.get_device_name(0)} if name == "cuda" else {}


def load(device):
    """IBM's pinned checkpoint as the frozen F32 Hugging Face model in eval mode on `device`, and its processor."""
    import torch
    from transformers import AutoProcessor, GraniteSpeech5ForCTC

    verify_checkpoint(DEFAULT_CHECKPOINT)
    processor = AutoProcessor.from_pretrained(DEFAULT_CHECKPOINT, local_files_only=True)
    model = GraniteSpeech5ForCTC.from_pretrained(
        DEFAULT_CHECKPOINT, local_files_only=True, dtype=torch.float32, attn_implementation="eager"
    )
    model.eval().requires_grad_(False).to(device)
    if model.ctc_head.weight is not model.encoder.out.weight or model.ctc_head.bias is not model.encoder.out.bias:
        raise Refused("the checkpoint's CTC head is not tied to its self-conditioning projection")
    return processor, model


def clip_features(processor, samples, device):
    """One clip's samples as the model's input features on `device`, extracted alone as the sidecar hears a clip."""
    features = processor.feature_extractor(samples, sampling_rate=SAMPLE_RATE, return_tensors="pt")
    return features["input_features"].to(device)


def clip_frames(samples, extractor, subsample_layers, first):
    """Frames that a clip of `samples` samples has entering block `first` and leaving the last block."""
    stacked = -(-(samples // extractor.hop_length) // extractor.frame_stacking)
    return stacked >> sum(layer < first for layer in subsample_layers), stacked >> len(subsample_layers)


def cache_folder(root, first, kind, device):
    """The folder and key of the disk cache for block-`first` inputs held as `kind` and computed on `device`.

    The key names all that a cached tensor depends on besides its clip: IBM's files, the block, the type, the device
    and this code's way of computing it.
    """
    checkpoint = hashlib.sha256(json.dumps(CHECKPOINT_SHA256, sort_keys=True).encode()).hexdigest()
    key = {"version": CACHE_VERSION, "checkpoint": checkpoint, "block": first, "dtype": kind, "device": device}
    return root / f"v{CACHE_VERSION}-block{first}-{kind}-{device}-{checkpoint[:12]}", key


def cache_read(path, key, wanted):
    """The `wanted` tensors that the disk entry at `path` holds, or None unless the entry can be trusted.

    `wanted` maps `state`, and `hidden` if needed, to its shape and type. An entry counts only if it was written
    under `key`, holds `state`, and holds each wanted tensor it has in that shape and type with the bytes whose
    digest it recorded. A missing, torn or foreign file is no entry.
    """
    from safetensors import SafetensorError, safe_open

    try:
        with safe_open(path, framework="pt") as entry:
            recorded = entry.metadata() or {}
            if recorded.get("key") != key or "state" not in entry.keys():
                return None
            tensors = {name: entry.get_tensor(name) for name in wanted if name in entry.keys()}
    except (FileNotFoundError, SafetensorError):
        return None
    if any((tuple(value.shape), value.dtype) != wanted[name]
           or hashlib.sha256(value.numpy()).hexdigest() != recorded.get(name) for name, value in tensors.items()):
        return None
    return tensors


class OnDisk:
    """A cached tensor left in its disk entry: its shape, type and size now, its values when `held` reads them."""

    def __init__(self, path, name, shape, dtype):
        self.path, self.name, self.shape, self.dtype = path, name, tuple(shape), dtype

    @property
    def nbytes(self):
        return math.prod(self.shape) * self.dtype.itemsize


def held(tensor):
    """`tensor` itself, or its values from the disk entry where `--on-disk` left them. The run verified the entry's
    bytes when it cached the clip; here an entry that is gone, torn or of another shape or type refuses."""
    if not isinstance(tensor, OnDisk):
        return tensor
    from safetensors import SafetensorError, safe_open

    try:
        with safe_open(tensor.path, framework="pt") as entry:
            value = entry.get_tensor(tensor.name)
    except (FileNotFoundError, SafetensorError) as error:
        raise Refused(f"{tensor.path} went missing or tore during the run: {error}") from None
    if (tuple(value.shape), value.dtype) != (tensor.shape, tensor.dtype):
        raise Refused(f"{tensor.path} changed during the run")
    return value


def cache_write(path, key, tensors):
    """Publish the disk entry at `path` whole: a reader sees the previous file or all of the new one."""
    from safetensors.torch import save_file

    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    digests = {name: hashlib.sha256(value.numpy()).hexdigest() for name, value in tensors.items()}
    save_file(tensors, part, metadata={"key": key, **digests})
    part.replace(path)


def clip_tensors(encoder, features, first, kind, with_hidden, device, slot=None):
    """One clip's block-`first` input held as `kind`, with the base's final hidden state from it if `with_hidden`.

    `slot` is the clip's disk entry: its path, its key, and the clip's frames entering the block and leaving the
    last. Whatever a trusted entry holds is reused, and `features`, which computes the clip's features, is called
    only when the block input itself is missing; anything computed is written back. Returns the tensors and
    whether the disk held them all. The encoder must be the untouched base.
    """
    import torch

    tensors = None
    if slot:
        path, key, (entering, leaving) = slot
        wanted = {"state": ((1, entering, encoder.config.hidden_size), kind)}
        if with_hidden:
            wanted["hidden"] = ((1, leaving, encoder.config.hidden_size), torch.float32)
        tensors = cache_read(path, key, wanted)
    hit = tensors is not None and len(tensors) == 1 + with_hidden
    if tensors is None:  # cast on the CPU: an MPS tensor cast as it crosses can arrive with other values
        tensors = {"state": block_input(encoder, features(), first, stride(encoder, 0, device)).cpu().to(kind)}
    if with_hidden and "hidden" not in tensors:
        tensors["hidden"] = clip_hidden(
            encoder, tensors["state"], first, device, stride(encoder, first, device)).cpu()
    if slot and not hit:
        cache_write(path, key, tensors)
    return tensors, hit


def spread(frames, count):
    """Up to `count` clip indices evenly spaced over the clips in order of frame count, shortest and longest in."""
    order = sorted(range(len(frames)), key=frames.__getitem__)
    count = min(count, len(order))
    return sorted({order[round(n * (len(order) - 1) / max(count - 1, 1))] for n in range(count)})


def recheck(model, processor, clips, rows, first, blank, kind, device):
    """Recompute `clips`, a few technical clips, from the audio of their `rows`; returns the largest differences.

    `split_forward`: logits through the cached split against the Hugging Face forward's. `cache`: the block input
    as cached against recomputed, relative to its largest value. `cache_rounding`: logits from the block input as
    cached against exact. `padding`: each clip's CTC nats per token alone against all of them in one padded batch.
    """
    encoder, worst, alone = model.encoder, Counter(), []
    for (ids, state, _), row in zip(clips, rows, strict=True):
        features = clip_features(processor, read_clip(row), device)
        exact = block_input(encoder, features, first)
        logits = encoder.out(clip_hidden(encoder, exact, first, device))
        kept = encoder.out(clip_hidden(encoder, state, first, device))
        found = {"split_forward": (logits - model(input_features=features).logits).abs().max(),
                 "cache": (exact.cpu().to(kind).float() - held(state).float()).abs().max()
                          / exact.abs().max().cpu(),
                 "cache_rounding": (kept - logits).abs().max()}
        for name, value in found.items():
            worst[name] = max(worst[name], value.item())
        alone.append(ctc_nll(kept.cpu(), ids, blank).item() / len(ids))
    together = technical_nll(encoder, clips, first, blank, device).tolist()
    worst["padding"] = max(abs(nll / len(ids) - value)
                           for (ids, _, _), nll, value in zip(clips, together, alone, strict=True))
    return dict(worst)


def gradient_agreement(encoder, base_head, parameters, technical, replay, settings, device, steps=CHECK_STEPS):
    """How `device` differentiates against the CPU, by `fit`'s own step and without taking it.

    For each of the run's first `steps` batches: the gradient that a step accumulates in `parameters`, from the
    encoder where it is and from a copy on the CPU at the same weights. Returns each batch's cosine and the two
    norms, the least cosine, and from that batch the tensor that differs most with its own cosine. Every parameter
    is left frozen and without a gradient.
    """
    import torch

    first, blank, kl_weight = settings["cached_block"], settings["blank"], settings["kl_weight"]
    frames = [state.shape[1] for _, state, _ in technical], [state.shape[1] for state, _, _ in replay]
    plan = list(epoch_plan(0, *frames, settings["batch"], settings["replay_batch"], settings["seed"],
                           settings["bucket"], settings.get("max_frames", 0)))[:steps]

    def gradients(module, head, place):
        named = dict(module.named_parameters())
        values = [named[name.removeprefix("encoder.")] for name in parameters]
        found = []
        for value in values:
            value.requires_grad_(True)
        try:
            for technical_batch, replay_batch in plan:
                for value in values:
                    value.grad = None
                spoken, clips = [technical[i] for i in technical_batch], [replay[i] for i in replay_batch]
                technical_step(module, spoken, first, blank, place,
                               (1 - kl_weight) / sum(len(ids) for ids, _, _ in spoken), settings.get("word_risk", 0))
                descend(replay_kl(module, head, clips, first, place, settings["replay_temperature"]),
                        kl_weight / sum(hidden.shape[1] for _, hidden, _ in clips))
                found.append([value.grad.detach().cpu().double() for value in values])
                release(place)
        finally:
            for value in values:
                value.requires_grad_(False)
                value.grad = None
        return found

    twin_encoder = copy.deepcopy(encoder).to("cpu")
    twin_head = twin_encoder.out if base_head is encoder.out else copy.deepcopy(base_head).to("cpu")
    there = gradients(twin_encoder, twin_head, torch.device("cpu"))
    here = gradients(encoder, base_head, device)

    def norm(side):
        return math.sqrt(sum((value ** 2).sum().item() for value in side))

    def cosine(x, y):
        return sum((a * b).sum().item() for a, b in zip(x, y, strict=True)) / (norm(x) * norm(y))

    cosines = [cosine(x, y) for x, y in zip(here, there, strict=True)]
    step = min(range(len(cosines)), key=cosines.__getitem__)
    apart = [((a - b) ** 2).sum().item() for a, b in zip(here[step], there[step], strict=True)]
    furthest = max(range(len(apart)), key=apart.__getitem__)
    return {"steps": len(plan), "cosines": cosines, "least_cosine": cosines[step],
            "device_norms": [norm(side) for side in here], "cpu_norms": [norm(side) for side in there],
            "furthest": list(parameters)[furthest],
            "furthest_cosine": cosine([here[step][furthest]], [there[step][furthest]])}


def teachers(replay_rows, held_out_lines):
    """How many replay rows name a `teacher`. One that is malformed, or whose audio a held-out row has, refuses."""
    apart = {json.loads(line)["audio_sha256"] for line in held_out_lines if line.strip()}
    count = 0
    for row in replay_rows:
        if (teacher := row.get("teacher")) is None:
            continue
        shaped = (isinstance(teacher, dict) and isinstance(teacher.get("audio_path"), str)
                  and type(teacher.get("audio_bytes")) is int and isinstance(teacher.get("audio_sha256"), str)
                  and re.fullmatch("[0-9a-f]{64}", teacher["audio_sha256"]))
        if not shaped:
            raise Refused(f"replay row {row['id']!r}: a teacher needs audio_path, audio_bytes and audio_sha256")
        if teacher["audio_sha256"] in apart:
            raise Refused(f"replay row {row['id']!r}: its teacher's audio is held out")
        count += 1
    return count


def run(args):
    import torch
    from safetensors.torch import save_file

    if (args.out / RECORD).exists():
        raise Refused(f"{args.out} already holds a complete run")
    if not args.resume and args.out.exists() and any(args.out.iterdir()):
        raise Refused(f"{args.out} is not empty; --resume continues its run")
    if args.initial_run and (args.head or args.head_rows or args.self_conditioning):
        raise Refused("--initial-run requires a frozen projection and bypass")
    if args.head_rows and (args.weight_decay or args.self_conditioning):
        raise Refused("--head-rows leaves every unmapped row and the bypass untrained: it takes neither weight "
                      "decay, which would move them all, nor --self-conditioning")
    if not args.head_rows and (args.head_rows_bias is not None or args.head_rows_late):
        raise Refused("--head-rows-bias and --head-rows-late need --head-rows")
    if args.head_rows_late and args.blocks <= BLOCKS // 2:
        raise Refused(f"--head-rows-late is for blocks above {BLOCKS // 2}: from there down the cache is block K's "
                      "either way, and the rows learn from both uses of the projection")
    if args.max_frames and args.no_bucket:
        raise Refused("--max-frames cuts bucketed batches: it does not go with --no-bucket")
    if args.on_disk and not args.cache_dir:
        raise Refused("--on-disk leaves the cached tensors in --cache-dir's files: name that directory")
    device = device_for(args.device, args.threads)
    torch.manual_seed(args.seed)
    started = time.perf_counter()
    manifests = {path: path.read_bytes() for path in (*args.technical, args.replay, *args.held_out)}
    lines = {path: data.decode().splitlines() for path, data in manifests.items()}
    technical_rows, replay_rows, held_out = inputs(
        [line for path in args.technical for line in lines[path]], lines[args.replay],
        [line for path in args.held_out for line in lines[path]])
    taught_rows = teachers(replay_rows, [line for path in args.held_out for line in lines[path]])
    processor, model = load(device)
    encoder, tokenizer, blank = model.encoder, processor.tokenizer, model.config.pad_token_id
    special = {blank, *tokenizer.all_special_ids}
    special.update(i for i, token in tokenizer.added_tokens_decoder.items() if token.special)
    pairs = head_rows(args.head_rows.read_text(), tokenizer.get_vocab(), special) if args.head_rows else []
    head, start_bias = args.head or bool(pairs), HEAD_ROWS_BIAS if args.head_rows_bias is None else args.head_rows_bias
    first = cached_block(
        args.blocks, head and not args.head_rows_late, args.self_conditioning, self_conditioning_depth(encoder))
    settings = {
        "blocks": [args.blocks, BLOCKS - 1], "head": args.head, "self_conditioning": args.self_conditioning,
        "cached_block": first, "blank": blank, "epochs": args.epochs, "batch": args.batch,
        "replay_batch": args.replay_batch, "bucket": not args.no_bucket, "half_cache": args.half_cache,
        "lr": args.lr, "warmup": args.warmup, "weight_decay": args.weight_decay,
        "max_grad_norm": args.max_grad_norm, "kl_weight": args.kl_weight,
        "replay_temperature": args.replay_temperature, "seed": args.seed, "device": args.device,
        "manifests": [hashlib.sha256(data).hexdigest() for data in manifests.values()],
    }
    if args.word_risk:
        if args.kl_weight == 1:
            raise Refused("--word-risk needs a nonzero technical loss weight")
        settings["word_risk"] = args.word_risk
    if args.max_frames:  # a key of its own, as below
        settings["max_frames"] = args.max_frames
    if pairs:  # keys of their own: without the map a run keeps the settings an older state.pt recorded
        settings.update(head_rows=hashlib.sha256(json.dumps(pairs).encode()).hexdigest(), head_rows_bias=start_bias,
                        head_rows_late=args.head_rows_late)
    parameters = {f"encoder.{name}": value for name, value in encoder.named_parameters()
                  if trains(f"encoder.{name}", args.blocks, head, args.self_conditioning)}
    base = {name: value.detach().to("cpu", copy=True).numpy() for name, value in parameters.items()}
    if pairs:
        base[BYPASS] = encoder.out_mid.weight.detach().to("cpu", copy=True).numpy()
    base_head = copy.deepcopy(encoder.out) if head else encoder.out
    kind = torch.float16 if args.half_cache else torch.float32
    layers, folder, key, disk = encoder.config.subsample_layers, None, None, Counter()
    if args.cache_dir:
        folder, key = cache_folder(args.cache_dir, first, str(kind).removeprefix("torch."), args.device)
        folder.mkdir(parents=True, exist_ok=True)

    def cache(row, entry, with_hidden):
        """The clip's cached tensors, off the disk when it holds them, or None once `entry` says why its audio is
        unusable."""
        if len(report) % PROGRESS_CLIPS == 0:
            print(f"caching row {len(report)} after {time.perf_counter() - started:.0f}s", file=sys.stderr)
        try:
            samples = read_clip(row)
        except (wave.Error, EOFError, ValueError) as error:
            entry.update(status="skipped", reason=f"audio: {error}")
            return None
        slot = folder and (folder / f"{row['audio_sha256']}.safetensors",
                           json.dumps({**key, "audio_sha256": row["audio_sha256"]}, sort_keys=True),
                           clip_frames(len(samples), processor.feature_extractor, layers, first))
        tensors, hit = clip_tensors(
            encoder, lambda: clip_features(processor, samples, device), first, kind, with_hidden, device, slot)
        disk["hits" if hit else "misses"] += 1
        if not hit:
            release(device)
        if args.on_disk:  # the entry holds them now, verified or just written: keep only where and what
            return {name: OnDisk(slot[0], name, value.shape, value.dtype) for name, value in tensors.items()}
        return tensors

    def replayed(row, entry):
        """A replay clip's block input and the base's final hidden state for it. A row with a `teacher` takes the
        hidden state from the teacher's audio: the clean clip that a changed copy must still be read as."""
        if "teacher" not in row:
            return cache(row, entry, True)
        own = cache(row, entry, False)
        clean = own and cache({**row["teacher"], "id": row["id"]}, entry, True)
        if not clean:
            return None
        if clean["hidden"].shape[1] != own["state"].shape[1] >> sum(layer >= first for layer in layers):
            entry.update(status="skipped", reason="teacher: its clip has another number of frames")
            return None
        entry["taught"] = True
        return {"state": own["state"], "hidden": clean["hidden"]}

    report, technical, replay = [], [], []
    with torch.no_grad():  # not inference_mode: the cached states feed autograd later
        for row in technical_rows:
            entry = {"id": row["id"], "role": "technical"}
            report.append(entry)
            ids = tokenizer(" ".join(row["reference"].split()), add_special_tokens=False)["input_ids"]
            entry["tokens"] = len(ids)
            if not ids or special.intersection(ids):
                entry.update(status="skipped", reason="reference holds a special token" if ids else "empty reference")
                continue
            if (cached := cache(row, entry, False)) is None:
                continue
            state = cached["state"]
            entry.update(frames=state.shape[1] >> sum(layer >= first for layer in layers),
                         ctc_frames_needed=ctc_min_frames(ids))
            if entry["ctc_frames_needed"] > entry["frames"]:
                entry.update(status="skipped", reason="unalignable: needs more CTC frames than the encoder yields")
                continue
            technical.append((ids, state, entry))
        for (ids, _, entry), nll in zip(technical, technical_losses(encoder, technical, settings, device), strict=True):
            if math.isfinite(nll):
                entry.update(status="trained", base_nll_per_token=nll / len(ids))
            else:
                entry.update(status="skipped", reason="unalignable: the base model gives the reference no probability")
        technical = [clip for clip in technical if clip[2]["status"] == "trained"]
        if not technical:
            raise Refused("no technical row has a usable nonempty target")
        # A few clips, from audio: the split is the Hugging Face forward, the cache is this model's, padding is inert.
        sample = [technical[i] for i in spread([state.shape[1] for _, state, _ in technical], CHECK_CLIPS)]
        by_id = {row["id"]: row for row in technical_rows}
        found = recheck(model, processor, sample, [by_id[entry["id"]] for _, _, entry in sample], first, blank, kind,
                        device)
        if not found["split_forward"] <= SPLIT_TOLERANCE:
            raise Refused("the split forward does not reproduce the Hugging Face forward")
        if not found["cache"] <= CACHE_TOLERANCE:
            raise Refused(f"the cached block inputs are not what this model computes; remove {folder}")
        steps = args.epochs * len(by_length([state.shape[1] for _, state, _ in technical], args.batch,
                                            not args.no_bucket, args.max_frames or 0))
        random.Random(args.seed).shuffle(replay_rows)
        for row in replay_rows:
            entry = {"id": row["id"], "role": "replay"}
            report.append(entry)
            if len(replay) == args.replay_batch * steps:
                entry["status"] = "unused"
            elif (cached := replayed(row, entry)) is not None:
                entry.update(status="replayed", frames=cached["hidden"].shape[1])
                replay.append((cached["state"], cached["hidden"], entry))
        if not replay:
            raise Refused("no replay row decodes")
        kl = replay_losses(encoder, base_head, replay, settings, device)
    for (_, hidden, entry), value in zip(replay, kl, strict=True):
        entry["base_kl_per_frame"] = value / hidden.shape[1]
        if not math.isfinite(value):  # a maximum would pass over it
            raise Refused(f"replay row {entry['id']!r}: its cached tensors give no finite KL divergence")
    # A taught clip starts away from its teacher's posterior by design: only the plain clips prove the cache.
    found["base_kl"] = max((abs(entry["base_kl_per_frame"]) for _, _, entry in replay if "taught" not in entry),
                           default=0.0)
    if not max(found["padding"], found["base_kl"]) <= BATCH_TOLERANCE:
        raise Refused(f"padded batches do not reproduce the unpadded clips, or cached tensors are stale: {found}")
    base_loss = {
        "ctc_per_token": sum(entry["base_nll_per_token"] * len(ids) for ids, _, entry in technical)
                         / sum(len(ids) for ids, _, _ in technical),
        "kl_per_frame": sum(kl) / sum(hidden.shape[1] for _, hidden, _ in replay)}
    if taught_rows:
        taught = [(value, hidden.shape[1]) for (_, hidden, entry), value in zip(replay, kl, strict=True)
                  if "taught" in entry]
        base_loss["taught_kl_per_frame"] = sum(value for value, _ in taught) / max(sum(n for _, n in taught), 1)
    cached_at = time.perf_counter()
    print(f"cached block {first}'s input for {len(technical)} of {len(technical_rows)} technical and {len(replay)} "
          f"of {len(replay_rows)} replay clips in {cached_at - started:.0f}s, {disk['hits']} of them off the disk",
          file=sys.stderr)
    if args.initial_run:
        settings["initial_sha256"] = initialize_blocks(args.initial_run, parameters)
    agreement = None
    if args.device != "cpu":  # the CPU is the reference
        agreement = gradient_agreement(encoder, base_head, parameters, technical, replay, settings, device)
        print(f"{args.device} against the CPU over {agreement['steps']} steps: gradient cosines "
              f"{', '.join(f'{value:.6f}' for value in agreement['cosines'])}", file=sys.stderr)
        if agreement["least_cosine"] < GRADIENT_TOLERANCE:
            raise Refused(f"{args.device} does not give the CPU's gradient for the first steps: least cosine "
                          f"{agreement['least_cosine']:.4f}, furthest in {agreement['furthest']} (cosine "
                          f"{agreement['furthest_cosine']:.4f}). Train on another device")

    args.out.mkdir(parents=True, exist_ok=True)
    twin(encoder, pairs, start_bias)
    if pairs:  # what the edit alone moves, before any step
        kl = replay_losses(encoder, base_head, replay, settings, device)
        for (_, hidden, entry), value in zip(replay, kl, strict=True):
            entry["start_kl_per_frame"] = value / hidden.shape[1]
        start_kl = sum(kl) / sum(hidden.shape[1] for _, hidden, _ in replay)
        print(f"{len(pairs)} head rows start with their sources' bias {start_bias:+g}: replay KL {start_kl:.6f} "
              "nats/frame before any step", file=sys.stderr)
    for value in parameters.values():
        value.requires_grad_(True)
    for name in (HEAD_WEIGHT, HEAD_BIAS) if pairs else ():
        only_rows(parameters[name], [target for target, _ in pairs])
    epochs = fit(encoder, base_head, parameters, technical, replay, settings, args.out / STATE, device, args.progress)
    for value in parameters.values():
        value.requires_grad_(False)
    trained_at = time.perf_counter()

    carried, head_record = dict(parameters), None
    if pairs:  # the copied bypass goes where the trained tensors go; nothing else of the projection may have moved
        carried[BYPASS] = encoder.out_mid.weight
        head_record = head_report(
            pairs, {name: carried[name].cpu().numpy() for name in (HEAD_WEIGHT, HEAD_BIAS, BYPASS)}, base,
            Counter(chain.from_iterable(ids for ids, _, _ in technical)),
            {i: token for token, i in tokenizer.get_vocab().items()})
        if not all(head_record["check"].values()):
            raise Refused(f"training moved the projection outside the head-rows map: {head_record['check']}")
    # Commit the weights before the final scoring. Only record.json marks a complete run. One metadata key, because
    # safetensors orders several at random and the file's digest must depend on the run alone.
    weights = args.out / WEIGHTS
    save_file({name: value.detach().cpu() for name, value in carried.items()}, weights,
              metadata={"ibm_checkpoint": f"{IBM_REPO}@{IBM_REVISION}"})
    moved = drift({name: value.detach().cpu().numpy() for name, value in parameters.items()}, base)
    final = score(encoder, base_head, technical, replay, settings, device, "final")
    with torch.no_grad():  # score the values a decoder of the exported Q8_0 file reads for the run's tensors
        for value in carried.values():
            value.copy_(torch.from_numpy(stored(value.cpu().numpy())))
    rounded = score(encoder, base_head, technical, replay, settings, device, "q8_0")
    (args.out / "rows.jsonl").write_text("".join(json.dumps(entry) + "\n" for entry in report))

    def pin(path, data=None):
        return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest() if data else file_sha256(path)}

    def skipped(role):
        return dict(Counter(entry["reason"].split(":")[0] for entry in report
                            if entry["role"] == role and entry["status"] == "skipped"))

    untrained_rows = len(base[HEAD_BIAS]) - len(pairs) if pairs else 0  # of the projection: a row and a bias entry

    summary = {
        "research_only": True,
        "command": sys.argv,
        "weights": pin(weights),
        "manifests": {"technical": [pin(path, manifests[path]) for path in args.technical],
                      "replay": pin(args.replay, manifests[args.replay]),
                      "held_out": [pin(path, manifests[path]) for path in args.held_out]},
        "rows": {"held_out": held_out,
                 "technical": {"train": len(technical_rows), "trained": len(technical),
                               "skipped": skipped("technical")},
                 "replay": {"train": len(replay_rows), "replayed": len(replay), "draws": args.replay_batch * steps,
                            "taught": sum("taught" in entry for _, _, entry in replay),
                            "unused": sum(entry["status"] == "unused" for entry in report),
                            "skipped": skipped("replay")}},
        "checkpoint": {"repo": IBM_REPO, "revision": IBM_REVISION, "sha256": CHECKPOINT_SHA256},
        "script_sha256": file_sha256(__file__),
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "threads": args.threads, **accelerator(args.device),
                        **{name: os.environ.get(name) for name in ("OMP_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")},
                        **{name: version(name) for name in ("torch", "transformers", "numpy", "gguf", "safetensors")}},
        "settings": {**settings,
                     "trained": "every parameter of the blocks, plus the tied CTC projection, or with head_rows only "
                                "its mapped rows, and the bypass if set",
                     "frozen": "everything else; eval mode, so batch-norm statistics stay IBM's",
                     "objective": "(1 - kl_weight) * CTC NLL per technical token + kl_weight * KL(base || new) per "
                                  "replay frame; in training the base's logits are divided by replay_temperature",
                     "optimizer": "adamw", "schedule": "linear", "steps": steps,
                     "warmup_steps": max(1, round(args.warmup * steps))},
        "head_rows": head_record and {
            "file": pin(args.head_rows), "bias_offset": start_bias,
            "mode": "late: cached at block K; the rows learn from the final projection alone, the self-conditioning "
                    "is held as the untouched model's while training" if args.head_rows_late
                    else "exact: cached at block 8 at the latest; the rows learn from both uses of the projection",
            "start_kl_per_frame": start_kl, **head_record},
        "trained_tensors": len(parameters),
        "trained_values": sum(value.numel() for value in parameters.values())
                          - untrained_rows * (encoder.out.in_features + 1),
        "split_forward_max_abs_difference": found["split_forward"],
        "padded_batch": {"technical_clips_rechecked": len(sample),
                         "max_abs_nll_per_token_difference": found["padding"],
                         "max_base_kl_per_frame": found["base_kl"]},
        "gradient_check": agreement,
        "cache": {"dtype": "float16" if args.half_cache else "float32", "on_disk": args.on_disk,
                  "bytes": sum(state.nbytes for _, state, _ in technical)
                           + sum(state.nbytes + hidden.nbytes for state, hidden, _ in replay),
                  "max_abs_logit_difference_from_exact": found["cache_rounding"],
                  "max_relative_difference_on_recheck": found["cache"],
                  "disk": {"folder": str(folder), "key": key, "hits": disk["hits"], "misses": disk["misses"]}
                          if folder else None},
        "loss": {"base": base_loss, "final": final, "q8_0": rounded},
        "epochs": epochs,
        "drift": moved,
        "seconds": {"cache": cached_at - started, "train": trained_at - cached_at,
                    "total": time.perf_counter() - started},
    }
    if args.initial_run:
        summary["initial_record"] = pin(args.initial_run / RECORD)
    if args.word_risk:
        summary["settings"]["objective"] = (
            "(1 - kl_weight) * (CTC NLL + word_risk * expected word edits over target and greedy at temperature 2) "
            "per technical token + kl_weight * KL(base || new) per replay frame")
        summary["environment"].update({pkg: version(pkg) for pkg in ("rapidfuzz", "whisper-normalizer")})
    (args.out / RECORD).write_text(json.dumps(summary, indent=2) + "\n")
    (args.out / STATE).unlink()
    print(f"wrote {weights} and {args.out / RECORD}", file=sys.stderr)


def detokenizer(tokenizer):
    """Collapsed CTC token ids to text as the native sidecar writes it; `tokenizer` is the checkpoint's tokenizer.json.

    A copy of `search.py`'s `decoder()`, which W3 checked against the sidecar's own text: special tokens vanish,
    `<0xNN>` tokens are raw bytes, `▁` is a space, whitespace runs collapse, and a path with the no-speech token
    yields nothing unless a letter or digit came with it.
    """
    special = {item["id"] for item in tokenizer["added_tokens"] if item["special"]}
    vocab = tokenizer["model"]["vocab"]
    pieces = {}
    for token, token_id in vocab.items():
        if token_id in special:
            pieces[token_id] = b""
        elif len(token) == 6 and token.startswith("<0x") and token.endswith(">"):
            pieces[token_id] = bytes.fromhex(token[3:5])
        else:
            pieces[token_id] = token.replace("▁", " ").encode()
    no_speech = vocab["<|nospeech|>"]

    def text(ids):
        result = b" ".join(b"".join(pieces[i] for i in ids).split()).decode("utf-8", "replace")
        return "" if no_speech in ids and not any(c.isalnum() for c in result) else result

    return text


def collapse(labels, blank):
    """A frame-wise label path as CTC tokens, as the native decoder collapses it: repeats merge, then blanks drop."""
    return [label for label, _ in groupby(labels) if label != blank]


def decode_rows(lines):
    """A manifest's rows to decode: each needs a unique string id and its audio's path, size and digest."""
    rows, ids = [], set()
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            raise Refused(f"manifest line {n} is not JSON") from None
        if not isinstance(row, dict) or any(
                not isinstance(row.get(key), kind) or isinstance(row[key], bool) for key, kind in AUDIO_FIELDS.items()):
            raise Refused(f"manifest line {n} needs a string id, audio_path and audio_sha256 and integer audio_bytes")
        if row["id"] in ids:
            raise Refused(f"manifest line {n} repeats id {row['id']!r}")
        ids.add(row["id"])
        rows.append(row)
    if not rows:
        raise Refused("the manifest holds no rows")
    return rows


def frame_scores(encoder, states, device, features=False):
    """Each clip's frame logits over the vocabulary, from one padded batch of the clips' block-0 inputs.

    With `features` the clips come as input features instead, and the input projection runs on the padded batch.
    """
    batch, mask = collate(states, device, stride(encoder, 0, device))
    batch = batch.to(encoder.out.weight.dtype)
    hidden, mask = blocks(encoder, encoder.input_linear(batch) if features else batch, mask, 0, len(encoder.layers))
    return [scores[:count] for scores, count in zip(encoder.out(hidden), mask.sum(1).tolist(), strict=True)]


def greedy_paths(encoder, states, blank, device, features=False):
    """Each clip's collapsed greedy CTC path, from one padded batch as `frame_scores` takes it."""
    return [collapse(scores.argmax(-1).tolist(), blank) for scores in frame_scores(encoder, states, device, features)]


def lattice(scores, top):
    """A clip's `top` most probable tokens per frame, the most probable first, and their natural-log probabilities."""
    best = scores.float().log_softmax(-1).cpu().topk(top)
    return best.indices.numpy().astype(np.uint16), best.values.numpy().astype(np.float16)


def decode(args):
    import torch

    if args.output.exists():
        raise Refused(f"{args.output} exists")
    if args.lattice and args.lattice.exists() and any(args.lattice.iterdir()):
        raise Refused(f"{args.lattice} is not empty")
    rows = decode_rows(args.manifest.read_text().splitlines())
    if args.lattice and (unnamed := [row["id"] for row in rows if "/" in row["id"] or row["id"] in (".", "..")]):
        raise Refused(f"--lattice names a file by each id, and {unnamed[0]!r} is not a file name")
    device = device_for(args.device, args.threads)
    processor, model = load(device)
    if args.run:
        with torch.no_grad():
            for name, value in run_weights(args.run)[1].items():
                model.get_parameter(name).copy_(value)
    if args.half:
        model.half()
    encoder, blank = model.encoder, model.config.pad_token_id
    text = detokenizer(json.loads((DEFAULT_CHECKPOINT / "tokenizer.json").read_bytes()))
    texts, started = {}, time.perf_counter()
    if args.lattice:
        args.lattice.mkdir(parents=True, exist_ok=True)
    with torch.inference_mode():
        for indices in by_length([row["audio_bytes"] for row in rows], args.batch, True):
            states = []
            for i in indices:
                try:
                    samples = read_clip(rows[i])
                except (wave.Error, EOFError, ValueError) as error:
                    raise Refused(f"row {rows[i]['id']!r}: audio: {error}") from None
                states.append(clip_features(processor, samples, "cpu"))
            for i, scores in zip(indices, frame_scores(encoder, states, device, True), strict=True):
                texts[i] = text(collapse(scores.argmax(-1).tolist(), blank))
                if args.lattice:
                    ids, logp = lattice(scores, args.top)
                    np.savez_compressed(args.lattice / f"{rows[i]['id']}.npz", ids=ids, logp=logp)
            release(device)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    part = args.output.with_name(args.output.name + ".part")
    part.write_text("".join(json.dumps({"id": row["id"], "text": texts[i]}) + "\n" for i, row in enumerate(rows)))
    part.replace(args.output)
    print(f"decoded {len(rows)} clips in {time.perf_counter() - started:.0f}s into {args.output}", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    map_command = commands.add_parser("map", help="prove the checkpoint-to-GGUF tensor mapping byte for byte")
    map_command.add_argument("--base-gguf", type=Path, default=DEFAULT_GGUF, help="the pinned Granite Q8_0 GGUF")
    map_command.add_argument("--table", type=Path, help="write one JSON row per GGUF tensor here")
    train_command = commands.add_parser("train", help="train blocks K-15 on technical CTC with general replay")
    train_command.add_argument("--technical", type=Path, nargs="+", required=True, help="technical manifests (CTC)")
    train_command.add_argument("--replay", type=Path, required=True, help="general replay manifest (KL to base)")
    train_command.add_argument("--held-out", type=Path, nargs="+", required=True, help="every held-out manifest")
    train_command.add_argument("--blocks", type=block_range, required=True, help="K-15: the blocks to train, 0-based")
    projection = train_command.add_mutually_exclusive_group()
    projection.add_argument("--head", action="store_true", help="also train the tied CTC projection")
    projection.add_argument("--head-rows", type=Path,
                            help="also train single rows of the projection: a JSON object from each token to the "
                                 "token whose row, bias entry and bypass column it starts from")
    train_command.add_argument("--head-rows-bias", type=not_positive,
                               help="with --head-rows: added to each target's copied bias entry, so that it starts "
                                    f"with exp(this) of its source's probability; {HEAD_ROWS_BIAS:g} unless given")
    train_command.add_argument("--head-rows-late", action="store_true",
                               help="with --head-rows and K above 8: keep the cache at block K and let the rows "
                                    "learn from the final projection alone; cheaper, and an approximation")
    train_command.add_argument("--self-conditioning", action="store_true", help="also train the bypass")
    train_command.add_argument("--epochs", type=positive, default=1)
    train_command.add_argument("--lr", type=float, default=2e-5, help="peak AdamW learning rate")
    train_command.add_argument("--batch", type=positive, default=8, help="technical clips per step")
    train_command.add_argument("--replay-batch", type=positive, default=2, help="replay clips per step")
    train_command.add_argument("--no-bucket", action="store_true",
                               help="batch clips in shuffled order instead of by cached frame count")
    train_command.add_argument("--max-frames", type=positive,
                               help="frames a bucketed batch may hold, as its clips times its longest clip's cached "
                                    "frames: long clips then ride in smaller batches")
    train_command.add_argument("--half-cache", action="store_true",
                               help="hold cached block inputs as float16, widened on use: at K=8 the cache takes 92 MB "
                                    "of RAM per hour of audio instead of 184 MB; replay clips keep 184 MB per hour "
                                    "more, the base's F32 hidden states, either way")
    train_command.add_argument("--cache-dir", type=Path,
                               help="keep every clip's cached tensors in this directory and reuse them in later runs: "
                                    "per hour of audio at K=8, 184 MB of block inputs, or 92 MB with --half-cache, "
                                    "and for replay clips 184 MB of hidden states")
    train_command.add_argument("--on-disk", action="store_true",
                               help="with --cache-dir: leave the cached tensors in its files and read a clip's at "
                                    "each use, so memory does not grow with the hours of audio")
    train_command.add_argument("--progress", type=positive, default=PROGRESS_STEPS,
                               help="steps between progress lines: loss, KL, learning rate and clips per second")
    train_command.add_argument("--kl-weight", type=fraction, default=0.2, help="weight of the replay KL")
    train_command.add_argument("--word-risk", type=positive,
                               help="add this many times the two-sequence expected word edits to CTC loss")
    train_command.add_argument("--replay-temperature", type=temperature, default=1.0,
                               help="divide the base's logits by this in the replay KL; below 1 sharpens the target")
    train_command.add_argument("--warmup", type=fraction, default=0.1, help="fraction of steps spent warming up")
    train_command.add_argument("--weight-decay", type=float, default=0.0)
    train_command.add_argument("--max-grad-norm", type=float, default=1.0)
    train_command.add_argument("--seed", type=int, default=20261218)
    train_command.add_argument("--device", choices=DEVICES, default="cpu")
    train_command.add_argument("--threads", type=positive, default=4, help="PyTorch CPU threads")
    train_command.add_argument("--initial-run", type=Path,
                               help="start from a verified run of the same blocks with a new optimizer")
    train_command.add_argument("--resume", action="store_true", help="continue the run in --out from its state.pt")
    train_command.add_argument("--out", type=Path, required=True, help="run directory; new or empty unless --resume")
    mean_command = commands.add_parser("mean", help="write a run whose tensors are the mean of several runs'")
    mean_command.add_argument("--runs", type=Path, nargs="+", required=True, help="complete run directories")
    mean_command.add_argument("--out", type=Path, required=True, help="new run directory")
    export_command = commands.add_parser("export", help="write the run's tensors into a copy of the pinned GGUF")
    export_command.add_argument("--run", type=Path, required=True, help="a complete `full.py train` run directory")
    export_command.add_argument("--base-gguf", type=Path, required=True, help="the pinned Granite Q8_0 GGUF")
    switched_command = commands.add_parser(
        "switched", help="write the pinned GGUF followed by a second copy of the tensors an exported run changed")
    switched_command.add_argument("--run", type=Path, required=True, help="a run directory after `full.py export`")
    switched_command.add_argument("--base-gguf", type=Path, required=True, help="the pinned Granite Q8_0 GGUF")
    decode_command = commands.add_parser("decode", help="write each manifest row's greedy CTC text")
    decode_command.add_argument("--manifest", type=Path, required=True, help="rows with id and audio identity")
    decode_command.add_argument("--output", type=Path, required=True, help="new JSONL of id and text")
    weights = decode_command.add_mutually_exclusive_group(required=True)
    weights.add_argument("--run", type=Path, help="a complete `full.py train` run directory")
    weights.add_argument("--stock", action="store_true", help="IBM's checkpoint as it is")
    decode_command.add_argument("--batch", type=positive, default=8, help="clips per padded batch")
    decode_command.add_argument("--device", choices=DEVICES, default="cpu")
    decode_command.add_argument("--threads", type=positive, default=4, help="PyTorch CPU threads")
    decode_command.add_argument("--half", action="store_true",
                                help="run the model in float16; the text can differ from float32's")
    decode_command.add_argument("--lattice", type=Path,
                                help="new directory for each row's ID.npz: the top tokens of every frame for beam.py")
    decode_command.add_argument("--top", type=positive, default=24, help="tokens a lattice keeps per frame")
    args = parser.parse_args(argv)
    try:
        if args.command == "map":
            return 0 if prove(args) else 1
        if args.command == "train":
            run(args)
        elif args.command == "decode":
            decode(args)
        elif args.command == "mean":
            mean_runs(args.runs, args.out)
        elif args.command == "export":
            export_run(args.run, args.base_gguf)
        else:
            switched_run(args.run, args.base_gguf)
    except Refused as error:
        print(f"full.py: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
