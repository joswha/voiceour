"""Listen where speech recognizers disagree with an answer key. Write back what you hear.

    python listen_sheet.py make seven/*.jsonl --key key.jsonl --audio recordings/ --out sheet.html
    python listen_sheet.py apply answers.json seven/*.jsonl --key key.jsonl > mended.jsonl
    python listen_sheet.py score answers.json seven/*.jsonl --key key.jsonl --judge model_*.jsonl

Use seven recognizers of different families, as panel_transcribe.py runs them. You hear a place if at
least two of them agree against the key there. If six agree, their words are taken unheard. That
saves half of the work, but on our test sets 2% to 21% of these words were not in a careful text. With
--accept 0 you hear them all. The number of these places is a sign of how many errors the key has:
careful texts had 0.5 to 1.4 in 100 words, flawed keys 2.5 or more.

The mended key misses what nearly all of them leave out, and it favors the seven. So you also check a
random fifth of the recordings completely. The sheet shows the text of the key there: check every
word. Score uses this fifth to correct the error rate of each recognizer. Read wer_pct plus or minus
margin_95, in percentage points, and behind_first with its own margin. The margins are about which
recordings were checked. They do not cover other recordings or your mistakes, and they are only
approximate. With fewer than 50 complete checks of short recordings they are too narrow, and a rate can
even come out below zero. With --new-recordings they are for other recordings of the same kind, see
answer_key.py.

If you have no key, use the file of one recognizer as the key. The mended key favors this recognizer
and its relatives. Compare them only by score, never by the mended key.

Keep listen_sheet.html and answer_key.py beside this file. Give one JSONL file per recognizer. Each
line is {"id":"clip1","text":"we met"}, as in answer_key.py. Use the same ids in the key. An id names
a recording, with or without its ending, or a path inside --audio. Use sound files your browser can
play, best of a minute or less: the page estimates where the marked words are. Open the sheet in a
browser and press Save to get answers.json. It does not tell which wording is the key's. Keep the sheet
and the recordings together if you move them.

All commands lowercase and remove punctuation by default. For English give every one of them
--normalizer with a checkout of github.com/huggingface/open_asr_leaderboard. It writes numbers in one
way. Without it you also hear places where one says 25 and another twenty-five. It applies to what you
type in the sheet too, but without the words around it. So type $2 and not 2 dollars if it is in use.
"""

import argparse
import hashlib
import json
import os
import random
import sys
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote

from answer_key import Change, Span, Texts, Words, corrected, distance, elected, load, normalizer, repair, votes


def regions(places: list[Change], length: int) -> list[tuple[Span, list[Change]]]:
    """Take both neighbors of a disputed gap, and join places that touch. The places come in key order."""
    result = []
    for place in places:
        lo, hi = place.span
        if lo == hi:
            lo, hi = max(0, lo - 1), min(length, hi + 1)
        if result and lo <= result[-1][0][1]:
            (start, end), inside = result[-1]
            result[-1] = (start, max(end, hi)), [*inside, place]
        else:
            result.append(((lo, hi), [place]))
    return result


def wording(key: Words, changes: dict[Span, Words], lo: int, hi: int) -> Words:
    """Include insertions in both border gaps, even if the whole key is empty."""
    words = []
    for i in range(lo, hi):
        words.extend(changes.get((i, i), ()))
        if (i, i + 1) in changes:
            words.extend(changes[i, i + 1])
        else:
            words.append(key[i])
    words.extend(changes.get((hi, hi), ()))
    return tuple(words)


def choices(original: Words, counts: Counter, rng: random.Random) -> list[str]:
    del counts[original]
    ranked = sorted(counts, key=lambda words: (-counts[words], words))
    shared = [words for words in ranked if counts[words] >= 2]
    # Start from dictionary order so the shuffle cannot give away the key or the votes.
    offered = sorted(" ".join(words) for words in [original, *(shared or ranked)[:5]])
    rng.shuffle(offered)
    return offered


def questions(key: Texts, raw: dict[str, str], readers: list[Texts], share: float, accept: float, complete: float,
              seed: int) -> tuple[list[dict], list[dict]]:
    """What a person has to hear, and what is taken from the recognizers unheard."""
    rng = random.Random(seed)
    whole = set(rng.sample(sorted(key), round(complete * len(key))))
    items, taken = [], []
    places = heard = 0
    for clip, ref in key.items():
        lines = [r[clip] for r in readers]
        said, counts = votes(ref, lines)
        marked = elected(counts, len(lines), share)
        places += len(marked)
        spans, shown = [], list(ref)
        for (lo, hi), inside in regions(marked, len(ref)):
            if accept and min(place.share for place in inside) >= accept:
                text = " ".join(wording(ref, {place.span: place.words for place in inside}, lo, hi))
                taken.append({"id": clip, "lo": lo, "hi": hi, "text": text})
                shown[lo:hi] = [text, *[""] * (hi - lo - 1)][: hi - lo]
            else:
                spans.append((lo, hi))
        if clip in whole:
            items.append({"id": clip, "complete": True, "regions": spans, "initial": raw[clip],
                          "start": 0, "end": 1})
            heard += len(ref)
            continue
        if not spans:
            continue
        starts = [0]
        for word in ref:
            starts.append(starts[-1] + len(word) + 1)
        length = starts[-1] - 1
        for i, (lo, hi) in enumerate(spans):
            # Never show another question's answer in the context.
            left = max(lo - 8, spans[i - 1][1] if i else 0)
            right = min(hi + 8, spans[i + 1][0] if i + 1 < len(spans) else len(ref))
            counts = Counter(wording(ref, said[line], lo, hi) for line in lines)
            before, after = (" ".join(filter(None, words)) for words in (shown[left:lo], shown[hi:right]))
            items.append({"id": clip, "lo": lo, "hi": hi, "before": before, "after": after,
                          "choices": choices(ref[lo:hi], counts, rng),
                          "start": starts[lo] / length if lo else 0,
                          "end": (starts[hi] - 1) / length if hi < len(ref) else 1})
            heard += hi - lo
    total = max(1, sum(map(len, key.values())))
    print(f"Recordings: {len(key)}. Changes proposed: {places}. "
          f"Places taken unheard: {len(taken)}, {100 * len(taken) / total:.1f} in 100 words. "
          f"Items to hear: {len(items)}, with {heard / total:.1%} of the words. "
          f"Complete checks: {len(whole)}.", file=sys.stderr)
    return items, taken


def composed(name: str) -> str:
    """File systems may keep an umlaut as a letter and a mark."""
    return unicodedata.normalize("NFC", name)


def add_audio(folder: Path, out: Path, items: list[dict]) -> list[Path]:
    names = {item["id"]: composed(Path(item["id"]).as_posix()) for item in items}
    matches = {name: [] for name in names.values()}
    if not matches:
        return []
    # Include the sound file endings used by panel_transcribe, but ignore sidecars such as clip.txt.
    kinds = set("aac aif aiff au avr caf flac htk iff m4a mat4 mat5 mp3 mp4 mpc2k mpeg nist oga ogg opus paf pvf "
                "raw rf64 sd2 sds svx voc w64 wav wavex webm wma wve xi".split())
    for path in folder.rglob("*"):
        rel = path.relative_to(folder)
        aliases = {path.name, rel.as_posix()}
        if path.suffix[1:].lower() in kinds:
            aliases.update((path.stem, rel.with_suffix("").as_posix()))
        for name in set(map(composed, aliases)):
            if name in matches and path.is_file():
                matches[name].append(path)
    missing = [clip for clip, name in names.items() if not matches[name]]
    multiple = [clip for clip, name in names.items() if len(matches[name]) > 1]
    if missing or multiple:
        problems = [f"{len(ids)} {kind}: {', '.join(map(repr, ids[:5]))}"
                    for ids, kind in [(missing, "missing"), (multiple, "with more than one file")] if ids]
        raise ValueError(f"Recordings in {folder}: " + "; ".join(problems))
    prints = {}
    for item in items:
        path = matches[names[item["id"]]][0]
        if path not in prints:
            with path.open("rb") as handle:
                prints[path] = hashlib.file_digest(handle, "sha256").hexdigest()[:16]
        item.update(audio=quote(Path(os.path.relpath(path, out.parent)).as_posix()), sound=prints[path])
    return list(prints)


def digest(key: Texts, readers: list[Texts], mode: str, items: list[dict], taken: list[dict]) -> str:
    said = sorted(json.dumps(reader, sort_keys=True) for reader in readers)  # in any order
    data = json.dumps([mode, key, said, items, taken], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def make(args: argparse.Namespace, key: Texts, readers: list[Texts], mode: str) -> None:
    template = Path(__file__).with_suffix(".html")
    with args.key.open(encoding="utf-8") as handle:
        rows = [json.loads(line) for line in handle if line.strip()]
    raw = {row.get("id", row.get("audio_filepath")): row["text"] for row in rows}
    items, taken = questions(key, raw, readers, args.share, args.accept, args.complete, args.seed)
    needed = [template, args.key, *args.files, *add_audio(args.audio, args.out, items)]
    if args.out.exists() and any(args.out.samefile(path) for path in needed):
        raise ValueError(f"{args.out}: this file is needed; choose another name for the sheet")
    sheet = {"digest": digest(key, readers, mode, items, taken), "items": items, "taken": taken}
    data = json.dumps(sheet, ensure_ascii=False, separators=(",", ":"))
    page = template.read_text(encoding="utf-8")
    args.out.write_text(page.replace("%%SHEET%%", data.replace("<", r"\u003c")), encoding="utf-8")


def answers(path: Path, key: Texts, readers: list[Texts], mode: str) -> tuple[list[dict], list[dict], list[dict]]:
    saved = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(saved, dict) or not isinstance(saved.get("items"), list):
        raise ValueError(f"{path}: expected an answers file saved from the listening sheet")
    items, taken = saved["items"], saved.get("taken")
    replies = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError(f"{path}: expected one entry per item")
        reply = {k: item.pop(k) for k in ("choice", "text", "unsure", "draft") if k in item}
        choice = reply.get("choice")
        valid = (reply.get("unsure") is True or isinstance(reply.get("text", reply.get("draft")), str)
                 or type(choice) is int and 0 <= choice < len(item.get("choices", ())))
        if reply and (len(reply) != 1 or not valid):
            raise ValueError(f"{path}: invalid answer at item {len(replies) + 1}")
        replies.append(reply)
    if saved.get("digest") != digest(key, readers, mode, items, taken):
        raise ValueError(f"{path}: answers belong to another key, set of recognizers or list of items, "
                         "or make had another --normalizer or --normalized")
    return items, replies, taken


class Mended(NamedTuple):
    key: Texts  # with everything the listener has written
    listed: Texts  # the completely checked recordings again, as they would be if only their places had been heard
    left: set[str]  # recordings that nobody was asked to check completely
    unsure: int
    unanswered: int


def mended(path: Path, key: Texts, readers: list[Texts], mode: str, normalize: Callable[[str], str]) -> Mended:
    items, replies, taken = answers(path, key, readers, mode)
    changes, unheard = defaultdict(list), defaultdict(list)
    for place in taken:
        unheard[place["id"]].append(Change((place["lo"], place["hi"]), tuple(place["text"].split()), 1))
    checked, listed = {}, {}
    left = key.keys() - {item["id"] for item in items if item.get("complete")}
    unsure = unanswered = 0
    for item, reply in zip(items, replies, strict=True):
        if reply.get("unsure") and not item.get("complete"):  # a random part must not lose its hard recordings
            unsure += 1
        elif not reply or "draft" in reply or "unsure" in reply:
            unanswered += 1
        else:
            # The wordings on offer are prepared already. Only typed words still need it.
            words = tuple((item["choices"][reply["choice"]] if "choice" in reply else normalize(reply["text"])).split())
            clip = item["id"]
            if item.get("complete"):
                checked[clip] = words
                said = votes(key[clip], [words])[0][words]
                heard = [Change((lo, hi), wording(key[clip], said, lo, hi), 1) for lo, hi in item["regions"]]
                listed[clip] = repair(key[clip], sorted(heard + unheard[clip]))
            else:
                changes[clip].append(Change((item["lo"], item["hi"]), words, 1))
    fixed = {clip: checked[clip] if clip in checked else repair(ref, sorted(changes[clip] + unheard[clip]))
             for clip, ref in key.items()}
    return Mended(fixed, listed, left, unsure, unanswered)


def level(sheet: Mended, readers: list[Texts]) -> float | None:
    """How much higher the error rates would be if the recordings left had been checked completely too."""
    fixed, listed = sheet.key, sheet.listed
    words, listed_words = (sum(len(texts[clip]) for clip in listed) for texts in (fixed, listed))
    if not words or not listed_words or not sheet.left:
        return None
    rates = [sum(distance(fixed[clip], reader[clip]) for clip in listed) / words
             - sum(distance(listed[clip], reader[clip]) for clip in listed) / listed_words for reader in readers]
    share = sum(len(fixed[clip]) for clip in sheet.left) / sum(map(len, fixed.values()))
    return 100 * sum(rates) / len(rates) * share


def apply(sheet: Mended, readers: list[Texts]) -> None:
    if sheet.unanswered:
        print("The key is not finished. Unanswered items keep their original words.", file=sys.stderr)
    elif (points := level(sheet, readers)) is not None:
        print(f"By this key the error rates are about {points:.2f} points too low on average (an estimate from "
              f"{len(sheet.listed)} completely checked recordings and these recognizers"
              f"{'; the unsure places are not in it' if sheet.unsure else ''}). "
              "Use score to compare recognizers.", file=sys.stderr)
    for clip, words in sheet.key.items():
        print(json.dumps({"id": clip, "text": " ".join(words)}, ensure_ascii=False))


def score(sheet: Mended, files: list[Path], judged: list[Texts], new: bool) -> dict:
    """Error rates by the mended key, corrected by what the complete checks show for each recognizer."""
    if sheet.unanswered:
        raise ValueError(f"{sheet.unanswered} questions have no answer yet")
    listed = {**sheet.key, **sheet.listed}
    cheap = [{clip: distance(ref, reader[clip]) for clip, ref in listed.items()} for reader in judged]
    checked = {clip: sheet.key[clip] for clip in sheet.listed}
    return corrected(files, judged, checked, cheap, {clip: len(ref) for clip, ref in listed.items()}, new=new)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("make", help="make a listening sheet")
    mend = commands.add_parser("apply", help="write the corrected key, one JSON line per recording")
    mend.add_argument("answers", type=Path, help="answers saved from the sheet")
    judge = commands.add_parser("score", help="error rates with margins, corrected by the complete checks")
    judge.add_argument("answers", type=Path, help="answers saved from the sheet")
    judge.add_argument("--judge", nargs="+", type=Path, metavar="FILE",
                       help="recognizers to compare (default: those that made the sheet)")
    judge.add_argument("--new-recordings", action="store_true",
                       help="margins for other recordings of the same kind, too; too narrow if a few speakers have "
                            "many recordings each")
    for command in (build, mend, judge):
        command.add_argument("files", nargs="+", type=Path, metavar="FILE", help="one JSONL file per recognizer")
        command.add_argument("--key", type=Path, required=True, help="JSONL answer key")
        group = command.add_mutually_exclusive_group()
        group.add_argument("--normalizer", type=Path, metavar="PATH", help="trusted leaderboard checkout or package")
        group.add_argument("--normalized", action="store_true", help="only split on whitespace")
    build.add_argument("--audio", type=Path, required=True, help="folder of recordings")
    build.add_argument("--out", type=Path, required=True, help="HTML page to write")
    build.add_argument("--share", type=float, default=0.28,
                       help="a place counts if this share agrees on one alternative (default 0.28, two of seven)")
    build.add_argument("--accept", type=float, default=0.85,
                       help="take their words unheard if this share agrees (default 0.85, six of seven; 0 for never)")
    build.add_argument("--complete", type=float, default=0.2, help="share to check in full (default 0.2; 0 for none)")
    build.add_argument("--seed", type=int, default=1, help="number for the draw and shuffle (default 1)")
    args = parser.parse_args(argv)
    if len({p.resolve() for p in args.files}) != len(args.files):
        parser.error("give each recognizer file only once")
    if args.command == "make":
        if not 0 < args.share <= 1:
            parser.error("--share must be greater than zero and at most one")
        if not 0 <= args.complete <= 1 or not 0 <= args.accept <= 1:
            parser.error("--complete and --accept must be between zero and one")
    normalize = normalizer(args.normalizer, args.normalized)
    mode = "normalized" if args.normalized else "leaderboard" if args.normalizer else "built-in"
    files = args.judge or args.files if args.command == "score" else []
    texts, key = load([*args.files, *files], args.key, normalize)
    readers, judged = texts[:len(args.files)], texts[len(args.files):]
    for path, reader in zip(args.files, readers, strict=True):
        if reader == key:
            print(f"The key is the transcript in {path.name}. The mended key favors this recognizer and its relatives. "
                  "Compare them only by score.", file=sys.stderr)
    if args.command == "make":
        make(args, key, readers, mode)
        return
    sheet = mended(args.answers, key, readers, mode, normalize)
    print(f"Unsure: {sheet.unsure}. Unanswered: {sheet.unanswered}.", file=sys.stderr)
    if args.command == "apply":
        apply(sheet, readers)
    else:
        json.dump(score(sheet, files, judged, args.new_recordings), sys.stdout, indent=2)
        print()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, ImportError) as error:
        sys.exit(str(error))
