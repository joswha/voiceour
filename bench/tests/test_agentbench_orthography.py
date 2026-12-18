import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from orthography import Spelling, build, key  # noqa: E402


def test_spelling_prior_respects_competing_spellings_including_lowercase():
    docs = [
        {"term": "PyTest", "count": 30, "documents": 3}, {"term": "pytest", "count": 10, "documents": 2},
        {"term": "KeyDB", "count": 30, "documents": 4}, {"term": "keydb", "count": 11, "documents": 4},
        {"term": "k8s", "count": 10, "documents": 1}, {"term": "FooBar", "count": 100, "documents": 1},
    ]
    catalogue = ["Pytest", "KeyDB", "K8s", "FTP", "ZigLang", "Ziglang", "Next", "ADB", "98", "XY"]
    assert build(docs, catalogue, {"next"}, {"adb"}) == {"pytest": "PyTest", "ftp": "FTP"}


def test_articles_and_pronouns_are_not_spelling_cues():
    ordinary = {"i", "copy", "a", "link", "w", "s"}
    table = build([], ["iCopy", "ALink", "AWS", "adb connect"], ordinary, set())
    decoder = Spelling(table, ordinary, set())
    text = "A link that I copy for A W S. Use ADB connect."
    assert decoder.render(text) == "A link that I copy for AWS. Use ADB connect."


def test_equivalent_spans_require_a_cue_and_cannot_swallow_paths_or_punctuation():
    names = ["DataKit", "DataKit2", "Foo.bar", "NewYork", "RDB", "ScriptJS", "TestOne", "PyPI"]
    decoder = Spelling({key(n): n for n in names}, {"data", "kit", "new", "york", "test", "one"}, {"pypi"})
    raw = "Use data kit 2, datakit or (foo bar). Set R D B to 3. New York, test one."
    expected = "Use DataKit2, DataKit or (Foo.bar). Set RDB to 3. New York, test one."
    assert decoder.render(raw) == expected
    assert decoder.render(expected) == expected
    untouched = "--datakit /datakit/foo datakit.txt datakit_id data kit data,kit VarDataKit scriptJs pypi"
    assert decoder.render(untouched) == untouched


def test_letter_runs_cannot_cross_newlines_or_join_six_words():
    decoder = Spelling({"redis": "Redis", "abcdef": "ABCdef"}, set(), set())
    raw = "R E D I S or R E\nD I S, not A B C D E F."
    assert decoder.render(raw) == "Redis or R E\nD I S, not A B C D E F."
