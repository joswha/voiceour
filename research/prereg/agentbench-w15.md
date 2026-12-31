# AgentBench W15: does it happen again?

Frozen on 31 December 2026, before any recognizer was scored on the texts named
here. [W14](agentbench-w14.md) and the later studies in the
[paper draft](../answer-key/README.md) rest on one key with one correction, that
of VoxPopuli, made by one company. Some of their findings had no plan. This
protocol tests them once more on recordings and keys that other people made. It
is research and changes nothing in the app.

## Part E: a second corpus from the European Parliament

### Recordings and texts

[Europarl-ASR](https://github.com/mllpresearch/Europarl-ASR) (Garcés Díaz-Munío
et al., Interspeech 2021, CC BY 4.0) holds 412 English speeches for development
and test, 16.6 hours, by 21 members of parliament and 12 guests, from 2008 to
2020. Every speech has two texts:

- the **official** record of the parliament, edited for readers;
- a **verbatim** text. The authors of the corpus corrected the official text by
  hand while listening, and published it in 2021. No recognizer released later
  can have touched it. It starts from the official text, so some of its errors
  may remain.

By the leaderboard's own words and scorer the verbatim text has 10.4 word errors
if the official one is the key. That was measured before this protocol. No output
of a recognizer has been compared with either text, and nobody here has read one.
Transcription started before this file was published.

### Recognizers

Of the 122 single models of W14 we take every one that can be read without an
account, that the installed release of `transformers` (5.27.1) or NVIDIA NeMo
loads without code from its repository, whose licence needs no separate agreement
and does not forbid commercial use, and that has at most ten billion parameters.
These are 65. One does not load (Luciole 8B). The others:

- **19 earlier ones**, released by December 2023: wav2vec 2.0 base and large
  (960h, lv60-self, robust), HuBERT large and extra large, data2vec audio base and
  large, wav2vec 2.0 Conformer (relative and rotary positions), Whisper large v3,
  Conformer CTC small and large, FastConformer CTC and transducer large, Parakeet
  CTC and RNNT with 0.6 and 1.1 billion parameters.
- **45 later ones**: Parakeet TDT 1.1B, 0.6B v2 and v3, TDT-CTC 110M and Ultra,
  Canary 180M flash, 1B flash and 1B v2, Nemotron streaming (English and 3.5),
  Whisper large v3 turbo, Distil-Whisper v3.5, TheWhisper turbo, Moonshine base and
  tiny, Moonshine streaming medium, small and tiny, Granite Speech 3.3 (2B and 8B),
  4.0 1B, 4.1 2B, 5.0 2B and 5.0 470M, Voxtral Mini 3B and 4B Realtime,
  Fun-ASR-Nano, GLM-ASR-Nano, VibeVoice ASR, Qwen3-ASR 0.6B and 1.7B, Gemma 4 E2B
  and E4B, MOSS-Transcribe-Diarize, TranscribePsy 250M, TranscribePsy2 250M and
  0.6B, Fluid Speech Pro, Ribbon 1, Rumble 2 Flash, orukqwen 1.7B, Musci-ASR,
  Odesa 1 Mini, aispeech-ASR 1206 and Trelis streaming.

**Accurate** recognizers are those of W14, below 5% word errors by the correction
on the first half of VoxPopuli. 50 of the 64 are.

We run them ourselves with the decoding of their leaderboard entries, in pieces of
at most 26 seconds that are cut at quiet points without looking at a text. Before
that each one transcribes 60 VoxPopuli recordings. If its word errors there
differ from those of its public transcripts by more than one point, or if it
fails for a technical reason, it is left out and named.

### Measures

As in the paper: the leaderboard's normalizer and word scorer, commit
`bb38efd2f1bdac5775baef730cd4d338f4137e42`; **crowd distance**, the mean word
distance to all other recognizers; the **vote of five**, the distance to a text
elected by the five recognizers closest to the crowd, one of a family and none of
the judged recognizer's own. All 412 speeches count together. Intervals are 95%,
from 4,000 redraws of the 33 speakers.

### Predictions

The expected numbers come from the same measures on VoxPopuli with the same 65
recognizers. Those values are in the last column. We expect somewhat weaker
effects here.

| | Prediction and limit | Expected | VoxPopuli |
| --- | --- | --- | --- |
| E1 | Accurate recognizers: rank correlation of the order by the official text with the order by the verbatim text at most 0.50 | 0.0 | −0.21 |
| E2 | The same for crowd distance at least 0.80, and its lead over the official text at least 0.30 with an interval above zero | 0.90 | 0.93 |
| E3 | The same for the vote of five at least 0.90 | 0.96 | 0.99 |
| E4 | Progress is hidden: by the official text the best later recognizer is not significantly better than the best earlier one, and by the verbatim text it is, by at least 0.5 points | +0.2 and −1.3 | +0.15 and −1.72 |
| E5 | Pairs of accurate recognizers: of those that the official text decides, the verbatim text decides at least 20% the other way; of those that crowd distance decides, at most 5% | 40% and 2% | 47% and 1% |
| E6 | Where at least half of the recognizers agree against a word of the official text, the verbatim text has changed that word in at least 80% of the cases | 88% | 92% |
| E7 | The same recognizers profit: errors by the official text minus errors by the verbatim text, over the accurate recognizers, has a rank correlation of at least 0.70 with the same difference on VoxPopuli | 0.85 | |
| E8 | At equal errors by the verbatim text, recognizers that name VoxPopuli as training material have fewer errors by the official text than the others, interval below zero (families redrawn) | −0.9 points | −0.93 |

**Memory or style.** All sessions of these speeches are in VoxPopuli. For 179
speeches at least half of the official words stand in VoxPopuli's training part,
for 77 less than a tenth. None is in its test part.

| | Prediction and limit | Expected |
| --- | --- | --- |
| M1 | The advantage of E8 on the unseen speeches is at least half of that on the seen ones | 0.9 of it |

If M1 holds, the advantage is mostly a style that was learned and not a memory of
these texts. The two groups of speeches differ in other ways too, so this is weak
evidence.

## Part S: one recognizer, two styles

Three recognizers have a switch between verbatim text and edited text: Ribbon 1,
TranscribePsy2 0.6B and Fluid Speech Pro. The edited mode leaves out repeated
words and fillers. Their entries on the leaderboard turn it on for SPGISpeech,
whose key is edited, as the rules of the leaderboard allow. The switch changes
the style and as little as possible of the hearing. We run each recognizer in both
modes, on the 628 VoxPopuli recordings with two keys and on Europarl-ASR.

| | Prediction and limit | Expected |
| --- | --- | --- |
| S1 | VoxPopuli, all three: with the edited mode the word errors by the original key fall, and those by the correction rise | −0.3 and +0.3 points |
| S2 | The same on Europarl-ASR with the official and the verbatim text | −0.4 and +0.4 points |

## Part C: a careless key

[CrowdSpeech](https://github.com/Toloka/CrowdSpeech) (Pavlichenko, Stelmakh and
Ustalov, 2021, CC BY 4.0) holds up to seven transcripts of every recording of
LibriSpeech test-clean and test-other, typed by crowd workers. We make two keys
from them: the majority text of all workers, voted with our public tool, and the
text of one worker drawn at random for each recording. Against the text of the
book the first has 5.3% wrong words on test-clean and 10.5% on test-other, the
second 17.5% and 24.3%. The original VoxPopuli key has 6.3% by the same count.
We know these numbers. No recognizer has been scored with a careless key.

If the amount of errors decided how well a key orders recognizers, these keys
would be worse than the record of the parliament. We expect the opposite, because
the errors of a stranger are not learned by some recognizers and not by others.

| | Prediction and limit | Expected |
| --- | --- | --- |
| C1 | Accurate recognizers with public transcripts of LibriSpeech (78 and 77): rank correlation of the order by the majority text with the order by the book at least 0.85 on both parts | 0.95 |
| C2 | The same for the text of one worker, at least 0.75 on both parts | 0.90 |

## Rules

Every program runs once on complete input. Part C and the VoxPopuli half of part
S can run first, because their transcripts are ready earlier. If a program stops
for a technical reason, the fault is mended without looking at results, and the
mending is reported. A prediction that fails is reported as failed in the paper.
Nothing is tuned afterwards. The programs were tried on invented output.

Digest of the record that names every program, list and input:

`frozen.json` sha256 `be4087c9a3e9e71a9aa5a83ef0a1c5e3e478086433ee6fc907889131ff090fee`

## First addition, 31 December: where to listen

Written after part C was scored and before any recognizer was compared with a text
of Europarl-ASR. **Part C failed**, both C1 and C2: careless keys do disturb the
order. The numbers will be in the [record](../../docs/benchmarks.md).

Afterwards, on the open recordings of VoxPopuli and LibriSpeech, we asked how much
of a flawed key a careful listener must check to repair the order. We corrected
the flawed key only at the places where at least 30% of the recognizers agree on
one alternative, and took there the words of the careful text. The order then
agrees with the order by the whole careful text, with rank correlations of 0.99
on all three keys, instead of −0.03, 0.59 and 0.56 before. The places are 5.3, 4.0
and 6.8 per 100 words. As many places drawn at random give 0.01, 0.65 and 0.72.
That was a search. This is its test, on Europarl-ASR with the official and the
verbatim text:

| | Prediction and limit | Expected |
| --- | --- | --- |
| T1 | The official text, corrected only where at least 30% of the recognizers agree on one alternative, orders the accurate recognizers like the whole verbatim text, with a rank correlation of at least 0.95 | 0.98 |
| T2 | As many places drawn at random give a correlation that is at least 0.30 lower | 0.1 |
| T3 | Those places are at most 15 per 100 words of the official text | 9 |

Digests: `score_where.py` sha256 `95ae276bb2b9546b30d4fb59bb8c9509ac1d1d29f2df98ca21e8b6ba0fde1a7f`,
`where.py` sha256 `8fdc76a775c7a0baa0c8b8e0026990ac22522914ca3be6bbff8b1fcb3fc581fc`.

## Second addition, 31 December: two careful transcripts

Written before any recognizer had read these recordings. Rev has published 16
podcasts ([Rev16](https://github.com/revdotcom/speech-datasets/tree/main/rev16),
16.1 hours) and ten calls of Earnings-22 (11.1 hours) with two transcripts each,
both made by its own transcribers: one verbatim, one lightly edited for readers
(McNamara et al., 2024, CC BY-SA 4.0). By the leaderboard's words the verbatim
text has 11.8 word errors if the edited one is the key. Neither is wrong. The
question is how much the order of recognizers depends on the choice.

We run the recognizers of part E with at most four billion parameters, over the
whole recordings, in pieces of at most 26 seconds cut at quiet points. Both
transcripts are cut into blocks of about a minute, at borders that five
recognizers place. Whole recordings are redrawn.

| | Prediction and limit | Expected |
| --- | --- | --- |
| R1 | Accurate recognizers: the orders by the two transcripts have a rank correlation of at most 0.90 | 0.75 |
| R2 | Of the pairs of accurate recognizers that both transcripts decide, at least 3% are decided in opposite directions | 8% |
| R3 | The three recognizers with a switch: with the edited mode the errors by the edited transcript fall and those by the verbatim one rise, for all three | −2 and +2 points |

Digests: `score_rev.py` sha256 `6b6a3c57e78e91787e42a8c79d9469fd3debb67497ae577d74b8275a306e727a`,
`prepare_rev.py` sha256 `5a18ff3d006f3c68e456790774e00f8937fe1aebc71b41472d001ed2bf9ca857`.

## Third addition, 31 December: five recognizers point the way

Also written before any recognizer was compared with a text of Europarl-ASR. The
test of where to listen uses all recognizers. A person who mends a key would like
to run only a few. On the open recordings we drew five accurate recognizers of
different families, 40 times, and marked every place where at least two of the
five agree on one alternative to the key. A listener who checks only these places
hears 6 to 11% of the words. All accurate recognizers were then ordered by the
mended key. The middle correlation with the order by the careful text was 0.98 on
VoxPopuli (0.88 to 1.00 over the draws), and 0.99 and 1.00 on the two careless
keys of LibriSpeech. The test on Europarl-ASR:

| | Prediction and limit | Expected |
| --- | --- | --- |
| T4 | Five recognizers, at least two agree, 40 draws with fixed seeds: the middle correlation is at least 0.95 and the lowest at least 0.80 | 0.98 and 0.90 |

Digests: `score_few.py` sha256 `1cf75c4cc6eb7f37d8b7f20e5323be4af5148a3f4778958a9875fba667d456b0`,
`few.py` sha256 `b1b1f732b73edbc45821c365640bbac6d11baa91ed689ef1bf4d59637b4a95c5`.

## Fourth addition, 31 December: seven recognizers instead of five

Also written before any recognizer was compared with a text of Europarl-ASR. An
independent recount of the open data confirmed the results above, but it drew other
groups of five and found a bad one: 0.61 on VoxPopuli, far below the lowest of our 40
draws. With 400 draws the middle value for five recognizers is 0.98, and one draw in
twenty lies below 0.85. With seven recognizers, of which at least two agree, the middle
is 0.99 and one draw in twenty lies below 0.95. On the two keys typed by amateurs seven
are safer still (0.99 and 1.00). We will therefore recommend seven. The test:

| | Prediction and limit | Expected |
| --- | --- | --- |
| T5 | Seven recognizers of different families, at least two agree, 100 draws with fixed seeds: the middle correlation is at least 0.97, and 95 of 100 draws are at least 0.90 | 0.99 and 0.95 |

Digests: `score_draws.py` sha256 `f6cc5d89d675ac0a8ad02edced3ce7a642409b64ce3df94eb3ed8608e9ada2ee`,
`draws.py` sha256 `f7f6e1cac8ae19cbbd7b74cdd7887d02d404ecfa96f3fed586aaeeafaa86c946`.

## Fifth addition, 31 December: a named panel, and the level

Also written before any recognizer was compared with a text of Europarl-ASR. The tests
above draw accurate recognizers at random. Somebody who wants to mend a key needs names.
We chose seven by a rule that uses no key and neither VoxPopuli nor Europarl-ASR: of the
recognizers that the `transformers` library loads without an account, with a permissive
licence and at most 2.5 billion parameters, the member of every family that is closest
to all other recognizers on six other sets, and then the seven best families. They are
Musci-ASR (Qwen3-ASR 1.7B), TheWhisper large v3 turbo, Granite Speech 5.0 2B,
MOSS-Transcribe-Diarize, GLM-ASR-Nano, Parakeet TDT 0.6B v3 and Canary 1B v2. On the
open keys the mended order agrees with the careful one at 0.996 (VoxPopuli), 0.994 and
0.998 (LibriSpeech clean and other).

A mended key gives error rates that are too low, by 0.3 to 0.5 points at the median. If
a random tenth of the recordings is checked completely, the mean of what is missing
there can be added to every rate. On the open keys the median error of the level is then
0.0 points, and 90% of the rates lie between −0.45 and +0.29.

| | Prediction and limit | Expected |
| --- | --- | --- |
| T6 | The seven named recognizers, at least two agree: rank correlation of the order by the mended official text with the order by the verbatim text at least 0.95 | 0.99 |
| T7 | After a random tenth of the speeches is checked completely, 90% of the error rates of accurate recognizers by the mended official text are within 0.5 points of those by the verbatim text (400 draws together) | ±0.35 |

Digests: `score_panel.py` sha256 `bee93686c7025377d62a2d3088c037e784381e2e9674d3883214ac4d17e2e64f`,
`fixed.py` sha256 `9169cf58d0e9007f436df5c7b160e501be6bc855a32e7afc7327fba368f95f80`,
`panel7.py` sha256 `fb38823f9cb7461706e01c86d8787013e4b19516f19c6ab734da264d3d7c2cfb`,
`panel7.json` sha256 `a6bfe8818b0ba9dc8782a684f71ecd378adec484c87929b94d8bd99313cff817`.

## Sixth addition, 31 December: an alarm

Also written before any recognizer was compared with a text of Europarl-ASR. Can one see
without a careful text that a key orders recognizers badly? On the open recordings we
compared the order by a key with the order by the vote of five, which needs no key. For
the six flawed keys the rank correlation is 0.02 (record of the parliament), 0.73, 0.67,
0.60 and 0.62 (LibriSpeech typed by crowd workers) and 0.42 (Rev's transcript of three
calls). For the careful texts of the same recordings it is between 0.95 and 0.99, and for
the present keys of AMI, GigaSpeech and SPGISpeech between 0.95 and 0.99 too. That was a
search. A limit of 0.90 separates them. The test:

| | Prediction and limit | Expected |
| --- | --- | --- |
| T8 | Accurate recognizers on Europarl-ASR: the order by the official text agrees with the order by the vote of five at less than 0.90, the whole interval below it, and the order by the verbatim text at 0.90 or more | 0.1 and 0.96 |

An alarm means that somebody should listen. It does not say who is right, and a key whose
style the five recognizers share will not ring.

Digests: `score_alarm.py` sha256 `72d66feea2f784b2850581eed52120893b73c5a94086ba5aeaa69eff010fbeb0`,
`alarm.py` sha256 `d7ae143e56a1bf6eb38ae1728a0310778c10a5c309ec2cc4f7ee77eb9c4839d6`.

## Seventh addition, 31 December: a shorter list for the listener

Also written before any recognizer was compared with a text of Europarl-ASR. Must a
person hear every marked place? On the open recordings we let the named seven point as in
T6. Where at least six of them agree on one alternative at every marked place of a
region, their words were taken unheard. The careful text's words were taken only in the
other regions. (A region is a run of marked places next to each other.) This was a search:

| Key | Marked regions in 100 words | Left to hear | Order, all heard | Order, the shorter list |
| --- | ---: | ---: | ---: | ---: |
| VoxPopuli, record of the parliament | 5.7 | 3.0 | 0.996 | 0.995 |
| LibriSpeech clean, seven workers | 4.2 | 1.3 | 0.994 | 0.992 |
| LibriSpeech clean, one worker | 9.2 | 1.3 | 0.995 | 0.994 |
| LibriSpeech other, seven workers | 7.1 | 2.8 | 0.998 | 0.997 |
| LibriSpeech other, one worker | 12.1 | 2.9 | 0.999 | 0.997 |
| Earnings-22, transcript by Rev, three calls | 8.7 | 6.2 | 0.991 | 0.989 |

With seven recognizers drawn at random from all, 200 times, one draw in twenty lies below
0.951 on VoxPopuli, 0.985 and 0.994 on LibriSpeech and 0.965 on Earnings-22, against 0.958,
0.988, 0.996 and 0.975 if everything is heard. A limit of five instead of six leaves less to
hear but was not safe on Earnings-22 (0.869). The places where nearly all recognizers contradict a key
are its surest errors, and they cost everybody the same. The test on Europarl-ASR:

| | Prediction and limit | Expected |
| --- | --- | --- |
| T9 | The named seven point, and where at least six agree their words are taken unheard: the order of the accurate recognizers by this key has a rank correlation of at least 0.95 with the order by the verbatim text, and at most 70% of the marked regions are heard | 0.985 and 55% |

Digests: `score_half.py` sha256 `eaf0069fa5668348aa2d2d3289e37b495ce40c5ff914a9001b193045ece59dfc`,
`half.py` sha256 `3c4350551dd105a3cf7130bba26660b341afe02e0c59e5fd40fffd5abeb74e6e`.

## Eighth addition, 31 December: who is first, and exact counts

Also written before any recognizer was compared with a text of Europarl-ASR. A rank
correlation of 0.99 does not say who is first. On the open recordings the best of the
accurate recognizers by the six flawed keys takes places 56, 25, 40, 36, 36 and 44 by the
careful text (in the order of the table above). The best one by the keys mended as in T9
takes places 2, 1, 1, 3, 3 and 1. The test:

| | Prediction and limit | Expected |
| --- | --- | --- |
| T10 | Europarl-ASR: the best of the accurate recognizers by the official text takes place 10 or worse by the verbatim text, and the best one by the key of T9 takes place 3 or better | 35 and 2 |

A reader who did not work on this found that some limits would be judged wrongly.
`score_draws.py` and `score_panel.py` print percentiles, but T5 counts draws and T7 counts
error rates, and T8 and T9 would be read from rounded values. `exact.py` runs after the
frozen programs, repeats their calculations with the same draws, and keeps counts and
unrounded values. T5 to T10 are judged by it. The limits stay as they were written. The
same reader noted that T8 mostly follows from E1 and E3: if a key orders badly and the vote
well, the two must disagree.

Digest: `exact.py` sha256 `b859d3413cd39a15889504e47eeadf1afd0ba9ac0146c076bf35567c7b458d0c`.

## Ninth addition, 31 December: a sign of many errors

Also written before any recognizer was compared with a text of Europarl-ASR. Somebody with
only seven recognizers cannot judge the order that a key gives, but he may see whether the
key has many errors. On the open recordings we counted the places where at least six of the
named seven agree on the same alternative to a key, in 100 words. The six flawed keys have
2.7, 2.9, 7.9, 4.3, 9.2 and 2.5 (in the order of the table above), and the four careful
texts 0.5 to 0.8. That was a search. The test:

| | Prediction and limit | Expected |
| --- | --- | --- |
| T11 | Europarl-ASR: at least 2.0 such places in 100 words of the official text, and at most 1.0 in the verbatim text | 3.5 and 0.6 |

Digests: `score_sure.py` sha256 `610ed12c58c184717f5357a29f583ae526bb5d1a33f1a086e0f0fb6fb87f2ce8`,
`sure.py` sha256 `81bc625f29c98236809fe2ad7a4d1f27b18d0c81d27859e1e4da983bc21aeb66`.

## Tenth addition, 31 December: no key at all

Also written before any recognizer was compared with a text of Europarl-ASR. Does the mended
key need the old one? On the open recordings we took the transcript of one of the named seven
as the key and made the shorter list of the seventh addition from it. The listener hears the
places where two to five of the seven agree on another wording. Where all six others agree,
their words are taken unheard. We tried each of the seven as the start. That was a search:

| Recordings | Order with the start that is closest to the other six | Lowest of the seven starts | Places to hear in 100 words | Place of the winner, seven starts |
| --- | --- | --- | --- | --- |
| VoxPopuli | 0.997 | 0.994 | 3.0 | 1 to 5 |
| LibriSpeech clean | 0.990 | 0.984 | 1.1 | 2 to 4 |
| LibriSpeech other | 0.996 | 0.994 | 2.5 | 3 to 5 |
| Earnings-22, three calls | 0.994 | 0.986 | 5.8 | 1 |

With seven accurate recognizers drawn at random (200 draws) the medians are 0.992, 0.991,
0.994 and 0.984, and the lowest values 0.807, 0.967, 0.979 and 0.905. The recognizer that
gives the start gains 0.0 to 0.3 points over the other six on the first three sets, and 0.2 to
0.7 on the earnings calls. The test:

| | Prediction and limit | Expected |
| --- | --- | --- |
| T12 | Europarl-ASR: the start is the one of the named seven that is closest to the other six. By the new key the order of the accurate recognizers reaches at least 0.95, with no more places to hear than in part T9 | 0.99, about 3.5 places in 100 words |

The other six starts are reported without a limit.

Digests: `score_zero.py` sha256 `0662984f2637db0bdb76ceda917b5dad2ff648e3ebd9dc8fec6f4ebc1fce6aa9`,
`zero.py` sha256 `ffa56e0f9948b894c49b624bd01189d1ced824386cdfaf5bfc4d31a8b415cee3`,
`half_favor.py` sha256 `dba1a7fb0d7068213a18be0a773357833514d553ca67799d81215cfdd4b95417`.

## Eleventh addition, 31 December: the same error in the key and in a transcript

Also written before any recognizer was compared with a text of Europarl-ASR. Why does a flawed
key order recognizers badly, if as many random changes do little harm? A recognizer profits from
a wrong key only by making the same error at the same place. On the open recordings we took this
away in two ways. The changes of the flawed key moved to random other places; or random words of
the careful text took the place of the flawed key's words, also where it leaves a word out. That
was a search. The table shows the correlation of the accurate recognizers' order with their order
by the careful text (medians of 20 draws), and how much of the gap to 1 the random words close:

| Flawed key | As it is | Same changes, other places | Random words, same places | Closed |
| --- | --- | --- | --- | --- |
| VoxPopuli | −0.03 | 0.999 | 0.774 | 78% |
| LibriSpeech clean, seven workers | 0.595 | 0.999 | 0.936 | 84% |
| LibriSpeech clean, one worker | 0.522 | 0.999 | 0.940 | 88% |
| LibriSpeech other, seven workers | 0.569 | 1.000 | 0.976 | 94% |
| LibriSpeech other, one worker | 0.582 | 0.999 | 0.977 | 94% |
| Earnings-22, three calls | 0.484 | 0.994 | 0.661 | 34% |

The test:

| | Prediction and limit | Expected |
| --- | --- | --- |
| T13 | Europarl-ASR, the official text: random words at the same places close at least half of the gap, and the same changes at random other places reach at least 0.95 | 75% and 0.99 |

Digests: `why_e.py` sha256 `5dbcf36faa0f2d15b2327d3aad9904adde564ee0f945e0b0d0fd524d6a001ec1`,
`why.py` sha256 `dffd9439bb19c018746a765155dcc931de5a5a08b618c599578b52f801977619`.

## Twelfth addition, 31 December: a fifth that is checked completely

Written after Europarl-ASR was scored, and before any recognizer was compared with one of
Rev's two transcripts of the second addition. A key that is mended by the shorter list keeps
three faults. Its error rates are too low, it favors the seven recognizers that mark the
places, and a recognizer whose transcript was the start wins though others are better. The
page for the listener asks for a random part of the recordings completely, but so far it used
them only for one number that is added to every error rate. That changes no order.

The part can do more. On it we know for each recognizer how many errors the mended key misses.
We add this mean difference to its own error rate. Because the part is drawn at random, the
result is right on average, whatever the recognizers have in common. The spread of the
differences gives a margin. This is a difference estimator, as in prediction-powered
inference. On the open recordings, with a random fifth and 1,000 draws (accurate recognizers;
the key mended by the shorter list from the flawed key):

| Recordings | Order, list alone | Order with a fifth, and the lowest twentieth | Estimated minus right error rate, 5% to 95%, list alone | The same with a fifth | The seven minus others, before and after |
| --- | --- | --- | --- | --- | --- |
| VoxPopuli | 0.995 | 0.997, 0.996 | −0.58 to −0.33 | −0.20 to +0.20 | −0.05, 0.00 |
| LibriSpeech clean, seven workers | 0.992 | 0.996, 0.994 | −0.45 to −0.31 | −0.23 to +0.16 | −0.03, 0.00 |
| LibriSpeech other, seven workers | 0.997 | 0.999, 0.997 | −0.80 to −0.48 | −0.25 to +0.20 | −0.08, 0.00 |
| Earnings-22, three calls in 35 blocks | 0.989 | 0.985, 0.955 | −0.91 to −0.39 | −0.51 to +0.47 | −0.07, 0.00 |
| Europarl-ASR | 0.985 | 0.998, 0.997 | −1.61 to −1.04 | −0.18 to +0.19 | −0.28, 0.00 |

The right error rate lies within 1.96 standard errors in 93% to 96% of the cases, and in 90% on
the earnings calls. All this was a search. The test uses the recordings, the recognizers and the
blocks of the second addition. There is no flawed key, so the start is the transcript of the one
of the named seven that is closest to the other six, as in the tenth addition. The listener
writes the words of the verbatim transcript, or, in a second run, those of the edited one.
Recognizers mostly write edited text, and nobody marks a word that nearly all of them leave out.
So we expect that the list alone fails for the verbatim text and that the fifth repairs it.

| | Prediction and limit | Expected |
| --- | --- | --- |
| R4 | The shorter list alone: the order of the accurate recognizers agrees with the order by the edited transcript at 0.95 or more if the listener writes its words, and with the order by the verbatim one at less than 0.95 if he writes those | 0.97 and 0.85 |
| R5 | With a random fifth of the blocks checked completely and each recognizer corrected by its own mean difference: median order at least 0.98 for both transcripts | 0.99 |
| R6 | Verbatim transcript, a fifth: the 5% and the 95% point of the estimated minus the right error rates lie within 1.0 points of zero. Without the correction the 95% point is below −2 | ±0.5, and −6 |
| R7 | Verbatim transcript, a fifth: the right error rate lies within 1.96 standard errors in at least 90% of the cases, and of the pairs that are decided at most 1% stand the wrong way round (median) | 94% and 0.2% |
| R8 | The vote of five, without any listener, agrees with the order by the edited transcript at 0.90 or more and with the order by the verbatim one by at least 0.05 less. So a right key can raise the alarm of the sixth addition | 0.95 and 0.85 |

Digests: `score_rev_checked.py` sha256 `c40150265ac1a1b8be419ea8f594fe23919f22e7df8f74c2b9183ed8e3ad0236`,
`checked.py` sha256 `3a0e397af41e21ac993cf0b4fb4be6371a68182c2a1f043210229aac74fd73c4`,
`margins.py` sha256 `b6c7075466ddcc7497416ca09857fc32eac5a6a935102e4831c677d8d48f707f`.

## Thirteenth addition, 31 December: progress at the top

Written before any recognizer was compared with one of Rev's two transcripts. A vote of five
recognizers puts the accurate ones nearly in the order of the careful texts. Would it also notice
progress at the top? On the open recordings every accurate recognizer got better versions of
itself: a random part of its differences from the careful text is repaired, everything else stays.
By the careful text a better version is always better. With everything repaired it is the careful
text itself, a perfect recognizer. The table shows versions with half of the errors repaired.

| Recordings | Place of a perfect recognizer by the flawed key, the distance to all others and the vote | Errors of the ten best that the vote makes too | Better versions that the vote sees: of the ten best, of the others | Pairs of the ten best that the careful text decides, and that the vote puts the same way round |
| --- | --- | --- | --- | --- |
| VoxPopuli | 54, 30 and 16 of 100 | 57% | 0%, 87% | 13, 13 |
| LibriSpeech clean, seven workers | 62, 53 and 35 of 79 | 61% | 0%, 44% | 5, 5 |
| LibriSpeech other, seven workers | 60, 37 and 19 of 78 | 51% | 0%, 79% | 23, 21 |
| Earnings-22, three calls in 35 blocks | 5, 10 and 4 of 48 | 39% | 60%, 100% | 12, 12 |
| Europarl-ASR | 11, 33 and 26 of 50 | 68% | 0%, 54% | 34, 15 |

A repaired error brings a recognizer closer to the vote where the vote is right, and moves it away
where the vote has made the same error. The ten best share more than half of their errors with the
vote, except on the earnings calls. So the vote charges their better versions more errors than the
old ones. With the vote and a random fifth checked completely the better versions are decided right
in 97% to 100% of the draws, and never wrong. The key that the shorter list has mended puts a
perfect recognizer first on all five sets.

Some of the shared errors may be errors of the careful text. If the crowd is right wherever at
least 80% of all recognizers have the same other wording (0.4 to 0.8 places in 100 words on the
first four sets), the vote sees 45% to 90% of the better versions of the ten best there, and a
perfect recognizer takes place 1 to 4.

All this was a search. The test uses the recordings, the recognizers and the blocks of the second
addition. For the shorter list the start is again the transcript of the one of the seven that is
closest to the other six. The second look, with the words of 80% of the recognizers in the
transcript, is reported without a prediction.

| | Prediction and limit | Expected |
| --- | --- | --- |
| R9 | Half of the errors against the verbatim transcript are repaired. Of these better versions of the ten best recognizers the vote of five sees at most 20% | 0% |
| R10 | By the vote of five a perfect recognizer is not first: place 10 or worse with the verbatim transcript, place 2 or worse with the edited one | 25 and 6 |
| R11 | With the vote and a random fifth of the blocks checked completely, the better versions of the ten best are decided right in at least 95% of the cases and wrong in at most 1%, for both transcripts | 100% and 0% |
| R12 | The shorter list alone, begun with the transcript of a recognizer, sees at least 80% of the better versions of the ten best with the edited transcript | 100% |
| R13 | Of the pairs of the ten best that the verbatim transcript decides, the vote of five puts at most 75% the same way round | 50% |

Digests: `score_rev_progress.py` sha256 `dc79004100798e85d60ae9988b0f47241473d8eb81cc12e60f95900bae7e06ec`,
`progress.py` sha256 `2140048263894524080b91e24e74fe85a500d7c336afdb287bd4d378a3959c2f`.

## Technical changes since the freeze

All were made before any score on the recordings concerned, because a recognizer
stopped or because its 60 test transcripts did not match the public ones. Only
`run.py`, the program that runs the recognizers, has changed.

- VibeVoice gets sound at 24,000 samples a second, as it expects.
- Granite 3.3 8B: one part uses the plain form of attention on Apple graphics, and
  the package for its adapter was missing.
- Two wav2vec 2.0 models without a mask for padding and two data2vec models read one
  piece at a time.
- NVIDIA NeMo models run in 32-bit numbers. In 16 bits two of them wrote nonsense.
- On Apple graphics most models run in 32-bit numbers. In 16 bits the two Voxtral models
  wrote nonsense or nothing for some of the 60 recordings; in 32 bits their transcripts
  are the public ones, word for word. Only VibeVoice stays in 16 bits. It passes the
  comparison (2.06% and 2.01% word errors).
- For the large models there, the decoder's memory has a fixed size, Voxtral Realtime
  hears a piece at once instead of step by step, and a few selections by a mask are made
  on the main processor, where they do not fail. These change the speed and not the
  method.
- Granite 4.0 1B, 4.1 2B and 5.0 2B, Canary 1B v2 and MOSS could not have run as the
  program asked them. They now get the request of the leaderboard's programs, without
  its shortcut for Granite's speed. MOSS is loaded from Hugging Face's own copy
  (`hf-audio/MOSS-Transcribe-Diarize-HF`), which has the same weights under the names that
  the library expects.
- Fun-ASR first ran in 16 bits on the NVIDIA card and wrote only exclamation marks for the
  60 recordings. It was run again in 32 bits, and MOSS ran in 32 bits from the start.
- The public transcripts of Granite Speech 5.0 470M carry numbers instead of the names of
  the recordings. They were matched by reference text and length (628 of 628), because the
  comparison on 60 recordings would have passed over this recognizer.
- Voxtral Mini 4B Realtime wrote nothing for 16 of the 3,228 pieces of Europarl-ASR, each 13 to
  26 seconds long. On Apple graphics it runs through our own loop for its steps, so we heard
  these 16 again through the library's own path on the processor. It wrote nothing again, and
  the pieces stay empty. Its public transcripts have such gaps too.
- In the thirteenth addition "half of the errors are repaired" means that every changed word or
  gap is repaired with a chance of one half, as in `progress.py`. The words above leave this open.
- Parakeet Ultra comes without a processor and gets the one of its base model, Parakeet
  TDT 0.6B v3, as in the leaderboard's script. Trelis runs with the leaderboard's own
  program for it, because the library does not know the mask of its encoder.

One mistake of part C was found by a reviewer after the scoring. The program read the
files of CrowdSpeech line by line, but 404 and 608 transcripts have a line break inside
quotes. They were cut, and their tails were lost. As first run, the correlations were
0.587 and 0.558 (C1) and 0.496 and 0.585 (C2). Read correctly they are 0.595 and 0.569,
and 0.522 and 0.582. Both predictions fail either way. The record gives the corrected
numbers.

### Known limits

This is the same parliament as VoxPopuli, so parts E and M say nothing about
other kinds of speech. The verbatim text was made by one group, starting from the
official one. The three recognizers of part S descend from one model, Parakeet TDT
0.6B v3. For LibriSpeech the text of the book is not perfect either.
