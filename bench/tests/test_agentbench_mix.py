"""bench/agentbench/mix.py: the rules behind each training manifest, on hand-made rows. No recognizer, no audio."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import mix  # noqa: E402

SAID = "the quick brown fox jumps over the lazy dog today"  # ten words under both normalizers


def clip(name, voice="v", reference=SAID, seconds=360.0, **more):
    return {"id": name, "audio_path": f"audio/{name}.wav", "audio_sha256": name.ljust(64, "0"),
            "audio_bytes": 288044, "audio_s": seconds, "reference": reference, "voice": voice, "rate": 0.9, **more}


def misheard(errors):
    """SAID with that many of its ten words wrong."""
    return " ".join(["zebra"] * errors + SAID.split()[errors:])


def save(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return path


def load(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def ids(rows):
    return [row["id"] for row in rows]


# One (voice, wrong words of ten) per clip. `bad` reads 5 of 30 words wrong over both sets, `good` 3 of 40 and `few`
# 4 of 20 in only two clips.
FIRST = [("bad", 2), ("bad", 0), ("good", 0), ("good", 3), ("few", 2)]
SECOND = [("bad", 3), ("good", 0), ("good", 0), ("few", 2)]


def screened(name, clips):
    return [clip(f"{name}{n}", voice) for n, (voice, _) in enumerate(clips)], [misheard(wrong) for _, wrong in clips]


def test_screen_drops_a_bad_voice_with_all_its_clips_and_a_good_voices_clip_over_the_limit():
    sets = [screened("a", FIRST), screened("b", SECOND)]
    bad, kept, voices = mix.screen(sets, clip_limit=0.2, voice_limit=0.15)
    assert bad == ["bad"] and voices == 3  # two sets make the voice's three clips; `few` is too few to judge
    assert [ids(rows) for rows in kept] == [["a2", "a4"], ["b1", "b2", "b3"]]  # a clip at the limit stays
    assert kept[0][0] == {**sets[0][0][2], "split": "train"}
    alone, _, _ = mix.screen(sets[:1], clip_limit=0.2, voice_limit=0.15)
    assert alone == []  # `bad` has two clips in the first set


def test_screen_command_writes_new_files_only_and_nothing_when_one_exists(tmp_path, capsys):
    rows, texts = screened("a", FIRST + [("bad", 3)])
    manifest = save(tmp_path / "a.jsonl", rows)
    decode = save(tmp_path / "a.decode.jsonl",
                  [{"id": row["id"], "text": text} for row, text in zip(rows, texts, strict=True)])
    out = tmp_path / "out"
    command = ["screen", "--max-clip-wer", "0.25", "--max-voice-wer", "0.15", "--set", f"a={manifest}={decode}",
               "--out", str(out)]
    assert mix.main(command) == 0
    assert json.loads((out / "bad-voices.json").read_text()) == ["bad"]
    assert ids(load(out / "a-f.jsonl")) == ["a2", "a4"]
    assert capsys.readouterr().out == "screen: kept 2 of 6 clips, 0.20 of 0.60 h; 1 of 3 voices are bad\n"
    (out / "bad-voices.json").unlink()
    written = (out / "a-f.jsonl").read_bytes()
    assert mix.main(command) == 2 and "a-f.jsonl exists" in capsys.readouterr().err
    assert (out / "a-f.jsonl").read_bytes() == written and not (out / "bad-voices.json").exists()


def test_a_decode_that_lacks_a_manifest_row_refuses(tmp_path, capsys):
    manifest = save(tmp_path / "a.jsonl", [clip("a0"), clip("a1")])
    decode = save(tmp_path / "a.decode.jsonl", [{"id": "a0", "text": SAID}])
    bad = tmp_path / "bad.json"
    bad.write_text("[]")
    command = ["voices", "--manifest", str(manifest), "--bad-voices", str(bad), "--decode", str(decode),
               "--max-uwer", "0.5", "--output", str(tmp_path / "out.jsonl")]
    assert mix.main(command) == 2 and "'a1'" in capsys.readouterr().err
    assert not (tmp_path / "out.jsonl").exists()


def test_voices_drops_the_listed_voices_and_with_texts_the_clips_over_the_uwer_limit():
    rows = [clip("a", "bad"), clip("b", "good"), clip("c", "good"), clip("d", "other", split="eval")]
    kept, by_voice, by_uwer = mix.readable(rows, {"bad"})
    assert ids(kept) == ["b", "c", "d"] and (by_voice, by_uwer) == (1, 0)
    assert {row["split"] for row in kept} == {"train"} and "split" not in rows[1]
    kept, by_voice, by_uwer = mix.readable(rows, {"bad"}, [misheard(9), SAID, misheard(6), misheard(5)], 0.5)
    assert ids(kept) == ["b", "d"] and (by_voice, by_uwer) == (1, 1)  # a clip at the limit stays


def test_teach_halves_are_disjoint_and_cover_every_row_with_a_transcript():
    pool = [clip(f"p{n}", corpus="ami", seconds=seconds) for n, seconds in enumerate((5, 5, 5, 40, 31, 5, 30))]
    texts = ["zero", "one", " ", "three", " four \n", "", "six"]
    pseudo, replay = mix.halves(pool, texts)
    assert ids(pseudo) == ["p0", "p4", "p6"]  # p2 has no transcript to learn from
    assert replay == [pool[1], pool[3], pool[5]]  # untouched, with or without a transcript
    assert set(ids(pseudo)).isdisjoint(ids(replay))
    assert set(ids(pseudo + replay)) >= {row["id"] for row, text in zip(pool, texts, strict=True) if text.strip()}
    assert pseudo[1] == {"id": "p4", "audio_path": "audio/p4.wav", "audio_sha256": pool[4]["audio_sha256"],
                         "audio_bytes": 288044, "audio_s": 31, "corpus": "ami", "reference": "four",
                         "split": "train", "half": 0}
    pseudo, replay = mix.halves(pool, texts, longest=30)
    assert ids(pseudo) == ["p0", "p6"] and ids(replay) == ["p1", "p5"]  # the halves are the whole pool's


@pytest.mark.parametrize(("reference", "verbatim"), [
    ("Hi Yossi, I'm rebuilding the server (the old one). Any advice?", True),
    ("Push it to main; then tag the release!", True),
    ("Open node.js and run it.", False),
    ("We ship C++ builds.", False),
    ("Ask @sam about it.", False),
    ("Read the follow-up notes.", False),
    ("Wait five minutes, not 5.", False),
])
def test_a_reference_with_a_symbol_or_digit_inside_a_token_is_no_verbatim_target(reference, verbatim):
    assert (mix.not_verbatim(reference) is None) == verbatim


def test_a_mark_that_was_heard_must_be_spelled_by_the_reference():
    assert mix.not_verbatim("Open the config file", "open the dot config file") == mix.MARK_HEARD
    assert mix.not_verbatim("Connect the Dot to the hub", "connect the dot to the hub") is None
    assert mix.not_verbatim("Open the config file", "open the dotted config file") is None


@pytest.mark.parametrize(("base", "reference", "target", "changed"), [
    ("Please open the Jason file, then stop.", "PLEASE OPEN THE JSON FILE THEN STOP",
     "Please open the json file, then stop.", 1),
    ("We deployed on Nick's today.", "We deployed on NixOS today", "We deployed on NixOS today.", 1),
    ("Their it is. Hear we go.", "there it is here we go", "There it is. Here we go.", 2),
    ("First, call Jon.", "first call john", "First, call john.", 1),
    ("I paid 5 dollars.", "i paid five dollars", "I paid 5 dollars.", 0),
])
def test_a_corrected_target_keeps_the_bases_casing_where_words_agree_and_takes_the_references_word_where_not(
        base, reference, target, changed):
    assert mix.correct(base, reference) == (target, changed)


def test_corrected_rows_record_the_bases_errors_and_skip_a_clip_it_read_too_badly():
    pool = [clip("p0", corpus="ami", reference=SAID.upper()), clip("p1", corpus="ami")]
    rows, stats = mix.corrected(pool, ["Zebra quick brown fox jumps over the lazy dog today.", misheard(6)], 0.5)
    assert rows == [{"id": "p0", "audio_path": "audio/p0.wav", "audio_sha256": pool[0]["audio_sha256"],
                     "audio_bytes": 288044, "audio_s": 360.0, "corpus": "ami",
                     "reference": "The quick brown fox jumps over the lazy dog today.", "split": "train",
                     "base_errors": 1, "words": 10}]
    assert stats["ami"]["skipped: empty or over the limit"] == 1 and stats["ami"]["base errors"] == 7


def test_tags_leave_the_reference_and_a_named_tag_leaves_the_clip_out():
    pool = [clip("p0", corpus="edacc", reference="so <LAUGH> open the json file"),
            clip("p1", corpus="edacc", reference="we <OVERLAP> agree")]
    texts = ["So open the Jason file.", "We agree."]
    rows, stats = mix.corrected(pool, texts, 0.5, tags={"OVERLAP"})
    assert [(row["id"], row["reference"]) for row in rows] == [("p0", "So open the json file.")]
    assert stats["edacc"]["skipped: holds a named tag"] == 1
    rows, _ = mix.corrected(pool, texts, 0.5, tags=set())
    assert [row["reference"] for row in rows] == ["So open the json file.", "We agree."]


def test_a_sample_keeps_so_many_rows_of_each_corpus_in_the_manifests_order():
    rows = [clip(f"p{n}", corpus=corpus) for n, corpus in enumerate("aaaabbc")]
    kept, groups = mix.sampled(rows, 2, whole=["b"], seed=1)
    assert [len(groups[corpus]) for corpus in "abc"] == [4, 2, 1]
    assert [row["corpus"] for row in kept] == list("aabbc") and kept == [row for row in rows if row in kept]
    assert kept == mix.sampled(rows, 2, whole=["b"], seed=1)[0]  # the same rows on every run
    assert len({tuple(ids(mix.sampled(rows, 2, seed=seed)[0])[:2]) for seed in range(8)}) > 1  # the seed orders
    with pytest.raises(mix.Refused, match="no corpus"):
        mix.sampled(rows, 2, whole=["z"])


def value(kind, canonical, acoustic):
    return {"type": kind, "canonical": canonical, "acoustic": acoustic}


def test_numerals_are_written_only_for_values_the_scorer_reads_the_same():
    values = [value("plain_number", "42", "forty two"), value("plain_number", "390", "three nine oh"),
              value("currency_amount", "$1200", "one thousand two hundred dollars"),
              value("measurement", "5-10 mg", "five to ten milligrams"),
              value("measurement", "38.0 minutes", "thirty eight point zero minutes"),
              value("phone_extension", "ext42", "ext four two"), value("plain_number", "7", "seven")]
    script = ("Send forty two copies to gate three nine oh, pay one thousand two hundred dollars, take five to ten "
              "milligrams, wait thirty eight point zero minutes, call ext four two and keep seven.")
    text, counts = mix.numerals({"id": "i", "acoustic": script, "entities": values})
    assert text == ("Send 42 copies to gate three nine oh, pay $1,200, take 5 to 10 milligrams, wait thirty eight "
                    "point zero minutes, call ext four two and keep seven.")
    assert counts == {"written": 4, "kept": 3, "refused": 1}  # the scorer reads `38.0` as another number
    with pytest.raises(mix.Refused, match="value 2"):
        mix.numerals({"id": "i", "acoustic": "forty two then seven", "entities": [values[0], values[0]]})


def test_apart_writes_a_urls_host_label_as_two_words_for_an_item_and_for_its_copy(tmp_path, capsys):
    import entities

    items = [item for item in entities.generate(51, 400, variety=0.3) if item["entities"]]
    linked = next(item for item in items if any(entity["type"] == "url" for entity in item["entities"]))
    other = next(item for item in items if all(entity["type"] != "url" for entity in item["entities"]))
    rows = [clip(linked["id"], reference=linked["acoustic"]), clip(other["id"], reference=other["acoustic"]),
            clip(f"{linked['id']}.x1-0", reference=linked["acoustic"], source_id=linked["id"])]
    save(tmp_path / "in.jsonl", rows)
    assert mix.main(["apart", "--manifest", str(tmp_path / "in.jsonl"), "--output", str(tmp_path / "out.jsonl")]) == 0
    assert "2 host labels written as two words in 2 clips, 0 clips refused" in capsys.readouterr().out
    out = load(tmp_path / "out.jsonl")
    label = next(e for e in linked["entities"] if e["type"] == "url")["canonical"].split("/")[2].split(".")[1]
    assert f" {label} " in linked["acoustic"] and f" {label} " not in out[0]["reference"]
    assert out[0]["reference"].replace(" ", "") == linked["acoustic"].replace(" ", "")
    assert mix.word_errors(linked["acoustic"], out[0]["reference"])[:3] == (0, 0, 0)
    assert out[2] == {**rows[2], "reference": out[0]["reference"]} and out[1] == rows[1]

    for bad, message in (([clip("pool-ami-7")], "not an item id"), ([clip(out[0]["id"].replace("-s51", "-a-s51"))],
                         "apart already"), ([clip(linked["id"], reference="Send it.")], "does not hold its value")):
        save(tmp_path / "bad.jsonl", bad)
        arguments = ["apart", "--manifest", str(tmp_path / "bad.jsonl"), "--output", str(tmp_path / "no.jsonl")]
        assert mix.main(arguments) == 2
        assert message in capsys.readouterr().err and not (tmp_path / "no.jsonl").exists()
