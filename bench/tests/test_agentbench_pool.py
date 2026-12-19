import hashlib
import io
import random
import sys
import zipfile
from collections import Counter
from itertools import count
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import pool  # noqa: E402


def take(key, speaker="s", group="g", index=0, seconds=5.0, begin=None, **more):
    begin = index * seconds if begin is None else begin
    return {"key": key, "speaker": speaker, "group": group, "index": index, "audio_s": seconds, "begin": begin,
            "end": begin + seconds, "text": key, **more}


def shuffled(items):
    return random.Random(5).sample(items, len(items))


def test_spread_deals_row_groups_evenly_over_files_whatever_their_order():
    dealt = pool.spread(["c", "a", "b"], 5)
    assert sorted(dealt.values()) == [1, 2, 2] and pool.spread(["a", "b", "c"], 5) == dealt
    assert sorted(pool.spread(["a", "b", "c"], 2).values()) == [1, 1]


def test_balanced_gives_every_speaker_a_clip_before_any_a_second_whatever_the_input_order():
    clips = [take(f"a{i}", speaker="a") for i in range(6)] + [take("b0", speaker="b")]
    clips += [take(f"c{i}", speaker=None, group="c") for i in range(2)]  # no speaker named: dealt by recording
    chosen = pool.balanced(clips, 5)
    assert Counter(clip["key"][0] for clip in chosen) == {"a": 2, "b": 1, "c": 2}
    assert {clip["key"][0] for clip in chosen[:3]} == {"a", "b", "c"}
    assert pool.balanced(shuffled(clips), 5) == chosen
    with pytest.raises(ValueError, match="9 eligible"):
        pool.balanced(clips, 10)


def test_runs_tile_a_chapter_with_recordings_of_seeded_lengths_whatever_the_input_order():
    chapter = [take(f"u{i}", index=i) for i in range(120)]  # 600 s end to end, 5 s a take
    found = pool.runs(chapter)
    lengths = [run[-1]["end"] - run[0]["begin"] for run in found]
    full = list(zip(found, lengths, strict=True))[:-1]  # the last run may end with the chapter
    assert all(35 <= length <= pool.reach(run[0]["key"]) < length + 5 for run, length in full)
    assert len(set(lengths)) > 2
    indices = [take["index"] for run in found for take in run]
    assert indices == list(range(len(indices))) and len(indices) > 100
    assert pool.runs(shuffled(chapter)) == found


def far_reaching():
    return next(key for key in map(str, count()) if pool.reach(key) > 70)


@pytest.mark.parametrize(("second", "joined"), [
    ({"begin": 30 + pool.PAUSE_S}, True),
    ({"begin": 30 + pool.PAUSE_S + 0.01}, False),  # a longer pause
    ({"index": 2}, False),  # the take between is missing
    ({"group": "another"}, False),
])
def test_a_run_ends_at_a_long_pause_a_missing_take_or_another_recording(second, joined):
    takes = [take(far_reaching(), seconds=30), take("next", **{"index": 1, "seconds": 30, **second})]
    assert pool.runs(takes) == ([takes] if joined else [])


def test_runs_drop_what_stays_under_35_s_or_cannot_be_cut_under_120_s():
    short = [take(far_reaching(), seconds=17), take("next", index=1, seconds=17)]
    assert pool.runs(short) == [] and pool.runs([take("whole", seconds=121)]) == []


def test_stretches_merge_overlapping_and_abutting_segments_and_split_at_a_silence():
    takes = pool.stretches("\n".join([
        "AMI_ES2002a_H01_FEE005_0001000_0001500 SECOND",  # starts inside the first
        "AMI_ES2002a_H00_MEE006_0000500_0001200 FIRST",
        "AMI_ES2002a_H00_MEE006_0001500_0001800 THIRD",  # starts where the second ends
        "AMI_ES2002a_H02_MEE007_0001900_0002500 AFTER A SILENCE",
        "AMI_ES2002b_H00_MEE006_0001800_0002000 ANOTHER MEETING",
    ]))
    assert [(take["group"], take["begin"], take["end"], take["text"]) for take in takes] == [
        ("ami:ES2002a", 5.0, 18.0, "FIRST SECOND THIRD"),
        ("ami:ES2002a", 19.0, 25.0, "AFTER A SILENCE"),
        ("ami:ES2002b", 18.0, 20.0, "ANOTHER MEETING"),
    ]
    assert [take["index"] for take in takes] == [0, 1, 2]
    assert {"AMI_ES2002a_H01_FEE005_0001000_0001500", "AMI_ES2002a_sdm_FEE005_0001000_0001500"} < set(takes[0]["parts"])


def test_write_joins_cuts_end_to_end_as_mono_pcm16_and_clips_what_a_float_source_leaves_over_full_scale(tmp_path):
    source, wav = tmp_path / "source.wav", tmp_path / "clip.wav"
    levels = np.repeat([0.25, 1.5, -0.5], 16_000)
    sf.write(source, np.stack([levels, levels], axis=1), 16_000, subtype="FLOAT")  # two channels alike
    cuts = [{"file": str(source), "row": None, "start": start, "stop": stop}
            for start, stop in ((15_998, 16_002), (32_000, 32_002))]
    pool.write({"pieces": cuts}, wav)
    data, rate = sf.read(wav, dtype="int16")
    assert rate == 16_000 and sf.info(wav).subtype == "PCM_16"
    assert data.tolist() == [8192, 8192, 32767, 32767, -16384, -16384]


def test_samples_refuse_another_rate_and_a_cut_past_the_end(tmp_path):
    source = tmp_path / "source.wav"
    sf.write(source, np.zeros(8_000), 8_000)
    with pytest.raises(ValueError, match="16000 Hz"):
        pool.samples({"file": str(source), "row": None})
    sf.write(source, np.zeros(8_000), 16_000)
    with pytest.raises(ValueError, match="wanted length"):
        pool.samples({"file": str(source), "row": None, "start": 0, "stop": 8_001})


def test_select_is_the_same_for_any_input_order_and_keeps_no_utterance_inside_a_chosen_recording(monkeypatch):
    monkeypatch.setattr(pool, "ROWS", {"ls-clean": (4, 1), "ami-mix": (0, 1), "ami-sdm": (2, 0)})
    takes = {
        "ls-clean": [take(f"u{i}", speaker=f"s{i % 3}", index=i) for i in range(9)]
        + [take("brief", seconds=1.99), take("lengthy", seconds=30.01)],
        "ami-sdm": [take(f"m{i}", speaker=f"s{i}") for i in range(4)],
    }
    recordings = {
        "ls-clean": [{**take("u0+2", seconds=40), "parts": ["u0", "u1", "u2"]}],
        "ami-mix": [{**take("m0+1", seconds=50), "parts": ["m0", "m1"]}],  # holds utterances of another corpus
    }
    chosen = pool.select(takes, recordings)
    long = [(clip["corpus"], clip["key"]) for clip in chosen if clip["long"]]
    assert long == [("ls-clean", "u0+2"), ("ami-mix", "m0+1")]
    short = {corpus: {clip["key"] for clip in chosen if clip["corpus"] == corpus and not clip["long"]}
             for corpus in takes}
    assert len(short["ls-clean"]) == 4 and short["ls-clean"] < {f"u{i}" for i in range(3, 9)}
    assert short["ami-sdm"] == {"m2", "m3"}
    again = pool.select({corpus: shuffled(found) for corpus, found in takes.items()}, recordings)
    assert again == chosen


def pool_row(**changes):
    return {"split": "train", "source": "openslr/librispeech_asr@71ca:clean/train.100/0003.parquet#15",
            "speaker_id": "librispeech:103", "recording_id": "librispeech:103-1240", "audio_sha256": "a" * 64,
            **changes}


def screen_row(label="ls-clean", source="librispeech/test.clean#100", source_id="7729-102255-0003", **changes):
    return {"split": label, "source": f"hf-audio/open-asr-leaderboard@de79:{source}", "source_id": source_id,
            "audio_sha256": "b" * 64, **changes}


SYNTHETIC = {"split": "jargon-tts", "source": None, "source_id": None, "audio_sha256": "d" * 64}
REPLAYED = {"c" * 64}


def test_overlap_is_zero_for_a_train_pool_apart_from_the_test_screen_and_the_replay_rows():
    rows = [pool_row(), pool_row(audio_sha256="e" * 64, recording_id="ami:ES2002a", speaker_id="ami:FEE005")]
    rows.append({key: value for key, value in pool_row(audio_sha256="f" * 64).items() if key != "speaker_id"})
    kept = [screen_row(), screen_row("earnings22", "earnings22/test#100", "4485244/569.wav"), SYNTHETIC]
    assert set(pool.overlap(rows, kept, REPLAYED).values()) == {0}


@pytest.mark.parametrize(("row", "kept", "found"), [
    (pool_row(audio_sha256="b" * 64), screen_row(), "audio_sha256_in_screen"),
    (pool_row(audio_sha256="d" * 64), SYNTHETIC, "audio_sha256_in_screen"),
    (pool_row(audio_sha256="c" * 64), screen_row(), "audio_sha256_in_replay"),
    (pool_row(speaker_id="librispeech:7729"), screen_row(), "speakers_recordings_or_sentences_in_screen"),
    (pool_row(recording_id="librispeech:7729-102255"), screen_row(), "speakers_recordings_or_sentences_in_screen"),
    (pool_row(recording_id="ami:IS1009b"), screen_row("ami", "ami/test#200", "AMI_IS1009b_H03_FIO089_0093904_0094930"),
     "speakers_recordings_or_sentences_in_screen"),
    (pool_row(speaker_id="ami:FIO089"), screen_row("ami", "ami/test#200", "AMI_IS1009b_H03_FIO089_0093904_0094930"),
     "speakers_recordings_or_sentences_in_screen"),
    (pool_row(recording_id="voxpopuli:20131023-0900-PLENARY-8-en_20131023-12:14:28"),
     screen_row("voxpopuli", "voxpopuli/test#100", "20131023-0900-PLENARY-8-en_20131023-12:14:28_11"),
     "speakers_recordings_or_sentences_in_screen"),
    (pool_row(recording_id="fleurs:1675"), screen_row("fleurs", "en_us/test#1", "1675"),
     "speakers_recordings_or_sentences_in_screen"),
    (pool_row(source="openslr/librispeech_asr@71ca:clean/validation/0000.parquet#15"), screen_row(),
     "pool_rows_outside_a_train_partition"),
    (pool_row(source="hf-audio/open-asr-leaderboard@de79:librispeech/test.clean#7"), screen_row(),
     "pool_rows_outside_a_train_partition"),
    (pool_row(split="eval"), screen_row(), "pool_rows_outside_a_train_partition"),
    (pool_row(), screen_row(source="librispeech/train.clean.100#100"), "screen_rows_outside_a_test_partition"),
])
def test_overlap_counts_each_way_the_pool_meets_the_screen_or_the_replay_rows(row, kept, found):
    shared = pool.overlap([row], [kept], REPLAYED)
    assert shared[found] == 1 and sum(shared.values()) == 1


def test_overlap_counts_a_digest_the_pool_repeats():
    assert pool.overlap([pool_row(), pool_row()], [screen_row()], REPLAYED)["audio_sha256_repeated"] == 1


def voice(speaker, accent="Northern English", corpus="slr83", n=0, seconds=10.0, **more):
    return {"corpus": corpus, "accent": accent, "speaker": f"{corpus}:{speaker}", "id": f"{corpus}-{speaker}-{n}",
            "seconds": seconds, **more}


def test_capped_keeps_each_speaker_within_its_limit_whatever_the_input_order():
    clips = [voice("many", n=n) for n in range(8)]
    clips += [voice("two", n=0, seconds=30.0), voice("two", n=1, seconds=25.0)]  # only one of them fits
    clips += [voice("fill", n=n, seconds=seconds) for n, seconds in enumerate((40.0, 40.0, 5.0))]  # 5 s fits after 40
    clips += [voice("southern", "Southern English", n=n) for n in range(8)]
    chosen = pool.capped(clips, lambda clip: 25.0 if clip["accent"] == "Southern English" else 45.0)
    spent = Counter()
    for clip in chosen:
        spent[clip["speaker"]] += clip["seconds"]
    assert spent["slr83:many"] == 40.0 and spent["slr83:two"] in (25.0, 30.0)
    assert spent["slr83:fill"] == 45.0 and spent["slr83:southern"] == 20.0
    assert pool.capped(shuffled(clips), lambda clip: 25.0 if clip["accent"] == "Southern English" else 45.0) == chosen


def test_held_out_takes_one_speaker_of_an_accent_two_of_twelve_and_none_of_an_only_speaker():
    clips = [voice(f"n{i}") for i in range(12)] + [voice(f"w{i}", "Welsh English") for i in range(3)]
    clips += [voice("only", "Irish English"), voice("n0", n=1)]
    clips += [voice("n0", "Northern English", "vctk")]  # the same accent name in another corpus is another accent
    out = pool.held_out(clips)
    assert Counter(speaker[:7] for speaker in out) == {"slr83:n": 2, "slr83:w": 1}
    assert pool.held_out(shuffled(clips)) == out


def test_held_out_takes_a_conversation_whole_and_leaves_every_accent_a_speaker_to_train_on():
    talks = {"c1": [("a", "Scottish English"), ("b", "Kenyan English")],
             "c2": [("c", "Scottish English"), ("d", "Italian")], "c3": [("e", "Italian"), ("f", "Italian")]}
    clips = [voice(speaker, accent, "edacc", recording_id=f"edacc:{talk}")
             for talk, pair in talks.items() for speaker, accent in pair]
    out = pool.held_out(clips)
    assert out.isdisjoint({"edacc:a", "edacc:b"})  # Kenyan English has nobody else
    assert all({"edacc:" + speaker for speaker, _ in pair} <= out or out.isdisjoint({"edacc:" + s for s, _ in pair})
               for pair in talks.values())
    assert out & {"edacc:d", "edacc:e", "edacc:f"} and not {"edacc:d", "edacc:e", "edacc:f"} <= out
    assert pool.held_out(shuffled(clips)) == out


def heard(split="train", speaker="vctk:p225", digest="1" * 64, seconds=5.0, **more):
    return {"split": split, "speaker_id": speaker, "audio_sha256": digest, "audio_s": seconds, **more}


CHECKED = heard("check", "vctk:p226", "2" * 64)


def test_distinct_is_zero_for_manifests_apart_from_each_other_the_screen_and_the_general_pool():
    manifests = {"accents": [heard(recording_id="edacc:EDACC-C08"), heard(digest="3" * 64, seconds=30.0)],
                 "accents-check": [CHECKED, heard("check", "vctk:p226", "4" * 64, 1.0)]}
    assert set(pool.distinct(manifests, {"a" * 64, "b" * 64}).values()) == {0}


@pytest.mark.parametrize(("train", "check", "found"), [
    (heard(), heard("check", digest="2" * 64), "check_speakers_or_recordings_in_training"),
    (heard(recording_id="edacc:EDACC-C08"), {**CHECKED, "recording_id": "edacc:EDACC-C08"},
     "check_speakers_or_recordings_in_training"),
    (heard(digest="b" * 64), CHECKED, "audio_sha256_in_screen_or_general_pool"),
    (heard(), {**CHECKED, "audio_sha256": "a" * 64}, "audio_sha256_in_screen_or_general_pool"),
    (heard(), {**CHECKED, "audio_sha256": "1" * 64}, "audio_sha256_repeated"),
    (heard(seconds=0.99), CHECKED, "clips_outside_1_30_s"),
    (heard(), {**CHECKED, "audio_s": 30.01}, "clips_outside_1_30_s"),
    (heard(split="check"), CHECKED, "rows_in_the_wrong_split"),
    (heard(), {**CHECKED, "split": "train"}, "rows_in_the_wrong_split"),
])
def test_distinct_counts_each_way_the_accent_manifests_fail(train, check, found):
    shared = pool.distinct({"accents": [train], "accents-check": [check]}, {"a" * 64, "b" * 64})
    assert shared[found] == 1 and sum(shared.values()) == 1


def test_distinct_counts_a_speaker_with_more_than_fifteen_minutes():
    quarter = [heard(digest=f"{n:064d}", seconds=30.0) for n in range(30)]
    manifests = {"accents": quarter, "accents-check": [CHECKED]}
    assert pool.distinct(manifests, set())["speakers_over_15_minutes"] == 0
    manifests["accents"] = [*quarter, heard(digest="9" * 64, seconds=1.0)]
    assert pool.distinct(manifests, set())["speakers_over_15_minutes"] == 1


def sound(frames, rate=48_000, level=8_000, kind="WAV"):
    data = io.BytesIO()
    sf.write(data, np.full(frames, level, dtype="int16"), rate, format=kind, subtype="PCM_16")
    return data.getvalue()


def test_british_names_dialect_sex_and_speaker_from_the_file_id_and_render_brings_48_khz_to_16(tmp_path):
    (tmp_path / "line_index_all.csv").write_text("EN1, nof_02484_001, Hello, world\nEN2, irm_02484_002, Fine\n")
    for name, key, frames in (("northern_english_female", "nof_02484_001", 96_001), ("irish_english_male",
                                                                                       "irm_02484_002", 48_000)):
        with zipfile.ZipFile(tmp_path / f"{name}.zip", "w", zipfile.ZIP_DEFLATED) as data:
            data.writestr(f"{key}.wav", sound(frames))
    clips = pool.british(tmp_path)
    assert [(clip["speaker"], clip["accent"], clip["gender"], clip["text"], clip["seconds"]) for clip in clips] == [
        ("slr83:nof_02484", "Northern English", "female", "Hello, world", 32_001 / 16_000),
        ("slr83:irm_02484", "Irish English", "male", "Fine", 1.0),  # the number alone recurs: another speaker
    ]
    clips = [{**clip, "corpus": "slr83", "id": clip["key"], "origin": "url",
              "wav": str(tmp_path / f"{clip['key']}.wav")} for clip in clips]
    Path(clips[1]["wav"]).write_bytes(b"written by an earlier run")
    for batch in pool.batches(clips):
        pool.render(batch)
    assert Path(clips[1]["wav"]).read_bytes() == b"written by an earlier run"
    data, rate = sf.read(clips[0]["wav"], dtype="int16")
    assert rate == 16_000 and sf.info(clips[0]["wav"]).subtype == "PCM_16" and len(data) == 32_001
    assert set(data[200:-200].tolist()) == {8_000}
    row = pool.accent_row(clips[0], "train")
    assert (row["audio_s"], row["licence"], row["accent"], row["reference"]) == (
        32_001 / 16_000, "CC-BY-SA-4.0", "Northern English", "Hello, world")


def test_vctk_takes_the_first_microphone_of_the_utterances_that_have_a_transcript(tmp_path):
    with zipfile.ZipFile(tmp_path / "VCTK-Corpus-0.92.zip", "w") as data:
        data.writestr("speaker-info.txt", "\n".join([
            "ID  AGE  GENDER  ACCENTS  REGION COMMENTS ",
            "p225  23  F    English    Southern  England",
            "p280  25  F    Unknown  France (mic2 files unavailable)  ",
            "p315  18  M    American  New  England  (Text and mic2 files unavailable) ",
            "p376  22  M    Indian",
        ]))
        for speaker, mics in (("p225", (1, 2)), ("p280", (1,)), ("p315", (1,)), ("p376", (1, 2))):
            for mic in mics:
                member = f"wav48_silence_trimmed/{speaker}/{speaker}_001_mic{mic}.flac"
                data.writestr(member, sound(72_000, kind="FLAC"))
        for speaker in ("p225", "p280", "p376"):
            data.writestr(f"txt/{speaker}/{speaker}_001.txt", f" Please call {speaker}.\n")
        data.writestr("txt/p225/p225_002.txt", "Never recorded.\n")
    found = [(clip["key"], clip["speaker"], clip["accent"], clip["gender"], clip.get("region"), clip["text"],
              clip["member"], clip["seconds"]) for clip in pool.vctk(tmp_path)]
    assert found == [
        ("p225_001", "vctk:p225", "English", "female", "Southern England", "Please call p225.",
         "wav48_silence_trimmed/p225/p225_001_mic1.flac", 1.5),
        ("p280_001", "vctk:p280", "Unknown", "female", "France", "Please call p280.",
         "wav48_silence_trimmed/p280/p280_001_mic1.flac", 1.5),
        ("p376_001", "vctk:p376", "Indian", "male", None, "Please call p376.",
         "wav48_silence_trimmed/p376/p376_001_mic1.flac", 1.5),
    ]


def test_tabled_places_each_kept_row_and_render_reads_it_from_its_row_group(tmp_path):
    rows = [{"text": text, "audio": {"bytes": sound(32_000 + n, 32_000, n * 1_000), "path": f"{n}.wav"}}
            for n, text in enumerate(("zero", "", "two", "three", "four"))]
    pq.write_table(pa.Table.from_pylist(rows), tmp_path / "part.parquet", row_group_size=2)
    clips = pool.tabled([tmp_path / "part.parquet"], lambda row: {"key": row["path"]} if row["text"] else None)
    assert [(clip["key"], clip["group"], clip["row"], clip["index"], clip["seconds"]) for clip in clips] == [
        ("0.wav", 0, 0, 0, 1.0), ("2.wav", 1, 0, 2, 16_001 / 16_000), ("3.wav", 1, 1, 3, 16_002 / 16_000),
        ("4.wav", 2, 0, 4, 16_002 / 16_000),
    ]
    clips = [{**clip, "id": clip["key"], "wav": str(tmp_path / clip["key"])} for clip in clips]
    batches = pool.batches(shuffled(clips))
    assert [[clip["key"] for clip in batch] for batch in batches] == [["0.wav"], ["2.wav", "3.wav"], ["4.wav"]]
    for batch in batches:
        pool.render(batch)
    levels = [set(sf.read(clip["wav"], dtype="int16")[0][200:-200].tolist()) for clip in clips]
    assert levels == [{0}, {2_000}, {3_000}, {4_000}] and sf.info(clips[2]["wav"]).frames == 16_002


class Answer:
    def __init__(self, status_code, body):
        self.status_code, self.body = status_code, body

    def __enter__(self):
        return self

    def __exit__(self, *error):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, size):
        yield from (self.body[start:start + 700] for start in range(0, len(self.body), 700))


@pytest.mark.parametrize("ranges", [True, False])
def test_pinned_resumes_a_partial_download_and_refuses_a_file_that_is_not_the_pinned_one(tmp_path, monkeypatch, ranges):
    data, asked = bytes(range(256)) * 40, []

    def get(url, headers, stream, timeout):
        asked.append(headers["Range"])
        return Answer(206, data[1_000:]) if ranges else Answer(200, data)  # a host may ignore the range

    monkeypatch.setattr(pool.requests, "get", get)
    path = tmp_path / "corpus/archive.zip"
    path.parent.mkdir()
    path.with_name("archive.zip.part").write_bytes(data[:1_000])
    assert pool.pinned("https://host/archive.zip", path, hashlib.sha256(data).hexdigest()).read_bytes() == data
    assert asked == ["bytes=1000-"] and not path.with_name("archive.zip.part").exists()
    with pytest.raises(ValueError, match="not the pinned"):
        pool.pinned("https://host/archive.zip", path, "0" * 64)
    assert asked == ["bytes=1000-"]
