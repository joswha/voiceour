"""W11 Timers and Such: exact numerical command transfer. Evaluation only, including train-real.

Lugosch et al., https://doi.org/10.5281/zenodo.4623772, CC0 1.0 by the archived LICENSE.
`acquire` downloads only the original ZIP directory, licence and real speech members. `verify` replays
those pinned ranges offline. `score PREDICTIONS OUT` needs one ordered result per recording. No command
is executed. The scorer sees references; the recognizer receives PCM only. No session is a verified
speaker identity. No training or demographic data collection. See docs/benchmarks.md.
"""

import argparse
import ast
import csv
import io
import re
import tempfile
import urllib.request
import wave
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import entities
import numpy as np
import qualification as q
from general_errors import words
from rapidfuzz.distance import Levenshtein

from voiceour_bench.paired_gate import _candidate_deletion_hazards
from voiceour_bench.report import read_jsonl

ROOT = Path("benchmarks/data/agentbench/w11/timers")
URL = "https://zenodo.org/records/4623772/files/timers-and-such-v1.0.zip?download=1"
SIZE = 13_133_746_587
MANIFEST = q.INVENTORY["manifests"]["w11"]["agentbench/w11/timers/evaluation.jsonl"]
LICENSE = "36ffd9dc085d529a7e60e1276d73ae5a030b020313e6c5408593a6ae2af39673"
# Inclusive extents. Adjacent runs of real WAVs are split at member boundaries to bound memory.
RANGES = (
    (431925, 56360626, "0f2ebbea24e1dfd333532a47a1eecf0aa657940e71fd7af0bee5870894f07798"),
    (56360627, 112277545, "30dd41a6796ff88061ad64e6a2a35190940e2fc68ab1f092899d70cefd0ed28e"),
    (112277546, 160976543, "aa43df0e8eee5714ed2ac16e84606a89d0e37763ed12a4220c0ebedc6aa422b6"),
    (160976544, 160979150, "1bc6f09d0ab4ad3f5d853c33fc65a6c66f195a4e7286fed26abc480d46f2bee5"),
    (160979151, 161041528, "c9ae1a8c50830bcdd0cda330baa0eca0551458c8e6ddac2cf4c0fcf5546cb796"),
    (1392794604, 1392804710, "c7afc37d565f974901dc5f1c19824862f1ec0661dcc8ac6e60d3186763ef895f"),
    (3156444818, 3156450016, "8ee358faabd068b1b1ad0f0c34363726dec7e0d7155dc974112f1690e4c75d51"),
    (3159907685, 3186394868, "2c604881a4f883450016efb78de3f80e6a9158a762e8dfe4a5875246603f0460"),
    (13084322445, 13108412092, "a20beae8f7c2a58c61b8de53549a3bbb360ebe1741eddbc82e2c5a8719ae20e5"),
    (13109061022, SIZE - 1, "e6528f30c0c82711fe53fefe07b8d2e089b3acee3e4ffd7a54447d7f696bb6a7"),
)
SPLITS = {"train-real": 1640, "dev-real": 271, "test-real": 240}
ARMS = ("stock", "specialist", "late", "early")


def checked_file(path: Path, data: bytes, acquire: bool) -> None:
    if acquire and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as out:
            out.write(data)
    else:
        q.checked(path, q.digest(data))


def block(start: int, end: int, pin: str, acquire: bool) -> bytes:
    path = ROOT / "blocks" / f"{start}-{end}.bin"
    if path.exists() or not acquire:
        return q.checked(path, pin).read_bytes()
    request = urllib.request.Request(URL, headers={"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"})
    with urllib.request.urlopen(request, timeout=90) as response:
        if response.status != 206 or response.headers["Content-Range"] != f"bytes {start}-{end}/{SIZE}":
            raise ValueError("unexpected Timers and Such range")
        data = response.read(end - start + 2)
    if len(data) != end - start + 1 or q.digest(data) != pin:
        raise ValueError("changed Timers and Such source")
    checked_file(path, data, acquire)
    return data


def audio(data: bytes) -> bytes:
    with wave.open(io.BytesIO(data)) as original:
        if (original.getframerate(), original.getnchannels(), original.getsampwidth()) != (16_000, 1, 2):
            raise ValueError("expected 16 kHz mono PCM16")
        n = original.getnframes()
        samples = original.readframes(n)
        if not n or len(samples) != 2 * n:
            raise ValueError("empty or truncated recording")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
        out.writeframes(samples)
    return buf.getvalue()


def prepare(acquire: bool) -> None:
    # Sparse scratch keeps ZIP64 offsets intact without reading synthetic audio or demographic tables.
    content = bytearray()
    seen = set()
    with tempfile.TemporaryFile() as tmp:
        for start, end, pin in RANGES:
            tmp.seek(start)
            tmp.write(block(start, end, pin, acquire))
        with zipfile.ZipFile(tmp) as archive:
            notice = archive.read("LICENSE")
            if q.digest(notice) != LICENSE:
                raise ValueError("unexpected numerical speech licence")
            checked_file(ROOT / "LICENSE", notice, acquire)
            for subset, count in SPLITS.items():
                entries = csv.DictReader(io.StringIO(archive.read(f"{subset}.csv").decode("utf-8-sig")))
                for i, item in zip(range(count), entries, strict=True):
                    if not re.fullmatch(rf"{subset}/[^/]+\.wav", item["path"]):
                        raise ValueError("wrong command subset")
                    record = audio(archive.read(item["path"]))
                    checksum = q.digest(record)
                    if checksum in seen:
                        raise ValueError("duplicate numerical recording")
                    seen.add(checksum)
                    uid = f"timer-{subset}-{i:04d}"
                    path = ROOT / "audio" / f"{uid}.wav"
                    checked_file(path, record, acquire)
                    label = ast.literal_eval(item["semantics"])
                    content.extend(q.canonical({
                        "id": uid, "split": "evaluation", "subset": subset,
                        "session_id": q.digest(("timer-session:" + item["speakerId"]).encode()),
                        "audio_path": str(path), "audio_bytes": len(record), "audio_sha256": checksum,
                        "audio_s": (len(record) - 44) / 32_000, "reference": item["transcription"].strip(),
                        "intent": label["intent"], "slots": label["slots"],
                    }))
    if q.digest(content) != MANIFEST:
        raise ValueError("different human command selection or labels")
    checked_file(ROOT / "evaluation.jsonl", content, acquire)


# Conservative parser for the four command families. Never infer a missing operand or unit from a label.
CARDINAL = {entities.cardinal(n): n for n in range(1000)}
FRACTION = {"half": 50, "third": 33, "quarter": 25, "two thirds": 67, "three quarters": 75}
UNITS = {u: u for u in (
    "pint", "yard", "gallon", "cup", "tablespoon", "teaspoon", "mile", "kelvin", "millimeter", "centimeter",
    "fluid ounce", "foot", "inch", "milliliter", "celsius", "meter", "fahrenheit", "quart", "liter", "kilometer",
)}
UNITS.update({u + "s": u for u in UNITS if u not in {"foot", "inch", "celsius", "fahrenheit", "kelvin"}})
UNITS.update({"inches": "inch", "feet": "foot"})
TEMPERATURE = {"celsius", "fahrenheit", "kelvin"}
OPERATORS = {"plus": "plus", "+": "plus", "minus": "minus", "-": "minus", "times": "times", "*": "times",
             "x": "times", "×": "times", "divided by": "divided by", "/": "divided by", "÷": "divided by"}


def integer(s: str) -> int | None:
    if re.fullmatch(r"\d{1,6}", s):
        return int(s)
    return CARDINAL.get(s.replace(" hundred and ", " hundred "))


def amount(s: str) -> Decimal | None:
    if re.fullmatch(r"-?\d{1,6}(?:\.\d{1,6})?", s):
        return Decimal(s)
    for prefix in ("negative ", "minus ", "- "):
        if s.startswith(prefix):
            rest = s[len(prefix):]
            if rest.startswith(("minus ", "negative ", "-")):
                return None
            value = amount(rest)
            return -value if value is not None else None
    if " point " in s:
        whole, _, digits = s.partition(" point ")
        head = integer(whole)
        if head is None:
            return None
        tail = []
        for word in digits.split():
            if re.fullmatch(r"\d+", word):
                tail.append(word)
            elif (n := integer(word)) is not None and n < 10:
                tail.append(str(n))
            else:
                return None
        return Decimal(f"{head}." + "".join(tail)) if tail else None
    if (value := integer(s)) is not None:
        return Decimal(value)
    whole, _, fraction = s.rpartition(" and ")
    n = integer(whole) if whole else 0
    if fraction.startswith(("one ", "a ")) and fraction.split(" ", 1)[1] in ("half", "third", "quarter"):
        fraction = fraction.split(" ", 1)[1]
    if n is not None and fraction in FRACTION:
        # The provider records thirds to two decimal places.
        return Decimal(n) + Decimal(FRACTION[fraction]) / 100
    return None


def clock(s: str) -> tuple | None:
    match = re.fullmatch(r"(.+?)\s*([ap])\.?\s*m\.?", s)
    if not match:
        return None
    body, am_pm = match.groups()
    if digits := re.fullmatch(r"(\d{1,2})(?::?(\d{2}))?", body):
        hour, minute = int(digits[1]), int(digits[2] or 0)
    else:
        h, _, rest = body.partition(" ")
        hour = integer(h)
        if rest.startswith(("oh ", "zero ")):
            minute = integer(rest.split(" ", 1)[1])
            if minute is None or minute >= 10:
                return None
        else:
            minute = integer(rest) if rest else 0
    if hour is not None and 1 <= hour <= 12 and minute is not None and 0 <= minute <= 59:
        return "SetAlarm", hour, minute, am_pm + "m"
    return None


def unit(s: str) -> str | None:
    if s.startswith(("degrees ", "degree ")):
        name = s.split(" ", 1)[1]
        return name if name in TEMPERATURE else None
    return UNITS.get(s)


def conversion(source: str, dest: str) -> tuple | None:
    right = unit(dest)
    if right is None:
        return None
    for mark in re.finditer(" ", source):
        left = unit(source[mark.end():])
        if left is not None and (value := amount(source[:mark.start()])) is not None:
            return "UnitConversion", value, left, right
    return None


def meaning(text: str) -> tuple | None:
    """Consume the entire input. No partial credit for matching just one operand or a number substring."""
    s = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", text.lower().replace("’", "'").replace("−", "-"))
    s = " ".join(s.replace(", ", " ").split()).rstrip(".!?")
    if timer := re.fullmatch(r"(?:start|set) (?:a |the )?timer for (.+)", s):
        parts = {}
        rest = timer[1]
        while rest:
            match = re.fullmatch(r"(.+?) (hours?|minutes?|seconds?)(?: (?:and )?(.+))?", rest)
            if not match or (n := integer(match[1])) is None:
                return None
            key = match[2].removesuffix("s")
            if key in parts:
                return None
            parts[key] = n
            rest = match[3]
        return "SetTimer", *(parts.get(k, 0) for k in ("hour", "minute", "second"))
    if alarm := re.fullmatch(r"set (?:an |my |the )?alarm for (.+)", s):
        return clock(alarm[1])
    if question := re.fullmatch(r"how many (.+?) are there in (.+)", s):
        return conversion(question[2], question[1])
    if match := re.fullmatch(r"(convert|calculate|compute|what is|what's) (.+)", s):
        body = match[2]
        if slots := re.fullmatch(r"(.+?) (?:to|in) (.+)", body):
            return conversion(slots[1], slots[2])
        if match[1] != "convert":
            for op, name in OPERATORS.items():
                left, found, right = body.partition(f" {op} ")
                if found and (a := amount(left)) is not None and (b := amount(right)) is not None:
                    return "SimpleMath", a, b, name
    return None


def target(row: dict) -> tuple:
    intent, slots = row["intent"], row["slots"]
    if intent == "SetTimer":
        return intent, slots["hours"], slots["minutes"], slots["seconds"]
    if intent == "SetAlarm":
        return intent, slots["alarm_hour"], slots["alarm_minute"], slots["am_or_pm"].lower()
    if intent == "UnitConversion":
        return intent, Decimal(str(slots["amount"])), slots["unit1"].lower(), slots["unit2"].lower()
    if intent == "SimpleMath":
        return intent, Decimal(str(slots["number1"])), Decimal(str(slots["number2"])), slots["op"].strip()
    raise ValueError("unsupported numerical command")


def score(rows: list[dict], predictions: list[dict]) -> dict:
    import wave9

    totals = defaultdict(lambda: defaultdict(Counter))
    sessions = defaultdict(lambda: defaultdict(Counter))
    seen = set()
    coverage = Counter()
    switches = Counter()
    for r, p in zip(rows, predictions, strict=True):
        if r["id"] in seen or r["id"] != p.get("id") or p.get("error") is not None:
            raise ValueError("duplicate, missing or unordered numerical recognition")
        seen.add(r["id"])
        if not all(isinstance(p.get(arm), str) for arm in ARMS):
            raise ValueError("missing numerical recognition arm")
        for k in ("early", "late"):
            active = p.get(k + "_switch")
            if type(active) is not bool or p[k] != p["specialist" if active else "stock"]:
                raise ValueError("inconsistent selected branch")
            switches[k] += int(active)
        if p["late_switch"] != wave9.structured(p["stock"]):
            raise ValueError("wrong late numerical switch")
        ref = words(r["reference"])
        label = target(r)
        groups = ("all", r["subset"], r["intent"])
        if meaning(r["reference"]) == label:
            coverage.update(groups)
        outcomes = {}
        for text in dict.fromkeys(p[k] for k in ARMS):
            edits = Levenshtein.distance(ref, words(text))
            parsed = meaning(text)
            hazards = _candidate_deletion_hazards(r["id"], r["reference"], p["stock"], text)
            outcomes[text] = Counter(rows=1, words=len(ref), errors=edits, complete=int(not edits),
                                     all_slots=int(parsed == label), unparsed=int(parsed is None),
                                     wrong_slots=int(parsed is not None and parsed != label), new_spans=len(hazards))
        stock = outcomes[p["stock"]]
        for k in ARMS:
            result = outcomes[p[k]].copy()
            for field in ("complete", "all_slots"):
                change = result[field] - stock[field]
                result[field + "_gains"] = int(change > 0)
                result[field + "_losses"] = int(change < 0)
            for group in groups:
                totals[group][k].update(result)
            sessions[r["session_id"]][k].update(result)
    if not seen:
        raise ValueError("empty numerical evaluation")
    samples = np.random.default_rng(20261221).integers(len(sessions), size=(10000, len(sessions)))
    intervals = {}
    passed = {}
    original = totals["all"]["stock"]
    for k in ARMS[1:]:
        paired = {}
        for field in ("errors", "complete", "all_slots"):
            diff = np.array([s[k][field] - s["stock"][field] for s in sessions.values()])
            paired[field] = np.percentile(diff[samples].sum(1), [2.5, 97.5]).tolist()
        intervals[k] = paired
        x = totals["all"][k]
        passed[k] = bool(
            (x["rows"] - x["complete"]) * 20 <= (original["rows"] - original["complete"]) * 19
            and x["errors"] <= original["errors"] and not x["new_spans"]
            and all(totals[g][k]["all_slots"] >= totals[g]["stock"]["all_slots"] for g in ("all", "test-real"))
        )
    return {"counts": totals, "reference_parses": coverage, "sessions": len(sessions), "switches": switches,
            "paired95": intervals, "passed": passed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("acquire")
    commands.add_parser("verify")
    evaluate = commands.add_parser("score")
    evaluate.add_argument("predictions", type=Path)
    evaluate.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "score":
        rows = read_jsonl(q.checked(ROOT / "evaluation.jsonl", MANIFEST))
        result = score(rows, read_jsonl(args.predictions))
        result.update(source=URL, manifest=MANIFEST, predictions=q.sha(args.predictions), scorer=q.sha(Path(__file__)))
        with args.output.open("xb") as out:
            out.write(q.canonical(result))
        print(result["passed"])
    else:
        prepare(args.action == "acquire")
        print(sum(SPLITS.values()), "real numerical commands", MANIFEST)


if __name__ == "__main__":
    main()
