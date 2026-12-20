#!/usr/bin/env python3
"""Decode dumped CTC posteriors by prefix beam search, alone or fused with a token n-gram language model.

    uv --no-config run --project bench --with tokenizers==1.0.0 python bench/agentbench/beam.py build-lm
        [--mix base|wide|routes|apart] [--output LM.npz] [--order 4] [--cutoffs 1 2 3 3] [--jobs 4]
    uv --no-config run --project bench python bench/agentbench/beam.py build-spelling
    uv --no-config run --project bench python bench/agentbench/beam.py decode --lattice DIR --manifest FILE
        --output OUT.jsonl [--lm FILE [--spelling]] [--alpha A] [--beta B] [--gamma G] [--beam N] [--floor F] [--jobs J]
    uv --no-config run --project bench python bench/agentbench/beam.py tune --lattice DIR --manifest FILE
        --instrument dev|general --lm FILE --output OUT.json [--texts OUT.jsonl] [--alphas A...] [--betas B...]
        [--gammas G...] [--beams N...] [--floor F] [--jobs J]

Run from the repository root. Nothing here runs a recognizer: a lattice is a recording's frame posteriors as another
tool dumped them, `<row id>.npz` holding `ids` (frames x K token ids, the most probable first) and `logp` (their
natural-log probabilities) at 12.44 frames a second. `build-lm` alone reads the network, for the pinned text, and
needs the `tokenizers` package; `decode` and `tune` read local files with numpy and the standard library. `--jobs`
is the number of processes; `build-lm` also gives the tokenizer that many threads. Every process checks, at each
chunk or recording, the most memory it has held and stops with an error above LIMIT, 6 GB.

Search. `search` is CTC prefix beam search. A prefix is a token sequence, and its acoustic score is the summed
probability of every alignment of the frames that collapses to it, so it is not the greedy path, which is one
alignment: without a model and with a beam of 1 the two agree whenever every frame gives one token more than three
quarters of its mass, and flatter frames can part them. A token outside a frame's K is impossible in that frame.
`--floor` also keeps a listed token below that log-probability from being proposed there, the frame's best
excepted; it bounds the work and not the result where the acoustics are sure. Prefixes are ranked by

    log P_ctc(prefix) + alpha * log P_lm(prefix) + beta * words + gamma * tokens

and at the last frame by that plus alpha * log P_lm(the text ends here). A word is a token that opens with the
tokenizer's word mark. Both bonuses exist because the model charges every token and neither alone served both
recognizers: on the W6 lattices the fine-tuned one needed the per-token bonus on general speech and the stock one
the per-word bonus on dictation. A special token is outside the model: it costs and earns nothing and leaves the
context as it was. With `--lm`, alpha, beta and gamma default to FUSION; without it to 0, the acoustic search.
`--beam 0` writes the greedy path, and every transcript is detokenized as `full.py decode` does.

`decode --spelling` also scores completed English words during search. It charges an unlisted word 2.7 nats,
half that for three letters, nothing for shorter words, capitals, known plurals or two known words joined.
It never adds a token to the acoustics. `build-spelling` reads the pinned local W1 catalogue, W2 counts
and Wikipedia partition of `build-lm`, not any evaluation text. Keep NOTICE-spelling with spelling.txt.

Model. The unit is the recognizer's own token, one of 16,384 byte-pair pieces. The search grows a prefix by one
token, so a token model scores every step where it is taken, the unfinished word included; a word model would need
a lexicon and a look-ahead for the pieces of a word, and has no entry for what dictation is full of: names, spelled
letters, identifiers, digits, casing and punctuation. A non-word such as `millim` is just an improbable end of a
token sequence. The model is an n-gram with interpolated modified Kneser-Ney smoothing (Chen and Goodman), the
strongest count-based smoothing: lower orders count the distinct tokens seen before an n-gram, not its
occurrences, which matters for word pieces that only ever follow one piece. The order is 4, about two and a half
words of context at the corpus's 1.7 tokens a word: on the W6 lattices a 3-gram gave up a tenth of a point of dev
WER and a 5-gram of three times the size gained nothing. An n-gram of order k is stored when it occurs
`--cutoffs[k-1]` times; cutoffs never fall with the order, so a stored n-gram's context and shorter history are
stored, and the backoff weights are renormalized, so every context still sums to one. `LM` reads the model as one
trie in flat arrays, memory-mapped from an uncompressed .npz: token, log-probability and the node of the shorter
history per n-gram, first child and backoff weight per context, log values as float16.

Building. `build-lm` keeps the text and the counts on disk. Each line's tokens are appended to a file. `estimate`
packs an n-gram into a 64-bit key, the last token lowest, so the order times the bits of a token id may not pass
64: at 14 bits the order is at most 4. It counts CHUNK tokens at a time into files by range of first token, sorts
and sums one range at a time, and works each order a CHUNK of rows at a time, cut where a context ends. Memory holds
the order below the one in work whole, for look-ups: its keys, probabilities and node numbers. On the pinned text,
165 million tokens, `build-lm --jobs 2` took 172 s and its largest process held 3.7 GB.

Text. A model is a derivative of what `build-lm` fetches and generates, and the notice beside it lists both:
`tokens.npz` and `NOTICE` for the mix `base`, `tokens-MIX.npz` and `NOTICE-MIX` for `wide`, `routes` and `apart`.

- General English, as SOURCES pins by URL and SHA-256: the first partition of the 1 November 2023 English Wikipedia
  dump (CC BY-SA 4.0). `written` keeps prose paragraphs in the characters the recognizer writes, which are letters,
  digits and `. , ' ? ! - % $ + / £ &`: bracketed asides and quotation marks go, a colon, semicolon or long dash
  between clauses reads as a comma, and a paragraph with any other character is left out.
- Dictation, generated here from seeds no training run uses (MIXES): the `acoustic` scripts of `entities.py`, long
  and short, and the `canonical` text of `techtext.py`. `base` draws the carrier sentences built into `entities.py`.
  `wide` draws its `wide=True, prose=0.15` items instead, which add the authored files of `carriers/` and items
  without a value, in as many items as give the token volume of `base`; the Wikipedia and techtext text is the same.
  `routes` is `wide` with half of its items drawn with `plurals=True, hosts=True`: `base` and `wide` hold every
  folder and route in the singular, and a search fused with them prefers `incident slash` to `incidents slash`.
  `apart` is `routes` with every item drawn with `apart=True`, for a recognizer that writes a URL's host label as
  its two words.

One line of the model is one paragraph or item, so sentences follow each other as they do in a dictation. No line
shares GUARD[1] consecutive words with a VoiceCodeBench dev script or reference or with a reference of the general
screen, nor holds a whole one of GUARD[0] words or more; letters, digits and mark names said one by one are not
words for this, or every spelled `H T T P S colon slash slash` would be shared text. A reference of one or two
words (`yeah okay`) guards nothing. The sealed recordings are never read.

Tuning. `tune` splits the rows by the parity of the first byte of the SHA-256 of their id: even is the tuning half,
odd the held half. It decodes every row greedily, by beam alone, and with every alpha, beta and gamma of the grid
at the first beam, picks on each half the setting with the lowest error there (dev: leaderboard WER; general: the
macro U-WER over the corpora but `jargon-tts`), then the beam at that setting, and reports each choice on the
other half: `held` is the held half under the tuning half's choice, `swapped` the reverse, and `whole` scores both
halves together, each under the other's choice. The report holds counts and rates; `--texts` writes transcripts.
"""

import argparse
import hashlib
import json
import math
import multiprocessing
import re
import resource
import struct
import sys
import tempfile
import time
import unicodedata
import urllib.request
import zipfile
from bisect import bisect_left
from contextlib import contextmanager
from importlib import import_module
from itertools import pairwise, product
from pathlib import Path

import numpy as np
import spelling
from full import DEFAULT_CHECKPOINT, collapse, detokenizer

ROOT = Path("benchmarks/data/agentbench/lm")
TOKENIZER = DEFAULT_CHECKPOINT / "tokenizer.json"
SPELLING = ROOT / "spelling.txt"
DEV = Path("benchmarks/data/agentbench/vcb300/dev.jsonl")
GENERAL = Path("benchmarks/data/asr-screen-20261212/speech.manifest.jsonl")
FRAMES_PER_SECOND = 12.44
FUSION = (0.3, 1.0, 1.5)  # alpha, beta, gamma: what both halves of dev chose for the fine-tuned W6 model
CACHE = 1_000_000  # entries of a model's query cache, about 200 MB, before it is emptied
CHUNK = 1 << 22  # tokens, or rows of an order's table, that `estimate` holds at a time
LIMIT = 6 << 30  # bytes of memory at which a process of this tool stops itself
BLANK, BOS, EOS = 0, 4, 3  # <unk> is the CTC blank; <|startoftranscript|> and <|endoftext|> bound a line of the model
WIKIPEDIA = "https://huggingface.co/datasets/wikimedia/wikipedia/resolve/b04c8d1ceb2f5cd4588862100d08de323dccfbaa"
SOURCES = {  # file: (URL, SHA-256, licence, attribution)
    "wikipedia-20231101.en-00000.parquet": (
        f"{WIKIPEDIA}/20231101.en/train-00000-of-00041.parquet",
        "382e7f6f09e488b24793a7f7cfc659879d5a22da2cf2efec6491665f0c019677",
        "CC BY-SA 4.0 and GFDL",
        "English Wikipedia, 1 November 2023 dump, by its contributors, as published by the Wikimedia Foundation",
    ),
}
MIXES = {  # a model's generated text, as source: (module, layer, seed, items, keywords of the module's `generate`)
    "base": {  # the carrier sentences built into entities.py; no training run uses a seed of 900,000 or more
        "entities-long": ("entities", "acoustic", 900_000, 60_000, {"long": True, "variety": 0.3}),
        "entities-short": ("entities", "acoustic", 910_000, 150_000, {"variety": 0.3}),
        "techtext": ("techtext", "canonical", 920_000, 200_000, {}),
    },
    "wide": {  # also the authored carrier files and items without a value, in the token volume of `base`
        "entities-long": ("entities", "acoustic", 930_000, 50_595,
                          {"long": True, "variety": 0.3, "wide": True, "prose": 0.15}),
        "entities-short": ("entities", "acoustic", 940_000, 127_437, {"variety": 0.3, "wide": True, "prose": 0.15}),
        "techtext": ("techtext", "canonical", 920_000, 200_000, {}),
    },
    "routes": {  # `wide`, half of its items with plural folders and routes and host labels of the carriers' words
        "entities-long": ("entities", "acoustic", 930_000, 25_298,
                          {"long": True, "variety": 0.3, "wide": True, "prose": 0.15}),
        "entities-short": ("entities", "acoustic", 940_000, 63_719, {"variety": 0.3, "wide": True, "prose": 0.15}),
        "entities-long-routes": ("entities", "acoustic", 950_000, 25_297, {
            "long": True, "variety": 0.3, "wide": True, "prose": 0.15, "plurals": True, "hosts": True}),
        "entities-short-routes": ("entities", "acoustic", 960_000, 63_718, {
            "variety": 0.3, "wide": True, "prose": 0.15, "plurals": True, "hosts": True}),
        "techtext": ("techtext", "canonical", 920_000, 200_000, {}),
    },
    "apart": {  # `routes` with every URL's host label as its two words
        "entities-long": ("entities", "acoustic", 930_000, 25_298,
                          {"long": True, "variety": 0.3, "wide": True, "prose": 0.15, "apart": True}),
        "entities-short": ("entities", "acoustic", 940_000, 63_719,
                           {"variety": 0.3, "wide": True, "prose": 0.15, "apart": True}),
        "entities-long-routes": ("entities", "acoustic", 950_000, 25_297, {
            "long": True, "variety": 0.3, "wide": True, "prose": 0.15, "plurals": True, "hosts": True, "apart": True}),
        "entities-short-routes": ("entities", "acoustic", 960_000, 63_718, {
            "variety": 0.3, "wide": True, "prose": 0.15, "plurals": True, "hosts": True, "apart": True}),
        "techtext": ("techtext", "canonical", 920_000, 200_000, {}),
    },
}
GUARD = (3, 8)  # a line sharing 8 consecutive words with an evaluation text, or a whole one of 3-7 words, is left out
SAID = frozenset("zero one two three four five six seven eight nine oh dot dash slash colon underscore double".split())
MARKS = str.maketrans({
    "’": "'", "‘": "'", "`": "'", "“": " ", "”": " ", '"': " ", "«": " ", "»": " ", "(": " ", ")": " ", "[": " ",
    "]": " ", "—": ", ", "–": "-", "−": "-", "…": ".",
})
WORDS = re.compile(r"[a-z0-9]{2,}")


class Refused(ValueError):
    """An input this tool will not build from or decode."""


# ---- Search -------------------------------------------------------------------------------------------------


class Prefix:
    """A token prefix of the search tree: the mass of its alignments that end in blank and in its last token."""

    __slots__ = ("token", "parent", "children", "blank", "label", "new_blank", "new_label", "frame", "score", "state")

    def __init__(self, token, parent, score, state):
        self.token, self.parent, self.children, self.score, self.state = token, parent, {}, score, state
        self.blank = self.label = self.new_blank = self.new_label = 0.0
        self.frame = -1


class Fusion:
    """What a prefix gains beside its acoustic mass, in nats: `alpha` times the model's log-probability of each
    token, `beta` for every word and `gamma` for every token. `opens` and `mute` are `tables`' lists."""

    def __init__(self, lm, alpha, beta, gamma, opens, mute):
        self.lm, self.alpha, self.mute = lm, alpha, mute
        self.bonus = [gamma + beta * opening for opening in opens]
        self.start = lm.start if lm else 0

    def extend(self, state, token):
        """The gain of `token` after `state` and the state after it. A special token is outside the model."""
        if self.mute[token]:
            return 0.0, state
        if not self.lm:
            return self.bonus[token], state
        logp, state = self.lm.score(state, token)
        return self.alpha * logp + self.bonus[token], state

    def end(self, state):
        return self.alpha * self.lm.score(state, self.lm.eos)[0] if self.lm else 0.0


def frames(ids, logp, floor=-math.inf, blank=BLANK):
    """Each frame for `search`: its extensions as (token, probability), every listed token's probability, blank's.

    A token outside a frame's list is impossible in that frame. `floor` also keeps a listed token below that
    log-probability from opening or extending a prefix there, the frame's best token excepted.
    """
    probability = np.exp(logp.astype(np.float64))
    offered = (logp >= floor) | (np.arange(ids.shape[1]) == 0)
    offered &= ids != blank
    for tokens, masses, keep in zip(ids.tolist(), probability.tolist(), offered.tolist(), strict=True):
        table = dict(zip(tokens, masses, strict=True))
        yield [(t, m) for t, m, k in zip(tokens, masses, keep, strict=True) if k], table, table.get(blank, 0.0)


def search(lattice, beam, fusion=None):
    """The best token sequence of one recording: CTC prefix beam search over `frames`, `beam` prefixes wide.

    A prefix's acoustic score is the summed probability of every alignment that collapses to it, kept as the part
    ending in blank and the part ending in its last token, so a repeated token needs a blank between its two
    frames. Prefixes are ranked by the log of that sum plus `fusion`'s gain. The masses are rescaled every frame.
    """
    root = Prefix(None, None, 0.0, fusion.start if fusion else None)
    root.blank = 1.0
    live = [root]
    for t, (offers, table, blank) in enumerate(lattice):
        reached = []
        for prefix in live:
            if prefix.frame != t:
                prefix.frame, prefix.new_blank, prefix.new_label = t, 0.0, 0.0
                reached.append(prefix)
            last, total, children = prefix.token, prefix.blank + prefix.label, prefix.children
            prefix.new_blank += total * blank
            if prefix.label:
                prefix.new_label += prefix.label * table.get(last, 0.0)
            for token, mass in offers:
                mass *= prefix.blank if token == last else total
                if not mass:
                    continue
                child = children.get(token)
                if child is None:
                    gain, state = fusion.extend(prefix.state, token) if fusion else (0.0, None)
                    child = children[token] = Prefix(token, prefix, prefix.score + gain, state)
                if child.frame != t:
                    child.frame, child.new_blank, child.new_label = t, 0.0, 0.0
                    reached.append(child)
                child.new_label += mass
        if len(reached) > beam:
            reached.sort(key=rank, reverse=True)
            for prefix in reached[beam:]:
                prefix.blank = prefix.label = 0.0
            del reached[beam:]
        live = reached
        scale = max(prefix.new_blank + prefix.new_label for prefix in live)
        if not scale:
            raise Refused(f"frame {t} leaves no alignment possible")
        for prefix in live:
            prefix.blank, prefix.label = prefix.new_blank / scale, prefix.new_label / scale
    for prefix in live:
        prefix.new_blank, prefix.new_label = prefix.blank, prefix.label
        if fusion:
            prefix.score += fusion.end(prefix.state)
    best, tokens = max(live, key=rank), []
    while best.parent:
        tokens.append(best.token)
        best = best.parent
    return tokens[::-1]


def rank(prefix):
    mass = prefix.new_blank + prefix.new_label
    return math.log(mass) + prefix.score if mass else -math.inf


def greedy(ids, blank=BLANK):
    """The collapsed best path, as `full.py decode` writes it."""
    return collapse(ids[:, 0].tolist(), blank)


# ---- Language model -----------------------------------------------------------------------------------------


class LM:
    """A backoff n-gram model over token ids as one trie in flat arrays.

    Node 0 is the empty context and nodes 1..vocab its unigrams; each later order follows, sorted by context and
    token, so the children of node n are nodes first[n]..first[n + 1]. `logp[n]` is the natural-log probability of
    the node's last token after the tokens before it, `bow[n]` the log backoff weight of the node as a context and
    `back[n]` the node of its tokens without the first. A state is the node of the longest stored context.
    """

    def __init__(self, arrays):
        meta = json.loads(str(arrays["meta"]))
        self.order, self.vocab, self.eos, self.start = meta["order"], meta["vocab"], meta["eos"], 1 + meta["bos"]
        self.meta = meta
        self.token, self.logp, self.back, self.first, self.bow = (
            np.asarray(arrays[name]).view(np.ndarray) for name in ("token", "logp", "back", "first", "bow"))
        self.inner = len(self.bow)
        self.cache = {}  # (state, token): (log-probability, state after); emptied when it reaches CACHE entries

    def score(self, state, token):
        """The log-probability of `token` after the context `state`, and the state that follows."""
        key = state * self.vocab + token
        hit = self.cache.get(key)
        if hit is None:
            tokens, first, at, penalty = self.token, self.first, state, 0.0
            while at:
                low, high = int(first[at]), int(first[at + 1])
                node = bisect_left(tokens, token, low, high)
                if node < high and tokens[node] == token:
                    break
                penalty += float(self.bow[at])
                at = int(self.back[at])
            else:
                node = 1 + token
            if len(self.cache) >= CACHE:
                self.cache.clear()
            after = node if node < self.inner else int(self.back[node])
            hit = self.cache[key] = (penalty + float(self.logp[node]), after)
        return hit


def held():
    """The most memory this process has held, in bytes: macOS reports bytes, Linux kilobytes."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if sys.platform == "darwin" else 1024)


def watch():
    """Stop this process once it has held more than LIMIT bytes of memory."""
    if held() > LIMIT:
        raise Refused(f"this process held {held() / 2 ** 30:.1f} GB of memory, over its {LIMIT / 2 ** 30:.0f} GB")


def spectrum(adjusted):
    """How many of an order's n-grams have a count of one, two, three and four."""
    return [int(np.count_nonzero(adjusted == r)) for r in (1, 2, 3, 4)]


def discounts(spectrum):
    """Chen and Goodman's discounts for counts of one, two and three or more, from an order's counts of counts.

    Counts too few or too irregular to estimate from fall back to 0.5, 1 and 1.5, as KenLM's `--discount_fallback`.
    """
    n = [0, *spectrum]
    if min(n[1:]):
        y = n[1] / (n[1] + 2 * n[2])
        found = [r - (r + 1) * y * n[r + 1] / n[r] for r in (1, 2, 3)]
        if all(0 < d < r for r, d in enumerate(found, 1)):
            return np.array([0.0, *found])
    return np.array([0.0, 0.5, 1.0, 1.5])


def check(order, cutoffs, vocab):
    if order < 2 or len(cutoffs) != order or cutoffs[0] != 1 or sorted(cutoffs) != list(cutoffs):
        raise Refused("the model needs an order of 2 or more and one cutoff per order, 1 first and never falling")
    if order * max(1, (vocab - 1).bit_length()) > 64:
        raise Refused(f"an n-gram of {order} tokens out of {vocab} does not pack into 64 bits")


def put(path, array):
    with path.open("ab") as file:
        file.write(array.tobytes())


def take(path, dtype, start=0, stop=None):
    """Rows start..stop of a column file, read and not mapped, so that only they are held."""
    count = -1 if stop is None else stop - start
    return np.fromfile(path, dtype, count, offset=start * np.dtype(dtype).itemsize)


def tally(stream, order, bits, vocab, bos, folder):
    """Count every n-gram of `stream` on disk: the unigram counts, and the n-grams of each order from 2.

    An n-gram's key packs its tokens, the last in the lowest bits, so keys sort by context and then by token.
    `stream` is read CHUNK tokens at a time. A chunk's distinct keys and their counts go to one file per range of
    first tokens, the ranges cut so that each holds about a chunk of the text; a range is then sorted and summed
    in memory and appended to `<order>.keys` (uint64, ascending) and `<order>.counts` (uint32).
    """
    unigrams = np.zeros(vocab, np.int64)
    for start in range(0, len(stream), CHUNK):
        unigrams += np.bincount(stream[start:start + CHUNK], minlength=vocab)
    parts = max(1, -(-len(stream) // CHUNK))
    part = (np.cumsum(unigrams) - unigrams) * parts // max(len(stream), 1)  # the range of each first token
    edges = np.searchsorted(part, np.arange(1, parts)).astype(np.uint64)  # the first token of every range but one
    last = 0  # where the line that reaches into the chunk opened
    for start in range(0, len(stream), CHUNK):
        watch()
        low = max(start - (order - 1), 0)
        seen = np.asarray(stream[low:start + CHUNK]).astype(np.uint64)
        key, at = seen[start - low:], np.arange(start, start + len(seen) - (start - low))
        opened = np.maximum(np.maximum.accumulate(np.where(key == bos, at, -1)), last)
        last, depth = int(opened[-1]), at - opened
        for k in range(2, order + 1):
            lead = seen[max(start - low - (k - 1), 0):max(len(seen) - (k - 1), 0)]  # the token k - 1 places back
            lead = np.concatenate([np.zeros(len(key) - len(lead), np.uint64), lead])
            key = key | (lead << np.uint64(bits * (k - 1)))
            found, counts = np.unique(key[depth >= k - 1], return_counts=True)
            cuts = [0, *np.searchsorted(found, edges << np.uint64(bits * (k - 1))).tolist(), len(found)]
            for n, (i, j) in enumerate(pairwise(cuts)):
                if j > i:
                    put(folder / f"{k}.{n}.keys", found[i:j])
                    put(folder / f"{k}.{n}.counts", counts[i:j].astype(np.uint32))
    rows = {1: vocab}
    for k in range(2, order + 1):
        rows[k] = 0
        (folder / f"{k}.keys").touch()
        (folder / f"{k}.counts").touch()
        for n in range(parts):
            watch()
            names = [folder / f"{k}.{n}.keys", folder / f"{k}.{n}.counts"]
            if not names[0].exists():
                continue
            keys, counts = take(names[0], np.uint64), take(names[1], np.uint32)
            ranked = np.argsort(keys, kind="stable")
            keys, counts = keys[ranked], counts[ranked].astype(np.int64)
            first = np.flatnonzero(np.concatenate([[True], keys[1:] != keys[:-1]]))
            put(folder / f"{k}.keys", keys[first])
            put(folder / f"{k}.counts", np.add.reduceat(counts, first).astype(np.uint32))
            rows[k] += len(first)
            for name in names:
                name.unlink()
    return unigrams, rows


def spans(keys, rows, bits):
    """Row ranges of about CHUNK rows of a table that end where a context ends. `keys(start, stop)` reads keys."""
    start = 0
    while start < rows:
        stop = min(start + CHUNK, rows)
        while stop < rows:
            context = keys(start, stop + 1) >> np.uint64(bits)
            ends = np.flatnonzero(context[1:] != context[:-1])
            if len(ends):
                stop = start + int(ends[-1]) + 1
                break
            stop = min(stop + CHUNK, rows)
        yield start, stop
        start = stop


def estimate(stream, order, cutoffs, vocab, bos=BOS, eos=EOS):
    """An interpolated modified Kneser-Ney model of `stream`, pruned by count, as the arrays `LM` reads.

    `stream` is every line's tokens between `bos` and `eos`, end to end; no n-gram crosses a `bos`. Orders below
    the highest count the distinct tokens seen before an n-gram, and n-grams that open a line count as they occur.
    An n-gram of order k stays when it occurs `cutoffs[k - 1]` times; the cutoffs never fall with the order, so
    the context and the shorter history of a stored n-gram are stored too. A stored n-gram keeps its interpolated
    probability, and each context's backoff weight is set so that its distribution sums to one over the vocabulary.

    The counts live in a temporary folder (`tally`) and each order is worked a CHUNK of rows at a time, cut where
    a context ends, so that a context's sums are taken in one piece. Memory holds the order below the one in work:
    its keys, probabilities and node numbers.
    """
    check(order, cutoffs, vocab)
    if len(stream) >= 1 << 32:
        raise Refused("the text holds too many tokens to count in 32 bits")
    bits = max(1, (vocab - 1).bit_length())
    last, shift = np.uint64((1 << bits) - 1), np.uint64(bits)
    with tempfile.TemporaryDirectory(prefix="beam-lm-") as folder:
        folder = Path(folder)
        unigrams, rows = tally(stream, order, bits, vocab, bos, folder)

        def place(below, keys, k):
            """Where the n-grams `keys` of order k lie in the table of that order: unigrams are their token."""
            return keys.astype(np.int64) if k == 1 else np.searchsorted(below, keys)

        def preceded(keys, k):
            """For each n-gram of order k, the distinct tokens seen before it: the n-grams one longer that end in it."""
            before = np.zeros(rows[k], np.uint32)
            ends = np.uint64((1 << bits * k) - 1)
            for start in range(0, rows[k + 1], CHUNK):
                watch()
                longer = take(folder / f"{k + 1}.keys", np.uint64, start, start + CHUNK)
                np.add.at(before, place(keys, longer & ends, k), 1)
            return before

        # Unigrams: every one is a node, numbered from 1 after the empty context.
        adjusted = np.where(np.arange(vocab) == bos, 0, preceded(None, 1).astype(np.float64))
        discount = discounts(spectrum(adjusted))[np.minimum(adjusted, 3).astype(np.int64)]
        below = {"keys": None, "p": (adjusted - discount) / adjusted.sum() + discount.sum() / adjusted.sum() / vocab,
                 "keep": np.ones(vocab, bool), "node": 1 + np.arange(vocab, dtype=np.int64), "base": 1}
        sizes, base = [vocab], 1 + vocab  # the n-grams kept of each order, and the first node of the order in work
        wide = np.uint16 if vocab <= 1 << 16 else np.uint32
        token, logp = [np.zeros(1, wide), np.arange(vocab).astype(wide)], [np.zeros(1), np.log(below["p"])]
        back, first, bow = [np.zeros(1 + vocab, np.uint32)], [np.ones(1, np.int64)], [np.zeros(1)]
        for k in range(2, order + 1):
            top = k == order
            if top:  # read a span at a time
                def keys_of(start, stop, path=folder / f"{k}.keys"):
                    return take(path, np.uint64, start, stop)

                def counts_of(start, stop, path=folder / f"{k}.counts"):
                    return take(path, np.uint32, start, stop)

                found = np.zeros(4, np.int64)
                for start in range(0, rows[k], CHUNK):
                    found += spectrum(counts_of(start, start + CHUNK))
                table = discounts(found.tolist())
            else:  # held whole, for the order above to look into
                keys, counts = take(folder / f"{k}.keys", np.uint64), take(folder / f"{k}.counts", np.uint32)
                opens = keys >> np.uint64(bits * (k - 1)) == bos
                counts = np.where(opens, counts, preceded(keys, k))  # adjusted from here on
                keep = take(folder / f"{k}.counts", np.uint32) >= cutoffs[k - 1]
                del opens
                table = discounts(spectrum(counts))
                probability = np.empty(rows[k])

                def keys_of(start, stop, keys=keys):
                    return keys[start:stop]

                def counts_of(start, stop, counts=counts):
                    return counts[start:stop]

            # What the contexts, the kept n-grams of the order below, gain from this order's kept n-grams.
            children = np.zeros(sizes[-1], np.int64)
            seen, lower = np.zeros(sizes[-1]), np.zeros(sizes[-1])
            kept = 0
            for start, stop in spans(keys_of, rows[k], bits):
                watch()
                span = keys_of(start, stop)
                adjusted = counts_of(start, stop).astype(np.float64)
                stays = adjusted >= cutoffs[k - 1] if top else keep[start:stop]
                context = span >> shift
                opening = np.concatenate([[True], context[1:] != context[:-1]])
                group = np.cumsum(opening) - 1
                discount = table[np.minimum(adjusted, 3).astype(np.int64)]
                total = np.bincount(group, weights=adjusted)
                gamma = np.bincount(group, weights=discount) / np.maximum(total, 1)
                suffix = place(below["keys"], span & np.uint64((1 << bits * (k - 1)) - 1), k - 1)
                shorter = below["p"][suffix]
                p = (adjusted - discount) / total[group] + gamma[group] * shorter
                if not top:
                    probability[start:stop] = p
                token.append((span[stays] & last).astype(wide))
                logp.append(np.log(p[stays]).astype(np.float16))
                back.append(below["node"][suffix[stays]].astype(np.uint32))
                kept += int(stays.sum())
                parent = place(below["keys"], context[opening], k - 1)
                held = below["keep"][parent]
                slot, groups = below["node"][parent[held]] - below["base"], len(parent)
                children[slot] = np.bincount(group[stays], minlength=groups)[held]
                seen[slot] = np.bincount(group[stays], weights=p[stays], minlength=groups)[held]
                lower[slot] = np.bincount(group[stays], weights=shorter[stays], minlength=groups)[held]
            first.append(base + np.cumsum(children) - children)
            bow.append(np.log(np.maximum(1 - seen, 1e-30) / np.maximum(1 - lower, 1e-30)))
            if not top:
                node = np.where(keep, base + np.cumsum(keep, dtype=np.int64) - 1, 0)
                below = {"keys": keys, "p": probability, "keep": keep, "node": node, "base": base}
                del keys, counts, keep, probability, node
            sizes.append(kept)
            base += kept
        first.append(np.array([base]))
    meta = {"order": order, "vocab": vocab, "bos": bos, "eos": eos, "cutoffs": list(cutoffs), "ngrams": sizes,
            "tokens": int(len(stream))}
    return {
        "token": np.concatenate(token),
        "logp": np.concatenate(logp).astype(np.float16),
        "back": np.concatenate(back),
        "first": np.concatenate(first).astype(np.uint32),
        "bow": np.concatenate(bow).astype(np.float16),
        "meta": np.array(json.dumps(meta)),
    }


def mapped(path):
    """The arrays of an uncompressed .npz, mapped where they lie in the file."""
    arrays = {}
    with zipfile.ZipFile(path) as archive, open(path, "rb") as raw:
        for member in archive.infolist():
            if member.compress_type != zipfile.ZIP_STORED:
                raise Refused(f"{path} is compressed")
            raw.seek(member.header_offset + 26)
            name, extra = struct.unpack("<HH", raw.read(4))
            raw.seek(member.header_offset + 30 + name + extra)
            version = np.lib.format.read_magic(raw)
            header = np.lib.format.read_array_header_1_0 if version == (1, 0) else np.lib.format.read_array_header_2_0
            shape, _, dtype = header(raw)
            key = member.filename.removesuffix(".npy")
            if key == "meta":
                arrays[key] = np.load(path)[key]
            else:
                arrays[key] = np.memmap(path, dtype=dtype, mode="r", offset=raw.tell(), shape=shape)
    return arrays


# ---- Text ---------------------------------------------------------------------------------------------------

ASIDE = re.compile(r"\([^()]*\)|\[[^\][]*\]")
ALIEN = re.compile(r"[^0-9A-Za-zÀ-ÖØ-öø-ɏ .,'?!%$+/£&-]")
PROSE = re.compile(r"[A-Z0-9].{100,}[.?!]")


def written(text):
    """A paragraph in the characters the recognizer writes, or None when it holds another or is no prose.

    The recognizer writes letters, digits and `. , ' ? ! - % $ + / £ &`. An aside in brackets is dropped, quotation
    marks vanish, and a colon, a semicolon or a long dash between clauses reads as a comma.
    """
    text = ASIDE.sub(" ", ASIDE.sub(" ", unicodedata.normalize("NFKC", text))).translate(MARKS)
    text = re.sub(r"[;:](?= )", ",", " ".join(text.split()))
    text = re.sub(r"(?:[ ,]*,)+", ",", text)
    text = re.sub(r"[ ,]+([.?!])", r"\1", text)
    return text if PROSE.fullmatch(text) and not ALIEN.search(text) else None


def words(text):
    """The words the guard compares: two characters or more, and no digit or mark name of a value said piecewise, so
    that `H T T P S colon slash slash` or `five five five dash oh one` in two texts is no shared text."""
    return [word for word in WORDS.findall(text.lower()) if word not in SAID]


def guards(texts):
    """The word runs no line of the model may hold: every run of GUARD[1] words of an evaluation text, and the whole
    of a text of at least GUARD[0] words that has fewer."""
    least, most = GUARD
    runs = {n: set() for n in range(least, most + 1)}
    for text in texts:
        said = words(text)
        if len(said) >= most:
            runs[most].update(tuple(said[i:i + most]) for i in range(len(said) - most + 1))
        elif len(said) >= least:
            runs[len(said)].add(tuple(said))
    return {n: held for n, held in runs.items() if held}


def leaks(text, runs):
    said = words(text)
    return any(tuple(said[i:i + n]) in held for n, held in runs.items() for i in range(len(said) - n + 1))


def evaluation_texts():
    """Every text the model must not hold: the dev scripts and written forms, and the general screen's references."""
    texts = []
    for path, fields in ((DEV, ("acoustic", "reference")), (GENERAL, ("reference", "formatted_reference"))):
        for line in path.read_text().splitlines():
            row = json.loads(line)
            texts.extend(row[field] for field in fields if row.get(field))
    return texts


def paragraphs(job):
    """One row group of a Wikipedia partition as written paragraphs, and how many the guard left out."""
    import pyarrow.parquet as pq

    path, group, runs = job
    watch()
    kept, leaked = [], 0
    for text in pq.ParquetFile(path).read_row_group(group, columns=["text"]).column("text").to_pylist():
        for line in text.split("\n"):
            if len(line) > 100 and (line := written(line)):
                if leaks(line, runs):
                    leaked += 1
                else:
                    kept.append(line)
    return kept, leaked


def fetch(name):
    """A pinned source file, downloaded once and checked against its digest on every read."""
    url, pin, *_ = SOURCES[name]
    path = ROOT / "sources" / name
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        with urllib.request.urlopen(url) as response, part.open("wb") as file:
            while block := response.read(1 << 22):
                file.write(block)
        part.replace(path)
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != pin:
            raise Refused(f"{path} is not the pinned file")
    return path


def files(mix):
    """A mix's model and the name of the notice beside it. `base` has the plain names."""
    suffix = "" if mix == "base" else f"-{mix}"
    return ROOT / f"tokens{suffix}.npz", f"NOTICE{suffix}"


def batches(jobs, mix):
    """The model's text a batch at a time, in a fixed order: the source, its lines, and how many the guard left out."""
    import pyarrow.parquet as pq

    runs = guards(evaluation_texts())
    for name in SOURCES:
        path = fetch(name)
        groups = [(path, group, runs) for group in range(pq.ParquetFile(path).metadata.num_row_groups)]
        with multiprocessing.Pool(jobs) as pool:
            for kept, leaked in pool.imap(paragraphs, groups):
                yield name, kept, leaked
    for name, (module, layer, seed, count, keywords) in MIXES[mix].items():
        texts = [item[layer] for item in import_module(module).generate(seed, count, **keywords)]
        kept = [text for text in texts if not leaks(text, runs)]
        yield name, kept, len(texts) - len(kept)


def build(args):
    import tokenizers

    output = args.output or files(args.mix)[0]
    if output.exists():
        raise Refused(f"{output} exists")
    tokenizers.set_max_threads(args.jobs)
    encoder = tokenizers.Tokenizer.from_file(str(TOKENIZER)).compile()
    check(args.order, args.cutoffs, encoder.get_vocab_size())
    sizes = {}
    with tempfile.TemporaryDirectory(prefix="beam-text-") as folder:
        tokens = Path(folder) / "tokens"
        with tokens.open("wb") as file:  # every line's tokens between BOS and EOS, end to end, as uint16
            for name, lines, left in batches(args.jobs, args.mix):
                size = sizes.setdefault(name, {"lines": 0, "tokens": 0, "left_out": 0})
                size["lines"], size["left_out"] = size["lines"] + len(lines), size["left_out"] + left
                for start in range(0, len(lines), 20_000):
                    watch()
                    encodings = encoder.encode_batch(lines[start:start + 20_000], add_special_tokens=False)
                    ids = np.array([i for encoding in encodings for i in (BOS, *encoding.ids, EOS)], np.uint16)
                    if np.count_nonzero(ids == BOS) != len(encodings):
                        raise Refused(f"a line of {name} holds the token that opens lines")
                    file.write(ids.tobytes())
                    size["tokens"] += len(ids)
        for name, size in sizes.items():
            print(f"{name}: {size}", file=sys.stderr)
        arrays = estimate(np.memmap(tokens, np.uint16, "r"), args.order, args.cutoffs, encoder.get_vocab_size())
    output.parent.mkdir(parents=True, exist_ok=True)
    part = output.with_name(output.name + ".part")
    with part.open("wb") as file:
        np.savez(file, **arrays)
    part.replace(output)
    output.with_name(files(args.mix)[1]).write_text(notice(output, json.loads(str(arrays["meta"])), sizes, args.mix))
    print(f"wrote {output}: {output.stat().st_size / 1e6:.0f} MB, n-grams by order {arrays['meta']}; "
          f"this process held at most {held() / 2 ** 30:.1f} GB", file=sys.stderr)


def notice(output, meta, sizes, mix):
    """The notice beside a model: what it was built from, under which licences, and what was left out."""
    text = [
        "Language-model data of bench/agentbench/beam.py. Research data: nothing here ships with the app.", "",
        f"{output.name}: token {meta['order']}-gram model, interpolated modified Kneser-Ney, n-gram count cutoffs "
        f"{meta['cutoffs']}, {sum(meta['ngrams'])} n-grams from {meta['tokens']} tokens. It derives from the "
        "Wikipedia text below and is offered under the same licence, CC BY-SA 4.0.", "", "Fetched text:",
    ]
    for name, (url, pin, licence, attribution) in SOURCES.items():
        text += [f"- sources/{name}", f"  URL: {url}", f"  SHA-256: {pin}", f"  Licence: {licence}",
                 f"  Attribution: {attribution}",
                 "  Changes: prose paragraphs only, bracketed asides and quotation marks removed, colons, semicolons "
                 "and long dashes read as commas, paragraphs with any other character outside the recognizer's left "
                 f"out; {sizes[name]['lines']} paragraphs, {sizes[name]['tokens']} tokens."]
    text += ["", "Text generated here, from authored templates and random values, under the repository's terms:"]
    for name, (module, layer, seed, count, keywords) in MIXES[mix].items():
        call = f"{module}.generate({seed}, {count}" + "".join(f", {key}={value!r}" for key, value in keywords.items())
        text.append(f"- {name}: {call}), layer {layer}; {sizes[name]['lines']} items, {sizes[name]['tokens']} tokens.")
    here, read = Path(__file__).parent, [Path("entities.py"), Path("techtext.py")]
    if any(keywords.get("wide") for *_, keywords in MIXES[mix].values()):  # wide items draw the carrier files too
        read += sorted(path.relative_to(here) for path in (here / "carriers").glob("*.txt"))
    for name in read:
        digest = hashlib.sha256((here / name).read_bytes()).hexdigest()
        text.append(f"  bench/agentbench/{name} as it was then: SHA-256 {digest}")
    text += ["", f"Left out: every line that shares {GUARD[1]} consecutive words with a VoiceCodeBench dev script or "
             f"written reference ({DEV}) or a reference of the general screen ({GENERAL}), or holds a whole such text "
             f"of {GUARD[0]} words or more. Letters, digits and mark names said one by one are not words here. Lines "
             "left out: " + ", ".join(f"{name} {size['left_out']}" for name, size in sizes.items()) + ".",
             "The sealed VoiceCodeBench recordings were never read.", ""]
    return "\n".join(text)


def build_spelling():
    name = "wikipedia-20231101.en-00000.parquet"
    try:
        count = spelling.build(SPELLING, ROOT / "sources" / name, SOURCES[name])
    except (OSError, ValueError) as error:
        raise Refused(str(error)) from error
    print(f"wrote {SPELLING}: {count} words", file=sys.stderr)


# ---- Decoding -----------------------------------------------------------------------------------------------

_SHARED = {}


def tables(tokenizer):
    """Per token id: whether it opens a word, and whether it is a special token, which no text or model holds."""
    special = {item["id"] for item in tokenizer["added_tokens"] if item["special"]}
    vocab = tokenizer["model"]["vocab"]
    opens, mute = [False] * len(vocab), [False] * len(vocab)
    for token, token_id in vocab.items():
        opens[token_id], mute[token_id] = token.startswith("▁"), token_id in special
    return opens, mute


def prepare(tokenizer, lm, word_list=None):
    """A worker's state: the tokenizer's tables and the model, mapped once and with its cache kept between jobs."""
    tokens = json.loads(tokenizer.read_bytes())
    _SHARED.update(tables=tables(tokens), lm=LM(mapped(lm)) if lm else None, fusions={},
                   vocab=tokens["model"]["vocab"] if word_list else None,
                   words=frozenset(word_list.decode().splitlines()) if word_list else None)


@contextmanager
def workers(lm, jobs, word_list=None):
    """A `map` over `jobs` processes that each hold the model, or over this one when `jobs` is 1."""
    if jobs == 1:
        prepare(TOKENIZER, lm, word_list)
        yield lambda function, items, chunksize: list(map(function, items))
    else:
        with multiprocessing.Pool(jobs, prepare, (TOKENIZER, lm, word_list)) as pool:
            yield pool.map


def one(job):
    """One recording's tokens, greedy when `beam` is 0, and the seconds its search took."""
    path, beam, floor, fusion = job
    watch()
    with np.load(path) as lattice:
        ids, logp = lattice["ids"], lattice["logp"]
    started = time.perf_counter()
    if not beam:
        tokens = greedy(ids)
    else:
        fusions = _SHARED["fusions"]
        if fusion and fusion not in fusions:
            scorer = Fusion(_SHARED["lm"], *fusion, *_SHARED["tables"])
            if _SHARED["words"]:
                scorer = spelling.Spelling(scorer, _SHARED["vocab"], _SHARED["words"])
            fusions[fusion] = scorer
        tokens = search(frames(ids, logp, floor), beam, fusions.get(fusion))
    return tokens, time.perf_counter() - started, len(ids)


def transcribe(run, paths, beam, floor=-math.inf, fusion=None):
    """Every recording's tokens in order, the summed search seconds and the frame count. `fusion` is (alpha, beta,
    gamma), applied with the workers' model, or None for the acoustic search."""
    jobs = [(path, beam, floor, fusion) for path in paths]
    results = run(one, jobs, chunksize=max(1, len(jobs) // 256))
    return [r[0] for r in results], sum(r[1] for r in results), sum(r[2] for r in results)


def lattices(folder, manifest):
    """The manifest's rows and each one's lattice file."""
    rows = [json.loads(line) for line in manifest.read_text().splitlines() if line.strip()]
    paths = [folder / f"{row['id']}.npz" for row in rows]
    if missing := [path.name for path in paths if not path.exists()]:
        raise Refused(f"{folder} lacks {len(missing)} of the manifest's {len(rows)} lattices, such as {missing[0]}")
    return rows, paths


def audio_seconds(rows, frame_count):
    if all("audio_s" in row for row in rows):
        return sum(row["audio_s"] for row in rows)
    return frame_count / FRAMES_PER_SECOND


def decode(args):
    if args.output.exists():
        raise Refused(f"{args.output} exists")
    rows, paths = lattices(args.lattice, args.manifest)
    text = detokenizer(json.loads(TOKENIZER.read_bytes()))
    given, defaults = (args.alpha if args.lm else 0.0, args.beta, args.gamma), FUSION if args.lm else (0.0, 0.0, 0.0)
    fusion = tuple(default if value is None else value for value, default in zip(given, defaults, strict=True))
    started = time.perf_counter()
    word_list = None
    if args.spelling:
        if not args.lm or not args.beam:
            raise Refused("--spelling needs --lm and a nonzero beam")
        try:
            word_list = SPELLING.read_bytes()
        except OSError as error:
            raise Refused(f"run build-spelling first: {error}") from error
        if hashlib.sha256(word_list).hexdigest() != spelling.SHA256:
            raise Refused(f"{SPELLING} is not the pinned spelling inventory")
    with workers(args.lm, args.jobs, word_list) as run:
        active = fusion if any(fusion) or args.spelling else None
        tokens, seconds, count = transcribe(run, paths, args.beam, args.floor, active)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    part = args.output.with_name(args.output.name + ".part")
    part.write_text("".join(json.dumps({"id": row["id"], "text": text(ids)}) + "\n"
                            for row, ids in zip(rows, tokens, strict=True)))
    part.replace(args.output)
    audio = audio_seconds(rows, count)
    print(f"decoded {len(rows)} recordings, {audio:.0f} s of audio, in {time.perf_counter() - started:.1f} s with "
          f"--jobs {args.jobs}: {seconds / audio:.5f} search seconds per audio second on one core, the model's cold "
          f"cache included; wrote {args.output}", file=sys.stderr)


# ---- Tuning -------------------------------------------------------------------------------------------------


def half(row_id):
    """0 for the tuning half and 1 for the held half: the parity of the first byte of the id's SHA-256."""
    return hashlib.sha256(row_id.encode()).digest()[0] % 2


def scorer(instrument, rows):
    """The instrument's summary of transcripts of the rows at `members`; `wer` in percent is what tuning lowers."""
    if instrument == "dev":
        import vcb_score

        def summary(texts, members):
            report = vcb_score.score_rows([rows[i] for i in members], [texts[i] for i in members])["overall"]
            return {"wer": report["wer"]["leaderboard"]["percent"], "recovered": report["recovered"],
                    "exact": report["exact"], "entities": report["entities"]}
    else:
        from voiceour_bench.metrics import uwer

        def summary(texts, members):
            corpora = {}
            for i in members:
                pair = corpora.setdefault(rows[i]["split"], ([], []))
                pair[0].append(rows[i]["reference"])
                pair[1].append(texts[i])
            per = {name: round(100 * uwer(*pair), 2) for name, pair in sorted(corpora.items())}
            macro = [value for name, value in per.items() if name != "jargon-tts"]
            return {"wer": round(sum(macro) / len(macro), 3), "corpora": per}
    return summary


def tune(args):
    """Choose alpha, beta, gamma and the beam on each half of the rows and report each choice on the other."""
    if args.output.exists():
        raise Refused(f"{args.output} exists")
    rows, paths = lattices(args.lattice, args.manifest)
    text = detokenizer(json.loads(TOKENIZER.read_bytes()))
    summary = scorer(args.instrument, rows)
    halves = [[i for i, row in enumerate(rows) if half(row["id"]) == side] for side in (0, 1)]
    everything = list(range(len(rows)))
    audio = [sum(rows[i]["audio_s"] for i in members) for members in halves]

    with workers(args.lm, args.jobs) as mapper:
        def run(beam, fusion=None):
            tokens, seconds, _ = transcribe(mapper, paths, beam, args.floor, fusion)
            texts = [text(ids) for ids in tokens]
            return {"beam": beam, "fusion": fusion, "texts": texts, "seconds": seconds,
                    "halves": [summary(texts, members) for members in halves]}

        plain = {beam: run(beam) for beam in (0, *args.beams)}
        grid = [run(args.beams[0], fusion) for fusion in product(args.alphas, args.betas, args.gammas)]
        chosen = []
        for side in (0, 1):
            best = min(grid, key=lambda r, side=side: (r["halves"][side]["wer"], r["fusion"]))
            wider = [best, *(run(beam, best["fusion"]) for beam in args.beams[1:])]
            grid += wider[1:]
            chosen.append(min(wider, key=lambda r, side=side: (r["halves"][side]["wer"], r["beam"])))

    def crossed(first, second):
        """The whole instrument, each half decoded with the setting chosen on the other."""
        texts = list(second["texts"])
        for i in halves[1]:
            texts[i] = first["texts"][i]
        return texts

    fused = crossed(chosen[0], chosen[1])
    unfused = crossed(plain[chosen[0]["beam"]], plain[chosen[1]["beam"]])
    setting = [dict(zip(("alpha", "beta", "gamma"), run["fusion"], strict=True)) | {"beam": run["beam"]}
               for run in chosen]
    report = {
        "instrument": args.instrument, "lattice": str(args.lattice), "manifest": str(args.manifest),
        "lm": str(args.lm), "lm_bytes": args.lm.stat().st_size, "floor": args.floor,
        "rows": [len(members) for members in halves], "audio_seconds": audio,
        "held": {  # the held half, with the setting the tuning half chose
            "setting": setting[0], "greedy": plain[0]["halves"][1],
            "beam": plain[chosen[0]["beam"]]["halves"][1], "fused": chosen[0]["halves"][1],
        },
        "swapped": {  # the tuning half, with the setting the held half chose
            "setting": setting[1], "greedy": plain[0]["halves"][0],
            "beam": plain[chosen[1]["beam"]]["halves"][0], "fused": chosen[1]["halves"][0],
        },
        "whole": {"greedy": summary(plain[0]["texts"], everything), "beam": summary(unfused, everything),
                  "fused": summary(fused, everything)},
        "seconds_per_audio_second": {"beam": plain[chosen[0]["beam"]]["seconds"] / sum(audio),
                                     "fused": chosen[0]["seconds"] / sum(audio)},
        "grid": [{key: run[key] for key in ("fusion", "beam", "halves", "seconds")} for run in grid],
        "plain": [{key: run[key] for key in ("beam", "halves", "seconds")} for run in plain.values()],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    if args.texts:
        args.texts.write_text("".join(
            json.dumps({"id": row["id"], "half": half(row["id"]), "greedy": plain[0]["texts"][i], "beam": unfused[i],
                        "fused": fused[i]}) + "\n" for i, row in enumerate(rows)))
    for name in ("held", "swapped"):
        print(name, json.dumps(report[name]), file=sys.stderr)
    print("whole", json.dumps(report["whole"]), file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build-spelling", help="build the spelling inventory from pinned local sources")
    build_command = commands.add_parser("build-lm", help="fetch and generate the text, estimate and write the model")
    build_command.add_argument("--mix", choices=tuple(MIXES), default="base", help="which generated text to add")
    build_command.add_argument("--output", type=Path,
                               help="new .npz, by default tokens.npz or tokens-MIX.npz under the model folder; the "
                                    "notice is written beside it as NOTICE or NOTICE-MIX")
    build_command.add_argument("--order", type=int, default=4)
    build_command.add_argument("--cutoffs", type=int, nargs="+", default=[1, 2, 3, 3],
                               help="per order, the occurrences an n-gram needs to stay")
    build_command.add_argument("--jobs", type=int, default=4,
                               help="processes that read the fetched text, and the tokenizer's threads")
    decode_command = commands.add_parser("decode", help="write each manifest row's text from its lattice")
    tune_command = commands.add_parser("tune", help="tune fusion on each half of the rows, report on the other")
    for command in (decode_command, tune_command):
        command.add_argument("--lattice", type=Path, required=True, help="folder of <row id>.npz with ids and logp")
        command.add_argument("--manifest", type=Path, required=True, help="rows with id")
        command.add_argument("--floor", type=float, default=-12.0,
                             help="a token below this log-probability in a frame opens nothing there")
        command.add_argument("--jobs", type=int, default=4, help="processes")
    decode_command.add_argument("--output", type=Path, required=True, help="new JSONL of id and text")
    decode_command.add_argument("--lm", type=Path, help="a `build-lm` model; without it the search is acoustic")
    decode_command.add_argument("--spelling", action="store_true", help="score word spellings alongside --lm")
    decode_command.add_argument("--alpha", type=float, help="weight of the model's log-probability")
    decode_command.add_argument("--beta", type=float, help="bonus in nats for every word")
    decode_command.add_argument("--gamma", type=float, help="bonus in nats for every token")
    decode_command.add_argument("--beam", type=int, default=16, help="prefixes kept per frame; 0 decodes greedily")
    tune_command.add_argument("--instrument", choices=("dev", "general"), required=True)
    tune_command.add_argument("--lm", type=Path, required=True)
    tune_command.add_argument("--output", type=Path, required=True, help="new JSON of counts and rates")
    tune_command.add_argument("--texts", type=Path, help="also write every row's greedy, beam and fused text here")
    tune_command.add_argument("--alphas", type=float, nargs="+", default=[0.1, 0.2, 0.3, 0.4, 0.5])
    tune_command.add_argument("--betas", type=float, nargs="+", default=[0.0, 1.0, 2.0, 3.0])
    tune_command.add_argument("--gammas", type=float, nargs="+", default=[0.0, 0.5, 1.0, 1.5])
    tune_command.add_argument("--beams", type=int, nargs="+", default=[16, 8, 32],
                              help="the first is the grid's; the others are tried at the setting it finds")
    args = parser.parse_args(argv)
    try:
        if args.command == "build-spelling":
            build_spelling()
        else:
            {"build-lm": build, "decode": decode, "tune": tune}[args.command](args)
    except Refused as error:
        print(f"beam.py: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
