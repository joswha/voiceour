"""bench/agentbench/render.py: dictated structure renders on a structural cue; ordinary prose is untouched."""

import json
import sys
from pathlib import Path

import pytest

AGENTBENCH = Path(__file__).resolve().parents[1] / "agentbench"
sys.path.insert(0, str(AGENTBENCH))
from render import main, render  # noqa: E402
from score import term_matches  # noqa: E402

RENDERED = [
    # flags, commands and paths
    ("add double dash dry dash run so nothing ships", "add --dry-run so nothing ships"),
    ("run npm test double dash double dash watch once", "run npm test -- --watch once"),
    ("pass double dash log dash level equals debug first", "pass --log-level=debug first"),
    ("grep dash r needle in the tree", "grep -r needle in the tree"),
    ("nmap dash A scanme and wait", "nmap -A scanme and wait"),
    ("open src slash core slash underscore underscore init underscore underscore dot py", "open src/core/__init__.py"),
    ("In slash etc slash nginx slash site dot conf, set the root", "In /etc/nginx/site.conf, set the root"),
    ("tail slash var slash log slash app dot log for errors", "tail /var/log/app.log for errors"),
    ("run dot slash deploy dot sh double dash region west", "run ./deploy.sh --region west"),
    ("run rake db colon seed RAILS_ENV equals test", "run rake db:seed RAILS_ENV=test"),
    ("connect to localhost colon eight zero eight zero", "connect to localhost:8080"),
    ("edit capital R readme dot md", "edit Readme.md"),
    # casing commands and identifiers
    ("export all caps node underscore env equals production", "export NODE_ENV=production"),
    ("call camel case parse user token first", "call parseUserToken first"),
    ("read snake case A P I base U R L from the file", "read api_base_url from the file"),
    ("rename it to max underscore retry underscore count", "rename it to max_retry_count"),
    # letters and digits said one by one
    ("ticket O P S dash four two one seven is open", "ticket OPS-4217 is open"),
    ("serial S N dash seven K X dash nine oh four failed", "serial SN-7KX-904 failed"),
    ("badge one Z dash four four dash W A works", "badge 1Z-44-WA works"),
    ("the tag reads s k u dash o l v dash four eight", "the tag reads SKU-OLV-48"),
    ("the suffix is B as in boy today", "the suffix is B today"),
    ("it's spelled K as in kilo I as in india M as in mike", "it's spelled K I M"),
    ("reboot node dash 12 tonight", "reboot node-12 tonight"),
    ("status is E O L today", "status is EOL today"),
    ("terms are N E T three zero for now", "terms are NET30 for now"),
    ("severity is P one until noon", "severity is P1 until noon"),
    ("stock it in B A Y three.", "stock it in BAY3."),
    ("in the U S two years ago", "in the US two years ago"),
    ("card star star star star one two three four", "card ****1234"),
    # addresses of every kind
    (
        "write to J O dot K I M plus billing at north wind dot example dot com today",
        "write to jo.kim+billing@northwind.example.com today",
    ),
    ("copy T A R A at be simple dot A I too", "copy tara@besimple.ai too"),
    ("write to J O dot K I M at clinic dot health today", "write to jo.kim@clinic.health today"),
    (
        "see H T T P S colon slash slash docs dot example dot org slash guide slash setup first",
        "see https://docs.example.org/guide/setup first",
    ),
    (
        "see H T T P S colon slash slash bugs dot example dot org slash browse slash ops dash four two",
        "see https://bugs.example.org/browse/OPS-42",
    ),
    ("look at example dot com for details", "look at example.com for details"),
    (
        "bind one nine two dot one six eight dot one dot twenty on port eight zero eight zero",
        "bind 192.168.1.20 on 8080",
    ),
    ("pin v2 dot 11 dot 0 for now", "pin v2.11.0 for now"),
    ("pin version three dot one dot nine", "pin version 3.1.9"),
    ("pin version five point seven point three", "pin version 5.7.3"),
    ("listen on localhost colon three thousand", "listen on localhost:3000"),
    ("call area code four one five five five five oh one four two tomorrow", "call 415-555-0142 tomorrow"),
    ("then dial extension four four one", "then dial ext441"),
    ("ask for x five oh five at the desk", "ask for ext505 at the desk"),
    ("due March 3 2027 at the latest", "due March 3, 2027 at the latest"),
    (
        "ship to 12 Harbor Street Suite 9 Portland Oregon 97201 today",
        "ship to 12 Harbor Street, Suite 9, Portland, OR 97201 today",
    ),
    ("ship to 7 Mill Road Dock 4 Santa Fe New Mexico 87501", "ship to 7 Mill Road, Dock 4, Santa Fe, NM 87501"),
    # numbers with what they count
    ("it costs one thousand two hundred three dollars and nine cents", "it costs $1203.09"),
    ("a rate of five point two five percent", "a rate of 5.25%"),
    ("the dose is twelve point five milligrams", "the dose is 12.5 mg"),
    ("range seventy to ninety nine milligrams per deciliter", "range 70-99 mg/dL"),
    ("it weighs forty two point eight pounds", "it weighs 42.8 lb"),
    ("open from two forty to three forty P M Central", "open from 2:40-3:40 PM CT"),
    ("starts at eleven A M sharp", "starts at 11:00 AM sharp"),
    ("we counted three hundred sixty eight", "we counted 368"),
    ("set the timeout to thirty seconds", "set the timeout to 30 seconds"),
    ("the code was four two two", "the code was 422"),
    ("he was born in nineteen eighty four", "he was born in 1984"),
    ("he scored three point five on average", "he scored 3.5 on average"),
    # a spoken correction of the form just said
    ("use double dash force, not dash f, on that branch", "use --force, on that branch"),
    ("save it to logs slash edge dash A P I dot json, capital A P I.", "save it to logs/edge-api.json."),
    (
        "print all caps cache underscore U R L, that is U R L at the end from the shell",
        "print CACHE_URL from the shell",
    ),
    ("name it retry underscore limit, all caps, in the config", "name it RETRY_LIMIT, in the config"),
    ("set node underscore env in all caps to production", "set NODE_ENV to production"),
    # what a recognizer already wrote in part
    ("the total is $27,683.49 today", "the total is $27683.49 today"),
    ("the rate is $6.0% now", "the rate is 6.0% now"),
    ("build V2.11.0 is out", "build v2.11.0 is out"),
    ("policy pol-ho3-ca-88421 is active", "policy POL-HO3-CA-88421 is active"),
    ("ticker n-a-v moved", "ticker NAV moved"),
    ("it's spelled d-e-v-i-n in the file", "it's spelled D E V I N in the file"),
    ("the tag is spelled wgq122 there", "the tag is spelled W G Q 1 2 2 there"),
    ("shows 1.45 p.m. Mountain, then", "shows 1:45 PM MT, then"),
    ("route the call to x505 now", "route the call to ext505 now"),
    ("reach me at 4155-550142 after five", "reach me at 415-555-0142 after five"),
    ("at https colon/ slash docs.example.org slash guide now", "at https://docs.example.org/guide now"),
    ("send to jo.kim plus ops at mail.example.org now", "send to jo.kim+ops@mail.example.org now"),
    ("Seattle, Washington 98101 is the hub", "Seattle, WA 98101 is the hub"),
    ('  say "double dash force"\n\tthen stop\n', '  say "--force"\n\tthen stop\n'),
]

UNCHANGED = [
    "",
    # dash, dot, slash, colon, star, plus, at
    "Add a dash of salt and dot the i's.",
    "She made a mad dash for the door at one.",
    "He ran the hundred meter dash two years ago.",
    "A quick dash across the lot saved us five minutes.",
    "The first dash I ran was slow.",
    "Retailers slash prices every January.",
    "Either or, and slash or.",
    "Doctors treat colon cancer early.",
    "Use a colon to introduce the list, not a dash.",
    "Press star to continue, then pound.",
    "A five star hotel is too much.",
    "On the plus side, two plus two equals four.",
    "I'll forward it to you at noon.",
    "Send it to Dot and Dash by Friday.",
    "I want to underscore one thing.",
    "These results underscore the importance of tests.",
    "We must underscore security concerns now.",
    # point, one, to, for and other numbers
    "The point is one thing at a time.",
    "At this point two of them left for the day.",
    "One more thing: I have one for you and two to go.",
    "This one two years ago was different.",
    "Meet me at one thirty tomorrow.",
    "Which one am I looking at?",
    "At 1 a.m. the alarm rang.",
    "I one day hope to visit.",
    "A one time fee applies to each seat.",
    "One, two, three, go.",
    "Ten, twenty, thirty people showed up.",
    "The twenty first century began quietly.",
    "After a twenty second delay it resumed.",
    "Two thirds of the team agreed.",
    "Five million people watched.",
    "Version two point oh shipped.",
    "They own a seven eleven store.",
    "He ran five kilometers.",
    "Wait two alert cycles before draining anything.",
    # capital, letters and casing words
    "The capital of France is Paris.",
    "Write it with a capital B, please.",
    "Plan B I think is safer.",
    "plan b i think is safer",
    "a b testing is fun and i got a b",
    "I I I think so.",
    "She got an A in math and I got a B.",
    "From point A to point B it takes an hour.",
    "The all caps heading is hard to read.",
    "Camel case is common in Java.",
    "Her name is spelled M A R I S O L on the badge.",
    "The suffix is spelled Q T Z 4 1 9 on the tag.",
    # port, extension, area code, months, hyphenated words
    "An extension of two years was granted.",
    "The port side of the ship is red.",
    "The area code is unknown to me.",
    "In May 2026 we met for the first time.",
    "The top-10 list and a 21-year-old winner.",
    "Covid-19 cases rose again.",
    "He is the x86 expert here.",
    "Point five percent of them agreed.",
]

CONTROLS = [
    (name, pair["pair_id"], pair["confusable"])
    for name in ("controls.jsonl", "contrasts.jsonl")
    for pair in map(json.loads, (AGENTBENCH / name).read_text(encoding="utf-8").splitlines())
]


@pytest.mark.parametrize(("spoken", "written"), RENDERED)
def test_dictated_structure_is_rendered(spoken, written):
    assert render(spoken) == written


@pytest.mark.parametrize("written", [written for _, written in RENDERED])
def test_a_written_value_is_left_as_it_is(written):
    assert render(written) == written


@pytest.mark.parametrize("text", UNCHANGED)
def test_ordinary_prose_is_unchanged(text):
    assert render(text) == text


@pytest.mark.parametrize(("name", "pair_id", "confusable"), CONTROLS, ids=[f"{c[0]}:{c[1]}" for c in CONTROLS])
def test_a_confusable_never_renders_to_its_forbidden_form(name, pair_id, confusable):
    written = render(confusable["reference"])
    assert [term for term in confusable["forbidden_terms"] if term_matches(written, term)] == []


def _manifest(tmp_path, part):
    row = {
        "id": "row-1",
        "part": part,
        "speaker_id": "speaker-1",
        "acoustic": "restart with double dash dry dash run today",
        "reference": "restart with --dry-run today",
        "entities": [{"type": "cli_flag", "canonical": "--dry-run"}],
    }
    path = tmp_path / "manifest.jsonl"
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    return path


def test_eval_counts_the_entity_the_rendering_recovers(tmp_path, capsys):
    assert main(["eval", "--manifest", str(_manifest(tmp_path, "dev"))]) == 0
    assert "word_errors=3->0 entities=0->1/1 lost=0" in capsys.readouterr().out


def test_show_refuses_a_manifest_with_rows_outside_dev(tmp_path, capsys):
    assert main(["eval", "--manifest", str(_manifest(tmp_path, "sealed")), "--show", "1"]) == 1
    printed = capsys.readouterr()
    assert "dry" not in printed.out + printed.err
