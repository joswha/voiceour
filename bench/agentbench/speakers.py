#!/usr/bin/env python3
"""Build a multi-speaker diagnostic of exact acronym and internal-capital terms from Common Voice English test.

    uv --no-config run --project bench python bench/agentbench/speakers.py [--download]

Run from the repository root. The source is the Common Voice 9.0 English test split, volunteers reading validated
prompts (CC0-1.0), in the three shards of hf-audio/open-asr-leaderboard at the revision regression.py pins: `text` is
the prompt with its original capitalisation and `id` the contributor's hashed client id. `--download` fetches the
shards (720 MB). The script writes PCM16 mono 16 kHz WAVs, eval.jsonl and provenance.json under
benchmarks/data/agentbench/w1/speakers/. It reads no recognition output and runs no recognizer.

Selection reads the prompt alone. A target is a whole alphabetic token (score.term_matches) of one of two shapes:
`acronym`, all capitals and no dictionary word in lower case, so that capitals for emphasis do not count; or
`intercap`, a capital after a lowercase letter, except a surname behind a particle (Mc-, De-, La- and the like), a
personal name rather than a coined term. A prompt entirely in capitals carries no case evidence. Every row with a
target is taken unless its speaker is in the December screen, which holds H0's Common Voice regression rows; the
local H0 manifests supply the overlap audit.

A shape is not jargon, so the split says what a row tests. The classes annotate the selected prompts' targets, were
assigned before any recognition, and are pinned as digests so that this file names no label. `technical`: protocols,
interfaces, languages, and developer or research tools. `tech-product`: commercial software, hardware and internet
platforms. `general`: every other initialism or name, such as organisations, media, brands and scientific notation.
A row takes the least technical class among its targets. Limits: read prompts, not dictation; no digits in Common
Voice prompts; no reach to names written with one capital; and the prompt's spelling is scored even where a vendor
spells the name otherwise. A different selection or audio fails against the pinned digest and writes no manifest.
"""

import argparse
import hashlib
import io
import json
import re
import shutil
import urllib.request
from collections import Counter
from collections.abc import Iterable, Iterator
from pathlib import Path

import pyarrow.parquet as pq
import regression
import score
import soundfile as sf
import tech

from voiceour_bench.datasets_prep import _audio_identity
from voiceour_bench.report import read_jsonl

DATA = Path("benchmarks/data/agentbench")
ROOT = DATA / "w1" / "speakers"
SOURCE_URL = f"https://huggingface.co/datasets/{regression.REPO}/resolve/{regression.REVISION}/"
SHARDS = {  # the whole Common Voice test split at that revision, by LFS SHA-256
    "common_voice/test-00000-of-00003.parquet": "879d61ec32bceeacadf216cad9f605ca50458523489d11c702f4d8788cffb04a",
    "common_voice/test-00001-of-00003.parquet": "0d6fd5dd62c175553eaf59e030e4ab2393e7811a35eae3a97a6ba1f4c8e14e67",
    "common_voice/test-00002-of-00003.parquet": "d66fc0c849899fd0d4d2d653d4a079f1205782abb0ce2c7b8a4ce9bccf015203",
}
CARD_SHA256 = "a8433841d33129be74b472bb39b0b49ea79710c2fe354ea55bf6d526dd207b68"
MANIFEST_SHA256 = "fa0885d8bc6601b6fd4dc9b06853bdaa61ac416055f978d09804df2db070a04b"
H0 = ("tech/train", "tech/dev", "tech/requests", "vcb/technical", "controls/controls", "regression/general")
SHAPES = ("acronym", "intercap")
SPLITS = ("technical", "tech-product", "general")
PARTICLE = re.compile(r"(?i:mc|mac|de|di|du|la|le|fitz|van|o)[A-Z][a-z]+")
TECHNICAL = frozenset(
    "01c4d3c21642 10df5f541da7 154036c9d836 28a0ec0b7b0f 3acc0b18d137 3bb4ef50e0a2 4142bc624d70 56d6f32151ad "
    "61f0acff1735 74975f3b685e 8f27fdcc77ab b27ad06d123c bf5505174a73 c8dd25d1972c c8e5998f6a39 fe027299fd5a".split()
)
PRODUCT = frozenset(
    "05d95efa9938 19edb4cbaafb 38fdf519314e 4ad9279e5aaf 4f618c70787b 6a40edf1fc87 762096719b8e 88c220b92e9b "
    "903235db68d4 ab8a4f6bb84d fb7accfff8c6".split()
)
ATTRIBUTION = (
    "Common Voice Corpus 9.0 (cv-corpus-9.0-2022-04-27), English test split, Mozilla Common Voice contributors, "
    "CC0-1.0 (https://github.com/common-voice/common-voice#readme, https://mozilladatacollective.com/datasets), as "
    "republished ungated by hf-audio/open-asr-leaderboard. Speakers are known only by Common Voice's hashed client "
    "id, which one person may hold several of; nothing here tries to identify them. Changes: selected MP3 clips "
    "decoded, low-passed and decimated to 16 kHz mono PCM16; target terms derived from the prompt text."
)


def digest(term: str) -> str:
    return hashlib.sha256(term.encode()).hexdigest()[:12]


def shape(token: str) -> str | None:
    """An alphabetic token's target shape, the reason it is none despite its capitals, or None for a plain word."""
    if re.fullmatch("[A-Z]{2,}", token):
        return "dictionary word in capitals" if token.lower() in tech.ordinary_words() else "acronym"
    if re.search("[a-z][A-Z]", token):
        return "surname particle" if PARTICLE.fullmatch(token) else "intercap"
    return None


def shaped(text: str) -> dict[str, str]:
    """Each distinct whole alphabetic token of a prompt that `shape` names, in prompt order."""
    if text.isupper():
        return {}
    found = {token: shape(token) for token in dict.fromkeys(re.findall("[A-Za-z]+", text))}
    return {token: kind for token, kind in found.items() if kind and score.term_matches(text, token)}


def split(terms: Iterable[str]) -> str:
    keys = {digest(term) for term in terms}
    if keys <= TECHNICAL:
        return "technical"
    return "tech-product" if keys <= TECHNICAL | PRODUCT else "general"


def source_file(name: str, pin: str, download: bool) -> Path:
    path = ROOT / "source" / name
    if not path.exists():
        if not download:
            raise FileNotFoundError(f"missing {path}; pass --download to fetch the public test shards (720 MB)")
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        with urllib.request.urlopen(SOURCE_URL + name, timeout=60) as response, part.open("wb") as handle:
            shutil.copyfileobj(response, handle, 1 << 20)
        part.replace(path)
    if tech.sha256(path) != pin:
        raise ValueError(f"{path} is not {name} at revision {regression.REVISION}")
    return path


def clips(shards: list[Path], chosen: list[int]) -> Iterator[dict]:
    """The stored clip of each chosen source row, in ascending order, reading only the row groups that hold one."""
    start = 0
    for path in shards:
        data = pq.ParquetFile(path)
        for group in range(data.num_row_groups):
            end = start + data.metadata.row_group(group).num_rows
            if wanted := [i for i in chosen if start <= i < end]:
                audio = data.read_row_group(group, columns=["audio"])["audio"]
                yield from (audio[i - start].as_py() for i in wanted)
            start = end


def summary(rows: list[dict]) -> dict:
    terms = [term for row in rows for term in row["target_terms"]]
    return {
        "rows": len(rows),
        "speakers": len({row["speaker_id"] for row in rows}),
        "target_terms": len(terms),
        "distinct_target_terms": sorted(set(terms)),
        "shapes": dict(Counter(kind for row in rows for kind in row["target_types"])),
        "audio_s": round(sum(row["audio_s"] for row in rows), 3),
    }


def overlap(rows: list[dict]) -> dict:
    """What the sample shares with each H0 manifest: audio, prompts, and targets its references or labels mention."""
    terms = sorted({term for row in rows for term in row["target_terms"]})
    shared = {}
    for name in H0:
        other = read_jsonl(DATA / f"{name}.jsonl")
        text = "\n".join([r["reference"] for r in other] + [term for r in other for term in r.get("target_terms", [])])
        prompts = ({" ".join(tech.ALNUM.findall(r["reference"].casefold())) for r in group} for group in (rows, other))
        shared[name] = {
            "audio_sha256": len({r["audio_sha256"] for r in rows} & {r["audio_sha256"] for r in other}),
            "prompts": len(set.intersection(*prompts)),
            "targets_mentioned": [term for term in terms if tech.mentions(text, term)],
        }
    return shared


def prepare(download: bool) -> None:
    source_file("README.md", CARD_SHA256, download)
    shards = [source_file(name, pin, download) for name, pin in SHARDS.items()]
    tables = [pq.read_table(path, columns=["id", "text"]) for path in shards]
    clients, prompts = ([value for table in tables for value in table[name].to_pylist()] for name in ("id", "text"))
    screen = read_jsonl(regression.SCREEN / "speech.manifest.jsonl")
    barred = {row["source_id"] for row in screen if row["split"] == "common-voice"}
    tokens = [shaped(text) for text in prompts]
    labelled = {i: t for i, found in enumerate(tokens) if (t := {k: v for k, v in found.items() if v in SHAPES})}
    chosen = [i for i in labelled if clients[i] not in barred]
    rows, sources = [], {}
    for i, clip in zip(chosen, clips(shards, chosen), strict=True):
        samples, rate = sf.read(io.BytesIO(clip["bytes"]), dtype="int32")
        pcm = tech.pcm16(samples, rate)
        wav = ROOT / "audio" / f"{i:06d}.wav"
        wav.parent.mkdir(parents=True, exist_ok=True)
        sf.write(wav, pcm, tech.RATE, subtype="PCM_16")
        row = {
            "id": f"speakers-common-voice-{i:06d}", "split": split(labelled[i]), "reference": prompts[i],
            "speaker_id": f"common-voice:{clients[i]}", "audio_path": str(wav), "audio_s": len(pcm) / tech.RATE,
            "target_terms": list(labelled[i]), "target_types": list(labelled[i].values()), "forbidden_terms": [],
            **_audio_identity(wav),
        }
        rows.append(row)
        source = {"sample_rate": rate, "sha256": hashlib.sha256(clip["bytes"]).hexdigest()}
        sources[row["id"]] = {"source_index": i, "clip": clip["path"], "source_audio": source}
    score.validate_manifest(rows)
    content = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows).encode()
    if (found := hashlib.sha256(content).hexdigest()) != MANIFEST_SHA256:
        raise ValueError(f"eval.jsonl would be {found}, not the pinned {MANIFEST_SHA256}")
    by_split = {"all": summary(rows), **{name: summary([r for r in rows if r["split"] == name]) for name in SPLITS}}
    h0_speakers = {clients[i] for i in regression.INDICES["common-voice"]}
    provenance = {
        "source": {
            "dataset": regression.REPO, "revision": regression.REVISION, "shards": SHARDS,
            "licence": "CC0-1.0, with the Common Voice terms of usage", "card_sha256": CARD_SHA256,
            "attribution": ATTRIBUTION, "ordinary_words_sha256": tech.ORDINARY_SHA256,
        },
        "builder": {Path(path).name: tech.sha256(Path(path)) for path in (__file__, score.__file__, tech.__file__)},
        "manifest_sha256": MANIFEST_SHA256,
        "counts": {
            "source_rows": len(prompts),
            "source_speakers": len(set(clients)),
            "prompts_in_capitals": sum(text.isupper() for text in prompts),
            "shaped_tokens": dict(Counter(kind for found in tokens for kind in found.values())),
            "rows_with_target": len(labelled),
            "rows_by_december_screen_speakers": len(labelled) - len(chosen),
            "selected_rows_by_h0_regression_speakers": sum(clients[i] in h0_speakers for i in chosen),
            "selected": by_split,
            "h0_overlap": overlap(rows),
        },
        "rows": sources,
    }
    (ROOT / "eval.jsonl").write_bytes(content)
    (ROOT / "provenance.json").write_text(json.dumps(provenance, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    print(ROOT / "eval.jsonl", {n: f"{b['rows']} rows, {b['speakers']} speakers" for n, b in by_split.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--download", action="store_true", help="fetch the three public test shards (720 MB)")
    prepare(parser.parse_args().download)
