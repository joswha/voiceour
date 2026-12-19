import random
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import techtext  # noqa: E402
from techtext import (  # noqa: E402
    FILLERS,
    PLAIN,
    PROSE,
    SLOT,
    SPOKEN,
    TEMPLATES,
    Name,
    Reader,
    draw,
    generate,
    marked,
    number,
    universe,
    version,
)

MODES = ("spoken", "silent")

ORDINARY = set(
    "hand brake fast safe tensor time scale my package max token temporal node learn dump system rabbit flow work "
    "tree hole peg sam web bit git hub open type script go ram radius zip pie auth book engine control sequel son "
    "net mod clip frame test project server code file bus dot key data base docker compose python".split()
)
READER = Reader(ORDINARY, ORDINARY | set("tensors tokens sync config num args env".split()))

# Every reading, heaviest first.
READINGS = {
    "nginx": ["engine X"],  # the table of irregular names
    "PostgreSQL": ["postgres Q L", "postgres"],
    "HandBrakeCLI": ["hand brake C L I"],  # CamelCase humps and an initialism
    "MLflow": ["M L flow"],
    "vTPM": ["V T P M"],
    "gRPC": ["G R P C"],
    "API": ["A P I"],
    "RAM": ["ram", "R A M"],  # capitals that are a word
    "SAML": ["sam L", "S A M L"],
    "JSONL": ["jason L"],
    "LoRA": ["lora", "L O R A"],  # a mixed-case initialism
    "NVMe": ["N V M E"],
    "kubectl": ["kube control", "kube C T L", "kube cuttle"],  # fragments in their spoken variants
    "numpy": ["num pie", "numpy", "num P Y"],
    "FastAPI": ["fast A P I"],
    "fastapi": ["fast A P I", "fastapi"],
    "pythonic": ["pythonic"],
    "safetensors": ["safe tensors"],  # a compound of common words
    "xclip": ["X clip"],
    "iframe": ["I frame", "iframe"],
    "rsync": ["R sync"],  # letters named around the part that reads as a word
    "systemd": ["system D"],
    "pngquant": ["P N G quant"],
    "lsblk": ["L S B L K"],
    "uv": ["U V"],
    "Krita": ["Krita"],  # pronounceable words keep their spelling
    "Temporal": ["Temporal"],
    "Exa": ["Exa"],
    "NVIDIA": ["N vidia"],  # six capitals are no initialism
    "etcd": ["E T C D"],  # an abbreviation is not read as a word
    "sha256sum": ["sha two fifty six sum", "sha two five six sum"],  # digits
    "GPT-4": ["G P T four", "G P T dash four"],
    "k8s": ["K eight S", "kates"],
    "Zigbee2MQTT": ["Zigbee two M Q T T"],
    "package.json": ["package dot jason", "package jason"],  # punctuation
    ".NET": ["dot net", "dot N E T"],
    "C++": ["C plus plus"],
    "C#": ["C sharp"],
    "AT&T": ["A T and T"],
    "TCP/IP": ["T C P I P", "T C P slash I P"],
    "docker-compose": ["docker compose", "docker dash compose"],
    "pg_dump": ["P G dump", "P G underscore dump"],
    "num_beam_groups": ["num beam groups", "num underscore beam underscore groups"],  # marks of a kind read alike
    "max_tokens": ["max underscore tokens"],  # never plain prose for an identifier
    "Home Assistant": ["Home Assistant"],
    "a11y": [],  # a lone letter A is read as the article
    "wkhtmltopdf": [],  # too many letters to name
}


@pytest.mark.parametrize("name", READINGS)
def test_a_name_is_read_the_ways_developers_say_it(name):
    said = READER.scripts(name)
    assert [script for script, _ in said] == READINGS[name]
    shares = [share for _, share in said]
    assert shares == sorted(shares, reverse=True) and (not said or sum(shares) == pytest.approx(1))


def test_equal_readings_are_both_offered():
    assert dict(READER.scripts("MySQL")) == pytest.approx({"my S Q L": 0.5, "my sequel": 0.5})
    assert dict(READER.scripts("Node.js")) == pytest.approx({"Node J S": 0.5, "Node dot J S": 0.5})


def test_digits_are_read_naturally():
    spoken = {
        "7": "seven", "64": "sixty four", "256": "two fifty six", "404": "four oh four", "500": "five hundred",
        "8080": "eighty eighty", "2048": "twenty forty eight", "3000": "three thousand", "007": "zero zero seven",
        "65535": "six five five three five",
    }
    assert {digits: number(digits)[0][0] for digits in spoken} == spoken
    assert [said for said, _ in version("3.11")] == ["three point eleven", "three dot eleven", "three eleven"]
    assert [said for said, _ in version("1.0")] == ["one point oh", "one dot oh"]
    assert version("1.2.3")[0][0] == "one point two point three"


# Every reading that says no mark; none leaves the name out of the silent mode.
QUIET = {
    "Node.js": ["Node J S"],
    "MySQL": ["my S Q L", "my sequel"],
    "PyTorch": ["pie torch", "P Y torch"],
    "pg_dump": ["P G dump"],
    "docker-compose": ["docker compose"],
    "TCP/IP": ["T C P I P"],
    "GPT-4": ["G P T four"],
    "Python-3.11": ["Python three eleven"],
    "GPT-4.1": [],  # a version said with point or dot
    "package.json": [],  # a dot that is said
    "llama.cpp": [],
    ".NET": [],
    "C++": [],
    "C#": [],
    "AT&T": [],
    "max_tokens": [],  # an underscore between dictionary words is always said
    "env_file": [],  # and between common words it is never silent here: "env file" is plain prose
    "dotnet": [],  # a mark word, though from the name's own letters
    "OnePlus": [],
}


@pytest.mark.parametrize("name", QUIET)
def test_silent_readings_say_no_mark(name):
    assert [script for script, _ in READER.scripts(name, quiet=True)] == QUIET[name]


def test_no_silent_reading_holds_a_mark_word():
    for name in READINGS | QUIET:
        for script, _ in READER.scripts(name, quiet=True):
            assert (SPOKEN | {"point", "sharp"}).isdisjoint(script.lower().split()), name


def row(term, count, documents):
    return {"term": term, "count": count, "documents": documents}


def test_names_are_chosen_by_public_support_and_ordinary_words_are_not_names():
    dictionary = set("sail swift function rust production ready tree sitter git commit hug face max token".split())
    forms = [
        row("sails", 900, 300),
        row("Swift", 50, 30), row("swift", 950, 400),
        row("Function", 30, 20), row("function", 970, 500),
        row("Rust", 90, 10), row("rust", 10, 5),
        row("production-ready", 80, 50),
        row("kubectl", 40, 5), row("PQresultAlloc", 40, 4),
        row("Kubernetes", 900, 300), row("kubernetes", 100, 60),
        row("Node.js", 500, 200), row("NodeJS", 20, 10),
        row("Arduino", 2, 1), row("arduino", 4, 3),
        row("npm", 2000, 400), row("NPM", 100, 50),
        row("API", 9000, 5000), row("APIs", 800, 600),
        row("Hugging", 100, 40), row("Hugging Face", 95, 40),
        row("30s", 70, 50), row("v1.2.3", 70, 50), row("max_tokens", 9, 5),
    ]
    software, registry, interfaces = "simple-icons/simple-icons", "Homebrew/homebrew-core", "mdn/browser-compat-data"
    catalogue = {
        "sails": [software], "Swift": [software], "Function": [interfaces], "tree-sitter": [registry],
        "kubernetes": [registry], "nodejs": [registry], "Arduino": [software], "arduino": [registry],
        "Hugging Face": [software], "git commit": [registry], "NSFW Checker": [software], "xkcdqzvwpl": [software],
        "Zed": [software],
    }
    names = {name.text: name for name in universe(forms, catalogue, dictionary)}
    assert sorted(names) == sorted([
        "Swift",  # a capitalised dictionary word that a software list holds; "sails" and "git commit" are prose
        "Rust",  # or that the documents capitalise; "Function" is rare and only an interface
        "tree-sitter",  # a hyphenated compound is a name when listed; "production-ready" is not
        "kubectl",  # five documents; "PQresultAlloc" has four
        "Kubernetes", "Node.js", "Arduino", "npm",  # one spelling for each name
        "API",  # and no plural beside it
        "Hugging Face",  # "Hugging" is only ever part of it
        "max_tokens", "Zed",  # "30s" and "v1.2.3" are quantities, the rest offensive or unsayable
    ])
    assert names["API"].weight > names["Kubernetes"].weight > names["kubectl"].weight > names["Zed"].weight
    assert [name.text for name in names.values() if not name.listed] == ["API", "npm", "Rust", "kubectl", "max_tokens"]
    assert names["max_tokens"].scripts == [("max underscore tokens", 1.0)] and names["max_tokens"].quiet == []
    assert names["Node.js"].quiet == [("Node J S", 1.0)] and names["Kubernetes"].quiet == names["Kubernetes"].scripts


def pool():
    said = {i: [(f"tool {i}", 0.75), (f"T {i}", 0.25)] for i in range(60)}
    names = [Name(f"Tool{i}", 1 + i % 7, i % 2 == 0, said[i], said[i]) for i in range(60)]
    return names + [
        Name("Hugging Face Hub", 9.0, True, [("Hugging Face Hub", 1.0)], [("Hugging Face Hub", 1.0)]),
        Name("x_y", 6.0, False, [("X Y", 0.65), ("X underscore Y", 0.35)], [("X Y", 1.0)]),
        Name("conf.json", 6.0, True, [("conf dot jason", 1.0)], []),
        Name("C++", 6.0, True, [("C plus plus", 1.0)], []),
    ]


def test_generation_is_deterministic_and_items_are_consistent():
    items = generate(7, 2000, pool())
    assert items == generate(7, 2000, pool()) and items[:50] != generate(8, 2000, pool())[:50]
    assert [item["id"] for item in items[:2]] == ["techtext-7-000000", "techtext-7-000001"]
    spoken = {name.text: {script for script, _ in name.scripts} for name in pool()}
    for item in items:
        sentences = item["sentences"]
        assert 1 <= len(sentences) <= 3 and len(set(item["terms"])) == len(item["terms"])
        for layer in ("canonical", "acoustic"):
            assert item[layer] == " ".join(sentence[layer] for sentence in sentences)
        assert all(6 <= len(sentence["canonical"].split()) <= 30 for sentence in sentences)
        at, heard = 0, item["acoustic"]
        for term in item["terms"]:
            at = item["canonical"].index(term, at) + len(term)
            assert any(script in heard for script in spoken[term])
        assert item["terms"] or item["acoustic"] == item["canonical"]
    nameless = sum(not item["terms"] for item in items) / len(items)
    assert abs(nameless - PLAIN) < 0.03


def test_silent_marks_leave_out_every_spoken_mark():
    names = pool()
    items = generate(7, 2000, names, marks="silent")
    assert items == generate(7, 2000, names, marks="silent") and items[0]["id"] == "techtext-silent-7-000000"
    quiet = {name.text: {script for script, _ in name.quiet} for name in names}
    assert {term for item in items for term in item["terms"]} == {text for text, said in quiet.items() if said}
    for item in items:
        assert (SPOKEN - {"at"}).isdisjoint(re.findall(r"[a-z]+", item["acoustic"].lower())), item
        assert all(any(script in item["acoustic"] for script in quiet[term]) for term in item["terms"]), item
    with pytest.raises(ValueError, match="marks"):
        generate(7, 1, names, marks="quiet")


def test_a_carrier_that_says_a_mark_is_left_out_of_the_silent_mode(monkeypatch):
    marking, plain = "Put a dot before {n} in the file name.", "Look at how we call {n} in the old code."
    assert marked(marking) and not marked(plain)
    monkeypatch.setattr(techtext, "CARRIERS", dict.fromkeys(techtext.CARRIERS, [marking, plain]))
    heard = {mode: " ".join(item["acoustic"] for item in generate(7, 200, pool(), marks=mode)) for mode in MODES}
    assert "Put a dot" in heard["spoken"] and "Put a dot" not in heard["silent"] and "Look at" in heard["silent"]


def test_draws_keep_every_name_within_one_of_its_share():
    weights = {"a": 30.5, "b": 12.25, "c": 3.0, "d": 1.5, "e": 1.0, "f": 1.0}
    names = [Name(text, weight, True, [], []) for text, weight in weights.items()]
    for seed in range(20):
        drawn = Counter(name.text for name in draw(names, 97, random.Random(seed)))
        assert sum(drawn.values()) == 97
        assert all(abs(drawn[text] - 97 * weight / sum(weights.values())) < 1 for text, weight in weights.items())


def words(template, longest):
    """The fewest or the most words a template can come to."""
    pick = max if longest else min
    fill = {slot: pick(phrases, key=lambda phrase: len(phrase.split())) for slot, phrases in FILLERS.items()}
    fill |= {"p": "X Y Z" if longest else "X", "n": "X Y Z" if longest else "X"}
    return len(SLOT.sub(lambda slot: fill[slot[1]], template).split())


def test_carriers_hold_one_to_three_names_in_six_to_thirty_words():
    assert len(set(TEMPLATES)) == len(TEMPLATES) >= 300 and len(set(PROSE)) == len(PROSE)
    for template in TEMPLATES + PROSE:
        slots = [slot for slot in SLOT.findall(template) if slot in "pn"]
        assert len(slots) in ((1, 2, 3) if template in TEMPLATES else (0,)), template
        assert 6 <= words(template, longest=False) and words(template, longest=True) <= 30, template


def test_carrier_text_holds_no_name_of_its_own():
    """A capital or digit outside a slot would be a name that is neither respelled nor listed in `terms`."""
    plain = {"I", "English", "Friday", "Monday", *FILLERS["who"]}
    for template in TEMPLATES + PROSE + [phrase for phrases in FILLERS.values() for phrase in phrases]:
        text = SLOT.sub(" ", template)
        later = re.findall(r"[A-Za-z']+", text)[text[:1].isupper() :]
        assert not re.search(r"\d", text), template
        assert [word for word in later if word != word.lower() and word not in plain] == [], template
