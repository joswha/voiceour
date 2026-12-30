# AgentBench W13: a third recognizer breaks the tie

Frozen on 30 December 2026, before any system here had read a recording of this
test. This is research. It changes nothing in the app, whose recognizer
[README](../../README.md#model-and-network-contract) owns. The result goes to
[benchmarks](../../docs/benchmarks.md).

## Question

The [W11 pair](agentbench-w11.md) reads every recording with a transducer and a
Granite specialist, but Granite only judges the transducer's own wordings. Its
own words are lost where the transducer never proposed them. Does one more small
recognizer, used only to break the tie between the two, lower the errors on
general speech?

## Systems

| | |
| --- | --- |
| P | The W11 pair as frozen: five files of 995,765,359 bytes, engine `pinned-11`, `0b58e247…`, arm file `64683281…` |
| B | Shipping Granite in the same native program |
| O | [Cohere Transcribe 2 nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/tree/d99838e261282b5198596c33d7a106ca66230ff0), 456M parameters, Apache-2.0, as published. English, verbatim, greedy, 32-bit floats, PyTorch 2.11.0 on Metal |
| **T** | P after the vote of its Granite specialist and O, by [third_vote.py](../../bench/agentbench/third_vote.py) |

**The rule of T.** Granite's own reading and O are each aligned to P's text. A
place changes only where both have the same other words there. Two of three
readers must agree, and a tie keeps P. Text with spoken structure, which the
research renderer would rewrite, stays as P wrote it. The rule has no score,
threshold or fitted weight.

O has 912 MB in the published 16-bit file. Together with P that is above the
1 GB of W11. T is no candidate for a download, and its speed is not measured
here.

## Known before this record

All of this is open data. December helped to choose P, and the first six rows
helped to choose the rule.

| Open set | P | T | Change (95%) |
| --- | ---: | ---: | --- |
| December, mean of nine, original references | 5.458% | 5.243% | −0.216 (−0.346 to −0.087) |
| The six corpora of this test within December | 5.008% | 4.686% | −0.322 (−0.507 to −0.139) |
| 400 AMI clips held out of the W12 training pass, errors of 5,617 words | 372 | 312 | −1.07 points (−1.28 to −0.61) |
| 300 LibriSpeech clips held out of it, errors of 9,952 | 113 | 97 | −0.16 (−0.28 to −0.06) |
| VoxPopuli, corrected open half, errors of 8,744 | 230 | 217 | −0.15 (−0.28 to −0.02) |
| Earnings22, corrected open half, three calls, errors of 8,112 | 448 | 411 | |
| Dictations, errors of 10,958 | 442 | 434 | |
| Developer requests, values of 440 | 410 | 410 | every text the same |
| Spoken commands right of 2,151 | 1,842 | 1,834 | |

**How the rule was found.** A larger panel of public recognizers was tried
first, with a learned trust in each voter. It gained less than a plain vote and
failed its own gate on synthetic terms. Then seven public readers were each
tried as the one additional voter, in three forms of the vote. O is the smallest of
the seven. Exact scores of O for each change were tried as a threshold in twelve
settings. On December and on the held-out meetings and audiobooks, all were
worse than the plain vote.

## Recordings

Every clip of six public test partitions that this project's current research
has not read, in two halves by whole speakers, sessions, calls or sentences.
**Half A is read here. Half B stays closed for a later system.** No clip was
drawn or chosen: the committed
[qualification.py](../../bench/agentbench/qualification.py) with the index
`9f60f152…` admits it or not.

| Corpus | Half A, clips | Hours | Redrawn groups | Half B, clips |
| --- | ---: | ---: | --- | ---: |
| LibriSpeech clean | 1,128 | 2.08 | 19 speakers | 1,187 |
| LibriSpeech other | 1,330 | 2.24 | 16 speakers | 1,307 |
| AMI, headsets, one second and longer | 3,525 | 3.76 | 9 speakers | 3,347 |
| Earnings22 | 1,152 | 2.15 | 3 calls | 1,065 |
| VoxPopuli | 495 | 1.08 | 233 sessions | 497 |
| FLEURS | 154 | 0.44 | 86 sentences | 153 |
| All | 7,784 | 11.75 | | 7,556 |

- Sources: [the leaderboard's data](https://huggingface.co/datasets/hf-audio/open-asr-leaderboard/tree/de79e57adf9983993bcc72586d7313460825f5eb)
  and [FLEURS](https://huggingface.co/datasets/google/fleurs/tree/70bb2e84b976b7e960aa89f1c648e09c59f894dd).
  Common Voice, GigaSpeech and SPGISpeech need signed terms and are left out.
- **New recordings, but mostly known speakers.** December holds 200 other clips
  of each corpus, with nearly all speakers of LibriSpeech and AMI.
- Older recognizers of this project read these partitions in September and
  November. No study since W6 used them for a choice.
- The index removes clips whose whole text occurs in any registered set, so
  short replies are rare here.
- **The references are the publishers' original texts.** The corrected texts for
  VoxPopuli and Earnings22 are used up. VoxPopuli's original is an edited record
  in the style that Granite was trained on. On 53 clips it was 8.2% wrong.

## Measures and gates

Word errors after the English Whisper normalizer, as in December. The mean gives
each corpus the same weight. Intervals redraw the groups above 10,000 times,
seed 20261230, with the same draws for all systems.

| | Gate |
| --- | --- |
| **Primary** | T minus P on the mean of six: at most −0.10 points, and the 95% interval below zero |
| Second | T minus B on the mean of five without VoxPopuli: the interval below zero. The mean of six is published beside it |
| Third | T drops no more passages of two or more words that P has than it restores |

Reported without a gate: every corpus, the change with each corpus left out, P
against B, T against O and against Granite's own reading, and the clips that get
better or worse.

**Outside comparison.** After the reading, the texts of all [public
runs](https://huggingface.co/buckets/hf-audio/asr_leaderboard_h200) for the same
clips are matched by the publisher's name and the length. All systems are scored
with one normalizer on the clips that all have: over LibriSpeech clean and
other, AMI, VoxPopuli and Earnings22, over the first three, and over AMI alone.
On the open December clips T stood second among 50 runs, second among 100 and
fourth among 132. These places are optimistic for P and T.

**Expected:** T minus P −0.28 (−0.45 to −0.12); T minus B on five −0.30
(−0.60 to 0.00); the mean of six for T 5.0% (4.5 to 5.6).

## Order

1. This text, the rule and its test are pushed. `frozen.json`,
   `93590d623da3d5e55932b2625324a40f52aaed1e7d1608234a5a6b662dfba683`,
   holds the digests of the clips, references, engines, networks and programs.
2. P, B and O each read half A once. A technical failure may be repeated; a
   finished file is never replaced.
3. T is built from the files of P and O. Then the references are opened, once.
4. The public texts are fetched and compared.

No rule, reader, corpus or gate changes after step 1. A miss is published as a
miss.

## What a pass would mean

- That the vote of a third recognizer lowers errors on new recordings of these
  six sources. It would not show a gain on developer requests, where the rule
  leaves nearly every text as it is.
- **Not that general speech is below 5%.** W11 defined that goal on nine
  corpora with corrected references. That test is spent, and no new corrected
  references exist.
- Not that a public model is better or worse in general. The comparison holds
  for these clips and this normalizer.
