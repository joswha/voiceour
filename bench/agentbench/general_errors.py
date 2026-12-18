"""Explain shipping Granite's word errors on the December general-speech reference. Analysis only: no recognition.

    uv --no-config run --project bench --with whisper-normalizer==1.0.1 python bench/agentbench/general_errors.py \
        [--output .build/agentbench/w5/general/summary.json]

Inputs are the screen's 1,880-row manifest, every arm's raw transcripts and the published record. The record was
scored with whisper-normalizer 1.0.1, while the bench lock resolves 0.1.12, under which Granite's macro is 5.55%.
The run refuses unless every arm's per-set U-WER and macro equal the record, so the pin belongs to the command.

Alignment. Each transcript is aligned to its normalized reference by the scorer's own jiwer alignment (`slots`).
A region is a maximal run of edits between two correctly recognized words (`regions`); a row's regions hold all
its edits. What another arm wrote for the same reference span (`span`) says whether it agrees with Granite, with
the reference, or with neither. Arms that share another arm's weights (`TWINS`) are never evidence.

Cause. `classify` gives each region the first class that explains it: written conventions, then consensus, then
recognition.

- `number`: spelled letters against a joined abbreviation (`letters`), or digits, currency or percent on either
  side (`same_digits` when both sides hold the same digits).
- `compound` / `joined`: the same letters split differently.
- `disfluency`: only hesitations or discourse markers, a restated neighbour (`repetition`), or mostly words the
  reference marks or shows as cut off (`partial`).
- `function` / `contraction`: an apostrophe form the normalizer expands one way and the other side the other.
- `reference`: at least four of the five strongest other arms wrote exactly Granite's words; the kind is the
  class below the region would otherwise have had. Three of those five are Granite-family models, so every such
  region also has an unrelated model on Granite's side.
- `compound` / `spelling`: a name or unlisted word written as another spelling of the same sound.
- `burst`: three or more consecutive deleted or inserted words.
- `rare`: a reference word that is an acronym or a proper name by the cased reference's capitals, or outside the
  ordinary-word list after regular inflections. Four sets have lowercase references and the list holds many given
  names, so there a listed name counts as ordinary.
- `garbled`: every reference word is ordinary and Granite wrote a non-word.
- `function`: only closed-class words. `content`: the rest.

`CONVENTION` lists the kinds the summary counts as transcription convention; `reference` is counted apart and
everything else as recognition.

Apart from the classes, `piece` marks a non-word whose letters are the reference's minus one run (`dropped`) or
with one run doubled (`stuttered`): the signature of a lost or repeated CTC piece.

Headroom. `macro_if_fixed` removes one class's edits. Each region counts the distinct other arms that also miss
the reference there: none is `unique` to Granite, fewer than half `avoidable`, all `shared`; `by_arm` splits
every distinct arm's own errors the same way. The row oracle takes the better transcript per row; the word oracle
takes the second arm's span wherever it costs less inside a Granite region, a ROVER bound that knows the
reference. Two estimates do not know it: `routed_by_granite_confidence` sends the rows Granite is least confident
about to the second arm, at fixed fractions, never a fitted threshold; `majority_vote` takes the most frequent
reading at every reference word and gap, with the reference only aligning the arms. `interval` redraws speakers,
calls, sessions and sentences within each set.

The reference is an opened regression set. The summary holds counts and the confusions that recur in at least
three rows; nothing here is a rule to apply to transcripts.
"""

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from importlib.metadata import version
from pathlib import Path
from typing import NamedTuple

import jiwer
import numpy as np
from phones import phonetic

from voiceour_bench.normalizer import english_normalize
from voiceour_bench.report import read_jsonl

SCHEMA = "agentbench-general-errors-v1"
ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "benchmarks/data/asr-screen-20261212/speech.manifest.jsonl"
RESULTS = ROOT / ".build/asr-screen-20261212/results"
RECORD = ROOT / "benchmarks/results/20261212-larger-recognizer-screen.json"
WORDS = ROOT / "Sources/VoiceCore/Resources/ordinary-words.txt"
OUTPUT = ROOT / ".build/agentbench/w5/general/summary.json"

GRANITE = "granite-470m-prod"
TWINS = ("granite-470m-tcpp", "cohere-2b-en")
NATURAL = ("ls-clean", "ls-other", "ami", "earnings22", "gigaspeech", "spgispeech", "voxpopuli", "common-voice",
           "fleurs")
CLASSES = ("disfluency", "number", "compound", "reference", "burst", "rare", "garbled", "function", "content")
CONVENTION = frozenset({
    ("number", "same_digits"), ("number", "letters"), ("compound", "joined"), ("disfluency", "hesitation"),
    ("disfluency", "discourse_marker"), ("disfluency", "repetition"), ("disfluency", "partial"),
    ("function", "contraction"),
})
STRONGEST, CONSENSUS, BURST, RECURRING = 5, 4, 3, 3
ROUTED = (0.1, 0.2, 0.3, 0.5)
DRAWS, SEED = 4000, 20261218

HESITATIONS = frozenset("ah aah oh ooh eh er erm uhm uhmm ehm hm huh uhhuh aha aw ha mhmm mmhmm".split())
MARKERS = frozenset("yeah yep okay well so like right".split())
MARKER_PAIRS = (("you", "know"), ("i", "mean"))
FUNCTION = frozenset(
    "a an the and or but nor so if because as than that whether while of to in on at by for with from into onto "
    "about over under up out off through between against during before after i you he she it we they me him her us "
    "them my your his its our their this these those who whom whose which what there here is are was were be been "
    "being am do does did have has had having will would shall should can could may might must not no yes".split()
)
ARTICLES = frozenset(("a", "an", "the"))
EXPANSIONS = {"is": ("s",), "has": ("s",), "us": ("s",), "would": ("d", "ed"), "had": ("d",)}
SUFFIXES = ("s", "es", "ed", "d", "ing", "ly", "er")
ENDINGS = frozenset(("", "s", "es", "d", "ed", "ing", "e"))
NUMERIC = re.compile(r"[\d$€£%]")
SPELLED = {"one": "1", "ones": "1", "ii": "2", "iii": "3", "iv": "4"}
CUT = re.compile(r"[^\W\d_]+-[,.?!]*")
OH = re.compile(r"\boh\b", re.IGNORECASE)


class Row(NamedTuple):
    """One manifest row: normalized reference words and what only its raw reference can tell."""

    id: str
    split: str
    cluster: str
    ref: list[str]
    oh: bool
    cut: frozenset[int]
    capitals: frozenset[str]
    names: frozenset[str]


class Region(NamedTuple):
    """One run of Granite's edits. `agree` is how many of the strongest five wrote Granite's words, `costs` each
    distinct other arm's edits on the same reference span."""

    row: int
    ref: tuple[str, ...]
    hyp: tuple[str, ...]
    sub: int
    dele: int
    ins: int
    cause: str
    kind: str
    piece: str | None
    agree: int
    costs: dict[str, int]

    @property
    def edits(self) -> int:
        return self.sub + self.dele + self.ins

    @property
    def wrong(self) -> int:
        return sum(cost > 0 for cost in self.costs.values())


class Scale(NamedTuple):
    """Reference words per row and the natural sets' row masks: what turns edit counts into the macro."""

    sizes: np.ndarray
    masks: dict[str, np.ndarray]

    def rates(self, edits: np.ndarray) -> dict[str, float]:
        return {name: float(100 * edits[mask].sum() / self.sizes[mask].sum()) for name, mask in self.masks.items()}

    def macro(self, edits: np.ndarray) -> float:
        rates = self.rates(edits)
        return float(np.mean([rates[name] for name in NATURAL]))

    def points(self, found: list[Region], saved_by: str | None = None) -> float:
        """What these regions add to the macro, or what taking `saved_by`'s cheaper spans would remove."""
        edits = np.zeros(len(self.sizes))
        for region in found:
            edits[region.row] += region.edits if saved_by is None else max(0, region.edits - region.costs[saved_by])
        return self.macro(edits)


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def words(text: str | None) -> list[str]:
    return english_normalize(text).split()


def slots(ref: list[str], hyp: list[str]) -> tuple[list[str | None], list[tuple[str, ...]]]:
    """The scorer's alignment: the hypothesis word at each reference word (None when deleted) and the words
    inserted before each reference position, the last position being the end."""
    at: list[str | None] = [None] * len(ref)
    gaps: list[tuple[str, ...]] = [()] * (len(ref) + 1)
    if not ref:
        gaps[0] = tuple(hyp)
        return at, gaps
    for chunk in jiwer.process_words(" ".join(ref), " ".join(hyp)).alignments[0]:
        said = hyp[chunk.hyp_start_idx:chunk.hyp_end_idx]
        if chunk.type == "insert":
            gaps[chunk.ref_start_idx] = tuple(said)
        elif chunk.type != "delete":
            at[chunk.ref_start_idx:chunk.ref_end_idx] = said
    return at, gaps


def regions(ref: list[str], at: list[str | None], gaps: list[tuple[str, ...]]) -> list[tuple[int, int]]:
    """Reference spans [start, end) of the maximal edit runs. A pure insertion is an empty span at its position."""
    found, start = [], 0
    while start <= len(ref):
        end = start
        while end < len(ref) and at[end] != ref[end]:
            end += 1
        if end > start or gaps[start]:
            found.append((start, end))
        start = end + 1
    return found


def span(at: list[str | None], gaps: list[tuple[str, ...]], start: int, end: int) -> tuple[str, ...]:
    """What an arm wrote for reference words [start, end), with the insertions on both sides of each."""
    said = list(gaps[start])
    for k in range(start, end):
        if at[k] is not None:
            said.append(at[k])
        said.extend(gaps[k + 1])
    return tuple(said)


def counts(ref: list[str], at: list[str | None], gaps: list[tuple[str, ...]], start: int, end: int) -> Counter:
    """Substitutions, deletions and insertions an arm makes on reference words [start, end)."""
    tally = Counter(ins=sum(len(gaps[k]) for k in range(start, end + 1)))
    for k in range(start, end):
        if at[k] is None:
            tally["dele"] += 1
        elif at[k] != ref[k]:
            tally["sub"] += 1
    return tally


def cased(text: str) -> tuple[frozenset[str], frozenset[str]]:
    """Lowercased acronyms (two or more capitals) and proper names (a capital that does not open a sentence)."""
    capitals, names, opening = set(), set(), True
    for token in text.split():
        letters = re.sub(r"[\W_]", "", token)
        if sum(c.isupper() for c in letters) > 1:
            capitals.add(letters.lower())
        elif letters[:1].isupper() and len(letters) > 1 and not opening and not token.startswith(("I'", "I’")):
            names.add(letters.lower())
        opening = token[-1] in ".?!"
    return frozenset(capitals), frozenset(names)


def ordinary(word: str, known: frozenset[str]) -> bool:
    """A headword of the list, a regular inflection or a -men plural of one, or a number."""
    if word in known or NUMERIC.search(word) or (word.endswith("men") and word[:-3] + "man" in known):
        return True
    for suffix in SUFFIXES:
        stem = word[: -len(suffix)]
        if len(stem) > 1 and word.endswith(suffix):
            doubled = stem[-1] == stem[-2] and stem[:-1] in known
            if stem in known or stem + "e" in known or doubled or (stem[-1] == "i" and stem[:-1] + "y" in known):
                return True
    return False


def markers(said: tuple[str, ...], oh: bool) -> int | None:
    """How many discourse-marker words `said` holds when it is nothing but fillers, else None. The normalizer
    writes "oh" as 0, so a 0 is a hesitation where the raw text says "oh"."""
    found, k = 0, 0
    while k < len(said):
        if said[k:k + 2] in MARKER_PAIRS:
            found, k = found + 2, k + 2
        elif said[k] in MARKERS:
            found, k = found + 1, k + 1
        elif said[k] in HESITATIONS or (oh and said[k] == "0"):
            k += 1
        else:
            return None
    return found


def restated(said: tuple[str, ...], before: list[str], after: list[str]) -> bool:
    """Whether `said` only repeats the words next to it: a stutter or a restart."""
    n = len(said)
    return n > 0 and (list(said) in (before[-n:], after[:n]) or all(w in before[-1:] + after[:1] for w in said))


def digits(said: tuple[str, ...]) -> str:
    return "".join(re.sub(r"\D", "", SPELLED.get(word, word)) for word in said)


def lettered(spelled: tuple[str, ...], joined: tuple[str, ...]) -> bool:
    """Whether a run of two or more single letters in `spelled` is one word of `joined`."""
    run = ""
    for word in (*spelled, ""):
        if len(word) == 1 and word.isalpha():
            run += word
            continue
        if len(run) > 1 and run in joined:
            return True
        run = ""
    return False


def fragments(row: Row, start: int, end: int, known: frozenset[str]) -> int:
    """How many reference words of the span are cut off: marked so in the raw reference, a stray letter outside a
    spelled run, or an unlisted prefix of the word that follows."""
    ref, found = row.ref, 0
    for k in range(start, end):
        word, after = ref[k], ref[k + 1] if k + 1 < len(ref) else ""
        lone = len(word) == 1 and word.isalpha() and word not in "ai"
        beside = any(len(w) == 1 and w.isalpha() for w in (ref[k - 1] if k else "", after))
        prefix = len(after) > len(word) > 1 and after.startswith(word) and not ordinary(word, known)
        found += k in row.cut or (lone and not beside) or prefix
    return found


def contraction(ref: tuple[str, ...], hyp: tuple[str, ...]) -> bool:
    short, long = sorted((ref, hyp), key=len)
    return (len(short) == 1 and len(long) == 2
            and short[0] in {long[0] + suffix for suffix in EXPANSIONS.get(long[1], ())})


def inflected(left: str, right: str, known: frozenset[str]) -> bool:
    """Two forms of one stem: a bare stem against an ending, or two endings of a listed stem."""
    shared = next((k for k, (a, b) in enumerate(zip(left, right, strict=False)) if a != b), min(len(left), len(right)))
    stem, ends = left[:shared], {left[shared:], right[shared:]}
    if shared < 3 or left == right or not ends <= ENDINGS:
        return False
    return "" in ends or stem.endswith("e") or (ends != {"s", "d"} and (stem in known or stem + "e" in known))


def piece(ref: tuple[str, ...], hyp: tuple[str, ...]) -> str | None:
    """`dropped` when Granite's letters are the reference's minus one run, `stuttered` when they are the
    reference's with one run doubled."""
    short, long = sorted(("".join(ref), "".join(hyp)), key=len)
    if not short or len(short) == len(long):
        return None
    head = next((k for k, (a, b) in enumerate(zip(short, long, strict=False)) if a != b), len(short))
    tail = len(long) - (len(short) - head)
    if short[head:] != long[tail:]:
        return None
    if long == "".join(ref):
        return "dropped"
    run = long[head:tail]
    return "stuttered" if run in (long[head - len(run):head], long[tail:tail + len(run)]) else None


def convention(row: Row, start: int, end: int, hyp: tuple[str, ...], oh: bool,
               known: frozenset[str]) -> tuple[str, str] | None:
    """The class and kind of a region that two ways of writing the same speech explain, else None. `oh` says the
    raw hypothesis holds "oh"."""
    ref = tuple(row.ref[start:end])
    if lettered(ref, hyp) or lettered(hyp, ref):
        return "number", "letters"
    if any(NUMERIC.search(w) and not (row.oh and w == "0") for w in ref) or any(
            NUMERIC.search(w) and not (oh and w == "0") for w in hyp):
        return "number", "same_digits" if digits(ref) and digits(ref) == digits(hyp) else "different_digits"
    if "".join(ref) == "".join(hyp):
        return "compound", "joined"
    ref_markers, hyp_markers = markers(ref, row.oh), markers(hyp, oh)
    if ref_markers is not None and hyp_markers is not None:
        return "disfluency", "discourse_marker" if ref_markers or hyp_markers else "hesitation"
    before, after = row.ref[:start], row.ref[end:]
    if (not hyp and restated(ref, before, after)) or (not ref and restated(hyp, before, after)):
        return "disfluency", "repetition"
    if 2 * fragments(row, start, end, known) >= max(1, len(ref)):
        return "disfluency", "partial"
    if contraction(ref, hyp):
        return "function", "contraction"
    return None


def recognition(row: Row, start: int, end: int, hyp: tuple[str, ...], tally: Counter, known: frozenset[str],
                vocabulary: frozenset[str]) -> tuple[str, str]:
    """The class and kind of a region that no written convention explains."""
    ref = tuple(row.ref[start:end])
    acronyms = [w for w in ref if w in row.capitals]
    named = [w for w in ref if w in row.names]
    unlisted = [w for w in ref if not ordinary(w, known)]
    homophone = bool(ref and hyp) and phonetic("".join(ref)) == phonetic("".join(hyp))
    if homophone and (named or unlisted) and not acronyms:
        return "compound", "spelling"
    if tally["dele"] >= BURST:
        return "burst", "truncated_end" if end == len(row.ref) else "missed_start" if not start else "missed_inside"
    if tally["ins"] >= BURST:
        near = row.ref[max(0, start - BURST):end + BURST]
        return "burst", "inserted_repeat" if all(w in near for w in hyp) else "inserted_speech"
    if acronyms or named or unlisted:
        return "rare", "acronym" if acronyms else "proper_name" if named else "unlisted"
    if any(not ordinary(w, known) and w not in vocabulary for w in hyp):
        return "garbled", "non_word"
    if all(w in FUNCTION for w in ref + hyp):
        return "function", "article" if all(w in ARTICLES for w in ref + hyp) else "other"
    if len(ref) == len(hyp) == 1 and inflected(ref[0], hyp[0], known):
        return "content", "inflection"
    return "content", "near_homophone" if homophone else "other"


def classify(row: Row, start: int, end: int, hyp: tuple[str, ...], tally: Counter, agree: int, oh: bool,
             known: frozenset[str], vocabulary: frozenset[str]) -> tuple[str, str]:
    """The first class that explains one Granite region, and its kind. A region the strongest arms agree on is
    `reference`, its kind the class it would otherwise have had."""
    explained = convention(row, start, end, hyp, oh, known)
    if explained:
        return explained
    cause, kind = recognition(row, start, end, hyp, tally, known, vocabulary)
    return ("reference", cause) if agree >= CONSENSUS else (cause, kind)


def cut_off(text: str, ref: list[str]) -> frozenset[int]:
    """Positions of the reference words that the raw reference ends with a hyphen: speech broken off."""
    tokens, found = text.split(), set()
    for k, token in enumerate(tokens):
        if CUT.fullmatch(token):
            position = len(words(" ".join(tokens[:k])))
            if ref[position:position + 1] == words(token):
                found.add(position)
    return frozenset(found)


def load(manifest: Path, results: Path) -> tuple[list[Row], dict[str, list[str]], list[float]]:
    """Rows, every arm's raw transcripts in manifest order, and Granite's confidences."""
    rows = []
    for r in read_jsonl(manifest):
        ref = words(r["reference"])
        rows.append(Row(r["id"], r["split"], r["gate_cluster"], ref, bool(OH.search(r["reference"])),
                        cut_off(r["reference"], ref), *cased(r.get("formatted_reference") or r["reference"])))
    raw, confidence = {}, []
    for path in sorted(results.glob("*.speech.jsonl")):
        arm = path.name.removesuffix(".speech.jsonl")
        by_id = {r["id"]: r for r in read_jsonl(path) if r.get("type") == "row"}
        raw[arm] = [by_id[row.id].get("raw_transcript") or "" for row in rows]
        if arm == GRANITE:
            confidence = [by_id[row.id]["confidence"] for row in rows]
    return rows, raw, confidence


def plurality(readings: list):
    """The most frequent reading, the earliest arm's on a tie."""
    tally = Counter(readings)
    return max(readings, key=tally.get)


def vote(rows: list[Row], aligned: dict[str, list], arms: list[str]) -> np.ndarray:
    """Edits per row of a word-level vote among `arms`, the first breaking ties. The reference aligns the arms,
    which a real ROVER has to do without, so this is the vote's best case."""
    edits = np.zeros(len(rows))
    for index, row in enumerate(rows):
        readings = [aligned[arm][index] for arm in arms]
        for k in range(len(row.ref) + 1):
            edits[index] += len(plurality([gaps[k] for _, gaps in readings]))
            if k < len(row.ref):
                edits[index] += plurality([at[k] for at, _ in readings]) != row.ref[k]
    return edits


def analyse(rows: list[Row], raw: dict[str, list[str]], known: frozenset[str]):
    """Every arm's alignment and edits per row, the scale, the distinct other arms from strongest to weakest, and
    every Granite region with its cause."""
    aligned = {arm: [slots(row.ref, words(text)) for row, text in zip(rows, texts, strict=True)]
               for arm, texts in raw.items()}
    scale = Scale(np.array([len(row.ref) for row in rows], dtype=float),
                  {name: np.array([row.split == name for row in rows]) for name in sorted({r.split for r in rows})})
    edits = {arm: np.array([sum(counts(row.ref, *pair, 0, len(row.ref)).values())
                            for row, pair in zip(rows, pairs, strict=True)], dtype=float)
             for arm, pairs in aligned.items()}
    others = sorted((arm for arm in raw if arm != GRANITE and arm not in TWINS),
                    key=lambda arm: scale.macro(edits[arm]))
    vocabulary = frozenset(word for row in rows for word in row.ref)
    found = []
    for index, row in enumerate(rows):
        at, gaps = aligned[GRANITE][index]
        oh = bool(OH.search(raw[GRANITE][index]))
        for start, end in regions(row.ref, at, gaps):
            ref, hyp = tuple(row.ref[start:end]), span(at, gaps, start, end)
            tally = counts(row.ref, at, gaps, start, end)
            agree = sum(span(*aligned[arm][index], start, end) == hyp for arm in others[:STRONGEST])
            costs = {arm: sum(counts(row.ref, *aligned[arm][index], start, end).values()) for arm in others}
            cause, kind = classify(row, start, end, hyp, tally, agree, oh, known, vocabulary)
            broken = any(not ordinary(w, known) and w not in vocabulary for w in hyp)
            found.append(Region(index, ref, hyp, tally["sub"], tally["dele"], tally["ins"], cause, kind,
                                piece(ref, hyp) if broken else None, agree, costs))
    return aligned, edits, scale, others, found


def reproduce(edits: dict[str, np.ndarray], scale: Scale, record: dict) -> dict:
    """Granite's per-set U-WER and macro as published, or a refusal naming the normalizer. The record's macro
    averages the rounded per-set values."""
    mine = {}
    for arm, values in edits.items():
        by_split = {name: round(rate, 2) for name, rate in scale.rates(values).items()}
        mine[arm] = {"uwer_by_split": by_split,
                     "uwer_macro_natural": round(float(np.mean([by_split[name] for name in NATURAL])), 2)}
    theirs = {a["label"]: {k: a[k] for k in ("uwer_by_split", "uwer_macro_natural")} for a in record["arms"]}
    if mine != theirs:
        differ = sorted(arm for arm in mine.keys() | theirs.keys() if mine.get(arm) != theirs.get(arm))
        raise SystemExit(
            f"U-WER differs from the published record for {', '.join(differ)}: whisper-normalizer is "
            f"{version('whisper-normalizer')} and the record used 1.0.1"
        )
    return {"arms_matching_record": len(mine), **mine[GRANITE]}


def evidence(found: list[Region], scale: Scale, others: list[str]) -> dict:
    """Edit counts and macro points of some regions, and of those where the other arms side with Granite
    (`consensus` four of the strongest five, `unanimous` all five) or with the reference."""
    subsets = {
        "consensus": [r for r in found if r.agree >= CONSENSUS],
        "unanimous": [r for r in found if r.agree == STRONGEST],
        "unique": [r for r in found if not r.wrong],
        "avoidable": [r for r in found if 2 * r.wrong < len(others)],
        "shared": [r for r in found if r.wrong == len(others)],
    }
    return {
        "regions": len(found), "sub": sum(r.sub for r in found), "del": sum(r.dele for r in found),
        "ins": sum(r.ins for r in found), "edits": sum(r.edits for r in found),
        "macro_points": round(scale.points(found), 3),
        **{f"{name}_edits": sum(r.edits for r in group) for name, group in subsets.items()},
        **{f"{name}_points": round(scale.points(group), 3) for name, group in subsets.items()},
    }


def brief(part: list[Region], size: float, others: list[str]) -> dict:
    """One class within one set: counts, and its share of that set's U-WER in points."""
    return {
        "regions": len(part), "sub": sum(r.sub for r in part), "del": sum(r.dele for r in part),
        "ins": sum(r.ins for r in part), "uwer_points": round(100 * sum(r.edits for r in part) / size, 2),
        "unique_edits": sum(r.edits for r in part if not r.wrong),
        "avoidable_edits": sum(r.edits for r in part if 2 * r.wrong < len(others)),
        "shared_edits": sum(r.edits for r in part if r.wrong == len(others)),
    }


def taxonomy(found: list[Region], rows: list[Row], scale: Scale, others: list[str], base: float) -> dict:
    by_cause, by_kind, by_split = defaultdict(list), defaultdict(list), defaultdict(list)
    for region in found:
        by_cause[region.cause].append(region)
        by_kind[region.cause, region.kind].append(region)
        by_split[rows[region.row].split, region.cause].append(region)
    classes = {}
    for cause in CLASSES:
        group = by_cause[cause]
        classes[cause] = {
            **evidence(group, scale, others), "macro_if_fixed": round(base - scale.points(group), 3),
            "saved_by": {arm: round(scale.points(group, arm), 3) for arm in others},
            "kinds": {kind: evidence(part, scale, others) for (c, kind), part in sorted(by_kind.items()) if c == cause},
        }
    corpora = {}
    for name in NATURAL:
        size = scale.sizes[scale.masks[name]].sum()
        parts = {cause: by_split[name, cause] for cause in CLASSES}
        everything = [region for part in parts.values() for region in part]
        corpora[name] = {
            "rows": int(scale.masks[name].sum()), "words": int(size),
            "uwer": round(100 * sum(r.edits for r in everything) / size, 2),
            "sub": sum(r.sub for r in everything), "del": sum(r.dele for r in everything),
            "ins": sum(r.ins for r in everything),
            "classes": {cause: brief(part, size, others) for cause, part in parts.items() if part},
        }
    return {"classes": classes, "corpora": corpora}


def overlap(found: list[Region], scale: Scale, others: list[str]) -> dict:
    """Granite's regions by how many distinct other arms also miss the reference there."""
    groups = defaultdict(list)
    for region in found:
        groups[region.wrong].append(region)
    return {str(k): {"regions": len(groups[k]), "edits": sum(r.edits for r in groups[k]),
                     "macro_points": round(scale.points(groups[k]), 3)} for k in range(len(others) + 1)}


def oracles(found: list[Region], rows: list[Row], aligned: dict[str, list], edits: dict[str, np.ndarray],
            scale: Scale, others: list[str], confidence: list[float], record: dict) -> dict:
    """Granite with each second arm: row oracle, word oracle and confidence routing. Then with several arms: the
    oracles and the vote."""
    base, published = edits[GRANITE], {arm["label"]: arm for arm in record["arms"]}
    natural = np.array([row.split in NATURAL for row in rows])
    order = np.argsort(np.where(natural, confidence, np.inf), kind="stable")

    def word(arms: list[str]) -> float:
        best = np.zeros(len(rows))
        for region in found:
            best[region.row] += min(region.edits, *(region.costs[arm] for arm in arms))
        return scale.macro(best)

    pairs = {}
    for arm in others:
        routed = {}
        for fraction in ROUTED:
            mixed, chosen = base.copy(), order[: round(fraction * natural.sum())]
            mixed[chosen] = edits[arm][chosen]
            routed[str(fraction)] = round(scale.macro(mixed), 3)
        pairs[arm] = {
            "model_bytes": published[arm]["model_bytes"],
            "resident_bytes_with_granite": published[arm]["model_bytes"] + published[GRANITE]["model_bytes"],
            "p95_ms": published[arm]["latency_ms"]["all_p95"],
            "alone": round(scale.macro(edits[arm]), 3),
            "row_oracle": round(scale.macro(np.minimum(base, edits[arm])), 3),
            "word_oracle": round(word([arm]), 3), "routed_by_granite_confidence": routed,
            "rows_better": int((edits[arm] < base)[natural].sum()),
            "rows_worse": int((edits[arm] > base)[natural].sum()),
        }
    best_arm = [min(scale.rates(values)[name] for values in edits.values()) for name in NATURAL]
    return {
        "pairs": pairs,
        "all_arms": {"row_oracle": round(scale.macro(np.minimum.reduce([base, *(edits[a] for a in others)])), 3),
                     "word_oracle": round(word(others), 3)},
        "majority_vote": {f"granite_and_{n}_strongest": round(scale.macro(vote(rows, aligned, [GRANITE, *others[:n]])),
                                                              3) for n in (2, 4, len(others))},
        "best_arm_per_corpus": round(float(np.mean(best_arm)), 3),
    }


def shape(region: Region, known: frozenset[str]) -> str:
    """What a region looks like whatever its cause: the recurring pattern behind pairs that seldom repeat."""
    ref, hyp = region.ref, region.hyp
    if len(ref) == len(hyp) == 1 and inflected(ref[0], hyp[0], known):
        return "inflection"
    kind = "function" if all(w in FUNCTION for w in ref + hyp) else "other"
    if ref and hyp:
        return f"{kind}_substituted" if len(ref) == len(hyp) else "rewritten"
    return f"{kind}_deleted" if ref else f"{kind}_inserted"


def confusions(found: list[Region], rows: list[Row], known: frozenset[str]) -> dict:
    """Shapes of all regions and the confusions that recur in at least three rows, by what their regions were
    classed as. A region of equal lengths gives word pairs, a deletion or insertion single words (a discourse
    marker stays whole), any other region the phrase."""
    seen = defaultdict(lambda: {"count": 0, "rows": set(), "corpora": set(), "causes": Counter()})
    shapes, units = defaultdict(Counter), Counter()
    for region in found:
        if len(region.ref) == len(region.hyp):
            pairs = list(zip(region.ref, region.hyp, strict=True))
        elif (region.ref and region.hyp) or region.kind == "discourse_marker":
            pairs = [(" ".join(region.ref), " ".join(region.hyp))]
        else:
            pairs = [(w, "") for w in region.ref] + [("", w) for w in region.hyp]
        group = ("convention" if (region.cause, region.kind) in CONVENTION
                 else "reference" if region.cause == "reference" else "recognition")
        shapes[group][shape(region, known)] += region.edits
        units[group] += len(pairs)
        for pair in pairs:
            entry = seen[group, pair]
            entry["count"] += 1
            entry["rows"].add(region.row)
            entry["corpora"].add(rows[region.row].split)
            entry["causes"][f"{region.cause}/{region.kind}"] += 1
    listed = defaultdict(list)
    for (group, (ref, hyp)), entry in seen.items():
        if len(entry["rows"]) >= RECURRING:
            listed[group].append({"reference": ref, "granite": hyp, "count": entry["count"],
                                  "rows": len(entry["rows"]), "corpora": len(entry["corpora"]),
                                  "causes": dict(entry["causes"].most_common())})
    return {
        group: {
            "units": units[group], "recurring_units": sum(item["count"] for item in listed[group]),
            "edits_by_shape": dict(shapes[group].most_common()),
            "pairs": sorted(listed[group], key=lambda item: (-item["count"], item["reference"], item["granite"])),
        }
        for group in sorted(units)
    }


def interval(edits: np.ndarray, rows: list[Row], scale: Scale) -> dict:
    """95% percentile interval of the macro when speakers, calls, sessions and sentences are redrawn within each
    set: how far another draw of the same test sets may land from this one."""
    rng, draws = np.random.default_rng(SEED), np.zeros(DRAWS)
    for name in NATURAL:
        members = np.flatnonzero(scale.masks[name])
        position = {cluster: k for k, cluster in enumerate(sorted({rows[k].cluster for k in members}))}
        sums = np.zeros((2, len(position)))
        for k in members:
            sums[:, position[rows[k].cluster]] += (edits[k], scale.sizes[k])
        weights = rng.multinomial(len(position), np.full(len(position), 1 / len(position)), size=DRAWS)
        draws += 100 * (weights @ sums[0]) / (weights @ sums[1]) / len(NATURAL)
    low, high = np.percentile(draws, [2.5, 97.5])
    return {"draws": DRAWS, "seed": SEED, "clusters": len({row.cluster for row in rows if row.split in NATURAL}),
            "standard_error": round(float(draws.std()), 3), "ci95": [round(float(low), 2), round(float(high), 2)],
            "share_of_draws_below_5": round(float((draws < 5).mean()), 4)}


def idiosyncrasy(rows: list[Row], aligned: dict[str, list], scale: Scale, arms: list[str]) -> dict:
    """Each distinct arm's own error regions by how many of the other distinct arms miss the reference there, in
    macro points: whether Granite is unusually alone in its errors."""
    report = {}
    for arm in arms:
        rest = [other for other in arms if other != arm]
        edits = {name: np.zeros(len(rows)) for name in ("all", "unique", "avoidable", "shared")}
        for index, row in enumerate(rows):
            at, gaps = aligned[arm][index]
            for start, end in regions(row.ref, at, gaps):
                cost = sum(counts(row.ref, at, gaps, start, end).values())
                wrong = sum(any(counts(row.ref, *aligned[other][index], start, end).values()) for other in rest)
                for name, member in (("all", True), ("unique", not wrong), ("avoidable", 2 * wrong < len(rest)),
                                     ("shared", wrong == len(rest))):
                    edits[name][index] += cost * member
        report[arm] = {name: round(scale.macro(values), 3) for name, values in edits.items()}
    return report


def summarize(manifest: Path, results: Path, record_path: Path, ordinary_words: Path) -> dict:
    rows, raw, confidence = load(manifest, results)
    record = json.loads(record_path.read_bytes())
    known = frozenset(ordinary_words.read_text().split())
    aligned, edits, scale, others, found = analyse(rows, raw, known)
    reproduction = reproduce(edits, scale, record)
    base = scale.macro(edits[GRANITE])
    natural = [region for region in found if rows[region.row].split in NATURAL]
    written = [r for r in natural if (r.cause, r.kind) in CONVENTION]
    suspect = [r for r in natural if r.cause == "reference"]
    heard = [r for r in natural if r.cause != "reference" and (r.cause, r.kind) not in CONVENTION]
    return {
        "schema": SCHEMA,
        "inputs": {
            "manifest_sha256": digest(manifest), "record_sha256": digest(record_path),
            "ordinary_words_sha256": digest(ordinary_words), "whisper_normalizer": version("whisper-normalizer"),
            "transcripts_sha256": {arm: digest(results / f"{arm}.speech.jsonl") for arm in sorted(raw)},
        },
        "reproduction": reproduction,
        "arms": {"strongest_five": others[:STRONGEST], "others": others, "twins_excluded": list(TWINS)},
        "macro": round(base, 3),
        "interval": interval(edits[GRANITE], rows, scale),
        "all": evidence(natural, scale, others),
        **taxonomy(natural, rows, scale, others, base),
        "piece_artifacts": {kind: evidence([r for r in natural if r.piece == kind], scale, others)
                            for kind in ("dropped", "stuttered")},
        "others_wrong": overlap(natural, scale, others),
        "by_arm": idiosyncrasy(rows, aligned, scale, [GRANITE, *others]),
        "headroom": {
            "macro_without_unique": round(base - scale.points([r for r in natural if not r.wrong]), 3),
            "macro_without_avoidable": round(
                base - scale.points([r for r in natural if 2 * r.wrong < len(others)]), 3),
            "macro_of_shared_by_all": round(scale.points([r for r in natural if r.wrong == len(others)]), 3),
            "convention": evidence(written, scale, others),
            "reference": evidence(suspect, scale, others),
            "recognition": evidence(heard, scale, others),
        },
        "oracle": oracles(natural, rows, aligned, edits, scale, others, confidence, record),
        "confusions": confusions(natural, rows, known),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--results", type=Path, default=RESULTS)
    parser.add_argument("--record", type=Path, default=RECORD)
    parser.add_argument("--ordinary", type=Path, default=WORDS)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    summary = summarize(args.manifest, args.results, args.record, args.ordinary)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    print(f"macro {summary['macro']:.3f}, 95% {summary['interval']['ci95']}: {args.output}")
    for cause, entry in summary["classes"].items():
        print(f"{cause:10s} S {entry['sub']:3d}  D {entry['del']:3d}  I {entry['ins']:3d}  "
              f"{entry['macro_points']:.3f} points  unique {entry['unique_points']:.3f}  "
              f"avoidable {entry['avoidable_points']:.3f}  shared {entry['shared_points']:.3f}")


if __name__ == "__main__":
    main()
