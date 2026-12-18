# AgentBench W6: can synthetic voices teach the recognizer to write what was said?

This record corrects one statement of [W5](agentbench-w5.md) and freezes the confirmation of a trained recognizer before any candidate sees a `sealed` row. Research only: the [shipping model contract](../../README.md#model-and-network-contract) stands.

## Correction to W5

The leaderboard scores VoiceCodeBench WER against the `acoustic` script, not `canonical`. The scorer built for W5 reproduces all 65 published runs exactly only with that reference, the leaderboard's own normalizer and its compound-merging alignment. A transcript equal to the script scores 0% and recovers every entity; a transcript equal to the canonical text scores about 9%. So the jargon and state-of-the-art WER endpoints judge **raw verbatim output**. WER against `canonical` and exact entities judge **delivered text** and stay the W5 renderer's measure. The incumbent's 10.78% in W5's check used the wrong reference and the bench normalizer; its leaderboard WER is 10.56% on `dev` natively. Entity recovery is estimated by the calibrated `recovered` count, which agrees with the official judge on 97.7% of `sealed` decisions of other systems and reads about 25 of 1,482 low. It is never an official score.

## What exploration showed

A throwaway pilot on `dev` trained the upper encoder blocks for six minutes on 4.7 hours of system-voice speech of invented dictation scripts, with a small replay set. Native `dev` WER fell from 10.56% to 5.09% and recovered entities rose from 291 to 307 of 440; general macro U-WER rose by about 0.6 points. The pilot is not a candidate: its carrier sentences imitated five `dev` rows, and the system voices' licence allows personal use only. Its weights are deleted. It justifies this trial and nothing else.

## Frozen design

- **Speech to learn from.** Scripts from an independent generator that writes the dictation script and the canonical text for random values of all 26 entity types, with the writing conventions measured on `dev` and no value or carrier sentence from the benchmark. Sentences naming public software from an independent public universe of names. Voices: only models whose licences permit training a recognizer on the output (LibriTTS and VCTK multi-speaker voices and Kokoro; no system voices). The real technical recordings already used for adaptation in H0 and W1. No VoiceCodeBench audio, script or value.
- **Speech to keep.** Train portions of public general corpora, disjoint from every test reference by split and digest, with the frozen base recognizer as teacher (KL per frame). Labels are not used.
- **Model.** Granite's blocks K–15 with the tied CTC head and the lower blocks frozen. CTC per token on dictated and technical speech. Requantize only changed tensors to Q8_0 and decode natively.
- **Exploration.** K, epochs, learning rate, hours and the replay weight are chosen on `dev` and on the general reference with the floating-point model. Every tried configuration is listed in the record. Then one candidate is frozen by digest.
- **Arms on the same audio.** B: shipping Granite. V: the frozen candidate. V+R: V's raw text through the W5 renderer for delivered text. Raw and delivered text are scored separately.

## Confirmation

Open `sealed` once for the frozen candidate. Report leaderboard WER, canonical WER, exact and `recovered` entities for `dev`, `sealed` and all 300, by entity type and domain.

V merits native product work only if all hold:

- `sealed` leaderboard WER at most 5.00% and at least 40% fewer word errors than B; `recovered` at least 10 points above B's share.
- General speech, native Q8: raw macro U-WER on the nine natural corpora at most 0.10 points above B's, the paired gate passes without a new multiword deletion, and no non-speech control becomes nonblank. Delivered text is reported with the same checks.
- First-use technical dictation: on each earlier technical cohort, exact misses after the factory stages do not exceed B's, and no new forbidden hit appears on either synthetic control set.
- Short dictation: warm p95 of decode plus factory stages at most 1.1 times B's and 50 ms, one resident model, no size change.

A local state-of-the-art estimate needs leaderboard WER below 3.10% and `recovered` above 1,337 on all 300, with `sealed` at least as good as `dev` within sampling error. It must be labelled an estimate: only the leaderboard's judge gives the official entity score. A failed gate is published with its counts. The general endpoint below 5.00% is not expected from this trial; W5's analysis of the reference, recorded with the results, bounds what one on-device recognizer can reach there.
