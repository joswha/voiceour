"""bench/agentbench/beam.py: the prefix search sums alignments as CTC does, and the model is the one its text implies.

The model is checked against a direct reading of interpolated modified Kneser-Ney over dictionaries, which shares
nothing with the sorted arrays of `estimate` but the discount rule.
"""

import json
import math
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "agentbench" / "beam.py"
sys.path.insert(0, str(SCRIPT.parent))
import beam  # noqa: E402
import spelling  # noqa: E402

BOS, EOS, VOCAB = 1, 2, 12


def lattice(*rows, width=None):
    """Frames from rows of {token: probability}, best first, as the dumps hold them."""
    width = width or max(map(len, rows))
    ids, logp = np.zeros((len(rows), width), np.uint16), np.full((len(rows), width), -np.inf, np.float16)
    for t, row in enumerate(rows):
        ranked = sorted(row.items(), key=lambda item: -item[1])
        spare = [token for token in range(1000, 1000 + width) if token not in row]
        ids[t] = [token for token, _ in ranked] + spare[: width - len(ranked)]
        logp[t, : len(ranked)] = [math.log(p) for _, p in ranked]
    return ids, logp


def decode(ids, logp, width, fusion=None, floor=-math.inf):
    return beam.search(beam.frames(ids, logp, floor), width, fusion)


def stream(lines):
    return np.array([token for line in lines for token in (BOS, *line, EOS)], np.uint16)


def model(lines, order, cutoffs):
    return beam.LM(beam.estimate(stream(lines), order, cutoffs, VOCAB, BOS, EOS))


def fused(lm, alpha, beta=0.0, gamma=0.0, opens=None):
    return beam.Fusion(lm, alpha, beta, gamma, opens or [False] * 2000, [False] * 2000)


def corpus(seed, count):
    rng = random.Random(seed)
    weights = [1 / rank for rank in range(1, VOCAB - 2)]
    return [rng.choices(range(3, VOCAB), weights, k=rng.randint(1, 9)) for _ in range(count)]


def kneser_ney(lines, order):
    """p(token | context) of the unpruned model, straight from the definition."""
    counts = [Counter() for _ in range(order + 1)]
    for line in lines:
        padded = (BOS, *line, EOS)
        for n in range(1, order + 1):
            counts[n].update(padded[i:i + n] for i in range(len(padded) - n + 1))
    adjusted = [None, *({} for _ in range(order))]
    adjusted[order] = dict(counts[order])
    for n in range(1, order):
        before = Counter(gram[1:] for gram in counts[n + 1])
        adjusted[n] = {gram: count if gram[0] == BOS else before[gram] for gram, count in counts[n].items()}
    adjusted[1][(BOS,)] = 0
    spectra = [beam.spectrum(np.array(list(adjusted[n].values()))) for n in range(1, order + 1)]
    discount = [None, *map(beam.discounts, spectra)]
    followers = [None, *({} for _ in range(order))]
    for n in range(1, order + 1):
        for gram, count in adjusted[n].items():
            followers[n].setdefault(gram[:-1], []).append(count)

    def p(context, token):
        context = tuple(context)[-(order - 1):]
        while len(context) and context not in followers[len(context) + 1]:
            context = context[1:]
        n = len(context) + 1
        seen = followers[n][context]
        total, held = sum(seen), sum(discount[n][min(c, 3)] for c in seen)
        count = adjusted[n].get((*context, token), 0)
        lower = p(context[1:], token) if context else 1 / VOCAB
        return (count - discount[n][min(count, 3)]) / total + held / total * lower

    return p


@pytest.mark.parametrize("order", [2, 3, 5])
def test_the_unpruned_model_is_interpolated_modified_kneser_ney(order):
    lines = corpus(order, 400)
    lm, p = model(lines, order, [1] * order), kneser_ney(lines, order)
    for line in corpus(100 + order, 60) + lines[:40]:
        state, context = lm.start, [BOS]
        for token in (*line, EOS):
            logp, state = lm.score(state, token)
            assert logp == pytest.approx(math.log(p(context, token)), abs=0.02)
            context.append(token)


def test_a_pruned_model_still_sums_to_one_in_every_context():
    lines = corpus(7, 600)
    whole, lm = model(lines, 4, [1, 1, 1, 1]), model(lines, 4, [1, 1, 2, 3])
    assert lm.meta["ngrams"][2] < whole.meta["ngrams"][2] and lm.meta["ngrams"][3] < whole.meta["ngrams"][3]
    states = {lm.start}
    for line in lines[:80]:
        state = lm.start
        for token in line:
            state = lm.score(state, token)[1]
            states.add(state)
    assert len(states) > 100
    for state in states:
        assert sum(math.exp(lm.score(state, token)[0]) for token in range(VOCAB)) == pytest.approx(1, abs=0.02)


@pytest.mark.parametrize("chunk", [3, 17, 200])
def test_the_model_does_not_depend_on_how_the_text_is_cut_into_chunks(chunk, monkeypatch):
    # 4,000 tokens: at 3 a chunk is shorter than an n-gram and than most contexts, at 200 it holds whole lines.
    text = stream(corpus(11, 700))
    whole = beam.estimate(text, 4, [1, 1, 2, 3], VOCAB, BOS, EOS)
    monkeypatch.setattr(beam, "CHUNK", chunk)
    cut = beam.estimate(text, 4, [1, 1, 2, 3], VOCAB, BOS, EOS)
    assert len(text) > 3000 and all(np.array_equal(whole[name], cut[name]) for name in whole)


def test_an_order_too_long_to_pack_and_a_process_over_its_memory_limit_are_refused(monkeypatch):
    text = stream(corpus(5, 50))
    with pytest.raises(beam.Refused, match="64 bits"):
        beam.estimate(text, 5, [1] * 5, 1 << 14)
    monkeypatch.setattr(beam, "LIMIT", 1)
    with pytest.raises(beam.Refused, match="GB of memory"):
        beam.estimate(text, 3, [1, 1, 1], VOCAB, BOS, EOS)


def test_a_saved_model_reads_back_mapped(tmp_path):
    lines = corpus(3, 300)
    arrays = beam.estimate(stream(lines), 3, [1, 1, 2], VOCAB, BOS, EOS)
    np.savez(tmp_path / "lm.npz", **arrays)
    kept, read = beam.LM(arrays), beam.LM(beam.mapped(tmp_path / "lm.npz"))
    for line in lines[:50]:
        a = b = kept.start
        for token in (*line, EOS):
            (expected, a), (found, b) = kept.score(a, token), read.score(b, token)
            assert (found, b) == (expected, a)


A, B, C = 5, 6, 7


def test_the_search_sums_alignments_where_the_best_path_does_not():
    ids, logp = lattice({0: 0.6, A: 0.4}, {0: 0.6, A: 0.4})
    assert beam.greedy(ids) == []  # blank blank: 0.36
    assert decode(ids, logp, 4) == [A]  # A blank, blank A and A A: 0.64


def test_a_token_repeats_only_across_a_blank():
    sure, pause = {A: 0.9, 0: 0.1}, {0: 0.9, A: 0.1}
    assert decode(*lattice(sure, sure, sure), 4) == [A]
    assert decode(*lattice(sure, sure, pause, sure), 4) == [A, A]
    assert decode(*lattice(sure, pause, pause, sure, sure, pause), 4) == [A, A]


def test_a_token_outside_a_frames_list_is_impossible_there():
    # Neither blank nor A is listed in the second frame, so no alignment can stay on A: the prefix must grow.
    assert decode(*lattice({A: 0.9, 0: 0.1}, {B: 0.6, C: 0.4}), 4) == [A, B]
    # A is unlisted in the middle frame, so its two sure frames cannot be one token.
    assert decode(*lattice({A: 0.9, B: 0.1}, {0: 0.8, B: 0.2}, {A: 0.9, B: 0.1}), 4) == [A, A]


@pytest.mark.parametrize("seed", range(12))
def test_a_beam_of_one_without_a_model_is_the_greedy_path_on_peaked_frames(seed):
    # With more than three quarters of every frame on one token the two provably agree; flatter frames can differ,
    # because the search sums a prefix's alignments and the greedy path is one alignment.
    rng, rows = random.Random(seed), []
    for _ in range(300):
        best, *others = rng.sample(range(5), 4)
        top = rng.uniform(0.76, 0.99)
        cuts = sorted(rng.uniform(0, 1 - top) for _ in range(2))
        rows.append({best: top, **dict(zip(others, (cuts[0], cuts[1] - cuts[0], 1 - top - cuts[1]), strict=True))})
    ids, logp = lattice(*rows)
    path = beam.greedy(ids)
    assert 20 < len(path) < 300 and decode(ids, logp, 1) == path


def test_the_floor_stops_a_weak_token_but_never_a_frames_best():
    ids, logp = lattice({0: 0.55, A: 0.45}, {0: 0.55, A: 0.45})
    assert decode(ids, logp, 4) == [A]
    assert decode(ids, logp, 4, floor=math.log(0.5)) == []
    ids, logp = lattice({A: 0.4, B: 0.35, 0: 0.25}, {0: 0.9, B: 0.1})
    assert decode(ids, logp, 4, floor=math.log(0.5)) == [A]


def test_the_model_flips_a_close_acoustic_choice():
    lm = model([[A, B]] * 8 + [[A, C]] * 2 + [[8, C]] * 6, 3, [1, 1, 1])
    ids, logp = lattice({A: 0.9, 0: 0.1}, {0: 0.9, A: 0.1}, {C: 0.55, B: 0.45})
    assert decode(ids, logp, 4) == [A, C] == beam.greedy(ids)
    assert decode(ids, logp, 4, fused(lm, 1.0)) == [A, B]
    assert decode(ids, logp, 4, fused(lm, 0.05)) == [A, C]


def test_the_model_can_restore_a_token_the_best_path_drops():
    # The acoustics alone end after A, 0.64 against 0.36; the model has never seen a line end there.
    lm = model([[A, B]] * 10, 2, [1, 1])
    ids, logp = lattice({A: 0.9, 0: 0.1}, {0: 0.8, B: 0.2}, {0: 0.8, B: 0.2})
    assert decode(ids, logp, 4) == [A]
    assert decode(ids, logp, 4, fused(lm, 1.0)) == [A, B]


def test_the_bonuses_pay_for_every_word_and_for_every_token():
    opens = [False] * 2000
    opens[B] = opens[C] = True
    ids, logp = lattice({A: 0.6, B: 0.4}, {0: 0.6, C: 0.4})
    assert decode(ids, logp, 4) == [A]  # 0.36; A C and B hold 0.24 each, B C 0.16
    assert decode(ids, logp, 4, fused(None, 0.0, 1.0, opens=opens)) == [B, C]
    opens[B] = False
    assert decode(ids, logp, 4, fused(None, 0.0, 1.0, opens=opens)) == [A, C]
    assert decode(ids, logp, 4, fused(None, 0.0, 0.0, 1.0, opens)) == [A, C]


def test_a_special_token_is_outside_the_model():
    lm = model([[A, B]] * 10, 2, [1, 1])
    mute = [False] * 2000
    mute[9] = True
    ids, logp = lattice({A: 0.9, 0: 0.1}, {9: 0.6, 0: 0.4}, {B: 0.9, 0: 0.1})
    assert decode(ids, logp, 4, beam.Fusion(lm, 8.0, 0.0, 0.0, [False] * 2000, mute)) == [A, 9, B]
    assert decode(ids, logp, 4, fused(lm, 8.0)) == [A, B]


def test_written_text_keeps_only_prose_in_the_recognizers_characters():
    said = ("Alabama (Creole: Alabama) is known as the “Heart of Dixie”; its capital — Montgomery — was founded in "
            "1819: the state’s oldest city is Mobile [1].")
    assert beam.written(said) == ("Alabama is known as the Heart of Dixie, its capital, Montgomery, was founded in "
                                  "1819, the state's oldest city is Mobile.")
    assert beam.written("Publication history") is None
    assert beam.written(said.replace("1819", "x = 1819")) is None
    assert beam.written(said.replace("Mobile", "Мобил")) is None


def test_the_guard_finds_shared_text_but_not_a_shared_spelling():
    script = ("Please send a recap to T A R A dot V O S S at H T T P S colon slash slash one two three dot example dot "
              "org so she has something in writing if the chat disconnects.")
    runs = beam.guards([script, "Kotero could also be seen on E!", "Still waters run deep.", "Yeah, okay."])
    assert beam.leaks("We wrote it so she has something in writing if the chat disconnects again.", runs)
    assert beam.leaks("As the proverb has it, still waters run deep, and so did he.", runs)
    assert not beam.leaks("Yeah, okay, the waters there run still and deep.", runs)
    assert beam.leaks("He said Kotero could also be seen on E in spring.", runs)
    assert not beam.leaks("Kotero could also be heard on the radio every week in spring.", runs)
    assert not beam.leaks("Open H T T P S colon slash slash one two three dot example dot org and read it.", runs)


def test_a_mix_other_than_base_never_takes_the_base_models_files():
    assert beam.files("base") == (beam.ROOT / "tokens.npz", "NOTICE")
    assert beam.files("wide") == (beam.ROOT / "tokens-wide.npz", "NOTICE-wide")


def test_spelling_scores_whole_words_only_and_allows_unknowns():
    vocab = {piece: i for i, piece in enumerate(("<unk>", "▁work", "bench", "benk", "▁now", ".", "<lang>"))}
    scorer = beam.Fusion(None, 0, 0, 0, [False] * len(vocab), [True] + [False] * 5 + [True])
    prior = spelling.Spelling(scorer, vocab, {"work", "bench", "now"})
    # The first piece, then a muted tag, then the end of one word. The wrong ending wins acoustically.
    frames = [{1: 1}, {6: 1}, {2: 0.3, 3: 0.7}]
    assert decode(*lattice(*frames), 4, scorer) == [1, 6, 3]
    for ending in ([], [4], [5]):
        suffix = [{token: 1} for token in ending]
        assert decode(*lattice(*frames, *suffix), 4, prior) == [1, 6, 2, *ending]
    # With stronger acoustic evidence a new spelling must still win, even with multiple boundaries.
    assert decode(*lattice({1: 1}, {2: 0.02, 3: 0.98}, {5: 1}, {4: 1}), 4, prior) == [1, 3, 5, 4]


def test_local_word_inventory_keeps_both_the_name_and_its_parts():
    assert set(spelling.components("GPUFrameGraph-v2")) == {"gpuframegraph", "gpu", "frame", "graph"}


def test_decode_writes_each_rows_text_and_refuses_a_missing_lattice(tmp_path, monkeypatch):
    vocab = {"<unk>": 0, "<|nospeech|>": 1, "▁git": 2, "hub": 3, "▁push": 4}
    tokenizer = {"added_tokens": [{"id": 0, "special": True}, {"id": 1, "special": True}], "model": {"vocab": vocab}}
    (tmp_path / "tokenizer.json").write_text(json.dumps(tokenizer))
    monkeypatch.setattr(beam, "TOKENIZER", tmp_path / "tokenizer.json")
    sure = [{token: 0.9, 0: 0.1} for token in (2, 3)]
    frames = {"a": [*sure, {0: 0.9, 4: 0.1}, {4: 0.9, 0: 0.1}], "b": [{0: 0.6, 4: 0.4}, {0: 0.6, 4: 0.4}]}
    for name, rows in frames.items():
        ids, logp = lattice(*rows)
        np.savez_compressed(tmp_path / f"{name}.npz", ids=ids, logp=logp)
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text("".join(json.dumps({"id": name}) + "\n" for name in frames))
    common = ["decode", "--lattice", str(tmp_path), "--manifest", str(manifest), "--jobs", "1"]
    assert beam.main([*common, "--output", str(tmp_path / "beam.jsonl")]) == 0
    assert beam.main([*common, "--beam", "0", "--output", str(tmp_path / "greedy.jsonl")]) == 0
    texts = {name: [json.loads(line) for line in (tmp_path / f"{name}.jsonl").read_text().splitlines()]
             for name in ("beam", "greedy")}
    assert texts["beam"] == [{"id": "a", "text": "github push"}, {"id": "b", "text": "push"}]
    assert texts["greedy"] == [{"id": "a", "text": "github push"}, {"id": "b", "text": ""}]
    manifest.write_text(manifest.read_text() + json.dumps({"id": "c"}) + "\n")
    assert beam.main([*common, "--output", str(tmp_path / "more.jsonl")]) == 2
    assert not (tmp_path / "more.jsonl").exists()


def test_rows_split_by_the_first_byte_of_their_ids_digest():
    # `printf %s ID | shasum -a 256` opens with 7a, 56 and d1: even is the tuning half, odd the held half.
    assert [beam.half(name) for name in ("contact_routing_002", "ls-clean-000100", "ami-000001")] == [0, 0, 1]


def test_tune_reports_each_half_under_the_other_halfs_choice(tmp_path, monkeypatch):
    names = ["<unk>", "<|nospeech|>", "<pad>", "<|endoftext|>", "<|startoftranscript|>", "▁the", "▁cat", "▁cap", "▁sat"]
    tokenizer = {"added_tokens": [{"id": i, "special": True} for i in range(5)],
                 "model": {"vocab": {name: i for i, name in enumerate(names)}}}
    (tmp_path / "tokenizer.json").write_text(json.dumps(tokenizer))
    monkeypatch.setattr(beam, "TOKENIZER", tmp_path / "tokenizer.json")
    said = np.array([token for _ in range(20) for token in (beam.BOS, 5, 6, 8, beam.EOS)], np.uint16)
    np.savez(tmp_path / "lm.npz", **beam.estimate(said, 3, [1, 1, 1], len(names)))
    # Every recording says "the cat sat". The held half's acoustics lean to "cap", which the model corrects; the
    # tuning half's are right as they are, and there a heavier model would only do harm.
    rows = [{"id": f"row-{n}", "split": "corpus", "reference": "the cat sat", "audio_s": 1.0} for n in range(12)]
    sides = [beam.half(row["id"]) for row in rows]
    assert 0 < sum(sides) < len(rows)
    for row, side in zip(rows, sides, strict=True):
        second = {7: 0.55, 6: 0.45} if side else {6: 0.9, 7: 0.1}
        ids, logp = lattice({5: 0.9, 0: 0.1}, {0: 0.9, 5: 0.1}, second, {0: 0.9, 6: 0.1}, {8: 0.9, 0: 0.1})
        np.savez_compressed(tmp_path / f"{row['id']}.npz", ids=ids, logp=logp)
    (tmp_path / "rows.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    command = ["tune", "--lattice", str(tmp_path), "--manifest", str(tmp_path / "rows.jsonl"), "--jobs", "1",
               "--instrument", "general", "--lm", str(tmp_path / "lm.npz"), "--output", str(tmp_path / "report.json"),
               "--alphas", "0.01", "1", "--betas", "0", "--gammas", "0", "--beams", "4"]
    assert beam.main(command) == 0
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["rows"] == [sides.count(0), sides.count(1)]
    held, swapped = report["held"], report["swapped"]
    assert held["greedy"]["wer"] == held["beam"]["wer"] == 33.33 and swapped["greedy"]["wer"] == 0
    # The tuning half is indifferent, so it takes the lightest model, which leaves the held half's error standing;
    # the held half's own choice repairs it, and is reported on the tuning half.
    assert held["setting"]["alpha"] == 0.01 and held["fused"]["wer"] == 33.33
    assert swapped["setting"]["alpha"] == 1 and swapped["fused"]["wer"] == 0
    assert [[side["wer"] for side in run["halves"]] for run in report["grid"]] == [[0, 33.33], [0, 0]]
    assert report["whole"]["greedy"]["wer"] == report["whole"]["fused"]["wer"] > 0
    assert beam.main(command) == 2  # the report exists
