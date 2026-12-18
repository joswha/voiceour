# AgentBench W5: recognition or rendering on the public entity yardstick?

W1–W4 exhausted the separated Tech Sentences sessions without reaching [H1](agentbench-h0.md#decision-and-endpoints). The owner's goals are now three measurable endpoints. This record fixes them and one first trial before any row of the new yardstick is read. Research only: the [shipping model contract](../../README.md#model-and-network-contract) and the [deterministic text stages](../../docs/text-pipeline.md#text-pipeline) stand.

## Endpoints

- **General speech:** raw macro U-WER below 5.00% on the nine natural corpora of the 1,800-row December reference, where shipping Granite scores 5.52% and the best measured 2–3 GB model 5.35%. Confirm on a disjoint draw from the same public test sets before any claim. Report delivered text separately.
- **Jargon:** WER below 5.00% on all 300 [VoiceCodeBench](https://huggingface.co/datasets/besimple-ai/voice-code-bench) recordings at the leaderboard's normalization, and U-WER below 5.00% on each technical dictation cohort. Keep the exact first-use term ladder H1–H4 as its own endpoint. A WER below 5% does not imply H4.
- **State of the art:** more than 1,337 of 1,482 entities recovered and WER below 3.10%, the best values in the [published snapshot](../../docs/benchmarks.md#published-voicecodebench-recovery--2026-12-18). The leaderboard ranks raw model transcripts. Report raw recognizer output and delivered system output separately, and never present a local estimate as an official score.

All three keep the on-device limits: one resident recognizer, at most 1 GB, at most 50 ms and twice the matched incumbent's warm p95 on short dictation. No personal vocabulary, prompt, history or network recognition.

## Yardstick and split

Use dataset revision `bef2824f83ef1c796f3e79731a3b0741708730df`: 300 human recordings of 35–123 s, 85 speakers, 1,482 entities of 26 types, three transcript layers. `acoustic` is the script the speaker reads. `canonical` is the written value software expects and the WER reference. The dataset is test-only: never train a recognizer, a selector or a voice on its audio.

Assign each speaker to `dev` when the first four bytes of SHA-256 of `vcb-split-v1:` plus the speaker ID are divisible by three, otherwise to `sealed`. This gives 91 recordings from 26 speakers with 440 entities, and 209 recordings from 59 speakers with 1,042 entities. Read rows, design rules and tune on `dev` only. Open `sealed` once per frozen candidate, by digest. The incumbent's aggregate scores on all 300 are measured first to check the instrument against its published 10.86% WER. H0 already computed aggregate literal scores on the 55 technical recordings, 41 of them now sealed, and one sealed-free technical row was read while preparing this record.

## Trial

Separate two failures that W1–W4 confounded. A recognizer can mishear the words, or hear them and fail to write the canonical value.

- **B**: shipping Granite Q8_0 raw transcripts, without vocabulary or stages. Also report factory delivery.
- **R**: B's raw text through one deterministic renderer of dictated structure: symbols, casing commands, spelled sequences, numbers, addresses of every kind, and spoken corrections of the form itself. No model, no lookup of benchmark values, no per-recording input. Develop it on `dev` rows and on synthetic round trips from a separate verbalizer.
- **Script ceiling**: the same renderer on the `acoustic` layer. This is perfect verbatim recognition, never a system.

Score pooled WER against `canonical` and entity recovery by two deterministic counts: the exact H0 whole-token match, and a normalized match calibrated against the leaderboard's published per-entity verdicts for other systems on `dev`. Report the calibration agreement on `sealed` without reading rows.

## Decision

R merits product design work only if, on `sealed`, it removes at least 25% of B's word errors and of B's unrecovered entities with no entity lost on more than 1% of opportunities. On general speech it must leave every non-speech control blank, raise no row's normalized edit distance on the 1,800-row reference and add no forbidden hit on either synthetic control set. Charge its time on short dictation: at most 1 ms at p95.

If the script ceiling itself leaves more than 5% WER or 10% of entities on `sealed`, rendering rules are the limit and the next wave must change the grammar. If the ceiling passes and R does not, verbatim recognition is the limit and the next wave trains the recognizer on dictated structure. Either way publish counts, digests and failed gates in [benchmarks](../../docs/benchmarks.md), and keep recordings, transcripts and verdict files out of Git.
