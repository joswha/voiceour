"""bench/agentbench/entities.py: every script names exactly its written value, and a seed fixes the items.

`read` is a strict reader of the module's documented script conventions. It is told the entity type and nothing
else about the value, and shares only the fixed tables with the generator, so a script the conventions leave open
or misstate reads back as another value. The authored carrier files are tested as committed; `carriers` puts
eight small ones in their place.
"""

import hashlib
import json
import os
import random
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "agentbench" / "entities.py"
sys.path.insert(0, str(SCRIPT.parent))
import entities  # noqa: E402
from entities import CITIES, ONES, ORDINALS, TENS, UNITS, ZONES  # noqa: E402

# sha256 of the JSONL a seed wrote before `--natural` existed, by (seed, count, long, variety, wide, prose). The wide
# ones draw the small carrier files of `carriers`.
PINNED = [
    ((1, 400, False, 0.0), "04b50c325a9b4463fb437e0427076c12476dfef7ee8c9f2ceee13c83fff8c5ed"),
    ((2, 120, True, 0.0), "f6edb39de7aefeea9e24a1db63dd53b35a38c0a0cafbb3f45b362f054fe1897a"),
    ((3, 300, False, 0.5), "26435b9afccfa30db4e02f36356072ae67f1f83f5e23a6d379edd3fbaf593eac"),
    ((4, 100, True, 1.0), "64ca462428516fdeb7773ac379e936e7ecc4807318d1f1e3b33ed04d09d98f66"),
    ((5, 300, False, 0.3, True, 0.15), "89817b3ef8ce182f0a2093f40816b14b761f36cca56acea73a9c5093c118e0c3"),
    ((6, 80, True, 0.3, True, 0.1), "7be0a00d049dca11b1ae63e343b704610e97b5d446829bc86ebdc534020fdeae"),
]
SAID = [  # a kind of text, the text, and how a natural speaker says it; an empty kind is carrier text
    ("url", "status dot relayvault dot example dot com slash orders slash com dash four oh two",
     "status dot relay vault dot example dot com slash orders slash C O M dash four oh two"),
    ("url", "slash returns slash led hyphen seven slash label", "slash returns slash led hyphen seven slash label"),
    ("file_path", "tools slash qua underscore 2031 dot go", "tools slash Q U A underscore 2031 dot go"),
    ("file_path", "docs slash VEN dash 20317 dot csv, dash, not underscore",
     "docs slash V E N dash 20317 dot C S V, dash, not underscore"),
    ("file_path", "docs slash PAY dash 20317 dot lock", "docs slash pay dash 20317 dot lock"),
    ("command", "ufw deny from 10 dot 0 dot 0 dot 7 to any port 8080",
     "U F W deny from 10 dot 0 dot 0 dot 7 to any port 8080"),
    ("command", "node tools slash relay dot js double dash format json",
     "node tools slash relay dot J S double dash format jason"),
    ("command", "uv run pytest dash q tests slash test underscore relay dot rb",
     "U V run pie test dash q tests slash test underscore relay dot R B"),
    ("", "Restart nginx, rerun pytest, then check the db, the logs, etc.",
     "Restart engine X, rerun pie test, then check the db, the logs, etc."),
]
BROKEN = [  # an authored line and the rule it breaks
    ("finance_billing", "Post the accrual of {money} after the dash in the memo.", "reserved word 'dash'"),
    ("finance_billing", "Post the accrual of {money} to ledger 7 before the close.", "only letters"),
    ("finance_billing", "Post the follow-up accrual of {money} before the close.", "only letters"),
    ("finance_billing", "Post the two {money} accruals before the close today.", "number word next to {money}"),
    ("finance_billing", "Send the wire of {money} {ref} before the cutoff today.", "two slots with no word"),
    ("finance_billing", "Call the vendor at {phone} about the late wire today.", "slot {phone} is not allowed"),
    ("contact_routing", "Transfer the caller to extension {ext} after the greeting.", "{ext} already says 'extension'"),
    ("healthcare_admin", "File {ref}, then {ref}, then {ref} and then {ref} with the chart.", "too many slots"),
    ("dense_mixed_stress", "Hold {ref} until the dock supervisor has signed today.", "at least two slots"),
    ("healthcare_admin", "Ask the nurse on ward B about the chart.", "single letter 'B'"),
    ("healthcare_admin", "Call them now.", "3 words, want 6-34"),
    ("healthcare_admin", "ask the nurse on the ward about the chart.", "starts in lowercase"),
]
SOUND = [
    ("healthcare_admin", "{ref} is the one I'd reopen, isn't it?"),
    ("contact_routing", "I can't reach a nurse, so try the front desk again."),
    ("dense_mixed_stress", "Ship {product}, bill {money} against {ref}, and page {acronym} before the cutoff."),
]

MARKS = {
    "dot": ".", "period": ".", "point": ".", "dash": "-", "hyphen": "-", "underscore": "_", "slash": "/",
    "backslash": "\\", "colon": ":", "at": "@", "equals": "=", "plus": "+", "star": "*", "asterisk": "*",
    "tilde": "~", "ampersand": "&",
}
PAIRS = {
    ("double", "dash"): "--", ("dash", "dash"): "--", ("double", "hyphen"): "--", ("two", "dashes"): "--",
    ("forward", "slash"): "/", ("question", "mark"): "?", ("open", "paren"): "(", ("close", "paren"): ")",
}
CASES = {
    "camel": lambda words: words[0] + "".join(word.title() for word in words[1:]),
    "pascal": lambda words: "".join(word.title() for word in words),
    "snake": "_".join,
    "kebab": "-".join,
}
RAISE = {("all", "caps"), ("all", "uppercase")}
LOWER = {"email_address", "url", "file_path", "code_symbol"}  # where spelled capitals write lowercase
VALUES = {word: n for n, word in enumerate(ONES)} | {word: 10 * n for n, word in enumerate(TENS, 2)} | {"oh": 0}
VALUES |= {word: n for n, word in enumerate(ORDINALS, 1)} | {"twentieth": 20, "thirtieth": 30}
COUNTING = {*VALUES, "double", "triple", "hundred", "thousand"}
STATES = {state: short for _, state, short in CITIES}
RESTATED = (
    r"not dash [a-z]", r"that is(?: [A-Z]){2,} at the end", r"capital(?: [A-Z]){2,}", "all lowercase", "no spaces",
    "all one word", "underscore, not hyphen", "(?:dash|hyphen), not underscore", "that is zero, not the letter O",
    "that is the letter O, not zero", "not single dash",
)


def digits_of(words: list[str]) -> str:
    """Number words as digits: a cardinal once `hundred` or `thousand` is said, otherwise read left to right, a
    tens word taking the unit after it."""
    if {"hundred", "thousand"} & set(words):
        total = part = 0
        for word in words:
            if word == "thousand":
                total, part = total + part * 1000, 0
            else:
                part = part * 100 if word == "hundred" else part + VALUES[word]
        return str(total + part)
    out, i = "", 0
    while i < len(words):
        if words[i] in ("double", "triple"):
            out, i = out + str(VALUES[words[i + 1]]) * (2 + (words[i] == "triple")), i + 2
        elif words[i] in TENS and i + 1 < len(words) and words[i + 1] != "oh" and 0 < VALUES[words[i + 1]] < 10:
            out, i = out + str(VALUES[words[i]] + VALUES[words[i + 1]]), i + 2
        else:
            out, i = out + str(VALUES[words[i]]), i + 1
    return out


def amount(words: list[str]) -> str:
    whole, _, decimals = " ".join(words).partition(" point ")
    return digits_of(whole.split()) + ("." + digits_of(decimals.split()) if decimals else "")


def pieces(kind: str, words: list[str]) -> list[tuple[str, str]]:
    """The script as written pieces, each a `mark`, a spelled `letter` or a `word`."""
    out, caps, i = [], False, 0
    while i < len(words):
        word, two = words[i], tuple(words[i : i + 2])
        if two in PAIRS or word in MARKS:
            mark = PAIRS.get(two) or MARKS[word]
            caps = caps and mark in "_-"
            out.append((mark, "mark"))
            i += 1 + (two in PAIRS)
        elif two in RAISE or word == "uppercase":
            caps, i = True, i + 1 + (two in RAISE)
        elif word in CASES and two[1:] == ("case",):
            j = i + 2
            while j < len(words) and words[j] not in MARKS and tuple(words[j : j + 2]) not in PAIRS:
                j += 1
            out.append((CASES[word](words[i + 2 : j]), "word"))
            i = j
        elif word in ("capital", "lowercase"):
            text = words[i + 1]
            assert len(text) > 1 or text.isupper() == (word == "capital"), "the cue contradicts the letter"
            text = text.capitalize() if word == "capital" else text.lower()
            out.append((text, "letter" if len(text) == 1 else "word"))
            i += 2
        elif word in COUNTING:
            j = i
            while j < len(words) and words[j] in COUNTING and tuple(words[j : j + 2]) not in PAIRS:
                j += 1
            out.append((digits_of(words[i:j]), "word"))
            i = j
        elif len(word) == 1 and word.isalpha():
            if words[i + 1 : i + 3] == ["as", "in"]:
                assert words[i + 3][0].upper() == word, "the `as in` word names another letter"
                i += 3
            text = word.lower() if kind in LOWER and not caps else word.upper() if caps else word
            out.append((text, "letter"))
            i += 1
        else:
            out.append((word.upper() if caps else word, "word"))
            i += 1
    return out


def joined(kind: str, parts: list[tuple[str, str]]) -> str:
    """No space between pieces, except in a command: between neighbouring words, before `--`, and before a `-`
    that a spelled letter follows."""
    if kind != "command":
        return "".join(text for text, _ in parts)
    out = ""
    for n, (text, role) in enumerate(parts):
        before = parts[n - 1] if n else None
        after = parts[n + 1][1] if n + 1 < len(parts) else ""
        if before and (
            (role != "mark" and before[1] != "mark" and not role == before[1] == "letter")
            or (text == "--" and (before[1] != "mark" or before[0] == "--"))
            or (text == "-" and before[1] != "mark" and after == "letter")
        ):
            out += " "
        out += text
    return out


def clock(words: list[str]) -> str:
    return f"{VALUES[words[0]]}:{digits_of(words[1:]) or '00'}"


def read(kind: str, script: str) -> str:
    """The one written value the script names under the documented conventions."""
    script, _, restated = script.partition(", ")
    assert not restated or any(re.fullmatch(pattern, restated) for pattern in RESTATED), f"unknown: {restated}"
    words = script.split()
    if kind in ("person_or_team_name", "domain_term"):
        return script
    if kind == "spelled_sequence":
        return " ".join(text if text.isdigit() else text.upper() for text, _ in pieces(kind, words))
    if kind == "date":
        return f"{words[0]} {words[1]}, {words[2]}"
    if kind == "postal_address":
        wide = " ".join(words[-3:-1]) in STATES
        state, rest = " ".join(words[-3 if wide else -2 : -1]), words[1 : -3 if wide else -2]
        unit = next(i for i, word in enumerate(rest) if word in entities.STYLES["address unit"][0])
        street, door, city = " ".join(rest[:unit]), " ".join(rest[unit : unit + 2]), " ".join(rest[unit + 2 :])
        return f"{words[0]} {street}, {door}, {city}, {STATES[state]} {words[-1]}"
    if kind == "time":
        spans = " ".join(words[:-3]).split(" to ")
        return f"{'-'.join(clock(span.split()) for span in spans)} {''.join(words[-3:-1])} {ZONES[words[-1]]}"
    if kind == "currency_amount":
        if "point" in words:
            return f"${amount(words[:-1])}"
        dollars, cents = " ".join(words[:-1]).split(" dollars ")
        return f"${digits_of(dollars.split())}.{int(digits_of(cents.removeprefix('and ').split())):02d}"
    if kind == "percentage":
        return amount(words[:-1]) + "%"
    if kind == "measurement":
        unit = max((name for name in UNITS if script.endswith(" " + name)), key=len)
        spans = script[: -len(unit) - 1].split(" to ")
        return f"{'-'.join(amount(span.split()) for span in spans)} {UNITS[unit]}"
    if kind == "plain_number":
        return digits_of(words)
    if kind == "phone_number":
        said = script.removeprefix("area code ")
        digits = digits_of(said.replace(" dash", "").split())
        groups = [digits_of(group.split()) for group in said.split(" dash ")] if "dash" in words else None
        return "-".join(groups or (digits[:3], digits[3:6], digits[6:]))
    if kind == "phone_extension":
        return "ext" + digits_of(re.sub("^(extension number|extension|ext|x) ", "", script).split())
    if kind == "port_number":
        words = words[words[0] == "port" :]
    text = joined(kind, pieces(kind, words))
    if kind == "url":  # a path segment of letters, a dash and digits is a record ID
        text = re.sub(r"(?<=/)[a-z]+-\d+(?=[/?]|$)", lambda found: found.group().upper(), text)
    if restated in ("all lowercase", "no spaces", "all one word"):
        assert text == text.lower() and " " not in text, "the restatement contradicts the value"
    return text


NAMED = [
    ("command", "git push origin relay dash vault double dash force dash with dash lease",
     "git push origin relay-vault --force-with-lease"),
    ("command", "tar dash x z f ledger dot tar dot gz", "tar -xzf ledger.tar.gz"),
    ("command", "npm run sync double dash double dash scope ledger", "npm run sync -- --scope ledger"),
    ("command", "make audit double dash tag Q R S dash four oh one seven", "make audit --tag QRS-4017"),
    ("cli_flag", "double dash skip dash cache, not dash s", "--skip-cache"),
    ("cli_flag", "dash capital K", "-K"),
    ("file_path", "src slash S S O slash 2031 underscore audit dot test dot ts", "src/sso/2031_audit.test.ts"),
    ("file_path", "capital C colon backslash vault backslash ledger dot csv", "C:\\vault\\ledger.csv"),
    ("environment_variable", "all caps ledger underscore U R L equals staging", "LEDGER_URL=staging"),
    ("code_symbol", "ledger dot camel case fetch open entry open paren close paren", "ledger.fetchOpenEntry()"),
    ("code_symbol", "capital vault capital signal", "VaultSignal"),
    ("code_symbol", "B as in bravo four F zero zero A", "b4f00a"),
    ("email_address", "D A R A dash H A L T O N at ledger harbor dot example dot org",
     "dara-halton@ledgerharbor.example.org"),
    ("url", "H T T P S colon slash slash docs dot relayvault dot example dot net slash parcel slash led dash four "
     "oh two question mark scope equals ledger ampersand limit equals two five",
     "https://docs.relayvault.example.net/parcel/LED-402?scope=ledger&limit=25"),
    ("ip_address", "one ninety two point one sixty eight point two oh four point ten slash twenty four",
     "192.168.204.10/24"),
    ("reference_id", "L E D dash twenty twenty six dash double four nine zero", "LED-2026-4490"),
    ("account_or_record_number", "star star star star three oh six eight", "****3068"),
    ("spelled_sequence", "K as in kilo E L 1 0 7", "K E L 1 0 7"),
    ("phone_number", "area code three one two five five five oh one four seven", "312-555-0147"),
    ("phone_number", "three one two dash five five dash oh one four seven", "312-55-0147"),
    ("phone_extension", "x seven oh two", "ext702"),
    ("port_number", "port eighty eighty", "8080"),
    ("currency_amount", "four thousand sixty dollars and seven cents", "$4060.07"),
    ("percentage", "nine point zero five percent", "9.05%"),
    ("measurement", "one twenty to one sixty milligrams per deciliter", "120-160 mg/dL"),
    ("plain_number", "seven hundred six", "706"),
    ("time", "twelve forty to one forty A M Mountain", "12:40-1:40 AM MT"),
    ("time", "seven A M Eastern", "7:00 AM ET"),
    ("postal_address", "5127 Halford Loop Unit K7 Santa Fe New Mexico 08731",
     "5127 Halford Loop, Unit K7, Santa Fe, NM 08731"),
]
OPEN = [  # scripts that do not name the value beside them
    ("cli_flag", "dash dash skip cache", "--skip-cache"),  # the inner hyphen is never said
    ("command", "terraform plan dash out equals plan", "terraform plan -out=plan"),  # a long option with one dash
    ("environment_variable", "ledger underscore host", "LEDGER_HOST"),  # nothing raises the case
    ("code_symbol", "fetch entry limit", "fetchEntryLimit"),  # no case is named
    ("reference_id", "L E D dash twenty three", "LED-203"),  # a tens word takes the unit after it
    ("url", "H T T P S colon slash slash docs dot example dot org slash widget dash four two",
     "https://docs.example.org/widget-42"),  # letters, dash, digits in a path are a record ID in capitals
]


@pytest.mark.parametrize(("kind", "script", "written"), NAMED)
def test_the_reader_follows_the_documented_conventions(kind, script, written):
    assert read(kind, script) == written


@pytest.mark.parametrize(("kind", "script", "written"), OPEN)
def test_a_script_that_leaves_its_value_open_reads_as_another(kind, script, written):
    assert read(kind, script) != written


@pytest.mark.parametrize(
    ("long", "variety", "wide", "prose"),
    [(False, 0.0, False, 0.0), (True, 0.0, False, 0.0), (False, 1.0, False, 0.0), (True, 1.0, False, 0.0),
     (False, 0.5, True, 0.2), (True, 0.5, True, 0.2)],
)
def test_every_script_names_exactly_its_written_value(long, variety, wide, prose):
    seen = set()
    for item in entities.generate(11, 1200 if long else 4000, long, variety, wide, prose):
        waiting = list(item["entities"])
        for sentence in item["sentences"]:
            written, script, a, b = sentence["canonical"], sentence["acoustic"], 0, 0
            while waiting:
                i, j = written.find(waiting[0]["canonical"], a), script.find(waiting[0]["acoustic"], b)
                if i < 0 or j < 0 or written[a:i] != script[b:j]:
                    break
                entity = waiting.pop(0)
                assert read(entity["type"], entity["acoustic"]) == entity["canonical"], entity
                assert not re.search(r"\b[A-Z] oh\b|\boh [A-Z]\b", entity["acoustic"]), "`oh` beside a letter"
                seen.add(entity["type"])
                a, b = i + len(entity["canonical"]), j + len(entity["acoustic"])
            assert written[a:] == script[b:], "the layers differ outside the entities"
            assert not re.search(r"\d", sentence["spoken"]), "a numeral is left for the synthesizer to guess"
        assert not waiting, "an entity is missing from its sentence"
        assert item["acoustic"] == " ".join(sentence["acoustic"] for sentence in item["sentences"])
    assert len(seen) == 26


def test_no_generated_word_is_a_name_the_conventions_reserve():
    """A sampled round trip misses a rare pool word such as `at`, which a script would read as a symbol."""
    reserved = {*MARKS, *COUNTING, *CASES, "capital", "lowercase", "uppercase"}
    reserved |= {word for pair in (*PAIRS, *RAISE) for word in pair}
    heads = [word[:3] for word in entities.WORDS]  # an identifier or a path may start with the head of a word
    pools = (entities.WORDS, heads, entities.DIRS, entities.EXTENSIONS, entities.BRANCHES, entities.SUBDOMAINS)
    assert not reserved & {word for pool in pools for word in pool}


@pytest.mark.parametrize(("long", "wide"), [(False, False), (True, False), (False, True), (True, True)])
def test_each_mode_keeps_its_size(long, wide):
    mode = entities.LONG if long else entities.SHORT
    for item in entities.generate(5, 500, long, 0.3, wide):
        assert min(mode["entities"]) <= len(item["entities"]) <= max(mode["entities"])
        assert mode["seconds"][0] <= len(item["acoustic"].split()) / entities.RATE <= mode["seconds"][1]


def test_a_numeral_is_read_out_as_itself():
    voice = entities.Voice(random.Random(3), False, "technical_it_dev")
    for _ in range(4000):
        numeral = str(voice.rng.randint(0, 10 ** voice.rng.randint(1, 11) - 1)).zfill(voice.rng.randint(1, 3))
        assert digits_of(entities.read_out(voice, numeral).split()).zfill(len(numeral)) == numeral
        assert digits_of(entities.read_out(voice, numeral, "single").split()) == numeral
    for day in range(1, 32):
        assert digits_of(entities.read_out(voice, str(day), "day").split()) == str(day)
    for year in range(1990, 2040):
        assert digits_of(entities.read_out(voice, str(year), "year").split()) == str(year)


def test_a_seed_fixes_the_items_in_any_process(tmp_path):
    items = entities.generate(7, 60, variety=0.5)
    assert items == entities.generate(7, 60, variety=0.5)
    assert items[:25] == entities.generate(7, 25, variety=0.5)
    assert len({item["id"] for item in items}) == 60
    assert [item["acoustic"] for item in items] != [item["acoustic"] for item in entities.generate(8, 60, variety=0.5)]
    outputs = []
    for hash_seed in ("1", "2"):
        output = tmp_path / f"{hash_seed}.jsonl"
        command = [sys.executable, str(SCRIPT), "--seed", "7", "--count", "40", "--long", "--output", str(output)]
        subprocess.run(command, check=True, env={**os.environ, "PYTHONHASHSEED": hash_seed}, capture_output=True)
        outputs.append(output.read_bytes())
    assert outputs[0] == outputs[1]


@pytest.mark.parametrize(("settings", "digest"), PINNED)
def test_without_natural_a_seed_writes_the_bytes_it_always_wrote(carriers, settings, digest):
    lines = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in entities.generate(*settings))
    assert hashlib.sha256(lines.encode()).hexdigest() == digest


@pytest.mark.parametrize(("domain", "line", "rule"), BROKEN)
def test_a_line_that_breaks_an_authors_rule_is_named(domain, line, rule):
    assert any(rule in fault for fault in entities.faults(domain, line))


@pytest.mark.parametrize(("domain", "line"), SOUND)
def test_a_sound_line_has_no_fault(domain, line):
    assert not list(entities.faults(domain, line))


def test_a_problem_names_its_line_of_the_file(tmp_path):
    path = tmp_path / "healthcare_admin.txt"
    trays = "red blue gray tan top low end".split()
    path.write_text(
        "# drafts\n\n"
        "Move the visit for {ref} to the afternoon clinic.\n"
        "The pharmacy has the dash board up again today.\n"
        "MOVE THE VISIT FOR {ref} TO THE AFTERNOON CLINIC.\n"
        f"{entities.CONTEXT['healthcare_admin'][0]}\n"
        + "".join(f"Please check the {tray} tray before the morning round.\n" for tray in trays)
    )
    *_, problems, _ = entities.review(path)
    assert "  line 4: reserved word 'dash': The pharmacy has the dash board up again today." in problems
    assert any(problem.startswith("  line 5: duplicate") for problem in problems)
    assert any(problem.startswith("  line 6: already in entities.py") for problem in problems)
    assert "  7 lines open with 'please check', at most 6" in problems
    assert "  2 templates, want at least 170" in problems
    checked = subprocess.run([sys.executable, str(SCRIPT), "check", str(path)], capture_output=True, text=True)
    assert checked.returncode == 1 and "  line 4: reserved word 'dash'" in checked.stdout


@pytest.mark.parametrize("domain", entities.DOMAINS)
def test_the_committed_carrier_file_passes_the_check(domain):
    *_, problems, _ = entities.review(entities.CARRIERS / f"{domain}.txt")
    assert not problems, "\n".join(problems)


def small_carriers(directory):
    """Eight carrier files of two templates and six context sentences, in words no built-in sentence uses."""
    for domain, (one, two, *_) in entities.SLOTS.items():
        (directory / f"{domain}.txt").write_text(
            f"The zebra ledger lists {{{one}}} beside {{{two}}} for the quarry gate.\n"
            f"Leave {{{one}}} with the lighthouse keeper once {{{two}}} has cleared.\n"
            "A heron watched the quarry while the tide went out again.\n"
            "Nobody at the lighthouse has seen the zebra ledger since noon.\n"
            "We keep the lantern lit so the ferry can find the pier.\n"
            "The orchard crew will bring the ladders back after the harvest supper.\n"
            "Somebody should oil the windmill hinges before the autumn storms arrive.\n"
            "The beekeeper asked us to stay off the meadow path until dusk.\n"
        )


@pytest.fixture
def carriers(tmp_path, monkeypatch):
    """Small carrier files in place of the authored ones, with the breadth a whole file must reach waived."""
    small_carriers(tmp_path)
    monkeypatch.setattr(entities, "CARRIERS", tmp_path)
    monkeypatch.setattr(entities, "BREADTH", {**dict.fromkeys(entities.BREADTH, 0), "share": 1.0, "openers": 6})
    return tmp_path


def test_wide_adds_the_authored_sentences_under_ids_of_its_own(carriers):
    wide, narrow = entities.generate(3, 400, wide=True), entities.generate(3, 400)
    assert all(item["id"].startswith("short-w-s3-") for item in wide)
    assert not {item["id"] for item in wide} & {item["id"] for item in narrow}
    text = " ".join(item["canonical"] for item in wide)
    assert "lighthouse keeper" in text and "heron" in text and "zebra" not in " ".join(i["canonical"] for i in narrow)
    assert any(line in text for lines in entities.CONTEXT.values() for line in lines)
    assert wide == entities.generate(3, 400, wide=True) and wide[:90] == entities.generate(3, 90, wide=True)


def test_wide_refuses_a_carrier_file_that_breaks_a_rule(carriers, monkeypatch):
    with (carriers / "finance_billing.txt").open("a") as file:
        file.write("Put a dash before the total on the cover sheet.\n")
    with pytest.raises(ValueError, match=r"finance_billing\.txt breaks the carrier rules:\n  line 9: reserved word"):
        entities.generate(1, 5, wide=True)
    monkeypatch.undo()
    monkeypatch.setattr(entities, "CARRIERS", carriers)
    with pytest.raises(ValueError, match="2 templates, want at least 170"):
        entities.generate(1, 5, wide=True)


def test_a_prose_item_holds_context_sentences_only(carriers):
    items = entities.generate(5, 600, prose=0.25)
    plain = [item for item in items if not item["entities"]]
    assert 0.18 < len(plain) / len(items) < 0.32
    assert all("-p25-" in item["id"] for item in items)
    for item in plain:
        assert 2 <= len(item["sentences"]) <= 4 and 5 <= item["seconds"] <= 25
        assert all(part["canonical"] == part["acoustic"] == part["spoken"] for part in item["sentences"])
        assert {part["canonical"] for part in item["sentences"]} <= set(entities.CONTEXT[item["domain"]])
    for item in entities.generate(5, 80, long=True, wide=True, prose=1.0):
        assert not item["entities"] and 35 <= item["seconds"] <= 120
    with pytest.raises(ValueError, match="need wide"):
        entities.generate(5, 10, long=True, prose=0.5)


def test_half_the_sentences_of_a_long_wide_item_carry_no_value():
    context = entities.authored()[1]
    items = entities.generate(2, 800, long=True, wide=True)
    parts = [(item["domain"], part["canonical"]) for item in items for part in item["sentences"]]
    assert 0.45 < sum(written in context[domain] for domain, written in parts) / len(parts) < 0.58


def test_the_authored_files_give_the_same_wide_items_in_any_process(tmp_path):
    outputs = []
    for hash_seed in ("1", "2"):
        output = tmp_path / f"{hash_seed}.jsonl"
        command = [sys.executable, str(SCRIPT), "--seed", "7", "--count", "60", "--wide", "--prose", "0.3", "--natural"]
        subprocess.run([*command, "--output", str(output)], check=True, capture_output=True,
                       env={**os.environ, "PYTHONHASHSEED": hash_seed})
        outputs.append(output.read_bytes())
    assert outputs[0] == outputs[1]


@pytest.mark.parametrize(("kind", "text", "said"), SAID)
def test_a_natural_speaker_says_a_word_as_people_do(kind, text, said):
    voice = entities.Voice(random.Random(0), False, "technical_it_dev", "one speaker")
    assert entities.pronounce(voice, kind, text) == said


@pytest.mark.parametrize(
    "settings",
    [(21, 600, False, 0.3), (22, 150, True, 0.3), (23, 800, False, 0.3, True, 0.15), (24, 150, True, 0.3, True, 0.1)],
)
def test_natural_changes_the_spoken_layer_and_the_id_alone(settings):
    plain, natural = entities.generate(*settings), entities.generate(*settings, natural=True)
    changed = 0
    for a, b in zip(plain, natural, strict=True):
        assert "-n-" in b["id"] and b["id"].replace("-n-", "-") == a["id"]
        assert all(a[key] == b[key] for key in a.keys() - {"id", "spoken", "sentences"})
        for one, other in zip(a["sentences"], b["sentences"], strict=True):
            assert (one["canonical"], one["acoustic"]) == (other["canonical"], other["acoustic"])
            assert not re.search(r"\d", other["spoken"]), "a numeral is left for the synthesizer to guess"
        assert b["spoken"] == " ".join(part["spoken"] for part in b["sentences"])
        changed += a["spoken"] != b["spoken"]
    assert changed


def test_plurals_change_only_folder_and_route_words_and_in_every_layer_alike():
    assert [entities.plural(word) for word in ("claim", "box", "batch", "policy", "day", "access", "billing")] == [
        "claims", "boxes", "batches", "policies", "days", "access", "billing"]
    settings = (31, 1500, False, 0.3, True, 0.15)
    plain, many = entities.generate(*settings), entities.generate(*settings, plurals=True)
    layers, kinds = ("canonical", "acoustic", "spoken"), Counter()
    for a, b in zip(plain, many, strict=True):
        assert "-m-" in b["id"] and b["id"].replace("-m-", "-") == a["id"]
        assert all(a[key] == b[key] for key in a.keys() - {"id", *layers, "entities", "sentences"})
        changed = set()
        for layer in layers:  # the same words but for plurals, and the same plurals in every layer
            words = list(zip(re.findall("[A-Za-z]+", a[layer]), re.findall("[A-Za-z]+", b[layer]), strict=True))
            assert all(one == other or other == entities.plural(one) for one, other in words)
            changed.add(tuple(other for one, other in words if one != other))
        assert len(changed) == 1
        kinds.update(one["type"] for one, other in zip(a["entities"], b["entities"], strict=True) if one != other)
    assert set(kinds) == {"url", "file_path", "command"}


def test_hosts_change_only_host_labels_and_a_natural_speaker_says_their_two_words():
    entities.host_words.cache_clear()  # another test may have read smaller carrier files
    words = set(entities.host_words())
    assert len(words) > 1000 and not words & (entities.RESERVED | set(entities.ONES) | {"the", "and", "period"})
    settings = (33, 1500, False, 0.3, True, 0.15, True, True)  # wide, natural and plural items
    plain, wide = entities.generate(*settings), entities.generate(*settings, hosts=True)
    kinds = Counter()
    for a, b in zip(plain, wide, strict=True):
        assert "-h-" in b["id"] and b["id"].replace("-h-", "-") == a["id"]
        for one, other in zip(a["entities"], b["entities"], strict=True):
            kinds[one["type"]] += one != other
            if one != other and one["type"] == "url":
                label = other["canonical"].split(".")[1]
                cuts = [n for n in range(3, len(label) - 2) if label[:n] in words and label[n:] in words]
                assert f" {label} " in other["acoustic"]  # written as one label, said as its two words
                assert any(f" {label[:n]} {label[n:]} " in b["spoken"] for n in cuts), b["spoken"]
    assert {kind for kind, count in kinds.items() if count} == {"url", "email_address"} and kinds["url"] > 20
    entities.host_words.cache_clear()


def test_apart_parts_only_a_urls_host_label_and_its_script_names_the_same_value():
    settings = (33, 1500, False, 0.3, True, 0.15, True, True, True)  # wide, natural, plural and host items
    whole, apart = entities.generate(*settings), entities.generate(*settings, apart=True)
    parted = 0
    for a, b in zip(whole, apart, strict=True):
        assert "-a-" in b["id"] and b["id"].replace("-a-", "-") == a["id"]
        assert all(a[key] == b[key] for key in a.keys() - {"id", "acoustic", "spoken", "entities", "sentences"})
        for one, other in zip(a["entities"], b["entities"], strict=True):
            assert (one["type"], one["canonical"]) == (other["type"], other["canonical"])
            if one["type"] != "url":
                assert one == other
                continue
            label = one["canonical"].split("/")[2].split(".")[1]
            assert f" {label} " in one["acoustic"] and f" {label} " not in other["acoustic"]
            assert other["acoustic"].replace(" ", "") == one["acoustic"].replace(" ", "")
            assert read("url", other["acoustic"]) == other["canonical"]
            parted += 1
        for layer in ("acoustic", "spoken"):  # the same letters, and a natural speaker already said the two words
            assert b[layer].replace(" ", "") == a[layer].replace(" ", "")
            assert b[layer] == " ".join(sentence[layer] for sentence in b["sentences"])
        assert a["spoken"] == b["spoken"]
    assert parted > 50
    entities.host_words.cache_clear()


def test_an_id_alone_gives_its_item_whatever_run_it_came_from():
    runs = [entities.generate(41, 30, variety=0.3), entities.generate(42, 30, True, 0.5, True, 0.1, True),
            entities.generate(43, 30, False, 0.3, True, 0.15, True, True, True, True)]
    mixed = [item for trio in zip(*runs, strict=True) for item in trio]
    assert entities.named(item["id"] for item in mixed) == mixed
    with pytest.raises(ValueError, match="not an item id"):
        entities.named(["short-s41-v30-7"])
    entities.host_words.cache_clear()


def test_a_natural_spoken_layer_holds_no_word_of_the_tables():
    misread = entities.PROGRAMS.keys() | entities.CODES.keys()
    items = entities.generate(25, 3000, variety=0.3, natural=True) + entities.generate(25, 300, True, 0.3, natural=True)
    for item in items:
        assert not misread & set(entities.ALPHA.findall(item["spoken"])), item["spoken"]


def test_a_natural_speaker_says_a_word_one_way_and_speakers_differ():
    heard = Counter()
    for speaker in range(200):
        voice = entities.Voice(random.Random(0), False, "technical_it_dev", f"speaker {speaker}")
        said = entities.pronounce(voice, "command", "python relay dot py vault dot py double dash output ledger dot py")
        ways = set(re.findall(r"dot (P Y|pie)", said))
        assert len(ways) == 1, said
        heard.update(ways)
    assert heard["P Y"] > heard["pie"] > 0


def test_every_natural_reading_names_letters_as_spaced_capitals():
    """The voices' front end reads a lone capital as a letter name and any longer word as a word."""
    for ways in (*entities.PROGRAMS.values(), *entities.CODES.values()):
        for way in ways:
            assert all(word.islower() or (len(word) == 1 and word.isupper()) for word in way.split()), way
