# AgentBench W8: does a deeper run with acoustic copies reach the published best?

This record freezes the confirmation of a third trained recognizer. [W7](agentbench-w7.md) froze none: its exploration showed that W7's two additions to the recognizer, the projection rows IBM left untrained and labelled real speech, do not help, so no candidate carried them to a confirmation and no `sealed` row has been read since [W6](agentbench-w6.md)'s one opening. No `sealed` outcome of a recognizer of this design shaped it. W6's gates and W7's arms, endpoints and decoder gates stand; this record states what changes. Research only: the [shipping model contract](../../README.md#model-and-network-contract) stands.

## What W7's exploration showed

Everything below is floating-point text on `dev` and on the 1,800-row general reference, from the [exploration record](../../benchmarks/results/20261219-agentbench-w8-exploration.json): leaderboard WER, entities recovered of 440, general macro U-WER. Fused text is `beam.py`'s, beam 16, at 0.3 / 1 / 1.5 on `dev` and 0.2 / 0 / 1.5 on general speech, with `tokens.npz` unless another model is named. The stock checkpoint scores 10.59%, 287 and 5.54%.

- **W7's additions.** The first mix with the 26 head rows and labelled real speech (`d1`) scores 4.23% and 370, fused 3.71% and 375: level with W6's candidate at 4.16% and 366, fused 3.72% and 377 ([W6's exploration record](../../benchmarks/results/20261219-agentbench-w6-exploration.json)). Labelled real speech alone (`g1`) raises general macro U-WER to 6.08%, as synthetic speech does. Both are dropped.
- **Replay.** With replay drawn once from 67,866 clips instead of 6,000 clips ten times (`r1`), the recognizer scores 4.09% and 376 and general macro U-WER rises to 6.76%: a larger replay does not hold general speech. Changed copies of replay clips held to the base's posterior on the clean clip (`g2m`) leave general macro U-WER at 6.07%.
- **Acoustic copies.** One changed copy of every dictation clip (`x1`) scores 4.14% and 371, fused 3.62% and 384.
- **Depth.** The same mix from block 8 (`x1k8`) scores 3.98% and 377, fused 3.53% and 383, and with a language model whose generated text writes folders and routes in the plural (`tokens-routes.npz`) 3.51% and 387.
- **More dictation.** 13,449 more screened synthetic clips and a changed copy of each, with 41,697 replay clips and one epoch (`v1`), score 3.91% and 373, fused 3.55% and 379.
- **Host labels.** The same clips with every URL's host label as its two words in the targets (`v2`) score 4.04% and 369, fused with `tokens-apart.npz` 3.71% and 377. The recognizer then writes two words where it wrote pieces of no word, and the W5 renderer leaves a space inside such a host.
- **Two runs of one recipe.** `v1` and `v2` differ in the targets of 4,318 of their 59,779 clips and, fused with `tokens-routes.npz`, by 0.12 points (3.59% and 3.71%): that is the size of a difference between any two runs here. The mean of their trained tensors (`full.py mean`) scores 3.98% and 373 and, at 6.08%, below both on general speech.

No recipe holds general speech. The trained runs' greedy text scores 6.07% to 6.76% there against the stock checkpoint's 5.54%, and their fused text 5.51% to 5.86%. On the stock checkpoint's posteriors a search that commits at each pause scores 5.40% at 0.2 / 0 / 1.5; a public language model that there chooses among the four best prefixes lowers `dev` WER on `x1k8`'s posteriors from 3.57% to 3.38% and leaves general macro U-WER at 5.41%, where the prefix nearest the reference would score 4.11%. That second pass is not part of this candidate.

## Frozen design

No recipe tried after `x1k8` scores better than it by more than two runs of one recipe differ, and text with host labels apart renders worse, so the candidate carries none of them. What changes from W7's design:

- **Recognizer.** Granite's blocks 8–15. The tied CTC projection keeps IBM's bytes: no head rows.
- **Speech to learn from.** The sets of W6's candidate, no labelled real speech, and one acoustically changed copy of every synthetic dictation clip (`augment.py`, seed 7101): 32,881 clips, two epochs. Voices, licences and exclusions are W6's.
- **Speech to keep.** W6's 6,000 replay clips, the frozen base recognizer as teacher.
- **One run.** V8 is the run `x1k8`, trained once on the Mac's Metal backend with seed 20261218. Two runs from block 8 with host labels apart (`v2k8`, `v2k8b`) were in training when this record was committed: they are exploration and change nothing here.
- **Decoder.** W7's, with `tokens-routes.npz`. Each recognizer's one setting is W7's rule on its own `beam.py tune` reports with that model.

The frozen candidate is `wave8.FROZEN`, committed with this record:

| | |
| --- | --- |
| Weights (`weights.safetensors`) SHA-256 | `70af098e1176029c3ef17c0d293362ab521a8f58c91836827c26269d345d61a9` |
| Q8_0 file (`candidate.gguf`) SHA-256 | `4b61bbbd02aae83696d3be1cb2fc158fe9c27f5224b0bbc9423ece143e5e0ea1` |
| Language model (`tokens-routes.npz`) SHA-256 | `d5ab083cc89c8e3c2287283550fdfde35864fefe1428e496759228312df6a2ae` |
| V8's setting: alpha, beta, gamma, beam | 0.2, 1.0, 1.0, 16 |
| Stock checkpoint's setting: alpha, beta, gamma, beam | 0.3, 2.0, 1.5, 16 |

## Arms and confirmation

Six arms on the same audio. B: shipping Granite, native. V8: the candidate's Q8_0 file, native greedy. B.float and V8.float: the greedy text of the floating-point stock checkpoint and of the candidate's weights. B+LM and V8+LM: those posteriors through the fused decoder. Each arm's text is also scored after the W5 renderer.

Open `sealed` once, for all six arms together; W6 already read B's native text of it. `wave8.py score --sealed` refuses any files but the frozen ones. Report what W7 asks, and read W5's three endpoints for each arm as W7 reads them. An endpoint that only a `+LM` arm reaches is met in research decoding only.

V8 merits native product work only if W6's four gates hold for it against B and its file has the pin's size. The fused decoder merits a native implementation only if W7's four gates hold for V8+LM against V8.float. W6's latency gate reads the four short cohorts. Both native arms decode those again, B then V8 back to back, when no other job runs on the machine, and that pass replaces the first one's files: the first pass ran beside a training job.

Two sentences of the earlier protocols have two readings, and each is decided as before:

- **General speech, W6's gate.** The protocol asks a macro U-WER at most 0.10 points above B's and that the paired gate passes; that gate passes only with a 0.5-point benefit. The protocol's wording decides. The not-inferior reading is reported beside it and decides nothing.
- **`sealed` at least as good as `dev`.** `sealed` is not worse unless the whole 95% interval of its WER minus `dev`'s, with recordings redrawn within each part, lies above zero. The share of B's word errors that an arm removes on `sealed` against `dev` is reported beside it and decides nothing.

A failed gate is published with its counts. Expectations, stated before the trial: the leaderboard WER below 5.00% on all 300 recordings is expected, natively. The state-of-the-art estimate is not: fused, `x1k8` recovers 387 of 440 entities on `dev`, 88%, and the best published run recovers 90% of all 300. The technical cohorts below 5.00% and general speech below 5.00% are not expected: no arm of any exploration run came near either.
