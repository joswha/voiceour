import io
import sys
import wave
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import embedded  # noqa: E402
import embedded_score as score  # noqa: E402


def test_eligibility_deduplicates_whole_prompts_and_applies_both_exclusions():
    prompts = ["त PHP छ", "त   ｐｈｐ छ", "PHP छ", "त X two छ", "त remove this now छ", "त PHP छ !"]
    out, reasons = embedded.selection(
        prompts, {3: {embedded.symbols.key("remove this now")}}, {2: {embedded.symbols.key("x two")}},
    )
    assert out == {0: prompts[0], 5: prompts[5]}
    assert reasons == {"eligible": 2, "repeat": 1, "no_internal_run": 1, "protected": 2}


def test_silence_stays_separate_and_quantization_must_not_erase_a_signal():
    def data(sample):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as writer:
            writer.setparams((1, 4, 16_000, 0, "NONE", "not compressed"))
            writer.writeframes(sample.to_bytes(4, "little", signed=True) * 800)
        return buf.getvalue()

    quiet, kind = embedded.convert(data(0))
    assert kind == "silence" and not any(quiet[44:])
    speech, kind = embedded.convert(data(1 << 30))
    assert kind == "speech" and speech[44:] == b"\x00\x40" * 800
    with pytest.raises(ValueError, match="silence status"):
        embedded.convert(data(1))


def test_internal_terms_count_once_without_crediting_substrings_or_scoring_silent_prompts():
    rows = [
        {"id": "1", "reference": "Rust यो PHP र php Redis छ CLI", "condition": "speech"},
        {"id": "2", "reference": "यो API छ", "condition": "silence"},
        {"id": "3", "reference": "यो example छ", "condition": "speech"},
    ]
    results = [
        {"id": "1", "arms": {"stock": "Rust PHP php Redis2", "trial": "redis CLI HTTP HTTP"}},
        {"id": "2", "arms": {"stock": "", "trial": "API"}},
        {"id": "3", "arms": {"stock": "", "trial": "api"}},
    ]
    vocab = set("rust php redis cli api http".split())
    stats = score.measure(rows, results, vocab)
    base, new = (stats["counts"][k] for k in ("stock", "trial"))
    assert stats["types"] == 2 and base["terms"] == 2 and base["missing"] == 1 and base["unsupported"] == 0
    assert base["exact_case"] == 1 and new["exact_case"] == 0 and new["missing_capitals"] == 1
    assert new["gained"] == new["lost"] == new["negative_activations"] == new["nonblank"] == 1
    assert new["unsupported"] == new["new_unsupported"] == 2
    with pytest.raises(ValueError, match="unordered"):
        score.measure(rows, results[::-1], vocab)
    results[1]["arms"].pop("trial")
    with pytest.raises(ValueError, match="invalid"):
        score.measure(rows, results, vocab)
