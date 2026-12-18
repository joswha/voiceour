import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import search  # noqa: E402


def test_any_path_counts_an_opportunity_once_and_cannot_buy_another_rows_miss():
    rows = [{"target_terms": [t]} for t in ("WebKit", "SDK", "RunKit")]
    greedy = ["web kit", "SDK", "run it"]
    choices = [["web kit", "WebKit", "WebKit."], ["RunKit"], ["run kit"]]
    assert search.coverage(rows, greedy, choices, search.term_matches) == {
        "greedy_misses": 2, "added_by_any_path": 1, "still_missing": 1,
    }
    assert search.coverage(rows, greedy, choices, search.letters) == {
        "greedy_misses": 1, "added_by_any_path": 1, "still_missing": 0,
    }


def test_path_decode_joins_partial_utf8_bytes_and_honours_the_nospeech_marker(tmp_path, monkeypatch):
    path = tmp_path / "tokenizer.json"
    vocab = {"<|nospeech|>": 1, "▁go": 2, "<0xC3>": 3, "<0xA9>": 4, "!": 5}
    path.write_text(json.dumps({"added_tokens": [{"id": 1, "special": True}], "model": {"vocab": vocab}}))
    monkeypatch.setattr(search, "TOKENIZER", path)
    monkeypatch.setitem(search.CHECKPOINT_SHA256, "tokenizer.json", search.digest(path))
    text = search.decoder()
    assert text([1, 5]) == ""
    assert text([1, 2, 3, 4, 5]) == "goé!"
