import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import fresh  # noqa: E402


@pytest.fixture(autouse=True)
def dictionary(monkeypatch):
    monkeypatch.setattr(fresh.tech, "ordinary_words", lambda: frozenset({"go", "swarm", "use", "now", "please"}))


def take(take_id: str, text: str, *labels: str, session: str | None = "s1") -> dict:
    return {
        "id": take_id,
        "sentence_id": f"sentence_{take_id}",
        "session_id": session,
        "text": text,
        "target_terms": list(labels),
        "mode": "bank",
        "prompt_source": "on-demand",
        "categories": [],
        "duration_s": 3.0,
        "clipped": False,
        "transcript_status": "script",
    }


@pytest.mark.parametrize(
    ("text", "label", "named"),
    [
        ("It runs on kubernetes.", "Helm", True),  # case differs
        ("Ship it with docker only.", "Helm", True),  # family key of a multiword term on its own
        ("Written in c++ and Node.js.", "Helm", True),  # symbols bound the term
        ("Let's go!", "Helm", True),
        ("Helm charts help.", "Docker Swarm", True),  # held-out term only among the labels
        ("Search Google for cargo and Nodexjs.", "Helm", False),  # inside longer words; the dot is literal
        ("A swarm of bees.", "Helm", False),  # a dictionary word after the first is no family key
    ],
)
def test_held_out_terms_and_family_keys_are_found_between_alphanumeric_boundaries(text, label, named):
    held = [take("held", "Run Go on Kubernetes.", "Go", "Kubernetes", "Docker Swarm", "C++", "Node.js")]
    assert fresh.naming([take("train", text, label)], held) == int(named)


def test_selection_keeps_one_take_per_family_and_backfills_only_after_them():
    zig, fmt, nix, bazel = (
        take(str(i), f"Use {label}.", label) for i, label in enumerate(("Zig", "Zig Fmt", "Nix", "Bazel"))
    )
    takes = [zig, fmt, nix, bazel]
    first = fresh.select(takes, 4)
    assert len(first) == 3 and sum(t in first for t in (zig, fmt)) == 1
    assert fresh.select(takes[::-1], 4) == first
    filled = fresh.select(takes, 4, backfill=True)
    assert filled[:3] == first and filled[3] in (zig, fmt)
    assert fresh.select(takes, 2, backfill=True) == first[:2]
    assert nix not in fresh.select(takes, 2, claimed={"nix"}, backfill=True)


def test_eligible_takes_need_a_known_session_and_an_unseen_sentence():
    apart = fresh.tech.sentence(take("held", "Use Nix, please.", "Nix"))
    kept, rejects = take("a", "Use Zig now.", "Zig"), Counter()
    takes = [
        kept,
        take("b", "Use Zig now.", "Zig", session=None),
        take("c", "Use Zig now.", "Zig", session="s2"),
        take("d", "use NIX please", "NIX"),  # another sentence id, the same words
    ]
    assert list(fresh.eligible(takes, {"s2"}, apart, rejects)) == [kept]
    assert rejects == {"recording session unknown or kept apart": 2, "sentence kept apart": 1}
