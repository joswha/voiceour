import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import reserve  # noqa: E402

SESSION, SENTENCE, RECORDING, FAMILY, MENTION, NAMED = (
    "recording session used",
    "sentence id or normalized sentence used",
    "stored recording used",
    "term family labelled in a used row",
    "target mentioned in a used reference",
    "term or family key in a used reference or label",
)


@pytest.fixture(autouse=True)
def dictionary(monkeypatch):
    monkeypatch.setattr(reserve.tech, "ordinary_words", lambda: frozenset({"swarm", "use", "with", "now"}))


def take(take_id: int, text: str, *labels: str, session: str | None = "s1", offset: int | None = None) -> dict:
    return {
        "id": str(take_id),
        "sentence_id": f"sentence_{take_id}",
        "session_id": session,
        "text": text,
        "target_terms": list(labels),
        "shard": "data/audio.parquet",
        "audio_offset": 100 * take_id if offset is None else offset,
        "audio_length": 100,
    }


@pytest.mark.parametrize(
    ("candidate", "met"),
    [
        (take(1, "Use Dock now.", "Dock"), []),  # inside a longer used word only
        (take(2, "Use Nix now.", "Nix", session="s0"), [SESSION]),
        (take(3, "Use Nix now.", "Nix", session=None), ["recording session unknown"]),
        (take(4, "USE docker-swarm, with zig now!", "Nix"), [SENTENCE]),  # another sentence id, the same words
        (take(5, "Use Nix now.", "Nix", offset=0), [RECORDING]),
        (take(6, "Use Docker Compose now.", "Docker Compose"), [FAMILY, NAMED]),
        (take(7, "Use zig with Nix.", "zig"), [MENTION, NAMED]),  # used reference names it unlabelled, in another case
        (take(8, "Use Zig Fmt now.", "Zig Fmt"), [NAMED]),  # only its family key is in a used reference
        (take(9, "Use zig now.", "zig", session="s0", offset=0), [SESSION, RECORDING, MENTION, NAMED]),
    ],
)
def test_every_way_a_take_meets_a_used_take_is_named(candidate, met):
    used = [take(0, "Use Docker Swarm with Zig now.", "Docker Swarm", session="s0")]
    assert reserve.separation(used)(candidate) == met


def test_selection_keeps_one_take_per_family_and_sentence_and_never_backfills():
    zig, fmt, nix, bazel = (
        take(i, f"Use {label}.", label) for i, label in enumerate(("Zig", "Zig Fmt", "Nix", "Bazel"))
    )
    again = take(4, "use NIX", "use NIX")  # the Nix sentence under another id, labelled as another family
    takes = [zig, fmt, nix, bazel, again]
    kept = reserve.select(takes)
    assert len(kept) == 3 and bazel in kept
    assert sum(t in kept for t in (zig, fmt)) == 1 and sum(t in kept for t in (nix, again)) == 1
    assert reserve.select(takes[::-1]) == kept


def test_a_used_row_must_be_its_pinned_take():
    by_id = {"1": take(1, "Use Nix now.", "Nix", "now")}
    row = {"id": "fresh-eval-1", "reference": "Use Nix now.", "target_terms": ["Nix"]}
    assert reserve.described(row, "fresh-eval-", by_id) is by_id["1"]
    for other in ({"id": "fresh-eval-2"}, {"reference": "Use Nix."}, {"target_terms": ["Nix", "now"]}):
        with pytest.raises(ValueError, match="pinned metadata"):
            reserve.described({**row, **other}, "fresh-eval-", by_id)
