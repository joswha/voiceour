# Polish models, Qwen4 cuts and a fine-tuned student — 2026-12-13

Question: the [2026-12-12 prototype](polish-prototype-2026-12-12.md) polishes a finished dictation with a prompted
Qwen3-14B behind a deterministic guard, at 340 ms p50. Do newer open models do better (Qwen4-35B-A3B and its
quantizations, Qwen3.5 and 3.6, Gemma 4, Granite 4.1, LFM3, open dictation-cleanup models)? Can Qwen4 be cut down for
this one task? Can a small model fine-tuned on synthetic pairs replace the prompted one?
[docs/text-pipeline.md › Polish](../docs/text-pipeline.md#polish) owns the seam's contract; this record holds the evidence.

Setup: one Apple M5 Ultra Mac Studio, 96 GB, macOS 27.3 (26C60), AC power; every model run held
`/tmp/voiceour-gpu.lock`. Screening ran on upstream llama.cpp v1.1.1 (`1579b025`, Metal) `llama-server`, driven by a lab
harness: greedy, one slot, context 4096, prompt cache, two warm-ups, timings over `/completion` only. The harness
reproduces all 216 frozen outputs of `voiceour-bench polish` for Qwen3-14B and Qwen3-4B on dev and agent36, so scores
transfer between the two runtimes. Qwen3-architecture students also ran in `voiceour-bench polish`, the sidecar's own
code. Delivery always uses the guard built from `Sources/VoiceCore/PolishGuard.swift` at this commit. The lab lives in
`~/polish-lab/q4` (models, runs, training data, tools, notes). Worker agents (Claude Sonnet 5.5, Opus 5.5 and Haiku 5.5,
GPT-6.3, through the existing subscriptions) ran the screens and wrote the training pairs; no metered API was used. No
live dictation was run. [Results](../benchmarks/results/20261213-polish-models.json) carry pins and every number below.

## Verdicts

| question | answer |
| --- | --- |
| Replace the prompted Qwen3-14B? | Yes, by a fine-tuned **Qwen3-1.7B** (full fine-tune on 10,062 synthetic pairs, 2.0 GiB at Q8_0, prompt `polish-s1`). Delivered joint: dev 64 against 61, held-out 48 against 41, challenge 94 against 95; agent36 31 against 31. On 427 owner dictations the guard delivers 281 of its rewrites against 216. Two of its 556 authored-test deliveries carry a confirmed harm, against five. In `voiceour-bench polish` it reproduces its llama.cpp outputs at 70.5/204.6 ms p50/p95 on dev, against 340/1,201 ms. The app loads it today through `VOICEOUR_POLISH_MODEL` and `VOICEOUR_POLISH_PROMPT`. |
| Smallest that works | The **Qwen3-0.6B** student (0.75 GiB): dev 62, held-out 46, challenge 92, 285 owner rewrites delivered, three confirmed harms, 43.8/130.2 ms in the app's runtime. |
| Best prompted model | **Gemma 4 E4B** (8.2 GB) with the 4B prompt: dev 65, held-out 48, challenge 97, agent36 34, 116/338 ms on llama.cpp with n-gram drafts. On owner dictations the guard delivers 205 of its 357 rewrites, fewer than the Qwen3-14B, and the app cannot load it. |
| Qwen4-35B-A3B | Level with Gemma 4 E4B on dev (63–65), with the Qwen3-14B on held-out (40) and below it on owner rewrites (205), for 36 GB of files at 232/582 ms. It does not earn a new runtime for this task. |
| Cutting Qwen4 | Quantization is nearly free down to the smallest trunk (65 → 62). Six of eight active experts are enough. Half of the routed experts can go on the development sets (63, 25 GB), but held-out then falls to 37. The n-gram table has to stay. Only speculation made it faster. |
| Dictation-cleanup models | Muesli, Utter, S1-mini and cleanup-1 score 35–45 delivered joint on dev, below the prompted Qwen3-4B (58). On the public Kanso sample they lead before the guard and lose the lead after it. |
| Speculation | Short n-gram drafts halve latency on every copy-heavy arm with unchanged outputs. For the students, 48-token drafts in the in-house runner cut another quarter to a third. |
| Guard | Three changes shipped. A mutation test maps what it cannot see: word order, one of several occurrences of a word, a loss that a correction cue excuses. |
| Publication | Model files, data and a write-up are packaged in the lab. Nothing is uploaded; that is the owner's decision. |

## Sets and scores

- **dev**, **agent36**, **held-out**, **challenge**, **owner dictations**: as defined in the
  [prototype record](polish-prototype-2026-12-12.md#sets-and-scores). C/M/J/P are cleanup, meaning, joint and paired
  joint passes. **Delivered** is the model output when the guard accepts it, else the input. Dev and agent36 chose
  every prompt, flag and recipe. Held-out and challenge ran once per frozen finalist.
- **authored test**: 556 synthetic pairs held back from training, four per topic file of data waves 1 and 2 (the
  split holds 560; four were later quoted in the wave-3 specification and are excluded everywhere). The score is an
  exact match with the reference after whitespace normalisation. It shares authors and style with the training data,
  so it favours the students.
- **contrast test**: 140 held-back pairs of wave 3 (fidelity contrast sets).
- **judged review**: every delivered rewrite on the authored test that differs from its reference, judged blind
  against the input by two model judges (GPT-6.3 and Claude Sonnet 5.5) as fine, minor flaw or harm. *Confirmed harm*
  needs both judges.
- **Kanso**: a seeded 600-case sample of the public Kanso-Dictation-Bench-v1 (lower-case, unpunctuated input;
  exact match and corpus word error rate against the reference). It is the only set here that no part of this work
  shaped.

## Harness and speculation

Copy-heavy rewriting is where speculative decoding pays. On the two Qwen3 controls, upstream
`--spec-type ngram-simple --spec-ngram-simple-size-n 3 --spec-ngram-simple-size-m 8` left every output unchanged and
halved latency: Qwen3-14B 494/2,318 → 241/715 ms p50/p95, Qwen3-4B 208/943 → 112/306 ms. A multi-token-prediction
head (Qwen4, Gemma 4) has 92–99% of its drafts accepted but was no faster than short n-gram drafts on dev; the two
together gave Qwen4 its best p95 (543 ms). Recurrent hybrids (Qwen3.5, Qwen4) reuse a
shared prompt prefix only from a checkpoint: one priming request with the common prefix raised the cached share from
0.63 to 0.94 and cut prefill by 32–51%.

## Stock models

Best prompt per model; `p14` and `p4` are the two frozen files in [`bench/polish/prompts/`](../bench/polish/prompts/).
One pass for quality; "with speculation" is a three-pass run with short n-gram drafts.

| model (Q8_0 unless noted), prompt | GB | dev raw C/M/J/P | dev delivered | agent36 raw/delivered | p50 / p95 ms | with speculation |
| --- | ---: | --- | --- | ---: | ---: | ---: |
| Gemma 4 E4B, `p4` | 8.2 | 65/70/64/28 | 65/72/65/29 | 35/34 | 261 / 1231 | 116 / 338 |
| Qwen4-35B-A3B UD-Q4_K_XL, `p4` | 24.7 | 65/69/64/29 | 65/72/65/29 | 34/34 | 441 / 1569 | — |
| Gemma 4 26B-A4B, `p14` | 26.9 | 65/70/64/28 | 64/72/64/28 | 32/31 | 296 / 1158 | — |
| Gemma 4 12B, `p14` | 12.7 | 65/68/63/28 | 64/72/64/28 | 32/33 | 552 / 2290 | 259 / 733 |
| Qwen3.6-35B-A3B, `p14` | 36.9 | 62/69/61/25 | 62/72/62/26 | 36/34 | 307 / 1139 | — |
| Qwen3-14B, `p14` (control) | 15.7 | 62/71/61/25 | 61/72/61/25 | 34/31 | 494 / 2318 | 241 / 715 |
| Qwen3.5-9B, `p4` | 9.5 | 59/70/58/23 | 59/72/59/24 | 30/27 | 404 / 1555 | 191 / 536 |
| Qwen3-4B-Instruct-2507, `p4` (control) | 4.3 | 60/68/57/23 | 59/71/58/23 | 33/32 | 208 / 943 | 112 / 306 |
| Qwen3.5-4B, `p4` | 4.5 | 55/68/54/20 | 55/71/55/21 | 30/28 | 283 / 1109 | 136 / 384 |
| Gemma 4 E2B, `p4` | 5.0 | 55/67/53/21 | 55/72/55/22 | 34/33 | 167 / 794 | 76 / 215 |
| Granite 4.1 8B, `p14` | 9.3 | 52/68/50/18 | 51/72/51/18 | 34/32 | 330 / 1509 | — |
| Granite 4.1 3B, `p4` | 3.6 | 48/60/45/15 | 51/71/51/18 | 32/29 | 193 / 845 | — |
| Qwen3.5-2B, `p4` | 2.0 | 47/69/46/11 | 46/72/46/11 | 27/27 | 160 / 620 | — |
| Qwen3.5-0.8B, `p4` | 0.8 | 43/66/42/9 | 43/69/43/9 | 23/23 | 102 / 416 | 51 / 127 |
| LFM3-1.7B, `p14` (format failure) | 1.8 | 36/69/35/8 | 42/72/42/8 | 14/15 | 155 / 709 | — |
| Qwen3-1.7B, `p14` (control) | 1.8 | 36/72/36/0 | 36/72/36/0 | 15/15 | 120 / 530 | — |

- **Gemma 4 E4B** is the best prompted model: it wins 4 dev cases over the Qwen3-14B and loses none, at half
  the size. A six-variant prompt pass gained one dev case and lost one agent36 case, so the stock `p4` file stays.
- **Qwen4-35B-A3B** matches it on dev but needs 36 GB of files; see below.
- Qwen3.5 does not beat Qwen3 at a similar size (4B: 55 against 58); Granite 4.1 stays near 51; LFM3 leaks thinking
  tags into its output.
- Every arm inspected fails four of the five dev “simplify” positives, which demand rewording to a word budget.

## Dictation-cleanup models

Native prompt formats of the published models, same sets and guard.

| model (Q8_0 unless noted), prompt | GB | dev raw C/M/J/P | dev delivered | agent36 raw/delivered | p50 / p95 ms | three-pass p50 / p95 |
| --- | ---: | --- | --- | ---: | ---: | ---: |
| Muesli cleanup v12 (Qwen3.5-2B) | 2.0 | 43/64/41/8 | 45/71/45/9 | 30/32 | 128 / 564 | 133 / 578 |
| Muesli + `p4` prompt | 2.0 | 51/66/48/14 | 50/71/50/14 | 31/31 | 141 / 591 | 139 / 574 |
| Utter quality v2 (Q4_0) | 5.2 | 31/53/30/9 | 40/72/40/10 | 23/21 | 228 / 997 | 212 / 972 |
| Utter light v2 (Q4_0) | 3.3 | 30/53/27/6 | 37/71/36/6 | 24/24 | 150 / 693 | 143 / 678 |
| Superwhisper S1-mini (Q4_K_M) | 0.5 | 31/58/29/6 | 37/72/37/7 | 26/26 | 69 / 324 | 70 / 315 |
| Spokenly cleanup-1 (Q8_0) | 0.6 | 37/69/37/8 | 37/71/37/8 | 21/21 | 73 / 344 | 64 / 346 |
| Utter mini v1 (Q4_0) | 0.7 | 20/35/18/6 | 35/72/35/5 | 18/19 | 98 / 425 | 90 / 401 |

None reaches the prompted Qwen3-4B (58). They normalise numbers and times, turn lists into prose, and change
identifiers and names, which the guard refuses; Utter mini leaks its system prompt. On the public Kanso sample the
picture differs before the guard (see Students). Fluid-1 Mini was not run: its licence forbids it.

## Qwen4-35B-A3B

Architecture `qwen4exp` in llama.cpp: 40 blocks (30 Gated DeltaNet, 10 sparse attention), 256 routed experts with 8
active plus a shared one, a per-layer n-gram embedding table (a second GGUF shard, 10.7–20.3 GiB), and a
multi-token-prediction head. It needs `--reasoning off`; all runs use the `p4` prompt.

| lever (dev, delivered joint of 72; p50 / p95 ms) | result |
| --- | --- |
| Runtime | 417/1,514 ms as shipped → 349/1,449 with a primed prefix → 232/582 with short n-gram drafts → 238/543 with MTP3 plus n-gram; outputs equal the primed run |
| Quantization (trunk + table GiB) | Q8_0 35.6+20.3: 65; Q6_K 27.2+20.3: 64; UD-Q4_K_XL 23.0+10.7: 63; IQ3_XXS 16.0+10.7: 64; IQ2_M 14.1+10.7: 62; IQ1_S 9.1+10.7: 62; latency 219–252 ms throughout |
| Active experts | 8 → 6: 64 (neutral); 4: 54, with two runaway generations |
| N-gram table | zeroed: 63 → 48, 24 of 72 outputs change, no speed gain |
| Loading (lazy, table on CPU, mmap) | no output or speed change |

**Expert pruning.** A lab tool slices routed experts out of the GGUF byte for byte (no requantization; the no-op
slice is identical in all 911 tensors and 72 outputs). Experts were ranked per layer by selection count × mean gate
weight over 640 training pairs (87,101 token positions; no evaluation text).

| experts kept per layer | trunk GB | dev delivered C/M/J/P (`p14`) | agent36 raw/delivered |
| ---: | ---: | --- | ---: |
| 256 (stock) | 24.7 | 62/72/62/27 | 34/33 |
| 192 | 19.2 | 61/71/61/26 | 32/32 |
| 128 | 13.7 | 59/72/59/24 | 34/35 |
| 96 | 11.0 | 59/72/59/24 | 33/33 |
| 64 | 8.2 | 58/72/58/23 | 30/31 |
| 48 | 6.8 | 55/70/55/21 | 32/33 |
| 32 | 5.4 | 56/71/56/23 | 32/32 |
| 16 | 4.1 | 44/68/43/9 | 28/24 |
| 64 chosen at random | 8.2 | 36/72/36/0 (2 raw joint) | 5/13 |

With the `p4` prompt, primed prefix and n-gram drafts, 128 experts score 63/71/63/27 and 35/35 on agent36 at 238 ms,
level with stock in that configuration (63/72/63/28, 232 ms). Pruning saves storage (36.2 → 25.2 GB with the table),
not time: decode speed is unchanged. Usage decides everything: the random control produced runaway text on all 108
inputs. 90% of expert selections need a median of 100 experts per layer, 99% need 174. Not run: layer removal,
task-calibrated requantization of the pruned trunk.

## Training data

The students learn from synthetic pairs only: a raw dictation and its polished form. No owner dictation was used,
and no teacher model's output was distilled.

- **Authoring.** 176 topic files, one worker agent each, against three specifications kept in the lab
  (`data/SPEC.md`, `SPEC2.md`, `SPEC3.md`): 93 by GPT-6.3, 78 by Claude Sonnet 5.5 and five where the harness had
  replaced Sonnet with another Claude model (Opus 5.5 for four, Haiku 5.5 for one). Wave 1 (80 files) covers
  fillers, corrections, questions, lists, paragraphs and clean inputs across coding-agent and everyday topics.
  Wave 2 (60) adds harder cases: redundant clauses, exact text, look-alikes, long dictations. Wave 3 (36; 35 used)
  is fidelity contrast sets: sibling rows where a small difference decides what stays.
- **Guard in the loop.** A validator ran the guard on every pair while the author wrote. A refused pair had to be
  rewritten, never excused, so every reference lies inside what the app can deliver. The validator also rejected a
  6-word overlap with dev, agent36 or the prompts and an 8-word overlap between rows. The assembler dropped 29 rows
  sharing a 6-word sequence with the sealed sets (counts only).
- **Style steering.** Wave 1 drifted from real speech. Aggregate counts over the 427 owner dictations (no text read)
  set the wave-2 targets: "like" 23 per 1,000 words (wave 1: 14, wave 2: 20), "you know" 13 (7, 11), a question mark
  in 30% of rows (10%, 28%), 4.3 commas per 100 words (8.3, 4.6), a code or product name in 23% of rows (7%, 17%).
- **Sets.** `v2` = waves 1–2: 8,103 training rows (8,062 after a stricter screen against dev and agent36), 280
  validation, 560 test. `v3` adds wave 3: 10,109 (10,062) training rows, 350 validation, 700 test, of which 140
  are the contrast test. The split is four test and two validation rows per file, by hash of the row id. Inputs run
  from 14 words at p10 to 129 at p90; 18% of training rows are clean inputs that come back unchanged. A
  guard-checked augmentation deletes commas or adds sentence breaks on about a quarter of the inputs.
- **Label audit.** On 324 random training pairs, one judge family (Sonnet) marked 1 harmful and the other (GPT)
  53, 51 of them for a dropped approximator ("kind of fine" → "fine", "like twenty minutes" → "twenty minutes").
  No pair was harmful for both. The rewrite contract treats these words as fillers; whether it should is open.
- **Caveat.** Wave 3 was designed after reading the first student's errors on the authored test, and its
  specification quotes four test rows. Those rows are excluded from every score.

## Students

**Recipe.** MLX on this Mac. The training text is the chat rendering the app sends: the system line
`Polish the dictation.`, the dictation as the user turn, an empty thinking block, then the polished text. The loss
covers the answer and the end-of-turn token only. One pass over the screened rows in length-bucketed batches (at
most 32 rows inside a padded-token budget), Adam, 3% warm-up, cosine decay to 10%: either LoRA rank 32 on every linear
layer at 2e-4, or all weights at 2e-5. Export is the llama.cpp converter and Q8_0; on 20 rows the GGUF and MLX gave
the same greedy outputs, for a LoRA merge and for a full fine-tune. Latency below is llama.cpp without speculation;
training minutes count optimizer steps and rise when other jobs share the GPU.

| base, method, data, epochs | train min | valid loss | dev delivered C/M/J/P | agent36 raw/del | authored test (556) | contrast test (140) | p50 / p95 ms | GiB |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 0.6B lora, wave 2 only, 1 | 1.19 | 0.03599 | 56/71/56/21 | 30/31 | — | — | 69 / 328 | 0.75 |
| 0.6B lora, half of v2, 1 | 1.34 | 0.03450 | 59/69/59/23 | 31/31 | — | — | 68 / 320 | 0.75 |
| 0.6B lora, v2, 1 | 6.50 | 0.03179 | 61/72/61/25 | 31/31 | 366 | 68 | 70 / 329 | 0.75 |
| 0.6B lora, v2, 2 | 10.37 | 0.02871 | 59/70/59/24 | 31/31 | 362 | — | 68 / 322 | 0.75 |
| 0.6B lora, v2, 3 | 22.21 | 0.03210 | 61/71/61/25 | 31/31 | 360 | — | 70 / 331 | 0.75 |
| 0.6B full, v2, 1 | 4.42 | 0.02785 | 61/71/61/25 | 31/31 | 377 | 72 | 70 / 328 | 0.75 |
| 0.6B lora, v3, 1 | 16.45 | 0.02979 | 60/70/60/24 | 31/31 | 367 | 75 | 70 / 332 | 0.75 |
| 0.6B full, v3, 1 | 10.99 | 0.02787 | 62/72/62/26 | 32/31 | 370 | 78 | 70 / 330 | 0.75 |
| 0.6B full, v3, second seed, 1 | 9.85 | 0.02695 | 62/72/62/26 | 32/31 | 377 | 80 | 68 / 325 | 0.75 |
| 0.6B full, v3 + raw-style copies, 1 | 3.60 | 0.02820 | 62/72/62/26 | 31/31 | 383 | 79 | 69 / 324 | 0.75 |
| 1.7B lora, v2, 1 | 9.90 | 0.02717 | 61/72/61/25 | 31/31 | 364 | 74 | 106 / 490 | 2.02 |
| 1.7B full, v3, 1 | 16.51 | 0.02366 | 64/72/64/28 | 31/31 | 376 | 83 | 101 / 479 | 2.02 |
| 1.7B full, v3 + raw-style copies, 1 | 20.35 | 0.02405 | 63/72/63/27 | 32/32 | 382 | 78 | 105 / 494 | 2.02 |

- **Size is not the lever at LoRA rank 32, full fine-tuning is.** The 1.7B LoRA student equals the 0.6B one (364
  and 366 on the authored test). Updating all weights of the 0.6B lowers the validation loss from 0.0318 to 0.0279
  and adds 11 exact matches in 4.4 training minutes.
- **One epoch is enough.** A second and third LoRA epoch do not raise the authored-test score (366, 362, 360).
- **More data helps slowly.** Dev delivered joint: wave 2 alone 56, half of `v2` 59, all of `v2` 61.
- **Seed noise.** A second seed of the 0.6B `v3` recipe repeats the dev score and moves the authored test from 370
  to 377, the contrast test from 78 to 80, the owner rewrites delivered from 285 to 296 and confirmed harm from 3
  to 2. Differences of that size between arms are not findings.
- **Wave 3 buys fidelity, not exact matches.** On the 0.6B full fine-tune it moves the contrast test from 72 to 78
  and 80 (two seeds), the share of owner rewrites the guard accepts from 81% to 84% and 87%, and confirmed harm
  from 5 to 3 and 2. The authored-test score stays inside seed noise (377 before, 370 and 377 after).
- **In the app's runtime.** `voiceour-bench polish --chat <student prompt> --model <student GGUF> --ctx 4096`
  reproduces the llama.cpp outputs on all 72 dev cases. Dev p50/p95 with the default n2-m24
  drafts: 43.8/130.2 ms for the 0.6B (`v3`) and 70.5/204.6 ms for the 1.7B, deterministic, load about 200 ms, peak
  footprint 344 MB for the 0.6B. Longer drafts suit a model that copies most of its input: n2-m48 gives 31.9/102 ms
  and 49.6/159.3 ms, n2-m96 30.1/102 ms and 47/160.5 ms; without drafts the 0.6B takes 64.4/226.6 ms. Outputs are
  identical in every setting. On llama.cpp, short n-gram drafts take the raw-style 0.6B from 60.3/310.9 to
  25.3/80.1 ms and the 1.7B from 90.6/466.9 to 38.5/119.4 ms, also with identical outputs.
- **Files.** `~/polish-lab/q4/final/` holds the adopted Q8_0 GGUF, `voiceour-polish-1.7b-v3-q8_0.gguf` (sha256
  `65c558f5…`). The other files of this record were deleted on the owner's decision on 2026-12-13, with these
  checksums: `voiceour-polish-0.6b-v3-q8_0.gguf` (`fe7e348a…`), the raw-style variants
  `voiceour-polish-1.7b-v3lc-q8_0.gguf` (`72987e08…`; 71.1/207.7 ms and identical outputs in the app's runtime)
  and `voiceour-polish-0.6b-v3lc-q8_0.gguf` (`9c699aae…`), and `voiceour-polish-0.6b-v2-q8_0.gguf`
  (`29e181d5…`). All use [`polish-s1-q3-student.json`](../bench/polish/prompts/polish-s1-q3-student.json). To run
  the adopted file in the app, set `VOICEOUR_POLISH_MODEL` to the GGUF and `VOICEOUR_POLISH_PROMPT` to that file
  ([environment seams](../docs/runtime.md#environment-seams)).
- **Not trained.** Qwen3.5 bases (MLX trains their recurrent layers at about 300 tokens per second, a tenth of
  Qwen3-0.6B), a Qwen3-4B student, and Gemma 4 E4B: after one training step its weights reloaded exactly, but MLX
  and the GGUF agreed on only 7 of 20 outputs, so the export is unproven.

**Public sample.** Kanso input is lower-case and unpunctuated, unlike the recognizer's text the students learned on:

| model | raw exact % | raw WER % | delivered exact % | delivered WER % | guard accepted of 600 |
| --- | ---: | ---: | ---: | ---: | ---: |
| unchanged input | 24.2 | 28.3 | 24.2 | 28.3 | — |
| Qwen3-14B, prompted | 53.0 | 7.8 | 49.0 | 11.3 | 526 |
| Qwen3-4B, prompted | 58.2 | 6.9 | 50.2 | 13.1 | 482 |
| Gemma 4 E4B, prompted | 52.8 | 8.8 | 47.5 | 12.3 | 538 |
| Superwhisper S1-mini | 66.0 | 3.9 | 48.3 | 13.9 | 437 |
| Spokenly cleanup-1 | 66.2 | 4.4 | 50.7 | 12.8 | 453 |
| Utter quality v2 | 63.7 | 4.5 | 48.2 | 14.3 | 426 |
| Muesli cleanup v12 | 58.2 | 9.7 | 44.2 | 16.6 | 454 |
| Student 0.6B LoRA, v2 | 45.3 | 12.3 | 42.5 | 14.5 | 551 |
| Student 0.6B full, v2 | 44.3 | 12.8 | 41.8 | 14.7 | 552 |
| Student 0.6B full, v3 | 45.0 | 12.8 | 42.2 | 14.6 | 557 |
| Student 0.6B full, v3 + raw-style | 52.8 | 9.6 | 48.8 | 12.2 | 540 |
| Student 1.7B full, v3 | 47.5 | 11.0 | 44.7 | 13.1 | 553 |
| Student 1.7B full, v3 + raw-style | 53.7 | 8.6 | 49.0 | 11.5 | 543 |

Before the guard the dictation specialists lead clearly: S1-mini, cleanup-1 and Utter reach a word error rate
of 3.9–4.5%, the prompted models 6.9–8.8% and the plain students 11.0–12.8%. The guard then refuses about a quarter
of the specialists' outputs, and more than half of those equal the Kanso reference: most often a spoken number
that the reference writes in digits, then a question mark the guard does not accept in unpunctuated input. After
the guard every model ends between 11% and 17%. Training copies with lower-case, unpunctuated input (about 880
guard-checked rows) take the 0.6B from 12.8% to 9.6% before the guard and the 1.7B from 11.0% to 8.6%. On the
other sets both variants stay within seed noise of their plain twins, except the 1.7B on the contrast test (78
against 83).

## Judged review

| model | exact match | fine | minor flaw | harm, both judges | harm, one judge | not delivered |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen3-14B, prompted | 202 | 126 | 156 | 5 | 11 | 56 |
| Qwen3-4B, prompted | 202 | 145 | 84 | 3 | 10 | 112 |
| Gemma 4 E4B, prompted | 263 | 168 | 63 | 6 | 6 | 50 |
| Qwen4, 128 experts, prompted | 289 | 135 | 76 | 3 | 9 | 44 |
| Student 0.6B LoRA, v2 | 366 | 99 | 56 | 6 | 12 | 17 |
| Student 0.6B full, v2 | 377 | 119 | 35 | 5 | 8 | 12 |
| Student 0.6B full, v3 | 370 | 124 | 42 | 3 | 9 | 8 |
| Student 0.6B full, v3, second seed | 377 | 122 | 38 | 2 | 7 | 10 |
| Student 0.6B full, v3 + raw-style | 383 | 119 | 31 | 5 | 6 | 12 |
| Student 1.7B full, v3 | 376 | 131 | 29 | 2 | 9 | 9 |
| Student 1.7B full, v3 + raw-style | 382 | 126 | 31 | 1 | 8 | 8 |

The students' confirmed harm sits at the level of the prompted models, with far more exact matches and fewer
minor flaws. Their typical harm is a literal “like” removed as a filler (“the new spec is like the old one”), an
over-wide correction, or a garbled clause; the prompted models' is a wrongly applied correction or a question
turned into a statement. The judges disagree on approximators: GPT-6.3 counts a removed “kind of” or “like twenty”
as harm and Sonnet does not, which is most of the one-judge column.

The harness had replaced GPT-6.3 with Claude Opus 5.5 in nine of the 37 GPT judging sessions. Those 263 items were
judged again by GPT-6.3 before this table was made. No confirmed-harm count changed; the one-judge column rose by
up to five, because Opus alone marked 9 of those items as harm and GPT-6.3 marked 17.

## The guard

**Mutation test.** 50,333 harmful edits of the 11,159 accepted references show what the guard cannot see. Share
of mutants it still accepts:

| mutation | accepted | mutation | accepted |
| --- | ---: | --- | ---: |
| swap two names | 95.2% | drop `not` or `never` | 3.2% |
| drop one occurrence of a repeated content word | 94.6% | drop a list item | 1.8% |
| question mark to period | 20.9% | drop a leading condition | 1.5% |
| drop a content word | 12.8% | drop a trailing clause | 0.7% |
| replace a word with another source word | 12.0% | drop a sentence | 0.5% |
| drop a hedge | 8.9% | drop a paragraph | 0.0% |
| drop `n't` | 4.3% | change a number | 0.0% |

It stops deletions of clauses, sentences and list items and every changed number. It does not see word order, a
word that survives elsewhere, or a loss that a nearby correction cue excuses.

**Changes.** Three changes shipped with replay evidence in
[benchmarks.md](../docs/benchmarks.md#polish-guard-changes--2026-12-13): question openings the data authors kept
hitting, “never mind” as a cue, and a narrower retraction window. The last one came from the judged review: the
0.6B LoRA student twice dropped words before a corrected phrase, and the guard had excused it.

**Rejected.** Two further rules were prototyped and dropped. Refusing a dropped content word whose other
occurrences are more than 25 tokens away would refuse 26 references and 1 of the student's 254 owner deliveries:
the blind spot is rare in practice. Refusing a dropped “like” between a form of *be* and a determiner would refuse
350 references and catch 2 confirmed harms: fillers dominate that position, so only a model can tell them apart.

## Frozen confirmation

| model | held-out raw | held-out delivered | challenge raw | challenge delivered | owner rewrites proposed / delivered |
| --- | --- | --- | --- | --- | ---: |
| Qwen3-14B, prompted (reference) | 43/54/42/15 | 42/56/41/14 | 110/117/107/48 | 98/117/95/36 | 292 / 216 |
| Qwen3-4B, prompted (reference) | 44/51/42/16 | 44/57/43/14 | 107/112/101/41 | 98/117/95/35 | 356 / 175 |
| Gemma 4 E4B, prompted | 51/59/51/21 | 48/60/48/18 | 115/115/110/51 | 102/115/97/38 | 357 / 205 |
| Qwen4 UD-Q4_K_XL, prompted | 45/53/44/17 | 41/55/40/14 | 112/116/109/50 | 99/116/96/37 | 357 / 205 |
| Qwen4, 128 experts, prompted | 42/53/41/14 | 38/55/37/11 | 114/114/108/49 | 100/116/96/38 | 366 / 212 |
| Student 0.6B full, v2 | 49/55/48/21 | 48/56/47/20 | 109/116/105/46 | 96/117/93/34 | 345 / 278 |
| Student 0.6B full, v3 | 48/56/47/20 | 47/56/46/19 | 105/117/102/43 | 95/117/92/33 | 339 / 285 |
| Student 0.6B full, v3 + raw-style | 50/55/49/21 | 48/55/47/19 | 108/116/104/45 | 96/117/93/34 | 344 / 283 |
| Student 1.7B full, v3 | 51/56/50/21 | 49/57/48/19 | 110/116/106/47 | 97/117/94/35 | 340 / 281 |
| Student 1.7B full, v3 + raw-style | 51/55/50/22 | 48/56/47/19 | 111/115/106/47 | 97/117/94/35 | 347 / 280 |

All five students beat both frozen references on the sealed held-out set by 3 to 7 joint cases and stay within
3 of them on the challenge set, with the same challenge meaning score (117). Gemma 4 E4B is level with the 1.7B
student on held-out and leads on challenge, where it also delivers the most meaning failures (115 of 120 pass).
Stock Qwen4 matches the Qwen3-14B. The pruned Qwen4 loses 4 to 6 joint cases on held-out: usage measured on our
own pairs does not carry over.

**How the students were chosen.** A rule written before any student ran on these sets picked the 0.6B arm with
the most exact matches on the authored test. When the `v3` arm showed fewer guard refusals on owner dictations and
fewer confirmed harms, the choice moved to it, before its confirmation result was read; later the order of
criteria was fixed as owner rewrites delivered, then confirmed harm, then exact matches. The 1.7B became the first
choice under three conditions set before its numbers existed (at least 280 owner rewrites delivered, at most three
confirmed harms, identical outputs in the app's runtime). No choice used the two sealed sets; the raw-style 1.7B
variant ran on them once, after its role as a variant beside the first choice was fixed.

A second seed of the chosen 0.6B recipe, trained afterwards, delivers 296 owner rewrites against 285. The leads
that separated the 0.6B arms (285 against 278 and 283) are therefore inside run-to-run noise: the students are
equivalent on that count, and the choice among the 0.6B arms is a convention. Their lead over every prompted
model (175–216) is far outside it.

**Owner dictations**, 427 rows, counts only. “Proposed” is a changed output, “delivered” one the guard accepted.
Fillers are per 1,000 words of delivered text; the input has 23.2 “like” and 12.8 “you know”.

| model | proposed | delivered | accepted share | “like” | “you know” |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen3-14B, prompted | 292 | 216 | 74% | 16.2 | 5.8 |
| Qwen3-4B, prompted | 356 | 175 | 49% | 19.3 | 8.4 |
| Gemma 4 E4B, prompted | 357 | 205 | 57% | 17.3 | 7.6 |
| Qwen4 UD-Q4_K_XL, prompted | 357 | 205 | 57% | 14.7 | 7.0 |
| Qwen4, 128 experts, prompted | 366 | 212 | 58% | 15.3 | 7.6 |
| Student 0.6B full, v2 | 345 | 278 | 81% | 10.7 | 4.0 |
| Student 0.6B full, v3 | 339 | 285 | 84% | 10.7 | 2.7 |
| Student 0.6B full, v3, second seed | 340 | 296 | 87% | 10.4 | 1.9 |
| Student 0.6B full, v3 + raw-style | 344 | 283 | 82% | 10.2 | 3.8 |
| Student 1.7B full, v3 | 340 | 281 | 83% | 10.3 | 3.7 |
| Student 1.7B full, v3 + raw-style | 347 | 280 | 81% | 10.5 | 4.2 |

## Limits

- One Mac and one pass per quality arm; one recipe has a second seed. A difference of one or two cases on the
  72-case dev set is noise, and so are seven rows on the authored test and eleven owner rewrites.
- Every set except the owner counts and Kanso is synthetic. The authored and contrast tests share authors and style
  with the training data. Wave 3 was steered by errors seen on the authored test.
- The judges are models, not people. Nobody has rated the owner dictations; a blind review page is prepared.
- The owner counts say how often a rewrite is delivered, not whether it is right. The guard is heuristic: about
  one delivered rewrite in a hundred on the authored test still carries a confirmed harm, for every model.
- The students learned English recognizer text with punctuation; one variant also saw lower-case, unpunctuated copies.
- Not run: Qwen4 layer removal and task-calibrated requantization, a Qwen3-4B or Gemma student, MiniCPM5,
  Nanbeige 4.3 and LFM2.5.

## Open items

- **Owner decisions.** Adopt a student as the model the prototype is run with (`VOICEOUR_POLISH_MODEL` and
  `VOICEOUR_POLISH_PROMPT` point at the files; `PolishPrompt.builtin` is unchanged). Publish or not, after reading
  the providers' terms for model-written training data. Keep or drop “kind of” before an adjective and “like”
  before a number: one judge family counts their removal as harm.
- **Blind review.** `bench/polish/blind_review.py` pages over 60 owner dictations are prepared in the lab for the
  1.7B and the 0.6B student against the prompted 14B. A person's ratings are the missing evidence.
- **Drafting.** 48-token drafts give identical dev outputs and are faster for both students and both prompted
  Qwen3 models: the students as above, the Qwen3-14B 332/1,177 → 319/1,013 ms, the Qwen3-4B 158/541 → 156/507 ms.
  The upstream setting (n 3, m 8) is slower than the default in the in-house runner (494/1,359 and 234/640 ms);
  the reason was not investigated. The sidecar's default of 24 is unchanged.
- **Literal look-alikes.** The remaining harms are a literal “like” or “you know” removed as a filler. More
  contrast data or a larger student are the levers; a guard rule is not.
- **Other runtimes.** Gemma 4 E4B is the best prompted model and needs upstream llama.cpp; a fine-tune of it was
  not trained.
