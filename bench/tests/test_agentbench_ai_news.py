import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import ai_news  # noqa: E402


def entity(reference: str, surface: str, occurrence: int = 0, shift: int = 0) -> dict:
    start = -1
    for _ in range(occurrence + 1):
        start = reference.index(surface, start + 1)
    end = start + shift + len(surface)
    return {"text": surface, "category": "products", "char_start": start + shift, "char_end": end}


def test_a_surface_is_one_target_and_wrong_offsets_or_part_tokens_are_left_out():
    reference = "Helm charts beat Helmfile, and Helm's Nix flake pins nixpkgs."
    entities = [
        entity(reference, "Helm"),
        entity(reference, "Helmfile"),
        entity(reference, "Helm", occurrence=2),  # the possessive: the same whole token again
        entity(reference, "Nix", shift=1),
        entity(reference, "pkgs"),
    ]
    kept, left_out = ai_news.labels(reference, entities)
    assert list(kept) == ["Helm", "Helmfile"]
    assert left_out == {"repeated in the row": 1, "offsets do not spell the text": 1, "not a whole token": 1}


def test_a_surface_annotated_inside_a_compound_is_a_target_only_through_its_own_whole_token():
    compound = "A retrieval-augmented-generation stack costs more."
    inside = [entity(compound, "retrieval-augmented-generation"), entity(compound, "generation")]
    assert list(ai_news.labels(compound, inside)[0]) == ["retrieval-augmented-generation"]
    assert ai_news.overlapping(inside) == 1

    reference = compound + " Plain generation is cheaper."
    entities = [*inside, entity(reference, "generation", occurrence=1)]
    kept, left_out = ai_news.labels(reference, entities)
    assert list(kept) == ["retrieval-augmented-generation", "generation"]
    assert left_out == {"repeated in the row": 1}
    assert ai_news.overlapping(entities) == 1


def test_a_restarted_segment_clock_marks_a_new_recording():
    takes = [
        {"start_time": "00:00:01.320", "end_time": "00:00:24.910"},
        {"start_time": "00:00:24.910", "end_time": "00:01:02.000"},
        {"start_time": "00:01:04.500", "end_time": "00:01:30.000"},  # a pause inside one recording
        {"start_time": "00:00:03.100", "end_time": "00:00:31.160"},
    ]
    assert ai_news.recordings(takes) == [0, 0, 0, 1]
