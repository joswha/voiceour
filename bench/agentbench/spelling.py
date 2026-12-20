"""The independent English spelling prior for AgentBench's CTC search. No evaluation or download here.

Build once with `beam.py build-spelling` after `catalog.py`, `prior.py` and `beam.py build-lm`. The pinned
lowercase word inventory is fixed across all recordings. It is not a list of replacements: even a spelling
that occurs in no source can win on the strength of the audio.
"""

import hashlib
import json
import re
from collections import Counter
from functools import lru_cache
from itertools import islice

ARTICLES = 16_384
SHA256 = "9b82cbca6bc4b997e3192018b967955c306e365a854de4e2312a59dac719734d"
WORD = re.compile("[a-zA-Z]{3,}")
CAMEL = re.compile("[A-Z]+(?![a-z])|[A-Z]?[a-z]+")


def components(text):
    """Both a whole name and its CamelCase parts are evidence for spellings inside a new compound."""
    for name in WORD.findall(text):
        yield name.lower()
        for part in CAMEL.findall(name):
            if 3 <= len(part) < len(name):
                yield part.lower()


def build(output, wiki, source):
    """Read the W1 catalogue, W2 documentation counts and the first ARTICLES of the LM's Wikipedia shard."""
    import pyarrow.parquet as pq
    from catalog import ROOT, TERMS_SHA256
    from prior import DATA, FORMS_SHA256

    notice = output.with_name("NOTICE-spelling")
    if output.exists() or notice.exists():
        raise FileExistsError(f"{output} or {notice} already exists")
    url, pin, licence, attribution = source
    catalog, forms = ROOT / "terms.txt", DATA / "forms.jsonl"
    for path, digest in ((catalog, TERMS_SHA256), (forms, FORMS_SHA256), (wiki, pin)):
        with path.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != digest:
                raise ValueError(f"{path} differs from its pin")
    with catalog.open() as file:
        words = {word for line in file for word in components(line)}
    with forms.open() as file:
        for row in map(json.loads, file):
            if row["documents"] >= 3:
                words.update(components(row["term"]))
    counts = Counter()
    batches = pq.ParquetFile(wiki).iter_batches(batch_size=64, columns=["text"], use_threads=False)
    articles = (text for batch in batches for text in batch.column(0).to_pylist())
    for text in islice(articles, ARTICLES):
        counts.update(set(WORD.findall(text.lower())))
    words.update(word for word, count in counts.items() if count >= 3)
    data = ("\n".join(sorted(words)) + "\n").encode()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("the generated vocabulary differs from the spelling pin")
    with notice.open("x") as file:
        file.write(
            f"{output.name}: {len(words)} English spellings, SHA-256 {SHA256}. Research only.\n"
            f"Software names and their parts: {catalog} ({TERMS_SHA256}) and {forms} ({FORMS_SHA256}).\n"
            f"Keep the provenance.json files and notices in {ROOT}/notices and {DATA}/licences.\n"
            f"{attribution}, {licence}, {url} ({pin}). First {ARTICLES} articles only.\n"
            "Changes: lowercase words of three or more letters, in the catalogue or in at least three documents\n"
            "or articles. The derived list is offered under CC BY-SA 4.0, "
            "https://creativecommons.org/licenses/by-sa/4.0/.\n"
        )
    with output.open("xb") as file:
        file.write(data)
    return len(words)


class Spelling:
    """Carry an unfinished word alongside the language model's state. Charge it exactly once on closure."""

    def __init__(self, fusion, vocab, words):
        self.fusion = fusion
        self.start = (fusion.start, "")
        self.words = words
        self.pieces = [None] * len(vocab)
        for piece, token in vocab.items():
            self.pieces[token] = re.findall(r"[A-Za-z]+|[0-9]+|.", piece.replace("▁", " "))
        self.penalty = lru_cache(maxsize=32_768)(self._penalty)

    def _penalty(self, raw):
        if len(raw) < 3 or raw.isupper():
            return 0.0
        word = raw.lower()
        if word in self.words or (word.endswith("s") and word[:-1] in self.words):
            return 0.0
        if any(word[:i] in self.words and word[i:] in self.words for i in range(3, len(word) - 2)):
            return 0.0
        return -1.35 if len(word) == 3 else -2.7

    def extend(self, state, token):
        if self.fusion.mute[token]:
            return 0.0, state
        history, raw = state
        gain, history = self.fusion.extend(history, token)
        for part in self.pieces[token]:
            if part.isalpha():
                raw += part
            elif raw:
                gain += self.penalty(raw)
                raw = ""
        return gain, (history, raw)

    def end(self, state):
        history, raw = state
        return self.fusion.end(history) + self.penalty(raw)
