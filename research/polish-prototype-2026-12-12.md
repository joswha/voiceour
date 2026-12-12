# Local polish prototype — prompted Qwen3 behind a deterministic guard, 2026-12-12

Question: can a prompted local model on this Mac give Typeless-style cleanup of a finished dictation — fillers,
spoken corrections, question repair, lists, paragraphs, tightening — fast enough to wait for, and can a
deterministic check stop it from changing what was said? The answer became an opt-in development seam:
[docs/text-pipeline.md › Polish](../docs/text-pipeline.md#polish) owns its contract and
[docs/asr.md](../docs/asr.md#asr-sidecar-protocol) the sidecar request. This record holds the evidence.

Setup: one Apple M5 Ultra Mac Studio, 96 GB, macOS 27.3 (26C60), AC power; every model run held
`flock /tmp/voiceour-gpu.lock`. Runner: `voiceour-bench polish --chat <prompt> --ctx 4096`, the same `Vendor/qwen3`
code the sidecar links: greedy, n-gram drafts n2-m24, KV prefix reuse, four threads, Metal. The lab lived in
`~/polish-lab/poc` (models, prompt rounds, raw rows, private runs). The repository keeps the dev cases and scorer
([`bench/polish/braindump.py`](../bench/polish/braindump.py)), the two frozen prompts
([`bench/polish/prompts/`](../bench/polish/prompts/)), the guard (`Sources/VoiceCore/PolishGuard.swift`) and the
curated numbers ([`benchmarks/results/20261212-polish-prototype.json`](../benchmarks/results/20261212-polish-prototype.json)).
No live dictation was run.

## Verdicts

| question | answer |
| --- | --- |
| Default | Qwen3-14B Q8_0 with `polish-1`, behind the guard. Delivered joint pass 61/72 on dev, 41/60 on the sealed held-out set and 94/120 on the frozen challenge set; 31/36 agent36 cases. Warm p50 340 ms on dev and 472 ms for 21–60-word owner dictations. |
| Fast alternative | Qwen3-4B-Instruct-2507 Q8_0 with its own `polish-1` file: delivered joint 58/72 on dev, 43/60 on held-out and 94/120 on the challenge set, at 0.5–0.6 of the 14B's latency. The guard refuses half of its rewrites of owner dictations (181/356) against a quarter for the 14B (76/292). |
| Remote | Claude Haiku 5.5 scored within a few cases of the local models on the synthetic sets; with a prompt written for it, it led on held-out (46 vs 41 delivered joint). Its p50 was 0.7–1.8 s and its slowest requests took about 120 s. It saw synthetic text only and is not wired into the app. |
| Guard | Accepts 71/72 dev references and none of 78 harmful dev outputs. It also refuses good rewrites: on the challenge set it lowers the 14B's joint pass from 107 to 94. |
| "Instant" | Not with a prompted instruct model: the 14B takes 0.3–1.8 s p50 by length. Spokenly's 0.6B fine-tune runs the 155-word agent36 case in 241 ms here, so a distilled small student is the path below 100 ms. |

## Sets and scores

- **dev**: [`braindump-dev.jsonl`](../bench/polish/cases/braindump-dev.jsonl), 72 cases in 36 contrastive pairs with
  78 outputs written to be harmful, written for this work. `braindump.py score` reports cleanup (C), meaning (M),
  joint (J, both) and pairs with both cases joint (P). Every prompt and guard decision used it.
- **agent36**: the 36 hand cases of [the 2026-11-21 record](polish-2026-11-21.md), scored by `polishlab.py`. Used
  for selection.
- **held-out**: 60 cases in 30 pairs with 114 harmful outputs (10–242 words, median 35), sealed before the first
  model run, sharing no 6-gram with dev or agent36. Scored once, after the freeze.
- **challenge**: the frozen synthetic 120-row, 60-pair confirmation set from the 2026-11-22 work, with its own
  scorer (C/M/J/P as above, P over 60 pairs). Scored once, after the freeze.
- **owner dictations**: 427 of the 500 History rows (at least 8 words, at most 6,000 characters, at least 90%
  ASCII; median 37 words, p90 107, max 610). Local scripts printed counts only; no text was read or sent.

**Delivered** is the model's output when the guard accepts it and the input otherwise, as in the app.

## Speed on the M5 Ultra

Spokenly `cleanup-1` Q8_0 (0.6B) on agent36, the [2026-11-21](polish-2026-11-21.md#runtime-screen) protocol (two
warm-ups, three repetitions, forward and reverse pass). Outputs matched across every setting.

| setting | p50 ms | p95 ms | G01 ms | G02 (155 words) ms | M4 Pro ÷ M5 Ultra, p50 / G02 |
| --- | ---: | ---: | ---: | ---: | ---: |
| n2-m24 (default) | 43.3 | 131.9 | 155.7 | 241.2 | — |
| n2-m8 | 54.7 | 129.3 | 286.1 | 435.3 | 1.10 / 1.16 |
| no drafts | 51.7 | 105.5 | 314.4 | 478.1 | 1.70 / 2.12 |

Qwen3 Q8_0 without drafts, eight prose prompts of 32–228 words. Disabling Metal residency
(`GGML_METAL_NO_RESIDENCY=1`) changed the 4B's prefill and decode rates by under 1%.

| model | decode tok/s | prefill tok/s |
| --- | ---: | ---: |
| Qwen3-1.7B | 267 | 8,431 |
| Qwen3-4B-Instruct-2507 | 150 | 3,841 |
| Qwen3-8B | 95 | 2,771 |
| Qwen3-14B | 56 | 1,625 |
| Qwen3-32B | 27.5 | 740 |

## Ladder and prompt rounds

Each model got a prompt file: a system turn, worked examples, a user template and an assistant prefix that closes
an empty thinking block for the hybrid-thinking models. The first prompt (`polish-v0`) ran on every model; the
rounds then tuned per model on dev. Raw scores, before any guard:

| model | v0 C/M/J/P | tuned round | tuned C/M/J/P | agent36 pass |
| --- | ---: | --- | ---: | ---: |
| Qwen3-1.7B | 38/66/36/7 | — | — | — |
| Qwen3-4B-Instruct-2507 | 48/54/42/14 | r5 | 59/66/55/21 | 32 |
| Qwen3-8B | 45/60/42/13 | r2 | 49/70/48/14 | 31 |
| Qwen3-14B | 52/65/50/18 | r3 | 62/69/60/24 | 35 |
| Qwen3-32B | 48/64/45/16 | r3 | 60/69/59/24 | 30 |

With `polish-v0`, the 4B wrote the poem that an injected dev case asked for and dropped requests such as "Can you"
and "Let's". The rounds added the rule to copy requests rather than act on them; with `polish-1`, both frozen
models keep the meaning of all four dev injection cases. Warm latency on dev, three repetitions, in ms:

| model | p50 | p95 | ≤20 words | 21–60 | 61–120 | >120 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4B r5 | 164 | 567 | 152 | 207 | 341 | 913 |
| 8B r2 | 219 | 725 | 202 | 244 | 399 | 771 |
| 14B r3 | 336 | 1,211 | 316 | 416 | 675 | 1,666 |

n2-m24 drafting beat n2-m8 and no drafts for all three. The 32B decodes at half the 14B's rate without a better
score, and the 8B trailed the 4B on cleanup, so the final round compared 14B and 4B prompt variants. Every variant
below is replayed with the final guard; "owner" counts the 427 private dictations.

| prompt | dev raw C/M/J/P | dev delivered | agent36 raw | agent36 delivered | owner: proposed | refused | delivered |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 14B r3, first frozen | 62/69/60/24 | 60/71/60/24 | 35 | 32 | 314 | 123 | 191 |
| 14B r3k, kept-instruction example | 62/69/60/24 | 60/71/60/24 | 35 | 32 | — | — | — |
| 14B r3m, reply words, requests, case | 60/69/58/22 | 58/71/58/22 | 34 | 31 | 307 | 98 | 209 |
| 14B r3n, softer tightening rule | 62/71/61/25 | 61/72/61/25 | 33 | 30 | 289 | 66 | 223 |
| 14B r3p, r3n without "no" as a reply word | 63/71/62/26 | 62/72/62/26 | 33 | 30 | 291 | 66 | 225 |
| 14B r3q = `polish-1` | 62/71/61/25 | 61/72/61/25 | 34 | 31 | 292 | 76 | 216 |
| 4B r5, first frozen | 59/66/55/21 | 58/71/57/22 | 32 | 32 | 356 | 209 | 147 |
| 4B r5q = `polish-1` | 60/68/57/23 | 59/71/58/23 | 33 | 32 | 356 | 181 | 175 |

Selection rule, fixed before the held-out and challenge runs: the most delivered owner rewrites among 14B prompts
with dev delivered joint ≥ 60, meaning ≥ 71, pairs ≥ 24 and agent36 raw pass ≥ 34. r3n and r3p miss the agent36
bar, r3m the joint bar; r3q beats r3 on delivered rewrites. Selecting on owner counts means those counts are not a
clean confirmation.

## The guard

The model proposes and [the guard](../docs/text-pipeline.md#guard) decides. Its first version (a 10% novelty
ratio) accepted 43 of the 78 harmful dev outputs. The calibrated guard conserves content words in both directions
and adds hard checks for digits and number words, negations, identifiers (exact spelling and case), protected
glossary surfaces, names, question marks against sentence-opening question syntax, requests and clause subjects.
Spoken correction cues excuse a bounded loss before them, and a dropped retraction cue must take the retracted
words with it. Over the corpus of references, harmful outputs and every distinct model output recorded during the
prompt rounds (301 dev, 137 agent36):

| corpus cell | first calibrated | frozen for confirmation | final, after review |
| --- | ---: | ---: | ---: |
| dev references accepted | 71/72 | 71/72 | 71/72 |
| harmful dev outputs accepted | 0/78 | 0/78 | 0/78 |
| dev model outputs: meaning pass, accepted / refused | 215 / 19 | 214 / 20 | 214 / 20 |
| dev model outputs: meaning fail, accepted / refused | 13 / 53 | 13 / 53 | 13 / 53 |
| agent36 model outputs: pass, accepted / refused | 37 / 45 | 58 / 24 | 58 / 24 |
| agent36 model outputs: fail, accepted / refused | 31 / 24 | 31 / 24 | 31 / 24 |

Between the first calibration and the freeze, rounds on the recorded dev and agent36 outputs relaxed the rules for
spoken fillers and the conjunction "cause" ("cuz"), added the retraction rule and tightened the "in the event that"
exception; a relaxation for acronym capitals was rejected. After the confirmation runs, a static review found
14 guard defects, each with a concrete input: an ordinary "no" hiding an unapplied retraction, lower-cased
leading-acronym identifiers (`JSONDecoder`), a substring match of "in the event that", a question mark moved to
another sentence, a question inside quotation marks, shared correction-cue capacity, two quadratic scans, and
smaller rule gaps. All 14 are fixed with regression tests; the 6,000-character worst case fell from 6.0 to 2.2 ms.
The question-placement fix first refused 21 more owner rewrites from the 14B, each with as many question marks as
its source; the final rule allows as many bare question marks (closing no question opening) as the source has. The
final guard changed no verdict on any synthetic set and 3 of the 14B's 427 owner verdicts (8 of the 4B's).

## Frozen confirmation

Outputs come from the frozen runs; verdicts are replays of the final guard.

| arm | set | raw C/M/J/P | delivered C/M/J/P | guard accepted | rewrites delivered / proposed | p50 / p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Qwen3-14B + `polish-1` | dev (72) | 62/71/61/25 | 61/72/61/25 | 71/72 | 30 / 31 | 340 / 1,201 |
| | held-out (60) | 43/54/42/15 | 42/56/41/14 | 57/60 | 24 / 27 | 424 / 1,260 |
| | challenge (120) | 110/117/107/48 | 97/117/94/35 | 104/120 | 45 / 61 | 414 / 557 |
| | agent36 (36) | 34 pass | 31 pass | 32/36 | 19 / 23 | 356 / 1,213 |
| Qwen3-4B-2507 + `polish-1` | dev (72) | 60/68/57/23 | 59/71/58/23 | 69/72 | 33 / 36 | 164 / 555 |
| | held-out (60) | 44/51/42/16 | 44/57/43/14 | 50/60 | 26 / 36 | 221 / 636 |
| | challenge (120) | 107/112/101/41 | 97/117/94/34 | 103/120 | 63 / 80 | 206 / 454 |
| | agent36 (36) | 33 pass | 32 pass | 34/36 | 21 / 23 | 168 / 554 |

- **Meaning versus cleanup.** Delivered meaning reaches 56–57/60 on held-out (raw 51–54) and 117/120 on the
  challenge set (raw 112–117), but a refused rewrite delivers the input, which fails cleanup. The 16 refusals of 14B
  challenge outputs (6 negations, 4 omissions, 3 identifiers, 2 numbers, 1 novelty) cost 13 joint passes net.
- **Owner dictations**, counts only:

| arm | rewrites proposed | delivered | refused | refused by words ≤20 / 21–60 / 61–120 / >120 | p50 / p95 ms ≤20 | 21–60 | 61–120 | >120 |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| Qwen3-14B + `polish-1` | 292 | 216 | 76 | 15/124 / 27/178 / 25/96 / 9/29 | 315 / 467 | 472 / 833 | 963 / 1,660 | 1,757 / 3,692 |
| Qwen3-4B-2507 + `polish-1` | 356 | 175 | 181 | 27/124 / 78/178 / 51/96 / 25/29 | 157 / 246 | 286 / 542 | 593 / 996 | 1,359 / 2,168 |

  The 14B's refusals were 41 omissions, 20 questions, 6 negations, 4 novel words, 4 identifiers and 1 name.
- **Process.** The opt-in sidecar process test with the 14B (`VOICEOUR_POLISH_INTEGRATION=1`) transcribed, polished
  twice and transcribed again in one `voiceour-asr` process. The first polish request loaded the model itself
  (283 ms) and ran for 940 ms, most of it the prompt prefill; the second took 178 ms.

## Remote comparison: Claude Haiku 5.5

A lab arm only: `anthropic/claude-haiku-5-5` at medium effort through the omp harness on the owner's Claude
subscription, one stateless request per case, the same guard. Two prompts: `polish-1` (its examples moved into
the system turn) and `haiku-h1`, a rules-only prompt written for Haiku on dev. Only the synthetic sets were sent;
no owner dictation left the Mac.

| arm | dev delivered | held-out delivered | challenge delivered | agent36 delivered | dev p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Haiku 5.5 + `polish-1` | 59/72/59/24 | 42/56/41/13 | 98/116/94/35 | 34 | 726 / 18,200 |
| Haiku 5.5 + `haiku-h1` | 62/72/62/26 | 46/58/46/17 | 95/116/92/33 | 31 | 1,758 / 85,771 |
| Qwen3-14B + `polish-1` (local) | 61/72/61/25 | 42/56/41/14 | 97/117/94/35 | 31 | 340 / 1,201 |

Raw `haiku-h1` reached 50/60 joint on held-out against the 14B's 42. Over all four sets, 17 of 288 `polish-1`
requests (5.9%) and 37 of 288 `haiku-h1` requests (12.8%) took over 5 s, and 13 and 24 of them over 60 s; the
`haiku-h1` runs sent requests in parallel, which can inflate its times. A remote polisher would also be the app's
third network destination and needs a credential the app does not hold, so it stays a decision for the owner.

## Limits

- One Mac and one OS. The synthetic sets were written by this work and by earlier model-assisted work; no person
  rated any output. Owner counts are guard verdicts, not quality judgments.
- The guard is heuristic, not a proof of meaning: across the corpus it accepted 13 dev outputs that fail the meaning
  check and 31 agent36 outputs that fail their case.
- Prompts tell the model to copy requests, not act on them; injection is still possible, and only the guard's
  word checks stand behind that rule.
- Lists keep their line breaks for every target, terminals included.
- Not measured: live dictation, Escape during a real model request, energy, and a cold start with preload priming.

## Open items

- The owner's blind review of 60 sampled dictations (raw and guarded 14B and 4B) is ready at
  `~/polish-lab/poc/private/review-2026-12-12-final/review.html`; `blind_review.py score` reads its export.
- Distil a 0.6–1.7B student on guard-accepted 14B rewrites to reach the 0.6B model's speed.
- Start the rewrite while the user is still speaking, from the partial transcript.
- Calibrate the guard on rated owner dictations rather than synthetic cases.
- Decide whether memory should keep the polished text, as now, or the text before polish.
