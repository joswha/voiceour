import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from orthography import Spelling  # noqa: E402
from rescore import select  # noqa: E402

PRIOR = Spelling({"devkit": "DevKit", "go2": "Go2", "wave": "Wave", "kit": "Kit", "noentry": "NoEntry"},
                 {"the", "waves", "it", "save"}, {"devtool"})


def test_first_eligible_name_wins_without_combining_paths_or_overriding_spelling():
    text = "Use devked, then save it"
    paths = ["Use dev kit, then save it", "Use wave, then save it"]
    assert select(text, text, paths, PRIOR) == "Use DevKit, then save it"
    assert select(text, "Use DevKed, then save it", paths, PRIOR) == "Use DevKed, then save it"


@pytest.mark.parametrize(("before", "after"), [
    ("use waves today", "use wave today"), ("use go3", "use go2"), ("open --devked", "open devkit"),
    ("try devked or wavs", "try dev kit or wave"), ("use devtool", "use devkit"),
    ("use devked?", "use devkit."), ("not devked", "devkit"), ("do not", "no entry"),
    ("a b c d e f", "devkit"), ("DevTed", "devkit"), ("use devkit", "use kit"),
])
def test_rejects_digit_punctuation_scope_or_ordinary_word_damage(before, after):
    assert select(before, before, [after], PRIOR) == before
