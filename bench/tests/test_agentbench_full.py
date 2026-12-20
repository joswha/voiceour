"""`full.py`'s plans run anywhere; its model and GGUF tests need train.py's $ENV plus pytest, and skip without it."""
import argparse
import copy
import json
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import full  # noqa: E402
from train import HEAD_BIAS, HEAD_WEIGHT, Refused, ctc_nll  # noqa: E402

K_PROJ, V_PROJ = (f"encoder.layers.0.self_attn.{name}_proj.weight" for name in "kv")
FF_WEIGHT, FF_BIAS = (f"encoder.layers.0.feed_forward2.linear1.{name}" for name in ("weight", "bias"))
LAYOUT = {"frontend.window": "F32", "enc.blocks.0.ff2.linear1.weight": "Q8_0", "enc.blocks.0.ff2.linear1.bias": "F32",
          "enc.blocks.0.attn.kv.weight": "Q8_0"}
SETTINGS = {"cached_block": 2, "blank": 0, "epochs": 3, "batch": 2, "replay_batch": 1, "bucket": True, "lr": 0.01,
            "warmup": 0.1, "weight_decay": 0.0, "max_grad_norm": 1.0, "kl_weight": 0.2, "replay_temperature": 1.0,
            "seed": 3}
TOKENIZER = {"added_tokens": [{"id": 0, "special": True}, {"id": 1, "special": True}],
             "model": {"vocab": {"<unk>": 0, "<|nospeech|>": 1, "▁git": 2, "hub": 3, "<0xC3>": 4, "<0xA9>": 5, "▁": 6,
                                 ".": 7}}}
VOCAB = {"<unk>": 0, "<|nospeech|>": 1, "a": 2, "b": 3, "▁que": 4, "A": 5, "B": 6, "▁Q": 7}
PAIRS = [(20, 3), (21, 5)]  # the toy model's tokens 20 and 21 start from 3 and 5


def test_block_ranges_end_at_the_last_block():
    assert full.block_range("0-15") == 0 and full.block_range("15-15") == 15
    for text in ("8-14", "16-15", "-15", "15", "a-15"):
        with pytest.raises(argparse.ArgumentTypeError):
            full.block_range(text)


def test_only_the_chosen_blocks_and_projections_train():
    assert full.trains("encoder.layers.14.norm_out.bias", 14, False, False)
    assert not full.trains("encoder.layers.13.conv.norm.weight", 14, True, True)
    assert not full.trains("encoder.input_linear.weight", 0, True, True)
    for name, head, bypass in (("encoder.out.weight", True, False), ("encoder.out_mid.bias", False, True)):
        assert full.trains(name, 15, head, bypass) and not full.trains(name, 15, not head, not bypass)


def test_training_the_projection_or_bypass_caches_no_later_than_the_self_conditioning():
    assert full.cached_block(12, False, False, 8) == 12
    assert full.cached_block(12, True, False, 8) == full.cached_block(12, False, True, 8) == 8
    assert full.cached_block(5, True, True, 8) == 5


def test_unbucketed_epochs_reshuffle_technical_clips_and_keep_walking_through_replay():
    first, second = (full.epoch_plan(epoch, [9] * 19, [9] * 5, 8, 2, 7, False) for epoch in (0, 1))
    assert [len(technical) for technical, _ in first] == [8, 8, 3]
    for plan in (first, second):
        assert sorted(i for technical, _ in plan for i in technical) == list(range(19))
    assert [technical for technical, _ in first] != [technical for technical, _ in second]
    assert [replay for _, replay in first + second] == [[0, 1], [2, 3], [4, 0], [1, 2], [3, 4], [0, 1]]
    assert first == full.epoch_plan(0, [9] * 19, [9] * 5, 8, 2, 7, False)
    assert first != full.epoch_plan(0, [9] * 19, [9] * 5, 8, 2, 8, False)


def test_bucketed_epochs_batch_clips_of_like_length_and_only_reorder_the_batches():
    technical, replay = [50, 10, 40, 20, 30, 60, 70, 80], [5, 9, 1, 7, 3, 2, 8]
    plans = [full.epoch_plan(epoch, technical, replay, 2, 2, 7, True) for epoch in range(3)]
    for plan in plans:
        assert sorted(clips for clips, _ in plan) == [[0, 5], [1, 3], [4, 2], [6, 7]]
        assert sorted(clips for _, clips in plan) == [[1], [2, 5], [3, 6], [4, 0]]  # every replay batch once a round
    assert len({str(plan) for plan in plans}) == 3
    assert plans[0] == full.epoch_plan(0, technical, replay, 2, 2, 7, True)
    assert plans[0] != full.epoch_plan(0, technical, replay, 2, 2, 8, True)


def test_a_frame_budget_sends_long_clips_in_smaller_batches():
    frames = [10, 100, 40, 10, 10, 40, 10]
    assert full.by_length(frames, 4, True, 80) == [[0, 3, 4, 6], [2, 5], [1]]  # 3 x 40 and 2 x 100 would pass 80
    assert full.by_length(frames, 4, True) == [[0, 3, 4, 6], [2, 5, 1]] == full.by_length(frames, 4, True, 400)
    assert full.by_length(frames, 4, False, 80) == [[0, 1, 2, 3], [4, 5, 6]] and full.by_length([], 4, True, 80) == []
    plans = [full.epoch_plan(epoch, frames, [9, 50, 9], 4, 2, 7, True, 80) for epoch in range(2)]
    for plan in plans:  # an epoch is as many steps as the budget cuts technical batches
        assert sorted(clips for clips, _ in plan) == [[0, 3, 4, 6], [1], [2, 5]]
    assert sorted(clips for plan in plans for _, clips in plan) == [[0, 2]] * 3 + [[1]] * 3


def test_greedy_paths_merge_repeats_before_dropping_blanks():
    assert full.collapse([0, 5, 5, 0, 5, 7, 7, 0, 0], 0) == [5, 5, 7]


def test_tokens_become_text_as_the_sidecar_writes_it():
    text = full.detokenizer(TOKENIZER)
    assert text([2, 3, 6, 6, 2]) == "github git" and text([2, 4, 5]) == "gité" and text([0, 7]) == "."
    assert text([1, 7]) == "" and text([1, 2]) == "git"


def test_a_clips_frame_counts_follow_its_length_and_the_subsampling_blocks_behind_it():
    extractor = SimpleNamespace(hop_length=160, frame_stacking=2)
    counts = [full.clip_frames(70080, extractor, [0, 1], first) for first in (0, 1, 2, 8)]
    assert counts == [(219, 54), (109, 54), (54, 54), (54, 54)]
    assert full.clip_frames(70239, extractor, [0, 1], 0) == (219, 54) != full.clip_frames(70240, extractor, [0, 1], 0)


def test_rechecked_clips_span_the_lengths():
    assert full.spread([50, 10, 40, 20, 30, 60, 70, 80, 90], 4) == [1, 2, 5, 8]
    assert full.spread([7, 3], 8) == [0, 1] and full.spread([], 8) == []


def test_the_metal_allocator_is_bounded_below_the_machine_unless_the_caller_bounds_it():
    environ = {}
    full.bound_metal(environ)
    soft, hard = (float(environ[f"PYTORCH_MPS_{name}_WATERMARK_RATIO"]) for name in ("LOW", "HIGH"))
    assert 0 < soft < hard < 1
    for name in ("LOW", "HIGH"):
        chosen = {f"PYTORCH_MPS_{name}_WATERMARK_RATIO": "1.2"}
        full.bound_metal(chosen)
        assert chosen == {f"PYTORCH_MPS_{name}_WATERMARK_RATIO": "1.2"}


def test_a_head_rows_map_pairs_each_target_with_its_source_by_id():
    assert full.head_rows('{"▁Q": "▁que", "A": "a", "B": "a"}', VOCAB, {0, 1}) == [(5, 2), (6, 2), (7, 4)]


@pytest.mark.parametrize("text,message", [
    ('{"A": "c"}', "no token 'c'"),
    ('{"C": "a"}', "no token 'C'"),
    ('{"A": "<|nospeech|>"}', "special"),
    ('{"<unk>": "a"}', "special"),
    ('{"A": "a", "A": "b"}', "twice"),
    ('{"A": "a", "B": "A"}', "both a target and a source"),
    ('{"A": "A"}', "both a target and a source"),
    ('[["A", "a"]]', "JSON object"),
    ('{"A": 2}', "JSON object"),
    ("{}", "JSON object"),
    ('{"A": ', "not JSON"),
])
def test_a_head_rows_map_refuses_tokens_it_cannot_copy(text, message):
    with pytest.raises(Refused, match=message):
        full.head_rows(text, VOCAB, {0, 1})


@pytest.mark.parametrize("steps", [1, 2, 9, 128])
def test_learning_rate_warms_up_to_the_peak_and_never_reaches_zero(steps):
    rates = [full.learning_rate(step, steps, 3e-5, 0.1) for step in range(steps)]
    warmup = max(1, round(0.1 * steps))
    assert rates[warmup - 1] == max(rates) == 3e-5 and min(rates) > 0
    assert rates[:warmup] == sorted(rates[:warmup]) and rates[warmup:] == sorted(rates[warmup:], reverse=True)


@pytest.fixture
def torch():
    return pytest.importorskip("torch")


@pytest.fixture
def model(torch):
    """A random four-block Granite encoder: blocks 0 and 1 subsample, attention spans four frames, 24 tokens."""
    transformers = pytest.importorskip("transformers")
    torch.manual_seed(0)
    encoder = {"vocab_size": 24, "hidden_size": 32, "intermediate_size": 64, "num_hidden_layers": 4,
               "num_attention_heads": 2, "head_dim": 16, "num_mel_bins": 4, "context_size": 4,
               "max_position_embeddings": 8, "initializer_range": 0.5}
    config = transformers.GraniteSpeech5CTCConfig(vocab_size=24, encoder_config=encoder)
    return transformers.GraniteSpeech5ForCTC(config).eval().requires_grad_(False)


def clips(torch, frames):
    generator = torch.Generator().manual_seed(1)
    return [torch.randn(1, n, 16, generator=generator) for n in frames]


def with_garbage(torch, batch, mask):
    garbage = 1000 * torch.randn(batch.shape, generator=torch.Generator().manual_seed(2))
    return torch.where(mask[..., None], batch, garbage)


@pytest.mark.parametrize("first", [0, 1, 2, 3])
def test_a_padded_batch_gives_every_clip_the_frames_it_gets_alone(torch, model, first):
    encoder = model.encoder
    features = clips(torch, (37, 9, 22))
    states = [full.block_input(encoder, clip, first) for clip in features]
    alone = [full.blocks(encoder, state, full.real(state), first, 4)[0] for state in states]
    for clip, hidden in zip(features, alone, strict=True):  # the cached prefix and the rest are the whole forward
        assert torch.allclose(encoder.out(hidden), model(input_features=clip).logits, atol=1e-4)
    batch, mask = full.collate(states, "cpu")
    for padded in (batch, with_garbage(torch, batch, mask)):
        hidden, frames = full.blocks(encoder, padded, mask, first, 4)
        assert frames.sum(1).tolist() == [9, 2, 5]
        for row, clip in zip(hidden, alone, strict=True):
            assert torch.allclose(row[: clip.shape[1]], clip[0], atol=1e-4)


@pytest.mark.parametrize("half", [False, True])
def test_a_padded_batch_decodes_every_clip_as_it_decodes_alone(torch, model, half):
    features = clips(torch, (37, 9, 22))
    whole = [full.collapse(model(input_features=clip).logits[0].argmax(-1).tolist(), 0) for clip in features]
    encoder = model.half().encoder if half else model.encoder
    states = [encoder.input_linear(clip.to(encoder.out.weight.dtype)) for clip in features]
    alone = [full.greedy_paths(encoder, [state], 0, "cpu")[0] for state in states]
    assert full.greedy_paths(encoder, states, 0, "cpu") == alone and all(alone)
    assert full.greedy_paths(encoder, features, 0, "cpu", True) == alone
    assert half or alone == whole


def test_a_lattice_holds_the_most_probable_tokens_of_each_frame_of_a_clip(torch, model):
    features = clips(torch, (37, 9))
    for scores, alone in zip(full.frame_scores(model.encoder, features, "cpu", True),
                             (model(input_features=clip).logits[0] for clip in features), strict=True):
        assert scores.shape == alone.shape  # a padded batch gives a clip its own frames, and no more
        ids, logp = full.lattice(scores, 3)
        assert ids.dtype == np.uint16 and logp.dtype == np.float16 and ids.shape == logp.shape == (len(alone), 3)
        best = alone.log_softmax(-1).topk(3)
        assert ids.tolist() == best.indices.tolist() and np.allclose(logp, best.values.numpy(), atol=5e-3)  # float16
        assert full.collapse(ids[:, 0].tolist(), 0) == full.collapse(alone.argmax(-1).tolist(), 0)


@pytest.mark.parametrize("first", [0, 1, 2, 3])
def test_a_clip_padded_to_a_stride_keeps_the_frames_it_has_alone(torch, model, first):
    encoder = model.encoder
    for clip in clips(torch, (37, 9, 22, 16)):
        alone = full.block_input(encoder, clip, first)
        padded = full.block_input(encoder, clip, first, 16)
        assert padded.shape == alone.shape and torch.allclose(padded, alone, atol=1e-4)
        hidden = full.clip_hidden(encoder, alone, first, "cpu")
        again = full.clip_hidden(encoder, alone, first, "cpu", 8)
        assert again.shape == hidden.shape and torch.allclose(again, hidden, atol=1e-4)


def test_a_batch_grows_to_a_multiple_of_the_stride_behind_its_mask(torch, model):
    states = [torch.ones(1, n, 3) for n in (5, 2)]
    batch, mask = full.collate(states, "cpu", 4)
    assert batch.shape == (2, 8, 3) and mask.sum(1).tolist() == [5, 2] and batch[~mask].abs().sum() == 0
    assert full.collate(states, "cpu")[0].shape == (2, 5, 3) and full.collate(states, "cpu", 4, 9)[0].shape[1] == 9
    assert full.stride(model.encoder, 0, "cpu") == full.stride(model.encoder, 2, "cuda") == 1
    assert full.stride(model.encoder, 0, "mps") == 4 * full.stride(model.encoder, 2, "mps") == 4 * full.FRAME_STEP


def test_a_device_this_machine_lacks_refuses_and_only_cuda_adds_to_the_record(torch):
    assert full.accelerator("cpu") == full.accelerator("mps") == {}
    if torch.cuda.is_available():
        assert set(full.accelerator("cuda")) == {"cuda", "gpu"}
    else:
        with pytest.raises(Refused, match="no CUDA device"):
            full.device_for("cuda", 1)


def test_a_teacher_must_be_whole_and_never_held_out():
    clean = {"audio_path": "audio/clean.wav", "audio_bytes": 64044, "audio_sha256": "a" * 64}
    rows = [{"id": "plain"}, {"id": "copy", "teacher": clean}]
    held = [json.dumps({"id": "h", "split": "test", "audio_sha256": "b" * 64}), ""]
    assert full.teachers(rows, held) == 1 and full.teachers(rows[:1], held) == 0
    for broken in ("audio/clean.wav", {**clean, "audio_bytes": "64044"}, {**clean, "audio_sha256": "A" * 64},
                   {key: clean[key] for key in ("audio_bytes", "audio_sha256")}, {**clean, "audio_bytes": True}):
        with pytest.raises(Refused, match="a teacher needs"):
            full.teachers([{"id": "copy", "teacher": broken}], held)
    with pytest.raises(Refused, match="its teacher's audio is held out"):
        full.teachers(rows, [json.dumps({"id": "h", "split": "test", "audio_sha256": "a" * 64})])


def test_a_disk_entry_is_reused_only_for_its_key_its_frames_and_its_bytes(torch, model, tmp_path):
    encoder, feature = model.encoder, clips(torch, (37,))[0]
    path = tmp_path / "clip.safetensors"
    slot = (path, "key", (9, 9))

    def tensors(slot, with_hidden=True, kind=torch.float16):
        computed = []

        def features():
            computed.append(1)
            return feature

        found, hit = full.clip_tensors(encoder, features, 2, kind, with_hidden, "cpu", slot)
        return found, hit, bool(computed)

    made, hit, computed = tensors(slot, with_hidden=False)
    assert not hit and computed and made["state"].dtype == torch.float16 and set(made) == {"state"}
    again, hit, computed = tensors(slot, with_hidden=False)
    assert hit and not computed and torch.equal(again["state"], made["state"])

    both, hit, computed = tensors(slot)  # a replay clip: only the hidden state is new
    assert not hit and not computed and torch.equal(both["state"], made["state"])
    assert torch.equal(both["hidden"], full.clip_hidden(encoder, made["state"], 2, "cpu"))
    assert tensors(slot)[1:] == (True, False) and tensors(slot, with_hidden=False)[1:] == (True, False)

    whole = path.read_bytes()
    stale = [((path, "other key", (9, 9)), torch.float16, whole), ((path, "key", (8, 9)), torch.float16, whole),
             ((path, "key", (9, 8)), torch.float16, whole), (slot, torch.float32, whole),
             (slot, torch.float16, whole[:-9]), (slot, torch.float16, whole[:-1] + bytes([whole[-1] ^ 1]))]
    for wanted, held_as, damaged in stale:
        path.write_bytes(damaged)
        assert tensors(wanted, kind=held_as)[1:] == (False, True)
    assert not list(tmp_path.glob("*.part"))


def test_a_half_precision_cache_widens_on_use(torch, model):
    states = [full.block_input(model.encoder, clip, 2).half() for clip in clips(torch, (37, 22))]
    batch, _ = full.collate(states, "cpu")
    assert batch.dtype == torch.float32 and torch.equal(batch[1, :5], states[1][0].float()) and not batch[1, 5:].any()
    widened = [state.float() for state in states]
    assert torch.equal(full.posteriors(model.encoder, states, 2, "cpu")[0],
                       full.posteriors(model.encoder, widened, 2, "cpu")[0])
    assert torch.equal(full.clip_hidden(model.encoder, states[0], 2, "cpu"),
                       full.clip_hidden(model.encoder, widened[0], 2, "cpu"))


def test_losses_and_gradients_ignore_padded_frames(torch, model):
    encoder = model.encoder.requires_grad_(True)
    states = [full.block_input(encoder, clip, 2).detach() for clip in clips(torch, (40, 13, 21, 30))]
    technical = [(ids, state, {}) for ids, state in zip([[3, 3, 7, 3], [5]], states[:2], strict=True)]
    replay = [(state, full.clip_hidden(encoder, state, 2, "cpu").detach() + 0.3, {}) for state in states[2:]]
    base = full.base_posteriors(encoder.out, [hidden for _, hidden, _ in replay], "cpu")

    def gradients():
        return torch.cat([value.grad.flatten() for value in encoder.layers[2:].parameters()])

    nll = [ctc_nll(encoder.out(full.clip_hidden(encoder, state, 2, "cpu")), ids, 0) for ids, state, _ in technical]
    kl = [torch.nn.functional.kl_div(encoder.out(full.clip_hidden(encoder, state, 2, "cpu")).log_softmax(-1),
                                     target[None, : state.shape[1]], reduction="sum", log_target=True)
          for (state, _, _), target in zip(replay, base, strict=True)]
    (sum(nll) + sum(kl)).backward()
    alone = gradients()
    assert alone.abs().max() > 1e-2

    def padded(states, garbage):
        batch, mask = full.collate(states, "cpu")
        hidden, mask = full.blocks(encoder, with_garbage(torch, batch, mask) if garbage else batch, mask, 2, 4)
        return encoder.out(hidden).log_softmax(-1), mask

    for garbage in (False, True):
        encoder.zero_grad()
        log_probs, mask = padded(states[:2], garbage)
        batch_nll = full.ctc_sums(log_probs, mask.sum(1), [ids for ids, _, _ in technical], 0)
        log_probs, mask = padded(states[2:], garbage)
        batch_kl = full.kl_sums(log_probs, mask, base)
        (batch_nll.sum() + batch_kl.sum()).backward()
        assert torch.allclose(batch_nll, torch.stack(nll), atol=1e-4)
        assert torch.allclose(batch_kl, torch.stack(kl), atol=1e-4)
        assert torch.allclose(gradients(), alone, atol=1e-4)

    encoder.zero_grad()  # the trainer's two passes a step add up to the same gradient
    assert full.descend(full.technical_nll(encoder, technical, 2, 0, "cpu"), 1.0) == pytest.approx(sum(nll).item())
    assert full.descend(full.replay_kl(encoder, encoder.out, replay, 2, "cpu"), 1.0) == pytest.approx(sum(kl).item())
    assert torch.allclose(gradients(), alone, atol=1e-4)


def test_word_risk_compares_summed_ctc_mass_not_best_paths_or_padding(torch):
    # First clip: the rival is blank. The reference label is one of three paths over two real frames.
    # Second clip: the rival is a different spelling of the same words and must exert no pressure.
    logits = torch.tensor([[[2., 1.], [2., 1.], [0., 8.]], [[0., 4.], [4., 0.], [0., 4.]]],
                          dtype=torch.float64, requires_grad=True)
    logp, lengths, targets = logits.log_softmax(-1), torch.tensor([2, 3]), [[1], [1]]
    nll = full.ctc_sums(logp, lengths, targets, 0)
    risk = full.paired_risk(logp, lengths, targets, 0, nll, lambda a, b: 0 if b else 2)
    empty = logp[0, :2, 0].sum().exp()
    expected = 2 * empty.sqrt() / (empty.sqrt() + (1 - empty).sqrt())
    assert risk.item() == pytest.approx(expected.item())
    first = torch.autograd.grad(risk, logits, retain_graph=True)[0]
    assert torch.allclose(first, torch.autograd.grad(expected, logits)[0], atol=1e-10)
    assert first[0, 0, 1] < 0 and not first[0, 2].any() and not first[1].any()


def test_word_risk_a_repeated_token_needs_an_intervening_blank(torch):
    scores = torch.tensor([[[0., 4.], [4., 0.], [0., 4.]]], requires_grad=True)
    logp, lengths, targets = scores.log_softmax(-1), torch.tensor([3]), [[1]]
    nll = full.ctc_sums(logp, lengths, targets, 0)
    risk = full.paired_risk(logp, lengths, targets, 0, nll, lambda a, b: int(b == [1, 1]))
    risk.backward()
    assert risk.item() > 0.5 and scores.grad[0, 1, 0] > 0
    assert full.paired_risk(logp, lengths, targets, 0, nll, lambda a, b: 0).item() == 0


def test_a_devices_gradient_is_held_to_the_cpus_by_the_trainers_own_step(torch, model, monkeypatch):
    encoder = model.encoder
    states = [full.block_input(encoder, clip, 2).detach() for clip in clips(torch, (40, 13, 21, 30))]
    technical = [(ids, state, {}) for ids, state in zip([[3, 3, 7, 3], [5]], states[:2], strict=True)]
    replay = [(state, full.clip_hidden(encoder, state, 2, "cpu").detach() + 0.3, {}) for state in states[2:]]
    parameters = {f"encoder.{name}": value for name, value in encoder.named_parameters()
                  if full.trains(f"encoder.{name}", 2, False, False)}
    settings = SETTINGS | {"batch": 1}  # two technical clips: two steps
    found = full.gradient_agreement(encoder, encoder.out, parameters, technical, replay, settings, torch.device("cpu"))
    assert found["steps"] == 2 and found["least_cosine"] == pytest.approx(1.0)
    assert found["device_norms"] == pytest.approx(found["cpu_norms"]) and min(found["cpu_norms"]) > 1e-3
    # left frozen and without a gradient, as it was loaded: no step was taken
    assert not any(value.requires_grad or value.grad is not None for value in encoder.parameters())
    once = full.gradient_agreement(encoder, encoder.out, parameters, technical, replay, settings, "cpu", 1)
    assert once["steps"] == 1
    nll, kl = full.technical_nll, full.replay_kl

    def spoken(module, clips, first, blank, place):
        return nll(module, clips, first, blank, "cpu")

    def replayed(module, head, clips, first, place, temperature=1.0):  # a device whose backward adds its own
        found = kl(module, head, clips, first, "cpu", temperature)
        return found + sum(value.sum() for value in module.layers[3].parameters()) if place == "other" else found

    monkeypatch.setattr(full, "technical_nll", spoken)
    monkeypatch.setattr(full, "replay_kl", replayed)
    found = full.gradient_agreement(encoder, encoder.out, parameters, technical, replay, settings, "other")
    assert found["least_cosine"] < full.GRADIENT_TOLERANCE and found["device_norms"][0] > found["cpu_norms"][0]
    assert found["furthest"].startswith("encoder.layers.3.") and found["furthest_cosine"] < 0.9


def test_a_replay_temperature_below_one_sharpens_the_base_posterior(torch, model):
    encoder = model.encoder
    hidden = [full.clip_hidden(encoder, full.block_input(encoder, clip, 2), 2, "cpu").detach()
              for clip in clips(torch, (30,))]
    plain, sharp = (full.base_posteriors(encoder.out, hidden, "cpu", t) for t in (1.0, 0.5))
    assert torch.equal(plain, full.base_posteriors(encoder.out, hidden, "cpu"))
    assert torch.equal(sharp.argmax(-1), plain.argmax(-1))
    assert (sharp.max(-1).values > plain.max(-1).values).all()
    assert torch.allclose(sharp.exp().sum(-1), torch.ones(sharp.shape[:2]), atol=1e-5)


def cached(torch, model, first=2):
    """Three technical and two replay clips of the toy model, cached at block `first`; two targets hold a token of
    PAIRS."""
    targets, features = [[3, 20, 7, 3], [21], [9, 2]], clips(torch, (40, 13, 21, 30, 17))
    states = [full.block_input(model.encoder, clip, first) for clip in features]
    technical = [(ids, state, {}) for ids, state in zip(targets, states[:3], strict=True)]
    replay = [(state, full.blocks(model.encoder, state, full.real(state), first, 4)[0], {}) for state in states[3:]]
    return technical, replay


def train(model, clips, state_path, pairs=(), settings=SETTINGS):
    """`full.fit` on a copy of the toy encoder: the blocks from the cached one on and, of the projection, the targets
    of `pairs`."""
    encoder = copy.deepcopy(model.encoder)
    full.twin(encoder, pairs, -6.0)
    parameters = {name: value.requires_grad_(True) for name, value in encoder.named_parameters()
                  if full.trains(f"encoder.{name}", settings["cached_block"], bool(pairs), False)}
    for name in ("out.weight", "out.bias") if pairs else ():
        full.only_rows(parameters[name], [target for target, _ in pairs])
    return full.fit(encoder, model.encoder.out, parameters, *clips, settings, state_path, "cpu"), encoder


@pytest.mark.parametrize("pairs", [(), PAIRS])
def test_a_resumed_run_ends_where_an_uninterrupted_one_does(torch, model, tmp_path, monkeypatch, pairs):
    clips = cached(torch, model)
    epochs, straight = train(model, clips, tmp_path / "straight.pt", pairs)
    assert epochs[-1]["ctc_per_token"] < epochs[0]["ctc_per_token"]

    plan = full.epoch_plan
    monkeypatch.setattr(full, "epoch_plan", lambda epoch, *rest: plan(epoch, *rest) if epoch < 2 else 1 / 0)
    with pytest.raises(ZeroDivisionError):
        train(model, clips, tmp_path / "killed.pt", pairs)
    monkeypatch.undo()
    with pytest.raises(Refused, match="other settings"):
        train(model, clips, tmp_path / "killed.pt", pairs, {**SETTINGS, "lr": 0.02})
    resumed_epochs, resumed = train(model, clips, tmp_path / "killed.pt", pairs)
    assert [epoch["ctc_per_token"] for epoch in resumed_epochs] == [epoch["ctc_per_token"] for epoch in epochs]
    for value, expected in zip(resumed.parameters(), straight.parameters(), strict=True):
        assert torch.equal(value, expected)
    assert not torch.equal(straight.layers[3].norm_out.weight, model.encoder.layers[3].norm_out.weight)
    assert torch.equal(straight.layers[1].norm_out.weight, model.encoder.layers[1].norm_out.weight)


def test_a_step_that_is_not_finite_names_its_term_and_its_clips(torch, model, tmp_path):
    technical, replay = cached(torch, model)
    technical = [(ids, state, {"id": f"spoken-{n}"}) for n, (ids, state, _) in enumerate(technical)]
    broken = replay[1][0].clone()
    broken[0, 0, 0] = float("inf")  # what a damaged cache entry holds
    replay = [(replay[0][0], replay[0][1], {"id": "sound"}), (broken, replay[1][1], {"id": "broken"})]
    told = r"not finite: CTC \d.*KL nan.*technical clips \['spoken-.*replay clips \['broken'\]"
    with pytest.raises(Refused, match=told):
        train(model, (technical, replay), tmp_path / "state.pt")
    assert not (tmp_path / "state.pt").exists()


def test_tensors_left_on_disk_train_as_tensors_in_memory_do(torch, model, tmp_path):
    technical, replay = cached(torch, model)
    epochs, straight = train(model, (technical, replay), tmp_path / "memory.pt")

    def stored(name, tensors):
        path = tmp_path / f"{name}.safetensors"
        full.cache_write(path, "key", tensors)
        return {key: full.OnDisk(path, key, value.shape, value.dtype) for key, value in tensors.items()}

    left = [(ids, stored(f"t{n}", {"state": state})["state"], {}) for n, (ids, state, _) in enumerate(technical)]
    kept = [stored(f"r{n}", {"state": state, "hidden": hidden}) for n, (state, hidden, _) in enumerate(replay)]
    assert (left[0][1].shape, left[0][1].nbytes) == (tuple(technical[0][1].shape), technical[0][1].nbytes)
    again, lazy = train(model, (left, [(entry["state"], entry["hidden"], {}) for entry in kept]), tmp_path / "disk.pt")
    assert [epoch["ctc_per_token"] for epoch in again] == [epoch["ctc_per_token"] for epoch in epochs]
    assert [epoch["kl_per_frame"] for epoch in again] == [epoch["kl_per_frame"] for epoch in epochs]
    for value, expected in zip(lazy.parameters(), straight.parameters(), strict=True):
        assert torch.equal(value, expected)

    (tmp_path / "t0.safetensors").unlink()
    with pytest.raises(Refused, match="went missing"):
        full.held(left[0][1])
    full.cache_write(tmp_path / "t1.safetensors", "key", {"state": technical[1][1][:, :-1]})
    with pytest.raises(Refused, match="changed during the run"):
        full.held(left[1][1])


def projection(encoder):
    """The encoder's tied projection, its bias and its bypass as arrays under IBM's names."""
    return {HEAD_WEIGHT: encoder.out.weight.detach().numpy(), HEAD_BIAS: encoder.out.bias.detach().numpy(),
            full.BYPASS: encoder.out_mid.weight.detach().numpy()}


@pytest.mark.parametrize("first", [2, 3])  # the cache before the self-conditioning, as a run has it, and after: late
def test_head_rows_train_and_every_other_row_keeps_its_bytes(torch, model, tmp_path, first):
    clips = cached(torch, model, first)
    _, encoder = train(model, clips, tmp_path / "state.pt", PAIRS, {**SETTINGS, "cached_block": first})
    counts = Counter(token for ids, _, _ in clips[0] for token in ids)
    names = {token: f"t{token}" for token in range(24)}
    trained, base = projection(encoder), projection(model.encoder)
    report = full.head_report(PAIRS, trained, base, counts, names)
    assert report["map"] == {"t20": "t3", "t21": "t5"} and all(report["check"].values())
    assert [row["occurrences"] for row in report["rows"]] == [1, 1]
    for row in report["rows"]:  # the row left its source's and the bias its start, 6 under its source's
        assert row["drift_from_source"]["l2"] > 1e-3 and abs(row["bias_minus_source"] + 6) > 1e-3
    assert not torch.equal(encoder.layers[3].norm_out.weight, model.encoder.layers[3].norm_out.weight)

    for name, check in ((HEAD_WEIGHT, "unmapped_weight_rows_identical"), (HEAD_BIAS, "unmapped_bias_entries_identical"),
                        (full.BYPASS, "unmapped_bypass_columns_identical")):
        moved = {**trained, name: trained[name].copy()}
        moved[name].T[7] += 1  # a token outside the map: its row, its bias entry, its bypass column
        failed = [key for key, kept in full.head_report(PAIRS, moved, base, counts, names)["check"].items() if not kept]
        assert failed == [check]


def test_a_twin_starts_under_its_source_and_leaves_the_base_nearly_as_it_was(torch, model):
    base, targets = model.encoder, [20, 21]
    base.out.bias.copy_(torch.linspace(-1, 1, 24))  # the toy's biases start at zero, which hides a copy
    base.out.bias[targets] = -30.0  # untrained tokens, as IBM's are: no probability and a null bypass column
    base.out_mid.weight[:, targets] = 0.0
    features = clips(torch, (37, 9, 22))
    paths = full.greedy_paths(base, features, 0, "cpu", True)
    sources = sorted({token for path in paths for token in path})[:2]  # two tokens the base writes
    states = [full.block_input(base, clip, 2) for clip in features]  # just before the self-conditioning
    replay = [(state, full.clip_hidden(base, state, 2, "cpu"), {}) for state in states]
    leak = {}
    for offset in (0.0, -6.0):
        twin = copy.deepcopy(base)
        full.twin(twin, list(zip(targets, sources, strict=True)), offset)
        for state in states:
            logits = twin.out(full.clip_hidden(twin, state, 2, "cpu"))
            assert torch.allclose(logits[..., targets], logits[..., sources] + offset, atol=1e-4)
            shared = twin.out(state).softmax(-1)  # the bypass reads the pair's summed probability
            summed = shared.clone()
            summed[..., sources] += summed[..., targets]
            summed[..., targets] = 0
            assert torch.allclose(twin.out_mid(shared), base.out_mid(summed), atol=1e-5)
        leak[offset] = sum(full.replay_losses(twin, base.out, replay, SETTINGS, "cpu"))
    assert full.greedy_paths(twin, features, 0, "cpu", True) == paths
    assert 0 < leak[-6.0] < leak[0.0] / 50


def write_gguf(path, tensors, blocks=1):
    """A GGUF at `path` of `tensors`: by GGUF name, a value and the name of the type that stores it."""
    gguf = pytest.importorskip("gguf")
    writer = gguf.GGUFWriter(path, "granite_speech5_ctc")
    writer.add_array("general.languages", ["en", "fr"])
    writer.add_uint32("stt.granite5_ctc.encoder.n_layers", blocks)
    writer.add_array("stt.granite5_ctc.encoder.subsample_layers", [0, 1])
    writer.add_float32("stt.frontend.logmel_floor_db", 8.0)
    writer.add_uint32("stt.frontend.win_length", 8)
    for name, (value, kind) in tensors.items():
        kind = gguf.GGMLQuantizationType[kind]
        writer.add_tensor(name, gguf.quants.quantize(value, kind), raw_dtype=kind)
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file()
    writer.close()


def read_gguf(path):
    from gguf import GGUFReader

    return {tensor.name: tensor for tensor in GGUFReader(path).tensors}


@pytest.fixture
def base(tmp_path):
    """A small GGUF laid out as the stock file is, and the weights it encodes under IBM's names."""
    random = np.random.default_rng(0)
    weights = {FF_WEIGHT: random.standard_normal((4, 64), dtype=np.float32),
               FF_BIAS: random.standard_normal(4, dtype=np.float32),
               K_PROJ: random.standard_normal((2, 32), dtype=np.float32),
               V_PROJ: random.standard_normal((2, 32), dtype=np.float32)}
    tensors = {}
    for name, kind in LAYOUT.items():
        names = full.sources(name)
        value = np.concatenate([weights[source] for source in names]) if names else np.hanning(8).astype(np.float32)
        tensors[name] = value, kind
    write_gguf(tmp_path / "base.gguf", tensors)
    return tmp_path / "base.gguf", weights


def test_unchanged_weights_export_the_base_byte_for_byte(base, tmp_path):
    path, weights = base
    below_rounding = {**weights, FF_WEIGHT: weights[FF_WEIGHT] * np.float32(1 + 1e-6)}
    for n, same in enumerate((weights, {FF_BIAS: weights[FF_BIAS]}, below_rounding)):
        out = tmp_path / f"{n}.gguf"
        assert full.export(path, same, out) == {}
        assert out.read_bytes() == path.read_bytes()


def test_export_rewrites_exactly_the_tensors_whose_encoding_changed(base, tmp_path):
    from gguf.quants import dequantize

    path, weights = base
    trained = {**weights, FF_BIAS: weights[FF_BIAS] + np.float32(0.25), K_PROJ: weights[K_PROJ] * np.float32(1.5)}
    out = tmp_path / "candidate.gguf"
    changed = full.export(path, trained, out)
    assert {name: entry["type"] for name, entry in changed.items()} == {
        "enc.blocks.0.ff2.linear1.bias": "F32", "enc.blocks.0.attn.kv.weight": "Q8_0"}
    assert not list(tmp_path.glob("*.part"))

    stock, written = path.read_bytes(), out.read_bytes()
    tensors = read_gguf(out)
    spans = sorted((tensors[name].data_offset, tensors[name].data_offset + tensors[name].n_bytes) for name in changed)
    assert len(written) == len(stock)
    kept = [0, *(edge for span in spans for edge in span), len(stock)]
    assert all(written[a:z] == stock[a:z] for a, z in zip(kept[::2], kept[1::2], strict=True))
    assert all(written[a:z] != stock[a:z] for a, z in spans)
    assert sum(entry["changed_bytes"] for entry in changed.values()) == sum(
        a != b for a, b in zip(written, stock, strict=True))

    assert np.array_equal(tensors["enc.blocks.0.ff2.linear1.bias"].data, trained[FF_BIAS])
    fused = np.concatenate([trained[K_PROJ], trained[V_PROJ]])
    kv = tensors["enc.blocks.0.attn.kv.weight"]
    stored = dequantize(kv.data, kv.tensor_type)
    assert np.abs(stored - fused).max() <= 1.01 * np.abs(fused).max() / 127 / 2
    assert np.array_equal(stored[2:], full.stored(weights[V_PROJ]))


@pytest.mark.parametrize("change,message", [
    ({"encoder.layers.0.conv.norm.num_batches_tracked": np.zeros(())}, "no GGUF tensor reads"),
    ({K_PROJ: np.ones((2, 32), dtype=np.float32)}, "also needs"),
    ({FF_WEIGHT: np.ones((64, 4), dtype=np.float32)}, "needs shape"),
    ({FF_BIAS: np.array([1, np.nan, 0, 0], dtype=np.float32)}, "non-finite"),
])
def test_export_refuses_weights_the_base_cannot_hold_and_writes_nothing(base, tmp_path, change, message):
    with pytest.raises(Refused, match=message):
        full.export(base[0], change, tmp_path / "candidate.gguf")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["base.gguf"]


def test_a_head_rows_export_keeps_unmapped_rows_and_tells_what_a_copied_column_moved(tmp_path):
    random = np.random.default_rng(1)
    weights = {HEAD_WEIGHT: random.standard_normal((64, 32), dtype=np.float32),
               HEAD_BIAS: random.standard_normal(64, dtype=np.float32),
               full.BYPASS: random.standard_normal((32, 64), dtype=np.float32)}
    weights[full.BYPASS][:, 32:] *= 0.05  # tokens 32-63 are untrained: their bypass columns are small
    path, targets, sources = tmp_path / "base.gguf", [40, 41], [3, 5]
    write_gguf(path, {"enc.ctc_proj.weight": (weights[HEAD_WEIGHT], "Q8_0"),
                      "enc.ctc_proj.bias": (weights[HEAD_BIAS], "F32"),
                      "enc.ctc_bypass.weight": (weights[full.BYPASS], "Q8_0")})
    trained = {name: value.copy() for name, value in weights.items()}
    trained[HEAD_WEIGHT][targets] = weights[HEAD_WEIGHT][sources] + np.float32(0.1)
    trained[HEAD_BIAS][targets] = weights[HEAD_BIAS][sources] - np.float32(0.1)
    trained[full.BYPASS][:, targets] = weights[full.BYPASS][:, sources]

    full.export(path, trained, tmp_path / "candidate.gguf")
    proof = full.projection_proof(read_gguf(path), read_gguf(tmp_path / "candidate.gguf"), targets)
    bypass = proof.pop("bypass")
    assert proof == {"unmapped_weight_rows_identical": True, "changed_weight_rows": 2,
                     "unmapped_bias_entries_identical": True, "changed_bias_entries": 2}
    largest = bypass.pop("max_abs_change_of_an_unmapped_column")
    assert bypass == {"blocks": 64, "blocks_with_a_mapped_column": 32, "changed_blocks": 32,
                      "changed_blocks_without_a_mapped_column": 0, "rescaled_blocks": 32}
    steps = [np.abs(values[full.BYPASS][:, 32:]).max() / 127 for values in (weights, trained)]
    assert steps[0] / 2 < largest <= 0.51 * sum(steps)  # the block's other 30 columns are rounded anew, more coarsely

    trained[HEAD_WEIGHT][7] *= 2
    trained[HEAD_BIAS][9] += 1
    trained[full.BYPASS][:, 9] += 1
    full.export(path, trained, tmp_path / "leaked.gguf")
    proof = full.projection_proof(read_gguf(path), read_gguf(tmp_path / "leaked.gguf"), targets)
    assert not proof["unmapped_weight_rows_identical"] and not proof["unmapped_bias_entries_identical"]
    assert proof["changed_weight_rows"] == proof["changed_bias_entries"] == 3
    assert proof["bypass"]["changed_blocks_without_a_mapped_column"] == 32


def test_a_switched_file_is_the_base_then_the_candidates_copy_of_every_changed_block_tensor(tmp_path):
    gguf = pytest.importorskip("gguf")
    random = np.random.default_rng(2)
    leaves = sorted([*full.ALTERNATE_TENSORS, "conv.bn.running_mean", "conv.bn.running_var"])  # not the list's order
    stock = {"frontend.window": (np.hanning(8).astype(np.float32), "F32")}
    for name in (f"enc.blocks.{block}.{leaf}" for block in range(3) for leaf in leaves):
        matrix = name.endswith("attn.kv.weight")
        stock[name] = random.standard_normal((2, 32) if matrix else 4, dtype=np.float32), "Q8_0" if matrix else "F32"
    changed = [f"enc.blocks.{block}.{leaf}" for block in (1, 2) for leaf in full.ALTERNATE_TENSORS]
    trained = {name: (value + 1 if name in changed else value, kind) for name, (value, kind) in stock.items()}
    base, candidate, out = (tmp_path / f"{name}.gguf" for name in ("base", "candidate", "switched"))
    write_gguf(base, stock, blocks=3)
    write_gguf(candidate, trained, blocks=3)

    assert full.switched(base, candidate, changed, out) == {
        "first_block": 1, "pinned_tensors": 1 + 3 * 32, "alternate_tensors": 2 * 30,
        "alternate_bytes": 2 * (29 * 16 + 2 * 34)}
    assert not list(tmp_path.glob("*.part"))
    pinned, written = gguf.GGUFReader(base), gguf.GGUFReader(out)
    keys = [name for name in pinned.fields if not name.startswith("GGUF.")]
    assert [name for name in written.fields if not name.startswith("GGUF.")] == [
        *keys, "stt.granite5_ctc.alternate.first_block"]
    assert all(written.fields[key].types == pinned.fields[key].types
               and written.fields[key].contents() == pinned.fields[key].contents() for key in keys)
    first = written.fields["stt.granite5_ctc.alternate.first_block"]
    assert first.types == [gguf.GGUFValueType.UINT32] and first.contents() == 1

    def stored(tensors):
        return [(tensor.tensor_type, tensor.shape.tolist(), tensor.data.tobytes()) for tensor in tensors]

    names, copies = [tensor.name for tensor in pinned.tensors], read_gguf(candidate)
    alternates = [name for name in names if name in changed]  # in the base's order
    assert [tensor.name for tensor in written.tensors] == [*names, *(f"alt.{name}" for name in alternates)]
    assert stored(written.tensors[:len(names)]) == stored(pinned.tensors)
    assert stored(written.tensors[len(names):]) == stored(copies[name] for name in alternates)
    assert all(tensor.data_offset % 32 == 0 for tensor in written.tensors)

    write_gguf(tmp_path / "short.gguf", {name: trained[name] for name in trained if name != changed[-1]}, blocks=3)
    write_gguf(tmp_path / "wide.gguf", {**trained, changed[0]: (np.zeros(8, dtype=np.float32), "F32")}, blocks=3)
    for source, names, message in (
            ("candidate", [*changed, "enc.blocks.2.conv.bn.running_var"], "running_var changed, and no block"),
            ("candidate", changed[:30], "blocks 1-2 needs enc.blocks.2.norm_ff1.weight"),
            ("short", changed, "short.gguf lacks enc.blocks.2.norm_out.bias"),
            ("wide", changed, r"enc.blocks.1.norm_ff1.weight has shape \[8\]")):
        with pytest.raises(Refused, match=message):
            full.switched(base, tmp_path / f"{source}.gguf", names, tmp_path / "refused.gguf")
    assert not list(tmp_path.glob("refused*"))


def test_initial_run_requires_a_verified_complete_block_match_before_changing_parameters(torch, tmp_path):
    save_file = pytest.importorskip("safetensors.torch").save_file
    names = (FF_WEIGHT, FF_BIAS)
    src = {name: torch.full((3,), float(i + 1)) for i, name in enumerate(names)}
    save_file(src, tmp_path / full.WEIGHTS)
    pin = full.file_sha256(tmp_path / full.WEIGHTS)
    (tmp_path / full.RECORD).write_text(json.dumps({
        "weights": {"sha256": pin}, "checkpoint": {"revision": full.IBM_REVISION},
    }))
    target = {name: torch.zeros_like(value) for name, value in src.items()}
    for wrong in ({FF_WEIGHT: target[FF_WEIGHT]}, {**target, FF_BIAS: torch.zeros(4)},
                  {**target, FF_BIAS: target[FF_BIAS].half()}, {**target, HEAD_WEIGHT: torch.zeros(3)}):
        with pytest.raises(Refused, match="same upper encoder blocks"):
            full.initialize_blocks(tmp_path, wrong)
        assert not any(t.any() for t in wrong.values())
    assert full.initialize_blocks(tmp_path, target) == pin
    assert all(torch.equal(value, target[name]) for name, value in src.items())
    save_file({name: -v for name, v in src.items()}, tmp_path / full.WEIGHTS)
    with pytest.raises(Refused, match="does not name"):
        full.initialize_blocks(tmp_path, target)
    assert all(torch.equal(value, target[name]) for name, value in src.items())


def test_the_mean_of_runs_is_a_run_that_names_them(torch, tmp_path):
    save_file = pytest.importorskip("safetensors.torch").save_file

    def run(name, weight, bias, **record):
        folder = tmp_path / name
        folder.mkdir()
        save_file({"encoder.a.weight": torch.tensor(weight), "encoder.a.bias": torch.tensor(bias)},
                  folder / full.WEIGHTS)
        folder.joinpath(full.RECORD).write_text(json.dumps({
            "weights": {"sha256": full.file_sha256(folder / full.WEIGHTS)}, "settings": {"seed": len(name)},
            "checkpoint": {"revision": full.IBM_REVISION}, **record}))
        return folder

    one, two = run("one", [[1.0, 2.0]], [0.5]), run("other", [[3.0, 5.0]], [1.5])
    full.mean_runs([one, two], tmp_path / "mean")
    record, mean = full.run_weights(tmp_path / "mean")  # a run as `export` and `decode` read one
    assert mean["encoder.a.weight"].tolist() == [[2.0, 3.5]] and mean["encoder.a.bias"].tolist() == [1.0]
    assert [part["weights_sha256"] for part in record["mean_of"]] == [
        full.file_sha256(folder / full.WEIGHTS) for folder in (one, two)]
    assert [part["settings"] for part in record["mean_of"]] == [{"seed": 3}, {"seed": 5}]
    for runs, out, message in (([one, two], "mean", "exists"), ([one], "single", "two runs or more"),
                               ([one, run("wide", [[1.0, 2.0, 3.0]], [0.5])], "shapes", "other tensors"),
                               ([one, run("rows", [[1.0, 2.0]], [0.5], head_rows={"rows": []})], "head", "head rows")):
        with pytest.raises(Refused, match=message):
            full.mean_runs(runs, tmp_path / out)
        assert out == "mean" or not (tmp_path / out).exists()
