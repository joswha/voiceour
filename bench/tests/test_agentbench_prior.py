import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import prior  # noqa: E402


def counted(text: str, kind: str = "md") -> list[str]:
    return [item for item in prior.read(text, kind) if item]


def table(*documents: tuple[int, str]) -> dict[str, tuple[int, int]]:
    corpus = prior.Corpus()
    for publisher, text in documents:
        corpus.add(prior.read(text, "md"), 1 << publisher)
    return {term: (count, files) for files, count, term in corpus.rows()}


def test_markdown_counts_prose_and_inline_code_only():
    text = (
        "---\ntitle: Hidden Title\n---\n# Using uv\n\n"
        "run `uv sync` with [the PyTorch index](https://download.pytorch.org/whl) now.\n\n"
        "```sh\npip install torch\n```\n"
    )
    assert counted(text) == ["uv", "run", "uv", "sync", "with", "the", "PyTorch", "index", "now"]


def test_markdown_templates_tables_and_command_lines():
    text = (
        '{{< glossary_tooltip text="Pod" term_id="pod" >}} is small. '
        'a {{< glossary_tooltip text="kubelet" term_id="kubelet" >}} runs.\n\n'
        "| Tool | use |\n| --- | --- |\n| etcd | the store |\n\n"
        "`kubectl get pods {{name}}`\n"
    )
    assert counted(text) == ["is", "small", "a", "kubelet", "runs", "use", "etcd", "the", "store"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Docker runs it. Docker again.", ["runs", "it", "again"]),  # a sentence capital is no evidence
        ("We use Docker here.", ["use", "Docker", "here"]),
        ("PyTorch and kubectl lead. kubectl too.", ["PyTorch", "and", "kubectl", "lead", "kubectl", "too"]),
        ('See **Settings** and "Save" now.', ["and", "now"]),  # emphasis and quotation capitalise labels
    ],
)
def test_capital_counts_only_where_the_writer_chose_it(text, expected):
    assert counted(text) == expected


def test_forms_keep_their_punctuation():
    text = "we ship Node.js, C++, C#, .NET, CI/CD and gRPC's client/server over I/O, not src/app.py or --flag."
    assert counted(text) == [
        "we", "ship", "Node.js", "C++", "C#", ".NET", "CI/CD", "and", "gRPC", "client", "server", "over", "I/O",
        "not", "or",
    ]  # fmt: skip


def test_phrase_is_a_whole_run_of_chosen_capitals():
    items = prior.read("we use Hugging Face and Visual Studio Code daily. Docker Compose helps.", "md")
    assert list(prior.phrases(items)) == ["Hugging Face", "Visual Studio Code"]


def test_rst_drops_literal_blocks_directives_and_role_markup():
    text = (
        "Title\n=====\n\n"
        "use :class:`~torch.nn.Module` or :ref:`the guide <guide-label>` like this::\n\n    import torch\n\n"
        ".. code-block:: python\n\n    x = torch.ones(1)\n\n"
        ".. note::\n   set ``requires_grad`` first.\n"
    )
    assert counted(text, "rst") == [
        "use", "Module", "or", "the", "guide", "like", "this", "set", "requires_grad", "first",
    ]  # fmt: skip


def test_sgml_keeps_inline_text_and_drops_listings():
    text = (
        "<sect1><title>Routine Vacuuming</title><para>run <command>VACUUM</command> in "
        "<productname>PostgreSQL</productname>'s shell.</para><programlisting>SELECT 1;</programlisting></sect1>"
    )
    assert counted(text, "sgml") == ["run", "VACUUM", "in", "PostgreSQL", "shell"]


def test_selection_leaves_out_people_and_release_history():
    source = prior.Source("o/r", "c", "MIT", ("LICENSE",), r"^docs/.*\.md$", 0, "", exclude=r"^docs/api/")
    paths = ("docs/guide.md", "docs/api/x.md", "docs/blog/post.md", "docs/release-notes.md", "docs/team/a.md", "a.md")
    assert [path for path in paths if prior.selected(source, path)] == ["docs/guide.md"]


def test_every_single_token_is_a_row_and_spaced_spellings_compete(monkeypatch):
    monkeypatch.setattr(prior, "MIN_DOCUMENTS", 2)
    rows = table(
        (0, "we like WebSocket and a web socket."),
        (1, "the WebSocket and one web socket, never websocket or zebra."),
        (1, "another web page"),
    )
    assert rows["WebSocket"] == (2, 2)
    assert rows["websocket"] == rows["zebra"] == (1, 1)  # one document from one publisher is still a row
    assert rows["web socket"] == (2, 2)
    assert "web page" not in rows  # no single token is spelled with those letters


def test_capitalised_phrase_needs_support_and_dominance(monkeypatch):
    monkeypatch.setattr(prior, "BRAND_DOCUMENTS", 2)
    monkeypatch.setattr(prior, "BRAND_PUBLISHERS", 2)
    rows = table(
        (0, "we use Hugging Face and read Getting Started."),
        (1, "they use Hugging Face and skip Getting Started after getting started."),
        (2, "keep getting started, then getting started again"),
    )
    assert rows["Hugging Face"] == (2, 2)
    assert "Getting Started" not in rows and "getting started" not in rows  # mostly written in lowercase
