import io
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import catalog  # noqa: E402
from catalog import LINKS, cspell, entries, fetch, fields, spellings, stem  # noqa: E402


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Vision Transformer (ViT)", ["Vision Transformer", "ViT"]),  # the abbreviation is a spelling of its own
        ("Kublr (member)", ["Kublr"]),
        ("FLUX.2 [pro] (free)", ["FLUX.2"]),
        ('".NET"', [".NET"]),
        ("**pg\\_back**", ["pg_back"]),
        ("Ade\u0301lie  Linux\r", ["Ad\u00e9lie Linux"]),  # one composed form, whatever the source typed
        ("Weights & Biases", ["Weights & Biases"]),
        ("Learn Go Programming the Easy Way", []),  # a title, not a name
        ("Why program in TypeScript?", []),
        ("钨极", []),
        ("1.1.1.1", []),
        ("C", []),
    ],
)
def test_an_entry_yields_only_its_exact_name_forms(raw, expected):
    assert spellings(raw) == expected


def test_a_list_names_the_project_each_item_leads_with():
    text = (
        "- [ripgrep](https://x.dev) - Faster than [grep](https://y.dev).\n"
        "- [![OSS][icon]](https://github.com/a/b) [Cura](https://cura.dev) - Slicer.\n"
        "| [Langfuse](https://langfuse.com) | [docs](https://z.dev) |\n"
        "* **[Kedro](https://kedro.org)**\n"
        "- [Awesome Rust](https://github.com/r/awesome-rust)\n"
        "See [the guide](https://guide.dev) and [Contents](#contents).\n"
    )
    assert LINKS("README.md", text) == ["ripgrep", "Cura", "Langfuse", "Kedro"]


def test_dictionary_comments_and_compound_affixes_are_not_words():
    words = cspell("x.txt", "# header\nETag # entity tag\n*Auth*\nPre+\n!blocked\nerror level\n")
    assert [form for word in words for form in spellings(word)] == ["ETag", "error level"]


def test_only_the_named_fields_are_read_through_nested_aliases():
    text = '[{"title": "Deep Lake", "slug": "x", "aliases": {"aka": ["Activeloop"], "loc": {"zh": "y"}}}]'
    assert list(fields("title", "aka")("icons.json", text)) == ["Deep Lake", "Activeloop"]


def test_a_versioned_formula_is_named_without_its_version():
    assert stem("Formula/p/python@3.12.rb", "") == ["python"]
    assert stem("api/AbortController.json", "") == ["AbortController"]


def test_an_archive_yields_aliases_and_nothing_outside_what_was_asked():
    body = io.BytesIO()
    with tarfile.open(fileobj=body, mode="w:gz") as archive:
        for name, data in (("core-1a2b/LICENSE", b"BSD"), ("core-1a2b/docs/LICENSE", b"other")):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        link = tarfile.TarInfo("core-1a2b/Aliases/python3")
        link.type, link.linkname = tarfile.SYMTYPE, "../Formula/p/python@3.12.rb"
        archive.addfile(link)
    wanted = {"LICENSE", "Aliases/python3"}.__contains__
    found = list(entries("https://host/core/tar.gz/1a2b", body.getvalue(), wanted))
    assert found == [("LICENSE", b"BSD"), ("Aliases/python3", b"")]


def test_replay_is_offline_and_rejects_changed_bytes(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog, "ROOT", tmp_path)
    monkeypatch.setattr(catalog.urllib.request, "urlopen", lambda *a, **k: pytest.fail("network used offline"))
    with pytest.raises(FileNotFoundError, match="--download"):
        fetch("https://host/a.txt", catalog.sha(b"pinned"), download=False)
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache/host_a.txt").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="mismatch"):
        fetch("https://host/a.txt", catalog.sha(b"pinned"), download=True)
