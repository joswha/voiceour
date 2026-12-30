// The paper. Every measured number comes from numbers.json, which numbers.py makes from the committed evidence.
// Build: see README.md beside this file. No packages, no network.

#let n = json("numbers.json")
#let dev = n.developer
#let gen = n.general
#let cut = n.cuts
#let train = n.training
#let speed = n.speed
#let lists = n.lists
#let judges = n.judges
#let fail = n.failures
#let first = n.votes.first
#let second = n.votes.second
#let refs = n.references
#let cited = n.cited

#let title = "Dictating Exact Values: A Speech Recognizer under 1 GB"
#set document(title: title, author: ())
#set page(
  paper: "a4", margin: (x: 2.7cm, top: 2.4cm, bottom: 2.3cm), numbering: "1",
  header: context if counter(page).get().first() > 1 { set text(8.5pt, fill: luma(90)); [Draft for discussion, 30 December 2026 #h(1fr) Dictating exact values: a speech recognizer under 1 GB] },
)
#set text(font: "Libertinus Serif", size: 10.5pt, lang: "en")
#set par(justify: true, leading: 0.62em, spacing: 0.95em)
#set heading(numbering: "1.1")
#show heading.where(level: 1): set text(13pt)
#show heading.where(level: 1): set block(above: 1.5em, below: 0.85em)
#show heading.where(level: 2): set text(11pt)
#show heading.where(level: 2): set block(above: 1.45em, below: 0.8em)
#show link: set text(fill: rgb("#1c4e80"))
#show figure.caption: it => { set text(9.2pt); set par(justify: true, leading: 0.55em); align(left, it) }
#show figure.where(kind: table): set figure.caption(position: top)
#show figure: set block(above: 1.35em, below: 1.35em)
#show raw: set text(font: "DejaVu Sans Mono", size: 0.84em)
#set table(stroke: none, inset: (x: 5pt, y: 3pt))
#show table: set text(9.2pt)
#show table: set par(justify: false)

#let blue = rgb("#1f5fa8")
#let orange = rgb("#c4560f")
#let purple = rgb("#7a3b9a")
#let green = rgb("#4f8a3c")
#let gray = luma(110)
#let top = table.hline(stroke: 0.8pt)
#let mid = table.hline(stroke: 0.4pt)
#let end = table.hline(stroke: 0.8pt)
#let lead(body) = [*#body.*]
#let dot(x, y, r, fill: none, stroke: none) = place(std.top + left, dx: x - r, dy: y - r, circle(radius: r, fill: fill, stroke: stroke))
#let label(x, y, body, w: 60pt, at: center, size: 8pt, fill: black) = place(std.top + left, dx: x, dy: y, box(width: w, align(at, text(size, fill: fill, body))))
#let seg(x1, y1, x2, y2, stroke: 0.5pt) = place(std.top + left, line(start: (x1, y1), end: (x2, y2), stroke: stroke))
#let canvas(w, h, body) = box(width: w, height: h, body)
#let upright(x, y, w, body) = place(std.top + left, dx: x - w / 2, dy: y - 5pt, rotate(-90deg, box(width: w, align(center, text(8.5pt, body)))))

// ---------------------------------------------------------------- title

#align(center)[
  #text(16.5pt, weight: "bold", hyphenate: false, title)
  #v(0.35em)
  #text(10.5pt)[Authors to be decided]
  #v(0.1em)
  #text(9.5pt, fill: gray)[Draft for discussion, 30 December 2026. Not submitted and not reviewed by anyone outside the project.]
]
#v(0.5em)

#block(inset: (x: 0.7cm))[
  #set text(9.8pt)
  #align(center, strong[Abstract])
  Dictated requests to software agents contain paths, addresses, commands and codes. One wrong character can make such a value useless. We test how well a compact recognizer can keep them. Our research system, Pair, takes #speed.total~MB. A trained transducer with 0.6 billion parameters writes a first transcript and keeps alternatives where its search is uncertain. A second recognizer and a small language model then rescore each uncertain span on its own. On #dev.sealed_pair.recordings VoiceCodeBench recordings by speakers outside our development set, the transducer with its search has a word error rate of #dev.no_judges.wer, and rescoring lowers it to #dev.sealed_pair.wer. The recognizer of our dictation app has #dev.sealed_shipping.wer. By our own count, which accepts spoken forms such as "dot", Pair recovers #dev.sealed_pair.values of #dev.sealed_pair.of values and the app's recognizer #dev.sealed_shipping.values. To write the values in their exact form, Pair needs a formatter. On all 300 recordings, 91 of them used in development, its #dev.all_pair.wer is below the #dev.field.wer of the best of #dev.field.runs public leaderboard runs. A far larger model that was adapted to such speech is reported to recover more values. On audiobooks and meetings Pair is worse than the app's recognizer. There an unweighted vote of five recognizers with 8.5 billion parameters reaches #second.rows.V.mean in a test frozen beforehand, against #second.rows.best.mean for the best of #second.runs public runs. Without Pair the other four reach #second.without_pair. On #refs.clips parliamentary clips, corrected references move the same vote from #refs.systems.vote.original_place to #refs.systems.vote.corrected_place place among #refs.runs public runs. Two engineering results follow: the earliest moment at which a stream can be cut exactly as an offline reader would cut it, and mixed-precision training steps that save #train.saved of the time of 48 updates. We also list trials that failed.
]
#v(0.3em)

// ---------------------------------------------------------------- 1

= Introduction

People now dictate requests to coding agents. Such a request mixes plain language with exact values. "Open source slash payments slash client dot t s" must become a path that exists. A recognizer can write nearly every word correctly and still spoil the request, because one wrong letter sends the agent to the wrong file.

We use VoiceCodeBench @vcb as a stand-in for such speech. It holds 300 recordings of scripted workplace dictation by 85 people with #dev.all_pair.of annotated values of 26 types, among them paths, addresses, commands, amounts and codes. Only 55 recordings are technical; the others come from finance, health care, logistics and other office work. What they share with requests to agents are the exact values. We test no spontaneous requests.

The system must run on the user's own computer. We set a limit of 1 GB for all files. When it reads short dictations one after another, decoding and text processing may take at most 1.1 times as long as with the recognizer in our dictation app Voiceour and at most 50 ms, both at the 95th percentile.

Two recognizers with open weights and different designs fit: the transducer TranscribePsy2 0.6B @psy2 and the CTC recognizer Granite Speech 5.0 470M TurboCTC @granite. We trained the transducer for such speech. An early version still lost #dev.lost_before of the 440 values in our 91 development recordings. For #dev.held_before of them the right words stood in its search, close behind the words that it chose. This suggested a division of work: the transducer proposes, and the other recognizer and a small language model choose. We call the resulting system _Pair_.

We report the following.

+ #lead[Dictation with exact values] On the evaluation recordings Pair makes #dev.share_of_shipping of the word errors of the app's recognizer. Most of this gain comes from the trained transducer and its search (@developer).
+ #lead[Local rescoring] In a replay of the development recordings with the same networks, rescoring each uncertain span on its own leaves #lists.edits word errors. Rescoring the 64 best whole texts leaves #lists.n64.edits, and the 1,024 best #lists.n1024.edits (@lists).
+ #lead[General speech] On audiobooks and meetings Pair is worse than the app's recognizer. A vote of four small recognizers is better than it, and a vote of five recognizers makes fewer errors than each of #second.runs public runs (@votes).
+ #lead[References] On parliamentary speech the choice between original and corrected references strongly changes the order of recognizers (@references).
+ #lead[Engineering] We give the earliest moment at which a stream can be cut as an offline reader would cut it (@long) and shorten training steps with lower precision (@training).

Our counts on VoiceCodeBench are our own and no official score. We had set two goals for Pair, a word error rate below 5% on general speech and on technical dictation, and it missed both. The votes exist only as research programs. @limits collects the limits.

// ---------------------------------------------------------------- 2

= Related work

#lead[Speech with exact values] VoiceCodeBench scores whether transcripts keep structured values @vcb. The Open ASR Leaderboard @board publishes the transcripts of many systems on it @bucket. Besimple adapted Inkling, a model of Thinking Machines with 975 billion parameters in total and 41 billion active for a token @inklingcard, with a low-rank adapter on 100 hours of targeted speech and a replay set. It reports #cited.inkling_values of #dev.all_pair.of values @inkling. Since 16 October 2026 the publisher ranks systems on a private set @standings, so no result on the public recordings is a place in its present standings.

#lead[Rescoring and combination] Second passes over the hypotheses of a transducer are well studied: rescoring with an attention decoder @twopass, deliberation over the first text and the sound @deliberation, joint search with a CTC branch @jointsearch and fusion with a separate acoustic model @amfusion. Other work combines frame- and label-synchronous recognizers @framelabel or rescores the union of two lists @combination. Lists of whole texts lose coverage as recordings grow. Confusion networks came into use partly for this reason @mangu, and later work searches them directly @filimonov. Asking a specialist only where a lattice is uncertain goes back at least to code-breaking @codebreaking. Pair follows these ideas with its own parts: a separately trained CTC recognizer scores each open alternative of a transducer by its alignment sum over the whole transcript @ctc. We report how far this goes and do not claim the idea.

#lead[Voting] ROVER aligns the outputs of several recognizers and votes on each word @rover. Our votes are a plain form of it without confidence scores.

#lead[Averaging weights] The mean of several fine-tuned models @soups and a step back toward the published weights @wiseft can improve robustness after fine-tuning. For speech recognition, averages of domain experts reduced forgetting, but not for every model @plantinga. We use both operations.

#lead[References] Artificial Analysis corrected the test texts of VoxPopuli and Earnings-22 and showed that some comparisons reverse @aawer. Lebryk et al. found that recognizers which lead on original references also reproduce more of their errors @lebryk.

#lead[Long recordings] Chiu et al. read overlapping windows and merge the texts @overlap. Hybrid segmentation cuts at a long pause between a least and a greatest length @hybrid; our cuts follow a similar rule. Kim verifies early drafts of an offline recognizer against the complete sound at the end @devl. That a decoder may commit what the future cannot change is an old idea for words in a lattice @immortal. We apply it to cuts in front of a recognizer that needs a whole piece.

#lead[Transducer training] The transducer loss sums over all alignments @rnnt, and the token-and-duration transducer adds jumps over frames @tdt. Pruned RNN-T finds the region that matters in a cheap first pass @pruned. Flash RNN-T @flashrnnt and FlashTransducer @flash compute the full lattice with less memory; the latter uses 16-bit inputs with 32-bit sums. We select nodes by their probability in a low-precision first pass and correct the reported loss. We did not run these implementations and claim no lead over them.

// ---------------------------------------------------------------- 3

= System <system>

#let node(x, y, w, h, body, dashed: false, tint: white) = place(std.top + left, dx: x, dy: y, rect(width: w, height: h, radius: 3pt, fill: tint, stroke: (paint: if dashed { orange } else { black }, thickness: 0.6pt, dash: if dashed { "dashed" } else { none }), inset: 3pt, align(center + horizon, { set par(justify: false); text(8pt, hyphenate: false, body) })))
#let arrow(x1, y1, x2, y2, dashed: false) = {
  let paint = if dashed { orange } else { black }
  let (dx, dy) = ((x2 - x1) / 1pt, (y2 - y1) / 1pt)
  let l = calc.sqrt(dx * dx + dy * dy)
  let (ux, uy) = (dx / l, dy / l)
  place(std.top + left, line(start: (x1, y1), end: (x2 - ux * 4pt, y2 - uy * 4pt), stroke: (paint: paint, thickness: 0.6pt, dash: if dashed { "dashed" } else { none })))
  place(std.top + left, polygon(fill: paint, (x2, y2), (x2 - ux * 5pt - uy * 2pt, y2 - uy * 5pt + ux * 2pt), (x2 - ux * 5pt + uy * 2pt, y2 - uy * 5pt - ux * 2pt)))
}

#figure(
  canvas(442pt, 158pt, {
    node(0pt, 47pt, 50pt, 30pt)[Recording]
    node(74pt, 4pt, 92pt, 38pt, tint: rgb("#e9f0f8"))[*Transducer*\ 0.6 B parameters]
    node(74pt, 82pt, 92pt, 38pt, tint: rgb("#e9f0f8"))[*Granite specialist*\ CTC, 470 M]
    node(190pt, 4pt, 84pt, 38pt)[Beam search,\ four-gram]
    node(298pt, 4pt, 66pt, 38pt)[First text, uncertain spans]
    node(190pt, 82pt, 84pt, 38pt, tint: rgb("#e9f0f8"))[*Language model*\ 135 M parameters]
    node(298pt, 66pt, 66pt, 34pt, tint: rgb("#fdf3e7"))[*Rescoring of each span*]
    node(394pt, 66pt, 48pt, 34pt)[Text]
    node(74pt, 132pt, 92pt, 26pt, dashed: true)[Other recognizers]
    node(298pt, 132pt, 66pt, 26pt, dashed: true)[Equal vote]
    arrow(50pt, 56pt, 74pt, 26pt)
    arrow(50pt, 68pt, 74pt, 98pt)
    arrow(166pt, 23pt, 190pt, 23pt)
    arrow(274pt, 23pt, 298pt, 23pt)
    arrow(331pt, 42pt, 331pt, 66pt)
    seg(166pt, 93pt, 178pt, 93pt)
    seg(178pt, 93pt, 178pt, 73pt)
    arrow(178pt, 73pt, 298pt, 73pt)
    arrow(274pt, 92pt, 298pt, 92pt)
    arrow(364pt, 83pt, 394pt, 83pt)
    arrow(166pt, 145pt, 298pt, 145pt, dashed: true)
    arrow(331pt, 100pt, 331pt, 132pt, dashed: true)
    seg(364pt, 145pt, 418pt, 145pt, stroke: (paint: orange, thickness: 0.6pt, dash: "dashed"))
    arrow(418pt, 145pt, 418pt, 100pt, dashed: true)
  }),
  caption: [Pair (solid) and the votes for general speech (dashed). Both are research systems. The transducer proposes; the Granite specialist and the language model judge only the spans that its search leaves uncertain. The #speed.total MB of Pair do not include the dashed part.],
) <fig-system>

== A first text and its uncertain spans <spans>

TranscribePsy2 0.6B is a token-and-duration transducer @tdt. We trained the upper 12 of its 24 encoder blocks, its label predictor and its joint network. The weights in use are three quarters of the way from the published weights to the mean of two such runs. A beam search with eight hypotheses adds a four-gram language model over the same label pieces, subtracts part of the transducer's own label prior and charges words that a spelling list does not know.

The search returns a first text. It also records the hypotheses that lost against this text and where they differ from it. Differences that touch or overlap form one _uncertain span_; its wordings are the _alternatives_. In a request to open `source/payments/client.ts`, for example, the search may keep "payment" beside "payments" and "clients" beside "client". These are two spans with two alternatives each. We keep up to eight alternatives of a span under each of three settings of the search's scores, if they lie within six nats of the best. @rules gives the exact rules.

== Rescoring one span at a time <judges>

Each span is judged on its own. To score an alternative $a$, we put it into the first text and leave every other span as it is. Every term below is the difference between this text and the first text.

#set math.equation(numbering: "(1)")
$ S(a) = & Delta T(a) + alpha Delta F(a) - kappa Delta Q(a) + gamma Delta n(a) + Delta s(a) \
  & + lambda Delta C(a) + mu Delta L(a) + delta min(0, Delta m(a)) + rho Delta r(a). $ <score>
#set math.equation(numbering: none)

The first line holds what the search recorded: the transducer's log score $T$, the four-gram $F$, the transducer's own prior $Q$, the number $n$ of label pieces and the charge $s <= 0$ for unlisted words. The second line holds the judges. $C$ is the log of the probability that the Granite specialist gives the whole transcript, summed over all alignments of the transcript to the recording. $L$ is the log probability of the written text under SmolLM2-135M @smollm2, from the first change to 64 tokens after the last one. The net number of lost words costs $delta$ for each, where $m$ counts words. The number $r$ counts exact matches with 36,007 names from public software catalogues. The weights are $alpha = 0.2$, $kappa = 0.3$, $gamma = 0.75$, $lambda = 0.6$, $mu = 0.7$, $delta = 2$ and $rho = 2$. They were chosen on the development recordings and on open general speech.

The best alternatives of all spans go into the text together. So the work grows with the number of alternatives, not with the number of their combinations. Three rules complete the system. Alternatives that differ only in case or in marks at the edge of words are judged as one and then written as the search and the language model prefer. A text appears only if the transducer hears a word without its language model and Granite hears one too. On #dev.sounds.of generated sounds without speech, such as hum, breath and clicks, Pair writes words on #dev.sounds.pair and the app's recognizer on #dev.sounds.shipping. A recording over 90 seconds is read in pieces (@long).

== Files

@sizes lists the files. Most matrices of the two recognizers have 5 bits, rounded with error feedback in the manner of GPTQ @gptq; the transducer's label side and some Granite matrices keep 8. A native program runs the networks on the graphics processor of a Mac and the search on two processor threads.

#figure(
  table(
    columns: 3, align: (left, right, left),
    top, [File], [MB], [Role], mid,
    [Transducer, mostly 5 bits], speed.files.recognizer, [writes the first text and the alternatives],
    [Granite specialist, mostly 5 bits], speed.files.granite, [judges by the sound],
    [Four-gram and spelling list], speed.files.language, [guide the search],
    [SmolLM2-135M, 6 bits], speed.files.decoder, [judges the written text],
    [Catalogue names], speed.files.names, [reward for exact names], mid,
    [*All files*], [*#speed.total*], [], end,
  ),
  caption: [Files of Pair, in millions of bytes.],
) <sizes>

== Training speech <data>

The transducer took one pass over #train.hours hours (@speech). The Granite specialist trained the upper 8 of its 16 encoder blocks on #train.hours_granite hours of the same kinds. In every update it also had to stay close to the published model on #train.hours_replay hours of general speech. We use the mean of three such runs.

#figure(
  table(
    columns: 3, align: (left, right, left),
    top, [Speech for the transducer], [Hours], [Labels], mid,
    [YODAS @yodas, The People's Speech @peoples, Hacker Public Radio @hpr, EVI telephone calls @evi], [#train.hours_real], [our recognizers and captions],
    [Synthesized from scripts], [#train.hours_made], [the script as spoken],
    [LibriSpeech, AMI, VoxPopuli, The People's Speech and FLEURS, training parts], [#train.hours_general], [the published model's own reading],
    [Recorded technical sentences of one speaker], [#train.hours_technical], [the sentence],
    [Generated sounds without speech], [#train.hours_silent], [empty], end,
  ),
  caption: [Training speech of the transducer.],
) <speech>

A generator wrote the scripts. It fills sentence patterns with new values and takes routes of public web services, file names of public repositories, example commands and census names as material. Text-to-speech programs read them. No recording, script or value of VoiceCodeBench was used for training. But the training was aimed at this task: the generator covers the same types of values, and errors on the development recordings guided it. Early scripts, for example, had too few plural folder names. Nobody listened to the real speech, and its labels are decisions of recognizers (@labels).

== Votes for general speech <third>

The transducer limits Pair: words that only Granite hears never enter the text. For general speech we therefore also test votes, for research only. Each _voter_ is a complete transcript of one recognizer, aligned to a _base_ text. A change can win only if more voters have it than have the words of the base, the base itself counted. If several changes at one place can win, the one with the largest lead does. No voter has a weight, and no threshold is fitted. If Pair's transcript contains dictated structure, such as "dot" or "slash" between the parts of an address, the votes return it unchanged. This is so for all 91 development recordings.

- _Vote-3:_ the base is Pair. The voters are the own transcript of its Granite specialist and Cohere Transcribe 2 Nano @mack @cohere with 456 million parameters. About 1.7 billion parameters in all.
- _Vote-4:_ the base is the app's recognizer. The voters are Pair, its Granite specialist and Nano. About 2.2 billion parameters.
- _Vote-5:_ the base is Pair. The voters are the app's recognizer, Granite Speech 4.1 2B @granite41, Cohere Transcribe 03-2026 @cohere03 and MOSS Transcribe preview 2B @moss. About 8.5 billion parameters. For the last three we use the transcripts that the leaderboard publishes.

// ---------------------------------------------------------------- 4

= Evaluation <protocol>

#lead[Measures] The word error rate (WER) counts replaced, missing and added words. On VoiceCodeBench we use the leaderboard's version: the reference is the script as spoken, "dot" and not ".", and both sides pass its normalizer. Our copy returns the published WER of every public run that we checked. The current version of the benchmark's paper uses another WER that accepts either form of each value; the two cannot be compared. A value is _recovered_ if a judge finds that the transcript identifies it, even in spoken form. "Source slash main dot py" can identify `source/main.py`. A recording is _complete_ if all its values are recovered.

#lead[Our count of values] The leaderboard lets a language model decide which values are recovered, in spoken or written form. We use fixed rules instead, tuned on its decisions about other systems on the development recordings. They agree with it in #dev.coverage.agreement of those decisions and in #dev.coverage.agreement_sealed on the other recordings. For the public run with the most values they count #dev.coverage.best_by_our_rules where the leaderboard has #dev.field.values. We do not know how far they err on Pair, whose spoken style is unusual.

#lead[Development and evaluation recordings] A digest of the speaker's name splits the 300 recordings into #dev.dev_pair.recordings development recordings by 26 people and #dev.sealed_pair.recordings evaluation recordings by 59 others. The development recordings guided every choice. We compared nine configurations on open data. The one reported here went on although it missed one condition by a single spelled string of 138. It was then read once on the evaluation recordings. A first attempt had stopped before that, because of a fault in the app's text processing and a slow program; both were repaired, and the transcripts did not change. The evaluation recordings were not new to the project. Four earlier waves of work had scored other systems on them, and their results were known.

#lead[Frozen tests] We call a test _frozen_ if the systems, the rules for success and the digests of all inputs were pushed to the public repository before Pair or a vote read the new recordings. This is no outside registration, and the project ran all tests itself. The test on nine corpora is weaker than the others. Three of its corpora are development clips, and its measure, with corrected references, was chosen after its development result was known. @tests lists what each test shares with development.

#figure(
  table(
    columns: (auto, auto, auto, 1fr), align: (left, right, left, left),
    top, [Test], [Recordings], [Frozen], [Shared with development], mid,
    [VoiceCodeBench, evaluation part], [209], [yes], [no speakers; scored before for other systems],
    [Nine corpora], [3,569 new], [yes], [three of the nine are development clips; App Granite had read VoxPopuli and Earnings-22 before],
    [Technical dictation, eight sets], [664], [no], [read in both attempts; six sets by a speaker who is in the training speech, three with shared sessions],
    [Indian English @monsoon], [2,102], [yes], [one text also occurs in training],
    [Six corpora], [#first.clips], [yes], [other clips of most LibriSpeech and AMI speakers],
    [LibriSpeech and AMI], [#second.clips_read], [yes], [the same], end,
  ),
  caption: [The tests of this paper.],
) <tests>

#lead[Corpora and means] General speech comes from LibriSpeech @librispeech, AMI meetings @ami, Earnings-22 @earnings, VoxPopuli @voxpopuli, FLEURS @fleurs and others. A result over several sets is the mean of their rates. LibriSpeech clean and other count as two sets.

#lead[Intervals] Intervals are 95% intervals from redrawn data, with 10,000 draws unless we say otherwise. On VoiceCodeBench and the technical sets we redraw recordings. This can be too narrow, because speakers repeat @bootstrap. Elsewhere we redraw speakers, sessions, calls or sentences.

#lead[Baseline] _App Granite_ is the recognizer of our app: the published Granite Speech 5.0 470M TurboCTC in 8 bits, read by our native program, before any text processing of the app. The leaderboard's own run of the same model has #dev.public_shipping.wer and #dev.public_shipping.values values, App Granite #dev.all_shipping.wer and #dev.all_shipping.values. We did not find out why they differ.

#lead[Public runs] We read the leaderboard's public files on 30 December 2026. #dev.field.runs runs had scores for VoiceCodeBench.

#lead[Machines] Native results come from one Mac with an M5 Ultra. Training ran there and on a GeForce RTX 2070 SUPER.

// ---------------------------------------------------------------- 5

= Dictation with exact values <developer>

@main holds the main result. On the evaluation recordings Pair makes #dev.share_of_shipping of the word errors of App Granite and recovers #dev.values_gain points more of the values (#dev.values_gain_ci). On all 300 recordings its #dev.all_pair.wer is below the #dev.field.wer of the best public run. Among the #dev.small.runs public runs with at most 1.3 billion known parameters the best figures are #dev.small.wer, #dev.small.values values and #dev.small.complete complete recordings, not all from one run. @field shows the public runs.

The values count here in spoken or written form; @firm gives the exact written ones.

Most of the recordings are not technical. On the #dev.technical.recordings technical recordings of the development part Pair makes #dev.technical.pair.wer word errors and recovers #dev.technical.pair.values of #dev.technical.values values, App Granite #dev.technical.shipping.wer and #dev.technical.shipping.values.

#figure(
  table(
    columns: 6, align: (left, right, right, right, right, left),
    top, [System], [Parameters], [WER], [Values], [Complete], [Values counted by], mid,
    table.cell(colspan: 6)[_The #dev.sealed_pair.recordings evaluation recordings, #dev.sealed_pair.of values_],
    [*Pair*], [1.2 B], [*#dev.sealed_pair.wer* (#dev.sealed_pair.wer_ci)], [*#dev.sealed_pair.values*], [#dev.sealed_pair.complete], [our rules],
    [App Granite], [0.47 B], [#dev.sealed_shipping.wer (#dev.sealed_shipping.wer_ci)], [#dev.sealed_shipping.values], [#dev.sealed_shipping.complete], [our rules], mid,
    table.cell(colspan: 6)[_All 300 recordings, #dev.all_pair.of values_],
    [*Pair*], [1.2 B], [*#dev.all_pair.wer* (#dev.all_pair.wer_ci)], [*#dev.all_pair.values*], [#dev.all_pair.complete], [our rules],
    [App Granite], [0.47 B], [#dev.all_shipping.wer (#dev.all_shipping.wer_ci)], [#dev.all_shipping.values], [#dev.all_shipping.complete], [our rules],
    [Fourier 2B, lowest public WER], [#dev.lowest.parameters B], [#dev.lowest.wer], [#dev.lowest.values], [#dev.lowest.complete], [leaderboard],
    [Odesa 1 Fast, most public values], [not stated], [#dev.most_values.wer], [#dev.most_values.values], [#dev.most_values.complete], [leaderboard],
    [TranscribePsy2 0.6B, our start], [#dev.start.parameters B], [#dev.start.wer], [#dev.start.values], [#dev.start.complete], [leaderboard],
    [Adapted Inkling @inkling], [975 B], [another measure], [#cited.inkling_values], [#cited.inkling_complete], [its publisher],
    [Best in the benchmark's paper @vcb], [not stated], [another measure], [#cited.paper_values], [#cited.paper_complete], [the paper], end,
  ),
  caption: [VoiceCodeBench. Parentheses hold 95% intervals. The benchmark's paper gives its systems the sound alone; Pair uses a spelling list and catalogue names and was tuned on 91 of the 300 recordings. The paper's system with the most values has a WER of #cited.paper_wer by the paper's own measure, and its lowest WER is #cited.paper_best_wer.],
) <main>

#let plot-field = {
  let (w, h) = (300pt, 168pt)
  let (x0, x1, y0, y1) = (0, 19, 650, 1420)
  let px(v) = 40pt + (v - x0) / (x1 - x0) * w
  let py(v) = 6pt + (y1 - v) / (y1 - y0) * h
  canvas(442pt, h + 38pt, {
    for v in (700, 800, 900, 1000, 1100, 1200, 1300, 1400) {
      seg(40pt, py(v), 40pt + w, py(v), stroke: 0.3pt + luma(225))
      label(6pt, py(v) - 4.5pt, str(v), w: 30pt, at: right)
    }
    for v in range(0, 20, step: 2) { label(px(v) - 15pt, h + 10pt, str(v), w: 30pt) }
    seg(40pt, h + 6pt, 40pt + w, h + 6pt)
    seg(40pt, 6pt, 40pt, h + 6pt)
    label(40pt, h + 23pt, [Word error rate, %], w: w, size: 8.5pt)
    upright(4pt, h / 2 + 6pt, 90pt)[Values recovered]
    for (x, y, size) in dev.points {
      if size == 1 { dot(px(x), py(y), 2.6pt, fill: green) } else if size == 2 { dot(px(x), py(y), 2.4pt, stroke: 0.7pt + luma(90)) } else { dot(px(x), py(y), 1.8pt, fill: luma(165)) }
    }
    seg(40pt, py(1405), 40pt + w, py(1405), stroke: (paint: orange, thickness: 0.7pt, dash: "dashed"))
    label(px(7.4), py(1405) + 2pt, [Adapted Inkling, 975 B: 1,405 values, another WER], w: 210pt, at: left, size: 7.6pt, fill: orange)
    dot(px(dev.pair_point.at(0)), py(dev.pair_point.at(1)), 4pt, fill: blue)
    label(px(dev.pair_point.at(0)) + 6pt, py(dev.pair_point.at(1)) - 0.5pt, [*Pair*], w: 40pt, at: left, size: 8.5pt, fill: blue)
    dot(px(dev.shipping_point.at(0)), py(dev.shipping_point.at(1)), 4pt, fill: purple)
    label(px(dev.shipping_point.at(0)) - 96pt, py(dev.shipping_point.at(1)) - 4.5pt, [App Granite], w: 90pt, at: right, size: 8pt, fill: purple)
    label(352pt, 18pt, [Public runs], w: 80pt, at: left, size: 8.5pt)
    dot(358pt, 40pt, 2.6pt, fill: green); label(365pt, 35.5pt, [at most 1.3 B], w: 80pt, at: left)
    dot(358pt, 56pt, 2.4pt, stroke: 0.7pt + luma(90)); label(365pt, 51.5pt, [more than 1.3 B], w: 80pt, at: left)
    dot(358pt, 72pt, 1.8pt, fill: luma(165)); label(365pt, 67.5pt, [size not stated], w: 80pt, at: left)
  })
}
#figure(
  plot-field, placement: auto,
  caption: [Values recovered, of #dev.all_pair.of, against WER for the #dev.field.runs public runs on VoiceCodeBench and for the two systems of this paper. The leaderboard's judge counted the values of the public runs, our rules those of Pair and App Granite. #dev.unknown_size runs do not state a size.],
) <field>

== What each part brings

@steps follows the errors on the development recordings from the published transducer to Pair. The rows are stages of the project and no clean experiment: search settings changed along the way. Beam search with the four-gram brought the largest step. On the evaluation recordings we read only two of our systems: the trained transducer with its search, without judges, and the complete Pair. The first has a WER of #dev.no_judges.wer and recovers #dev.no_judges.values values. The judges remove #dev.judges_less of its #dev.no_judges.edits word errors and add #dev.judges_values values. So most of the lead over App Granite comes from the transducer, its training and its search.

#figure(
  table(
    columns: 4, align: (left, right, right, right),
    top, [Stage, on the development recordings], [Word errors], [Fewer by], [Values of 440], mid,
    ..([Published transducer, greedy reading], [Beam search with four-gram], [Training, and later search settings], [Rescoring of each span, replayed], [Native program, with cuts over 90 s]).zip(dev.steps).map(((name, x)) => (name, [#x.edits], [#x.less], [#x.values])).flatten(), end,
  ),
  caption: [Word errors, of 11,072 words, and values by stage. These recordings also chose the settings, so the numbers are optimistic.],
) <steps>

@parts takes away one judge at a time and leaves all other weights as they are. The cost is a score that we used for tuning: word errors plus three for each lost value. Taking Granite away cost most. The charge for lost words is not clearly useful. The judges can also do harm: on one of eight technical sets, with 15 recordings, they raised the number of missed terms from #dev.harm.at(0) to #dev.harm.at(1).

#figure(
  table(
    columns: 3, align: (left, left, left),
    top, [Taken away], [Cost, development recordings], [WER on general speech, points], mid,
    [Granite as judge], [#judges.granite.cost (#judges.granite.cost_ci)], [#judges.granite.december (#judges.granite.december_ci)],
    [Language model], [#judges.model.cost (#judges.model.cost_ci)], [#judges.model.december (#judges.model.december_ci)],
    [Charge for lost words], [#judges.charge.cost (#judges.charge.cost_ci)], [#judges.charge.december (#judges.charge.december_ci)], end,
  ),
  caption: [Change when one part is taken away. Higher is worse. The replay uses an earlier version of Pair with the same networks, before Granite scored each word in the case that it would write itself. General speech is the mean of nine open corpora. The same data chose the weights.],
) <parts>

== Rescoring spans against rescoring whole texts <lists>

The usual way to use a second recognizer is to rescore the $N$ best whole texts. We did this with the same networks and weights. The $N$ best combinations of alternatives by the search's own scores were each scored completely, by Granite's alignment sum and by the language model on the whole written text. @nbest shows the result. With 64 whole texts the best one leaves #lists.n64.edits word errors and #lists.n64.values values, with 1,024 it leaves #lists.n1024.edits and #lists.n1024.values. Rescoring each span on its own leaves #lists.edits and #lists.values, and it scores only #lists.scored alternatives for a recording on average. We did not measure the time of either way, and we did not repeat the comparison on unseen dictation.

The likely reason is the length of these recordings. The search finds #lists.spans spans in one on average, #lists.open of them with a real choice, and their alternatives combine to about #lists.millions million texts at the median. On short general clips, with #lists.short_open such spans on average, there is little difference. Up to 64 whole texts reach #lists.short_64 and local rescoring #lists.short_local, and #lists.short_changed of #lists.short_clips transcripts differ. Judging the spans apart loses little. When we scored the 64 best local combinations once more as whole texts, #lists.again.edits word errors and #lists.again.values values remained. We did not test joint beam search or lattice rescoring.

#let plot-lists = {
  let (w, h) = (250pt, 112pt)
  let px(k) = 40pt + k / 10 * w
  let py(v) = 6pt + (325 - v) / 75 * h
  canvas(306pt, h + 38pt, {
    for v in (260, 280, 300, 320) {
      seg(40pt, py(v), 40pt + w, py(v), stroke: 0.3pt + luma(225))
      label(6pt, py(v) - 4.5pt, str(v), w: 30pt, at: right)
    }
    for k in (0, 2, 4, 6, 8, 10) { label(px(k) - 18pt, h + 10pt, if k == 10 { "1,024" } else { str(calc.pow(2, k)) }, w: 36pt) }
    seg(40pt, h + 6pt, 40pt + w, h + 6pt)
    seg(40pt, 6pt, 40pt, h + 6pt)
    label(40pt, h + 23pt, [Whole texts rescored for each recording], w: w, size: 8.5pt)
    upright(4pt, h / 2 + 6pt, 70pt)[Word errors]
    let pts = lists.line.map(p => (px(calc.log(p.at(0), base: 2)), py(p.at(1))))
    for (a, b) in pts.zip(pts.slice(1)) { seg(a.at(0), a.at(1), b.at(0), b.at(1), stroke: 0.9pt + luma(80)) }
    for p in pts { dot(p.at(0), p.at(1), 2.4pt, fill: luma(80)) }
    seg(40pt, py(lists.edits), 40pt + w, py(lists.edits), stroke: (paint: blue, thickness: 1pt, dash: "dashed"))
    label(46pt, py(lists.edits) + 2.5pt, [each span on its own, about #lists.scored alternatives: #lists.edits], w: 200pt, at: left, fill: blue)
  })
}
#figure(
  plot-lists,
  caption: [Word errors on the 91 development recordings when the same networks rescore whole texts. This is a replay without cuts and without grouping by case, so local rescoring differs slightly from the native program.],
) <nbest>

== What is still lost <lost>

Pair misses #dev.coverage.misses of the 440 development values. Two causes can be told apart. Some values stand among the alternatives and are not chosen. If the best alternative of each span is chosen with the answers in hand, and all choices are applied together, the replay goes from #dev.answers.from_edits word errors to #dev.answers.edits and from #dev.answers.from_missed lost values to #dev.answers.missed. This is a diagnosis and no strict limit, because the spans were not chosen jointly. Other values seem hard for every recognizer: #dev.coverage.in_no_run of the #dev.coverage.misses are in none of #dev.coverage.runs public transcripts by our rules. For #dev.coverage.judged_runs of these runs the leaderboard has published its own decisions. By these, #dev.coverage.none_by_judge of the 440 values are in no run, the best run holds #dev.coverage.best_run and all together #dev.coverage.any_run\; Pair holds #dev.dev_pair.values by our rules. Nobody has listened to the values that all systems miss, so some references may be wrong.

== How firm the numbers are <firm>

#lead[Speakers] The intervals of @main redraw recordings. On the development recordings, redrawing speakers moves the upper end for the WER #dev.speaker.ratio times as far from the value. The same factor would put the upper end for all 300 at about #dev.speaker.upper, just above the published #dev.field.wer. This is a rough check and no interval of its own, and we have no paired comparison with the public runs.

#lead[Spoken and written form] The leaderboard's reference has "dot" where a written text has ".", and Pair writes "dot". On the development recordings Pair makes #dev.ways.script.value fewer word errors than App Granite (#dev.ways.script.ci, speakers redrawn). About half of the difference are such names of signs. If each value may take the form, spoken or written, that gives fewer errors, Pair still makes #dev.ways.kindest.value fewer (#dev.ways.kindest.ci). Against the written text Pair's raw transcript is worse, #dev.ways.written_pair against #dev.ways.written_shipping. We also have a formatter for research, a set of rules that turns dictated signs into written ones. After it Pair is better again, #dev.ways.rendered_pair against #dev.ways.rendered_shipping. The values follow the same pattern. In their exact written form Pair's raw transcripts hold only #dev.exact.raw_pair of the 440 values and those of App Granite #dev.exact.raw_shipping. After the formatter it is #dev.exact.rendered_pair against #dev.exact.rendered_shipping.

#lead[The app's text] Our app does not use this formatter. It cleans the transcript with rules of its own, which remove repeats and write some signs. After them Pair keeps #dev.after_stages.pair.values of its #dev.sealed_pair.values values on the evaluation recordings, and its WER against the spoken script rises to #dev.after_stages.pair.wer.

// ---------------------------------------------------------------- 6

= General and technical speech <general>

@general-table compares Pair with App Granite on other speech. We had set goals for the nine corpora, the technical sets and the Indian English clips. Pair missed all three. On technical dictation its lead comes from six sets by one speaker, and other sentences by him are in our training speech. On the two sets by other people its WER is not lower, although it misses fewer exact terms on both. On conversations in Indian English it is clearly better than App Granite. For a clear lead over the #gen.monsoon.runs public runs there we had asked for at most 2.457% with an upper limit below their best, #gen.monsoon.best.

On LibriSpeech and AMI Pair is worse than App Granite, by #first.pair_three points in the first test and #second.pair.change.replace("+", "") in the second. Much of this comes from meetings. In the first test Pair drops #gen.ami.pair of #gen.ami.words words there and App Granite #gen.ami.shipping.

#figure(
  table(
    columns: 5, align: (left, right, right, left, left),
    top, [Speech], [Pair], [App Granite], [Difference (95%)], [Goal for Pair], mid,
    [Nine corpora, six of them new], [#gen.nine.pair], [#gen.nine.shipping], [#gen.nine.change (#gen.nine.ci)], [below 5%: missed],
    [Technical dictation, eight sets], [#gen.eight.pair], [#gen.eight.shipping], [#gen.eight.change (#gen.eight.ci)], [below 5%: missed],
    [#h(1em)six sets by one speaker], [#gen.known.pair], [#gen.known.shipping], [#gen.known.change (#gen.known.ci)], [],
    [#h(1em)two sets by other speakers], [#gen.others.pair], [#gen.others.shipping], [#gen.others.change (#gen.others.ci)], [],
    [Indian English conversation], [#gen.monsoon.pair], [#gen.monsoon.shipping], [#gen.monsoon.change (#gen.monsoon.ci)], [at most 2.457%: missed],
    [Six corpora, first test], [#gen.six.pair], [#gen.six.shipping], [#gen.six.change (#gen.six.ci)], [],
    [LibriSpeech and AMI, second test], [#second.rows.P.mean], [#second.rows.B.mean], [#second.pair.change (#second.pair.ci)], [], end,
  ),
  caption: [WER on general and technical speech; differences in percentage points. The nine corpora use corrected references for VoxPopuli and Earnings-22, the six corpora the original ones. The technical sets are scored after the research formatter.],
) <general-table>

== Which references decide <references>

The nine corpora and the six corpora of @general-table seem to disagree. They hold different recordings, but one more reason is the references. The original text of VoxPopuli is an edited record of parliamentary speeches. Artificial Analysis corrected it for part of the test recordings @aawer, and the leaderboard now uses the corrected text. We scored #refs.clips open clips against both. The original text itself is #refs.apart away from the corrected one.

Against the original text Pair and App Granite are level (#refs.original.change points, #refs.original.ci). Against the corrected text Pair's WER is #refs.corrected.less points lower (#refs.corrected.ci). The rank correlation of the public runs between the two is #refs.correlation, and @fig-refs shows #refs.inside of the #refs.runs. The ten that are best against the original text take places #refs.from to #refs.to against the corrected one. Vote-5 falls from #refs.systems.vote.original_place to #refs.systems.vote.corrected_place place, and Nano rises from #refs.systems.nano.original_place to #refs.systems.nano.corrected_place. One explanation is that some recognizers have learned the style of the edited record and that a vote strengthens a shared style. We did not test this, and we did not check the corrected text by ear.

We draw one consequence: we claim nothing from the original VoxPopuli text. For the test that decides about the votes we chose LibriSpeech and AMI, whose references follow the words that were said.

#let plot-refs = {
  let (w, h) = (270pt, 160pt)
  let px(v) = 40pt + (v - 4.5) / 5.5 * w
  let py(v) = 6pt + (8 - v) / 7 * h
  canvas(442pt, h + 38pt, {
    for v in range(1, 9) { seg(40pt, py(v), 40pt + w, py(v), stroke: 0.3pt + luma(225)); label(6pt, py(v) - 4.5pt, str(v), w: 30pt, at: right) }
    for v in range(5, 11) { label(px(v) - 15pt, h + 10pt, str(v), w: 30pt) }
    seg(40pt, h + 6pt, 40pt + w, h + 6pt)
    seg(40pt, 6pt, 40pt, h + 6pt)
    label(40pt, h + 23pt, [WER against the original references, %], w: w, size: 8.5pt)
    upright(8pt, h / 2 + 6pt, 150pt)[WER, corrected references, %]
    for (x, y) in refs.points { if x <= 10 and y <= 8 { dot(px(x), py(y), 2.2pt, stroke: 0.7pt + luma(110)) } }
    let marks = (("Pair", refs.systems.pair, blue, 6pt, 1pt), ("App Granite", refs.systems.shipping, purple, -58pt, -13pt), ("Nano", refs.systems.nano, green, 6pt, -4.5pt), ("Vote-5", refs.systems.vote, orange, 5pt, -1pt))
    for (name, x, paint, dx, dy) in marks {
      dot(px(x.point.at(0)), py(x.point.at(1)), 3.6pt, fill: paint)
      label(px(x.point.at(0)) + dx, py(x.point.at(1)) + dy, name, w: if dx < 0pt { 52pt } else { 90pt }, at: if dx < 0pt { right } else { left }, size: 8.2pt, fill: paint)
    }
    label(326pt, 14pt, [Place among #refs.runs public runs], w: 116pt, at: left, size: 8.2pt)
    label(326pt, 26pt, [original → corrected], w: 116pt, at: left, size: 8.2pt)
    for (i, (name, x, paint, _, _)) in marks.enumerate() { label(326pt, 44pt + i * 13pt, [#name: #x.original_place → #x.corrected_place], w: 118pt, at: left, size: 8.2pt, fill: paint) }
  })
}
#figure(
  plot-refs, placement: auto,
  caption: [The same #refs.clips VoxPopuli clips against two references. Hollow circles are public runs; #refs.outside with more errors lie outside the plot. Lower is better on both axes.],
) <fig-refs>

== Two frozen tests of votes <votes>

#lead[First test, a third recognizer] Vote-3 was found on open recordings. We froze it and read half of the clips of six test sets that no system of the present work had read. It had to meet three conditions. First, it had to be at least 0.10 points better than Pair with an interval below zero. It is #first.mean.less points better (#first.mean.ci). Second, on the five corpora without VoxPopuli it had to beat App Granite with an interval below zero. This failed: #first.shipping_five.change points (#first.shipping_five.ci). Third, it had to restore at least as many passages of two or more words as it dropped. It restored #first.restored and dropped #first.dropped. @half shows each corpus. On our open general clips only #first.asked would need the third recognizer, because elsewhere Granite and Pair have the same words.

#figure(
  table(
    columns: 6, align: (left, right, right, right, right, left),
    top, [Corpus], [App Granite], [Nano], [Pair], [Vote-3], [Vote-3 − Pair (95%)], mid,
    ..first.rows.map(r => ([#r.name], [#r.shipping], [#r.nano], [#r.pair], [#r.vote], [#r.change (#r.ci)])).flatten(), mid,
    [*#first.mean.name*], [#first.mean.shipping], [#first.mean.nano], [#first.mean.pair], [*#first.mean.vote*], [*#first.mean.change* (#first.mean.ci)], end,
  ),
  caption: [First test: WER on #first.clips clips against the original references.],
) <half>

#lead[Second test, four and five recognizers] We chose Vote-4 and Vote-5 with the help of the first half. We froze both and read the LibriSpeech and AMI clips of the other half once. All public runs with transcripts for at least 98% of the clips of each set take part. Four conditions held. Vote-5 had to be at least 0.15 points better than the best public run of the first half, Cohere Transcribe 03-2026, with an interval below zero\; it is #second.best.less points better (#second.best.ci). It had to have a lower mean WER than every public run, #second.runs of them, and a lower WER on AMI than each of #second.ami_runs\; it has both. Vote-4 had to beat App Granite with an interval below zero; it does by #second.small.less points (#second.small.ci). @second-table and @forest show the results. The mean of Vote-4 is only #second.small_best_less points below that of the best public run (#second.small_best.ci), which has about as many parameters. The gain of Vote-3 over Pair repeats.

#figure(
  table(
    columns: 6, align: (left, right, right, right, right, right),
    top, [System], [LibriSpeech clean], [LibriSpeech other], [AMI, headsets], [Mean], [Place], mid,
    ..(("V", strong[Vote-5]), ("small", [Vote-4]), ("best", [Cohere Transcribe 03-2026]), ("B", [App Granite]), ("T", [Vote-3]), ("P", [Pair])).map(((k, name)) => {
      let r = second.rows.at(k)
      (name, ..r.corpora.map(x => [#x]), if k == "V" { strong(r.mean) } else { [#r.mean] }, if k == "best" { [–] } else { [#r.place] })
    }).flatten(), end,
  ),
  caption: [Second test: WER on the #second.clips clips that all systems have. _Place_ is the place that each system alone would take among #second.runs public runs, by our own scoring and by unrounded means. Cohere Transcribe 03-2026 is the best of these runs.],
) <second-table>

#let plot-forest = {
  let bars = (
    ("First test, six corpora", none, blue),
    ("Vote-3 − Pair", first.mean, blue), ("Vote-3 − App Granite, five corpora", first.shipping_five, blue), ("Pair − App Granite", first.pair_shipping, blue),
    ("Second test, LibriSpeech and AMI", none, orange),
    ("Vote-5 − best public run", second.best, orange), ("Vote-5 − best AMI run", second.best_ami, orange), ("Vote-4 − App Granite", second.small, orange), ("Vote-3 − Pair", second.third, orange), ("Pair − App Granite", second.pair, orange),
  )
  let (x, w, row) = (168pt, 210pt, 14pt)
  let px(v) = x + (v + 0.6) / 1.4 * w
  let rows = bars.len()
  canvas(442pt, rows * row + 40pt, {
    for v in (-0.6, -0.4, -0.2, 0, 0.2, 0.4, 0.6, 0.8) {
      seg(px(v), 4pt, px(v), rows * row + 8pt, stroke: if v == 0 { 0.7pt + black } else { 0.3pt + luma(215) })
      label(px(v) - 20pt, rows * row + 12pt, if v < 0 { "−" + str(-v) } else { str(v) }, w: 40pt)
    }
    label(x, rows * row + 25pt, [Difference in WER, percentage points], w: w, size: 8.5pt)
    for (i, (name, d, paint)) in bars.enumerate() {
      let y = 11pt + i * row
      if d == none { label(0pt, y - 5pt, strong(name), w: x - 8pt, at: right, size: 8.2pt); continue }
      label(0pt, y - 5pt, name, w: x - 8pt, at: right, size: 8.2pt)
      seg(px(d.bar.at(1)), y, px(d.bar.at(2)), y, stroke: 1.1pt + paint)
      dot(px(d.bar.at(0)), y, 2.4pt, fill: paint)
      label(394pt, y - 5pt, d.change, w: 36pt, at: right, size: 8.2pt)
    }
  })
}
#figure(
  plot-forest, placement: auto,
  caption: [Both frozen tests of votes. Bars are 95% intervals. Left of zero the first-named system makes fewer errors. The best public run on the three sets is Cohere Transcribe 03-2026. The best of #second.ami_runs on AMI alone is Ishiki ASR 1.0 with #second.best_ami_wer.],
) <forest>

#lead[What this lead means] It is a lead on these clips by our own scoring, not a leaderboard score. Three of the five voters are themselves public runs, one of them the best. AMI has only #second.speakers speakers here. The lead does not need Pair: the other four voters alone reach #second.without_pair, still below every public run. That is #second.without_change.replace("+", "") points more than Vote-5, and the interval of this difference reaches zero. Pair is in the vote because it writes the dictation with exact values. Nor does the lead hang on a lucky choice of voters: of #second.sets sets of four voters around Pair, #second.sets_ahead beat the best public run on the first half; the best set reached #second.sets_least and the worst #second.sets_most. The gain comes from voting, which is an old idea. No native program for these votes exists, and we did not measure their speed.

#lead[The goal for general speech] We did not test a vote against the goal of a mean below 5% on the nine corpora, because their new recordings were meant to be read once, for Pair. On the open development clips of these corpora Vote-3 has #gen.goal.vote, Vote-4 #gen.goal.four, Pair #gen.goal.pair and App Granite #gen.goal.shipping. These clips helped to choose the systems. On the new recordings Pair's mean was #gen.goal.rise points higher than on them, so a vote could land on either side of 5%.

// ---------------------------------------------------------------- 7

= Time and memory <time>

On short dictations Pair keeps its time limit. We read the #speed.clips clips of the four sets that decide one after another in three rounds and left out the first two of each round. The 95th percentile with text processing is #speed.p95.at(0) ms against #speed.p95.at(1) for App Granite. In real use a pause comes before each dictation. After a pause of 300 ms both systems are slower and exceed 50 ms, with #speed.rest.at(0) ms against #speed.rest.at(1). We had set the limit for clips without pauses. The recordings of VoiceCodeBench last 35 seconds or more, and the limit says nothing about them.

@latency shows what happens with length, measured with the earlier version of Pair that @parts uses. Pair becomes slower than App Granite, because its transducer's attention grows with the square of the length and more spans stay open. At about 50 seconds it takes #speed.lengths.at(3).ratio50 times as long at the median.

#figure(
  table(
    columns: 7, align: right,
    top, table.cell(rowspan: 2, align: left + bottom)[Median length], table.cell(colspan: 3, align: center)[Median, ms], table.cell(colspan: 3, align: center)[95th percentile, ms],
    [Pair], [App Granite], [Ratio], [Pair], [App Granite], [Ratio], mid,
    ..speed.lengths.slice(0, 4).map(r => (table.cell(align: left)[#r.seconds s], [#r.p50.at(0)], [#r.p50.at(1)], [#r.ratio50], [#r.p95.at(0)], [#r.p95.at(1)], [#r.ratio95])).flatten(), end,
  ),
  caption: [Warm decoding time by length on an M5 Ultra, clip by clip in turn, recordings read whole, without text processing. An earlier version of Pair with the same networks; ratios from unrounded times.],
) <latency>

In single runs, the process of Pair peaked at #speed.memory.whole GB on 5.5 minutes of speech without cuts. With cuts it peaked at #speed.memory.cut GB on 32 minutes and App Granite, which reads the recording whole, at #speed.memory.shipping GB. On short clips Pair needs up to #speed.work times the matrix products of App Granite for each second of speech. The short times depend on the matrix units of the M5. With these switched off for both, the 95th percentile on short clips is #speed.off95 times that of App Granite. We measured no other Mac.

// ---------------------------------------------------------------- 8

= Cutting long recordings at the earliest safe moment <long>

== The rule

Both recognizers need a whole piece of sound before they can read it. Pair cuts a recording of more than $M = 90$ s. From the start of a piece it takes the sentence ends that the transducer hears in the first $M$ seconds. It cuts at the quietest 0.3 s inside a sentence end that has a real pause, or else at the quietest 0.3 s of the range. The range goes from $M\/2$ to

$ tau(R) = min(M, R - M\/4), $

where $R$ is the length of sound from the start of the piece to the end of the recording. The last term leaves at least $M\/4$ for the last piece. While somebody still speaks, $R$ is unknown. A simple scheduler waits until $M + M\/4 = 112.5$ s have arrived, because from then on $tau = M$ whatever follows.

We call a cut _safe_ if this offline reader, which knows the whole recording, makes the same one. This does not say that cutting leaves the words unchanged. On the development recordings the same earlier version of Pair made #cut.edits_whole word errors without cuts and #cut.edits_cut with them.

== The earliest certain moment

All searches for a pause run on one grid of $h = 10$ ms: the range starts on it, the sentence ends lie on the transducer's frames of 80 ms, and every window lasts a whole number of steps that $R$ changes only through the length of the range in steps. So the cut depends on $R$ only through the whole number

$ k(R) = floor((tau(R) - M\/2) / h), quad 2250 <= k <= 4500 =: K. $

Write $C(k)$ for the cut, its place and its kind. All sound and all sentence ends that $C$ uses lie in the first $M$ seconds. So $C$ can be computed for all 2,251 values of $k$ as soon as more than $M$ seconds have arrived.

*Proposition.* _Let $q$ be the least integer in $[2250, K]$ with $C(k) = C(K)$ for all $k >= q$. Suppose that $A > M$ seconds of a piece have arrived and that the recording may end at any $R >= A$. Then the cut is the same for every possible end if and only if $k(A) >= q$. For $A <= M$ it is not even certain that a cut is made._

_Proof._ The function $k$ never falls as $R$ grows. If $k(A) >= q$, every end $R >= A$ has $k(R) >= q$ and the cut $C(K)$. If $k(A) < q$, then $q > 2250$. Since $k$ grows in single steps up to $K$, some end $R >= A$ has $k(R) = q - 1$. By the choice of $q$ its cut $C(q - 1)$ differs from $C(K)$, which a longer recording would get. If $A <= M$, the recording may end at $A$, and then it is read whole. #h(1fr) $square$

So no scheduler that must reproduce this reader's cuts and never takes one back can commit earlier, given the same sentence ends. The certain moment is the first sample after $M$ that is not before $3 M\/4 + q h$. Finding it took #cut.certificate_ms ms on one processor thread at the median.

#let timeline = {
  let px(v) = 14pt + v / 125 * 410pt
  canvas(442pt, 74pt, {
    place(std.top + left, dx: px(45), dy: 24pt, rect(width: px(90) - px(45), height: 12pt, fill: rgb("#e9f0f8"), stroke: none))
    seg(px(0), 36pt, px(125), 36pt, stroke: 0.8pt)
    for (v, t) in ((0, "0"), (45, "45"), (90, "90"), (112.5, "112.5")) { seg(px(v), 33pt, px(v), 39pt); label(px(v) - 20pt, 42pt, t, w: 40pt) }
    label(px(45), 25pt, [the cut lies in this range], w: px(90) - px(45), size: 8pt)
    label(px(0), 58pt, [Seconds since the start of the piece], w: 200pt, at: left, size: 8.5pt)
    place(std.top + left, dx: px(90), dy: 34.4pt, rect(width: px(112.5) - px(90), height: 3.2pt, fill: orange, stroke: none))
    arrow(px(90), 14pt, px(90), 32pt)
    label(px(42), 2pt, [median certain moment: just after 90 s], w: 190pt, at: left, size: 8pt)
    arrow(px(112.5), 14pt, px(112.5), 32pt)
    label(px(112.5) - 30pt, 2pt, [fixed scheduler], w: 60pt, size: 8pt)
  })
}
#figure(
  timeline,
  caption: [The cut lies between 45 and 90 s. It becomes certain somewhere in the orange stretch. For #cut.at_once of #cut.stored stored cuts this is as soon as it can be computed.],
) <fig-cut>

== Results

A program compared the computed moment with the frozen reader at each of #cut.ends_tried possible ends of short test pieces and at all #cut.stored cuts of #cut.recordings stored recordings. It found no difference and no case that could have been earlier. The certain moment is just after 90 s at the median and at #cut.average s on average, instead of 112.5 s. Of the #cut.stored cuts, #cut.joined lie in recordings that we had joined from shorter clips.

We then replayed recordings in blocks of 100 ms and measured the wait after their end. @waits shows what the fixed scheduler brings against doing all work after the end. Below 112.5 s it brings nothing. The earliest scheduler helps where the fixed one is still waiting for its last cut when the recording ends. This was so for #cut.late of our recordings, #cut.late_natural of them natural and #cut.late_joined joined. On these the median wait falls from #cut.fixed to #cut.sure ms; the ratio lies between #cut.best and #cut.worst. Part of this gain comes from reading the first 90 seconds early, and #cut.certain_before of the last cuts were certain before the end. All #cut.rows_same replays, three with each scheduler for each recording, gave the cuts and transcripts of the offline reader. This is no average gain, because the recordings were selected.

#figure(
  table(
    columns: 4, align: (left, right, right, right),
    top, [Length of the recording], [Recordings], [All work after the end, ms], [Fixed scheduler, ms], mid,
    ..cut.rows.map(r => ([#r.length], [#r.recordings], [#r.whole], [#r.early])).flatten(), end,
  ),
  caption: [Median wait after the end of a recording. Every recording over three minutes was joined from shorter ones.],
) <waits>

Early work is not free. On the longest recordings the fixed scheduler takes #cut.long_wall more active time and #cut.long_cpu more processor time than one reading at the end. On the #cut.late selected recordings the earliest one takes another #cut.wall and #cut.cpu. The words themselves do not improve.

// ---------------------------------------------------------------- 9

= Cheaper training steps for the transducer <training>

The loss $cal(L)$ of a token-and-duration transducer is the negative log probability of the labels, summed over all alignments. It needs the output of the joint network at each _node_, a pair of a frame and a label position. At a node $v$ the network gives probabilities $p_(v y)$ for the blank and the next label and, separately, for five durations. The gradient weights the log of each by its expected count over all alignments, and most counts are close to zero. Our trainer already used this. A first pass without gradients finds counts $tilde(c)_(v y)$, and a second pass computes gradients only at a set $V$ of kept nodes. By these counts, the nodes left out hold together at most 0.001 expected visits for each clip. In eight batches #train.kept of #train.nodes nodes were kept (#train.kept_percent).

We made two changes. The first pass now takes matrix inputs in 16 bits and keeps sums in 32 bits, with a new data layout. So its loss $tilde(cal(L))$ and its counts $tilde(c)$ come from slightly wrong probabilities $tilde(p)$. The second pass scores the kept nodes in 32 bits and corrects the reported loss to first order:

$ nabla cal(L) approx - sum_(v in V) sum_y tilde(c)_(v y) nabla log p_(v y), quad quad
  cal(L) approx tilde(cal(L)) - sum_(v in V) sum_y tilde(c)_(v y) (log p_(v y) - log tilde(p)_(v y)). $

The correction lowers the largest relative error of the loss from #train.loss_error_raw to #train.loss_error. It does not change the gradient, which still uses the counts of the first pass. The second change is separate: the encoder's feed-forward layers compute their backward products with 16-bit inputs.

#figure(
  table(
    columns: 3, align: (left, right, left),
    top, [On an RTX 2070 SUPER], [Time saved], [Measured on], mid,
    [First pass, scoring of the nodes], [#train.first_pass times as fast], [eight batches; #train.layout times by the layout alone],
    [Whole step, new first pass], [#train.step and #train.loss_alone], [twice four batches, fixed weights],
    [Whole step, both changes], [#train.both], [four batches, fixed weights],
    [48 updates, both changes], [#train.saved], [#train.original_seconds against #train.both_seconds s, weights moving], end,
  ),
  caption: [Training time saved. The clocks leave out loading.],
) <saved>

Over the 48 updates the two weight changes have a cosine of #train.cosine, and the losses on 63 other clips differ by #train.held_gap. We have not trained a full model with these changes, so we cannot say that the final accuracy is the same. Pair was trained without them.

// ---------------------------------------------------------------- 10

= Trials that failed <failures>

Each trial in @failed had a rule for success before it was read. We list them because they show where easy gains are not to be found.

#figure(
  table(
    columns: (1.15fr, 1.1fr, 0.95fr), align: (left, left, left),
    top, [Trial, against its own baseline], [Result], [Asked], mid,
    [Train the transducer once more, on 3,000 clips of meetings and audiobooks with human labels and 2,400 earlier ones], [Development values fall from #fail.continuation.at(0) to #fail.continuation.at(1)], [at most two lost],
    [Train on new combinations of recorded code groups], [#fail.remix.at(2) of 474 strings right; #fail.remix.at(1) if the same groups are joined back; #fail.remix.at(0) before], [five more than both],
    [Fit 30 coefficients that adjust the weights to the shape of a span], [Word errors rise from #fail.calibration.at(0) to #fail.calibration.at(1)], [15 less cost or 0.12 points, no value lost],
    [Give half of the language score to a code model with 1.5 B parameters], [Cost falls by #fail.code_model.at(0) and WER on general speech by #fail.code_model.at(1) points], [15 less cost or 0.12 points, no value lost],
    [Let a large recognizer vote inside the rescoring], [Values fall from #fail.cohere.at(0) to #fail.cohere.at(1)], [no value lost],
    [Weigh four large public recognizers by learned trust], [WER on open general speech falls by #fail.panel.at(0).replace("−", "") points, with an equal vote by #fail.panel.at(1).replace("−", ""), and one more synthetic term is lost], [no term lost],
    [Propose catalogue names that sound like the transcript; invented names set the threshold], [On technical and VoiceCodeBench recordings #fail.decoys.at(0) real names won against #fail.decoys.at(1) invented ones, and no real one had been said], [a threshold that keeps invented names out],
    [Correct the writing of names by rule], [#fail.names points more exact names], [2.5 points], end,
  ),
  caption: [Trials that missed the rule set for them, all on open recordings. The last column gives the main conditions; points are WER on general speech, and cost is the score of @parts.],
) <failed>

The trials share a pattern. More judges of the same alternatives changed little, yet much could be gained by better choices (@lost). On general speech, a greedy choice among seven transcripts with the answers in hand reaches #fail.hindsight, where an equal vote reaches #fail.equal. What is missing is knowledge of which recognizer to believe at a span. Neither trust learned from clips nor exact scores supplied it.

// ---------------------------------------------------------------- 11

= Limits <limits>

- #lead[Task] VoiceCodeBench is scripted workplace dictation. We tested no spontaneous requests to agents, and only 55 of its recordings are technical.
- #lead[Written form] Our counts accept spoken forms, and Pair writes them. Exact written values need a formatter, and the one that we have is a research program.
- #lead[Count of values] No official judge has counted the values of Pair. We do not know the size or the direction of the error of our rules on it.
- #lead[Design and test] 91 of the 300 recordings guided the design, the benchmark's types of values shaped our training scripts, and earlier work had seen results on the other 209. The publisher now ranks on a private set, which Pair has not read.
- #lead[Setting] Pair uses a spelling list and catalogue names. The benchmark's paper asks to keep such systems apart from those that get the sound alone.
- #lead[Larger models] The adapted Inkling is reported to recover #cited.inkling_values values. It has about 800 times as many parameters, though most are idle for a given token.
- #lead[General speech] Pair is worse than App Granite on LibriSpeech and AMI. The lead of Vote-5 holds for these corpora only.
- #lead[Overlap] Makers of the published models may have trained on speech that we use for tests. The clearest case is Earnings-22. Its corrected calls lie in a training split that is in common use @mack, and the card of Granite names 105 hours of that split. Our nine corpora hold three of these calls.
- #lead[Few speakers] The meeting clips have 9 speakers in the first test and #second.speakers in the second, and Earnings-22 has 3 calls. Their intervals say little.
- #lead[Labels] The real training speech carries labels from recognizers. Nobody listened to it.
- #lead[One machine] Times hold for an M5 Ultra. Long recordings in the tests are mostly joined clips, and waits come from replay, not from live use.
- #lead[Missing comparisons] We did not test joint beam search, lattice rescoring or the union of both recognizers' lists, and we did not run other implementations of the loss.
- #lead[Rights] Some training sources are share-alike or carry licences that we cannot check for each clip. Whether the trained weights may be released is open.

= Conclusion

A trained transducer with its search, and two small judges that choose among its alternatives, let us recover far more dictated values than the recognizer that our app uses today, with files under 1 GB. The raw text holds these values in spoken form, so a formatter must follow. In a replay of the development recordings, judging each uncertain span on its own did as well as rescoring a thousand whole texts. The same system does not help on audiobooks and meetings. There a plain vote of several recognizers leads all public runs that we could compare, but with several times the parameters. Before such results are compared, the references need as much care as the recognizers. For dictation with exact values, two steps seem most useful now: better choices among alternatives that are already there, and human ears for the values that every system misses.

// ---------------------------------------------------------------- back matter

#heading(numbering: none)[How this work was done]

Language-model agents designed and ran most experiments, wrote the programs and drafted this text under the direction of the project's owner, who set goals and limits and ruled on open questions. Other agents then reviewed the draft and found errors, which we corrected. A program reads the measured results in the text, the tables and the figures from evidence files in the project's public repository. Numbers that are typed describe a set or a rule, or come from the cited work. No person has checked transcripts by ear, and nobody outside the project has reviewed the work.

#heading(numbering: none)[Evidence and reproduction]

The repository `joswha/voiceour` holds the protocols (`research/prereg/`, files `agentbench-w11.md`, `agentbench-w13.md` and `agentbench-w13-vote.md`), aggregated evidence (`benchmarks/results/`, files with `agentbench-w11`, `w12` and `w13` in their names), the votes (`bench/agentbench/third_vote.py`, `equal_vote.py`), the loss (`bench/agentbench/tdt_loss.py`) and a running record (`docs/benchmarks.md`). The program `research/paper/numbers.py` makes the numbers of this paper from the evidence, and `--check` compares them. The tests were frozen in commits #raw(n.commits.w11.slice(0, 10)) (evaluation recordings and nine corpora), #raw(n.commits.monsoon.slice(0, 10)) (Indian English), #raw(n.commits.third.slice(0, 10)) (Vote-3) and #raw(n.commits.votes.slice(0, 10)) (Vote-4 and Vote-5). The evidence files hold counts and digests, no transcripts. The trained weights, the native program, the programs that ran the tests and the training speech are not public. So others can check the counts and rules but cannot yet repeat the recognition.

#bibliography("refs.bib", title: "References", style: "ieee")

// ---------------------------------------------------------------- appendix

#counter(heading).update(0)
#set heading(numbering: "A.1", supplement: [Appendix])

= Exact rules <rules>

#lead[Alternatives] The search has a beam of eight. It joins hypotheses whose last six pieces, language-model state and unfinished word agree, and records which of them lost. Alternatives come from these lost hypotheses and from the final ones, up to 12 nats behind the first text. Differences that touch or overlap become one span; their combinations are its alternatives, at most 48, and none may lose more than three word starts. An alternative stays if it is among the first eight of its span and within six nats of the best under at least one of three weightings of four-gram, spelling, prior and pieces: (0.3, 1, 0.15, 0.5), (0.15, 1, 0.075, 0.25) and (0, 0, 0, 0). The wording of the first text always stays. $Delta T$ is the difference that the search recorded, not a new evaluation of the whole text.

#lead[Spelling charge] A word outside the spelling list costs 1.35 nats if it has three letters and 2.7 if it has more. Shorter words, words in capitals, regular plurals and two listed words in one are free.

#lead[Granite's score] Granite writes in its own style, for example numbers and names in other forms. So we align a text with Granite's own greedy transcript and use Granite's writing wherever the two say the same. Words that differ enter in the case that Granite would use. $C$ is the log of the sum of the probabilities of all alignments of this text to the piece, with the log probability of each frame floored at −12. The difference $Delta C$ is floored at −200.

#lead[Alternatives that differ in writing] Alternatives with equal words, after removing case and marks at the edges of words, form a family. The family with the best member by @score wins. Inside it the wording with the best sum of the search's own scores, the first of the weightings above, the language model and the names wins.

#lead[Silence] A piece gets text only if the transducer, without its language model and list, finds a word, and Granite's greedy transcript has one too.

#lead[Votes] Words are those of the scorer's normalizer. Each voter is aligned to the base with a cost of 0.6 for a word without partner and $0.4 + 0.6 d$ for two different words, where $d$ is their edit distance in letters divided by the length of the longer one. A change covers at most eight words on each side and whole written tokens. For each change alone, its voters are counted against those with the words of the base; voters with other words count for neither side. Changes are taken in the order of their lead, then of their length, then from left to right, without overlaps. Two that touch are both taken only if one voter has them in one run. If the new text does not have exactly the elected words, the base stays. A Nano transcript that did not end by itself has no vote.

#lead[Dictated structure] The research formatter is a set of rules for addresses, numbers, dates, spelled letters, signs and commands. If it would change Pair's transcript anywhere, the votes return that transcript. If it would change only the base of Vote-4, Vote-4 returns its base. In Vote-4 the test program applied the rules for Pair's transcript and for unfinished Nano transcripts before it called the published function.

#lead[Cuts] On the 10 ms grid, let $P_0$ be the lowest power of any window of 0.3 s in the range, after removing its mean, and $B$ the lowest power of a window that lasts as many whole seconds as the range has. A sentence end qualifies if its quietest window has a power $P$ with $P^2 <= P_0 B$. The cut goes into the middle of the quietest qualifying window, or of the quietest window of the range if none qualifies.

= Labels of the real training speech <labels>

Two earlier recognizers of the project, a transducer and a Granite specialist, read each clip. Where their texts differ, each scored both wordings by the sound. Cohere Transcribe 2 read most of these clips; it voted and could add words of its own. Published captions and, for radio, show notes had a vote as well. Host names were corrected against a list of public domain names. Telephone turns were kept only if the label contained the value that the caller had been asked for. On the open sets these labels drop #n.labels.dropped words of the transducer with nothing in their place, and #n.labels.said of them stand in the reference. So some labels lose words that were said.
