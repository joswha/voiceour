"""Build the W5 audio pools: general English on which a frozen copy of the base recognizer supervises, and accented
English with labels. Runs no recognizer.

    uv --no-config run --project bench python bench/agentbench/pool.py --download
    uv --no-config run --project bench python bench/agentbench/pool.py
    uv --no-config run --project bench python bench/agentbench/pool.py --accents --download
    uv --no-config run --project bench python bench/agentbench/pool.py --accents

Run from the repository root. --download reads pinned sources anonymously and writes 16 kHz mono PCM16 WAVs, a
manifest, a provenance record and the providers' licence notices under benchmarks/data/agentbench/pool/, then removes
its scratch under .build/agentbench/w5/pool/. Without the flag it checks the local copy against the pinned manifest.

The general pool, pool.jsonl. Utterances of 2-30 s come from LibriSpeech train-clean-100 and train-other-500, AMI
individual headsets and single distant microphone, VoxPopuli English, People's Speech `clean` and FLEURS en_us.
Recordings of 35-120 s are consecutive LibriSpeech utterances of one chapter end to end, consecutive segments of one
VoxPopuli speech cut whole from the session recording, and AMI meeting stretches between silences. Parquet partitions
are read a row group at a time. Row groups, sessions and meeting shards are taken in seeded SHA-256 order and clips
are dealt one per speaker a round.

Kept apart: the December screen's speakers, recordings and sentences, VoxPopuli's dev and test speakers and speeches,
FLEURS validation and test sentences, and the sentences of the W1 replay rows. A pool row outside a train partition, a
speaker, recording, sentence or audio digest shared with the screen or the replay rows, a source file other than the
pinned ones, or a selection or audio other than the pinned manifest writes no manifest.

The accented pool, --accents: accents.jsonl to adapt on and accents-check.jsonl to measure with. Real read and
conversational English with the source's own accent label, in clips of 1-30 s: OpenSLR 70 (Nigerian), OpenSLR 83 (UK
and Ireland dialects), VCTK 0.92, EdAcc, NCHLT English (South African) and speechocean762 (Mandarin speakers). None is
a corpus of the screen or of the general pool. A download interrupted resumes, and a WAV already written is kept. No
speaker gives more than 15 minutes, and less where one accent has very many speakers. The check takes one or two
speakers of an accent that has more than one, under a minute each, with everyone recorded with them; none of them
trains. A speaker or recording in both manifests, an audio digest repeated or shared with the screen or the general
pool, a source file other than the pinned ones, or a selection or audio other than the pinned manifests writes no
manifest.
"""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import shutil
import tarfile
import zipfile
from collections import Counter, defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import cache, lru_cache
from itertools import groupby
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree

import numpy as np
import pyarrow.parquet as pq
import regression
import replay
import requests
import score
import soundfile as sf
import tech
from huggingface_hub import HfApi, HfFileSystem
from huggingface_hub.hf_api import RepoFile

from voiceour_bench.datasets_prep import _audio_identity, _to_mono_samples

ROOT = Path("benchmarks/data/agentbench/pool")
SCRATCH = Path(".build/agentbench/w5/pool/general")
SCREEN_SHA256 = "2cb3f48a0440ac73f7f76dc5f487d0034e9e11a9fcf843c804a26ca6990c7cfd"
SEED = "voiceour-agentbench-w5-pool-v1"
RATE, SHORT_S, LONG_S, PAUSE_S = 16_000, (2.0, 30.0), (35.0, 120.0), 3.0
ROWS = {  # corpus: (utterances of 2-30 s, recordings of 35-120 s)
    "ls-clean": (1600, 120), "ls-other": (2000, 130), "ami-ihm": (2100, 0), "ami-sdm": (1500, 100),
    "ami-mix": (0, 100), "voxpopuli": (2100, 150), "peoples": (1600, 0), "fleurs": (1100, 0),
}
MANIFEST_SHA256 = "f12fc32b3fcfb5a71be6203f1327b4cdf1948980afbba852de762a5f81983562"
PINS_SHA256 = "cad5f4a43387ad7e7db13d0408694e729f2975fb3d30cb374bd2d83a862be300"
PARTITION = re.compile(r"[:/](train|validation|dev|test)(?![a-z])")

VOX = "https://dl.fbaipublicfiles.com/voxpopuli"
VOX_TABLE_SHA256 = "0f8b33b51066cfc1f869e3d6ecadd95c1530824ca2d106366c8e525ff05a15d9"
VOX_SESSIONS = 70  # session recordings fetched for the long VoxPopuli clips
AMI_TEXT = ("edinburghcstr/ami", "831ea5d6035059ce66bf14f13e5ccdb222db48f9", "annotations/train/text")
AMI_TEXT_SHA256 = "81c39438f26cfc492790a62b4c94cd8d5d158dfcc3ea9e7a2dc1d1b458ca2986"
AMI_WHOLE = ("diarizers-community/ami", "8cdaae2eaf968f3b000b6eb1204ab9b8db006ed0")
MEETINGS = {"ami-mix": ("ihm/train-", 3), "ami-sdm": ("sdm/train-", 3)}  # corpus: (whole-meeting shards, how many)

BY = "https://creativecommons.org/licenses/by/4.0/"
NOTICES = {  # corpus family: licence, its text, attribution with the changes made, cards kept beside the pool
    "ls": (
        "CC-BY-4.0", BY,
        "LibriSpeech ASR corpus, Panayotov, Chen, Povey and Khudanpur, 2015, https://www.openslr.org/12, from "
        "https://huggingface.co/datasets/openslr/librispeech_asr under CC BY 4.0. Changes: train-clean-100 and "
        "train-other-500 utterances selected, FLAC decoded to 16-bit PCM WAV, and consecutive utterances of one "
        "chapter joined end to end with their transcripts; transcripts otherwise unchanged.",
        ["openslr/librispeech_asr@71cacbfb7e2354c4226d01e70d77d5fca3d04ba1"],
    ),
    "ami": (
        "CC-BY-4.0", BY,
        "AMI Meeting Corpus, Carletta et al., 2005, https://groups.inf.ed.ac.uk/ami/corpus/, from "
        "https://huggingface.co/datasets/edinburghcstr/ami and https://huggingface.co/datasets/diarizers-community/ami "
        "under CC BY 4.0. Changes: train segments selected and rewritten as 16-bit PCM WAV, and stretches of the "
        "Mix-Headset and Array1-01 meeting recordings cut between silences, with the segments' transcripts joined in "
        "order of their start.",
        ["edinburghcstr/ami@46f28f2503e2ec48f8867a84eef356c70476beab", "@".join(AMI_WHOLE)],
    ),
    "voxpopuli": (
        "CC0-1.0", "https://creativecommons.org/publicdomain/zero/1.0/",
        "VoxPopuli, Wang et al., 2021, https://github.com/facebookresearch/voxpopuli, from "
        "https://huggingface.co/datasets/facebook/voxpopuli and the corpus's own release of session recordings; data "
        "under CC0, see also the European Parliament's legal notice, https://www.europarl.europa.eu/legal-notice/en/. "
        "Changes: English train segments selected and rewritten as 16-bit PCM WAV, and consecutive segments of one "
        "speech cut whole from the session recording with their transcripts joined.",
        ["facebook/voxpopuli@42f01879c780b4a2e90ec0b4f616c2ece526e4f1"],
    ),
    "peoples": (
        "CC-BY (2.0 to 4.0 by recording)", BY,
        "The People's Speech, Galvez et al., 2021, https://arxiv.org/abs/2111.09344, `clean` (CC BY) subset, from "
        "https://huggingface.co/datasets/MLCommons/peoples_speech. Changes: train utterances selected and FLAC decoded "
        "to 16-bit PCM WAV; transcripts unchanged.",
        ["MLCommons/peoples_speech@f10597c5d3d3a63f8b6827701297c3afdf178272"],
    ),
    "fleurs": ("CC-BY-4.0", BY, replay.ATTRIBUTION, [f"{replay.REPO}@{regression.FLEURS}"]),
}
CARDS = [source for *_, sources in NOTICES.values() for source in sources]
SKIPPED = {
    "GigaSpeech": "gated: access needs an accepted request and the GigaSpeech terms",
    "SPGISpeech": "gated and non-commercial: Kensho user agreement",
    "TED-LIUM": "non-commercial: CC BY-NC-ND 3.0",
    "Common Voice": "gated at its source: Mozilla offers it only through Mozilla Data Collective, under a sign-in "
                    "and its terms; third-party mirrors are not used",
    "Earnings-22": "an evaluation corpus without a train partition",
}


def librispeech(row: dict) -> dict:
    speaker, chapter, number = row["id"].split("-")
    group = f"librispeech:{speaker}-{chapter}"
    return {"key": row["id"], "speaker": f"librispeech:{speaker}", "group": group, "index": int(number),
            "text": row["text"]}


def ami(row: dict) -> dict:
    return {"key": row["audio_id"], "speaker": f"ami:{row['speaker_id']}", "group": f"ami:{row['meeting_id']}",
            "text": row["text"]}


def voxpopuli(row: dict) -> dict:
    """Only segments with the provider's written transcript; a speaker the provider does not name is unknown."""
    speaker = None if row["speaker_id"] == "None" else f"voxpopuli:{row['speaker_id']}"
    return {"key": row["audio_id"], "speaker": speaker, "group": "voxpopuli:" + row["audio_id"].rpartition("_")[0],
            "text": row["raw_text"]}


def peoples(row: dict) -> dict:
    """People's Speech names no speaker; clips are dealt by the recording an utterance was cut from."""
    return {"key": row["id"], "speaker": None, "group": "peoples:" + row["id"].rpartition("_")[0], "text": row["text"]}


def fleurs(row: dict) -> dict:
    """FLEURS names no speaker; a take is kept apart by its sentence as replay.py keeps it."""
    return {"key": Path(row["path"]).stem, "speaker": None, "group": f"fleurs:{row['id']}",
            "text": row["raw_transcription"], "sentence": {f"fleurs:{key}" for key in replay.sentence(row)}}


class Hub(NamedTuple):
    """One provider train partition on the Hugging Face Hub, read a parquet row group at a time."""

    repo: str
    revision: str
    prefix: str  # the partition's parquet files
    groups: int  # row groups read, dealt over the files in seeded order
    take: Callable[[dict], dict]  # a provider row's id, speaker, recording and transcript


HUB = {
    "ls-clean": Hub("openslr/librispeech_asr", "71cacbfb7e2354c4226d01e70d77d5fca3d04ba1", "clean/train.100/", 140,
                    librispeech),
    "ls-other": Hub("openslr/librispeech_asr", "71cacbfb7e2354c4226d01e70d77d5fca3d04ba1", "other/train.500/", 180,
                    librispeech),
    "ami-ihm": Hub("edinburghcstr/ami", "46f28f2503e2ec48f8867a84eef356c70476beab", "ihm/train-", 110, ami),
    "ami-sdm": Hub("edinburghcstr/ami", "46f28f2503e2ec48f8867a84eef356c70476beab", "sdm/train-", 80, ami),
    "voxpopuli": Hub("facebook/voxpopuli", "42f01879c780b4a2e90ec0b4f616c2ece526e4f1", "en/train-", 6, voxpopuli),
    "peoples": Hub("MLCommons/peoples_speech", "f10597c5d3d3a63f8b6827701297c3afdf178272", "clean/train-", 60,
                   peoples),
    "fleurs": Hub(replay.REPO, regression.FLEURS, "parquet-data/en_us/train-", 3, fleurs),  # the whole partition
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def order(key: str) -> bytes:
    """Where a key falls in the pool's seeded order."""
    return hashlib.sha256(f"{SEED}:{key}".encode()).digest()


def spread(names: list[str], count: int) -> dict[str, int]:
    """How many row groups each file gives: `count` dealt one at a time over the files in seeded order."""
    ranked = sorted(names, key=order)
    return {name: len(range(i, count, len(ranked))) for i, name in enumerate(ranked[:count])}


def balanced(clips: list[dict], rows: int) -> list[dict]:
    """`rows` clips in seeded order, dealt one per speaker a round, or per recording where no speaker is known, so
    that no speaker gives another clip before every speaker with one left has given as many."""
    turns, dealt = Counter(), []
    for place, clip in enumerate(sorted(clips, key=lambda clip: order(clip["key"]))):
        who = clip["speaker"] or clip["group"]
        dealt.append((turns[who], place, clip))
        turns[who] += 1
    if len(dealt) < rows:
        raise ValueError(f"{len(dealt)} eligible clips, fewer than {rows}")
    return [clip for _, _, clip in sorted(dealt, key=lambda item: item[:2])[:rows]]


def abutted(takes: list[dict]) -> list[dict]:
    """Utterances laid end to end on one clock, as the consecutive ones of a chapter are when joined."""
    clock, laid = 0.0, []
    for take in sorted(takes, key=lambda take: (take["group"], take["index"])):
        laid.append({**take, "begin": clock, "end": (clock := clock + take["audio_s"])})
    return laid


def reach(key: str) -> float:
    """The seeded length of 35-120 s up to which a run that starts at this take grows."""
    return LONG_S[0] + (LONG_S[1] - LONG_S[0]) * int.from_bytes(order(key)[:8]) / 2**64


def runs(takes: list[dict]) -> list[list[dict]]:
    """Long recordings as runs of consecutive takes of one group. A run grows to its seeded length and ends early
    where the next take is missing or starts more than PAUSE_S after it; runs outside 35-120 s are dropped."""
    grown = []
    for take in sorted(takes, key=lambda take: (take["group"], take["index"])):
        run = grown[-1] if grown else [take]
        if (grown and take["group"] == run[-1]["group"] and take["index"] == run[-1]["index"] + 1
                and take["begin"] - run[-1]["end"] <= PAUSE_S
                and take["end"] - run[0]["begin"] <= reach(run[0]["key"])):
            run.append(take)
        else:
            grown.append([take])
    return [run for run in grown if LONG_S[0] <= run[-1]["end"] - run[0]["begin"] <= LONG_S[1]]


def recording(run: list[dict], origin: str | None = None, pieces: list[dict] | None = None) -> dict:
    """A run as one long clip: its transcripts in order, and its takes' audio end to end or one cut of a recording."""
    return {
        **run[0], "key": f"{run[0]['key']}+{len(run) - 1}", "text": " ".join(take["text"] for take in run),
        "audio_s": run[-1]["end"] - run[0]["begin"], "origin": origin or run[0]["origin"],
        "parts": [part for take in run for part in take.get("parts", [take["key"]])],
        "pieces": pieces or [piece for take in run for piece in take["pieces"]],
    }


def cut(file: Path, row: int | None, run: list[dict]) -> list[dict]:
    """The run's span of a whole recording: an audio file, or the audio of one row of a parquet file."""
    return [{"file": str(file), "row": row, "start": round(run[0]["begin"] * RATE),
             "stop": round(run[-1]["end"] * RATE)}]


def select(takes: dict[str, list[dict]], recordings: dict[str, list[dict]]) -> list[dict]:
    """The pool's clips: each corpus's long recordings first, then its utterances of 2-30 s that no chosen recording
    of any corpus already holds."""
    chosen = [{**clip, "corpus": corpus, "long": True}
              for corpus, (_, rows) in ROWS.items() for clip in balanced(recordings.get(corpus, []), rows)]
    taken = {part for clip in chosen for part in clip["parts"]}
    for corpus, (rows, _) in ROWS.items():
        fits = [take for take in takes.get(corpus, [])
                if SHORT_S[0] <= take["audio_s"] <= SHORT_S[1] and take["key"] not in taken]
        chosen += [{**take, "corpus": corpus, "long": False} for take in balanced(fits, rows)]
    return chosen


def identities(label: str, source_id: str) -> set[str]:
    """A screen row's speaker, recording or sentence, as the pool names them; nothing for a corpus the pool lacks."""
    if label.startswith("ls-"):
        speaker, chapter, _ = source_id.split("-")
        return {f"librispeech:{speaker}", f"librispeech:{speaker}-{chapter}"}
    if label == "ami":
        _, meeting, _, speaker, *_ = source_id.split("_")
        return {f"ami:{meeting}", f"ami:{speaker}"}
    if label == "voxpopuli":
        return {"voxpopuli:" + source_id.rpartition("_")[0]}
    if label == "fleurs":
        return {f"fleurs:{source_id}"}
    return set()


def overlap(rows: list[dict], kept: list[dict], replayed: set[str]) -> dict[str, int]:
    """What the pool shares with the screen or with the replay rows' audio; the pool stands only if every count is
    zero. A screen row without a source is synthetic and is compared by audio alone."""
    digests = [row["audio_sha256"] for row in rows]
    natural = [row for row in kept if row["source"]]
    theirs = set().union(*(identities(row["split"], row["source_id"]) for row in natural))
    named = {key for row in rows for key in (row.get("speaker_id"), row["recording_id"])}
    return {
        "pool_rows_outside_a_train_partition": sum(
            row["split"] != "train" or set(PARTITION.findall(row["source"])) != {"train"} for row in rows
        ),
        "screen_rows_outside_a_test_partition": sum(
            set(PARTITION.findall(row["source"])) != {"test"} for row in natural
        ),
        "speakers_recordings_or_sentences_in_screen": len(named & theirs),
        "audio_sha256_in_screen": len(set(digests) & {row["audio_sha256"] for row in kept}),
        "audio_sha256_in_replay": len(set(digests) & replayed),
        "audio_sha256_repeated": len(digests) - len(set(digests)),
    }


def summary(rows: list[dict]) -> dict[str, dict]:
    """Rows, hours, named speakers and recordings per corpus, long recordings counted apart, and in total."""
    counts = {}
    for label in (*sorted({row["corpus"] for row in rows}), "total"):
        part = [row for row in rows if label in (row["corpus"], "total")]
        long = [row for row in part if row["long"]]
        counts[label] = {
            "rows": len(part), "hours": round(sum(row["audio_s"] for row in part) / 3600, 2),
            "long_rows": len(long), "long_hours": round(sum(row["audio_s"] for row in long) / 3600, 2),
            "speakers": len({row["speaker_id"] for row in part if "speaker_id" in row}),
            "recordings": len({row["recording_id"] for row in part}),
        }
    return counts


def screen() -> list[dict]:
    """The December screen's source, source id, split and audio digest per row; nothing else of it is kept. Its
    synthetic rows name no source."""
    data = (regression.SCREEN / "speech.manifest.jsonl").read_bytes()
    if sha(data) != SCREEN_SHA256:
        raise ValueError("speech.manifest.jsonl is not the December screen")
    return [{key: row.get(key) for key in ("source", "source_id", "split", "audio_sha256")}
            for row in map(json.loads, data.splitlines())]


def replays() -> list[dict]:
    """The W1 replay rows, whose FLEURS sentences and audio the pool leaves alone."""
    data = (replay.ROOT / "train.jsonl").read_bytes()
    if sha(data) != replay.MANIFEST_SHA256["train"]:
        raise ValueError("w1/replay/train.jsonl is not the pinned replay manifest")
    return [json.loads(line) for line in data.splitlines()]


def proof(rows: list[dict], kept: list[dict], replayed: list[dict]) -> dict:
    """The record that the pool stands apart from the screen and the replay rows; any shared count refuses it."""
    shared = overlap(rows, kept, {row["audio_sha256"] for row in replayed})
    if any(shared.values()):
        raise ValueError(f"the pool is not apart from the screen or the replay rows: {shared}")
    return {
        "screen": str(regression.SCREEN / "speech.manifest.jsonl"), "screen_sha256": SCREEN_SHA256,
        "screen_rows": len(kept), "replay_rows": len(replayed), "shared": shared,
    }


def resolve(repo: str, revision: str, name: str) -> str:
    return f"https://huggingface.co/datasets/{repo}/resolve/{revision}/{name}"


def card(source: str) -> str:
    """Where under licences/ a provider's card at its pinned revision is kept."""
    return source.partition("@")[0].replace("/", "--") + ".md"


def listing(repo: str, revision: str, prefix: str) -> dict[str, dict]:
    """The parquet files under a prefix at the pinned revision, with the digest and size the Hub records for each."""
    tree = HfApi(token=False).list_repo_tree(repo, prefix.rpartition("/")[0], repo_type="dataset", revision=revision)
    return {entry.path: {"sha256": entry.lfs.sha256, "bytes": entry.size} for entry in tree
            if isinstance(entry, RepoFile) and entry.path.startswith(prefix) and entry.path.endswith(".parquet")}


def plan(corpus: str) -> tuple[list[tuple], dict]:
    """The corpus's row groups to read, each as (corpus, file, row group, its first row), and the pin of each file."""
    hub = HUB[corpus]
    files = listing(hub.repo, hub.revision, hub.prefix)

    def picked(item: tuple[str, int]) -> tuple[str, list[int], list[int]]:
        name, count = item
        with HfFileSystem(token=False).open(f"datasets/{hub.repo}@{hub.revision}/{name}", "rb") as handle:
            footer = pq.ParquetFile(handle).metadata
        sizes = [footer.row_group(group).num_rows for group in range(footer.num_row_groups)]
        return name, sorted(sorted(range(len(sizes)), key=lambda group: order(f"{name}#{group}"))[:count]), sizes

    with ThreadPoolExecutor(max_workers=16) as executor:
        chosen = list(executor.map(picked, spread(list(files), hub.groups).items()))
    jobs = [(corpus, name, group, sum(sizes[:group])) for name, groups, sizes in chosen for group in groups]
    return jobs, {f"{hub.repo}@{hub.revision}:{name}": {**files[name], "row_groups": groups}
                  for name, groups, _ in chosen}


def fetch(job: tuple) -> Path:
    """One row group of a provider file, in scratch until the pool is written."""
    corpus, name, group, _ = job
    hub, path = HUB[corpus], SCRATCH / corpus / f"{Path(name).stem}.{group:03d}.parquet"
    if not path.exists():
        with HfFileSystem(token=False).open(f"datasets/{hub.repo}@{hub.revision}/{name}", "rb") as handle:
            table = pq.ParquetFile(handle).read_row_group(group)
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, part := path.with_name(path.name + ".part"))
        part.replace(path)
    return path


def catalog(jobs: list[tuple], paths: list[Path], apart: set[str]) -> list[dict]:
    """Every fetched row that has a transcript and shares no held speaker, recording or sentence, as a take with
    its length and the place of its audio."""
    takes = []
    for (corpus, name, _, first), path in zip(jobs, paths, strict=True):
        hub = HUB[corpus]
        for r, row in enumerate(pq.read_table(path).to_pylist()):
            take = hub.take(row)
            if take["text"] and apart.isdisjoint({take["speaker"], take["group"], *take.pop("sentence", ())}):
                takes.append({
                    **take, "audio_s": sf.info(io.BytesIO(row["audio"]["bytes"])).duration,
                    "origin": f"{hub.repo}@{hub.revision}:{name}#{first + r}",
                    "pieces": [{"file": str(path), "row": r}],
                })
    return takes


def pinned(url: str, path: Path, digest: str) -> Path:
    """A whole source file in scratch, resumed where a partial copy stops, refused unless it has the pinned digest."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        have = part.stat().st_size if part.exists() else 0
        with requests.get(url, headers={"Range": f"bytes={have}-"}, stream=True, timeout=60) as response:
            response.raise_for_status()
            with part.open("ab" if response.status_code == 206 else "wb") as handle:
                for block in response.iter_content(1 << 20):
                    handle.write(block)
        part.replace(path)
    if tech.sha256(path) != digest:
        raise ValueError(f"{path} is not the pinned {url}")
    return path


def speeches(table: Path) -> dict[str, list[dict]]:
    """VoxPopuli's own table of transcribed English segments by provider split, each with its span of the session
    recording: from the first to the last stretch of speech the provider cut it from."""
    found = defaultdict(list)
    with gzip.open(table, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="|", quoting=csv.QUOTE_NONE):
            spans = json.loads(row["vad"])
            found[row["split"]].append({
                "key": f"{row['session_id']}-{row['id_']}", "text": row["original_text"],
                "speaker": None if row["speaker_id"] == "None" else f"voxpopuli:{row['speaker_id']}",
                "group": f"voxpopuli:{row['session_id']}-{row['paragraph_id']}",
                "index": int(row["id_"].rpartition("_")[2]), "session": row["session_id"],
                "begin": spans[0][0], "end": spans[-1][1],
            })
    return found


def members(year: str, wanted: set[str]) -> dict[str, tuple[str, int, int]]:
    """Where the wanted sessions' recordings lie in one year's archive of VoxPopuli: member, offset and size, read
    from the tar headers alone."""
    url, found, offset = f"{VOX}/audios/original_{year}.tar", {}, 0
    with requests.Session() as http:
        while len(found) < len(wanted):
            response = http.get(url, headers={"Range": f"bytes={offset}-{offset + 511}"}, timeout=60)
            if response.status_code != 206:
                raise ValueError(f"{url}: range request answered with HTTP {response.status_code}")
            header = tarfile.TarInfo.frombuf(response.content, "utf-8", "surrogateescape")
            session = Path(header.name).name.removesuffix("_original.ogg")
            if session in wanted:
                found[session] = (header.name, offset + 512, header.size)
            offset += 512 + -(-header.size // 512) * 512
    return found


def sessions(takes: list[dict]) -> tuple[list[dict], dict]:
    """Long VoxPopuli clips, each one speech's consecutive segments cut whole from its session recording, for the
    first VOX_SESSIONS sessions in seeded order; and the digest of each recording fetched."""
    found = defaultdict(list)
    for run in runs(takes):
        found[run[0]["session"]].append(run)
    chosen = sorted(found, key=order)[:VOX_SESSIONS]
    years = sorted({session[:4] for session in chosen})
    with ThreadPoolExecutor(max_workers=len(years)) as executor:
        placed = executor.map(lambda year: members(year, {s for s in chosen if s[:4] == year}), years)
        place = {session: where for part in placed for session, where in part.items()}

    def recorded(session: str) -> Path:
        path = SCRATCH / "voxpopuli-sessions" / f"{session}.ogg"
        if not path.exists():
            tech.fetch(f"{VOX}/audios/original_{session[:4]}.tar", path, *place[session][1:])
        return path

    with ThreadPoolExecutor(max_workers=8) as executor:
        paths = dict(zip(chosen, executor.map(recorded, chosen), strict=True))
    origin = f"{VOX}/annotations/asr/asr_en.tsv.gz:train#"
    clips = [recording(run, origin + run[0]["key"], cut(paths[session], None, run))
             for session in chosen for run in found[session]]
    pins = {
        f"{VOX}/audios/original_{session[:4]}.tar:{member}": {
            "offset": offset, "bytes": size, "sha256": tech.sha256(paths[session])
        }
        for session, (member, offset, size) in place.items()
    }
    return clips, pins


def stretches(text: str) -> list[dict]:
    """AMI train speech as takes for long recordings: within a meeting, segments that overlap or abut are one take,
    so that a recording begins and ends in a silence. A take holds its segments under both microphones' ids."""
    segments = []
    for line in text.splitlines():
        key, _, words = line.partition(" ")
        _, meeting, _, _, begin, end = key.split("_")
        segments.append((meeting, int(begin) / 100, int(end) / 100, key, words))
    takes = []
    for meeting, begin, end, key, words in sorted(segments):
        last, parts = takes[-1] if takes else None, [key, re.sub(r"_H\d\d_", "_sdm_", key)]
        if last and last["group"] == f"ami:{meeting}" and begin <= last["end"]:
            last.update(end=max(last["end"], end), text=f"{last['text']} {words}", parts=last["parts"] + parts)
        else:
            takes.append({"key": key, "speaker": None, "group": f"ami:{meeting}", "index": len(takes),
                          "begin": begin, "end": end, "text": words, "parts": parts})
    return takes


def meetings(corpus: str, found: list[list[dict]]) -> tuple[list[dict], dict]:
    """Long AMI clips cut from whole-meeting recordings: every run of the meetings in the first shards in seeded
    order; and the pin of each shard."""
    (prefix, shards), (repo, revision) = MEETINGS[corpus], AMI_WHOLE
    files = listing(repo, revision, prefix)
    clips, pins = [], {}
    for name in sorted(files, key=order)[:shards]:
        path = pinned(resolve(repo, revision, name), SCRATCH / "ami-meetings" / name, files[name]["sha256"])
        pins[f"{repo}@{revision}:{name}"] = files[name]
        for row, audio in enumerate(pq.ParquetFile(path).read(columns=["audio.path"])["audio"].to_pylist()):
            meeting = "ami:" + audio["path"].partition(".")[0]
            clips += [recording(run, f"{repo}@{revision}:{name}#{row}", cut(path, row, run))
                      for run in found if run[0]["group"] == meeting]
    return clips, pins


def held(kept: list[dict], vox: dict[str, list[dict]], replayed: list[dict]) -> set[str]:
    """Speakers, recordings and sentences no pool clip may share: the screen's, VoxPopuli's dev and test ones, FLEURS
    validation and test sentences, and the sentences of the replay rows."""
    keys = set().union(*(identities(row["split"], row["source_id"]) for row in kept if row["source"]))
    keys.update(key for split in ("dev", "test") for take in vox[split] for key in (take["speaker"], take["group"]))
    keys.update(f"fleurs:{row['source_id']}" for row in replayed)
    hub = HUB["fleurs"]
    for name in listing(hub.repo, hub.revision, hub.prefix.rpartition("/")[0] + "/"):
        if not name.startswith(hub.prefix):
            with HfFileSystem(token=False).open(f"datasets/{hub.repo}@{hub.revision}/{name}", "rb") as handle:
                rows = pq.read_table(handle, columns=["id", "transcription", "raw_transcription"]).to_pylist()
            keys.update(f"fleurs:{key}" for row in rows for key in replay.sentence(row))
    return keys - {None}


@lru_cache(maxsize=2)
def stored(file: str):
    """The audio column of a scratch parquet file."""
    return pq.read_table(file, columns=["audio"])["audio"]


def samples(piece: dict) -> np.ndarray:
    """One piece's samples: a parquet row's whole audio, or frames [start, stop) of a recording. One AMI meeting's
    headsets are stored as two alike channels; channels are averaged, as datasets_prep does."""
    start, stop = piece.get("start", 0), piece.get("stop")
    row = piece["row"]
    source = piece["file"] if row is None else io.BytesIO(stored(piece["file"])[row]["bytes"].as_py())
    data, rate = sf.read(source, start=start, stop=stop)
    if rate != RATE or stop not in (None, start + len(data)):
        raise ValueError(f"{piece} is not {RATE} Hz audio of the wanted length")
    return _to_mono_samples(data)


def write(clip: dict, wav: Path) -> None:
    """The clip's pieces end to end as 16-bit PCM; samples a float source leaves outside full scale are clipped."""
    data = np.concatenate([samples(piece) for piece in clip["pieces"]])
    wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(wav, np.clip(data, -1.0, 32767 / 32768), RATE, subtype="PCM_16")


def build() -> None:
    kept, replayed = screen(), replays()
    table = pinned(f"{VOX}/annotations/asr/asr_en.tsv.gz", SCRATCH / "voxpopuli-sessions/asr_en.tsv.gz",
                   VOX_TABLE_SHA256)
    vox = speeches(table)
    apart = held(kept, vox, replayed)
    pins = {f"{VOX}/annotations/asr/asr_en.tsv.gz": {"sha256": VOX_TABLE_SHA256},
            "@".join(AMI_TEXT[:2]) + ":" + AMI_TEXT[2]: {"sha256": AMI_TEXT_SHA256}}
    cards = {}
    for source in CARDS:
        path = SCRATCH / "cards" / card(source)
        if not path.exists():
            tech.fetch(resolve(*source.split("@"), "README.md"), path)
        cards[path.name] = path.read_bytes()
        pins[f"{source}:README.md"] = {"sha256": sha(cards[path.name])}

    takes, recordings = {}, {}
    plans = {corpus: plan(corpus) for corpus in HUB}
    with ThreadPoolExecutor(max_workers=8) as executor:
        for corpus, (jobs, files) in plans.items():
            takes[corpus] = catalog(jobs, list(executor.map(fetch, jobs)), apart)
            pins.update(files)
    for corpus in ("ls-clean", "ls-other"):
        recordings[corpus] = [recording(run) for run in runs(abutted(takes[corpus]))]
    written = [take for take in vox["train"] if take["text"] and apart.isdisjoint({take["speaker"], take["group"]})]
    recordings["voxpopuli"], files = sessions(written)
    pins.update(files)
    text = pinned(resolve(*AMI_TEXT), SCRATCH / "ami-meetings/text", AMI_TEXT_SHA256).read_text()
    found = runs(stretches(text))
    for corpus in MEETINGS:
        recordings[corpus], files = meetings(corpus, found)
        pins.update(files)
    if sha(json.dumps(pins, sort_keys=True).encode()) != PINS_SHA256:
        raise ValueError(f"source files are {sha(json.dumps(pins, sort_keys=True).encode())}, not the pinned ones")

    chosen = sorted(select(takes, recordings), key=lambda clip: (clip["corpus"], clip["long"], clip["key"]))
    numbers, rows = Counter(), []
    for clip in chosen:
        stem = clip["corpus"] + "-long" * clip["long"]
        clip["name"] = f"{stem}/{numbers[stem]:05d}"
        numbers[stem] += 1
    for clip in sorted(chosen, key=lambda clip: clip["pieces"][0]["file"]):
        write(clip, ROOT / "audio" / f"{clip['name']}.wav")
    for clip in chosen:
        wav, licence = ROOT / "audio" / f"{clip['name']}.wav", NOTICES[clip["corpus"].partition("-")[0]][0]
        rows.append({
            "id": "pool-" + clip["name"].replace("/", "-"), "split": "train", "corpus": clip["corpus"],
            "long": clip["long"], "reference": clip["text"], "source": clip["origin"], "source_id": clip["key"],
            "recording_id": clip["group"], "licence": licence, "audio_path": str(wav),
            "audio_s": sf.info(wav).duration, **_audio_identity(wav),
            **({"speaker_id": clip["speaker"]} if clip["speaker"] else {}),
        })
    for row in rows:
        low, high = LONG_S if row["long"] else SHORT_S
        if not low <= row["audio_s"] <= high:
            raise ValueError(f"{row['id']}: decoded length {row['audio_s']} s is outside {low}-{high} s")
    score.validate_manifest(rows)
    stands = proof(rows, kept, replayed)
    content = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows).encode()
    if sha(content) != MANIFEST_SHA256:
        raise ValueError(f"manifest would be {sha(content)}, not the pinned {MANIFEST_SHA256}")
    provenance = {
        "manifest_sha256": MANIFEST_SHA256,
        "counts": summary(rows),
        "candidates": {
            "utterances": {corpus: len(found) for corpus, found in takes.items()},
            "recordings": {corpus: len(found) for corpus, found in recordings.items()},
        },
        "selection": {
            "seed": SEED, "rows": ROWS, "utterance_s": SHORT_S, "recording_s": LONG_S, "pause_s": PAUSE_S,
            "row_groups": {corpus: hub.groups for corpus, hub in HUB.items()},
            "voxpopuli_sessions": VOX_SESSIONS, "ami_meeting_shards": MEETINGS,
        },
        "disjoint": {**stands, "held_keys": len(apart)},
        "licences": {
            family: {"licence": licence, "text": link, "attribution": attribution, "sources": sources}
            for family, (licence, link, attribution, sources) in NOTICES.items()
        },
        "skipped": SKIPPED,
        "files_sha256": PINS_SHA256,
        "files": pins,
    }
    (ROOT / "licences").mkdir(exist_ok=True)
    for name, notice in cards.items():
        (ROOT / "licences" / name).write_bytes(notice)
    (ROOT / "provenance.json").write_text(json.dumps(provenance, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    (ROOT / "pool.jsonl").write_bytes(content)
    shutil.rmtree(SCRATCH)
    report(rows)


def pooled() -> list[dict]:
    """The rows of the local general pool, refused unless pool.jsonl is the pinned manifest."""
    content = (ROOT / "pool.jsonl").read_bytes()
    if sha(content) != MANIFEST_SHA256:
        raise ValueError(f"pool.jsonl is {sha(content)}, not the pinned {MANIFEST_SHA256}; rebuild with --download")
    return [json.loads(line) for line in content.splitlines()]


def heard(rows: list[dict]) -> None:
    """Refuse a manifest whose WAVs are not the ones it lists, by size and digest."""
    for row in rows:
        if _audio_identity(Path(row["audio_path"])) != {key: row[key] for key in ("audio_bytes", "audio_sha256")}:
            raise ValueError(f"{row['audio_path']} differs from the manifest's size or sha256")


def verify() -> None:
    """The local pool is the pinned one, WAV by WAV, with its record of source files and the providers' cards, and
    still apart from the screen and the replay rows."""
    rows = pooled()
    heard(rows)
    files = json.loads((ROOT / "provenance.json").read_bytes())["files"]
    if sha(json.dumps(files, sort_keys=True).encode()) != PINS_SHA256:
        raise ValueError("provenance.json does not list the pinned source files")
    for source in CARDS:
        if sha((ROOT / "licences" / card(source)).read_bytes()) != files[f"{source}:README.md"]["sha256"]:
            raise ValueError(f"licences/{card(source)} is not the provider's card at the pinned revision")
    proof(rows, screen(), replays())
    report(rows)


def report(rows: list[dict]) -> None:
    for corpus, counts in summary(rows).items():
        print(corpus, *(f"{name}={value}" for name, value in counts.items()))
    print("pool.jsonl", MANIFEST_SHA256)


# Accented and regional English: a second pool of real, labelled speech, with a check of its own.

ACCENT_SCRATCH = Path(".build/agentbench/w5/pool/accents")
CLIP_S, CHECK_S = (1.0, 30.0), 40.0
SPEAKER_S = {  # what one speaker may give: 15 minutes, less where one accent has very many speakers
    "slr70": 900, "slr83": 900, ("slr83", "Southern English"): 480, "vctk": 900, "edacc": 900, "nchlt": 90,
    "speechocean762": 900,
}
ACCENT_SHA256 = {
    "accents": "429107b4150130bb36059a825152709a08c2d32aedd36d87156131786f2af43d",
    "accents-check": "e70f79739e092887c1e3b8d2309ed06492323bd936d2e2eed13e3c510f33b97d",
}
WORDLESS = re.compile(r"<[^>]*>|\[[^\]]*\]")  # EdAcc's noise tags and NCHLT's bracketed marks
EXTRA = ("recording_id", "gender", "region", "l1", "raw_accent")  # what a source says beyond the accent
OPENSLR = "https://www.openslr.org/resources"
DATASHARE = "https://datashare.ed.ac.uk/server/api/core/bitstreams"


@cache
def archive(file: str) -> zipfile.ZipFile:
    return zipfile.ZipFile(file)


def lasting(info) -> float:
    """How long audio lasts once it is at 16 kHz: tech.pcm16 keeps one sample in every `factor`, rounding up."""
    return -(-info.frames * RATE // info.samplerate) / RATE


def timed(clips: list[dict]) -> list[dict]:
    """Clips that name a member of a zip archive, each with its length read from the member's header."""

    def length(clip: dict) -> dict:
        with archive(clip["file"]).open(clip["member"]) as handle:
            return {**clip, "seconds": lasting(sf.info(handle))}

    with ThreadPoolExecutor(max_workers=8) as executor:
        return list(executor.map(length, clips))


def tabled(files: list[Path], take: Callable[[dict], dict | None]) -> list[dict]:
    """The rows of parquet files that `take` keeps, each with its length and the row group and row of its audio."""

    def read(place: tuple[Path, int, int]) -> list[dict]:
        file, group, first = place
        found = []
        for row, values in enumerate(pq.ParquetFile(file).read_row_group(group).to_pylist()):
            audio = values.pop("audio")
            if clip := take({**values, "path": audio["path"]}):
                seconds = lasting(sf.info(io.BytesIO(audio["bytes"])))
                found.append({**clip, "file": str(file), "group": group, "row": row, "index": first + row,
                              "seconds": seconds})
        return found

    places = []
    for file in files:
        footer = pq.ParquetFile(file).metadata
        sizes = [footer.row_group(group).num_rows for group in range(footer.num_row_groups)]
        places += [(file, group, sum(sizes[:group])) for group in range(len(sizes))]
    with ThreadPoolExecutor(max_workers=8) as executor:
        return [clip for found in executor.map(read, places) for clip in found]


def nigerian(root: Path) -> list[dict]:
    """OpenSLR 70, one accent. A file id's first two fields name the speaker."""
    clips = []
    for sex in ("female", "male"):
        for line in (root / f"line_index_{sex}.tsv").read_text(encoding="utf-8").splitlines():
            key, text = line.split("\t")
            clips.append({
                "key": key, "speaker": "slr70:" + key.rpartition("_")[0], "accent": "Nigerian English", "gender": sex,
                "text": text, "file": str(root / f"en_ng_{sex}.zip"), "member": f"{key}.wav",
            })
    return timed(clips)


def british(root: Path) -> list[dict]:
    """OpenSLR 83. A file id starts with its dialect set and the speaker's sex; its first two fields name the speaker,
    whose number alone recurs across sets."""
    sets = {"ir": "Irish", "mi": "Midlands", "no": "Northern", "sc": "Scottish", "so": "Southern", "we": "Welsh"}
    clips = []
    for line in (root / "line_index_all.csv").read_text(encoding="utf-8").splitlines():
        _, key, text = line.split(", ", 2)
        dialect, sex = sets[key[:2]], {"f": "female", "m": "male"}[key[2]]
        clips.append({
            "key": key, "speaker": "slr83:" + key.rpartition("_")[0], "accent": f"{dialect} English", "gender": sex,
            "text": text, "file": str(root / f"{dialect.lower()}_english_{sex}.zip"), "member": f"{key}.wav",
        })
    return timed(clips)


def vctk(root: Path) -> list[dict]:
    """VCTK 0.92: the first microphone of every utterance that has a transcript, which leaves out p315, whose texts
    were lost. speaker-info.txt gives the accent, then a region of several words and sometimes a remark in brackets."""
    file = str(root / "VCTK-Corpus-0.92.zip")
    names, people = set(archive(file).namelist()), {}
    for line in archive(file).read("speaker-info.txt").decode().splitlines()[1:]:
        speaker, _, sex, accent, *region = re.sub(r"\(.*\)", "", line).split()
        people[speaker] = {"accent": accent, "gender": {"F": "female", "M": "male"}[sex], "region": " ".join(region)}
    clips = []
    for name in sorted(names):
        key, member = Path(name).stem, f"wav48_silence_trimmed/{Path(name).parent.name}/{Path(name).stem}_mic1.flac"
        if name.startswith("txt/") and name.endswith(".txt") and member in names:
            speaker = people[key.partition("_")[0]]
            clips.append({
                "key": key, "speaker": "vctk:" + key.partition("_")[0], "accent": speaker["accent"],
                "gender": speaker["gender"], **({"region": speaker["region"]} if speaker["region"] else {}),
                "text": archive(file).read(name).decode().strip(), "file": file, "member": member,
            })
    return timed(clips)


def edacc(root: Path) -> list[dict]:
    """EdAcc: dev and test segments that hold a word. The two speakers of a conversation share a recording; the
    accent is the corpus linguist's label, raw_accent the speaker's own words."""

    def take(row: dict) -> dict | None:
        if WORDLESS.sub("", row["text"]).strip():
            return {
                "key": Path(row["path"]).stem, "speaker": "edacc:" + row["speaker"],
                "recording_id": "edacc:" + row["speaker"].rpartition("-")[0], "accent": row["accent"],
                "text": row["text"], "gender": row["gender"], "l1": row["l1"], "raw_accent": row["raw_accent"],
            }

    return tabled(sorted(root.glob("*.parquet")), take)


def south_african(root: Path) -> list[dict]:
    """NCHLT English, one accent: the recordings of both suites whose transcript carries no bracketed mark."""
    file = str(root / "nchlt.speech.corpus.eng_1.zip")
    clips = []
    for suite in ("trn", "tst"):
        listed = ElementTree.fromstring(archive(file).read(f"nchlt_eng/transcriptions/nchlt_eng.{suite}.xml"))
        for speaker in listed.iter("speaker"):
            for recording in speaker.iter("recording"):
                if not WORDLESS.search(text := recording.findtext("orth")):
                    clips.append({
                        "key": Path(recording.get("audio")).stem, "speaker": f"nchlt:{speaker.get('id')}",
                        "accent": "South African English", "gender": speaker.get("gender"), "text": text,
                        "file": file, "member": recording.get("audio"),
                    })
    return timed(clips)


def mandarin(root: Path) -> list[dict]:
    """speechocean762, one accent: adults' sentences that the five experts scored complete and at least
    understandable, an accuracy of 5 or more of 10. The speakers' mother tongue is Mandarin."""

    def take(row: dict) -> dict | None:
        if row["age"] >= 18 and row["accuracy"] >= 5 and row["completeness"] == 10:
            return {
                "key": Path(row["path"]).stem, "speaker": f"speechocean762:{row['speaker']}", "accent": "Mandarin",
                "gender": {"f": "female", "m": "male"}[row["gender"]], "text": row["text"],
            }

    return tabled(sorted(root.glob("*.parquet")), take)


class Accented(NamedTuple):
    """One accented corpus: its licence as its own notice states it, the notices kept beside the pool, the credit it
    asks for with the changes made, the files fetched with their pins, and how its utterances are listed."""

    licence: str
    notices: tuple[str, ...]  # fetched files, or members of a fetched zip as file#member
    attribution: str
    files: dict[str, tuple[str, str]]  # name in scratch: (URL, SHA-256)
    listed: Callable[[Path], list[dict]]


def under(base: str, pins: dict[str, str]) -> dict[str, tuple[str, str]]:
    """Files that keep their names under one base URL, each with its pinned SHA-256."""
    return {name: (f"{base}/{name}", digest) for name, digest in pins.items()}


EDACC = resolve("edinburghcstr/edacc", "d9ae7bd344f0562b766ec93ee5ce8f2f9568ce66", "data")
SPEECHOCEAN = resolve("mispeech/speechocean762", "06385584fad212b26134c656fdd3ccf9f093f33e", "data")
ACCENTED = {
    "slr70": Accented(
        "CC-BY-SA-4.0", ("LICENSE",),
        "Crowdsourced high-quality Nigerian English speech data set, Copyright 2018, 2019 Google, Inc., "
        "https://www.openslr.org/70/, under CC BY-SA 4.0. Changes: utterances of 1-30 s selected and resampled from "
        "48 kHz to 16 kHz 16-bit PCM WAV; transcripts unchanged.",
        under(f"{OPENSLR}/70", {
            "LICENSE": "bae5ccc863235f984a52c07d011e48a86c0c12f923be2dedd8624c7abdc22c6c",
            "line_index_female.tsv": "618c611f9d7b189602927e7ed534f19ad0a8f75e59c0a2bf465acbbb9a11ddda",
            "line_index_male.tsv": "1fcfc8aab97ab1b87d0d9aecd255decd76222fcc9d17f45c4430ccc529a67684",
            "en_ng_female.zip": "e840afea824c9075db8c7d574e993837c6a4861fd0ff0275c4cc223aa00a785c",
            "en_ng_male.zip": "f619d09d5ffdf0d4044ef1d57585eeaa50c0cbf08844782a9dd08f56ea9e567f",
        }),
        nigerian,
    ),
    "slr83": Accented(
        "CC-BY-SA-4.0", ("LICENSE", "dialect_info.txt"),
        "Open-source Multi-speaker Corpora of the English Accents in the British Isles, Demirsahin, Kjartansson, "
        "Gutkin and Rivera, LREC 2020, Copyright 2018, 2019 Google, Inc., https://www.openslr.org/83/, under "
        "CC BY-SA 4.0. Changes: utterances of 1-30 s selected and resampled from 48 kHz to 16 kHz 16-bit PCM WAV; "
        "transcripts unchanged.",
        under(f"{OPENSLR}/83", {
            "LICENSE": "bae5ccc863235f984a52c07d011e48a86c0c12f923be2dedd8624c7abdc22c6c",
            "dialect_info.txt": "d6df377ffa2883b847c978991602aec93eaa29ed41754f29fa59522e682ae3bc",
            "line_index_all.csv": "c4edc0328629278b1ba4288eec8615ba2bdff43137c88823629a56171a404da3",
            "irish_english_male.zip": "2e5dbae4cc27e0e24e21f21c8e7464d219feb703f5fee3e567de6561a05024ed",
            "midlands_english_female.zip": "aa1083a319e52d658b85c162905ec27cdf2ac6d5645b4caeab05a385a2c8a37f",
            "midlands_english_male.zip": "8192c7a0626eb742f9999e63162289f8f9a86c9cb49ef68298dc7f624acaebcf",
            "northern_english_female.zip": "22b6229d08481e7605b028185dc55dccd0611db428854f2d485d9ff34395a65c",
            "northern_english_male.zip": "b627d500d1b2e3c4921fb6d91338ead7b972f67c1c2f0babb300e0ef844c7248",
            "scottish_english_female.zip": "2dbe5545a7ab87112c7730086586f738ec4f42171f7738628ba084ed4ba15ccb",
            "scottish_english_male.zip": "c7d2d9cd581c48a8323f6cc3886d879e2e7aca5931d98228e07d07b350d9f9a9",
            "southern_english_female.zip": "e0a2e8e64b9efdbd7bae5cdf33ac8b81db495b499c9d40da0a7d7842e42b1e76",
            "southern_english_male.zip": "788b1c59fb5713b0e1efebc02b7aa1b55182b21955493b299b9941c70a878cad",
            "welsh_english_female.zip": "3c2465b9618e33f42c7d2ee753b54ae593714e758e236efcdd56c14c5bd89f1d",
            "welsh_english_male.zip": "eaf8de0f8872bb647d5c159bb33713cfd58966bd59d733f5f399793778ea5058",
        }),
        british,
    ),
    "vctk": Accented(
        "CC-BY-4.0", ("license_text.txt", "README.txt"),
        "CSTR VCTK Corpus: English Multi-speaker Corpus for CSTR Voice Cloning Toolkit (version 0.92), Veaux, "
        "Yamagishi and MacDonald, The Centre for Speech Technology Research, University of Edinburgh, "
        "https://doi.org/10.7488/ds/2645, under CC BY 4.0. Changes: first-microphone recordings of 1-30 s selected "
        "and resampled from 48 kHz FLAC to 16 kHz 16-bit PCM WAV; transcripts trimmed of surrounding whitespace.",
        {
            "license_text.txt": (f"{DATASHARE}/956a1688-0b59-428c-8a2f-10837433dde3/content",
                                 "b34e17103bfb246f2549fc82a279e6ba28834e0cb42f76a92efc14b72e3a3723"),
            "README.txt": (f"{DATASHARE}/bb7edd96-5d96-4c0e-8989-1e45597e7b72/content",
                           "ba814954324641403096c224e20061f80819d50dcde6b98dd253dc8c21395d44"),
            "VCTK-Corpus-0.92.zip": (f"{DATASHARE}/535f4286-e54c-4038-838c-a02285e32cb2/content",
                                     "f96258be9fdc2cbff6559541aae7ea4f59df3fcaf5cf963aae5ca647357e359c"),
        },
        vctk,
    ),
    "edacc": Accented(
        "CC-BY-SA-4.0", ("CC_BY_SA_license_text.txt", "README.txt"),
        "The Edinburgh International Accents of English Corpus, Sanabria, Bogoychev, Markl, Carmantini, Klejch and "
        "Bell, ICASSP 2023, https://doi.org/10.7488/ds/7914, its segments from "
        "https://huggingface.co/datasets/edinburghcstr/edacc, under CC BY-SA 4.0. Changes: dev and test segments of "
        "1-30 s selected and resampled from 32 kHz to 16 kHz 16-bit PCM WAV; transcripts unchanged.",
        {
            "CC_BY_SA_license_text.txt": (f"{DATASHARE}/bc7c247e-ae85-41cc-91a8-a1af06f4da29/content",
                                          "91c890d4600012d36bcba52209f129b66613c5186507873bbe639118113c919c"),
            "README.txt": (f"{DATASHARE}/23371402-f1d6-46f3-b5d8-9104f207f83a/content",
                           "75c4f0c7e0921d01f0c9b97b30f1346c7a5568ee3e222f6925442d8b1fc050fb"),
            **under(EDACC, {
                "test-00000-of-00010-f0aceb1ca4406ff1.parquet":
                    "1aeffcba6a8a77b7b2c0be70fa7a30fa437f8a5705b02d1d5cab2932d76af767",
                "test-00001-of-00010-856b016d9d438ff3.parquet":
                    "3bbfdd17383d39ffb90f0f28079b9150618312da73f82c4125ad7fbf731d087c",
                "test-00002-of-00010-2b021baedb4deb8a.parquet":
                    "c165a89a35511863acf301fbca747a92b44a2694a344ebf3edc0586de337ba26",
                "test-00003-of-00010-4de275e704375a02.parquet":
                    "ca21548f35f7a0c6320ddda70795dd22f5c7ffe5484e381bfb6c0b899dbecde9",
                "test-00004-of-00010-806407c9bc68112a.parquet":
                    "923dde356508439b93babc65940567d80915ffe34d6fed8dad23e09931388320",
                "test-00005-of-00010-9c97c4c4c8d01f82.parquet":
                    "5ac07084e88f5acbf3564ed4824bd09cc8bd94f625d0945583317b258f6dc0d4",
                "test-00006-of-00010-cc4648d0f66f65a4.parquet":
                    "e04f9147c20671e023b9ec52f282e36e3f0702a842a8764c99b9082262c108a2",
                "test-00007-of-00010-ea5ed4464ecff3c9.parquet":
                    "77a3b90cfe5a07b3037314e382736c50bd79fc50a2e21850978e8f63c7e45f15",
                "test-00008-of-00010-d1aa19b51ad423da.parquet":
                    "9056bf79642ea7ef6044486b44a2e087cc2b2640bba50dde9f922882d8551598",
                "test-00009-of-00010-648ce5002d124496.parquet":
                    "4878c2f93d395f3fdc44d8d09e45032c44204f238458a05631e06226531f4a71",
                "validation-00000-of-00006-17ec18f4d1c3d587.parquet":
                    "20644a158cebbf3bad980719bc4aae2226d88dfe270d13785f76bb0ade86f899",
                "validation-00001-of-00006-6f3978e4f6163671.parquet":
                    "c0e2335bd3e992d7fd3b371de9c1b90778337f7ecd0b90f4f6986b68e225c3fe",
                "validation-00002-of-00006-5a1d86079a8c9228.parquet":
                    "7eb542898afb1239fc2cdc7a751b192ceff47ba52f8ed50fba79fbc370407692",
                "validation-00003-of-00006-b26008b096562d41.parquet":
                    "03c26e00c5e921d8316301a1088723e217e3f85c860f454565358e5bf27a01bf",
                "validation-00004-of-00006-8cad96ca1a653334.parquet":
                    "aaab611405faacf6ea737f824ebd032e150c7b0d61fb2a9f7f9f82c42ba0cc3a",
                "validation-00005-of-00006-976f2f011d30d486.parquet":
                    "64354f3e802541733dbca0a6d7c1f0949bb3ccf2b58ae863e9cc87c3e4450b7b",
            }),
        },
        edacc,
    ),
    "nchlt": Accented(
        "CC-BY-3.0", ("nchlt.speech.corpus.eng_1.zip#nchlt_eng/LICENSE.txt",),
        "NCHLT Speech Corpus, English, Barnard, Davel, van Heerden, de Wet and Badenhorst, SLTU 2014, "
        "https://hdl.handle.net/20.500.12185/274, attributed as its licence asks to the Department of Arts and "
        "Culture of the government of the Republic of South Africa (DAC), Council for Scientific and Industrial "
        "Research (CSIR) and North-West University (NWU), under CC BY 3.0 Unported. Changes: recordings of 1-30 s "
        "selected and rewritten as WAV files; transcripts unchanged.",
        {"nchlt.speech.corpus.eng_1.zip": (
            "https://repo.sadilar.org/server/api/core/bitstreams/b18e11bc-7b45-4685-a584-1cead35fe347/content",
            "116324de4bf71914b0a2f4c956e35c6f68eef2e66db72094dc9090f798c3d5a5",
        )},
        south_african,
    ),
    "speechocean762": Accented(
        "CC-BY-4.0", ("README.md",),
        "speechocean762: An Open-Source Non-native English Speech Corpus For Pronunciation Assessment, Zhang et al., "
        "Interspeech 2021, https://www.openslr.org/101/, which states CC BY 4.0, from the authors' "
        "https://huggingface.co/datasets/mispeech/speechocean762, whose card states Apache-2.0 and free download for "
        "commercial and non-commercial purposes. Changes: adult speakers' sentences of 1-30 s selected by the "
        "experts' scores and rewritten as WAV files; transcripts unchanged.",
        {
            "README.md": (SPEECHOCEAN.rpartition("/")[0] + "/README.md",
                          "a79be577851019d3a4fefb13da92e808bb6b951cd3b6f804859575fbd0d02726"),
            **under(SPEECHOCEAN, {
                "test-00000-of-00001.parquet": "c951056c8bbc52f776b571c0d02f46b6753f49774a8526f130fcf89400736e98",
                "train-00000-of-00001.parquet": "b06fe00f49d2c02c7239677714c68502706e914e029bc01d8e8c6c52416326a7",
            }),
        },
        mandarin,
    ),
}
REJECTED = {
    "CMU ARCTIC": "festvox.org did not answer, so its licence could not be read",
    "L2-ARCTIC, AfriSpeech-200, Speech Accent Archive, TED-LIUM, SautiDB-Naija, CORAAL": "non-commercial or "
                                                                                          "no-derivatives licences",
    "Common Voice and sets cut from it (GLOBE, CommonAccent, benjaminogbonna/nigerian_accented_english_dataset)":
        "a test corpus of the screen",
    "Earnings-22": "a test corpus of the screen",
    "Svarah, Hebrish/Irish-English-Sentences, cdli/kenyan_english_nonstandard_speech": "gated on Hugging Face",
    "Sonos Voice Control Bias Assessment Dataset": "research use only, behind a request form",
    "Krisp-AI/Accented-English-Benchmark-Dataset": "states no licence",
    "SPRINGLab/IndicTTS-English": "no speaker or accent labels and no licence on the mirror; the source asks for a "
                                  "registration",
    "NPTEL2020 Indian English": "no speaker labels, so a speaker can be neither capped nor held out",
    "liva-ai/accented-english-asr": "under a thousand 60-second multi-speaker samples of a commercial set",
    "VoxPopuli accented English": "its transcripts read as machine output, with words and names visibly "
                                  "misrecognized, and its speakers are those of the screen's VoxPopuli test split",
}


def share(speakers: int) -> int:
    """How many of an accent's speakers the check takes: none of an only speaker, one, or two of twelve or more."""
    return (speakers > 1) + (speakers >= 12)


def held_out(clips: list[dict]) -> set[str]:
    """Speakers the check keeps out of training. Accents are visited in seeded order, and each takes its share of its
    speakers in seeded order together with everyone recorded with them. A speaker is passed over when taking their
    company would leave an accent nobody to train on."""
    accents, company = defaultdict(set), defaultdict(set)
    for clip in clips:
        accents[clip["corpus"], clip["accent"]].add(clip["speaker"])
        company[clip.get("recording_id", clip["speaker"])].add(clip["speaker"])
    home = {speaker: group for group, speakers in accents.items() for speaker in speakers}
    together = defaultdict(set)
    for speakers in company.values():
        for speaker in speakers:
            together[speaker] |= speakers
    out = set()
    for group in sorted(accents, key=lambda group: order("/".join(group))):
        for speaker in sorted(accents[group], key=order):
            if len(accents[group] & out) >= share(len(accents[group])):
                break
            party = together[speaker]
            if all(accents[home[one]] - out - party for one in party):
                out |= party
    return out


def capped(clips: list[dict], limit: Callable[[dict], float]) -> list[dict]:
    """Each speaker's clips in seeded order, every one that still fits within what `limit` allows the speaker."""
    spent, chosen = Counter(), []
    for clip in sorted(clips, key=lambda clip: order(clip["id"])):
        if spent[clip["speaker"]] + clip["seconds"] <= limit(clip):
            spent[clip["speaker"]] += clip["seconds"]
            chosen.append(clip)
    return chosen


def distinct(manifests: dict[str, list[dict]], others: set[str]) -> dict[str, int]:
    """What the accent manifests share or exceed that they must not; they stand only if every count is zero. The
    others are the audio digests of the screen and the general pool, whose corpora these do not draw on."""

    def named(rows: list[dict]) -> set[str]:
        return {key for row in rows for key in (row["speaker_id"], row.get("recording_id"))} - {None}

    train, check = manifests["accents"], manifests["accents-check"]
    rows, frames = train + check, Counter()
    for row in rows:
        frames[row["speaker_id"]] += round(row["audio_s"] * RATE)
    digests = [row["audio_sha256"] for row in rows]
    return {
        "check_speakers_or_recordings_in_training": len(named(check) & named(train)),
        "audio_sha256_in_screen_or_general_pool": len(set(digests) & others),
        "audio_sha256_repeated": len(digests) - len(set(digests)),
        "clips_outside_1_30_s": sum(not CLIP_S[0] <= row["audio_s"] <= CLIP_S[1] for row in rows),
        "speakers_over_15_minutes": sum(spent > 900 * RATE for spent in frames.values()),
        "rows_in_the_wrong_split": sum(row["split"] != "train" for row in train)
        + sum(row["split"] != "check" for row in check),
    }


def tally(rows: list[dict]) -> dict:
    """Clips, hours and speakers in total, per corpus, and per accent within a corpus."""

    def count(part: list[dict]) -> dict:
        return {"clips": len(part), "hours": round(sum(row["audio_s"] for row in part) / 3600, 2),
                "speakers": len({row["speaker_id"] for row in part})}

    counts = {"total": count(rows)}
    for corpus in sorted({row["corpus"] for row in rows}):
        part = [row for row in rows if row["corpus"] == corpus]
        accents = sorted({row["accent"] for row in part})
        counts[corpus] = {**count(part),
                          "accents": {accent: count([row for row in part if row["accent"] == accent])
                                      for accent in accents}}
    return counts


def batches(clips: list[dict]) -> list[list[dict]]:
    """Clips grouped for one worker each: a parquet row group, read once, or 256 neighbours in a zip archive."""
    placed = sorted(clips, key=lambda clip: (clip["file"], clip.get("group", 0), clip.get("row", clip.get("member"))))
    return [[clip for _, clip in batch] for _, batch in groupby(
        enumerate(placed), lambda item: (item[1]["file"], item[1].get("group", item[0] // 256))
    )]


def render(batch: list[dict]) -> None:
    """Write a batch's clips as 16 kHz mono PCM16 WAVs, leaving those already written. tech.pcm16 low-passes and
    decimates 48 and 32 kHz in exact integer arithmetic, so a WAV is the same on any machine."""
    column = None
    for clip in batch:
        wav = Path(clip["wav"])
        if wav.exists():
            continue
        if "member" in clip:
            raw = archive(clip["file"]).read(clip["member"])
        else:
            if column is None:
                column = pq.ParquetFile(clip["file"]).read_row_group(clip["group"], columns=["audio"])["audio"]
            raw = column[clip["row"]]["bytes"].as_py()
        wav.parent.mkdir(parents=True, exist_ok=True)
        part = wav.with_name(wav.name + ".part")
        sf.write(part, tech.pcm16(*sf.read(io.BytesIO(raw), dtype="int32")), RATE, subtype="PCM_16", format="WAV")
        part.replace(wav)


def accent_row(clip: dict, split: str) -> dict:
    """A manifest row. The WAV must last exactly as long as the selection counted from the source's header."""
    wav = Path(clip["wav"])
    if (seconds := sf.info(wav).duration) != clip["seconds"]:
        raise ValueError(f"{wav} lasts {seconds} s where its source promised {clip['seconds']} s")
    return {
        "id": f"accents-{clip['id']}", "split": split, "corpus": clip["corpus"], "accent": clip["accent"],
        "reference": clip["text"], "source": clip["origin"], "source_id": clip["key"], "speaker_id": clip["speaker"],
        "licence": ACCENTED[clip["corpus"]].licence, "audio_path": str(wav), "audio_s": seconds,
        **_audio_identity(wav), **{field: clip[field] for field in EXTRA if field in clip},
    }


def gathered() -> list[dict]:
    """Every corpus's clips of 1-30 s from the fetched, pinned files, each with its place in the pool."""
    wanted = [(url, ACCENT_SCRATCH / corpus / name, digest)
              for corpus, source in ACCENTED.items() for name, (url, digest) in source.files.items()]
    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(lambda file: pinned(*file), wanted))
    clips = []
    for corpus, source in ACCENTED.items():
        root = ACCENT_SCRATCH / corpus
        urls = {str(root / name): url for name, (url, _) in source.files.items()}
        for clip in source.listed(root):
            if CLIP_S[0] <= clip["seconds"] <= CLIP_S[1]:
                name = re.sub(r"[^0-9A-Za-z_.-]", "-", clip["key"])
                clips.append({
                    **clip, "corpus": corpus, "id": f"{corpus}-{name}",
                    "origin": f"{urls[clip['file']]}#{clip.get('member', clip.get('index'))}",
                    "wav": str(ROOT / "audio" / corpus / f"{name}.wav"),
                })
    return clips


def parted(clips: list[dict]) -> dict[str, tuple[str, list[dict]]]:
    """The clips to adapt on and the clips to measure with, each within what its speaker may give."""
    out = held_out(clips)
    return {
        "accents": ("train", capped(
            [clip for clip in clips if clip["speaker"] not in out],
            lambda clip: SPEAKER_S.get((clip["corpus"], clip["accent"]), SPEAKER_S[clip["corpus"]]),
        )),
        "accents-check": ("check", capped([clip for clip in clips if clip["speaker"] in out], lambda clip: CHECK_S)),
    }


def elsewhere() -> set[str]:
    """The audio digests of the screen and of the general pool."""
    return {row["audio_sha256"] for row in (*screen(), *pooled())}


def build_accents() -> None:
    clips = gathered()
    parts = parted(clips)
    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(render, batches([clip for _, part in parts.values() for clip in part])))
    manifests = {name: [accent_row(clip, split) for clip in sorted(part, key=lambda clip: clip["id"])]
                 for name, (split, part) in parts.items()}
    for rows in manifests.values():
        score.validate_manifest(rows)
    shared = distinct(manifests, elsewhere())
    if any(shared.values()):
        raise ValueError(f"the accent manifests are not distinct: {shared}")
    contents = {name: "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows).encode()
                for name, rows in manifests.items()}
    digests = {name: sha(content) for name, content in contents.items()}
    if digests != ACCENT_SHA256:
        raise ValueError(f"manifests would be {digests}, not the pinned {ACCENT_SHA256}")
    notices = {}
    for corpus, source in ACCENTED.items():
        for notice in source.notices:
            file, _, member = notice.partition("#")
            path = ACCENT_SCRATCH / corpus / file
            notices[f"{corpus}-{Path(member or file).name}"] = (
                archive(str(path)).read(member) if member else path.read_bytes()
            )
    trained = {(row["corpus"], row["accent"]) for row in manifests["accents"]}
    checked = {(row["corpus"], row["accent"]) for row in manifests["accents-check"]}
    provenance = {
        "manifest_sha256": digests,
        "counts": {name: tally(rows) for name, rows in manifests.items()},
        "candidates": tally([
            {"corpus": clip["corpus"], "accent": clip["accent"], "speaker_id": clip["speaker"],
             "audio_s": clip["seconds"]} for clip in clips
        ]),
        "selection": {
            "seed": SEED, "clip_s": CLIP_S, "check_s": CHECK_S,
            "check_speakers": sorted({row["speaker_id"] for row in manifests["accents-check"]}),
            "speaker_s": {"/".join(key) if isinstance(key, tuple) else key: value for key, value in SPEAKER_S.items()},
            "accents_without_check": sorted("/".join(group) for group in trained - checked),
        },
        "disjoint": {
            "screen": str(regression.SCREEN / "speech.manifest.jsonl"), "screen_sha256": SCREEN_SHA256,
            "general_pool_sha256": MANIFEST_SHA256, "shared": shared,
        },
        "sources": {
            corpus: {
                "licence": source.licence, "attribution": source.attribution,
                "notices": {name: sha(notices[name]) for name in notices if name.startswith(f"{corpus}-")},
                "files": {name: {"url": url, "sha256": digest} for name, (url, digest) in source.files.items()},
            }
            for corpus, source in ACCENTED.items()
        },
        "rejected": REJECTED,
    }
    (ROOT / "licences/accents").mkdir(parents=True, exist_ok=True)
    for name, notice in notices.items():
        (ROOT / "licences/accents" / name).write_bytes(notice)
    (ROOT / "accents-provenance.json").write_text(
        json.dumps(provenance, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    )
    for name, content in contents.items():
        (ROOT / f"{name}.jsonl").write_bytes(content)
    shutil.rmtree(ACCENT_SCRATCH)
    report_accents(manifests)


def verify_accents() -> None:
    """The local accent manifests are the pinned ones, WAV by WAV, with the notices their record lists, and still
    distinct from each other, the screen and the general pool."""
    manifests = {}
    for name, digest in ACCENT_SHA256.items():
        content = (ROOT / f"{name}.jsonl").read_bytes()
        if sha(content) != digest:
            raise ValueError(f"{name}.jsonl is {sha(content)}, not the pinned {digest}; rebuild with --download")
        manifests[name] = [json.loads(line) for line in content.splitlines()]
        heard(manifests[name])
    record = json.loads((ROOT / "accents-provenance.json").read_bytes())
    for corpus, source in ACCENTED.items():
        if record["sources"][corpus]["files"] != {
            name: {"url": url, "sha256": digest} for name, (url, digest) in source.files.items()
        }:
            raise ValueError(f"accents-provenance.json does not list the pinned files of {corpus}")
        for name, digest in record["sources"][corpus]["notices"].items():
            if sha((ROOT / "licences/accents" / name).read_bytes()) != digest:
                raise ValueError(f"licences/accents/{name} is not the notice the record lists")
    shared = distinct(manifests, elsewhere())
    if any(shared.values()):
        raise ValueError(f"the accent manifests are not distinct: {shared}")
    report_accents(manifests)


def report_accents(manifests: dict[str, list[dict]]) -> None:
    for name, rows in manifests.items():
        for corpus, counts in tally(rows).items():
            print(name, corpus, *(f"{key}={counts[key]}" for key in ("clips", "hours", "speakers")))
            for accent, part in counts.get("accents", {}).items():
                print(name, f"{corpus}/{accent}", *(f"{key}={value}" for key, value in part.items()))
        print(f"{name}.jsonl", ACCENT_SHA256[name])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--download", action="store_true", help="fetch the pinned sources and build")
    parser.add_argument("--accents", action="store_true", help="the accented pool and its check, not the general pool")
    args = parser.parse_args()
    {(False, False): verify, (False, True): build, (True, False): verify_accents, (True, True): build_accents}[
        args.accents, args.download
    ]()
