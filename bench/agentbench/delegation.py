"""Offline sandbox delegation pilot. Slots are assignments, never evidence of participation.

One fresh person per slot, two separate sessions. A custodian must verify this externally;
keep identities, consent records, recordings and all filled forms outside the checkout.
Only issue a deck after informed opt-in for its scope (train: research training; dev: open
analysis; qualification: fresh evaluation only). Anyone can decline, skip or withdraw.
Never collect work from a real workspace. Stop and discard any unscreened/private take.

`form` produces blank operator records, not participant material. For `score`, pipe one
split's screened JSONL on stdin; no paths, audio, commands or identity fields are accepted.
Set opt_in, sandbox_screened, verbatim_verified and intended_confirmed to true ONLY after
consent, independent privacy review, a checked literal transcript (including false starts)
and the speaker's own blind typed intent, respectively. Before seeing a hypothesis label
critical_values (distinct exact written values), self_repair (spoken correction, boolean)
and quotes from intended for polarity and constraints. Use [] or {} for none, not null.

Pin candidate_sha256 to the recognizer + delivery settings. Supply raw_transcript and
final_text without hints or edits. Independently judge each intended quote against final_text:
polarity and constraints map quotes to kept/lost/changed/reversed/unclear. Mark unsupported
(new critical content) and correction_needed as booleans. correction_ms is observed repair
time when needed, otherwise null. For an ASR failure set asr_error true, leaving outputs,
review, repair and pair null; a successful empty transcript is an empty string, not an error.

Optional sandbox_pair: {reset_verified: true, typed: {...}, recognized: {...}}. Each arm has
input_sha256 (UTF-8 intended or unedited final_text), setup_sha256 (same pinned initial
sandbox, case, runner, seed, limits and acceptance checks), outcome (pass/fail/error).
Run neither arm here. Freeze the candidate and keep qualification under independent custody;
this stateless scorer cannot enforce one-time access or establish identity or consent.
"""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

VERSION = "delegation-v1"
SLOTS = {"train": range(1, 31), "dev": range(31, 41), "qualification": range(41, 61)}
GUIDE = (
    "Fictional sandbox only. In your own words, how would you delegate each problem to a coding assistant? "
    "There is no script or expected wording. No personal details, real project material, or credentials. "
    "You may skip a card or stop at any point."
)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Refused(ValueError):
    """Only fixed messages may reach the operator. Never quote a submitted record."""


def require(condition, message):
    if not condition:
        raise Refused(message)


def unique_fields(items):
    obj = dict(items)
    require(len(items) == len(obj), "duplicate field")
    return obj


def load_decks():
    path = Path(__file__).with_name("delegation") / "issues.json"
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)


def key(text):
    return re.sub("[^a-z0-9]", "", text.casefold())


def card(pack, case):
    location, situation, goal, constraint = case
    return (f"{pack['repo']}  |  {pack['terms'][0]}  |  {location}\n"
            f"Situation: {situation}\nGoal: {goal}\nConstraint: {constraint}")


def separation(decks):
    """Check actual cards as well as curated family keys, including differently spaced aliases."""
    require(decks.keys() == SLOTS.keys(), "missing or unexpected split")
    owners = {}
    terms = {}
    for split, packs in decks.items():
        require(len(packs) == 10, "expected ten repository packs per split")
        for pack in packs:
            require(len(pack["cases"]) == 5 and pack["terms"], "incomplete repository pack")
            for field, label in (("repo", pack["repo"]), ("task", pack["task"]), ("term", pack["terms"][0])):
                value = key(label)
                require(value and (field, value) not in owners, f"reused {field} family")
                owners[field, value] = split
            for name in (pack["repo"], *pack["terms"]):
                alias = key(name)
                require(alias and terms.setdefault(alias, split) == split, "technical family overlaps splits")
            for case in pack["cases"]:
                require(len(case) == 4 and all(s.strip() for s in case), "incomplete card")
                require(terms.setdefault(key(case[0]), split) == split, "location overlaps splits")
                situation = key(" ".join(case[1:]))
                require(("case", situation) not in owners, "duplicate situation")
                owners["case", situation] = split

    foreign = {}
    for split, packs in decks.items():
        names = [r"[\W_]*".join(alias) for alias, owner in terms.items() if owner != split]
        foreign[split] = re.compile(r"(?<![a-z0-9])(?:" + "|".join(names) + r")(?![a-z0-9])", re.I)
        for pack in packs:
            for case in pack["cases"]:
                require(not foreign[split].search(card(pack, case)), "foreign technical term in card")
    return foreign


def assignments(packs, slot):
    """Five rounds over ten repos: two or three encounters per repo in each session."""
    seed = f"{VERSION}:{slot}:"
    ordered = sorted(packs, key=lambda p: digest(seed + p["repo"]))
    rounds = [sorted(pack["cases"], key=lambda c: digest(seed + c[0])) for pack in ordered]
    for i in range(50):
        turn, repo = divmod(i, 10)
        text = card(ordered[repo], rounds[repo][turn])
        session, number = divmod(i, 25)
        code = f"{slot:02}-{session + 1}-{number + 1:02}-{digest(VERSION + text)[:16]}"
        yield session + 1, code, text


def audit(decks):
    separation(decks)
    slots, codes = set(), set()
    result = {}
    for split, group in SLOTS.items():
        packs = decks[split]
        pin = hashlib.sha256(json.dumps([VERSION, GUIDE, packs], sort_keys=True).encode())
        cases = set()
        for slot in group:
            require(slot not in slots, "speaker slot reused")
            slots.add(slot)
            hand = list(assignments(packs, slot))
            require(len({text for _, _, text in hand}) == 50, "repeated card for speaker")
            counts = Counter(session for session, _, _ in hand)
            require(counts == {1: 25, 2: 25}, "incomplete sessions")
            for _, code, text in hand:
                require(code not in codes, "reused assignment")
                codes.add(code)
                cases.add(text)
                pin.update(code.encode())
        result[split] = {
            "speaker_slots": len(group), "sessions": len(group) * 2, "instructions": len(group) * 50,
            "unique_cards": len(cases), "repositories": len(packs), "task_families": len(packs),
            "term_families": len({key(p["terms"][0]) for p in packs}), "sha256": pin.hexdigest(),
        }
    return {"version": VERSION, "planned_only": result}


CHECKS = ("opt_in", "sandbox_screened", "verbatim_verified", "intended_confirmed")
REVIEW = ("polarity", "constraints")
JUDGMENTS = ("kept", "lost", "changed", "reversed", "unclear")
OUTCOMES = ("pass", "fail", "error")
OUTPUTS = ("raw_transcript", "final_text", *REVIEW, "unsupported", "correction_needed", "correction_ms", "sandbox_pair")
FIELDS = (*CHECKS, "verbatim", "intended", "self_repair", "critical_values", "candidate_sha256", "asr_error", *OUTPUTS)
SHA = re.compile("[0-9a-f]{64}")
# A second line of defence, not a substitute for human exclusion before intake.
PRIVATE = re.compile(
    r"@|://|www\.|\\|~/|\.\./|(?<!\w)/\w|\.(?:env|ssh|aws)\b|\b(?:password|passphrase|secret|credential|"
    r"bearer|private[ _-]?key|api[ _-]?key|access[ _-]?token)s?\b|\b(?:sk[-_]|gh[pousr]_|github_pat_|AKIA|xox[baprs]-)"
    r"|\d{9,}|[A-Za-z0-9_+-]{32,}", re.I,
)


def blank(code, split):
    return {"id": code, "scope": split, **dict.fromkeys(FIELDS)}


def safe_text(value, *, optional=False):
    require(isinstance(value, str) and len(value) <= 4096 and value.isprintable()
            and (optional or value.strip()) and not PRIVATE.search(value), "missing or unsafe text; exclude take")


def check_pair(pair, row):
    require(isinstance(pair, dict) and pair.keys() == {"reset_verified", "typed", "recognized"}
            and pair["reset_verified"] is True, "incomplete or unverified sandbox pair")
    for name, field in (("typed", "intended"), ("recognized", "final_text")):
        arm = pair[name]
        require(isinstance(arm, dict) and arm.keys() == {"input_sha256", "setup_sha256", "outcome"}
                and arm["input_sha256"] == digest(row[field]) and arm["outcome"] in OUTCOMES
                and isinstance(arm["setup_sha256"], str) and SHA.fullmatch(arm["setup_sha256"]),
                "sandbox outcome not bound to the correct input or setup")
    require(pair["typed"]["setup_sha256"] == pair["recognized"]["setup_sha256"], "different sandbox setups")
    return pair["typed"]["outcome"], pair["recognized"]["outcome"]


def score(lines, decks, split, frozen=None):
    """Consume screened records once; keep only coverage IDs and aggregate counts."""
    import jiwer
    from score import term_matches

    from voiceour_bench.normalizer import english_normalize

    foreign = separation(decks)[split]
    require(split != "qualification" or frozen is not None, "qualification requires --frozen-sha256")
    available = {code: (slot, session) for slot in SLOTS[split]
                 for session, code, _ in assignments(decks[split], slot)}
    speakers, sessions = set(), set()
    schema = {"id", "scope", *FIELDS}
    planned = len(available)
    counts = Counter()
    reviews = {k: dict.fromkeys(JUDGMENTS, 0) for k in REVIEW}
    pairs = {k: dict.fromkeys(OUTCOMES, 0) for k in OUTCOMES}
    endpoints = {k: Counter() for k in ("raw_vs_verbatim", "raw_vs_intended", "delivered_vs_intended")}
    for line in lines:
        try:
            row = json.loads(line, object_pairs_hook=unique_fields)
        except (json.JSONDecodeError, RecursionError) as error:
            raise Refused("invalid JSONL") from error
        require(isinstance(row, dict) and row.keys() == schema, "unexpected or missing fields")
        require(row["scope"] == split and isinstance(row["id"], str) and row["id"] in available,
                "unknown, duplicate or wrong-split assignment")
        slot, session = available.pop(row["id"])
        speakers.add(slot)
        sessions.add((slot, session))
        require(all(row[k] is True for k in CHECKS), "opt-in, screening and both verifications required")
        candidate = row["candidate_sha256"]
        require(isinstance(candidate, str) and SHA.fullmatch(candidate) and (frozen is None or candidate == frozen),
                "missing or different candidate pin")
        frozen = candidate
        for field in ("verbatim", "intended"):
            safe_text(row[field])
            require(not foreign.search(row[field]), "foreign technical family in reference")
        values = row["critical_values"]
        require(isinstance(values, list) and all(isinstance(v, str) and v and v == v.strip()
                and term_matches(row["intended"], v) for v in values) and len(values) == len(set(values)),
                "critical values must be distinct exact whole tokens in speaker intent")
        require(type(row["self_repair"]) is bool and type(row["asr_error"]) is bool, "unverified repair or ASR status")
        counts["spoken_repairs"] += row["self_repair"]
        if row["asr_error"]:
            require(all(row[k] is None for k in OUTPUTS), "ASR failure cannot carry outputs or judgments")
            counts["errors"] += 1
            continue
        for field in ("raw_transcript", "final_text"):
            safe_text(row[field], optional=True)
        obligations = False
        preserved = True
        for field, decisions in reviews.items():
            labels = row[field]
            require(isinstance(labels, dict), "missing semantic review")
            for quote, verdict in labels.items():
                require(quote.strip() and term_matches(row["intended"], quote) and verdict in JUDGMENTS,
                        "semantic judgment must label an intended quote")
                decisions[verdict] += 1
                obligations = True
                preserved &= verdict == "kept"
        require(type(row["unsupported"]) is bool and type(row["correction_needed"]) is bool, "missing delivery review")
        counts["unsupported"] += row["unsupported"]
        counts["correction_needed"] += row["correction_needed"]
        elapsed = row["correction_ms"]
        if elapsed is not None:
            require(row["correction_needed"] and type(elapsed) is int and elapsed > 0, "invalid correction timing")
            counts["timed"] += 1
            counts["milliseconds"] += elapsed
        pair = row["sandbox_pair"]
        if pair is not None:
            typed, recognized = check_pair(pair, row)
            pairs[typed][recognized] += 1
            counts["paired"] += 1
        counts["with_obligations"] += obligations
        counts["obligations_kept"] += obligations and preserved
        counts["no_correction"] += not row["correction_needed"]
        counts["value_rows"] += bool(values)
        counts["values"] += len(values)
        missing = {field: sum(not term_matches(row[field], v) for v in values)
                   for field in ("raw_transcript", "final_text")}
        for field, misses in missing.items():
            counts[field + "_misses"] += misses
            counts[field + "_any_miss"] += misses > 0
        counts["intact"] += (
            bool(row["final_text"].strip()) and not missing["final_text"] and preserved
            and not row["unsupported"] and not row["correction_needed"]
        )
        verbatim, intended, raw, final = (
            english_normalize(row[k]) for k in ("verbatim", "intended", "raw_transcript", "final_text")
        )
        for name, ref, hyp in (("raw_vs_verbatim", verbatim, raw), ("raw_vs_intended", intended, raw),
                               ("delivered_vs_intended", intended, final)):
            stats = endpoints[name]
            edits = jiwer.process_words(ref, hyp)
            stats["words"] += len(ref.split())
            stats["errors"] += edits.substitutions + edits.deletions + edits.insertions

    submitted = planned - len(available)
    require(submitted, "no screened observations")
    require(split != "qualification" or not available, "incomplete qualification split")
    scored = submitted - counts["errors"]
    return {
        "scope": split, "candidate_sha256": frozen,
        "planned": planned, "submitted": submitted, "missing": len(available),
        "speaker_slots_submitted": len(speakers), "sessions_submitted": len(sessions),
        "asr_errors": counts["errors"], "scored": scored,
        "instructions": {
            "with_obligations": counts["with_obligations"], "all_obligations_kept": counts["obligations_kept"],
            "no_correction": counts["no_correction"], "intact": counts["intact"],
            "intact_share_of_submissions": counts["intact"] / submitted,
        },
        "word_errors": {name: {"errors": x["errors"], "words": x["words"],
                               "uwer": x["errors"] / x["words"] if x["words"] else None}
                        for name, x in endpoints.items()},
        "critical_values": {
            "opportunities": counts["values"], "positive_rows": counts["value_rows"],
            **{field: {"misses": counts[field + "_misses"], "rows_with_miss": counts[field + "_any_miss"]}
               for field in ("raw_transcript", "final_text")},
        },
        "delivery_review": {**reviews, "unsupported_rows": counts["unsupported"]},
        "correction": {"spoken_repairs_submitted": counts["spoken_repairs"], "needed": counts["correction_needed"],
                       "timed": counts["timed"], "total_ms": counts["milliseconds"] if counts["timed"] else None},
        "sandbox": {"pairs": counts["paired"], "not_run": scored - counts["paired"],
                    "typed_by_recognized": pairs},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("audit", help="audit allocation and print planned counts and pins only")
    for name in ("cards", "form"):
        view = sub.add_parser(name, help="participant deck" if name == "cards" else "blank operator JSONL")
        view.add_argument("--slot", type=int, choices=range(1, 61), required=True, metavar="1..60")
        view.add_argument("--session", type=int, choices=(1, 2), required=True)
    scoring = sub.add_parser("score", help="screened operator JSONL on stdin; aggregate report only")
    scoring.add_argument("--split", choices=SLOTS, required=True)
    scoring.add_argument("--frozen-sha256", help="required for complete qualification, optional for open splits")
    args = parser.parse_args()
    decks = load_decks()
    if args.action == "audit":
        print(json.dumps(audit(decks), indent=2))
    elif args.action == "score":
        if sys.stdin.isatty():
            parser.error("only screened JSONL on redirected stdin is accepted")
        try:
            result = score(sys.stdin, decks, args.split, args.frozen_sha256)
        except Refused as error:
            parser.error(str(error))
        except ValueError:
            parser.error("invalid JSONL or text")
        print(json.dumps(result, indent=2))
    else:
        separation(decks)
        split = next(name for name, slots in SLOTS.items() if args.slot in slots)
        if args.action == "cards":
            print(GUIDE)
        for session, code, text in assignments(decks[split], args.slot):
            if session == args.session:
                print(f"\n{code}\n{text}" if args.action == "cards" else json.dumps(blank(code, split)))


if __name__ == "__main__":
    main()
