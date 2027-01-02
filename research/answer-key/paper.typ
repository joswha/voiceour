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
#let chk = n.checks
#let ear5 = n.ears
#let hear = n.hearing
#let prog = n.progress
#let ver = n.verdicts
#let nam = n.named
#let pan = n.panel.second
#let less = n.careless
#let hearat = n.where
#let sw = n.switch

#let title = "How One Answer Key Hid Three Years of Progress in Speech Recognition"
#set document(title: title, author: ())
#set page(
  paper: "a4", margin: (x: 2.6cm, top: 2.4cm, bottom: 2.3cm), numbering: "1",
  header: context if counter(page).get().first() > 1 { set text(8.5pt, fill: luma(90)); [Draft for discussion, 31 December 2026 #h(1fr) Three years hidden by an answer key] },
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
#let planned = super[‡]
#let yes = [holds]
#let no = text(fill: orange)[*fails*]

// ---------------------------------------------------------------- title

#align(center)[
  #par(justify: false, text(16.5pt, weight: "bold", hyphenate: false, title))
  #v(0.35em)
  #text(10.5pt)[Authors to be decided]
  #v(0.1em)
  #text(9.5pt, fill: gray)[Draft for discussion, 31 December 2026. Not submitted and not reviewed by anyone outside the project.]
]
#v(0.5em)

#block(inset: (x: 0.7cm))[
  #set text(9.8pt)
  #align(center, strong[Abstract])
  Speech recognizers are ranked by their word errors against a reference text, the answer key. We scored 122 public recognizers on the same recordings of the European Parliament with two keys. By the original key of the VoxPopuli benchmark none of the #prog.new recognizers released after 2023 beats the best one of that year. By a human correction of this key #prog.ahead.corrected of them do, and the lowest error rate falls from #prog.best.corrected.at(0)% to #prog.best.corrected.at(1)%. Where the original key finds a significant difference between two accurate recognizers, the correction finds the opposite about as often as the same. If about half of the errors of a recognizer are repaired, the original key sees an improvement in only #n.unseen.punish.vox.fewer of 99 cases. On a second corpus #n.second.verdicts.official.opposite of the significant differences are again reversed, but there the official text hides only a part of the progress.

  Recognizers can also be ranked without a key. On both corpora a vote of five others orders the accurate ones almost as the careful text does (rank correlations #pan.all.point.panel and #n.second.point.five\; the two flawed keys: #vox.official.split(" ").first() and #n.second.point.key). But it cannot confirm a record: on four of five sets, and again on new recordings, it sees none of such improvements of the ten best recognizers, if the careful texts are right. The changes of a key, moved to random other places, hardly disturb an order. Errors that some recognizers share with a key seem to do much of the harm.

  Recognizers also show where to listen. In a simulation a careful listener corrects only the places where two of seven recognizers agree against a key, on VoxPopuli about one word in twelve. The order is then nearly that of the whole careful text, for each of seven flawed keys. A random fifth of the recordings, checked completely, corrects the error rates, detects the improvements and gives approximate margins, even without a key. On 27 hours of new recordings this worked as predicted by each of two careful transcripts, one verbatim and one edited. Their orders agree at only #n.two.order.split(" ").first(), and the vote alone reaches #n.two.checked.edited.vote_alone with the edited one. No person has tried any of this yet. Of the predictions that we published before scoring, #n.held of #n.gate_count held in the first study and #n.second_held of #n.second_count in the second.
]
#v(0.3em)

// ---------------------------------------------------------------- 1

= Introduction

Score 122 public speech recognizers on 628 recordings from the European Parliament with the answer key of the VoxPopuli benchmark @voxpopuli, and the field seems to have stood still for three years. The lowest word error rate, #prog.best.original.at(0)%, belongs to a model of December 2023. None of the #prog.new later recognizers is better. But this key is the edited record of the parliament. When people listened again and corrected it @aawer, the picture turned around. By their correction #prog.ahead.corrected of the later recognizers beat every earlier one, and the lowest rate falls from #prog.best.corrected.at(0)% to #prog.best.corrected.at(1)% (@fig-progress).

A test of significance does not protect against this. It asks whether other recordings would give the same result, and not whether the key is right. We compared all pairs of 99 accurate recognizers. Where the original key finds a significant difference, the correction finds the opposite, also significant, about as often as it agrees. On a second corpus, with texts by other people, #n.second.verdicts.official.opposite are reversed again (@again). With a transcript by professionals, on six calls of Earnings-22, #ver.earnings.original.opposite of the significant differences between the better half of the recognizers are still reversed (@order).

A flawed key can punish progress. We repaired about half of the errors of each accurate recognizer. The original key charges #n.unseen.punish.vox.more of the 99 better versions more errors than the old ones (@progress). And it can reward what is no progress. We built a program that hears nothing. It reads what 94 public recognizers have written and learns from one half of a key whom to believe. On the other half it makes fewer word errors, on the mean of five benchmarks, than each of the #(arb.of - 1) systems with public transcripts for all five. Trained on the original key of VoxPopuli it takes first place by this key and place #arb.vox.ORIGINAL.present.place by the correction (@learning).

Even two careful keys can disagree. Rev has published 27 hours of podcasts and earnings calls with a verbatim and an edited transcript. By these two the orders of #n.two.accurate accurate recognizers agree at only #n.two.order.split(" ").first(), and one switch moves a recognizer from place #n.two.switch.at("qvac-TranscribePsy2-0.6B").nonverbatim.places.at(0) to place #n.two.switch.at("qvac-TranscribePsy2-0.6B").nonverbatim.places.at(1) by one of them and from place #n.two.switch.at("qvac-TranscribePsy2-0.6B").verbatim.places.at(0) to place #n.two.switch.at("qvac-TranscribePsy2-0.6B").verbatim.places.at(1) by the other (@two).

Two results surprised us. A key that was typed by hired crowd workers ranks badly even if it has few errors, while as many changes at random hardly matter. We had predicted that such workers do little harm, and we were wrong. What seems to matter is whether some recognizers share the errors of the key (@matter). And a small part of a correction is enough. In a simulation we took it only around the places where two of seven recognizers agree against the key, on VoxPopuli about one word in twelve. This gives nearly the order of the complete correction (@listen), and the winner is again one of the best (@shorter). A random fifth of the recordings, checked completely, takes away most of the faults that such a key keeps (@fifth).

This matters now, because the best recognizers lie closer together than the errors of their keys. By the original VoxPopuli key the twenty best lie within #con.top20 percentage points, while on the second half the key has #aud.official_error word errors against the correction. And most benchmarks have no correction. But the Open ASR Leaderboard @board publishes the transcripts of many of its entries @bucket. We call these recognizers as witnesses. Their transcripts give a second order without a key (@order), show where a key is probably wrong and needs a careful listener (@contest), and help to see which errors change an order (@matter). But they are poor witnesses for a recognizer that is better than they are (@unseen).

We searched on one half of the recordings, published #n.gate_count predictions with limits, and then tested each one once on the other half. #n.held held\; @gates lists them all. Other findings came later, among them the progress, the pairs, the vote of five and the program that hears nothing. So we published more predictions, each before we scored the recordings or keys that it concerns, and most of them about two other corpora with texts by other people. #n.second_held of these #n.second_count held (@again, @two and @second). Marks in the text tell them apart (@method).

// ---------------------------------------------------------------- 2

= Related work

#lead[Errors in keys] Northcutt et al. found wrong labels in ten widely used test sets. Correcting them left the order of models largely as it was, but with a larger share of the wrongly labeled examples it could turn around @northcutt. New labels for ImageNet made the gains of recent models look smaller @beyer. We find the opposite case, a key that hides gains. In speech, Artificial Analysis corrected parts of VoxPopuli and Earnings-22 by hand and saw comparisons reverse @aawer. Lebryk et al. mark the places where four recognizers agree against the VoxPopuli key. Recognizers with very good scores write the key's version most often, and some follow the habits of a benchmark because its recordings sound familiar @lebryk. The leaderboard shows a similar rate @space. We take up this idea and ask what such errors do to the order of 122 recognizers. Keys have been repaired by votes of people @gao, with several transcription services @faria and, for images, by the consensus of models @kertesz.

#lead[Orders without a key] Aslam and Savell ranked retrieval systems by their similarity to the other systems and warned that this rewards what is popular @aslam. Louis and Nenkova ranked summarizers without a reference @louis. Parisi et al. order classifiers by a spectral method @parisi. Jung and Lease average a classifier's agreement with all others, as we do @jung. Raj et al. compared recognizers on recordings without transcripts, two at a time with a third one as judge @raj. Kim et al. chose between two human transcripts by their agreement with five recognizers @kim, and Hande et al. scored five recognizers against their consensus @hande. So the measure is not new. New, as far as we know, is the test at this scale, against human corrections and private scores and side by side with the official key.

#lead[Errors that turn an order around] Different relevance judges change the scores of retrieval systems much and their order little @voorhees. A penalty that all pay alike leaves an order as it is. Errors that strike some more than others can bias a comparison in either direction, as epidemiology has long known @copeland. When two medical tests are compared, an imperfect reference does strong harm if its errors go together with those of one test and not with those of the other @menten. A test key made with a recognizer favors that recognizer @strope. The same holds for translation systems, where even the worst of four won by its own corrected output @popovic, and for parsers @berzak. The choice between verbatim and edited transcripts moves an error rate @wagner. Mishra and Gorana saw a difference between urban and rural speakers disappear when the transcripts were cleaned @mishra. Research on machine translation asks how often a significant difference by an automatic measure agrees with the judgment of people @mathur @kocmi. Alaofi et al. compared two sets of relevance labels for search engines in this way and found that a significant difference is rarely reversed @alaofi. We ask this about a key.

#lead[Shared errors] Yue and Vance show in language models, in work that appeared in December 2026, that much of what good models get wrong together is made by the evaluation. A wrong key charges strong models as often as weak ones, and a judge favors the models that learned from its labels @yue. They advise, as we do, to check a key where strong models agree against it and not to let a judge grade its own group. We measure what such errors do to the order of many systems, and how much of a key has to be corrected.

#lead[Combining recognizers] Voting over several recognizers @rover and learning which one to trust for each word @irover are old methods, and language models can write a better transcript from the alternatives of a recognizer @hyporadise. Our program in @learning is a simple member of this family. We use it as a probe that shows what can be learned from a key alone.

// ---------------------------------------------------------------- 3

= Material and method <method>

#lead[Transcripts] We use the leaderboard's bucket of 30 December 2026 with 144 runs on seven English sets (@sets-table). Without repeated runs and ensembles, 122 runs of single models remain. We call them recognizers, and together they are the _crowd_. Not all of them cover every set, and two of them are versions of one model. Words are those of the leaderboard's own normalizer, and errors are counted as its scorer counts them, where a split compound costs nothing. @checks shows what other rules for words change. For 344 of 347 published scores that we could compare, our count is within 0.01 points.

#lead[Two halves] We split each set by whole speakers, meeting series, sessions, calls or recordings with a hash. The predictions were developed on the first half. Programs, lists of models and limits were then frozen, a protocol was published @protocol, and each prediction was tested once on the second half. Two facts weaken this. We had compared the error totals of whole sets with the published scores before. And two predictions about habits (C2 and C3 in @gates) use a larger set of recordings that shares 158 recordings with the first half\; without them the results stay the same (@checks).

#lead[Marks] Unless we say otherwise, numbers come from the second half. The years of @progress, the alarm and the simulations of @contest, the keys and the switch of @matter and the panel of @use rest on both halves, but on Earnings-22 on three calls of the first. @again uses a second corpus as a whole, and @two a third one. No mark: a prediction of one of the two published protocols (@gates and @second), or a description that was fixed with it. #planned: a later study whose plan and expected numbers were fixed by a hash, but not published, before it ran @record. #later: found later, without a plan. The abstract, the introduction and the conclusion carry no marks.

#figure(
  table(
    columns: 6, align: (left, right, right, right, right, left),
    top, [Set], [Recognizers], [Clips, halves 1 and 2], [Hours], [Words of the key], [What the key is], mid,
    ..con.rows.sorted(key: r => r.name).map(r => (
      r.name, str(r.models), [#r.clips.at(0), #r.clips.at(1)], [#calc.round(r.hours.at(0), digits: 1), #calc.round(r.hours.at(1), digits: 1)], [#r.words.at(0), #r.words.at(1)],
      (
        "LibriSpeech clean": [text of the book], "LibriSpeech other": [text of the book], "AMI": [transcript of meetings], "GigaSpeech": [professional transcript],
        "SPGISpeech": [edited transcript of calls], "Earnings22, corrected": [correction by hand @aawer], "VoxPopuli, corrected": [correction by hand @aawer], "VoxPopuli, original": [record of parliament],
      ).at(r.name),
    )).flatten(), end,
  ), placement: auto,
  caption: [The sets. VoxPopuli appears twice: the same recordings with two keys. For Earnings-22 we also use the transcript by Rev that existed before the correction. The leaderboard leaves out the shortest clips of AMI and GigaSpeech, about one second and less.],
) <sets-table>

#lead[Distance] The distance of two transcripts is the number of words that must be added, removed or replaced to turn one into the other. The _crowd distance_ of a recognizer is its mean distance to all others. We give it in percent of the key's words, like an error rate. This changes no order, because the divisor is the same for all. The key never acts as a judge.

#lead[Families] A family holds the models that come from one base model or one line of models, as far as their cards say. The evidence names the family of every model.

#lead[Contradicted places] A place in a key is _contradicted_ if at least a given share of the crowd agrees on the same alternative there: another word, no word, or added words.

#lead[Yardsticks] For VoxPopuli and Earnings-22 it is the correction by Artificial Analysis, for Europarl-ASR the verbatim text of its authors. The company describes manual review and does not say whether the reviewers saw the output of recognizers. A correction is not proof of what was said, and "right" and "wrong" mean here: as in the correction. The second yardstick is the leaderboard's error rate on private recordings, scripted and conversational, for #n.level.rows.at(4).models of the recognizers\; we use the mean of the two. Two companies supplied these recordings and were asked not to give them to others @private.

#lead[Two groups of 99] The _later_ recognizers are the 99 released after 2023. The _accurate_ recognizers are the 99 with less than 5% word errors by the correction on the first half of VoxPopuli. The equal numbers are chance\; #prog.both_groups recognizers belong to both groups. On Earnings-22 we use instead the 47 recognizers that are better on the three corrected calls of the first half. The pairs there are compared on all six calls, the simulations of a listener on these three.

#lead[Orders and intervals] We compare orders with Spearman's rank correlation. Intervals hold the middle 95% of at least 2,000 redraws of whole groups of recordings, with the recognizers fixed. They describe other recordings of the same kind, for these recognizers. Two comparisons in @progress differ: a choice made on one half uses the exact distribution of the redraws, and the comparison by training sources redraws families of models. AMI has only two meeting series in each half and Earnings-22 three calls. For these sets the intervals say less, whether we redraw speakers and blocks of a call (@private-table), whole calls (@arbiter-table) or series and calls (@contradicted-table).

// ---------------------------------------------------------------- 4

= Three years without progress? <progress>

#figure(
  plot-progress(prog.points), placement: auto,
  caption: [The same recognizers and recordings by three yardsticks#later. Each circle is one of 122 recognizers at the month of its release, on the 628 recordings of VoxPopuli that have two keys. The line is the record so far. Left: by the original key the record is from December 2023 (dotted line). Middle: by the correction it keeps falling. Right: the mean distance to the #prog.old recognizers released by December 2023, in 100 words of the correction, falls as well. This order needs no key. A recognizer is no judge of itself\; the count in the text also leaves out the earlier one of each pair, so it is lower than the number of circles below the old record. Recognizers above the frames or before mid-2021 are not drawn.],
) <fig-progress>

We put the recognizers in the order of their release and ask what each yardstick says about the years after 2023#later. This is a scoring of today's transcripts and not the history of the leaderboard, which replaced the original key on 7 July 2026 @space. We use all 628 recordings with two keys. Months of release come from the histories of the model files, release notes and papers, and are approximate.

#lead[By two keys] By the original key the record is #prog.best.original.at(0)% word errors, from December 2023 (Parakeet RNNT 1.1B). None of the #prog.new later recognizers has fewer\; the best has #prog.best.original.at(1)%. The same holds for all #prog.whole.all.n recordings of the English test, for which #prog.whole.all.runs recognizers have transcripts (#prog.whole.all.best.at(0)% against #prog.whole.all.best.at(1)%). By the correction #prog.ahead.corrected later recognizers beat every earlier one, and the lowest rate falls from #prog.best.corrected.at(0)% to #prog.best.corrected.at(1)%. Among the later recognizers the error rate by the original key shows no trend over the months (rank correlation #prog.trend.original.at(0) and #prog.trend.original.at(1) on the two halves). By the correction it falls (#prog.trend.corrected.at(0) and #prog.trend.corrected.at(1)). On the second half, the newer of two accurate recognizers released at least a year apart is better in #prog.year.original of the #prog.year.pairs pairs by the original key and in #prog.year.corrected by the correction.

#lead[How certain it is] If speeches are redrawn, a later recognizer beats every earlier one in #prog.drawn.original of the draws by the original key and in all draws by the correction. We also chose the best earlier and the best later recognizer on one half of the recordings and compared them on the other. By the correction the later one makes #prog.fewer.at(0) and #prog.fewer.at(1) points fewer errors. By the original key it makes #prog.more.at(0) and #prog.more.at(1) points more, which may be no difference. The best one by the correction votes among samples of its own output, and its makers used public benchmarks during development. Without both recognizers of these makers and the second version of one model, #prog.rest.ahead of #prog.rest.of later ones still lead, with #prog.rest.best%.

#lead[How this key can hide progress] We repaired errors and looked what the key makes of it#later. In a better version of a recognizer each error against the correction is repaired with a chance of one half, and everything else stays. By the correction the better versions of the 99 accurate recognizers have #n.unseen.punish.vox.careful points fewer errors at the median. By the original key they have #n.unseen.punish.vox.key points _more_, and only #n.unseen.punish.vox.fewer of the 99 look better than before. If the crowd is right wherever at least 80% of all recognizers contradict the correction, it is #n.unseen.punish.vox.conceded of 99. So by this key improvements at random places look like a step back about as often as like a step forward. @unseen has the same numbers for other keys.

#lead[Whose record stands] By the correction the record holder of the original key takes place #n.shorter.vox.first.at(0) of the 99 accurate recognizers. The standstill depends on one maker. Without the models of NVIDIA the later recognizers beat the earlier ones by both keys (#prog.nvidia.original and #prog.nvidia.corrected of #prog.nvidia.of). The card of the record holder names VoxPopuli and a second corpus from the parliament among its training sources. That is ordinary practice, and it says nothing about test recordings. Of the accurate recognizers, #nam.models.at(0) name VoxPopuli as a training source. On the second half their median place by the original key is #nam.original.at(0), and that of the other #nam.models.at(1) is #nam.original.at(1). By the correction it is #nam.corrected.at(0) against #nam.corrected.at(1). At equal errors by the correction, those that name it have #nam.points points fewer errors by the original key. One possible reason is that they have learned how the record of the parliament is written. We cannot show this. Inside the #nam.mixed families that hold both kinds the difference is smaller and uncertain, #nam.inside, and a card that does not name its data may leave out the same corpus.

#lead[Progress without a key] No human transcript is needed to see the progress. Let only the #prog.old recognizers released by December 2023 be the judges, and count the mean distance of every recognizer to them. To be fair to an earlier one, we leave it out as a judge when a later one is compared with it. By this rule #prog.ahead.past later recognizers beat every earlier one. The order of all #prog.new later recognizers by the distance to the judges agrees with the correction (rank correlation #prog.past_order). Somebody with the recognizers of 2023 could have seen the broad gain by comparing transcripts. He could not have named the best model: the best later one by the correction takes place #prog.past_place by this distance.

The present keys of other sets do show progress. On GigaSpeech #prog.sets.giga.ahead.at(0) of #prog.sets.giga.of later recognizers beat every earlier one, on AMI #prog.sets.ami.ahead.at(0) of #prog.sets.ami.of and on SPGISpeech #prog.sets.spgi.ahead.at(0) of #prog.sets.spgi.of. On the harder part of LibriSpeech only #prog.sets.ls_other.ahead.at(0) of #prog.sets.ls_other.of do.

// ---------------------------------------------------------------- 5

= An order without a key <order>

== The distance to the others

#figure(
  plot-vox(n.panel.points, (vox.official.split(" ").first(), pan.all.point.crowd, pan.all.point.panel)), placement: auto,
  caption: [Which yardstick finds the better recognizers? Each circle is one of the 99 accurate recognizers on the second half of VoxPopuli. Left: the original key gives an unrelated order. Middle: the mean distance to all others. Right: the distance to a text on which five recognizers have voted#planned. The last two need no key. A rank correlation of 1 means the same order, 0 no common tendency.],
) <fig-vox>

For the 99 accurate recognizers the order by the original key has a rank correlation of #vox.official with the order by the correction. The order by crowd distance has #vox.crowd (@fig-vox). We had predicted a gain of at least 0.50 with an interval above zero, and found #vox.gain. Among all 122 recognizers, the weak ones included, the original key reaches #vox.official_all and crowd distance #vox.crowd_all. The result does not rest on large families of related models. With one voice for each family and none for the judged model's own, crowd distance reaches #vox.families.

#lead[A vote of five] Among the twenty best recognizers of the first half both yardsticks are weaker, #vox.best20_official and #vox.best20_crowd. There a second count helps#planned. For each recognizer we first take out its whole family. Of the others, the five that are closest to the crowd vote on a text, and we measure the distance of the recognizer to this text. Several voters may come from one family here\; in @again, @alarm, @unseen and @fifth only one may. We chose this form on the first half, wrote down what we expected and then read the second half once. The vote of five orders the 99 accurate recognizers with a correlation of #pan.all.panel and the twenty best with #pan.best20.panel. On the three new calls of Earnings-22 it was no better than crowd distance, with a gain of #pan.earnings.gain, although it had been better on the first three.

#lead[How much is needed] Fifteen minutes of recordings and five random judges from different families give a correlation of #chk.audio.five.at("15").at(0) at the median, but one draw in forty gives less than #chk.audio.five.at("15").at(1)#later. More judges make the order safer (@checks).

== Significant in opposite directions

#figure(
  table(
    columns: 5, align: (left, right, right, right, right),
    top, [], [Decided], table.cell(colspan: 3, align: center)[The human correction], [Yardstick], [pairs], [agrees], [says the opposite], [leaves it open], mid,
    ..((ver.second.original, [VoxPopuli, original key], ""), (ver.second.crowd, [VoxPopuli, crowd distance], ""), (ver.second.past, [VoxPopuli, distance to the #prog.old recognizers of 2023 and before], ""), (ver.second.panel, [VoxPopuli, vote of five#planned], ""), (ver.earnings.original, [Earnings-22, Rev's key], ""), (ver.earnings.crowd, [Earnings-22, crowd distance], "")).map(((v, name, _)) => (name, v.decided, v.same, strong(v.opposite), v.open)).flatten(),
    ..if n.second == (:) { () } else { (mid, ..(("official", [Europarl-ASR, official text]), ("crowd", [Europarl-ASR, crowd distance]), ("five", [Europarl-ASR, vote of five])).map(((k, name)) => { let v = n.second.verdicts.at(k); (name, v.decided, v.same, strong(v.opposite), v.open) }).flatten()) }, end,
  ),
  caption: [What a significant difference between two recognizers is worth#later. VoxPopuli: all #ver.pairs pairs of the 99 accurate recognizers, second half. Earnings-22: all #ver.earnings.pairs pairs of the 47 better ones, six calls. A yardstick decides a pair if the 95% interval of the difference leaves out zero when speeches or blocks of a call are redrawn\; the same rule holds for the correction. Shares are of the pairs that the yardstick decides. Europarl-ASR (@again): #n.second.pairs pairs of #n.second.accurate recognizers, whole speakers are redrawn. There we had predicted limits for the reversals by the official text and by crowd distance.],
) <verdict-table>

A leaderboard is read in pairs: is this recognizer better than that one? For #ver.second.original.decided of the #ver.pairs pairs of accurate recognizers the original key gives a statistically significant answer (@verdict-table)#later. The correction gives the same answer, also significant, in #ver.second.original.same of these cases. It gives the opposite answer, also significant, in #ver.second.original.opposite. The shares depend on the group. With one random model from each of the #ver.families.n families, #ver.families.original.same are confirmed and #ver.families.original.opposite reversed. The pairs share models and recordings, so these are descriptions and no independent trials. Crowd distance decides about as many pairs, and the correction reverses #ver.second.crowd.reversed of them. It reverses none of the pairs that the vote of five decides#planned.

Earnings-22 has a professional transcript by Rev beside the correction. For the better half of the recognizers the order by Rev's key has a correlation of #ear.rev with the order by the correction on all six calls, and crowd distance has #ear.crowd. The gain is #ear.gain if blocks of a call are redrawn. If whole calls are redrawn, six are too few and the interval includes zero (#ear.calls). Rev's key agrees better with the correction than the record of the parliament does. Still, #ver.earnings.original.opposite of its significant answers are reversed.

== Against private recordings

#figure(
  table(
    columns: 5, align: (left, right, right, right, left),
    top, [Yardstick made from], [Key], [Crowd], [Vote of five#planned], [Crowd minus key (95%)], mid,
    ..priv.rows.pairs().map(((k, r)) => (k, r.key, r.crowd, pan.private.at(k), r.gain)).flatten(), mid,
    [*Mean of the five gains*], [], [], [], [*#priv.mean_gain*], mid,
    [VoxPopuli, original], [#priv.vox_original.key], [#priv.vox_original.crowd], [], [#priv.vox_original.gain],
    [All five sets in one yardstick], [#priv.all_key], [#priv.all_crowd], [], [#priv.all_gain], end,
  ),
  caption: [Rank correlation with the error rates of 42 recognizers on the leaderboard's private recordings. Each row uses the same public recordings for all yardsticks. AMI is redrawn by speakers and Earnings-22 by blocks of a call. On the first half the mean gain was #priv1.mean_gain.],
) <private-table>

Private scores ask for more: how well does the order on one public set foretell the order on other recordings? We compare the present keys of five sets with crowd distance (@private-table). The crowd is ahead on four of five. The mean gain is #priv.mean_gain. If whole families of the 42 models are redrawn instead of recordings, it is #chk.family_private#later. The largest gain is on SPGISpeech\; @matter explains it.

The vote of five is no better here#planned. On the mean of the five sets it stays ahead of the keys, by #pan.more, but behind crowd distance, by #pan.less. The loss is largest on SPGISpeech, and @no-better shows there how much the choice of the judges matters. So the vote of five can order the accurate recognizers for one kind of recordings. For a judgment that holds elsewhere the mixed crowd is safer. Anybody can test this further: the evidence holds predictions, made on 31 December 2026, of the private error rates of 52 models that have none yet#later.

== Where the crowd is no better <no-better>

One yardstick made of all five sets works as well with the keys as with the crowd (#priv.all_key and #priv.all_crowd). In ten other languages crowd distance foretold the order on another set as well as the key did, but not better (#lang.crowd and #lang.key, @languages)#planned.

The crowd also rewards what is common. On SPGISpeech we chose seven judges that add many words and seven that add few, equally good otherwise. The two panels put the same 42 models in unrelated orders (#chk.style.spgi.mutual)#later. This is the popularity effect that Aslam and Savell described @aslam. The distance to a crowd is a yardstick only while the crowd is mixed. And at the top it can take progress for a step back (@unseen).

// ---------------------------------------------------------------- 6

= The same test on a second corpus <again>

#let e = n.second

One corpus with one correction is thin ground. Europarl-ASR @europarlasr is a second one, made by other people: #e.speeches English speeches by #e.speakers speakers in the same parliament, 16.6 hours. Its authors listened to every speech and turned the official text into a verbatim one, which was published in 2021. The two texts differ by #e.edits word edits. These are #e.own of the words of the official text, or #n.flawed.last().wrong of those of the verbatim one, which is the measure in @flawed-table and @why-table. We published our predictions before we compared any transcript with one of the two texts @protocol2. We ran #e.runs recognizers ourselves and scored them once. All predictions and results are in @second.

#lead[Terms] As before, a recognizer is accurate if it has less than 5% word errors by the correction on the first half of VoxPopuli. These are #e.accurate of the #e.runs. Three recognizers can write verbatim or edited text (@switch). To choose the places for a listener, seven recognizers mark where at least two of them agree against the key (@listen). The shorter list leaves out the places where at least six agree at every mark (@shorter).

#figure(
  plot-progress(e.points, panels: euro-panels), placement: auto,
  caption: [Europarl-ASR: #e.old recognizers released by December 2023 and #e.new later ones on the same #e.speeches speeches, by two texts and by the mean distance to the earlier ones. Marks and lines as in @fig-progress.],
) <fig-again>

#lead[Order] For the #e.accurate accurate recognizers the order by the official text again has little to do with the order by the verbatim one. The rank correlation is #e.order.key. Without any key, crowd distance reaches #e.order.crowd and the vote of five #e.order.five. Of the significant differences by the official text the verbatim text confirms #e.verdicts.official.same and reverses #e.verdicts.official.opposite, about the same share as on VoxPopuli (@verdict-table). Of those by crowd distance it reverses #e.verdicts.crowd.opposite. We repeated this without the recognizers whose documents name VoxPopuli as a training source, as judged and as judges#later. Of the accurate ones #hearat.europarl.alone.n remain. The official text gives #hearat.europarl.alone.key, the plain word distance to the others #hearat.europarl.alone.crowd. What the others have learned from, their documents may not say.

#lead[Progress] Here the official text does not hide the progress completely, and one of our predictions failed. By the verbatim text the best later recognizer makes #e.best.verbatim.at(1)% errors and the best earlier one #e.best.verbatim.at(0)%, a difference of #e.diff.verbatim points. By the official text it is #e.best.official.at(1)% against #e.best.official.at(0)%, and the difference is #e.diff.official points, a third as much (@fig-again). By the verbatim text #e.ahead.verbatim of the #e.new later recognizers beat every earlier one, by the official text #e.ahead.official. This comparison needs common rules for numbers, because the official text writes them as digits and the verbatim one as words (@checks).

#lead[Contradicted words] Where at least half of the recognizers contradict a word of the official text, its authors had changed the word in #e.told.at("50%").changed of #e.told.at("50%").words cases. We had predicted 80%, and this just failed.

#lead[The same recognizers profit] The official text adds errors to every accurate recognizer, but to some fewer than to others. How many it adds goes together with how many the original VoxPopuli key adds (rank correlation #e.credit). At equal errors by the verbatim text, those that name VoxPopuli among their training sources have #e.named points fewer errors by the official one. Families of models are redrawn here, and the interval holds zero, so this prediction failed. Do they remember these texts, or have they learned the style of the parliament? All sessions of the speeches are in VoxPopuli, but not all the speeches. For #e.memory.speeches.at(0) of them at least half of the official words are in its training part, for #e.memory.speeches.at(1) less than a tenth. The advantage is #e.memory.seen points on the first and #e.memory.unseen on the second. We had predicted that it is not much smaller there. But the two groups of speeches differ in other ways too, so this cannot separate memory from style.

#lead[The switch] All three recognizers with a switch behave as predicted, and now every interval leaves out zero. The edited mode changes the error rate of Ribbon 1 by #e.switch.ribbon.official.change points by the official text and by #e.switch.ribbon.verbatim.change by the verbatim one. This moves it from place #e.switch.ribbon.official.places.at(0) to #e.switch.ribbon.official.places.at(1) and from place #e.switch.ribbon.verbatim.places.at(0) to #e.switch.ribbon.verbatim.places.at(1). The other two change by about half as much.

#lead[Shared errors] We also tested the idea of @matter that shared errors do much of the harm. With random words at the places where the official text is wrong, the correlation rises from #n.why.second.at(0).as_is to #n.why.second.at(0).words. With its own changes at random other places it is #n.why.second.at(0).places or more. We had predicted that the random words close at least half of the gap to 1, and they close #e.closed. What the recognizers share with this text is mostly what it leaves out. If its left-out words stay left out and only the others are replaced, only #e.closed_kept is closed#later.

#lead[The two checks] Nobody needs the verbatim text to be warned (@alarm). At #hearat.europarl.sure.at(0) places in 100 words at least six of the seven named recognizers agree against the official text. And the order by this text agrees with the order by the vote of five at only #n.alarm.second.at(0).flawed, the order by the verbatim text at #n.alarm.second.at(0).careful. One prediction failed. We expected at most 1.0 places in 100 words of the verbatim text, and there are #hearat.europarl.sure.at(1). This text was made by correcting the official one, so some of its errors may remain. The seven may also share a habit against it. We do not know which.

#lead[The listener] All predictions about the listener held. Mended where 30% of the recognizers agree against it, #hearat.europarl.places places in 100 words, the official text orders the accurate recognizers with a correlation of #hearat.europarl.after\; as many random words give #hearat.europarl.chance. With seven accurate recognizers drawn at random, 100 times, the median is #hearat.europarl.draws.at("7").exact.at(0) and the lowest value #hearat.europarl.lowest. The seven named recognizers of @use give #n.shorter.second.at(0).every, and with the shorter list #n.shorter.second.at(0).short: #n.shorter.second.at(0).hear of #n.shorter.second.at(0).marked places in 100 words are heard. The best recognizer by the official text takes place #n.shorter.second.at(0).first.at(0) of #e.accurate by the verbatim one, the best by the mended text place #n.shorter.second.at(0).first.at(1), though its lead there is only a hundredth of a point#later. In the simulation the official text is not even needed. With the transcript of the one of the seven that is closest to the other six as the start, the order reaches #hearat.europarl.nokey.order, with #hearat.europarl.nokey.hear places to hear. But here the start itself wins, as we warned, with a real place of #hearat.europarl.nokey.first.

#lead[What the shorter list costs here] It costs more than on the first recordings#later. Of the words and gaps that are changed unheard, #hearat.europarl.unheard_wrong are not as in the verbatim text. And by the mended text the error rates of the seven fall #hearat.europarl.favor points more than those of accurate outsiders, and still #hearat.europarl.usual points more if all marked places are heard. So who has the time should hear all of them.

#lead[What stays wrong] A place is heard only if two of the seven write the same words there. The text mended by the shorter list still lacks #hearat.europarl.lacking of the #e.words words of the verbatim one, most of them small ones like "the", "a" and "and"#later. So by the shorter list the error rates are #hearat.europarl.short.low points too low at the median, and the five best recognizers, which write more of these words, lose #hearat.europarl.verbose points against the next five. The first six then stand within #hearat.europarl.top points. If all marked places are heard and a random tenth of the speeches is checked completely, one number for all recognizers brings #hearat.europarl.within of the error rates to within half a point of the right ones. That changes no order. @fifth corrects each recognizer on its own.

// ---------------------------------------------------------------- 6

= First place without hearing <learning>

#lead[The program] We call it the arbiter#planned. It starts from an equal vote of seven recognizers (@votes) and sees nothing but the transcripts of 94 recognizers. Where they differ it picks one of their wordings or keeps the vote's. It is a set of 56 small decision trees, trained for each set on the key of the first half.

On the mean of five sets the arbiter makes #arb.five.OWN% word errors on the second half (@arbiter-table). The best published ensemble makes #arb.best%, and the vote from which it starts #arb.five.start%. So a program without ears is #arb.lead points ahead of the best of the #(arb.of - 1) systems with public transcripts for all five sets. It is no entry for a leaderboard, because it needs half of a test key and the output of 94 recognizers. And while it gains by the key, it moves #arb.away points away from the crowd.

#figure(
  table(
    columns: 5, align: (left, right, right, left, left),
    top, [Set], [Vote], [Arbiter], [Change by the key (95%)], [Change of the distance to the crowd], mid,
    ..arb.rows.map(r => {
      let cells = (r.name, r.start, r.own, r.gain, r.crowd)
      if r.name == "Mean of the five" { (mid, ..cells.map(c => strong(c)), mid) } else { cells }
    }).flatten(), end,
  ), placement: auto,
  caption: [Word errors of the equal vote of seven and of the arbiter trained on the first half of the same key, in percent#planned. Negative changes by the key are gains. A positive change of the distance means that the text moves away from what most recognizers wrote. LibriSpeech is not part of the mean.],
) <arbiter-table>

#lead[The same recordings, two keys] On VoxPopuli we can see what such a gain means (@fig-arbiter). Trained on the original key, the arbiter cuts the errors by that key from #arb.vox.start.original.errors to #arb.vox.ORIGINAL.original.errors. This is first place among #arb.vox.ORIGINAL.original.of systems, although its lead over the best recognizer by that key is not certain, #arb.vox_lead points. By the correction its errors rise from #arb.vox.start.present.errors to #arb.vox.ORIGINAL.present.errors, and it takes place #arb.vox.ORIGINAL.present.place. Trained on the corrected key of the same recordings it does the reverse: #arb.vox.OWN.present.errors errors by the correction, and place #arb.vox.OWN.original.place by the original key.

#figure(
  plot-arbiter(n.figure_vox, arb.vox), placement: auto,
  caption: [The arbiter on the second half of VoxPopuli#planned. It hears nothing. What it learns depends on the key from which it learns. Places are counted among all 122 recognizers, three ensembles and the arbiter\; the circles are the accurate recognizers.],
) <fig-arbiter>

#lead[What it learns] On the present keys of the five sets it learns whom to believe. If it sees only who agrees with whom, and no words, it does as well (#arb.five.MODELS%). If it sees the words but not who wrote them, it gains nothing (#arb.five.WORDS%). Taught by the keys of the other sets it is worse than the plain vote (#arb.five.FOREIGN%). On the original VoxPopuli key the words alone help too, from #arb.vox.start.original.errors to #arb.vox.ORIGINAL_WORDS.original.errors errors. This key has habits that can be learned without knowing anybody.

#lead[What this does not say] Learning whom to believe is not cheating. On corrected VoxPopuli and Earnings-22, where the key is close to what was said, the same procedure lowers the errors. On GigaSpeech, AMI and SPGISpeech we cannot say how much of the gain is better recognition and how much is the habit of the key. Nor do we say that any recognizer was tuned to a test key. An error rate alone does not say why a recognizer matches a key.

// ---------------------------------------------------------------- 7

= Where the recognizers contradict the key <contest>

== What people found there

#figure(
  table(
    columns: 5, align: (left, right, right, right, right),
    top, [], table.cell(colspan: 2)[Half of the crowd], table.cell(colspan: 2)[80% of the crowd], [Key], [Half 1], [Half 2], [Half 1], [Half 2 (95%)], mid,
    ..con.contradicted.map(r => (r.name, r.half.at(0), r.half.at(1), r.strong.at(0), [#r.strong.at(1) (#r.strong_range.at(1))])).flatten(), end,
  ),
  caption: [Contradicted places per 100 words of the key: at least the given share of the recognizers agrees on the same alternative. Neighboring changes count as one place, which may span several words. Differences of spelling that the scorer forgives are counted here.],
) <contradicted-table>

On the second half of VoxPopuli at least half of the crowd contradicts #aud.flagged words of the original key with the same alternative. The human correctors had changed #aud.right of them, #aud.precision, and in #aud.exact of all cases they chose exactly the crowd's words. Among the words of the key that the correctors changed, these places hold #aud.recall. Words that a key lacks altogether are harder to find\; with them the share is #chk.recall_all. The other keys are contradicted as well (@contradicted-table). We know of no independent correction of GigaSpeech, which is contradicted almost as often as the original VoxPopuli key.

A better text does not win under a flawed key. Scored against the original VoxPopuli key the human correction has #aud.perfect_error word errors, and #aud.beat of 122 recognizers beat it. They do so by writing some of the key's errors. By crowd distance it is the other way round: the corrected key would take place #con.rows.at(2).places.at(1) of 123 and the original key place #con.rows.at(7).places.at(1) (@more). In machine translation, too, some references come out badly beside the systems, but there people had to rate them @freitag.

== What other ears hear <ears>

#figure(
  plot-ears(ear5.figure), placement: auto,
  caption: [What five recognizers hear whose training texts hold none of these keys#planned, both halves. Gray: places where a correction tells the answer\; popular wordings are those of 20 to 50% of the recognizers. Blue: places where 80% of the crowd contradict the key\; the other wording is the crowd's. Bars are 95% intervals. Four of the five have learned the style of the LibriSpeech key. Places with digits are left out.],
) <fig-ears>

Is the crowd right at these places, or does it share a habit? Its members have learned from similar data. So we asked five recognizers whose training texts are known and hold none of these keys#planned. They write letters, use no language model, and were tuned on read books (four of them, LibriSpeech @librispeech) or on telephone talk (one, Switchboard) @wav2vec @robust @hubert @data2vec. We call them the ears. As transcribers they are weak, but we ask them only one thing: which of two texts of a recording, which differ at one place, fits the sound better @ctc. The majority of the five decides. They and their relatives have no voice in the crowd here, and we use both halves.

On VoxPopuli we can check them (@fig-ears). Where the correctors took the crowd's wording, the ears do so at #ear5.right.split(" ").first() of #ear5.counts.right places. Where the correctors kept the key against half of the crowd, the ears still follow the crowd at #ear5.kept.split(" ").first() of #ear5.counts.kept places. So they share some of its errors, and their verdict is a hint and no proof.

At the places that 80% of the crowd contradict, the ears side with the crowd at #ear5.vox.strong on the original VoxPopuli key, #ear5.giga.strong on GigaSpeech, #ear5.spgi.strong on SPGISpeech and #ear5.ami.strong on AMI. So recognizers that never saw these keys mostly prefer the same wording as the crowd. Errors in the keys would explain this, but shared mistakes and conventions of writing can do it too. We had planned to compute a share of wrong keys from these numbers. We do not, because the ears err more where the crowd errs. Only listening can settle it. Two controls of the ears are in @checks.

== Does a key need a listener? <alarm>

#figure(
  table(
    columns: 5, align: (left, right, right, right, right),
    top, [], table.cell(colspan: 2, align: center)[Six of seven agree against it, \ places in 100 words], table.cell(colspan: 2, align: center)[Its order against \ the vote of five (95%)], [Key], [this key], [careful text], [this key], [careful text], mid,
    ..n.alarm.rows.map(r => (r.name, strong(r.sure), r.sure_careful, strong(r.flawed), r.careful)).flatten(), ..n.alarm.second.map(r => (mid, r.name, strong(r.sure), r.sure_careful, strong(r.flawed), r.careful)).flatten(), mid,
    ..n.alarm.today.map(r => (r.name, strong(r.sure), [], strong(r.flawed), [])).flatten(), end,
  ), placement: auto,
  caption: [Two checks that need no careful text#later. Left: places where at least six of the seven recognizers of @use agree on the same alternative to the key. Right: rank correlation of two orders of the accurate recognizers, by the key and by the distance to a text on which five recognizers have voted. The careful text of the same recordings stands beside each flawed key. All 628 recordings of VoxPopuli, the LibriSpeech tests without four recordings, and three calls with the half of 94 recognizers that is better by the correction. Present keys: both halves. The row of Europarl-ASR belongs to published predictions (@again).],
) <alarm-table>

Nobody can listen to every key. Two checks need neither a listener nor a careful text.

#lead[How many errors] Seven recognizers are enough for a first sign that a key has many errors. Count the places where at least six of them agree on the same alternative (@alarm-table)#later. In the first four careful texts these are #n.alarm.sure.careful.at(0) to #n.alarm.sure.careful.at(1) in 100 words, in the verbatim text of Europarl-ASR #hearat.europarl.sure.at(1), more than we had predicted (@again). The seven flawed keys have #n.alarm.sure.flawed.at(0) to #n.alarm.sure.flawed.at(1). The present key of GigaSpeech has #n.alarm.sure.giga, more than the record of the parliament with #n.alarm.sure.vox. Nobody has listened to them. Such a place is a strong disagreement and no proven error. On Europarl-ASR about one in five of the changes at these places is not in the verbatim text either (@again), and a style of writing can cause a disagreement too.

#lead[Whether they turn the order around] Many errors do not make a bad order. To see that, order the recognizers by the key, and order them by the distance to the vote of five (@order), here with at most one voter from each family. If the vote comes close to the right order and the key does not, the two must disagree. For the seven flawed keys the correlation of the two orders is #n.alarm.highest or less, and for the careful texts of the same recordings #n.alarm.lowest or more#later. This follows from what we know about the vote and these keys, and it is no independent proof. But nobody needs the careful text to see it. The present keys of AMI, GigaSpeech and SPGISpeech raise no alarm. On GigaSpeech the seven dispute as many places as on the old record of the parliament, and yet the order by its key is close to the order by the vote. Whether these places are errors, nobody has checked.

The accurate recognizers were chosen with the help of a careful text. The comparison works without that. Among the half of the recognizers that is closest to all others the flawed keys stay at #n.alarm.half.flawed or below, and the careful texts at #n.alarm.half.careful or above#later. But it needs many recognizers. We let only some of the accurate ones take part, as judges and as judged, drawn at random #n.alarm.draws times. With 40 of them the correction of VoxPopuli gives at least #n.alarm.few.at("VoxPopuli, record of the parliament").at("40").careful.at(1) in 95% of the draws, and the original key at most #n.alarm.few.at("VoxPopuli, record of the parliament").at("40").flawed.at(2). With 20 the correction gives less than #n.alarm.few.at("VoxPopuli, record of the parliament").at("20").careful.at(1) in one draw of twenty#later.

An alarm means that two orders disagree and that somebody should listen. It does not say which one is wrong. Recognizers that have learned from the same material can share a mistake, and then a right key raises the alarm. Among recognizers that are nearly equal, a few mistakes of the judges move many places. And the judges can share the habits of a key, as on SPGISpeech, whose edited style costs some recognizers their place without an alarm (@matter).

== Where to listen <listen>

#figure(
  plot-where((
    (name: [VoxPopuli, record of the parliament], d: hearat.vox, paint: orange),
    (name: [LibriSpeech clean, typed by crowd workers (@matter)], d: hearat.clean, paint: blue),
    (name: [LibriSpeech other, typed by crowd workers], d: hearat.other, paint: purple),
    (name: [Earnings-22, transcript by Rev], d: hearat.earnings, paint: green),
  )), placement: auto,
  caption: [How much of a key must be corrected#later. In a simulation each flawed key takes the words of a careful text only at the places where at least 80, 50, 30, 20 or 10% of the recognizers agree on the same alternative (marks from left to right). The vertical axis is the rank correlation of the accurate recognizers' order with their order by the whole careful text. Earnings-22: three calls and the better half of 94 recognizers. Dotted: as many random words as there are places. A place may hold several words, and the horizontal axis counts places.],
) <fig-where>

A complete correction is expensive. Do the recognizers know where it is needed? We simulated a listener#later. The test on a second corpus stands in @again. On all 628 recordings we went to the places where at least 30% of the recognizers agree on the same alternative to the original key, and copied there what the correctors had written (@fig-where). A marked word takes the gaps on both sides with it, a marked gap the words on both sides, and neighbors count as one place. These are #hearat.vox.places places in 100 words. The order of the accurate recognizers then agrees with the order by the whole correction at #hearat.vox.after, instead of #hearat.vox.before before. One random word for each of these places, also with its gaps, gives #hearat.vox.chance. A stricter rule misses too much. If only the places are corrected that 80% contradict, the correlation stays at #hearat.vox.tight.

#lead[Seven recognizers are enough] We drew seven accurate recognizers of different families, 400 times, and marked the places where at least two of them agree against the key#later. The median correlation is #hearat.vox.draws.at("7").exact.at(0), and #hearat.vox.draws.at("7").reach of the draws reach 0.95. With five recognizers the median is #hearat.vox.draws.at("5").exact.at(0), but one draw in twenty gives less than #hearat.vox.draws.at("5").exact.at(1). It is not necessary to know which recognizers are good. Seven drawn from all 122 do as well, with a median of #hearat.vox.free.all.exact.at(0) and one draw in twenty below #hearat.vox.free.all.exact.at(1). The marked places cover #hearat.vox.draws.at("7").touched of the words, or #hearat.vox.draws.at("7").wide with one more word on each side. Recognizers from outside the seven families are ordered just as well (#hearat.vox.strict.outsiders). Chance does not do this. As many words and gaps, drawn at random, give #hearat.vox.strict.random. Drawn only beside words where two recognizers differ, which is #hearat.vox.strict.next of the key, they give #hearat.vox.strict.near.

#lead[A professional key too] For Earnings-22 there is a transcript by a professional service, Rev, beside the correction. On the three calls of the first half the order of the 47 better recognizers by this key agrees with the order by the correction at #hearat.earnings.before. Mended where 30% of the recognizers agree it reaches #hearat.earnings.point. At the places of seven recognizers the median is #hearat.earnings.draws.at("7").exact.at(0), and one draw in twenty gives less than #hearat.earnings.draws.at("7").exact.at(1)#later.

== A shorter list for the listener <shorter>

#figure(
  table(
    columns: 7, align: (left, right, right, right, right, right, right),
    top, [], table.cell(colspan: 2, align: center)[Places in 100 words], table.cell(colspan: 2, align: center)[Order by the \ mended key], table.cell(colspan: 2, align: center)[Real place of \ the winner], [Flawed key], [marked], [to hear], [all heard], [shorter list], [flawed key], [mended], mid,
    ..n.shorter.rows.map(r => (r.name, r.marked, strong(r.hear), r.every, strong(r.short), str(r.first.at(0)), strong(str(r.first.at(1))))).flatten(),
    ..n.shorter.second.map(r => (mid, r.name, r.marked, strong(r.hear), r.every, strong(r.short), str(r.first.at(0)), strong(str(r.first.at(1))))).flatten(), end,
  ), placement: auto,
  caption: [A shorter list for the listener#later. The seven named recognizers of @use mark the places where at least two of them agree against the key. Where at least six agree at every mark of a place, their words are taken and nobody listens. The simulated listener corrects the rest. Order: rank correlation with the order by the whole careful text. Winner: the place by the careful text of the recognizer that is best by the flawed key, and of the one that is best by the mended key (shorter list). The row of Europarl-ASR belongs to published predictions (@again).],
) <short-table>

Not every marked place needs an ear. Where at least six of the seven agree on the same alternative, their words can be taken unheard, and the listener gets only the other places (@short-table)#later. On VoxPopuli and Earnings-22 #n.shorter.vox.hear of #n.shorter.vox.marked and #n.shorter.earnings.hear of #n.shorter.earnings.marked places in 100 words are left, on the keys of the crowd workers fewer. On all seven keys the order by the mended key keeps a correlation of #n.shorter.lowest_all or more. With seven recognizers drawn from all, the median on VoxPopuli is #n.shorter.drawn.short.at(0) instead of #n.shorter.drawn.every.at(0), and one draw in twenty gives less than #n.shorter.drawn.short.at(1) instead of #n.shorter.drawn.every.at(1). Five of seven are not enough. On Earnings-22 one draw in twenty then falls below 0.87. Nor can these places be skipped. If they keep the words of the key, the correlation is #n.shorter.vox.kept on VoxPopuli and #n.shorter.earnings.kept on Earnings-22.

#lead[Who is first] A rank correlation of 0.99 does not say who is first, so we looked#later. The best of the accurate recognizers by the seven flawed keys takes only places #n.shorter.first.at(0).at(0) to #n.shorter.first.at(0).at(1) by the careful texts, up to #n.shorter.behind.at(0) points behind the best (@short-table). By Rev's professional transcript it is place #n.shorter.earnings.first.at(0) of 47. The best one by the mended keys takes places #n.shorter.first.at(1).at(0) to #n.shorter.first.at(1).at(1), at most #n.shorter.behind.at(1) points behind. With seven recognizers drawn at random from all the median place is #n.shorter.luck.median.at(0) to #n.shorter.luck.median.at(1). The worst of 200 draws was place #n.shorter.luck.worst, #n.shorter.luck.behind points behind.

#lead[What it costs] The shorter list is not free#later. At #n.shorter.wrong.at(0) to #n.shorter.wrong.at(1) of the words and gaps that are changed unheard the careful text has something else, on Earnings-22 at #n.shorter.wrong_earnings, and on the second corpus at #hearat.europarl.unheard_wrong (@again). And the seven profit. By the mended keys their error rates fall #n.shorter.favor.at(0) to #n.shorter.favor.at(1) points more than those of accurate recognizers from other families on the first six keys, and #hearat.europarl.favor on Europarl-ASR. Even if all marked places are heard, they fall #n.shorter.usual.at(0) to #n.shorter.usual.at(1) and #hearat.europarl.usual points more. If one of the seven competes for the first place, let the listener hear all places or check a part completely (@fifth), and do not trust a lead of a few hundredths. A key that is right already keeps its order, but it does not stay right. When the seven read our four careful texts as if they were keys, #n.shorter.good.places.at(0) to #n.shorter.good.places.at(1) places in 100 words were changed unheard. The order stayed at #n.shorter.good.order or more, and the median error rate fell by #n.shorter.good.level.at(0) to #n.shorter.good.level.at(1) points.

== No key at all <no-key>

In the simulation the mended key hardly needs the old one#later. We took the transcript of one of the seven as the key, and the listener got the shorter list. With each of the seven as the start, the order reached #n.nokey.order.at(0) to #n.nokey.order.at(1) on VoxPopuli, both parts of LibriSpeech and Earnings-22, and #hearat.europarl.nokey.starts.at(0) to #hearat.europarl.nokey.starts.at(1) on Europarl-ASR. From the start that is closest to the other six there were #n.nokey.hear.at(0) to #n.nokey.hear.at(1) places in 100 words to hear, no more than with the flawed keys. An old key still protects against weak recognizers. With seven drawn from all, one draw in twenty gives less than #n.nokey.low.at(0) on Earnings-22, and less than #n.nokey.low.at(1) with Rev's transcript as the start. We have not tested whether a person can reach these results.

#lead[The start favors itself] A key that begins with the transcript of a recognizer favors this recognizer#later. Its error rate falls up to #n.nokey.favor points more than those of accurate outsiders, on Earnings-22 up to #n.nokey.favor_earnings. In #n.nokey.itself of the #n.nokey.starts cases it won, though its real place was #n.nokey.itself_place.at(0) to #n.nokey.itself_place.at(1). On Europarl-ASR the start chosen in advance won too, with a real place of #hearat.europarl.nokey.first. A careless listener makes this worse. If a random fifth of the places that he should hear keep the words of the start, it gains #n.nokey.miss.fifth.gain.at(0) to #n.nokey.miss.fifth.gain.at(1) points more than the outsiders, depending on the set. If half of them do, it wins in #n.nokey.miss.half.wins.at(0) to #n.nokey.miss.half.wins.at(1) of the trials. And people are biased by a recognizer's text that they are shown @levit. Without the start and its family, the winner still takes place #n.nokey.miss.fifth.without.at(0) to #n.nokey.miss.fifth.without.at(1) at the median if a fifth is missed, and place #n.nokey.miss.half.without.at(0) to #n.nokey.miss.half.without.at(1) if half is missed. So this recognizer must not compete, unless a part of the recordings is checked completely (@fifth).

== Progress at the top <unseen>

#let un = n.unseen

#figure(
  table(
    columns: 10, align: (left, right, right, right, right, right, right, right, right, right),
    top, [], table.cell(colspan: 4, align: center)[Place of a perfect recognizer], [Better ver-], table.cell(colspan: 3, align: center)[Better versions that the vote sees], [Pairs of the], [], [flawed \ key], [vote \ of five], [the same, 80% \ conceded], [of], [sions that the \ flawed key \ sees], [of the \ ten best], [the same, 80% \ conceded], [of the \ others], [ten best that \ the vote \ orders right], mid,
    ..un.rows.map(r => (box(r.name), r.key, strong(str(r.vote)), r.vote2, r.of, r.flawed, strong(r.top), r.top2, r.others, r.pairs).map(x => if type(x) == int { str(x) } else { x })).flatten(), end,
  ), placement: auto,
  caption: [What yardsticks without a listener make of progress#later. A perfect recognizer writes the careful text word for word. Its place is one plus the number of accurate recognizers that the yardstick puts before it, in the vote each by its own five voters. In a better version of a recognizer each error is repaired with a chance of one half. A yardstick sees it if it charges it fewer errors than the old version. 80% conceded: the crowd is taken to be right wherever at least 80% of all recognizers have the same other wording than the careful text. Last column: pairs of the ten best real recognizers that the careful text decides.],
) <unseen-table>

The vote of five needs no listener at all, and it orders the field. Does it also notice progress at the top? We gave every accurate recognizer a better version of itself#later. We align its transcript with the careful text word by word. Every changed word, and every gap with added words, is repaired with a chance of one half, and everything else stays. The same five voters judge both versions. The ten best are those by the whole careful text, with ties. By the careful texts as they stand, the vote of five sees none of the better versions of the ten best recognizers on four of five sets (@unseen-table). It charges them more errors than the old versions. The distance to all others does no better. Of the better versions of the other recognizers the vote sees #un.others.at(0) to #un.others.at(1). The flawed keys do not do well either. By the LibriSpeech keys that seven crowd workers typed, only #un.punish.clean.fewer of #un.punish.clean.n and #un.punish.other.fewer of #un.punish.other.n better versions look better. The professional transcript of Earnings-22 and the official text of Europarl-ASR see most of them, but they show only #un.punish.earnings.key of #un.punish.earnings.careful and #un.punish.europarl.key of #un.punish.europarl.careful points.

The reason is simple. A repaired error usually brings a recognizer closer to the vote where the vote is right, and moves it away where the vote has made the same error. Of the changed places of the ten best the vote has the same error at #un.same.at(0) to #un.same.at(1) on these four sets, for the median recognizer. So by the vote a perfect recognizer would not be first. On VoxPopuli it would take place #un.rows.at(0).vote of #un.rows.at(0).of, and by the original key place #un.rows.at(0).key.

But who is wrong at these places? A careful text has errors too. For LibriSpeech it is the text of the book, and a reader can misread a word. So we made the test again and conceded to the crowd every place where at least 80% of all recognizers have the same other wording. On the four sets other than Europarl-ASR these are #un.conceded.places.at(0) to #un.conceded.places.at(1) places in 100 words. Then the vote sees #un.conceded.top.at(0) to #un.conceded.top.at(1) of the better versions of the ten best there, and a perfect recognizer takes place #un.conceded.place.at(0) to #un.conceded.place.at(1). On Europarl-ASR (#un.conceded.second.places places) the vote still sees #un.conceded.second.top, and a perfect recognizer takes place #un.conceded.second.place of #un.conceded.second.of. The two typed keys of LibriSpeech then see #un.punish.clean.conceded and #un.punish.other.conceded better versions. So on four sets the result at the top hangs on less than one place in 100 words, where nearly all recognizers contradict the careful text. Recognizers cannot tell who is right there.

An independent recount with another aligner and another vote found the same pattern#later. With other draws of the repairs the vote sometimes sees one of the ten on VoxPopuli. The ten best come from only #un.families.n.at(0) to #un.families.n.at(1) families. Of the better versions of the best recognizers of ten different families the vote sees #un.families.seen.at(0) of ten on VoxPopuli, #un.families.seen.at(1) and #un.families.seen.at(2) on LibriSpeech clean and other, #un.families.seen.at(3) on Europarl-ASR and #un.families.calls on Earnings-22.

Among the real recognizers of today the vote mostly takes the right side. The careful texts decide only #un.open.at(0) to #un.open.at(1) of the 45 pairs of the ten best, on three sets fewer than a third. Of the decided pairs the vote puts #un.near the same way round, by a clear difference or not, on the four sets other than Europarl-ASR. On Europarl-ASR it is #un.second, fewer than half. So a vote can order the field, but a record should not rest on it. The key that the shorter list has mended puts a perfect recognizer first on all five sets. But of the better versions of the ten best it sees #un.list.at(0) to #un.list.at(1), least on LibriSpeech clean. A published test on new recordings confirmed the blindness of the vote, and it showed that the shorter list alone can be nearly as blind (@two).

== A fifth checked completely <fifth>

#figure(
  table(
    columns: 8, align: (left, right, right, right, right, right, right, right),
    top, [], table.cell(colspan: 3, align: center)[Order], table.cell(colspan: 3, align: center)[Margin, points], [Same margin,], [Flawed key], [fifth \ alone], [vote \ of five], [shorter \ list], [fifth \ alone], [vote \ of five], [shorter \ list], [vote without \ the list], mid,
    ..n.fifth.rows.map(r => (r.name, r.order_part, r.order_vote, strong(r.order_list), r.margin_part, r.margin_vote, strong(r.margin_list), r.needed)).flatten(), end,
  ), placement: auto,
  caption: [A random fifth of the recordings is checked completely#later. The error rates come from this fifth alone, or from all recordings by the vote of five or by the key that the shorter list has mended, corrected by what the fifth shows. Only the last way uses the flawed key and needs more listening. Order: rank correlation with the order by the whole careful text, median of 1,000 draws. Margin: 95%, in points, median of the recognizers and the draws. Last column: the part of the recordings that gives the margin of the shorter list with the vote of five and without the list. Earnings-22 has 35 blocks of calls, so a fifth is seven.],
) <fifth-table>

The mended key has three faults. Its error rates are too low, it favors the seven, and a recognizer that wrote the start may win though others are better. The vote takes progress at the top for a step back. A random part of the recordings that a person checks completely repairs much of this#later. On this part we count the errors of a recognizer in two ways: $T$ by the careful text, and $Z$ by a cheaper measure that we have for all recordings. That is the mended key, or the vote of five, which needs neither a key nor a list. The difference corrects the cheap count, for each recognizer on its own. Let $w$ be the words of the careful text of a recording and $x$ the mean number of words that the recognizers write there. The estimated error rate is
$ r = (sum_"part" (T - Z + b x)) / (sum_"part" w) quad "with" quad b = (sum_"all" Z) / (sum_"all" x). $
The part is drawn at random. So on average the correction is right for every recognizer, whatever the recognizers have in common, and only the ratio adds a small error. For $n$ checked recordings of $N$ the margin is
$ 1.96 sqrt((1 - n/N) n/(n - 1) sum_"part" e^2) / (sum_"part" w) quad "with" quad e = T - Z + b x - r w, $
and for a pair the residuals $e$ of both are subtracted first. None of these parts is new. Survey statistics calls the first step a difference estimator, and prediction-powered inference uses the same correction for a mean @ppi. It has served to compare classifiers @autoeval, translation systems @saldias @gao-ppe and search systems @precise, and to count keywords in automatic transcripts @molloy. In speech recognition, Pylkkönen et al. used the confidence of a recognizer to choose which recordings to transcribe @pylkkonen. We correct the count of every recognizer against the vote or the mended key, and we test on keys with known errors what this does to an order.

We simulated this with a random fifth (@fifth-table). With the shorter list the median order reaches #n.fifth.order.list.at(0) to #n.fifth.order.list.at(1). Of the estimated error rates 90% lie within #n.fifth.off points of the right ones on the four larger sets, and within #n.fifth.off_earnings on Earnings-22. The seven had gained up to #n.fifth.favor points more than others, counted per word of the careful text. In the median draw this is #n.fifth.favor_after now. In #n.fifth.wrong of the #n.fifth.starts cases without a key the recognizer that wrote the start had won though another was better. In these cases it now wins in #n.fifth.wins.at(0) to #n.fifth.wins.at(1) of the draws. Then we published predictions about this and tested them once on 27.3 hours of other recordings with two careful transcripts. Those about the order, the rates, the margins and progress held (@two).

#figure(
  plot-margins((
    (name: [VoxPopuli], d: n.fifth.curve.vox, top: 1.4, ticks: (0, 0.5, 1.0)),
    (name: [Europarl-ASR], d: n.fifth.curve.europarl, top: 1.4, ticks: (0, 0.5, 1.0)),
    (name: [Earnings-22, three calls], d: n.fifth.curve.earnings, top: 2.3, ticks: (0, 1, 2)),
  )), placement: auto,
  caption: [How much a person checks and how wide the margin of an error rate is#later. With the shorter list the person also hears the marked places in the recordings that are not checked completely. Circles: a fifth of the recordings. Median of the accurate recognizers and of 300 draws. Words are no measure of working time.],
) <fig-margins>

#lead[Margins] The 95% margins hold the right error rate in #n.fifth.holds.at(0) to #n.fifth.holds.at(1) of the cases on the four larger sets, and in #n.fifth.holds_earnings on Earnings-22, where a fifth is only seven blocks. From one of the #n.fifth.starts starts they hold in only #n.fifth.ruined, because this recognizer wrote nothing for one long recording. A pair is decided if the margin of its difference leaves out zero. On VoxPopuli this is so for #n.fifth.pairs of the pairs, and #n.fifth.pairs_wrong of these decisions go against the careful text (medians of the draws). But most pairs are easy. Of the pairs of the ten best recognizers the shorter list with a fifth decides #n.fifth.ten.at(0) to #n.fifth.ten.at(1), and up to #n.fifth.ten_wrong of these decisions are wrong. The first by the estimate is the best one in #n.fifth.found.at(0) to #n.fifth.found.at(1) of the draws, and in 95% of them it is at most #n.fifth.behind points behind. The margins are about which recordings were checked. They do not cover other recordings, other speakers or mistakes in the careful text.

#lead[What the list is worth] With the vote a person listens no more than for the fifth alone. With the shorter list he also hears the marked places in the other recordings, #n.fifth.words.at(0) to #n.fifth.words.at(1) of the words (@fig-margins). How large must the part be to give the same margin without the list? With the vote of five it is #n.fifth.needed.vote.at(0) to #n.fifth.needed.vote.at(1) of the recordings, and #n.fifth.needed.part.at(0) to #n.fifth.needed.part.at(1) if only the part counts. So the vote does a large part of the work alone. While the checked part is small beside the whole, it is worth #n.fifth.times.at(0) to #n.fifth.times.at(1) times as many checked recordings. Weak recognizers gain more. For those that are not among the accurate ones the margin with the vote is #n.fifth.others.narrower.at(0) to #n.fifth.others.narrower.at(1) narrower than by the fifth alone. The vote does not need a crowd. If five of the seven named recognizers elect the text, the median margins on the four larger sets change by at most #n.fifth.seven.apart points. If five outlying recognizers do, the margins are #n.fifth.weak.wider.at(0) to #n.fifth.weak.wider.at(1) times as wide as from the fifth alone, and they hold in #n.fifth.weak.holds of the cases or more. The number of checked recordings counts more than their share. With #n.fifth.some.recordings.at(0) to #n.fifth.some.recordings.at(1) recordings of VoxPopuli and LibriSpeech and the vote the margins are #n.fifth.some.vote.at(0) to #n.fifth.some.vote.at(1) points, and #n.fifth.some.part.at(0) to #n.fifth.some.part.at(1) without it. We compare words and not working time, which we did not measure.

#lead[Progress at the top] The fifth sees what the vote does not. With the vote and a fifth the better versions of @unseen are decided right in #un.fifth.at(0) to #un.fifth.at(1) of the cases for the ten best recognizers, and wrong in none#later. But the listener does this work, not the vote. If only a tenth of the errors is repaired, the fifth alone decides #un.small.alone.at(0) to #un.small.alone.at(1) of the cases right, and with the vote it is #un.small.vote.at(0) to #un.small.vote.at(1). And of the pairs among the ten best real recognizers the fifth alone decides #un.ten.alone.at(0) to #un.ten.alone.at(1), with the vote #un.ten.vote.at(0) to #un.ten.vote.at(1). (These are medians of 200 and 300 draws of the fifth.) So for the best recognizers, or for two versions of one, look at the checked recordings alone as well. The vote can add more noise than it removes. One can also give the vote a weight that is fitted for each pair @ppiplus: the slope of a straight line between $T - r_0 w$ and $Z - b x$ on the checked part, where $r_0$ is the rate of the part alone. That decides #un.ten.tuned.at(0) to #un.ten.tuned.at(1) of these pairs. For single error rates such a weight narrows the margins by #un.ten.narrower at most, and they hold less often, on Earnings-22 #un.ten.held.at(1) instead of #un.ten.held.at(0) of the time.

#lead[Recordings that nobody transcribes] A benchmark can also grow in this way, and prediction-powered inference was made for such cases @ppi. Add recordings from the same source, and let the vote count on them too. The recordings that have careful texts are the checked part. We drew careful recordings, as many as a fifth of each set, and four times as many without a text, both with replacement#later. For new recordings of the source the margin needs a second term, for the draw of the recordings themselves. With $u = T - r w$ it is
$ 1.96 sqrt(n/(n - 1) lr(( (1 - n/N) sum_"part" e^2 + n/N sum_"part" u^2 ))) / (sum_"part" w). $
In 2,000 draws the margins are as narrow as with #n.fifth.new.worth.at(0) to #n.fifth.new.worth.at(1) times as many careful recordings, and they hold the right rate in #n.fifth.new.holds.at(0) to #n.fifth.new.holds.at(1) of the cases. But they take every recording as independent. If whole speakers are drawn, they are too narrow. On the two LibriSpeech tests and Europarl-ASR, with 33 to 40 speakers, they hold in only #n.fifth.new.speakers.at(0) to #n.fifth.new.speakers.at(1), and in #n.fifth.new.speakers_without.at(0) to #n.fifth.new.speakers_without.at(1) without the added recordings.

#lead[What can go wrong] The correction is only as good as the complete check. We gave the fifth of the LibriSpeech tests the texts of the hired crowd workers instead of the book. With the vote of five the order fell to #n.fifth.typed.order.at(0) to #n.fifth.typed.order.at(1). With the old record of the parliament on the fifth of VoxPopuli it was #n.fifth.typed.vox. The margins held the right rate in at most #n.fifth.typed.holds of the cases on any set, because they know nothing of such errors. If a careful person finds each difference that is left on Europarl-ASR with a chance of 80%, the rates stay #n.fifth.careless.at("80").off points too low at the median, and a quarter of the seven's advantage remains. And a small part adds more noise than it removes. With a twentieth of the recordings the order by the shorter list gets worse on #n.fifth.worse of the #n.fifth.of sets. On Earnings-22 even a fifth does not improve it. An independent recount with other programs gave the same values. With few recordings the margins are too narrow as well. Of the margins of pairs, #n.fifth.small.at("20").at(0) to #n.fifth.small.at("20").at(1) hold the right difference with 20 short recordings, and #n.fifth.small.at("70").at(0) to #n.fifth.small.at("70").at(1) with 70#later. Fifty short recordings are a rough lower limit and no guarantee: #n.fifth.small.at("50").at(0) to #n.fifth.small.at("50").at(1) of the margins of pairs hold then, and up to #n.fifth.small.top_wrong of the decided pairs of the ten best stand the wrong way round. If a comparison stays uncertain, check more.

== What the simulations leave out <simulation>

We tested the choice of the places, and not a person. The recognizers chose the places without seeing the answers. But the answers came from the same careful text that then judged the order. A person makes mistakes. If every fifth marked word or gap, drawn at random, stays as it was, the correlation falls to #hearat.vox.strict.misses#later. Mistakes with a habit can do more harm. For LibriSpeech (@matter) we took the words of crowd workers instead, from the transcripts that they had typed. On the harder part a key by three of them agrees with the order by the book at #hearat.other.workers.key. With the words of three others at the marked places it only reaches #hearat.other.workers.three, with the words of the book #hearat.other.workers.book.

#lead[A machine as the listener] The crowd's own words are no safe substitute for a listener. Taken wherever 30% of the recognizers agree against the key, they give #hearat.vox.crowd on VoxPopuli, but only #hearat.earnings.crowd on Earnings-22#later. And they move every key toward the crowd, a good one too. A repair where half of the crowd agrees lowers the median error rate by the corrected VoxPopuli key by #chk.flatter.vox points. The five ears of @ears can say which of two wordings fits the sound better. We let them choose between the wording of the key and that of a crowd without their own relatives#planned. To count as a substitute they had to reach 0.95 on all six keys, and on three they did not. On Earnings-22 this crowd alone gives #n.machine.earnings.crowd, and the choice of the ears #n.machine.earnings.ears. A coin that takes the crowd's wording as often gives #n.machine.coin#later, the better of the two wordings #n.machine.earnings.best. They mostly repeat the crowd. Where the key had the better wording, they kept it at only #n.machine.kept.at(0) to #n.machine.kept.at(1) of the places.

Nor did one of two audio language models reach 0.95 on both keys that we tried#planned. At #n.machine.judges.questions places of VoxPopuli and Earnings-22 they heard the recording and chose between the two wordings, once in each order, and we added the two scores. Voxtral Mini 3B reaches #n.machine.judges.voxtral.vox and #n.machine.judges.voxtral.earnings, Gemma 4 E4B #n.machine.judges.gemma.vox and #n.machine.judges.gemma.earnings\; the crowd's words alone give #n.machine.judges.crowd.vox and #n.machine.judges.crowd.earnings. When the two wordings changed places, Voxtral preferred the other one in #n.machine.judges.voxtral.flips of the cases and Gemma in #n.machine.judges.gemma.flips. That such models depend on the order of the options is known @lin @park.

#lead[Earlier work] Sperber et al. let a person correct those segments of a recognizer's transcript that save the most errors in the given time @sperber. Levit et al. asked for more human judgments where recognizers disagreed, and showed the wordings in random order @levit. Karbalaie et al. propose to send the reviewers of medical transcripts to the passages where several recognizers agree least @karbalaie. Research on search engines has long used the results of the systems to choose what people should judge @minimal, and Bernhardt et al. let people check those image labels first that are probably wrong and easy to correct @bernhardt. New here is the question how little of a key must be corrected to get the order of the recognizers right.

// ---------------------------------------------------------------- 8

= Which errors matter <matter>

== Random errors and human errors

#figure(
  table(
    columns: 7, align: (left, right, right, right, right, right, right),
    top, table.cell(colspan: 3)[], table.cell(colspan: 4, align: center)[Agreement with the order by a careful text], [Flawed key], [Recog- \ nizers], [Word \ errors], [this key (95%)], [random \ errors], [no key: \ the crowd], [no key: vote \ of five], mid,
    ..n.flawed.map(r => (r.name, str(r.runs), r.wrong, strong(r.key), r.random, r.crowd, r.five)).flatten(), end,
  ),
  caption: [Flawed keys of recordings that also have a careful text, and how well they order the accurate recognizers#later. The careful text is the human correction for VoxPopuli (all 628 recordings), the text of the book for LibriSpeech and the verbatim text for Europarl-ASR. The word errors are those of the key against it. Random errors: as many changes of the same kinds and lengths, but with random words at random places\; the lowest of 20 draws. Agreement is the rank correlation. Published predictions concerned the orders by the four keys of the crowd workers, where they failed, and on Europarl-ASR the orders by the official text, the crowd and the vote of five, where they held.],
) <flawed-table>

A key can have many errors and still rank well. We scattered changes at random over the careful text, as many and of the same kinds as each flawed key has (@flawed-table)#later. The order hardly moves, even with one change for every four words. Such changes cost all recognizers nearly the same. Sedukhin and Kostin expected this of random errors, and showed that a model can seem to improve by learning how a corpus is transcribed @sedukhin. Real errors are different.

#lead[Hired typists] CrowdSpeech holds transcripts of the LibriSpeech test recordings that were typed by screened crowd workers, seven for each recording @crowdspeech. We made two keys from them, the majority text of all seven and the text of one worker for each recording. We expected their errors to be nearly random and published a prediction: a correlation of at least 0.85 with the order by the book for the majority text, and 0.75 for the single workers @protocol2. Both failed, on both parts. The majority text of the clean part has fewer wrong words than the record of the parliament, and yet it gives only #less.clean.seven.point. Of the significant differences by this key the book reverses #less.clean.seven.opposite, on the harder part #less.other.seven.opposite. In machine translation, too, unchecked references by crowd workers compared close systems less reliably than professional ones, and choosing the best of several closed most of the gap @zaidan.

People do not err at random. They drop small words, take "in" for "and" and misspell names, and so do recognizers. Stolcke and Droppo found the same likeness between professional transcribers and a recognizer @stolcke. Of the words of the clean part that every accurate recognizer gets right, a worker misses #less.clean.miss.at(0). Of those that at least half of the recognizers miss, a worker misses #less.clean.miss.at(1)#later. And recognizers with more errors by the book also write the workers' version more often (rank correlation #less.clean.shares on the clean part and #less.other.shares on the other). So such a key is kinder to weak recognizers than to strong ones. More workers help little. On the clean part one worker for each recording, drawn five times, gives #less.clean.more.at("1").wrong word errors and a correlation of #less.clean.more.at("1").order on average, and the majority of seven #less.clean.more.at("7").wrong and #less.clean.more.at("7").order#later. The crowd of recognizers, without any key, follows the book more closely than seven hired people do, and the vote of five more closely still. For the crowd this also holds if the book takes the workers' words at disputed places, and if only those recognizers judge that do not name LibriSpeech as a training source (@second)#later.

#figure(
  table(
    columns: 5, align: (left, right, right, right, right),
    top, table.cell(colspan: 2)[], table.cell(colspan: 3, align: center)[Agreement with the order by a careful text], [Flawed key], [Word \ errors], [this key], [random words at \ the same places], [the same changes \ at other places], mid,
    ..n.why.rows.map(r => (r.name, r.wrong, r.as_is, strong(r.words), r.places)).flatten(), ..n.why.second.map(r => (mid, r.name, r.wrong, r.as_is, strong(r.words), r.places)).flatten(), end,
  ),
  caption: [What harms an order#later. Rank correlation of the accurate recognizers' order with their order by the careful text, for three keys: the flawed key\; the careful text with random words wherever the flawed key has other words or leaves out a word (median of 20 draws)\; the careful text with the changes of the flawed key, their own words included, moved to random other places (lowest of 20 draws). The row of Europarl-ASR belongs to a published prediction (@again).],
) <why-table>

#lead[The same error twice] Why do human errors do more harm? A recognizer gets the largest discount if it makes the same error as the key at the same place. It gets a smaller one if it makes another error there. We took the first away in two ways (@why-table)#later. With the changes of each key moved to random other places the order is right again, at #n.why.places or more. With random words at the same places, also where the key had left out a word, it returns to #n.why.typed.at(0) to #n.why.typed.at(1) on LibriSpeech and to #n.why.vox on the record of the parliament. This closes #n.why.back.at(0) to #n.why.back.at(1) of the gap to 1 on these five keys. On Earnings-22 it closes only #n.why.back_calls. So shared errors seem to do much of the harm on most of the keys. The two changes do not split the loss into separate causes, because a moved error also leaves the difficult words, and an omission becomes a wrong word. If the left-out words stay left out, only #n.why.kept_vox of the gap is closed on the record of the parliament. There the shared omissions weigh most.

== One switch <switch>

#figure(
  table(
    columns: 5, align: (left, right, right, right, right),
    top, [], table.cell(colspan: 2, align: center)[By the original key], table.cell(colspan: 2, align: center)[By the correction], [Recognizer], [Verbatim mode], [Edited mode], [Verbatim mode], [Edited mode], mid,
    ..(sw.ribbon, sw.psy, sw.fluid).map(r => (
      ("ribbon-1": [Ribbon 1], "TranscribePsy2-0.6B": [TranscribePsy2 0.6B], "fluid-speech-pro": [Fluid Speech Pro]).at(r.name),
      ..(r.original, r.corrected).map(k => range(2).map(i => [#k.modes.at(i)% (place #k.places.at(i))])).flatten(),
    )).flatten(), end,
  ),
  caption: [Three recognizers, each in two modes, on the 628 recordings of VoxPopuli with two keys. Word errors and place among the 99 accurate recognizers. We ran these models ourselves.],
) <switch-table>

Some recognizers have a switch between verbatim text and text that is edited for readers. The edited mode leaves out repeated words and fillers. The rules of the leaderboard allow entrants to turn it on for a set whose key is edited @boardrules, and several do so for SPGISpeech. Others have shown that error rates, and places too, depend on which of the two styles the key has @mcnamara @toyin. We ran three recognizers in both modes on VoxPopuli (@switch-table). As we had predicted, without giving a size @protocol2, the edited mode lowers the errors of all three by the original key and raises them by the correction. Only for Ribbon 1 do the intervals leave out zero, with #sw.ribbon.original.change and #sw.ribbon.corrected.change points. Its two texts differ in #sw.ribbon.differ words per 100. That moves it from place #sw.ribbon.original.places.at(0) to #sw.ribbon.original.places.at(1) by the original key and from place #sw.ribbon.corrected.places.at(0) to #sw.ribbon.corrected.places.at(1) by the correction. No key says which of the two is the better recognizer. They are two modes of one product. The switch turns on learned weights, so more than the style may change. All three descend from one model, so this is one example and no survey. On two other corpora all three behave in the same way (@again and @two).

== Two careful transcripts <two>

#let two = n.two
#let psy = two.switch.at("qvac-TranscribePsy2-0.6B")

#figure(
  plot-two(two.points, two.switch), placement: auto,
  caption: [Two careful transcripts of the same #two.recordings recordings, and one switch. Each gray circle is one of the #two.accurate accurate recognizers\; one with more than 16% errors lies outside. The arrows lead from the verbatim mode of a recognizer to its edited mode. Places are those among the accurate recognizers, each in one mode at a time.],
) <fig-two>

Even two careful transcripts of the same speech give different orders. Rev has published #two.recordings recordings, 27.3 hours of podcasts and earnings calls, with two transcripts each, both made by its own transcribers @mcnamara. One is verbatim. The other is lightly edited for readers. Both are legitimate. We ran #two.runs recognizers with at most four billion parameters. Three predictions were published before any of them had read these recordings, and ten more before we compared a transcript with one of Rev's @protocol2 (@fourth-table). If the edited transcript is the key, the verbatim one has #two.own word errors, and #two.beat of the recognizers have fewer.

The orders of the #two.accurate accurate recognizers by the two transcripts agree at only #two.order (@fig-two). On the 16 podcasts alone it is #two.parts.rev16, on the ten calls #two.parts.e22. Without any one of the recordings it is #two.again.left.at(0) to #two.again.left.at(1)#later. The calls belong to Earnings-22, which #n.two.again.unnamed.n of the #two.accurate name as training data. Without these the orders agree at #two.again.unnamed.all, on the calls at #two.again.unnamed.calls#later. The rules for words matter too. Ours are those of the leaderboard, which drop hesitations and write numbers in one way. With the hesitations kept the orders agree at #two.again.fillers, and with the numbers left as written at #two.again.numbers#later. Of the #two.both pairs that both transcripts decide, #two.opposite are decided in opposite directions. And one switch is enough to turn the order around. With its edited mode TranscribePsy2 0.6B goes from place #psy.nonverbatim.places.at(0) to place #psy.nonverbatim.places.at(1) by the edited transcript, and from place #psy.verbatim.places.at(0) to #psy.verbatim.places.at(1) by the verbatim one. All three recognizers with such a switch move in these directions, as we had predicted. Of all #two.runs the best one by the verbatim transcript is TheWhisper large v3 turbo. By the edited one it is Whisper large v3 turbo, from which the other was made. (It is not among the #two.accurate, because it has more than 5% errors on VoxPopuli.) So a key can be made with care and still be only one of two possible yardsticks. No listener can settle that. The owner of a benchmark has to say which text he wants.

#let c = two.checked

#lead[A fifth on new recordings] We also used these recordings as if they had no key. This is the published test of @fifth. The start is the transcript of the one of the seven that is closest to the other six, and a random fifth of the #c.blocks blocks of about a minute is checked completely. With the shorter list alone 90% of the error rates come out #c.verbatim.off_alone.at(1).trim("−") to #c.verbatim.off_alone.at(0).trim("−") points too low by the verbatim transcript and #c.edited.off_alone.at(1).trim("−") to #c.edited.off_alone.at(0).trim("−") by the edited one, because nobody marks what nearly all seven do in the same way. With the fifth the median order agrees with that by the whole transcript at #c.verbatim.own (verbatim) and #c.edited.own (edited). Of the error rates 90% lie between #c.verbatim.off.at(0) and #c.verbatim.off.at(1) points from the right ones by the verbatim transcript, and between #c.edited.off.at(0) and #c.edited.off.at(1) by the edited one. The margins hold in #c.verbatim.holds.list of the cases for both. The three predictions about this (R5 to R7) held.

#lead[Whose side the others take] Two predictions failed (R4 and R8). We had expected that the other recognizers side with the edited transcript. It is the other way round. The vote of five agrees with the order by the verbatim transcript at #c.verbatim.vote_alone and with the order by the edited one at only #c.edited.vote_alone, and the shorter list alone reaches #c.verbatim.alone and #c.edited.alone. Of the #two.accurate accurate recognizers #two.lower have a lower error rate by the verbatim transcript, or #two.again.lower if hesitations count#later. So the alarm of @alarm can ring for a careful transcript too. It tells that a key and the recognizers want different things, and not which of them is wrong.

#let v = two.progress.verbatim
#let e = two.progress.edited

#lead[Progress at the top] The vote was blind here too. By the verbatim transcript it sees #v.vote of the better versions of the ten best recognizers (@unseen)\; we had predicted at most two. By the edited one it also sees #e.vote. A perfect recognizer would take place #v.place.vote of #v.of and place #e.place.vote of #e.of. Even if the crowd is right wherever 80% of all recognizers agree, the vote sees only #v.conceded.vote and #e.conceded.vote. Of the pairs of the ten best that the verbatim transcript decides, the vote puts #v.pairs the same way round, and #e.pairs for the edited one. With the vote and a fifth checked completely, these better versions are decided right in #v.fifth.at(0) of the cases, by both transcripts. A third prediction failed (R12). We had expected that the shorter list alone sees at least 80% of them with the edited transcript, but it sees #e.list, and #v.list with the verbatim one. The listener hears only the disputed places, and what nearly all seven do in the same way stays in the key. So the shorter list alone could not confirm a record here either. The fifth detected these simulated gains. That does not yet tell who is best among real rivals.

== Shared penalties and private discounts

A penalty that all recognizers share leaves their order alone. A discount that only some receive can change it. Where the key is wrong, a recognizer that writes the right words is charged an error. One that writes the key's error pays nothing, and one that makes a different error there pays once and not twice. We call the sum of these reductions the _credit_ of a recognizer. A key orders well if the credit varies little compared with the true errors. On the original VoxPopuli key, for the 61 best recognizers of the first half, it varies #cred.L times as much. More recordings need not help. They shrink the noise of sampling, but an average difference in credit stays. @rule gives the formula, which Benjelloun derived for classifiers @benjelloun, and its limits.

== Three kinds of keys

#lead[Errors that cost everybody the same] For GigaSpeech we use the key repaired by the crowd as a stand-in for a correct one. For the 61 recognizers closest to the crowd, the change of the score varies #lev.gigaspeech.second.L times as much as the repaired scores do#later, and the order survives. The level does not. Hojo ASR V1, the best recognizer by this key, has #chk.hojo.original% errors by it and #chk.hojo.repaired% by the repaired key#later. Part of such a drop comes from the repair itself.

#lead[Errors that some share] On the original VoxPopuli key some recognizers match disputed wordings far more often than others. At #chk.cohere.of places of the second half at least 80% of the models outside its family contradict the key. Cohere Transcribe 03-2026 has the key's words at #chk.cohere.share of them and the median model at #chk.cohere.median#later. On GigaSpeech Hojo ASR V1 has them at #wri.hojo.share and the median model at #wri.hojo.median. It has the lowest error rate of all single models there and takes place #wri.hojo.by_crowd by crowd distance. Such a rate says that a recognizer matches the key where its peers do not. It does not say why. Ordinary training data of the same kind, a shared style and real hearing of an unclear word are all enough. Over six keys the rate goes with the places that a recognizer gains under the key, #wri.rank_gain at the median.

#lead[An editing style] The key of SPGISpeech leaves out fillers and stutters, as its style guide asks @spgi2. The crowd does not contradict this with one voice, because recognizers are divided. But those that write the additional words pay for them. If added words are left out of the count, the agreement with the private scores rises from #lev.spgispeech.second.key to #lev.spgispeech.second.no_added#later (@more).

// ---------------------------------------------------------------- 9

= What to do with it <use>

#lead[If you own a benchmark] Publish the transcripts of all entries. Show the crowd distance beside the error rate, and look at the places where a recognizer stands much higher by one than by the other. Do not let hired typists make a key without a check. If you have a key already, compare the order by it with the order by a vote of five recognizers (@alarm). If they disagree, run seven recognizers of different families, mark where at least two of them agree against the key (@listen), and have a careful person listen there. Let him also check a random fifth of the recordings completely, and correct every error rate by what this fifth shows (@fifth). If there is no time for all marked places, take the words of the recognizers where at least six agree (@shorter), but not if the key is good already, and not without the complete check of a random part. Alone, this way missed nine of ten improvements at the top when the target was an edited transcript (@two). Do not take the words of a smaller majority without a listener. Before you announce a record, compare the best recognizers on the checked recordings alone too, and have a second person listen where nearly all recognizers contradict the careful text (@unseen). This checks the text and not the lead: a margin between two recognizers does not certify a winner that was picked from many. Say in the name of the set whether its key is edited. Keep private recordings.

Compare recognizers only under common rules for numbers and spelling, above all without a key. Otherwise a recognizer pays for its way of writing numbers. On Europarl-ASR the vote of five then agrees with the verbatim order at #n.rules.euro.five.numbers instead of #n.rules.rows.at(0).euro.at(1) (@checks).

#lead[If you build recognizers] An improvement that shows in the error rate and not in the distance to other good recognizers may be a habit of the key. Look at what has changed before you call it progress. Near the top real progress can look the same, because the others still make these errors (@unseen). Then compare both versions on recordings with careful texts.

#lead[If you have recordings and no transcripts] Run a few recognizers and take the one closest to the others, as Raj et al. proposed for pairs @raj. For each of five sets we drew five of the 60 recognizers that are best on the other four sets, 20,000 times, and averaged over draws and sets#later. The one closest to the other four made #cho.second.at("5").closest points more errors than the best of the five. The one with the best results on the other public sets made #cho.second.at("5").public more, and a random one #cho.second.at("5").random. If you need the error rates too, have a random part of the recordings transcribed completely (@fifth). With six or more recognizers a vote of five can count for the rest.

#lead[The tools] `answer_key.py` @tool ranks recognizers without a key, by crowd distance or by a small panel, compares the order by a key with that by the panel (with all recognizers #n.alarm.tool.flawed.at(0) to #n.alarm.tool.flawed.at(1) for the first six flawed keys and #n.alarm.tool.careful.at(0) to #n.alarm.tool.careful.at(1) for their careful texts#later), gives error rates with margins for these or for new recordings if a random part has careful texts, gives a key its place, lists the places for a listener, estimates the credit and writes a key that is repaired with the words of the crowd, not of a listener. It needs only the transcripts. It is simpler than our programs: the vote is a plain majority, and only the judged recognizer has no vote on itself, not its whole family. For those who have only recordings and a key, `panel_transcribe.py` runs seven recognizers with open licences, #hearat.panel.size billion parameters together. A rule chose them on six other sets without any key#later, and we named them before we scored Europarl-ASR. Each is the member of its family, of those with at most 2.5 billion parameters, that is closest to all others there: Musci-ASR (from Qwen3-ASR 1.7B), TheWhisper large v3 turbo, Granite Speech 5.0 2B, MOSS-Transcribe-Diarize, GLM-ASR-Nano, Parakeet TDT 0.6B v3 and Canary 1B v2. What they reach with the simulated listener stands in @short-table.

#lead[A page for the listener] `listen_sheet.py` makes a page that plays the places of the shorter list. It offers the wordings of the key and of the recognizers in random order, does not say whose they are, and takes other words too. A random fifth of the recordings is checked completely. From the answers the program writes the mended key, and it gives the corrected error rates with their margins. We tried it on VoxPopuli with the seven recognizers above and the words of the correction as answers#later. For the 628 recordings, two hours of speech, it left about #n.sheet.hear places to hear and #n.sheet.whole recordings to check completely, together #n.sheet.words of the words. The right wording was on offer in at least #n.sheet.offered of the places. In five draws of the fifth the order by the corrected error rates agreed with that by the whole correction at #n.fifth.tool.score.order.at(0) to #n.fifth.tool.score.order.at(1). With the vote of five and all 122 recognizers as voters the order of the 99 accurate ones reached, in ten draws, #n.fifth.tool.estimate.order.at(0) to #n.fifth.tool.estimate.order.at(1). We also ran the way without a key from the sound on. On a Mac Studio `panel_transcribe.py` took #n.fifth.try.minutes minutes for the two hours. Twenty times we drew ten accurate recognizers to compare, and a fifth of the recordings had the words of the correction. The estimated error rates were #n.fifth.try.off points off at the median, the margins (#n.fifth.try.margin points) held in #n.fifth.try.holds of 200 cases, and the order of the ten was right at #n.fifth.try.order. No person has used the page yet, so we do not know how often he finds the right wording and how long he needs.

// ---------------------------------------------------------------- 10

= Limits

- The yardstick on VoxPopuli and Earnings-22 is one correction by one company, on Europarl-ASR one verbatim text by its authors. The private scores cover 42 models. They support the crowd distance as a yardstick, but they cannot verify the correction or the years of @progress.
- The second half was read for the predictions first and for the marked studies later. Those are measurements on known recordings and no new tests. The cut after December 2023 was chosen because the record lies there.
- For GigaSpeech, AMI, LibriSpeech and SPGISpeech no human has checked the contradicted places for us. A blind listening test is prepared.
- The crowd shares training data and errors. Agreement can miss an error that most recognizers make, and it can charge a recognizer that is right alone. The better versions of @unseen are repaired at random places. A real improvement may begin with errors that the others do not make, and then a vote sees it.
- Agreement is not a general recipe. On the question benchmark MMLU, with the human corrections of MMLU-Redux @redux, 79 language models agree on the same wrong option so often that only #chk.mmlu.precision of the contradicted answers are errors of the key#planned. Agreement of a few strong models is a better sign: where twelve of them all contradict the key, at least 63 of 69 keys are wrong @yue. The official key orders the 79 models better (#chk.mmlu.key) than their mean agreement does (#chk.mmlu.crowd).
- The public transcripts were made by the entrants' or the leaderboard's programs. We ran models ourselves for the ears, the audio language models, the switch and the two other corpora, and checked our runs against public transcripts on 60 recordings of VoxPopuli. Cohere Transcribe 2.0 itself has no public transcripts\; two versions by Milk Labs stand for it.

= Conclusion

An answer key is part of the instrument. One flawed key hid three years of progress, and on a second corpus another one showed only a third of it. A test of significance does not notice. And even two careful transcripts, one verbatim and one edited, gave two orders. Other recognizers can raise the alarm. They show places of a key that deserve a listener, and they give a second order without a key. Where the two orders disagree, somebody has to listen. The disagreement does not say which one is right. On the two parliamentary sets a vote of five recognizers gave nearly the same order as the careful texts. On new recordings it was close to a verbatim transcript and less close to an edited one. But at the top it took progress for a step back, on new recordings too, so it cannot confirm a record. How often a key is wrong says little. What seems to matter is whether some recognizers share its errors. And in a simulation it was enough to correct a key around the places to which seven recognizers point, on VoxPopuli about one word in twelve. A random part that was checked completely corrected most of what this misses, detected the simulated improvements and gave margins for the error rates, on new recordings too. Whether a person can do this as well is the next question.

#lead[Material] Protocol, evidence and the numbers of every recognizer are in the repository @record. We cannot publish texts of GigaSpeech and SPGISpeech\; for these sets we give counts only.

#lead[Use of language models] A person set the goals of this study. Language models chose most of its questions and limits, wrote the programs, drafted this text and reviewed it, and counted main results again with separately written programs. The authors answer for what is claimed. _To be confirmed by the authors._

#bibliography("refs.bib", title: "References", style: "ieee")

// ---------------------------------------------------------------- appendix

#counter(heading).update(0)
#set heading(numbering: "A.1", supplement: [Appendix])

= All predictions <gates>

These are the predictions about answer keys. The protocol also has tests of our own recognizer, which do not belong here. The rules were published before the frozen comparisons ran on the second half @protocol. Two stops for technical reasons came before any result and are recorded there. The predictions are related to each other and are no independent trials.

#figure(
  table(
    columns: (auto, 1fr, auto, auto), align: (left, left, left, left),
    top, [], [Prediction], [Result], [], mid,
    [A1], [VoxPopuli, 99 models below 5% on the first half: rank correlation with the corrected key, crowd minus official key, at least 0.50, interval above 0], [#vox.gain], yes,
    [A2], [Earnings-22, 47 better models: crowd minus Rev's key above 0 on the three new calls, and interval above 0 on all six (blocks of a call)], [#ear.new\; #ear.gain], yes,
    [A3a], [Rank correlation with private scores, 42 models: crowd minus key, mean of five sets, at least 0.04, interval above 0], [#priv.mean_gain], yes,
    [A3b], [The crowd is ahead on at least four of these five sets], [4], yes,
    [B1], [Places that 80% contradict, per 100 words: GigaSpeech at least 2.0 and four times LibriSpeech clean, interval of the difference above 0], [#con.contradicted.at(6).strong.at(1) and #con.contradicted.at(0).strong.at(1)], yes,
    [B2], [Existing words of the VoxPopuli key contradicted by half of the crowd: at least 85% wrong, at least 75% of the wrong words found], [#aud.precision\; #aud.recall], yes,
    [B3], [By crowd distance the original key stands at least 25 places behind the corrected one, interval above 0], [#con.rows.at(7).places.at(1) and #con.rows.at(2).places.at(1)], yes,
    [B4], [At least 30 models beat the human correction under the original key], [#aud.beat], yes,
    [C1], [61 better models on VoxPopuli: $L > 1$, official order against the correction below 0.30, random damage of 6% keeps it above 0.95], [#cred.L\; #cred.observed\; #cred.random], yes,
    [C2], [Writing the key's words where other families contradict it, against places gained under the key: median of six keys at least 0.40, interval above 0], [#wri.rank_gain], yes,
    [C3], [The same habit from set to set: median of 15 pairs above 0, with its interval], [#wri.between_sets], yes,
    [C4], [The rule, with inputs from the first half, predicts the correlation of C1 within 0.25], [#cred.predicted against #cred.observed], yes,
    [D1], [Mean of five sets: vote of three, 5.0 billion, below the best single model of the first half and below its own best member, intervals below 0], [#vot.third.D1_single\; #vot.third.D1], yes,
    [D2], [Vote of three, 1.9 billion, permissive licences, below its strongest member, interval below 0], [#vot.third.D2], yes,
    [D3], [Vote of five, 2.9 billion, permissive licences, below the best single model, interval below 0], [#vot.third.D3], no,
    [D4], [Vote of D1 against the ensemble with 20.4 billion: whole interval within 0.15 points], [#vot.third.D4], yes,
    [D5], [Vote chosen with the original key: ahead of that key's best model under it, behind the corrected key's best model under the corrected key], [#vot.wrong_key.original\; #vot.wrong_key.corrected], no,
    [E1], [As a third voter Moonshine streaming small (140 million) gains more than Qwen3-ASR 1.7B, interval above 0], [#vot.third.E1], no,
    [E2], [It gains at least 0.05 points over the first model alone, interval above 0], [#vot.third.E2], yes,
    [F1], [The vote of all models on corrected VoxPopuli is worth 1.7 to 2.8 independent voters], [#vot.voters], yes,
    [F2], [Errors correlate more within a family than between families, on GigaSpeech and SPGISpeech], [+0.13\; +0.15], yes, end,
  ),
  caption: [The #n.gate_count predictions. Differences in correlations or percentage points, 95% intervals in brackets.],
) <gate-table>

= How far votes go <votes>

#figure(
  plot-votes(vot, (k7: arb.few.k7.point, plus1: arb.few.plus1.point)), placement: auto,
  caption: [Mean word error rate on AMI, corrected Earnings-22, GigaSpeech, SPGISpeech and corrected VoxPopuli, second half, against the total number of parameters. Gray: the single models in this range, of 94. Blue: equal votes of three, five or seven of them, frozen on the first half. Orange: published ensembles. Green: the arbiter of @learning, which has learned from half of the keys#planned.],
) <fig-votes>

An equal vote takes the transcript of one recognizer and changes a place if more of the others have another wording there than have its own. No recognizer has a weight, and nothing is trained. On the first half we searched all votes of three models, with each member as the base, and many of five and seven. Six votes were frozen (@fig-votes).

- Three models with 5.0 billion parameters together make #vot.committees.at(4).rate% errors, against #vot.best_single.error% for the best single model, which is one of them. The difference is #vot.third.D1_single points.
- Three models with permissive licences and 1.9 billion parameters beat their strongest member, with a difference of #vot.third.D2. Five such models with 2.9 billion were to beat the best single model as well. They were slightly better, but not with certainty, #vot.third.D3.
- The best published ensemble with public transcripts, AISpeech pro, has 20.4 billion parameters and #vot.ensembles.at(0).rate%. The vote of three stays within the 0.15 points that we had set as a limit, but it is clearly behind, by #vot.third.D4.replace("+", ""). A vote of seven with 9.1 billion has #vot.committees.at(5).rate%.

#lead[Why votes stop helping] Recognizers fail on the same words. On corrected VoxPopuli the vote of all 122 models is worth #vot.voters independent voters with their error rates, if every wrong answer were the same. Errors correlate more within a family of related models than between families.

#lead[A small tie-breaker] Beside two fixed recognizers we compared two candidates for the deciding vote. On the first half Moonshine streaming small, with 140 million parameters and more errors alone, helped more than Qwen3-ASR 1.7B. On the second half this failed, with a difference of #vot.third.E1 points. The small model does help. It lowers the errors of the first recognizer by #vot.third.E2.replace("+", "") points.

#lead[A vote that listens] We let the five ears of @ears decide close votes of the seven, with one weight for all sets#planned. On the first half the best weight gained #hear.gain points, less than the limit of 0.05 that the plan had set. So we stopped and did not read the second half.

#lead[Votes follow the key] On the first half a vote chosen with the original VoxPopuli key beat every single model under that key and lost to the best one under the corrected key. The second part repeats: it stays #vot.wrong_key.corrected.replace("+", "") points behind. The first does not, with a difference of #vot.wrong_key.original.

#lead[Whom the arbiter believes] We let the arbiter of @learning start with the seven voters alone and add the one recognizer that helped it most on the first half#planned. On GigaSpeech it took Hojo ASR V1, on SPGISpeech the version of Granite that was trained with that corpus, and for the original VoxPopuli key Cohere Transcribe 03-2026. When it sees all 94, these three stand behind #arb.shares.giga.accepted%, #arb.shares.spgi.accepted% and #arb.shares.vox.accepted% of the changes that it accepts on their sets, but behind only #arb.shares.giga.offered%, #arb.shares.spgi.offered% and #arb.shares.vox.offered% of those on offer. On GigaSpeech #ear5.rare.share of its #ear5.rare.changes.giga changes put in a wording that fewer than 5% of the recognizers have\; on the two corrected sets it never does this#later. The ears of @ears cannot judge its changes. On corrected VoxPopuli they support #ear5.human.own_right_supported of the #ear5.human.own_right changes that the correction calls better and #ear5.human.own_wrong_supported of the #ear5.human.own_wrong that it calls worse.

#lead[How few it needs] With the seven voters alone, #arb.few.k7.size billion parameters together, the arbiter makes #arb.few.k7.error% errors and is still #arb.few.k7.lead points ahead of the published ensemble with 20.4 billion#planned. With three voters it is not ahead (#arb.few.k3.error%).

= Other languages <languages>

#figure(
  {
    set text(8.3pt)
    let name = (de: "German", es: "Spanish", fr: "French", hy: "Armenian", it: "Italian", ko: "Korean", ne: "Nepali", nl: "Dutch", pl: "Polish", pt: "Portuguese", tr: "Turkish", ur: "Urdu", vi: "Vietnamese", zh: "Chinese")
    let set-name = (fleurs: "FLEURS", mcv: "CV", mls: "MLS", aishell1: "AISHELL-1")
    let one(x) = { let t = str(calc.round(x, digits: 1)); if "." in t { t } else { t + ".0" } }
    let row(r) = { let (s, l) = r.set.split("_"); ([#name.at(l), #set-name.at(s)], str(r.models), one(r.best), one(r.median), [#r.at("place of the key")], one(r.at("flagged at 80%"))) }
    let rows = n.languages_table.sorted(key: r => r.set.split("_").at(1) + r.set)
    let half = calc.ceil(rows.len() / 2)
    let part(rs) = table(columns: 6, align: (left, right, right, right, right, right), inset: (x: 3.5pt, y: 2.4pt), top, [Set], [Models], [Best], [Median], [Place], [Disputed], mid, ..rs.map(row).flatten(), end)
    grid(columns: 2, column-gutter: 10pt, part(rows.slice(0, half)), part(rows.slice(half)))
  },
  caption: [Public sets in other languages: number of single models, best and median error rate in percent (characters for Chinese and Korean), place of the key among the models by crowd distance, and words of the key that 80% of the models contradict, per 100. CV is Common Voice, MLS the multilingual LibriSpeech. The crowd is smaller and less varied here than in English\; in Urdu one family gives 8 of the 15 models. Descriptions that were fixed in the plan of this study#planned.],
) <language-table>

= The rule <rule>

Let $e$ be the error rate of a recognizer by a correct key and $k$ that of the flawed key. Call the reductions of @matter the credit $b$: two for a word where the recognizer and the key make the same error, one where they make different errors. If all three texts are aligned word by word and all rates share one denominator, the published score is
$ y = e + k - b. $
For real transcripts the best alignment differs from text to text. This leaves a rest, with a standard deviation of #chk.credit.rest points on VoxPopuli. The level $k$ is the same for everybody, so only differences in credit, and the small rest, can change the order. With
$ L = "SD"(b) / "SD"(e), quad B = "Cov"(e, b) / "Var"(e), quad r(e, e - b) = (1 - B) / sqrt(1 + L^2 - 2 B), $
where the spreads are taken over the recognizers, $r$ is the ordinary correlation of the two error rates. For rank correlations we convert it as if both rates were normally distributed, $rho = 6 / pi arcsin(r / 2)$.

For the 61 better models on VoxPopuli the inputs of the first half, $L = #cred.L_first$ and $B = #cred.B_first$, predicted #cred.predicted, and we found #cred.observed. This test was weak: a forecast of zero would have passed too. And with so few recordings the inputs are not sharp. Those of the second half, $L = #cred.L.split(" ").first()$ and $B = #cred.B.split(" ").first()$, would give #chk.credit.second_formula, with the wrong sign#later. What is certain is that the credit varies more than the errors do. For GigaSpeech, where only a repaired key can stand in for a correct one, $L$ depends on the stand-in and is a rough guide.

= More about keys and styles <more>

#figure(
  plot-places(con.rows), placement: auto,
  caption: [The place of each key among the recognizers by crowd distance, 0 for the best and 100 for the last. Filled marks are the second half, hollow marks the first\; bars are 95% intervals of the second half. The two VoxPopuli keys were a prediction, the other sets are descriptions#later.],
) <fig-places>

#figure(
  plot-level(n.level.rows), placement: auto,
  caption: [How far a key is from its version repaired by the crowd, and how well the key orders 42 recognizers (25 on LibriSpeech), as rank correlation with the private error rates#later. Circles are keys. A thin line leads from each to the crowd distance on the same recordings. Both halves are shown.],
) <fig-level>

#lead[Level and order] The repair by the crowd changes #lev.gigaspeech.second.level of the words of the GigaSpeech key and #lev.voxpopuli_original.second.level of the original VoxPopuli key. Yet the first gives the best order of all sets, #lev.gigaspeech.second.key against the private scores, and the second the worst, #lev.voxpopuli_original.second.key (@fig-level)#later. The SPGISpeech key changes by only #lev.spgispeech.second.level, and its order is poor too, #lev.spgispeech.second.key.

#lead[The key as a contestant] Even a very good text does not take first place by crowd distance, because recognizers share errors that a human does not make. The two corrected keys are closer to the crowd than about three quarters of the recognizers (@fig-places). The keys of LibriSpeech, AMI and SPGISpeech stand near the middle, and that of GigaSpeech at place #con.rows.at(6).places.at(1) of 122.

#figure(
  plot-spgi(wri.spgi_points, wri.spgi_twins), placement: auto,
  caption: [SPGISpeech, second half. Recognizers on the right add words that the key does not have, and pay for them. The two squares are two versions of Granite Speech 5.0 470M\; one was also trained with SPGISpeech and GigaSpeech#later.],
) <fig-spgi>

#lead[An editing style] On SPGISpeech the median recognizer adds #chk.spgi_added.median words per 100 that the key does not have\; one in ten adds less than #chk.spgi_added.low and one in ten more than #chk.spgi_added.high (@fig-spgi)#later. On the first half, 89% of the additional words of the 15 recognizers that add most, compared with other good ones, are repeated words and two-word phrases such as "you know". Where half of the crowd has words that the key lacks, the ears hear them at #ear5.spgi_lacks.share of #ear5.spgi_lacks.n places#planned.

#lead[Two versions of one model] Granite Speech 5.0 470M exists in two versions, one of them also trained with SPGISpeech and GigaSpeech. On SPGISpeech it takes place #wri.twins.spgi.at(1).by_key by the key, and the other version place #wri.twins.spgi.at(0).by_key of 121. On GigaSpeech they take places #wri.twins.giga.at(1).by_key and #wri.twins.giga.at(0).by_key, and on LibriSpeech, which both have learned, they are at most seven places apart#later. The versions differ in other ways too, so this is an illustration.

= Checks <checks>

Reviews of earlier drafts asked for these. All were computed after both halves were open.

#figure(
  table(
    columns: (1fr, auto), align: (left, left), top, [Question], [Second half], mid,
    [VoxPopuli, one of the two versions of the same model left out: original key], [#chk.duplicate.at("VoxPopuli, key")],
    [The same: crowd distance], [#chk.duplicate.at("VoxPopuli, crowd")],
    [Private scores, that run left out and its score given to the other: mean gain], [#chk.duplicate.at("private scores, mean gain")],
    [VoxPopuli, one random model from each family (31): original key], [#chk.one_entrant.key],
    [The same: crowd distance], [#chk.one_entrant.crowd],
    [Private scores, whole families of judged models redrawn: mean gain], [#chk.family_private],
    [Private scores, one voice for every other family of judges: mean gain], [#chk.equal_judges],
    [Habits (C2) without speeches that occur in the other first half], [#chk.overlap.C2],
    [The same for C3], [#chk.overlap.C3],
    [Seven judges that add many words against seven that add few: correlation of their two orders, SPGISpeech], [#chk.style.spgi.mutual],
    [The same on AMI], [#chk.style.ami.mutual], end,
  ),
  caption: [Rank correlations, or gains in rank correlation of the crowd over the key#later. In brackets 95% intervals\; in the two rows with one random model from each family, the median and the middle 95% of the choices.],
) <checks-table>

#figure(
  table(
    columns: 7, align: (left, right, right, right, right, right, right), top,
    [], table.cell(colspan: 2)[7 minutes], table.cell(colspan: 2)[15 minutes], table.cell(colspan: 2)[30 minutes],
    [Judges], [median], [lowest 2.5%], [median], [lowest 2.5%], [median], [lowest 2.5%], mid,
    [Five from different families], ..("7", "15", "30").map(m => chk.audio.five.at(m)).flatten(),
    [All], ..("7", "15", "30").map(m => chk.audio.all.at(m)).flatten(), end,
  ),
  caption: [How much audio and how many judges crowd distance needs: rank correlation with the correction for the accurate recognizers on VoxPopuli, over random draws#later.],
) <audio-table>

#lead[Which judges] The 23 worst recognizers as the only judges give a correlation of #vox.weak on VoxPopuli, and those from before 2025 #vox.old. Five random judges give #vox.random.at("5") at the median, but one panel in forty gives less than #vox.random_low.at("5"). The distance to the single best recognizer gives #vox.single. The crowd only tells who that is likely to be.

#figure(
  table(
    columns: 9, align: (left, right, right, right, right, right, right, right, right),
    top, [], table.cell(colspan: 4, align: center)[VoxPopuli, first half], table.cell(colspan: 4, align: center)[Europarl-ASR], [Rules for words], [original \ key], [vote \ of five], [pairs \ reversed], [later ones \ ahead], [official \ text], [vote \ of five], [pairs \ reversed], [progress, \ points], mid,
    ..n.rules.rows.map(r => (r.name, ..r.vox, ..r.euro)).flatten(), end,
  ), placement: auto,
  caption: [The main findings under other rules for words#later. Order columns: rank correlation of the accurate recognizers with the order by the careful text, under the same rules. Pairs reversed: of the significant differences by the flawed key. Later ones ahead: recognizers released after 2023 that beat every earlier one, by the original key and by the correction. Progress: how far the best later one is ahead of the best earlier one, by the official and by the verbatim text. All 122 runs, and our 61.],
) <rules-table>

#lead[Other rules for words] The rules of the leaderboard drop hesitations, expand contractions and write numbers and spellings in one way. We counted the main comparisons again with other rules on both sides (@rules-table)#later. On VoxPopuli the findings stay. By the original key none of the later recognizers beats the best earlier one under any of these rules, and by the correction #n.rules.vox.new.at(0) to #n.rules.vox.new.at(1) do. The vote of five agrees with the order by the correction at #n.rules.vox.five.at(0) to #n.rules.vox.five.at(1). On Europarl-ASR the official text stays a poor key (#n.rules.euro.order.at(0) to #n.rules.euro.order.at(1)). But there the rules for numbers matter. The official text has #n.rules.digits.at(0) digits and the verbatim one #n.rules.digits.at(1), because it writes numbers as words. If all numbers stay as they are written, each recognizer pays for its habit. The vote of five then reaches only #n.rules.euro.five.numbers, and the official text shows more progress than the verbatim one. With hesitations kept the vote reaches #n.rules.euro.five.fillers.

#lead[The two transcripts by Rev, counted again] We had the main numbers of @two counted once more with separately written programs#later. They align whole recordings, without blocks, and use another aligner. They give a rank correlation of #n.two.again.order, #n.two.again.opposite of #n.two.again.both pairs in opposite directions and the same places, but for one that differs by one. Their vote agrees with the verbatim order at #n.two.again.vote.at(0) and with the edited one at #n.two.again.vote.at(1), and it sees none of the ten better versions, by either transcript. Two points came up. Our program for R7 took the ratio of the careful words to the words of the recognizers as known. With the formula of @fifth the margins also hold in #n.two.again.holds of the cases, and on the five sets of @fifth-table the two ways differ by at most #n.two.again.formula.holds points in this share. And Rev writes an ellipsis where a speaker breaks off, which the rules of the leaderboard leave as a single dot and so count as a word. Without such signs the correlation is #n.two.again.dots.

#lead[Two controls of the ears] We played the recordings backwards to the ears#planned. Between two exchanged wordings they then choose by chance (#ear5.turned.low to #ear5.turned.high for the crowd's on the six sets). If a word is added or missing, they take the shorter text in #ear5.turned.shorter of the cases. So exchanged wordings are the cleanest comparison. There the ears side with the crowd at #ear5.giga.strong_other of the places that 80% contradict on GigaSpeech. Then we took places that hardly anybody doubts: at least 80% of the crowd has the key's wording, and one rival has 5 to 20%#later. On VoxPopuli the ears prefer the key's wording at #ear5.control.vox.share of these places, but on GigaSpeech only at #ear5.control.giga.share, less than the #(88)% that we had expected. So they agree less with undisputed wordings of GigaSpeech, and their lower agreement with the crowd there does not show that its key is better than that of the parliament.

= The second protocol <second>

The keys of the crowd workers and the switch belong to a second protocol @protocol2, which was published after the first study. Its predictions concern recordings, keys or modes for which we had not scored any recognizer before.

#lead[Who took part] For Europarl-ASR we chose #n.second.planned recognizers that load without code from their repositories. Before the scoring each one read 60 recordings of VoxPopuli. The protocol leaves out those whose error rate there is more than one point away from that of their public transcripts. These were three: wav2vec 2.0 large 960h, Whisper large v3 and Gemma 4 E2B. Luciole 8B could not be loaded. So #n.second.runs took part.

#let judged(id, text) = {
  let g = n.second_gates.at(id, default: none)
  (id, text, if g == none { [_to come_] } else { g.result }, if g == none [] else if g.holds { yes } else { no })
}

#figure(
  table(
    columns: (auto, 1fr, 4.4cm, auto), align: (left, left, left, left),
    top, [], [Prediction], [Result], [], mid,
    ..judged("C1", [Majority text of seven crowd workers, LibriSpeech clean and other: rank correlation with the order by the book at least 0.85 on both]),
    ..judged("C2", [The text of one worker for each recording: at least 0.75 on both]),
    ..judged("S1", [Three recognizers with a switch, VoxPopuli: the edited mode has fewer errors by the original key and more by the correction, for each of them (signs only)]), mid,
    ..judged("E1", [Europarl-ASR, accurate recognizers: rank correlation of the order by the official text with the order by the verbatim text at most 0.50]),
    ..judged("E2", [Crowd distance: at least 0.80, and ahead of the official text by at least 0.30, interval above 0]),
    ..judged("E3", [Vote of five: at least 0.90]),
    ..judged("E4", [Best later against best earlier recognizer, in points: by the official text not significantly better, by the verbatim text at least 0.5 better, interval below 0]),
    ..judged("E5", [Significant pairs that the verbatim text reverses: at least 20% by the official text, at most 5% by crowd distance]),
    ..judged("E6", [Words of the official text that half of the recognizers contradict: at least 80% changed in the verbatim text]),
    ..judged("E7", [Points more by the official text than by the verbatim one, and points more by the original VoxPopuli key than by its correction: rank correlation over the accurate recognizers at least 0.70]),
    ..judged("E8", [At equal errors by the verbatim text, recognizers that name VoxPopuli have fewer errors by the official one, interval below 0]),
    ..judged("M1", [This advantage on speeches outside VoxPopuli's training part is at least half of that on speeches inside (shown: inside\; outside)]),
    ..judged("S2", [The switch on Europarl-ASR, as S1]), end,
  ),
  caption: [The predictions of the second protocol, first part. C and S1 were scored first. Differences in points or correlations, 95% intervals in brackets.],
) <second-table>

#figure(
  table(
    columns: (auto, 1fr, 3.4cm, auto), align: (left, left, left, left),
    top, [], [Prediction], [Result], [], mid,
    ..judged("T1", [Official text corrected only where 30% of the recognizers agree against it: rank correlation with the order by the verbatim text at least 0.95]),
    ..judged("T2", [As many random places: at least 0.30 less]),
    ..judged("T3", [These are at most 15 places in 100 words]),
    ..judged("T4", [Five recognizers point, two agree, 40 draws: median at least 0.95, lowest at least 0.80]),
    ..judged("T5", [Seven recognizers point, two agree, 100 draws: median at least 0.97, and at least 95 draws reach 0.90 (shown: median\; number of these draws)]),
    ..judged("T6", [Seven named recognizers point, two agree: at least 0.95]),
    ..judged("T7", [Their mended key, with a random tenth of the speeches checked completely: at least 90% of the error rates within 0.5 points of the right ones, over all accurate recognizers and 400 tenths]),
    ..judged("T8", [The alarm: agreement with the vote of five below 0.90 for the official text, with its whole interval, and at least 0.90 for the verbatim text]),
    ..judged("T9", [The shorter list: where at least six of the seven agree, their words are taken unheard. Order at least 0.95, and at most 70% of the marked places are heard]),
    ..judged("T10", [The best accurate recognizer by the official text takes place 10 or worse by the verbatim text, the best one by the key of T9 place 3 or better]),
    ..judged("T11", [Places where at least six of the seven agree against the key: at least 2.0 in 100 words of the official text, at most 1.0 in the verbatim text]),
    ..judged("T12", [No key: the transcript of the one of the seven that is closest to the other six is the start of the shorter list. Order at least 0.95, and no more places to hear than from the official text (shown: order\; places in 100 words from the transcript and from the official text)]),
    ..judged("T13", [The same error twice: random words at the places where the official text is wrong close at least half of the gap between its correlation and 1, and its own changes at random other places reach at least 0.95]), end,
  ),
  caption: [The predictions of the second protocol, second part: Europarl-ASR, where to listen and what harms an order. They were added after C and S1 had been scored and before any score on Europarl-ASR. Intervals of 95% in brackets.],
) <third-table>

#figure(
  table(
    columns: (auto, 1fr, 3.4cm, auto), align: (left, left, left, left),
    top, [], [Prediction], [Result], [], mid,
    ..judged("R1", [Two professional transcripts of the same calls and podcasts, verbatim and edited: rank correlation of the two orders of the accurate recognizers at most 0.90]),
    ..judged("R2", [Of the pairs of accurate recognizers that both transcripts decide, at least 3% in opposite directions]),
    ..judged("R3", [The switch by these two transcripts, as S1]),
    ..judged("R4", [No key, the shorter list alone from the transcript closest to the other six: rank correlation at least 0.95 with the edited transcript if the listener writes its words, less than 0.95 with the verbatim one if he writes those (shown: edited\; verbatim)]),
    ..judged("R5", [With a random fifth of the blocks checked completely: at least 0.98 with both, median of the draws]),
    ..judged("R6", [Verbatim transcript, estimated minus right error rate, 5% and 95%: with the fifth within 1 point of zero, without it the 95% point below −2 (shown: with\; 95% point without)]),
    ..judged("R7", [Verbatim transcript: the margins hold the right rate in at least 90% of the cases, and at most 1% of the decided pairs stand the wrong way round, median of the draws]),
    ..judged("R8", [Vote of five, no listener: at least 0.90 with the edited transcript, and at least 0.05 less with the verbatim one]),
    ..judged("R9", [Progress at the top, verbatim transcript: of the better versions of the ten best recognizers, with half of the errors repaired, the vote of five sees at most 20%]),
    ..judged("R10", [By the vote of five a perfect recognizer takes place 10 or worse with the verbatim transcript and place 2 or worse with the edited one (shown: verbatim\; edited)]),
    ..judged("R11", [With the vote and a random fifth checked completely, these better versions are decided right in at least 95% of the cases and wrong in at most 1%, with both transcripts (shown: the lower share right\; the higher share wrong)]),
    ..judged("R12", [The shorter list alone, begun with the transcript of a recognizer, sees at least 80% of these better versions with the edited transcript]),
    ..judged("R13", [Of the pairs of the ten best that the verbatim transcript decides, the vote of five puts at most 75% the same way round]), end,
  ),
  caption: [The predictions of the second protocol, third part: the two transcripts by Rev. R1 to R3 were published before any recognizer had read the recordings, R4 to R13 before any of our transcripts was compared with one by Rev. Intervals of 95% in brackets.],
) <fourth-table>

#lead[How the keys were made] We matched the CrowdSpeech files with the LibriSpeech test recordings by their texts\; #less.clean.recordings and #less.other.recordings recordings have exactly one match. The first key begins with the transcript that is closest to the other six and changes every place where more than half of the seven agree on another wording. The second key takes one of the seven transcripts at random.

#lead[A mistake of ours] The first run read the files line by line, but some transcripts have a line break inside quotes. Their tails were lost. As first run, the correlations were #less.clean.seven.first and #less.other.seven.first for the seven, and #less.clean.one.first and #less.other.one.first for the single workers. A review found the mistake. All numbers in this paper use the correct reading, and the predictions fail either way.

*Is the book right?* Let the book take the workers' words wherever at least half of the accurate recognizers have them too. This changes #less.clean.mended.places places per 100 words on the clean part and #less.other.mended.places on the harder one. Against the changed book the keys of the seven reach #less.clean.mended.key and #less.other.mended.key, and crowd distance #less.clean.mended.crowd and #less.other.mended.crowd#later. Two thirds of the recognizers name LibriSpeech among their training sources. If only the others are the judges, crowd distance agrees with the order by the book at #less.clean.others and #less.other.others#later.
