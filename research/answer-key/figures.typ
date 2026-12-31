// The figures of the paper and of the post, drawn from numbers.json without packages.

#let blue = rgb("#1f5fa8")
#let orange = rgb("#c4560f")
#let purple = rgb("#7a3b9a")
#let green = rgb("#4f8a3c")
#let gray = luma(110)
#let place-at = place.with(std.top + left)
#let dot(x, y, r, fill: none, stroke: none) = place-at(dx: x - r, dy: y - r, circle(radius: r, fill: fill, stroke: stroke))
#let square-mark(x, y, r, fill: none, stroke: none) = place-at(dx: x - r, dy: y - r, rect(width: 2 * r, height: 2 * r, fill: fill, stroke: stroke))
#let label(x, y, body, w: 60pt, at: center, size: 8pt, fill: black) = place-at(dx: x, dy: y, box(width: w, align(at, text(size, fill: fill, hyphenate: false, { set par(justify: false, leading: 0.45em); body }))))
#let seg(x1, y1, x2, y2, stroke: 0.5pt) = place-at(line(start: (x1, y1), end: (x2, y2), stroke: stroke))
#let canvas(w, h, body) = box(width: w, height: h, body)
#let upright(x, y, w, body) = place-at(dx: x - w / 2, dy: y - 5pt, rotate(-90deg, box(width: w, align(center, text(8.5pt, body)))))
#let grid-line = 0.3pt + luma(225)

// An x-y frame: origin (x0, y0) is the upper left corner, w by h; xs and ys are (from, to); ticks are lists of values.
#let frame(x0, y0, w, h, xs, ys, xt, yt, xl, yl, digits: 0) = {
  let px(v) = x0 + (v - xs.at(0)) / (xs.at(1) - xs.at(0)) * w
  let py(v) = y0 + (ys.at(1) - v) / (ys.at(1) - ys.at(0)) * h
  let show-value(v) = str(calc.round(v, digits: 2)).replace("-", "−")
  for v in yt { seg(x0, py(v), x0 + w, py(v), stroke: grid-line); label(x0 - 34pt, py(v) - 4.5pt, show-value(v), w: 30pt, at: right) }
  for v in xt { seg(px(v), y0 + h, px(v), y0 + h + 3pt); label(px(v) - 15pt, y0 + h + 5pt, show-value(v), w: 30pt) }
  seg(x0, y0 + h, x0 + w, y0 + h)
  seg(x0, y0, x0, y0 + h)
  label(x0 - 10pt, y0 + h + 17pt, xl, w: w + 20pt, size: 8.5pt)
  upright(x0 - 30pt, y0 + h / 2, h + 20pt, yl)
}

// 1. Three yardsticks against the correction, for the accurate recognizers. Points: original key, correction, crowd distance, distance to the text of five.
#let plot-vox(points, heads) = {
  let (w, h, y0) = (118pt, 150pt, 28pt)
  let ys = (1, 5.7)
  let panel(x0, col, xs, xt, xl, head, rho, paint, first) = {
    frame(x0, y0, w, h, xs, ys, xt, if first { (1, 2, 3, 4, 5) } else { () }, xl, if first { [Word errors by the human correction, %] } else { [] })
    if not first { for v in (1, 2, 3, 4, 5) { let y = y0 + (ys.at(1) - v) / (ys.at(1) - ys.at(0)) * h; seg(x0, y, x0 + w, y, stroke: grid-line) } }
    label(x0 - 10pt, 0pt, [*#head* \ rank correlation #rho], w: w + 20pt, size: 8.8pt, fill: paint)
    for p in points { let v = p.at(col); if v <= xs.at(1) { dot(x0 + (v - xs.at(0)) / (xs.at(1) - xs.at(0)) * w, y0 + (ys.at(1) - p.at(1)) / (ys.at(1) - ys.at(0)) * h, 1.9pt, fill: paint.transparentize(60%), stroke: 0.4pt + paint) } }
  }
  canvas(448pt, h + 58pt, {
    panel(38pt, 0, (4.2, 9.5), (5, 7, 9), [Word errors by the original key, %], [Original key], heads.at(0), orange, true)
    panel(182pt, 2, (3.5, 7.3), (4, 5, 6, 7), [Mean distance to all others, %], [No key: the crowd], heads.at(1), blue, false)
    panel(326pt, 3, (0.5, 4.9), (1, 2, 3, 4), [Distance to their text, %], [No key: a vote of five], heads.at(2), blue, false)
  })
}

// 2. The place of every key.
#let plot-places(rows) = {
  let (x0, w, row) = (118pt, 250pt, 17pt)
  let px(v) = x0 + v / 100 * w
  let h = rows.len() * row
  let share(place, of) = 100 * (place - 1) / (of - 1)
  canvas(448pt, h + 40pt, {
    for v in (0, 25, 50, 75, 100) { seg(px(v), 0pt, px(v), h + 3pt, stroke: grid-line); label(px(v) - 15pt, h + 6pt, str(v), w: 30pt) }
    label(x0 - 20pt, h + 19pt, [Share of the recognizers that are closer to the crowd than the key, %], w: w + 40pt, size: 8.5pt)
    for (i, r) in rows.enumerate() {
      let y = 9pt + i * row
      let paint = if "original" in r.name { orange } else if "corrected" in r.name { green } else { blue }
      label(0pt, y - 5pt, r.name, w: x0 - 8pt, at: right, size: 8.6pt)
      let ends = r.intervals.at(1).map(p => px(share(p, r.of)))
      seg(ends.at(0), y, ends.at(1), y, stroke: 1.2pt + paint)
      dot(px(share(r.places.at(0), r.of)), y, 2.8pt, fill: white, stroke: 0.8pt + paint)
      dot(px(share(r.places.at(1), r.of)), y, 3pt, fill: paint)
      label(x0 + w + 10pt, y - 5pt, [place #r.places.at(1) of #r.of], w: 70pt, at: left, size: 8.2pt, fill: paint)
    }
  })
}

// 3. The amount of contradicted words against the order.
#let plot-level(rows) = {
  let (x0, y0, w, h) = (38pt, 6pt, 270pt, 165pt)
  let (xs, ys) = ((0, 6.6), (0.25, 1.0))
  let px(v) = x0 + (v - xs.at(0)) / (xs.at(1) - xs.at(0)) * w
  let py(v) = y0 + (ys.at(1) - v) / (ys.at(1) - ys.at(0)) * h
  let paint(name) = if name == "VoxPopuli, original" { orange } else if name == "GigaSpeech" { blue } else if name == "SPGISpeech" { purple } else { luma(95) }
  let at = ("LibriSpeech clean": (-29pt, -29pt), "LibriSpeech other": (6pt, -9pt), "AMI": (7pt, -4pt), "GigaSpeech": (-50pt, -5pt), "SPGISpeech": (6pt, 2pt), "Earnings22, corrected": (-34pt, -17pt), "VoxPopuli, corrected": (7pt, -9pt), "VoxPopuli, original": (-44pt, 8pt))
  canvas(448pt, h + 42pt, {
    frame(x0, y0, w, h, xs, ys, (0, 1, 2, 3, 4, 5, 6), (0.4, 0.6, 0.8, 1.0), [Words changed when the crowd repairs the key, per 100 words], [Agreement with private scores])
    for r in rows {
      let p = paint(r.name)
      seg(px(r.level), py(r.key), px(r.level), py(r.crowd), stroke: 0.6pt + p.lighten(35%))
      seg(px(r.level) - 2.5pt, py(r.crowd), px(r.level) + 2.5pt, py(r.crowd), stroke: 1pt + p)
      dot(px(r.level), py(r.key), 3pt, fill: if r.half == "second" { p } else { white }, stroke: 0.8pt + p)
    }
    for r in rows.filter(r => r.half == "second") {
      let (dx, dy) = at.at(r.name)
      label(px(r.level) + dx, py(r.key) + dy, if r.name == "LibriSpeech clean" [LibriSpeech \ clean] else { r.name }, w: 100pt, at: left, size: 8pt, fill: paint(r.name))
    }
    let x = 326pt
    dot(x, 14pt, 3pt, fill: gray); label(x + 7pt, 9pt, [key, second half], w: 110pt, at: left)
    dot(x, 27pt, 3pt, fill: white, stroke: 0.8pt + gray); label(x + 7pt, 22pt, [key, first half], w: 110pt, at: left)
    seg(x - 2.5pt, 40pt, x + 2.5pt, 40pt, stroke: 1pt + gray); label(x + 7pt, 35pt, [crowd distance on the same recordings], w: 112pt, at: left)
    label(x - 4pt, 66pt, [*Similar repairs, different agreement:* GigaSpeech and the original key of VoxPopuli], w: 122pt, at: left, size: 8.6pt)
  })
}

// 4. SPGISpeech: added words against the other errors.
#let plot-spgi(points, twins) = {
  let (x0, y0, w, h) = (38pt, 6pt, 270pt, 150pt)
  let (xs, ys) = ((0, 2.05), (1.2, 3.2))
  let px(v) = x0 + (v - xs.at(0)) / (xs.at(1) - xs.at(0)) * w
  let py(v) = y0 + (ys.at(1) - v) / (ys.at(1) - ys.at(0)) * h
  canvas(448pt, h + 42pt, {
    frame(x0, y0, w, h, xs, ys, (0, 0.5, 1.0, 1.5, 2.0), (1.5, 2, 2.5, 3), [Added words per 100 key words], [Wrong and dropped words])
    for p in points { if p.at(1) <= xs.at(1) and p.at(0) <= ys.at(1) { dot(px(p.at(1)), py(p.at(0)), 2.2pt, fill: purple.transparentize(60%), stroke: 0.5pt + purple) } }
    let at(t) = (px(t.at(2)), py(t.at(0) + t.at(1)))
    let (a, b) = (at(twins.at(0)), at(twins.at(1)))
    seg(a.at(0), a.at(1), b.at(0), b.at(1), stroke: (paint: black, thickness: 0.7pt, dash: "dashed"))
    square-mark(a.at(0), a.at(1), 3.4pt, fill: white, stroke: 1.1pt + black)
    square-mark(b.at(0), b.at(1), 3.4pt, fill: black)
    let x = 326pt
    square-mark(x, 14pt, 3.2pt, fill: white, stroke: 1.1pt + black); label(x + 8pt, 9pt, [Granite 470M, not trained on this corpus: #calc.round(twins.at(0).at(3), digits: 1)% errors], w: 112pt, at: left)
    square-mark(x, 45pt, 3.2pt, fill: black); label(x + 8pt, 40pt, [the same, trained on it: #calc.round(twins.at(1).at(3), digits: 1)%], w: 112pt, at: left)
    dot(x, 72pt, 2.4pt, fill: purple.transparentize(60%), stroke: 0.5pt + purple); label(x + 8pt, 67pt, [all other recognizers in this range], w: 112pt, at: left)
  })
}

#let arrow(x1, y1, x2, y2, paint: black, gap: 5pt) = {
  let (dx, dy) = ((x2 - x1) / 1pt, (y2 - y1) / 1pt)
  let l = calc.sqrt(dx * dx + dy * dy)
  let (ux, uy) = (dx / l, dy / l)
  let (a, b) = (x2 - ux * gap, y2 - uy * gap)
  seg(x1 + ux * gap, y1 + uy * gap, a - ux * 4pt, b - uy * 4pt, stroke: 1pt + paint)
  place-at(polygon(fill: paint, (a, b), (a - ux * 6pt - uy * 2.6pt, b - uy * 6pt + ux * 2.6pt), (a - ux * 6pt + uy * 2.6pt, b - uy * 6pt - ux * 2.6pt)))
}

// 4c. Two careful transcripts of the same recordings: each circle is a recognizer, each arrow one switch from verbatim to edited text.
#let plot-two(points, switches) = {
  let (x0, y0, w, h) = (38pt, 6pt, 250pt, 175pt)
  let (xs, ys) = ((7, 16), (7, 14))
  let px(v) = x0 + (v - xs.at(0)) / (xs.at(1) - xs.at(0)) * w
  let py(v) = y0 + (ys.at(1) - v) / (ys.at(1) - ys.at(0)) * h
  let names = ("OpenWhispr-ribbon-1": [Ribbon 1], "qvac-TranscribePsy2-0.6B": [TranscribePsy2 0.6B], "FluidVoice-Labs-fluid-speech-pro": [Fluid Speech Pro])
  let paints = (orange, blue, purple)
  canvas(448pt, h + 42pt, {
    frame(x0, y0, w, h, xs, ys, (8, 10, 12, 14, 16), (8, 10, 12, 14), [Word errors by the edited transcript, %], [Word errors by the verbatim one, %])
    for p in points { if p.at(0) <= xs.at(1) and p.at(1) <= ys.at(1) { dot(px(p.at(0)), py(p.at(1)), 2.2pt, fill: gray.transparentize(65%), stroke: 0.4pt + gray) } }
    for (i, (run, v)) in switches.pairs().enumerate() {
      let paint = paints.at(i)
      let (a, b) = ((float(v.nonverbatim.modes.at(0)), float(v.verbatim.modes.at(0))), (float(v.nonverbatim.modes.at(1)), float(v.verbatim.modes.at(1))))
      dot(px(a.at(0)), py(a.at(1)), 2.6pt, fill: white, stroke: 1pt + paint)
      dot(px(b.at(0)), py(b.at(1)), 2.6pt, fill: paint)
      arrow(px(a.at(0)), py(a.at(1)), px(b.at(0)), py(b.at(1)), paint: paint, gap: 3.4pt)
      let y = y0 + 20pt + i * 52pt
      label(x0 + w + 16pt, y, [*#names.at(run)*, edited mode on \ by the edited transcript: place #v.nonverbatim.places.at(0) to #v.nonverbatim.places.at(1) \ by the verbatim one: place #v.verbatim.places.at(0) to #v.verbatim.places.at(1)], w: 150pt, at: left, size: 8pt, fill: paint)
    }
  })
}

// 4b. The arbiter on VoxPopuli: the same clips, two keys to learn from.
#let plot-arbiter(points, a) = {
  let (x0, y0, w, h) = (38pt, 6pt, 290pt, 170pt)
  let (xs, ys) = ((3.9, 9.5), (1, 5.7))
  let px(v) = x0 + (v - xs.at(0)) / (xs.at(1) - xs.at(0)) * w
  let py(v) = y0 + (ys.at(1) - v) / (ys.at(1) - ys.at(0)) * h
  let at(k) = (px(a.at(k).original.point), py(a.at(k).present.point))
  canvas(448pt, h + 42pt, {
    frame(x0, y0, w, h, xs, ys, (4, 5, 6, 7, 8, 9), (1, 2, 3, 4, 5), [Word errors by the original key, %], [Word errors by the human correction, %])
    for p in points { if p.at(0) <= xs.at(1) { dot(px(p.at(0)), py(p.at(2)), 2pt, stroke: 0.6pt + luma(150)) } }
    let (s, o, t) = (at("start"), at("ORIGINAL"), at("OWN"))
    arrow(s.at(0), s.at(1), o.at(0), o.at(1), paint: orange)
    dot(..s, 3.6pt, fill: blue)
    dot(..o, 3.6pt, fill: orange)
    dot(..t, 3.6pt, fill: green)
    label(o.at(0) - 8pt, o.at(1) - 16pt, [*first*], w: 40pt, at: left, fill: orange)
    let x = 340pt
    dot(x, 14pt, 3.4pt, fill: blue); label(x + 8pt, 9pt, [equal vote of seven], w: 100pt, at: left)
    dot(x, 30pt, 3.4pt, fill: orange); label(x + 8pt, 25pt, [arbiter trained on the original key: place #a.ORIGINAL.original.place of #a.ORIGINAL.original.of by that key, place #a.ORIGINAL.present.place by the correction], w: 100pt, at: left)
    dot(x, 74pt, 3.4pt, fill: green); label(x + 8pt, 69pt, [arbiter trained on the corrected key: place #a.OWN.original.place and place #a.OWN.present.place], w: 100pt, at: left)
    dot(x, 109pt, 2pt, stroke: 0.6pt + luma(150)); label(x + 8pt, 104pt, [the 99 accurate recognizers], w: 100pt, at: left)
  })
}

// 5. Votes against size. The horizontal axis is logarithmic.
#let plot-votes(v, few) = {
  let (x0, y0, w, h) = (38pt, 6pt, 380pt, 165pt)
  let (xs, ys) = ((0.09, 130), (3.1, 6.0))
  let px(b) = x0 + (calc.log(b) - calc.log(xs.at(0))) / (calc.log(xs.at(1)) - calc.log(xs.at(0))) * w
  let py(e) = y0 + (ys.at(1) - e) / (ys.at(1) - ys.at(0)) * h
  canvas(448pt, h + 42pt, {
    for e in (3.5, 4, 4.5, 5, 5.5, 6) { seg(x0, py(e), x0 + w, py(e), stroke: grid-line); label(x0 - 34pt, py(e) - 4.5pt, str(e), w: 30pt, at: right) }
    for b in (0.1, 0.3, 1, 3, 10, 30, 100) { seg(px(b), y0 + h, px(b), y0 + h + 3pt); label(px(b) - 15pt, y0 + h + 5pt, str(b), w: 30pt) }
    seg(x0, y0 + h, x0 + w, y0 + h); seg(x0, y0, x0, y0 + h)
    label(x0, y0 + h + 17pt, [Parameters of all members together, billions], w: w, size: 8.5pt)
    upright(x0 - 30pt, y0 + h / 2, h + 20pt, [Mean word errors, %])
    for (b, e) in v.singles { if e <= ys.at(1) and b >= xs.at(0) { dot(px(b), py(e), 2pt, stroke: 0.6pt + luma(140)) } }
    let line-points = v.committees.map(c => (px(c.size), py(c.error)))
    for i in range(line-points.len() - 1) { seg(..line-points.at(i), ..line-points.at(i + 1), stroke: 0.8pt + blue) }
    for c in v.committees { dot(px(c.size), py(c.error), 3.2pt, fill: blue); label(px(c.size) - 20pt, py(c.error) - 13pt, [#c.n], w: 40pt, size: 7.6pt, fill: blue) }
    for (k, f) in few { square-mark(px(f.at(0)), py(f.at(1)), 3pt, fill: green) }
    label(px(few.k7.at(0)) - 98pt, py(few.k7.at(1)) - 1pt, [arbiter with the same seven], w: 94pt, at: right, fill: green)
    label(px(few.plus1.at(0)) + 6pt, py(few.plus1.at(1)) - 5pt, [and one more for each set], w: 110pt, at: left, fill: green)
    for e in v.ensembles { dot(px(e.size), py(e.error), 3.2pt, fill: orange) }
    let e = v.ensembles
    label(px(e.at(0).size) + 6pt, py(e.at(0).error) - 2pt, e.at(0).name, w: 80pt, at: left, fill: orange)
    label(px(e.at(1).size) - 12pt, py(e.at(1).error) - 13pt, e.at(1).name, w: 80pt, at: left, fill: orange)
    label(px(e.at(2).size) - 60pt, py(e.at(2).error) - 5pt, e.at(2).name, w: 54pt, at: right, fill: orange)
    label(px(0.3), py(3.98), [votes of 3, 5 or 7], w: 80pt, at: left, fill: blue)
  })
}

// 6. What recognizers trained on other texts say: groups of rows with a share, its interval and a number of places.
#let plot-ears(groups) = {
  let (x0, w, row, gap) = (226pt, 150pt, 14.5pt, 19pt)
  let px(v) = x0 + v / 100 * w
  let paints = (known: gray, places: blue, changes: orange)
  let h = groups.map(g => gap + g.rows.len() * row).sum()
  canvas(448pt, h + 40pt, {
    for v in (0, 25, 50, 75, 100) { seg(px(v), 0pt, px(v), h + 3pt, stroke: if v == 50 { 0.6pt + luma(170) } else { grid-line }); label(px(v) - 15pt, h + 6pt, str(v), w: 30pt) }
    label(x0 - 60pt, h + 19pt, [Places where most of the ears prefer the other wording, %], w: w + 120pt, size: 8.5pt)
    let y = 0pt
    for g in groups {
      let paint = paints.at(g.kind)
      label(0pt, y + 4pt, [*#g.title*], w: x0 - 8pt, at: left, size: 8.6pt, fill: paint)
      y += gap
      for r in g.rows {
        label(8pt, y - 1pt, r.name, w: x0 - 16pt, at: right, size: 8.4pt)
        seg(px(r.low), y + 4pt, px(r.high), y + 4pt, stroke: 1.2pt + paint)
        dot(px(r.share), y + 4pt, 3pt, fill: paint)
        label(x0 + w + 10pt, y - 1pt, [#calc.round(r.share)% of #r.n], w: 66pt, at: left, size: 8.2pt, fill: paint)
        y += row
      }
    }
  })
}

// 0. Progress over the years by three yardsticks. Points: month, original key, correction, distance to the models of 2023.
#let vox-panels = (
  (ys: (0, 9), yt: (0, 2, 4, 6, 8), paint: orange, head: [*By the original key*], yl: [Word errors, %]),
  (ys: (0, 9), yt: (0, 2, 4, 6, 8), paint: green, head: [*By the human correction*], yl: none),
  (ys: (5, 14), yt: (6, 8, 10, 12, 14), paint: blue, head: [*Distance to models up to 2023*], yl: [Words that differ, %]),
)
#let euro-panels = (
  (ys: (0, 18), yt: (0, 4, 8, 12, 16), paint: orange, head: [*By the official text*], yl: [Word errors, %]),
  (ys: (0, 18), yt: (0, 4, 8, 12, 16), paint: green, head: [*By the verbatim text*], yl: none),
  (ys: (5, 23), yt: (6, 10, 14, 18, 22), paint: blue, head: [*Distance to models up to 2023*], yl: [Words that differ, %]),
)
#let plot-progress(points, panels: vox-panels) = {
  let (w, h, y0) = (118pt, 150pt, 28pt)
  let xs = (2021.4, 2027.1)
  let panel(x0, col, ys, yt, paint, head, yl) = {
    let px(v) = x0 + (v - xs.at(0)) / (xs.at(1) - xs.at(0)) * w
    let py(v) = y0 + (ys.at(1) - v) / (ys.at(1) - ys.at(0)) * h
    label(x0 - 16pt, 0pt, head, w: w + 28pt, size: 8.8pt, fill: paint)
    for v in yt { seg(x0, py(v), x0 + w, py(v), stroke: grid-line); label(x0 - 24pt, py(v) - 4.5pt, str(v), w: 20pt, at: right) }
    for v in (2022, 2023, 2024, 2025, 2026, 2027) { seg(px(v), y0 + h, px(v), y0 + h + 3pt); if calc.even(v) { label(px(v) - 15pt, y0 + h + 5pt, str(v), w: 30pt) } }
    seg(px(2023 + 11 / 12 + 0.04), y0, px(2023 + 11 / 12 + 0.04), y0 + h, stroke: (paint: luma(150), thickness: 0.6pt, dash: "dotted"))
    seg(x0, y0 + h, x0 + w, y0 + h); seg(x0, y0, x0, y0 + h)
    if yl != none { upright(x0 - 25pt, y0 + h / 2, h + 20pt, yl) }
    for p in points { if p.at(0) >= xs.at(0) and p.at(col) <= ys.at(1) { dot(px(p.at(0)), py(p.at(col)), 1.7pt, fill: paint.transparentize(65%), stroke: 0.4pt + paint.transparentize(20%)) } }
    // the record: the lowest value so far
    let best = calc.inf
    let at = xs.at(0)
    for p in points {
      if p.at(col) < best {
        if best < ys.at(1) and p.at(0) > at { seg(px(at), py(best), px(p.at(0)), py(best), stroke: 1.4pt + paint) }
        if p.at(0) >= xs.at(0) { seg(px(p.at(0)), py(calc.min(best, ys.at(1))), px(p.at(0)), py(calc.min(p.at(col), ys.at(1))), stroke: 1.4pt + paint) }
        at = calc.max(p.at(0), xs.at(0)); best = p.at(col)
      }
    }
    seg(px(at), py(best), px(xs.at(1)), py(best), stroke: 1.4pt + paint)
    label(px(xs.at(1)) - 40pt, py(best) + 4pt, [#calc.round(best, digits: 1)], w: 38pt, at: right, size: 8.4pt, fill: paint)
  }
  canvas(448pt, h + 48pt, {
    for (i, q) in panels.enumerate() { panel((32pt, 178pt, 330pt).at(i), i + 1, q.ys, q.yt, q.paint, q.head, q.yl) }
  })
}

// 9. Where to listen: a flawed key is corrected only at the places to which the recognizers point.
#let plot-where(sets) = {
  let (x0, y0, w, h) = (38pt, 6pt, 270pt, 165pt)
  let xmax = calc.max(..sets.map(s => calc.max(..s.d.x))) * 1.04
  let (xs, ys) = ((0, xmax), (-0.12, 1.04))
  let px(v) = x0 + (v - xs.at(0)) / (xs.at(1) - xs.at(0)) * w
  let py(v) = y0 + (ys.at(1) - v) / (ys.at(1) - ys.at(0)) * h
  canvas(448pt, h + 42pt, {
    frame(x0, y0, w, h, xs, ys, range(0, calc.ceil(xmax), step: if xmax > 9 { 2 } else { 1 }), (0, 0.2, 0.4, 0.6, 0.8, 1.0), [Corrected places per 100 words of the key], [Rank correlation with the careful text])
    for s in sets {
      for i in range(1, s.d.x.len()) {
        seg(px(s.d.x.at(i - 1)), py(s.d.random.at(i - 1)), px(s.d.x.at(i)), py(s.d.random.at(i)), stroke: (paint: s.paint.lighten(30%), thickness: 0.8pt, dash: "densely-dotted"))
        seg(px(s.d.x.at(i - 1)), py(s.d.y.at(i - 1)), px(s.d.x.at(i)), py(s.d.y.at(i)), stroke: 1.2pt + s.paint)
      }
      for (i, x) in s.d.x.enumerate() { dot(px(x), py(s.d.y.at(i)), if i == 3 { 3.4pt } else { 1.8pt }, fill: if i == 3 { white } else { s.paint }, stroke: 1.1pt + s.paint) }
    }
    let x = 322pt
    for (i, s) in sets.enumerate() { let y = 12pt + i * 25pt; seg(x - 8pt, y, x + 8pt, y, stroke: 1.2pt + s.paint); dot(x, y, 1.8pt, fill: s.paint); label(x + 13pt, y - 5pt, s.name, w: 112pt, at: left, size: 8.2pt, fill: s.paint) }
    let y = 12pt + sets.len() * 25pt
    dot(x, y, 3.4pt, fill: white, stroke: 1.1pt + gray); label(x + 13pt, y - 5pt, [places where 30% of the recognizers agree], w: 112pt, at: left, size: 8.2pt)
    seg(x - 8pt, y + 25pt, x + 8pt, y + 25pt, stroke: (paint: gray, thickness: 0.8pt, dash: "densely-dotted")); label(x + 13pt, y + 20pt, [as many random words], w: 112pt, at: left, size: 8.2pt)
  })
}

// 10. A random part is checked completely: the margin against the words that a person checks, three ways to use the other recordings.
#let plot-margins(sets) = {
  let (w, h, y0) = (112pt, 128pt, 20pt)
  let ways = ((key: "part", paint: gray, name: [the part alone]), (key: "vote", paint: blue, name: [with the vote of five]), (key: "list", paint: orange, name: [with the shorter list]))
  let panel(x0, s, first) = {
    let (xs, ys) = ((0, 60), (0, s.top))
    let px(v) = x0 + (v - xs.at(0)) / (xs.at(1) - xs.at(0)) * w
    let py(v) = y0 + (ys.at(1) - v) / (ys.at(1) - ys.at(0)) * h
    frame(x0, y0, w, h, xs, ys, (0, 20, 40, 60), s.ticks, [Words that a person checks, %], if first { [95% margin, points] } else { [] })
    label(x0, 0pt, strong(s.name), w: w, at: left, size: 8.8pt)
    for way in ways {
      let xv = if way.key == "list" { s.d.xl } else { s.d.x }
      let pts = xv.zip(s.d.at(way.key)).filter(p => p.at(0) <= xs.at(1) and p.at(1) <= ys.at(1))
      for i in range(1, pts.len()) { seg(px(pts.at(i - 1).at(0)), py(pts.at(i - 1).at(1)), px(pts.at(i).at(0)), py(pts.at(i).at(1)), stroke: 1.3pt + way.paint) }
      dot(px(xv.at(s.d.fifth)), py(s.d.at(way.key).at(s.d.fifth)), 2.8pt, fill: white, stroke: 1.2pt + way.paint)
    }
  }
  canvas(448pt, h + 66pt, {
    for (i, s) in sets.enumerate() { panel((36pt, 184pt, 332pt).at(i), s, i == 0) }
    for (i, way) in ways.enumerate() { let x = (60pt, 180pt, 320pt).at(i); seg(x, h + 58pt, x + 16pt, h + 58pt, stroke: 1.3pt + way.paint); label(x + 20pt, h + 53pt, way.name, w: 110pt, at: left, size: 8.4pt, fill: way.paint) }
  })
}
