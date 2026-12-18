import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
from phones import Index  # noqa: E402

ORDINARY = set(
    "base cube cuttle engine git hub jason latex node pie react see sequel super swift the torch use we with".split()
)
TERMS = ["GitHub", "PyTorch", "JSON", "nginx", "cmux", "SQL", "Node.js", "C++", "k8s", "base64", "kubectl"]
TERMS += ["Supabase", "LaTeX", "Swift", "React", "--force", "pull request", "Grafana"]
INDEX = Index(TERMS, ORDINARY)


def first(text: str) -> str:
    return INDEX.query(text)[0]


def test_split_merged_and_spoken_spellings_reach_the_exact_name():
    heard = {
        "push to git hub": "GitHub",
        "open a pullrequest": "pull request",
        "the pull requests": "pull request",
        "a node dot js server": "Node.js",
        "written in c plus plus": "C++",
        "the k eight s cluster": "k8s",
        "base sixty four it": "base64",
        "open see mux": "cmux",
        "dash dash force it": "--force",
        "GitHub's page": "GitHub",
    }
    assert {text: first(text) for text in heard} == heard


def test_ordinary_words_that_sound_like_a_name_retrieve_it():
    heard = {
        "trained with pie torch": "PyTorch",
        "parse the jason": "JSON",
        "restart engine x": "nginx",
        "the sequel query": "SQL",
        "cube cuttle get": "kubectl",
        "a super base table": "Supabase",
        "the graphana board": "Grafana",
    }
    assert {text: text if (found := INDEX.query(text)) == [] else found[0] for text in heard} == heard


def test_a_dictionary_word_keeps_its_name_but_yields_to_stronger_evidence():
    # Lowercase "latex" still reaches the mixed-case name first; "swift" and "react" stay, behind the non-word.
    assert first("write it in latex") == "LaTeX"
    found = INDEX.query("we react with swift on github")
    assert found[0] == "GitHub"
    assert {"React", "Swift"} <= set(found)


def test_function_words_that_name_letters_are_not_strong_evidence():
    index = Index(["CUR", "Zephyrine"], ORDINARY)
    assert index.query("see you are on zefferine")[0] == "Zephyrine"


def test_results_are_distinct_supplied_terms_within_k():
    index = Index(["Redis", "redis", "REDIS", "Redis", ""], ORDINARY)
    found = index.query("the reddis cache and redis", k=2)
    assert len(found) == len(set(found)) == 2
    assert set(found) < {"Redis", "redis", "REDIS"}
    assert index.query("the reddis cache", k=0) == []
    assert INDEX.query("") == INDEX.query("?! ...") == []
