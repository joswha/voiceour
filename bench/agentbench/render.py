"""Render dictated structure as the written value software expects: arm R of research/prereg/agentbench-w5.md.

    uv --no-config run --project bench python bench/agentbench/render.py eval --manifest PATH [--hyp PATH --field F]
    uv --no-config run --project bench python bench/agentbench/render.py safety

`render` is pure, deterministic and stdlib-only: one pass over the words, no model, no file and no table of
benchmark values. It is a grammar of how people dictate values: spoken symbols (`double dash dry dash run`),
letters and digits said one by one (`S K U dash four eight`), casing commands (`all caps`, `camel case`),
addresses of every kind, numbers with their units, and a correction of the form just said (`, capital A P I`).
Every rewrite needs a structural cue, because dot, dash, at, point, slash, colon, capital, one, to and for are
ordinary English; each rule's docstring states its cue. Text without one comes back unchanged, marks and
whitespace included, and every scan is bounded (`REACH`), so the pass is linear. A few forms follow the
VoiceCodeBench canonical layer rather than general usage: `port` and `area code` are dropped, `extension` becomes
`ext`, and metric units, time zones and states are abbreviated.

`eval` prints aggregates for a manifest: pooled U-WER, word errors and exact entity matches before and after
rendering, with the entities lost, by entity type and for the two speaker thirds of dev (`a` to design on, `b` to
check), and the p95 time of one `render`. Without `--hyp` it renders the `acoustic` script, the ceiling; with it,
that run's transcripts. `--show N` prints the N worst rows and refuses a manifest that holds any row outside
`dev`. `safety` renders the general-speech transcripts, the non-speech controls and both control sets, and exits 1
when a row's normalized word edit distance or a split's U-WER rises, a blank transcript gains text, a confusable
renders to a forbidden form or p95 passes 1 ms.
"""

import argparse
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parents[2]
SPEECH = REPO_ROOT / "benchmarks/data/asr-screen-20261212/speech.manifest.jsonl"
SPEECH_HYP = REPO_ROOT / ".build/asr-screen-20261212/results/granite-470m-prod.speech.jsonl"
CONTROLS = ("controls.jsonl", "contrasts.jsonl")

ONES = {word: n for n, word in enumerate("zero one two three four five six seven eight nine".split())}
TEENS = {
    word: n + 10
    for n, word in enumerate("ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())
}
TENS = {word: 10 * n + 20 for n, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
REPEATS = {"double": 2, "triple": 3}
LARGE = frozenset("million billion trillion".split())
NUMBERS = frozenset({*ONES, *TEENS, *TENS, *LARGE, "hundred", "thousand", "oh"})
SMALL = frozenset({*ONES, *TEENS, *TENS})
# A number before one of these is an ordinal (`twenty second`), never rendered.
ORDINALS = frozenset(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
    "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth thirtieth fortieth fiftieth sixtieth "
    "seventieth eightieth ninetieth hundredth thousandth millionth".split()
)

RUN = {"dash": "-", "hyphen": "-", "dot": ".", "slash": "/", "underscore": "_", "colon": ":", "tilde": "~"}
RUN |= {"star": "*", "asterisk": "*", "backslash": "\\"}
MAILBOX = {"dot": ".", "plus": "+", "dash": "-", "hyphen": "-", "underscore": "_"}
STYLES: dict[str, Callable[[list[str]], str]] = {
    "camel": lambda words: words[0].lower() + "".join(w[:1].upper() + w[1:] for w in words[1:]),
    "pascal": lambda words: "".join(w[:1].upper() + w[1:] for w in words),
    "snake": lambda words: "_".join(words).lower(),
    "kebab": lambda words: "-".join(words).lower(),
}
UPPER = {("all", "caps"), ("all", "capitals"), ("upper", "case")}
# What a spoken note about the form just said may be, after a comma: `, all lowercase`, `, one word`.
NOTES = {("lowercase",), ("uppercase",), ("caps",), ("capitals",), ("lower", "case"), ("upper", "case")}
NOTES |= {("one", "word"), ("no", "spaces"), ("no", "space")}
SIDES = frozenset("end start beginning front".split())
REACH = 64  # tokens or parts one scan may cover, so that a rule that fails costs a constant
COMPOUND = {*RUN, "double", "forward", "all", "caps", "capitals"}  # `double-dash`, `all-caps`
# Closed word classes, not terms. STOP never joins a structure outside a `--` flag; FUNC joins only where prose
# cannot put it (`_joins`).
STOP = frozenset(
    "a an the this that these those each every any some another em en and or but nor "
    "i we you they he she it me us them him her my your our their its his".split()
)
FUNC = frozenset(
    "to of in on at by for with from into onto as if is are was were be been am do does did has have had "
    "will would shall should can could may might must not no so than then there here now just also too very "
    "please when where which who what why how while because about after before between through over under "
    "up down out off again only still yet instead once first".split()
)
FUNCTION = STOP | FUNC
# What a lone `dot` may put after a name: file extensions and top-level domains that are not everyday words.
EXTENSIONS = frozenset(
    "py js ts tsx jsx json yaml yml toml md txt csv tsv pdf html css xml sql sh rb rs kt cpp hpp php cfg conf ini "
    "env png jpg jpeg gif svg zip gz tar xlsx xls docx pptx com org net io dev edu gov".split()
)
TLDS = frozenset("com org net edu gov io dev ai co app info biz me us uk ca de fr au tech cloud".split())
ROOTS = frozenset("etc var usr opt tmp proc mnt srv".split())  # after a slash these open an absolute path
CALL_CUES = frozenset("call dial phone line reach desk extension voicemail number".split())

PREFIXES = {"milli": "m", "centi": "c", "deci": "d", "kilo": "k", "nano": "n", "mega": "M", "giga": "G"}
BASES = {"gram": "g", "liter": "L", "litre": "L", "meter": "m", "metre": "m", "mole": "mol", "second": "s"}
BASES |= {"byte": "B", "hertz": "Hz", "watt": "W"}
METRIC = re.compile(f"({'|'.join(PREFIXES)})?({'|'.join(BASES)})s?")
WEIGHTS = {"pounds": "lb", "ounces": "oz"}  # only after a decimal: `forty two pounds` may be money
ZONES = {"eastern": "ET", "central": "CT", "mountain": "MT", "pacific": "PT"}
MONTHS = frozenset("January February March April May June July August September October November December".split())
STREETS = frozenset(
    "street avenue boulevard drive road lane way court place loop circle parkway terrace trail highway square "
    "plaza alley row walk pike crescent".split()
)
STATES = dict(
    pair.rsplit(" ", 1)
    for pair in (
        "alabama AL,alaska AK,arizona AZ,arkansas AR,california CA,colorado CO,connecticut CT,delaware DE,"
        "florida FL,georgia GA,hawaii HI,idaho ID,illinois IL,indiana IN,iowa IA,kansas KS,kentucky KY,"
        "louisiana LA,maine ME,maryland MD,massachusetts MA,michigan MI,minnesota MN,mississippi MS,missouri MO,"
        "montana MT,nebraska NE,nevada NV,new hampshire NH,new jersey NJ,new mexico NM,new york NY,"
        "north carolina NC,north dakota ND,ohio OH,oklahoma OK,oregon OR,pennsylvania PA,rhode island RI,"
        "south carolina SC,south dakota SD,tennessee TN,texas TX,utah UT,vermont VT,virginia VA,washington WA,"
        "west virginia WV,wisconsin WI,wyoming WY,district of columbia DC"
    ).split(",")
)
STATE_HEADS = frozenset(name.split()[0] for name in STATES)

PIECE = re.compile(r"(\S+)(\s*)")
MARKS = re.compile(r"""(["'“‘(\[{<]*)(.*?)(["'”’)\]}>.,;:!?…]*)""")
STYLE = re.compile(r"(camel|pascal|snake|kebab|upper)[-_]?(case)", re.IGNORECASE)
OPERAND = re.compile(r"[\w./~-]*[^\W_][\w./~-]*")
NUMERAL = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
CLOCK = re.compile(r"(\d{1,2})(?:[.:]?(\d{2}))?")
MERIDIEM = re.compile(r"([ap])\.?m\.?", re.IGNORECASE)
DAY = re.compile(r"\d{1,2}")
DAY_YEAR = re.compile(r"(\d{1,2})-((?:19|20)\d{2})")
YEAR = re.compile(r"(?:19|20)\d{2}")
ZIP = re.compile(r"\d{5}(?:-\d{4})?")
HOST = re.compile(r"[\w-]+(?:\.[\w-]+)*\.([A-Za-z]+)")
LABEL = re.compile(r"[A-Za-z0-9]+")
SLUG = re.compile(r"(?<=/)[a-z]+-\d+(?=/|$)")
MONEY = re.compile(r"\$\d{1,3}(?:,\d{3})+(?:\.\d+)?")
MONEY_PERCENT = re.compile(r"\$\d+(?:\.\d+)?%")
RELEASE = re.compile(r"V\d+(?:\.\d+)+")
DIALED = re.compile(r"\d[\d-]*\d")
GROUPED = re.compile(r"\d{3}-\d{3}-\d{4}")
X_LINE = re.compile(r"x(\d{3,5})")
SPELT = re.compile(r"[A-Za-z](?:-[A-Za-z])+")
TAG = re.compile(r"[a-z]{2,}\d+")
CODED = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)+")
SCHEME = re.compile(r"(https?)([:/]*)", re.IGNORECASE)
JUNK = re.compile(r"(?:colon|slash|ash|[:/])+", re.IGNORECASE)
LETTERED = re.compile(r"(?<=\b[a-z])-(?=[a-z]\b)")


class Token(NamedTuple):
    lead: str  # opening marks
    core: str
    trail: str  # closing marks
    gap: str  # whatever separated it from the next token in the input
    key: str  # lowercase core where it can be a spoken keyword: empty when capitalised like a name
    first: bool  # opens a sentence


class Atom(NamedTuple):
    text: str
    kind: str  # `code` for letters said one by one, `num` for digits, `word`
    next: int


class Part(NamedTuple):
    text: str
    kind: str  # an atom's kind, or `sym` for a run of spoken symbols
    start: int


class Number(NamedTuple):
    text: str
    next: int
    shape: str  # `written`, `digits` said one by one, `cardinal`, `pair` (`one thirty five`), `one` or `decimal`


Hit = tuple[str, int] | None


def _lex(text: str) -> list[Token]:
    tokens: list[Token] = []
    first = True
    for word, gap in PIECE.findall(text):
        lead, core, trail = MARKS.fullmatch(word).groups()
        if trail[:1] == "." and core.lower() in ("a.m", "p.m"):
            core, trail = core + ".", trail[1:]
        style = STYLE.fullmatch(core)
        if style:
            pieces, joint = list(style.groups()), core[style.end(1) : style.start(2)]
        elif "-" in core and all(piece.lower() in COMPOUND for piece in core.split("-")):
            pieces, joint = core.split("-"), "-"
        else:
            pieces, joint = [core], ""
        for n, piece in enumerate(pieces):
            last = n == len(pieces) - 1
            spoken = style or piece.islower() or (first and n == 0 and piece.istitle())
            key = piece.lower() if spoken else ""
            tokens.append(Token("" if n else lead, piece, trail if last else "", gap if last else joint, key, first))
        first = any(mark in ".!?…" for mark in trail)
    return tokens


def _glued(tokens: list[Token], j: int) -> bool:
    """Token j follows token j-1 with no mark between them."""
    return 0 < j < len(tokens) and not tokens[j - 1].trail and not tokens[j].lead


def _next(tokens: list[Token], j: int) -> str:
    return tokens[j].key if _glued(tokens, j) else ""


def _word(tokens: list[Token], j: int) -> str:
    """Token j in lower case whatever its capitals, where it continues token j-1."""
    return tokens[j].core.lower() if _glued(tokens, j) else ""


def _digit_words(tokens: list[Token], i: int, coded: bool = False) -> tuple[str, int]:
    """Digits said one at a time from token i: (digits, next index).

    `oh` is zero after a digit, or anywhere inside a structure (`coded`); `double` and `triple` repeat the digit
    after them.
    """
    out, j = "", i
    while j < len(tokens) and j - i < REACH and (j == i or _glued(tokens, j)):
        key, after = tokens[j].key, _next(tokens, j + 1)
        if key in ONES:
            out, j = out + str(ONES[key]), j + 1
        elif key == "oh" and (out or coded):
            out, j = out + "0", j + 1
        elif key in REPEATS and after in ONES and (out or coded):
            out, j = out + REPEATS[key] * str(ONES[after]), j + 2
        else:
            break
    return out, j


def _small(tokens: list[Token], j: int) -> tuple[int, int] | None:
    """A number below one hundred said in words at token j: (value, next index)."""
    key = tokens[j].key
    tens, _, unit = key.partition("-")
    if tens in TENS and ONES.get(unit):
        return TENS[tens] + ONES[unit], j + 1
    if key in TENS:
        unit = _next(tokens, j + 1)
        return (TENS[key] + ONES[unit], j + 2) if ONES.get(unit) else (TENS[key], j + 1)
    if key in TEENS:
        return TEENS[key], j + 1
    return (ONES[key], j + 1) if key in ONES else None


def _hundreds(tokens: list[Token], j: int) -> tuple[int, int] | None:
    """`[n hundred] [and] [n]` in words at token j: (value, next index)."""
    head = _small(tokens, j)
    if not head or _next(tokens, head[1]) != "hundred":
        return head
    value, k = head[0] * 100, head[1] + 1
    k += _next(tokens, k) == "and" and _next(tokens, k + 1) in SMALL
    tail = _small(tokens, k) if _glued(tokens, k) else None
    return (value + tail[0], tail[1]) if tail else (value, head[1] + 1)


def _cardinal(tokens: list[Token], i: int) -> Number | None:
    """A number in words at token i, without its decimals.

    Scales add up (`two thousand sixty five`); two-digit groups said in a row are read off like a year (`twenty
    twenty six`); a digit before such a group (`one thirty five`) is a `pair`, which is also how a time is said.
    """
    head = _hundreds(tokens, i)
    if not head:
        return None
    value, j = head
    if _next(tokens, j) == "thousand":
        k = j + 1 + (_next(tokens, j + 1) == "and" and _next(tokens, j + 2) in SMALL)
        tail = _hundreds(tokens, k) if _glued(tokens, k) else None
        value, j = (value * 1000 + tail[0], tail[1]) if tail else (value * 1000, j + 1)
        return Number(str(value), j, "cardinal")
    if value >= 100:
        return Number(str(value), j, "cardinal")
    after = _next(tokens, j)
    if after == "oh" and _next(tokens, j + 1) in ONES and value >= 10:
        return Number(f"{value}0{ONES[tokens[j + 1].key]}", j + 2, "cardinal")
    group = _small(tokens, j) if after in TEENS or after in TENS else None
    if group:
        return Number(f"{value}{group[0]}", group[1], "cardinal" if value >= 10 else "pair")
    return Number(str(value), j, "cardinal" if value >= 10 else "one")


def _number(tokens: list[Token], i: int) -> Number | None:
    """A number at token i, written or said, with the digits said after each `point` (`three point one point
    nine` is a version). Millions are left to prose."""
    core = tokens[i].core
    if NUMERAL.fullmatch(core):
        number = Number(core.replace(",", ""), i + 1, "written")
    else:
        digits, j = _digit_words(tokens, i)
        scaled = _next(tokens, j) in ("hundred", "thousand")
        number = Number(digits, j, "digits") if j - i > 1 and not scaled else _cardinal(tokens, i)
    while number and _next(tokens, number.next) == "point" and _glued(tokens, number.next + 1):
        decimals, j = _digit_words(tokens, number.next + 1, coded=True)
        if not decimals or (number.shape == "written" and "." in number.text):
            break
        number = Number(f"{number.text}.{decimals}", j, "decimal")
    return number if number and _next(tokens, number.next) not in LARGE else None


def _outside(tokens: list[Token], i: int, j: int, items: list[str], small: set[int]) -> int:
    """How many of the `items` spelled from token i up to token j are one value outside a structure, where prose
    is near; `small` holds the letters that came in lower case.

    Lower-case letters need company: three letters, or two before a spoken symbol, and no `a` or `i` in front.
    Digits take letters only to open a structure or when more digits follow them, and never `A` or `I` (`one I
    like`, `all three G`). One digit after the letters joins a single letter other than `A`, or closes the phrase
    (`P zero`, `B A Y three.`, but `the U S two years ago`). A lone letter is not `I`, nor an article opening a
    sentence, and `I I I` is a stammer.
    """
    at = [n for n, item in enumerate(items) if item.isalpha()]
    keep = len(items)
    symbol, closes = _next(tokens, j) in RUN, j == len(tokens) or bool(tokens[j - 1].trail)
    if at and at[0] in small and items[at[0]] in "AI":
        return at[0]
    lower = [n for n in at if n in small]
    if lower and not (len(at) > 2 or (len(at) == 2 and symbol)):
        keep, at, symbol, closes = lower[0], [n for n in at if n < lower[0]], False, False
    if not at:
        return keep
    if at[0] > 0 and (items[at[0]] in "AI" or not (symbol or any(item.isdigit() for item in items[at[0] + 1 :]))):
        return at[0]
    if keep - 1 - at[-1] == 1 and (len(at) > 1 or items[at[0]] == "A") and not closes:
        keep -= 1
    single = len(at) == 1 and at[0] == 0 and (keep == 1 or items[1].isdigit())
    if single and (items[0] == "I" or (tokens[i].first and (keep == 1 or items[0] == "A"))):
        return 0
    return 0 if len(at) > 1 and {items[n] for n in at} == {"I"} else keep


def _code(tokens: list[Token], i: int, coded: bool) -> Atom | None:
    """Letters and digits said one by one from token i, as one value: `S K U`, `seven K X`, `F Y two seven`.

    A letter is a token of one letter, or any letter after `capital`, and is written as a capital. A trailing `I`
    or `a` before a word is the pronoun or the article after a digit, and outside a structure also after one
    letter or in lower case (`plan B I think`). Inside a structure (`coded`) the rest joins; outside, `_outside`
    says how much does.
    """
    items: list[str] = []
    ends: list[int] = []
    small: set[int] = set()
    j = i
    while j < len(tokens) and j - i < REACH and (j == i or _glued(tokens, j)):
        core, key = tokens[j].core, tokens[j].key
        named = _word(tokens, j + 1) if key == "capital" else ""
        if len(named) == 1 and named.isalpha():
            item, j = named.upper(), j + 1
        elif len(core) == 1 and core.isalpha():
            item = core.upper()
            if (_next(tokens, j + 1), _next(tokens, j + 2)) == ("as", "in") and _word(tokens, j + 3)[
                :1
            ] == item.lower():
                j += 3  # `K as in kilo`
            elif core.islower():
                small.add(len(items))
        elif key in ONES:
            item = str(ONES[key])
        elif key == "oh" and (coded or items and items[-1].isdigit()):
            item = "0"
        elif core.isdigit() and (coded or any(item.isalpha() for item in items)):
            item = core
        else:
            break
        j += 1
        items.append(item)
        ends.append(j)
    if not items:
        return None
    keep, after = len(items), _next(tokens, j)
    last = keep - 1
    prose = len(after) > 1 and after not in (*RUN, *ONES, "at", "plus", "capital")
    if keep and prose and (items[last] == "I" or (items[last] == "A" and last in small)):
        if (last and items[last - 1].isdigit()) or (not coded and (last in small or keep == 2)):
            keep, j = last, ends[last - 1] if last else i
    if coded and keep == 1 and 0 in small and items[0] in "AI":
        return None
    if not coded:
        keep = _outside(tokens, i, j, items[:keep], small)
    if not keep:
        return None
    lettered = any(item.isalpha() for item in items[:keep])
    return Atom("".join(items[:keep]), "code" if lettered else "num", ends[keep - 1])


def _atom(tokens: list[Token], j: int, coded: bool) -> Atom | None:
    """One operand of a structure at token j: spelled letters and digits, a number in words, or a plain word.
    `capital` raises the initial of the word after it, which may be named first (`capital V views`)."""
    core, key = tokens[j].core, tokens[j].key
    if key == "capital" and _glued(tokens, j + 1):
        named = len(tokens[j + 1].core) == 1 and _word(tokens, j + 2)[:1] == tokens[j + 1].core.lower()
        word = tokens[j + 1 + named].core
        if len(word) > 1 and word.isalpha():
            return Atom(word[0].upper() + word[1:], "word", j + 2 + named)
    if key in TEENS or key in TENS or (key in ONES and _next(tokens, j + 1) in ("hundred", "thousand")):
        number = _cardinal(tokens, j)
        return Atom(number.text, "num", number.next)
    code = _code(tokens, j, coded)
    if code:
        return code
    if tokens[j].key == "v" and _next(tokens, j + 1) in ONES:
        digits, k = _digit_words(tokens, j + 1)
        return Atom("v" + digits, "word", k)
    if OPERAND.fullmatch(core):
        return Atom(core, "num" if core.isdigit() else "word", j + 1)
    return None


def _symbols(tokens: list[Token], i: int) -> tuple[str, int]:
    """Symbols spoken back to back from token i: (text, next index). `double dash` is always a run of its own."""
    out, j = "", i
    while j < len(tokens) and j - i < REACH and (j == i or _glued(tokens, j)):
        key, after = tokens[j].key, _next(tokens, j + 1)
        if key == "double" and after in ("dash", "hyphen"):
            return ("--", j + 2) if not out else (out, j)
        if key == "double" and after == "underscore":
            out, j = out + "__", j + 2
        elif key == "forward" and after == "slash":
            out, j = out + "/", j + 2
        elif key in RUN:
            out, j = out + RUN[key], j + 1
        else:
            break
    return out, j


def _letters(tokens: list[Token], j: int, capitals: bool) -> tuple[str, int] | None:
    """Letters said after a lone dash, as a short flag: (cluster, next index).

    Lower-case letters cluster, `capital` raising one. Where the dash has nothing to join (`capitals`), one
    upper-case letter before a word is a flag as well (`iptables dash A INPUT`).
    """
    out, start = "", j
    while len(out) < REACH:
        cap = _next(tokens, j) == "capital"
        core = tokens[j + cap].core if _glued(tokens, j + cap) else ""
        if len(core) != 1 or not core.isalpha() or not (cap or core.islower()) or (out and core in STOP):
            break
        out, j = out + (core.upper() if cap else core), j + cap + 1
    core = tokens[start].core if capitals and not out and _glued(tokens, start) else ""
    if len(core) == 1 and core.isalpha() and core != "I" and _next(tokens, start + 1) not in (*RUN, *ONES):
        after = tokens[start + 1].core if _glued(tokens, start + 1) else ""
        return (core, start + 1) if len(after) != 1 and not after.isdigit() else None
    return (out, j) if out else None


def _joins(atom: Atom, before: str, after: str, flag: bool, inner: bool) -> bool:
    """Whether an operand may stand between the symbol runs `before` and `after` (empty when absent)."""
    low = atom.text.lower()
    if atom.kind != "word" or low not in FUNCTION:
        return True
    if flag:
        return "-" in (before, after)  # --no-verify, --set-upstream-to
    # A path component may be a function word between two like symbols or opening a slug (docs/how-to-build.md).
    slug = before.endswith("/") and after in {"-", "_"}
    return low in FUNC and (inner and (before == after != "" or slug) or {before, after} == {"", "_"})


def _opens(tokens: list[Token], run: str, k: int, parts: list[Part]) -> bool:
    """After the operands in `parts`, this run starts a structure of its own: a flag, a relative path, a comment,
    a dunder, a mask of stars or an absolute path (`tail slash var slash log`). A dash after spelled letters
    began the structure goes on with their identifier instead (`R E T dash 88 dash B`)."""
    if run == "-":
        named = parts[-1].kind == "word" and parts[-1].text.islower()
        return parts[0].kind != "code" and bool(_letters(tokens, k, capitals=named))
    if run == "__":
        return _glued(tokens, k) and _glued(tokens, k + 1) and _symbols(tokens, k + 1)[0].startswith("__")
    return run.startswith(("--", "..", "./", "~", "//", "**")) or (run == "/" and _word(tokens, k) in ROOTS)


def _lexical(part: Part) -> bool:
    """An operand that explains a lone symbol: spelled letters, a content word or a number of several digits."""
    if part.kind == "num":
        return len(part.text) > 1
    return part.kind == "code" or part.text.lower() not in FUNCTION


def _bare(part: Part) -> bool:
    """A lower-case name without a vowel (`db`, `src`) is no English word."""
    return part.kind == "word" and len(part.text) > 1 and part.text.islower() and not set(part.text) & set("aeiouy")


def _sure(parts: list[Part]) -> bool:
    """Whether a structure carries enough evidence to be rendered (`_chain`)."""
    runs = [part.text for part in parts if part.kind == "sym"]
    if len(runs) == len(parts):
        return len(runs[0]) > 1 and runs[0][0] in ".~" and set(runs[0]) <= set("./~")
    if len(runs) > 1 or (runs and len(runs[0]) > 1):
        return True
    if len(parts) != 3 or parts[1].kind != "sym":
        return False
    left, symbol, right = parts
    kinds = {left.kind, right.kind}
    if symbol.text in "_\\":
        return _lexical(left) and _lexical(right)
    if symbol.text == "-":
        named = left.kind == "word" and (len(right.text) > 1 or left.text.isupper())
        return "code" in kinds or kinds == {"num"} or (right.kind == "num" and named)
    if symbol.text == ".":
        return kinds == {"num"} or (left.kind != "num" and right.text in EXTENSIONS)
    if symbol.text == ":":
        return right.kind == "num" or _bare(left) or _bare(right)
    named = any("." in part.text.strip(".") for part in (left, right))  # a file name already written out
    coded = kinds == {"num"} or "code" in kinds or named or _bare(left) or _bare(right)
    return symbol.text == "=" or (symbol.text == "/" and coded)


def _written(parts: list[Part], upper: bool) -> str:
    """The structure's text. Spelled letters are capitals in an identifier of dashes and lower case in a path, a
    host, a flag or a name with underscores; a web address writes a `name-123` path segment in capitals;
    `all caps` raises a name up to its `=`."""
    runs = "".join(part.text for part in parts if part.kind == "sym")
    lower = parts[0].text == "--" or any(mark in runs for mark in "/._")
    text = "".join(part.text.lower() if part.kind == "code" and lower else part.text for part in parts)
    if "://" in text:
        scheme, _, rest = text.partition("://")
        text = f"{scheme.lower()}://{SLUG.sub(lambda match: match[0].upper(), rest)}"
    name, equals, value = text.partition("=")
    return name.upper() + equals + value if upper else text


def _correction(tokens: list[Token], j: int, text: str) -> tuple[str, int]:
    """`text` and the index after it, past a spoken correction of the form just rendered when one follows.

    The correction restates the form, never the value. After a comma: letters of the value again (`, capital A P
    I`, `, that is U R L at the end`), a rejected spelling that starts with a spoken symbol (`, not dash p`), or
    a casing or spacing note up to the next mark (`, all lowercase`, `, one word`). With or without one: `in all
    caps`. A casing note is applied.
    """
    if j >= len(tokens) or tokens[j].lead or tokens[j - 1].trail not in ("", ","):
        return text, j
    key, after, comma = tokens[j].key, _next(tokens, j + 1), bool(tokens[j - 1].trail)
    if comma and key == "not" and _glued(tokens, j + 1) and _symbols(tokens, j + 1)[0]:
        rejected = _chain(tokens, j + 1)
        return text, rejected[1] if rejected else j
    if comma and (key in ("capital", "that's") or (key, after) == ("that", "is")):
        k = j + 1 + (key == "that")
        letters = _code(tokens, k, coded=True) if _glued(tokens, k) else None
        if not letters or letters.text.lower() not in text.lower():
            return text, j
        k = letters.next
        if (_next(tokens, k), _next(tokens, k + 1)) == ("at", "the") and _word(tokens, k + 2) in SIDES:
            return text, k + 3
        return text, k if k == len(tokens) or tokens[k - 1].trail else j
    k = j + (key == "in" and _glued(tokens, j + 1))
    k += tokens[k].key == "all" and _glued(tokens, k + 1)
    said = (tokens[k].key, _next(tokens, k + 1))
    note = said if said in NOTES else said[:1] if said[:1] in NOTES else ()
    end = k + len(note)
    if not note or not (key == "in" or (comma and (end == len(tokens) or tokens[end - 1].trail))):
        return text, j
    spacing = note[0] in ("one", "no")
    return text if spacing else text.lower() if note[0].startswith("lower") else text.upper(), end


def _chain(tokens: list[Token], i: int) -> tuple[str, int] | None:
    """The structure starting at token i as (rendered, next index), or None without enough evidence.

    A structure alternates symbol runs with single operands and never crosses a mark. It is rendered when it
    holds two symbols or more, a symbol prose does not use (`underscore`, `double dash`, `colon slash slash`),
    or one symbol with operands that explain it (`_sure`): a dash beside spelled letters or after a name before
    a number (`B dash two one four`, `node dash 17`), a dot before a file extension or between numbers, a slash
    or a colon beside a number, spelled letters or a name without vowels (`db colon migrate`). A lone dash
    before letters is a short flag. `--`, `..`, `./`, `~`, `//` and a dunder open a new structure instead of
    joining the word before them, except in a web address. `all caps` raises a whole structure; `equals` joins
    a value to a `--` flag or to a name in capitals (`VERSION equals 3`).
    """
    upper = (tokens[i].core.lower(), _word(tokens, i + 1)) in UPPER
    start = i + 2 * upper
    if upper and not _glued(tokens, start):
        return None
    run, j = _symbols(tokens, start)
    letters = _letters(tokens, j, capitals=True) if run == "-" else None
    if letters:  # `the dash I added` is a mention; `the dash v flag` is not
        mention = letters[0][0] in "aI" and start > 0 and tokens[start - 1].core.lower() in FUNCTION
        return None if mention or upper else ("-" + letters[0], letters[1])
    parts: list[Part] = []
    j = start
    scheme = SCHEME.fullmatch(tokens[start].core)
    if scheme:  # a recognizer's `https colon/ slash` is `https://`
        k = start + 1
        while _glued(tokens, k) and JUNK.fullmatch(tokens[k].core):
            k += 1
        junk = "".join(token.core.lower() for token in tokens[start + 1 : k])
        if scheme[2] or "colon" in junk or ":" in junk or junk.count("/") + junk.count("slash") > 1:
            parts, j = [Part(scheme[1].lower(), "word", start), Part("://", "sym", start)], k
    while j < len(tokens) and len(parts) < REACH and (j == start or _glued(tokens, j)):
        run, k = _symbols(tokens, j)
        word = bool(parts) and parts[-1].kind != "sym"
        flag = bool(parts) and parts[0].text == "--"
        web = len(parts) > 1 and parts[1].text == "://"
        if run:
            if (word and not web and _opens(tokens, run, k, parts)) or (parts and not word):
                break
            parts.append(Part(run, "sym", j))
            j = k
            if len(parts) == 1 and len(run) > 1 and not run.strip("."):
                break  # `..` stands alone
            continue
        named = word and parts[-1].kind == "word" and len(parts[-1].text) > 1 and (upper or parts[-1].text.isupper())
        if (flag and word or named) and tokens[j].key in ("equals", "equal"):
            parts.append(Part("=", "sym", j))
            j += 1
            continue
        atom = None if word else _atom(tokens, j, coded=bool(parts))
        if not atom:
            break
        after = _symbols(tokens, atom.next)[0] if _glued(tokens, atom.next) else ""
        if not _joins(atom, parts[-1].text if parts else "", after, flag, len(parts) > 1):
            break
        parts.append(Part(atom.text, atom.kind, j))
        j = atom.next
    runs = [part.text for part in parts if part.kind == "sym"]
    closing = len(runs) > 1 and runs[-1] == "__" and any(run.endswith("__") for run in runs[:-1])
    if len(parts) > 1 and parts[-1].kind == "sym" and not closing and "://" not in runs:
        j = parts.pop().start  # a trailing symbol is a mention unless it closes a dunder: `add a trailing slash`
    bare = [part.text for part in parts] == ["--"] and _glued(tokens, j) and _symbols(tokens, j)[0] == "--"
    if not parts or not (bare or _sure(parts)):
        return None
    return _correction(tokens, j, _written(parts, upper))


def _styled(tokens: list[Token], i: int) -> Hit:
    """`camel case fetch page count` -> `fetchPageCount`: a spoken case style over the content words after it,
    two or more, up to a function word, a symbol or a mark. Letters said one by one are one word."""
    style = STYLES.get(tokens[i].core.lower())
    if not style or _word(tokens, i + 1) != "case":
        return None
    words: list[str] = []
    j = i + 2
    while _glued(tokens, j) and len(words) < REACH:
        code, core = _code(tokens, j, coded=True), tokens[j].core
        if code and code.kind == "code" and len(code.text) > 1:
            words, j = [*words, code.text], code.next
        elif core.isalnum() and core[0].isalpha() and core.lower() not in FUNCTION and core.lower() not in RUN:
            words, j = [*words, core], j + 1
        else:
            break
    return (style(words), j) if len(words) > 1 else None


def _domain(tokens: list[Token], j: int, spelled: bool) -> tuple[str, int] | None:
    """A host after `at`, written (`mail.example.org`) or said: the words between two `dot`s run together, `dash`
    joining them. The last label, a word or letters said one by one, is a known top-level domain, or any name
    when the mailbox was `spelled` out."""
    if not _glued(tokens, j):
        return None
    written = HOST.fullmatch(tokens[j].core)
    if written:
        return (tokens[j].core.lower(), j + 1) if written[1].lower() in TLDS else None
    labels: list[str] = []
    k = j
    while len(labels) < REACH:
        label, m = "", k
        while m < k + 4 and _glued(tokens, m) and tokens[m].key != "dot":
            piece = "-" if tokens[m].key in ("dash", "hyphen") else tokens[m].core
            if not LABEL.fullmatch(piece.replace("-", "x")):
                break
            label, m = label + piece, m + 1
        if _next(tokens, m) != "dot" or not label.strip("-"):
            break
        labels.append(label)
        k = m + 1
    if not labels or not _glued(tokens, k):
        return None
    code = _code(tokens, k, coded=True)
    last, end = (code.text, code.next) if code and code.kind == "code" else (tokens[k].core, k + 1)
    known = last.lower() in TLDS or (spelled and last.isalpha() and len(last) > 1)
    return (".".join([*labels, last]).lower(), end) if known else None


def _email(tokens: list[Token], i: int) -> Hit:
    """`O M A dot R E I D at kinley dot example dot org` -> `oma.reid@kinley.example.org`.

    The cue is `at` before a host that ends in a top-level domain, after a mailbox with structure of its own:
    spelled letters, or operands joined by `dot`, `plus`, `dash` or `underscore`. One plain word before `at`
    (`look at example dot com`) is left alone.
    """
    mailbox, j, sure, spelled = "", i, False, False
    while True:
        more = j < len(tokens) and j - i < REACH and (j == i or _glued(tokens, j))
        atom = _atom(tokens, j, coded=bool(mailbox)) if more else None
        if not atom or (atom.kind == "word" and atom.text.lower() in FUNCTION):
            return None
        written = LETTERED.sub("", atom.text.lower()) if atom.kind == "word" else atom.text.lower()
        mailbox, j, spelled = mailbox + written, atom.next, spelled or atom.kind == "code"
        sure = sure or spelled or bool(set(atom.text) & set(".-_"))
        symbol = MAILBOX.get(_next(tokens, j))
        if not symbol:
            break
        mailbox, j, sure = mailbox + symbol, j + 1, True
    host = _domain(tokens, j + 1, spelled) if _next(tokens, j) == "at" else None
    if not host or not sure:
        return None
    return f"{mailbox}@{host[0]}", host[1]


def _spelled(tokens: list[Token], i: int) -> Hit:
    """`S C I M` -> `SCIM`: letters said one by one are an initialism, digits joining them (`N E T three zero`).

    They stay apart when the speaker is spelling a name out: talk of spelling nearby, or seven letters or more.
    """
    code = _code(tokens, i, coded=False)
    if not code or code.kind != "code" or (len(code.text) < 2 and code.next - i < 4):
        return None
    near = tokens[max(0, i - 8) : i] + tokens[code.next : code.next + 4]
    spelling = any(token.core.lower().startswith("spell") for token in near)
    if spelling or (code.text.isalpha() and len(code.text) >= 7):
        return " ".join(code.text), code.next
    return code.text, code.next


def _unit(tokens: list[Token], j: int, decimal: bool) -> tuple[str, int] | None:
    """The abbreviation of the unit at token j: (`mmol/L`, next index).

    Metric units in `milli`, any metric rate with `per`, and a weight after a decimal. Every other unit stays a
    word, as general usage writes `kilometers` and `seconds`.
    """
    first = METRIC.fullmatch(_next(tokens, j))
    if not first:
        return (WEIGHTS[_next(tokens, j)], j + 1) if decimal and _next(tokens, j) in WEIGHTS else None
    rate = METRIC.fullmatch(_next(tokens, j + 2)) if _next(tokens, j + 1) == "per" else None
    short = [PREFIXES.get(unit[1], "") + BASES[unit[2]] for unit in (first, rate) if unit]
    return ("/".join(short), j + 1 + 2 * bool(rate)) if rate or first[1] == "milli" else None


def _quantity(tokens: list[Token], i: int) -> Hit:
    """A number with what it counts: `%`, `$` with cents, an abbreviated unit, or digits for a plain number.

    Words become digits when the number is ten or more, has decimals or is digits said in a row. A lone digit
    word stays (`one more thing`), as do a pair of digits with `one` in it (`this one two years ago`), a clock
    reading without a unit (`at one thirty`), any number before an ordinal word, and a number beside
    another number word, marks or not (`ten, twenty, thirty`), which a reader may take as one number. A range
    (`seventy to ninety nine`) closes up only before an abbreviated unit.
    """
    if i and _glued(tokens, i) and tokens[i - 1].key == "point":
        return None
    number = _number(tokens, i)
    if not number:
        return None
    text, j = number.text, number.next
    if _next(tokens, j) == "to" and _glued(tokens, j + 1):
        high = _number(tokens, j + 1)
        unit = _unit(tokens, high.next, "." in high.text) if high else None
        if unit:
            return f"{text}-{high.text} {unit[0]}", unit[1]
    key = _next(tokens, j)
    if key == "percent":
        return f"{text}%", j + 1
    if key in ("dollars", "dollar"):
        whole = "." not in text and _next(tokens, j + 1) == "and" and _glued(tokens, j + 2)
        cents = _number(tokens, j + 2) if whole else None
        if cents and cents.text.isdigit() and len(cents.text) < 3 and _next(tokens, cents.next) in ("cents", "cent"):
            return f"${text}.{int(cents.text):02d}", cents.next + 1
        return f"${text}", j + 1
    unit = _unit(tokens, j, "." in text)
    if unit:
        return f"{text} {unit[0]}", unit[1]
    pronoun = number.shape == "digits" and j - i == 2 and "one" in (tokens[i].key, tokens[i + 1].key)
    listed = j < len(tokens) and tokens[j].core.lower() in NUMBERS
    round_ = number.shape == "decimal" and not text.partition(".")[2].strip("0")  # `two point oh` stays said
    if number.shape in ("written", "one", "pair") or pronoun or listed or round_ or key in ORDINALS:
        return None
    return text, j


def _clock(tokens: list[Token], j: int) -> tuple[int, int, int] | None:
    """A clock reading at token j, said (`two forty`, `eleven`) or written (`2.40`, `640`, `11`): (hour, minute,
    next index)."""
    written = CLOCK.fullmatch(tokens[j].core)
    if written:
        hour, minute, k = int(written[1]), int(written[2] or 0), j + 1
    else:
        said = _small(tokens, j)
        if not said:
            return None
        (hour, k), minute = said, 0
        if _next(tokens, k) == "oh" and _next(tokens, k + 1) in ONES:
            minute, k = ONES[tokens[k + 1].key], k + 2
        elif _next(tokens, k) in TEENS or _next(tokens, k) in TENS:
            minute, k = _small(tokens, k)
    return (hour, minute, k) if 1 <= hour <= 12 and minute < 60 else None


def _meridiem(tokens: list[Token], j: int) -> tuple[str, int, bool] | None:
    """`A M` or `P M` at token j: (`PM`, next index, said as two capital letters). Other spellings count as
    written (`p.m.`, `PM`, `p m`), but never a bare lower-case `am`, the verb."""
    if not _glued(tokens, j):
        return None
    core = tokens[j].core
    if len(core) == 1 and core in "APap" and _word(tokens, j + 1) == "m":
        return core.upper() + "M", j + 2, core.isupper() and tokens[j + 1].core == "M"
    return (core[0].upper() + "M", j + 1, False) if MERIDIEM.fullmatch(core) and core != "am" else None


def _time(tokens: list[Token], i: int) -> Hit:
    """`two forty to three forty P M Central` -> `2:40-3:40 PM CT`.

    The cue is `A M` or `P M` said as two letters after a clock reading, or a time zone after a written `p.m.`,
    since general usage keeps `1 a.m.` as it is. The zone word is abbreviated.
    """
    start = _clock(tokens, i)
    if not start:
        return None
    end = _clock(tokens, start[2] + 1) if _next(tokens, start[2]) == "to" and _glued(tokens, start[2] + 1) else None
    half = _meridiem(tokens, (end or start)[2])
    if not half:
        return None
    text = "-".join(f"{hour}:{minute:02d}" for hour, minute, _ in filter(None, (start, end))) + f" {half[0]}"
    zone = ZONES.get(_word(tokens, half[1]))
    if zone:
        return f"{text} {zone}", half[1] + 1
    return (text, half[1]) if half[2] else None


def _date(tokens: list[Token], i: int) -> Hit:
    """`October 1 2026` -> `October 1, 2026`: a month name, a day and a four-digit year take their comma."""
    if tokens[i].core.title() not in MONTHS or i + 1 >= len(tokens) or tokens[i].trail or tokens[i + 1].lead:
        return None
    joined = DAY_YEAR.fullmatch(tokens[i + 1].core)
    if joined:
        return f"{tokens[i].core} {joined[1]}, {joined[2]}", i + 2
    day = DAY.fullmatch(tokens[i + 1].core)
    if not day or i + 2 >= len(tokens) or tokens[i + 1].trail not in ("", ",") or tokens[i + 2].lead:
        return None
    return (f"{tokens[i].core} {day[0]}, {tokens[i + 2].core}", i + 3) if YEAR.fullmatch(tokens[i + 2].core) else None


def _state(tokens: list[Token], j: int) -> tuple[str, int] | None:
    """A US state named in one to three words at token j, before a ZIP code: (`WA 98101`, next index)."""
    for size in (3, 2, 1):
        span = tokens[j : j + size + 1]
        if len(span) == size + 1 and all(not t.lead and t.trail in ("", ",") for t in span[:-1]):
            state = STATES.get(" ".join(token.core.lower() for token in span[:-1]))
            if state and ZIP.fullmatch(span[-1].core) and not span[-1].lead:
                return f"{state} {span[-1].core}", j + size + 1
    return None


def _address(tokens: list[Token], i: int) -> Hit:
    """`1 Main Street Suite 2 Springfield Illinois 62701` -> `1 Main Street, Suite 2, Springfield, IL 62701`.

    The cue is a state name before a ZIP code: the state is abbreviated and takes a comma before it. From a
    street number, the street type takes its comma, and so does whatever is numbered after it (`Suite 305`,
    `Dock 4`), since no city name holds a digit.
    """
    last = min(len(tokens), i + 12)
    if not tokens[i].core.isdigit():
        city = tokens[i].core.isalpha() and tokens[i].trail in ("", ",") and i + 2 < len(tokens)
        state = _state(tokens, i + 1) if city and tokens[i + 1].core.lower() in STATE_HEADS else None
        return (f"{tokens[i].core}, {state[0]}", state[1]) if state else None
    street = next((j for j in range(i + 2, min(last, i + 5)) if tokens[j].core.lower() in STREETS), None)
    if not street:
        return None
    numbered = street + 2 < last and any(c.isdigit() for c in tokens[street + 2].core)
    door = 2 * (numbered and tokens[street + 1].core.isalpha())
    for j in range(street + door + 2, last):
        state = _state(tokens, j)
        if state:
            span = tokens[i:j]
            if any(token.lead or token.trail not in ("", ",") for token in span):
                return None
            cut = street - i + 1
            groups = (span[:cut], span[cut : cut + door], span[cut + door :])
            text = ", ".join(" ".join(token.core for token in group) for group in groups if group)
            return f"{text}, {state[0]}", state[1]
    return None


def _phone(tokens: list[Token], i: int) -> Hit:
    """Ten digits said in a row, or written with stray hyphens, are a phone number: `213-555-0105`. `area code`
    before them is dropped. Ten written digits with no hyphen need `area code` or a plausible exchange."""
    area = (tokens[i].key, _next(tokens, i + 1)) == ("area", "code")
    j = i + 2 * area
    if j >= len(tokens) or (area and not _glued(tokens, j)):
        return None
    digits, k = _digit_words(tokens, j)
    core = tokens[j].core
    if not digits and DIALED.fullmatch(core) and len(core.replace("-", "")) == 10:
        digits, k = core.replace("-", ""), j + 1
        plausible = "-" in core or (digits[0] not in "01" and digits[3] not in "01" and not digits.endswith("000"))
        if not (area or plausible) or (not area and GROUPED.fullmatch(core)):
            return None
    return (f"{digits[:3]}-{digits[3:6]}-{digits[6:]}", k) if len(digits) == 10 else None


def _line(tokens: list[Token], i: int) -> Hit:
    """`extension one one eight` -> `ext118` and `port five four three two` -> `5432`, as the canonical layer writes
    them. Each needs two digits or more; `x` before three digit words is an extension too, and a written `x505`
    is one when the talk is of calling."""
    key = tokens[i].key
    written = X_LINE.fullmatch(tokens[i].core)
    if written and any(token.core.lower() in CALL_CUES for token in tokens[max(0, i - 6) : i]):
        return f"ext{written[1]}", i + 1
    if key not in ("extension", "ext", "port", "x"):
        return None
    j = i + 1 + (key in ("extension", "ext") and _next(tokens, i + 1) == "number")
    number = _number(tokens, j) if _glued(tokens, j) else None
    said = number and number.shape in ("digits", "cardinal") and (key != "x" or number.shape == "digits")
    if not number or not number.text.isdigit() or not (said or (key != "x" and number.shape == "written")):
        return None
    if not 2 + (key == "x") <= len(number.text) <= 6:
        return None
    return ("ext" if key != "port" else "") + number.text, number.next


def _serial(core: str) -> bool:
    """Whether a lower-case token of hyphens is an identifier to write in capitals: it ends in a serial number,
    or in one letter after one, and opens with a code, any name when it has three parts, a name without vowels
    when two (`pol-ho3-ca-88421`, `chg-2620`, but `covid-19`, `21-year-old`)."""
    pieces = core.split("-")
    if not CODED.fullmatch(core) or not any(c.isalpha() for c in pieces[0]):
        return False
    serial = pieces[-1].isdigit() and len(pieces[-1]) > 1
    suffix = len(pieces[-1]) == 1 and any(piece.isdigit() and len(piece) > 2 for piece in pieces)
    vowelless = pieces[0].isalpha() and not set(pieces[0]) & set("aeiou")
    return (len(pieces) > 2 and (serial or suffix)) or (serial and vowelless)


def _token(tokens: list[Token], i: int) -> Hit:
    """Values a recognizer already wrote, in one token: `$27,683.49` loses its commas, `$6.0%` its dollar sign and
    `V5.7.3` its capital. Three or more letters joined by hyphens (`n-a-v`) follow `_spelled`, and so does a code
    right after `spelled` (`wgq122`). An identifier (`_serial`) is written in capitals, a dangling hyphen joining
    the next token to it."""
    core = tokens[i].core
    if MONEY.fullmatch(core):
        return core.replace(",", ""), i + 1
    if MONEY_PERCENT.fullmatch(core):
        return core[1:], i + 1
    if RELEASE.fullmatch(core):
        return core.lower(), i + 1
    if SPELT.fullmatch(core) and len(core) > 4:
        near = tokens[max(0, i - 8) : i] + tokens[i + 1 : i + 5]
        spelling = any(token.core.lower().startswith("spell") for token in near)
        letters = core.upper().split("-")
        return (" " if spelling or len(letters) >= 7 else "").join(letters), i + 1
    if TAG.fullmatch(core) and _glued(tokens, i) and tokens[i - 1].core.lower().startswith("spell"):
        return " ".join(core.upper()), i + 1
    dangling = core.endswith("-") and _glued(tokens, i + 1)
    merged = core + tokens[i + 1].core if dangling else core
    return (merged.upper(), i + 1 + dangling) if _serial(merged) else None


RULES = (_address, _date, _email, _styled, _chain, _phone, _line, _time, _quantity, _spelled, _token)
NUMERIC = (_time, _quantity)


def render(text: str) -> str:
    """Rewrite dictated structure in `text`; whatever lacks a structural cue comes back as it was.

    A number word left as said keeps the number right after it as said too: the two read as one number.
    """
    tokens = _lex(text)
    out = [text[: len(text) - len(text.lstrip())]]
    i, told = 0, False
    while i < len(tokens):
        hit = next(filter(None, (rule(tokens, i) for rule in RULES if not (told and rule in NUMERIC))), None)
        low = tokens[i].core.lower()
        told = not hit and (low in NUMBERS or (told and low in ("and", "point")))
        rendered, j = hit or (tokens[i].core, i + 1)
        out.append(tokens[i].lead + rendered + tokens[j - 1].trail + tokens[j - 1].gap)
        i = j
    return "".join(out)


def _errors(reference: str, text: str) -> int:
    """Word edit distance after Whisper English normalization."""
    from voiceour_bench.metrics import _edit_distance
    from voiceour_bench.normalizer import english_normalize

    return _edit_distance(english_normalize(reference).split(), english_normalize(text).split())


def _p95_ms(texts: Sequence[str]) -> tuple[int, float]:
    """Dictations of 10 to 40 words cut from `texts`, and the 95th percentile of `render` on one, in milliseconds."""
    words = [text.split() for text in texts]
    cuts = [" ".join(row[at : at + 40]) for row in words for at in range(0, len(row), 40) if len(row) - at >= 10]
    timings = []
    for cut in cuts:
        laps = []
        for _ in range(5):
            start = time.perf_counter()
            render(cut)
            laps.append(time.perf_counter() - start)
        timings.append(min(laps) * 1000)
    return len(cuts), sorted(timings)[int(0.95 * (len(timings) - 1))] if timings else 0.0


def _groups(rows: Sequence[dict]) -> dict[str, list[int]]:
    """Row indexes to report together: all rows, and the dev rows by speaker third. `a`, the first two thirds of
    the sorted dev speaker IDs, is the design set; `b` checks it."""
    speakers = sorted({row["speaker_id"] for row in rows if row["part"] == "dev"})
    design = set(speakers[: len(speakers) * 2 // 3])
    dev = [index for index, row in enumerate(rows) if row["part"] == "dev"]
    groups = {
        "all": list(range(len(rows))),
        "dev-a": [index for index in dev if rows[index]["speaker_id"] in design],
        "dev-b": [index for index in dev if rows[index]["speaker_id"] not in design],
    }
    return {name: members for name, members in groups.items() if members}


def _eval_lines(name: str, rows: Sequence[dict], before: Sequence[str], after: Sequence[str]) -> list[str]:
    """Aggregates for one group of rows: U-WER, word errors, exact entity matches by type. No row content."""
    from score import term_matches

    from voiceour_bench.metrics import uwer

    references = [row["reference"] for row in rows]
    errors = [sum(_errors(ref, text) for ref, text in zip(references, texts, strict=True)) for texts in (before, after)]
    types: dict[str, Counter] = {}
    for row, old, new in zip(rows, before, after, strict=True):
        for entity in row["entities"]:
            had, has = term_matches(old, entity["canonical"]), term_matches(new, entity["canonical"])
            lost = int(had and not has)
            types.setdefault(entity["type"], Counter()).update(n=1, before=int(had), after=int(has), lost=lost)
    total = sum(types.values(), Counter())
    lines = [
        f"{name}: rows={len(rows)} changed={sum(old != new for old, new in zip(before, after, strict=True))} "
        f"uwer={uwer(references, before):.6f}->{uwer(references, after):.6f} word_errors={errors[0]}->{errors[1]} "
        f"entities={total['before']}->{total['after']}/{total['n']} lost={total['lost']}"
    ]
    for kind, count in sorted(types.items()):
        lines.append(f"  {kind:26} {count['before']:4}->{count['after']:4}/{count['n']:4} lost={count['lost']}")
    return lines


def _worst(rows: Sequence[dict], after: Sequence[str], count: int) -> list[str]:
    """The `count` rows with the most word errors after rendering, each with its mismatched normalized words."""
    from difflib import SequenceMatcher

    from voiceour_bench.normalizer import english_normalize

    ranked = sorted(zip(rows, after, strict=True), key=lambda pair: -_errors(pair[0]["reference"], pair[1]))
    lines = []
    for row, text in ranked[:count]:
        got, want = english_normalize(text).split(), english_normalize(row["reference"]).split()
        lines.append(f"{row['id']}: word_errors={_errors(row['reference'], text)}")
        for tag, g1, g2, w1, w2 in SequenceMatcher(None, got, want, autojunk=False).get_opcodes():
            if tag != "equal":
                lines.append(f"  got [{' '.join(got[g1:g2])}] want [{' '.join(want[w1:w2])}]")
    return lines


def evaluate(manifest: Path, hyp: Path | None, field: str, show: int) -> int:
    from voiceour_bench.report import read_jsonl

    rows = read_jsonl(manifest)
    if show and any(row["part"] != "dev" for row in rows):
        print("refused: --show prints row content and this manifest holds rows outside dev", file=sys.stderr)
        return 1
    texts = {row["id"]: row[field] for row in read_jsonl(hyp) if "id" in row} if hyp else {}
    before = [texts[row["id"]] if hyp else row["acoustic"] for row in rows]
    after = [render(text) for text in before]
    print(f"input={field if hyp else 'acoustic'} manifest={manifest.name}")
    for name, members in _groups(rows).items():
        picked = ([rows[i] for i in members], [before[i] for i in members], [after[i] for i in members])
        print("\n".join(_eval_lines(name, *picked)))
    cuts, p95 = _p95_ms(before)
    print(f"time: dictations={cuts} p95_ms={p95:.3f}")
    if show:
        print("\n".join(_worst(rows, after, show)))
    return 0


def _speech_lines() -> tuple[list[str], bool]:
    """General speech: no row's normalized word edit distance may rise, nor any split's pooled U-WER."""
    from voiceour_bench.metrics import uwer
    from voiceour_bench.report import read_jsonl

    rows = read_jsonl(SPEECH)
    texts = {row["id"]: row["raw_transcript"] for row in read_jsonl(SPEECH_HYP) if "id" in row}
    before = [texts[row["id"]] for row in rows]
    after = [render(text) for text in before]
    references = [row["reference"] for row in rows]
    errors = [[_errors(ref, text) for ref, text in zip(references, texts, strict=True)] for texts in (before, after)]
    deltas = [new - old for old, new in zip(*errors, strict=True)]
    changed = sum(old != new for old, new in zip(before, after, strict=True))
    raised = [row["id"] for row, delta in zip(rows, deltas, strict=True) if delta > 0]
    lines = [
        f"speech: rows={len(rows)} changed={changed} raised={len(raised)} lowered={sum(d < 0 for d in deltas)} "
        f"word_errors={sum(deltas):+d}" + (f" raised_ids={','.join(raised[:10])}" if raised else "")
    ]
    worse = False
    for split in sorted({row["split"] for row in rows}):
        members = [i for i, row in enumerate(rows) if row["split"] == split]
        references = [rows[i]["reference"] for i in members]
        old, new = (uwer(references, [texts[i] for i in members]) for texts in (before, after))
        worse = worse or new > old
        lines.append(f"  {split:14} uwer={old:.6f}->{new:.6f}")
    return lines, bool(raised) or worse


def _nonspeech_lines() -> tuple[list[str], bool]:
    """Non-speech controls: a blank transcript stays blank."""
    from voiceour_bench.report import read_jsonl

    path = SPEECH_HYP.with_name(SPEECH_HYP.name.replace(".speech.", ".nonspeech."))
    before = [row["raw_transcript"] for row in read_jsonl(path) if "id" in row]
    blank = [sum(not text.strip() for text in texts) for texts in (before, [render(text) for text in before])]
    return [f"nonspeech: rows={len(before)} blank={blank[0]}->{blank[1]}"], blank[1] < blank[0]


def _control_lines(name: str) -> tuple[list[str], bool]:
    """One control set: a confusable row must never render to a forbidden form; term rows count what is gained."""
    from score import term_matches

    from voiceour_bench.report import read_jsonl

    pairs = read_jsonl(Path(__file__).with_name(name))
    count: Counter = Counter()
    for pair in pairs:
        term, confusable = pair["term"], pair["confusable"]
        spoken = term.get("spoken", term["reference"])
        ordinary, written = render(confusable["reference"]), render(spoken)
        count.update(
            targets=len(term["target_terms"]),
            before=sum(term_matches(spoken, target) for target in term["target_terms"]),
            after=sum(term_matches(written, target) for target in term["target_terms"]),
            forbidden=len(confusable["forbidden_terms"]),
            hits=sum(term_matches(ordinary, bad) for bad in confusable["forbidden_terms"]),
            changed=ordinary != confusable["reference"],
        )
    line = (
        f"{name}: pairs={len(pairs)} targets={count['before']}->{count['after']}/{count['targets']} "
        f"forbidden_hits={count['hits']}/{count['forbidden']} confusables_changed={count['changed']}"
    )
    return [line], count["hits"] > 0


def safety() -> int:
    """Run every check that protects ordinary speech; exit 1 when one fails."""
    from voiceour_bench.report import read_jsonl

    checks = [_speech_lines(), _nonspeech_lines(), *(_control_lines(name) for name in CONTROLS)]
    pairs = [pair for name in CONTROLS for pair in read_jsonl(Path(__file__).with_name(name))]
    spoken = [pair["term"].get("spoken", pair["term"]["reference"]) for pair in pairs]
    general = [row["raw_transcript"] for row in read_jsonl(SPEECH_HYP) if "id" in row]
    cuts, p95 = _p95_ms(spoken + general)
    print("\n".join(line for lines, _ in checks for line in lines))
    print(f"time: dictations={cuts} p95_ms={p95:.3f}")
    failed = any(bad for _, bad in checks) or p95 > 1.0
    print("safety: failed" if failed else "safety: passed")
    return int(failed)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    scored = commands.add_parser("eval", help="aggregate scores before and after rendering")
    scored.add_argument("--manifest", type=Path, required=True, help="VoiceCodeBench manifest JSONL")
    scored.add_argument("--hyp", type=Path, help="pipeline results JSONL; default renders the acoustic script")
    scored.add_argument("--field", default="raw_transcript", help="hypothesis field of --hyp (default: %(default)s)")
    scored.add_argument("--show", type=int, default=0, help="print the N worst rows; dev manifests only")
    commands.add_parser("safety", help="general-speech, non-speech, control and timing checks")
    args = parser.parse_args(argv)
    if args.command == "safety":
        return safety()
    return evaluate(args.manifest, args.hyp, args.field, args.show)


if __name__ == "__main__":
    raise SystemExit(main())
