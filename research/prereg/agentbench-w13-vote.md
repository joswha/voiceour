# AgentBench W13: how far voting goes on LibriSpeech and AMI

Frozen on 30 December 2026, before any system here had read a recording of this
test. This is research. It changes nothing in the app, whose recognizer
[README](../../README.md#model-and-network-contract) owns. The result goes to
[benchmarks](../../docs/benchmarks.md).

## Question

The [first W13 test](agentbench-w13.md) showed that a third reader lowers the
W11 pair's errors, but no lead over shipping Granite. Two questions follow.

1. Does an equal vote of five recognizers, one of them the pair, make fewer
   errors than every public run on the Open ASR Leaderboard?
2. Does an equal vote of small recognizers alone beat shipping Granite?

## Systems

| | |
| --- | --- |
| P, B, O | As in the [first test](agentbench-w13.md#systems): the W11 pair, shipping Granite, and Cohere Transcribe 2 nano, read here |
| **V** | Five readers: P, B, and the published leaderboard texts of [Granite Speech 4.1 2B](https://huggingface.co/ibm-granite/granite-speech-4.1-2b), [Cohere Transcribe 03-2026](https://huggingface.co/CohereLabs/cohere-transcribe-03-2026) and [MOSS Transcribe preview 2B](https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-preview-2B). The base is P |
| **Small** | Four readers: B, P, P's Granite specialist and O. The base is B |

**The rule** is [equal_vote.py](../../bench/agentbench/equal_vote.py). At a place
of the base text other words win if more readers have them than have the base's
words. A tie keeps the base. No reader has a weight and there is no threshold.
Text with spoken structure stays as P wrote it, in both systems. With P as the
base and two more readers this is the rule of the first test.

Neither system is a candidate for a download. V has about 8 billion parameters.

## Known before this record

All of this is open data: the half A that the first test read, and December. The
members and the bases were chosen on it.

| LibriSpeech clean, other and AMI, mean of three | Half A | December |
| --- | ---: | ---: |
| V | 3.58% | 2.48% |
| Best public run on half A, Cohere Transcribe 03-2026 | 3.99% | 3.07% |
| Small | 4.05% | |
| Shipping Granite | 4.20% | 3.26% |
| P | 4.91% | 3.59% |

- V would be first among 100 public runs on the three sets and first among 133 on
  AMI. V minus the best run is −0.41 points (−0.58 to −0.26).
- **P does not help V here.** The other four alone make 3.55%. P is in V because
  the rule for spoken structure then gives P's text for developer requests, all
  91 open ones.
- The members matter little. Of 495 sets of four voters around P, 352 beat the
  best public run on half A. The set of V was named before these were compared
  and is fifth.
- Small minus shipping Granite is −0.15 points (−0.24 to −0.07) on half A.

**Why only LibriSpeech and AMI.** On 312 open VoxPopuli clips V is first among 77
public runs against the original references and 20th against the [corrected
ones](../../docs/benchmarks.md#agentbench-w11-corrected-references-for-general-speech--2026-12-22).
The original text is an edited record of the speeches, and voting reproduces what
recognizers have learned from such records. A lead against those references would
prove little. Earnings22 has three calls, and FLEURS has no public texts.

## Recordings

The LibriSpeech and AMI clips of half B: 1,187, 1,307 and 3,347 clips, 8.20 hours,
of 21, 17 and 7 speakers. No system here has read them. The clips of VoxPopuli,
Earnings22 and FLEURS in half B stay closed. References are the original ones.

## Order

1. Freeze every digest in one record, then push it with this file and the rule.
2. Read P, B and O once each.
3. Fetch the public texts of all runs for these clips. No clip or run is left out
   by its result. A run counts if it has at least 98% of the clips of each set. A
   clip counts if all systems compared have a text for it.
4. Open the references once and score. Nothing changes afterwards.

## Gates

Word errors after the leaderboard's normalizer, as the mean of the three sets.
Intervals are 95% from 10,000 redraws of speakers, both systems together.

| | Holds when |
| --- | --- |
| **First** | V minus Cohere Transcribe 03-2026, the best public run of half A, is at most −0.15 points with its interval below zero |
| Second | V has fewer errors than every public run on the three sets |
| Third | V has fewer errors than every public run on AMI alone |
| Fourth | Small minus shipping Granite has its interval below zero |

A claim of the best result needs the first three. The fourth is a separate claim.
Reported without a gate: V without P, the change from P to the third reader's vote
of the first test, P minus shipping Granite, every single voter and every set.

**Expected:** V minus the best run −0.4 (−0.6 to −0.2), Small minus shipping
Granite −0.15 (−0.25 to −0.05).

## What a pass does not show

- That one recognizer is that good. V needs five, three of them with two billion
  parameters, and the public texts come from the leaderboard, not from this Mac.
- A lead on other speech, or against corrected references.
- That P helps on general speech.
- An official score. The leaderboard has not scored V.
- Freedom from training overlap. Several publishers trained on the training parts
  of these corpora, and nobody outside can check the test parts.

## Frozen record

`75e5c988680f67bf9dbf8b39ef2f937b3afbd6b59069bca06290a5310900afdf` is the SHA-256
of the record with the digests of the recordings, references, models, engine,
index of public files and code. The rule is `de43af8f…`, the runner `1877a46e…`.
