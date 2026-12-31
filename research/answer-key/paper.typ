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

#let title = "Three Years of Hidden Progress: What 122 Speech Recognizers Say about Their Answer Keys"
#set document(title: title, author: ())
#set page(
  paper: "a4", margin: (x: 2.6cm, top: 2.4cm, bottom: 2.3cm), numbering: "1",
  header: context if counter(page).get().first() > 1 { set text(8.5pt, fill: luma(90)); [Draft for discussion, 31 December 2026 #h(1fr) Three years of hidden progress] },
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
  Speech recognizers are ranked by their word errors against a reference text, the answer key. By the original key of the VoxPopuli benchmark none of #prog.new recognizers released after 2023 beats the best one of that year. By a human correction of the same key #prog.ahead.corrected of them do, and the lowest error rate fell from #prog.best.corrected.at(0)% to #prog.best.corrected.at(1)%. Statistics do not protect against such a key: where it finds a significant difference between two good recognizers, the correction finds the opposite, also significant, in #ver.second.original.opposite of the cases, and agrees in #ver.second.original.same. A key can also reward what is not hearing. A program that never hears a recording, and learns from half of a key which of 94 public recognizers to believe, makes fewer errors on the other half of five benchmarks than each of the #(arb.of - 1) systems with public transcripts. On VoxPopuli it takes first place by the original key and place #arb.vox.ORIGINAL.present.place by the correction. The transcripts of many recognizers are enough to notice this. The mean distance of a recognizer to all others needs no key, and it orders 99 recognizers nearly as the correction does (rank correlation #vox.crowd.split(" ").first()\; the original key: #vox.official.split(" ").first()). Where half of the recognizers agree on other words than the key, the correctors had changed #aud.precision of the words. Not every flawed key misleads. GigaSpeech is contradicted as often and orders recognizers well: what matters is not how many errors a key has but whether some recognizers profit more from them than others. The central claims were #n.gate_count predictions, published before the second half of the recordings was read\; #n.held held.
]
#v(0.3em)

// ---------------------------------------------------------------- 1

= Introduction

Take the answer key of a well-known benchmark at its word, and speech recognition has stood still for three years. On the original VoxPopuli test the lowest word error rate among 122 public recognizers belongs to a model of December 2023. None of the #prog.new models released since has beaten it. But the key is the edited record of the European Parliament. When people listened again and corrected it @aawer, the picture turned around: by their correction the lowest error rate has fallen from #prog.best.corrected.at(0)% to #prog.best.corrected.at(1)% in the same three years (@fig-progress).

A key can hide progress, and it can also reward something that is no progress. We built a program that hears nothing. It reads what 94 public recognizers have written for the same recordings, and wherever they differ it decides whom to believe. It has learned this from one half of the answer key. On the other half of five public English benchmarks it makes fewer word errors than each of the #(arb.of - 1) systems with public transcripts for all five. On VoxPopuli, trained on the original key, it takes first place of #arb.vox.ORIGINAL.original.of by that key and place #arb.vox.ORIGINAL.present.place by the correction (@fig-arbiter). It has not learned to hear. It has learned who agrees with a key. Every recognizer that is trained or tuned on material with the same kind of key can learn the same thing, and nothing in an error rate shows it. Those that name VoxPopuli among their training data stand higher by the original key, and lower by the correction, than those that do not.

This matters now, because the best recognizers lie closer together than the errors of their keys. On original VoxPopuli the twenty best lie within #con.top20 percentage points, and the key itself differs from the correction in #aud.official_error of its words. A test of significance does not help, because it asks whether other recordings would give the same result, and not whether the key is right. When the original key calls one of two good recognizers significantly better, the correction calls the other one significantly better more often than it agrees. With a professional transcript as the key, on Earnings-22, this still happens in #ver.earnings.original.opposite of the cases (@order).

Most benchmarks have no correction. We ask what can be said about their keys without listening to everything again. The Open ASR Leaderboard @board publishes the transcripts of most of its entries @bucket. Its maintainers have already replaced two keys by corrected ones, added private recordings, and show for 21 systems how often each reproduces known errors of a key. We build on this work and call the transcripts of 122 recognizers as witnesses.

+ #lead[Hidden progress] We compare what two keys and a yardstick without a key say about three years of work (@progress).
+ #lead[First place without hearing] We describe the program, what it learns and what it does not (@learning).
+ #lead[An order without a key] The mean distance of a recognizer to all others orders recognizers better than a flawed key does, and about as well as a careful one. Its verdicts on two recognizers are rarely reversed by the correction (@order).
+ #lead[Where a key is contradicted] On VoxPopuli, where people have checked, places where half of the recognizers agree on other words are nearly always errors of the key. On the other sets nobody has checked, but recognizers that cannot know the key mostly hear the same words (@contest).
+ #lead[Which errors matter] A key with many errors can give a good order, and a key with few errors a poor one. We measure what decides this (@matter).
+ #lead[What to do] We say what follows for owners of benchmarks, builders of recognizers and people with recordings of their own (@use).

We searched on one half of the recordings, wrote down #n.gate_count predictions with limits, published them, and tested each one once on the other half. This paper reports all of them, also the #(n.gate_count - n.held) that failed (@gates).

// ---------------------------------------------------------------- 2

= Related work

#lead[Errors in keys] Wrong labels occur in most image benchmarks; on the images whose labels could be corrected, the order of models changes @northcutt. New labels for ImageNet made the gains of recent models look smaller, and some models agree with them better than the original labels do @beyer. We find the opposite case, a key that hides gains. In speech, Artificial Analysis corrected parts of VoxPopuli and Earnings-22 by hand and saw comparisons reverse @aawer. Lebryk et al. mark the places where four recognizers agree against the VoxPopuli key; in a part checked by people, 93% of these places overlap a human correction, and recognizers with very good scores write the key's version most often @lebryk. They also show that some recognizers follow a benchmark's habits because its recordings sound familiar. The leaderboard shows a similar rate for 21 systems @board. We build on this idea, apply it to every public set, count what agreement misses, and separate the errors of a key from their effect on the order. Keys have been repaired by votes of people @gao, with the help of several transcription services @faria and, for images, by the consensus of models @kertesz. We measure what a repair by recognizers leaves, against a human correction.

#lead[Orders without a key] Aslam and Savell ranked retrieval systems by their similarity to the other systems, and warned that this rewards what is popular @aslam. Louis and Nenkova ranked summarizers without a reference @louis. Parisi et al. order classifiers by a spectral method and say when this works @parisi. Jung and Lease average a classifier's agreement with all others, as we do @jung. Raj et al. compared recognizers on recordings without transcripts, two at a time with a third one as judge @raj. So the measure is not new. New, as far as we know, is the test on this scale: 122 recognizers, against human corrections and private scores, side by side with the official key.

#lead[Keys among the contestants] Machine translation campaigns rate human references together with the systems, and some references come out badly @freitag. That takes human ratings. We need only the transcripts.

#lead[Errors that turn an order around] Voorhees found that different relevance judges change the scores of retrieval systems much and their order little @voorhees. Epidemiology separates errors that strike all groups alike from differential errors, which can turn an effect around @copeland. Strope et al. saw that a test key made with a recognizer favors that recognizer @strope. Benjelloun gives the exact effect of wrong labels on the accuracy of a classifier @benjelloun. Sedukhin and Kostin expect random errors to leave the order of recognizers as it is, and show that an early gain from training disappears when several readings are accepted @sedukhin. Wagner shows how much the choice between verbatim and edited transcripts moves an error rate @wagner. Mishra and Gorana saw a difference between urban and rural speakers disappear when the transcripts were cleaned @mishra. We measure the uneven part for 122 recognizers and predict its effect. Research on machine translation asks how often a significant difference by an automatic measure agrees with the judgment of people @mathur @kocmi. We ask this about a key.

#lead[Combining recognizers] ROVER aligns the outputs of several recognizers and votes on each word @rover. iROVER learns which recognizer to trust for each word @irover, and language models can write a better transcript from the alternatives of a recognizer @hyporadise. Our program in @learning is a simple member of this family. We do not offer it as a better method. It is a probe: it shows what can be learned from a key alone.

// ---------------------------------------------------------------- 3

= Material and method <method>

#lead[Transcripts] We use the leaderboard's bucket of 30 December 2026: 144 runs on seven English sets. We set aside repeated runs and ensembles. 122 runs of single models remain, and not all of them cover every set. Two of the 122 are versions of one model under two names (Serval and Rumble 2 Flash); without one of them no result changes by more than 0.01 (@checks). Words are those of the leaderboard's own normalizer, and errors are counted as its scorer counts them, where a split compound costs nothing. For 344 of 347 published scores that we could compare, our count is within 0.01 points.

#lead[Two halves] We split each set by whole speakers, meeting series, sessions, calls or recordings with a hash (@sets-table). The first half served for every search. The programs, lists of models and limits were then frozen and a protocol was published @protocol. Only after that were the predictions tested on the second half, each once. Two facts weaken this. Before the protocol we compared error totals of whole sets with the published scores, which are public. And two predictions about habits (C2, C3 in @gates) use a larger set of original VoxPopuli recordings; 158 of its 515 second-half recordings also stand in the first half of the corrected set. Without all recordings of the speeches concerned, the two results are #chk.overlap.C2 and #chk.overlap.C3 instead of #wri.rank_gain and #wri.between_sets.

#lead[Marks] Numbers come from the second half unless we say otherwise. No mark: a published prediction or a description that was fixed with it. #planned: a later study, whose plan and predicted numbers were hashed but not published before it ran @record. #later: found later, without a plan.

#figure(
  table(
    columns: 6, align: (left, right, right, right, right, left),
    top, [Set], [Models], [Clips, halves 1 and 2], [Hours], [Key words], [What the key is], mid,
    ..con.rows.sorted(key: r => r.name).map(r => (
      r.name, str(r.models), [#r.clips.at(0), #r.clips.at(1)], [#calc.round(r.hours.at(0), digits: 1), #calc.round(r.hours.at(1), digits: 1)], [#r.words.at(0), #r.words.at(1)],
      (
        "LibriSpeech clean": [text of the book], "LibriSpeech other": [text of the book], "AMI": [careful transcript of meetings], "GigaSpeech": [professional transcript of web audio],
        "SPGISpeech": [edited transcript of business calls], "Earnings22, corrected": [correction by hand @aawer], "VoxPopuli, corrected": [correction by hand @aawer], "VoxPopuli, original": [record of the parliament],
      ).at(r.name),
    )).flatten(), end,
  ),
  caption: [The sets. VoxPopuli appears twice: the same recordings with two keys. The leaderboard leaves out the shortest clips of AMI and GigaSpeech, about one second and less.],
) <sets-table>

#lead[Measures] The _distance_ of two texts is the number of word edits between them, as the leaderboard counts them, in percent of the key's words. The _crowd_ is all single models. The _crowd distance_ of a model is its mean distance to all other models. The crowd distance of a key is its mean distance to all models; the key never acts as a judge. A place in a key is _contradicted_ if at least a given share of the crowd agrees on the same alternative there: another word, no word, or added words. A key is _repaired_ if every place that half of the crowd contradicts takes the crowd's words.

#lead[Yardsticks] For VoxPopuli and Earnings-22 it is the correction by Artificial Analysis. Its makers describe manual review; they do not say whether they looked at recognizers. The second yardstick is the leaderboard's error rate on private recordings, scripted and conversational, for #n.level.rows.at(4).models of the models; we use the mean of the two. Two companies supplied these recordings and were asked not to give them to others @private. That lowers the risk that a model has learned from them but does not exclude it.

#lead[Intervals] All intervals are 95% percentile intervals from at least 2,000 redraws of whole groups, with all models kept together. They describe other recordings of the same kind, for these models. AMI has only two meeting series in each half and Earnings-22 three calls. There we redraw speakers or blocks of a call where we say so, and the intervals say less.

// ---------------------------------------------------------------- 4

= Three years without progress? <progress>

#figure(
  plot-progress(prog.points), placement: auto,
  caption: [The same recognizers and recordings by three yardsticks#later. Each circle is one of 122 single models at the month of its release, on the 628 recordings of VoxPopuli that have two keys; the line is the record so far. Left: by the original key the record is from December 2023 (dotted line). Middle: by the human correction it keeps falling. Right: the mean distance to the #prog.old models released by December 2023 needs no key and falls as well. Weaker models, above the frames, and models before mid-2021 are not drawn.],
) <fig-progress>

We put the 122 recognizers in the order of their release and ask what each yardstick says about the years after 2023#later. We use all 628 recordings of VoxPopuli that have both keys, and the month of release from the model pages.

By the original key the record is #prog.best.original.at(0)% word errors, set in December 2023 by Parakeet RNNT 1.1B. None of the #prog.new models released since has fewer; the best of them has #prog.best.original.at(1)%. By the human correction #prog.ahead.corrected of the #prog.new later models have fewer errors than every one of the #prog.old earlier models, and the lowest rate fell from #prog.best.corrected.at(0)% to #prog.best.corrected.at(1)%. On #prog.others.clips other recordings, which have only the original key, one of #prog.others.new later models passes the best of 2023, by #prog.others.by points. This is no effect of picking winners. If the best earlier and the best later model are chosen on one half of the recordings and compared on the other, the later one makes more errors by the original key, #prog.more.at(0) and #prog.more.at(1) points, and fewer by the correction, by #prog.fewer.at(0) and #prog.fewer.at(1) points. Among the models released since 2023 the error rate by the original key has nothing to do with the date (rank correlation #prog.trend.original.at(0) and #prog.trend.original.at(1) on the two halves); by the correction it falls (#prog.trend.corrected.at(0) and #prog.trend.corrected.at(1)). Of two good recognizers whose releases lie at least a year apart, the newer one is better in #ver.year.original of #ver.year.pairs pairs by the original key, which is a coin toss, and in #ver.year.correction by the correction.

#lead[Why the old record stands] Parakeet RNNT 1.1B learned from VoxPopuli's training part and from other recordings of the parliament, as its card says. That is ordinary practice and has nothing to do with the test recordings. But it teaches how the parliament's record is written, and the test key is written the same way. #nam.models.at(0) of the 99 better recognizers name VoxPopuli among their training data. By the original key their median place is #nam.original.at(0), and that of the other #nam.models.at(1) is #nam.original.at(1). By the correction it is #nam.corrected.at(0) against #nam.corrected.at(1). At equal errors by the correction, those that name it have #nam.points points fewer errors by the original key, with whole families of models redrawn, and #nam.later among the models released since 2024. This is a comparison and no proof of a cause. A card that does not name its data may leave out the same corpus.

#lead[Progress without a key] No new key was needed to see this. Let only the #prog.old models released by December 2023 be the judges, and measure the mean distance of every model to them. #prog.ahead.past of the later models are closer to these judges than any of the judges is to the others, and among the later models the order by this distance has a rank correlation of #prog.past_order with the order by the correction. On the #prog.others.clips other recordings, where no correction exists, this distance puts #prog.others.past_ahead of #prog.others.new later models ahead of every earlier one, and it orders the later models nearly as the correction does on the first recordings (#prog.others.past_order\; the original key: #prog.others.key_order). With the recognizers of 2023 and no transcript at all, one could have followed the progress of the next three years.

The leaderboard replaced this key in 2026. The present keys of the other large sets do show progress: on GigaSpeech #prog.sets.giga.ahead.at(0) of #prog.sets.giga.models.at(1) later models beat every earlier one, on AMI #prog.sets.ami.ahead.at(0), on SPGISpeech #prog.sets.spgi.ahead.at(0). The harder part of LibriSpeech shows almost none, #prog.sets.ls-other.ahead.at(0) of #prog.sets.ls-other.models.at(1), and there the crowd distance agrees with the key, #prog.sets.ls-other.ahead.at(1). What the original VoxPopuli key does to recognizers that write what was said is the subject of @matter.

// ---------------------------------------------------------------- 5

= First place without hearing <learning>

#lead[The program] We call it the arbiter. It starts from an equal vote of seven recognizers (@votes) and sees nothing but the transcripts of 94 recognizers. Wherever they differ it picks one of their wordings or keeps the vote's. It is a set of 56 small decision trees. For each set it was trained on the key of the first half. Then its plan was fixed, and it read the second half once#planned. The plan predicted #(3.16)% word errors on the mean of five sets and a lead of 0.28 points.

On the mean of the five sets the arbiter makes #arb.five.OWN% word errors. The best published ensemble makes #arb.best%, and the vote from which it starts #arb.five.start%. So a program without ears is #arb.lead points ahead of the best of the #(arb.of - 1) systems with public transcripts for all five sets. This is a comparison on our five sets and no entry for the leaderboard: the arbiter needs half of a test key. On the way it moves #arb.away points away from the crowd.

#figure(
  table(
    columns: 5, align: (left, right, right, left, left),
    top, [Set], [Vote], [Arbiter], [Change by the key (95%)], [Change of the distance to the crowd], mid,
    ..arb.rows.map(r => {
      let cells = (r.name, r.start, r.own, r.gain, r.crowd)
      if r.name == "Mean of the five" { (mid, ..cells.map(c => strong(c)), mid) } else { cells }
    }).flatten(), end,
  ),
  caption: [Word errors of the equal vote of seven and of the arbiter trained on the first half of the same key, in percent#planned. Negative changes by the key are gains. A positive change of the distance means that the text moves away from what most recognizers wrote.],
) <arbiter-table>

#lead[The same recordings, two keys] On VoxPopuli we can see what such a gain means (@fig-arbiter). Trained on the original key, the arbiter cuts the errors by that key from #arb.vox.start.original.errors to #arb.vox.ORIGINAL.original.errors. This is first place among #arb.vox.ORIGINAL.original.of systems, although its lead over the best recognizer by that key is not certain, #arb.vox_lead points. By the human correction its errors rise from #arb.vox.start.present.errors to #arb.vox.ORIGINAL.present.errors, and it takes place #arb.vox.ORIGINAL.present.place. Trained on the corrected key of the same recordings it does the reverse: #arb.vox.OWN.present.errors errors by the correction, and place #arb.vox.OWN.original.place by the original key.

#figure(
  plot-arbiter(n.figure_vox, arb.vox), placement: auto,
  caption: [The arbiter on the second half of VoxPopuli#planned. It hears nothing. What it learns depends on the key from which it learns. Gray: 99 of the 122 single models; places are counted among all of them, three ensembles and the arbiter.],
) <fig-arbiter>

#lead[What it learns] Not words: if it sees the words but not who wrote them, it gains nothing (#arb.five.WORDS%). If it sees only who agrees with whom, and no words, it does as well as with both (#arb.five.MODELS%). It learns whom to believe, and that holds for one key only: trained on the keys of the other sets it is worse than the plain vote (#arb.five.FOREIGN%). Nothing about the trees is special. A linear score with one weight for each recognizer gives the same picture#later: trained on the original VoxPopuli key it gains by that key and loses by the correction.

#lead[Whom it believes] We let the arbiter start with the seven voters alone and add the one recognizer that helped it most on the first half. On GigaSpeech it took Hojo ASR V1, on SPGISpeech the version of Granite that was trained with that corpus, and for the original VoxPopuli key Cohere Transcribe 03-2026. When it sees all 94, these three stand behind #arb.shares.giga.accepted%, #arb.shares.spgi.accepted% and #arb.shares.vox.accepted% of the changes that it accepts on their sets, but behind only #arb.shares.giga.offered%, #arb.shares.spgi.offered% and #arb.shares.vox.offered% of those on offer. Over all sets its trust follows the accuracy of a recognizer (rank correlation #arb.trust.accuracy) more than its likeness to the key (#arb.trust.likeness). On GigaSpeech it is the other way round (#arb.trust.giga_accuracy and #arb.trust.giga_likeness).

#lead[Hearing or habit] On GigaSpeech, AMI and SPGISpeech there is no human correction to tell a better text from a text that is more like the key. Two things help. The first is how many recognizers share the wording that the arbiter puts in#later. On the two corrected sets it never chooses a wording that fewer than 5% of the recognizers have. On GigaSpeech #ear5.rare.share of its #ear5.rare.changes.giga changes are of this kind, and they bring #ear5.rare.gain of its gain by the key.

The second is the sound. We asked five letter recognizers that cannot know these keys which wording they hear (@ears)#planned. They support #ear5.arbiter.vox_ORIGINAL.point of the changes that the arbiter learned from the original VoxPopuli key; by the human correction #ear5.human.right of these are improvements and #ear5.human.worse make the text worse. Of the rare wordings on GigaSpeech they support #ear5.rare.ears. Of all changes they support #ear5.arbiter.giga_OWN.point on GigaSpeech, #ear5.arbiter.ami_OWN.point on AMI and #ear5.arbiter.spgi_OWN.point on SPGISpeech, against #ear5.arbiter.vox_OWN.point and #ear5.arbiter.e22_OWN.point on the corrected sets. These are comparisons between sets and no measure of truth: at such disputed places the ears are blunt, and even of the #ear5.human.own_right changes that the correction calls right they support only #ear5.human.own_right_supported. Our reading is that the gain on GigaSpeech is a mixture, and that a large part of it is the habit of the key.

#lead[How few it needs] With the seven voters alone, #arb.few.k7.size billion parameters together, the arbiter makes #arb.few.k7.error% errors and is still #arb.few.k7.lead points ahead of the published ensemble with 20.4 billion. With three voters it is not ahead (#arb.few.k3.error%).

#lead[What this does not say] Learning whom to believe is not cheating, and it is an old method. Where the key is close to what was said, on corrected VoxPopuli and Earnings-22, the same procedure lowers the errors by the human correction. Nor do we say that any recognizer was tuned to a test key. Ordinary training data with the same kind of key are enough. The point is that an error rate cannot tell the two gains apart.

// ---------------------------------------------------------------- 5

= An order without a key <order>

== Against a human correction

#figure(
  plot-vox(n.figure_vox), placement: auto,
  caption: [Which yardstick finds the better recognizers? Each circle is one of the #n.figure_vox.len() recognizers that had less than 5% word errors by the human correction on the first half of VoxPopuli; shown is the second half. Left: the original key gives an unrelated order. Right: the distance to the other recognizers, for which no key is needed.],
) <fig-vox>

On VoxPopuli 99 models had less than 5% word errors by the human correction on the first half. On the second half their order by the original key has a rank correlation of #vox.official with their order by the correction. Their order by crowd distance has #vox.crowd (@fig-vox). The predicted values were 0.00 and 0.90. The advantage is #vox.gain. Among all 122 models, the weak ones included, the original key reaches #vox.official_all and crowd distance #vox.crowd_all. Among the twenty best models of the first half both are weaker, #vox.best20_official and #vox.best20_crowd.

#figure(
  table(
    columns: 5, align: (left, right, right, right, right),
    top, [], [Decided], table.cell(colspan: 3, align: center)[The human correction], [Yardstick], [pairs], [agrees], [says the opposite], [leaves it open], mid,
    ..((ver.second.original, [VoxPopuli, original key]), (ver.second.crowd, [VoxPopuli, distance to all recognizers]), (ver.second.past, [VoxPopuli, distance to the #prog.old models up to 2023]), (ver.earnings.original, [Earnings-22, Rev's key]), (ver.earnings.crowd, [Earnings-22, distance to all recognizers])).map(((v, name)) => (name, v.decided, v.same, v.opposite, v.open)).flatten(), end,
  ),
  caption: [What a significant difference between two recognizers is worth#later. VoxPopuli: all #ver.pairs pairs of the 99 better recognizers, second half. Earnings-22: all #ver.earnings.pairs pairs of the 47 better ones, six calls. A yardstick decides a pair if the 95% interval of the difference leaves out zero when speeches or blocks of a call are redrawn\; the same rule holds for the correction.],
) <verdict-table>

#lead[Significant and wrong] A leaderboard is read in pairs: is this model better than that one? For #ver.second.original.decided of the #ver.pairs pairs of these models the original key gives a statistically significant answer (@verdict-table)#later. The human correction gives the same answer, also significant, in #ver.second.original.same of these cases, and the opposite one, also significant, in #ver.second.original.opposite. With one random model from each of the #ver.families.n families it is #ver.families.original.same and #ver.families.original.opposite, so the result is not made by a few large families. The interval was honest about the recordings. It could not know that the key was wrong. Crowd distance decides about as many pairs, and the correction reverses #ver.second.crowd.reversed of them.

Earnings-22 has a professional transcript by Rev beside the correction. For the better half of the models the order by Rev's key has a rank correlation of #ear.rev with the order by the corrected key on all six calls, and crowd distance has #ear.crowd: an advantage of #ear.gain if blocks of a call are redrawn. On the three new calls alone it is #ear.new. If whole calls are redrawn, six calls are too few and the interval includes zero (#ear.calls). Rev's key was made by professionals and is far better than the parliament's record. Still, #ver.earnings.original.opposite of its significant verdicts are reversed by the correction, against #ver.earnings.crowd.opposite of those by crowd distance#later.

#lead[Which judges] The result on VoxPopuli does not rest on large families of related models. With one voice for every family and none for the judged model's own, the correlation is #vox.families. The #(23) worst models as the only judges give #vox.weak, and models from before 2025 give #vox.old. Few judges are enough in most cases: five random models give #vox.random.at("5") at the median. But one panel of five in forty gives less than #vox.random_low.at("5"), and one panel of twenty in forty less than #vox.random_low.at("20"). One excellent judge is better than the crowd: the distance to the single best model gives #vox.single. The crowd only tells us who that is likely to be.

#lead[How much audio] Fifteen minutes of recordings and five judges from different families give #chk.audio.five.at("15").at(0) at the median, but one draw in forty gives less than #chk.audio.five.at("15").at(1)#later. With all judges it is #chk.audio.all.at("15").at(0), and one draw in forty gives less than #chk.audio.all.at("15").at(1). So more judges make the order safer, more than they make it better.

== Against private recordings

For five public sets we compare the order by the present key with the order by crowd distance on the same recordings (@private-table). The crowd is ahead on four of five sets. The mean advantage is #priv.mean_gain, and #priv1.mean_gain on the first half. The largest is on SPGISpeech; @matter explains it. With the original VoxPopuli key it is #priv.vox_original.gain.

The 42 models come from 19 families. If whole families are redrawn as well, the mean advantage is less certain, #chk.family_private#later. If every family of judges has one voice and the judged model's own has none, it is #chk.equal_judges#later. Anybody can test this further: the evidence holds predictions, made on 31 December 2026, of the private error rates of 52 models that have none yet#later.

#figure(
  table(
    columns: 5, align: (left, right, right, left, left),
    top, [Yardstick made from], [Key], [Crowd], [Crowd minus key (95%)], [First half], mid,
    ..priv.rows.pairs().map(((k, r)) => (k, r.key, r.crowd, r.gain, priv1.rows.at(k).gain)).flatten(), mid,
    [*Mean of the five gains*], [], [], [*#priv.mean_gain*], [#priv1.mean_gain], mid,
    [VoxPopuli, original], [#priv.vox_original.key], [#priv.vox_original.crowd], [#priv.vox_original.gain], [#priv1.vox_original.gain],
    [All five sets in one yardstick], [#priv.all_key], [#priv.all_crowd], [#priv.all_gain], [#priv1.all_gain], end,
  ),
  caption: [Rank correlation with the error rates of 42 models on the leaderboard's private recordings. Each row uses the same public recordings for both yardsticks. AMI is redrawn by speakers and Earnings-22 by blocks of a call.],
) <private-table>

== Where the crowd is no better <no-better>

#lead[Many sets together] One yardstick made of all five sets works as well with the keys as with the crowd (#priv.all_key and #priv.all_crowd). The errors of different keys cancel to some extent.

#lead[Other languages] In ten languages the leaderboard has two or three sets each. We wrote down the prediction that the crowd distance on one set foretells the order on another set better than the first set's key does#planned. It does not: #lang.crowd against #lang.key over #lang.pairs ordered pairs of sets, a difference of #lang.gain. We found no advantage, and the crowd needs no key for this.

#lead[The style of the crowd] The crowd rewards what is common. On the first half of VoxPopuli, Voxtral Mini Realtime and ARK-ASR 0.6B made 240 and 242 errors, but by crowd distance they take places 60 and 15, because fewer of the first one's errors are shared#later. This is the popularity effect that Aslam and Savell described @aslam. It also holds for habits. On SPGISpeech we chose seven judges that add many words and seven that add few, equally good otherwise. The two panels put the same 42 models in unrelated orders (#chk.style.spgi.mutual); on AMI the same test gives #chk.style.ami.mutual#later. So the distance to a crowd is a yardstick only while the crowd is mixed.

// ---------------------------------------------------------------- 6

= Where the recognizers contradict the key <contest>

== The key as a contestant

#figure(
  plot-places(con.rows), placement: auto,
  caption: [The place of each key among the recognizers by crowd distance, 0 for the best and 100 for the last. Filled marks are the second half, hollow marks the first; bars are 95% intervals of the second half. Carefully corrected texts land near 25 and not at 0, because the recognizers share some errors. The two VoxPopuli keys were a prediction, the other sets are descriptions#later.],
) <fig-places>

A key can take part in the contest. By crowd distance the corrected VoxPopuli key takes place #con.rows.at(2).places.at(1) of 123, and the original key place #con.rows.at(7).places.at(1) on the same recordings (@fig-places). Even a very good text does not take first place, because recognizers share errors that a human does not make: the two corrected keys are closer to the crowd than about three quarters of the recognizers. The keys of LibriSpeech, AMI and SPGISpeech stand near the middle, and GigaSpeech at place #con.rows.at(6).places.at(1) of 122.

The human correction would not do well as an entry either. Scored against the original VoxPopuli key it has #aud.perfect_error word errors, and #aud.beat of 122 recognizers beat it. They do so by writing some of the key's errors.

== What a human found there

#figure(
  table(
    columns: 5, align: (left, right, right, right, right),
    top, [], table.cell(colspan: 2)[Half of the crowd], table.cell(colspan: 2)[80% of the crowd], [Key], [Half 1], [Half 2], [Half 1], [Half 2 (95%)], mid,
    ..con.contradicted.map(r => (r.name, r.half.at(0), r.half.at(1), r.strong.at(0), [#r.strong.at(1) (#r.strong_range.at(1))])).flatten(), end,
  ),
  caption: [Contradicted places per 100 key words: at least the given share of the recognizers agrees on the same alternative. Neighboring changes count as one place, which may span several words. Differences of spelling that the scorer forgives are counted here.],
) <contradicted-table>

On the original VoxPopuli key half of the crowd contradicts #aud.flagged words with the same alternative. The human correctors changed #aud.right of them, #aud.precision, and in #aud.exact of all cases they chose exactly the crowd's words. Among the words of the key that the correctors changed, these places hold #aud.recall. Words that a key lacks altogether are harder to find: with them the share is #chk.recall_all.

== What sound alone says <ears>

GigaSpeech is the most contradicted key that nobody has corrected (@contradicted-table). Its test part was transcribed by professionals @gigaspeech. Nobody has listened to these places for us yet, and the crowd cannot be its own witness, because its members share training data and habits of writing.

So we asked five recognizers that cannot know the key#planned. They write letters, use no language model, and have learned to write only from read books (four of them, LibriSpeech @librispeech) or from telephone talk (one, Switchboard) @wav2vec @robust @hubert @data2vec. We call them the ears. As transcribers they are weak. But we ask them only one thing: which of two texts of a recording, which differ at one place, fits the sound better, by the likelihood over all alignments @ctc. The majority of the five decides. They and their relatives have no voice in the crowd here.

#figure(
  plot-ears(ear5.figure), placement: auto,
  caption: [What recognizers that cannot know the keys hear#planned. Gray: places where we know the answer. Blue: places where 80% of the crowd contradict the key; the new wording is the crowd's. Orange: changes that the arbiter of @learning made to the vote; the new wording is the arbiter's. Bars are 95% intervals. Four of the five ears have learned the style of the LibriSpeech key. Places with digits are left out.],
) <fig-ears>

On VoxPopuli we can check them (@fig-ears). Where the human correctors took the crowd's wording, the ears do so at #ear5.right.split(" ").first() of #ear5.counts.right places. Of wordings that 20 to 50% of the recognizers share but the corrected keys reject, they accept #ear5.wrong.split(" ").first().

At the places that 80% of the crowd contradict, the ears side with the crowd at #ear5.vox.strong for the original VoxPopuli key, #ear5.giga.strong for GigaSpeech, #ear5.spgi.strong for SPGISpeech and #ear5.ami.strong for AMI. So habits of writing are not the main reason why the crowd contradicts these keys: recognizers without those habits hear the same words. On GigaSpeech they agree less often than on VoxPopuli, and where only 50 to 65% of the crowd agree, their support falls to #ear5.giga.weak. We had planned to compute from this how many places of the key are wrong. We do not, because the ears err more where the crowd errs: at the #ear5.counts.kept places where the human correctors kept the key against half of the crowd, the ears still follow the crowd in #ear5.kept.split(" ").first(). How many of these places are errors of the key can only be settled by listening.

#lead[Two controls] We played the recordings backwards to the ears#planned. Between two exchanged words they then choose by chance (#ear5.turned.low to #ear5.turned.high on the six sets), and if a word is added or missing they take the shorter text in #ear5.turned.shorter of the cases. So exchanged words are the cleanest comparison. There the ears side with the crowd at #ear5.giga.strong_other of the places that 80% contradict on GigaSpeech. Then we took places that hardly anybody doubts: at least 80% of the crowd has the key's wording, and one rival has 5 to 20%#later. On VoxPopuli the ears prefer the key's wording at #ear5.control.vox.share of these places, but on GigaSpeech only at #ear5.control.giga.share, much less than the #(88)% that we had expected. They hear GigaSpeech worse. So their lower agreement with the crowd there does not show that its key is better than that of the parliament.

== Repairing it

If every place that half of the crowd contradicts takes the crowd's words, the wrong words of the original VoxPopuli key fall from #con.repaired.second.original.wrong to #con.repaired.second.at("50%").wrong. The repaired key orders the 99 models with a correlation of #chk.repair.second.at("50") instead of #chk.repair.second.original#later. A careful repair does not suffice. If only the places go that 80% contradict, the wrong words still fall to #con.repaired.second.at("80%").wrong, but the correlation stays at #chk.repair.second.at("80"). The errors that destroy an order are the ones that many recognizers have learned, and there the crowd is divided.

A repair of this kind is a list for a listener and not a new key. It moves every key toward the crowd, a good one too: on the corrected VoxPopuli key it lowers the median error rate by #chk.flatter.vox points#later.

// ---------------------------------------------------------------- 7

= Which errors matter <matter>

== The amount of errors is not the point

#figure(
  plot-level(n.level.rows), placement: auto,
  caption: [How far a key is from its version repaired by the crowd, and how well the key orders 42 recognizers (25 on LibriSpeech), as rank correlation with the private error rates. Circles are keys. A thin line connects each to the crowd distance on the same recordings. Both halves are shown#later.],
) <fig-level>

The repair changes #lev.gigaspeech.second.level of the words of the GigaSpeech key and #lev.voxpopuli_original.second.level of the original VoxPopuli key. By this measure they are equally bad. Yet the first gives the best order of all sets, #lev.gigaspeech.second.key against the private scores, and the second the worst, #lev.voxpopuli_original.second.key (@fig-level)#later. The SPGISpeech key changes by only #lev.spgispeech.second.level, and its order is poor too, #lev.spgispeech.second.key.

== A rule

Let $e$ be the error rate of a recognizer by a correct key and $k$ that of the flawed key. Where the flawed key is wrong, a recognizer that writes the right words is charged an error. Two things reduce the charge. If the recognizer writes the key's error, it pays nothing for it. If it makes a different error of its own there, it pays once and not twice. Call the sum of both reductions the _credit_ $b$. If all three texts are aligned word by word and all rates share one denominator, the published score is
$ y = e + k - b. $
This is the bias that Benjelloun derived for classifiers @benjelloun. For real transcripts the best alignment differs from text to text, which leaves a small rest; on VoxPopuli its standard deviation is #chk.credit.rest points. The level $k$ is the same for everybody. Only differences in credit can change the order. With
$ L = "SD"(b) / "SD"(e), quad B = "Cov"(e, b) / "Var"(e), quad r(e, y) = (1 - B) / sqrt(1 + L^2 - 2 B), $
where the spreads are taken over the recognizers, $r$ is the ordinary correlation of the two error rates. For rank correlations we convert it as if both rates were normally distributed. A key orders well if the credit varies little compared with the errors.

We tested the rule with damage of known kind. Scattering 6% wrong words at random over the corrected VoxPopuli key leaves the order of the 61 better models as it was (#cred.random). The real errors of the original key, about as many, turn it into #cred.observed. The rule, with $L = #cred.L_first$ and $B = #cred.B_first$ from the first half, had predicted #cred.predicted. With so few recordings its inputs are not sharp: those of the second half, $L = #cred.L.split(" ").first()$ and $B = #cred.B.split(" ").first()$, would give #chk.credit.second_formula#later. What is certain is that the credit varies more than the errors do.

More recordings do not help. They shrink the noise of sampling, but an average difference in credit stays.

== Three kinds of keys

#lead[Errors that cost everybody the same] On GigaSpeech the credit varies little ($L = #lev.gigaspeech.second.L$, with the repaired key as a stand-in for a correct one#later), and the order survives. The level does not. Hojo ASR V1, the best single model by this key, has #chk.hojo.original% errors and #chk.hojo.repaired% against the repaired key#later. Part of such a drop comes from the repair itself. The median model gains #chk.flatter.giga points on GigaSpeech and #chk.flatter.vox on the corrected VoxPopuli key.

#lead[Errors that some models share] On the original VoxPopuli key the credit varies more than the errors ($L = #cred.L.split(" ").first()$). Some recognizers write the edited record of the parliament, others what was said. On the #chk.cohere.of places of the second half where at least 80% of the models outside its family contradict this key, Cohere Transcribe 03-2026 writes the key's words #chk.cohere.share of the time, the median model #chk.cohere.median#later. On GigaSpeech Hojo ASR V1 does so in #wri.hojo.share of the places, the median model in #wri.hojo.median. It has the lowest error rate of all single models there and takes place #wri.hojo.by_crowd by crowd distance. Such a rate says that a model matches the key where its peers do not. It does not say why: ordinary training data of the same kind, a shared style and real hearing of an unclear word are all enough. Over six original keys the rate correlates with the places that a model gains under the key, #wri.rank_gain at the median. As a habit of a model it carries over from set to set only weakly (#wri.between_sets).

#figure(
  plot-spgi(wri.spgi_points, wri.spgi_twins), placement: auto,
  caption: [SPGISpeech, second half. Recognizers on the right add words that the key does not have, and pay for them. The two squares are two versions of one network, trained without and with SPGISpeech#later.],
) <fig-spgi>

#lead[An editing style] The key of SPGISpeech is an edited text; its makers describe a style guide that leaves out fillers and stutters @spgi2. The crowd does not contradict this with one voice, because recognizers are divided: the median model adds #chk.spgi_added.median words per 100, one in ten less than #chk.spgi_added.low and one in ten more than #chk.spgi_added.high (@fig-spgi). On the first half, 89% of the additional words of the 15 models that add most, compared with other good models, are repeated words and two-word phrases such as "you know"#later. Where half of the crowd has words that the key lacks, the ears hear them at #ear5.spgi_lacks.share of #ear5.spgi_lacks.n places#planned. If added words are left out of the count, the agreement with the private scores rises from #lev.spgispeech.second.key to #lev.spgispeech.second.no_added on the second half and from #lev.spgispeech.first.key to #lev.spgispeech.first.no_added on the first#later. The crowd reaches #lev.spgispeech.second.crowd and #lev.spgispeech.first.crowd.

One pair of models shows how much such a style can matter. Granite Speech 5.0 470M exists in two versions; one was also trained with SPGISpeech and GigaSpeech. On SPGISpeech it takes place #wri.twins.spgi.at(1).by_key by the key, and the other version place #wri.twins.spgi.at(0).by_key of 121. On GigaSpeech they take places #wri.twins.giga.at(1).by_key and #wri.twins.giga.at(0).by_key, and on LibriSpeech, which both have learned, they are at most seven places apart#later.

// ---------------------------------------------------------------- 8

= What to do with it <use>

#lead[If you own a benchmark] Publish the transcripts of all entries, as the leaderboard does. Show the crowd distance beside the error rate. A large gap between the two places of a model deserves a look at the places where they part. Have people listen again where half of the recognizers agree on the same alternative; on VoxPopuli that is about four places in 100 words. Do not replace the key by the crowd's words without a listener. Count added words apart, or say in the name of the set whether its key is edited. Keep private recordings.

#lead[If you build recognizers] Do not choose a model or a vote with a key that the crowd contradicts. An improvement that shows in the error rate and not in the distance to other good recognizers may be a habit of the key. Test this before you call it progress.

#lead[If you have recordings and no transcripts] Run a few recognizers and take the one closest to the others, as Raj et al. proposed for pairs @raj. We drew five of 60 good models at random, many times, and looked only at their transcripts of one set#later. The one closest to the other four made #cho.second.at("5").closest points more errors than the best of the five; a random one #cho.second.at("5").random more. The one with the best results on the other four sets made #cho.second.at("5").public more. So on these sets a look at the recordings themselves was worth as much as a public ranking. Choosing by the original VoxPopuli key cost #cho.second.at("5").vox_key points on that set.

#lead[The tool] `answer_key.py` @tool ranks recognizers without a key, gives a key its place, lists the contradicted places, measures the credit and writes a repaired key. It needs only the transcripts. 

// ---------------------------------------------------------------- 9

= Limits

- The yardstick on VoxPopuli and Earnings-22 is one correction, by people whose method is only partly documented. The private scores support the same conclusion but cover 42 models.
- The arbiter, the ears and everything with a mark were studied after the second half had been read for the predictions. They are planned measurements on known recordings, not new test sets.
- For GigaSpeech, AMI, LibriSpeech and SPGISpeech no human has checked the contradicted places for us. A blind listening test is prepared.
- The crowd shares training data and errors. It cannot see an error that most recognizers make, and it cannot tell a rare good recognizer from a rare bad one.
- Agreement is not a general recipe. On the question benchmark MMLU, with the human corrections of MMLU-Redux @redux, the answers of 79 language models agree on the same wrong option so often that only #chk.mmlu.precision of the contradicted answers are errors of the key, and the official key orders the models better (#chk.mmlu.key) than their mean agreement does (#chk.mmlu.crowd)#planned. The rule of @matter holds there as well: the credit varies only #chk.mmlu.L times as much as the errors, and the order survives.
- Earnings-22 has three calls and AMI two meeting series in each half. Their intervals describe these recordings and not all calls or meetings.
- The public transcripts were made by the entrants' or the leaderboard's programs, and we have not run the models again. Cohere Transcribe 2.0 itself has no public transcripts; a version by Milk Labs that votes among samples of its own output stands for it. Its makers ask readers to treat its public scores as seen during development.

= Conclusion

A leaderboard is a measurement, and its key is part of the instrument. A flawed key can hide three years of progress, and a program without ears can win if it learns whom the key agrees with. With the transcripts of many recognizers the instrument can be checked, without listening to everything again. The check gives three answers: which places of a key to look at, whether the errors there change the order, and what the order would be without a key. Of the seven public English sets, one key ordered good recognizers no better than chance (the original one of VoxPopuli, which the leaderboard has replaced since), one rewards an editing style, and one that looks as bad as the first orders them well.

#lead[Material] Protocol, evidence and the numbers of every recognizer are in the repository @record. We cannot publish texts of GigaSpeech and SPGISpeech; for these sets we give counts only.

#lead[Use of language models] Language models wrote most programs of this study and drafted this text. People decided the questions, the limits and what is claimed. _To be confirmed by the authors._

#bibliography("refs.bib", title: "References", style: "ieee")

// ---------------------------------------------------------------- appendix

#counter(heading).update(0)
#set heading(numbering: "A.1", supplement: [Appendix])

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
    [B4], [At least 30 models beat the human correction under the original key], [#aud.beat], yes,
    [C1], [61 models: $L > 1$, official order against the correction below 0.30, random damage of 6% above 0.95], [#cred.L\; #cred.observed\; #cred.random], yes,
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

= How far votes go <votes>

#figure(
  plot-votes(vot, (k7: arb.few.k7.point, plus1: arb.few.plus1.point)), placement: auto,
  caption: [Mean word error rate on AMI, corrected Earnings-22, GigaSpeech, SPGISpeech and corrected VoxPopuli, second half, against the total number of parameters. Gray: 94 single models. Blue: equal votes of three, five or seven of them, frozen on the first half. Orange: published ensembles. Green: the arbiter of @learning, which has learned from half of the keys.],
) <fig-votes>

An equal vote takes the transcript of one recognizer and changes a place if more of the others have another wording there than have its own. No recognizer has a weight, and nothing is trained. On the first half we searched all 402,132 votes of three models and many of five and seven. Six votes were frozen (@fig-votes).

- Three models with 5.0 billion parameters together make #vot.committees.at(4).rate% errors, against #vot.best_single.error% for the best single model, which is one of them. The difference is #vot.third.D1 points.
- Three models with permissive licences and 1.9 billion parameters beat their strongest member, with a difference of #vot.third.D2. Five such models with 2.9 billion were to beat the best single model as well. This failed, with #vot.third.D3.
- The best published ensemble with public transcripts, AISpeech pro, has 20.4 billion parameters and #vot.ensembles.at(0).rate%. The vote of three stays within the 0.15 points that we had set as a limit, but it is clearly behind, by #vot.third.D4. A vote of seven with 9.1 billion has #vot.committees.at(5).rate%.

#lead[Why votes stop helping] Recognizers fail on the same words. On corrected VoxPopuli the vote of all 122 models is worth #vot.voters independent voters with their error rates. Errors correlate more within a family of related models than between families.

#lead[The third voter] Beside two fixed recognizers we compared two candidates for the deciding vote. On the first half Moonshine streaming small, with 140 million parameters and more errors alone, helped more than Qwen3-ASR with 2 billion. On the second half this failed, with a difference of #vot.third.E1 points. The small model does help. It lowers the errors of the first recognizer by #vot.third.E2.replace("+", "") points.

#lead[A vote that listens] We let the five ears of @ears decide close votes of the seven, with one weight for all sets#planned. On the first half the best weight gained #hear.gain points, less than the limit of 0.05 that the plan had set, and more weight for the ears made the vote worse. So we stopped and did not read the second half. Weak ears can test a text, but they cannot improve seven strong recognizers.

#lead[Votes follow the key] Votes strengthen what recognizers share. On the first half a vote chosen with the original VoxPopuli key beat every single model under that key and lost to the best one under the corrected key. The second part repeats: it stays #vot.wrong_key.corrected points behind. The first does not. It no longer beats that key's best model, with a difference of #vot.wrong_key.original.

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
  caption: [Public sets in other languages: number of single models, best and median error rate in percent (characters for Chinese and Korean), place of the key among the models by crowd distance, and contradicted places per 100 words at the level of 80%. The crowd is smaller and less varied here than in English; one family gives up to half of the models (8 of 15 in Urdu). Exploratory apart from the test in @no-better.],
) <language-table>

= Checks after the reviews <checks>

Four reviews of an earlier draft asked for these. All were computed after both halves were open.

#figure(
  table(
    columns: (1fr, auto), align: (left, left), top, [Question], [Second half], mid,
    [VoxPopuli, one of the two runs of the same model left out: original key, crowd], [#chk.duplicate.at("VoxPopuli, key")\; #chk.duplicate.at("VoxPopuli, crowd")],
    [Private scores, that run left out and its score given to the other: mean gain], [#chk.duplicate.at("private scores, mean gain")],
    [VoxPopuli, one random model from each family (31): original key, crowd], [#chk.one_entrant.key\; #chk.one_entrant.crowd],
    [Private scores, whole families of judged models redrawn: mean gain], [#chk.family_private],
    [Private scores, one voice for every other family of judges: mean gain], [#chk.equal_judges],
    [Habits (C2, C3) without speeches that occur in the other first half], [#chk.overlap.C2\; #chk.overlap.C3],
    [Judges that add many words against judges that add few, equally good: correlation of their two orders on SPGISpeech and on AMI], [#chk.style.spgi.mutual\; #chk.style.ami.mutual],
    [Judges and minutes on VoxPopuli, median and lowest 2.5%: five judges with 7, 15 and 30 minutes], [#chk.audio.five.at("7").join(", ")\; #chk.audio.five.at("15").join(", ")\; #chk.audio.five.at("30").join(", ")],
    [The same with all judges], [#chk.audio.all.at("7").join(", ")\; #chk.audio.all.at("15").join(", ")\; #chk.audio.all.at("30").join(", ")], end,
  ),
  caption: [Rank correlations, or gains in rank correlation of the crowd over the key.],
) <checks-table>

