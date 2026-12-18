"""Compare only published VoiceCodeBench summaries under Granite's verifier. Never run or call a judge.

The public results bucket is mutable. Copy only the 65 pinned aggregate files into a local cache; refuse any
replacement, mixed dataset, partial result or inconsistent accounting. A bucket folder is a run, not a model id.
"""

import argparse
import hashlib
import json
from pathlib import Path

BUCKET = "hf-audio/asr_leaderboard_h200"
SUFFIX = "_DATASET_besimple-ai-voice-code-bench_default_test.summary.json"
DATASET = "besimple-ai/voice-code-bench"
REVISION = "bef2824f83ef1c796f3e79731a3b0741708730df"
GRANITE = "ibm-granite-granite-speech-5.0-470m-turboctc"
SNAPSHOT = Path("benchmarks/results/20261218-agentbench-external.json")
PIN = "f38f6793bc78317fc6ea011850439dba0c7cee8f00f88e09ca89b46c3f73515b"
TYPES = ("acronym_or_initialism", "cli_flag", "code_symbol", "command", "domain_term", "file_path", "version")


def verify(pins):
    if hashlib.sha256(json.dumps(pins, sort_keys=True).encode()).hexdigest() != PIN:
        raise ValueError("different VoiceCodeBench results snapshot")


def download(folder):
    from huggingface_hub import HfApi

    pins = json.loads(SNAPSHOT.read_bytes())["summary_sha256"]
    verify(pins)
    files = [(f"{name}/MODEL_{name}{SUFFIX}", folder / f"{name}.json") for name in pins]
    folder.mkdir(parents=True, exist_ok=True)
    HfApi(token=False).download_bucket_files(BUCKET, files, token=False, raise_on_missing_files=True)


def summarize(folder):
    files = {path.stem: path.read_bytes() for path in sorted(folder.glob("*.json"))}
    pins = {k: hashlib.sha256(data).hexdigest() for k, data in files.items()}
    verify(pins)
    summaries = {name: json.loads(data) for name, data in files.items()}
    judge = summaries[GRANITE]["ctem"]["judge"]
    rows, excluded = {}, {}
    for name, entry in summaries.items():
        ctem, groups = entry["ctem"], entry["by_entity_type"]
        if (entry["dataset"] != DATASET or entry["dataset_revision"] != REVISION or not entry["complete_test_split"]
                or ctem["recordings"] != 300 or ctem["total_entities"] != 1482
                or sum(group["total"] for group in groups.values()) != 1482
                or sum(group["correct"] for group in groups.values()) != ctem["correct_entities"]):
            raise ValueError(f"{name}: incompatible data or entity accounting")
        if ctem["judge"] != judge:
            excluded[name] = ctem["judge"]["config_digest"]
            continue
        rows[name] = {
            "model_id": entry["model_id"], "correct": ctem["correct_entities"],
            "complete_tasks": round(ctem["task_success_percent"] * 3),
            "correct_by_type": [groups[k]["correct"] for k in TYPES],
        }
        if any(groups[k]["total"] != summaries[GRANITE]["by_entity_type"][k]["total"] for k in TYPES):
            raise ValueError(f"{name}: different category denominators")
    return {
        "scope": "Published summary statistics only. Neither local runs nor exact-spelling counts.",
        "bucket": BUCKET, "filename": "{run}/MODEL_{run}" + SUFFIX,
        "dataset": DATASET, "dataset_revision": REVISION, "recordings": 300, "entities": 1482, "judge": judge,
        "entity_types": list(TYPES), "type_totals": [summaries[GRANITE]["by_entity_type"][k]["total"] for k in TYPES],
        "matched": dict(sorted(rows.items(), key=lambda pair: -pair[1]["correct"])),
        "excluded_other_judge_config": excluded, "summary_sha256": pins,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("benchmarks/data/agentbench/board"))
    parser.add_argument("--download", action="store_true", help="fetch only the recorded model summaries")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.download:
        download(args.cache)
    result = summarize(args.cache)
    with args.output.open("x") as handle:
        json.dump(result, handle, indent=2)
        handle.write("\n")
    print(len(result["matched"]), "matched reported runs")
