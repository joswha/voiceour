"""Offline top-label extraction for batches from the CUDA research encoder, not the app decoder."""

from operator import index

import numpy as np


def lattices(scores, lengths, top=24):
    """Return full.lattice's arrays for each unpadded clip, and the number of rows requiring CPU tie resolution.

    Use the original float32 log probabilities. CPU and CUDA can order ties differently, including ties
    across the last retained position. Keep one extra score to detect that case *before* rounding to half.
    Only tied frames need their full vocabulary sent to the CPU. Input shape: (batch, time, vocabulary).
    """
    import torch

    batch, frames, vocab = scores.shape
    top = index(top)
    if not 0 < top <= vocab <= 65536:
        raise ValueError('expected a positive top count and a vocabulary that fits uint16')
    if len(lengths) != batch or any(not 0 <= index(n) <= frames for n in lengths):
        raise ValueError('expected one valid length per clip')
    logp = scores.detach().float().log_softmax(-1)
    selected = logp.topk(min(vocab, top + 1))
    values = selected.values.cpu().numpy()
    ids = selected.indices[..., :top].to(torch.int32).cpu().numpy().astype(np.uint16)
    tied = (values[..., 1:] == values[..., :-1]).any(axis=-1)
    for mask, n in zip(tied, lengths, strict=True):
        mask[n:] = False
    rows = np.flatnonzero(tied)
    if len(rows):
        indices = torch.as_tensor(rows, device=logp.device)
        exact = logp.view(-1, vocab).index_select(0, indices).cpu().topk(top)
        ids.reshape(-1, top)[rows] = exact.indices.numpy()
        values[tied, :top] = exact.values.numpy()
    kept = values[..., :top].astype(np.float16)
    return [(ids[i, :n], kept[i, :n]) for i, n in enumerate(lengths)], len(rows)
