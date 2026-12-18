"""W2: build a deterministic spelling table from public developer documents, then match equivalent token spans."""

import json
import re
from collections import Counter, defaultdict

from native import DATA, FACTORY
from wave1 import CATALOG, ORDINARY

FORMS = DATA / "w2/prior/forms.jsonl"
# Do not match inside a URL, flag, abbreviation, existing identifier or punctuation-delimited field.
WORD = re.compile(r'''(?<!\S)[("'“‘]*([A-Za-z0-9]+)(?=[.,;:!?"'”’)]*(?:\s|$))''')
FORM = re.compile(r"[A-Za-z0-9]+(?:[._ -][A-Za-z0-9]+)*")
GAPS = str.maketrans("", "", "-_. ")


def key(term: str) -> str:
    return term.translate(GAPS).lower()


def build(forms, catalogue, ordinary: set[str], reserved: set[str]) -> dict[str, str]:
    """Use document support before falling back to one uncontested catalogue spelling."""
    mass, documents = defaultdict(Counter), Counter()
    for row in forms:
        name = row["term"]
        if FORM.fullmatch(name) and len(name) <= 64:
            mass[key(name)][name] += row["count"]
            documents[name] += row["documents"]
    entries = defaultdict(set)
    for name in catalogue:
        if FORM.fullmatch(name) and len(name) <= 64:
            entries[key(name)].add(name)
    spellings = {}
    for k in sorted(mass.keys() | entries.keys()):
        if len(k) < 3 or k.isdigit() or k in ordinary or k in reserved:
            continue
        counts = mass.get(k)
        if counts and max(documents[name] for name in counts) >= 3:
            spelling, count = counts.most_common(1)[0]
            if documents[spelling] < 3 or 4 * count < 3 * counts.total():
                continue
        else:
            names = entries.get(k)
            if not names or len(names) != 1 or (counts and counts.keys() - names):
                continue
            spelling = next(iter(names))
        if any(c.isupper() or c.isdigit() or c in "._-" for c in spelling):
            spellings[k] = spelling
    return spellings


class Spelling:
    def __init__(self, names: dict[str, str], ordinary: set[str], reserved: set[str]):
        self.names = names
        self.ordinary = ordinary
        self.reserved = reserved

    @classmethod
    def load(cls):
        ordinary = set(ORDINARY.read_text().splitlines())
        reserved = {key(r["term"]) for r in json.loads(FACTORY.read_bytes())}
        with FORMS.open() as forms, CATALOG.open() as catalogue:
            table = build(map(json.loads, forms), (line.rstrip("\n") for line in catalogue), ordinary, reserved)
        return cls(table, ordinary, reserved)

    def render(self, text: str) -> str:
        spans = list(WORD.finditer(text))
        chunks = []
        previous = i = 0
        while i < len(spans):
            start = spans[i].start(1)
            name = ""
            cue = False
            longest = None
            for j in range(i, min(i + 5, len(spans))):
                if j > i and text[spans[j - 1].end(1):spans[j].start(1)] != " ":
                    break
                part = spans[j].group(1)
                low = part.lower()
                if low in self.reserved or (not part.isupper() and any(c.isupper() for c in part[1:])):
                    break
                # A non-word, a digit, or individually spelled capital letters supply an independent cue.
                cue |= low not in self.ordinary or (part.isupper() and part not in {"I", "A"}) or part.isdigit()
                name += low
                if cue and name in self.names:
                    longest = j, self.names[name]
            if longest is None:
                i += 1
                continue
            last, spelling = longest
            end = spans[last].end(1)
            if spelling != text[start:end]:
                chunks.extend((text[previous:start], spelling))
                previous = end
            i = last + 1
        if not chunks:
            return text
        chunks.append(text[previous:])
        return "".join(chunks)
