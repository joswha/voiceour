"""A listener changes only the marked words and their gaps, except on the random complete checks."""

import base64
import hashlib
import json
import random
import re
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import answer_key as audit  # noqa: E402
import listen_sheet as listen  # noqa: E402


def write(path, texts):
    path.write_text("".join(json.dumps({"id": k, "text": v}) + "\n" for k, v in texts.items()), encoding="utf-8")
    return str(path)


def make(folder, key, readers, *options):
    audio = folder / "recordings"
    for clip in key:
        path = audio / (clip + ".wav")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    files = [write(folder / f"r{i}", reader) for i, reader in enumerate(readers)]
    args = [*files, "--key", write(folder / "key", key)]
    out = folder / "sheet.html"
    listen.main(["make", *args, "--out", str(out), "--audio", str(audio), "--accept", "0", *options])
    payload = out.read_text(encoding="utf-8").split('id="sheet">', 1)[1].split("</script>", 1)[0]
    return json.loads(payload), args


def apply(folder, data, args, capsys):
    path = folder / "answers.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    capsys.readouterr()
    listen.main(["apply", str(path), *args])
    output = capsys.readouterr()
    return [json.loads(line) for line in output.out.splitlines()], output.err


def test_regions_take_neighbors_of_gaps_and_merge_touching_words():
    def regions(length, *places):
        return [span for span, _ in listen.regions([audit.Change(span, (), 1) for span in places], length)]

    assert regions(5, (2, 3)) == [(2, 3)]
    assert regions(5, (2, 2)) == [(1, 3)]
    assert regions(5, (0, 0), (5, 5)) == [(0, 1), (4, 5)]
    assert regions(5, (0, 1), (2, 2), (3, 4), (4, 4)) == [(0, 5)]
    assert regions(0, (0, 0)) == [(0, 0)]
    assert regions(0) == []


def slots(key, careful):
    """A list per word and per gap, starting with the opening gap."""
    result = [[]]
    for word in key:
        result.extend(([word], []))
    for tag, i, j in audit.edits(key, careful):
        if tag == "insert":
            result[2 * i].append(careful[j])
        else:
            result[2 * i + 1] = [] if tag == "delete" else [careful[j]]
    return result


def test_perfect_listener_round_trip(tmp_path, capsys):
    rng = random.Random(631)
    words = "we sat by the sea and saw a ship go past".split()

    def change(line):
        out = []
        for word in line:
            if rng.random() < 0.15:
                out.extend(rng.choices(words, k=2))
            if rng.random() < 0.85:
                out.append(word if rng.random() < 0.8 else rng.choice(words))
        return tuple(out)

    key = {str(i): tuple(rng.choices(words, k=rng.randrange(24))) for i in reversed(range(40))}
    careful = {k: change(v) for k, v in key.items()}
    readers = [{k: change(v) for k, v in careful.items()} for _ in range(7)]

    def lines(texts):
        return {k: " ".join(v) for k, v in texts.items()}

    data, args = make(tmp_path, lines(key), list(map(lines, readers)), "--seed", "9")
    whole = set(random.Random(9).sample(sorted(key), 8))
    assert [q["id"] for q in data["items"] if q.get("complete")] == [k for k in key if k in whole]
    for item in data["items"]:
        clip = item["id"]
        if clip in whole:
            item["text"] = " ".join(careful[clip])
        else:
            parts = slots(key[clip], careful[clip])[2 * item["lo"] : 2 * item["hi"] + 1]
            item["text"] = " ".join(w for part in parts for w in part)
    expected = []
    for clip, ref in key.items():
        _, counts = audit.votes(ref, [r[clip] for r in readers])
        words = set()
        for (i, j), _, _ in audit.elected(counts, 7, 0.28):
            words.update([i] if i != j else [i - 1, i])
        changes = audit.votes(ref, [careful[clip]])[0][careful[clip]]
        chosen = [audit.Change((i, j), new, 1) for (i, j), new in changes.items()
                  if i in words or (i == j and i - 1 in words)]
        fixed = careful[clip] if clip in whole else audit.repair(ref, chosen)
        expected.append({"id": clip, "text": " ".join(fixed)})
    assert apply(tmp_path, data, args, capsys)[0] == expected


def test_level_uses_only_complete_answers_and_scales_to_the_other_words(tmp_path, capsys):
    key = {"x": "the old crew stayed", "y": "and there was no wind"}
    readers = [key | {"x": "the new crew stayed"}] * 2 + [key | {"x": "the old crew left"}] + [key] * 4
    data, args = make(tmp_path, key, readers, "--complete", "0.5")
    assert "points too low" not in apply(tmp_path, data, args, capsys)[1]
    data["items"][0]["text"] = "The very new crew left."
    fixed, note = apply(tmp_path, data, args, capsys)
    assert fixed[0]["text"] == "the very new crew left"
    # Only 'old' was marked. Changing 'stayed' costs six readers one error and saves one reader one.
    # 100 * (6 - 1) / 7 / 5 checked words * 5 other words / 10 words in all.
    assert "about 7.14 points too low" in note
    assert "estimate from 1" in note


def test_level_counts_the_words_of_the_key_too(tmp_path, capsys):
    key = {str(i): "a b" for i in range(10)}
    data, args = make(tmp_path, key, [key | {str(i): "a c" for i in range(10)}] * 7, "--complete", "0.1")
    for item in data["items"]:
        item.update({"text": "z a b"} if item.get("complete") else {"choice": item["choices"].index("b")})
    # Every error rate is 11 of 21 now. With z in front of all ten it would be 20 of 30.
    assert "about 14.29 points too low" in apply(tmp_path, data, args, capsys)[1]
    first, *others, key_option, name = args
    assert "about 14.29" in apply(tmp_path, data, [*others, first, key_option, name], capsys)[1]  # in any order
    del data["items"][3]["choice" if "choice" in data["items"][3] else "text"]
    assert "points too low" not in apply(tmp_path, data, args, capsys)[1]


def test_nobody_hears_what_most_recognizers_agree_on(tmp_path, capsys):
    key = {"x": "a b c d e f g"}
    readers = [{"x": f"a {'x' if i < 6 else 'b'} c d e {'y' if i < 5 else 'f'} g"} for i in range(7)]
    data, args = make(tmp_path, key, readers, "--accept", "0.85")
    item, = data["items"]
    assert (item["lo"], data["taken"]) == (5, [{"id": "x", "lo": 1, "hi": 2, "text": "x"}])
    assert (item["before"], item["after"]) == ("a x c d e", "g")  # with the words taken, not those of the key
    assert apply(tmp_path, data, args, capsys)[0] == [{"id": "x", "text": "a x c d e f g"}]
    item["choice"] = item["choices"].index("y")
    assert apply(tmp_path, data, args, capsys)[0] == [{"id": "x", "text": "a x c d e y g"}]
    data["taken"][0]["text"] = "z"
    with pytest.raises(ValueError, match="another key"):
        apply(tmp_path, data, args, capsys)


def test_level_counts_what_was_taken_unheard(tmp_path, capsys):
    key = {str(i): "a b" for i in range(10)}
    readers = [key | {str(i): "a c" for i in range(10)}] * 5 + [key] * 2
    data, args = make(tmp_path, key, readers, "--accept", "0.7", "--complete", "0.1")
    item, = data["items"]
    item["text"] = "a b"  # the five were wrong
    fixed, note = apply(tmp_path, data, args, capsys)
    assert [r["text"] for r in fixed].count("a c") == 9 and fixed[int(item["id"])]["text"] == "a b"
    # In this recording five readers have one error more than by "a c", two have one less: 3 of 7 readers, 2 words.
    assert "about 19.29 points too low" in note  # 100 * 3 / 7 / 2 * 18 of 20 words


def test_words_are_prepared_once(tmp_path, capsys, monkeypatch):
    def prepare(text):  # like the leaderboard's: a second time gives another result
        return " ".join("doctor" if w == "dr" else w.replace(".", "") for w in text.lower().split())

    monkeypatch.setattr(listen, "normalizer", lambda *_: prepare)
    key, readers = {"x": "Our D.R. plan"}, [{"x": "Our E.R. plan"}] * 7
    data, args = make(tmp_path, key, readers, "--complete", "0")
    assert sorted(data["items"][0]["choices"]) == ["dr", "er"]
    data["items"][0]["choice"] = data["items"][0]["choices"].index("dr")
    assert apply(tmp_path, data, args, capsys)[0][0]["text"] == "our dr plan"
    data, args = make(tmp_path, key, readers, "--complete", "1")
    data["items"][0]["text"] = data["items"][0]["initial"]  # confirmed without a change
    assert apply(tmp_path, data, args, capsys)[0][0]["text"] == "our dr plan"


def test_unsure_and_unanswered_keep_the_key_but_an_empty_answer_deletes(tmp_path, capsys):
    data, args = make(tmp_path, {"x": "a b c d e"}, [{"x": "x b y d z"}] * 7)
    first, second, third = data["items"]
    first["unsure"] = True
    second["draft"] = "not confirmed"
    third["text"] = ""
    fixed, note = apply(tmp_path, data, args, capsys)
    assert fixed == [{"id": "x", "text": "a b c d"}]
    assert "Unsure: 1" in note and "Unanswered: 1" in note and "not finished" in note
    assert "points too low" not in note
    with pytest.raises(ValueError, match="another key"):
        apply(tmp_path, data, [*args, "--normalized"], capsys)
    write(tmp_path / "key", {"x": "other b c d e"})
    with pytest.raises(ValueError, match="another key"):
        apply(tmp_path, data, args, capsys)


def test_script_end_and_comment_in_ids_and_words_are_inert(tmp_path, capsys):
    clip = "part #3 </script><!--"
    data, args = make(tmp_path, {clip: "</script><!--"}, [{clip: "<!--</script>"}] * 7, "--normalized")
    item, = data["items"]
    assert item["id"] == clip and set(item["choices"]) == {"</script><!--", "<!--</script>"}
    assert "#" not in item["audio"] and " " not in item["audio"]
    assert not Path(item["audio"]).is_absolute()
    assert (tmp_path / unquote(item["audio"])).is_file()
    item["text"] = "<!--</script>"
    assert apply(tmp_path, data, [*args, "--normalized"], capsys)[0] == [{"id": clip, "text": "<!--</script>"}]


def test_wordings_hide_the_key_and_vote_counts(tmp_path):
    def item(original, votes, seed):
        data, _ = make(tmp_path, {"x": original}, [{"x": w} for w in votes.split()], "--seed", str(seed))
        return data["items"][0]

    a = item("blue", "red red red green green blue yellow", 1)
    b = item("red", "blue blue green green green red yellow", 1)
    assert a == b
    assert set(a["choices"]) == {"blue", "red", "green"}
    assert item("red", "blue blue green green green red yellow", 17)["choices"] != a["choices"]
    # The two marked words join, but no reader shares the whole phrase.
    many = ["a pear", "a lime", "a plum", "some fruit", "fresh fruit", "old fruit", "more fruit"]
    data, _ = make(tmp_path, {"x": "this apple"}, [{"x": w} for w in many])
    assert set(data["items"][0]["choices"]) == {"this apple", *sorted(many)[:5]}


def test_only_recordings_that_need_listening_must_have_one_file(tmp_path):
    key = write(tmp_path / "key", {"none": "a", "two": "a", "quiet": "a"})
    file = write(tmp_path / "reader", {"none": "b", "two": "b", "quiet": "a"})
    for name in ("two.wav", "two.FLAC", "none.txt"):
        (tmp_path / name).touch()
    with pytest.raises(ValueError, match="1 missing: 'none'.*1 with more than one file: 'two'"):
        listen.main(["make", file, "--key", key, "--audio", str(tmp_path), "--out", str(tmp_path / "sheet.html"),
                     "--accept", "0"])


def test_page_allows_its_own_script_and_style():
    page = Path(listen.__file__).with_suffix(".html").read_text(encoding="utf-8")
    for tag in ("script", "style"):  # a browser runs neither if the text has changed and the digest has not
        text = re.search(rf"<{tag}>(.*?)</{tag}>", page, re.DOTALL)[1]
        assert f"{tag}-src 'sha256-{base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()}'" in page


def test_files_are_told_apart(tmp_path):
    key, readers = {"m\u00fc": "red"}, [{"m\u00fc": "green"}] * 7
    first, args = make(tmp_path, key, readers)
    (tmp_path / "recordings" / "m\u00fc.wav").rename(tmp_path / "recordings" / "mu\u0308.wav")  # as some disks write it
    (tmp_path / "recordings" / "mu\u0308.wav").write_bytes(b"another recording")
    args += ["--audio", str(tmp_path / "recordings"), "--accept", "0"]
    listen.main(["make", *args, "--out", str(tmp_path / "other.html")])
    second = (tmp_path / "other.html").read_text(encoding="utf-8")
    assert first["digest"] not in second
    (tmp_path / "link").hardlink_to(tmp_path / "key")
    needed = Path(listen.__file__).with_suffix(".html"), tmp_path / "link", tmp_path / "recordings" / "mu\u0308.wav"
    for name in needed:
        with pytest.raises(ValueError, match="choose another name"):
            listen.main(["make", *args, "--out", str(name)])


def test_a_key_from_a_recognizer_names_the_one_that_must_not_compete(tmp_path, capsys):
    key = {"clip": "we met at noon"}
    make(tmp_path, key, [{"clip": "we met at two"}, key, {"clip": "we met at two"}])
    assert "transcript in r1. " in (error := capsys.readouterr().err)
    assert error.count("Compare them only by score") == 1
    make(tmp_path, {"clip": "we met at one"}, [{"clip": "we met at two"}, key, {"clip": "we met at two"}])
    assert "only by score" not in capsys.readouterr().err


def score(folder, data, args, capsys, *judged):
    path = folder / "answers.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    capsys.readouterr()
    listen.main(["score", str(path), *args, *(["--judge", *judged] if judged else [])])
    return json.loads(capsys.readouterr().out)


def careful_answers(data, key, careful):
    """What a careful person writes: everything in the complete checks, elsewhere the words at the marked places."""
    for item in data["items"]:
        clip = item["id"]
        if item.get("complete"):
            item["text"] = careful[clip]
        else:
            parts = slots(key[clip].split(), careful[clip].split())[2 * item["lo"] : 2 * item["hi"] + 1]
            item["text"] = " ".join(w for part in parts for w in part)


def test_score_adds_what_the_complete_checks_show_for_each_recognizer(tmp_path, capsys):
    # Nobody but the last recognizer writes the "um" that was said. The mended key charges it for that.
    key = {str(i): "a b c d" for i in range(10)}
    careful = {k: "um " + v for k, v in key.items()}
    readers = [key | {"0": "a x c d"}] + [key] * 5 + [careful]
    data, args = make(tmp_path, key, readers)
    careful_answers(data, key, careful)
    got = score(tmp_path, data, args, capsys)
    assert (got["recordings"], got["checked"], got["checked_words"]) == (10, 2, 10)
    rows = {Path(row["file"]).name: row for row in got["recognizers"]}
    assert Path(got["recognizers"][0]["file"]).name == "r6"
    assert (rows["r6"]["wer_pct"], rows["r6"]["margin_95"]) == (0, 0)  # the same difference everywhere
    assert rows["r1"]["wer_pct"] == rows["r1"]["behind_first"] == pytest.approx(20)


def test_score_is_exact_if_everything_is_checked(tmp_path, capsys):
    key = {"x": "the old crew stayed", "y": "and there was no wind", "z": "we left"}
    careful = {"x": "the old crew has stayed", "y": "and there was wind", "z": "we left at noon"}
    data, args = make(tmp_path, key, [key, careful, key | {"z": "he left"}], "--complete", "1")
    careful_answers(data, key, careful)
    got = score(tmp_path, data, args, capsys, write(tmp_path / "other", key | {"z": "we left at two"}))
    row, = got["recognizers"]
    assert (got["checked_words"], row["wer_pct"], row["margin_95"]) == (13, pytest.approx(100 * 3 / 13), 0)


def test_the_margin_of_score_is_the_usual_one_for_a_ratio(tmp_path, capsys):
    key = {str(i): "a b c d e" for i in range(8)}
    data, args = make(tmp_path, key, [key] * 3, "--complete", "0.5")
    checked = [item["id"] for item in data["items"]]
    careful = key | {checked[0]: "a b c d x", checked[1]: "a b x y z"}  # one, three, no and no changed words of five
    careful_answers(data, key, careful)
    row = score(tmp_path, data, args, capsys)["recognizers"][0]
    assert row["wer_pct"] == pytest.approx(100 * 4 / 20)
    # Four of eight recordings, mean one error, squares 0, 4, 1, 1: sqrt(6 / 3 / 4 * (1 - 4 / 8)) errors of five words.
    assert row["margin_95"] == pytest.approx(1.96 * 100 * (6 / 3 / 4 * 0.5) ** 0.5 / 5)
    assert row["behind_first_margin_95"] == 0
    # For other recordings like these it does not help that half of these are checked.
    row = score(tmp_path, data, [*args, "--new-recordings"], capsys)["recognizers"][0]
    assert row["margin_95"] == pytest.approx(1.96 * 100 * (6 / 3 / 4) ** 0.5 / 5)


def test_score_needs_finished_answers_and_complete_checks(tmp_path, capsys):
    key = {str(i): "a b c" for i in range(10)}
    readers = [key | {"3": "a x c"}] * 7
    data, args = make(tmp_path, key, readers)
    with pytest.raises(ValueError, match="no answer yet"):
        score(tmp_path, data, args, capsys)
    careful_answers(data, key, key)
    whole = next(item for item in data["items"] if item.get("complete"))
    del whole["text"]
    whole["unsure"] = True  # without the hard ones the rest would be no random part
    with pytest.raises(ValueError, match="1 questions have no answer yet"):
        score(tmp_path, data, args, capsys)
    data, args = make(tmp_path, key, readers, "--complete", "0.1")
    careful_answers(data, key, key)
    with pytest.raises(ValueError, match="two or more completely checked"):
        score(tmp_path, data, args, capsys)
