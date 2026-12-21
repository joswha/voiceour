"""Optional CPU accelerator for offline experiments over saved CTC lattices.

Build fast_beam.cpp with floating-point contraction off (docs/benchmarks.md). Load one Kernel per
worker. Pass all scorers for a recording together: the probability and offer tables are shared.
A scorer is None or a deterministic beam.search scorer with immutable, hashable states. Equality
must imply identical future moves. The kernel never interprets or approximates a scorer's rules.
"""

import ctypes as C
import math
from operator import index
from pathlib import Path

import beam
import numpy as np

_STEP = C.CFUNCTYPE(C.c_int, C.c_int, C.c_int, C.POINTER(C.c_double))


class Kernel:
    def __init__(self, library: Path):
        run = C.CDLL(str(library.resolve())).prefix_search
        run.restype = C.c_int
        run.argtypes = [C.c_int, C.c_int, C.c_void_p, C.c_void_p, C.c_void_p, C.c_int, C.c_int, _STEP, C.c_void_p]
        self._run = run

    def search(self, ids, logp, width, scorers, floor=-math.inf):
        """Return one token list per scorer, in order, as beam.search over beam.frames would."""
        beam.watch()
        if ids.ndim != 2 or ids.shape != logp.shape or not ids.shape[1] or ids.dtype.kind not in 'iu':
            raise ValueError('expected matching frames by labels tables and integer token ids')
        frames, columns = ids.shape
        width = index(width)
        # Bound both frontier sizes and the total possible number of nodes by the kernel's signed index.
        if width < 1 or max(frames, 1) * (columns + 1) * width >= 2**31:
            raise ValueError('invalid beam dimensions')
        vocab = 1 + int(ids.max(initial=0))
        if vocab > 65536 or ids.min(initial=0) < 0:
            raise ValueError('CTC token outside uint16')
        labels = np.require(ids, dtype=np.uint16, requirements=('C', 'A'))
        probabilities = np.exp(np.ascontiguousarray(logp, dtype=np.float64))
        if not np.isfinite(probabilities).all():
            raise ValueError('invalid label probability')
        offer = np.ascontiguousarray(logp >= floor)
        offer[:, 0] = True
        output = np.empty(frames, np.uint16)
        args = frames, columns, labels.ctypes.data, probabilities.ctypes.data, offer.ctypes.data, width, vocab
        return [self._decode(args, output, scorer) for scorer in scorers]

    def _decode(self, args, output, scorer):
        if scorer is None:
            step = _STEP()
        else:
            states = [scorer.start]
            indices = {scorer.start: 0}
            errors = []

            def advance(i, token, gain):
                try:
                    if token < 0:
                        gain[0] = scorer.end(states[i])
                        return 0
                    gain[0], state = scorer.extend(states[i], token)
                    j = indices.setdefault(state, len(states))
                    if j == len(states):
                        states.append(state)
                    return j
                except BaseException as error:
                    # ctypes would print the exception and pass an undefined value to C. Reraise on return.
                    errors.append(error)
                    return -1

            step = _STEP(advance)
        length = self._run(*args, step, output.ctypes.data)
        if length == -1:
            raise errors[0]
        if length == -2:
            raise MemoryError('CTC prefix search')
        if length < 0:
            raise beam.Refused(f'frame {-3 - length} leaves no alignment possible')
        return output[:length].tolist()
