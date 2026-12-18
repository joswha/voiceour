"""Check the W1 spoken-syntax contrast pairs that controls.py synthesizes from `contrasts.jsonl` beside this script.

From the repository root, the check and then, once, before any recognizer reads the audio, the synthesis:

    uv --no-config run --project bench python bench/agentbench/contrasts.py
    uv --no-config run --project bench python bench/agentbench/controls.py \
        --cases bench/agentbench/contrasts.jsonl --output benchmarks/data/agentbench/w1/contrasts/controls.jsonl

The file holds twelve pairs per kind, each a `syntax` contrast whose `pair_id` starts with its kind: a command-line
flag, a dotted or slashed path, an identifier. A `term` row is an instruction to a coding agent whose `spoken` text
names every symbol and capital of its target (`check_cues`); whatever has no cue is lowercase. Its `confusable`
row is ordinary speech with the same or near-homophone words and a cue word in its everyday sense. It forbids the
target and each literal reading of such a cue (`literal_readings`), nothing else. No pair reuses an H0 control,
and every kind meets each of the six voices twice. The check prints counts and the file's digest, never a case.
Synthetic diagnostic only: never train on it, tune on it or pool it with human speech.
"""

import hashlib
import json
from collections import Counter
from itertools import pairwise, product
from pathlib import Path

import controls
from score import term_matches

CASES = Path(__file__).with_name("contrasts.jsonl")
KINDS = ("flag", "path", "identifier")
PER_VOICE = 2
# One cue word names one symbol; "double dash" names two hyphens and "snake case" every underscore of a target.
CUES = {"dash": "-", "hyphen": "-", "dot": ".", "slash": "/", "underscore": "_", "equals": "=", "tilde": "~"}
# "capital" names one capital letter; a casing style names every capital of a target at once.
STYLES = ("camel case", "pascal case", "upper case", "all caps")
PUNCTUATION = ".,;:!?"


def kind(pair: dict) -> str:
    return pair["pair_id"].split("-")[0]


def check_cues(label: str, row: dict) -> None:
    """Refuse a term row whose spoken text leaves a symbol or capital of its targets to guesswork."""
    said = [word.strip(PUNCTUATION).lower() for word in row["spoken"].split()]
    phrase, written = " ".join(said), "".join(row["target_terms"])
    cued = Counter(CUES[word] for word in said if word in CUES)
    cued["-"] += sum(pair == ("double", "dash") for pair in pairwise(said))
    if "snake case" in phrase:
        cued["_"] += written.count("_")
    capitals = sum(char.isupper() for char in written)
    styled = any(style in phrase for style in STYLES)
    if cued != Counter(char for char in written if not char.isalnum()) or (
        not capitals if styled else capitals != said.count("capital")
    ):
        raise ValueError(f"{label}: the spoken cues do not account for every symbol and capital of the targets")


def literal_readings(reference: str) -> set[str]:
    """What a cue word of ordinary speech becomes when it is read as syntax: its symbol on the next word, also
    joined to the word before unless punctuation parts them, or the next word capitalized. A cue that ends its
    clause has no reading."""
    words = reference.split()
    readings = set()
    for before, cue, after in zip([PUNCTUATION, *words], words, words[1:], strict=False):
        after = after.strip(PUNCTUATION)
        if cue.lower() == "capital":
            readings.add(after[0].upper() + after[1:])
        elif symbol := CUES.get(cue.lower()):
            readings.add(symbol + after)
            if before[-1] not in PUNCTUATION:
                readings.add(before + symbol + after)
    return readings


def check_cases(pairs: list[dict]) -> None:
    h0 = [json.loads(line) for line in controls.CASES.read_text(encoding="utf-8").splitlines()]
    h0_terms = {term for pair in h0 for role in controls.ROLES for term in pair[role]["target_terms"]}
    h0_terms.update(term for pair in h0 for role in controls.ROLES for term in pair[role]["forbidden_terms"])
    taken = {pair["pair_id"] for pair in h0} | h0_terms
    for pair in pairs:
        controls.check_pair(pair)
        name, term, confusable = pair["pair_id"], pair["term"], pair["confusable"]
        if pair["contrast"] != "syntax" or kind(pair) not in KINDS:
            raise ValueError(f"{name}: contrast must be syntax and the pair_id start with one of {KINDS}")
        targets = set(term["target_terms"])
        check_cues(name, {"spoken": term["reference"], **term})
        readings = literal_readings(confusable["reference"])
        if confusable["target_terms"] or not readings or set(confusable["forbidden_terms"]) != targets | readings:
            raise ValueError(f"{name}: the confusable must forbid exactly the targets and its cues' literal readings")
        if taken & {name, *targets}:
            raise ValueError(f"{name}: repeats a pair_id or target of this file or of the H0 controls")
        taken |= {name, *targets}
        if any(term_matches(pair[role]["reference"], term) for role in controls.ROLES for term in h0_terms):
            raise ValueError(f"{name}: a reference holds an H0 control term")
    voices = range(len(controls.VOICES))
    met = Counter((kind(pair), index % len(voices)) for index, pair in enumerate(pairs))
    if met != dict.fromkeys(product(KINDS, voices), PER_VOICE):
        raise ValueError(f"every kind needs {PER_VOICE} pairs per voice")


def load_pairs() -> list[dict]:
    pairs = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines()]
    check_cases(pairs)
    return pairs


def main() -> None:
    pairs = load_pairs()
    forbidden = sum(len(pair["confusable"]["forbidden_terms"]) for pair in pairs)
    digest = hashlib.sha256(CASES.read_bytes()).hexdigest()
    print(f"{CASES.name}: {len(pairs)} pairs, {dict(Counter(map(kind, pairs)))}, {forbidden} forbidden terms")
    print(f"sha256 {digest}")


if __name__ == "__main__":
    main()
