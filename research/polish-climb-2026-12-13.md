# Polish hill climb: a climb set, two data waves, a repair step and two guard variants — 2026-12-13

Question: the [student record](polish-students-2026-12-13.md) of the same morning replaced the prompted Qwen3-14B of
the [polish seam](../docs/text-pipeline.md#polish) by a fine-tuned Qwen3-1.7B. Is that the best that this Mac can
run? This round adopts the student in the owner's app, builds a sharper development metric, screens newer prompted
models and more published dictation-cleanup models, tries other base models and fine-tuning techniques, writes two
more waves of training data against measured failures, and studies what happens after a guard refusal.
[docs/text-pipeline.md › Polish](../docs/text-pipeline.md#polish) owns the seam's contract; this record holds the
evidence. Of its proposals only the repair step landed; nothing else here changes shipping behavior.

Setup: the Mac, the llama.cpp harness, the guard build and the sets of the
[student record](polish-students-2026-12-13.md); the guard is `Sources/VoiceCore/PolishGuard.swift` at `b2267db`.
The lab lives in `~/polish-lab/q4` (plan and pre-registration `R2PLAN.md`, worker contract `LAB2.md`, time log
`NIGHTLOG.md`, worker notes `r2/notes/`, board `r2/board.jsonl`). Worker agents (Claude Sonnet 5.5, Opus 5.5, Fable 5.2
and Haiku 5.5, GPT-6.3, through the existing subscriptions) ran the screens, wrote and audited the data and built the
prototypes; session models were checked afterwards, because the general worker route mixes GPT-6.3 and Claude turns
inside one session. No metered API, no cloud GPU, no live dictation. Owner dictations appear as counts only.
[Results](../benchmarks/results/20261213-polish-climb.json) carry pins and every number below.

## Verdicts

| question | answer |
| --- | --- |
| Is there a better model than the adopted student? | Not measurably. One candidate passes the rule that was written down before the runs: a Qwen3-1.7B on data wave 4, seed 42 (climb 383 against 365, p 0.004). Its single sealed run ties the adopted student: held-out 48 and 48, challenge 94 and 94 delivered joint; owner rewrites delivered 277 against 281. It is the better of two seeds; the other seed scores 368. |
| Do the new data waves help? | On the development sets, yes: wave 5 lifts the 1.7B to climb 380–385 and dev 67–69 on every seed, and the students then cut the owner's own wordy frames (10–12 of 23 dictations with a "what I … is" frame, against 0). On the owner's dictations the guard delivers fewer of their rewrites (251–267 against 281), because a student that cuts more also loses a content word more often and one refusal costs the whole rewrite. Those students fail the owner floor of the rule. |
| What moves the owner's dictations most? | A deterministic **repair after a refusal**: put back the source words that the guard misses and ask the guard again. No model call. Delivered rewrites of the adopted student go from 281 to 333 of 427. A local judge flags a harm in 1 of the 52 added rewrites (13 of 281 before) and prefers the repaired rewrite 17 times against 8 for the unpolished text. The Swift port with exact parity landed on the owner's decision as [Repair](../docs/text-pipeline.md#repair). |
| Newer prompted models | Nineteen more models with the two frozen prompts. One is a new best prompted model: **Gemma 4 31B** (dev 68, climb 371 against 343 for Gemma 4 E4B), at 17.7 GB and 844 ms p50 on llama.cpp. Against the adopted student it is level on climb (33 fixes, 27 breaks, p 0.52); it cuts frames well and edits too many twins that must stay. |
| Published dictation-cleanup models | Thirteen more, with their own prompts: 31–47 delivered joint on dev against 62–69 for the students. Two of them lead on a public benchmark that their authors wrote. |
| Other base models, bigger students, a tagger | None beats Qwen3 at equal size on climb: Granite 4.0-1B 357 against 365, MiniCPM5-1B 338, LFM2.5-350M 337 against 351–355; a Qwen3-4B LoRA 366; a Gemma 4 E2B student 355; a 149M edit tagger 333 at 31 ms. |
| Fine-tuning techniques | Data moved the scores; recipe changes did not. Two epochs and checkpoint averaging give no gain, a higher learning rate and target-as-source pairs lose. Seed noise of the 1.7B recipe is 15 climb cases at equal validation loss, so a single-run comparison proves little. |
| Guard | Two variants were built and measured, none shipped: a positional excuse for wordy frames (accepts more, changes nothing on today's models) and a stricter variant (catches real harms, loses too many good rewrites). |

## Sets and scores

- **dev**, **agent36**, **authored test**, **contrast test**, **held-out**, **challenge**, **owner dictations**,
  **judged review**: as in the [student record](polish-students-2026-12-13.md#sets-and-scores). From this round on,
  dev, the authored test and the contrast test are development sets: an error taxonomy of them steered data wave 4.
- **climb**: 416 new cases in 208 pairs, scored by the dev rubric (`bench/polish/braindump.py`): every positive case
  has a twin that must come back unchanged. Twelve categories: 32 cases each for bullet lists, numbered lists,
  question, paragraphs, disfluency, restraint, verbatim and long mix, 64 each for simplify and correction, 16 each
  for injection and agent prompt. Sixteen
  authors (eight Sonnet 5.5 sessions, eight mixed GPT-6.3 and Opus 5.5 sessions) wrote 13 pairs each without seeing
  any model output; a validator required that each reference passes its own rules and the guard and that each
  planted wrong output fails. Two auditor families (16 GPT-6.3, 16 Sonnet 5.5) then judged every case; the authors
  fixed 230 rule flags, rewrote 10 cases and rejected 44 flags. The person who writes data specifications never read
  a climb case: steering used failure counts per category only. Training rows may not share a six-word sequence
  with it.
- **w4 test**, **w5 test**: 140 and 108 held-back pairs of data waves 4 and 5, exact match.
- **owner clefts**: the 23 owner dictations whose input holds a "what I/we … is" frame; how many a student cuts and
  how many of those rewrites the guard refuses. Counted by a pattern, never read.
- Scores are **delivered** (the output when the guard accepts it, else the input) unless marked raw. C/M/J/P are
  cleanup, meaning, joint and paired joint passes. A paired comparison on climb is a two-sided sign test on the
  cases that one arm passes and the other fails.

## The rule, written before the runs

A candidate replaces the adopted student as the recommendation only if all hold: (1) a Qwen3-architecture file whose
72 dev outputs `voiceour-bench polish` reproduces; (2) climb delivered joint above the adopted student's with paired
p ≤ 0.10; (3) dev delivered joint at least 63 and at least 35 of 36 preservation cases; (4) at least 270 owner
rewrites delivered; (5) at most 3 confirmed harms on the authored test; (6) in-app dev p50 at most 150 ms. Only a
candidate that passes runs once on the sealed sets, and those results never choose.

## Students

Full fine-tunes of Qwen3, one epoch, the recipe of the student record; only the data and the seed change.

| arm | climb C/M/J/P of 416 | paired against adopted (fixes / breaks, p) | dev J of 72 | authored of 556 | contrast of 140 | owner delivered of 427 | owner clefts cut (refused) | confirmed harm |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.7B, data v3, seed 41 (adopted) | 370/402/365/162 | — | 64 | 376 | 83 | 281 | 0 | 2 |
| 1.7B, data v4, seed 41 | 370/403/368/162 | 19 / 16, 0.74 | 67 | 390 | 85 | 291 | 3 (0) | 1 |
| 1.7B, data v4, seed 42 | 385/405/383/177 | 27 / 9, 0.004 | 66 | 385 | 82 | 277 | 2 (0) | 2 |
| 1.7B, data v5, seed 41 | 384/401/380/176 | 27 / 12, 0.024 | 68 | 384 | 85 | 267 | 12 (3) | 2 |
| 1.7B, data v5c, seed 41 | 383/403/380/176 | 24 / 9, 0.014 | 67 | 389 | 82 | 267 | 10 (2) | 2 |
| 1.7B, data v5c, seed 42 | 387/404/385/181 | 29 / 9, 0.002 | 69 | 389 | 78 | 251 | 11 (4) | 2 |
| 0.6B, data v3, seeds 41 and 42 | 356/399/351/147, 358/400/354/151 | — | 62, 62 | 370, 377 | 78, 80 | 285, 296 | 1 (1), — | 3, 2 |
| 0.6B, data v4, seeds 41 and 42 | 371/407/370/165, 372/404/369/163 | 19 / 14, 0.49; 19 / 15, 0.61 | 66, 64 | 372, 383 | 79, 78 | 293 | 3 (1) | 3 |
| 0.6B, data v5, first half of the wave | 373/401/370/166 | 18 / 13, 0.47 | 66 | 375 | 83 | 280 | 9 (2) | 3 |
| 0.6B, data v5c | 373/401/370/167 | 18 / 13, 0.47 | 67 | 374 | 82 | — | — | — |

- **Wave 4 fixed the 0.6B and left the 1.7B to the seed.** The 0.6B gains 15–19 climb cases on both seeds
  (27 fixes / 8 breaks against data v3, p 0.002). The 1.7B scores 368 with one seed and 383 with the other at equal
  validation loss (0.02351 and 0.02352): 20 fixes against 5 breaks between two runs of one recipe. The difference
  sits in one category, wordy frames, where data v4 kept about as many frames as it cut.
- **Wave 5 makes the 1.7B stable** (380, 380, 385 on three runs) and does not move the 0.6B (370): the small model
  attempts the frame cuts and the guard refuses 3–9 of its 32 climb rewrites for a dropped content word.
- **Size is not the limit on these sets.** With data v4 the 0.6B matches the 1.7B's first seed on climb.
- The remaining climb failures of the best run (31): 10 frame cases, 6 literal-text twins edited inside the literal
  text, 3 bullet lists, 3 filler look-alikes, 3–4 long mixes.
- Variants inside the noise or below it (0.6B, climb joint; data v4 gives 369–370): approximators kept 365;
  raw-style copies 366; data v4 without the 373 rows that keep a frame 364; wave 5 without 375 of its keep rows 373.

## Owner dictations

Counts on 427 History rows; no text was read, stored or sent anywhere.

| arm | proposed | delivered | omission refusals | words removed in delivered rewrites | delivered with the repair step |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1.7B v3 (adopted) | 340 | 281 | 32 | 1,253 | 333 |
| 1.7B v4, seed 41 | 339 | 291 | 24 | 1,232 | 332 |
| 1.7B v4, seed 42 | 342 | 277 | 38 | 1,191 | 334 |
| 1.7B v5, seed 41 | 327 | 267 | 35 | 1,410 | 313 |
| 1.7B v5c, seed 41 | 330 | 267 | 39 | 1,374 | 318 |
| 1.7B v5c, seed 42 | 332 | 251 | 51 | 1,123 | 320 |
| 0.6B v4 | 337 | 293 | 20 | — | 332 |
| 0.6B v5, first half of the wave | 328 | 280 | 24 | — | 320 |

- **Frames in the owner's speech.** 62 dictations hold a frame pattern. The frequent one is the request frame: 15
  of the 26 "what … is" frames, 8 of them "what I want / need you to do is"; announcement and topic frames that the guard
  refuses ("what I'm saying is", "when it comes to") do not occur. The guard already accepts the request-frame cut;
  the students did not make it, because data v4 kept 93 such frames and cut 24. Wave 5 cuts them by one rule.
- **More cutting, fewer deliveries.** From the adopted student to the wave-5 students, 9–14 dictations go from
  delivered to unchanged (nearly all of the lost edits are punctuation only or one or two words) and 15–34 go from
  delivered to refused, against 11–12 the other way. The two seed-41 runs deliver more cleanup in fewer
  dictations: deliveries that remove seven or more words rise from 59 to 67 and 70, and the words removed in total
  from 1,253 to 1,374 and 1,410. The seed-42 run loses on both counts (55 and 1,123).
- **The best climb run is the worst here.** Seed 42 on data v5c has the top climb and dev scores and 51 omission
  refusals. Its extra refusals come from deletions of 3–15 words that hold a content word. Climb positives are
  written so that the right cut passes the guard; real speech holds near-repeats and frames with content. The
  climb set does not price that risk, the owner floor does.
- **Judged, indicative only** (the local judge of [Judges](#judges)): harm flags on 13 of the adopted student's
  281 deliveries, 14 of the finalist's 277 and 15 of 267 for data v5c seed 41, all at the judge's false-alarm level.
  Where two deliveries differ, the judge prefers the adopted student 16 times and the finalist 20 times of 137, and
  the adopted student 33 times and the v5c student 26 times of 176; the rest have no consistent preference.

## Frozen confirmation

`ft-q3-1.7b-full-v4-s2` (data v4, seed 42) is the only arm that passes all six criteria: 72 of 72 dev outputs
reproduced by `voiceour-bench polish` at 74.0/228.1 ms p50/p95 with the default drafts and 52.8/171.4 ms with
48-token drafts (the adopted student in the same quiet window: 74.4/223.2 and 53.6/170.5), climb 383, dev 66 with
36 of 36 preservation cases, 277 owner rewrites, 2 confirmed harms. Its one sealed run:

| arm | held-out raw | held-out delivered | challenge raw | challenge delivered |
| --- | --- | --- | --- | --- |
| 1.7B v3 (adopted; the run of the student record) | — | 49/57/48/19 | — | 97/117/94/35 |
| 1.7B v4, seed 42 | 51/57/51/22 | 48/57/48/19 | 109/115/105/46 | 98/116/94/35 |

Delivered joint is equal on both sealed sets. The rule names this arm; the independent sets and the owner counts
show no gain over the adopted student, and it is the better of two seeds. The owner keeps the adopted student: the
file of this arm and the wave-5 file were deleted from the lab after the round, and the results file keeps their
digests. The wave-5 students are not finalists and had no sealed run.

## Training data

- **Error taxonomy.** Every non-exact output of four round-one students on the authored and contrast tests, and
  every rubric failure on dev and agent36, was labelled by hand per diff hunk (217 distinct hunks). The largest
  classes: paragraph break missing, wordy frame kept, literal look-alike removed, list not formed, a statement
  folded into a question. Two classes are contract questions and got no data: a dropped approximator ("kind of",
  "like twenty") and an agreement error left as spoken.
- **Wave 4** (35 files, 2,336 rows; 18 GPT-6.3 authors, 16 Sonnet 5.5, one file by Haiku 5.5): nine phenomena with
  contrast siblings: frames, paragraph breaks, literal text, lists without spoken scaffolding, corrections with other
  cues and whole-sentence retractions, long dictations, comparisons that look like fillers, framed questions that
  need "do", where a question ends. Every row passed the validator with the guard in the loop. A label audit by two
  families dropped 47 rows (Sonnet marked 12 wrong, the GPT route 40, both 9), 7 more overlapped the sealed sets.
  Data v4 = v3 + 2,072 training rows.
- **What wave 4 got wrong.** It told authors to keep a frame whenever the guard refuses its cut, and the validator's
  overlap screens let a long frame occur once in the whole set. Data v4 holds "what I … is" frames 125 times cut and
  233 times kept.
- **Wave 5** (27 files in data v5, 1,734 rows; four late files audited and unused, one failed): one rule for
  frames. An instruction wrapped in "what I want you to do is" becomes the instruction; other clefts of a wish, a
  need, a plan or a view keep subject and verb and lose only the wrapper; clefts of an event stay; no row keeps a
  frame because of a refusal. Plus repeated clauses, literal text, direct questions, long mixes, filler words as
  content, two alternatives that both count. The audit dropped 33 rows, 9 overlapped the sealed sets; 44 older rows
  were relabelled to the rule (373 candidates, audited). Data v5 = v4 + 1,530 training rows.
- **Overlap screens.** A sequence of closed-class words only ("what I need you to do") is exempt from the six-word
  and eight-word screens from wave 5 on: it carries no case content, and without the exemption the trainer's dev
  screen removed 60 of the 65 rows with that frame because one dev case uses it. Data v5 is the strict version, v5c
  the exempt one; both score 380 on climb with seed 41.
- **Guard-aligned self-training, stopped after mining.** The most aggressive student rewrote 3,000 unseen public
  dictations (dictation-to-text, CC-BY-SA-4.0; aawaaz, MIT; inputs only). The guard refused 118 of 1,395 changed
  rows and the repair step turned them into 50 usable pairs: too few to separate from seed noise, on inputs that
  are cleaner and shorter than the owner's speech. No model was trained on them.

## Decoding and the repair step

- A second model after a refusal and a confidence gate on token probabilities do not pay: the gains are a few
  deliveries per set and the gate removes as many good rewrites as harms.
- **Repair** keeps the model's rewrite and reverts only the edit that the guard objects to, with the edits coupled
  to it, then asks the guard again, at most four rounds. Adopted student: dev 64 → 66, contrast 83 → 87, authored 376
  → 377, climb 365 → 367; of 17 refused rewrites on dev and the two tests 13 are repaired (5 correct, 7 acceptable,
  1 disputed). The wave-4 and wave-5 students gain little on the synthetic sets and 41–69 owner deliveries.
- The Swift port (`PolishRepair` with tests, the request wiring, a `repaired` mark on the History record and on bench
  rows) reproduces the prototype on 2,593 refused outputs and 95,212 fuzzed pairs and costs 15–29 ms per 1,000 words.
  It landed the same day on the owner's decision ([Repair](../docs/text-pipeline.md#repair)). On the landed sources
  it matches the prototype on all 3,732 refused outputs of dev, agent36 and the two tests and all 790 of climb, and
  repairs 52 of the adopted student's 59 refused owner rewrites (5 give back the source, 2 name no edit).
- Shape of the repaired text, counted on the landed sources: of the 52 owner repairs, 6 lose a `?` that the rewrite
  added (none has fewer than its source), 3 differ from the source in punctuation and capitals alone, 3 candidates
  held a list and none lost a marker. Over 43 student arms on dev, the two tests and climb, 9 of 648 repairs leave a
  list line without its marker, 190 lose an added `?` and 47 bring a filler back.
- **List rule**, added the same day on the owner's decision: a revert that would delete a list marker at a line
  start, or put a lead-in back behind a list item, ends the repair, and the app delivers the unpolished text. Over
  every measured arm on dev, the two tests and climb it declines 67 of 2,412 repairs: 65 show a lost marker, a new
  line without a marker or a new item that ends in a colon, and the other 2 are one nested list that lost its first
  marker. None of the 298 remaining repairs of a rewrite with a list shows that damage. The adopted student loses no
  repair: dev 66, authored 377, contrast 87, climb 367 and 333 owner deliveries stay. Port and prototype agree on
  all 3,732 and 790 refused outputs and on 45,375 refused fuzzed pairs.
- **Judge evidence on the owner's dictations** (a local model, below its own bar, see [Judges](#judges)): harm flags
  on 13 of the 281 rewrites that the app delivers today and on 1 of the 52 that the repair adds; 37 of the 52 keep a
  flaw the contract removes, against 25 of 281; where the repaired rewrite competes with the unpolished text the
  judge prefers the rewrite 17 times, the text 8 times, neither 27 times.
- Limits of the repair: on climb its meaning failures are literal-text twins refused for a lost name (it restores
  the words, not the exact form), and it cannot rescue a frame cut that lost a content word (it restores the frame).

## The guard

Both variants are prototypes, kept as patches in the lab (`r2/patches/`); neither is landed.

- **Frames**: at a sentence start, a frame built from a closed vocabulary (announcement, request, noun and
  repeated-topic frames, at most 12 tokens, without a negation, number, identifier or name) may be dropped; the
  topic words must come back. Every reference that today's guard accepts stays accepted (13,127 pairs); an invented
  suite passes 101 of 101 cuts (today 38) and refuses 94 of 94 look-alikes; of all model outputs on the public sets
  7 change to accepted, all correct cuts; no climb verdict and no owner count changes; the mutation test is equal;
  3.5 ms per 1,000 words. It closes one hole (a dropped frame word counted as what "scratch that" took back). It is
  a contract-coverage proposal: the frames it frees do not occur in the owner's speech today.
- **Tight**: today's guard lets content-bearing words of its discourse list vanish anywhere ("Make sure the door is
  locked" → "The door is locked" is accepted). Making them droppable only inside a frame catches 12 harms in model
  outputs (7 of them mild) and loses 219 good rewrites, 28 references (26 of them right), one dev case for every
  arm and 2–4 climb cases. Not recommended in this form.
- The mutation test of the student record stands: the guard cannot see word order, one of several occurrences of a
  word, or a loss that a correction cue excuses.

## Judges

- **Judged review** (two cloud judges, a harm counts when both agree): 2 confirmed harms for each 1.7B candidate
  and the adopted student, 1 for data v4 seed 41, 3 for the 0.6B arms, on 556 authored-test deliveries.
- **Label audits** used the same two families: a training row is dropped when either marks it wrong. The GPT route
  is the stricter one (most often for paragraph breaks), and the families rarely agree on a wrong row: 9 of 43 in
  wave 4, none of 33 in wave 5.
- **A local judge** would allow judged counts on the owner's dictations. Calibration set: 28 confirmed harms and 150
  clean deliveries from the judged review. Qwen4-35B-A3B without thinking finds none of the harms at its default
  threshold; with a 256-token thinking budget it finds 18 of 28 at 7 false alarms of 150 (AUC 0.90); averaged with
  a second model 19 of 28 at the 5% cap. The bar written down before (70% at 5%) is not met: with the threshold
  chosen on one half of the items, the judge finds a median 57% of the harms on the other half (5th to 95th
  percentile 43–72%) and breaks the false-alarm cap in 80 of 200 splits. It gives indicative counts only and
  decides nothing.

## Other models

Dev and agent36 chose nothing here; a model ran the standard sets only when it reached the screen's bar.

| prompted model (Q8_0 unless noted) | dev delivered J, 4B prompt / 14B prompt | agent36 delivered | climb J |
| --- | ---: | ---: | ---: |
| Gemma 4 E4B (best of the student record) | 65 / — | 34 | 343 |
| Gemma 4 31B, QAT q4_0 | 68 / 67 | 32 | 371 |
| Qwen3.8-27B, Q4_K_M | 66 / 63 | 34 | — |
| Nemotron 3.5 Bolt E4B | 63 / 59 | 33 | 328 |
| K2-Horizon-3.7B | 63 / — | 34 | 316 |
| K2-Horizon-7B | — / 61 | 32 | — |
| Nemotron 3.5 Bolt E2B | 60 / 57 | 33 | — |
| Spark X2.6 4B | — / 59 | 31 | — |
| gpt-oss 20B | 58 / 56 | 32 | — |
| MiniCPM5-15B-A2.5B | 56 / 58 | 34 | — |
| Granite 4.2 8B | 57 / — | 31 | — |
| Nanbeige 4.3 3B | 52 / 56 | 30 | — |
| Granite 4.2 3B | 52 / — | 33 | — |
| MiniCPM5-2B | 51 / 51 | 28 | — |
| Ministral 3 14B, Ministral 3 8B | 49, 46 / — | 23, 20 | — |
| Granite 4.0 1B, LFM2.5-1.2B, MiniCPM5-1B, LFM2.5-350M | 42, 34, 36, 31 / 39, 37, 34, 34 | 16–24 | — |

- **Gemma 4 31B** fails 1 of the 32 frame positives on climb, where the students fail 10–24, and fails more twins
  that must stay (6 disfluency, 5 literal text, 11 more refused by the guard). On the contrast, w4 and w5 tests it
  matches 49, 67 and 66 references, far below the students, as every prompted model does on sets in the students'
  own style. Latency is a loaded-lane number; no quiet run. The sidecar cannot load it.
- **Published dictation-cleanup models** (13, each with the prompt format of its card): Kanso Satori 47 dev joint
  and 32 agent36 passes, ScribeKey Fast 45 and 27, Kanso Koi 44 and 26, LocalFlow 44, Muesli v15 on LFM3 43,
  Stream-1 43, SpeakoFlow Mini 43, Murmur 2B 43, Muesli v15 2B and 0.8B 41, Halo 41, Stream-1 Mini 39, Herald 31.
  On the 600-case Kanso sample the two BuilderHelm models lead in delivered exact match (56.0% and 55.8% against
  49.0% for the raw-style student) and not in word error rate; model and benchmark share their authors.
- **Public sets** (delivered exact matches and corpus word error rate): VoiceArena, 151 rows: adopted student 36
  and 14.3%, Gemma 4 E4B 37 and 15.2%, Satori 37 and 16.1%, unchanged input 31 and 17.0%. DisfluencySpeech, 250
  rows: 35 and 13.3%, 35 and 13.5%, 68 and 9.3%, 43 and 14.0%. Hasan, 340 rows: 101 and 34.1%, 126 and 31.0%, 111
  and 35.7%, 0 and 50.3%; the raw-style student of the student record leads there with 146 and 29.7%. These
  references normalise numbers, punctuation commands and grammar, which the rewrite contract does not; the students
  are not uniformly best on them, and data wave 4 changes little.
- **Students on other bases** (data v3, the recipe of the student record; climb J, dev J, authored, contrast):
  Qwen3-1.7B 365, 64, 376, 83; Granite 4.0-1B (1.63B parameters) 357, 62, 365, 82; Qwen3-0.6B 351–355, 62, 370–377,
  78–82; MiniCPM5-1B 338, 62, 365, 74; LFM2.5-350M (0.35 GiB) 337, 62, 363, 79. The 350M model is the smallest that
  holds dev 62; it loses 14 climb cases to the 0.6B (7 fixes, 21 breaks, p 0.013).
- **A bigger student**: Qwen3-4B with a rank-128 LoRA (a full fine-tune needs more memory than is safe beside the
  lanes) scores climb 366, dev 64, authored 386, contrast 85 at 254 ms p50: level with the 1.7B full fine-tune.
- **A Gemma student**: Gemma 4 E2B fine-tuned on data v3 scores climb 355, dev 62, authored 382, contrast 85 at
  66 ms p50: level with the Qwen3-0.6B, on an architecture that the sidecar cannot load.
- **An edit tagger**: ModernBERT-base (149M) that tags each word keep or delete and predicts punctuation scores
  climb 333, dev 63, authored 351, contrast 85 at 31 ms p50 and 64 ms p95. It cannot reorder or insert words, so
  lists and framed questions are out of its reach; as a fast first stage it is the open idea of this round.

## Fine-tuning techniques

On the Qwen3-0.6B, against a control on the same data (climb J; paired test where it decides):

| arm | climb J | dev J | authored | result |
| --- | ---: | ---: | ---: | --- |
| control, data v3 | 355 | 61 | 369 | — |
| two epochs, last checkpoint | 354 | 62 | 371 | no gain |
| mean of the last three quarter-epoch checkpoints | 354 | 62 | 377 | no gain |
| every target also as an unchanged pair | 339 | 61 | 375 | worse than three controls, p 0.005–0.043 |
| learning rate 3e-5, data v5c | 358 | 66 | 368 | worse than 370 for 2e-5 (3 fixes, 15 breaks, p 0.008) |
| approximators kept in every target, data v4 | 365 | 65 | 339 | no gain over 370; the references drop them |
| raw-style input copies, data v4 | 366 | 64 | 378 | no gain over 370 |

The literature survey of the round (`r2/discover/D07`, `D08`) ranks more data above more epochs, and that is what
the runs show: wave 4 moved the 0.6B by 15–19 climb cases and wave 5 the 1.7B by another 12, while no recipe change
moved anything up. Not run: on-policy distillation from a larger teacher, hard-negative training, loss-based
cleaning of the pairs, back-translated data, and any technique on the 1.7B.

## Lab engineering

- **Lanes.** Three GPU lanes (main, small, orchestrator) replaced the single lock. A plain `flock` wakes waiters
  in no order (one job waited 36 minutes); a ticket queue by priority starved training for an hour; the final queue
  ages tickets and serves both the aged and the raw order, because waiters that loaded older code would otherwise
  deadlock against new ones. Lane times are not latency results.
- **Memory.** MLX keeps freed buffers without a limit: a 0.6B trainer with 16.5 GB of active memory had a 74 GB
  footprint, and two lanes produced swap storms. A 4 GB cache limit removed them.
- **Disk.** A cleanup line that named a path that never existed left 20.6 GB of optimizer state for each 1.7B run.
- A shell script that is edited in place breaks the shells that run it; shared scripts are replaced atomically.

## Limits

- One Mac, one pass, synthetic sets, model judges, no human rating, no live dictation.
- The finalist is the better of two seeds. The sealed sets are 60 and 120 cases; a tie on them does not exclude a
  small difference in either direction.
- The climb set was written by the model families that write the training data, under specifications by the same
  hand; it was steered by category counts. It rewards cutting and does not price over-cutting on real speech.
- Owner counts measure delivery, not correctness; the local judge that could measure correctness is below its bar.
- Two seeds at most per recipe. The 0.6B wave-5 runs have one seed each.
- Not run: back-translation (the noising model did not finish training in the queues), a student trained on the
  mined pairs, the authored test for Gemma 4 31B, standard sets for the other new prompted models, climb runs of
  the specialist models, the two Hushy models, owner counts for the 0.6B on data v5c, distillation and
  hard-negative techniques.

## Open items

Decisions for the owner, in the order of their effect on real dictations:

1. **The repair step** is landed on the owner's decision. It is the largest measured gain on the owner's dictations
   (281 → 333 delivered) and the only change here that alters what the app delivers; the list rule followed the same
   day. Still open: a mark in the Journal for a repaired rewrite, a switch, and the
   [limits](../docs/text-pipeline.md#repair) of repaired text.
2. **Which student?** Decided: the owner keeps the adopted one. The data-v4 seed-42 arm passes the rule and ties on
   the sealed sets; a wave-5 arm (data v5c, seed 41) cuts the owner's request frames and delivers 14 fewer rewrites,
   318 with the repair step. Their files are deleted; the data and the run configurations stay in the lab.
3. **Approximators**: the contract drops "kind of" before a quantity; a student that keeps them was trained for
   comparison (climb 365, authored 339 against references that drop them).
4. **The frame variant of the guard**: safe by every check here, without effect on today's models and speech.
5. **Publication** stays prepared and not uploaded; the question whether model-written training pairs may be
   published is still unchecked.
