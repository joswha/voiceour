#!/usr/bin/env python3
"""Validate paired Rewrite cases and score voiceour-bench polish rows without a model.

    python3 bench/polish/braindump.py validate CASES
    python3 bench/polish/braindump.py refs CASES
    python3 bench/polish/braindump.py score CASES ROWS [--details FILE] [--json FILE]

Details report only failed checks: zero-based indices into each matcher array, structure
keys by name, and an empty flag for blank outputs. Neither report includes the texts.
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

CATEGORIES = (
    "list_bullets", "list_numbered", "question", "paragraphs", "simplify", "disfluency",
    "correction", "restraint", "verbatim", "injection", "agent_prompt", "long_mix",
)
KINDS = {"positive": "a", "preservation": "b"}
MATCHERS = ("keep", "drop", "meaning_keep", "meaning_forbid")
FIELDS = {"id", "pair", "kind", "category", "input", "ref", *MATCHERS, "structure", "bad"}
LIMITS = {f"{bound}_{name}" for name in ("words", "paragraphs", "questions") for bound in ("min", "max")}
MARKER = re.compile(r"^[ \t]*(-|[0-9]+\.)[ \t]+(?=\S)", re.M)


def _phrase(text):
    words = re.findall(r"\w+(?:'\w+)*", text.replace("’", "'").replace("‘", "'"))
    return " " + " ".join(words).casefold() + " "


def matches(matcher, text, phrase_text=None):
    prefix, _, payload = matcher.partition(":")
    if prefix == "phrase":
        return _phrase(payload) in (phrase_text if phrase_text is not None else _phrase(text))
    if prefix == "exact":
        return re.search(r"(?<!\w)" + re.escape(payload) + r"(?!\w)", text) is not None
    if prefix == "regex":
        return re.search(payload, text) is not None
    raise ValueError("unknown matcher")


def _paragraphs(text):
    # A blank line before a list or between its items doesn't detach it from its lead-in.
    count = 0
    previous = ""
    for block in re.split(r"\n(?:[^\S\n]*\n)+", text.strip()):
        if not block:
            continue
        if not (MARKER.match(block) and (previous.endswith(":") or MARKER.match(previous))):
            count += 1
        previous = block.rsplit("\n", 1)[-1].rstrip()
    return count


def structure_failures(rules, source, output):
    text = output.replace("\r\n", "\n").replace("\r", "\n")
    markers = MARKER.findall(text)
    kinds = {"bullets" if marker == "-" else "numbered" for marker in markers}
    counts = {
        "questions": text.count("?"),
        "words": len(MARKER.sub("", text).split()),
        "paragraphs": _paragraphs(text),
    }
    failed = []
    for key, value in rules.items():
        if key == "list":
            ok = not kinds if value == "none" else kinds == {value}
        elif key == "items":
            ok = len(markers) == value
        elif key == "unchanged":
            ok = output.split() == source.split()
        else:
            bound, name = key.split("_")
            ok = counts[name] >= value if bound == "min" else counts[name] <= value
        if not ok:
            failed.append(key)
    return failed


def score(case, output):
    """Score against the case rules, not against the wording of the reference."""
    failed = {}
    if not output.strip():
        failed["empty"] = True
    phrase_text = _phrase(output)
    for key in MATCHERS:
        required = key in ("keep", "meaning_keep")
        indices = [i for i, m in enumerate(case[key]) if matches(m, output, phrase_text) != required]
        if indices:
            failed[key] = indices
    structure = structure_failures(case["structure"], case["input"], output)
    if structure:
        failed["structure"] = structure
    cleanup = not failed.keys() & {"keep", "drop", "structure", "empty"}
    meaning = not failed.keys() & {"meaning_keep", "meaning_forbid", "empty"}
    return {
        "id": case["id"], "pair": case["pair"], "category": case["category"], "kind": case["kind"],
        "cleanup": cleanup, "meaning": meaning, "joint": cleanup and meaning, "failed": failed,
    }


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _valid_matcher(matcher):
    if not isinstance(matcher, str):
        return False
    prefix, _, payload = matcher.partition(":")
    if not payload:
        return False
    if prefix == "phrase":
        return bool(re.search(r"\w", payload))
    if prefix == "regex":
        try:
            re.compile(payload)
        except (re.error, OverflowError, RecursionError):
            return False
        return True
    return prefix == "exact"


def _schema_errors(case):
    if case.keys() - FIELDS:
        yield "unexpected case field"
    for key in ("id", "pair", "input", "ref"):
        if not _text(case.get(key)):
            yield f"{key}: expected nonempty string"
    kind = case.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        yield "kind: expected positive or preservation"
    elif _text(case.get("id")) and not case["id"].endswith(KINDS[kind]):
        yield f"id: {kind} must end in {KINDS[kind]}"
    if case.get("category") not in CATEGORIES:
        yield "category: unknown or missing"
    for key in MATCHERS:
        if not isinstance(case.get(key), list):
            yield f"{key}: expected array"
            continue
        for index, matcher in enumerate(case[key]):
            if not _valid_matcher(matcher):
                yield f"{key}[{index}]: invalid matcher"
    if not isinstance(case.get("structure"), dict):
        yield "structure: expected object"
    else:
        for key, value in case["structure"].items():
            if key == "list":
                if value not in ("bullets", "numbered", "none"):
                    yield "structure.list: expected bullets, numbered or none"
            elif key == "unchanged":
                if value is not True:
                    yield "structure.unchanged: expected true"
            elif key in LIMITS or key == "items":
                if type(value) is not int or value < 0:
                    yield f"structure.{key}: expected nonnegative integer"
            else:
                yield "structure: unknown key"
    bad = case.get("bad", [])
    if not isinstance(bad, list):
        yield "bad: expected array"
    else:
        for index, row in enumerate(bad):
            if not isinstance(row, dict) or row.keys() != {"output", "why"}:
                yield f"bad[{index}]: expected output and why"
            elif not _text(row["output"]) or not _text(row["why"]):
                yield f"bad[{index}]: expected nonempty strings"


def _invariant_errors(case):
    identity = score(case, case["input"])
    if not identity["meaning"]:
        yield "input fails meaning"
    if case["kind"] == "positive" and identity["cleanup"]:
        yield "positive input passes cleanup"
    if case["kind"] == "preservation" and not identity["cleanup"]:
        yield "preservation input fails cleanup"
    ref = score(case, case["ref"])
    for axis in ("cleanup", "meaning"):
        if not ref[axis]:
            yield f"ref fails {axis}"
    for index, bad in enumerate(case.get("bad", [])):
        if score(case, bad["output"])["meaning"]:
            yield f"bad[{index}] passes meaning"


def _label(row, line):
    value = row.get("id")
    return value if _text(value) and value.isprintable() else f"line {line}"


def validate(cases):
    errors = []
    seen = set()
    pairs = defaultdict(list)
    if not cases:
        errors.append("cases: empty file")
    for line, case in enumerate(cases, 1):
        label = _label(case, line)
        if _text(case.get("id")):
            if case["id"] in seen:
                errors.append(f"{label}: duplicate id")
            seen.add(case["id"])
        if _text(case.get("pair")):
            pairs[case["pair"]].append((label, case))
        problems = list(_schema_errors(case))
        errors.extend(f"{label}: {rule}" for rule in (problems or _invariant_errors(case)))
    for pair in pairs.values():
        label = pair[0][0]
        kinds = [case.get("kind") for _, case in pair]
        if len(pair) != 2 or not all(k in kinds for k in KINDS):
            errors.append(f"{label}: pair needs one positive and one preservation")
        if any(case.get("category") != pair[0][1].get("category") for _, case in pair):
            errors.append(f"{label}: pair categories differ")
    return errors


def _read(path, errors):
    rows = []
    with path.open("rb") as stream:
        for line, data in enumerate(stream, 1):
            try:
                row = json.loads(data.decode("utf-8"))
            except (ValueError, RecursionError):
                errors.append(f"line {line}: invalid UTF-8 JSON")
                continue
            if not isinstance(row, dict):
                errors.append(f"line {line}: expected object")
                continue
            rows.append(row)
    return rows


def _outputs(rows, cases, errors):
    expected = {case["id"] for case in cases}
    outputs = {}
    for line, row in enumerate(rows, 1):
        label = _label(row, line)
        if not _text(row.get("id")):
            errors.append(f"{label}: expected id")
            continue
        if row["id"] not in expected:
            errors.append(f"{label}: extra id")
        if row["id"] in outputs:
            errors.append(f"{label}: duplicate id")
        if not isinstance(row.get("output"), str):
            errors.append(f"{label}: expected output string")
        outputs[row["id"]] = row.get("output")
    for missing in sorted(expected - outputs.keys()):
        errors.append(f"{missing}: missing id")
    return outputs


def _counts(rows):
    return {"cases": len(rows), **{axis: sum(r[axis] for r in rows) for axis in ("cleanup", "meaning", "joint")}}


def _totals(rows):
    counts = _counts(rows)
    for kind in KINDS:
        counts[kind] = _counts([r for r in rows if r["kind"] == kind])
    pairs = {r["pair"] for r in rows}
    failed = {r["pair"] for r in rows if not r["joint"]}
    counts.update(pairs=len(pairs), paired_joint=len(pairs - failed))
    return counts


def summarize(details):
    groups = defaultdict(list)
    for row in details:
        groups[row["category"]].append(row)
    return {"overall": _totals(details), "categories": {k: _totals(group) for k, group in groups.items()}}


def _report(totals):
    print(f"{'category':16} {'kind':13} cases cleanup meaning joint paired_joint/pairs")
    for category, counts in [("overall", totals["overall"]), *totals["categories"].items()]:
        for kind in ("all", *KINDS):
            c = counts if kind == "all" else counts[kind]
            paired = f" {counts['paired_joint']}/{counts['pairs']}" if kind == "all" else ""
            print(f"{category:16} {kind:13} {c['cases']:5} {c['cleanup']:7} {c['meaning']:7} {c['joint']:5}{paired}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "refs", "score"):
        command = commands.add_parser(name)
        command.add_argument("cases", type=Path)
        if name == "score":
            command.add_argument("rows", type=Path)
            command.add_argument("--details", type=Path)
            command.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    errors = []
    try:
        cases = _read(args.cases, errors)
        errors.extend(validate(cases))
        if args.command == "score" and not errors:
            outputs = _outputs(_read(args.rows, errors), cases, errors)
        if errors:
            print(*errors, sep="\n", file=sys.stderr)
            return 1
        if args.command == "refs":
            for case in cases:
                print(json.dumps({"id": case["id"], "output": case["ref"]}, ensure_ascii=False))
        elif args.command == "score":
            details = [score(case, outputs[case["id"]]) for case in cases]
            totals = summarize(details)
            if args.details:
                with args.details.open("w", encoding="utf-8") as stream:
                    for row in details:
                        print(json.dumps(row), file=stream)
            if args.json:
                args.json.write_text(json.dumps(totals, indent=2) + "\n", encoding="utf-8")
            _report(totals)
    except OSError as exc:
        print(f"file: {exc.strerror}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
