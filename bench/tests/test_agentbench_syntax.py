"""bench/agentbench/syntax.py: spoken structures with explicit evidence render; ordinary wording is untouched."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from syntax import render  # noqa: E402

RENDERED = [
    ("run it with dash dash dry dash run please", "run it with --dry-run please"),
    ("Double dash no dash verify, then push.", "--no-verify, then push."),
    ("pass double-hyphen quiet", "pass --quiet"),
    ("push dash dash set dash upstream dash to origin", "push --set-upstream-to origin"),
    ("do not pass dash dash depth 1 or dash v", "do not pass --depth 1 or -v"),
    ("tar dash x z f backup dot tar", "tar -xzf backup.tar"),
    ("grep dash capital R needle and drop the dash q flag", "grep -R needle and drop the -q flag"),
    ("open lib slash parse underscore tree dot rs now", "open lib/parse_tree.rs now"),
    ("cd dot dot slash dot dot slash tools", "cd ../../tools"),
    ("cd dot dot and list it", "cd .. and list it"),
    ("see tilde slash dot cache slash models", "see ~/.cache/models"),
    ("in dot cargo slash config dot toml", "in .cargo/config.toml"),
    ("docs slash build dash from dash source dot md", "docs/build-from-source.md"),
    ("docs slash how dash to dash build dot md", "docs/how-to-build.md"),
    ("rebase onto upstream slash trunk", "rebase onto upstream/trunk"),
    ("call double underscore repr underscore underscore", "call __repr__"),
    (
        "self dot underscore cache and self dot double underscore dict double underscore",
        "self._cache and self.__dict__",
    ),
    ("is underscore ready underscore yet", "is_ready_yet"),
    ("set all caps retry underscore limit to 3", "set RETRY_LIMIT to 3"),
    ("edit capital makefile dot inc and uppercase notice dot txt", "edit Makefile.inc and NOTICE.txt"),
    ("press capital G twice", "press G twice"),
    ("name it camel case fetch page count and export it", "name it fetchPageCount and export it"),
    ("snake_case Page Count is 4, PascalCase page count view", "page_count is 4, PageCountView"),
    ("bind 10 dot 0 dot 0 dot 7", "bind 10.0.0.7"),
    ('  say "dash dash force"\n\tthen stop\n', '  say "--force"\n\tthen stop\n'),
]

UNCHANGED = [
    "add a dash of salt and dot the i's",
    "I want to underscore the importance of tests",
    "compute the matrix dot product with dot notation",
    "click the three dot menu",
    "they will slash prices by 2 dot 5 percent, version two dot five",
    "use dash or underscore, not slash",
    "replace dot with underscore in keys",
    "add a trailing slash and a leading dot",
    "we use camel case for names and snake case here",
    "spell it with a capital T while raising capital is hard",
    "the Plotly Dash app and the Echo Dot speaker",
    "an em dash here, not the dash I added",
    "split on dot, tsx is fine",
    "do not dash off and slash through it",
    "use double underscore for private names",
    "the dash dash is used to end options",
    "write all caps readme and pay capital gains tax",
]


@pytest.mark.parametrize(("spoken", "written"), RENDERED)
def test_explicit_structures_render(spoken, written):
    assert render(spoken) == written
    assert render(written) == written


@pytest.mark.parametrize("text", UNCHANGED)
def test_ordinary_wording_is_untouched(text):
    assert render(text) == text
