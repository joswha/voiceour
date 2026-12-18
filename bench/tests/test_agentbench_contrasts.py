import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import controls  # noqa: E402
from contrasts import KINDS, check_cues, literal_readings, load_pairs  # noqa: E402
from score import score_rows  # noqa: E402


@pytest.mark.parametrize(
    ("spoken", "target"),
    [
        ("double dash dry dash run", "--dry-run"),
        ("docker hyphen compose dot Y M L", "docker-compose.yml"),
        ("snake case max pool size", "max_pool_size"),
        ("camel case I D token", "idToken"),
        ("dash capital R", "-R"),
    ],
)
def test_cues_that_name_every_symbol_and_capital_are_accepted(spoken, target):
    check_cues("row", {"spoken": spoken, "target_terms": [target]})


@pytest.mark.parametrize(
    ("spoken", "target"),
    [
        ("dash dash dry run", "--dry-run"),  # the inner hyphen is never said
        ("dash R", "-R"),  # nothing says the letter is a capital
        ("capital max pool size", "MaxPoolSize"),  # one capital cue for three capitals
        ("camel case max pool size", "max_pool_size"),  # a casing style on a target without capitals
        ("user at example dot com", "user@example.com"),  # a symbol without a cue word
    ],
)
def test_cues_that_leave_the_spelling_to_guesswork_are_refused(spoken, target):
    with pytest.raises(ValueError, match="spoken cues"):
        check_cues("row", {"spoken": spoken, "target_terms": [target]})


def test_only_a_cue_that_runs_into_the_next_word_has_a_literal_reading():
    prose = "Slash prices, add a dash of red to the dashboard on the dot, then check the capital letter."
    assert literal_readings(prose) == {"/prices", "-of", "a-of", "Letter"}


def test_frozen_pairs_need_the_syntax_written_and_never_fire_on_what_was_said():
    pairs = load_pairs()
    rows = [
        {**row, "audio_path": f"{row['id']}.wav", "audio_sha256": "0" * 64, "audio_bytes": 0}
        for row in controls.manifest_rows(pairs, [name for name, _ in controls.VOICES])
    ]
    written = score_rows(rows, [row["reference"] for row in rows])["totals"]
    heard = score_rows(rows, [row["spoken"] for row in rows])["totals"]
    assert (written["positive_rows"], written["negative_only_rows"]) == (len(pairs), len(pairs))
    assert (written["targets"]["misses"], heard["targets"]["misses"]) == (0, 12 * len(KINDS))
    assert written["forbidden"]["negative_only"]["hits"] == heard["forbidden"]["negative_only"]["hits"] == 0
