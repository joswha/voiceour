"""Score VoiceCodeBench transcripts as its leaderboard does, with a deterministic stand-in for its judge.

    uv --no-config run --project bench python bench/agentbench/vcb_score.py fetch
    uv --no-config run --project bench python bench/agentbench/vcb_score.py parity --output OUT.json
    uv --no-config run --project bench python bench/agentbench/vcb_score.py calibrate --output OUT.json
    uv --no-config run --project bench python bench/agentbench/vcb_score.py score \
        --manifest PATH [PATH ...] --hyp PATH --field NAME --output OUT.json

WER. The leaderboard scores every raw transcript against the `acoustic` script, the words the speaker read, never
against `canonical`: each published transcript file carries that script as its reference. `wer.leaderboard` is
that metric and the only one comparable with published numbers. `wer.canonical` scores the same transcript against
the manifest `reference` with the same normalizer and scorer; it is a local measure of delivered text. Both pool
errors over recordings, merge split compounds at no cost and leave out a recording whose reference is empty after
normalization.

`leaderboard_normalize` reproduces `normalizer.data_utils.normalizer` of huggingface/open_asr_leaderboard at
commit 37ec1733e82b225635537b793dcd4b0c6463b870 (Apache-2.0; Copyright 2022 The OpenAI team and The HuggingFace
Team), and `_align` the compound-merging edit distance of pzelasko/kaldialign at commit
06ac40f03c3d368932adf8536965a088d54189b1 (Apache-2.0), tie-breaking included. The base number rules and the
British spelling table come from the `whisper-normalizer` package; the table is corrected to the leaderboard's
and refused when its digest differs.

Entities. `exact` is the H0 rule: the canonical value as a whole token, case-sensitive. `recovered` approximates
the judge's rule that a value counts when it is clearly derivable from the transcript: it reads spoken digits,
letters and symbol names, ignores casing and the grouping a type allows, and never uses the gold value to fill a
gap. It prefers a miss to a wrong credit and is no official score; `calibrate` measures it against the published
verdicts of the runs graded with Granite's judge configuration.

The public results bucket is mutable. `fetch` copies each run's transcripts and verdicts once; every later read
checks the digests in vcb_runs.json. Output holds counts and rates, never a transcript, a reference or a value.
"""

import argparse
import functools
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from fractions import Fraction
from pathlib import Path

import numpy as np
from score import term_matches
from vcb_board import BUCKET, GRANITE, SNAPSHOT, verify
from whisper_normalizer.basic import remove_symbols_and_diacritics
from whisper_normalizer.english import EnglishNumberNormalizer, EnglishSpellingNormalizer

from voiceour_bench.report import read_jsonl

RUNS = Path("benchmarks/data/agentbench/board/runs")
SUMMARIES = Path("benchmarks/data/agentbench/board")
PINS = Path(__file__).with_name("vcb_runs.json")
STEM = "{run}/MODEL_{run}_DATASET_besimple-ai-voice-code-bench_default_test"
KINDS = ("jsonl", "ctem.json")
PARTS = {"dev": Path("benchmarks/data/agentbench/vcb300/dev.jsonl"),
         "sealed": Path("benchmarks/data/agentbench/vcb300/sealed.jsonl")}
SPELLING_PIN = "65d5db7126e9171f1dfa5cd2021c4c0965417cef19c4ec150acd35bc6d24498d"

# ---- The leaderboard's English normalizer -------------------------------------------------------------------

_TAGS = frozenset("""
laugh,laughs,laughing,laughter,both laugh,both laughing,chuckle,chuckles,cough,coughs,coughing,sigh,sighs,sniffs,
gasps,yawn,sneezes,exhales,inhales,scoffs,clears throat,clear_throat,lip smacks,lips smack,smacks lips,
human sounds,crying,humming,whistles,singing,risas,risate,rires,applause,clapping,cheering,crowd cheering,
audience applauding,music,music playing,instrumental music,upbeat music,gentle music,intro music,outro music,
on-hold music,on hold music,intro jingle,outro jingle,musik,musique,noise,background noise,environmental sounds,
sound,sound effect,static,click,beep,beeping,audio beep,bleep,buzzer,buzzing,notification sound,phone ringing,
phone rings,phone vibrates,phone vibrating,phone buzzing,phone buzzes,phone beeping,phone beeps,paper rustling,
silence,pause,blank_audio,no audio,end of audio,muted,audio muted,audio out,audio cuts,audio cuts out,
audio cuts off,audio drops,audio skips,audio glitch,audio glitching,audio removal,unk,inaudible,unintelligible,
unintelligible speech,unclear,indistinct,hard speech,speech,lyric,crosstalk,crosstalking,interposing voices,
affirmative,foreign,foreign language,foreign language spoken,speaking foreign language,
speaking in foreign language,speaking native language,speaking korean,speaking polish,korean translation,
korean interpretation,censored,redacted,expletive,name unclear,__,&nbsp;__&nbsp;,interviewer,reporter,
audience member,unknown speaker,unknown male speaker,unidentified male speaker,unidentified female speaker,
asr_text,verbatum,span,/span,|endoftext|,atypical pronunciation,nonstandard pronunciation,pronounced seen,
i don't know intonation,whispering to baby,whispered to baby,speaks softly,really quietly,mocking voice,
laughing while speaking,laughing while talking,overlapping laugh,yawning?,mouthful of food,
hard to understand because of chewing,pen clicking,tapping finger on table,snapping fingers,while snapping,
makes rewind noise,racket in background,interrupted by engine revving,mic feedback,mic distortion,
tape distortion,tape distortion?,tape skip,tape skips,tape stops,choppy tape,polish language,french language,
creole language
""".replace("\n", "").split(","))
_SPEAKER = re.compile(r"spk:\d+")
_BRACKETS = "()[]<>（）［］＜＞"
_ENCLOSED = re.compile("|".join(
    f"{re.escape(a)}[^{re.escape(_BRACKETS)}]*{re.escape(b)}"
    for a, b in zip(_BRACKETS[::2], _BRACKETS[1::2], strict=True)
))
_FILLERS = re.compile(
    r"\b(ah-ha|a+h+m*|a+h+a+|e+h+m*|e+m+|e+r+m*|h+a+h+|h+e+h+|h+m+|h+u+h+|m{2,}|m+h+m*|t+s+k+|u+g+h+|u+h+m*"
    r"|u+h+u+[hm]*|u+m+h*|ahem|eheh|ehehe|ehr|hmmph|hum|hunh|mhum|mmkay)\b"
)
_TITLES = ("mr:mister mrs:missus st:saint dr:doctor prof:professor capt:captain gov:governor ald:alderman "
           "gen:general sen:senator rep:representative pres:president rev:reverend hon:honorable asst:assistant "
           "assoc:associate lt:lieutenant col:colonel jr:junior sr:senior esq:esquire")
_REPLACERS = [(re.compile(pattern), replacement) for pattern, replacement in (
    (r"\b(\d{1,2}):00\b", r"\1"),
    (r"\bwon't\b", "will not"), (r"\bcan't\b", "can not"), (r"\blet's\b", "let us"), (r"\bain't\b", "aint"),
    (r"\by'all\b", "you all"), (r"\bwanna\b", "want to"), (r"\bgotta\b", "got to"), (r"\bgonna\b", "going to"),
    (r"\bi'ma\b", "i am going to"), (r"\bimma\b", "i am going to"), (r"\bwoulda\b", "would have"),
    (r"\bcoulda\b", "could have"), (r"\bshoulda\b", "should have"), (r"\bma'am\b", "madam"),
    *((rf"\b{short}\b", f"{full} ") for short, full in (pair.split(":") for pair in _TITLES.split())),
    (r"'d been\b", " had been"), (r"'s been\b", " has been"), (r"'d gone\b", " had gone"),
    (r"'s gone\b", " has gone"), (r"'d done\b", " had done"), (r"'s got\b", " has got"),
    (r"n't\b", " not"), (r"'re\b", " are"),
    (r"\b(it|he|she|what|that|who|here|there|how|when|where|why|this)'s\b", r"\1 is"),
    (r"'d\b", " would"), (r"'ll\b", " will"), (r"'t\b", " not"), (r"'ve\b", " have"), (r"'m\b", " am"),
)]
_COMPOUNDS = [(re.compile(pattern), replacement) for pattern, replacement in (
    (r"\bet\s+cetera\b", "etc"), (r"\bal\s+right\b", "alright"), (r"\ball\s+right\b", "alright"),
    (r"\bhow\s+ever\b", "however"), (r"\bwi\s+fi\b", "wifi"), (r"\bhi\s+fi\b", "hifi"), (r"\blo\s+fi\b", "lofi"),
    (r"\bsci\s+fi\b", "scifi"), (r"\be\s+mail\b", "email"), (r"\be\s+book\b", "ebook"),
    (r"\be\s+commerce\b", "ecommerce"), (r"\bx\s+ray\b", "xray"), (r"\bt\s+shirt\b", "tshirt"),
    (r"\ba\s+m\b", "am"), (r"\bp\s+m\b", "pm"), (r"\bo\s+k\b", "okay"), (r"\bo+h+\b", "oh"), (r"\booo+\b", "oh"),
)]
_NAMES = dict(pair.split(":") for pair in """
alan:allen allan:allen bridgette:bridget charly:charlie charley:charlie garry:gary gregg:greg jacky:jackie
joann:joanne joane:joanne kellye:kelly kelli:kelly kelley:kelly lilly:lily micheal:michael michele:michelle
mollie:molly phillip:philip sallie:sally stacey:stacy stacie:stacy tracey:tracy tracie:tracy bret:brett
carrol:carol carole:carol carroll:carol allison:alison alyson:alison russel:russell douglass:douglas
dominick:dominic robb:rob kris:chris kristopher:christopher cristopher:christopher kristina:christina
kristen:kristin karl:carl kathy:cathy katherine:catherine kathryn:catherine catharine:catherine erik:eric
erick:eric caren:karen caryn:karen karin:karen katelyn:caitlin kaitlyn:caitlin kaitlin:caitlin nikole:nicole
veronika:veronica viktor:victor viktoria:victoria kevan:kevin patrik:patrick frederik:frederick
fredrick:frederick lukas:lucas ann:anne jon:john johnathan:jonathan jonathon:jonathan sara:sarah mathew:matthew
nicolas:nicholas rachael:rachel rebekah:rebecca devorah:deborah theresa:teresa suzanne:susanne antony:anthony
martyn:martin denis:dennis laurence:lawrence tomas:thomas tobey:toby macarthur:mcarthur macartney:mccartney
macarthy:mccarthy maccarthy:mccarthy macdonald:mcdonald mackay:mckay mackenzie:mckenzie macleod:mcleod
maclean:mclean macmillan:mcmillan macintosh:mcintosh macintyre:mcintyre macnamara:mcnamara macgowan:mcgowan
mohamad:mohammed mohamed:mohammed mohammad:mohammed muhammad:mohammed muhamad:mohammed muhammed:mohammed
mouhamed:mohammed mouhamad:mohammed mahomet:mohammed fatimah:fatima yusuf:yousef yusef:yousef myriam:miriam
rajeev:rajiv alphonso:alfonso bryan:brian geoffrey:jeffrey jeffery:jeffrey geoff:jeff neal:neil shaun:sean
shawn:sean shayne:shane stephen:steven toni:tony leigh:lee lewis:louis marc:mark meghan:megan nathalie:natalie
robyn:robin rodger:roger linsey:lindsay lindsey:lindsay zackary:zachary zachery:zachary zak:zach sheri:sherry
cheri:sherry sherrie:sherry terri:terry lori:laurie jaime:jamie jayson:jason lesley:leslie lynda:linda
lynne:lynn gayle:gail rhonda:ronda yvonne:ivonne stewart:stuart walther:walter symon:simon collin:colin
dillon:dylan aron:aaron artur:arthur henri:henry josef:joseph pieter:peter
""".split())


def _spelling() -> dict[str, str]:
    """The leaderboard's British spelling table: the package's, less its six scraping errors, with 14 fixes."""
    table = EnglishSpellingNormalizer().mapping
    for wrong in ("archeological", "cancelation", "flyer / flier", "travelogs", "travelog", "cancelations"):
        del table[wrong]
    table |= {
        "ok": "okay", "kay": "okay", "etcetera": "etc", "mm": "hmm", "flyer": "flier",
        "cancellation": "cancelation", "cancellations": "cancelations", "travelogue": "travelog",
        "travelogues": "travelogs", "archaeological": "archeological", "archaeology": "archeology",
        "snowploughs": "snowplows", "pummelling": "pummeling", "pummelled": "pummeled",
    }
    if hashlib.sha256(json.dumps(table, sort_keys=True).encode()).hexdigest() != SPELLING_PIN:
        raise ValueError("whisper-normalizer ships a different spelling table")
    return table


class _Numbers(EnglishNumberNormalizer):
    """The package's number rules with the leaderboard's reading of `oh`: a zero only inside a digit sequence."""

    def process_words(self, words: list[str]) -> Iterator[str]:
        prefix: str | None = None
        value: str | int | None = None
        skip = False

        def to_fraction(s: str):
            try:
                return Fraction(s)
            except ValueError:
                return None

        def is_digit_token(token: str | None) -> bool:
            return token is not None and bool(
                re.match(r"^\d+$", token) or token in self.zeros or token in self.ones or token in self.tens
            )

        def output(result: str | int) -> str:
            nonlocal prefix, value
            result = str(result)
            if prefix is not None:
                result = prefix + result
            value = None
            prefix = None
            return result

        for i, current in enumerate(words):
            prev = words[i - 1] if i != 0 else None
            next = words[i + 1] if i != len(words) - 1 else None
            if skip:
                skip = False
                continue

            next_is_numeric = next is not None and re.match(r"^\d+(\.\d+)?$", next)
            has_prefix = current[0] in self.prefixes
            current_without_prefix = current[1:] if has_prefix else current
            if re.match(r"^\d+(\.\d+)?$", current_without_prefix):
                f = to_fraction(current_without_prefix)
                if value is not None:
                    if isinstance(value, str) and value.endswith("."):
                        value = str(value) + str(current)
                        continue
                    yield output(value)
                prefix = current[0] if has_prefix else prefix
                value = f.numerator if f.denominator == 1 else current_without_prefix
            elif current not in self.words:
                if value is not None:
                    yield output(value)
                yield output(current)
            elif current in self.zeros:
                next2 = words[i + 2] if i + 2 < len(words) else None
                in_number = is_digit_token(next) and (value is not None or is_digit_token(next2))
                if current == "oh" and not in_number:
                    if value is not None:
                        yield output(value)
                    yield output(current)
                else:
                    value = str(value or "") + "0"
            elif current in self.ones:
                ones = self.ones[current]
                if value is None:
                    value = ones
                elif isinstance(value, str) or prev in self.ones:
                    if prev in self.tens and ones < 10:
                        value = value[:-1] + str(ones)
                    else:
                        value = str(value) + str(ones)
                elif ones < 10:
                    value = value + ones if value % 10 == 0 else str(value) + str(ones)
                else:
                    value = value + ones if value % 100 == 0 else str(value) + str(ones)
            elif current in self.ones_suffixed:
                ones, suffix = self.ones_suffixed[current]
                if value is None:
                    yield output(str(ones) + suffix)
                elif isinstance(value, str) or prev in self.ones:
                    if prev in self.tens and ones < 10:
                        yield output(value[:-1] + str(ones) + suffix)
                    else:
                        yield output(str(value) + str(ones) + suffix)
                elif ones < 10:
                    yield output((str(value + ones) if value % 10 == 0 else str(value) + str(ones)) + suffix)
                else:
                    yield output((str(value + ones) if value % 100 == 0 else str(value) + str(ones)) + suffix)
                value = None
            elif current in self.tens:
                tens = self.tens[current]
                if value is None:
                    value = tens
                elif isinstance(value, str):
                    value = str(value) + str(tens)
                else:
                    value = value + tens if value % 100 == 0 else str(value) + str(tens)
            elif current in self.tens_suffixed:
                tens, suffix = self.tens_suffixed[current]
                if value is None:
                    yield output(str(tens) + suffix)
                elif isinstance(value, str):
                    yield output(str(value) + str(tens) + suffix)
                else:
                    yield output((str(value + tens) if value % 100 == 0 else str(value) + str(tens)) + suffix)
            elif current in self.multipliers:
                multiplier = self.multipliers[current]
                if value is None:
                    value = multiplier
                elif isinstance(value, str) or value == 0:
                    f = to_fraction(value)
                    p = f * multiplier if f is not None else None
                    if f is not None and p.denominator == 1:
                        value = p.numerator
                    else:
                        yield output(value)
                        value = multiplier
                else:
                    value = value // 1000 * 1000 + value % 1000 * multiplier
            elif current in self.multipliers_suffixed:
                multiplier, suffix = self.multipliers_suffixed[current]
                if value is None:
                    yield output(str(multiplier) + suffix)
                elif isinstance(value, str):
                    f = to_fraction(value)
                    p = f * multiplier if f is not None else None
                    if f is not None and p.denominator == 1:
                        yield output(str(p.numerator) + suffix)
                    else:
                        yield output(value)
                        yield output(str(multiplier) + suffix)
                else:
                    yield output(str(value // 1000 * 1000 + value % 1000 * multiplier) + suffix)
                value = None
            elif current in self.preceding_prefixers:
                if value is not None:
                    yield output(value)
                if next in self.words or next_is_numeric:
                    prefix = self.preceding_prefixers[current]
                else:
                    yield output(current)
            elif current in self.following_prefixers:
                if value is not None:
                    prefix = self.following_prefixers[current]
                    yield output(value)
                else:
                    yield output(current)
            elif current in self.suffixers:
                if value is not None:
                    suffix = self.suffixers[current]
                    if isinstance(suffix, dict):
                        if next in suffix:
                            yield output(str(value) + suffix[next])
                            skip = True
                        else:
                            yield output(value)
                            yield output(current)
                    else:
                        yield output(str(value) + suffix)
                else:
                    yield output(current)
            elif next not in self.words and not next_is_numeric:
                if value is not None:
                    yield output(value)
                yield output(current)
            elif current == "and":
                if prev not in self.multipliers:
                    if value is not None:
                        yield output(value)
                    yield output(current)
            elif current in ("double", "triple"):
                if next in self.ones or next in self.zeros:
                    value = str(value or "") + str(self.ones.get(next, 0)) * (2 if current == "double" else 3)
                    skip = True
                else:
                    if value is not None:
                        yield output(value)
                    yield output(current)
            elif next in self.decimals or next_is_numeric:
                value = str(value or "") + "."

        if value is not None:
            yield output(value)


_NUMBERS = _Numbers()
_SPELLING = _spelling()


def _untag(text: str) -> str:
    """Drop enclosed non-speech tags, innermost first; any other enclosure keeps its words."""

    def replace(match: re.Match[str]) -> str:
        body = " ".join(match.group()[1:-1].casefold().split())
        return " " if body in _TAGS or _SPEAKER.fullmatch(body) else match.group()

    while (cleaned := _ENCLOSED.sub(replace, text)) != text:
        text = cleaned
    return text


def _acronyms(text: str) -> str:
    """Join runs of single-character tokens: two or more, or three or more when the run holds `a` or `i`."""
    words, joined, i = text.split(), [], 0
    while i < len(words):
        j = i
        while j < len(words) and len(words[j]) == 1 and words[j].isalnum():
            j += 1
        run = words[i:j]
        if len(run) >= (3 if "a" in run or "i" in run else 2):
            joined.append("".join(run))
        else:
            joined.extend(run or [words[i]])
        i = max(j, i + 1)
    return " ".join(joined)


def leaderboard_normalize(text: str) -> str:
    """The leaderboard's English normalization of one reference or transcript, as single-spaced words."""
    s = _FILLERS.sub("", _untag(text.lower()))
    s = re.sub(r"\s+'", "'", s)
    for pattern, replacement in _REPLACERS:
        s = pattern.sub(replacement, s)
    s = re.sub(r"(\d),(\d)", r"\1\2", s)
    s = re.sub(r"\.([^0-9]|$)", r" \1", s)
    s = remove_symbols_and_diacritics(s, keep=".%$¢€£")
    for pattern, replacement in _COMPOUNDS:
        s = pattern.sub(replacement, s)
    s = " ".join(_SPELLING.get(word, word) for word in _NUMBERS(s).split())
    s = _acronyms(" ".join(_NAMES.get(word, word) for word in s.split()))
    s = re.sub(r"[.$¢€£]([^0-9])", r" \1", s)
    return " ".join(re.sub(r"([^0-9])%", r"\1 ", s).split())


# ---- The leaderboard's word error rate ----------------------------------------------------------------------


def _align(ref: Sequence[str], hyp: Sequence[str]) -> tuple[int, int, int]:
    """Insertions, deletions and substitutions of the cheapest alignment in which adjacent words of one side
    may join into one word of the other at no cost, with kaldialign's choice among equally cheap paths."""
    rows, columns = len(ref), len(hyp)
    ids = {word: index for index, word in enumerate(dict.fromkeys((*ref, *hyp)))}
    differs = np.array([ids[w] for w in ref])[:, None] != np.array([ids[w] for w in hyp], dtype=np.int64)[None, :]
    places, joins = {}, {}
    for j, word in enumerate(hyp, 1):
        places.setdefault(word, []).append(j)
    longest_ref, longest_hyp = max(map(len, ref), default=0), max(map(len, hyp), default=0)
    for j in range(2, columns + 1):
        merged = hyp[j - 1]
        for k in range(2, j + 1):
            merged = hyp[j - k] + merged
            if len(merged) > longest_ref:
                break
            if merged in ids:
                joins.setdefault(merged, []).append((j, k))
    ramp = np.arange(columns + 1)
    cost = np.empty((rows + 1, columns + 1), dtype=np.int64)
    cost[0] = ramp
    for i in range(1, rows + 1):
        above, row = cost[i - 1], cost[i]
        row[0] = i
        np.minimum(above[:-1] + differs[i - 1], above[1:] + 1, out=row[1:])
        merged = ref[i - 1]
        for k in range(2, i + 1):
            merged = ref[i - k] + merged
            if len(merged) > longest_hyp:
                break
            for j in places.get(merged, ()):
                row[j] = min(row[j], cost[i - k, j - 1])
        for j, k in joins.get(ref[i - 1], ()):
            row[j] = min(row[j], above[j - k])
        row[:] = np.minimum.accumulate(row - ramp) + ramp

    i, j, counts = rows, columns, [0, 0, 0]
    while i and j:
        substitution = cost[i - 1, j - 1] + differs[i - 1, j - 1]
        deletion, insertion = cost[i - 1, j] + 1, cost[i, j - 1] + 1
        if substitution < insertion and substitution < deletion:
            best, step, kind = substitution, (i - 1, j - 1), 2 if differs[i - 1, j - 1] else None
        elif deletion < insertion:
            best, step, kind = deletion, (i - 1, j), 1
        else:
            best, step, kind = insertion, (i, j - 1), 0
        merged = ref[i - 1]
        for k in range(2, i + 1):
            merged = ref[i - k] + merged
            if len(merged) > len(hyp[j - 1]):
                break
            if merged == hyp[j - 1] and cost[i - k, j - 1] < best:
                best, step, kind = cost[i - k, j - 1], (i - k, j - 1), None
        merged = hyp[j - 1]
        for k in range(2, j + 1):
            merged = hyp[j - k] + merged
            if len(merged) > len(ref[i - 1]):
                break
            if merged == ref[i - 1] and cost[i - 1, j - k] < best:
                best, step, kind = cost[i - 1, j - k], (i - 1, j - k), None
        if kind is not None:
            counts[kind] += 1
        i, j = step
    return counts[0] + j, counts[1] + i, counts[2]


def word_errors(reference: str, hypothesis: str) -> tuple[int, int, int, int] | None:
    """One recording's insertions, deletions, substitutions and reference words after normalization, or None
    when the leaderboard leaves the recording out: its reference normalizes to nothing."""
    ref = leaderboard_normalize(reference).split()
    if not ref or ref == "ignore time segment in scoring".split():
        return None
    return (*_align(ref, leaderboard_normalize(hypothesis).split()), len(ref))


def pooled(counts: Iterable[tuple[int, int, int, int] | None]) -> dict:
    """Pool recordings as the leaderboard does: all errors over all reference words, rounded to 0.01 points."""
    counts = list(counts)
    scored = [c for c in counts if c is not None]
    ins, dele, sub, words = (sum(c[k] for c in scored) for k in range(4))
    rate = (ins + dele + sub) / words if words else None
    return {
        "percent": None if rate is None else round(100 * rate, 2), "wer": rate, "ins": ins, "del": dele,
        "sub": sub, "reference_words": words, "recordings_scored": len(scored),
        "recordings_excluded": len(counts) - len(scored),
    }


def leaderboard_wer(refs: Iterable[str], hyps: Iterable[str]) -> dict:
    """The leaderboard's pooled WER of raw transcripts against raw references, one pair per recording."""
    return pooled(word_errors(ref, hyp) for ref, hyp in zip(refs, hyps, strict=True))


# ---- Entities -----------------------------------------------------------------------------------------------

_OPENERS, _CLOSERS, _BREAK = "([{<\"'“‘`", ")]}>\"'”’`.,;:!?…", "\n"
_SYMBOLS = {"dash": "-", "hyphen": "-", "minus": "-", "dot": ".", "period": ".", "point": ".", "underscore": "_",
            "slash": "/", "colon": ":", "equals": "=", "plus": "+", "star": "*", "asterisk": "*", "tilde": "~",
            "percent": "%"}
_DIGIT_WORDS = frozenset({"zero", *_NUMBERS.ones, *_NUMBERS.tens})
_COUNTS = frozenset(_NUMBERS.words) - {"o", "oh"}
_SUFFIXED = frozenset({*_NUMBERS.ones_suffixed, *_NUMBERS.tens_suffixed, *_NUMBERS.multipliers_suffixed})
_CASING = ("capital", "uppercase", "lowercase")
_MONTHS = "january february march april may june july august september october november december".split()
_UNITS = dict(pair.split(":") for pair in (
    "mg:milligram g:gram kg:kilogram mcg:microgram ml:milliliter l:liter dl:deciliter mmol:millimole lb:pound "
    "lbs:pound oz:ounce cm:centimeter mm:millimeter km:kilometer min:minute mins:minute hr:hour hrs:hour "
    "sec:second secs:second ms:millisecond kb:kilobyte mb:megabyte gb:gigabyte tb:terabyte").split())
_AMOUNTS = ("currency_amount", "percentage", "measurement")
_IDS = ("reference_id", "product_code", "account_or_record_number")
_DOTTED = ("file_path", "url", "email_address")
# Characters a type lets a writer add, drop or change inside a value without changing it. Any other character,
# written or named, is part of the value. A type without an entry is literal: every character counts.
_GROUPING = {
    **dict.fromkeys(_IDS, "-.,/"),
    **dict.fromkeys(("acronym_or_initialism", "spelled_sequence", "postal_address", "phone_extension"), "-.,"),
    **dict.fromkeys(("domain_term", "person_or_team_name"), "-.,'"),
    **dict.fromkeys(("measurement", "port_number"), "-,"),
    **dict.fromkeys(("plain_number", "currency_amount", "percentage"), ","),
    "phone_number": "-.()", "date": ".,", "time": ":.,",
}


def exact(transcript: str, entity: dict) -> bool:
    """The H0 rule: the canonical value as a whole token, case-sensitive and unnormalized."""
    return term_matches(transcript, entity["canonical"])


def _numerals(words: list[str], kind: str) -> list[str]:
    """Number words as digits. `o` and `oh` are a zero after a digit token unless a lone letter follows, across
    named separators. Currency words fold only into an amount, ordinals only into a date, and no `hundred` or
    `thousand` into a time or a value read digit by digit. Leading zeros and a written `.0` stay as written."""
    literal = {*_NUMBERS.preceding_prefixers}
    literal |= set() if kind == "currency_amount" else {*_NUMBERS.following_prefixers}
    literal |= set() if kind == "date" else _SUFFIXED
    literal |= {*_NUMBERS.multipliers} if kind in ("time", "port_number", "phone_number") else set()

    def beside(index: int, step: int) -> str:
        while 0 <= index < len(words) and words[index] in _SYMBOLS:
            index += step
        return words[index] if 0 <= index < len(words) else ""

    def marked(index: int, word: str) -> str:
        if word in ("o", "oh"):
            before, after = beside(index - 1, -1), beside(index + 1, 1)
            zero = (before.isdigit() or before in _DIGIT_WORDS) and not (len(after) == 1 and after.isalpha())
            return "zero" if zero else "\0o"
        keep = word in literal and words[index - 1:index] != ["per"] or re.fullmatch(r"0\d+|\d+\.0+", word)
        return "\0" + word if keep else word

    return [word.lstrip("\0") for word in _NUMBERS.process_words([marked(i, w) for i, w in enumerate(words)])]


def _words(text: str, kind: str) -> list[str]:
    """Lower-case tokens without wrapping punctuation, split at the type's grouping characters, number words as
    digits, and a break after a token whose sentence mark may end a value: always, except after letters in a
    type that writes abbreviations, and before a unit in an amount."""
    grouping = _GROUPING.get(kind, "")
    split = re.compile(f"[{re.escape(grouping)}]+") if grouping else None
    text = re.sub(r"(?<=\d)(,|\. )(?=\d)", lambda m: m[1].strip(", "), text.lower())
    if kind in ("time", "measurement"):
        text = re.sub(r"(?<=\d)-(?=\d)", " to ", text).replace("/", " per " if kind == "measurement" else "/")
        text = re.sub(r"\b(\d{1,2}):00\b", r"\1", text)
    if kind == "measurement":
        text = re.sub(r"(?<=\d)(?=[a-z])", " ", text)
    if kind == "currency_amount":
        text = re.sub(r"([€£$]\d+\.\d\d) cents\b", r"\1", text)
    if kind == "phone_extension":
        text = re.sub(r"\b(?:extension|ext|x)(?![a-z])\.?(?:\s+number\b)?[\s-]*", " ext ", text)
    if kind in _IDS:
        text = re.sub(r"\bid(?=[a-z]{2})", "id ", text)
    words = []
    for token in text.split():
        token = token.lstrip(_OPENERS)
        core = token.rstrip(_CLOSERS)
        for piece in filter(None, split.split(core) if split else [core]):
            parts = piece.split("-")
            spoken = all(p in _NUMBERS.words for p in parts) or any(p in _SYMBOLS or p == "double" for p in parts)
            words += filter(None, parts) if spoken and len(parts) > 1 else [piece]
        if core and set(token[len(core):]) & {".", "!", "?"} and (
                "." not in grouping or not core[-1].isalpha() or core in _COUNTS):
            words.append(_BREAK)
    words = [word for word, after in zip(words, [*words[1:], ""], strict=False)
             if not (word in _CASING and len(after) == 1)
             and not (word == _BREAK and kind in _AMOUNTS and not after[:1].isdigit() and after not in _COUNTS)]
    words = _numerals(words, kind)
    if kind == "currency_amount":
        joined = re.sub(r"([€£$]\d+) (?:and )?¢(\d{1,2})\b", lambda m: f"{m[1]}.{int(m[2]):02d}", " ".join(words))
        words = re.sub(r"(?<![^ ])(\d[\d.]*) ([€£$])(?![^ ])", r"\2\1", joined).split(" ")
    return words


@functools.lru_cache(maxsize=4096)
def _atoms(text: str, kind: str) -> tuple[str, ...]:
    """The value-bearing pieces of a transcript or of a gold form: each written token or group, each named
    symbol as its character unless the type treats it as grouping, and the breaks."""
    grouping = _GROUPING.get(kind, "")
    words, atoms, dotted = _words(text, kind), [], False
    for index, word in enumerate(words):
        named = "@" if word == "at" and kind == "email_address" else _SYMBOLS.get(word)
        if word == _BREAK and dotted:
            continue
        dotted = named == "." and not grouping
        if named and (dotted or grouping) and atoms and atoms[-1] == _BREAK:
            atoms.pop()
        if named and index and words[index - 1] == "double":
            atoms[-1] = named * 2
        elif named and named not in grouping:
            atoms.append(named)
        elif named is None:
            if kind == "date":
                word = re.sub(r"^(\d+)(st|nd|rd|th)$", r"\1", word)
            if kind == "measurement" and word.isalpha():
                word = _UNITS.get(word, re.sub(r"(lit|met)re", r"\1er", word))
                word = word[:-1] if len(word) > 3 and word.endswith("s") else word
            if not grouping and re.fullmatch(r"[a-z]([-.][a-z])+\.?", word):
                word = re.sub(r"[-.]", "", word)
            atoms.append(word)
    return tuple(atoms)


def _bounded(beside: str, edge: str, char: str, tight: bool) -> bool:
    """Whether the atom beside a match leaves it whole: no further digit after a digit, no further spelled
    letter after a spelled letter, no further dash before a dash. A `tight` value also refuses any lone digit
    or letter beside it. The words `a` and `I` are no spelled letters."""
    number = beside.replace(".", "").isdigit()
    letter = len(beside) == 1 and beside.isalpha() and beside not in "ai"
    if number and char.isdigit() or letter and len(edge) == 1 and edge.isalpha() or char == "-" == beside[-1:]:
        return False
    return not (tight and len(beside) == 1 and (number or letter))


def _occurs(atoms: Sequence[str], key: str, tight: bool, mark: str) -> bool:
    """Whether a run of whole atoms spells `key` and is not part of a longer value. A break reads as `mark`."""
    pieces = [mark if atom == _BREAK else atom for atom in atoms]
    stream, starts, ends, position = "".join(pieces), {}, {}, 0
    for index, piece in enumerate(pieces):
        if piece:
            starts[position] = index
            position += len(piece)
            ends[position] = index
    at = stream.find(key)
    while at >= 0:
        first, last = starts.get(at), ends.get(at + len(key))
        if first is not None and last is not None:
            before = next((atom for atom in reversed(atoms[:first]) if atom != _BREAK), "")
            after = next((atom for atom in atoms[last + 1:] if atom != _BREAK), "")
            if _bounded(before, atoms[first], key[0], tight) and _bounded(after, atoms[last], key[-1], tight):
                return True
        at = stream.find(key, at + 1)
    return False


def _keys(entity: dict) -> set[str]:
    """What to look for: the canonical value and its spoken form as the reader spells them, and a date's
    unambiguous numeric forms."""
    kind = entity["type"]
    keys = {"".join(a for a in _atoms(entity[form], kind) if a != _BREAK) for form in ("canonical", "acoustic")}
    date = re.fullmatch(r"([a-z]+) (\d{1,2}), (\d{4})", entity["canonical"].lower()) if kind == "date" else None
    if date and date[1] in _MONTHS:
        month, day, year = _MONTHS.index(date[1]) + 1, int(date[2]), date[3]
        keys |= {f"{year}-{month:02d}-{day:02d}", f"{month:02d}/{day:02d}/{year}", f"{month}/{day}/{year}"}
    return keys - {""}


def recovered(transcript: str, entity: dict) -> bool:
    """Whether the transcript spells the entity's canonical value or its spoken form, read the same way.

    Both sides pass one reader: named symbols, number words and spelled letters become characters, and only the
    grouping the type allows is ignored. The gold forms say what to look for and never fill a gap. In a literal
    type a sentence mark is a dot when the value holds dots or is a path, a URL or an address, and nothing
    otherwise; in every other type no value crosses it.
    """
    kind = entity["type"]
    literal = kind not in _GROUPING
    atoms = _atoms(transcript, kind)
    return any(
        _occurs(atoms, key, literal or kind in _IDS,
                _BREAK if not literal else "." if "." in key or kind in _DOTTED else "")
        for key in _keys(entity)
    )


def score_rows(rows: Sequence[dict], texts: Sequence[str]) -> dict:
    """Both WERs, both entity counts and the recordings with every entity found: overall, by domain and by
    part, and the entity counts by type. One transcript per manifest row, in manifest order."""
    records = [
        {"domain": row["split"], "part": row["part"],
         "leaderboard": word_errors(row["acoustic"], text), "canonical": word_errors(row["reference"], text),
         "entities": [(e["type"], exact(text, e), recovered(text, e)) for e in row["entities"]]}
        for row, text in zip(rows, texts, strict=True)
    ]

    def tally(entities: list[tuple]) -> dict:
        return {"entities": len(entities), "exact": sum(e[1] for e in entities),
                "recovered": sum(e[2] for e in entities)}

    def block(members: list[dict]) -> dict:
        return {
            "rows": len(members),
            "wer": {name: pooled(r[name] for r in members) for name in ("leaderboard", "canonical")},
            **tally([e for r in members for e in r["entities"]]),
            "complete_recordings": {"exact": sum(all(e[1] for e in r["entities"]) for r in members),
                                    "recovered": sum(all(e[2] for e in r["entities"]) for r in members)},
        }

    def grouped(items: Iterable, key, summary) -> dict:
        groups = {}
        for item in items:
            groups.setdefault(key(item), []).append(item)
        return {name: summary(members) for name, members in sorted(groups.items())}

    return {
        "overall": block(records),
        "by_domain": grouped(records, lambda r: r["domain"], block),
        "by_part": grouped(records, lambda r: r["part"], block),
        "by_entity_type": grouped((e for r in records for e in r["entities"]), lambda e: e[0], tally),
    }


def read_hypotheses(path: Path, field: str, rows: Sequence[dict]) -> list[str]:
    """Each manifest row's `field` from a JSONL of rows keyed by `id` (or a published run's `audio_id`), in
    manifest order. A row without a key, such as a native run's metadata row, is skipped."""
    outputs = [row for row in read_jsonl(path) if "id" in row or "audio_id" in row]
    texts = {(row["id"] if "id" in row else row["audio_id"]): row.get(field) for row in outputs}
    ids = [row["id"] for row in rows]
    if len(texts) != len(outputs) or len(set(ids)) != len(ids) or texts.keys() != set(ids):
        raise ValueError(f"{path.name}: {len(outputs)} rows are not one per each of {len(ids)} manifest recordings")
    if any(row.get("error") is not None for row in outputs) or not all(isinstance(t, str) for t in texts.values()):
        raise ValueError(f"{path.name}: every row needs a string {field} and no error")
    return [texts[row_id] for row_id in ids]


# ---- Published runs -----------------------------------------------------------------------------------------


def snapshot() -> dict:
    """The pinned external snapshot: every run folder, and the runs graded with Granite's judge configuration."""
    board = json.loads(SNAPSHOT.read_bytes())
    verify(board["summary_sha256"])
    return board


def fetch(pin: bool) -> None:
    """Copy each run's transcripts and verdicts that are not here yet, then check every file's digest.

    `pin` records the digests instead, once: vcb_runs.json is never rewritten.
    """
    from huggingface_hub import HfApi

    files = [(STEM.format(run=run) + "." + kind, RUNS / f"{run}.{kind}")
             for run in sorted(snapshot()["summary_sha256"]) for kind in KINDS]
    missing = [pair for pair in files if not pair[1].exists()]
    RUNS.mkdir(parents=True, exist_ok=True)
    if missing:
        HfApi(token=False).download_bucket_files(BUCKET, missing, token=False, raise_on_missing_files=True)
    digests = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for _, path in files}
    if pin:
        with PINS.open("x") as handle:
            json.dump(digests, handle, indent=1, sort_keys=True)
            handle.write("\n")
    elif changed := sorted(name for name, digest in json.loads(PINS.read_bytes()).items() if digests[name] != digest):
        raise ValueError(f"{len(changed)} run files differ from vcb_runs.json, first {changed[0]}")
    print(len(files), "run files;", len(missing), "downloaded")


def _pinned(folder: Path, name: str, digest: str) -> bytes:
    data = (folder / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"{name} differs from its pin")
    return data


def read_run(run: str, pins: dict[str, str]) -> tuple[dict[str, str], dict[str, list[bool]], dict]:
    """A published run: raw transcript and the judge's verdicts in entity order per recording, and the report's
    aggregate header. Both files must match their pins."""
    lines = _pinned(RUNS, f"{run}.jsonl", pins[f"{run}.jsonl"]).decode().splitlines()
    report = json.loads(_pinned(RUNS, f"{run}.ctem.json", pins[f"{run}.ctem.json"]))
    transcripts = {row["audio_id"]: row["pred_text"] for row in map(json.loads, lines)}
    verdicts = {r["datapoint_id"]: [m["present"] for m in r["entity_matches"]] for r in report.pop("entity_scores")}
    return transcripts, verdicts, report


def parity(summaries: Path) -> dict:
    """Reproduce every published run's WER from its transcripts over all 300 recordings."""
    board, pins = snapshot(), json.loads(PINS.read_bytes())
    rows = [row for path in PARTS.values() for row in read_jsonl(path)]
    table = {}
    for run, digest in sorted(board["summary_sha256"].items()):
        published = json.loads(_pinned(summaries, f"{run}.json", digest))["wer"]
        transcripts, _, _ = read_run(run, pins)
        if transcripts.keys() != {row["id"] for row in rows}:
            raise ValueError(f"{run}: not the 300 recordings")
        texts = [transcripts[row["id"]] for row in rows]
        ours = leaderboard_wer((row["acoustic"] for row in rows), texts)
        table[run] = {
            "published": published["percent"], "reproduced": ours["percent"],
            "difference": round(ours["percent"] - published["percent"], 2),
            "same_error_counts": all(ours[k] == published[k] for k in ("ins", "del", "sub")),
            "canonical": leaderboard_wer((row["reference"] for row in rows), texts)["percent"],
        }
    return {
        "scope": "Published transcripts rescored locally against `acoustic`. `canonical` is no leaderboard number.",
        "runs": len(table), "max_abs_difference": max(abs(row["difference"]) for row in table.values()),
        "runs_with_same_error_counts": sum(row["same_error_counts"] for row in table.values()), "table": table,
    }


def _confusion(cells: Counter, credit: bool) -> dict:
    """Counts over (judged, recovered, exact) decisions; `credit` adds how the exact match relates to the judge."""

    def count(test) -> int:
        return sum(n for cell, n in cells.items() if test(*cell))

    result = {
        "decisions": cells.total(), "judged": count(lambda j, r, e: j), "recovered": count(lambda j, r, e: r),
        "agreement": count(lambda j, r, e: j == r) / cells.total(),
        "false_accepts": count(lambda j, r, e: r and not j), "false_rejects": count(lambda j, r, e: j and not r),
    }
    if credit:
        result |= {"exact": count(lambda j, r, e: e), "exact_judged_correct": count(lambda j, r, e: e and j),
                   "judged_without_exact": count(lambda j, r, e: j and not e)}
    return result


def calibrate() -> dict:
    """Compare `recovered` with the published verdicts of every run graded like Granite, on each part.

    `sealed` rows only feed counts. How `exact` relates to the judge, the size of the credit for spoken forms,
    is reported on `dev` alone.
    """
    board, pins = snapshot(), json.loads(PINS.read_bytes())
    parts = {name: read_jsonl(path) for name, path in PARTS.items()}
    cells, runs = {name: {} for name in parts}, {}
    for run, entry in sorted(board["matched"].items()):
        transcripts, verdicts, report = read_run(run, pins)
        if (report["verifier"]["config_digest"] != board["judge"]["config_digest"]
                or report["correct_entities"] != entry["correct"]):
            raise ValueError(f"{run}: not the snapshot's verdicts")
        runs[run] = {}
        for name, rows in parts.items():
            totals = Counter()
            for row in rows:
                text = transcripts[row["id"]]
                for entity, judged in zip(row["entities"], verdicts[row["id"]], strict=True):
                    cell = (judged, recovered(text, entity), exact(text, entity))
                    cells[name].setdefault(entity["type"], Counter())[cell] += 1
                    totals.update({"judged": cell[0], "recovered": cell[1]})
            runs[run][name] = dict(totals)
    result = {
        "scope": "A deterministic matcher against published judge verdicts. Counts only, no official score.",
        "judge": board["judge"], "runs": len(runs),
    }
    for name in parts:
        drift = [counts[name]["recovered"] - counts[name]["judged"] for counts in runs.values()]
        result[name] = {
            "all": _confusion(sum(cells[name].values(), Counter()), name == "dev"),
            "by_entity_type": {kind: _confusion(c, name == "dev") for kind, c in sorted(cells[name].items())},
            "recovered_minus_judged_per_run": {"mean": sum(drift) / len(drift), "min": min(drift),
                                               "max": max(drift)},
        }
    return result | {"by_run": runs}


def _show_calibration(result: dict) -> None:
    for name in PARTS:
        print(f"{name}: type, decisions, judged, agreement %, false accepts, false rejects"
              + (", exact, exact judged correct, judged without exact" if name == "dev" else ""))
        for kind, row in {"all": result[name]["all"], **result[name]["by_entity_type"]}.items():
            credit = [row[key] for key in ("exact", "exact_judged_correct", "judged_without_exact") if key in row]
            print(f"  {kind:26} {row['decisions']:6} {row['judged']:6} {100 * row['agreement']:6.2f} "
                  f"{row['false_accepts']:4} {row['false_rejects']:5}", *(f"{n:6}" for n in credit))
        print(f"  recovered minus judged per run: {result[name]['recovered_minus_judged_per_run']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("fetch").add_argument("--pin", action="store_true", help="record the digests, once")
    for name in ("parity", "calibrate", "score"):
        commands.add_parser(name).add_argument("--output", type=Path, required=True)
    commands.choices["parity"].add_argument("--summaries", type=Path, default=SUMMARIES,
                                           help="folder of the pinned published summaries")
    commands.choices["score"].add_argument("--manifest", type=Path, nargs="+", required=True)
    commands.choices["score"].add_argument("--hyp", type=Path, required=True,
                                          help="JSONL keyed by `id`; rows without it are skipped")
    commands.choices["score"].add_argument("--field", required=True, help="e.g. raw_transcript or final_text")
    args = parser.parse_args()
    if args.command == "fetch":
        return fetch(args.pin)
    if args.command == "parity":
        result = parity(args.summaries)
        print(result["runs"], "runs; largest WER difference", result["max_abs_difference"], "points;",
              result["runs_with_same_error_counts"], "with the published error counts;",
              "Granite", result["table"][GRANITE])
    elif args.command == "calibrate":
        result = calibrate()
        _show_calibration(result)
    else:
        rows = [row for path in args.manifest for row in read_jsonl(path)]
        digests = [hashlib.sha256(path.read_bytes()).hexdigest() for path in (*args.manifest, args.hyp)]
        result = {
            "scope": "`wer.leaderboard` scores against `acoustic` as the leaderboard does; `wer.canonical` and "
                     "both entity counts are local measures, and `recovered` only estimates the judge.",
            "field": args.field, "manifest_sha256": digests[:-1], "hyp_sha256": digests[-1],
            **score_rows(rows, read_hypotheses(args.hyp, args.field, rows)),
        }
        overall = result["overall"]
        print(f"{overall['rows']} recordings; WER {overall['wer']['leaderboard']['percent']}% against acoustic,",
              f"{overall['wer']['canonical']['percent']}% against canonical; entities exact {overall['exact']},",
              f"recovered {overall['recovered']} of {overall['entities']}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x") as handle:
        json.dump(result, handle, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    main()
