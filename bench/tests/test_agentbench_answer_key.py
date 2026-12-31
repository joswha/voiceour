"""One vote per reader, including silence. A reader never gets to judge its own words."""

import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import answer_key as audit  # noqa: E402


def write(path, **clips):
    path.write_text("".join(json.dumps({"id": k, "text": v}) + "\n" for k, v in clips.items()), encoding="utf-8")
    return str(path)


def run(capsys, command, *args):
    audit.main([command, *args])
    output = capsys.readouterr()
    if command in ("places", "repair"):
        return [json.loads(line) for line in output.out.splitlines()], output.err
    return json.loads(output.out), output.err


def test_flags_repair_and_restricted_output(tmp_path, capsys):
    key = write(tmp_path / "key", x="A blue bird flew up high in the sky today.", y="Home.")
    fixed = "a red bird flew high in the sky over us today"
    readers = [write(tmp_path / name, y="Home", x=text) for name, text in
               zip("abc", (fixed, fixed, "a blue bird flew up high in the sky over me today"), strict=True)]
    args = [*readers, "--key", key]
    places, note = run(capsys, "places", *args)
    assert "built-in" in note
    assert places == [
        {"id": "x", "position": 1, "key": "blue", "crowd": "red", "change": "replace", "share": 2/3},
        {"id": "x", "position": 4, "key": "up", "crowd": "", "change": "drop", "share": 2/3},
        {"id": "x", "position": 9, "key": "", "crowd": "over us", "change": "add", "share": 2/3},
    ]
    hidden, _ = run(capsys, "places", *args, "--ids-only")
    assert hidden == [{k: v for k, v in p.items() if k not in ("key", "crowd")} for p in places]
    assert run(capsys, "places", *args, "--share", "0.7")[0] == []
    repaired, note = run(capsys, "repair", *args)
    assert repaired == [{"id": "x", "text": fixed}, {"id": "y", "text": "home"}]
    assert "Changes: 3 (key words: 2, gaps: 1)" in note


def test_tied_alternatives_and_alignment_of_repeated_words(tmp_path, capsys):
    key = write(tmp_path / "key", x="the the cat", y="first")
    a = write(tmp_path / "a", x="the cat", y="third")
    b = write(tmp_path / "b", x="the the cat", y="second")
    for order in [(a, b), (b, a)]:
        flags, _ = run(capsys, "places", *order, "--key", key)
        assert flags == [
            {"id": "x", "position": 0, "key": "the", "crowd": "", "change": "drop", "share": 0.5},
            {"id": "y", "position": 0, "key": "first", "crowd": "second", "change": "replace", "share": 0.5},
        ]


def test_rank_keeps_equal_readers_but_excludes_self_and_key(tmp_path, capsys):
    files = [write(tmp_path / name, x=word) for name, word in zip("abcd", "aabc", strict=True)]
    key = write(tmp_path / "key", x="b")
    result, _ = run(capsys, "rank", *files, "--key", key)
    rows = result["recognizers"]
    assert [r["mean_edits"] for r in rows] == [2/3, 2/3, 1, 1]
    assert [r["crowd_place"] for r in rows] == [1.5, 1.5, 3.5, 3.5]
    assert [r["key_place"] for r in rows] == [3, 3, 1, 3]
    assert [r["gain_with_key"] for r in rows] == [-1.5, -1.5, 2.5, 0.5]
    assert [r["wer_pct"] for r in rows] == [100, 100, 0, 100]
    assert result["spearman"] == pytest.approx(-1 / math.sqrt(3))
    assert (result["key_crowd_place"], result["out_of"], result["key_crowd_pct"]) == (3, 5, 75)


def test_rank_counts_drops_and_additions_from_the_key_outwards(tmp_path, capsys):
    key = write(tmp_path / "key", x="we walk home", y="yes")
    short = write(tmp_path / "short", x="we home", y="no")
    long = write(tmp_path / "long", x="we walk home right now", y="yes")
    result, _ = run(capsys, "rank", short, long, "--key", key)
    parts = {r["file"]: (r["wrong_pct"], r["dropped_pct"], r["added_pct"]) for r in result["recognizers"]}
    assert parts == {short: (25, 25, 0), long: (0, 0, 50)}


def test_rank_counts_compound_parts_even_when_the_score_is_perfect(tmp_path, capsys):
    key = write(tmp_path / "key", x="white paper")
    joined = write(tmp_path / "joined", x="whitepaper")
    split = write(tmp_path / "split", x="white paper")
    result, _ = run(capsys, "rank", joined, split, "--key", key)
    row = next(r for r in result["recognizers"] if r["file"] == joined)
    assert row["wer_pct"] == 0
    assert (row["wrong_pct"], row["dropped_pct"], row["added_pct"]) == (50, 50, 0)


def test_rank_without_key_uses_median_total_not_mean_of_clip_rates(tmp_path, capsys):
    a = write(tmp_path / "a", x="a", y="")
    b = write(tmp_path / "b", y="b", x="a")
    c = write(tmp_path / "c", x="a", y="b c d e")
    result, _ = run(capsys, "rank", a, b, c)
    rows = result["recognizers"]
    assert result["median_words"] == 2
    assert [r["file"] for r in rows] == [b, a, c]
    assert [r["crowd_pct"] for r in rows] == [100, 125, 175]
    assert "key_crowd_place" not in result


def panel(capsys, tmp_path, lines):
    files = [write(tmp_path / name, x=text) for name, text in lines.items()]
    result, _ = run(capsys, "rank", *files, "--panel", "3")
    return {Path(r["file"]).name: (r["crowd_place"], r["panel_edits"], r["panel_place"]) for r in result["recognizers"]}


def test_panel_votes_down_a_popular_mistake(tmp_path, capsys):
    right, weak = "we met at nine", {n: f"we met nine {n}" for n in "pqr"}
    rows = panel(capsys, tmp_path, {"a": right, "b": right, "c": right, "short": "we met nine"} | weak)
    # Dropping "at" is popular, so the crowd puts "short" first. Two of the three closest readers restore the word.
    assert rows["short"] == (1, 1, 4)
    assert rows["a"] == rows["b"] == rows["c"] == (3, 0, 2)
    assert rows["p"] == rows["q"] == rows["r"] == (6, 2, 6)
    assert list(rows)[:3] == ["a", "b", "c"]


def test_nobody_votes_on_the_text_it_is_judged_by(tmp_path, capsys):
    right, weak = "we met at nine", {n: f"we met nine {n}" for n in "pq"}
    rows = panel(capsys, tmp_path, {"a": right, "b": right, "short": "we met nine"} | weak)
    # Without its own vote, "a" has only "b" on its side against "short" and "p".
    assert rows["a"] == rows["b"] == (2.5, 1, 2)
    assert rows["p"] == rows["q"] == (4.5, 2, 4.5)


def test_alarm_compares_the_key_with_the_panel(tmp_path, capsys):
    said = "we met nine times this year in the old house by the lake and ate fish".split()
    lines, free = {}, iter(range(len(said)))
    for mistakes in range(6):  # reader k has k mistakes, at places where nobody else has one
        at = [next(free) for _ in range(mistakes)]
        lines[f"r{mistakes}"] = " ".join("wrong" if i in at else w for i, w in enumerate(said))
    files = [write(tmp_path / name, x=line) for name, line in lines.items()]
    good, flawed = write(tmp_path / "good", x=" ".join(said)), write(tmp_path / "flawed", x=lines["r5"])
    result, _ = run(capsys, "rank", *files, "--panel", "3", "--key", good)
    assert result["key_panel_spearman"] == pytest.approx(1)
    result, _ = run(capsys, "rank", *files, "--panel", "3", "--key", flawed)
    assert result["key_panel_spearman"] == pytest.approx(1 / 7)  # the last reader jumps to the first place
    result, _ = run(capsys, "rank", *files, "--panel", "3")
    assert "key_panel_spearman" not in result


@pytest.mark.parametrize("size", ["2", "4", "1", "5"])
def test_panel_size_must_allow_a_majority_without_the_judged_reader(tmp_path, capsys, size):
    files = [write(tmp_path / name, x="we met") for name in "abcde"]
    with pytest.raises(SystemExit):
        audit.main(["rank", *files, "--panel", size])
    assert "--panel" in capsys.readouterr().err


def test_left_out_vote_can_change_the_repair_for_only_one_reader(tmp_path, capsys):
    key = write(tmp_path / "key", x="blue")
    files = [write(tmp_path / name, x=word) for name, word in zip("abc", ("red", "blue", "blue"), strict=True)]
    result, _ = run(capsys, "credit", *files, "--key", key)
    rows = result["recognizers"]
    # Red sees two blues; each blue sees a tie, enough for red to replace the key.
    assert [r["places"] for r in rows] == [0, 1, 1]
    assert [r["repaired_errors"] for r in rows] == [1, 1, 1]
    assert [r["credit"] for r in rows] == [0, 2, 2]
    assert rows[0]["kept_key_pct"] is None
    assert result["L"] is result["B"] is result["predicted_spearman"] is None


def test_credit_separates_repeating_the_key_from_a_third_word(tmp_path, capsys):
    key = write(tmp_path / "key", x="blue")
    files = [write(tmp_path / str(i), x=w) for i, w in enumerate(["red"] * 3 + ["blue", "green"])]
    result, _ = run(capsys, "credit", *files, "--key", key)
    rows = result["recognizers"]
    assert [r["kept_key_pct"] for r in rows] == [0, 0, 0, 100, 0]
    assert [r["credit"] for r in rows] == [0, 0, 0, 2, 1]
    assert result["L"] == pytest.approx(math.sqrt(8/3))
    assert result["B"] == pytest.approx(1.5)
    assert result["predicted_spearman"] == pytest.approx(6 / math.pi * math.asin(-math.sqrt(3/8) / 2))


def test_one_disputed_gap_can_cost_several_words(tmp_path, capsys):
    key = write(tmp_path / "key", x="")
    files = [write(tmp_path / str(i), x=w) for i, w in enumerate(["come home", "come home", ""])]
    result, _ = run(capsys, "credit", *files, "--key", key)
    silent = result["recognizers"][2]
    assert (silent["kept_key"], silent["places"], silent["credit"], silent["repaired_errors"]) == (1, 1, 4, 2)
    assert run(capsys, "repair", *files, "--key", key)[0] == [{"id": "x", "text": "come home"}]


def test_leaderboard_rows_can_supply_or_override_the_key(tmp_path, capsys):
    files = []
    for name in "ab":
        row = {"audio_filepath": "clip", "pred_text": "white paper", "text": "Whitepaper!"}
        path = tmp_path / name
        path.write_text(json.dumps(row) + "\n")
        files.append(str(path))
    result, _ = run(capsys, "rank", *files)
    assert result["key_words"] == 1
    assert result["key_crowd_place"] == 1
    assert result["spearman"] is None
    assert result["recognizers"][0]["wer_pct"] == 0
    key = write(tmp_path / "override", clip="black paper")
    result, _ = run(capsys, "rank", *files, "--key", key)
    assert result["recognizers"][0]["wer_pct"] == 50


@pytest.mark.parametrize(("left", "right", "expected"), [
    ("", "", 0), ("one two", "", 2), ("white paper", "whitepaper", 0),
    ("notebook shop", "note book store", 1), ("a b c def here", "abc d e f now", 1),
    ("a b c", "a abc", 1), ("ab cd", "a bcd", 2), ("we got wet", "we left", 2),
])
def test_fallback_matches_leaderboard_edit_counts(monkeypatch, left, right, expected):
    a, b = tuple(left.split()), tuple(right.split())
    assert audit.distance(a, b) == expected
    monkeypatch.setattr(audit, "kaldialign", None)
    assert audit.distance(a, b) == expected
    monkeypatch.setattr(audit, "Levenshtein", None)
    assert audit.distance(b, a) == expected


def test_missing_leaderboard_prediction_cannot_score_as_a_perfect_copy(tmp_path):
    a = write(tmp_path / "a", clip="we met")
    b = tmp_path / "b"
    b.write_text('{"audio_filepath":"clip","text":"we met"}\n')
    with pytest.raises(ValueError, match="pred_text for clip"):
        audit.main(["rank", a, str(b)])


def test_credit_with_no_extensions_keeps_the_common_prefix(monkeypatch, tmp_path, capsys):
    # The key drops the second "the" while this reader changes the first: no shared mistake.
    monkeypatch.setattr(audit, "Levenshtein", None)
    monkeypatch.setattr(audit, "kaldialign", None)
    key = write(tmp_path / "key", x="the cat")
    files = [write(tmp_path / str(i), x=w) for i, w in enumerate(["the the cat", "the the cat", "a the cat"])]
    result, _ = run(capsys, "credit", *files, "--key", key)
    other = result["recognizers"][2]
    assert (other["places"], other["repaired_errors"], other["credit"]) == (1, 1, 0)


def test_mismatched_and_repeated_ids_are_named(tmp_path):
    a = write(tmp_path / "a", x="one", y="two")
    b = write(tmp_path / "b", z="three", x="one")
    with pytest.raises(ValueError, match="missing ids .*y.*extra ids .*z"):
        audit.main(["rank", a, b])
    with pytest.raises(ValueError, match="missing ids .*y.*extra ids .*z"):
        audit.main(["repair", a, "--key", b])
    duplicate = tmp_path / "duplicate"
    duplicate.write_text('{"id":"two","text":"x"}\n' * 2)
    with pytest.raises(ValueError, match="duplicate id two"):
        audit.main(["rank", a, str(duplicate)])


def test_the_checked_part_corrects_what_the_panel_gets_wrong(tmp_path, capsys):
    # Everybody but "careful" leaves out the "um" that was said, so the panel charges only that one for it.
    clips = [f"c{i}" for i in range(10)]
    texts = {n: dict.fromkeys(clips, "we met at nine") for n in "abcd"}
    texts["careful"] = dict.fromkeys(clips, "um we met at nine")
    texts["d"]["c7"] = "we met at five"
    files = [write(tmp_path / name, **lines) for name, lines in texts.items()]
    checked = write(tmp_path / "part", c1="um we met at nine", c4="um we met at nine")
    result, _ = run(capsys, "estimate", *files, "--checked", checked, "--panel", "3")
    assert (result["recordings"], result["checked"], result["checked_words"]) == (10, 2, 10)
    rows = {Path(r["file"]).name: r for r in result["recognizers"]}
    assert Path(result["recognizers"][0]["file"]).name == "careful"
    assert rows["careful"]["wer_pct"] == pytest.approx(0) and rows["careful"]["margin_95"] == pytest.approx(0)
    assert (rows["a"]["wer_pct"], rows["a"]["behind_first"]) == pytest.approx((20, 20))
    assert rows["d"]["wer_pct"] == pytest.approx(22)  # its mistake in c7 counts although nobody has checked c7


def test_estimate_is_exact_if_everything_is_checked(tmp_path, capsys):
    said = {"x": "the old crew has stayed", "y": "there was wind"}
    texts = {"a": said, "b": said | {"x": "the old crew stayed"},
             "c": {"x": "an old crew stays", "y": "there was no wind"}}
    files = [write(tmp_path / name, **lines) for name, lines in (texts | {"d": said}).items()]
    result, _ = run(capsys, "estimate", *files, "--checked", write(tmp_path / "part", **said), "--panel", "3")
    rates = {Path(r["file"]).name: (r["wer_pct"], r["margin_95"]) for r in result["recognizers"]}
    assert rates == {"a": (0, 0), "d": (0, 0), "b": (pytest.approx(100 / 8), 0), "c": (pytest.approx(400 / 8), 0)}


def test_margins_for_new_recordings_stay_if_everything_is_checked(tmp_path, capsys):
    said = {f"c{i}": "a b c d e" for i in range(4)}
    files = [write(tmp_path / name, **said) for name in "abc"]
    files.append(write(tmp_path / "d", **said | {"c0": "a b c d x", "c1": "a b x y z"}))
    result, _ = run(capsys, "estimate", *files, "--checked", write(tmp_path / "part", **said), "--panel", "3",
                    "--new-recordings")
    row = result["recognizers"][-1]
    assert row["wer_pct"] == pytest.approx(20)
    # Mean one error, squares 0, 4, 1, 1: sqrt(6 / 3 / 4) errors of five words.
    assert row["margin_95"] == row["behind_first_margin_95"] == pytest.approx(1.96 * 100 * (6 / 3 / 4) ** 0.5 / 5)


def test_recordings_without_a_careful_text_narrow_the_margins_for_new_ones(tmp_path, capsys):
    # Reader "d" gets one word of every fourth recording wrong. The panel counts all of these, checked or not.
    said = {f"c{i:02}": "we met at nine" for i in range(40)}
    slip = {clip: text if i % 4 else "we met at five" for i, (clip, text) in enumerate(said.items())}
    part = {clip: said[clip] for clip in list(said)[:8]}

    def margin(clips):
        files = [write(tmp_path / name, **{c: texts[c] for c in clips})
                 for name, texts in {"a": said, "b": said, "c": said, "d": slip}.items()]
        result, _ = run(capsys, "estimate", *files, "--checked", write(tmp_path / "part", **part), "--panel", "3",
                        "--new-recordings")
        return result["recognizers"][-1]["wer_pct"], result["recognizers"][-1]["margin_95"]

    alone, more = margin(part), margin(said)
    assert alone[0] == more[0] == pytest.approx(100 / 16)
    assert more[1] == pytest.approx(alone[1] / 5 ** 0.5)  # five times the recordings, and the panel is never wrong


def test_without_a_panel_only_the_checked_recordings_count(tmp_path, capsys):
    said = {f"c{i}": "a b c d e" for i in range(8)}
    old = write(tmp_path / "old", **said | {"c0": "a b c d x", "c1": "a b x y z", "c7": "x x x x x"})
    new = write(tmp_path / "new", **said | {"c1": "a b x y z"})
    part = write(tmp_path / "part", **{clip: said[clip] for clip in ("c0", "c1", "c2", "c3")})
    result, _ = run(capsys, "estimate", old, new, "--checked", part, "--panel", "0")
    better, worse = result["recognizers"]
    assert (Path(better["file"]).name, better["wer_pct"], worse["wer_pct"]) == ("new", 15, 20)  # not the errors in c7
    # They differ by one error in one of four recordings of five words: squares 9, 1, 1, 1 sixteenths.
    assert worse["behind_first_margin_95"] == pytest.approx(1.96 * 100 * (12 / 16 / 3 / 4 * 0.5) ** 0.5 / 5)


def test_checked_recordings_must_be_among_the_others(tmp_path, capsys):
    files = [write(tmp_path / name, x="one", y="two") for name in "abcd"]
    with pytest.raises(ValueError, match="extra ids .*z"):
        audit.main(["estimate", *files, "--checked", write(tmp_path / "part", x="one", z="three"), "--panel", "3"])
    with pytest.raises(ValueError, match="two or more"):
        audit.main(["estimate", *files, "--checked", write(tmp_path / "part", x="one"), "--panel", "3"])
    with pytest.raises(SystemExit):
        audit.main(["estimate", *files, "--checked", write(tmp_path / "part", x="one", y="two")])  # five need a sixth
    assert "--panel" in capsys.readouterr().err


def test_draw_prints_a_random_part_that_does_not_depend_on_the_order_of_the_file(tmp_path, capsys):
    clips = {f"c{i:02}": "we met" for i in range(50)}
    a, b = write(tmp_path / "a", **clips), write(tmp_path / "b", **dict(reversed(clips.items())))
    drawn = []
    for args in ([a], [b], [a, "--seed", "2"]):
        audit.main(["draw", *args])
        drawn.append(capsys.readouterr().out.split())
    assert drawn[0] == drawn[1] != drawn[2]
    assert len(set(drawn[0])) == 10 and set(drawn[0]) < set(clips)


def test_a_key_that_spells_numbers_out_is_reported_unless_the_rules_unify_them(tmp_path, capsys):
    files = [write(tmp_path / name, x="at 25 we met", y="we left") for name in "abc"]
    spelled = write(tmp_path / "key", x="at twenty-five we met", y="we left")
    digits = write(tmp_path / "same", x="at 25 we met", y="we left")
    warned = ["--normalizer" in run(capsys, "rank", *files, "--key", key, *more)[1]
              for key, more in ((spelled, []), (digits, []), (spelled, ["--normalized"]))]
    assert warned == [True, False, False]
