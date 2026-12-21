"""W11 research: choose between greedy and the ordinary routes beam on an open Granite lattice.

    ab word_tail {general,accents,noise} LATTICE_DIRECTORY OUTPUT.jsonl

Keep greedy if the beam deletes a lexical token or changes the digit or polarity tokens. For other
lexical changes, check the acoustic probability of at least two more words than the beam proposed.
This upper bound is conditional on the retained frame scores, not a probability that the transcript
actually omits a phrase. No acoustic inference, reference comparison or text rewriting here.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path

import beam
import full
import numpy as np
import wave8
from rapidfuzz.distance import Levenshtein

from voiceour_bench.paired_gate import _deletion_tokens

MANIFESTS = {
    "general": "2cb3f48a0440ac73f7f76dc5f487d0034e9e11a9fcf843c804a26ca6990c7cfd",
    "accents": "e70f79739e092887c1e3b8d2309ed06492323bd936d2e2eed13e3c510f33b97d",
    "noise": "8eeb8a0107dfd4447c9c2518a20c197a35a3fcade48f5554c8b644dcfb3526f4",
}
PROTECTED = re.compile(r"\d|^(?:not|without|never|no|cannot|except|unless|neither|nor)$|n't$")
LIMIT = 0.01
OUTSIDE, WORD, APOSTROPHE, SUFFIX = range(4)


def consume(state: int, piece: str) -> tuple[int, int]:
    """The paired gate counts alphanumerics with at most one internal apostrophe per word."""
    count = 0
    for char in piece:
        if char.isalnum():
            count += state == OUTSIDE
            state = SUFFIX if state in (APOSTROPHE, SUFFIX) else WORD
        elif char in "'’" and state == WORD:
            state = APOSTROPHE
        else:
            state = OUTSIDE
    return state, count


def transitions(tokenizer: dict) -> np.ndarray:
    """For each raw token and prior lexer state, the resulting state and number of words begun."""
    vocab = tokenizer["model"]["vocab"]
    silent = {t["id"] for t in tokenizer["added_tokens"] if t["special"]}
    table = np.empty((len(vocab), 4, 2), dtype=np.intp)
    for piece, token in vocab.items():
        if token in silent:
            piece = ""
        elif re.fullmatch(r"<0x[0-9A-Fa-f]{2}>", piece):
            byte = int(piece[3:5], 16)
            if byte >= 128:
                # A UTF-8 scalar may cross several tokens. Charge the whole path to the upper tail.
                table[token] = (OUTSIDE, -1)
                continue
            piece = chr(byte)
        else:
            piece = piece.replace("▁", " ")
        table[token] = [consume(state, piece) for state in range(4)]
    return table


def upper_tail(ids: np.ndarray, logp: np.ndarray, table: np.ndarray, cutoff: int) -> float:
    """Sum all CTC paths reaching `cutoff` words or an unresolved byte, counting either event only once.

    Keep probability by previous raw token, lexer state and word count saturated at cutoff. A repeat
    stays in the same lexer/count cell. Every other token uses the lexer, including a blank (empty
    piece) which resets CTC repetition. Sum on either side of the repeat column to avoid subtracting
    nearly equal probabilities. The extra column represents an absent previous token.
    """
    width = cutoff + 1
    k = ids.shape[1]
    counts = np.arange(width)
    columns = np.arange(k)
    offset = (columns * 4 * width)[:, None, None]
    previous = np.full(len(table), k, dtype=np.intp)
    mass = np.zeros((k + 1, 4, width))
    mass[0, OUTSIDE, 0] = 1.0
    left, right = np.zeros_like(mass), np.zeros_like(mass)
    scores = logp.astype(np.float64, copy=False)
    prob = np.exp(scores - np.logaddexp.reduce(scores, axis=1, keepdims=True))
    for t, (labels, p) in enumerate(zip(ids, prob, strict=True)):
        same = previous[labels]
        if t:
            previous[ids[t - 1]] = k
        previous[labels] = columns
        np.cumsum(mass[:k], axis=0, out=left[1:])
        np.cumsum(mass[k - 1:0:-1], axis=0, out=right[:k - 1][::-1])
        entering = left[same] + right[same]
        state, delta = table[labels].transpose(2, 0, 1)
        delta[delta < 0] = cutoff
        dest = offset + state[:, :, None] * width + np.minimum(counts + delta[:, :, None], cutoff)
        following = np.bincount(dest.ravel(), weights=entering.ravel(), minlength=k * 4 * width)
        mass[:k] = (following.reshape(k, 4, width) + mass[same]) * p[:, None, None]
    return float(mass[:, :, cutoff].sum())


def choose(greedy: str, candidate: str, ids: np.ndarray, logp: np.ndarray,
           table: np.ndarray) -> tuple[str, float | None]:
    """Keep either complete reading. A missing tail means the lexical comparison decided it."""
    before, after = _deletion_tokens(greedy), _deletion_tokens(candidate)
    if before == after:
        return candidate, None
    if ([s for s in before if PROTECTED.search(s)] != [s for s in after if PROTECTED.search(s)]
            or any(edit.tag == "delete" for edit in Levenshtein.editops(before, after))):
        return greedy, None
    risk = upper_tail(ids, logp, table, len(after) + 2)
    return (candidate if risk <= LIMIT else greedy), risk


def replay(cohort: str, folder: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError(output)
    manifest, lm = wave8.COHORTS[cohort], beam.ROOT / "tokens-routes.npz"
    for path, expected in ((manifest, MANIFESTS[cohort]), (lm, wave8.FROZEN["lm_sha256"]),
                           (beam.TOKENIZER, full.CHECKPOINT_SHA256["tokenizer.json"])):
        if full.file_sha256(path) != expected:
            raise ValueError(f"different input: {path.name}")
    rows, paths = beam.lattices(folder, manifest)
    tokenizer = json.loads(beam.TOKENIZER.read_bytes())
    table, text = transitions(tokenizer), full.detokenizer(tokenizer)
    fusion = beam.Fusion(beam.LM(beam.mapped(lm)), 0.2, 0.0, 1.0, *beam.tables(tokenizer))
    results, pin = [], hashlib.sha256()
    for row, path in zip(rows, paths, strict=True):
        pin.update(full.file_sha256(path).encode())
        with np.load(path) as lattice:
            ids, logp = lattice["ids"], lattice["logp"]
        if (ids.ndim != 2 or not len(ids) or ids.shape != logp.shape or ids.shape[1] != 24
                or ids.dtype.kind not in "ui" or ids.min() < 0 or ids.max() >= len(table)
                or (np.diff(np.sort(ids, axis=1), axis=1) == 0).any()
                or not np.isfinite(logp).all() or (logp[:, 1:] > logp[:, :-1]).any()):
            raise ValueError(f"expected 24 distinct labels in decreasing probability order: {path.name}")
        greedy = text(beam.greedy(ids))
        proposal = text(beam.search(beam.frames(ids, logp, -12.0), 16, fusion))
        selected, risk = choose(greedy, proposal, ids, logp, table)
        results.append({"id": row["id"], "text": selected, "greedy": greedy, "beam": proposal, "upper_tail": risk})
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as stream:
        for item in results:
            print(json.dumps(item, allow_nan=False), file=stream)
    print(cohort, len(results), "recordings; ordered lattice digest", pin.hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cohort", choices=MANIFESTS)
    parser.add_argument("lattice", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    replay(args.cohort, args.lattice, args.output)
