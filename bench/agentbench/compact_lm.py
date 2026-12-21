"""Lossless, memory-mapped representation of beam.estimate for offline recognition.

    ab compact_lm pack SOURCE.npz NOTICE OUTPUT.npz
    ab compact_lm verify SOURCE.npz NOTICE OUTPUT.npz

Pass CompactLM(path) to beam.Fusion in place of beam.LM. No original table, decompression or reconstruction
of a full column is needed to score. Probabilities, backoff weights and the source notice are copied intact.
"""

import argparse
import hashlib
import json
from bisect import bisect_left
from pathlib import Path

import beam
import numpy as np

BLOCK = 64


def _index(first):
    """One directory entry per BLOCK parents. Consecutive rows share the last child pointer.

    Most rows fit in byte offsets from their first pointer. A negative directory entry instead
    indexes a row of absolute pointers by its bitwise complement. Include the end pointer even
    at a block boundary, so either representation needs only one directory lookup per parent.
    """
    parents = len(first) - 1
    blocks = (parents + BLOCK - 1) // BLOCK
    directory = first[:-1:BLOCK].astype(np.int32)
    starts = np.arange(blocks) * BLOCK
    large = first[np.minimum(starts + BLOCK, parents)] - directory > 255
    wide = np.empty((np.count_nonzero(large), BLOCK + 1), np.uint32)
    delta = np.empty((blocks, BLOCK + 1), np.uint8)
    # Partition only at pack time. Bound temporary storage even for multi-million-node tries.
    offsets = np.arange(BLOCK + 1)
    at = 0
    for i in range(0, blocks, 4096):
        section = slice(i, i + 4096)
        rows = first[np.minimum(starts[section, None] + offsets, parents)]
        mask = large[section]
        size = np.count_nonzero(mask)
        if size:
            wide[at:at + size] = rows[mask]
            directory[section][mask] = ~np.arange(at, at + size)
            at += size
            rows[mask] = 0
        delta[section] = rows - rows[:, :1]
    return {'directory': directory, 'delta': delta, 'wide': wide}


def _parents(first, bow):
    """Omit childless histories with a positive-zero backoff, never the token nodes themselves.

    The bitmap covers the original node numbers. A rank per 64 nodes locates the first stored
    parent in the block. The final child pointer survives even when the last block is all leaves.
    """
    keep = np.empty(len(first), dtype=bool)
    keep[-1] = True
    active = keep[:-1]
    np.not_equal(first[1:], first[:-1], out=active)
    active |= bow != 0
    active |= np.signbit(bow)
    blocks = (len(bow) + BLOCK - 1) // BLOCK
    # Keep dense rows when the backoff savings alone would not pay for both arrays and their headers.
    if (len(bow) - np.count_nonzero(active)) * bow.itemsize <= blocks * 12 + 1024:
        return first, {'bow': bow}
    mask = np.zeros(blocks, '<u8')
    bits = np.packbits(active, bitorder='little')
    mask.view(np.uint8)[:len(bits)] = bits
    rank = np.zeros(blocks, np.uint32)
    preceding = active[:(blocks - 1) * BLOCK].reshape(-1, BLOCK)
    np.cumsum(preceding.sum(1, dtype=np.uint32), out=rank[1:])
    return first[keep], {'bow': bow[active], 'mask': mask, 'rank': rank}


def _validate(source):
    """Certify suffix closure before dropping back. Each suffix must be the same token under
    the parent's suffix. Strictly sorted siblings make this child unique, even in a pruned trie.
    """
    model = beam.LM(source)
    sizes = model.meta['ngrams']
    first, token, back = model.first, model.token, model.back
    if (model.order < 2 or len(sizes) != model.order or sizes[0] != model.vocab or
            model.inner != 1 + sum(sizes[:-1]) or len(first) != model.inner + 1 or
            not len(token) == len(back) == len(model.logp) == 1 + sum(sizes) < 2**31 or
            first.dtype != np.uint32 or back.dtype != np.uint32 or token.dtype.kind != 'u'):
        raise ValueError('inconsistent language model dimensions')
    # Root, unigrams and each successive order must partition the nodes in breadth-first order.
    boundaries = np.cumsum([1, *sizes])
    if (first[0] != 1 or not np.array_equal(first[boundaries[:-1]], boundaries[1:]) or
            np.any(first[1:] < first[:-1]) or
            not np.array_equal(token[1:model.vocab + 1], np.arange(model.vocab)) or
            back[:model.vocab + 1].any()):
        raise ValueError('invalid root, unigram or child range')
    for start in range(1, model.inner, 65536):
        stop = min(start + 65536, model.inner)
        lo, hi = first[start], first[stop]
        if lo == hi:
            continue
        ids = token[lo:hi]
        unsorted = ids[1:] <= ids[:-1]
        # Adjacent children of different parents need not be sorted relative to one another.
        cuts = first[start:stop + 1]
        cuts = cuts[(cuts > lo) & (cuts < hi)]
        unsorted[cuts - lo - 1] = False
        if unsorted.any() or ids.max() >= model.vocab:
            raise ValueError('invalid or duplicate child token')
        parent = np.repeat(back[start:stop], np.diff(first[start:stop + 1]))
        suffix = back[lo:hi]
        if (np.any(parent >= model.inner) or np.any(suffix < first[parent]) or
                np.any(suffix >= first[parent + 1]) or not np.array_equal(ids, token[suffix])):
            raise ValueError('inconsistent suffix link')


def _notice(source: Path, notice: Path) -> bytes:
    with source.open('rb') as file:
        pin = hashlib.file_digest(file, 'sha256').hexdigest()
    return (f'Lossless index packing of {source.name}, SHA-256 {pin}. Original data terms unchanged.\n\n'.encode()
            + notice.read_bytes())


def pack(source: Path, notice: Path, output: Path):
    arrays = beam.mapped(source)
    _validate(arrays)
    first, packed = _parents(arrays['first'], arrays['bow'])
    packed.update(_index(first))
    for key in ('token', 'logp', 'meta'):
        packed[key] = arrays[key]
    packed['notice'] = np.frombuffer(_notice(source, notice), dtype=np.uint8)
    with output.open('xb') as file:
        np.savez(file, **packed)


class CompactLM:
    """A state holds the nonempty suffix nodes, shortest first. Its last node uniquely identifies it."""

    def __init__(self, path: Path):
        arrays = beam.mapped(path)
        self.meta = json.loads(str(arrays['meta']))
        self.vocab = self.meta['vocab']
        self.start = (1 + self.meta['bos'],)
        self.eos = self.meta['eos']
        self.token = arrays['token'].view(np.ndarray)
        self.logp = arrays['logp'].view(np.ndarray)
        self.bow = arrays['bow'].view(np.ndarray)
        self.inner = 1 + sum(self.meta['ngrams'][:-1])
        self.mask = arrays['mask'].view(np.ndarray) if 'mask' in arrays else None
        self.rank = arrays['rank'].view(np.ndarray) if self.mask is not None else None
        # NPZ members need not be aligned. A typed memoryview cannot index their '=i'/'=I' formats.
        self.directory = arrays['directory'].view(np.ndarray)
        self.delta = memoryview(arrays['delta'])
        self.wide = arrays['wide'].view(np.ndarray)
        self.cache = {}

    def _slot(self, node):
        if self.mask is None:
            return node
        block, pos = divmod(node, BLOCK)
        mask, bit = int(self.mask[block]), 1 << pos
        if not mask & bit:
            return -1
        return int(self.rank[block]) + (mask & (bit - 1)).bit_count()

    def _bounds(self, slot):
        row, pos = divmod(slot, BLOCK)
        start = int(self.directory[row])
        if start < 0:
            return int(self.wide[~start, pos]), int(self.wide[~start, pos + 1])
        return start + self.delta[row, pos], start + self.delta[row, pos + 1]

    def score(self, state, token):
        key = state[-1] * self.vocab + token
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        # All shorter suffixes must exist. Stop on the first miss and charge backoff in the
        # original order. A highest-order hit supplies a score, but is never a future context.
        node = 1 + token
        after = [node]
        penalty = 0.0
        for i, parent in enumerate(state):
            slot = self._slot(parent)
            if slot >= 0:
                low, high = self._bounds(slot)
                child = bisect_left(self.token, token, low, high)
                if child < high and self.token[child] == token:
                    node = child
                    if node < self.inner:
                        after.append(node)
                    continue
            for j in range(len(state) - 1, i - 1, -1):
                backoff = slot if j == i else self._slot(state[j])
                if backoff >= 0:
                    penalty += float(self.bow[backoff])
            break
        if len(self.cache) >= beam.CACHE:
            self.cache.clear()
        hit = float(self.logp[node]) + penalty, tuple(after)
        self.cache[key] = hit
        return hit


def _verify_parents(first, bow, packed):
    """Reconstruct the omission decision from the stored bits, independently of the size heuristic."""
    if 'mask' not in packed and 'rank' not in packed:
        return first, bow
    blocks = (len(bow) + BLOCK - 1) // BLOCK
    mask, rank = packed.get('mask'), packed.get('rank')
    if (mask is None or rank is None or mask.shape != (blocks,) or rank.shape != (blocks,) or
            mask.dtype != '<u8' or rank.dtype != np.uint32):
        raise ValueError('invalid sparse parent index')
    bits = np.unpackbits(mask.view(np.uint8), bitorder='little')
    counts = bits.reshape(-1, BLOCK).sum(1)
    if rank[0] or np.any(bits[len(bow):]) or not np.array_equal(rank[1:], np.cumsum(counts[:-1])):
        raise ValueError('different parent ranks')
    active = bits[:len(bow)].view(np.bool_)
    if np.any((first[1:] != first[:-1]) & ~active) or np.any(bow[~active].view(np.uint8)):
        raise ValueError('different child interval or backoff at omitted parent')
    return first[np.append(active, True)], bow[active]


def verify(source: Path, notice: Path, output: Path):
    """Compare every child interval, probability bit and suffix of a converted model."""
    original = beam.mapped(source)
    _validate(original)
    packed = beam.mapped(output)
    if packed['notice'].tobytes() != _notice(source, notice):
        raise ValueError('different source or notice')
    first, bow = _verify_parents(original['first'], original['bow'], packed)
    for key in ('token', 'logp', 'bow', 'meta'):
        a = bow if key == 'bow' else original[key]
        b = packed[key]
        if a.shape != b.shape or a.dtype != b.dtype or memoryview(a).cast('B') != memoryview(b).cast('B'):
            raise ValueError(f'different {key} column')
    directory, delta, wide = (packed[k].view(np.ndarray) for k in ('directory', 'delta', 'wide'))
    blocks = (len(first) - 2) // BLOCK + 1
    if (directory.shape != (blocks,) or delta.shape != (blocks, BLOCK + 1) or wide.ndim != 2 or
            wide.shape[1] != BLOCK + 1 or directory.dtype != np.int32 or delta.dtype != np.uint8 or
            wide.dtype != np.uint32):
        raise ValueError('invalid child directory')
    for i in range(0, blocks, 4096):
        starts = directory[i:i + 4096]
        rows = starts[:, None].astype(np.int64) + delta[i:i + 4096]
        mask = starts < 0
        if mask.any():
            index = ~starts[mask]
            if index.max() >= len(wide):
                raise ValueError('invalid wide row')
            rows[mask] = wide[index]
        indices = np.arange(i, i + len(rows))[:, None] * BLOCK + np.arange(BLOCK + 1)
        if not np.array_equal(rows, first[np.minimum(indices, len(first) - 1)]):
            raise ValueError('different child interval')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('pack', 'verify'))
    parser.add_argument('source', type=Path)
    parser.add_argument('notice', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.action == 'pack':
        pack(args.source, args.notice, args.output)
    else:
        verify(args.source, args.notice, args.output)
    print(f'{args.action}: {args.output.stat().st_size} bytes for {args.source.stat().st_size} source bytes.')
