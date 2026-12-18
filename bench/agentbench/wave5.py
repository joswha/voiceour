"""W5 record: the incumbent, the frozen renderer on its raw text, and the script ceiling, on both parts.

Reads completed native outputs. Writes counts only. Refuses a renderer other than the one frozen before
`sealed` was opened.
"""

import argparse
import json
import time
from pathlib import Path

import jiwer
import render
import vcb
import vcb_score
from analyze import STOCK, digest, identity
from score import term_matches
from wave1 import write

from voiceour_bench.normalizer import english_normalize
from voiceour_bench.report import read_jsonl

RENDERER = "9b8fa0d1317481860390231bfe53148365bd7d6f8a85ef57b314f0a3799a9bc6"
CONTROLS = ("controls.jsonl", "contrasts.jsonl")


def errors(reference: str, text: str) -> int:
    """Word errors after the bench's Whisper normalization, the measure W5 preregistered for delivered text."""
    out = jiwer.process_words([english_normalize(reference) or "-"], [english_normalize(text) or "-"])
    return out.substitutions + out.deletions + out.insertions


def arm(rows: list[dict], texts: list[str], base: list[str]) -> dict:
    report = vcb_score.score_rows(rows, texts)
    pairs = [(text, old, e["canonical"]) for row, text, old in zip(rows, texts, base, strict=True)
             for e in row["entities"]]
    return {
        **report["overall"], "by_entity_type": report["by_entity_type"],
        "bench_word_errors_vs_canonical": sum(errors(r["reference"], t) for r, t in zip(rows, texts, strict=True)),
        "bench_reference_words": sum(len(english_normalize(r["reference"]).split()) for r in rows),
        "exact_lost_against_input": sum(term_matches(old, c) and not term_matches(text, c) for text, old, c in pairs),
    }


def part(rows: list[dict], raw: list[str], factory: list[str]) -> dict:
    script = [r["acoustic"] for r in rows]
    return {
        "B": arm(rows, raw, raw), "B_factory": arm(rows, factory, raw),
        "R": arm(rows, [render.render(t) for t in raw], raw),
        "script": arm(rows, script, script), "ceiling": arm(rows, [render.render(t) for t in script], script),
    }


def safety(general: Path, nonspeech: Path, screen: Path) -> dict:
    references = {r["id"]: r["reference"] for r in read_jsonl(screen)}
    counts = {"rows": 0, "changed": 0, "raised": 0, "lowered": 0, "word_errors_added": 0}
    for row in read_jsonl(general)[1:]:
        before = row["raw_transcript"]
        after = render.render(before)
        delta = errors(references[row["id"]], after) - errors(references[row["id"]], before)
        counts["rows"] += 1
        counts["changed"] += after != before
        counts["raised"] += delta > 0
        counts["lowered"] += delta < 0
        counts["word_errors_added"] += delta
    silent = [row["raw_transcript"] for row in read_jsonl(nonspeech)[1:]]
    result = {
        "general": counts,
        "nonspeech": {"rows": len(silent), "blank_before": sum(not t.strip() for t in silent),
                      "blank_after": sum(not render.render(t).strip() for t in silent)},
        "controls": {},
    }
    for name in CONTROLS:
        hits = forbidden = 0
        for pair in read_jsonl(Path(__file__).with_name(name)):
            ordinary = render.render(pair["confusable"]["reference"])
            forbidden += len(pair["confusable"]["forbidden_terms"])
            hits += sum(term_matches(ordinary, bad) for bad in pair["confusable"]["forbidden_terms"])
        result["controls"][name] = {"forbidden_forms": forbidden, "forbidden_hits": hits}
    return result


def timing(run: Path, general: Path) -> dict:
    """Time one `render` on 10-40 word dictations once per run folder; later records replay the stored value."""
    path = run / "render.timing.json"
    if not path.exists():
        laps = []
        for row in read_jsonl(general)[1:]:
            words = row["raw_transcript"].split()
            for start in range(0, len(words), 40):
                if len(words) - start >= 10:
                    laps.append(min(_lap(" ".join(words[start:start + 40])) for _ in range(5)))
        write(path, {"dictations": len(laps), "p95_ms": sorted(laps)[int(0.95 * (len(laps) - 1))]})
    return json.loads(path.read_bytes())


def _lap(text: str) -> float:
    start = time.perf_counter()
    render.render(text)
    return (time.perf_counter() - start) * 1000


def decide(sealed: dict, checks: dict) -> dict:
    b, r, ceiling = sealed["B"], sealed["R"], sealed["ceiling"]
    words = "bench_word_errors_vs_canonical"
    n = b["entities"]
    gates = {
        "word_errors_removed_25_percent": 4 * r[words] <= 3 * b[words],
        "exact_unrecovered_removed_25_percent": 4 * (n - r["exact"]) <= 3 * (n - b["exact"]),
        "entities_lost_at_most_1_percent": 100 * r["exact_lost_against_input"] <= n,
        "nonspeech_stays_blank": checks["nonspeech"]["blank_after"] >= checks["nonspeech"]["blank_before"],
        "no_general_row_raised": checks["general"]["raised"] == 0,
        "no_forbidden_hit": not any(c["forbidden_hits"] for c in checks["controls"].values()),
        "p95_at_most_1_ms": checks["render_timing"]["p95_ms"] <= 1.0,
    }
    limit = (20 * ceiling[words] <= ceiling["bench_reference_words"]
             and 10 * (n - ceiling["exact"]) <= n)
    return {
        "gates": gates, "renderer_merits_product_design": all(gates.values()),
        "script_ceiling_passes": limit, "limit": "verbatim recognition" if limit else "rendering rules",
        "calibrated_unrecovered_removed_25_percent": 4 * (n - r["recovered"]) <= 3 * (n - b["recovered"]),
    }


def record(run: Path, general: Path, nonspeech: Path, screen: Path) -> dict:
    if digest(Path(render.__file__)) != RENDERER:
        raise ValueError("not the renderer frozen before the sealed part was opened")
    parts, rows, raw, factory = {}, [], [], []
    for name in ("dev", "sealed"):
        cohort = read_jsonl(vcb.ROOT / f"{name}.jsonl")
        texts = [vcb_score.read_hypotheses(run / f"{name}.{kind}.jsonl", field, cohort)
                 for kind, field in (("raw", "raw_transcript"), ("factory", "final_text"))]
        parts[name] = part(cohort, *texts)
        rows += cohort
        raw += texts[0]
        factory += texts[1]
    parts["all"] = part(rows, raw, factory)
    checks = {**safety(general, nonspeech, screen), "render_timing": timing(run, general)}
    return {
        "protocol": "research/prereg/agentbench-w5.md", "shipping_model_changed": False,
        "reference_correction": "The leaderboard's WER reference is the acoustic script; see agentbench-w6.md.",
        "model_sha256": STOCK["model_sha256"], "renderer_sha256": RENDERER,
        "scorer_sha256": digest(Path(vcb_score.__file__)),
        "inputs": {name: identity(vcb.ROOT / f"{name}.jsonl") for name in ("dev", "sealed")},
        "outputs": {p.name: digest(p) for p in sorted(run.glob("*.jsonl"))},
        "parts": parts, "safety": checks, "decision": decide(parts["sealed"], checks),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="folder with {dev,sealed}.{raw,factory}.jsonl native outputs")
    parser.add_argument("--general", type=Path, required=True, help="the incumbent's raw general transcripts")
    parser.add_argument("--nonspeech", type=Path, required=True, help="the incumbent's non-speech transcripts")
    parser.add_argument("--screen", type=Path, required=True, help="the general reference manifest")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    write(args.output, record(args.run, args.general, args.nonspeech, args.screen))
