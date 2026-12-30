// The paper. Every measured number comes from numbers.json, which numbers.py makes from the committed evidence.
// Build: see README.md beside this file. No packages, no network.

#let n = json("numbers.json")
#let vox1 = n.order.vox.first
#let vox = n.order.vox.second
#let ear = n.order.earnings
#let priv1 = n.order.private.first
#let priv = n.order.private.second
#let lang = n.order.languages
#let con = n.contestants
#let aud1 = con.audit.first
#let aud = con.audit.second
#let lev = n.level.text
#let cred = n.level.credit
#let wri = n.writes
#let vot = n.votes
#let cho = n.choosing
#let arb = n.arbiter

#let title = "The Answer Key on Trial: What 122 Speech Recognizers Say about Their Benchmarks"
#set document(title: title, author: ())
#set page(
  paper: "a4", margin: (x: 2.6cm, top: 2.4cm, bottom: 2.3cm), numbering: "1",
  header: context if counter(page).get().first() > 1 { set text(8.5pt, fill: luma(90)); [Draft for discussion, 31 December 2026 #h(1fr) The answer key on trial] },
)
#set text(font: "Libertinus Serif", size: 10.5pt, lang: "en")
#set par(justify: true, leading: 0.62em, spacing: 0.95em)
#set heading(numbering: "1.1")
#show heading.where(level: 1): set text(13pt)
#show heading.where(level: 1): set block(above: 1.5em, below: 0.85em)
#show heading.where(level: 2): set text(11pt)
#show heading.where(level: 2): set block(above: 1.4em, below: 0.75em)
#show link: set text(fill: rgb("#1c4e80"))
#show figure.caption: it => { set text(9.2pt); set par(justify: true, leading: 0.55em); align(left, it) }
#show figure.where(kind: table): set figure.caption(position: top)
#show figure: set block(above: 1.35em, below: 1.35em)
#set table(stroke: none, inset: (x: 5pt, y: 3pt))
#show table: set text(9.2pt)
#show table: set par(justify: false)

#import "figures.typ": *
#let top = table.hline(stroke: 0.8pt)
#let mid = table.hline(stroke: 0.4pt)
#let end = table.hline(stroke: 0.8pt)
#let lead(body) = [*#body.*]
#let later = super[†]
#let yes = [holds]
#let no = text(fill: orange)[*fails*]

// ---------------------------------------------------------------- title

#align(center)[
  #text(16.5pt, weight: "bold", hyphenate: false, title)
  #v(0.35em)
  #text(10.5pt)[Authors to be decided]
  #v(0.1em)
  #text(9.5pt, fill: gray)[Draft for discussion, 31 December 2026. Not submitted and not reviewed by anyone outside the project.]
]
#v(0.5em)

#block(inset: (x: 0.7cm))[
  #set text(9.8pt)
  #align(center, strong[Abstract])
  Speech recognizers are ranked by their word errors against a reference text, the answer key. Keys contain errors too, and today the best recognizers lie closer together than the errors of their keys. We put the keys on trial, with the public transcripts of 122 recognizers as witnesses. We searched on one half of the recordings, published #n.gate_count predictions, and tested them once on the other half; #n.held held. (1) The mean distance of a recognizer to all others needs no key. On VoxPopuli it orders 99 recognizers nearly as a human correction does, with a rank correlation of 0.92; the official key gives an unrelated order, −0.01. On four of five benchmarks it agrees better than the public key with error rates on private recordings. (2) Scored like a recognizer, the official VoxPopuli key takes place #aud.official_place of 123, and a perfect transcript takes place #aud.perfect_place under that key. (3) Where half of the recognizers say one and the same other thing than this key, the key is wrong in #aud.precision of the cases. Changing these places lowers its wrong words from #con.repaired.second.original.wrong to #con.repaired.second.at("50%").wrong. (4) How many errors a key has does not say how well it orders recognizers. What counts is whether they differ in how far they share its errors and habits. (5) Such habits can be learned without ears. A program that sees only the transcripts of others, and has learned from half of each key whom to believe, takes first place on the other half, 0.30 points ahead of the best published ensemble. Trained on the original VoxPopuli key, it is first by that key while its true errors rise from #arb.vox.start.present.error to #arb.vox.ORIGINAL.present.error. We publish a tool, the numbers of every recognizer and the contradicted places of the openly licensed sets.
]
#v(0.3em)

// ---------------------------------------------------------------- 1

= Introduction

Suppose 122 students sit an exam, and 6% of the answer key is wrong. A student who knows better loses points. A student who has learned from old copies of the key wins them back. If the twenty best students lie within one point of each other, their marks may say more about the key than about the students.

Speech recognition is in this position. On the original VoxPopuli test the twenty best of 122 public recognizers lie within #con.top20 percentage points of word error rate. The key itself differs from a careful human correction @aawer in #aud.official_error of its words. Others have shown that this key has many errors, that the recognizers with the best scores reproduce them most often @lebryk, and that the correction changes the order @aawer. Most benchmarks have no correction. For them nobody can say how far to trust the order.

We let the recognizers answer. The Open ASR Leaderboard @board publishes the transcripts of its entries for every recording @bucket. So we can measure how far any two recognizers are apart without a key, and we can enter a key as one more contestant. We searched on one half of the recordings, wrote down #n.gate_count predictions with limits, published them, and opened the other half once. This paper reports all of them, the #(n.gate_count - n.held) that failed included.

+ #lead[An order without a key] The mean distance of a recognizer to all others orders recognizers better than a flawed key does, and as well as a careful one (@order).
+ #lead[Keys as contestants] The same measure tells a good key from a bad one, and the places where the recognizers contradict a key with one voice are nearly always errors of the key where a human has checked them (@contest).
+ #lead[Which errors matter] The number of errors in a key says little about the order that it gives. We give a rule for what does matter, and three kinds of keys that behave differently (@matter).
+ #lead[First place without hearing] A program that hears nothing, and has learned from half of each key which recognizers to believe, beats the best published ensemble on the other half. With the original VoxPopuli key it takes first place while its true errors more than double (@learning).
+ #lead[Votes] A plain vote of three public recognizers comes close to a published ensemble of four times its size. All 122 together are worth about two independent opinions (@votes).
+ #lead[Use] We say what the owners of benchmarks, the builders of recognizers and people with recordings of their own can do with this (@use).

// ---------------------------------------------------------------- 2

= Related work

#lead[Errors in keys] Wrong labels change the order of models on image benchmarks @northcutt, and some models now score better than the original labels of ImageNet do @beyer. In speech, Artificial Analysis corrected parts of VoxPopuli and Earnings-22 by hand and saw comparisons reverse @aawer. Lebryk et al. mark the places where four recognizers agree against the VoxPopuli key. In their data 93% of these places also stand in the human corrections, and the recognizers with the best scores write the key's version most often @lebryk. We build on this idea, apply it to every public set, count what agreement misses, and separate the errors of a key from their effect on the order. Keys have been repaired by votes of people @gao, by several transcription services @faria and, for images, by the consensus of models @kertesz. We measure what a repair by recognizers leaves, against a human correction.

#lead[Orders without a key] Aslam and Savell ranked retrieval systems by their similarity to the other systems, and warned that this rewards what is popular @aslam. Louis and Nenkova ranked summarizers without a reference @louis. Parisi et al. give conditions under which agreement orders classifiers correctly @parisi, and Jung and Lease average a classifier's agreement with all others @jung. Raj et al. compared five recognizers on recordings without transcripts @raj. So our measure is not new as an idea. New, as far as we know, is the test on this scale: against human corrections and private scores, side by side with the official key.

#lead[Keys among the contestants] Machine translation campaigns rate human references together with the systems, and some references come out badly @freitag. That takes human ratings. We need only the transcripts.

#lead[Errors that turn an order around] Voorhees found that different relevance judges change the scores of retrieval systems much and their order little @voorhees. Epidemiology separates errors that strike all groups alike from differential errors, which can turn an effect around @copeland. Strope et al. saw that a test key made with a recognizer favors that recognizer @strope. Benjelloun gives the exact effect of wrong labels on the score of a classifier @benjelloun. Sedukhin and Kostin expect random errors to leave the order of recognizers as it is, and show that an early gain from training disappears when several spellings are accepted @sedukhin. We measure the uneven part for 122 recognizers and predict its effect.

#lead[Combining recognizers] ROVER aligns the outputs of several recognizers and votes on each word @rover. iROVER learns which recognizer to trust for each word @irover, and language models can choose among the alternatives of a recognizer @hyporadise. Our arbiter in @learning is a simple member of this family. We do not offer it as a better method but use it as a probe: it shows what can be learned from a key alone.

// ---------------------------------------------------------------- 3

= Material and method <method>

#lead[Transcripts] We use the leaderboard's bucket of 30 December 2026: 144 runs on seven English sets. After double runs and ensembles are set aside, 122 single models remain; not all cover every set. Words are those of the leaderboard's own normalizer, and errors are counted by its own scorer, in which a split compound costs nothing. We reproduce its published scores within 0.01 points for at least 99% of the runs.

#lead[Two halves] We split each set by whole speakers, meeting series, sessions, calls or recordings with a hash (@sets-table). The first half served for every search. The programs, lists of models and limits were then frozen and a protocol was published @protocol. Only after that did the second half open, once. Numbers in this paper come from the second half unless we say otherwise. Results marked with #later were found after it was open. They cover both halves and carry no prediction.

#figure(
  table(
    columns: 6, align: (left, right, right, right, right, left),
    top, [Set], [Models], [Clips, halves 1 and 2], [Hours], [Key words], [What the key is], mid,
    ..con.rows.sorted(key: r => r.name).map(r => (
      r.name, str(r.models), [#r.clips.at(0), #r.clips.at(1)], [#calc.round(r.hours.at(0), digits: 1), #calc.round(r.hours.at(1), digits: 1)], [#r.words.at(0), #r.words.at(1)],
      (
        "LibriSpeech clean": [text of the book], "LibriSpeech other": [text of the book], "AMI": [careful transcript of meetings], "GigaSpeech": [human transcript of web audio],
        "SPGISpeech": [edited transcript of business calls], "Earnings22, corrected": [correction by hand @aawer], "VoxPopuli, corrected": [correction by hand @aawer], "VoxPopuli, original": [record of the parliament],
      ).at(r.name),
    )).flatten(), end,
  ),
  caption: [The sets. The second half of the two corrected sets is the part that this project had closed in an earlier test. Clips under one second are left out of AMI and GigaSpeech by the leaderboard.],
) <sets-table>

#lead[Measures] The _distance_ of two texts is the number of word edits between them, as the leaderboard counts them, in percent of the key's words. The _crowd_ is all single models. The _crowd distance_ of a model is its mean distance to all other models. The crowd distance of a key is its mean distance to all models; the key never acts as a judge. A place in a key is _contradicted_ if at least a given share of the crowd has one and the same other thing there: other words, no word, or added words. A key is _repaired_ if every place that half of the crowd contradicts takes the crowd's words.

#lead[What we call the truth] For VoxPopuli and Earnings-22 it is the correction by Artificial Analysis. Its makers describe manual review; they do not say whether they looked at recognizers. A second yardstick does not have this weakness: the leaderboard's error rates on private recordings, scripted and conversational, for #n.level.rows.at(4).models of the models. We use the mean of the two. Nobody outside can train on these recordings.

#lead[Intervals] All intervals are 95% percentile intervals from at least 2,000 redraws of whole groups, with all models kept together. AMI has only two meeting series in each half and Earnings-22 three calls. There we redraw speakers or blocks of a call where we say so, and the intervals say less.

// ---------------------------------------------------------------- 4

= An order without a key <order>

== Against a human correction

#figure(
  plot-vox(n.figure_vox), placement: auto,
  caption: [Which yardstick finds the better recognizers? Each circle is one of the #n.figure_vox.len() recognizers that had less than 5% true word errors on the first half of VoxPopuli; shown is the second half. Left: the official key gives an unrelated order. Right: the distance to the other recognizers, for which no key is needed.],
) <fig-vox>

On VoxPopuli 99 models had less than 5% true errors on the first half. On the second half their order by the official key has a rank correlation of #vox.official with their true order. Their order by crowd distance has #vox.crowd (@fig-vox). The predicted values were 0.00 and 0.90. The advantage is #vox.gain. Among the twenty truly best models both are weaker, #vox.best20_official and #vox.best20_crowd.

Earnings-22 has a professional transcript by Rev beside the correction. For the better half of the models the order by Rev's key has a rank correlation of #ear.rev with the order by the corrected key on all six calls, and crowd distance has #ear.crowd: an advantage of #ear.gain if blocks of a call are redrawn. On the three new calls alone it is #ear.new. If whole calls are redrawn, six calls are too few and the interval includes zero (#ear.calls).

#lead[Which judges] The result does not rest on large families of related models. With one voice for every family and none for the judged model's own, the correlation is #vox.families. The #(23) worst models as the only judges give #vox.weak, and models from before 2025 give #vox.old. Few judges are enough in most cases: five random models give #vox.random.at("5") at the median, but one panel in forty gives less than #vox.random_low.at("5"); with twenty it is #vox.random_low.at("20"). One excellent judge is better than the crowd: the distance to the single best model gives #vox.single. The crowd only tells us who that is likely to be.

== Against private recordings

The correction could favor the crowd if its makers used recognizers. The private error rates cannot. For #priv.rows.len() public sets we compare the order by the present key with the order by crowd distance on the same recordings (@private-table). The crowd is ahead on four of five sets. The mean advantage is #priv.mean_gain, and #priv1.mean_gain on the first half. The largest is on SPGISpeech; @matter explains it. With the original VoxPopuli key it is #priv.vox_original.gain.

#figure(
  table(
    columns: 5, align: (left, right, right, left, left),
    top, [Yardstick made from], [Key], [Crowd], [Crowd minus key (95%)], [First half], mid,
    ..priv.rows.pairs().map(((k, r)) => (k, r.key, r.crowd, r.gain, priv1.rows.at(k).gain)).flatten(), mid,
    [*Mean of the five*], [], [], [*#priv.mean_gain*], [#priv1.mean_gain], mid,
    [VoxPopuli, original], [#priv.vox_original.key], [#priv.vox_original.crowd], [#priv.vox_original.gain], [#priv1.vox_original.gain],
    [All five sets in one yardstick], [#priv.all_key], [#priv.all_crowd], [#priv.all_gain], [#priv1.all_gain], end,
  ),
  caption: [Rank correlation with the error rates of 42 models on the leaderboard's private recordings. Each row uses the same public recordings for both yardsticks.],
) <private-table>

== Where the crowd is no better <no-better>

#lead[Many sets together] One yardstick made of all five sets works as well with the keys as with the crowd (#priv.all_key and #priv.all_crowd). The errors of different keys cancel to some extent.

#lead[Other languages] In ten languages the leaderboard has two or three sets each. We wrote down the prediction that the crowd distance on one set foretells the order on another set better than the first set's key does. It does not: #lang.crowd against #lang.key over #lang.pairs pairs of sets, a difference of #lang.gain. The crowd is as good as those keys, without using one, but not better.

#lead[Rare habits] The crowd rewards what is common. Voxtral Mini Realtime and ARK-ASR 0.6B made 240 and 242 errors on the first half of VoxPopuli, but by crowd distance they take places 60 and 15, because the errors of the first are its own. This is the popularity effect that Aslam and Savell described @aslam.

// ---------------------------------------------------------------- 5

= The key as a contestant <contest>

#figure(
  plot-places(con.rows), placement: auto,
  caption: [The place of each key among the recognizers by crowd distance, 0 for the best and 100 for the last. Filled marks are the second half, hollow marks the first; bars are 95% intervals of the second half. Nearly perfect texts land near 30 and not at 0, because the recognizers share some errors.],
) <fig-places>

== Its place

By crowd distance the corrected VoxPopuli key takes place #con.rows.at(2).places.at(1) of 123, and the original key place #con.rows.at(7).places.at(1) on the same recordings (@fig-places). Even a very good text does not take first place, because recognizers share errors that a human does not make. On the corrected sets a good key stands at the 20th to 35th percentile. The keys of LibriSpeech, AMI and SPGISpeech stand near the middle, and GigaSpeech at place #con.rows.at(6).places.at(1) of 122.

A perfect transcript would not do well either. Scored against the original VoxPopuli key, the corrected text has #aud.perfect_error word errors, and #aud.beat of 122 recognizers beat it. They do so by writing some of the key's errors.

== Where it is contradicted

#figure(
  table(
    columns: 5, align: (left, right, right, right, right),
    top, [], table.cell(colspan: 2)[Half of the crowd], table.cell(colspan: 2)[80% of the crowd], [Key], [Half 1], [Half 2], [Half 1], [Half 2 (95%)], mid,
    ..con.contradicted.map(r => (r.name, r.half.at(0), r.half.at(1), r.strong.at(0), [#r.strong.at(1) (#r.strong_range.at(1))])).flatten(), end,
  ),
  caption: [Places per 100 key words where at least the given share of the recognizers says one and the same other thing. A place may span several words. Differences of spelling that the scorer forgives are counted here.],
) <contradicted-table>

On the original VoxPopuli key half of the crowd contradicts #aud.flagged words with one voice. The human correctors changed #aud.right of them, #aud.precision, and in #aud.exact of all cases they chose exactly the crowd's words. These places hold #aud.recall of the words that the correctors changed. Words that a key lacks altogether are harder to find.

GigaSpeech is the most contradicted key that nobody has corrected (@contradicted-table). Its test part was transcribed by professionals @gigaspeech. Nobody has listened to these places for us yet, so we call them contradicted and not wrong. Two things suggest that many are wrong. Two recognizers that score both wordings against the sound took the crowd's side in 81 of 89 places#later. They belong to the crowd, however, and on AMI the same two often prefer the shorter text even when the recording runs backwards. And if the ratio between contradicted places and human changes on VoxPopuli held for GigaSpeech, a perfect transcript would have about 7.7% word errors there (5.5 to 9.7), more than the best recognizer (#lev.gigaspeech.first.best)#later.

== Repairing it

If every place that half of the crowd contradicts takes the crowd's words, the wrong words of the original VoxPopuli key fall from #con.repaired.second.original.wrong to #con.repaired.second.at("50%").wrong. The repaired key orders the 99 models with a correlation of #con.repaired.second.at("50%").rho instead of #con.repaired.second.original.rho#later. A careful repair does not suffice. If only the places go that 80% contradict, the wrong words still fall to #con.repaired.second.at("80%").wrong, but the correlation stays at #con.repaired.second.at("80%").rho. The errors that destroy an order are the ones that many recognizers have learned, and there the crowd is divided.

// ---------------------------------------------------------------- 6

= Which errors matter <matter>

== The amount of errors is not the point

#figure(
  plot-level(n.level.rows), placement: auto,
  caption: [How much of a key the crowd contradicts, and how well the key orders 42 recognizers (25 on LibriSpeech), as rank correlation with the private error rates. Filled marks are keys. The thin line leads up to the crowd distance on the same recordings. Both halves are shown.#later],
) <fig-level>

Half of the crowd contradicts the GigaSpeech key on #lev.gigaspeech.second.level of its words, and the original VoxPopuli key on #lev.voxpopuli_original.second.level. By this measure they are equally bad. Yet the first gives the best order of all sets, #lev.gigaspeech.second.key against the private scores, and the second the worst, #lev.voxpopuli_original.second.key (@fig-level). SPGISpeech is contradicted on only #lev.spgispeech.second.level of its words, and its order is poor too, #lev.spgispeech.second.key.

== A rule

Let $e$ be the true error rate of a recognizer and $k$ that of the key. Where the key is wrong, a recognizer that writes the right words is charged an error. Two things reduce the charge. If the recognizer writes the key's error, it pays nothing for it. If it makes a different error of its own there, it pays once and not twice. Call the sum of both reductions the _credit_ $b$. For fixed places this is the bias that Benjelloun derived for classifiers @benjelloun. The published score is
$ y = e + k - b. $
The level $k$ is the same for everybody. Only differences in credit can change the order. With
$ L = "SD"(b) / "SD"(e), quad B = "Cov"(e, b) / "Var"(e), quad "Corr"(e, y) = (1 - B) / sqrt(1 + L^2 - 2 B), $
where the spreads are taken over the recognizers, a key orders well if the credit varies little compared with the true errors.

We tested the rule with damage of known kind. Scattering 6% wrong words at random over the corrected VoxPopuli key leaves the order of the 61 better models as it was (#cred.random). The real errors of the original key, about as many, turn it into #cred.observed. The rule, with $L = #cred.L_first$ and $B = #cred.B_first$ from the first half, had predicted #cred.predicted.

More recordings do not help. They shrink the noise of sampling, but the credit is the same on every recording.

== Three kinds of keys

#lead[Errors that everybody pays] On GigaSpeech the credit hardly varies ($L = #lev.gigaspeech.second.L$, with the repaired key as a stand-in for the truth#later). All scores are too high by about the same amount, and the order survives. The best recognizer has #lev.gigaspeech.second.best errors against the key and #lev.gigaspeech.second.best_repaired against the repaired key. Most of what looks like the remaining difficulty of this set may be the key.

#lead[Errors that some have learned] On the original VoxPopuli key the credit varies more than the true errors ($L = #lev.voxpopuli_original.second.L$#later). Some recognizers write the edited record of the parliament, others what was said. On 246 places where at least 80% of the models outside its family contradict this key, Cohere Transcribe 03-2026 writes the key's words #wri.cohere.share of the time, the median model #wri.cohere.median. On GigaSpeech Hojo ASR V1 does so in #wri.hojo.share of the places, the median model in #wri.hojo.median. It has the lowest error rate of all single models there and takes place #wri.hojo.by_crowd by crowd distance. Such rates do not show how a recognizer was trained. They show who is paid. Over six original keys the rate correlates with the places that a model gains under the key, #wri.rank_gain at the median. As a habit of a model it carries over from set to set only weakly (#wri.between_sets).

#figure(
  plot-spgi(wri.spgi_points, wri.spgi_twins), placement: auto,
  caption: [SPGISpeech, second half. The key leaves out fillers, repeated words and false starts. Recognizers that write them (right) are charged up to 1.5 points more than recognizers of equal quality that do not. The two squares are the same network trained without and with SPGISpeech.#later],
) <fig-spgi>

#lead[An editing style] The style guide of SPGISpeech removes fillers, stutters and false starts @spgi2. The crowd does not contradict this with one voice, because recognizers are divided: about half of the better models add #(0.4) to #(0.6) words per 100, the others up to #(1.9) (@fig-spgi). A model that writes what was said is charged for it. If added words are left out of the count, the agreement with the private scores rises from #lev.spgispeech.second.key to #lev.spgispeech.second.no_added on the second half and from #lev.spgispeech.first.key to #lev.spgispeech.first.no_added on the first#later. The crowd reaches #lev.spgispeech.second.crowd and #lev.spgispeech.first.crowd.

One network shows what learning such a style is worth. Granite Speech 5.0 470M exists in two versions. One was also trained with SPGISpeech and GigaSpeech. On SPGISpeech it takes place #wri.twins.spgi.at(1).by_key by the key, and the other version place #wri.twins.spgi.at(0).by_key of 121. On GigaSpeech they take places #wri.twins.giga.at(1).by_key and #wri.twins.giga.at(0).by_key, and on LibriSpeech, which both have learned, they are at most seven places apart.

// ---------------------------------------------------------------- 7

= First place without hearing <learning>

A recognizer gains on a benchmark by hearing better or by writing as the key writes. To see what the second is worth we built a program that cannot hear. We call it the arbiter. It starts from an equal vote of seven recognizers (@votes) and sees nothing but the transcripts of 94 recognizers. Wherever they differ it picks one of their wordings, or keeps the vote's. It is a small set of decision trees. For each set it was trained on the key of the first half. Then its plan was fixed, and it read the second half once.#footnote[This study was planned after the #n.gate_count predictions had been tested. Its plan with predicted numbers and its programs were hashed before the run @record, but not published beforehand. The predictions were 3.16% for the arbiter and a lead of 0.28 points. The arbiter with few recognizers has a second plan of the same kind; it predicted 3.32% for seven.]

On the mean of the five sets the arbiter makes #arb.five.OWN% word errors. The best published ensemble makes #arb.best%, and the vote from which it starts #arb.five.start%. So a program without ears takes first place, #arb.lead points ahead of the field. On the way it moves #arb.away points away from the crowd.

#figure(
  table(
    columns: 5, align: (left, right, right, left, left),
    top, [Set], [Vote], [Arbiter], [Change by the key (95%)], [Change of the distance to the crowd], mid,
    ..arb.rows.map(r => {
      let cells = (r.name, r.start, r.own, r.gain, r.crowd)
      if r.name == "Mean of the five" { (mid, ..cells.map(c => strong(c)), mid) } else { cells }
    }).flatten(), end,
  ),
  caption: [Word errors of the equal vote of seven and of the arbiter trained on the first half of the same key, in percent. Negative changes by the key are gains. A positive change of the distance means that the text moves away from what most recognizers wrote.],
) <arbiter-table>

#lead[What it has learned] It has not learned words. If it sees the words but not who wrote them, it gains nothing (#arb.five.WORDS%). If it sees only who agrees with whom, and no words, it does as well as with both (#arb.five.MODELS%). It has learned whom to believe, and that holds for one key only: trained on the keys of the other sets it is worse than the plain vote (#arb.five.FOREIGN%). On GigaSpeech there are #arb.giga_places places where 80% of the crowd contradict the key. The vote writes the key's words at #arb.giga.at(0) of them and the arbiter at #arb.giga.at(1).

#lead[Whom it believes] We let the arbiter start with the seven voters alone and add the one recognizer that helped it most on the first half. On GigaSpeech it took Hojo ASR V1, on SPGISpeech the version of Granite that was trained on that corpus, and for the original VoxPopuli key Cohere Transcribe 03-2026. @matter has named the same three as recognizers that these keys pay. When it sees all 94, these three stand behind #arb.shares.giga.accepted%, #arb.shares.spgi.accepted% and #arb.shares.vox.accepted% of the changes that it accepts on their sets, but behind only #arb.shares.giga.offered%, #arb.shares.spgi.offered% and #arb.shares.vox.offered% of those on offer. Over all sets its trust follows the accuracy of a recognizer (rank correlation #arb.trust.accuracy) more than its likeness to the key (#arb.trust.likeness). On GigaSpeech it is the other way round (#arb.trust.giga_accuracy and #arb.trust.giga_likeness).

#lead[How few it needs] With the seven voters alone, #arb.few.k7.size billion parameters together, the arbiter makes #arb.few.k7.error% errors and is still #arb.few.k7.lead points ahead of the published ensemble with 20.4 billion. With three voters it is not ahead (#arb.few.k3.error%). With one more recognizer for each set it makes #arb.few.plus1.error%.

#lead[The same clips, two keys] On VoxPopuli we can see what such a gain means (@fig-arbiter). Trained on the original key, the arbiter cuts the errors by that key from #arb.vox.start.original.errors to #arb.vox.ORIGINAL.original.errors. This is first place among #arb.vox.ORIGINAL.original.of systems, although its lead over the best recognizer by that key is not certain, #arb.vox_lead points. Its true errors rise from #arb.vox.start.present.errors to #arb.vox.ORIGINAL.present.errors, and by the truth it takes place #arb.vox.ORIGINAL.present.place. Trained on the corrected key of the same clips it does the reverse: #arb.vox.OWN.present.errors true errors, and place #arb.vox.OWN.original.place by the original key.

#figure(
  plot-arbiter(n.figure_vox, arb.vox), placement: auto,
  caption: [The arbiter on the second half of VoxPopuli. It hears nothing. What it learns depends on the key from which it learns.],
) <fig-arbiter>

#lead[What this does not say] Learning whom to believe is not cheating. Where the key is close to the truth, on corrected VoxPopuli and Earnings-22, the same procedure lowers the true errors. For GigaSpeech, AMI and SPGISpeech we cannot tell how much of the gain is better recognition. The arbiter needs half of a test key and the output of 94 recognizers, so it is an experiment and no entry for a leaderboard. But every recognizer that is trained or tuned on speech with the same kind of key can learn the same thing, and an error rate cannot tell the two gains apart. The distance to the crowd gives a first hint and no proof: on corrected VoxPopuli the arbiter gets better and still moves away from the crowd.

// ---------------------------------------------------------------- 8

= How far votes go <votes>

#figure(
  plot-votes(vot), placement: auto,
  caption: [Mean word error rate on AMI, corrected Earnings-22, GigaSpeech, SPGISpeech and corrected VoxPopuli, second half, against the total number of parameters. Gray: 94 single models. Blue: equal votes of three, five or seven of them, frozen on the first half. Orange: published ensembles.],
) <fig-votes>

An equal vote takes the transcript of one recognizer and changes a place if more of the others have another wording there than have its own. No recognizer has a weight, and nothing is trained. On the first half we searched all 402,132 votes of three models and many of five and seven. Six votes were frozen (@fig-votes).

- Three models with 5.0 billion parameters together make #vot.committees.at(4).rate% errors, against #vot.best_single.error% for the best single model, which is one of them. The difference is #vot.third.D1 points.
- Three models with permissive licences and 1.9 billion parameters beat their strongest member, with a difference of #vot.third.D2. Five such models with 2.9 billion were to beat the best single model as well. This failed, with #vot.third.D3.
- The best published ensemble with public transcripts, AISpeech pro, has 20.4 billion parameters and #vot.ensembles.at(0).rate%. The vote of three stays within the 0.15 points that we had set as a limit, but it is clearly behind, by #vot.third.D4. A vote of seven with 9.1 billion has #vot.committees.at(5).rate%.

#lead[Why votes stop helping] Recognizers fail on the same words. On corrected VoxPopuli the vote of all 122 models is worth #vot.voters independent voters with their error rates. Errors correlate more within a family of related models than between families.

#lead[The third voter] Beside two fixed recognizers we compared two candidates for the deciding vote. On the first half Moonshine streaming small, with 140 million parameters and more errors alone, helped more than Qwen3-ASR with 2 billion. On the second half this failed, with a difference of #vot.third.E1 points. The small model does help. It lowers the errors of the first recognizer by #vot.third.E2.replace("+", "") points.

#lead[Votes follow the key] Votes strengthen what recognizers share. On the first half a vote chosen with the original VoxPopuli key beat every single model under that key and lost to the best one under the corrected key. The second part repeats: it stays #vot.wrong_key.corrected points behind. The first does not. It no longer beats that key's best model, with a difference of #vot.wrong_key.original.

// ---------------------------------------------------------------- 9

= What to do with it <use>

#lead[If you own a benchmark] Publish the transcripts of all entries, as the leaderboard does. Show the crowd distance beside the error rate; a large gap between the two places of a model deserves a look at the places where they part. Have people listen again where half of the recognizers contradict the key with one voice. On VoxPopuli that is about four places in 100 words, and it finds most errors of the key without a new transcript of everything. Count added words apart, or say in the name of the set whether its key is edited. Keep private recordings.

#lead[If you build recognizers] Do not choose a model or a vote with a key that the crowd contradicts. An improvement that shows in the error rate and not in the distance to other good recognizers may be a habit of the key. Test this before you call it progress.

#lead[If you have recordings and no transcripts] Run a few recognizers and take the one closest to the others, as Raj et al. proposed for pairs @raj. We drew five of the 60 better models at random, many times, and used only their transcripts of one set#later. The one closest to the other four is #cho.second.at("5").closest points worse than the best of the five; a random one is #cho.second.at("5").random worse. The one with the best public results on the other sets is #cho.second.at("5").public worse. So a look at one's own recordings is worth as much as a public leaderboard, and it still works when the recordings are unlike the public sets. Choosing by the original VoxPopuli key costs #cho.second.at("5").vox_key points on that set.

#lead[The tool] `answer_key.py` @tool ranks recognizers without a key, gives a key its place, lists the contradicted places, measures the credit and writes a repaired key. It needs only the transcripts.

// ---------------------------------------------------------------- 10

= Limits

- The truth on VoxPopuli and Earnings-22 is one correction, by people whose method is only partly documented. The private scores support the same conclusion but cover 42 models.
- For GigaSpeech, AMI, LibriSpeech and SPGISpeech no human has checked the contradicted places for us. A blind listening test is prepared.
- The crowd shares training data and errors. It cannot see an error that most recognizers make, and it cannot tell a rare good recognizer from a rare bad one.
- Earnings-22 has three calls and AMI two meeting series in each half. Their intervals describe these recordings and not all calls or meetings.
- The public transcripts were made by the entrants' or the leaderboard's programs, and we have not run the models again. Cohere Transcribe 2.0 itself has no public transcripts; a version that votes among samples of its own output stands for it.
- The first half was searched hard. The second half protects the #n.gate_count predictions and nothing else.

= Conclusion

A leaderboard is a measurement, and its key is part of the instrument. With the transcripts of many recognizers the instrument can be checked, without listening to everything again. The check gives three answers: which places of a key to look at, whether the errors there change the order, and what the order would be without a key. Of the seven public English sets, one key orders recognizers no better than chance, one rewards an editing style, and one that looks worst of all orders them well.

#lead[Material] Protocol, evidence and the numbers of every recognizer are in the repository @record. We cannot publish texts of GigaSpeech and SPGISpeech; for these sets we give counts only.

#lead[Use of language models] Language models wrote most programs of this study and drafted this text. People decided the questions, the limits and what is claimed. _To be confirmed by the authors._

#bibliography("refs.bib", title: "References", style: "ieee")

// ---------------------------------------------------------------- appendix

#counter(heading).update(0)
#set heading(numbering: "A.1")

= All predictions <gates>

The rules were published before the second half was opened @protocol. Two stops for technical reasons came before any result and are recorded there.

#figure(
  table(
    columns: (auto, 1fr, auto, auto), align: (left, left, left, left),
    top, [], [Prediction], [Second half], [], mid,
    [A1], [VoxPopuli, 99 models: correlation with the corrected key, crowd minus official key, at least 0.50, interval above 0], [#vox.gain], yes,
    [A2], [Earnings-22, 47 models: crowd minus Rev's key above 0 on three new calls, interval above 0 on all six (blocks)], [#ear.new\; #ear.gain], yes,
    [A3a], [Private scores, 42 models: crowd minus key, mean of five sets, at least 0.04, interval above 0], [#priv.mean_gain], yes,
    [A3b], [The crowd is ahead on at least four of five sets], [4], yes,
    [B1], [80% contradicted places per 100 words: GigaSpeech at least 2.0 and four times LibriSpeech clean], [#con.contradicted.at(6).strong.at(1) and #con.contradicted.at(0).strong.at(1)], yes,
    [B2], [Words of the VoxPopuli key contradicted by half of the crowd: at least 85% wrong, at least 75% of the wrong words found], [#aud.precision\; #aud.recall], yes,
    [B3], [The original key at least 25 places behind the corrected one], [#con.rows.at(7).places.at(1) and #con.rows.at(2).places.at(1)], yes,
    [B4], [At least 30 models beat a perfect transcript under the original key], [#aud.beat], yes,
    [C1], [61 models: $L > 1$, official order against truth below 0.30, random damage of 6% above 0.95], [#cred.L\; #cred.observed\; #cred.random], yes,
    [C2], [Writing the key's words against places gained, median of six keys, at least 0.40], [#wri.rank_gain], yes,
    [C3], [The same habit from set to set, median above 0], [#wri.between_sets], yes,
    [C4], [The rule predicts the correlation of C1 within 0.25], [#cred.predicted against #cred.observed], yes,
    [D1], [Vote of three, 5.0 billion, below its best member and the best single model], [#vot.third.D1], yes,
    [D2], [Vote of three, 1.9 billion, permissive licences, below its strongest member], [#vot.third.D2], yes,
    [D3], [Vote of five, 2.9 billion, permissive licences, below the best single model], [#vot.third.D3], no,
    [D4], [Vote of D1 within 0.15 points of the ensemble with 20.4 billion], [#vot.third.D4], yes,
    [D5], [Vote chosen with the original key: ahead of that key's best model under it, behind the corrected key's best model under the corrected key], [#vot.wrong_key.original\; #vot.wrong_key.corrected], no,
    [E1], [As a third voter a model of 140 million parameters gains more than one of 2 billion], [#vot.third.E1], no,
    [E2], [It gains at least 0.05 points over the first model alone], [#vot.third.E2], yes,
    [F1], [All models on corrected VoxPopuli are worth 1.7 to 2.8 independent voters], [#vot.voters], yes,
    [F2], [Errors correlate more within a family than between families on two sets], [+0.13\; +0.15], yes, end,
  ),
  caption: [The #n.gate_count predictions. Differences in correlations or percentage points, 95% intervals in brackets.],
) <gate-table>

= Other languages <languages>

#figure(
  {
    set text(8.3pt)
    let name = (de: "German", es: "Spanish", fr: "French", hy: "Armenian", it: "Italian", ko: "Korean", ne: "Nepali", nl: "Dutch", pl: "Polish", pt: "Portuguese", tr: "Turkish", ur: "Urdu", vi: "Vietnamese", zh: "Chinese")
    let set-name = (fleurs: "FLEURS", mcv: "Common Voice", mls: "LibriSpeech (MLS)", aishell1: "AISHELL-1")
    let row(r) = { let (s, l) = r.set.split("_"); ([#name.at(l), #set-name.at(s)], str(r.models), [#calc.round(r.best, digits: 1)], [#calc.round(r.median, digits: 1)], [#r.at("place of the key")], [#calc.round(r.at("flagged at 80%"), digits: 1)]) }
    let rows = n.languages_table.sorted(key: r => r.set.split("_").at(1) + r.set)
    let half = calc.ceil(rows.len() / 2)
    let part(rs) = table(columns: 6, align: (left, right, right, right, right, right), inset: (x: 3.5pt, y: 2.4pt), top, [Set], [Models], [Best], [Median], [Place], [80%], mid, ..rs.map(row).flatten(), end)
    grid(columns: 2, column-gutter: 10pt, part(rows.slice(0, half)), part(rows.slice(half)))
  },
  caption: [Public sets in other languages: number of single models, best and median error rate in percent (characters for Chinese and Korean), place of the key among the models by crowd distance, and percent of key words that 80% of the models contradict with one voice. The crowd is smaller and less varied here than in English; one family gives up to a third of the models. Exploratory apart from the test in @no-better.],
) <language-table>
