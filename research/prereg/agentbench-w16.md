# AgentBench W16: the pair on general speech that nobody here tuned on

Frozen on 2 January 2027, before the W11 pair or shipping Granite had read a
recording of this test. This is research. It changes nothing in the app, whose
recognizer [README](../../README.md#model-and-network-contract) owns. The result
goes to [benchmarks](../../docs/benchmarks.md).

## Question

The W11 pair has no proven lead over shipping Granite on general speech. Six of
the nine corpora of that goal (LibriSpeech clean and other, AMI, VoxPopuli, Common
Voice and Earnings-22) are named as training data on
[IBM's card](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc#training-data).
How do the two compare on other speech, and how much of the difference is style?

## Systems and recordings

P is the W11 pair, B is shipping Granite, both as in the
[first W13 test](agentbench-w13.md#systems), with the same pinned programs and
weights. They read the pieces that the public recognizers read in
[W15](agentbench-w15.md), once.

| Recordings | Hours | Groups that are redrawn |
| --- | ---: | --- |
| 16 podcasts by Rev (Rev16) | 17.6 | 16 recordings |
| Europarl-ASR, development and test speeches | 16.6 | 33 speakers |
| Ten earnings calls by Rev, from Earnings-22 | 9.7 | 10 calls |

Each has a verbatim and an edited text. **The calls are no fair test.** IBM's card
names Earnings-22, and the public Granite makes 1.4 to 6.3% errors by the verbatim
text on each of the ten, fewer than all others that we looked at. They are reported
and take part in no mean.

## Three measures

Errors by the verbatim text and by the edited text are counted as in W15. The third
measure leaves style out: where the two texts differ, either wording is right, and
the errors are the fewest edits to any mixture of the two, in percent of the verbatim
words.

## Known before this record

The public runs of W15 on the same pieces, in percent. They are the reason for this
test, and the limits lean on them.

| | Podcasts: verbatim, edited, either | Europarl-ASR: verbatim, edited, either |
| --- | --- | --- |
| Public Granite Speech 5.0 470M | 10.26, 9.66, 5.45 | 6.18, 9.76, 3.79 |
| TranscribePsy2 0.6B, from which P's first reader was trained | 8.04, 11.14, 5.05 | 3.19, 11.37, 2.77 |

## Predictions

P minus B in percentage points, with 95% intervals from 10,000 redraws of whole
groups.

| | Prediction | Expected |
| --- | --- | ---: |
| L1 | Podcasts, verbatim text: interval below zero | −1.2 |
| L2 | Europarl-ASR, verbatim text: interval below zero | −1.7 |
| L3 | Europarl-ASR, either text: interval below zero | −0.7 |
| L4 | Podcasts, either text: interval below zero | −0.5 |
| L5 | The ten calls, verbatim text: interval above zero | +1.7 |
| L6 | Edited text: P has more errors than B on podcasts and on Europarl-ASR | +0.9, +1.0 |

L4 is about an even bet. The rates of P's transducer alone and of TheWhisper large
v3 turbo on the same pieces are reported without a prediction. Nothing is changed or
scored again after the reading.

The digest of the frozen record (sound, pieces, programs, weights, expectations) is
`b3fbbd4444a574854500387bfefeb759ed716b52cf6e4090566ad96a29d43a96`.

## Addendum, 2 January, before any score

P's reading is complete, with the digest
`e1f583fb292e62f259db48547125e3fd770dbf78ed0a4c95b99fadaf70d9784d`.
In one of its 8,382 pieces the research engine wrote half of a two-byte letter, and
the program stopped there. B had not been read, and nothing had been compared with a
text of Rev or of Europarl-ASR. The program now reads such a byte as an unknown
letter, and it does not read P again. Predictions, measures and recordings are the
same. The digest of the new frozen record is
`a11541614ab1ade5aec053a84c150ce4437a8e557693a43d5ecaad80c34acae1`.
