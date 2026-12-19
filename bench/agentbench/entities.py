"""Dictated utterances with exact written values, for training on dictated structure and for round-trip tests.

    uv --no-config run --project bench python bench/agentbench/entities.py --seed 1 --count 1000 --output FILE.jsonl

An item is a few authored sentences of one workplace domain with random values in their slots: letters, digits,
invented names and generic words, never a benchmark value. It has three layers, also split by sentence so a long
item can be synthesized one sentence at a time. `canonical` is the written text, in the conventions of the
VoiceCodeBench `reference` layer. `acoustic` is the script, in the conventions of its `acoustic` layer: the
transcript a recognizer is trained to write. `spoken` is the script with every numeral read out, for a
synthesizer. Carrier text is the same in all three, and `entities` lists the values in order. An item's `id`
seeds it, so the same seed and settings give the same items in any process and any count.

`--natural` changes the `spoken` layer alone: it says the words that are not pronounced as written the way people
do. A synthesizer shown `pytest`, `kubectl` or `etc` reads a word of its own, and names the letters of `ts` in one
breath. A natural item says each such word one way, drawn from `PROGRAMS` and `CODES`: a tool name anywhere, an
extension, a directory or a short command word inside a value. In a URL or a file path, three letters before a
dash or an underscore and a number are a record prefix, spelled unless they are one of `EVERYDAY`, and in a URL a
label of two nouns is said as two words. Letters are spaced capitals, which the voices' front end reads one by
one. A natural id says `-n`. Its item is drawn as the one whose id lacks it, so every other field is that item's.

`--plurals` writes folders and routes in the plural as often as not: `incidents slash GHV dash 1425`,
`tests slash claims slash`. Without it every such word is a singular noun, and a recognizer trained on the scripts
writes `incident slash`. The choice is drawn apart from the item's generator: a plural id says `-m`, and its item
is the one whose id lacks it but for those words, in all three layers.

`--hosts` draws the two words of a host label, in a URL and in an e-mail address, from `host_words`: the lowercase
words of the carrier files of three to seven letters, without their most frequent, which are function words.
Without it both come from the 400 nouns of `WORDS`, and a recognizer trained on those labels hears `dot` in a label
that ends in `dock`. A host id says `-h`; the draw is apart from the item's generator, as for `--plurals`.

`--apart` writes a URL's host label as its two words, in `acoustic` and in `spoken`: `dot tool harbor dot`, as the
script of an e-mail address always wrote a compound domain. The parts join by the conventions below, so the script
names the same value, and the leaderboard's alignment merges the two words. A recognizer trained on the one-word
label writes an unseen label as pieces of no word: `twoharbard`. An apart id says `-a`, and its item is the one
whose id lacks it but for those labels: its length is still counted with one-word labels.

`--wide` adds the authored sentences of `carriers/<domain>.txt` to the built-in tables: one sentence per line, a
template when it holds a `{slot}`, otherwise a context sentence. Half the sentences of a long wide item carry no
value, as in the dev recordings, and a third of a short one. A wide id says `-w`, and its item also depends on
the carrier files. Without `--wide` the output for a seed never changes. `--prose` is the share of items that
hold no value at all, only context sentences of one domain: two to four, or seven to twelve with `--long`, where
fewer cannot fill 35 s. Their run's ids say `-p` and the share. `entities.py check [FILE ...]` prints each carrier
file's counts and digest and what breaks the authors' rules in it, by line (`faults`, `review`); `--wide` refuses a
file that breaks one.

`STYLES` holds every wording choice with two weight columns. The first is the count of that wording in the dev
scripts, or an estimate where dev has no case. The default speaker draws from it. `variety` is the share of items
from a freer speaker, who draws from the second column: hyphen, period, point, forward slash and backslash, paired
and doubled digits, `as in` letters, capital and lowercase cues, and more restatements.

Script conventions. Given its entity type, a script names one written value:
- A word or numeral with no rule below is written as it stands, in its own case: `kubectl`, `HEAD`, `v3`, `2031`.
- Symbols are named: dot . dash - underscore _ slash / colon : at @ equals = plus + star * tilde ~ question mark ?
  ampersand & double dash -- open paren ( close paren ). The freer speaker also says hyphen, period, point,
  forward slash, backslash, asterisk, dash dash, double hyphen and two dashes.
- Parts join with no space, so `ledger harbor` in an e-mail domain is one label. In a command a space parts two
  neighbouring words, precedes `double dash`, and precedes a `dash` that single letters follow, which is a short
  flag. The generator never writes a long option with one dash, nor an argument that begins with another symbol
  after the first word.
- Digits said one by one are number words. `oh` stands for at most one zero of a value and never touches a
  spelled letter. The freer speaker also pairs digits (`forty two`) and says `double` and `triple`.
- Letters said one by one are spaced capitals. They write capitals, but lowercase in an e-mail address, a URL, a
  file path and a code symbol. A letter the script writes in lowercase stays so: `dash k`. `capital` and
  `lowercase` set one letter or one initial. An `as in` word repeats its letter.
- `all caps` raises what follows until a symbol other than underscore and dash. `camel case`, `pascal case`,
  `snake case` and `kebab case` join the words that follow until the next symbol.
- In a URL path, letters, a dash and digits are a record ID in capitals. Every other URL word is lowercase.
- Amounts, percentages, measurements and plain numbers are number words. `point` precedes decimals said one by
  one, `to` writes a range dash, and `UNITS` and `ZONES` give the written unit and time zone.
- Dates and addresses keep their numerals. The written date adds a comma; the written address adds commas and
  the state abbreviation of `CITIES`.
- A phone number is ten digits, written 3-3-4, or as the spoken dashes divide it; `area code` writes nothing.
  `extension`, `extension number`, `ext` and `x` all write `ext`. `port` precedes a port and writes nothing.
- After a comma the speaker may restate part of the form: `double dash scope, not dash s`, or `capital S S O` for
  letters the script spelled. The value stands.
"""

import argparse
import functools
import hashlib
import json
import math
import random
import re
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from string import ascii_uppercase
from typing import NamedTuple

RATE = 2.13  # script words per second of audio over the dev recordings
DOMAINS = {  # dev recordings per domain
    "contact_routing": 14, "education_workplace": 7, "finance_billing": 15, "healthcare_admin": 8,
    "legal_insurance_government": 10, "retail_logistics_order": 16, "technical_it_dev": 14, "dense_mixed_stress": 7,
}
# Entities per item: dev counts for the long mode, where the dense domain holds seven or eight. A dense carrier
# has two or three slots. `context` is the number of sentences without a value beside the built-in templates and
# `wide` beside the authored ones, where enough exist to repeat rarely: half of a long item as in a dev recording,
# a third of a short one, since more would crowd values out of 25 s. `prose` is the range of sentences in an item
# without a value.
SHORT = {
    "entities": {1: 8, 2: 8, 3: 3, 4: 1}, "dense": {2: 8, 3: 6, 4: 2}, "context": {0: 7, 1: 3},
    "wide": {0: 3, 1: 5, 2: 2}, "prose": (2, 4), "seconds": (5, 25),
}
LONG = {
    "entities": {4: 37, 5: 24, 6: 4, 7: 5, 8: 2}, "dense": {7: 3, 8: 4}, "context": {2: 2, 3: 5, 4: 3},
    "wide": {3: 2, 4: 4, 5: 3, 6: 1}, "prose": (7, 12), "seconds": (35, 120),
}

ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen"
).split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
ORDINALS = (
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
    "fifteenth sixteenth seventeenth eighteenth nineteenth"
).split()
MONTHS = "January February March April May June July August September October November December".split()
SYMBOLS = {
    ":": "colon", "@": "at", "=": "equals", "+": "plus", "~": "tilde", "_": "underscore", "?": "question mark",
    "&": "ampersand", "\\": "backslash", "(": "open paren", ")": "close paren",
}
VARIED = {"-": "dash", "--": "double dash", "/": "slash", "*": "star"}  # symbols the freer speaker renames
AS_IN = dict(zip(ascii_uppercase, (
    "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec "
    "romeo sierra tango uniform victor whiskey xray yankee zulu"
).split(), strict=True))
ZONES = {"Pacific": "PT", "Mountain": "MT", "Central": "CT", "Eastern": "ET"}
UNITS = {
    "milligrams": "mg", "milliliters": "mL", "micrograms": "mcg", "kilograms": "kg", "pounds": "lb", "ounces": "oz",
    "millimoles per liter": "mmol/L", "milligrams per deciliter": "mg/dL", "grams per deciliter": "g/dL",
    "centimeters": "cm", "milliseconds": "ms", "gigabytes": "GB", "megabytes": "MB", "inches": "inches",
    "tablets": "tablets", "seconds": "seconds", "minutes": "minutes", "hours": "hours", "days": "days",
    "weeks": "weeks", "months": "months",
}
DOMAIN_UNITS = {
    "healthcare_admin": "milligrams milliliters micrograms kilograms tablets days minutes weeks".split()
    + ["millimoles per liter", "milligrams per deciliter", "grams per deciliter"],
    "retail_logistics_order": "inches pounds ounces kilograms centimeters days".split(),
    "technical_it_dev": "milliseconds seconds minutes gigabytes megabytes hours".split(),
    "dense_mixed_stress": "milliseconds minutes gigabytes pounds days hours".split(),
}
OH = {  # share of dev values with a zero that say `oh` once, shrunk toward the pooled 0.22
    "phone_number": 0.38, "account_or_record_number": 0.32, "ip_address": 0.30, "command": 0.30,
    "phone_extension": 0.27, "port_number": 0.24, "product_code": 0.21, "reference_id": 0.09,
}

# Wording choices as {style: weight}: the dev column, then the freer speaker's where it differs.
STYLES: dict[str, tuple[dict, dict | None]] = {
    "dash": ({"dash": 1}, {"dash": 70, "hyphen": 30}),
    "double dash": ({"double dash": 1}, {"double dash": 55, "dash dash": 35, "double hyphen": 5, "two dashes": 5}),
    "dot": ({"dot": 1}, {"dot": 90, "period": 10}),
    "version dot": ({"dot": 1}, {"dot": 65, "point": 35}),
    "slash": ({"slash": 1}, {"slash": 75, "forward slash": 25}),
    "star": ({"star": 1}, {"star": 80, "asterisk": 20}),
    "caps": ({"all caps": 1}, {"all caps": 60, "all uppercase": 25, "uppercase": 15}),
    "digits": ({"single": 1}, {"single": 55, "paired": 25, "doubled": 20}),
    "letters": ({"plain": 1}, {"plain": 80, "as in": 20}),
    "octets": ({"single": 10}, {"single": 55, "number": 45}),
    "camel": ({"camel case": 5}, {"camel case": 80, "capital": 20}),
    "pascal": ({"pascal case": 1}, {"pascal case": 60, "capital": 40}),
    "snake": ({"underscore": 5}, {"underscore": 70, "snake case": 30}),
    "kebab": ({"dash": 1}, {"dash": 75, "kebab case": 25}),
    "short flag": ({"plain": 1}, {"plain": 60, "cued": 40}),
    "path form": ({"posix": 1}, {"posix": 9, "windows": 1}),
    "email local": ({"dot": 6, "dash": 5, "tag": 3, "role": 2}, None),
    "email letters": ({"spelled": 16}, {"spelled": 60, "words": 40}),
    "email domain": ({"hyphenated": 7, "compound": 8, "single": 1}, None),
    "email tail": ({"example": 14, "own": 2}, None),
    "phone": (
        {"dashed": 7, "plain": 4, "area code": 6},
        {"dashed": 4, "plain": 6, "area code": 4, "doubled": 3, "paired": 3},
    ),
    "extension": ({"extension": 4, "extension number": 2, "ext": 2, "x": 2}, None),
    "name": ({"organisation": 3, "function": 2, "person": 2}, None),  # dev names no person as an entity
    "address unit": ({"Suite": 7, "Unit": 3, "Floor": 3, "Dock": 1}, None),
    "url path": ({"id": 11, "id then word": 4, "words": 3, "number": 2}, None),
    "flag": ({"two words": 7, "one word": 1, "short": 1, "camel": 1, "value": 1}, None),
    "path stem": ({"word": 3, "dashed": 4, "underscored": 4, "numbered": 3, "id": 1}, None),
    "reference_id": ({
        "L-L-D": 17, "L-D-D": 5, "L-L-D-D": 4, "L-D": 3, "L-D-L": 3, "L-M-D": 3, "L-D-M": 2, "M-L-D": 2,
        "L-L-M": 1, "L-M-M-D": 1, "L-L-L-D": 1, "D-D-D-D-D": 1,
    }, None),
    "product_code": ({"L-M-D": 12, "L-L-D": 10, "L-D-D-D": 2, "L-D": 2, "L-M": 2}, None),
    "account_or_record_number": ({
        "L-L-D": 6, "L-D-D": 2, "masked": 1, "L-M-L-D": 1, "L-L-D-D": 1, "L-L-M": 1, "L-D-L": 1, "L-D": 1,
    }, None),
    "acronym": ({"letters": 12, "letters digits": 10, "two parts": 2, "word part": 1}, None),
    "course": ({"L-D": 2, "L-M": 2}, None),
    "currency": ({"and cents": 28}, {"and cents": 70, "cents": 20, "point": 10}),
    "percentage": ({"one": 14, "two": 3, "three": 1, "whole": 2}, None),
    "measurement": ({"whole": 8, "decimal": 5, "range": 2}, None),
    "hundreds": ({"cardinal": 3, "paired": 1}, None),
    "number": ({1: 4, 2: 7, 3: 6, 4: 4}, None),
    "number 2": ({"cardinal": 6, "single": 1}, None),
    "number 3": ({"cardinal": 5, "single": 1}, None),
    "number 4": ({"single": 4}, {"single": 40, "cardinal": 40, "paired": 20}),
    # How a numeral of the script is read aloud: estimates, since a script does not say.
    "day": ({"ordinal": 7, "cardinal": 3}, None),
    "year": ({"paired": 17, "thousand": 3}, None),
    "numeral 3": ({"single": 5, "paired": 3, "cardinal": 2}, None),
    "numeral 4": ({"paired": 6, "single": 4}, None),
}
LETTER_RUN = {3: 35, 4: 12, 2: 12, 5: 4, 1: 4}  # dev lengths of an identifier's letter and digit segments
DIGIT_RUN = {4: 35, 2: 9, 3: 9, 6: 2}
PRODUCT_HEADS = {"SKU": 10, "SN": 5, "LOT": 2, "BIN": 2, "MDL": 1, "ITM": 1, "KIT": 1, "": 6}
YEARS = {2026: 15, 2027: 6, 2025: 1, 2028: 1, 2029: 1}

WORDS = (  # generic nouns for identifiers, hosts and paths; none is a symbol name, a number word or a cue
    "access account adapter agent alert alias analytics anchor answer approval archive asset attachment "
    "audit author backlog backup badge balance banner barcode baseline basket batch beacon benefit billing binder "
    "blueprint board bonus booking bookmark bridge broker browser bucket budget buffer builder bulletin bundle "
    "cabinet cache calendar campaign canary candidate canvas cargo carrier carton cashier catalog census channel "
    "chapter charge chart checkout checkpoint circuit citation claim client clinic cluster cohort column comment "
    "compass compiler component config connector consent console container content context contract controller "
    "corridor counter coupon courier coverage crawler crate credit cursor customer cycle daemon dealer decoder "
    "delivery delta demand deposit depot design detail device dialog digest directory discount dispatch docket "
    "document domain donor draft drawer drift driver edge editor element emitter endpoint engine entry envelope "
    "escrow estimate event exchange expense export factory fallback feature fence fetch field figure filing filter "
    "finder firewall fixture fleet folder forecast formula frame freight funnel garden gateway gauge generator "
    "glossary grant graph grid group guard guide handler handoff harbor header heartbeat helper history hook "
    "horizon host image import incident index ingest insight inspector instance intake interval inventory invoice "
    "item journal keeper kernel keyboard kiosk label lane launcher layer layout lease ledger lender lesson library "
    "license limit lineage link listener listing loader lobby locker logger lookup machine mailbox manager "
    "manifest mapper margin marker market matrix meeting member memo menu merchant merger message meter metric "
    "milestone mirror mission mixer model module monitor mount network node notebook notice object observer "
    "office offset operator option order outbox outlet output owner package packet page pallet panel parameter "
    "parcel parser partner passport patch patient pattern payer payload payment payroll peer pension permit phase "
    "picker pilot pipeline planner platform plugin pocket pointer policy pool portal poster premium pricing "
    "printer probe process producer product profile program project prompt provider proxy publisher pump purchase "
    "quality query queue quota quote rack radar range ranking reader reason rebate receipt receiver recipe record "
    "reducer referral refund region registry relay release remedy render renewal rental repair replica reply "
    "report request rescue reserve resolver resource result retailer retry revenue review robot role room roster "
    "route router rule runner salary sample sandbox scale scanner scene schedule scheduler schema scope screen "
    "script search season section sector seller sender sensor sequence server service session setting shard shelf "
    "shift shipment signal signature site sketch slot snapshot socket solver sorter source speaker sponsor spool "
    "stack stage staging standard statement station status storage store story stream student studio subject "
    "subnet summary supply survey switch symbol sync table target tariff task team template terminal tester theme "
    "thread ticket tier timeout timer title token topic tower trace tracker trail trainer transfer transit tray "
    "treasury trend trial trigger truck trust tunnel tutor update upgrade upload usage user validator valve "
    "variant vault vector vendor venue view visit visitor volume voucher wallet warehouse watcher wave webhook "
    "weight wheel widget window wizard worker workflow writer yard zone"
).split()
NAME_HEADS = (
    "Al Bel Cal Dar El Fen Gar Hal Jor Kel Lor Mar Nor Pel Quin Ral Sel Tor Val Wen Yar Zel Bri Cor Dev Tam Vik "
    "Ash Lin Ros"
).split()
FIRST_TAILS = "a an en in on ia is o ya ra na la da ie".split()
LAST_TAILS = "son ley ford wick man den by ton ridge er ard ow ett ham worth field well more".split()
STREETS = "Avenue Drive Loop Way Lane Road Parkway Boulevard Street Court".split()
CITIES = [
    ("Denver", "Colorado", "CO"), ("Austin", "Texas", "TX"), ("Boise", "Idaho", "ID"), ("Madison", "Wisconsin", "WI"),
    ("Omaha", "Nebraska", "NE"), ("Tulsa", "Oklahoma", "OK"), ("Reno", "Nevada", "NV"), ("Tampa", "Florida", "FL"),
    ("Mobile", "Alabama", "AL"), ("Fargo", "North Dakota", "ND"), ("Dayton", "Ohio", "OH"),
    ("Albany", "New York", "NY"), ("Newark", "New Jersey", "NJ"), ("Provo", "Utah", "UT"), ("Salem", "Oregon", "OR"),
    ("Spokane", "Washington", "WA"), ("Fresno", "California", "CA"), ("Macon", "Georgia", "GA"),
    ("Durham", "North Carolina", "NC"), ("Lowell", "Massachusetts", "MA"), ("Peoria", "Illinois", "IL"),
    ("Tempe", "Arizona", "AZ"), ("Lansing", "Michigan", "MI"), ("Duluth", "Minnesota", "MN"),
    ("Topeka", "Kansas", "KS"), ("Helena", "Montana", "MT"), ("Nashua", "New Hampshire", "NH"),
    ("Santa Fe", "New Mexico", "NM"), ("Baton Rouge", "Louisiana", "LA"), ("Little Rock", "Arkansas", "AR"),
    ("Des Moines", "Iowa", "IA"), ("Sioux Falls", "South Dakota", "SD"), ("Cheyenne", "Wyoming", "WY"),
    ("Richmond", "Virginia", "VA"), ("Hartford", "Connecticut", "CT"), ("Dover", "Delaware", "DE"),
    ("Bangor", "Maine", "ME"), ("Biloxi", "Mississippi", "MS"), ("Columbia", "South Carolina", "SC"),
    ("Knoxville", "Tennessee", "TN"), ("Erie", "Pennsylvania", "PA"), ("Gary", "Indiana", "IN"),
    ("Joplin", "Missouri", "MO"), ("Lexington", "Kentucky", "KY"), ("Annapolis", "Maryland", "MD"),
    ("Juneau", "Alaska", "AK"), ("Hilo", "Hawaii", "HI"), ("Burlington", "Vermont", "VT"),
    ("Charleston", "West Virginia", "WV"), ("Providence", "Rhode Island", "RI"),
]
FUNCTIONS = [
    "billing escalations", "records intake", "account recovery", "claims review", "vendor onboarding",
    "platform support", "night dispatch", "benefits enrollment", "release engineering", "site reliability",
    "fraud review", "returns processing", "patient scheduling", "facilities dispatch", "payroll operations",
    "contract review", "identity services", "field service",
]
OFFICES = [
    "Client Services", "Legal Intake", "Partner Support", "Freight Desk", "Benefits Office", "Platform Team",
    "Care Team", "Trade Desk", "Claims Office", "Help Desk",
]
SUBDOMAINS = "status admin issues health tracking returns inventory warranty meetings docs billing support".split()
DIRS = "src lib app config tests scripts docs db internal cmd pkg services tools reports data assets deploy".split()
EXTENSIONS = "yaml toml json py ts tsx js rb go rs sh sql csv pdf xlsx md txt log conf lock html css swift".split()
INITIALISMS = "api sso cdn sdk tls dns url".split()
BRANCHES = "feature fix hotfix release chore bugfix spike".split()
COMMANDS = [
    "git checkout -b {w}/{w}-{w}", "git push origin {w}-{w} --force-with-lease", "git log --oneline -n {n}",
    "git rebase --onto main {w}/{w}", "git revert --no-edit HEAD~{d}", "git stash push -m {w}",
    "npm run {w} --{w} {w}", "npm install {w}-{w}@{d}.{m}.{m} --save-dev", "npm run {w} -- --{w} {w} --{w}-{w} {id}",
    "pnpm vitest run src/{w}/{w}.test.ts --coverage", "pnpm --filter {w} build", "yarn workspace {w} test --watch",
    "pytest tests/{w}/test_{w}.py -k {w} --maxfail={d}", "python scripts/{w}_{w}.py --{w} --{w} {w}",
    "uv run pytest -q tests/test_{w}.py", "kubectl get pods -n {w}", "kubectl rollout restart deployment/{w}-{w}",
    "kubectl drain node-{n} --dry-run={w}", "kubectl logs {w}-{w} --tail={n}",
    "docker run -p {port}:{n} --name {w} {w}:{d}.{m}", "docker compose up -d {w}",
    "docker build -t {w}:{w} services/{w}", "cargo test --release -p {w}", "cargo run --bin {w} -- --{w}",
    "make {w}-{w}", "helm upgrade {w} charts/{w} --set image.tag={d}.{m}.{m}", "rails db:migrate VERSION={stamp}",
    "node tools/{w}.js --format {ext}", "./{w}.sh --{w} {w}", "./scripts/{w}-{w}.sh --{w}-{w}", "ssh {w}@{ip}",
    "ip route add {ip}/{n} via {ip}", "ufw deny from {ip} to any port {port}", "psql -h {w}.internal -p {port} -d {w}",
    "grep -r -n {W} src/{w}", "tar -x -z -f {w}.tar.gz", "systemctl restart {w}-{w}.service",
    "gh pr checkout {n}", "gh run watch {n} --exit-status", "export {W}_{W}={w}", "{W}_{W}={w} npm run {w}",
    "chmod {n} config/{w}.toml", "head -n {n} logs/{w}.log", "tail -f logs/{w}.log", "pip install {w}=={d}.{m}.{m}",
    "bun test --timeout {n}", "deno task {w}", "swift test --filter {P}Tests", "go build -o {w} cmd/{w}/main.go",
    "iptables -A {W} -s {ip} -j {W} --comment {id}",
]
# How people say the script words that are not pronounced as written, by weight. A synthesizer shown the word reads
# a word of its own (`pytest` as "pie dist", `etc` as "et cetera") or names the letters in one breath. Letters are
# spaced capitals. A natural speaker says PROGRAMS so anywhere and CODES inside a value.
PROGRAMS = {word: {" ".join(word.upper()): 1} for word in "npm pnpm ssh scp ufw gh uv".split()} | {
    "kubectl": {"kube control": 5, "kube C T L": 3, "kube cuddle": 2},
    "systemctl": {"system control": 3, "system C T L": 2}, "chmod": {"C H mod": 3, "change mod": 1},
    "psql": {"P S Q L": 1, "P sequel": 1}, "iptables": {"I P tables": 1}, "pytest": {"pie test": 1},
    "vitest": {"vee test": 1, "vite test": 1}, "deno": {"dee no": 1}, "sudo": {"sue doo": 1},
    "nginx": {"engine X": 1}, "wget": {"W get": 1},
}
LETTERED = "ts tsx js rb rs sh md csv pdf html css xlsx gz pr db ip srv".split()
CODES = {word: {" ".join(word.upper()): 1} for word in LETTERED} | {
    "py": {"P Y": 4, "pie": 1}, "json": {"jason": 1}, "sql": {"S Q L": 3, "sequel": 2},
    "txt": {"T X T": 3, "text": 2}, "etc": {"E T C": 2, "et see": 1, "et cetera": 1},
    "src": {"S R C": 3, "source": 2}, "pkg": {"P K G": 3, "package": 2}, "cmd": {"C M D": 3, "command": 2},
}
# Three-letter heads of WORDS that are everyday words. A record prefix that is one of them is said; any other is
# spelled, as people spell a prefix that is no word.
EVERYDAY = frozenset(
    "age ale app arc bad ban bar bat bin bud bun cab cam can car cat con dev dig doc end env eve fig fin fir fix "
    "for fun his key lab lay led len lib log man map mat men met mix mod net nod not off opt out own pal pan par pat "
    "pay pen per pip pro pub ran red ref rep rev rob run sea set she sit sub sum tab tar tea the tie top tow use var "
    "war web win".split()
)
NOUNS = frozenset(WORDS)
ALPHA = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]+(?![A-Za-z0-9])")  # a word of letters alone
NUMBERED = re.compile(rf" (?:dash|hyphen|underscore) (?:\d|(?:{'|'.join(ONES[:10])}|oh)\b)")  # after a record prefix
TERMS = {
    "contact_routing": [
        "warm transfer queue", "priority callback window", "identity verification step", "overflow routing rule",
        "after hours escalation", "language line handoff", "duplicate contact merge", "callback retry policy",
    ],
    "education_workplace": [
        "hybrid lecture", "asynchronous lab section", "mandatory safety refresher", "new hire orientation track",
        "peer review workshop", "flexible office hours", "capstone advising session", "shared desk rotation",
    ],
    "finance_billing": [
        "prepaid expense amortization", "intercompany balance elimination", "unapplied cash suspense",
        "accrued liability true up", "foreign exchange revaluation", "bad debt allowance",
        "revenue recognition schedule", "vendor rebate accrual",
    ],
    "healthcare_admin": [
        "prior authorization renewal", "medication reconciliation review", "eligibility verification check",
        "referral loop closure", "discharge planning huddle", "claim denial appeal", "care gap outreach",
        "chart deficiency audit",
    ],
    "legal_insurance_government": [
        "subrogation recovery demand", "coverage position letter", "statute of limitations hold",
        "public records exemption", "reserve adjustment memo", "proof of loss review",
        "benefit redetermination notice", "lien release filing",
    ],
    "retail_logistics_order": [
        "cross dock transfer", "cycle count variance", "reverse logistics return", "backorder release wave",
        "carrier rate exception", "damaged freight claim", "safety stock buffer", "last mile reroute",
    ],
    "technical_it_dev": [
        "rolling restart", "blue green cutover", "connection pool drain", "schema backfill job",
        "certificate rotation window", "feature flag rollout", "cache warm up pass", "leader election timeout",
    ],
    "dense_mixed_stress": [
        "partial failover drill", "manual reconciliation pass", "staged traffic shift", "inventory freeze window",
        "emergency credit hold", "duplicate charge sweep", "degraded mode fallback", "priority incident bridge",
    ],
}

# Authored carrier sentences: instructions to an agent, one slot per value. No digits, no symbols.
TEMPLATES = {
    "contact_routing": [
        "Move this conversation to {team} and let them know the caller has been holding for a while.",
        "Update the callback number on the ticket to {phone} before the chat is closed.",
        "Send the written recap to {email} so they have it if the call drops.",
        "The name on the account is spelled {spelled}, so fix the contact card to match.",
        "If the main line rings out, dial {phone} and then enter {ext} at the menu.",
        "Change the mailing address on the profile to {address} and keep the billing address as it is.",
        "Route the escalation to {team}, and copy {email} on the handoff note.",
        "Schedule the callback for {window} and put it on the shared calendar.",
        "Search the directory for the spelling {spelled} and merge any duplicate contact you find.",
        "Forward the voicemail transcript to {email} and tag the case for {team}.",
        "Add {ext} as the desk line, because the front desk keeps transferring callers to the wrong floor.",
        "The courier needs the new drop location, so enter {address} in the delivery notes.",
        "Mark the queue as {acronym} and assign the next open agent.",
        "Try {phone} first, and only leave a message if nobody picks up after the greeting.",
        "Write the name down as {spelled} and attach the signed form to the case.",
        "Reply from the shared inbox and set the return address to {email}.",
        "The customer asked for a call back at {time}, so hold the ticket until then.",
        "Start a warm transfer to {team} and stay on until someone accepts it.",
        "Put {phone} in the urgent contact field and remove the old pager entry.",
        "Send the replacement badge to {address} and require a signature at the door.",
        "Her direct line is {phone}, and the greeting will ask for {ext}.",
        "Create a contact for the new vendor, with the last name spelled {spelled}.",
        "Draft a short apology addressed to {email} before the shift is over.",
        "Tag the conversation with {acronym} so it lands in the right overnight queue.",
        "Look up the caller under the spelling {spelled}, then confirm {phone} with them.",
        "Set the after hours forwarding rule to {ext} and test it once from the lobby phone.",
        "People keep misspelling my name, so enter it as {spelled} on the request.",
        "Mail the paper form to {address} and note the tracking details on the case.",
        "Copy {email} on the summary so the account owner sees the outcome.",
    ],
    "education_workplace": [
        "Book the training room for {date} and send the invite to the whole cohort.",
        "Move the orientation session to {time} so the remote staff can join.",
        "Attach the syllabus to course {course} and publish it to the student site.",
        "Look up employee record {account} and correct the department on the profile.",
        "Post the meeting link {url} in the calendar entry and remove the old one.",
        "File the facilities request under {ref} and mark it as waiting on parts.",
        "Label the session format as {term} so nobody books a second room.",
        "The registrar can be reached at {ext}, so add it to the welcome packet.",
        "Enroll the new hire in section {course} starting {date}.",
        "Send the completed timesheet to {email} before payroll closes.",
        "Reserve the lab for {window} and put the booking under {ref}.",
        "Update badge record {account} with the new building access.",
        "The instructor name on the roster should be spelled {spelled}.",
        "Schedule the safety refresher for {date} at {time}.",
        "Find certification request {ref} and attach the signed attendance sheet.",
        "Change the room on the invite to {course} and tell the front desk.",
        "Add the benefits enrollment deadline of {date} to the onboarding checklist.",
        "Check whether registration {ref} still shows a hold, and clear it if the fee was paid.",
        "Put the recording at {url} once the transcript has been reviewed.",
        "Tell the cohort the review block is {window}, and that attendance is recorded.",
        "Mark the module as {term} in the catalog and keep the credit hours unchanged.",
        "Find student record {account} and confirm the transfer credits posted.",
        "Send the room change notice to {email} and copy the department office.",
        "Maintenance ticket {ref} needs a follow up visit on {date}.",
        "Set the help desk line to {ext} on the classroom door sign.",
        "Order the replacement projector under equipment item {product} and bill it to the department.",
        "The assignment extension is {measure}, so move the due date to match.",
    ],
    "finance_billing": [
        "Post the adjustment of {money} to the vendor ledger and leave the invoice as it is.",
        "Apply a late fee of {percent} to the overdue balance and note it on the statement.",
        "Match the payment to invoice {ref} before you release the batch.",
        "Read {path} and check that the totals agree with the bank export.",
        "Recompute just the row that depends on {snake}, then show me the difference.",
        "Keep the terms on {acronym} and don't offer the early payment discount.",
        "Run the forecast with model {version} and compare it against last quarter.",
        "Book the entry as a {term} and attach the approval email.",
        "The refund should be {money}, not what the first receipt says.",
        "Raise the withholding rate to {percent} starting with the next pay run.",
        "Reconcile account {account} against the statement and flag anything over {money}.",
        "Export the journal to {path} and lock the books when it finishes.",
        "Apply {camel} so the sweep never exceeds {percent} of the balance.",
        "The position on the fund sheet is {number} shares, so correct the order ticket.",
        "The payee name on the wire should be spelled {spelled}.",
        "Set {env} to the sandbox bucket before you rerun the export.",
        "Rerun the matching job with {flag} and list the rows it couldn't match.",
        "Void payment run {ref} and reissue it for {money}.",
        "Bill the purchase to cost center {acronym} and keep the receipt with the claim.",
        "Split the invoice so {percent} goes to the equipment budget and the rest to operations.",
        "Check the accrual for {ref} and reverse it if the amount is still {money}.",
        "Update the tax table in {path} and bump the schema to {version}.",
        "Mark the account for {term} and leave last quarter untouched.",
        "The audit sample needs {number} invoices, pulled from the same vendor.",
        "Run {command} from the finance tools checkout and paste the summary here.",
        "Reissue the statement for account {account} with the corrected balance of {money}.",
        "Rename the mapping key to {snake} and rerun the month end checklist.",
    ],
    "healthcare_admin": [
        "Update the dose on the order to {measure} and leave the frequency as written.",
        "Move the follow up visit to {date} and send the reminder today.",
        "The provider name on the referral should be spelled {spelled}.",
        "Attach lab order {ref} to the chart and mark it as collected.",
        "Transfer the status update call to {ext} and note who answered.",
        "Correct the drug identifier to {product} on the claim line.",
        "Reschedule the intake appointment for {time} and confirm by text.",
        "Set the quantity on the prescription to {number} and keep the refills as they are.",
        "The reference range on the report should read {measure}, so fix the template.",
        "Record the result as {measure} and flag it for the nurse to review.",
        "The authorization runs for {measure}, so put the last day on the task.",
        "Find appointment {ref} and change the visit type to a phone check.",
        "Fax the records release by {date} and log the confirmation page.",
        "The wristband spells the patient name {spelled}, so match the chart to that.",
        "Schedule the infusion chair for {time} on {date}.",
        "Order {number} test kits under supply item {product}.",
        "Call the pharmacy desk at {ext} and ask them to hold the fill.",
        "Note the reading as {measure} and recalculate the dose from that.",
        "Finish referral {ref} once the specialist confirms the visit on {date}.",
        "The window before the draw is {measure}, so add that to the instructions.",
        "Enter the second reading as {measure} and keep the first one in the history.",
        "Update the discharge summary to show {measure} twice a day.",
        "Block the procedure room for {window} and release it if the consent isn't signed.",
        "Send the prior authorization packet under {ref} and set a reminder for {date}.",
        "Change the supply lot on the record to {product} and discard the old label.",
        "The interpreter line is {ext}, so add it to the appointment note.",
    ],
    "legal_insurance_government": [
        "Match claim {ref} to policy {account} before the pending flag comes off.",
        "The hearing is set for {date}, so file the notice today.",
        "Enter the settlement amount as {money} and leave the liability notes alone.",
        "Apply the deductible of {percent} to the repair estimate.",
        "Phone the case manager at {phone} and request a more legible copy of the form.",
        "Record the program as {acronym} on the back of the form.",
        "Set the household size to {few} and recalculate the benefit.",
        "Attach the missing {term} to the same review.",
        "Pull up docket {ref} and add the exhibit list.",
        "Renew policy {account} effective {date} at the same premium.",
        "The estimate on the adjuster note is {money}, so correct the payment request.",
        "File the appeal under {ref} before {date}.",
        "The coverage limit rises by {percent} at renewal, so update the summary page.",
        "Schedule the deposition for {time} and reserve the small conference room.",
        "Verify application {account} against the signed form and note any mismatch.",
        "Send the permit fee of {money} to the county and keep the receipt in the file.",
        "Mark the filing as {acronym} and route it to the compliance reviewer.",
        "The claimant listed {few} dependents, so correct the intake sheet.",
        "Add the endorsement under {ref} and reissue the declarations page.",
        "Log the call from {phone} and file it under matter {ref}.",
        "Change the effective date to {date} and waive the reinstatement fee of {money}.",
        "Tag the matter as {term} so it reaches the right examiner.",
        "Pull record {account} and confirm the lien was released.",
        "Request the police report for claim {ref} and note the incident date as {date}.",
        "The penalty rate is {percent}, applied from {date}.",
        "Finish inquiry {ref} once the agency confirms receipt.",
        "Link policy {account} to the household file and mark the old one as replaced.",
        "The benefit letter cites record {account}, so make the case file match.",
    ],
    "retail_logistics_order": [
        "Check stock for {product} and tell me how many are on the shelf.",
        "Set the carrier on the order to {acronym} and reprint the label.",
        "Load the tracking page {url} and see whether the parcel has moved since yesterday.",
        "The whiteboard tally says {number} units, so fix the cycle sheet.",
        "The recipient name on the label should be spelled {spelled}.",
        "Change the delivery address to {address} and hold the box until it validates.",
        "Create a return for {product} under reason {acronym}.",
        "The carton weighs {measure}, so move it to the freight queue.",
        "Refund {money} to the original card and settle the dispute.",
        "Reserve {number} units of {product} for the store transfer.",
        "Book the dock appointment for {window} and send the driver the gate instructions.",
        "Order {ref} is missing a scan, so check the last handoff.",
        "Call the receiver at {phone} before the truck leaves.",
        "Move bin {product} to the front aisle and update the pick path.",
        "The warranty claim page is {url}, so attach the photos there.",
        "Reship the damaged item to {address} with a signature required.",
        "The unit carries serial {product}, so match it to the packing slip.",
        "Flag return {ref} for inspection and keep it off the resale shelf.",
        "The replacement arrives {date}, so update the customer.",
        "Put the status on {acronym} until the supplier confirms the part.",
        "Price the display unit at {money} and print a new shelf tag.",
        "Someone wrote a suffix on the box label, and it reads {tag}.",
        "Check the reorder page at {url} and raise the minimum to {number}.",
        "The screen size on the listing should be {measure}, so correct the spec table.",
        "Split shipment {ref} so the heavy items go by ground.",
        "Track down lot {product} and pull every unit received after {date}.",
        "Look the shipment up under carrier {acronym}, because the first label was voided.",
        "Keep the return under reason {acronym} and add the photo of the receipt.",
        "The shipment shows up at {url}, so compare the last scan with what the dock recorded.",
        "Send the customer the return label from {url} and note when it went out.",
        "The early count found {number} units in the overflow rack.",
        "Enter the receiver name as {spelled} on the delivery proof.",
    ],
    "technical_it_dev": [
        "Run {command} in a fresh clone and paste the output here.",
        "Add {flag} to the deploy step so nothing gets published yet.",
        "Read {path} and move the retry logic into its own function.",
        "Set {env} in the staging config and restart the worker.",
        "Check {url} and tell me whether the incident is still active.",
        "Block traffic from {ip} at the edge and keep an eye on the errors.",
        "Leave the listener bound to {port} and don't touch the health check.",
        "Pin the runtime to {version} until the migration lands.",
        "Rename {camel} to {camel} everywhere and update the tests.",
        "Trace every caller of {camel} and tell me which one drops the lock.",
        "Create a branch called {branch} and push it without a pull request.",
        "Revert commit {hash} and explain what it changed.",
        "Upgrade the dependency to {package} and run the full suite.",
        "Delete everything that matches {glob} from the build cache.",
        "Set {assign} in the shell before you start the server.",
        "Map {portmap} in the compose file so the dashboard is reachable.",
        "Call {method} once at startup instead of on every request.",
        "Add a class named {pascal} that wraps the client.",
        "Rename the column to {snake} and write the migration.",
        "Use {kebab} as the service name in the manifest.",
        "The gateway should send traffic to {ip} on {port}.",
        "The build broke right after {version} went out, so bisect from there.",
        "Read {path} and list every place that reads {env}.",
        "Run {command} and stop if any step exits with an error.",
        "Rerun only the failing test with {flag} and show me the trace.",
        "Compare {path} with {path} and tell me what drifted.",
        "The probe at {url} keeps timing out, so raise the limit and try again.",
        "Add {ip} to the allow list and remove the old office range.",
        "Send the rollback plan to {email} before the window starts.",
        "Wait for the {term} to finish before you lift the gate.",
        "Switch the provider to {acronym} and load the credentials from {path}.",
        "The change window starts at {time}, so have the command ready.",
        "Cherry pick {hash} onto {branch} and resolve the conflict in favor of main.",
        "Extract {pascal} from {path} into its own module.",
        "Replace the hard wired address with {env} and document the default.",
        "Add {package} to the lockfile and check that nothing else moves.",
        "Lint every file under {glob} and fix what can be fixed automatically.",
        "The counter reached {number} before the alert fired, so lower the threshold.",
        "Deprecate {method} and send callers to {method}.",
        "Start the service with {assign} and confirm it binds to {port}.",
        "Tag the release as {version} and push the tag.",
        "Write a test for {snake} that covers the empty input.",
        "Fetch {query} and save the response next to the fixture.",
        "The dashboard filter lives at {query}, so link it from the runbook.",
        "First run {command}, then tell me what changed on disk.",
        "The fix is to run {command} on the build host and nowhere else.",
        "Put {command} in the release script right after the checkout step.",
        "I usually run {command} before a review, so do that and summarize the result.",
        "Try {command} again with a clean cache and keep the full log.",
        "Schedule {command} as a nightly job and alert me when it fails.",
        "Pass {flag} to the test runner and keep everything else the same.",
        "Drop {flag} from the build step, because it hides the real error.",
        "The script accepts {flag}, so use that instead of editing the config.",
        "Run it once with {flag} and once without, then compare the timings.",
        "Post the build log to {url} when the job finishes.",
        "The staging console is at {url}, so check the latest deploy there.",
        "Send the health check to {ip} and tell me what comes back.",
        "Traffic from {ip} tripled overnight, so pull the access log for it.",
        "Move the metrics endpoint to {port} and update the scrape config.",
        "Something else is already bound to {port}, so find the process and tell me what it is.",
        "Set the limit to {measure} in the service config and redeploy.",
        "The job now peaks at {measure}, so update the alert threshold.",
    ],
    "dense_mixed_stress": [
        "Attach the complaint to order {ref}, serial {product}, and refund {money}.",
        "Traffic from {ip} is leaning on {port}, and the counter is at {number}.",
        "Run {command} first, then set the severity to {acronym}.",
        "Hold shipment {ref} until {time}, and cap the credit at {percent}.",
        "The failures cluster around {camel} after {time}, so start there.",
        "Check unit {product} against ticket {ref} and note the variance of {number}.",
        "Move {money} from the reserve, which is {percent} of the cap, and log it under {ref}.",
        "Rehearse the {term} in a way we can undo before anyone touches {ip}.",
        "Bring back incident {ref}, page the owner of {snake}, and keep {port} shut.",
        "The batch has {number} rows, {percent} failed, and the first bad one is {ref}.",
        "Use {command} to confirm, then update record {account}.",
        "Swap part {product} on the rack, then rerun the probe against {ip}.",
        "Credit {money} against {ref} and send the notice by {time}.",
        "Flag {product} and {product} as short, and recount {number} units.",
        "Set {env}, restart on {port}, and watch for {number} errors.",
        "Escalate {ref} to {acronym} and quote the limit of {money}.",
        "After {time}, route the queue to {acronym} and stop taking {term} work.",
        "Diff {path} against release {version} and report the {percent} regression.",
        "Order {ref} ships {date}, so release {number} units of {product}.",
        "Confirm {ip} answers on {port} before you run {command}.",
        "Bill {money} to account {account} and reference {ref} on the memo.",
        "The rollback to {version} cut errors to {percent}, so keep {flag} on.",
        "Log {number} retries against {method} and file {ref} if it climbs.",
        "Match serial {product} to matter {ref} and schedule the pickup for {date}.",
        "Rate limit {ip}, drop the pool to {number}, and note it under {ref}.",
        "Bill {money} at {percent} tax and attach receipt {ref}.",
        "The spike reached {measure} after {time}, so page {acronym}.",
    ],
}
CONTEXT = {  # sentences without a value, as about half of a dev recording's sentences are
    "contact_routing": [
        "The customer has already explained this twice, so don't ask them to repeat it.",
        "Keep the ticket with us until someone confirms the handoff in writing.",
        "If the transfer fails, leave a note for the next shift instead of trying again.",
        "Don't promise a time until the other team has answered.",
        "I checked the queue this morning and nothing else is waiting on this.",
        "Let me know as soon as it is done so I can tell the caller.",
    ],
    "education_workplace": [
        "Don't send the announcement until the room is confirmed.",
        "Keep the old entry in the history so we can see what changed.",
        "If the system rejects it, stop and tell me what the error says.",
        "The department office already approved this, so no second sign off is needed.",
        "Please check the roster again before anything goes out to students.",
        "Leave everything else on the calendar exactly as it is.",
    ],
    "finance_billing": [
        "Make sure nothing gets paid twice while this is unresolved.",
        "If the two figures disagree, hold it for me to review.",
        "I already checked the bank feed and there is no second deposit.",
        "Keep a note of every entry you touch so the books stay clean.",
        "Nothing should post to the general ledger until I approve it.",
        "Show me the totals from before and after when you finish.",
    ],
    "healthcare_admin": [
        "Don't change anything clinical, this is a scheduling correction only.",
        "Leave the original entry in the history and add a short note explaining the change.",
        "If the record is locked, stop and hand it back to registration.",
        "I looked through the incoming faxes and nothing else has arrived.",
        "After you save, nobody needs to phone the patient tonight.",
        "Please confirm you are in the right chart before you save anything.",
    ],
    "legal_insurance_government": [
        "This is an administrative update, not a coverage decision.",
        "Keep the file marked pending until the reviewer signs.",
        "Leave the liability notes and the reserve exactly as they are.",
        "If the dates don't line up, stop and flag it for me.",
        "All the record has to prove is that someone verified the figures.",
        "Save a copy of the page before you change anything on it.",
    ],
    "retail_logistics_order": [
        "Hold off on quoting the customer a delivery day.",
        "If the last scan is old, have someone at the desk confirm it by hand.",
        "Keep the original order intact and work on a copy.",
        "I counted the shelf twice and the system is the one that's wrong.",
        "Nothing should ship until the label prints cleanly.",
        "Tell me if the totals still disagree after the sync.",
    ],
    "technical_it_dev": [
        "Hold the artifact where it is until I have read the diff.",
        "If the plan touches anything beyond that, stop there.",
        "Keep the change small and leave the unrelated warnings alone.",
        "I'd like this sorted before the next deploy goes out.",
        "Show me the failing output before you try a fix.",
        "Don't retry it in a loop, a single clean run is enough.",
        "Commit the change on its own so it is easy to revert.",
        "Leave the production config untouched for now.",
    ],
    "dense_mixed_stress": [
        "It's too early to name a root cause, so keep every step reversible.",
        "Do those in order and stop at the first surprise.",
        "Nobody else should touch this until the figures settle.",
        "If any of that looks wrong, say so before you change it.",
        "Write down exactly what you ran so we can replay it later.",
        "Post an update on the bridge every few minutes.",
    ],
}
CARRIERS = Path(__file__).with_name("carriers")  # authored sentences, one file per domain: <domain>.txt
SLOTS = {  # the slots an authored template of each domain may hold
    "contact_routing": "phone email spelled team ext address acronym window time".split(),
    "education_workplace": "date ref course account time url term ext email window spelled product measure".split(),
    "finance_billing": (
        "money percent ref path snake acronym version term account number camel spelled env flag command"
    ).split(),
    "healthcare_admin": "measure date ref ext product spelled time number window".split(),
    "legal_insurance_government": "ref account date money percent phone acronym few term time".split(),
    "retail_logistics_order": (
        "product acronym url number ref spelled address measure money date window phone tag"
    ).split(),
    "technical_it_dev": (
        "command flag path ip port url env version camel method branch hash package glob assign pascal snake query "
        "measure portmap kebab email term acronym time number"
    ).split(),
    "dense_mixed_stress": (
        "ref number product money percent ip time port acronym command term account version date camel snake env "
        "path flag method measure"
    ).split(),
}
RESERVED = frozenset(  # words that name a symbol or a cue in a script: never in carrier text
    "dot dots dash dashes hyphen underscore slash backslash colon equals plus star asterisk tilde ampersand point "
    "capital lowercase uppercase caps camel pascal snake kebab paren parenthesis oh zero".split()
)
SMALL = frozenset(ONES[:13]) | {"oh"}  # number words that would run into a value beside them
SAID = {"ext": {"extension", "ext", "x", "number"}, "port": {"port"}}  # words these slots' scripts already say
LINE = re.compile(r"(?:[A-Za-z']+|\{[a-z]+\})(?:,? (?:[A-Za-z']+|\{[a-z]+\}))*[.?]")
TOKEN = re.compile(r"\{[a-z]+\}|[A-Za-z']+")
# What a whole file must reach: sentences of each kind, distinct words, uses of each of its domain's slots, the
# largest share of one slot, and the lines that may open with the same two words.
BREADTH = {
    "templates": 170, "context sentences": 130, "distinct words": 900, "uses": 3, "share": 0.22, "openers": 6,
}


class Entity(NamedTuple):
    type: str
    canonical: str
    acoustic: str


PLURAL = 0.5  # share of folder and route words a plural item writes in the plural


def plural(word: str) -> str:
    """A noun's regular plural; a word that ends in `s` or `ing` stays."""
    if word.endswith(("s", "ing")):
        return word
    if word.endswith(("x", "z", "ch", "sh")):
        return word + "es"
    return word[:-1] + "ies" if word.endswith("y") and word[-2] not in "aeiou" else word + "s"


COMMON = 150  # the carrier files' most frequent words of a label's length: `the`, `and`, `for`, `that`


@functools.cache
def host_words() -> tuple[str, ...]:
    """The words a host label may join: lowercase words of the carrier files, three to seven letters and used at
    least twice, without the COMMON most frequent and without a word that a script says for a symbol or a number."""
    counts: Counter[str] = Counter()
    for path in sorted(CARRIERS.glob("*.txt")):
        text = re.sub(r"\{[a-z]+\}", " ", path.read_text())
        counts.update(re.findall(r"(?<![A-Za-z'])[a-z]{3,7}(?![A-Za-z'])", text))
    barred = RESERVED | {*ONES, *TENS, *ORDINALS, "hundred", "thousand", "million", "double", "triple", "period"}
    ranked = [word for word, count in counts.most_common() if count >= 2]
    return tuple(sorted(word for word in ranked[COMMON:] if word not in barred))


class Voice:
    """One speaker for one item: seeded choices, each counted by style. `free` draws from the wider inventory.
    `natural` seeds how the speaker says the words that are not pronounced as written; empty reads them as written.
    `plurals` seeds which folders and routes are plural; empty leaves every one singular. `hosts` seeds the words of
    host labels from `host_words`; empty keeps the generator's own. `apart` writes a URL's host label as its two
    words."""

    def __init__(
        self, rng: random.Random, free: bool, domain: str, natural: str = "", plurals: str = "", hosts: str = "",
        apart: bool = False,
    ):
        self.rng, self.free, self.domain, self.natural, self.plurals, self.hosts, self.apart = (
            rng, free, domain, natural, plurals, hosts, apart)
        self.styles: Counter[str] = Counter()
        self.habits: dict[str, str] = {}
        self.parts: dict[str, str] = {}  # a wide host label as written, to its two words
        self.labels: dict[str, str] = {}  # a URL's script, to the same script with its host label in two words
        self.spare = 0  # words that `apart` added to the scripts

    def pick(self, key: str):
        dev, free = STYLES[key]
        style = weighted(self.rng, free if self.free and free else dev)
        self.styles[f"{key}: {style}"] += 1
        return style

    def habit(self, key: str) -> str:
        """A wording the speaker keeps for the whole item, as a person keeps saying `hyphen`."""
        if key not in self.habits:
            self.habits[key] = self.pick(key)
        return self.habits[key]

    def symbol(self, mark: str, dot: str = "dot") -> str:
        key = dot if mark == "." else VARIED.get(mark)
        return self.habit(key) if key else SYMBOLS[mark]

    def says(self, word: str, ways: dict) -> str:
        """The speaker's one way of saying `word`. It is drawn apart from `rng`, so no other layer depends on it."""
        way = weighted(random.Random(f"{self.natural} says {word}"), ways)
        self.styles[f"said {word}: {way}"] += 1
        return way

    def folder(self, word: str) -> str:
        """`word` as a folder or a route: the plural for some. It is drawn apart from `rng`, as `says` is."""
        if not self.plurals or random.Random(f"{self.plurals} many {word}").random() >= PLURAL:
            return word
        self.styles["folder: plural"] += 1
        return plural(word)

    def pair(self, a: str, b: str) -> tuple[str, str]:
        """The two words of a host label: `a` and `b`, or with `hosts` two of `host_words`, drawn apart from `rng`."""
        if self.hosts:
            a, b = random.Random(f"{self.hosts} host {a} {b}").sample(host_words(), 2)
            self.parts[a + b] = f"{a} {b}"
            self.styles["host: wide"] += 1
        return a, b

    def chance(self, share: float) -> bool:
        return self.rng.random() < share

    def word(self) -> str:
        return self.rng.choice(WORDS)

    def digits(self, count: int) -> str:
        return "".join(self.rng.choices("0123456789", k=count))

    def letters(self, count: int) -> str:
        return "".join(self.rng.choices(ascii_uppercase, k=count))

    def surname(self) -> str:
        return self.rng.choice(NAME_HEADS) + self.rng.choice(LAST_TAILS)

    def person(self) -> tuple[str, str]:
        return self.rng.choice(NAME_HEADS) + self.rng.choice(FIRST_TAILS), self.surname()

    def ipv4(self) -> str:
        """A private or documentation IPv4 address."""
        head = self.rng.choice(("10.{}", "172.{}", "192.168", "198.51.100", "203.0.113", "192.0.2"))
        head = head.format(self.rng.randint(16, 31))
        return ".".join(head.split(".") + [str(self.rng.randint(0, 254)) for _ in range(3 - head.count("."))])


def weighted(rng: random.Random, table: dict):
    return rng.choices(list(table), list(table.values()))[0]


def cardinal(n: int) -> str:
    """`n` below a million in the wording of dev scripts: no `and`, no hyphen."""
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10 - 2] + (f" {ONES[n % 10]}" if n % 10 else "")
    if n < 1000:
        return f"{ONES[n // 100]} hundred" + (f" {cardinal(n % 100)}" if n % 100 else "")
    return f"{cardinal(n // 1000)} thousand" + (f" {cardinal(n % 1000)}" if n % 1000 else "")


def pair(run: str) -> str:
    """Two digits as people group them: `oh five`, `twenty six`. Never read `zero zero` as a tens word."""
    return " ".join(ONES[int(d)] for d in run) if run[0] == "0" else cardinal(int(run))


def digit_words(run: str, style: str = "single") -> list[str]:
    """A run of digits one by one, with `double` and `triple`, or up to four in pairs after an odd first one."""
    if style == "paired" and len(run) < 5:
        odd = len(run) % 2
        return " ".join([ONES[int(run[0])]] * odd + [pair(two) for two in re.findall("..", run[odd:])]).split()
    words = []
    for match in re.finditer(r"(\d)\1*", run):
        word, repeat = ONES[int(match.group(1))], len(match.group())
        doubled = style == "doubled" and repeat in (2, 3)
        words += [("double", "triple")[repeat - 2], word] if doubled else [word] * repeat
    return words


def with_oh(v: Voice, words: list[str], kind: str) -> list[str]:
    """Say `oh` for one zero of some values, as dev speakers do, never beside a spelled letter."""
    spots = [  # a spelled letter is one character, or one followed by its `as in` word
        i for i, word in enumerate(words)
        if word == "zero" and not any(not near[1:2].strip() for near in words[max(i - 1, 0) : i + 2])
    ]
    if spots:
        said = v.chance(OH.get(kind, 0.15))
        v.styles[f"zero: {'oh' if said else 'zero'}"] += 1
        if said:
            words[v.rng.choice(spots)] = "oh"
    return words


def letter_words(v: Voice, letters: str) -> list[str]:
    """Capitals one by one; the freer speaker sometimes anchors one with an `as in` word."""
    words = list(letters.upper())
    if len(words) > 1 and v.pick("letters") == "as in":
        i = v.rng.randrange(len(words))
        words[i] += f" as in {AS_IN[words[i]]}"
    return words


def spell_id(v: Voice, value: str, kind: str) -> str:
    """Dev-script wording of an identifier: capitals one by one, digits as words, every symbol named."""
    style, words = v.pick("digits"), []
    for run in re.findall(r"[A-Z]+|\d+|.", value):
        if run.isdigit():
            words += digit_words(run, style)
        else:
            words += letter_words(v, run) if run.isalpha() else [v.symbol(run)]
    return " ".join(with_oh(v, words, kind))


def spell(v: Voice, text: str, dot: str = "dot") -> str:
    """Dev-script wording of technical text: words and numerals as written, every symbol named. An argument that is
    a record ID is spelled as one, and a lone digit after `equals` is a word, as dev commands have them."""
    words = []
    for arg in text.split(" "):
        if re.fullmatch(r"[A-Z]+-\d+", arg):
            words.append(spell_id(v, arg, "command"))
            continue
        runs = re.findall(r"--|[A-Za-z0-9]+|.", arg)
        if len(runs) > 1 and runs[-2] == "=" and re.fullmatch(r"\d", runs[-1]):
            runs[-1] = ONES[int(runs[-1])]
        words += [run if run.isalnum() else v.symbol(run, dot) for run in runs]
    return " ".join(words)


def email(v: Voice) -> Entity:
    first, last = (name.lower() for name in v.person())
    shape = v.pick("email local")
    if shape == "role":
        local = f"{v.word()}.{v.word()}"
    else:
        local = f"{first}{'-' if shape == 'dash' else '.'}{last}" + (f"+{v.word()}" if shape == "tag" else "")
    if v.pick("email letters") == "spelled":
        runs = re.findall(r"[a-z]+|.", local)
        name = " ".join(" ".join(letter_words(v, run)) if run.isalpha() else v.symbol(run) for run in runs)
    else:
        name = spell(v, local)
    a, b = v.pair(*v.rng.sample(WORDS, 2))
    shape = v.pick("email domain")
    if shape == "hyphenated":
        label, said = f"{a}-{b}", f"{a} {v.symbol('-')} {b}"
    else:
        label, said = (a + b, f"{a} {b}") if shape == "compound" else (a, a)
    if v.pick("email tail") == "example":
        ending = v.rng.choice(("com", "org", "net"))
        tail, tail_said = f"example.{ending}", f"example {v.symbol('.')} {ending}"
    else:
        tail = v.rng.choice(("ai", "io"))
        tail_said = " ".join(tail.upper())
    return Entity("email_address", f"{local}@{label}.{tail}", f"{name} at {said} {v.symbol('.')} {tail_said}")


def phone(v: Voice) -> Entity:
    area = v.rng.choice("23456789") + v.digits(2)
    office, line = v.rng.choice("23456789") + v.digits(2), v.digits(4)
    if v.chance(0.5):  # the fictional exchange every dev number uses
        office, line = "555", "01" + v.digits(2)
    style = v.pick("phone")
    how = style if style in ("paired", "doubled") else "single"
    lead = "single" if how == "paired" else how  # only the last four are said in pairs
    groups = [digit_words(area, lead), digit_words(office, lead), digit_words(line, how)]
    words = [word for group in groups for word in [*group, "dash"]][:-1] if style == "dashed" else sum(groups, [])
    said = " ".join(with_oh(v, words, "phone_number"))
    return Entity("phone_number", f"{area}-{office}-{line}", f"area code {said}" if style == "area code" else said)


def extension(v: Voice) -> Entity:
    number = v.rng.choice("123456789") + v.digits(v.rng.choice((2, 3, 3, 3, 3)))
    said = " ".join(with_oh(v, digit_words(number, v.pick("digits")), "phone_extension"))
    return Entity("phone_extension", f"ext{number}", f"{v.pick('extension')} {said}")


def team(v: Voice) -> Entity:
    kind = v.pick("name")
    if kind == "function":
        name = v.rng.choice(FUNCTIONS)
    else:
        name = " ".join(v.person()) if kind == "person" else f"{v.surname()} {v.rng.choice(OFFICES)}"
    return Entity("person_or_team_name", name, name)


def address(v: Voice) -> Entity:
    street = f"{v.rng.choice('123456789')}{v.digits(3)} {v.surname()} {v.rng.choice(STREETS)}"
    kind = v.pick("address unit")
    if kind == "Unit":
        unit = v.letters(1) + v.rng.choice("123456789")
    else:
        unit = str(v.rng.randint(1, 19 if kind in ("Floor", "Dock") else 899))
    city, state, short = v.rng.choice(CITIES)
    code = v.digits(5)
    written = f"{street}, {kind} {unit}, {city}, {short} {code}"
    return Entity("postal_address", written, f"{street} {kind} {unit} {city} {state} {code}")


def url(v: Voice, query: bool = False) -> Entity:
    a, b, c, d = v.rng.sample(WORDS, 4)
    sub, label, end = v.rng.choice(SUBDOMAINS), v.pair(a, b), v.rng.choice(("org", "net", "com"))
    host = f"{sub}.{''.join(label)}.example.{end}"
    shape = v.pick("url path")
    record = f"{(c[:3] if v.chance(0.7) else c).upper()}-{v.digits(v.rng.choice((1, 2, 4, 4, 4)))}"
    if shape == "number":
        initials = v.rng.choice(("url", "id", "api"))
        written, said = [f"{c}-{initials}", v.digits(4)], [f"{c} {v.symbol('-')} {' '.join(initials.upper())}"]
        said.append(" ".join(digit_words(written[1])))
    elif shape == "words":
        written = said = [v.folder(c), v.folder(d), v.folder(v.word())]
    else:
        letters, digits = record.split("-")
        d = v.folder(d)
        written, said = [d, record], [d, f"{letters.lower()} {v.symbol('-')} {' '.join(digit_words(digits))}"]
        if shape == "id then word":
            c = v.folder(c)
            written, said = [*written, c], [*said, c]
    slash = v.symbol("/")
    script = f"H T T P S colon {slash} {slash} {spell(v, host)} " + " ".join(f"{slash} {part}" for part in said)
    link = f"https://{host}/" + "/".join(written)
    if query:
        pairs = [(v.word(), v.word()), (v.word(), str(v.rng.randint(2, 99)))]
        link += "?" + "&".join(f"{key}={value}" for key, value in pairs)
        script += " question mark " + " ampersand ".join(
            f"{key} equals {' '.join(digit_words(value)) if value.isdigit() else value}" for key, value in pairs
        )
    script = " ".join(with_oh(v, script.split(), "url"))
    v.labels[script] = script.replace(f" {''.join(label)} ", f" {' '.join(label)} ", 1)
    return Entity("url", link, script)


def ip(v: Voice) -> Entity:
    value, dot = v.ipv4(), v.symbol(".", "version dot")
    number = v.pick("octets") == "number"
    octets = value.split(".") + ([str(v.rng.choice((8, 16, 24, 28)))] if v.chance(0.12) else [])
    said = [octet_words(int(octet)) if number else " ".join(digit_words(octet)) for octet in octets]
    script = f" {dot} ".join(said[:4]) + (f" {v.symbol('/')} {said[4]}" if len(octets) > 4 else "")
    written = value + (f"/{octets[4]}" if len(octets) > 4 else "")
    return Entity("ip_address", written, script if number else " ".join(with_oh(v, script.split(), "ip_address")))


def octet_words(n: int) -> str:
    """An octet as a number the way people shorten it: `ten`, `one sixty eight`, `two oh four`, `one hundred`."""
    if n < 100 or n % 100 == 0:
        return cardinal(n)
    return f"{ONES[n // 100]} " + (f"oh {ONES[n % 100]}" if n % 100 < 10 else cardinal(n % 100))


def port(v: Voice, mapped: bool = False) -> Entity:
    number = str(v.rng.randint(1024, 9999) if v.chance(0.25) else v.rng.randint(10000, 65535))
    style = v.pick("digits")
    if mapped:
        inner = v.rng.choice(("80", "443", "3000", "5432", "8080", number))
        said = digit_words(number, style) + ["colon"] + digit_words(inner, style)
        return Entity("port_number", f"{number}:{inner}", " ".join(with_oh(v, said, "port_number")))
    return Entity("port_number", number, "port " + " ".join(with_oh(v, digit_words(number, style), "port_number")))


def command(v: Voice) -> Entity:
    fill = {
        "w": v.word, "W": lambda: v.word().upper(), "P": lambda: v.word().title(), "ip": v.ipv4,
        "n": lambda: str(v.rng.randint(10, 400)), "d": lambda: v.rng.choice("123456789"),
        "m": lambda: str(v.rng.randint(0, 40)),
        "port": lambda: str(v.rng.randint(1024, 65535)), "ext": lambda: v.rng.choice(EXTENSIONS),
        "id": lambda: f"{v.letters(3)}-{v.digits(4)}",
        "stamp": lambda: f"{v.rng.randint(2024, 2027)}{v.digits(8)}",
    }
    line = re.sub(r"\{(\w+)\}", lambda slot: fill[slot.group(1)](), v.rng.choice(COMMANDS))
    line = re.sub(r"(?<=/)[a-z]+(?=/)", lambda folder: v.folder(folder.group()), line)
    return Entity("command", line, spell(v, line))


def flag(v: Voice) -> Entity:
    a, b, c = v.rng.sample(WORDS, 3)
    shape = v.pick("flag")
    if shape == "short":
        letter = v.rng.choice(ascii_uppercase)
        letter = letter if v.chance(0.15) else letter.lower()
        cue = ("capital " if letter.isupper() else "lowercase ") if v.pick("short flag") == "cued" else ""
        return Entity("cli_flag", f"-{letter}", f"{v.symbol('-')} {cue}{letter}")
    value = {
        "two words": f"--{a}-{b}", "one word": f"--{a}", "camel": f"--{a}{b.title()}{c.title()}",
        "value": f"--{a}-{b}={c}",
    }[shape]
    return Entity("cli_flag", value, spell(v, value))


def path(v: Voice) -> Entity:
    a, b, c = v.rng.sample(WORDS, 3)
    ending = v.rng.choice(EXTENSIONS)
    if v.pick("path form") == "windows":
        said = f"capital C colon backslash {a} backslash {spell(v, f'{b}.{ending}')}"
        return Entity("file_path", f"C:\\{a}\\{b}.{ending}", said)
    stem = v.pick("path stem")
    if stem == "numbered":
        dated = f"{v.rng.randint(2024, 2027)}-{v.rng.randint(1, 12):02d}-{a}"
        name = v.rng.choice((f"{v.rng.randint(1000, 9999)}_{a}_{b}", f"{a[:3]}_{v.digits(4)}", dated))
    elif stem == "id":
        name = f"{a[:3].upper()}-{v.digits(5)}"
    else:
        name = {"word": a, "dashed": f"{a}-{b}", "underscored": f"{a}_{b}"}[stem]
    folders = [v.rng.choice(DIRS)] + [
        v.folder(word) for word in v.rng.sample([c, v.word(), v.word()], v.rng.choice((0, 1, 1, 1, 2)))]
    initials = v.rng.choice(INITIALISMS) if len(folders) > 1 and v.chance(0.13) else ""
    if initials:
        folders[1] = initials
    if v.chance(0.07):
        folders.append(v.rng.choice(("__tests__", "__mocks__", "__fixtures__")))
    if v.chance(0.13):
        ending = f"{v.rng.choice(('test', 'spec', 'config'))}.{v.rng.choice(('ts', 'js', 'py'))}"
    root = weighted(v.rng, {"": 83, f"/{v.rng.choice(('etc', 'var', 'opt', 'srv'))}/": 7, "~/": 5, "./": 5})
    value = f"{root}{'/'.join(folders)}/{name}.{ending}"
    said = spell(v, value)
    if initials:  # dev scripts spell an initialism inside a path in capitals
        said = re.sub(rf"\b{initials}\b", " ".join(initials.upper()), said)
    return Entity("file_path", value, said)


def glob(v: Voice) -> Entity:
    a, folder, ending = v.word(), v.rng.choice(DIRS), v.rng.choice(EXTENSIONS)
    value = v.rng.choice((
        f"{folder}/**/*.{ending}", f"*.{ending}", f"{folder}/{a}/*.{ending}", f"**/{a}_*.{ending}",
        f"{folder}/**/{a}-*.{ending}", f"{folder}/*/{a}.{ending}",
    ))
    return Entity("file_path", value, spell(v, value))


def env(v: Voice, assign: bool = False) -> Entity:
    parts = v.rng.sample(WORDS, v.rng.choice((2, 3, 3)))
    if v.chance(0.3):
        parts[v.rng.choice((0, -1, -1))] = v.rng.choice(INITIALISMS)
    said = [" ".join(part.upper()) if part in INITIALISMS else part for part in parts]
    name, script = "_".join(parts).upper(), f"{v.pick('caps')} " + " underscore ".join(said)
    if assign:
        value = v.word() if v.chance(0.6) else str(v.rng.randint(10, 9000))
        return Entity("environment_variable", f"{name}={value}", f"{script} equals {value}")
    return Entity("environment_variable", name, script)


def camel(v: Voice, initial: bool = False) -> Entity:
    words = v.rng.sample(WORDS, v.rng.choice((2, 3, 3, 3) if not initial else (2, 2, 3)))
    key = "pascal" if initial else "camel"
    value = "".join(word.title() if n or initial else word for n, word in enumerate(words))
    if v.pick(key) == "capital":
        said = " ".join(f"capital {word}" if n or initial else word for n, word in enumerate(words))
        return Entity("code_symbol", value, said)
    return Entity("code_symbol", value, f"{key} case {' '.join(words)}")


def joined(v: Voice, mark: str) -> Entity:
    """snake_case or kebab-case: the symbol said between the words, or the case named once by the freer speaker."""
    words = v.rng.sample(WORDS, v.rng.choice((2, 3, 3) if mark == "_" else (2, 2, 3)))
    key = "snake" if mark == "_" else "kebab"
    if v.pick(key) == f"{key} case":
        return Entity("code_symbol", mark.join(words), f"{key} case {' '.join(words)}")
    return Entity("code_symbol", mark.join(words), f" {v.symbol(mark)} ".join(words))


def method(v: Voice) -> Entity:
    a, b, c = v.rng.sample(WORDS, 3)
    call, said = ("()", " open paren close paren") if v.chance(0.3) else ("", "")
    if v.chance(0.4):
        return Entity("code_symbol", f"{a}.{b}.{c}{call}", spell(v, f"{a}.{b}.{c}") + said)
    return Entity("code_symbol", f"{a}.{b}{c.title()}{call}", f"{a} {v.symbol('.')} camel case {b} {c}{said}")


def branch(v: Voice) -> Entity:
    value = f"{v.rng.choice(BRANCHES)}/{v.word()}-{v.word()}"
    return Entity("code_symbol", value, spell(v, value))


def commit(v: Voice) -> Entity:
    value = v.rng.choice("abcdef") + "".join(v.rng.choices("0123456789abcdef", k=6))
    return Entity("code_symbol", value, spell_id(v, value.upper(), "code_symbol"))


def version(v: Voice) -> Entity:
    value = f"v{v.rng.randint(1, 6)}.{v.rng.randint(0, 16)}.{v.rng.randint(0, 48)}"
    return Entity("version", value, spell(v, value, "version dot"))


def package(v: Voice) -> Entity:
    a, b = v.rng.sample(WORDS, 2)
    name = v.rng.choice((a, f"{a}-{b}", f"@{a}/{b}"))
    numbers = f"{v.rng.randint(0, 20)}.{v.rng.randint(0, 40)}.{v.rng.randint(0, 30)}"
    value = f"{name}{v.rng.choice(('@', '@', '=='))}{numbers}"
    return Entity("version", value, spell(v, value, "version dot"))


def segment(v: Voice, kind: str) -> str:
    """One part of an identifier: L letters, often the head of a word as real prefixes are, D digits, M a mix."""
    if kind == "L":
        size = weighted(v.rng, LETTER_RUN)
        return v.word()[:size].upper() if v.chance(0.6) else v.letters(size)
    if kind == "D":
        return v.digits(weighted(v.rng, DIGIT_RUN))
    mix = v.rng.choice(("DL", "DLL", "LD", "LLD", "DDL", "LDD"))
    return "".join(v.digits(1) if c == "D" else v.letters(1) for c in mix)


def identifier(v: Voice, kind: str, shapes: str = "") -> Entity:
    """A record identifier in one of the dev shapes of its type, or of `shapes`: course and room codes."""
    shape = v.pick(shapes or kind)
    parts = ["****" + v.digits(4)] if shape == "masked" else [segment(v, part) for part in shape.split("-")]
    head = weighted(v.rng, PRODUCT_HEADS) if kind == "product_code" and not shapes else ""
    value = "-".join([head or parts[0], *parts[1:]])
    return Entity(kind, value, spell_id(v, value, kind))


def acronym(v: Voice) -> Entity:
    shape = v.pick("acronym")
    letters = v.letters(weighted(v.rng, {3: 12, 4: 3, 2: 2, 5: 1}))
    if shape == "word part":
        value = f"{v.word().upper()}-{v.letters(1)}"
        return Entity("acronym_or_initialism", value, f"{value[:-2]} {v.symbol('-')} {value[-1]}")
    if shape == "letters digits":
        letters = letters[: v.rng.choice((1, 2, 2, 3))] + v.digits(v.rng.choice((1, 2, 2)))
    if shape == "two parts":
        letters = f"{letters[:3]}-{v.word()[:5].upper()}"
    return Entity("acronym_or_initialism", letters, spell_id(v, letters, "acronym_or_initialism"))


def spelled(v: Voice) -> Entity:
    """A name said letter by letter: the written value keeps the spaces."""
    letters = "".join(v.person()).upper()
    return Entity("spelled_sequence", " ".join(letters), " ".join(letter_words(v, letters)))


def tag(v: Voice) -> Entity:
    """A handwritten code said character by character: its digits stay numerals in the script."""
    value = " ".join(v.letters(3) + v.digits(3))
    return Entity("spelled_sequence", value, value)


def money(v: Voice) -> Entity:
    dollars = int(math.exp(v.rng.uniform(math.log(40), math.log(45000))))
    cents = v.rng.randint(2, 99)
    style = v.pick("currency")
    if style == "point":
        said = f"{cardinal(dollars)} point {' '.join(digit_words(f'{cents:02d}'))} dollars"
    else:
        said = f"{cardinal(dollars)} dollars {'and ' if style == 'and cents' else ''}{cardinal(cents)} cents"
    return Entity("currency_amount", f"${dollars}.{cents:02d}", said)


def percent(v: Voice) -> Entity:
    whole = v.rng.randint(1, 99)
    decimals = v.digits(("whole", "one", "two", "three").index(v.pick("percentage")))
    said = cardinal(whole) + (f" point {' '.join(digit_words(decimals))}" if decimals else "")
    return Entity("percentage", f"{whole}.{decimals}%" if decimals else f"{whole}%", f"{said} percent")


def measure(v: Voice) -> Entity:
    unit = v.rng.choice(DOMAIN_UNITS.get(v.domain, "days minutes hours weeks months".split()))
    shape = v.pick("measurement")
    if shape == "decimal":
        whole, tenth = v.rng.randint(1, 60), v.rng.randint(0, 9)
        return Entity("measurement", f"{whole}.{tenth} {UNITS[unit]}", f"{cardinal(whole)} point {ONES[tenth]} {unit}")
    low = v.rng.randint(2, 180)
    amounts = [low, low + v.rng.randint(5, 40)] if shape == "range" else [low]
    short = any(n > 100 and n % 100 > 9 for n in amounts) and v.pick("hundreds") == "paired"
    said = [
        f"{ONES[n // 100]} {cardinal(n % 100)}" if short and n > 100 and n % 100 > 9 else cardinal(n)
        for n in amounts
    ]
    return Entity("measurement", f"{'-'.join(map(str, amounts))} {UNITS[unit]}", f"{' to '.join(said)} {unit}")


def number(v: Voice) -> Entity:
    size = v.pick("number")
    value = v.rng.choice("123456789") + v.digits(size - 1)
    style = v.pick(f"number {size}") if size > 1 else "cardinal"
    if style == "cardinal":
        return Entity("plain_number", value, cardinal(int(value)))
    return Entity("plain_number", value, " ".join(with_oh(v, digit_words(value, style), "plain_number")))


def few(v: Voice) -> Entity:
    """A small count, such as a household size, said as dev scripts say theirs."""
    value = v.rng.randint(2, 12)
    return Entity("plain_number", str(value), cardinal(value))


def date(v: Voice) -> Entity:
    month, day, year = v.rng.choice(MONTHS), v.rng.randint(1, 28), weighted(v.rng, YEARS)
    return Entity("date", f"{month} {day}, {year}", f"{month} {day} {year}")


def time(v: Voice, spread: bool = False) -> Entity:
    """A time of day with its zone, or with `spread` an hour's window. Dev scripts drop `o'clock` minutes."""
    half, zone = v.rng.choice(("A M", "P M")), v.rng.choice(list(ZONES))
    hour = v.rng.choice((1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12)) if spread else v.rng.randint(1, 12)
    minute = v.rng.randint(1 if v.free else 10, 59) if spread or not v.chance(0.3) else 0
    clocks = [hour, hour % 12 + 1] if spread else [hour]
    said = [cardinal(h) + (f" {pair(f'{minute:02d}').replace('zero', 'oh')}" if minute else "") for h in clocks]
    written = "-".join(f"{h}:{minute:02d}" for h in clocks)
    return Entity("time", f"{written} {half.replace(' ', '')} {ZONES[zone]}", f"{' to '.join(said)} {half} {zone}")


def term(v: Voice) -> Entity:
    name = v.rng.choice(TERMS[v.domain])
    return Entity("domain_term", name, name)


MAKERS = {
    "email": email, "phone": phone, "ext": extension, "team": team, "address": address, "url": url,
    "query": lambda v: url(v, query=True), "ip": ip, "port": port, "portmap": lambda v: port(v, mapped=True),
    "command": command, "flag": flag, "path": path, "glob": glob, "env": env,
    "assign": lambda v: env(v, assign=True), "camel": camel, "pascal": lambda v: camel(v, initial=True),
    "snake": lambda v: joined(v, "_"), "kebab": lambda v: joined(v, "-"), "method": method, "branch": branch,
    "hash": commit, "version": version, "package": package, "ref": lambda v: identifier(v, "reference_id"),
    "product": lambda v: identifier(v, "product_code"),
    "account": lambda v: identifier(v, "account_or_record_number"), "money": money, "percent": percent,
    "measure": measure, "number": number, "few": few, "date": date, "time": time,
    "window": lambda v: time(v, spread=True), "acronym": acronym, "spelled": spelled, "tag": tag,
    "course": lambda v: identifier(v, "product_code", "course"), "term": term,
}
IDS = ("reference_id", "product_code", "account_or_record_number", "acronym_or_initialism")


def restate(v: Voice, entity: Entity) -> str:
    """The script, sometimes with part of its form restated after a comma as dev scripts do. The value stands."""
    kind, written, script = entity
    said: list[tuple[float, str, str]] = []  # share of eligible values, label, words
    if kind == "cli_flag" and re.fullmatch("--[a-z]+", written):
        said.append((0.8, "not dash and the initial", f"not dash {written[2]}"))
    spelled = re.search(r"(?: [A-Z]){2,}(?= |$)", script)
    if kind == "environment_variable" and spelled and spelled.end() == len(script):
        said.append((0.5, "that is the letters at the end", f"that is{spelled.group()} at the end"))
    if kind == "file_path" and spelled:
        said.append((0.5, "capital and the letters", f"capital{spelled.group()}"))
    if v.free:
        if kind in ("email_address", "url") and written == written.lower():
            words = v.rng.choice(("all lowercase", "no spaces", "all one word"))
            said.append((0.15, words, words))
        if kind in ("code_symbol", "file_path") and "_" in written and "-" not in written:
            said.append((0.15, "underscore, not hyphen", "underscore, not hyphen"))
        if kind in ("code_symbol", "file_path", *IDS) and "-" in written and "_" not in written:
            said.append((0.1, "dash, not underscore", f"{v.symbol('-')}, not underscore"))
        if kind in IDS and "0" in written and "O" not in written:
            said.append((0.2, "zero, not the letter O", "that is zero, not the letter O"))
        if kind in IDS and "O" in written and "0" not in written:
            said.append((0.2, "the letter O, not zero", "that is the letter O, not zero"))
        if kind == "cli_flag" and written.startswith("--"):
            said.append((0.15, "not single dash", "not single dash"))
    for share, label, words in said:
        if v.chance(share):
            v.styles[f"restated: {label}"] += 1
            return f"{script}, {words}"
    return script


def read_out(v: Voice, numeral: str, how: str = "plain") -> str:
    """A numeral of the script as people say it: `day`, `year`, `single` digits, or by its length."""
    n = int(numeral)
    if how == "day":
        if v.pick("day") == "cardinal":
            return cardinal(n)
        return ORDINALS[n - 1] if n < 20 else ("twentieth", "thirtieth")[n // 10 - 2] if n % 10 == 0 else (
            f"{TENS[n // 10 - 2]} {ORDINALS[n % 10 - 1]}"
        )
    if how == "year":
        if v.pick("year") == "thousand":
            return cardinal(n)
        return f"{pair(numeral[:2])} {pair(numeral[2:])}".replace("zero", "oh")
    size = len(numeral)
    if how == "single" or numeral[0] == "0" or size > 4:
        return " ".join("oh" if d == "0" and v.chance(0.3) else ONES[int(d)] for d in numeral)
    if size < 3 or n % 1000 == 0:
        return cardinal(n)
    if n % 100 == 0:
        return f"{cardinal(n // 100)} hundred"
    style = v.pick(f"numeral {size}")
    if style == "paired":
        return " ".join(digit_words(numeral, "paired")).replace("zero", "oh")
    return cardinal(n) if style == "cardinal" else " ".join(digit_words(numeral))


def pronounce(v: Voice, kind: str, text: str) -> str:
    """`text` with each word that is not pronounced as written said the speaker's way: a script of `kind`, or
    carrier text when `kind` is empty. A record prefix is spelled unless it is an everyday word, and a URL label
    of two nouns is parted. Nothing here draws from the item's generator."""

    def reading(found: re.Match) -> str:
        word = found.group()
        if ways := PROGRAMS.get(word) or (kind and CODES.get(word)):
            return v.says(word, ways)
        if kind in ("url", "file_path") and len(word) == 3 and NUMBERED.match(text, found.end()):
            return word.lower() if word.lower() in EVERYDAY else " ".join(word.upper())
        if kind == "url" and word in v.parts:
            return v.parts[word]
        if kind == "url" and word not in NOUNS:
            cut = next((n for n in range(4, len(word) - 3) if word[:n] in NOUNS and word[n:] in NOUNS), 0)
            return f"{word[:cut]} {word[cut:]}" if cut else word
        return word

    return ALPHA.sub(reading, text)


def say(v: Voice, kind: str, script: str) -> str:
    """The script as it is said aloud, for a synthesizer: every numeral read out and, by a natural speaker, every
    word that is not pronounced as written renamed. The rest is unchanged."""
    words = script.split()
    if kind == "date":
        return f"{words[0]} {read_out(v, words[1], 'day')} {read_out(v, words[2], 'year')}"
    if kind == "postal_address":
        words[-1] = read_out(v, words[-1], "single")
    said = pronounce(v, kind, " ".join(words)) if v.natural else " ".join(words)
    return " ".join(re.sub(r"\d+", lambda numeral: f" {read_out(v, numeral.group())} ", said).split())


def sentence(v: Voice, template: str) -> tuple[dict, list[dict]]:
    """One carrier sentence in its three layers, and the values that fill it."""
    layers, found = ["", "", ""], []
    for n, part in enumerate(re.split(r"\{(\w+)\}", template)):
        if n % 2 == 0:
            layers = [layers[0] + part, layers[1] + part, layers[2] + (pronounce(v, "", part) if v.natural else part)]
            continue
        entity = MAKERS[part](v)
        script = restate(v, entity)
        if v.apart and entity.acoustic in v.labels:
            apart = script.replace(entity.acoustic, v.labels[entity.acoustic])
            v.spare += len(apart.split()) - len(script.split())
            script = apart
        found.append({"type": entity.type, "canonical": entity.canonical, "acoustic": script})
        layers = [layers[0] + entity.canonical, layers[1] + script, layers[2] + say(v, entity.type, script)]
    return dict(zip(("canonical", "acoustic", "spoken"), layers, strict=True)), found


def faults(domain: str, line: str):
    """What one authored line breaks, in the words of the authors' guide.

    A line holds letters, apostrophes, commas, slots and one final period or question mark, in 6 to 34 words. No
    word names a symbol or a cue, none is a single letter but `a` and `I`, no small number word touches a slot,
    and no slot follows another or a word its script already says. A template holds at most three of its
    domain's slots; a dense one two to four.
    """
    if not LINE.fullmatch(line):
        yield "only letters, apostrophes, commas, {slot}s, and one final period or question mark"
        return
    tokens = TOKEN.findall(line)
    used = [token[1:-1] for token in tokens if token[0] == "{"]
    dense = domain == "dense_mixed_stress"
    if not 6 <= len(tokens) <= 34:
        yield f"{len(tokens)} words, want 6-34"
    if len(used) > 3 + dense:
        yield "too many slots"
    if dense and len(used) == 1:
        yield "a dense template needs at least two slots"
    for slot in used:
        if slot not in SLOTS[domain]:
            yield f"slot {{{slot}}} is not allowed in {domain}"
    for i, token in enumerate(tokens):
        before = tokens[i - 1] if i else ""
        if token[0] != "{":
            if token.lower() in RESERVED:
                yield f"reserved word '{token}'"
            if len(token) == 1 and token not in "aAI":
                yield f"single letter '{token}'"
            continue
        if {before.lower(), "".join(tokens[i + 1 : i + 2]).lower()} & SMALL:
            yield f"number word next to {token}"
        if before.lower() in SAID.get(token[1:-1], ()):
            yield f"{token} already says '{before}'"
        if before[:1] == "{":
            yield "two slots with no word between them"
    if not line[0].isupper() and line[0] != "{":
        yield "starts in lowercase"


def review(path: Path) -> tuple[list[str], list[str], list[str], str]:
    """The templates, context sentences, rule violations and summary of the authored file `<domain>.txt`.

    Blank lines and `#` comments are skipped. A violation names its line of the file. Beyond `faults`, no line
    repeats another or a built-in one, whatever the case, and the file reaches `BREADTH`.
    """
    domain, data = path.stem, path.read_bytes()
    if domain not in SLOTS:
        return [], [], ["  unknown domain"], f"{path}:"
    built_in = {line.lower() for table in (TEMPLATES, CONTEXT) for lines in table.values() for line in lines}
    templates, context, problems, seen = [], [], [], set()
    openers, slots, words = Counter(), Counter(), set()
    for n, line in enumerate(map(str.strip, data.decode().splitlines()), 1):
        if not line or line[0] == "#":
            continue
        flaws = list(faults(domain, line))
        if LINE.fullmatch(line):
            again = ["duplicate"] * (line.lower() in seen) + ["already in entities.py"] * (line.lower() in built_in)
            flaws = again + flaws
            seen.add(line.lower())
            tokens = TOKEN.findall(line)
            used = [token[1:-1] for token in tokens if token[0] == "{"]
            slots.update(used)
            words.update(token.lower() for token in tokens if token[0] != "{")
            openers[" ".join(tokens[:2]).lower()] += 1
            (templates if used else context).append(line)
        problems += [f"  line {n}: {flaw}: {line[:90]}" for flaw in flaws]
    problems += [
        f"  {count} lines open with '{opener}', at most {BREADTH['openers']}"
        for opener, count in openers.items() if count > BREADTH["openers"]
    ]
    total = sum(slots.values())
    for slot in SLOTS[domain]:
        if slots[slot] < BREADTH["uses"]:
            problems.append(f"  slot {{{slot}}} used {slots[slot]} times, at least {BREADTH['uses']}")
        if total and slots[slot] / total > BREADTH["share"]:
            share = f"{slots[slot] / total:.0%} of slot uses, at most {BREADTH['share']:.0%}"
            problems.append(f"  slot {{{slot}}} is {share}")
    for name, have in (("templates", templates), ("context sentences", context), ("distinct words", words)):
        if len(have) < BREADTH[name]:
            problems.append(f"  {len(have)} {name}, want at least {BREADTH[name]}")
    summary = (
        f"{path}: {len(templates)} templates, {len(context)} context, {len(words)} distinct words, "
        f"slots {dict(slots.most_common())}, sha256 {hashlib.sha256(data).hexdigest()[:16]}"
    )
    return templates, context, problems, summary


def check(paths: list[Path]) -> int:
    """Print each carrier file's counts and what breaks the authors' rules in it. Returns the files at fault."""
    bad = 0
    for path in paths:
        *_, problems, summary = review(path)
        print(summary)
        print("\n".join(problems[:40]) or "  OK")
        bad += bool(problems)
    return bad


def authored() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """The built-in templates and context sentences with every domain's authored file added. A file that breaks
    a rule is refused: its lines would reach training with a symbol name, a bare number or an unknown slot."""
    templates, context = {}, {}
    for domain in DOMAINS:
        path = CARRIERS / f"{domain}.txt"
        more, plain, problems, _ = review(path)
        if problems:
            raise ValueError(f"{path} breaks the carrier rules:\n" + "\n".join(problems[:40]))
        templates[domain], context[domain] = TEMPLATES[domain] + more, CONTEXT[domain] + plain
    return templates, context


def compose(
    name: str, mode: dict, variety: float, wide: bool, prose: float, natural: bool, plurals: bool, hosts: bool,
    apart: bool, templates: dict, context: dict,
) -> tuple[dict, Counter]:
    """The item with the id `name`, and the count of its wording choices.

    Domain, speaker and one sentence are drawn once, so a long value is as likely to appear as a short one. The
    rest is redrawn until the item holds its entities within its mode's duration. A prose item holds context
    sentences only. A wide item may open with a context sentence, and takes another first sentence after forty
    draws: an authored template can be too long for the short mode. A natural item is drawn as the one whose id
    lacks `-n`, a plural item as the one whose id lacks `-m`, a host item as the one whose id lacks `-h` and an
    apart item as the one whose id lacks `-a`. The readings and the plurals of a host item are those of the id
    without `-h`, and an apart item's seconds are those of its one-word labels.
    """
    whole = name.replace("-a-", "-", 1)
    twin = whole.replace("-h-", "-", 1)
    rng = random.Random(twin.replace("-m-", "-", 1).replace("-n-", "-", 1))
    domain, free = weighted(rng, DOMAINS), rng.random() < variety
    plain = prose > 0 and rng.random() < prose
    first = "" if plain else rng.choice(templates[domain])
    draws = 0
    while True:
        v = Voice(rng, free, domain, twin if natural else "", twin if plurals else "", whole if hosts else "", apart)
        draws += 1
        if plain:
            lines = rng.sample(context[domain], rng.randint(*mode["prose"]))
        else:
            if wide and draws % 40 == 0:
                first = rng.choice(templates[domain])
            room = weighted(rng, mode["dense" if domain == "dense_mixed_stress" else "entities"])
            lines = []
            for template in [first, *rng.sample(templates[domain], len(templates[domain]))]:
                if template.count("{") <= room and template not in lines:
                    lines.append(template)
                    room -= template.count("{")
            if room or first not in lines:
                continue
            rng.shuffle(lines)
            for line in rng.sample(context[domain], weighted(rng, mode["wide" if wide else "context"])):
                lines.insert(rng.randint(0 if wide else 1, len(lines)), line)
        sentences, entities = [], []
        for line in lines:
            layers, found = sentence(v, line)
            sentences.append(layers)
            entities += found
        text = {layer: " ".join(part[layer] for part in sentences) for layer in ("canonical", "acoustic", "spoken")}
        seconds = round((len(text["acoustic"].split()) - v.spare) / RATE, 1)
        if mode["seconds"][0] <= seconds <= mode["seconds"][1]:
            item = {
                "id": name, "domain": domain, "voice": "free" if free else "dev", "seconds": seconds, **text,
                "entities": entities, "sentences": sentences,
            }
            return item, v.styles


def names(
    seed: int, count: int, long: bool, variety: float, wide: bool = False, prose: float = 0.0, natural: bool = False,
    plurals: bool = False, hosts: bool = False, apart: bool = False,
) -> list[str]:
    """Stable item ids. An id alone seeds its item, so a longer run of the same settings extends a shorter one,
    and runs of different settings can be mixed."""
    kind = ("long" if long else "short") + "-w" * wide + "-n" * natural + "-m" * plurals + "-h" * hosts + "-a" * apart
    share = f"-p{round(prose * 100)}" if prose else ""
    return [f"{kind}-s{seed}-v{round(variety * 100)}{share}-{n:06d}" for n in range(count)]


def drawn(
    seed: int, count: int, long: bool, variety: float, wide: bool, prose: float, natural: bool, plurals: bool,
    hosts: bool, apart: bool,
) -> list[tuple[dict, Counter]]:
    """Each item with the count of its wording choices."""
    if prose and long and not wide:
        raise ValueError("long prose items need wide: the built-in context sentences of a domain fill under 35 s")
    tables = authored() if wide else (TEMPLATES, CONTEXT)
    mode = LONG if long else SHORT
    ids = names(seed, count, long, variety, wide, prose, natural, plurals, hosts, apart)
    return [compose(name, mode, variety, wide, prose, natural, plurals, hosts, apart, *tables) for name in ids]


def generate(
    seed: int, count: int, long: bool = False, variety: float = 0.0, wide: bool = False, prose: float = 0.0,
    natural: bool = False, plurals: bool = False, hosts: bool = False, apart: bool = False,
) -> list[dict]:
    """`count` items: one to four entities and 5-25 s, or with `long` four to eight and 35-120 s like the benchmark.
    `wide` also draws the authored carrier files. `prose` is the share of items that are context sentences only.
    `natural` says the words of the `spoken` layer that are not pronounced as written the way people do,
    `plurals` writes folders and routes in the plural as often as not, `hosts` draws host labels from the
    carrier files' words, and `apart` writes a URL's host label as its two words."""
    return [item for item, _ in drawn(seed, count, long, variety, wide, prose, natural, plurals, hosts, apart)]


def inventory(
    seed: int, count: int, long: bool = False, variety: float = 0.0, wide: bool = False, prose: float = 0.0,
    natural: bool = False, plurals: bool = False, hosts: bool = False, apart: bool = False,
) -> Counter:
    """How often each wording was chosen in the items `generate` returns for the same arguments."""
    found = drawn(seed, count, long, variety, wide, prose, natural, plurals, hosts, apart)
    return sum((styles for _, styles in found), Counter())


ID = re.compile(r"(long|short)((?:-[wnmha])*)-s\d+-v(\d+)(?:-p(\d+))?-\d{6}")


def named(ids: Iterable[str]) -> list[dict]:
    """The items with these ids, of whatever runs: an id tells every setting of its run but a share that is not a
    whole percentage."""
    tables, items = {}, []
    for name in ids:
        if not (found := ID.fullmatch(name)):
            raise ValueError(f"{name!r} is not an item id")
        length, flags, variety, prose = found.groups()
        marks = flags.split("-")
        wide = "w" in marks
        if wide not in tables:
            tables[wide] = authored() if wide else (TEMPLATES, CONTEXT)
        items.append(compose(
            name, LONG if length == "long" else SHORT, int(variety) / 100, wide, int(prose or 0) / 100,
            "n" in marks, "m" in marks, "h" in marks, "a" in marks, *tables[wide])[0])
    return items


if __name__ == "__main__":
    if sys.argv[1:2] == ["check"]:
        files = [Path(arg) for arg in sys.argv[2:]] or [CARRIERS / f"{domain}.txt" for domain in DOMAINS]
        sys.exit(1 if check(files) else 0)
    usage = "entities.py check [FILE ...] applies the authors' rules to the carrier files."
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=usage)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--long", action="store_true", help="four to eight entities and 35-120 s per item")
    parser.add_argument("--variety", type=float, default=0.0, help="share of items from the freer speaker")
    parser.add_argument("--wide", action="store_true", help="also draw the authored sentences of carriers/<domain>.txt")
    parser.add_argument("--prose", type=float, default=0.0, help="share of items with context sentences only, 0 to 1")
    parser.add_argument("--natural", action="store_true", help="in `spoken`, say tools and letter codes as people do")
    parser.add_argument("--plurals", action="store_true", help="write folders and routes in the plural as often as not")
    parser.add_argument("--hosts", action="store_true", help="draw host labels from the carrier files' words")
    parser.add_argument("--apart", action="store_true", help="write a URL's host label as its two words")
    parser.add_argument("--holding", nargs="+", metavar="TYPE",
                        help="write only the drawn items that hold a value of one of these entity types")
    args = parser.parse_args()
    items = generate(
        args.seed, args.count, args.long, args.variety, args.wide, args.prose, args.natural, args.plurals, args.hosts,
        args.apart)
    if args.holding:
        items = [item for item in items if any(entity["type"] in args.holding for entity in item["entities"])]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items))
    kinds = Counter(entity["type"] for item in items for entity in item["entities"])
    print(len(items), "items,", sum(not item["entities"] for item in items), "without a value;",
          sum(kinds.values()), "entities of", len(kinds), "types;",
          round(sum(item["seconds"] for item in items) / 3600, 2), "hours at the dev speaking rate")
