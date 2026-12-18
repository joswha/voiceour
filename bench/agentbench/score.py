"""Score exact first-use technical terms and U-WER in one voiceour-bench pipeline run.

    uv --no-config run --project bench python bench/agentbench/score.py MANIFEST RESULTS [--field F] [--output JSON]

F is `raw_transcript` (default) or `final_text` (first use only with the frozen factory vocabulary). One opportunity
is one distinct labelled target of a row (research/prereg/agentbench-h0.md). A hit is the exact, case-sensitive
surface as a whole token (`term_matches`); nothing is normalized first, and an empty transcript misses every
target. Each miss gets one surface diagnostic, never an acoustic one (`target_decision`): `case_only`,
`joined_split` (the prereg's composition errors) or `other`. Forbidden terms use the same match and count apart
on negative-only rows and on positive rows. Rows without term lists, such as ordinary or noise rows, enter only
U-WER: the bench's pooled Whisper-normalized WER, also per split and as a macro over splits.

`read_pipeline` refuses a run that is not this manifest's pipeline run: a bench_meta mode other than `pipeline`;
unequal manifest or audio-manifest pins; missing, extra or duplicate ids; a non-null or absent error; and, when
scoring `raw_transcript`, any vocabulary hint (`vocabulary_sha256` or `glossary_sha256`). A `final_text` score
discloses both. `score_rows` is the pure scorer over manifest rows and hypotheses in manifest order. Output and
summary hold counts, ids and labelled terms, never audio or transcripts.
"""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from voiceour_bench.metrics import uwer
from voiceour_bench.normalizer import english_normalize
from voiceour_bench.paired_gate import _audio_manifest_sha256

SCHEMA = "agentbench-score-v1"
REPO_ROOT = Path(__file__).resolve().parents[2]
FIELDS = ("raw_transcript", "final_text")
HINT_KEYS = ("vocabulary_sha256", "glossary_sha256")
MISS_KINDS = ("case_only", "joined_split", "other")

# A token ends at whitespace, at an en or em dash (prose punctuation, never code) or at the text's ends. Between
# a whole-token match and those ends, only opening punctuation may stand before it, and an optional possessive 's
# then closing punctuation after it. Any other neighbour continues the token: "C" is not in "C++", ".env" not in
# ".env.local", "--force" not in "--force-with-lease", "8080" not in "localhost:8080".
_BREAKS = "\u2013\u2014"
_OPENERS = "([{\"'“‘«‹`¿¡"
_CLOSING = re.compile("(?:['’][sS])?[" + re.escape(")]}\"'”’»›`.,;:!?…") + "]*")
# Besides whitespace and the dashes, separators whose insertion, removal or change is a joined/split miss.
_JOINERS = "-_\u2010\u2011"
_SEPARATORS = _JOINERS + _BREAKS
_GAP = "[\\s" + re.escape(_SEPARATORS) + "]*"


class Refused(ValueError):
    """Inputs that cannot support a score. Messages name ids, counts and labelled terms, never transcripts."""


def _is_break(char: str) -> bool:
    return char.isspace() or char in _BREAKS


def _bounded(text: str, start: int, end: int, glued: bool) -> bool:
    """Whether text[start:end] is a whole token; when `glued`, also one a separator joins to a neighbour."""
    left = start
    while left and not _is_break(text[left - 1]):
        left -= 1
    right = end
    while right < len(text) and not _is_break(text[right]):
        right += 1
    before, after = text[left:start], text[end:right]
    left_ok = all(char in _OPENERS for char in before) or (glued and before[-1] in _JOINERS)
    return left_ok and (_CLOSING.fullmatch(after) is not None or (glued and after[0] in _JOINERS))


def _found(text: str, pattern: str, flags: int = 0, glued: bool = False) -> bool:
    spans = re.finditer(f"(?=({pattern}))", text, flags)
    return any(_bounded(text, match.start(1), match.end(1), glued) for match in spans)


def _composition(term: str) -> str:
    """The term's characters in order with any separator run between them. Leading and trailing separators, as
    in `--force` or `__init__`, stay literal, so "force" never composes "--force"."""
    core = term.strip(_SEPARATORS)
    if not core:
        return re.escape(term)
    lead = term[: len(term) - len(term.lstrip(_SEPARATORS))]
    trail = term[len(term.rstrip(_SEPARATORS)) :]
    pieces = [re.escape(char) for char in core if not char.isspace() and char not in _SEPARATORS]
    return _GAP.join(piece for piece in (re.escape(lead), *pieces, re.escape(trail)) if piece)


def term_matches(text: str, term: str) -> bool:
    """Whether non-empty `term` occurs in `text` exactly (case-sensitive, unnormalized) as a whole token.

    Between the match and the nearest whitespace, en or em dash or text end, only ( [ { ` and quotes may stand
    before it, and only an optional possessive 's followed by ) ] } ` quotes . , ; : ! ? … after it.
    """
    if not term:
        raise ValueError("empty term")
    return _found(text, re.escape(term))


def target_decision(text: str, term: str) -> str:
    """`hit` when `term_matches`, else the miss's surface diagnostic.

    `case_only`: the same whole token in another case. `joined_split`: the term's characters in order, in any
    case, with separators (whitespace, hyphens, underscores, dashes) added, removed or changed inside it or joining
    it to a neighbour, as "Git Hub", "pullrequest" or "Redis-backed". `other`: anything else, including no text.
    """
    if term_matches(text, term):
        return "hit"
    if _found(text, re.escape(term), re.IGNORECASE):
        return "case_only"
    if _found(text, _composition(term), re.IGNORECASE, glued=True):
        return "joined_split"
    return "other"


def _terms(row: dict[str, Any], key: str) -> Any:
    return row.get(key, [])


def _is_term(value: Any) -> bool:
    return isinstance(value, str) and bool(value) and value == value.strip()


def _row_problem(row: dict[str, Any]) -> str | None:
    path, digest, size = row.get("audio_path"), row.get("audio_sha256"), row.get("audio_bytes")
    if not isinstance(path, str) or not path or Path(path).is_absolute():
        return "audio_path must be a repo-relative path"
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        return "audio_sha256 must be 64 lowercase hex digits"
    if not isinstance(size, int) or isinstance(size, bool) or size < 0:
        return "audio_bytes must be a non-negative integer"
    if not isinstance(row.get("reference"), str):
        return "reference must be a string"
    if not isinstance(row.get("split"), str) or not row["split"]:
        return "split must be a non-empty string"
    if "speaker_id" in row and (not isinstance(row["speaker_id"], str) or not row["speaker_id"]):
        return "speaker_id, when present, must be a non-empty string"
    targets, forbidden = _terms(row, "target_terms"), _terms(row, "forbidden_terms")
    for key, terms in (("target_terms", targets), ("forbidden_terms", forbidden)):
        if not isinstance(terms, list) or not all(map(_is_term, terms)):
            return f"{key} must be a list of non-blank strings without edge whitespace"
        if len(set(terms)) != len(terms):
            return f"{key} repeats a term"
    if set(targets) & set(forbidden):
        return "a term is both a target and forbidden"
    for term in targets:
        if not term_matches(row["reference"], term):
            return f"target {term!r} is not a whole token of the reference"
    for term in forbidden:
        if term_matches(row["reference"], term):
            return f"forbidden {term!r} is a whole token of the reference"
    return None


def validate_manifest(rows: Sequence[dict[str, Any]]) -> None:
    """Refuse rows outside the shared manifest interface. A row without term lists, such as an ordinary or noise
    row, is unlabelled; labels that are present must be well formed."""
    if not rows:
        raise Refused("manifest has no rows")
    seen: set[str] = set()
    for index, row in enumerate(rows):
        row_id = row.get("id")
        if not isinstance(row_id, str) or not row_id:
            raise Refused(f"manifest row {index} has no string id")
        if row_id in seen:
            raise Refused(f"manifest repeats id {row_id}")
        seen.add(row_id)
        if problem := _row_problem(row):
            raise Refused(f"manifest row {row_id}: {problem}")


def _decide(row: dict[str, Any], text: str) -> dict[str, Any]:
    targets = {term: target_decision(text, term) for term in _terms(row, "target_terms")}
    forbidden = _terms(row, "forbidden_terms")
    return {
        "id": row["id"],
        "targets": targets,
        "forbidden": {term: "hit" if term_matches(text, term) else "clear" for term in forbidden},
        "all_targets_correct": all(decision == "hit" for decision in targets.values()) if targets else None,
    }


def _forbidden(records: Sequence[dict[str, Any]]) -> dict[str, int]:
    hits = [list(record["forbidden"].values()).count("hit") for record in records]
    return {
        "opportunities": sum(len(record["forbidden"]) for record in records),
        "hits": sum(hits),
        "rows_with_hit": sum(1 for count in hits if count),
    }


def _wer(references: Sequence[str], hypotheses: Sequence[str]) -> dict[str, Any]:
    words = sum(len(english_normalize(reference).split()) for reference in references)
    empty = [text for reference, text in zip(references, hypotheses, strict=True) if not reference.strip()]
    return {
        "uwer": uwer(references, hypotheses) if words else None,
        "reference_words": words,
        "empty_reference_rows": len(empty),
        "empty_reference_nonblank_outputs": sum(1 for text in empty if text.strip()),
    }


def _block(
    rows: Sequence[dict[str, Any]], hypotheses: Sequence[str], decisions: Sequence[dict[str, Any]]
) -> dict[str, Any]:
    targets = [decision for record in decisions for decision in record["targets"].values()]
    positive = [record for record in decisions if record["targets"]]
    negative = [record for record in decisions if record["forbidden"] and not record["targets"]]
    misses = len(targets) - targets.count("hit")
    return {
        "rows": len(decisions),
        "positive_rows": len(positive),
        "negative_only_rows": len(negative),
        "unlabelled_rows": len(decisions) - len(positive) - len(negative),
        "targets": {
            "opportunities": len(targets),
            "hits": len(targets) - misses,
            "misses": misses,
            "miss_rate": misses / len(targets) if targets else None,
            "misses_by_kind": {kind: targets.count(kind) for kind in MISS_KINDS},
        },
        "all_targets_correct_rows": sum(record["all_targets_correct"] for record in positive),
        "forbidden": {"negative_only": _forbidden(negative), "positive": _forbidden(positive)},
        "wer": _wer([row["reference"] for row in rows], hypotheses),
    }


def score_rows(rows: Sequence[dict[str, Any]], hypotheses: Sequence[str]) -> dict[str, Any]:
    """Score one hypothesis per manifest row, in manifest order: totals, each split and labelled rows' decisions.

    A count without evidence is 0 and a rate without evidence is None.
    """
    validate_manifest(rows)
    if len(hypotheses) != len(rows) or not all(isinstance(text, str) for text in hypotheses):
        raise Refused("hypotheses must be one string per manifest row, in manifest order")
    decisions = [_decide(row, text) for row, text in zip(rows, hypotheses, strict=True)]
    splits: dict[str, list[int]] = {}
    for index, row in enumerate(rows):
        splits.setdefault(row["split"], []).append(index)
    by_split = {
        split: _block([rows[i] for i in members], [hypotheses[i] for i in members], [decisions[i] for i in members])
        for split, members in sorted(splits.items())
    }
    totals = _block(rows, hypotheses, decisions)
    measured = [block["wer"]["uwer"] for block in by_split.values() if block["wer"]["uwer"] is not None]
    totals["wer"]["uwer_split_macro"] = sum(measured) / len(measured) if measured else None
    labelled = [record for record in decisions if record["targets"] or record["forbidden"]]
    return {"totals": totals, "by_split": by_split, "rows": labelled}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            record = None
        if not isinstance(record, dict):
            raise Refused(f"{path.name}:{number} is not a JSON object")
        records.append(record)
    return records


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_pipeline(
    manifest: Path, results: Path, field: str = "raw_transcript"
) -> tuple[list[dict[str, Any]], list[str], dict[str, Any]]:
    """The manifest's rows, each row's `field` in manifest order and the bench_meta of a pipeline run of it."""
    if field not in FIELDS:
        raise ValueError(f"field must be one of {', '.join(FIELDS)}")
    rows = _read_jsonl(manifest)
    validate_manifest(rows)
    records = _read_jsonl(results)
    if not records or records[0].get("type") != "bench_meta" or any(r.get("type") != "row" for r in records[1:]):
        raise Refused("results must be one bench_meta record followed only by rows")
    meta, outputs = records[0], records[1:]
    if meta.get("mode") != "pipeline":
        raise Refused("bench_meta mode must be pipeline")
    pins = {
        "manifest_sha256": _sha256(manifest),
        "audio_manifest_sha256": _audio_manifest_sha256(rows, str(manifest)),
    }
    for key, digest in pins.items():
        if not isinstance(meta.get(key), str) or meta[key].lower() != digest:
            raise Refused(f"bench_meta {key} does not pin this manifest")
    if field == "raw_transcript" and (hints := [key for key in HINT_KEYS if meta.get(key) is not None]):
        raise Refused(f"raw_transcript scores refuse vocabulary hints: {', '.join(hints)}")
    ids = [output.get("id") for output in outputs]
    if not all(isinstance(row_id, str) and row_id for row_id in ids):
        raise Refused("every result row needs a string id")
    counts, expected = Counter(ids), {row["id"] for row in rows}
    failed = [output["id"] for output in outputs if output.get("error", "") is not None]
    for message, found in (
        ("results repeat {} ids", sorted(row_id for row_id, count in counts.items() if count > 1)),
        ("results miss {} manifest ids", sorted(expected - counts.keys())),
        ("results hold {} ids outside the manifest", sorted(counts.keys() - expected)),
        ("{} result rows carry a non-null or absent error", failed),
    ):
        if found:
            raise Refused(f"{message.format(len(found))}, e.g. {', '.join(found[:5])}")
    by_id = {output["id"]: output for output in outputs}
    hypotheses = [by_id[row["id"]].get(field) for row in rows]
    if not all(isinstance(text, str) for text in hypotheses):
        raise Refused(f"every result row needs a string {field}")
    return rows, hypotheses, meta


def endpoint(field: str, meta: dict[str, Any]) -> str:
    if field == "raw_transcript":
        return "raw"
    if not any(meta.get(k) is not None for k in HINT_KEYS):
        return "no_vocabulary"
    factory = _sha256(Path(__file__).with_name("factory.json"))
    if meta.get("vocabulary_sha256") == factory and meta.get("glossary_sha256") is None:
        return "first_use"
    return "other_vocabulary"


def _display(path: Path) -> str:
    # Committed evidence must not name the machine; a path outside the checkout stays absolute rather than lie.
    resolved = path.resolve()
    return str(resolved.relative_to(REPO_ROOT)) if resolved.is_relative_to(REPO_ROOT) else str(resolved)


def _fixed(value: float | None) -> str:
    return "none" if value is None else f"{value:.6f}"


def _counts(block: dict[str, Any]) -> str:
    targets, kinds = block["targets"], block["targets"]["misses_by_kind"]
    negative, positive, wer = block["forbidden"]["negative_only"], block["forbidden"]["positive"], block["wer"]
    return (
        f"rows={block['rows']} misses={targets['misses']}/{targets['opportunities']} "
        f"case_only={kinds['case_only']} joined_split={kinds['joined_split']} other={kinds['other']} "
        f"all_targets_correct={block['all_targets_correct_rows']}/{block['positive_rows']} "
        f"forbidden_negative_only={negative['hits']}/{negative['opportunities']} "
        f"forbidden_positive={positive['hits']}/{positive['opportunities']} "
        f"uwer={_fixed(wer['uwer'])} reference_words={wer['reference_words']} "
        f"empty_reference_outputs={wer['empty_reference_nonblank_outputs']}/{wer['empty_reference_rows']}"
    )


def summary_lines(report: dict[str, Any]) -> list[str]:
    """Counts for the totals and, when there are several splits, each split; no audio, transcript or term."""
    run, splits = report["run"], report["by_split"]
    hints = " ".join(f"{key}={report[key] or 'none'}" for key in HINT_KEYS)
    lines = [
        f"field={report['field']} endpoint={report['endpoint']} {hints} backend={run.get('backend')} "
        f"model={run.get('model_id')}@{run.get('model_revision')} file={run.get('model_file')}",
        f"all: {_counts(report['totals'])}",
    ]
    if len(splits) > 1:
        lines += [f"split {name}: {_counts(block)}" for name, block in splits.items()]
        lines.append(f"uwer_split_macro={_fixed(report['totals']['wer']['uwer_split_macro'])}")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("manifest", type=Path, help="AgentBench manifest JSONL the run transcribed")
    parser.add_argument("results", type=Path, help="voiceour-bench pipeline results JSONL")
    parser.add_argument("--field", choices=FIELDS, default=FIELDS[0], help="hypothesis field (default: %(default)s)")
    parser.add_argument("--output", type=Path, help="write the score JSON here")
    args = parser.parse_args(argv)
    try:
        rows, hypotheses, meta = read_pipeline(args.manifest, args.results, args.field)
        scores = score_rows(rows, hypotheses)
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    report = {
        "schema": SCHEMA,
        "field": args.field,
        "endpoint": endpoint(args.field, meta),
        **{key: meta.get(key) for key in HINT_KEYS},
        "inputs": {
            "manifest": _display(args.manifest),
            "manifest_sha256": meta["manifest_sha256"].lower(),
            "audio_manifest_sha256": meta["audio_manifest_sha256"].lower(),
            "results": _display(args.results),
            "results_sha256": _sha256(args.results),
        },
        "run": {key: value for key, value in meta.items() if key != "type"},
        **scores,
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\n".join(summary_lines(report)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
