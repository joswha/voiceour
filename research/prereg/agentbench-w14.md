# AgentBench W14: answer keys on trial, and a compact trio on new recordings

Frozen on 31 December 2026. Two separate tests share this record. Part A asks
what the public transcripts of about 120 recognizers say about the answer keys
of the Open ASR Leaderboard. Part B reads new recordings once with a system under
1 GB. This is research. It changes nothing in the app, whose recognizer
[README](../../README.md#model-and-network-contract) owns. Results go to
[benchmarks](../../docs/benchmarks.md).

## Part A: public transcripts, second half

### Question

A benchmark key is a transcript with errors. When the recognizers of a
leaderboard differ by tenths of a point, who decides their order: their errors or
the key's? The mean distance of a recognizer to all others needs no key. We test
whether that distance orders recognizers better than a flawed key, whether the
crowd finds the errors of a key, who is paid for them, and how far small
committees go.

### Data

- Transcripts that the leaderboard publishes in its bucket
  `hf-audio/asr_leaderboard_h200`: 144 runs of 122 different single models and
  some ensembles, on LibriSpeech clean and other, AMI, GigaSpeech, SPGISpeech,
  Earnings22 and VoxPopuli. Fetched on 30 December 2026. We use the leaderboard's
  own normalizer and word scorer, commit `bb38efd2f1bdac5775baef730cd4d338f4137e42`.
- Corrected keys by Artificial Analysis for a part of VoxPopuli and six calls of
  Earnings22, original keys of the leaderboard, and Rev's transcripts of the same
  calls.
- Error rates of 42 single models on the leaderboard's private recordings, read
  from its page on 30 December 2026.

**Halves.** Whole speakers, meeting series, sessions, calls and recordings were
split by a hash before anything was counted. Everything below was found and tuned
on the first half. The second half has not been scored by anyone here. For the
corrected keys the second half is the closed half of
[W11](agentbench-w11.md): 314 VoxPopuli clips and three calls. Systems of W11 read
those recordings once in December; for this test we use only other people's
published transcripts and keys, and print totals.

### Choices already made

Rosters, committees, pairs, thresholds and definitions come from files written on
the first half. A program refuses to open the second half unless the pushed copy
of this file names the digest of a lock file that pins every program, list and
input:

`confirm-lock.json` sha256 `45d6182ae4dec664f7b0524a1be701eda21eb1e8ddabf166bffe8de8dffb966a`

Each program runs once. If a program stops for a technical reason, the fault is
mended without looking at results, and the mending is reported. A trial with a
mock second half, made of first-half data, gave the first-half numbers again.

### Gates

Intervals are 95%, from at least 2,000 draws of whole clusters, paired. "Crowd"
is the mean word distance to all other single models. "Corrected" is the key by
Artificial Analysis.

| Gate | Measure and rule | First half |
| --- | --- | --- |
| A1 | 99 models below 5%, VoxPopuli: rank correlation with the corrected key, crowd minus official key, at least +0.50 and interval above zero | +0.96 (0.79 to 1.09) |
| A2 | 47 better models, Earnings22: rank correlation with the corrected key, crowd minus Rev's key, above zero on the three new calls, and interval above zero on all six | +0.37 (0.17 to 0.55) |
| A3a | 42 models: rank correlation with the private error rates, crowd minus public key, mean of five sets, at least +0.04 and interval above zero | +0.10 (0.08 to 0.11) |
| A3b | The crowd is ahead on at least four of these five sets | 5 of 5 |
| B1 | Places where 80% of the crowd has one and the same other wording, per 100 key words: GigaSpeech at least 2.0 and four times LibriSpeech clean, interval of the difference above zero | 2.87 and 0.42 |
| B2 | Words of the original VoxPopuli key that half of the crowd contradicts with one voice: precision at least 0.85 and recall at least 0.75 against the corrected key | 0.92 and 0.85 |
| B3 | Place of the original key among the models by crowd distance at least 25 places behind that of the corrected key, interval above zero | 77 places (66 to 84) |
| B4 | At least 30 models beat a perfect transcript under the original key | 61 of 122 |
| C1 | 61 better VoxPopuli models: spread of credit over spread of true errors above 1; original key against truth below 0.30; random damage of 6% keeps the correlation above 0.95 | 1.55; −0.29; 0.997 |
| C2 | Rate of writing the key's errors against ranks gained under that key, median of six sets, at least 0.40, interval above zero | 0.60 (0.50 to 0.61) |
| C3 | The same rate, correlation between sets, median above zero with its interval | 0.28 (0.17 to 0.33) |
| C4 | The formula of the credit rule, with first-half values, predicts the correlation of C1 within 0.25 | predicts −0.18 |
| D1 | Mean of AMI, Earnings22, GigaSpeech, SPGISpeech and VoxPopuli, corrected keys where they exist: a frozen vote of three models with 5.0 billion parameters beats its best member and the best single model, intervals below zero | −0.25 expected |
| D2 | A vote of three permissively licensed models with 1.9 billion parameters beats their strongest member, interval below zero | −0.31 expected |
| D3 | A vote of five permissively licensed models with 3 billion parameters beats the best single model, interval below zero | −0.13 expected |
| D4 | The vote of D1 against the published ensemble with 20.4 billion parameters: whole interval within 0.15 points | +0.05 expected |
| D5 | Wrong key, wrong winner: the vote chosen with the original VoxPopuli key beats that key's best model under it, and loses to the corrected key's best model under the corrected key | both |
| E1 | As a third reader beside two fixed models, Moonshine small (140 million parameters) gains more than Qwen3-ASR 1.7B, interval above zero | +0.11 (0.04 to 0.17) |
| E2 | Moonshine small gains at least 0.05 points over the first model alone, interval above zero | +0.19 (0.08 to 0.27) |
| F1 | On corrected VoxPopuli the vote of all single models is worth 1.7 to 2.8 independent voters | 2.19 |
| F2 | Errors correlate more within a model family than between families, on GigaSpeech and SPGISpeech | +0.13 and +0.15 |

Everything else in the programs' output is reported and decides nothing. A claim
whose gate fails is withdrawn or stated as failed. There is no summary score.

### Known limits

AMI has two meeting series in each half and Earnings22 three calls. The
corrected keys are the work of people whose method is only partly documented, and
we do not know whether they looked at recognizers. Recognizers share training
data, so the crowd shares errors. The private scores belong to 42 models only.

### A test that has already failed

The transcripts of the leaderboard's multilingual bucket (28 sets, 14 languages
besides English) were opened in one step on 31 December with a written plan:
within a language, does the crowd distance on one set predict the order on
another set better than that set's key does? It does not. The mean difference
over 36 pairs of sets in ten languages is −0.001 (−0.027 to +0.021), with
correlations of 0.735 and 0.737. The crowd is as good as the keys there, without
using one, but not better.

## Part B: a compact trio on new general speech

### Systems

| | |
| --- | --- |
| P | The pair of [W11](agentbench-w11.md): two recognizers and a small language model, 880 MB when packed |
| M | [Moonshine streaming small](https://huggingface.co/moonshine-ai/moonshine-streaming-small) in 6 bits, 116 MB |
| **T** | P, unless P's second reading and M agree on other words: then those words. The rule is [third_vote.py](../../bench/agentbench/third_vote.py). 996,144,503 bytes together |
| B | Granite Speech 5.0 470M TurboCTC in 8 bits, the app's recognizer |

T was not tuned for this test. M was picked on open data from several third readers
under a size limit; larger readers gained more.

### Recordings

7,715 clips, 12.2 hours, that no system here has read: 1,500 LibriSpeech dev-clean,
1,500 dev-other and 3,000 AMI validation clips from a new draw (seed
`voiceour-independent-general-v2`), and the 1,715 clips of FLEURS, VoxPopuli and
Earnings22 that [W13](agentbench-w13.md) kept closed. The draw leaves out every
clip of W11's test and every speaker and text used for training or development.
All 92 speakers of the new draw also occur in W11's test with other clips.

Digest of the frozen record with every input, program and weight:

`general4/frozen.json` sha256 `1160393b2eac17f577ffa7185ada4f61659751a1270347de5626678983497c70`

### Gates

Word errors by the leaderboard's present scorer. Mean of the four corpora with
careful keys: LibriSpeech clean, LibriSpeech other, AMI and FLEURS.

| Gate | Rule | Expected from open data |
| --- | --- | --- |
| G1 | T minus P, interval below zero | −0.09 (−0.16 to −0.02); power about 70% |
| G2 | T minus B, interval below zero | −0.19 (−0.34 to −0.04) |
| G3 | Mean of nine corpora below 5.00% | 4.28% (3.85 to 4.74) |
| G4 | T drops no more passages of two or more words than it restores, against P | 19 and 82 |

G3 is the goal that the owner set in December. As in W11 it takes the four corpora
of this test, the December rows of GigaSpeech, SPGISpeech and Common Voice, which
are open development data, and corrected VoxPopuli and Earnings22. M has not read
W11's closed recordings, so for these two corpora T counts with P's stored rates.
The same mean by the rules that were in force when W11 was registered (each
split compound is an error) is reported beside it and decides nothing; there we
expect 4.79%.

### Known limits

T needs three recognizers in memory. VoxPopuli and Earnings22 of the new
recordings have only their original keys, which Part A calls into question; they
are reported outside the gates.

## Order

1. Push this file with both digests.
2. Part A: build the second half of the two corrected sets, then run each frozen
   program once.
3. Part B: read P, B and M once each, then open the keys once and score.
4. Publish every gate with its result in [benchmarks](../../docs/benchmarks.md).

## Mends

Written on 31 December 2026 at 00:23, after two technical stops and before any
result existed. No gate, choice or definition changes.

1. **Part A.** We had write-protected the folder of the second half. The program
   that builds the two corrected sets stopped there, and the nine programs stopped
   because their input was missing. None printed or stored a number. The
   protection is gone and each program starts again.
2. **Part B.** P read all 7,715 clips once and ended normally. One character of
   its output was cut in half, and the strict parser stopped on the invalid byte
   before anything was counted. A small program goes on from there with the frozen
   one: the unreadable byte becomes one replacement character, P does not read
   again, then B and M read once. `general4/mend.py` sha256
   `980981362a1b0c036467858fbb8cf9bcad4438ee5bfcd0064f0ed704c3e7357e`, P's output
   sha256 `19f25a8f05ae337efd050547cd562c9a63af3d04f8ef1651842824fc14cc92ea`.
