"""Compare speech recognizers and check the answer key (the reference transcript).

    python answer_key.py rank runs/*.jsonl
    python answer_key.py rank runs/*.jsonl --panel 5
    python answer_key.py rank runs/*.jsonl --key key.jsonl --normalizer open_asr_leaderboard
    python answer_key.py draw runs/*.jsonl > ids.txt
    python answer_key.py estimate runs/*.jsonl --checked part.jsonl
    python answer_key.py places seven/*.jsonl --key key.jsonl --share 0.28 --ids-only
    python answer_key.py credit runs/*.jsonl --key key.jsonl
    python answer_key.py repair runs/*.jsonl --key key.jsonl > repaired.jsonl

Give one JSONL file per recognizer. Each line is {"id":"clip1","text":"we met"} or a leaderboard
row with audio_filepath and pred_text. Use the same ids in every file, in any order. The key has
id and text. Without --key, a text beside pred_text supplies the key; rank needs no key at all.

Python 3.11+. Install kaldialign (0.12+) and rapidfuzz for speed. For English give --normalizer a trusted
checkout of github.com/huggingface/open_asr_leaderboard (tested with commit bb38efd2f1bd, requires regex).
The default just lowercases and removes punctuation. Then 25 and twenty-five are different words, and every
recognizer pays for its way of writing numbers: on one set the order by a panel of five agreed with the
careful text at 0.95 with the leaderboard's rules and at 0.71 without them.
Use --normalized on texts already prepared for scoring. Two recognizers always tie; use three or more.
Does a key need a careful listener? Compare its order with one that needs no key: rank with --key
and --panel 5. With about 100 recognizers key_panel_spearman was 0.96 or more for good keys and 0.86
or less for flawed ones. With 20 or fewer the test is unsure. A careful key that is edited for readers can
also give a low value: it wants another style than the recognizers. Where to listen? Run seven
recognizers of different families and list the places where two of them agree on one alternative:
places with --share 0.28. In a simulation that was enough for the order of the recognizers, but not
for exact error rates.
No key, or a doubtful one? Draw a fifth of the recordings at random, before you look at anything. Have a
careful person transcribe all of them completely, and give these texts to estimate. Every file that you
name gets an error rate and may be the first. For each of them the five files that are closest to the
others elect a text, but nobody votes on itself, and the part corrects this count. So leave out close
relatives of the recognizers that you compare. Read wer_pct plus or minus margin_95, in percentage points,
and behind_first with its own margin. The margins are about which recordings were checked. They are
approximate. Check at least 50 recordings, better 100: with fewer short ones the margins are wide and
still too narrow, and a rate can even come out below zero.
Careful texts for one part make a larger set useful, too: add recordings from the same source that nobody
transcribes. With --new-recordings the margins are for other recordings like all of these. They take every
recording as independent, so they are too narrow if a few speakers have many recordings each.
Rank, estimate and credit write JSON; places and repair write JSONL. Notes and counts go to standard error.
A null rate or correlation has no denominator. Agreement is not proof of what was said. It cannot see a
recognizer that is better than the others: in our tests a perfect transcript took place 4 to 39 among 44 to
99 good recognizers by a panel of five. For the best ones, or for two versions of one recognizer, trust the
checked recordings: estimate with --panel 0 counts them alone.
"""

import argparse
import json
import math
import random
import re
import statistics
import sys
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from functools import lru_cache
from itertools import combinations, groupby
from pathlib import Path
from typing import NamedTuple

try:
    import kaldialign
except ImportError:
    kaldialign = None

try:
    from rapidfuzz.distance import Levenshtein
except ImportError:
    Levenshtein = None

Words = tuple[str, ...]
Span = tuple[int, int]  # [start, end) in the normalized key. An empty span is a gap.
Texts = dict[str, Words]
DIGIT = re.compile(r"\d")


def simple(text: str) -> str:
    return "".join(c for c in text.lower() if not unicodedata.category(c).startswith("P"))


def normalizer(folder: Path | None, normalized: bool) -> Callable[[str], str]:
    if normalized:
        print("Using already normalized words.", file=sys.stderr)
        return str
    if folder is None:
        print("Using built-in lowercase and punctuation removal, not leaderboard normalization.", file=sys.stderr)
        return simple
    if folder.name == "normalizer":
        folder = folder.parent
    if not (folder / "normalizer" / "__init__.py").is_file():
        raise ValueError(f"{folder}: expected the leaderboard's normalizer folder")
    sys.path.insert(0, str(folder.resolve()))
    try:
        from normalizer import EnglishTextNormalizer
    finally:
        sys.path.pop(0)
    print(f"Using leaderboard English normalization from {folder}.", file=sys.stderr)
    return EnglishTextNormalizer()


def load(files: list[Path], key_file: Path | None, normalize: Callable[[str], str],
         part: bool = False) -> tuple[list[Texts], Texts]:
    @lru_cache(maxsize=65536)
    def words(text: str) -> Words:
        return tuple(normalize(text).split())

    key: Texts = {}
    figures = []  # for every file, the share of its recordings with a digit

    def read(path: Path, as_key: bool = False) -> Texts:
        texts = {}
        digits = 0
        with path.open(encoding="utf-8") as handle:
            for number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"{path}:{number}: expected one JSON object per line")
                clip = row.get("id", row.get("audio_filepath"))
                if not isinstance(clip, str) or not clip:
                    raise ValueError(f"{path}:{number}: expected id or audio_filepath")
                if clip in texts:
                    raise ValueError(f"{path}:{number}: duplicate id {clip}")
                # With only audio_filepath as the id, text is the key, never a missing prediction.
                prediction = not as_key and ("pred_text" in row or "id" not in row)
                field = "pred_text" if prediction else "text"
                if not isinstance(row.get(field), str):
                    raise ValueError(f"{path}:{number}: expected a string in {field} for {clip}")
                texts[clip] = words(row[field])
                digits += DIGIT.search(row[field]) is not None
                if prediction and key_file is None and "text" in row:
                    if not isinstance(row["text"], str):
                        raise ValueError(f"{path}:{number}: expected a key string for {clip}")
                    ref = words(row["text"])
                    if key.setdefault(clip, ref) != ref:
                        raise ValueError(f"{path}: conflicting keys for {clip}")
        figures.append(digits / max(1, len(texts)))
        return texts

    def check(name: str, texts: Texts) -> None:
        if texts.keys() != readers[0].keys():
            missing = sorted(readers[0].keys() - texts.keys())
            extra = sorted(texts.keys() - readers[0].keys())
            raise ValueError(f"{name} compared with {files[0]}: missing ids {missing}, extra ids {extra}")

    readers = []
    for path in files:
        readers.append(read(path))
        check(str(path), readers[-1])
    if key_file is not None:
        key = read(key_file, as_key=True)
    if part:  # some of the recordings, and no others
        if extra := sorted(key.keys() - readers[0].keys()):
            raise ValueError(f"{key_file} compared with {files[0]}: extra ids {extra}")
    elif key_file is not None or key:
        check(str(key_file or "embedded key"), key)
    if not readers[0]:
        raise ValueError(f"{files[0]}: no recordings")
    if normalize is simple and max(figures) >= 0.02 and min(figures) < max(figures) / 10:
        print("Some files write numbers as digits and others as words. Here 25 and twenty-five are different words, "
              "and that can spoil an order. For English give --normalizer.", file=sys.stderr)
    return readers, key


def compound(words: Words, end: int, whole: str) -> int | None:
    """Where the words ending at end start if they spell whole, without spaces."""
    while end and whole:
        end -= 1
        if not whole.endswith(words[end]):
            return None
        whole = whole[:-len(words[end])]
    return None if whole else end


def costs(a: Words, b: Words, merge: bool = False) -> list[list[int]]:
    """Minimum edits between every pair of prefixes. Only the scorer merges compounds."""
    rows = [list(range(len(b) + 1))]
    for i, x in enumerate(a, 1):
        prev, row = rows[-1], [i]
        for j, y in enumerate(b, 1):
            cost = min(prev[j - 1] + (x != y), prev[j] + 1, row[-1] + 1)
            if merge and cost:
                if i > 1 and len(x) < len(y) and (k := compound(a, i, y)) is not None:
                    cost = min(cost, rows[k][j - 1])
                if j > 1 and len(y) < len(x) and (k := compound(b, j, x)) is not None:
                    cost = min(cost, prev[k])
            row.append(cost)
        rows.append(row)
    return rows


@lru_cache(maxsize=512)
def joins(words: Words, limit: int) -> set[str]:
    """Possible compounds no longer than the longest word on the other side."""
    found = set()
    for i, word in enumerate(words):
        for j in range(i + 1, len(words)):
            word += words[j]
            if len(word) > limit:
                break
            found.add(word)
    return found


def distance(a: Words, b: Words) -> int:
    if a == b:
        return 0
    if not a or not b:
        return len(a) + len(b)
    if kaldialign is not None:
        return kaldialign.edit_distance(a, b, merge_compounds=True)["total"]
    if Levenshtein is not None:
        if joins(a, max(map(len, b))).isdisjoint(b) and joins(b, max(map(len, a))).isdisjoint(a):
            return Levenshtein.distance(a, b)
    return costs(a, b, merge=True)[-1][-1]


def ranks(values: list[int]) -> list[float]:
    """First place is 1. Ties share the average of their places."""
    counts = Counter(values)
    places, start = {}, 1
    for value, n in sorted(counts.items()):
        places[value] = start + (n - 1) / 2
        start += n
    return [places[value] for value in values]


def correlation(a: list, b: list) -> float | None:
    if min(a) == max(a) or min(b) == max(b):
        return None
    return statistics.correlation(a, b)


def percent(count: float, words: float) -> float | None:
    return 100 * count / words if words else None


def edits_apart(readers: list[Texts]) -> list[int]:
    """Edits of every recognizer to all others. Compare distinct readings once per clip, but count every vote."""
    totals = [0] * len(readers)
    for clip in readers[0]:
        lines = [r[clip] for r in readers]
        counts = Counter(lines)
        sums = Counter()
        for a, b in combinations(counts, 2):
            d = distance(a, b)
            sums[a] += counts[b] * d
            sums[b] += counts[a] * d
        for i, line in enumerate(lines):
            totals[i] += sums[line]
    return totals


def panel_edits(readers: list[Texts], totals: list[int], size: int) -> list[dict[str, int]]:
    """Edits per clip to a text elected by the size recognizers closest to all others. Nobody votes on its own text."""
    order = sorted(range(len(readers)), key=totals.__getitem__)
    judged = defaultdict(list)
    for i in order:
        judged[tuple([j for j in order if j != i][:size])].append(i)
    result = [{} for _ in readers]
    for clip in readers[0]:
        for panel, members in judged.items():
            lines = [readers[j][clip] for j in panel]
            text = repair(lines[0], elected(votes(lines[0], lines)[1], size, 0.5))  # an odd size needs a majority
            cost = {line: distance(text, line) for line in {readers[i][clip] for i in members}}
            for i in members:
                result[i][clip] = cost[readers[i][clip]]
    return result


def rank(files: list[Path], readers: list[Texts], key: Texts, panel: int | None = None) -> dict:
    n = len(files)
    totals = edits_apart(readers)
    if key:
        errors, parts = [0] * n, [Counter() for _ in files]
        for clip, ref in key.items():
            lines = [r[clip] for r in readers]
            against = {line: (distance(ref, line), Counter(tag for tag, _, _ in edits(ref, line)))
                       for line in set(lines)}
            for i, line in enumerate(lines):
                errors[i] += against[line][0]
                parts[i].update(against[line][1])

    words = sum(map(len, key.values())) if key else statistics.median(sum(map(len, r.values())) for r in readers)
    places = ranks(totals)
    rows = []
    result = {"key_words" if key else "median_words": words, "recognizers": rows}
    if key:
        by_key = ranks(errors)
        score = sum(errors)
        result.update(spearman=correlation(places, by_key), key_crowd_pct=percent(score / n, words),
                      key_crowd_place=1 + sum(t * n < score * (n - 1) for t in totals), out_of=n + 1)
    if panel:
        apart = [sum(per_clip.values()) for per_clip in panel_edits(readers, totals, panel)]
        by_panel = ranks(apart)
        result["panel"] = panel
        if key:
            result["key_panel_spearman"] = correlation(by_panel, by_key)
    for i in sorted(range(n), key=apart.__getitem__ if panel else totals.__getitem__):
        mean = totals[i] / (n - 1)
        row = {"file": str(files[i]), "crowd_place": places[i], "mean_edits": mean, "crowd_pct": percent(mean, words)}
        if panel:
            row.update(panel_place=by_panel[i], panel_edits=apart[i], panel_pct=percent(apart[i], words))
        if key:
            row.update(key_errors=errors[i], wer_pct=percent(errors[i], words), key_place=by_key[i],
                       gain_with_key=places[i] - by_key[i], wrong_pct=percent(parts[i]["replace"], words),
                       dropped_pct=percent(parts[i]["delete"], words), added_pct=percent(parts[i]["insert"], words))
        rows.append(row)
    return result


def corrected(files: list[Path], judged: list[Texts], checked: Texts, cheap: list[dict[str, int]],
              size: dict[str, float], *, new: bool = False) -> dict:
    """Error rates from a cheap count of errors for all recordings and careful texts for a random part of them.

    Each recognizer gets its own mean difference between the two counts, so nothing that the cheap count
    gets wrong favors anybody, up to chance. The size of a recording is any number that goes with its words.
    A margin is 1.96 standard errors: how much another draw of the part would change the result, or, if new,
    another draw of all recordings from the same source.
    """
    n, k = len(size), len(checked)
    part, words = sum(size[clip] for clip in checked), sum(map(len, checked.values()))
    share = part / (sum(size.values()) or 1)
    if k < 2 or not part or not words:
        raise ValueError("the margins need two or more completely checked recordings with words")
    if k < 50 and (new or k < n):
        print(f"Only {k} recordings are checked completely. With fewer than 50 short ones the margins are too narrow, "
              "above all those of behind_first.", file=sys.stderr)

    def margin(rest: list[float], whole: list[float]) -> float:
        spread = (1 - k / n) * sum(x * x for x in rest) + (k / n * sum(x * x for x in whole) if new else 0)
        return 196 * math.sqrt(k / (k - 1) * spread) / words

    rows = []
    for file, reader, counts in zip(files, judged, cheap, strict=True):
        full = {clip: distance(ref, reader[clip]) for clip, ref in checked.items()}
        more = {clip: full[clip] - counts[clip] for clip in checked}
        errors = share * sum(counts.values())
        rate = (errors + sum(more.values())) / words
        rest = [more[clip] + errors * size[clip] / part - rate * len(ref) for clip, ref in checked.items()]
        whole = [full[clip] - rate * len(ref) for clip, ref in checked.items()]
        rows.append(({"file": str(file), "wer_pct": 100 * rate, "margin_95": margin(rest, whole)}, rest, whole))
    rows.sort(key=lambda row: row[0]["wer_pct"])
    best, *first = rows[0]
    kind = "other recordings of the same kind" if new else "these recordings"
    return {"recordings": n, "checked": k, "checked_words": words, "margins_for": kind, "recognizers": [
        {**row, "behind_first": row["wer_pct"] - best["wer_pct"], "behind_first_margin_95": margin(
            *([a - b for a, b in zip(mine, theirs, strict=True)] for mine, theirs in zip(parts, first, strict=True)))}
        for row, *parts in rows]}


def estimate(files: list[Path], readers: list[Texts], checked: Texts, panel: int, new: bool) -> dict:
    cheap = panel_edits(readers, edits_apart(readers), panel) if panel else [dict.fromkeys(r, 0) for r in readers]
    size = {clip: sum(len(r[clip]) for r in readers) / len(readers) for clip in readers[0]}
    return {"panel": panel} | corrected(files, readers, checked, cheap, size, new=new)


def edits(a: Words, b: Words, *, credit: bool = False) -> Iterator[tuple[str, int, int]]:
    """Word edits for voting: walk back, preferring a pair, then a drop. Credit uses RapidFuzz's tie order."""
    if a == b:
        return
    if credit and Levenshtein is not None:
        yield from Levenshtein.editops(a, b)
        return
    start, i, j = 0, len(a), len(b)
    if credit:
        # RapidFuzz sets aside common ends before choosing among tied edits.
        while start < min(i, j) and a[start] == b[start]:
            start += 1
        while min(i, j) > start and a[i - 1] == b[j - 1]:
            i -= 1
            j -= 1
    d = costs(a[start:i], b[start:j])
    i, j = i - start, j - start
    steps = []
    while i or j:
        drop = i and d[i - 1][j] + 1 == d[i][j]
        pair = i and j and d[i - 1][j - 1] + (a[start + i - 1] != b[start + j - 1]) == d[i][j]
        if credit:
            pair = i and j and not drop and d[i][j - 1] >= d[i - 1][j - 1]
        if pair:
            i -= 1
            j -= 1
            if a[start + i] != b[start + j]:
                steps.append(("replace", start + i, start + j))
        elif drop:
            i -= 1
            steps.append(("delete", start + i, start + j))
        else:
            j -= 1
            steps.append(("insert", start + i, start + j))
    yield from reversed(steps)


class Change(NamedTuple):
    span: Span
    words: Words
    share: float


def votes(key: Words, readings: list[Words]) -> tuple[dict[Words, dict[Span, Words]], dict[Span, Counter]]:
    """A vote changes one key word, or adds an entire string in one gap. No vote means the key stands."""
    said, counts = {}, defaultdict(Counter)
    for reading, n in Counter(readings).items():
        changes = {}
        for span, ops in groupby(edits(key, reading), lambda op: (op[1], op[1] + (op[0] != "insert"))):
            words = tuple(reading[j] for tag, _, j in ops if tag != "delete")
            changes[span] = words
            counts[span][words] += n
        said[reading] = changes
    return said, dict(sorted(counts.items()))


def elected(counts: dict[Span, Counter], n: int, share: float, omit: dict[Span, Words] | None = None) -> list[Change]:
    """The most popular alternative at each place, first in lexical order on a tie. The threshold is inclusive."""
    chosen = []
    if omit is not None:
        n -= 1
    for span, alternatives in counts.items():
        own = omit.get(span) if omit is not None else None
        negative, words = min(((alt == own) - count, alt) for alt, count in alternatives.items())
        if -negative / n >= share:
            chosen.append(Change(span, words, -negative / n))
    return chosen


def repair(key: Words, changes: list[Change]) -> Words:
    if not changes:
        return key
    result, start = [], 0
    for (lo, hi), words, _ in changes:
        result.extend(key[start:lo])
        result.extend(words)
        start = hi
    result.extend(key[start:])
    return tuple(result)


def slots(base: Words, other: Words) -> Iterator[tuple[tuple[int, int], str | None]]:
    """Changed words of base and, in each gap, added words counted from the left."""
    previous, offset = -1, 0
    for tag, i, j in edits(base, other, credit=True):
        if tag == "insert":
            offset = offset + 1 if previous == i else 1
            previous = i
            yield (i, offset), other[j]
        else:
            yield (i, 0), None if tag == "delete" else other[j]


def credit_rule(errors: list[int], credit: list[int]) -> dict:
    """Predict Spearman from the spread and slope of credit, assuming jointly normal errors and credit."""
    variance = statistics.variance(errors)
    if not variance:
        return {"L": None, "B": None, "predicted_spearman": None}
    # Corr(e, e-b) = (1-B) / sqrt(1 + L² - 2B). Use the counts directly to avoid cancellation.
    r = correlation(errors, [e - b for e, b in zip(errors, credit, strict=True)])
    return {"L": math.sqrt(statistics.variance(credit) / variance),
            "B": statistics.covariance(errors, credit) / variance,
            "predicted_spearman": None if r is None else 6 / math.pi * math.asin(r / 2)}


def credit(files: list[Path], readers: list[Texts], key: Texts, share: float) -> dict:
    """Leave the judged reading out of both the flags and the repair, then compare it and the key to that repair."""
    totals = [Counter() for _ in files]
    for clip, ref in key.items():
        lines = [r[clip] for r in readers]
        said, counts = votes(ref, lines)
        scores = {}
        for line, own in said.items():
            chosen = elected(counts, len(lines), share, own)
            fixed = repair(ref, chosen)
            wrong = dict(slots(fixed, ref))
            # Both differ from the repair: one point. The same mistake: one more.
            benefit = sum(1 + (wrong[k] == word) for k, word in slots(fixed, line) if k in wrong) if wrong else 0
            errors = distance(ref, line)
            scores[line] = {
                "places": len(chosen), "kept_key": sum(c.span not in own for c in chosen), "credit": benefit,
                "repaired_errors": distance(fixed, line) if fixed != ref else errors, "key_errors": errors,
            }
        for total, line in zip(totals, lines, strict=True):
            total.update(scores[line])
    errors = [t["repaired_errors"] for t in totals]
    result = credit_rule(errors, [t["credit"] for t in totals])
    result["observed_spearman"] = correlation(ranks(errors), ranks([t["key_errors"] for t in totals]))
    result["recognizers"] = [dict(file=str(path), **t, kept_key_pct=percent(t["kept_key"], t["places"]))
                             for path, t in zip(files, totals, strict=True)]
    return result


def report_places(readers: list[Texts], key: Texts, share: float, *, write_key: bool, ids_only: bool) -> None:
    words = gaps = 0
    for clip, ref in key.items():
        _, counts = votes(ref, [r[clip] for r in readers])
        chosen = elected(counts, len(readers), share)
        for (lo, hi), new, fraction in chosen:
            words += lo != hi
            gaps += lo == hi
            if not write_key:
                kind = "add" if lo == hi else "replace" if new else "drop"
                row = {"id": clip, "position": lo, "change": kind, "share": fraction}
                if not ids_only:
                    row.update(key=" ".join(ref[lo:hi]), crowd=" ".join(new))
                print(json.dumps(row, ensure_ascii=False))
        if write_key:
            print(json.dumps({"id": clip, "text": " ".join(repair(ref, chosen))}, ensure_ascii=False))
    print(f"Clips: {len(key)}. Changes: {words + gaps} (key words: {words}, gaps: {gaps}).", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, description in {
        "rank": "Order by mean edits to all other readers per 100 key words (or median total words without a key). "
                "Gain is crowd place minus key place. Ties share a place. The key never votes; key_crowd_place is one "
                "plus the number of readers with smaller mean distance. Wrong, dropped and added words per 100 key "
                "words use the alignment from places without merging compounds; their rates need not sum to wer_pct.",
        "draw": "Print the ids of a random part of the recordings, for estimate.",
        "estimate": "Error rates with margins from careful texts of a random part of the recordings. All recordings "
                    "count by a text that a panel elects, and the part corrects this count for each recognizer. The "
                    "margins are about which recordings were checked. They do not cover other recordings, other "
                    "speakers or mistakes in the careful texts. With --new-recordings they cover other recordings.",
        "places": "Show disputed words and gaps. Count words from zero. Additions go before the given position.",
        "repair": "Write the normalized key with the agreed changes, one JSON line per recording.",
        "credit": "Repair without the reader being judged. Count how often it keeps the key there. Credit counts "
                  "words where both differ from the repair, twice for the same mistake. L is the spread of credit "
                  "divided by the spread of repaired errors; B is the slope of credit against those errors.",
    }.items():
        command = commands.add_parser(name, help=description, description=description)
        command.add_argument("files", nargs="+", type=Path, metavar="FILE", help="one JSONL file per recognizer")
        if name == "estimate":
            command.add_argument("--checked", type=Path, required=True, metavar="FILE",
                                 help="JSONL with careful texts of recordings that were drawn at random")
        elif name == "draw":
            command.add_argument("--seed", type=int, default=1, help="number for the draw (default 1)")
        else:
            command.add_argument("--key", type=Path, help="JSONL key, overriding any text beside pred_text")
        group = command.add_mutually_exclusive_group()
        group.add_argument("--normalizer", type=Path, metavar="PATH", help="trusted leaderboard checkout or package")
        group.add_argument("--normalized", action="store_true", help="only split on whitespace")
        if name == "draw":
            command.add_argument("--share", type=float, default=0.2, help="how much to draw (default 0.2)")
        elif name not in ("rank", "estimate"):
            command.add_argument("--share", type=float, default=0.5,
                                 help="minimum fraction for one alternative (default 0.5); ties go in dictionary order")
        if name == "estimate":
            command.add_argument("--panel", type=int, metavar="N", default=5,
                                 help="the N recognizers closest to the others elect the text (odd, default 5); "
                                      "give at least one file more, or 0 to count the checked recordings alone")
            command.add_argument("--new-recordings", action="store_true",
                                 help="margins for other recordings of the same kind, too; too narrow if a few "
                                      "speakers have many recordings each")
        if name == "rank":
            command.add_argument("--panel", type=int, metavar="N",
                                 help="order by a second count: the N recognizers closest to the others elect a text "
                                      "by majority, and each one is measured against it. N is odd, and you need more "
                                      "than N files, because nobody votes on its own text. Sharper among the best on "
                                      "one kind of recordings, but it follows the style of a few. Relatives of a model "
                                      "favor it, so leave them out.")
        if name == "places":
            command.add_argument("--ids-only", action="store_true", help="omit both texts, keep ids and positions")
    args = parser.parse_args(argv)
    if len({p.resolve() for p in args.files}) != len(args.files):
        parser.error("give each recognizer file only once")
    if args.command in ("rank", "credit") and len(args.files) < 2:
        parser.error(f"{args.command} needs at least two recognizers")
    panel = getattr(args, "panel", None)
    alone = args.command == "estimate" and panel == 0
    if panel is not None and not alone and not (panel % 2 and 3 <= panel < len(args.files)):
        parser.error("--panel must be an odd number, at least three and smaller than the number of recognizers")
    if "share" in args and not 0 < args.share <= 1:
        parser.error("--share must be greater than zero and at most one")
    normalize = normalizer(args.normalizer, args.normalized)
    if args.command == "estimate":
        readers, checked = load(args.files, args.checked, normalize, part=True)
        print(json.dumps(estimate(args.files, readers, checked, panel, args.new_recordings), indent=2))
        return
    readers, key = load(args.files, getattr(args, "key", None), normalize)
    if args.command == "draw":
        clips = sorted(readers[0])
        print(*sorted(random.Random(args.seed).sample(clips, round(args.share * len(clips)))), sep="\n")
        return
    if args.command != "rank" and not key:
        parser.error("supply --key or a text field beside pred_text")
    if args.command == "rank":
        print(json.dumps(rank(args.files, readers, key, panel), indent=2))
    elif args.command == "credit":
        print(json.dumps(credit(args.files, readers, key, args.share), indent=2))
    else:
        report_places(readers, key, args.share, write_key=args.command == "repair",
                      ids_only=args.command == "places" and args.ids_only)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, ImportError) as error:
        sys.exit(str(error))
