"""Spelling control on a fixed mix of historical research terms and CSpell forms, never per-row hints.

Development screen: separate from H0's trained model. Before inspecting any Tech Sentences
outputs, require >=25% fewer first-use misses, no lost hit, no new confusable activation,
and no change at all on the 180 ordinary clips. Do not tune on this sample or VoiceCodeBench.
"""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

import requests
from analyze import STOCK, digest, incumbent, rendered, spots, targets
from native import COHORTS, DATA
from score import score_rows

REVISION = "04b42068da706e029e7bb20539ccceace7d5216a"
BASE = f"https://raw.githubusercontent.com/streetsidesoftware/cspell-dicts/{REVISION}/dictionaries/software-terms"
FILES = {
    "LICENSE": "6245ecd81789d113a600fa0e4f5f503e6d1b4f425860f6047dc945560dfcf13c",
    "coding-compound-terms.txt": "a3c2d70c9684592ce7fa45ffc838e0abc8be9bbe45d5a039c2c4cc9ef2f8602e",
    "coding-terms.txt": "559764adc73104e13b69f85cc59a3039ee5b9e5b712d31fd2840e86ba0990e8f",
    "computing-acronyms.txt": "d561a54ff81ebac98e2563f371ed6629768a57344e46907c18c8c06ce87d3d1e",
    "cybersecurity-terms.txt": "63aebc434bfb2cbe02db5fdbfda06a1cf2fafad48e597b2a449d1841df14ce9c",
    "network-os.txt": "75749b9e90aea3ffaaa51535ad4f3d9b96610f68577cc5ef612a388687ceb9c9",
    "network-protocols.txt": "b2b8f0f0cb21dce4b6c26ed8b044dc99b1ebae5e95e85bfff520265e8874f0eb",
    "posix-errno.txt": "939a13f53c1b407a81f41df6fb4e86ce7e7633f9b308f9eb5cf3589fe18f6c61",
    "posix-signals.txt": "32f76414f3c766d71cec398069db204d6e10038a369d00133d6119ec92c638f7",
    "software-services.txt": "4125c5bd54e9435111dcb3d9c4f00b2998f391ea6421aac057287e5d23c6ff1f",
    "software-terms-alternative.txt": "f14a117078732e10e278d139c7ab918b09c50caa349e87918e34cacf0e5ebb3a",
    "software-terms-legacy.txt": "ecae9afb634c0b1466fb01f1ec8025981c3c37c4e0eca9f1b434fc0a759846a0",
    "software-terms.txt": "0d3422b3b4a6ed3fc83cf38af67c665b97bb06f0db5db018f5478453cad12800",
    "software-tools.txt": "ca8c70256dc3774b954bd9e81209bb71e559d7fe814a1922fbd8d80178100231",
}
WORDS = Path("Sources/VoiceCore/Resources/ordinary-words.txt")
VOCAB = Path("bench/autoresearch/repair.vocabulary.json")
# Require a standalone alphanumeric token, not part of a path, dotted key, command or flag.
TOKEN = re.compile(r"(?<!\S)([A-Za-z][A-Za-z0-9]{2,})(?=[.,;:!?]?(?:\s|$))")


def surfaces(download: bool) -> dict[str, str]:
    root = DATA / "lexicon"
    root.mkdir(exist_ok=True, parents=True)
    terms = set(json.loads(VOCAB.read_bytes())["surfaces"])
    for name, pin in FILES.items():
        path = root / name
        if not path.exists():
            if not download:
                raise FileNotFoundError(f"missing {path}; use --download to acquire the public dictionary")
            remote = name if name == "LICENSE" else f"src/{name}"
            response = requests.get(f"{BASE}/{remote}", timeout=30)
            response.raise_for_status()
            if hashlib.sha256(response.content).hexdigest() != pin:
                raise ValueError(f"dictionary download mismatch: {name}")
            path.write_bytes(response.content)
        if digest(path) != pin:
            raise ValueError(f"dictionary file mismatch: {name}")
        if name != "LICENSE":
            terms.update(line.partition("#")[0].strip() for line in path.read_text().splitlines())
    grouped = defaultdict(set)
    for term in terms:
        if TOKEN.fullmatch(term):
            grouped[term.lower()].add(term)
    with WORDS.open() as f:
        for word in f:
            grouped.pop(word.strip(), None)
    # A mixed-case name or initialism is more specific than an initial capital.
    return {k: t for k, forms in grouped.items() if len(forms) == 1 for t in forms if any(c.isupper() for c in t[1:])}


def recase(text: str, table: dict[str, str]) -> str:
    return TOKEN.sub(lambda match: table.get(match[0].lower(), match[0]), text)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", type=Path)
    ap.add_argument("--download", action="store_true")
    args = ap.parse_args()
    run = args.run
    table = surfaces(args.download)
    vocabulary = set(table.values())
    result = {
        "cspell_revision": REVISION,
        "candidate_spellings": len(table),
        "ordinary_sha256": digest(WORDS),
        "vocabulary_sha256": digest(VOCAB),
        "map_sha256": hashlib.sha256(json.dumps(table, sort_keys=True).encode()).hexdigest(),
        "inputs": {name: digest(run / name) for name in (
            "dev.factory.jsonl", "controls.factory.jsonl", "general.stock.jsonl",
        )},
    }
    for name in ("dev", "controls"):
        path = COHORTS[name]
        rows, stock, _ = incumbent(path, run / f"{name}.factory.jsonl", "final_text")
        changed = [recase(text, table) for text in stock]
        before, after = targets(rows, stock), targets(rows, changed)
        disallowed = targets(rows, changed, "forbidden_terms") - targets(rows, stock, "forbidden_terms")
        labelled = {t for r in rows for t in r["target_terms"]}
        result[name] = {
            "target_spellings_in_map": len(labelled & vocabulary),
            "targets_containing_map_word": sum(any(w in vocabulary for w in term.split()) for term in labelled),
            "forbidden_spellings_in_map": len({t for r in rows for t in r["forbidden_terms"]} & vocabulary),
            "stock_misses": sum(len(row["target_terms"]) for row in rows) - len(before),
            "fixed": len(after - before),
            "lost": len(before - after),
            "new_forbidden": len(disallowed),
            "edited_rows": sum(a != b for a, b in zip(stock, changed, strict=True)),
            "with_dictionary": score_rows(rows, changed)["totals"],
        }
    meta, decoded = spots(run, "general.stock", "general", STOCK["model_sha256"])
    point = meta["grid"].index([6, 1.5, 1])
    general = [rendered(row, point) for row in decoded]
    result["general_edits"] = sum(recase(text, table) != text for text in general)
    dev = result["dev"]
    result["advance"] = bool(
        dev["stock_misses"]
        and dev["fixed"] * 4 >= dev["stock_misses"]
        and not result["general_edits"]
        and not any(result[k]["lost"] or result[k]["new_forbidden"] for k in ("dev", "controls"))
    )
    with (run / "lexicon.json").open("x") as f:
        json.dump(result, f, indent=2)
    print(json.dumps({key: result[key] for key in ("candidate_spellings", "general_edits", "advance")}))


if __name__ == "__main__":
    main()
