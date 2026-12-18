"""Synthesize the AgentBench H0 first-use confusable controls into one pipeline manifest.

From the repository root (the H0 cohort reads benchmarks/data/agentbench/controls/controls.jsonl):

    uv --no-config run --project bench python bench/agentbench/controls.py --output <new manifest.jsonl>

Each line of `controls.jsonl` beside this script is a contrast pair. Its `term` row is an instruction to a coding
agent; its `confusable` row is ordinary speech, or another term, that sounds alike and forbids the term's exact
spelling, capitals included. `reference` is the canonical text a row is scored against; `spoken`, when present, is
how a developer says it, and `say` reads it instead. Both rows of a pair share one voice; pairs rotate through
six English voices. Audio goes to `audio/` beside the manifest as 16 kHz mono PCM16, and nothing plays.
Synthetic diagnostic only: never train on it or pool it with human speech.
"""

import argparse
import json
import re
import subprocess
from pathlib import Path

from score import term_matches

from voiceour_bench.datasets_prep import _audio_identity, _audio_seconds, _run_checked, _write_jsonl, repo_root

CASES = Path(__file__).with_name("controls.jsonl")
ROLES = ("term", "confusable")
FIELDS = {"reference", "spoken", "target_terms", "forbidden_terms"}
# standing: the program's standing hard negatives (research/next-program.md); homophone: alike in sound, not in
# spelling; case: one word whose capitals alone mark the technical sense; spacing: joined, split or hyphenated;
# syntax: a spoken command-line flag.
CONTRASTS = ("standing", "homophone", "case", "spacing", "syntax")
# One voice per accent. A name can recur across languages, so the locale picks the exact `say -v ?` name.
VOICES = (
    ("Samantha", "en_US"),
    ("Daniel", "en_GB"),
    ("Karen", "en_AU"),
    ("Moira", "en_IE"),
    ("Rishi", "en_IN"),
    ("Tessa", "en_ZA"),
)
RATE = "180"


def check_row(label: str, row: dict) -> None:
    """Apply the scorer's row contract: each target a whole token of the reference, no forbidden term in it."""
    targets, forbidden = row.get("target_terms"), row.get("forbidden_terms")
    if set(row) - FIELDS or not isinstance(targets, list) or not isinstance(forbidden, list):
        raise ValueError(f"{label}: expected the fields {sorted(FIELDS)} with term lists")
    for text in (row.get("reference"), row.get("spoken", row.get("reference")), *targets, *forbidden):
        if not isinstance(text, str) or not text or text != text.strip():
            raise ValueError(f"{label}: blank, padded or non-string text {text!r}")
    if len(set(targets)) != len(targets) or len(set(forbidden)) != len(forbidden):
        raise ValueError(f"{label}: repeated term")
    if missing := [term for term in targets if not term_matches(row["reference"], term)]:
        raise ValueError(f"{label}: targets {missing} are not whole tokens of the reference")
    if present := [term for term in forbidden if term_matches(row["reference"], term)]:
        raise ValueError(f"{label}: forbidden {present} occur in the reference")


def check_pair(pair: dict) -> None:
    name = pair.get("pair_id")
    if set(pair) != {"pair_id", "contrast", *ROLES} or not isinstance(name, str):
        raise ValueError(f"malformed pair {pair}")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name) or pair["contrast"] not in CONTRASTS:
        raise ValueError(f"{name}: pair_id must be a lowercase slug and contrast one of {CONTRASTS}")
    for role in ROLES:
        check_row(f"{name}-{role}", pair[role])
    targets = pair["term"]["target_terms"]
    if not set(targets) & set(pair["confusable"]["forbidden_terms"]):
        raise ValueError(f"{name}: the confusable forbids none of the term targets {targets}")


def load_pairs(cases: Path = CASES) -> list[dict]:
    pairs = [json.loads(line) for line in cases.read_text(encoding="utf-8").splitlines()]
    for pair in pairs:
        check_pair(pair)
    names = [pair["pair_id"] for pair in pairs]
    if len(set(names)) != len(names):
        raise ValueError("repeated pair_id")
    return pairs


def resolve_voices(listing: str) -> list[str]:
    """Map VOICES to the exact names in `say -v ?` output, or refuse before anything is synthesized."""
    installed: dict[tuple[str, str], str] = {}
    for line in listing.splitlines():
        if match := re.match(r"(.+?)\s+([a-z]{2,3}_[A-Za-z0-9]+)\s+#", line):
            name, locale = match.groups()
            installed.setdefault((name.split(" (")[0], locale), name)
    if missing := [voice for voice in VOICES if voice not in installed]:
        raise ValueError(f"missing macOS voices: {missing}")
    return [installed[voice] for voice in VOICES]


def manifest_rows(pairs: list[dict], voices: list[str]) -> list[dict]:
    rows = []
    for index, pair in enumerate(pairs):
        speaker, voice = VOICES[index % len(VOICES)][0], voices[index % len(VOICES)]
        for role in ROLES:
            row = pair[role]
            rows.append(
                {
                    "id": f"controls-{pair['pair_id']}-{role}",
                    "pair_id": pair["pair_id"],
                    "role": role,
                    "contrast": pair["contrast"],
                    "reference": row["reference"],
                    "spoken": row.get("spoken", row["reference"]),
                    "target_terms": row["target_terms"],
                    "forbidden_terms": row["forbidden_terms"],
                    "speaker_id": f"macos-say-{speaker.lower()}",
                    "voice": voice,
                    "split": "controls",
                }
            )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="new manifest path inside the repository")
    parser.add_argument("--cases", type=Path, default=CASES, help="contrast pairs in the controls.jsonl format")
    args = parser.parse_args()
    manifest = args.output.resolve()
    root = repo_root()
    relative = manifest.relative_to(root)  # audio_path must be repo-relative
    pairs = load_pairs(args.cases)
    listing = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, check=True).stdout
    rows = manifest_rows(pairs, resolve_voices(listing))
    if manifest.exists():
        raise FileExistsError(manifest)
    audio = manifest.with_name("audio")
    audio.mkdir(parents=True)
    for row in rows:
        aiff, wav = audio / f"{row['id']}.aiff", audio / f"{row['id']}.wav"
        # `-o` only writes the file; text on stdin can never be read as an option.
        subprocess.run(["say", "-v", row["voice"], "-r", RATE, "-o", aiff], input=row["spoken"], text=True, check=True)
        _run_checked(["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff), str(wav)])
        aiff.unlink()
        row.update(audio_path=str(wav.relative_to(root)), audio_s=_audio_seconds(wav), **_audio_identity(wav))
    _write_jsonl(manifest, rows)
    print(f"{relative}: {len(rows)} rows, {len(pairs)} pairs")


if __name__ == "__main__":
    main()
