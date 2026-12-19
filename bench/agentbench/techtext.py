"""Write technical dictation for speech synthesis: the text to be written, and the script that sounds like it.

    uv --no-config run --project bench python bench/agentbench/techtext.py --seed 5 --count 200000 --output FILE.jsonl
    uv --no-config run --project bench python bench/agentbench/techtext.py --silent-marks --seed 5 --count 200000 \
        --output FILE.jsonl
    uv --no-config run --project bench python bench/agentbench/techtext.py stats

Run from the repository root. Text only: nothing here synthesizes, recognizes or reads an evaluation label; `stats`
alone reads the two training manifests, for counts. `generate(seed, count)` returns items `{"id", "canonical",
"acoustic", "terms", "sentences"}`. `canonical` is what a recognizer must write, each name in its public spelling.
`acoustic` is the same text with each name respelled the way a developer says it, for a synthesizer to read:
letters as spaced capitals, digits as words.

Names. One spelling per name, chosen by public support alone: the w2 prior's occurrence and document counts over
27,009 public developer documents and membership of the w1 catalogue's 44 public lists. Spellings that differ only
by case or by `-_./'` and spaces are one name. A spelling's evidence is its occurrences in the documents, plus
LISTED for each list that holds it when it has a capital: a list's lowercase may be only an identifier. Of the
spellings that pass the rules below, the name is the capitalised one with the most evidence when that is SHARE of
all the evidence, else the one with the most. A spelling passes when a list holds a spelling of the name or
DOCUMENTS documents use one, and

- it is not ordinary English in ordinary casing: every word lowercase and a dictionary word, a function word or a
  regular inflection. Such words joined by a hyphen or a dot pass only when a software list holds them, joined by
  an underscore when DOCUMENTS documents use them. A capitalised or upper-case dictionary word passes when a
  software list holds it or it has SHARE of the evidence in DOCUMENTS documents, unless half of its occurrences
  are inside a longer spaced spelling ("Hugging");
- unless a list holds it, it has no apostrophe, is no quantity ("30s", "4th") or dotted version ("v1.2.3"), and
  when spaced has a capital or digit in every word and a word that is not in the dictionary;
- it holds no offensive word, and none of `:@*!` or a non-ASCII letter;
- it can be said: at most three words, three joints of `._/-`, a slash only between parts of at most four
  characters, four digits in a row, SPELLED letters named one by one and SAID spoken words; no lone letter A,
  which a synthesizer reads as the article.

A plural that the documents use no more than its singular is left to the singular. A name's sampling weight is
1 + sqrt(documents + 2 * lists): the documents that use its spelling, scaled for a capitalised dictionary word by
its share of the evidence, and the lists that hold any spelling of it. Draws are systematic, so every name occurs
within one of its expected count.

Scripts. `Reader.scripts(name)` gives every plausible reading with its share. The rules, in order:

1. A word or run of letters in IRREGULAR is read as listed ("nginx": engine X). Nothing else is name-specific.
2. A word is cut at punctuation, digit boundaries and CamelCase humps ("HandBrakeCLI": hand brake C L I;
   "MLflow": M L flow, because "lflow" is not a word).
3. Punctuation: a dot is said, less often silent ("package.json": package dot jason; "Node.js": Node J S); a dash
   is silent, rarely said; an underscore is silent or said, and always said between dictionary words, so that
   plain prose is never the script of an identifier; a slash is silent or said; `+` is plus, `#` sharp, `&` and.
   The marks of one kind in a word are read alike.
4. Digits: one or two as a number, three as digit and pair ("256": two fifty six), four as pairs ("8080": eighty
   eighty), round thousands as such, longer runs and leading zeros digit by digit. Versions join their parts with
   point or dot, or with nothing before two digits ("3.11": three eleven).
5. A hump in FRAGMENTS is read as listed ("ctl": control, C T L or cuttle; "sql": sequel or S Q L; "py": pie).
6. Capitals: two are spelled. Up to five that are a dictionary word, or read like one, are said as the word or
   spelled ("RAM", "YOLO"), three from a vowel mostly spelled ("AWS"); others are cut as in rule 7 ("JSONL": jason
   L), spelled around a dictionary word in them ("SAML": sam L), or spelled. Six or more are no initialism and are
   read as rule 7 reads the same letters ("NVIDIA": N vidia).
7. A lowercase or capitalised hump that is a dictionary word keeps its spelling. A capitalised one of three letters
   that reads as a word is said ("Exa"), one of two said or spelled ("Hu"); two lowercase letters are spelled ("uv").
   Otherwise the first that applies: a cut into fragments and common words ("fastapi": fast A P I; "safetensors":
   safe tensors), or an unambiguous fragment cut from either end ("numpy": num pie; "kubectl": kube control); a
   leading x, e, i or u named before a common word ("xclip": X clip; "iframe": I frame); three letters from a
   vowel spelled or said ("env"); letters that read as one word kept as written ("Krita"); letters named around
   the part that reads as one ("rsync": R sync; "systemd": system D; "pngquant": P N G quant); every letter named
   ("lsblk": L S B L K).
8. A mixed-case run of at most five letters, half of them capitals and no hump a word, is read as rule 6 reads
   capitals ("LoRA": lora or L O R A; "NVMe": N V M E). A longer one that is a dictionary word is also read whole.

Carriers are the authored TEMPLATES, one to three names in 6-30 words, in the style of dictated messages, notes,
review remarks and instructions to a coding agent. `{p}` takes a name from a software list and `{n}` any name; the
other slots take ordinary phrases. An item is one to three sentences, as often as SENTENCES says. PLAIN of the
items are PROSE without a name, and so is half of the later sentences of the others. Changing a rule, a table, a
template or an input changes the output for a seed.

Silent marks. A recognizer taught to write a spoken mark as its word must not also be taught the symbol for that
sound. `generate(..., marks="silent")` and `--silent-marks` say no mark at all, and `canonical` stays the public
spelling. A mark is silent where rule 3 makes silence at least as likely as saying it: a dash, a slash, a dot
before "js", an underscore beside a part that is no word, dictionary or common ("pg_dump": P G dump, never
"env_file"). A version is said bare ("3.11": three eleven), and no reading holds a SPOKEN word, whatever letters
it comes from ("dotenv": dot env). A name left without a reading is left out: file names, dotted calls, most
versions, identifiers made of words, and names with `+`, `#` or `&`. So is a carrier that says a mark of its own.
Item ids start `techtext-silent-`.
"""

import argparse
import hashlib
import json
import math
import random
import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterable
from functools import cache
from itertools import pairwise, product
from pathlib import Path
from typing import NamedTuple

from phones import FUNCTION, ONSETS

DATA = Path("benchmarks/data/agentbench")
FORMS = DATA / "w2/prior/forms.jsonl"
SOURCES = DATA / "w1/catalog/sources.tsv"
ORDINARY = Path("Sources/VoiceCore/Resources/ordinary-words.txt")
MANIFESTS = (DATA / "tech/train.jsonl", DATA / "w1/fresh/train.jsonl")
PINS = {
    FORMS: "110201fdc6494a7c06fc3e92245660302ca66207a65f932d7dcf5d05c862659b",
    SOURCES: "10a3ab3e1c633c6fcc780b796b945fcb307b44fb63f5b1c9f66734df9c928c53",
    ORDINARY: "77d73723bd06ae5b848d8c7fc66347fb4347719a74fa35e531a0ff1c8e3e7ea9",
}
# Catalogue lists of words and interfaces rather than software: they make no name fit a `{p}` slot.
GENERIC = frozenset({
    "streetsidesoftware/cspell-dicts", "mdn/browser-compat-data", "errata-ai/Google",
    "sapegin/textlint-rule-terminology", "github/explore",
})

DOCUMENTS, SHARE, COMMON, LISTED = 5, 1 / 4, 20, 5
SPELLED, SAID, KEEP = 6, 10, 4
PLAIN = 0.15
SENTENCES = ((1, 2, 3), (75, 20, 5))
SAMPLE, FULL = 20_000, 200_000

Reading = list[tuple[str, float]]

FORM = re.compile(r"\.?[A-Za-z0-9]+(?:(?:[._/&' -]|\+\+?)[A-Za-z0-9]+)*(?:\+\+?|#)?")
UNSAID = re.compile(r"\d{5}|^0[xX][0-9A-Fa-f]+$|(?:[._/-].*){4}|(?: .*){3}|[^/ ]{5}/|/[^/ ]{5}")
UNITS = re.compile(r"(?:[\d.]+[a-z]+)+|[vV]\d+\.[\d.]+")
STEMS = "fuck shit bitch cunt nigg faggot porn whore slut pussy penis vagina hitler nazi rapist jizz dildo wank".split()
WORDS = frozenset("ass arse cock dick tit tits sex sexy anal rape cum fag piss boob boobs nsfw bdsm xxx".split())
ABBREVIATIONS = frozenset("etc vs eg ie cf".split())
VOWELS = frozenset("aeiouy")
ONSET = ONSETS | {"qw", "dj", "ll"}
CODAS = frozenset(
    "ck ct dt ft ld lf lk ll lm lp lt mb mp nc nd nf ng nk nt nv nx pt rb rc rd rf rg rk rl rm rn rp rs rt rv sc sk "
    "sm sp ss st th sh ch gh ph ff gg zz tt nn mm dd bb pp tz xt wk wn wl wd tch nch rch rth nth ndt ngs nds nts "
    "nks mps rts rds rks rms rns lls sts cks cts fts lds lts lks pts rst nst nct mpt rld rsh lch lth".split()
)
RUNS = re.compile(r"[aeiouy]+|[^aeiouy]+")
HUMP = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
PART = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)*|\d+(?:\.\d+)*|.")
ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen"
ONES = f"{ONES} seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
SHORT = frozenset("go up in on my no to".split())
# The words a recognizer writes as said for a renderer to turn into marks: no silent-mode reading of a name has one.
SPOKEN = frozenset("dot dash underscore slash plus at colon".split())


def cross(*readings: Reading) -> Reading:
    """One alternative of each reading in order, shares multiplied and summing to one, the KEEP heaviest."""
    out = {"": 1.0}
    for reading in readings:
        step: dict[str, float] = defaultdict(float)
        for head, weight in out.items():
            for said, share in reading:
                step[f"{head} {said}".strip()] += weight * share
        out = dict(sorted(step.items(), key=lambda item: (-item[1], item[0]))[:KEEP])
    total = sum(out.values())
    return [(said, weight / total) for said, weight in out.items()]


def table(text: str) -> dict[str, Reading]:
    """`key: reading=weight | reading` lines as readings by key; an unweighted reading weighs one."""
    readings = {}
    for line in text.strip().splitlines():
        key, _, values = line.partition(":")
        parts = (value.partition("=") for value in values.split("|"))
        readings[key] = cross([(said.strip(), float(weight or 1)) for said, _, weight in parts])
    return readings


# Whole words, by their letters and digits in lowercase, that no rule below reads the way developers do.
IRREGULAR = table("""
nginx: engine X
postgresql: postgres Q L=3 | postgres
sqlite: S Q lite | sequel lite
k8s: K eight S=3 | kates
latex: lay tech | lah tech
tex: tech
wifi: wifi
ieee: I triple E
onnx: onyx=2 | O N N X
arxiv: archive
scsi: scuzzy
gnu: G N U | guh new
""")
# Humps with a spoken form of their own.
FRAGMENTS = table("""
api: A P I
url: U R L
uri: U R I
sql: sequel | S Q L
js: J S
ts: T S
es: E S
db: D B
ui: U I
ux: U X
io: I O
ai: A I
os: O S
id: I D
ip: I P
ci: C I
fs: F S
cli: C L I
gui: gooey=3 | G U I
gpu: G P U
cpu: C P U
json: jason
yaml: yammel
yml: yammel | Y M L
http: H T T P
https: H T T P S
html: H T M L
css: C S S
xml: X M L
py: pie=5 | P Y
qt: cute | Q T
vue: view
sci: sigh
ctl: control=5 | C T L=3 | cuttle=2
cmd: command | C M D
src: source=3 | S R C=2
pkg: package=3 | P K G=2
cfg: config=3 | C F G=2
tmp: temp=3 | T M P=2
std: standard | S T D
fmt: format=5 | F M T=3 | fumpt=2
ctx: context=3 | C T X=2
msg: message=3 | M S G=2
img: image=3 | I M G=2
str: string=3 | S T R | stir
usr: user=3 | U S R=2
adm: admin=3 | A D M=2
txt: text | T X T
""")
# Fragments spelled out however they are read, those that split from a part that is not a common word, and those
# that only begin a word, where the same letters end a plural.
LETTERS = frozenset("api url uri js ts es db ui ux io ai os id ip ci fs cli gpu cpu http https html css xml".split())
LOOSE = frozenset("sql js db http https json yaml html css xml py ctl".split())
HEADS = frozenset({"es", "ts"})

# Slots: {p} a name from a software list, {n} any name, the rest one of FILLERS.
TEMPLATES = """
Install {p} {where} and tell me if anything breaks.
Upgrade {p} to the latest release and run the tests again.
Pin {p} to the version we had before the last deploy.
Remove {p} from the project, since nothing imports it anymore.
Set up {p} for {thing} and commit the config.
Add {p} to the setup instructions in the docs.
Check whether {p} is already installed {where}.
Wire {p} into {thing} and show me the diff before you commit.
Replace the hand-rolled code in {thing} with {p}.
Write a small wrapper around {p} so we can swap it out later.
Run {p} against {thing} and summarize what it reports.
Find out why {p} keeps timing out {where}.
Roll back the {p} upgrade, because it broke {thing}.
Open the {p} config and turn on verbose logging.
Look at how we call {p} and tell me if we are doing it wrong.
Draft a migration plan for moving {thing} to {p}.
Benchmark {p} against what we use today and write up the numbers.
Make sure {p} starts automatically after a reboot.
Add a health check for {p} to the monitoring page.
Update the {p} settings so {thing} stops failing.
Read the {p} changelog and tell me what changed in the last release.
Disable {p} for now and see whether the error goes away.
Clean up the leftover {p} files from the old setup.
Document how we use {p}, especially the parts that surprised us.
Give me a one-paragraph summary of what {p} is good for.
Try the same thing with {p} and compare the results.
Add {p} to the allow list so the firewall stops blocking it.
Restart {p} and watch the logs for a minute.
Check the {p} docs for a setting that controls the timeout.
Move the {p} credentials out of the repo and into the secret store.
Configure {p} so that it only runs on the main branch.
Generate a starter config for {p} with sensible defaults.
Figure out which version of {p} we are running {where}.
Use {p} for this instead of writing another script.
Before you change anything, back up the {p} data.
Add a test that fails if {p} is missing from the environment.
Go through the {p} warnings one by one and fix the easy ones.
Reinstall {p} from scratch, because the current setup is a mess.
Stop {p} before you run the migration, then start it again.
Check if {p} has an option to export everything as plain text.
Search the codebase for {n} and list every file that uses it.
Rename the old setting to {n} so it matches the docs.
Explain {n} to me in two or three sentences.
Add a comment that explains why we need {n} here.
Look up what {n} means and add it to the glossary.
Find every place where we handle {n} and make them consistent.
Write down what you learn about {n} in the notes file.
Add {n} to the spelling dictionary so the linter stops complaining.
Check the logs for {n} and tell me when it first showed up.
Search the old branch for {n} and see if it was ever used.
Summarize what the docs say about {n} before you start.
Put {n} in the title of the pull request so reviewers can find it.
Make a list of everything in {thing} that touches {n}.
Add a section on {n} to the onboarding guide.
Show me an example of {n} from our own code.
Keep {n} exactly as it is spelled in the upstream docs.
Mention {n} in the release notes so nobody is surprised.
Tell me which part of {thing} depends on {n}.
Double check the spelling of {n} in the error messages.
Skip anything related to {n} for now and focus on the rest.
Start by reading the part of the spec that covers {n}.
Compare how the two branches deal with {n}.
Flag every warning that mentions {n} in the build output.
Translate the comment about {n} into plain English.
Collect the open questions about {n} in one document.
Does {p} work {where}, or do we need something else?
Can you check whether {p} supports what we need for {thing}?
Is {p} still maintained, or should we look for a replacement?
How hard would it be to move {thing} over to {p}?
Why does {p} use so much memory {where}?
Has anyone on the team used {p} before?
What would we lose if we dropped {p} entirely?
Which version of {p} are we running {where}?
Is there a way to make {p} start faster?
Do we pay for {p}, or are we on the free plan?
Could {p} be the reason {thing} got slower?
Where does {p} keep its config files?
Did the {p} update go out {past}?
How do I tell {p} to ignore a folder?
Can {p} run without network access?
Who set up {p} in the first place?
Is it safe to restart {p} in the middle of the day?
What does {p} do when the disk is full?
Should we move from the hosted plan to running {p} ourselves?
Does the new release of {p} fix the bug we reported?
Would {p} be overkill for a project this small?
Is there a dry run mode in {p} that we could try first?
Can you find out how {p} handles retries?
Why is {p} showing up in the dependency tree at all?
Do you know if {p} can read the old format?
How long does {p} keep its logs by default?
What happens to {thing} if {p} goes down?
Are we allowed to use {p} under its current license?
Is {p} the right tool for this, or am I overthinking it?
Does {p} have a plugin for our editor?
What does {n} actually stand for in this context?
Can you explain what {n} means in this context?
Where in the code do we deal with {n}?
Is {n} something we need to worry about right now?
Why does the log keep mentioning {n}?
Do we have any tests that cover {n}?
How is {n} different from what we had before?
What is the correct way to spell {n} in the docs?
Does anyone remember why we added {n}?
Is {n} documented anywhere besides the wiki?
Which team owns the part of the system that handles {n}?
Did you mean {n} when you said that {past}?
Should the docs mention {n} at all?
How often does {n} come up in the support tickets?
Is there a short definition of {n} I can paste into the ticket?
Who can I ask about {n} if the docs are unclear?
Do the release notes say anything about {n}?
Can we get rid of {n} without breaking {thing}?
What exactly goes wrong when {n} is missing?
Is {n} the same thing in both environments?
I moved {thing} over to {p} {past}, and so far it looks stable.
We switched to {p} {past} and the build got noticeably faster.
I set up {p} {where} and it worked on the first try.
I finally got {p} running {where} after fighting with it all morning.
{p} crashed again {past}, and I still do not know why.
{p} is up and running, but I have not tested the failover yet.
The {p} upgrade went fine, and nobody noticed any downtime.
I spent most of today reading the {p} docs.
We are still waiting for the {p} license to be approved.
I rolled back {p} because the new version broke {thing}.
{p} handles this much better than the old script did.
I tried {p} for a week and went back to what I had before.
The team decided to keep {p} for another quarter.
I am halfway through moving {thing} to {p}.
{p} was the bottleneck, and the fix was a single setting.
Our trial of {p} ends {when}, so we need to decide soon.
I wrote a short guide on how we use {p}.
I had to reinstall {p} twice before it picked up the new config.
{p} is now part of the default setup for new laptops.
I gave up on {p} and wrote a small script instead.
{p} sends an alert whenever {thing} fails.
So far {p} has been the most reliable part of the stack.
I am not convinced {p} is worth the extra complexity.
We lost an hour {past} because {p} was pointing at the wrong server.
I updated {p} {where}, and the warning is gone.
{p} takes about a minute to start, which is slower than I expected.
Everything works except the {p} integration, which still times out.
I asked {team} to look into the {p} problem.
{team} already uses {p}, so we can borrow their setup.
I left {p} running overnight to see if the memory leak shows up.
The outage {past} was caused by an expired {p} token.
I added {p} to the list of tools we need to review.
After the update {p} stopped reading the old settings file.
I installed {p} {past} and already rely on it every day.
{p} keeps asking me to log in again, which is getting annoying.
The new version of {p} finally supports what we asked for.
I found a workaround for the {p} bug, but it is ugly.
I am testing {p} on a copy of {thing} first.
It turns out {p} was never enabled {where}.
We only use a small part of {p}, so the upgrade should be easy.
I finally understand how {n} works, and it is simpler than I thought.
The bug was in the code that handles {n}.
I added a test for {n}, and it passes locally.
The docs for {n} are out of date, so I will fix them.
I renamed everything that still said {n} in the old style.
We spent the whole meeting talking about {n}.
The warning about {n} is harmless, but it clutters the output.
I traced the failure back to {n}.
Support for {n} landed {past}, but nobody has tried it yet.
I am still not sure whether {n} is the right name for this.
The part about {n} took longer than everything else combined.
I left a note about {n} in the ticket.
The first draft of the section on {n} is ready for review.
{n} came up again in the review, so we should settle it.
{n} is mentioned in three places, and they do not agree.
{n} was misspelled in half of the comments, so I fixed those.
I learned about {n} {past} and I already want to use it everywhere.
The numbers for {n} look wrong, so I am checking the query.
My notes on {n} are in the shared folder.
{team} asked for more detail on {n}.
This would be simpler if we let {p} handle the retries.
I would rather not add {p} as a dependency just for this.
Please do not call {p} directly here, go through the wrapper.
The {p} call needs a timeout, otherwise it can hang forever.
Can we use {p} here instead of shelling out?
Nice, moving this to {p} removes a lot of code.
This change assumes {p} is installed, which is not true {where}.
We should mock {p} in this test so it does not hit the network.
Looks good, but the {p} version in the lockfile is still the old one.
I think {p} already does this for us, so the helper is not needed.
Please add a comment that says why {p} is pinned.
The {p} client is created on every request, which is wasteful.
This breaks if {p} returns an empty response.
Minor point, but the docs spell it {n}, not the way it is written here.
The variable name should say {n}, since that is what it holds.
This comment still talks about {n}, which we removed {past}.
Please spell {n} the same way everywhere in this file.
I do not think {n} belongs in this module.
The test name mentions {n}, but the test checks something else.
Can you split the {n} changes into their own pull request?
The handling of {n} looks right, but it needs a test.
This is the third place where we parse {n} by hand.
I would move the {n} logic out of the handler.
The error message should mention {n} so people know what to fix.
We agreed to stop using {n} in new code.
Small thing, the log line says {n} twice.
This only works because {n} happens to be set {where}.
The fallback for {n} is never reached, as far as I can tell.
Why is {n} hard coded here instead of read from the config?
The doc comment for {n} is copied from somewhere else and does not fit.
Note to self: try {p} for {thing} before writing anything custom.
Note to self: the {p} trial ends {when}, so cancel or pay.
Note to self: ask {team} how they set up {p}.
Note to self: {p} needs a restart after every config change.
Note to self: look up {n} {when}, because I keep forgetting what it means.
Note to self: the docs call it {n}, so use that name in the ticket.
Note to self: write down the {p} settings before the laptop gets wiped.
Note to self: renew the {p} subscription {when}.
Hi {who}, could you send me the {p} config you use?
Hi {who}, I installed {p} {where}, so you can stop using the old tool.
Hi {who}, do you have a minute to explain {n} to me?
Hi {who}, the {p} dashboard is showing errors again.
Hi {who}, I think the issue {past} was caused by {p}.
Hi {who}, thanks for the tip about {p}, it saved me a lot of time.
Hi {who}, can you add me to the {p} account?
Hi {who}, I updated the page about {n}, so please take a look.
Hey {who}, is {p} down for you too?
Hey {who}, what was the name of that tool again, was it {p}?
Thanks for the help with {p}, everything is working now.
Thanks for pointing me to {p}, I had never heard of it.
Remind me to update {p} {when}.
Remind me to ask {team} about {n} {when}.
Remind me {when} to check whether {p} finished the import.
Reminder: the {p} certificate expires soon, so renew it {when}.
Quick update: {p} is back, and {thing} is working again.
Quick question: does anybody here know {n} well?
Heads up, {p} will be offline {when} for maintenance.
Heads up, I am going to restart {p} {when}.
For the record, I was against adding {p} from the start.
One more thing, please do not forget about {n}.
Hi {who}, I moved {thing} to {p} {past}, so {team} can stop using the old setup {where}.
Hi {who}, {team} asked whether {p} is ready, and I said we would know more {when}.
Before we roll {p} out {where}, I want {team} to test it against {thing} and report back.
I know {team} likes {p}, but {thing} broke twice {past}, so I would wait until we understand why.
I switched from {p} to {p} {past}, and I am not going back.
Should we use {p} or {p} for {thing}?
Can you compare {p} and {p} and tell me which one fits better?
We replaced {p} with {p}, and the bill went down.
Does {p} work together with {p}, or do they conflict?
I use {p} at work and {p} at home.
Move the data from {p} to {p} and verify the row counts.
{p} is faster, but {p} is much easier to set up.
Set up {p} so that it forwards everything to {p}.
The export from {p} does not load into {p} without changes.
I connected {p} to {p}, and the sync works both ways.
We keep the code in {p} and the tickets in {p}.
Is {p} a drop-in replacement for {p}?
Check whether {p} can read the files that {p} writes.
The migration from {p} to {p} is planned for next month.
{team} prefers {p}, but everyone else is used to {p}.
If {p} is not available, fall back to {p}.
I tried both {p} and {p}, and neither one solved it.
The tutorial uses {p}, but the same steps work with {p}.
Run {p} first, and only then start {p}.
We do not need both {p} and {p}, so pick one.
{p} talks to {p} over the local network.
I would pick {p} over {p} for anything new.
Hi {who}, are you still using {p}, or did you move to {p}?
Note to self: {p} and {p} do not work well together.
After the update, {p} no longer shows up in {p}.
Use {p} for the backend and {p} for the frontend.
The plugin connects {p} with {p}, which saves a manual step.
I pointed {p} at the new server, but {p} still uses the old one.
Is the problem in {p} or in {p}?
Add {p} next to {p} in the list of supported tools.
Our setup is {p} in front and {p} behind it.
What does {p} offer that {p} does not?
{p} works fine, so I see no reason to try {p}.
First install {p}, then point {p} at it.
We moved {thing} from {p} to {p} {past}, and {team} has not reported a single problem since.
Does {p} support {n}, or do we need a plugin for that?
Turn on {n} in the {p} settings and try again.
The {p} docs have a whole chapter on {n}.
I think {p} uses {n} under the hood.
How do I enable {n} in {p}?
{p} complains about {n} every time it starts.
Ask {team} whether {p} can handle {n}.
We picked {p} mostly because of how it handles {n}.
The {p} release notes mention {n} for the first time.
Is {n} turned on by default in {p}?
Configure {p} to use {n} instead of the default.
I read that {p} dropped support for {n}.
The crash happens when {p} tries to load {n}.
Without {n}, {p} is too slow for {thing}.
Can you check how {p} deals with {n}?
In {p}, the setting is called {n}.
According to the docs, {n} only works with {p}.
I had to disable {n} to get {p} to start.
What is the difference between {n} and {n}?
Is {n} just another name for {n}?
People keep confusing {n} with {n}, so the docs should explain both.
The guide covers {n} but says nothing about {n}.
Replace {n} with {n} everywhere in {thing}.
We support {n} today, and {n} is next on the list.
Explain how {n} relates to {n}.
I would explain {n} first and then introduce {n}.
Add both {n} and {n} to the glossary.
The old code used {n}, and the new code uses {n}.
Does {n} have anything to do with {n}?
The question is whether we need {n} or {n} here.
Rename {n} to {n} and update the tests.
First we should agree on {n}, and then we can talk about {n}.
Note to self: {n} and {n} are not the same thing.
The error mentions {n}, but the real cause is {n}.
I mixed up {n} and {n} in the last message, sorry about that.
The table lists {n} right next to {n}.
{n} depends on {n}, so the order matters.
{n} is fine, but {n} still needs work.
We use {p} for the code, {p} for the builds and {p} for the alerts.
Compare {p}, {p} and {p}, and recommend one for {thing}.
I have tried {p}, {p} and {p}, and none of them felt right.
The stack is {p}, {p} and {p}, and all three need an update.
Does {p} work with both {p} and {p}?
Move everything from {p} and {p} into {p}.
The options on the table are {p}, {p} and {p}.
Hi {who}, which do you prefer, {p}, {p} or {p}?
The doc should define {n}, {n} and {n} before it uses them.
Add {n}, {n} and {n} to the list of terms we spell out.
Is it {n}, {n} or {n} that we are supposed to use here?
The report mentions {n}, {n} and {n} without explaining any of them.
Set up {p} with {n} turned on and {n} turned off.
In {p}, {n} and {n} are separate settings.
Can {p} handle both {n} and {n}?
{p} supports {n} out of the box, but {n} needs a plugin.
Use {p} to convert {n} into {n}.
We moved from {p} to {p} mainly because of {n}.
Both {p} and {p} claim to support {n}.
Ask whether {p} or {p} is better at {n}.
Note to self: check how {p} and {p} each handle {n}.
The pipeline goes from {p} through {p} to {p}.
Connect {p} to {p}, and send the errors to {p}.
The notes cover {n} and {n}, but they skip {n}.
I keep mixing up {n}, {n} and {n}.
{p} reads {n} and writes {n}.
For {thing} we need {p}, {p} and a little patience.
The demo shows {p} talking to {p} through {p}.
Start {p}, wait for {p}, and then open {p}.
We should document {n} and {n} in the {p} guide.
Hi {who}, I set up {p} {where} {past}, and it has been running without a single problem ever since.
Can you check why {p} keeps failing {where}, and tell me whether it is something we changed or something on their side?
Note to self: before the next release, read the {p} docs again and make sure we are not relying on anything deprecated.
I spent the whole afternoon trying to get {p} to work {where}, and in the end the problem was a missing permission.
Please look at how {thing} uses {p}, and tell me whether we could remove it without breaking anything important.
We have been using {p} for about a year now, and the only real complaint is how long it takes to start.
Before you touch {thing}, make a note of the current {p} settings so we can put everything back if it goes wrong.
Thanks for setting up {p} {past}, it already caught two problems that we would have missed otherwise.
If {p} turns out to be too slow for {thing}, we can always go back to the old setup and try again later.
I would like to try {p} on a small project first, so that we understand the limits before we commit to it.
Remind me {when} to check whether the {p} bill went down after we turned off the features nobody uses.
The short version is that {p} works well {where}, but I would not trust it with anything important yet.
Could you write a short guide for {team} that explains how to install {p} and what to do when it fails?
I talked to {team} {past}, and they would rather keep {p} than spend another month moving to something new.
Everything in {thing} depends on {p} now, so we should have a plan for what happens when it is not available.
Hey {who}, do you remember which setting in {p} fixed the problem we had {past}, because it is back again?
Can you explain how {n} works in simple terms, because the docs assume that I already know what it is?
Note to self: the section on {n} needs a real example, since the current one confuses everyone who reads it.
I keep running into {n} in the docs, and every page seems to use the word in a slightly different way.
Before we go any further, I want to be sure that we all mean the same thing when we say {n}.
Please check every place where {thing} mentions {n}, and make sure the spelling matches what the docs use.
Hi {who}, could you take a quick look at the part about {n} and tell me whether I got it right?
The review comment was about {n}, and I think the simplest fix is to rename it and add a short note.
It took me a while to see it, but the failure {where} only happens when {n} is turned on.
I have been comparing {p} and {p} all week, and I still cannot decide which one is the better fit for us.
We started with {p}, moved to {p} {past}, and so far nobody on the team wants to go back.
Can you find out whether {p} works with {p}, because the docs say yes and the forum says no?
Please move {thing} from {p} to {p}, and keep the old setup running until we are sure nothing is missing.
Hi {who}, I think the problem starts in {p} and only shows up later in {p}, which is why it was so hard to find.
If we replace {p} with {p}, we save some money, but we also lose the one feature that {team} relies on.
The plan is to keep {p} for now and try {p} on a single project, so that we can compare them fairly.
Note to self: ask {team} whether they chose {p} over {p} for a good reason or just out of habit.
I turned on {n} in {p} {past}, and the difference was obvious as soon as the next build finished.
Does {p} handle {n} on its own, or do we still have to write that part ourselves like we did before?
The docs for {p} mention {n} only once, so I am not sure whether it is really supported or just planned.
Check whether {n} is enabled in {p} {where}, because that would explain the errors we have been seeing.
Most of the confusion comes from the fact that {n} and {n} sound similar but mean very different things.
Can you write one paragraph that explains when to use {n} and when to use {n}, with an example of each?
We agreed {past} that {n} is the name we use in the docs, and that {n} only appears in the code.
We tried {p} first, then {p}, and in the end we settled on {p} because it was the easiest one to maintain.
Hi {who}, the short answer is that {p} and {p} both work, but only {p} does what we need without extra setup.
Please compare how {p}, {p} and {p} handle large files, and put the results in a table I can share with {team}.
The new setup uses {p} with {n} turned on, and it sends everything it finds to {p} for review.
I need a short note for {team} that explains {n}, {n} and {n} without assuming any background.
Once {p} is in place, we can retire {p} and stop paying for {p} at the end of the month.
""".strip().splitlines()
PROSE = """
Run the tests again and tell me which ones fail.
Show me the diff before you commit anything.
Revert the last change, because it broke {thing}.
Add a test for the empty case and make sure it passes.
Split this function into smaller pieces and keep the behavior the same.
Find out why {thing} is so slow {where}.
Read what the logs recorded {past} and summarize what went wrong.
Rename the variable so it says what it actually holds.
Write a short summary of the changes for {team}.
Clean up the unused imports and run the linter again.
Open a pull request and add {team} as a reviewer.
Do not touch the tests, just fix the code.
Make the error message clearer so people know what to do next.
Look at the failing job and tell me whether it is our fault.
Remove the debug output before you push.
Update the docs to match the new behavior.
Restart the service and watch the logs for a minute.
Go back to the version that worked {past} and compare the two.
Explain what this function does, line by line.
Add a retry with a short delay, and stop after three attempts.
Move the secrets out of the code and into the environment.
Check whether the fix also works {where}.
Keep the change small, and do not refactor anything else.
Start with the failing test and work backwards from there.
Draft a message to {team} that explains the delay.
Run the same query {where} and compare the row counts.
Bump the version number and tag the release.
Put the long explanation in a comment above the function.
Give me three options and say which one you would pick.
Stop and ask me before you delete anything.
Search the code for places that still use the old name.
Write the migration first, and then update the model.
Make a backup of {thing} before you start.
Try the simplest fix first and measure again.
Summarize the open issues and sort them by how urgent they are.
Leave the formatting alone and only change the logic.
Check that {thing} still works after the update.
Add logging around the slow part so we can see where the time goes.
Describe the bug in one paragraph and attach the stack trace.
Finish the cleanup {when} and send me the summary.
Why does {thing} fail only {where}?
Can you tell me what changed between the two releases?
Did the deploy {past} finish without errors?
How long does the full test run take now?
Is there a simpler way to do this?
Who reviewed the change that went out {past}?
Do we still need this code, or can we delete it?
What happens if the request times out halfway through?
Where is the setting that controls the cache size?
Could the slowdown be caused by the change we made {past}?
Is it safe to run the migration during the day?
Which branch has the latest version of {thing}?
Can we ship this {when}, or is that too optimistic?
Does the fix need a migration, or is it only code?
How many users were affected by the outage {past}?
Why is the build green locally and red on the server?
Should I open a new ticket or reopen the old one?
What is the plan if the rollback does not work?
Do the tests cover the case where the file is empty?
Have you heard back from {team} about the review?
When was the last time anyone restored from the backup?
Is the error coming from our code or from the server?
Are we sure the numbers on the dashboard are right?
Would it help to add an index on that column?
How do I reproduce the problem on my machine?
I fixed the bug in {thing}, and the tests pass again.
The deploy went out {past}, and nobody has complained so far.
I am still looking into why {thing} is slow.
The build is broken again, and I think it is my fault.
I pushed a fix, but it needs another pair of eyes.
We decided to postpone the release until {team} signs off.
I spent the morning chasing a bug that turned out to be a typo.
The migration finished {past} without any errors.
I cleaned up the old branches, so the list is much shorter now.
The tests pass on my machine but fail {where}.
I wrote the first draft of the design document.
The server ran out of disk space {past}, so I cleared the old logs.
I merged the change, and I will keep an eye on the error rate.
The fix is ready, but I want to test it {where} first.
I talked to {team}, and they are fine with the plan.
The numbers look better after the change, but it is too early to tell.
I am blocked until the review comes back.
The job failed twice {past}, and then it passed without any changes.
I added more logging, so next time we will know what happened.
We are behind schedule, mostly because of the testing.
I reverted the change, and the errors stopped right away.
The new version is noticeably faster on large files.
I have not touched {thing} since the last release.
Half of the tickets are done, and the rest should be finished {when}.
The root cause was a missing index, not the code.
I updated the docs, but the screenshots are still old.
The backup took longer than expected, but it finished.
Everything is deployed except {thing}.
I found the problem, and it is a one line fix.
The review is done, and there are only a few small comments.
This function is doing too many things at once.
Please add a test for the case where the list is empty.
I would split this into two smaller changes.
The name of this variable is misleading.
This loop runs a query on every pass, which will be slow.
Can you explain why this check is needed?
The comment says one thing and the code does another.
This will fail if the file does not exist.
Looks good to me, but please fix the typo in the comment.
I think this belongs in a separate module.
We should handle the error instead of ignoring it.
The change is fine, but the description needs more detail.
Please do not mix formatting changes with real changes.
This is hard to read, so maybe pull the condition into a helper.
The default value here surprised me.
Nice cleanup, this is much easier to follow now.
The timeout is too short for slow connections.
Are we sure this is safe to run twice?
This test passes even when the code is wrong.
I would keep the old behavior behind a flag for now.
Note to self: check the error rate {when}.
Note to self: write down the steps before I forget them.
Note to self: the fix for {thing} is still not deployed.
Note to self: ask {team} about the budget {when}.
Hi {who}, the build is fixed, so you can pull again.
Hi {who}, can you review my change {when}?
Hi {who}, I will be late to the meeting, so please start without me.
Hi {who}, thanks for catching that bug before it went out.
Hi {who}, do you know who owns {thing}?
Hey {who}, did you see the alert {past}?
Remind me to rotate the keys {when}.
Remind me to follow up with {team} {when}.
Thanks for the quick review, I will merge it {when}.
Quick update: {thing} is back to normal.
Heads up, I am going to deploy {when}.
Let me know when the tests are green, and I will take another look.
Sorry for the noise, the alert was a false alarm.
For context, this has been broken since the last release.
One more thing, please update the ticket when you are done.
That is all for today, and I will pick this up again tomorrow.
I looked into the failure {past}, and it turned out that the test was wrong and the code was fine all along.
Before you start on anything new, please finish the cleanup we talked about and send me a short summary.
Can you go through the open tickets and tell me which ones are still relevant and which ones we can close?
The plan for this week is to fix the flaky tests first and then look at the performance problem {where}.
I am not sure why {thing} got slower, but it started right after the change that went out {past}.
Hi {who}, I read through your change, and I only have two small comments, so feel free to merge it after that.
Note to self: write down what we decided in the meeting before everyone remembers it in a different way.
If the fix does not work {where}, roll it back right away and let me know, and we will try something else.
Please keep the first version as simple as possible, and we can add the extra options once people ask for them.
We should agree on how to name things before we write any more code, because the current mix is confusing.
I want to understand why this happened before we change anything, so start by reading what the logs recorded {past}.
Thanks for staying late {past}, the release went out on time and nobody outside the team noticed the problem.
The simplest explanation is that two jobs ran at the same time and both tried to write to the same file.
Could you add a short section to the docs that explains how to run the tests and what to do when they fail?
Let me know {when} whether the numbers look right, and if they do not, we will go through them together.
""".strip().splitlines()
FILLERS = {
    "who": "Daniel Sarah Michael Rachel Peter Laura Kevin Martin Hannah Victor Nina Samir Elena Tomas Priya".split(),
    "thing": (
        "the build|the deploy script|the test suite|the login page|the search index|the nightly job"
        "|the staging database|the release branch|the config file|the payment service|the mobile app|the dashboard"
        "|the migration|the cache layer|the export job|the signup form|the background worker|the admin panel"
        "|the data pipeline|the upload handler|the billing module|the docs site|the import script"
        "|the notification service|the old monolith|the reporting job|the checkout flow|the internal wiki"
        "|the backup job|the landing page"
    ).split("|"),
    "where": (
        "on staging|in production|on my laptop|on the build server|in the container|on the new cluster"
        "|in the test environment|on the office network|in the dev environment|on the shared runner|on the old server"
        "|in the sandbox"
    ).split("|"),
    "when": (
        "tonight|this afternoon|before the release|after lunch|tomorrow morning|by Friday|before the demo|this week"
        "|over the weekend|first thing tomorrow|before standup|by the end of the day"
    ).split("|"),
    "past": (
        "yesterday|last night|last week|this morning|over the weekend|after the last deploy|two days ago|earlier today"
        "|on Monday|last sprint"
    ).split("|"),
    "team": (
        "the platform team|the data team|the frontend team|the support team|the security team|the new intern"
        "|our contractor|the backend team|the on-call engineer|the release manager|the design team|my manager"
    ).split("|"),
}
SLOT = re.compile(r"\{(\w+)\}")
OPENING = re.compile(r"Hi |Hey |Note to self|Thanks ")
# Carriers by whether they hold a name and whether they open an item: only a first sentence greets or thanks.
CARRIERS = {
    (named, first): [t for t in (TEMPLATES if named else PROSE) if first or not OPENING.match(t)]
    for named in (True, False)
    for first in (True, False)
}


def spell(letters: str) -> str:
    return " ".join(letters.upper())


def wordlike(low: str) -> bool:
    """Whether lowercase letters read as one English-like word: a vowel, and consonant runs that open, close or
    bridge a syllable. A synthesizer says such a word about as a developer meeting it in print would."""
    runs = RUNS.findall(low)
    if re.search(r"q(?![uw])|(.)\1\1|[aeiouy]{5}", low) or not any(run[0] in VOWELS for run in runs):
        return False
    for i, run in enumerate(runs):
        if run[0] in VOWELS or len(run) == 1:
            continue
        if i == 0:
            ok = run in ONSET
        elif i == len(runs) - 1:
            ok = run in CODAS or (run[-1] == "s" and (run[:-1] in CODAS or run[:-1] in set("bcdfgklmnprtvw")))
        else:
            ok = len(run) == 2 or any(
                (k == 1 or run[:k] in CODAS) and (k == len(run) - 1 or run[k:] in ONSET) for k in range(1, len(run))
            )
        if not ok:
            return False
    return True


def tens(n: int) -> str:
    return ONES[n] if n < 20 else TENS[n // 10 - 2] + (f" {ONES[n % 10]}" if n % 10 else "")


def pair(digits: str) -> str:
    """Two digits after others: "04" is oh four, "00" hundred."""
    return "hundred" if digits == "00" else f"oh {ONES[int(digits)]}" if digits[0] == "0" else tens(int(digits))


def number(digits: str) -> Reading:
    """Rule 4 for one run of digits."""
    single = " ".join(ONES[int(d)] for d in digits)
    if len(digits) == 1 or len(digits) > 4 or digits[0] == "0":
        return [(single, 1.0)]
    if len(digits) == 2:
        return [(tens(int(digits)), 0.85), (single, 0.15)]
    if digits.endswith("000"):
        return [(f"{ONES[int(digits[0])]} thousand", 1.0)]
    head = ONES[int(digits[0])] if len(digits) == 3 else tens(int(digits[:2]))
    return [(f"{head} {pair(digits[-2:])}", 0.75), (single, 0.25)]


def version(text: str, quiet: bool = False) -> Reading:
    """Rule 4 for dotted runs: a part after a dot is read digit by digit when it has three digits or opens with 0.
    `quiet` keeps only the reading that says no mark."""
    first, *rest = text.split(".")
    if not rest:
        return number(first)
    parts = [number(first)[0][0]]
    for part in rest:
        single = len(part) > 2 or (len(part) > 1 and part[0] == "0")
        parts.append("oh" if part == "0" else " ".join(ONES[int(d)] for d in part) if single else number(part)[0][0])
    bare = [(" ".join(parts), 0.25)] * (len(rest) == 1 and len(rest[0]) == 2 and rest[0][0] != "0")
    return cross(bare if quiet else [(" point ".join(parts), 0.6), (" dot ".join(parts), 0.4)] + bare)


def sayable(script: str) -> bool:
    """Short enough to say, and without a lone letter A, which a synthesizer reads as the article."""
    said = script.split()
    letters = [len(word) == 1 and word.isupper() for word in said]
    beside = [any(letters[max(i - 1, 0) : i] + letters[i + 1 : i + 2]) for i in range(len(said))]
    lone = any(word == "A" and not near for word, near in zip(said, beside, strict=True))
    return 0 < len(said) <= SAID and sum(letters) <= SPELLED and not lone


class Reader:
    """Reads names aloud. `ordinary` is the dictionary; `common` holds the lowercase words developer documents use
    often, which are the parts a longer name is cut into."""

    def __init__(self, ordinary: set[str], common: set[str] | None = None):
        self.ordinary = ordinary
        self.common = ordinary if common is None else common
        self._words: dict[str, Reading] = {}

    def plain(self, low: str) -> bool:
        """A dictionary headword, a function word, a common abbreviation or a regular inflection, the plural of one
        in -ing or -er included. A bare s needs three letters before it, so that an initialism is not the plural
        of a two-letter word."""
        known = self.ordinary
        if low in known or low in FUNCTION or low in ABBREVIATIONS:
            return True
        for suffix in ("s", "es", "ed", "ing", "ly", "er", "est"):
            stem = low[: -len(suffix)]
            if low.endswith(suffix) and len(stem) > 1 + (suffix == "s"):
                doubled = stem[-1] == stem[-2] and stem[:-1] in known
                if stem in known or stem + "e" in known or doubled or (stem[-1] == "i" and stem[:-1] + "y" in known):
                    return True
        return low.endswith(("ings", "ers")) and self.plain(low[:-1])

    def reads(self, low: str) -> bool:
        """Whether a synthesizer says the letters as a developer would: a word, or letters that read as one."""
        return low not in ABBREVIATIONS and (self.plain(low) or wordlike(low))

    def solid(self, low: str) -> bool:
        """A part a name may be cut into: a fragment, or a common word that reads as written."""
        return low in FRAGMENTS or low in SHORT or (len(low) > 2 and low in self.common and self.reads(low))

    def compound(self, low: str) -> list[str]:
        """The cut into two or three solid parts with the fewest parts, then the fewest fragments, then the longest
        shortest part; empty when there is none."""
        cuts = [[low[:i], low[i:]] for i in range(2, len(low) - 1)]
        cuts += [[low[:i], low[i:j], low[j:]] for i in range(2, len(low) - 3) for j in range(i + 2, len(low) - 1)]
        cuts = [cut for cut in cuts if all(map(self.solid, cut)) and not HEADS & set(cut[1:])]
        return min(cuts, key=lambda cut: (len(cut), len(FRAGMENTS.keys() & cut), -min(map(len, cut)), cut), default=[])

    def beside(self, fragment: str, rest: str, first: bool) -> bool:
        """Whether an unambiguous fragment splits from a rest that is not a common word: one letter, a dictionary
        word, or letters that read as a word. Before the fragment those need three letters, or none before "ctl";
        after it they follow only "py", need four, and open no dictionary word with it ("pythonic")."""
        if fragment not in LOOSE:
            return False
        if len(rest) == 1:
            return rest != "s"
        if len(rest) > 2 and self.plain(rest):
            return True
        if first:
            inside = any(self.plain(fragment + rest[:n]) for n in range(2, len(rest)))
            return fragment == "py" and len(rest) > 3 and wordlike(rest) and not inside
        return fragment == "ctl" or (len(rest) > 2 and wordlike(rest))

    def split(self, low: str) -> Reading | None:
        """Rule 7's cut. A word that reads as one is a second reading. Cut into words alone, it is an equal reading
        where the documents use the word often, and then the only one when a part has fewer than four letters
        ("refactor"). Beside a fragment and up to eight letters long, it is a lesser reading, or an equal one when
        the fragment is a two-letter initialism, which is as often just how the word ends. A doubled p before y is
        a suffix, not the fragment."""
        if low.endswith("ppy"):
            return None
        said, parts = None, self.compound(low)
        if parts:
            said = cross(*(FRAGMENTS.get(part) or self.word(part) for part in parts))
        for size in range(min(5, len(low) - 1), 1, -1) if said is None else ():
            for fragment, rest, first in ((low[:size], low[size:], True), (low[-size:], low[:-size], False)):
                if said is None and fragment in FRAGMENTS and self.beside(fragment, rest, first):
                    pieces = [FRAGMENTS[fragment], [(rest.upper(), 1.0)] if len(rest) == 1 else self.word(rest)]
                    said = cross(*(pieces if first else reversed(pieces)))
        if said is None or not wordlike(low):
            return said
        if parts and not FRAGMENTS.keys() & parts:
            usual = low in self.common
            return [(low, 1.0)] if usual and min(map(len, parts)) < 4 else cross(said + [(low, 1.0)] * usual)
        short = any(len(part) == 2 and part in LETTERS for part in parts)
        return said if len(low) > 8 else cross(said + [(low, 1.0 if short else 0.25)])

    def around(self, low: str, strict: bool) -> Reading | None:
        """Up to three letters named at either end of a part of three or more letters that reads as a word. The cut
        names the fewest letters, where a part that is no common word costs half a letter more and one that is no
        dictionary word a letter more again. `strict` takes dictionary headwords only."""
        cuts = []
        for lead in range(min(4, len(low) - 2)):
            for trail in range(min(4, len(low) - 2 - lead)):
                core = low[lead : len(low) - trail]
                if lead + trail and (core in self.ordinary if strict else self.reads(core) or core in FRAGMENTS):
                    cost = lead + trail + (0 if self.solid(core) else 0.5 if self.plain(core) else 1.5)
                    cuts.append((cost, lead + trail, trail, lead))
        if not cuts:
            return None
        *_, trail, lead = min(cuts)
        core = low[lead : len(low) - trail]
        said = [(core, 1.0)] if strict else FRAGMENTS.get(core) or self.word(core)
        return cross([(spell(low[:lead]), 1.0)], said, [(spell(low[len(low) - trail :]), 1.0)])

    def word(self, low: str) -> Reading:
        """Rule 7: a lowercase or capitalised hump."""
        if low not in self._words:
            self._words[low] = self._word(low)
        return self._words[low]

    def _word(self, low: str) -> Reading:
        spelled, rest = (spell(low), 1.0), low[1:]
        if self.plain(low) and low not in ABBREVIATIONS:
            return [(low, 1.0)]
        if len(low) == 2:
            return [spelled]
        if said := self.split(low):
            return said
        aloud = wordlike(low)
        named = low[0] == "x" and rest[:1] not in VOWELS and self.reads(rest)
        if len(rest) > 2 and (named or (low[0] in "xeiu" and self.solid(rest))):
            said = cross([(low[0].upper(), 1.0)], FRAGMENTS.get(rest) or self.word(rest))
            return cross(said + [(low, 0.4)] * aloud)
        if len(low) == 3 and low[0] in "aeiou":
            usual = aloud and low in self.common
            return cross([(low, 0.85 if usual else 0.3)] * aloud + [(spelled[0], 0.15 if usual else 0.7)])
        return [(low, 1.0)] if aloud else self.around(low, strict=False) or [spelled]

    def capitals(self, low: str) -> Reading:
        """Rule 6: a run of capitals."""
        spelled, known = (spell(low), 1.0), self.plain(low)
        if len(low) == 2:
            return [spelled]
        if len(low) > 5:
            return self.word(low)
        if not known and (said := self.split(low)):
            return said
        if not (known or wordlike(low)):
            cut = self.around(low, strict=True)
            return cross(cut + [(spelled[0], 0.7)]) if cut else [spelled]
        if len(low) == 3 and low[0] in "aeiou":
            return cross([(low, 0.25), (spelled[0], 0.75)]) if known else [spelled]
        share = 0.75 if known else 0.35 if len(low) == 3 else 0.6
        return cross([(low, share), (spelled[0], 1 - share)])

    def hump(self, hump: str) -> Reading:
        """Rules 5 to 7 for one hump."""
        low = hump.lower()
        if len(hump) == 1:
            return [(hump.upper(), 1.0)]
        if low in FRAGMENTS:
            return FRAGMENTS[low]
        if hump.isupper():
            return self.capitals(low)
        if len(hump) < 4 and hump.istitle() and not self.plain(low) and wordlike(low):
            return [(low, 1.0)] if len(hump) == 3 else [(low, 0.6), (spell(low), 0.4)]
        return self.word(low)

    def humps(self, run: str) -> list[str]:
        """CamelCase humps. Capitals before a hump keep its first letter when the hump reads only without it."""
        humps = HUMP.findall(run)
        for i, (capitals, hump) in enumerate(pairwise(humps)):
            if capitals.isupper() and hump[0].isupper() and not self.reads(hump.lower()) and self.reads(hump[1:]):
                humps[i : i + 2] = capitals + hump[0], hump[1:]
        return humps

    def run(self, run: str) -> Reading:
        """A run of letters: its humps in order, or rule 8. A run read as written keeps its capitals."""
        low, humps = run.lower(), self.humps(run)
        if "'" in run or low in IRREGULAR:
            return IRREGULAR.get(low) or [(run, 1.0)]
        if len(humps) == 1:
            return [(run if said == low and not run.isupper() else said, share) for said, share in self.hump(run)]
        words = [h.lower() for h in humps if len(h) > 2 or h.lower() in FRAGMENTS.keys() - LETTERS]
        firm = any(word in FRAGMENTS or self.reads(word) for word in words)
        if len(run) <= 5 and not firm and 2 * sum(map(str.isupper, run)) >= len(run):
            return self.capitals(low) if low in self.ordinary or wordlike(low) else [(spell(low), 1.0)]
        said = cross(*map(self.hump, humps))
        return cross([(low, 0.7)] + [(script, 0.3 * share) for script, share in said]) if low in self.ordinary else said

    def mark(self, parts: list[str], i: int) -> Reading:
        """Rule 3: the punctuation mark at `parts[i]`."""
        mark, before, after = parts[i], "".join(parts[i - 1 : i]), "".join(parts[i + 1 : i + 2])
        if mark == ".":
            quiet = 0.5 if after.lower() == "js" else 0.2
            return [("dot", 1 - quiet), ("", quiet)] if before else [("dot", 1.0)]
        if mark == "-":
            quiet = 0.85 if before.islower() and after.islower() else 0.96
            return [("", quiet), ("dash", 1 - quiet)]
        if mark == "_":
            prose = all(len(p) > 1 and self.plain(p.lower()) for p in parts if p[0].isalnum())
            return [("underscore", 1.0)] if prose else [("", 0.65), ("underscore", 0.35)]
        if mark == "/":
            return [("", 0.7), ("slash", 0.3)]
        return [({"+": "plus", "#": "sharp", "&": "and", "'": ""}[mark], 1.0)]

    def spoken(self, word: str, quiet: bool = False) -> Reading:
        """One space-free word of a name. Its marks of one kind are read alike, the way the first of them is.
        `quiet` says no mark: each is silent, where silence is at least as likely as saying it, or the word has no
        reading. An underscore is then silent only beside a part that is no word, dictionary or common."""
        if irregular := IRREGULAR.get(re.sub(r"[-_.]", "", word.lower())):
            return irregular
        parts = PART.findall(word)
        marks = {part: self.mark(parts, parts.index(part)) for part in parts if not part[0].isalnum()}
        if quiet:
            prose = all(len(p) > 1 and (self.plain(p.lower()) or self.solid(p.lower())) for p in parts if p.isalpha())
            marks = {
                mark: [way for way in ways if way[0] == "" and way[1] >= 0.5 and not (mark == "_" and prose)]
                for mark, ways in marks.items()
            }
        readings = []
        for choice in product(*marks.values()):
            read = {mark: [(said, 1.0)] for mark, (said, _) in zip(marks, choice, strict=True)}
            pieces = (
                read.get(part) or (self.run(part) if part[0].isalpha() else version(part, quiet)) for part in parts
            )
            weight = math.prod(share for _, share in choice)
            readings += [(script, share * weight) for script, share in cross(*pieces)]
        return cross(readings)

    def scripts(self, name: str, quiet: bool = False) -> Reading:
        """Every reading of a name with its share, heaviest first; empty when it cannot be said. `quiet` keeps the
        readings that say no mark and hold none of the SPOKEN words, whatever letters those come from."""
        said = cross(*(self.spoken(word, quiet) for word in name.split()))
        said = [(script, share) for script, share in said if sayable(script)]
        if quiet:
            said = [(script, share) for script, share in said if SPOKEN.isdisjoint(script.lower().split())]
        total = sum(share for _, share in said)
        return [(script, share / total) for script, share in said]


class Name(NamedTuple):
    text: str
    weight: float
    listed: bool  # a software list holds it, so it fits a `{p}` slot
    scripts: Reading
    quiet: Reading  # the readings that say no mark, for `marks="silent"`; none leaves the name out of that mode


def key(term: str) -> str:
    """What the spellings of one name share."""
    return re.sub(r"[-_./' ]", "", term).lower()


def offensive(term: str) -> bool:
    words = re.findall(r"[A-Z]?[a-z]+|[A-Z]+", term)
    return any(stem in term.lower() for stem in STEMS) or not WORDS.isdisjoint(map(str.lower, words))


def shaped(term: str) -> bool:
    """Whether a spelling has the form of a name that can be said and gives no offence."""
    form = FORM.fullmatch(term) and re.search(r"[A-Za-z]", term) and 2 <= len(term) <= 40
    return bool(form) and not UNSAID.search(term) and not offensive(term)


def backing(
    term: str, held: Iterable[str], known: bool, documents: int, share: float, alone: float, reader: Reader
) -> float | None:
    """The documents that back a shaped spelling as a name, or None when it is not one: the rules of the module
    docstring. `held` are the lists that hold the spelling, `known` whether a list holds any spelling alike or
    DOCUMENTS documents use one, `share` the spelling's part of the evidence for all of them, and `alone` the part
    of its own occurrences outside a longer spaced spelling."""
    held, words = set(held), re.findall(r"[A-Za-z]+", term)
    dictionary = not re.search(r"\d", term) and all(reader.plain(word.lower()) for word in words)
    cased = all(re.search(r"[A-Z0-9]", word) for word in term.split())
    if not held and ("'" in term or UNITS.fullmatch(term) or (" " in term and (dictionary or not cased))):
        return None
    if not dictionary:
        return documents if known else None
    if not all(map(str.islower, words)):
        chosen = held - GENERIC or (documents >= DOCUMENTS and share >= SHARE)
        return documents * share if chosen and (alone > 0.5 or " " in term) else None
    if "_" in term:
        return documents if documents >= DOCUMENTS else None
    return documents if re.search(r"[-.]", term) and held - GENERIC else None


def universe(forms: Iterable[dict], catalogue: dict[str, list[str]], ordinary: set[str]) -> list[Name]:
    """The names, heaviest first. `forms` are the prior's rows; `catalogue` maps a listed spelling to its lists."""
    count, documents, inside, common = Counter(), Counter(), Counter(), set()
    for row in forms:
        term = row["term"]
        count[term], documents[term] = row["count"], row["documents"]
        inside.update(dict.fromkeys(term.split(), row["count"]) if " " in term else {})
        if term.isalpha() and term.islower() and row["documents"] >= COMMON:
            common.add(term)
    reader, alike, chosen = Reader(ordinary, common), defaultdict(list), {}
    for term in sorted(count.keys() | catalogue.keys()):
        if shaped(term):
            alike[key(term)].append(term)
    for k, terms in alike.items():
        lists = {term: set(catalogue.get(term, ())) for term in terms}
        evidence = {term: count[term] + LISTED * len(lists[term]) * (term != term.lower()) for term in terms}
        total = sum(evidence.values()) or 1
        known = any(lists.values()) or max(documents[term] for term in terms) >= DOCUMENTS
        backed = {}
        for term in terms:
            alone = 1 - inside[term] / count[term] if count[term] else 1.0
            support = backing(term, lists[term], known, documents[term], evidence[term] / total, alone, reader)
            if support is not None:
                backed[term] = support
        cased = max((term for term in backed if term != term.lower()), key=evidence.get, default=None)
        pick = cased if cased and evidence[cased] >= SHARE * total else max(backed, key=evidence.get, default=None)
        if pick:
            chosen[k] = pick, backed[pick], set().union(*lists.values())
    names = []
    for term, support, lists in chosen.values():
        singular = chosen.get(key(term[:-1]), ("",))[0]
        if term[-1] == "s" and singular == term[:-1] and documents[singular] >= documents[term]:
            continue
        if scripts := reader.scripts(term):
            weight, listed = 1 + math.sqrt(support + 2 * len(lists)), bool(lists - GENERIC)
            names.append(Name(term, weight, listed, scripts, reader.scripts(term, quiet=True)))
    return sorted(names, key=lambda name: (-name.weight, name.text))


@cache
def names() -> tuple[Name, ...]:
    """The universe from the pinned prior, catalogue and dictionary."""
    for path, pin in PINS.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != pin:
            raise ValueError(f"{path} is not the pinned input")
    rows = (line.partition("\t") for line in SOURCES.read_text().splitlines())
    catalogue = {term: lists.split(",") for term, _, lists in rows}
    with FORMS.open() as forms:
        return tuple(universe(map(json.loads, forms), catalogue, set(ORDINARY.read_text().split())))


def draw(pool: Iterable[Name], slots: int, rng: random.Random) -> list[Name]:
    """`slots` names in random order, each within one of its weighted share of them: systematic sampling."""
    pool = list(pool)
    step = sum(name.weight for name in pool) / max(slots, 1)
    at, reached, drawn = rng.random() * step, 0.0, []
    for name in pool:
        reached += name.weight
        while at < reached and len(drawn) < slots:
            drawn.append(name)
            at += step
    rng.shuffle(drawn)
    return drawn


def marked(template: str) -> bool:
    """Whether a carrier says a mark outside its names. Its "at" is the preposition."""
    text = SLOT.sub(lambda slot: " ".join(FILLERS.get(slot[1], ())), template)
    return not (SPOKEN - {"at"}).isdisjoint(re.findall(r"[a-z]+", text.lower()))


def plan(rng: random.Random, carriers: dict[tuple[bool, bool], list[str]]) -> list[str]:
    """The templates of one item: PLAIN of the items are prose, the others open with a carrier."""
    size = rng.choices(*SENTENCES)[0]
    if rng.random() < PLAIN:
        return [rng.choice(carriers[False, i == 0]) for i in range(size)]
    return [rng.choice(carriers[i == 0 or rng.random() < 0.5, i == 0]) for i in range(size)]


def take(deck: list[Name], used: list[str]) -> Name:
    """The next name of a deck that the item does not hold yet; only the last names of a deck can repeat."""
    at = next((i for i in range(len(deck) - 1, -1, -1) if deck[i].text not in used), -1)
    return deck.pop(at)


def sentence(template: str, decks: dict[str, list[Name]], rng: random.Random, terms: list[str]) -> dict:
    """One template with its slots filled: names from their decks, each read one of its ways."""
    canonical, acoustic = "", ""
    for i, piece in enumerate(SLOT.split(template)):
        if i % 2 == 0:
            written = said = piece
        elif piece in decks:
            name = take(decks[piece], terms)
            terms.append(name.text)
            written, said = name.text, rng.choices(*zip(*name.scripts, strict=True))[0]
        else:
            written = said = rng.choice(FILLERS[piece])
            if not canonical:
                written = said = written[0].upper() + written[1:]
        canonical, acoustic = canonical + written, acoustic + said
    return {"canonical": canonical, "acoustic": acoustic}


def generate(seed: int, count: int, pool: Iterable[Name] | None = None, marks: str = "spoken") -> list[dict]:
    """`count` items, the same for a seed, a pool and a mode. `pool` defaults to the pinned universe; names from
    software lists fill the `{p}` slots first. With `marks="silent"` nothing says a punctuation mark: names are
    read their quiet ways, those without one are left out, and so are carriers that say a mark of their own."""
    if marks not in ("spoken", "silent"):
        raise ValueError(f"marks is {marks!r}, not 'spoken' or 'silent'")
    quiet, pool = marks == "silent", names() if pool is None else pool
    if quiet:
        pool = [name._replace(scripts=name.quiet) for name in pool if name.quiet]
    carriers = {place: [t for t in templates if not (quiet and marked(t))] for place, templates in CARRIERS.items()}
    rng = random.Random(seed)
    plans = [plan(rng, carriers) for _ in range(count)]
    slots = Counter(slot for templates in plans for template in templates for slot in SLOT.findall(template))
    drawn = draw(pool, slots["p"] + slots["n"], rng)
    drawn.sort(key=lambda name: not name.listed)
    decks = {"p": drawn[: slots["p"]], "n": drawn[slots["p"] :]}
    rng.shuffle(decks["n"])
    items, stem = [], f"techtext-silent-{seed}" if quiet else f"techtext-{seed}"
    for i, templates in enumerate(plans):
        terms: list[str] = []
        sentences = [sentence(template, decks, rng, terms) for template in templates]
        text = {layer: " ".join(s[layer] for s in sentences) for layer in ("canonical", "acoustic")}
        items.append({"id": f"{stem}-{i:06d}", **text, "terms": terms, "sentences": sentences})
    return items


def spread(values: Iterable[float]) -> dict:
    values = sorted(values)
    cuts = statistics.quantiles(values, n=20, method="inclusive")
    mean = round(statistics.fmean(values), 2)
    return {"min": values[0], "p05": cuts[0], "median": cuts[9], "mean": mean, "p95": cuts[18], "max": values[-1]}


def cover(pool: Iterable[Name]) -> dict:
    """How many of each training manifest's labels are names: `exact` as written, `alike` by their letters."""
    texts = {name.text for name in pool}
    keys, labels = set(map(key, texts)), {}
    for path in MANIFESTS:
        found = {term for line in path.read_text().splitlines() for term in json.loads(line).get("target_terms", ())}
        alike = sum(key(term) in keys for term in found)
        labels[str(path)] = {"labels": len(found), "exact": len(found & texts), "alike": alike}
    return labels


def stats(seed: int, count: int) -> dict:
    """Aggregate counts only: the universe, its cover of the training manifests' labels, what of both the silent
    mode keeps, and a sample of default items."""
    pool, items = names(), generate(seed, count)
    quiet, mass = [name for name in pool if name.quiet], sum(name.weight for name in pool)
    uses = Counter(term for item in items for term in item["terms"])
    scale = FULL * statistics.fmean(len(item["terms"]) for item in items) / mass
    return {
        "universe": {
            "names": len(pool),
            "from_software_lists": sum(name.listed for name in pool),
            "spaced": sum(" " in name.text for name in pool),
            "readings_per_name": round(statistics.fmean(len(name.scripts) for name in pool), 2),
            f"expected_uses_in_{FULL}_items": spread(round(scale * name.weight, 2) for name in pool),
        },
        "templates": {"carriers": len(TEMPLATES), "prose": len(PROSE)},
        "labels": cover(pool),
        "silent_marks": {
            "names": len(quiet),
            "share_of_sampling_mass": round(sum(name.weight for name in quiet) / mass, 4),
            "carriers": sum(not marked(template) for template in TEMPLATES),
            "prose": sum(not marked(template) for template in PROSE),
            "labels": cover(quiet),
        },
        "sample": {
            "seed": seed,
            "items": count,
            "distinct_names": len(uses),
            "uses_per_name": spread(uses.values()),
            "names_per_item": dict(sorted(Counter(len(item["terms"]) for item in items).items())),
            "sentences_per_item": dict(sorted(Counter(len(item["sentences"]) for item in items).items())),
            "words_per_item": spread(len(item["canonical"].split()) for item in items),
            "words_per_sentence": spread(len(s["canonical"].split()) for item in items for s in item["sentences"]),
            "spoken_words_per_item": spread(len(item["acoustic"].split()) for item in items),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("command", nargs="?", choices=["stats"], help="print aggregate statistics instead of items")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--count", type=int, default=SAMPLE, help="items to write, or to sample for stats")
    parser.add_argument("--output", type=Path, help="JSON Lines file to write, one item per line")
    parser.add_argument("--silent-marks", action="store_true", help="write only readings that say no punctuation mark")
    args = parser.parse_args()
    if args.command == "stats":
        print(json.dumps(stats(args.seed, args.count), indent=1))
        return
    if args.output is None:
        parser.error("--output is required")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w") as out:
        for item in generate(args.seed, args.count, marks="silent" if args.silent_marks else "spoken"):
            out.write(json.dumps(item, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
