"""W11 training research: two readings of one synthetic instruction, differing in exactly one spoken word.

Run `contrasts.py scripts DICT BAD_VOICES PRIOR_INDEX OUTPUT` on the Mac with the pinned CMUdict release,
its LICENSE, and the exclusion index immediately before this study. Only overlap checks use evaluation text.
`contrasts.py prior FILE` reproduces that index without the later paired recordings. Never use it to qualify.
`contrasts.py synth SCRIPTS NEW_DIRECTORY` uses the licensed voice models only. Keep the directory: VITS does
not reproduce waveforms. `verify DIRECTORY` checks the paired study offline. `score DIRECTORY PREDICTIONS`
uses the retained check pairs only, in manifest order. No candidate receives its alternative or any label.
"""

import argparse
import hashlib
import itertools
import json
import random
import re
import string
import wave
from collections import Counter, defaultdict
from pathlib import Path

import beam
import entities
import qualification as q
import vcb_score
import voices

from voiceour_bench.report import read_jsonl

SEED, SIZE = 20261224, 512
PRIOR = "aec78466a31cb8c99c6ab8fb606d516a32a512040f46038ba4c4251e84aba217"
BAD_VOICES = "a7386c2677fd225efd5c18a9190949691fb44363de6d1d50485257b17af92a73"
SCRIPTS = "e059f3e89398a8d8b9ed83865d69335814a120b012769d533aa4352e45436474"
CMU = "81917843c7f44ce2b094ac63873c2c7a4cf802040792c455ba3ca406891c3d22"
LICENCE = "bd4ce8e44170a5f9f481310ca85c51de3c4f851a65e679b40e603b143bd3542a"
KINDS = ("letter", "digit", "ending", "host", "segment", "boundary")
LETTERS = ("BP", "BV", "BD", "DT", "CG", "DG", "GK", "GJ", "PT", "MN", "FS", "SZ", "CV", "TX", "RW", "AH", "EL", "IJ")
CARRIERS = {
    "reference_id": (
        "Check the queued run with key {} before starting the next batch.",
        "The issue to verify is {} in the training tracker.",
        "Work on ticket {} and keep its discussion separate.",
        "Use {} for the request identifier in that test.",
    ),
    "file_path": (
        "Inspect {} before changing the parser.", "In the fixture directory open {} for comparison.",
        "Use {} as the input to the indexing test.", "Keep {} unchanged while updating the reader.",
    ),
    "url": (
        "Check the sample address {} in the fixture.", "The mock endpoint is {} for this run.",
        "Set the preview address to {} in the local test.", "Validate the literal URL {} without making a request.",
    ),
    "code_symbol": (
        "The field to trace is {} in the response.", "Add an example for {} in the guide.",
        "Preserve the spelling of {} in the new interface.", "Test the code path that uses {} next.",
    ),
    "email_address": (
        "Keep {} as the address in the mock data.", "The example recipient is {} for the offline test.",
        "Verify the parser against {} without sending anything.", "Use the fictional mailbox {} in the new fixture.",
    ),
}


def substitutions(lexicon: dict) -> list[tuple[str, str]]:
    """One phoneme substitution, not a homophone or a spelling change."""
    groups = defaultdict(list)
    for word, phones in sorted(lexicon.items()):
        for i in range(len(phones)):
            groups[(*phones[:i], "?", *phones[i + 1:])].append(word)
    return sorted((x, y) for group in groups.values() for x, y in itertools.combinations(group, 2)
                  if lexicon[x] != lexicon[y] and x + "s" != y and y + "s" != x)


def inventory(folder: Path) -> list[tuple[str, str]]:
    q.checked(folder / "LICENSE", LICENCE)
    eligible = set(entities.WORDS) | set(entities.host_words())
    eligible.difference_update(entities.ONES, entities.TENS, entities.SYMBOLS.values(),
                               "at dot dash slash plus oh point underscore double triple hyphen period percent".split())
    lexicon = {}
    with q.checked(folder / "cmudict.dict", CMU).open() as stream:
        for line in stream:
            word, *sounds = line.partition("#")[0].split()
            if word in eligible and re.fullmatch("[a-z]{4,9}", word):
                lexicon[word] = tuple(t.rstrip("012") for t in sounds)
    return substitutions(lexicon)


def digits(value: str) -> str:
    return " ".join(voices.DIGITS[int(t)] for t in value)


def alternatives(kind: str, rng: random.Random, pair: tuple[str, str]):
    first, last, folder = rng.sample(entities.WORDS, 3)
    number = "".join(rng.choices(string.digits, k=rng.choice([3, 4, 5])))
    if kind in ("letter", "digit"):
        name = "".join(rng.choices(string.ascii_uppercase, k=4))
        prefix = "".join(rng.choices(string.ascii_uppercase, k=3))
        if kind == "letter":
            pos = rng.randrange(4)
            names = [name[:pos] + c + name[pos + 1:] for c in rng.choice(LETTERS)]
            numbers = [number, number]
        else:
            pos = rng.randrange(len(number))
            numbers = [number[:pos] + c + number[pos + 1:] for c in rng.sample(string.digits, 2)]
            names = [name, name]
        return "reference_id", [
            (f"{prefix}-{n}-{z}", f"{' '.join(prefix)} dash {' '.join(n)} dash {digits(z)}")
            for n, z in zip(names, numbers, strict=True)
        ]
    if kind == "ending":
        root = rng.choice([w for w in entities.WORDS if w[-1] not in "sxyhz"])
        ext = rng.choice(["log", "csv", "html", "json", "txt"])
        return "file_path", [(f"{folder}/{z}/{last}.{ext}", f"{folder} slash {z} slash {last} dot {ext}")
                             for z in (root, root + "s")]
    if kind == "host":
        return "url", [(f"https://{z}-{first}.example.org/{number}",
                        f"H T T P S colon slash slash {z} dash {first} dot example dot org slash {digits(number)}")
                       for z in pair]
    if kind == "segment":
        return "code_symbol", [(f"{first}_{z}_{last}", f"{first} underscore {z} underscore {last}") for z in pair]
    if kind != "boundary":
        raise ValueError("unsupported contrast")
    return "email_address", [
        (f"{first}{s}{last}@{folder}.example.org", f"{first} {m} {last} at {folder} dot example dot org")
        for s, m in ((".", "dot"), ("-", "dash"))
    ]


def sound(text: str, voice: str, seed: str) -> str:
    tokens = voices.phonemes(voices.speakable(text, voice, seed), voices.VOICES[voice])
    return q.digest(" ".join(tokens).encode())


def distinct(texts: list[str], values: list[dict]) -> bool:
    return all(vcb_score.recovered(t, values[i]) and not vcb_score.recovered(t, values[1 - i])
               for i, t in enumerate(texts))


def scripts(dictionary: Path, bad: Path, index: Path, output: Path) -> None:
    exclude = voices.listed(q.checked(bad, BAD_VOICES))
    pairs = inventory(dictionary)
    guard = beam.guards(beam.evaluation_texts())
    masks = json.loads(q.checked(index, PRIOR).read_bytes())
    prompts = set().union(*(s["prompt"] for s in masks.values()))
    blocked = {q.prompt(e["canonical"].encode()) for row in read_jsonl(beam.DEV) for e in row["entities"]}
    used = defaultdict(set)
    rng = random.Random(SEED)
    order = [kind for kind in KINDS for _ in range(SIZE)]
    rng.shuffle(order)
    data = bytearray()
    for i, kind in enumerate(order):
        speaker, rate = voices.voice_for(i, False, (0.81, 0.9, 0.95, 1.02),
                                         {"libritts": 6, "vctk": 7, "kokoro": 7}, exclude)
        held = hashlib.sha256(("contrast-split:" + speaker).encode()).digest()[0] % 5 == 0
        uid = f"minpair-{i:05d}"
        for _ in range(500):
            pair = rng.choice(pairs)
            if kind in ("host", "segment") and pair in used[kind]:
                continue
            tag, variants = alternatives(kind, rng, pair)
            rng.shuffle(variants)
            template = rng.choice(CARRIERS[tag])
            values = [{"type": tag, "canonical": val, "acoustic": said} for val, said in variants]
            texts = [template.format(e["acoustic"]) for e in values]
            keys = {q.prompt(t.encode()) for t in texts}
            # Keep punctuation in the pair itself but ignore it for exclusions against other expressions.
            codes = {q.prompt(e["canonical"].encode()) for e in values}
            if (len(keys) != 2 or not prompts.isdisjoint(keys) or not blocked.isdisjoint(codes)
                    or any(beam.leaks(t, guard) for t in texts) or not distinct(texts, values)):
                continue
            readings = [sound(t, speaker, uid) for t in texts]
            if readings[0] == readings[1]:
                continue
            prompts.update(keys)
            blocked.update(codes)
            used[kind].add(pair)
            for j, text in enumerate(texts):
                data.extend(q.canonical({
                    "id": f"{uid}-{j}", "pair": uid, "member": j, "role": "check" if held else "learn",
                    "kind": kind, "voice": speaker, "rate": rate, "reference": text, "entity": values[j],
                    "phonemes": readings[j],
                }))
            break
        else:
            raise ValueError(f"not enough distinct {kind} pairs")
    if q.digest(data) != SCRIPTS:
        raise ValueError("generated scripts or pronunciations differ from the frozen assignment")
    with output.open("xb") as stream:
        stream.write(data)
    print(len(order), "pairs", SCRIPTS)


def synth(source: Path, root: Path) -> None:
    rows = read_jsonl(q.checked(source, SCRIPTS))
    tasks = []
    for r in rows:
        voice, text, seed = r["voice"], r["reference"], r["pair"]
        if voices.VOICES[voice].backend not in voices.MODELS or sound(text, voice, seed) != r["phonemes"]:
            raise ValueError("unsupported voice or changed pronunciation")
        tasks.append((seed, text, voice, r["rate"], str(root / "audio" / (r["id"] + ".wav")), False, (0.4, 0.6)))
    root.mkdir(parents=True)
    (root / "audio").mkdir()
    seen = set()
    part = root / "takes.partial"
    with part.open("xb") as out:
        for row, (clip, _) in zip(rows, voices.clips(tasks, 5), strict=True):
            if clip["audio_sha256"] in seen:
                raise ValueError("duplicate synthetic audio")
            seen.add(clip["audio_sha256"])
            out.write(q.canonical({**clip, **row}))
    part.rename(root / "takes.jsonl")
    print(len(seen), "distinct recordings", q.sha(root / "takes.jsonl"))


def retained(rows: list[dict]) -> list[dict]:
    result = []
    for x, y in zip(rows[::2], rows[1::2], strict=True):
        if (x["member"] != 0 or y["member"] != 1 or x["phonemes"] == y["phonemes"]
                or any(x[k] != y[k] for k in ("pair", "voice", "rate", "role", "kind"))):
            raise ValueError("unmatched recordings")
        if all(1.0 <= r["audio_s"] <= 22.0 for r in (x, y)):
            result.extend((x, y))
    return result


def verify(root: Path) -> list[dict]:
    rows = read_jsonl(root / "takes.jsonl")
    scripts = bytearray()
    seen = set()
    for row in rows:
        if row["split"] != "train" or row["audio_sha256"] in seen:
            raise ValueError("non-training or repeated recording")
        seen.add(row["audio_sha256"])
        scripts.extend(q.canonical({k: row[k] for k in (
            "id", "pair", "member", "role", "kind", "voice", "rate", "reference", "entity", "phonemes")}))
    if q.digest(scripts) != SCRIPTS:
        raise ValueError("wrong script order, speaker allocation or labels")
    for row in rows:
        path = root / "audio" / (row["id"] + ".wav")
        if Path(row["audio_path"]) != path or q.checked(path, row["audio_sha256"]).stat().st_size != row["audio_bytes"]:
            raise ValueError("wrong audio binding")
        with wave.open(str(path)) as clip:
            if (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) != (1, 2, 16_000):
                raise ValueError("wrong PCM format")
            n = clip.getnframes()
            if round(n / 16_000, 3) != row["audio_s"] or len(clip.readframes(n)) != 2 * n:
                raise ValueError("wrong PCM duration")
    return retained(rows)


def score(rows: list[dict], predictions: list[dict]) -> dict:
    checks = [r for r in rows if r["role"] == "check"]
    hypotheses = []
    for r, pred in zip(checks, predictions, strict=True):
        if pred.get("id") != r["id"] or pred.get("error") is not None or not isinstance(pred.get("text"), str):
            raise ValueError("expected one ordered error-free reading per held recording")
        hypotheses.append(pred["text"])
    counts = defaultdict(Counter)
    for i in range(0, len(checks), 2):
        x, y = checks[i:i + 2]
        if x["pair"] != y["pair"]:
            raise ValueError("unpaired held responses")
        first, second = hypotheses[i:i + 2]
        c = Counter(pairs=1, same_text=int(vcb_score.leaderboard_normalize(first)
                                           == vcb_score.leaderboard_normalize(second)))
        for row, mate, text in ((x, y, first), (y, x, second)):
            correct = vcb_score.recovered(text, row["entity"])
            wrong = vcb_score.recovered(text, mate["entity"])
            ins, dele, sub, n = vcb_score.word_errors(row["reference"], text)
            c.update(readings=1, errors=ins + dele + sub, reference_words=n, whole_text=int(ins + dele + sub == 0),
                     correct=int(correct and not wrong), miss=int(not correct or wrong), opposite=int(wrong),
                     neither=int(not correct and not wrong), both_detected=int(correct and wrong))
        c.update(pair_success=int(c["correct"] == 2), reversal=int(c["opposite"] == 2))
        for key in ("total", x["kind"]):
            counts[key].update(c)
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name, fields in (("prior", ("output",)), ("scripts", ("dictionary", "bad", "index", "output")),
                         ("synth", ("source", "root")), ("verify", ("root",)), ("score", ("root", "predictions"))):
        command = commands.add_parser(name)
        for field in fields:
            command.add_argument(field, type=Path)
    args = parser.parse_args()
    if args.action == "prior":
        data = q.canonical(q.exclusions(Path("benchmarks/data"), before="contrasts"))
        if q.digest(data) != PRIOR:
            raise ValueError("unexpected pre-contrast index")
        with args.output.open("xb") as out:
            out.write(data)
    elif args.action == "scripts":
        scripts(args.dictionary, args.bad, args.index, args.output)
    elif args.action == "synth":
        synth(args.source, args.root)
    else:
        rows = verify(args.root)
        if args.action == "score":
            print(json.dumps(score(rows, read_jsonl(args.predictions)), sort_keys=True))
        else:
            print(dict(Counter(r["role"] for r in rows)))


if __name__ == "__main__":
    main()
