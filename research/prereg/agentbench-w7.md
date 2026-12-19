# AgentBench W7: do a language model and labelled speech close what verbatim training left?

This record freezes the confirmation of a second trained recognizer and of a fused decoder. It is written before any trained recognizer has seen a `sealed` row: [W6](agentbench-w6.md)'s candidate is frozen by digest and its `sealed` part is unopened, so no `sealed` outcome shaped this design. W6's design and gates stand for its own candidate. Research only: the [shipping model contract](../../README.md#model-and-network-contract) stands.

## What W6's exploration showed

Everything below is the floating-point model's greedy text on `dev` and on the 1,800-row general reference, unless a decoder is named. The stock checkpoint scores 10.59% leaderboard WER on `dev`, recovers 287 of 440 entities and scores 5.537% general macro U-WER.

- **A plateau.** Five of six training mixes land between 4.15% and 4.67% WER and recover 350 to 374 entities; the sixth, held to the base by a replay weight of 0.95, scores 5.23% and 318. More dictation, authored carrier sentences from eight workplace domains, screened voices and sentences naming public software moved neither number.
- **Where the errors are.** Words inside entity spans fall from 42% wrong to 8%. Carrier words stay at 4.2% wrong, where the stock model has 4.0% and the best published runs 2.2%. Five of 27 speakers hold 64 of the 72 errors that separate the best mix from the best published run.
- **General speech.** Every mix raises the macro U-WER, by 0.37 to 1.06 points. The smallest rise came from giving half of the general pool the base's own transcript as CTC target.
- **Technical cohorts.** Raw U-WER rises on all eight under each of the three mixes measured there: the trained recognizer misreads rare technical words that the stock model reads.
- **Untrained tokens.** IBM's checkpoint never trained about 3,300 of the 16,384 rows of the tied CTC projection, among them every capital letter that continues a word except `C`. W6 keeps that projection frozen, so its candidate cannot write `API` or `MongoDB`.
- **Decoder.** Prefix beam search fused with a 4-gram over the recognizer's own tokens, tuned on one half of an instrument and scored on the other, takes the first mix from 4.67% to 4.00% on `dev` and from 350 to 379 entities, and from 6.600% to 5.938% on general speech. It takes the stock model from 5.537% to 5.388% on general speech. At the first mix's setting for each instrument, untuned, it takes W6's candidate from 4.16% to 3.72% on `dev`, from 366 to 377 entities, and from 6.058% to 5.763% on general speech.

## Frozen design

- **Recognizer.** Granite's blocks K–15 and, of the tied CTC projection, only the 26 rows of `bench/agentbench/head_rows.json` (SHA-256 `14aefc66…6b68d`), each started from a trained twin. Every other tensor keeps IBM's bytes, and the export proves it. Only changed tensors are requantized to Q8_0.
- **Speech to learn from, beyond W6's.** Labelled real speech: the train portions of the general pool (`pool.jsonl`, SHA-256 `f12fc32b…83562`) and the accented pool (`accents.jsonl`, SHA-256 `429107b4…f43d`), with the base's transcript corrected by the clip's reference as target, so the base's casing and punctuation stand where the two agree. Dictation scripts whose spoken layer says tool names and letter codes as people do. More sentences naming public software. Voices, licences and exclusions are W6's: no system voice, no VoiceCodeBench audio, script or value, and no clip that shares a digest with a held-out manifest.
- **Speech to keep.** The frozen base recognizer as teacher on general speech, as in W6.
- **Decoder.** `beam.py`: prefix beam search, beam 16, over the 24 most probable tokens of each frame, fused with `tokens.npz` (SHA-256 `563c8c51…bf19`, 186 MB). One setting of the model weight and the word and token bonuses serves all audio, because a recognizer is not told what kind of speech it hears. It is the grid setting with the lowest sum of two ratios on the tuning halves: `dev` leaderboard WER over greedy's, and general macro U-WER over greedy's. Each recognizer gets its own setting by that rule.
- **Exploration.** K, epochs, learning rate, the mix and the replay weight are chosen on `dev`, on the general reference and on the accented check set (`accents-check.jsonl`, SHA-256 `e70f7973…b97d`, 60 speakers outside the pool) with the floating-point model. Every tried configuration is listed in the record. Then one triple is frozen: the weights by digest, the language model by digest, the decoder setting.
- **Arms on the same audio.** B: shipping Granite, native. V7: the candidate's Q8_0 file, native greedy. B+LM and V7+LM: the stock checkpoint's and the candidate's floating-point posteriors through the fused decoder. Each arm's text is also scored after the W5 renderer.

## Confirmation

Open `sealed` once for the frozen triple, for V7, V7+LM and B+LM together. Report leaderboard WER, canonical WER, exact and `recovered` entities for `dev`, `sealed` and all 300, by entity type and domain; general macro U-WER and each corpus; each technical cohort's U-WER, raw and rendered, and its exact misses; the accented check set.

The three endpoints of [W5](agentbench-w5.md#endpoints) are read for each arm:

- **Jargon.** Leaderboard WER below 5.00% on all 300 recordings, and U-WER below 5.00% on each of the eight technical cohorts. The cohorts' references are written text, so the cohort part is read on delivered text, the raw text through the renderer; raw text is reported beside it.
- **State of the art.** Leaderboard WER below 3.10% and `recovered` above 1,337 on all 300, with `sealed` at least as good as `dev` within the 95% interval of a paired resample of recordings. It is a local estimate: only the leaderboard's judge gives the official entity score.
- **General speech.** Raw macro U-WER below 5.00% on the December reference. Only if an arm reaches it is a disjoint draw made from the same nine public test sets, by the December screen's rule with a new seed, and the arm must stay below 5.00% there, paired against B, before any claim.

An endpoint that only V7+LM or B+LM reaches is met **in research decoding**: the fused decoder is Python over the floating-point model, and no claim about the on-device recognizer follows until a native decoder reproduces it within the size and latency limits. The record reports the model's and the language model's bytes together and the search time per second of audio.

V7 merits native product work only if all four of W6's gates hold for it against B: `sealed` leaderboard WER, general speech natively, first-use technical dictation, and short-dictation latency.

The fused decoder merits a native implementation only if, against the greedy text of the same posteriors, all hold for V7+LM:

- `sealed`: at least 10% fewer word errors, and no fewer `recovered` entities.
- General speech: raw macro U-WER not higher, and every non-speech control that greedy leaves blank stays blank.
- Technical cohorts: exact misses after the factory stages do not exceed greedy's on any cohort, and no new forbidden hit appears on either synthetic control set.
- Size: recognizer and language model together under 1 GB.

A failed gate is published with its counts. Expectations, stated before the trial: the leaderboard WER below 5.00% is expected; the state-of-the-art estimate, the technical cohorts below 5.00% and general speech below 5.00% are not. No measured recognizer of any size scores below 5.35% on the December reference, and the fused stock model's 5.39% is the best general number so far.
