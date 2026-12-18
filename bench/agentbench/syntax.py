"""Render explicitly spoken flags, paths and identifiers in raw engineering dictation.

A supplementary AgentBench probe: not a product text stage, and no claim of parity with one. Pure and
deterministic, with no model and no term list. A span is rewritten only when the speaker named its symbols
(`dash dash dry dash run` -> `--dry-run`) or its casing (`camel case user id` -> `userId`) and the wording
has no ordinary reading; `_chain` states the evidence each form needs. All other text, whitespace and marks
included, passes through unchanged. As a filter: one transcript per line on stdin.
"""

import re
import sys
from typing import NamedTuple

SYMBOLS = {"dash": "-", "hyphen": "-", "underscore": "_", "slash": "/", "dot": ".", "tilde": "~"}
STYLES = {
    "camel": lambda words: words[0].lower() + "".join(w[:1].upper() + w[1:] for w in words[1:]),
    "pascal": lambda words: "".join(w[:1].upper() + w[1:] for w in words),
    "snake": lambda words: "_".join(words).lower(),
    "kebab": lambda words: "-".join(words).lower(),
}
UPPER = {("all", "caps"), ("all", "capitals"), ("upper", "case")}
COMPOUND = {*SYMBOLS, "double", "forward", "all", "caps", "capitals"}  # `double-dash`, `all-caps`
# Closed word classes, not terms. STOP never joins a structure outside a `--` flag; FUNC joins only where
# prose cannot put it (`_joins`). Neither may stand beside a lone symbol.
STOP = frozenset(
    "a an the this that these those each every any some another em en and or but nor "
    "i we you they he she it me us them him her my your our their its his "
    "zero one two three four five six seven eight nine ten eleven twelve hundred thousand".split()
)
FUNC = frozenset(
    "to of in on at by for with from into onto as if is are was were be been am do does did has have had "
    "will would shall should can could may might must not no so than then there here now just also too very "
    "please when where which who what why how while because about after before between through over under "
    "up down out off again only still yet instead".split()
)
FUNCTION = STOP | FUNC
PIECE = re.compile(r"(\S+)(\s*)")
MARKS = re.compile(r"""(["'“‘(\[{<]*)(.*?)(["'”’)\]}>.,;:!?…]*)""")
STYLE = re.compile(r"(camel|pascal|snake|kebab|upper)[-_]?(case)", re.IGNORECASE)
OPERAND = re.compile(r"[\w./~-]*[^\W_][\w./~-]*")


class Token(NamedTuple):
    lead: str  # opening marks
    core: str
    trail: str  # closing marks
    gap: str  # whatever separated it from the next token in the input
    key: str  # lowercase core where it can be a spoken keyword: empty when capitalised like a name


def _lex(text: str) -> list[Token]:
    tokens: list[Token] = []
    initial = True
    for word, gap in PIECE.findall(text):
        lead, core, trail = MARKS.fullmatch(word).groups()
        style = STYLE.fullmatch(core)
        if style:
            pieces, joint = list(style.groups()), core[style.end(1) : style.start(2)]
        elif "-" in core and all(piece.lower() in COMPOUND for piece in core.split("-")):
            pieces, joint = core.split("-"), "-"
        else:
            pieces, joint = [core], ""
        for n, piece in enumerate(pieces):
            last = n == len(pieces) - 1
            spoken = style or piece.islower() or (initial and n == 0 and piece.istitle())
            key = piece.lower() if spoken else ""
            tokens.append(Token("" if n else lead, piece, trail if last else "", gap if last else joint, key))
        initial = any(mark in ".!?…" for mark in trail)
    return tokens


def _glued(tokens: list[Token], j: int) -> bool:
    """Token j follows token j-1 with no mark between them."""
    return 0 < j < len(tokens) and not tokens[j - 1].trail and not tokens[j].lead


def _key(tokens: list[Token], j: int) -> str:
    return tokens[j].key if _glued(tokens, j) else ""


def _run(tokens: list[Token], i: int) -> tuple[str, int]:
    """Symbols spoken back to back from token i: (text, next index)."""
    out, j = "", i
    while j < len(tokens) and (j == i or _glued(tokens, j)):
        key, after = tokens[j].key, _key(tokens, j + 1)
        if key == "double" and SYMBOLS.get(after) in ("-", "_"):
            out, j = out + 2 * SYMBOLS[after], j + 2
        elif key == "forward" and after == "slash":
            out, j = out + "/", j + 2
        elif key in SYMBOLS:
            out, j = out + SYMBOLS[key], j + 1
        else:
            break
    return out, j


def _letters(tokens: list[Token], j: int) -> tuple[str, int] | None:
    """Single letters said after a lone dash, `capital` raising one: (cluster, next index)."""
    out = ""
    while True:
        cap = _key(tokens, j) == "capital"
        core = tokens[j + cap].core if _glued(tokens, j + cap) else ""
        if len(core) != 1 or not core.isalpha() or (out and core.lower() in STOP):
            return (out, j) if out else None
        out, j = out + (core.upper() if cap else core), j + cap + 1


def _content(tokens: list[Token], j: int) -> list[str]:
    """Words a spoken case style governs: plain content words up to a function word, symbol or mark."""
    out: list[str] = []
    while _glued(tokens, j) and tokens[j].core.isalnum() and tokens[j].core[0].isalpha():
        low = tokens[j].core.lower()
        if low in STOP or low in FUNC or low in SYMBOLS:
            break
        out.append(tokens[j].core)
        j += 1
    return out


def _joins(core: str, before: str, after: str, flag: bool, inner: bool) -> bool:
    """Whether a word is an operand between the symbol runs `before` and `after` (empty when absent)."""
    low = core.lower()
    if not OPERAND.fullmatch(core):
        return False
    if low not in FUNCTION:
        return True
    if flag:
        return "-" in (before, after)  # --no-verify, --set-upstream-to
    # A path component may begin with a function word in a compound slug (docs/how-to-build.md).
    path_slug = before.endswith("/") and after in {"-", "_"}
    return low in FUNC and (inner and (before == after != "" or path_slug) or {before, after} == {"", "_"})


def _opens(tokens: list[Token], run: str, k: int) -> bool:
    """After a word, this run starts a structure of its own: a flag, a relative path, a comment or a dunder."""
    if run == "-":
        return bool(_letters(tokens, k))
    if run == "__":
        return _glued(tokens, k) and _glued(tokens, k + 1) and _run(tokens, k + 1)[0].startswith("__")
    return run.startswith(("--", "..", "./", "~", "//"))


def _infix(left: str, symbol: str, right: str) -> bool:
    """One lone symbol joins two content words; a lone dot takes only a short suffix, as an extension is."""
    lows = left.lower(), right.lower()
    lexical = all(any(c.isalpha() for c in low) and low not in FUNCTION for low in lows)
    return symbol in "_/-." and lexical and (symbol != "." or len(right) <= 5)


def _chain(tokens: list[Token], i: int) -> tuple[str, int] | None:
    """The structure starting at token i as (rendered, next index), or None without enough evidence.

    A structure alternates symbol runs with single operands and never crosses a mark. It is rendered when it
    holds two symbols or more, or a case style over two words or more. One lone symbol needs a content word
    on each side. A lone dash before single letters is a short flag. `--`, `..`, `./`, `~`, `//` and a dunder
    open a new structure instead of joining the word before them; alone, only a relative path stands.
    `capital` raises one initial and `all caps` holds across `_` and `-`, both only inside a structure,
    except `capital` before one letter.
    """
    run, j = _run(tokens, i)
    letters = _letters(tokens, j) if run == "-" else None
    if letters:  # `the dash I added` is a mention; `the dash v flag` is not
        mention = i > 0 and tokens[i - 1].core.lower() in STOP and letters[0][0].lower() in STOP
        return None if mention else ("-" + letters[0], letters[1])
    if len(run) == 1 and i > 1 and _glued(tokens, i) and _glued(tokens, i - 1) and tokens[i - 2].key in SYMBOLS:
        if tokens[i - 1].core.lower() in FUNCTION:
            return None  # the tail of a structure that a function word already broke
    parts: list[tuple[str, bool, int]] = []  # text, is a symbol run, first token
    styled = lettered = upper = False
    j = i
    while j < len(tokens) and (j == i or _glued(tokens, j)):
        run, k = _run(tokens, j)
        after_word = bool(parts) and not parts[-1][1]
        if run:
            if after_word and _opens(tokens, run, k):
                break
            parts.append((run, True, j))
            upper = upper and not set(run) - {"_", "-"}
            j = k
            if len(parts) == 1 and len(run) > 1 and not run.strip("."):
                break  # `..` stands alone
            continue
        if after_word:
            break
        low = tokens[j].core.lower()
        named = low in STYLES and _glued(tokens, j + 1) and tokens[j + 1].core.lower() == "case"
        words = _content(tokens, j + 2) if named else []
        if len(words) > 1:
            parts.append((STYLES[low](words), False, j))
            styled, j = True, j + 2 + len(words)
            continue
        cap = tokens[j].key == "capital"
        caps = 2 * ((tokens[j].key, _key(tokens, j + 1)) in UPPER)
        k = j + cap + caps
        if k > j and not _glued(tokens, k):
            break
        core = tokens[k].core
        flag = bool(parts) and parts[0][0].startswith("--")
        after = _run(tokens, k + 1)[0] if _glued(tokens, k + 1) else ""
        if not _joins(core, parts[-1][0] if parts else "", after, flag, len(parts) > 1):
            break
        upper = upper or bool(caps)
        lettered = cap and len(core) == 1 and core.isalpha()
        parts.append((core.upper() if upper else core[:1].upper() + core[1:] if cap else core, False, j))
        j = k + 1
    runs = [text for text, is_run, _ in parts if is_run]
    closing = len(runs) > 1 and runs[-1] == "__" and any(run.endswith("__") for run in runs[:-1])
    if len(parts) > 1 and parts[-1][1] and not closing:
        j = parts.pop()[2]  # a trailing symbol is a mention unless it closes a dunder: `add a trailing slash`
        runs.pop()
    if len(runs) == len(parts):
        sure = bool(runs) and len(runs[0]) > 1 and runs[0][0] in ".~" and set(runs[0]) <= set("./~")
    elif styled or len(runs) > 1 or any(len(run) > 1 for run in runs):
        sure = True
    elif runs:
        sure = len(parts) == 3 and _infix(parts[0][0], runs[0], parts[2][0])
    else:
        sure = lettered and not (i and tokens[i - 1].core.lower() in STOP)
    return ("".join(part[0] for part in parts), j) if sure else None


def render(text: str) -> str:
    """Rewrite spoken syntax in `text`; whatever lacks explicit, unambiguous evidence comes back as it was."""
    tokens = _lex(text)
    out = [text[: len(text) - len(text.lstrip())]]
    i = 0
    while i < len(tokens):
        rendered, j = _chain(tokens, i) or (tokens[i].core, i + 1)
        out.append(tokens[i].lead + rendered + tokens[j - 1].trail + tokens[j - 1].gap)
        i = j
    return "".join(out)


if __name__ == "__main__":
    sys.stdout.writelines(render(line) for line in sys.stdin)
