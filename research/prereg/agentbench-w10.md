# AgentBench W10: is the mean of five runs a better technical half for the switched recognizer?

This record freezes the confirmation of a recognizer whose trained tensors are the mean of five runs. [W8](agentbench-w8.md)'s candidate V8 is one run, and [W9](agentbench-w9.md) placed it behind a switch. Since then the trainer's gradient on Metal was found faulty and repaired, four runs of one recipe showed what one run's score is worth, and the mean of several runs scored better than each of them. The `sealed` outcomes of W6, W8 and W9 were known when this design was made, all for other weights. No `sealed` row was read for these weights, and no choice below follows a `sealed` count: the runs, their mean and the decoder setting were read on `dev` and the open cohorts alone. W6's gates, W7's endpoints, W8's arms and W9's switch stand; this record states what changes. Research only: the [shipping model contract](../../README.md#model-and-network-contract) stands.

## What the open instruments show

The runs and their means are in the [exploration record](../../benchmarks/results/20261220-agentbench-w10-exploration.json): floating-point text on `dev` and on the 1,800-row general reference as leaderboard WER, entities recovered of 440 and general macro U-WER, with fused text from `beam.py` and `tokens-routes.npz`, beam 16, at 0.3 / 1 / 1.5 on `dev` and 0.2 / 0 / 1.5 on general speech. The candidate's eight arms on every open cohort are in the [open record](../../benchmarks/results/20261220-agentbench-w10-open.json).

- **The trainer's gradient.** PyTorch's Metal layer norm gives wrong weight and bias gradients when its input needs no gradient, so every run on the Mac before 2026-12-20, V8 among them, moved the first layer norm of its first trained block by wrong gradients. `full.py` now asks for that gradient and holds a device's first steps to a CPU copy. The same recipe on CUDA (`x1k8b`) scores what V8's run did.
- **Four runs of one recipe.** `x1k8`, `x1k8b`, `x1k8c` and `x1k8d` differ in seed, host and batch plan. Greedy they score 3.79% to 4.04% and 371 to 377 entities, fused 3.44% to 3.59% and 376 to 387, and 5.97% to 6.18% on general speech. V8's fused 387 is the best of the four draws.
- **A heavier replay.** With 41,697 replay clips weighted 0.9 (`x1k8w90`) and 0.97 (`x1k8w97`) the greedy text holds general speech no better, 6.27% and 6.38% against `x1k8b`'s 6.14%. The fused text does: 5.64% and 5.66% against 5.82%.
- **Means of runs.** The mean of the trained tensors of two exact runs (`x1k8c`, `x1k8d`) scores 3.69% and 377, fused 3.43% and 385; of three (with `x1k8b`) 3.71% and 376, fused 3.40% and 386; of four (with `x1k8w90`) 3.65% and 377, fused 3.26% and 389; of five (with `x1k8w97`) 3.63% and 377, fused 3.36% and 387, with 5.78% on general speech and fused 5.55%. A sixth, the faulty run `x1k8`, gives 3.71% and 376, fused 3.31% and 389. Each mean is below every run in it, and the means of four to six runs differ by less than two runs of one recipe do.
- **The candidate, unswitched.** The mean of the five exact runs scores natively 3.68% and 377 on `dev` where V8 scored 4.03% and 375, and fused at its rule's setting 3.39% and 383 where V8+LM scored 3.45% and 388. Raw macro U-WER on general speech is 5.77% natively and 5.60% fused, against V8's 6.21% and 5.81% and shipping Granite's 5.55%. Both arms still fail W6's general gate under either reading: against Granite's text the native arm has 12 new multiword deletions and the fused arm 10. The fused arm misses no more first uses than Granite on any of the eight technical cohorts, and writes one new forbidden form on the `syntax` controls.
- **The candidate, switched.** Behind W9's switch (S) the native arm keeps its `dev` score, since all 91 recordings switch, and scores 5.556% on general speech against Granite's 5.554%, where 29 of 1,880 clips switch. The paired gate rejects it for the missed 0.5-point benefit alone, without a new multiword deletion on the raw or the rendered text. Its first-use misses equal Granite's on all eight technical cohorts and no new forbidden form appears. The switched arm that takes the fused text instead (S+LM) scores the fused `dev` score and 5.548% on general speech, with the same gate readings.

## Frozen design

- **Recognizer.** Granite's blocks 8–15; the tied CTC projection keeps IBM's bytes. V10's 240 trained tensors are the mean (`full.py mean`) of those of five runs: every run of W8's clips whose gradients were the CPU's when this record was committed. Each trains W8's 32,881 clips for two epochs at W8's rate and batch of 8. The rule takes all such runs, so no run was chosen by its score, and V8's own run `x1k8` is left out for its faulty gradient.

  | Run | Host | Seed | Replay | Batch plan |
  | --- | --- | --- | --- | --- |
  | `x1k8b` | CUDA | 20261219 | W6's 6,000 clips, weight 0.5 | at most 1,600 frames |
  | `x1k8c` | Metal, repaired | 20261220 | W6's 6,000 clips, weight 0.5 | 8 clips |
  | `x1k8d` | Metal, repaired | 20261221 | W6's 6,000 clips, weight 0.5 | 8 clips |
  | `x1k8w90` | CUDA | 20261219 | 41,697 clips, weight 0.9 | at most 1,600 frames |
  | `x1k8w97` | CUDA | 20261219 | 41,697 clips, weight 0.97 | at most 1,600 frames |

- **Decoder.** W7's, with `tokens-routes.npz`. V10's one setting is W7's rule on its own `beam.py tune` reports, which gives V8's setting again. The stock checkpoint keeps W8's.
- **Switch.** W9's: the W5 renderer on shipping Granite's raw text. S delivers V10's native text of a clip when the renderer changes Granite's raw text of it, and Granite's text otherwise. S+LM delivers V10+LM's text on those clips.
- **Simulation.** As in W9, no switched engine exists: `wave10.py score` selects rows of the other arms' completed files. S's time is W9's account. S+LM has no time: its switched rows come from the Python decoder.

The frozen candidate is `wave10.FROZEN`, committed with this record, with W9's renderer and time share:

| | |
| --- | --- |
| Weights (`weights.safetensors`) SHA-256 | `3d9590d7bda2a60ee29d51fbdf6a3b980b5424755b4d2a1673aa7be721d4f5ba` |
| Q8_0 file (`candidate.gguf`) SHA-256 | `dc82d17fec32cb5abf20e2dd220e91771eb23122f9adebabd45f88bab4f32352` |
| Language model (`tokens-routes.npz`) SHA-256 | `d5ab083cc89c8e3c2287283550fdfde35864fefe1428e496759228312df6a2ae` |
| V10's setting: alpha, beta, gamma, beam | 0.2, 1.0, 1.0, 16 |
| Stock checkpoint's setting: alpha, beta, gamma, beam | 0.3, 2.0, 1.5, 16 |
| Renderer (`render.py`) SHA-256 | `9b8fa0d1317481860390231bfe53148365bd7d6f8a85ef57b314f0a3799a9bc6` |
| Share of V10's decode time charged on a switched row | 0.5 |

## Arms and confirmation

Eight arms on the same audio: W8's six with V10 in V8's place, S and S+LM. Open `sealed` once, for all of them together: V10 decodes it natively and in floating point, and those posteriors go through the fused decoder. Shipping Granite's three arms of it are the files W8 decoded. `wave10.py score --sealed` refuses any files but the frozen ones. Both native arms decode the four short cohorts again, B then V10 back to back, when no other job of this session runs, and that pass replaces the first one's times.

Report what W8 reports for its six arms and what W9 reports for S, and read W5's three endpoints for each arm as W7 reads them. Four decisions, none of which this record changes:

- **V10** merits native product work only if W6's gates hold for it against B and its file has the pin's size.
- **The fused decoder** merits a native implementation only if W7's four gates hold for V10+LM against V10.float.
- **S** merits native product work only if W6's gates hold for it against B and its file is under 1 GB.
- **V10+LM and S+LM** are read against B by W6's gates without the latency gate, which a Python decoder cannot be held to, with their files under 1 GB. That reading is reported and decides nothing: an arm that holds it would still need the native decoder that the second decision is about, and S+LM the switch as well.

Two sentences of the earlier protocols have two readings, and each is decided as before: for general speech the protocol's wording decides and the not-inferior reading is reported beside it; `sealed` is not worse than `dev` unless the whole 95% interval of the difference lies above zero.

A failed gate is published with its counts. Expectations, stated before the trial: on all 300 recordings V10 scores natively near 3.3%, where V8 scored 3.57%, and fused near 3.1% with about 1,290 entities, where V8+LM scored 3.14% and 1,298. Whether the fused arm falls below the published 3.10% is open, and a difference of that size is within what selection on `dev` moves. The state-of-the-art estimate is not expected: it also needs more than 1,337 entities. As in W9, 205 of the 209 `sealed` recordings switch, because Granite's text decides. So S scores near V10 and S+LM near V10+LM there, W6's `sealed`, first-use, control and latency gates hold for S, and its general gate fails by the protocol's wording and holds by the not-inferior reading; the same is expected of S+LM's text. V10 and V10+LM unswitched fail the general gate under either reading. The leaderboard half of the jargon endpoint is met natively; the technical cohorts below 5.00% and general speech below 5.00% are expected of no arm.

Limits known before the trial: three of the five runs share a seed and a batch plan, and two hosts trained them. The rule that takes every exact run was written after the means of two to six runs had been read on `dev`. S and S+LM are simulations, and no number of a fused arm is the native engine's. Whether a file with two upper halves counts as one resident recognizer, and which reading of the general gate governs, are the owner's rulings.
