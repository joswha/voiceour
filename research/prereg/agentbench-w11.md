# AgentBench W11: two networks in one file, the second attempt

Frozen on 25 December 2026, after the second open record and before `sealed`, for `P-third-mean-um.txt` with engine `pinned-11`. Everything but this paragraph and the [last section](#the-second-open-record-added-after-it-was-read) was written before the second open record began at 18:15 (draft 543b869d…) and has not been changed. The digests of all frozen parts are in [agentbench-w11-native.json](agentbench-w11-native.json). Folders such as `confirm/` and `final/` are in the research folder `.build/agentbench/w11`, which is not in Git.

This record freezes the confirmation of one arm, P: one file with two recognizers and a small language model, against B, shipping Granite. The `sealed` outcomes of W6, W8, W9 and W10 are published and were known when this was written, all for other weights. No `sealed` row was read for these weights, and no choice below follows a `sealed` count. P's Granite network follows W8's recipe from the published weights on other data; none of the runs behind V8 or V10, which were read on `sealed`, is in it.

## This is the second attempt

The first one ran on 25 December from 10:48 (`confirm/final`, open record b1ec43ad…) and is [published](../../docs/benchmarks.md#agentbench-w11-the-final-pair-on-the-open-sets--2026-12-25). **It failed two gates, `controls` and `latency`.** So nobody judged the lost passages, and `sealed` and the independent recordings stayed unread.

| First attempt | P | B, or the limit |
| --- | ---: | ---: |
| **New forbidden forms on `controls`, `syntax`** | 0, **1** | 0, 0 |
| **Latency, warm p95** | **25.18 ms** | 21.88 ms, limit 24.07 |
| Mean of the eight technical cohorts | 5.42% | 6.88% |
| General speech, `full` | 4.64% | 5.27% |

The other open gates held.

**What changed since then, and why.** Both changes were made because of the two failed gates.

1. **The app's text stages** (commit 56be207, on `main`, landed after the owner's ruling). The recognizer had written the failed sentence right; the old stage then turned a spoken "dot" between two ordinary words into a full stop. Now "dot", "dash", "underscore" and "capital" stay words in prose, and repeated digits and letters are kept. The same fault had been reported on open data before the first attempt. The repair was measured on seven open sets, never on `controls` or `syntax`. That it removes this forbidden form was inferred from an invented sentence. No sentence of the two sets is in its tests: no run of five words is shared.
2. **The engine**, `pinned-11` for `pinned-10`: Granite's work on the GPU now waits for the transducer's, and the search prepares results ahead. It [writes the same texts](../../docs/benchmarks.md#agentbench-w11-a-faster-native-engine-with-the-same-texts--2026-12-25): on 11,987 open recordings no field differs (evidence c8dcff12…).

The arm file, its models, the weights, the gate code and every limit are the same as before. **Both sides go through the repaired stages.** B is therefore read again with the new build, on every open set and on `sealed`; the record counts how many of its raw texts differ from those that W10 and the first attempt used.

**What a pass of the open gates means.** The open sets are read for the second time, after both faults were known. A pass shows that the two repairs work and lets the closed tests go on. It is no independent evidence. The numbers of the eight technical cohorts are published again as a **non-independent result**.

**The jargon goal cannot be met by this arm.** Its first part, the mean of the eight cohorts below 5.00%, was already missed with 5.42%, and the texts are the same. `sealed` can still show how P does on requests to coding agents. The goal waits for a new test (next section).

Two things in the kit are different, both decided before the second record began. The text stages are timed directly after the warm rounds, inside the time that is checked for quiet; in the first attempt this happened before it. A rehearsal on a busy Mac showed why it matters: their p95 was 16 ms for one side and 9 ms for the other, where a quiet Mac gives 1.2 ms for both. And the record holds the comparison with the first attempt.

## The goals and the owner's rulings

Of 24 December:

| Question | Ruling |
| --- | --- |
| Does one download with two networks count as one recognizer? | Yes. Every publication says "two networks in one file". |
| General goal | The mean of the nine December corpora on corrected references (`full`) is below 5.00%. The original references are published beside it. |
| Jargon goal | Leaderboard WER on all 300 VoiceCodeBench recordings is below 5.00%, **and** so is the mean of the rendered U-WERs of the eight technical cohorts, each with the same weight. Every cohort is published with its count. |
| Lost passages before `sealed` is opened | Both sides are classed. P may have no more passages of real lost words than B; changed on 25 December, see below. The ban on every new multiword deletion stays for product work. |
| Training on Hacker Public Radio (CC BY-SA) | Allowed. A release carries the attribution and settles the share-alike question. |
| Independent general test | The six collections without signed terms. |

At the time of these rulings no transducer had read a technical cohort. The form showed him the numbers of `P-third-mean`: `full` 4.64%, original 5.46%, 262 word edits and 408 of 440 values on the developer recordings (B 5.25% and 5.55%). The arm here has the same networks, the switch `cased` and a later engine: `full` 4.64%, original 5.46%, 257 edits and 410 values. Read natively, B's `full` is 5.27%.

Of 25 December (`final/owner-rulings.md`, 1cfc533f…):

| Time | Question | Ruling |
| --- | --- | --- |
| 09:49 | Which pair goes to the closed tests? | This arm, although it spells 112 of 138 strings right where the plan asks for 113. No other limit is lifted. |
| 09:49 | How are lost passages counted? | "Not clearly more" than B, by an exact test ([Gates](#gates)). |
| 16:49 | Does the repair of the text stages land on `main`? | Yes. |
| 16:49 | Is the confirmation repeated with `pinned-11` and the repaired stages? | Yes. The four timing cohorts are timed again, `controls` and `syntax` are read again. If every gate holds, the judges count, `sealed` opens once and the independent test is read once. The eight cohorts give only a non-independent result. |
| 16:49 | What replaces the spent jargon test? | A new one from Spoken Tutorial and ACL talks, about 72 voices, openly licensed. A person checks the references by ear, about 8 hours. |

He gave the rulings of 16:49 knowing both failed gates, the effect of the repair on open data and the gap on other voices.

**Readings by the research lead, not by the owner.** (1) The `general` gate asks for a gain of 0.5 points that B cannot meet against itself, so for the opening it is replaced by the rule under [Gates](#gates); the full gate stays for product work. (2) The latency gate reads warm operation. (3) After a failed open gate `sealed` and the independent test stay closed. (4) Once `sealed` is open, the independent test is read whatever `sealed` says, because the claims are separate. The owner was told of (1) and (2), and (3) follows from his ruling of 16:49.

## The arm

| | P |
| --- | --- |
| Networks that recognize speech | transducer (5 bits) and Granite CTC specialist (5 bits), both read every recording |
| Judges of the wordings that the transducer's search leaves open | Granite's CTC sum, SmolLM2-135M (6 bits), a four-gram, a spelling list, and 36,007 catalogue names with a reward of 2 for their exact form |
| `cased` | Granite scores a name of the transducer in Granite's own writing, `json` for `JSON`. Granite was trained to write names in small letters and otherwise charges a right name for its capitals. |
| Did anybody speak? | Words only if the transducer reads one from the sound alone and Granite hears one too. The judges then never empty the text. |
| Recordings over 90 s | Read in pieces, cut at the end of a sentence or, without one, at the quietest pause. A piece has 45 to 90 s, the last at least 22.5 s. Reason: the transducer's memory grows with the square of the length, 2.0 GB at 3 minutes and 3.8 GB at 5.5. |
| Command | `pair-read read P.txt LIST OUTPUT` |
| Transducer | `third-mean`: the mean of two runs over 524 hours, 0.75 of the way from the published weights (`third/plan.json` 384a8af2…, weights 9894835f…) |
| Granite specialist | `union-mean`: the mean of three runs from the published weights (`granite-union/plan.json` eb45e4df…, `report.json` 70b38efd…, weights c4b81621…) |
| Combination | chosen for the standing pair on the developer recordings and December on 23 December, and kept; the reward for names was added on 24 December |

| Frozen part | Bytes | SHA-256 |
| --- | ---: | --- |
| Transducer | 441,107,424 | `218a68da6a37f272ced8f4cc4f863f8165c250d0404c25ee9309a104a643b377` |
| Granite specialist | 329,502,368 | `82ba14ff82e4a1055aae470579e9112d93afe07d247c203618170cd6b78e0995` |
| SmolLM2-135M | 110,529,632 | `021362e73e49d9f2fff3dcba6d7f25b8585b56ce0a3eb2548e753f87af80ad0b` |
| Four-gram and spelling list | 114,270,848 | `363658487d492be3f0ebe13fd50794e57cef16d9f7e76ab4f8f23c4af6ac5c90` |
| Catalogue names | 355,087 | `188bd002a251e6e7f7f2215acb79e1d9e59537083853acd2f7ce38e541a21887` |
| All files | 995,765,359 | |
| Arm file with the combination weights | | `64683281650c1f00d4d3715115da6e2f23c5e5f340f2b208afad9523ec837efa` |
| Engine `pinned-11` | | `0b58e24740c9218fa668a53218bd0cb987b07701a55121c0edf4ba4a24d78103` |
| The list of its 79 sources with `build.sh` | | `ea50b7ebad3b774dbfc2dda4398a1fcb7484cac04c932031752325136d0c1968` |
| `voiceour-bench` from commit 56be207: B's reader and the app's text stages for both sides | | `f8627df9235b79291363104383fd98158cf7bb83275f92830b3574b6175dba2d` |
| The ten sources of the text stages and their word list, as one list | | `775fe57964caaba1a9e1cc84e51fc3fb004d9ce1a63bf52a9bebdc5100ad5d85` |
| The record of that build with all 207 sources | | `433eadf9e387fd90538d7d585896d9c0ebdd2b49505d22c0f4bd56331d9f3d93` |
| Drawn recordings of the independent test | | `a5ba0486e5140627b1415e023ae8ff97135529185b6d085d108fc7c39d48abd5` |
| Instructions for the judges of lost passages, `sharp` | | `0abbb82073f0e73b860bfde4e64169e38be757e491845e1af75b78cc33f0bd1f` |
| The same, `first` | | `a3dae8f067388074b307a3132128f4696f61cea8f07f14b617d888a6c0e7fd06` |

`cf_native.py freeze` writes these digests, the gate code, renderer, scorer, corrected references and the kit into one record beside this text. The kit runs its own copy of `voiceour-bench`, so a later build of the app changes nothing.

The developer recordings chose the weights, the search and the judges, so their numbers are optimistic. See [how this arm was found](#how-this-arm-was-found).

P passed the developer gate (at least 397 of 440 values, at most 352 word edits, at least 54 complete requests, gains in two speaker groups and no net loss in the third): 410, 257, 63; +10, +5, +2.

**Where the cut for long recordings matters.** In the open sets only 7 of the 91 developer recordings are longer than 90 s (91 to 106 s). The numbers of P include the cut. None of the 1,880 December rows is that long, nor any of the eight technical cohorts, `controls`, `syntax`, `noise`, the accented set, the made sounds, the open corrected half or the 3,093 drawn recordings. The closed corrected half has none over 35 s by the rule of its split. For `sealed` the number was not looked up, because that would open its manifest; the full record will show it. B reads every recording whole. Without its two new switches the engine wrote the same rows as `pinned-9` on 7,068 open recordings of 1 to 177 s, all that were compared.

One near miss: on 23 December a command that named the real cohort `fresh` for another arm was typed to test the entry condition. It was stopped before that step ran, and the run's folder held only the list of made sounds. The kit now checks the condition in its first line.

One handling error: on 24 December a test of the kit's copy step took a devbox folder with the 72 WAV files of the W1 control terms, probably recordings of `controls`, for an open one. They were copied to a temporary folder on the Mac, hashed and deleted. No program decoded them, and nothing about them but their file names was seen.

## How this arm was found

`final/plan.md` (79231351…) fixed on 24 December, before the newer networks were read, how the arm is chosen and which conditions on open data it must hold. **Six pairs missed at least one condition, and a seventh the limit for the score.** On 25 December at 07:28 `final/addendum-4.md` therefore admitted new candidates, without lowering a limit (then db6a7582…, with its later notes 89949479…). **None of them could go on either. This arm misses one condition: it spells 112 of the 138 open strings right, where 113 are needed.** The research lead did not lift the condition himself. The owner ruled on 25 December at 09:49: "`P-third-mean-um` may go to the closed tests although it reads 112 of the 138 spelled strings, where `final/plan.md` asks for 113. No other limit is lifted." (`final/owner-rulings.md`, c41b73de….) The form showed him three options with their open numbers and the research lead's recommendation: this arm, `third-mean` with `gnames2`, or no pair at all. The pairs held against the conditions, read natively:

| Transducer, Granite | Score, at most 0.9812 | Strings of 138, at least 113 | Commands of 2,151, at least 1,827 | Exact terms missed, its own first search | Technical U-WER, below 5.00% |
| --- | ---: | ---: | ---: | ---: | ---: |
| `broad-mean`, `control-mean` (the standing P) | 0.9958 | 114 | 1,848 | **44**, 43 | 4.93% |
| `third-mean`, `union-mean` | 0.9712 | **112** | 1,842 | 43, 44 | 4.58% |
| `names1`, `union-mean` | 0.9775 | **111** | 1,834 | **46**, 42 | 4.65% |
| `names2`, `union-mean` | 0.9770 | **111** | 1,833 | 44, 45 | **5.00%** |
| `names2`, `union-mean`, new weights | 0.9704 | **112** | **1,823** | 44, 45 | **5.00%** |
| `names2`, `gnames2` | **0.9901** | 113 | **1,817** | 43, 45 | **5.28%** |
| `third-mean`, `gnames2` | **0.9820** | 114 | 1,842 | 43, 44 | 4.86% |
| `names2`, `union-mean`, `cased` | 0.9760 | **111** | 1,833 | 43, 45 | **5.00%** |
| `third-mean`, `union-mean`, `cased` (**this arm**) | 0.9707 | **112** | 1,842 | 42, 44 | 4.58% |

Bold numbers miss a limit; the standing P was not asked for a score. All nine hold the developer gate, the values of callers (at least 1,315 of 1,378), the made sounds and the size. Latency is read in a quiet pass for the final arm only. The score is the mean of the developer cost divided by 368 and the December macro divided by 5.467; lower is better.

- **One pair held every condition and was stopped by the score alone.** `third-mean` with `gnames2` scored 0.9820. `final/plan.md` and `final/addendum-1.md` allow up to 0.02 above the best other pair, so they would have let it go on. A stricter clause came later: the plan of the names stage (`names-stage/plan.json`, 670a8e1c…) lets a new transducer in only if its pair scores at most 0.01 above the pair it started from, here `third-mean` with `union-mean`, 0.9712. On the morning of 25 December, at 06:17, the research lead applied the same clause to Granite's new arm, before any pair with it had been read natively (the first reading is of 07:21). The pair missed the limit of 0.9812 by 0.0008, and he did not lift it. That is why the search went on.
- **This is weak evidence.** Nine pairs were held against the same open recordings, two of them added after none of seven could go on. This arm was not chosen by a rule fixed beforehand, but by the owner, after all nine had been read. That it misses only one string says little about whether it is better: all but one of the misses on strings and exact terms are by one or two items.
- **What is new in this arm was tested elsewhere first**, by a rule fixed before the reading (`granite-names/judge-writing.md`, 3df75e90…): on held-out clips with names, `cased` raised the exact recall of initialisms by 2.5 points (1.9 to 3.3) and lowered that of rare names by 0.3 (0.1 to 0.5). A second switch, `letters`, failed its own test and is not in the arm.
- **Only what is read once counts as evidence for this arm:** `sealed` and the independent recordings. The technical cohorts counted in the first attempt; now they do not.

## Order

1. Made sounds. 2. The open record. 3. Latency in a quiet slot. 4. The classes of lost passages. 5. Freeze and push. 6. `sealed`, once. 7. The independent test, once. If an open gate fails, the attempt ends there.

**Entry condition: made sounds without speech.** P may write words on no more of them than B, in each group. 432 sounds are the agreed set (silence, noise, hum, breath, clicks and others, 0.6 to 12 s); 135 are of kinds that no training clip without speech has. The kit refuses every cohort to an arm that misses it.

| Words written | Agreed 432 | Other 135 |
| --- | ---: | ---: |
| Shipping Granite | 6 | 11 |
| P | 0 | 3 |

## Gates

P's raw text is the engine's `spoken`; its delivered text is that after the app's text stages. `controls` and `first_use` read the delivered text of both sides, `noise` both forms, `general` and the two `sealed` gates the raw text. The code is `wave6.decide`, `wave7.py`, `wave9.decision` and `wave10.research_gates`, unchanged.

| Gate | Holds when | Read |
| --- | --- | --- |
| `noise` | no recording that B leaves blank gets text | open |
| `first_use` | on each of the eight technical cohorts, no more exact misses than B | open |
| `controls` | no new forbidden form on `controls` or `syntax` | open |
| `latency` | warm p95 of decode plus text stages on `fresh`, `common`, `search` and `rescore` is at most 50 ms and at most 1.1 times B's | open |
| `size` | all files that the arm file names are below 1,000,000,000 bytes | open |
| `general`, for the opening | December macro U-WER at most 0.10 points above B's on the original **and** on the corrected references, and the condition on lost passages below | open |
| `general`, for product work | at most 0.10 points above B's, the paired gate passes, and no new multiword deletion | open, published |
| `sealed_wer` | `sealed` leaderboard WER is at most 5.00%, with at most 60% of B's word errors | sealed |
| `sealed_entities` | the share of recovered values on `sealed` is at least 10 points above B's | sealed |

`sealed` is opened only if every open gate holds, `general` in its form for the opening. The ruling on the eight cohorts changes the goal, not `first_use`: **if P misses more exact terms than B on a single cohort, `sealed` stays closed**, even if everything else holds.

**Latency.** Both systems read clip by clip in turn in one process, three rounds, without the first two clips of each round. The texts must equal the reading. The text stages of both sides are timed right after that, and a clip's time is the sum. A pass does not count if the one-minute load is above 8 or others use more than 25% of the GPU just before or after it. A pass that does not count is repeated; one that counts is not. A second pass with 300 ms of rest before each clip is reported, not gated: in the first attempt p95 with such rests was 65.6 ms for P and 60.6 ms for B, so the claim is "below 50 ms in warm operation" and nothing more.

**Lost passages.** The paired gate lists every run of two or more reference words that one side drops and the other does not. These cases of both sides go to judges in one file. It names no system, corpus or recording, and the order of the cases and of the two texts follows a digest. A judge says for each case whether the marked words add nothing, and for each text whether it has them. A passage is lost by the side whose text lacks content that the other has. The judges are fresh agents who see only that file; three judge it apart, and the majority decides each question.

- Condition: **P does not lose clearly more passages than B.** If every lost passage fell on either side by a fair coin, a count for P as high as the one found, or higher, must have a chance of at least 5%.
- The ruling of 24 December had asked for "no more" passages than B. The owner changed it on 25 December at 09:49, after he had been asked at 17:20 the day before. **He chose it with the likely result on the table:** he knew that both conditions had held in the reading of 24 December.
- The test is weak with so few passages. P fails only from 5 against 0, 7 against 1 or 9 against 2 on. Whether "no more" would have held is published beside it.
- **For this arm the cases and the likely result were known before.** The instructions were sharpened on the 55 cases of the pair of 23 December; 47 of them come back here among 57. All 57 are also the cases of `P-third-mean`, the same networks without `cased`, which six judges read on 24 December: no lost passage for P and 3 for B with the sharper instructions, 3 and 5 with the first. In 56 of the 57 the arm's words are the same as then. The count repeats a reading. It is not a new test. Made from the stored readings of `pinned-11`, the judges' files are byte for byte those that the first attempt prepared and nobody judged.
- **How the instructions came about.** With a first version, eight judges gave P and B between 2 against 2 and 5 against 2 lost passages, and six of the eight failed P (`confirm/lost-trial`). The sharper version, written after that, says that small grammar words alone are no lost content and that a wrong number is. With it six judges gave 2 against 2 five times and 3 against 2 once, and agreed on 52 of 55 cases. It treats both sides alike, but it turned that pair's result from a miss into a pass. It decides. Six fresh judges read the cases again, three with each version, and both counts are published.
- The judges see text, not sound. Where a second, corrected transcript exists, they see it too.

## What the open record reports

- **Both goals.** `full` replaces VoxPopuli and Earnings22 by the open half of their corrected sets and reads AMI on the 160 recordings of one second or longer; the other six corpora keep the December rows and references. The mean of the eight cohorts with each cohort's count.
- **Four references for December.** `original` (all 1,880 rows, W6's clause), `strict` (AMI and VoxPopuli on their 213 corrected rows alone), `mixed` (corrected where there is a correction) and `full`, each for B and P with the difference; the corrected ones with a 95% interval.

| December, read natively | `original` | `strict` | `mixed` | `full` |
| --- | ---: | ---: | ---: | ---: |
| Shipping Granite, native | 5.55% | 5.37% | 5.50% | 5.27% |
| P | 5.46% (−0.10, −0.33 to +0.15) | 5.08% (−0.29, −0.54 to −0.02) | 5.33% (−0.17, −0.39 to +0.08) | 4.64% (−0.63, −0.93 to −0.31) |

  Most of the gain on `full` comes from Earnings22 (−3.1 points) and VoxPopuli (−1.6); without Earnings22 it is −0.32 (−0.56 to −0.06). On AMI P is 0.9 points worse, on LibriSpeech clean 0.2.

- **Do the judges earn their place?** W7's clauses against the same transducer with its four-gram alone: at least 10% fewer `sealed` word errors and no fewer values, general speech no worse, no new text on noise, no more misses, no new forbidden form. Reported, not a gate.
- **State of the art.** Leaderboard WER below 3.10%, more than 1,337 recovered values, `sealed` not worse than `dev`. Reported.
- **The first attempt beside this one.** How many texts of P differ on each set, raw and delivered, and the same for B.

## The one opening

1. `cf-native.sh freeze` refuses unless every condition above holds, the latency came from a quiet Mac, and the count of lost passages is the count of these texts and answers. Text and record are committed together and pushed to `origin/main`.
2. `cf-native.sh sealed` refuses unless both files are on `origin/main` as they stand and every frozen digest holds. It leaves a mark, then reads `sealed` once for P and, with the new build, for B. How many of B's texts differ from those that W8 decoded is published.
3. A stop after the mark may be continued only under the same record; finished rows stay. After the full record exists, nothing opens again.
4. Nothing changes afterwards. A failed gate is published with its counts.

## The independent general test

December has been read many times. Six of its nine corpora are therefore replaced by other recordings, read once by P and by B after `sealed`, whatever `sealed` says.

| Corpus | New recordings | From |
| --- | ---: | --- |
| LibriSpeech clean, other | 600, 600 | validation partitions; 40 and 33 speakers |
| AMI, headset microphones, 1 s and longer | 1,500 | validation partition; 19 speakers, 18 meetings |
| FLEURS | 393 | validation partition, every eligible one; 149 sentences |
| VoxPopuli, corrected text | 314 | the closed half of the corrected set; 185 speeches |
| Earnings22, corrected text | 162 chunks | the closed half; 3 calls |

- **Primary.** The mean of nine corpus rates: these six, and P's December GigaSpeech, SPGISpeech and Common Voice. It holds if this number is below 5.00%. The number decides, not its interval, which is published. With about ±0.3 points it cannot prove a true value near 5%.
- **Second, reported.** P minus B on the mean of the six, with a paired 95% interval that redraws speakers, sentences, speeches and calls.
- **Beside it.** Every corpus with counts for both systems, B's error on the new rows next to its error on the earlier ones, and VoxPopuli on its old text. The publisher gives no old text per Earnings22 chunk.

**How new are they?** The first 3,093 were drawn on 24 December from partitions that none of our records shows as read. Sizes, order and exclusions were fixed before the files were opened: no audio, text, speaker, chapter or meeting of any registered row. The closed half is less new: **in November shipping Granite read the complete VoxPopuli and Earnings22 test partitions, against the old references, to count false terms.** No arm of waves 6 to 11 has read the closed half, and no part of P was chosen on it. In September the app's recognizer of that time had read all of LibriSpeech, AMI and FLEURS `test`, which is one reason not to draw from there.

**What a pass does not show.**

- The publishers may have used validation data to steer their training. NVIDIA also trained on Common Voice, AMI, LibriSpeech and VoxPopuli, and an overlap with our general rows is not resolved.
- The new rows can be easier or harder than December's. B's two numbers show by how much.
- Three of nine corpora are not new. The six alone read easier (B about 4.5% where the nine give 5.3%), so the six are never quoted without the nine.
- Earnings22 has three calls. Its interval says little.

## Expectations, stated before the second open record

The research lead, on 25 December at 16:50 (`final/expected-3.md`, 9145b7a3…): after the first attempt and before the second. The numbers for the closed tests had been stated at 08:17, before any cohort was read (`final/expected-2.md`, 332863ce…), and are kept.

| Measure | First attempt | Expected now | Range |
| --- | ---: | ---: | --- |
| Mean of the eight technical cohorts | 5.42% | 5.42% | the same texts |
| New forbidden forms on `controls` and `syntax` | 0 and 1 | 0 and 0 | "Not sure: the new stages change B's texts too" |
| Latency, P's warm p95 divided by B's | 1.15 | 1.03 | 0.98 to 1.08 |
| Lost passages | not judged | the condition holds | 0 against 3 on 24 December |
| `sealed`, leaderboard WER | not read | 2.3% | 2.0 to 2.7 |
| `sealed`, recovered values of 1,042 | not read | 952 | 935 to 968 |
| Independent test, primary | not read | 4.8% | 4.5 to 5.1 |
| Independent test, P minus B on the six | not read | −0.3 points | −0.7 to +0.1 |

On all 300 recordings that is about 2.3% and 1,362 of 1,482 values. For the first attempt the mean of the eight cohorts had been expected at 4.8% (4.4 to 5.3) and `speakers` at 9% (8 to 10). Both came out worse, 5.42% and 11.11%.

## Rules written after numbers were seen

- The form of `general` for the opening and the count of lost passages on both sides: after P had failed the old wording on 23 December with 21 new multiword deletions against 34 on B's side.
- The sharper instructions for the judges, as described above.
- `full` as the measure of the general goal: after 4.64% for the newer pair and 5.25% for B were known.
- The mean of the eight cohorts: before any transducer had read one, after Granite specialists had.
- The cut of recordings over 90 s: made on public dictations, for memory and for safe joins, when the developer numbers were known. It was not chosen by them.
- That this arm goes on although it misses a condition: after all nine pairs had been read.
- "Not clearly more" lost passages in place of "no more": after both had held in the reading of 24 December.
- The candidates of `final/addendum-4.md`: after six pairs had missed conditions of the plan on open data and a seventh the limit for the score. That limit (0.9812) was fixed on 25 December at 06:17, before the pairs that it judged were read, but after the score of the pair it is measured from.
- The reward for catalogue names, `cased`, the rule for silence, the file types and the combination weights: on open data only.
- **The second attempt itself, the engine `pinned-11` and the repaired text stages:** after the first attempt had failed the two gates that they repair. The same sentences and clips then test the repair.
- That B is read again with the new build, and that the text stages are timed inside the quiet pass: after the first attempt, before the second.

## Limits

One M5 Ultra, both systems at the same priority; the kernels need an M5. P can still lose a whole very short utterance. The technical cohorts share a speaker and recording sessions with training rows: one man reads six of the eight, and `common`, `search` and `rescore` were drawn from sessions that training already held. A gain there may be a gain on his voice.

The gates on `sealed` read P's raw text, not what the app would deliver. With the repaired stages the difference is small on the developer recordings:

| Values of 440 | P | B |
| --- | ---: | ---: |
| Raw text | 410 | 291 |
| After the old text stages | 301 | 276 |
| After the repaired stages | 400 | 285 |
| Research renderer first, then the repaired stages | 409 | |

The full record shows the same comparison on `sealed`. The app has no such renderer.

## The second open record, added after it was read

Read on 25 December from 18:15 to 18:31 (`confirm/final-2`, e51f420c…). **Every condition for the opening holds.**

| Condition | P | B, or the limit | Holds |
| --- | ---: | ---: | --- |
| Words on made sounds, agreed / other kinds | 0 / 3 | 6 / 11 | yes |
| `noise`, new text | 0 | 0 | yes |
| `first_use`, cohorts with more exact misses than B | 0 of 8 | 0 | yes |
| `controls`, new forbidden forms on `controls` / `syntax` | 0 / 0 | 0 / 0 | yes |
| `latency`, warm p95 | 22.27 ms | 21.98 ms, limit 24.18 | yes |
| `size` | 995,765,359 bytes | 1,000,000,000 | yes |
| December, original references | 5.46% | 5.55% + 0.10 | yes |
| December, corrected references | 4.64% | 5.27% + 0.10 | yes |
| Passages of real lost words, sharper instructions | 1 | 2 | yes |

- **Texts.** None of P's 4,395 raw texts differs from the first attempt, and none of B's on the 14 open sets from W10's. The repaired stages changed 157 delivered texts of P and 77 of B.
- **Latency.** P takes 1.01 times as long as B at p95. The warm pass counted at the first try: load 3.5 before and 3.0 after, other programs on 11% of the GPU. With 300 ms of rest before each clip p95 is 58.6 ms for P and 58.9 ms for B.
- **Lost passages.** "No more than B" would have held as well. With the first instructions the count is 2 against 4. The three judges of each file agreed on 56 of 57 cases. On 24 December the count was 0 against 3 and 3 against 5.
- **The eight technical cohorts** give 5.42% again, against 6.88% for B. The jargon goal stays missed.
- The `general` gate for product work fails as before: the gain is below 0.5 points and 20 new multiword deletions remain.
