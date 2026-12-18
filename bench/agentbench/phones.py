"""Shortlist the catalog names a raw transcript may have meant. Retrieval only: nothing here rewrites text.

    uv --no-config run --project bench python bench/agentbench/phones.py TERMS [--ordinary WORDS] [-k 16] < transcripts

`Index(terms, ordinary).query(text, k)` returns at most `k` distinct supplied terms, best evidence first. It sees
the raw transcript only and never scans the catalog: every span of up to six adjacent pieces is hashed into tables.

- Exact: the span without case, spaces or symbols equals the term's ("git hub", "pullrequest", "node dot js",
  "c plus plus", a plural or possessive), also after reading letter names and number words ("see mux",
  "k eight s", "base sixty four").
- Fine: the same consonant classes and vowel slots ("pie torch", "jay son"). Coarse: the same consonants
  ("engine x", "sequel"). Broad: also deaf to r before a consonant, th against t and m against n ("super base").
  A term is read segment by segment along its case and digit boundaries, and once more as one lowercase word.
- Near: one consonant from an unexplained non-word, within a third of the letters.

Phonetic candidates are ranked per span by letter edit distance and lose one priority step per rank, so every
span places its best candidate before any span's second. `ordinary` is a headword list without inflections. It
demotes and never removes: a dictionary word still retrieves a name spelled like it, after the stronger evidence
unless the name is mixed-case ("javascript" for "JavaScript"), and alone it anchors only the weak phonetic
grades. A non-word that no catalog entry explains is the strong anchor. Every bound below was fixed on invented
examples before any recognizer output, catalog or label was read; none is fitted.
"""

import argparse
import heapq
import json
import re
import sys
from functools import lru_cache, reduce
from pathlib import Path

WORDS = Path("Sources/VoiceCore/Resources/ordinary-words.txt")

# Priority before the per-span rank is added. Lower is better.
EXACT, SAME, FINE, WEAK_EXACT, COARSE, NEAR, WEAK_FINE, WEAK_COARSE, WEAK_NEAR, FILLER = range(10)
PIECES, LONG = 6, 4  # a span holds at most six pieces, at most four of them longer than a letter
SCAN = 64  # entries ranked from one phonetic bucket, the nearest in length when it holds more
KEEP, WEAK_KEEP = 4, 2  # ranks a span may offer per grade
FINE_FLOOR, COARSE_FLOOR, NEAR_FLOOR = 4, 6, 5  # consonants before a key of dictionary words counts as specific
NEAR_PIECES, NEAR_LETTERS = 3, 1 / 3
MEMO = 1 << 16

PIECE = re.compile(r"([^\W_]+)(?:['’]([^\W_]+))?")
SEGMENT = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
FUNCTION = frozenset(
    "a an the and or but if so of to in on at by for with from as is are was were be been am do does did have has "
    "had it its this that these those i you he she we they me my your our their them us not no yes than then there "
    "here what which who when where how why will would can could should may might must just also up out about into "
    "over all any some more most very too ok okay yeah yep um uh hmm gonna wanna gotta kinda hey hi hello please "
    "thanks let like".split()
)
CONTRACTED = frozenset(("t", "re", "ll", "ve", "d", "m"))
LOUD = "plus sharp dot at and slash colon star equals tilde percent dollar".split()
LOUD = dict(zip("+#.@&/:*=~%$", LOUD, strict=True))
QUIET = {"-": "dash", "_": "underscore"}
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen"
NUMBERS = dict(zip(f"{NUMBERS} seventeen eighteen nineteen".split(), map(str, range(20)), strict=True))
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
TENS = dict(zip(TENS, map(str, range(20, 100, 10)), strict=True))
UNITS = frozenset(list(NUMBERS)[1:10])
LETTERS = (
    "a:ay b:bee,be c:see,sea,cee d:dee f:eff,ef g:gee,jee h:aitch i:eye j:jay k:kay l:el,ell m:em n:en o:oh "
    "p:pee,pea q:cue,queue r:are,ar s:ess,es t:tee,tea u:you v:vee x:ex y:why z:zee,zed dash:hyphen,minus "
    "dot:period,point"
)
SPOKEN = {
    word: said for said, _, words in (item.partition(":") for item in LETTERS.split()) for word in words.split(",")
}
SPOKEN |= NUMBERS | TENS

# Phonetic keys: uppercase consonant classes with voicing merged, "a" for any vowel run. The coarse key drops the
# vowels and the glides, whose presence spelling predicts worst.
VOWELS, SOFT = frozenset("aeiouy"), frozenset("eiy")
SINGLE = dict(zip("fjklmnvz", "FXKLMNFS", strict=True))
NAMES = "a Pa Sa Ta a aF Xa aX a Xa Ka aL aM aN a Pa Ka aR aS Ta a Fa TaPLa aKS a Sa".split()
NAMES = dict(zip("abcdefghijklmnopqrstuvwxyz", NAMES, strict=True))
ONSETS = "bl br ch cl cr dr dw fl fr gh gl gn gr kl kn kr ph pl pr ps qu rh sc sh sk sl sm sn sp sq st sv sw th tr tw"
ONSETS = frozenset(f"{ONSETS} wh wr zh chr phr sch scr shr sph spl spr squ str thr".split())
DIGITS = dict(zip("0123456789", "SaRa WaN Ta 0Ra FaR FaF SaKS SaFaN aT NaN".split(), strict=True))
CONSONANTS = "PTKFSX0MNLR"
DROP = str.maketrans("", "", "aWH")
BROAD = str.maketrans("0M", "TN", "aWH")
LINKED_R = re.compile("R(?!a)")


def _join(left: str, right: str) -> str:
    return left + right[1:] if left and right and left[-1] == right[0] else left + right


def _sound(word: str) -> str:
    """The key of lowercase ASCII letters read as one English word."""
    out: list[str] = []
    n, i = len(word), 0
    while i < n:
        c, nx, nn, pv = word[i], word[i + 1 : i + 2], word[i + 2 : i + 3], word[i - 1 : i]
        step = 1
        if c in VOWELS:
            s = "" if c == "e" and i == n - 1 and pv and pv not in VOWELS and "a" in out else "a"
        elif c == nx and not (c == "c" and nn in SOFT):
            s = ""  # a doubled consonant sounds once; "cc" before a front vowel is KS
        elif not i and c + nx in ("kn", "gn", "ps", "wr"):
            s = ""
        elif c == "c":
            if nx == "h":
                s, step = ("K" if nn in ("r", "l") or pv == "s" else "X"), 2
            else:
                s = "" if nx in ("k", "q") else "S" if nx in SOFT else "K"
        elif c == "g":
            if nx == "h":
                s, step = ("" if i else "K"), 2
            elif (nx == "n" and i + 2 == n) or (pv == "n" and word[i + 1 :] in ("", "s")):
                s = ""
            else:
                s = "X" if nx in SOFT else "K"
        elif c == "h":
            s = "H" if nx in VOWELS else ""
        elif c == "w":
            s, step = ("W" if nx == "h" or nx in VOWELS else ""), (2 if nx == "h" else 1)
        elif c == "x":
            s = "KS" if i else "S"
        elif c == "q":
            s, step = "K", (2 if nx == "u" and nn in VOWELS else 1)
        elif c in "st":
            if nx == "h":
                s, step = ("X" if c == "s" else "0"), 2
            elif (nx == "i" and (nn == "o" or (c == "t" and nn == "a"))) or (nx == "u" and word[i + 2 : i + 4] == "re"):
                s = "X"  # -tion, -sion, -tial, -ture, -sure
            else:
                s = "" if c == "t" and nx == "c" and nn == "h" else c.upper()
        elif c == "p":
            s, step = ("F", 2) if nx == "h" else ("P", 1)
        elif c == "d":
            s = "" if nx == "j" or (nx == "g" and nn in SOFT) else "T"
        elif c == "b":
            s = "" if pv == "m" and i == n - 1 else "P"
        elif c == "r":
            s, step = "R", (2 if nx == "h" else 1)
        else:
            s = SINGLE[c]
        for symbol in s:
            if not out or out[-1] != symbol:
                out.append(symbol)
        i += step
    return "".join(out)


@lru_cache(maxsize=MEMO)
def _segment(segment: str) -> str:
    """One case or digit segment. Letters are named where nobody could read them as a word: alone, in a short
    capital run, without a vowel ("sql"), or ahead of the first cluster that can open a syllable ("cmux")."""
    if segment.isdigit():
        return reduce(_join, (DIGITS[d] for d in segment))
    low = segment.lower()
    if low in UNITS or low == "zero":
        return DIGITS[NUMBERS[low]]
    vowel = next((i for i, c in enumerate(low) if c in VOWELS), len(low))
    cut = len(low)
    if len(low) > 1 and vowel < len(low) and not (segment.isupper() and len(low) <= 3):
        cut = next(j for j in range(vowel + 1) if vowel - j < 2 or low[j:vowel] in ONSETS or low[j:vowel] == 2 * low[j])
    return _join(reduce(_join, (NAMES[c] for c in low[:cut]), ""), _sound(low[cut:]))


def phonetic(text: str) -> str:
    return reduce(_join, map(_segment, SEGMENT.findall(text)), "")


def _broad(fine: str) -> str:
    return re.sub(r"(.)\1+", r"\1", LINKED_R.sub("", fine).translate(BROAD))


def _edits(masks: dict[str, int], m: int, other: str) -> int:
    """Levenshtein distance from the m-letter string behind `masks` to `other` (Myers and Hyyrö, bit-parallel)."""
    full = (1 << m) - 1
    top, pv, mv, score = 1 << (m - 1), full, 0, m
    for char in other:
        eq = masks.get(char, 0)
        xv = eq | mv
        xh = (((eq & pv) + pv) ^ pv) | eq
        ph = (mv | ~(xh | pv)) & full
        mh = pv & xh
        score += 1 if ph & top else -1 if mh & top else 0
        ph = (ph << 1 | 1) & full
        pv = ((mh << 1) | ~(xv | ph)) & full
        mv = ph & xv
    return score


def _near(key: str):
    """Every key one consonant insertion, deletion or substitution away."""
    for i in range(len(key) + 1):
        head, tail = key[:i], key[i:]
        if tail:
            yield head + tail[1:]
        for symbol in CONSONANTS:
            yield head + symbol + tail
            if tail and symbol != tail[0]:
                yield head + symbol + tail[1:]


class Index:
    def __init__(self, terms: list[str], ordinary: set[str]):
        self.terms = list(dict.fromkeys(terms))
        self.ordinary = ordinary
        self._exact: dict[str, list[int]] = {}  # compact spelling -> term id * 2 + weak
        self._fine: dict[str, list[int]] = {}
        self._coarse: dict[str, list[int]] = {}
        self._broad: dict[str, list[int]] = {}
        self._letters: list[str] = []
        self._lead: list[int] = []
        self._memo: dict[str, tuple] = {}
        weak: dict[str, bool] = {}
        for tid, term in enumerate(self.terms):
            low = term.lower()
            # Spoken as written, with the symbols people name, and with the separators people rarely name.
            said = [(c, LOUD.get(c, ""), QUIET.get(c, "")) for c in low]
            keys = dict.fromkeys(
                (
                    "".join(c for c, _, _ in said if c.isalnum()),
                    "".join(c if c.isalnum() else loud for c, loud, _ in said),
                    "".join(c if c.isalnum() else loud or quiet for c, loud, quiet in said),
                )
            )
            keys.pop("", None)
            mixed = term != low and term != term.upper() and term[1:] != low[1:]
            for key in keys:
                if key not in weak:
                    weak[key] = self._ordinary(key)
                self._exact.setdefault(key, []).append(tid * 2 + (weak[key] and not mixed))
            letters = next(iter(keys), "")
            self._letters.append(letters)
            self._lead.append(next((i for i, c in enumerate(term) if c.isalnum()), 0))
            if len(letters) > 2:
                fines = {phonetic(term), phonetic(low)}
                for table, key in (
                    *((self._fine, fine) for fine in fines),
                    *((self._coarse, coarse) for coarse in {fine.translate(DROP) for fine in fines}),
                    *((self._broad, broad) for broad in set(map(_broad, fines))),
                ):
                    if key.strip("a"):
                        table.setdefault(key, []).append(tid)

    def _ordinary(self, word: str) -> bool:
        known = self.ordinary
        if word in known or len(word) < 2 or word.isdigit():
            return True
        for suffix in ("s", "es", "ed", "d", "ing", "ly", "er"):  # regular inflections a headword list omits
            stem = word[: -len(suffix)]
            if len(stem) > 1 and word.endswith(suffix):
                doubled = stem[-1] == stem[-2] and stem[:-1] in known
                if stem in known or stem + "e" in known or doubled or (stem[-1] == "i" and stem[:-1] + "y" in known):
                    return True
        return False

    def _piece(self, base: str, suffix: str) -> tuple:
        """(letters, function word, spoken form, phonetic key, unexplained non-word, letter evidence) of a piece."""
        raw = f"{base}'{suffix}"
        info = self._memo.get(raw)
        if info is None:
            head = "".join(filter(str.isalnum, base.lower()))
            low = head + "".join(filter(str.isalnum, suffix.lower()))
            function = suffix.lower() in CONTRACTED or (head in FUNCTION and (base.islower() or base.istitle()))
            exact = self._exact
            explained = function or self._ordinary(head) or head in exact or (head[-1:] == "s" and head[:-1] in exact)
            said = SPOKEN.get(low, low)
            # A written letter or digit, or a content word left as it is, shows that the speaker was spelling.
            solid = (len(low) == 1 and low not in "ai") or (said == low and len(low) > 1 and not function)
            key = phonetic(base if suffix.lower() == "s" else base + suffix)
            if len(self._memo) >= MEMO:
                self._memo.clear()
            info = self._memo[raw] = (low, function, said, key, not explained, solid)
        return info

    def _bucket(self, table: dict[str, list[int]], key: str, size: int) -> list[int]:
        bucket = table.get(key, ())
        if len(bucket) > SCAN:
            letters = self._letters
            return heapq.nsmallest(SCAN, bucket, key=lambda tid: abs(len(letters[tid]) - size))
        return bucket

    def query(self, text: str, k: int = 16) -> list[str]:
        infos, starts, heads, end = [], [], [], 0
        for match in PIECE.finditer(text):
            heads.append(not infos or any(c in ".!?" for c in text[end : match.start()]))
            end = match.end()
            starts.append(match.start())
            infos.append(self._piece(match[1], match[2] or ""))
        says = [info[2] for info in infos]
        for i in range(len(infos) - 1):
            if infos[i][0] in TENS and infos[i + 1][0] in UNITS:
                says[i] = says[i][0]  # "sixty four" is 64
            elif infos[i][0] == "double" and says[i + 1] == "u":
                says[i], says[i + 1] = "w", ""

        found: dict[int, tuple[int, float, int, int]] = {}

        def offer(tid: int, priority: int, distance: float, i: int, j: int):
            new = (priority, distance, i, j)
            if new < found.get(tid, (FILLER + 1,)):
                found[tid] = new

        exact, terms = self._exact, self.terms
        for i in range(len(infos)):
            plain = said = fine = ""
            long = 0
            idle, odd, spelled = True, False, False
            for j in range(i, min(i + PIECES, len(infos))):
                low, function, _, key, strange, solid = infos[j]
                long += len(low) > 1
                if long > LONG:
                    break
                plain += low
                said += says[j]
                fine = _join(fine, key)
                idle &= function
                odd |= strange
                spelled |= solid
                if idle:
                    continue
                codes = exact.get(plain, ())
                stemmed = not codes and len(plain) > 3 and plain[-1] == "s"
                if stemmed:
                    codes = exact.get(plain[:-1], ())
                taken = set()
                for code in codes:
                    tid, weak = code >> 1, code & 1
                    term, at = terms[tid], starts[i] - self._lead[tid]
                    taken.add(tid)
                    if stemmed or at < 0 or not text.startswith(term, at):
                        priority = WEAK_EXACT if weak else EXACT
                    elif not weak:
                        priority = SAME
                    elif term == term.lower():
                        priority = FILLER  # a dictionary word the transcript already spells this way
                    else:
                        priority = WEAK_EXACT if i == j and heads[i] and text[at : at + len(term)].istitle() else SAME
                    offer(tid, priority, -len(plain), i, j)
                if said != plain:
                    for code in exact.get(said, ()):
                        taken.add(code >> 1)
                        offer(
                            code >> 1, (WEAK_EXACT if code & 1 else EXACT) if spelled else WEAK_FINE, -len(said), i, j
                        )
                coarse = fine.translate(DROP)
                if len(plain) < 3 or not coarse:
                    continue
                size, several = len(plain), j > i
                grade = FINE if odd or (several and len(coarse) >= FINE_FLOOR) else WEAK_FINE
                candidates = dict.fromkeys(self._bucket(self._fine, fine, size), grade)
                specific = odd or (several and len(coarse) >= COARSE_FLOOR)
                for tid in self._bucket(self._coarse, coarse, size):
                    candidates.setdefault(tid, COARSE if specific else WEAK_COARSE)
                for tid in self._bucket(self._broad, _broad(fine), size):
                    candidates.setdefault(tid, NEAR if specific else WEAK_NEAR)
                if odd and j - i < NEAR_PIECES and len(coarse) >= NEAR_FLOOR:
                    for near in _near(coarse):
                        for tid in self._bucket(self._coarse, near, size):
                            candidates.setdefault(tid, NEAR)
                if not candidates:
                    continue
                masks: dict[str, int] = {}
                for bit, char in enumerate(plain):
                    masks[char] = masks.get(char, 0) | 1 << bit
                ranked = []
                for tid, grade in candidates.items():
                    if tid not in taken:
                        letters = self._letters[tid]
                        distance = _edits(masks, size, letters) / max(size, len(letters))
                        if distance <= NEAR_LETTERS or grade not in (NEAR, WEAK_NEAR):
                            ranked.append((grade, distance, tid))
                ranked.sort()
                rank, last = 0, (-1, 0.0)
                for grade, distance, tid in ranked:
                    # Equal evidence shares a rank: case variants of one name arrive together.
                    rank = 0 if grade != last[0] else rank + (distance != last[1])
                    last = (grade, distance)
                    if rank < (KEEP if grade < WEAK_FINE else WEAK_KEEP):
                        offer(tid, min(grade + rank, FILLER), distance, i, j)
        return [terms[tid] for tid in sorted(found, key=lambda tid: (found[tid], tid))[: max(k, 0)]]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("terms", type=Path, help="catalog, one name per line")
    ap.add_argument("--ordinary", type=Path, default=WORDS, help="dictionary headwords, one per line")
    ap.add_argument("-k", type=int, default=16)
    args = ap.parse_args()
    names = [line.strip() for line in args.terms.read_text().splitlines() if line.strip()]
    index = Index(names, set(args.ordinary.read_text().split()))
    for line in sys.stdin:
        print(json.dumps(index.query(line.rstrip("\n"), args.k), ensure_ascii=False))


if __name__ == "__main__":
    main()
