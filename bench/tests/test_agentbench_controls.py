import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from controls import check_pair, resolve_voices  # noqa: E402

LISTING = """\
Samantha (French (France)) fr_FR    # Bonjour, je m’appelle Samantha.
Samantha (English (US)) en_US    # Hello! My name is Samantha.
Daniel (English (UK)) en_GB    # Hello! My name is Daniel.
Karen               en_AU    # Hello! My name is Karen.
Moira (English (Ireland)) en_IE    # Hello! My name is Moira.
Rishi (English (India)) en_IN    # Hello! My name is Rishi.
Tessa               en_ZA    # Hello! My name is Tessa.
"""
GO = {"reference": "Write the service in Go.", "target_terms": ["Go"], "forbidden_terms": []}
HOME = "We should go home."


def test_voices_resolve_to_the_exact_name_in_the_requested_locale():
    assert resolve_voices(LISTING) == [
        "Samantha (English (US))",
        "Daniel (English (UK))",
        "Karen",
        "Moira (English (Ireland))",
        "Rishi (English (India))",
        "Tessa",
    ]
    with pytest.raises(ValueError, match="Tessa"):
        resolve_voices(LISTING.replace("Tessa ", "Tess "))


@pytest.mark.parametrize(
    ("term", "confusable", "error"),
    [
        # Sentence case turns the ordinary word into the forbidden surface, so a correct transcript would fire.
        (GO, {"reference": "Go home before it rains.", "target_terms": [], "forbidden_terms": ["Go"]}, "occur in"),
        # "C" inside "C++" is part of a longer token, so it is no opportunity.
        (
            {"reference": "Write the parser in C++.", "target_terms": ["C"], "forbidden_terms": []},
            {"reference": "We can see the sea.", "target_terms": [], "forbidden_terms": ["C"]},
            "not whole tokens",
        ),
        (GO, {"reference": HOME, "target_terms": [], "forbidden_terms": ["Rust"]}, "forbids none"),
        (GO, {"reference": HOME, "target_terms": [], "forbidden_terms": ["Go", "Go"]}, "repeated term"),
    ],
    ids=["sentence-case", "longer-token", "no-contrast", "repeated"],
)
def test_pairs_that_would_score_unfairly_are_refused(term, confusable, error):
    with pytest.raises(ValueError, match=error):
        check_pair({"pair_id": "go", "contrast": "case", "term": term, "confusable": confusable})
