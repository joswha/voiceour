"""Lock W7's general-speech instrument without selecting clips, running ASR or exposing references.

From the repository root, run `exclusions FILE` on the existing public manifests. Move only that
hash index to the machine with the test cache. There, `acquire CACHE` downloads the unrestricted
test partitions, and `audit CACHE FILE` checks the inventory and measures eligibility without a
seed. `draw` is separate and requires a frozen, qualifying December result. Never use these test
partitions for development or training. See qualification_sources.json for licences and revisions.
"""

import argparse
import hashlib
import json
import re
import shutil
import tempfile
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.json as pj
import pyarrow.parquet as pq

PINS = Path(__file__).with_name("qualification_sources.json")
PINS_SHA256 = "8474739d5b7f088bda41d36978f1d47f1c64e89f5625a5c577f45462eb7b6d02"
_pins = PINS.read_bytes()
if hashlib.sha256(_pins).hexdigest() != PINS_SHA256:
    raise ValueError("unrecognized test or exclusion inventory")
INVENTORY = json.loads(_pins)
CORPORA = INVENTORY["corpora"]
REPOS = INVENTORY["repositories"]
ROWS = 200
(SCREEN_SHA256,) = INVENTORY["manifests"]["screen"].values()
EXCLUSIONS_SHA256 = "9f60f152a2bfec6c183f8af75ade79cfa71a6962e5ef59a64ccceefa0c0e4425"
CV_PROXY_SHA256 = "fa0885d8bc6601b6fd4dc9b06853bdaa61ac416055f978d09804df2db070a04b"
FIELDS = ("position", "source", "speaker", "recording", "audio", "prompt")
EMPTY_PROMPT = hashlib.sha256(b"").hexdigest()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(path: Path, expected: str) -> Path:
    if sha(path) != expected:
        raise ValueError(f"SHA-256 mismatch: {path.name}")
    return path


def acquire(root: Path, repo: str, name: str, expected: str, download: bool) -> Path:
    path = root / repo / name
    if path.exists() or not download:
        return checked(path, expected)
    source = REPOS[repo]
    url = f"https://huggingface.co/datasets/{source['repo']}/resolve/{source['revision']}/{name}"
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(path.suffix + ".part")
    with part.open("xb") as stream:
        try:
            with urllib.request.urlopen(url, timeout=90) as response:
                shutil.copyfileobj(response, stream, 1 << 20)
            stream.flush()
            checked(part, expected).rename(path)
        finally:
            part.unlink(missing_ok=True)
    return path


def sources(cache: Path, download: bool = False, licensed: Path | None = None) -> dict[str, list[Path]]:
    """The card's §Access applies even to identical shards on publicly accessible mirrors."""
    for key, repo in REPOS.items():
        acquire(cache, key, "README.md", repo["readme_sha256"], download)
    files = {}
    for label, spec in CORPORA.items():
        restricted = "terms" in spec
        if restricted and licensed is None:
            continue
        if restricted and not (licensed / f"{label}.approval").stat().st_size:
            raise ValueError(f"{label} needs documented prior approval")
        files[label] = []
        for i, (size, pin) in enumerate(spec["shards"]):
            name = f"{spec['prefix']}-{i:05d}-of-{len(spec['shards']):05d}.parquet"
            path = acquire(licensed if restricted else cache, spec["repo"], name, pin, download and not restricted)
            if path.stat().st_size != size:
                raise ValueError(f"unexpected size: {name}")
            files[label].append(path)
        if download:
            print(label, len(files[label]), "verified shards", flush=True)
    return files


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def prompt(value: bytes) -> str:
    """Opaque whole-utterance fingerprint, ignoring ASCII case, punctuation, non-ASCII and spaces.

    The English-only fold deliberately over-excludes; it is not WER normalization or fuzzy matching.
    No Python string is ever constructed from a reference.
    """
    return digest(re.sub(rb"[^a-z0-9]", b"", value.lower()))


def position(label: str, index: int) -> str:
    return digest(f"{label}:{index}".encode())


def identity(label: str, key: bytes) -> tuple[str | None, str | None, str | None]:
    """Clip (sentence for FLEURS), speaker and recording, in the training pool's namespaces."""
    namespace = b"librispeech" if label.startswith("ls-") else label.encode()
    prefix = namespace + b":"
    source = digest(prefix + key)
    if label.startswith("ls-"):
        speaker, chapter, _ = key.split(b"-")
        return source, digest(prefix + speaker), digest(prefix + speaker + b"-" + chapter)
    if label == "ami":
        _, meeting, _, speaker, *_ = key.split(b"_")
        return source, digest(prefix + speaker), digest(prefix + meeting)
    if label == "common-voice":  # id names a contributor, not a clip
        return None, source, None
    if label == "fleurs":
        return source, None, None
    if label == "voxpopuli":
        recording = key.rpartition(b"_")[0]
    elif label == "gigaspeech":
        recording = key.partition(b"_")[0]
    else:
        recording = key.partition(b"/")[0]
    return source, None, digest(prefix + recording)


def manifest_rows(path: Path, fields: list[str]):
    # Read JSON string fields as binary buffers, including escaped characters; never json.loads a row.
    schema = pa.schema([(name, pa.binary()) for name in fields])
    with pj.open_json(
        path, read_options=pj.ReadOptions(use_threads=False),
        parse_options=pj.ParseOptions(explicit_schema=schema, unexpected_field_behavior="ignore"),
    ) as reader:
        for batch in reader:
            yield from batch.to_pylist()


def exclusions(root: Path, *, before: str | None = None) -> dict:
    """Reconstruct historical training inputs only for their pinned builders. Qualification needs all rows."""
    if before not in (None, "expansion", "contrasts"):
        raise ValueError("unknown training inventory")
    result = {}
    for role, files in INVENTORY["manifests"].items():
        if before == "expansion" and role == "w11":
            continue
        keys = {k: set() for k in FIELDS}
        counts = Counter()
        for name, pin in files.items():
            if before == "contrasts" and name in {
                "agentbench/w11/twins/takes.jsonl", "agentbench/w11/timers/evaluation.jsonl",
                "agentbench/w11/keyword/recordings.jsonl", "agentbench/w11/congress/evaluation.jsonl",
                "agentbench/w11/symbols/recordings.jsonl", "agentbench/w11/latin-context/evaluation.jsonl",
                "agentbench/w11/spoken-tasks/inventory.jsonl", "agentbench/w11/indian-lectures/train.jsonl",
                "agentbench/w11/clone-voices/cloned.jsonl", "agentbench/w11/clone-voices/accent.jsonl",
                "agentbench/w11/clone-voices/control.jsonl", "agentbench/w11/risk-voices/recordings.jsonl",
                "agentbench/w11/risk-voices-2/recordings.jsonl", "agentbench/w11/real-voices/recordings.jsonl",
                "agentbench/w11/corrected/open.jsonl", "agentbench/w11/corrected/closed.jsonl",
                "agentbench/w11/real-speech/evi.jsonl", "agentbench/w11/real-speech/radio.jsonl",
                "agentbench/w11/real-speech/yodas.jsonl", "agentbench/w11/real-speech/peoples.jsonl",
                "agentbench/w11/real-speech-2/radio.jsonl", "agentbench/w11/real-speech-2/yodas.jsonl",
                "agentbench/w11/real-speech-2/peoples.jsonl",
                "agentbench/w11/real-speech-3/yodas.jsonl", "agentbench/w11/real-speech-3/peoples.jsonl",
                "agentbench/w11/letter-words/recordings.jsonl",
                "agentbench/w11/real-speech-4/yodas.jsonl",
                "agentbench/w11/real-speech-5/yodas.jsonl",
                "agentbench/w11/real-speech-6/yodas.jsonl",
                "agentbench/w11/jargon-2/clips.jsonl", "agentbench/w11/jargon-2/recordings.jsonl",
                "agentbench/w11/tech-speech/recordings.jsonl",
                "agentbench/w11/independent/recordings.jsonl",
            }:
                continue
            fields = ["audio_sha256", "reference"]
            if role == "screen":
                fields += ["id", "split", "source_id", "formatted_reference", "gate_cluster"]
            elif role == "w11":
                fields += ["corpus", "recording_id", "speaker_id", "source_id", "session_id", "formatted_reference"]
            elif name == "agentbench/pool/pool.jsonl":
                fields += ["corpus", "recording_id", "speaker_id", "source_id"]
            elif name == "agentbench/w1/replay/train.jsonl":
                fields += ["source_id"]
            for row in manifest_rows(checked(root / name, pin), fields):
                if role == "screen":
                    label = row["split"].decode("ascii")
                    if label == "fleurs" and row["gate_cluster"] != b"fleurs|sentence-" + row["source_id"]:
                        raise ValueError("the screen did not cluster FLEURS by sentence")
                    if label not in CORPORA:
                        continue
                    counts[label] += 1
                    index = int(row["id"].removeprefix(label.encode() + b"-"))
                    keys["position"].add(position(label, index))
                    source, speaker, recording = identity(label, row["source_id"])
                    for kind, key in (("source", source), ("speaker", speaker), ("recording", recording)):
                        if key:
                            keys[kind].add(key)
                else:
                    counts[name] += 1
                    if group := row.get("recording_id") or row.get("session_id"):
                        keys["recording"].add(digest(group))
                    if row.get("speaker_id"):
                        keys["speaker"].add(digest(row["speaker_id"]))
                    if row.get("corpus") == b"fleurs":
                        keys["source"].add(digest(row["recording_id"]))
                    elif name == "agentbench/w1/replay/train.jsonl":
                        keys["source"].add(digest(b"fleurs:" + row["source_id"]))
                    elif role == "w11" and row.get("source_id"):
                        family = row["corpus"].partition(b"-")[0]
                        keys["source"].add(digest(family + b":" + row["source_id"]))
                keys["audio"].add(row["audio_sha256"].decode("ascii"))
                if row["reference"] is not None:  # speech without a published text
                    keys["prompt"].add(prompt(row["reference"]))
                if row.get("formatted_reference"):
                    keys["prompt"].add(prompt(row["formatted_reference"]))
        complete = counts == dict.fromkeys(CORPORA, ROWS) and len(keys["position"]) == sum(counts.values())
        if role == "screen" and not complete:
            raise ValueError("incomplete or duplicated December screen")
        result[role] = {"rows": sum(counts.values()), **{k: sorted(v) for k, v in keys.items()}}
    return result


def load_exclusions(path: Path, licensed: Path | None = None) -> tuple[dict, dict]:
    raw = path.read_bytes()
    if digest(raw) != EXCLUSIONS_SHA256:
        raise ValueError("unrecognized exclusion keys")
    data = json.loads(raw)
    held = {role: {k: set(values[k]) for k in FIELDS} for role, values in data.items()}
    counts = {role: values["rows"] for role, values in data.items()}
    if licensed is not None:
        # W1's extra Common Voice test probe is outside the December rows.
        proxy = checked(licensed / "eval.jsonl", CV_PROXY_SHA256)
        for row in manifest_rows(proxy, ["id", "speaker_id", "audio_sha256", "reference"]):
            held["check"]["position"].add(position("common-voice", int(row["id"].rsplit(b"-", 1)[1])))
            held["check"]["speaker"].add(digest(row["speaker_id"]))
            held["check"]["audio"].add(row["audio_sha256"].decode("ascii"))
            held["check"]["prompt"].add(prompt(row["reference"]))
            counts["check"] += 1
    return held, counts


@dataclass(frozen=True, slots=True)
class Clip:
    index: int
    shard: int
    group: int
    offset: int
    duration_ok: bool
    encoded: str
    source: str | None
    speaker: str | None
    recording: str | None
    prompts: tuple[str, ...]


def clips(label: str, paths: list[Path]):
    """Scan whole physical Parquet groups. Hash buffers only: no audio or transcript decoder."""
    fleurs = label == "fleurs"
    refs = ["transcription", "raw_transcription"] if fleurs else ["text"]
    length = "num_samples" if fleurs else "audio_length_s"
    index = 0
    for shard, path in enumerate(paths):
        source = pq.ParquetFile(path)
        for group in range(source.num_row_groups):
            data = source.read_row_group(group, columns=["id", "audio.bytes", length, *refs], use_threads=False)
            low, high = pc.min_max(data[length]).as_py().values()
            whole = not data[length].null_count and 0.5 <= low <= high <= 30
            start = index
            for batch in data.to_batches():
                audio = batch.column("audio").field("bytes")
                binary = [batch.column(name).cast(pa.binary()) for name in refs]
                ids = batch.column("id").cast(pa.string()).cast(pa.binary())
                for i in range(len(batch)):
                    valid = 8_000 <= batch.column(length)[i].as_py() <= 480_000 if fleurs else whole
                    yield Clip(
                        index, shard, group, index - start, valid, digest(audio[i].as_buffer()),
                        *identity(label, ids[i].as_py()), tuple(prompt(col[i].as_py()) for col in binary),
                    )
                    index += 1
    if index != CORPORA[label]["rows"]:
        raise ValueError(f"{label}: wrong test partition size")


def inspect_split(label: str, rows: list[Clip], held: dict, old_audio: set[str]) -> tuple[list[Clip], dict]:
    """Measure the pool, not a draw. Rejections are non-exclusive. A speaker is not a clip ID."""
    screen = held["screen"]
    rejected = Counter()
    available = []
    seen = 0
    prior_sentences = Counter()
    for row in rows:
        key = position(label, row.index)
        if key in screen["position"]:
            seen += 1
            if label == "fleurs":
                prior_sentences[row.source] += 1
            if (row.source and row.source not in screen["source"]) or not screen["prompt"].issuperset(row.prompts):
                raise ValueError(f"{label}: screen and provider order disagree")
        reasons = []
        if not row.duration_ok:
            reasons.append("duration")
        if EMPTY_PROMPT in row.prompts:
            reasons.append("empty_fold")
        if row.encoded in old_audio:
            reasons.append("prior_encoded_audio")
        for role, other in held.items():
            if key in other["position"]:
                reasons.append(role + "_position")
            if row.source in other["source"]:
                reasons.append(role + "_source")
            if not other["prompt"].isdisjoint(row.prompts):
                reasons.append(role + "_prompt")
            if row.encoded in other["audio"]:
                reasons.append(role + "_wav_bytes")
            if role != "screen":
                if row.speaker in other["speaker"]:
                    reasons.append(role + "_speaker")
                if row.recording in other["recording"]:
                    reasons.append(role + "_recording")
        if reasons:
            rejected.update(reasons)
        else:
            available.append(row)
    if seen != ROWS:
        raise ValueError(f"{label}: missing December positions")
    speakers = {r.speaker for r in rows if r.speaker}
    meetings = {r.recording for r in rows if r.recording}
    duration_groups = {(r.shard, r.group) for r in rows if r.duration_ok}
    commitment = hashlib.sha256()
    for r in available:
        commitment.update(canonical([r.index, r.encoded, r.source, r.speaker, r.recording, r.prompts]))
    encoded = len({r.encoded for r in available})
    prompts = len({r.prompts[0] for r in available})
    sources = len({r.source for r in available}) if label != "common-voice" else None
    capacity = min(encoded, prompts, sources if sources is not None else len(available))
    clusters = {}
    if label == "fleurs":
        # December sampled distinct recordings, not distinct sentences. Keep its unit of analysis.
        capacity = encoded
        sentences = Counter(r.source for r in available)
        clusters = {
            "prior_sentences_by_take_count": dict(Counter(prior_sentences.values())),
            "eligible_sentences_by_take_count": dict(Counter(sentences.values())),
        }
    return available, {
        "rows": len(rows), "duration_rows": sum(r.duration_ok for r in rows),
        "duration_groups": len(duration_groups) if label != "fleurs" else None,
        "rejected_by_reason": dict(rejected), "eligible_before_pcm": len(available),
        "unique_encoded_audio": encoded, "unique_primary_prompts": prompts, "distinct_sources": sources,
        "capacity_upper_bound": capacity, **clusters,
        "speakers": len(speakers) or None, "prior_speakers": len(speakers & screen["speaker"]) if speakers else None,
        "rows_outside_prior_speakers": sum(r.speaker not in screen["speaker"] for r in available) if speakers else None,
        "recordings": len(meetings) or None,
        "prior_recordings": len(meetings & screen["recording"]) if meetings else None,
        "rows_outside_prior_recordings": sum(
            r.recording not in screen["recording"] for r in available
        ) if meetings else None,
        "eligibility_sha256": commitment.hexdigest(),
    }


def audit(cache: Path, index: Path, licensed: Path | None = None):
    files = sources(cache, licensed=licensed)
    held, counts = load_exclusions(index, licensed)
    universe = {label: list(clips(label, paths)) for label, paths in files.items()}
    previous = held["screen"]["position"] | held["check"]["position"]
    old_audio = {r.encoded for label, rows in universe.items() for r in rows if position(label, r.index) in previous}
    eligible, summaries = {}, {}
    for label, rows in universe.items():
        eligible[label], summaries[label] = inspect_split(label, rows, held, old_audio)
    report = {
        "stage": "unseeded eligibility only", "drawn": 0, "canonical_audio_checked": False,
        "builder_sha256": sha(Path(__file__)), "inventory_sha256": PINS_SHA256,
        "screen_sha256": SCREEN_SHA256, "exclusions_sha256": EXCLUSIONS_SHA256, "excluded_manifest_rows": counts,
        "withheld_for_terms": {k: v["terms"] for k, v in CORPORA.items() if k not in files},
        "approvals_sha256": {k: sha(licensed / f"{k}.approval") for k in files if "terms" in CORPORA[k]},
        "verified_shards": sum(map(len, files.values())),
        "verified_bytes": sum(path.stat().st_size for paths in files.values() for path in paths),
        "corpora": summaries,
    }
    return report, eligible, held, files


def qualify(result: dict) -> None:
    """Only integer counts from the frozen arm's raw December report; never a rounded or pooled WER."""
    if (set(result) != {"arm_sha256", "screen_sha256", "exclusions_sha256", "raw"}
            or result["screen_sha256"] != SCREEN_SHA256 or result["exclusions_sha256"] != EXCLUSIONS_SHA256
            or not re.fullmatch("[0-9a-f]{64}", result["arm_sha256"]) or result["raw"].keys() != CORPORA.keys()):
        raise ValueError("need a frozen arm and its full December raw result")
    total = Fraction()
    for label, stats in result["raw"].items():
        if (set(stats) != {"rows", "failed", "edits", "words"} or any(type(n) is not int for n in stats.values())
                or stats["rows"] != ROWS or stats["failed"] or stats["words"] <= 0 or stats["edits"] < 0):
            raise ValueError(f"{label}: incomplete or invalid raw counts")
        total += Fraction(stats["edits"], stats["words"])
    if total / len(CORPORA) >= Fraction(1, 20):
        raise ValueError("W7 requires December raw macro U-WER strictly below 5% before drawing")


def evenly(items: list, count: int, seed: bytes) -> list:
    """Systematic sample, one seeded phase for the whole interval."""
    if len(items) < count:
        raise ValueError(f"only {len(items)} eligible, need {count}; no replacement or smaller draw")
    phase = int.from_bytes(hashlib.sha256(seed).digest(), "big") % len(items)
    return [items[(i * len(items) + phase) // count] for i in range(count)]


def select(label: str, rows: list[Clip], seed: bytes, screen: dict, taken: set[str]) -> list[Clip]:
    """Spread over 20 whole duration-qualified groups (all 19 VoxPopuli), then evenly within.

    FLEURS uses one interval over the entire test partition. Prefer an unexposed speaker or
    recording in each stratum. Only FLEURS may share a prompt, and only within one sentence
    cluster with distinct takes and no prior exposure.
    """
    count = {"voxpopuli": 19, "fleurs": 1}.get(label, 20)
    groups = defaultdict(list)
    for row in rows:
        group = (row.shard, row.group) if label != "fleurs" else (0, 0)
        groups[group].append(row)
    selected = []
    split_seed = seed + label.encode()
    for rank, group in enumerate(evenly(sorted(groups), count, split_seed)):
        quota = (rank + 1) * ROWS // count - rank * ROWS // count
        group_seed = split_seed + canonical(group)

        def exposure(r: Clip):
            return r.speaker in screen["speaker"], r.recording in screen["recording"]

        def priority(r: Clip, key=group_seed):
            return exposure(r), hashlib.sha256(key + r.index.to_bytes(8, "big")).digest()

        unique, local, sentences = defaultdict(list), set(), {}
        for r in sorted(groups[group], key=priority):
            keys = {r.encoded, *r.prompts}
            if r.source:
                keys.add(r.source)
            if not taken.isdisjoint(keys) or r.encoded in local:
                continue
            same_sentence = label == "fleurs" and sentences.get(r.source) == r.prompts
            if same_sentence or local.isdisjoint(keys):
                unique[exposure(r)].append(r)
                local.update(keys)
                if label == "fleurs":
                    sentences[r.source] = r.prompts
        members = []
        for level in sorted(unique):
            pool = sorted(unique[level], key=lambda r: r.index)
            members.extend(evenly(pool, min(len(pool), quota - len(members)), group_seed))
            if len(members) == quota:
                break
        if len(members) != quota:
            raise ValueError(f"{label}: insufficient distinct takes; no replacement or smaller draw")
        for r in sorted(members, key=lambda r: r.index):
            taken.update((r.encoded, *r.prompts))
            if r.source:
                taken.add(r.source)
            selected.append(r)
    return selected


def identities(label: str, chosen: list[Clip], files: list[Path], blocked: set[str], wav: Path):
    """Post-gate only: verify canonical WAV identity in scratch; retain no extracted audio."""
    from regression import cluster

    from voiceour_bench.datasets_prep import _audio_identity, _write_dataset_audio

    groups = defaultdict(list)
    for r in chosen:
        groups[r.shard, r.group].append(r)
    for (shard, group), members in groups.items():
        data = pq.ParquetFile(files[shard]).read_row_group(group, columns=["id", "audio.bytes"], use_threads=False)
        for r in members:
            raw = data["audio"][r.offset]["bytes"].as_buffer()
            if digest(raw) != r.encoded:
                raise ValueError(f"{label}: changed source audio")
            seconds = _write_dataset_audio({"bytes": raw}, wav)
            audio = _audio_identity(wav)
            if not 0.5 <= seconds <= 30 or audio["audio_sha256"] in blocked:
                raise ValueError(f"{label}: canonical duration or audio overlap; refusing the entire draw")
            blocked.add(audio["audio_sha256"])
            gate = cluster(label, r.index, str(data["id"][r.offset].as_py()))
            yield {
                "id": f"{label}-{r.index:06d}", "split": label, "source_index": r.index,
                "source_audio_sha256": r.encoded, "audio_s": seconds, **audio,
                "gate_cluster": digest(gate.encode()),
                "speaker_sha256": r.speaker, "recording_sha256": r.recording, "source_id_sha256": r.source,
            }


def draw(cache: Path, index: Path, licensed: Path, result: dict, output: Path) -> None:
    qualify(result)
    report, eligible, held, files = audit(cache, index, licensed)
    if eligible.keys() != CORPORA.keys():
        raise ValueError("a subset of the nine corpora cannot qualify")
    for label, summary in report["corpora"].items():
        if summary["capacity_upper_bound"] < ROWS:
            raise ValueError(f"{label}: insufficient distinct clips or prompts for a full draw")
    # No user-selectable seed or reroll. The qualifying aggregate fixes the phase.
    seed = hashlib.sha256(b"voiceour-w7-general-v1:" + canonical(result)).digest()
    blocked = set.union(*(part["audio"] for part in held.values()))
    taken = set()
    commitment = hashlib.sha256()
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        staged = Path(scratch) / "draw"
        staged.mkdir()
        with (staged / "ids.jsonl").open("xb") as stream:
            for label, rows in eligible.items():
                chosen = select(label, rows, seed, held["screen"], taken)
                gates = set()
                for item in identities(label, chosen, files[label], blocked, Path(scratch) / "clip.wav"):
                    gates.add(item["gate_cluster"])
                    data = canonical(item)
                    stream.write(data)
                    commitment.update(data)
                report["corpora"][label]["drawn"] = len(chosen)
                report["corpora"][label]["gate_clusters"] = len(gates)
                report["corpora"][label]["prior_recording_rows"] = sum(
                    r.recording in held["screen"]["recording"] for r in chosen
                ) if chosen[0].recording else None
                report["corpora"][label]["prior_speaker_rows"] = sum(
                    r.speaker in held["screen"]["speaker"] for r in chosen
                ) if chosen[0].speaker else None
        report.update(
            stage="locked identities, unscored", drawn=len(CORPORA) * ROWS, canonical_audio_checked=True,
            qualifying_result=result, ids_sha256=commitment.hexdigest(),
        )
        (staged / "provenance.json").write_bytes(canonical(report))
        if output.exists():
            raise FileExistsError(output)
        staged.rename(output)
    print(len(CORPORA) * ROWS, "identities", commitment.hexdigest())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("exclusions").add_argument("output", type=Path)
    commands.add_parser("acquire").add_argument("cache", type=Path)
    for name in ("audit", "draw"):
        command = commands.add_parser(name)
        command.add_argument("cache", type=Path)
        command.add_argument("index", type=Path)
        command.add_argument(
            "--licensed", type=Path, required=name == "draw",
            help="Only with prior authorization: offline directory with each restricted corpus's <label>.approval, "
                 "open/<pinned test shards> and W1 speakers eval.jsonl. No restricted downloads.",
        )
        if name == "draw":
            command.add_argument("result", type=Path, help="frozen raw aggregate as specified in qualify()")
        command.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "acquire":
        sources(args.cache, download=True)
    elif args.action == "draw":
        draw(args.cache, args.index, args.licensed, json.loads(args.result.read_bytes()), args.output)
    else:
        if args.action == "exclusions":
            content = canonical(exclusions(Path("benchmarks/data")))
            if digest(content) != EXCLUSIONS_SHA256:
                raise ValueError("unexpected exclusion digest")
        else:
            report, *_ = audit(args.cache, args.index, args.licensed)
            content = canonical(report)
        with args.output.open("xb") as stream:
            stream.write(content)
        print(args.action, digest(content))


if __name__ == "__main__":
    main()
