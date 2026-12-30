"""Sparse token-duration transducer loss for offline training (PyTorch 2.11, not used by the app).

Build tdt_posterior.cpp as for fast_beam.cpp. Pass Kernel(path) as solve. The first pass finds expected
counts over all alignments; the second computes gradients only at the nodes with appreciable mass.
The mixed path rounds the first pass's matrix inputs only. The reported loss has a first-order correction;
the gradient still uses approximate counts. Use mixed=False and drop=0 as the full-precision comparison.
"""

import ctypes as C
import math
from operator import index
from pathlib import Path

import numpy as np
import torch

_CHUNK = 8192


def _wide_product(x, weight):
    """FP16 inputs and FP32 accumulation. The CPU path checks rounding, not speed."""
    if x.is_cuda:
        return torch.mm(x, weight, out_dtype=torch.float32)
    return x.float() @ weight.float()


class _WideGradient(torch.autograd.Function):
    @staticmethod
    def forward(ctx, x, weight):
        ctx.save_for_backward(x, weight)
        return torch.nn.functional.linear(x, weight)

    @staticmethod
    @torch.autograd.function.once_differentiable
    def backward(ctx, upstream):
        x, weight = ctx.saved_tensors
        # Scale before narrowing so small derivatives survive. Undo the exact power of two in FP32.
        delta = (upstream.reshape(-1, weight.shape[0]) * 1024).half()
        dx = dw = None
        if ctx.needs_input_grad[0]:
            dx = _wide_product(delta, weight.half()).mul_(1 / 1024).view_as(x)
        if ctx.needs_input_grad[1]:
            dw = _wide_product(delta.t(), x.reshape(-1, weight.shape[1]).half()).mul_(1 / 1024)
        return dx, dw


class GradientLinear(torch.nn.Module):
    """Replace a bias-free encoder projection for training; reuse its parameter and state-dict key.

    Forward stays in FP32. Only gradient products use tensor cores. As in the pilot, clip with
    error_if_nonfinite=True before the optimizer step: scaled derivatives must fit in FP16.
    """

    def __init__(self, layer: torch.nn.Linear):
        super().__init__()
        if layer.bias is not None or layer.weight.dtype != torch.float32:
            raise ValueError('expected a bias-free float32 projection')
        self.weight = layer.weight

    def forward(self, x):
        if x.dtype != torch.float32 or torch.is_autocast_enabled(x.device.type):
            raise ValueError('the forward pass requires float32')
        return _WideGradient.apply(x, self.weight)


class Kernel:
    def __init__(self, library: Path):
        run = C.CDLL(str(library.resolve())).tdt_posterior
        run.restype = C.c_double
        run.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_void_p]
        self._run = run

    def __call__(self, cells):
        frames, width, columns = cells.shape
        if columns != 7 or not cells.size or cells.size >= 2**31:
            raise ValueError('expected frames by histories by seven scores')
        cells = np.require(cells, np.float32, requirements=('C', 'A'))
        if not np.isfinite(cells).all():
            raise FloatingPointError('non-finite transducer scores')
        counts = np.empty_like(cells)
        total = self._run(cells.ctypes.data, frames, width - 1, counts.ctypes.data)
        if not math.isfinite(total):
            raise FloatingPointError('no finite transducer likelihood')
        return total, counts


def _batch(enc, frames, targets, blank):
    if not len(frames) == len(targets) == len(enc) or len(frames) == 0:
        raise ValueError('expected one frame count and one target per clip')
    sizes = [index(n) for n in frames]
    if min(sizes) < 1 or max(sizes) > enc.size(1):
        raise ValueError('invalid length of encoded clip')
    widths = [len(t) + 1 for t in targets]
    cuts = np.cumsum([0, *(n * w for n, w in zip(sizes, widths, strict=True))])
    history = torch.full((len(frames), max(widths)), blank, dtype=torch.long)
    positions = np.empty((4, cuts[-1]), dtype=np.int64)
    for i, (n, w, target) in enumerate(zip(sizes, widths, targets, strict=True)):
        if any(not 0 <= index(t) < blank for t in target):
            raise ValueError('the target must contain only non-blank labels')
        history[i, 1:w] = torch.as_tensor(target, dtype=torch.long)
        clip, frame, prefix, follow = positions[:, cuts[i]:cuts[i + 1]].reshape(4, n, w)
        clip.fill(i)
        frame[:] = np.arange(n)[:, None]
        prefix[:] = np.arange(w)
        follow[:, :-1] = target
        follow[:, -1] = blank
    return history.to(enc.device), torch.from_numpy(positions).to(enc.device), cuts


def _pick(labels, jumps, follow, blank):
    logp = labels.log_softmax(-1)
    return torch.cat((logp[:, blank:], logp.gather(1, follow[:, None]), jumps.log_softmax(-1)), 1)


@torch.no_grad()
def _first(head, enc, dec, positions, blank, mixed):
    # Fold the bias into the product and keep both output matrices contiguous for log_softmax.
    weight = torch.cat((head.weight, head.bias[:, None]), dim=1)
    pad = -weight.size(1) % 8
    if pad:
        weight = torch.nn.functional.pad(weight, (0, pad))
    if mixed:
        weight = weight.half()
    labels, jumps = weight[:blank + 1].t(), weight[blank + 1:].t()

    product = _wide_product if mixed else torch.mm

    chunks = []
    for i, t, j, follow in positions.split(_CHUNK, dim=1):
        x = torch.nn.functional.pad((enc[i, t] + dec[i, j]).relu_(), (0, 1 + pad), value=1.)
        if mixed:
            x = x.half()
        chunks.append(_pick(product(x, labels), product(x, jumps), follow, blank))
    return torch.cat(chunks).cpu().numpy()


def _select(solved, cuts, drop):
    """Keep the most visited nodes. The discarded mass is bounded separately for each clip."""
    kept, used, lost = [], [], 0.
    for i, (_, counts) in enumerate(solved):
        flat = counts.reshape(-1, 7)
        mass = flat[:, :2].sum(axis=1, dtype=np.float64)
        order = np.argsort(mass, kind='stable')
        cumulative = np.cumsum(mass[order])
        cut = np.searchsorted(cumulative, drop, side='right')
        if cut:
            lost = max(lost, float(cumulative[cut - 1]))
        selected = np.sort(order[cut:])
        kept.append(cuts[i] + selected)
        used.append(flat[selected])
    return np.concatenate(kept), np.concatenate(used), lost


def likelihood(net, enc, frames, targets, solve, pool=None, drop=1e-3, *, mixed=True):
    """Return summed NLL, the tensor to backpropagate instead, and sparsity counts.

    `enc` is the projected float32 encoder output, `frames` its unpadded lengths, `targets` lists of
    label indices. The decoder takes blank-prefixed histories. The joint head projects their sum after
    ReLU to labels, a final blank, and five durations. Train outside autocast. `pool` may be a thread pool.
    """
    blank = net.config.blank_token_id
    head = net.joint.head
    if head.out_features != blank + 6 or head.bias is None or not 0 <= drop < 1:
        raise ValueError('expected a five-duration head with bias and 0 <= drop < 1')
    if enc.dtype != torch.float32 or head.weight.dtype != torch.float32 or torch.is_autocast_enabled(enc.device.type):
        raise ValueError('the gradient pass requires float32')
    history, positions, cuts = _batch(enc, frames, targets, blank)
    dec = net.decoder(history)
    cells = _first(head, enc, dec, positions, blank, mixed)
    clips = (cells[cuts[i]:cuts[i + 1]].reshape(n, -1, 7) for i, n in enumerate(frames))
    solved = list(map(solve, clips) if pool is None else pool.map(solve, clips))
    chosen, used, lost = _select(solved, cuts, drop)
    i, t, j, follow = positions[:, torch.from_numpy(chosen).to(enc.device)]
    logits = head(torch.relu(enc[i, t] + dec[i, j]))
    fine = _pick(logits[:, :blank + 1], logits[:, blank + 1:], follow, blank)
    total = math.fsum(value for value, _ in solved)
    if mixed:
        # d log P / d log p(arc) = expected arc count. No derivative through those counts.
        delta = fine.detach().cpu().numpy().astype(np.float64) - cells[chosen]
        total += float((used * delta).sum())
    surrogate = -(fine * torch.from_numpy(used).to(enc.device)).sum()
    return -total, surrogate, {'nodes': len(cells), 'kept': len(chosen), 'lost': lost}
