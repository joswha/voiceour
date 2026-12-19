#!/usr/bin/env python3
"""Make the training manifests of a mix of synthetic and real speech from manifests and decodes that exist.

    RUN="uv --no-config run --project bench python bench/agentbench/mix.py"
    $RUN screen --max-clip-wer X --max-voice-wer Y --set NAME=MANIFEST=DECODE [NAME=MANIFEST=DECODE ...] --out DIR
    $RUN voices --manifest FILE --bad-voices FILE --output NEW.jsonl [--decode FILE --max-uwer X]
    $RUN plain --manifest FILE [FILE ...] --output NEW.jsonl [--decode FILE]
    $RUN teach --pool FILE --decode FILE --pseudo NEW.jsonl --replay NEW.jsonl [--max-seconds S]
    $RUN numerals --text FILE --manifest FILE --output NEW.jsonl
    $RUN apart --manifest FILE --output NEW.jsonl
    $RUN correct --pool FILE --decode FILE --output NEW.jsonl [--max-uwer 0.5] [--tags [TAG ...]]
    $RUN sample --manifest FILE --per-corpus N --output NEW.jsonl [--whole CORPUS ...] [--ids FILE]
        [--max-seconds S] [--seed 0]

Run from the repository root. Nothing here runs a recognizer, trains or opens audio: every command reads manifests
and the text another tool decoded, writes new files only, refuses when one of them exists, and prints one line of
clip counts and hours. A manifest row is one JSON object per line with `id`, `audio_path`, `audio_sha256`,
`audio_bytes`, `audio_s` and `reference`; a synthetic row also has `voice` and `rate`, a pool row `corpus`. A decode
file holds `{"id", "text"}` rows from `full.py decode` and must hold every id of the manifest it is read beside.
Rows keep their order and every field a command does not name below.

`screen` finds the synthetic clips and voices that a recognizer which never trained on them cannot read. A clip's
WER is `vcb_score.word_errors(reference, text)`: insertions, deletions and substitutions over the reference's words
under the leaderboard's normalization. A reference without such a word refuses. A voice's WER pools the errors and
the words of its clips over all the sets, and a voice is bad when it has at least three clips there and a WER over
`--max-voice-wer`. DIR/bad-voices.json is the sorted list of bad voices. DIR/NAME-f.jsonl holds the rows of NAME's
manifest whose voice is not bad and whose clip WER is at most `--max-clip-wer`, each with `split: "train"`. A
voice's good clips go with the voice; a good voice loses only its clips over the clip limit.

`voices` applies that list to a manifest outside the screen: it drops the rows whose voice the bad-voices file
lists and sets `split: "train"` on the rest. With `--decode` and `--max-uwer` it also drops a row when
`voiceour_bench.metrics.uwer([reference], [text])`, the word error rate under Whisper's English normalization, is
over the limit.

`plain` keeps the rows of real technical manifests, read one after another, whose reference can be a verbatim
target: text a speaker would have said word for word. A reference cannot when

- it holds a symbol or digit inside a token: any digit, one or more of `._/\\+#@:=-` between two letters or digits,
  one of `.#@/` opening a word, or `+` or `#` closing one; or
- with `--decode`, that text holds one of the words dot, dash, slash, underscore, hyphen, colon, plus, sharp, hash,
  at sign, backslash or star and the reference does not spell that word: the speaker named a mark the reference
  writes as a mark.

The rows are written as they were.

`teach` splits a real-speech pool in two by row index, counted from 0. An even row learns from the base
recognizer's own transcript: `--pseudo` receives, for each even row whose transcript is not blank, its `id`,
`audio_path`, `audio_sha256`, `audio_bytes`, `audio_s` and `corpus`, the stripped transcript as `reference`,
`split: "train"` and `half: 0`. `--replay` receives every odd row untouched, for the replay that holds a recognizer
to the base's posterior. `--max-seconds` keeps clips of more than that many seconds out of both.

`numerals` rewrites a synthetic manifest's references with numerals where the stock recognizer writes numerals;
every other value keeps its dictated script. TEXT holds each row's item under the same `id`: its `acoustic` script,
which must be the row's reference, and its `entities` in script order, each with `type`, `canonical` and `acoustic`.
A value's written form is

- `currency_amount` of `$N` or `$N.NN`: the canonical value, the whole part grouped by commas from four digits;
- `percentage` of `N%` or `N.N%`, and every `date`: the canonical value;
- `plain_number` of digits, when the leaderboard's normalizer reads its script as those digits, which it does not
  when the script closes on `oh`: the word for one digit, the digits for two to four, the digits grouped by
  commas for more;
- `measurement` of `N UNIT` or `N-M UNIT`: `N UNIT` or `N to M UNIT` with the unit word of `entities.UNITS`.

A value is written so only when `vcb_score.word_errors` counts no error between its script and the written form,
and a row whose rewritten reference scores any error against its script keeps the script. Every row is written,
with `split: "train"`.

`apart` rewrites a synthetic manifest's references with each URL's host label as its two words, `dot tool harbor
dot`, as `entities.py --apart` writes it. A row's item is the one its `id` names, or its `source_id` when the row
is an acoustic copy: `entities.named` draws it again, so no file of items is read, and an id that names none
refuses, as does one that is apart already. The reference must hold each URL's script after the earlier ones. A
row whose new reference scores any error against the old one under `vcb_score.word_errors` keeps the old one.
Every row is written, with its other fields.

`correct` writes the base recognizer's transcript of a real clip, changed only where the clip's reference
disagrees. Errors are U-WER's: jiwer's, over the reference's words, after `english_normalize`. Words are aligned
without case or the punctuation at their edges. Where the aligned words are the same, or normalize to the same
text, the base's stand with their casing, punctuation and numerals. Elsewhere the reference's words replace the
base's: in lower case when the reference is all in one case or the word all in capitals, else as written, and `I`
and its contractions always with their capital; with a capital first letter at the start of the target and where
the base began a sentence with one; and with the `,.?!;:` that closed the base's words, which go to the word
before, if it has none, when the reference has no word there. A clip gets no row when its reference normalizes to
nothing or the base's U-WER on it is over `--max-uwer`, when either text has no word to align, or when the target
scores more errors than the base's transcript did. `--tags` is for references that mark noises as `<LAUGH>`: it
takes every `<...>` tag without a space out of the reference before anything else reads it, and a clip whose
reference holds a tag named after it, `<OVERLAP>` for `--tags OVERLAP`, gets no row. A row holds the six fields
`teach` copies, the target as `reference`, `split: "train"`, and `base_errors` and `words`, the base's errors and
the reference's words. Before its summary the command prints, per corpus, the clips, the base's U-WER, the clips
kept with the base's and the target's U-WER on them, the kept clips that changed and the clips skipped by reason.
Research only: no W6 run trained on these targets.

`sample` thins a real manifest by corpus. It first leaves out the clips of more than `--max-seconds` and, with
`--ids`, the rows whose id that JSONL file does not hold. Of each corpus it then keeps the N rows that come first
by the SHA-256 of `SEED:id`, or every row of a corpus that `--whole` names. The rows are written as they were, in
the manifest's order, and the command prints each corpus's clips and hours kept.
"""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import entities
import jiwer
from entities import UNITS
from vcb_score import leaderboard_normalize, word_errors

from voiceour_bench.metrics import uwer
from voiceour_bench.normalizer import english_normalize
from voiceour_bench.report import read_jsonl

BAD_VOICES = "bad-voices.json"
MIN_CLIPS = 3  # a voice with fewer clips in the screen is never called bad
POOL_FIELDS = ("id", "audio_path", "audio_sha256", "audio_bytes", "audio_s", "corpus")
MARK = re.compile(r"\b(dot|dash|slash|underscore|hyphen|colon|plus|sharp|hash|at sign|backslash|star)\b", re.I)
SYMBOL = re.compile(r"[A-Za-z0-9][._/\\+#@:=-]+[A-Za-z0-9]|(?<!\w)[.#@/][A-Za-z]|[A-Za-z0-9][+#]+(?!\w)|\d")
MARK_HEARD, SYMBOL_INSIDE = "a mark heard that the reference does not spell", "a symbol or digit inside a token"
DIGIT_WORDS = "zero one two three four five six seven eight nine".split()
UNIT_WORDS = {short: word for word, short in UNITS.items()}
EDGE = re.compile(r"^[^\w']+|[^\w']+$")
SENTENCE_END = re.compile(r"[.?!][\"')\]]*$")
TAIL = re.compile(r"[,.?!;:]+$")
PRONOUN = ("I", "I'M", "I'LL", "I'VE", "I'D")
TAG = re.compile(r"<([^<>\s]+)>")


class Refused(ValueError):
    """An input this tool will not build a manifest from, or an output that exists."""


# ---- Files --------------------------------------------------------------------------------------------------

def read(path, *keys):
    """A JSONL file's rows, each of which must hold `keys`."""
    rows = read_jsonl(path)
    for n, row in enumerate(rows, 1):
        if missing := [key for key in keys if key not in row]:
            raise Refused(f"{path}: row {n} has no {', '.join(missing)}")
    return rows


def manifest(path, *keys):
    """A manifest's rows: every command reads `id`, `reference` and `audio_s`, and some read more `keys`."""
    return read(path, "id", "reference", "audio_s", *keys)


def beside(rows, path, *keys):
    """For each manifest row, the row of another JSONL file with its `id`; refuses when a manifest row has none."""
    found = {row["id"]: row for row in read(path, "id", *keys)}
    if missing := [row["id"] for row in rows if row["id"] not in found]:
        raise Refused(f"{path} has no row for {len(missing)} manifest ids, first {missing[0]!r}")
    return [found[row["id"]] for row in rows]


def heard(rows, decode):
    """Each manifest row's text in a `full.py decode` file."""
    return [row["text"] for row in beside(rows, decode, "text")]


def new(*paths):
    """Refuse before any work when an output exists or two share a path; `write` then only ever creates a file."""
    for path in paths:
        if path.exists():
            raise Refused(f"{path} exists")
    if len(set(paths)) < len(paths):
        raise Refused("two outputs share a path")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as handle:
        handle.write(text)


def jsonl(rows):
    return "".join(json.dumps(row) + "\n" for row in rows)


def train(row, **fields):
    return {**row, **fields, "split": "train"}


def hours(rows):
    return sum(row["audio_s"] for row in rows) / 3600


def size(rows):
    return f"{len(rows)} clips, {hours(rows):.2f} h"


def kept_of(kept, rows):
    return f"kept {len(kept)} of {len(rows)} clips, {hours(kept):.2f} of {hours(rows):.2f} h"


# ---- Synthetic speech: screen, voices -----------------------------------------------------------------------

def clip_errors(row, text):
    """One clip's leaderboard word errors and reference words, which number at least one."""
    counts = word_errors(row["reference"], text)
    if counts is None:
        raise Refused(f"the reference of {row['id']!r} normalizes to nothing")
    return sum(counts[:3]), counts[3]


def screen(sets, clip_limit, voice_limit):
    """The sorted bad voices, each set's kept rows as train rows, and the number of voices heard.

    `sets` holds one `(rows, texts)` pair per manifest. A voice is judged on all of them together.
    """
    voices, rates = defaultdict(lambda: [0, 0, 0]), []
    for rows, texts in sets:
        rates.append([])
        for row, text in zip(rows, texts, strict=True):
            errors, words = clip_errors(row, text)
            rates[-1].append(errors / words)
            pooled = voices[row["voice"]]
            pooled[0] += errors
            pooled[1] += words
            pooled[2] += 1
    bad = {voice for voice, (errors, words, clips) in voices.items()
           if clips >= MIN_CLIPS and errors / words > voice_limit}
    kept = [[train(row) for row, rate in zip(rows, set_rates, strict=True)
             if row["voice"] not in bad and rate <= clip_limit]
            for (rows, _), set_rates in zip(sets, rates, strict=True)]
    return sorted(bad), kept, len(voices)


def readable(rows, bad, texts=None, limit=None):
    """The rows of no bad voice and, given their texts, of a U-WER within `limit`, as train rows; and how many
    rows each of the two rules dropped."""
    voiced = [n for n, row in enumerate(rows) if row["voice"] not in bad]
    kept = [n for n in voiced if texts is None or uwer([rows[n]["reference"]], [texts[n]]) <= limit]
    return [train(rows[n]) for n in kept], len(rows) - len(voiced), len(voiced) - len(kept)


def screen_command(args):
    paths = [args.out / f"{name}-f.jsonl" for name, _, _ in args.set]
    new(args.out / BAD_VOICES, *paths)
    sets = []
    for _, path, decode in args.set:
        rows = manifest(path, "voice")
        sets.append((rows, heard(rows, decode)))
    bad, kept, voices = screen(sets, args.max_clip_wer, args.max_voice_wer)
    write(args.out / BAD_VOICES, json.dumps(bad))
    for path, rows in zip(paths, kept, strict=True):
        write(path, jsonl(rows))
    summary = kept_of([row for rows in kept for row in rows], [row for rows, _ in sets for row in rows])
    return f"screen: {summary}; {len(bad)} of {voices} voices are bad"


def voices_command(args):
    if (args.decode is None) != (args.max_uwer is None):
        raise Refused("--decode and --max-uwer go together")
    new(args.output)
    rows = manifest(args.manifest, "voice")
    bad = set(json.loads(args.bad_voices.read_bytes()))
    kept, by_voice, by_uwer = readable(rows, bad, args.decode and heard(rows, args.decode), args.max_uwer)
    write(args.output, jsonl(kept))
    limit = f", {by_uwer} over U-WER {args.max_uwer}" if args.decode else ""
    return f"voices: {kept_of(kept, rows)}; dropped {by_voice} for a bad voice{limit}"


# ---- Real technical speech: plain ---------------------------------------------------------------------------

def not_verbatim(reference, text=None):
    """Why a reference is no verbatim target, MARK_HEARD or SYMBOL_INSIDE, or None when it is one. `text` is what
    a recognizer heard in the clip; without it only the reference's own symbols and digits are judged."""
    if text is not None and any(not re.search(rf"\b{mark}\b", reference, re.I) for mark in MARK.findall(text)):
        return MARK_HEARD
    return SYMBOL_INSIDE if SYMBOL.search(reference) else None


def plain_command(args):
    new(args.output)
    rows = [row for path in args.manifest for row in manifest(path)]
    texts = heard(rows, args.decode) if args.decode else [None] * len(rows)
    reasons = [not_verbatim(row["reference"], text) for row, text in zip(rows, texts, strict=True)]
    kept = [row for row, reason in zip(rows, reasons, strict=True) if reason is None]
    write(args.output, jsonl(kept))
    rules = (MARK_HEARD, SYMBOL_INSIDE) if args.decode else (SYMBOL_INSIDE,)
    dropped = ", ".join(f"{reasons.count(reason)} for {reason}" for reason in rules)
    return f"plain: {kept_of(kept, rows)}; dropped {dropped}"


# ---- Real general speech: teach, correct --------------------------------------------------------------------

def pool_row(row, reference, **fields):
    """A pool clip as a train row with a new reference: the audio's identity, length and corpus, then `fields`."""
    return {**train({key: row[key] for key in POOL_FIELDS}, reference=reference), **fields}


def halves(pool, texts, longest=None):
    """The even rows that have a transcript, as train rows on it, and the odd rows as they are; both without the
    clips of more than `longest` seconds. A row's half is its index in the whole pool."""
    rows = [(n, row, text.strip()) for n, (row, text) in enumerate(zip(pool, texts, strict=True))
            if longest is None or row["audio_s"] <= longest]
    pseudo = [pool_row(row, text, half=0) for n, row, text in rows if n % 2 == 0 and text]
    return pseudo, [row for n, row, _ in rows if n % 2 == 1]


def teach_command(args):
    new(args.pseudo, args.replay)
    pool = manifest(args.pool, *POOL_FIELDS)
    pseudo, replay = halves(pool, heard(pool, args.decode), args.max_seconds)
    write(args.pseudo, jsonl(pseudo))
    write(args.replay, jsonl(replay))
    return f"teach: pseudo-labelled {size(pseudo)}; replay {size(replay)}; from a pool of {size(pool)}"


def light(word):
    """A word as alignment sees it: no case and no punctuation at its edges."""
    return EDGE.sub("", word.replace("\u2019", "'")).casefold()


def uwer_errors(reference, text):
    """One clip's U-WER counts: word errors, and the reference's words under Whisper's English normalization."""
    ref, hyp = english_normalize(reference), english_normalize(text)
    if not ref or not hyp:
        return len((ref or hyp).split()), len(ref.split())
    out = jiwer.process_words([ref], [hyp])
    return out.substitutions + out.deletions + out.insertions, len(ref.split())


def styled(word, single_case):
    """A reference word as a target writes it: lower case, with the pronoun `I` capitalised, unless the reference
    tells cases apart and the word mixes them."""
    if not single_case and not word.islower() and not word.isupper():
        return word
    return "I" + word[1:].lower() if word.upper() in PRONOUN else word.lower()


def correct(base, reference):
    """(target, words changed), or None when either text has no word to align."""
    heard_words = [word for word in base.split() if light(word)]
    said = [word for word in reference.split() if light(word)]
    if not heard_words or not said:
        return None
    single_case = reference.isupper() or reference.islower()
    out, changed = [], 0
    aligned = jiwer.process_words([" ".join(map(light, said))], [" ".join(map(light, heard_words))])
    for chunk in aligned.alignments[0]:
        ref = said[chunk.ref_start_idx:chunk.ref_end_idx]
        hyp = heard_words[chunk.hyp_start_idx:chunk.hyp_end_idx]
        if chunk.type == "equal" or english_normalize(" ".join(ref)) == english_normalize(" ".join(hyp)):
            out += hyp
            continue
        changed += max(len(ref), len(hyp))
        words = [styled(word, single_case) for word in ref]
        tail = match.group(0) if hyp and (match := TAIL.search(hyp[-1])) else ""
        if words:
            if not out or hyp and hyp[0][:1].isupper() and SENTENCE_END.search(out[-1]):
                words[0] = words[0][:1].upper() + words[0][1:]
            words[-1] = TAIL.sub("", words[-1]) + tail
            out += words
        elif tail and out and not TAIL.search(out[-1]):
            out[-1] += tail
    return " ".join(out), changed


def corrected(pool, texts, limit, tags=None):
    """The corrected train row of every clip that gets one, and each corpus's counts for the table. `tags` is a
    set of tag names: given one, even empty, every reference loses its `<...>` tags, and a clip whose reference
    held a named tag gets no row."""
    rows, stats = [], defaultdict(Counter)
    for row, text in zip(pool, texts, strict=True):
        counts, reference = stats[row["corpus"]], row["reference"]
        named = tags is not None and not tags.isdisjoint(TAG.findall(reference))
        if tags is not None:
            reference = TAG.sub(" ", reference)
        errors, words = uwer_errors(reference, text)
        counts.update({"clips": 1, "words": words, "base errors": errors})
        if named:
            counts["skipped: holds a named tag"] += 1
            continue
        if words == 0 or errors / words > limit:
            counts["skipped: empty or over the limit"] += 1
            continue
        fixed = correct(text, reference)
        if fixed is None:
            counts["skipped: unalignable"] += 1
            continue
        target, changed = fixed
        left, _ = uwer_errors(reference, target)
        if left > errors:
            counts["skipped: correction made it worse"] += 1
            continue
        counts.update({"kept": 1, "kept words": words, "kept base errors": errors, "left errors": left,
                       "changed clips": int(changed > 0)})
        rows.append(pool_row(row, target, base_errors=errors, words=words))
    return rows, stats


def percent(errors, words):
    return 100 * errors / max(words, 1)


def correct_command(args):
    new(args.output)
    pool = manifest(args.pool, *POOL_FIELDS)
    tags = None if args.tags is None else set(args.tags)
    rows, stats = corrected(pool, heard(pool, args.decode), args.max_uwer, tags)
    write(args.output, jsonl(rows))
    total = Counter()
    for corpus, c in sorted(stats.items()):
        total += c
        skipped = ", ".join(f"{key} {count}" for key, count in c.items() if key.startswith("skipped"))
        print(f"{corpus:10s} clips {c['clips']:5d} base U-WER {percent(c['base errors'], c['words']):5.2f} | "
              f"kept {c['kept']:5d} (base {percent(c['kept base errors'], c['kept words']):5.2f} -> "
              f"target {percent(c['left errors'], c['kept words']):4.2f}) changed {c['changed clips']:5d}"
              + (f" | {skipped}" if skipped else ""))
    return (f"correct: {kept_of(rows, pool)}; U-WER on the kept clips "
            f"{percent(total['kept base errors'], total['kept words']):.2f} -> "
            f"{percent(total['left errors'], total['kept words']):.2f}; {total['changed clips']} of them changed")


def sampled(rows, per_corpus, whole=(), seed=0):
    """The rows kept of each corpus: all of a `whole` corpus, else the `per_corpus` first by the hash of seed and id."""
    groups = defaultdict(list)
    for row in rows:
        groups[row["corpus"]].append(row)
    if unknown := sorted(set(whole) - set(groups)):
        raise Refused(f"--whole names no corpus of the manifest: {', '.join(unknown)}")
    kept = set()
    for corpus, group in groups.items():
        if corpus not in whole:
            group = sorted(group, key=lambda row: hashlib.sha256(f"{seed}:{row['id']}".encode()).digest())[:per_corpus]
        kept.update(row["id"] for row in group)
    return [row for row in rows if row["id"] in kept], groups


def sample_command(args):
    new(args.output)
    rows = manifest(args.manifest, "corpus")
    if args.max_seconds is not None:
        rows = [row for row in rows if row["audio_s"] <= args.max_seconds]
    if args.ids:
        wanted = {row["id"] for row in read(args.ids, "id")}
        rows = [row for row in rows if row["id"] in wanted]
    kept, groups = sampled(rows, args.per_corpus, args.whole, args.seed)
    write(args.output, jsonl(kept))
    ids = {row["id"] for row in kept}
    for corpus, group in sorted(groups.items()):
        print(f"{corpus:16s} {kept_of([row for row in group if row['id'] in ids], group)}")
    return f"sample: {kept_of(kept, rows)}"


# ---- Synthetic speech: numerals -----------------------------------------------------------------------------

def same_words(script, written):
    """Whether the leaderboard's scorer counts no error between a script and another way of writing it."""
    counts = word_errors(script, written)
    return counts is not None and counts[:3] == (0, 0, 0)


def grouped(number):
    whole, dot, rest = number.partition(".")
    return (f"{int(whole):,}" if len(whole) > 3 else whole) + dot + rest


def written(entity):
    """A value as the stock recognizer writes it, or None when that is its dictated script."""
    kind, canonical = entity["type"], entity["canonical"]
    if kind == "currency_amount" and re.fullmatch(r"\$\d+(\.\d\d)?", canonical):
        return "$" + grouped(canonical[1:])
    if kind == "percentage" and re.fullmatch(r"\d+(\.\d+)?%", canonical) or kind == "date":
        return canonical
    if kind == "plain_number" and re.fullmatch(r"\d+", canonical):
        if leaderboard_normalize(entity["acoustic"]) != leaderboard_normalize(canonical):
            return None  # the normalizer reads another number in the script, as it does in `three nine oh`
        return DIGIT_WORDS[int(canonical)] if len(canonical) == 1 else grouped(canonical) if len(canonical) > 4 \
            else canonical
    if kind == "measurement" and (match := re.fullmatch(r"(\d+(?:\.\d+)?)(?:-(\d+(?:\.\d+)?))? (.+)", canonical)):
        low, high, unit = match.groups()
        unit = UNIT_WORDS.get(unit, unit)
        return f"{low} to {high} {unit}" if high else f"{low} {unit}"
    return None


def numerals(item):
    """An item's script with its values written as numerals where `written` and the scorer allow, and the counts
    of values written, values kept as dictated and refusals by the scorer, of a value or of the whole script."""
    text, cursor, wrote, refused = item["acoustic"], 0, 0, 0
    for n, entity in enumerate(item["entities"], 1):
        script, form = entity["acoustic"], written(entity)
        at = text.find(script, cursor)
        if at < 0:
            raise Refused(f"the script of {item['id']!r} does not hold its value {n} after the earlier ones")
        if form is not None and same_words(script, form):
            text = text[:at] + form + text[at + len(script):]
            wrote += 1
        else:
            refused += form is not None
            form = script
        cursor = at + len(form)
    if not same_words(item["acoustic"], text):
        text, wrote, refused = item["acoustic"], 0, refused + 1
    return text, Counter(written=wrote, kept=len(item["entities"]) - wrote, refused=refused)


def numerals_command(args):
    new(args.output)
    rows, counts, out = manifest(args.manifest), Counter(), []
    for row, item in zip(rows, beside(rows, args.text, "acoustic", "entities"), strict=True):
        if row["reference"] != item["acoustic"]:
            raise Refused(f"the reference of {row['id']!r} is not its item's acoustic script")
        text, tally = numerals(item)
        counts.update(tally)
        out.append(train(row, reference=text))
    write(args.output, jsonl(out))
    return (f"numerals: {size(out)}; {counts['written']} values written as numerals, {counts['kept']} kept as "
            f"dictated, {counts['refused']} refusals by the scorer")


# ---- Synthetic speech: host labels --------------------------------------------------------------------------

def apart_id(name):
    """The id of the apart item of the item `name`."""
    found = entities.ID.fullmatch(name)
    if not found:
        raise Refused(f"{name!r} is not an item id")
    if "a" in found.group(2).split("-"):
        raise Refused(f"{name!r} is apart already")
    return f"{name[:found.end(2)]}-a{name[found.end(2):]}"


def parted(reference, item, apart):
    """`reference` with each URL of `item` as `apart`, its apart item, writes it, and how many it changed."""
    cursor, changed = 0, 0
    for n, (one, other) in enumerate(zip(item["entities"], apart["entities"], strict=True), 1):
        if one == other:
            continue
        at = reference.find(one["acoustic"], cursor)
        if at < 0:
            raise Refused(f"the reference of {item['id']!r} does not hold its value {n} after the earlier ones")
        reference = reference[:at] + other["acoustic"] + reference[at + len(one["acoustic"]):]
        cursor, changed = at + len(other["acoustic"]), changed + 1
    return reference, changed


def apart_command(args):
    new(args.output)
    rows = manifest(args.manifest)
    ids = [row.get("source_id") or row["id"] for row in rows]
    twins = entities.named(map(apart_id, ids))
    out, counts = [], Counter()
    for row, item, twin in zip(rows, entities.named(ids), twins, strict=True):
        text, changed = parted(row["reference"], item, twin)
        if changed and not same_words(row["reference"], text):
            text, changed = row["reference"], 0
            counts["refused"] += 1
        counts.update(labels=changed, clips=bool(changed))
        out.append({**row, "reference": text})
    write(args.output, jsonl(out))
    return (f"apart: {size(out)}; {counts['labels']} host labels written as two words in {counts['clips']} clips, "
            f"{counts['refused']} clips refused by the scorer")


# ---- Command line -------------------------------------------------------------------------------------------

def triple(text):
    name, _, files = text.partition("=")
    manifest_path, _, decode = files.partition("=")
    if not (name and manifest_path and decode) or "=" in decode or "/" in name:
        raise argparse.ArgumentTypeError(f"{text!r} is not NAME=MANIFEST=DECODE")
    return name, Path(manifest_path), Path(decode)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("screen", help="drop the synthetic clips and voices a recognizer cannot read")
    command.add_argument("--max-clip-wer", type=float, required=True, help="a clip over this WER is dropped")
    command.add_argument("--max-voice-wer", type=float, required=True, help="a voice over this pooled WER is bad")
    command.add_argument("--set", type=triple, nargs="+", required=True, metavar="NAME=MANIFEST=DECODE",
                         help="a synthetic manifest and a recognizer's decode of it")
    command.add_argument("--out", type=Path, required=True, help="folder for bad-voices.json and each NAME-f.jsonl")
    command = commands.add_parser("voices", help="drop a manifest's rows of the bad voices")
    command.add_argument("--manifest", type=Path, required=True, help="synthetic rows with voice")
    command.add_argument("--bad-voices", type=Path, required=True, help="`screen`'s JSON list of voices")
    command.add_argument("--output", type=Path, required=True, help="new manifest")
    command.add_argument("--decode", type=Path, help="a recognizer's decode of the manifest, for --max-uwer")
    command.add_argument("--max-uwer", type=float, help="also drop a row whose U-WER in --decode is over this")
    command = commands.add_parser("plain", help="keep real rows whose reference can be a verbatim target")
    command.add_argument("--manifest", type=Path, nargs="+", required=True, help="real technical manifests")
    command.add_argument("--output", type=Path, required=True, help="new manifest")
    command.add_argument("--decode", type=Path, help="a recognizer's decode of the manifests, for the mark rule")
    command = commands.add_parser("teach", help="split a real pool into a pseudo-labelled half and a replay half")
    command.add_argument("--pool", type=Path, required=True, help="real-speech manifest with corpus")
    command.add_argument("--decode", type=Path, required=True, help="the base recognizer's decode of the pool")
    command.add_argument("--pseudo", type=Path, required=True, help="new manifest: even rows, base transcripts")
    command.add_argument("--replay", type=Path, required=True, help="new manifest: odd rows, untouched")
    command.add_argument("--max-seconds", type=float, help="leave longer clips out of both halves")
    command = commands.add_parser("numerals", help="write a synthetic manifest's numeric values as numerals")
    command.add_argument("--text", type=Path, required=True, help="the manifest's items: acoustic and entities")
    command.add_argument("--manifest", type=Path, required=True, help="synthetic rows whose reference is acoustic")
    command.add_argument("--output", type=Path, required=True, help="new manifest")
    command = commands.add_parser("apart", help="write each URL's host label as its two words")
    command.add_argument("--manifest", type=Path, required=True, help="synthetic rows of generated items")
    command.add_argument("--output", type=Path, required=True, help="new manifest")
    command = commands.add_parser("correct", help="the base's transcript, changed where the reference disagrees")
    command.add_argument("--pool", type=Path, required=True, help="real-speech manifest with corpus")
    command.add_argument("--decode", type=Path, required=True, help="the base recognizer's decode of the pool")
    command.add_argument("--output", type=Path, required=True, help="new manifest")
    command.add_argument("--max-uwer", type=float, default=0.5, help="skip a clip the base reads worse than this")
    command.add_argument("--tags", nargs="*", metavar="TAG",
                         help="take <...> tags out of every reference; skip a clip whose reference holds <TAG>")
    command = commands.add_parser("sample", help="keep so many rows of each corpus of a real manifest")
    command.add_argument("--manifest", type=Path, required=True, help="real-speech manifest with corpus")
    command.add_argument("--per-corpus", type=int, required=True, help="rows to keep of each corpus")
    command.add_argument("--output", type=Path, required=True, help="new manifest")
    command.add_argument("--whole", nargs="*", default=[], metavar="CORPUS", help="corpora that keep every row")
    command.add_argument("--ids", type=Path, help="keep only rows whose id this JSONL file holds")
    command.add_argument("--max-seconds", type=float, help="leave longer clips out")
    command.add_argument("--seed", type=int, default=0, help="orders each corpus's rows")
    args = parser.parse_args(argv)
    try:
        print({"screen": screen_command, "voices": voices_command, "plain": plain_command, "teach": teach_command,
               "numerals": numerals_command, "apart": apart_command, "correct": correct_command,
               "sample": sample_command}[args.command](args))
    except Refused as error:
        print(f"mix.py: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
