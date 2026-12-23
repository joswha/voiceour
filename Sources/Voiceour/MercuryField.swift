import CoreGraphics

/// The single evaluator that pixels, the drag predicate and the cursor region all read.
///
/// There is exactly one geometry representation in this app: the `top` and `bottom`
/// arrays the simulation emits. This type lays them on the spine once, and every reader
/// interpolates that one table. Nothing rebuilds the edges and nothing keeps a second
/// description of them, which is what makes "the clickable region is the drawn silhouette"
/// a structural fact rather than something two code paths have to agree on.
///
/// The body is a ribbon in the spine's chart `(s, n)`. Its span runs `L` along the spine,
/// centred on `restCenter + lateralOffset`, and station `j` sits at material coordinate
/// `a = j/96`.
///
/// **The island is the ribbon alone.** Inside the span the field is `φ = r − |n − c|`. Beyond it,
/// it is the exact Euclidean distance to the cap centre, so both ends are full rounds with no cut,
/// no needle, and no separately generated cap to seam.
///
/// **A collar is the ribbon's outer half over the veil.** Its field is `φ = e(s) − n`, with `e` the
/// depth ``MercuryHaze/Depth`` joins the liquid's outer edge and the veil around the housing to.
/// The liquid has run out at either end of the span, and past it only the veil is left. Where the
/// spine has no chart (under the camera housing, or above the screen's top edge) there is no body
/// at all: nothing there is drawn and nothing is hit.
///
/// Coordinates are canvas-local: origin at the canvas centre, +y up, points.
struct MercuryField {
    /// The laid ribbon at one arc length.
    struct StationSample: Equatable {
        /// Half the local thickness, `r = (n₊ − n₋)/2`.
        var radius: Double
        /// The centre line's normal offset from the spine, `c = (n₊ + n₋)/2`.
        var center: Double
        /// `dr/da`, per unit of the material coordinate.
        var radiusSlope: Double
        /// `dc/da`, per unit of the material coordinate.
        var centerSlope: Double
    }

    /// Everything the shading and the hit test of one point read.
    struct Sample: Equatable {
        /// Signed, positive inside.
        var value: Double
        /// `∇φ`, in canvas axes. Antialiasing reads its length; the surface normal reads all of it.
        var gradient: SIMD2<Double>
        /// The local half-thickness the crown is lifted to.
        var radius: Double
        /// `∇r`. Without it the silhouette's thickness could change along the body while the
        /// reflection stayed mechanically straight. Zero on a cap, which has one radius.
        var radiusGradient: SIMD2<Double>
    }

    /// A box around one piece of the body, and how far past it the coverage ramp reaches.
    ///
    /// The rasterizer covers an island pixel of size `h` only where `φ > −½·h·|∇φ|`. Inside the
    /// span `φ` falls by exactly one per point of normal offset past an edge, so a covered centre
    /// lies at most `½·h·|∇φ|` past its piece, along the normal; beyond the span the cap is a
    /// true distance, with `|∇φ| = 1`. A collar's haze ends inside its piece's own box, and its crisp
    /// edge half a pixel past the silhouette. Every pixel centre the rasterizer can cover therefore
    /// lies in some extent's box grown by `rampReach · h`, which is what lets it skip every pixel
    /// outside them.
    struct Extent: Equatable {
        /// The box's least corner, canvas-local.
        var lower: SIMD2<Double>
        /// The box's greatest corner, canvas-local.
        var upper: SIMD2<Double>
        /// Half the steepest `|∇φ|` the piece can have: the ramp's reach past the box, in
        /// pixels. Zero for a box that already holds every point its piece can chart.
        var rampReach: Double
    }

    /// One station. The steps are the finite differences the island always took, per station index.
    /// ``stationSample(at:)`` scales them to `d/da` only after interpolating, in that order, so the
    /// island's pixels keep their exact bits.
    private struct Station {
        var radius: Double
        var center: Double
        var radiusStep: Double
        var centerStep: Double
    }

    /// The curve the body is laid on.
    let spine: MercurySpine
    /// The whole canvas in the field's own coordinates: `(−w/2, −h/2, w, h)`.
    let canvasBounds: CGRect
    /// The union of ``extents``, inflated by `MercuryMetrics.bleed` and intersected with the
    /// canvas. Empty when no station has any thickness, because then nothing can ever be drawn.
    let boundingBox: CGRect
    /// The body, piece by piece, as boxes that hold all of it, a collar's haze included. See
    /// ``Extent`` and ``extents(isCrisp:)``. Empty, like ``boundingBox``, when nothing can be drawn.
    let extents: [Extent]
    /// The body length `L`, in points of arc length.
    let length: Double
    /// The arc length of the body's leading end: `restCenter + lateralOffset − L/2`.
    let spanStart: Double
    /// The half-elliptic crown's vertical aspect, carried from the geometry so a look's crown
    /// reaches the pixels through the one field every reader shares. The silhouette never
    /// reads it.
    let crownAspect: Double

    private let stations: [Station]
    /// `restCenter + lateralOffset`, the arc length the span is centred on. The material
    /// coordinate is measured from here, as the island always measured it from its centre,
    /// so on the island's pixel grid every step of it is exact.
    private let middle: Double
    /// The arc length of the body's trailing end, `spanStart + L`.
    private let spanEnd: Double
    /// `L` as the slopes divide by it. A body drained below one point would divide its rates
    /// by almost nothing, so they are taken per point there, as the rasterizer always took them.
    private let slopeLength: Double
    /// How far the veil stands from a collar's spine below its flare. Zero on the island.
    private let veil: Double
    /// True on the straight spine, the island. Every point and both ends lie on one straight run,
    /// so a cap's offset `(s − s_e, n − c_e)` is exact in the chart itself.
    private let isStraight: Bool

    /// - Parameters:
    ///   - geometry: One simulated frame: its length, lateral offset, station edges and crown
    ///     aspect.
    ///   - spine: The curve to lay the body on.
    ///   - canvas: The canvas size in points. The field's origin is the canvas centre.
    init(geometry: MercurySimulation.Geometry, spine: MercurySpine, canvas: CGSize) {
        self.spine = spine
        canvasBounds = CGRect(
            x: -canvas.width / 2,
            y: -canvas.height / 2,
            width: canvas.width,
            height: canvas.height
        )
        length = Double(geometry.length)
        crownAspect = geometry.crownAspect
        slopeLength = Swift.max(length, 1)
        middle = spine.restCenter + Double(geometry.lateralOffset)
        spanStart = middle - length / 2
        spanEnd = spanStart + length
        veil = Double(geometry.veil)
        if case .straight = spine.kind {
            isStraight = true
        } else {
            isStraight = false
        }

        let last = geometry.top.count - 1
        var laid = [Station](
            repeating: Station(radius: 0, center: 0, radiusStep: 0, centerStep: 0),
            count: last + 1
        )
        var drawable = veil > 0
        for index in 0...last {
            let upper = Double(geometry.top[index])
            let lower = Double(geometry.bottom[index])
            laid[index].radius = (upper - lower) / 2
            laid[index].center = (upper + lower) / 2
            drawable = drawable || laid[index].radius > 0
        }
        for index in 0...last {
            let low = Swift.max(index - 1, 0)
            let high = Swift.min(index + 1, last)
            laid[index].radiusStep = (laid[high].radius - laid[low].radius) / Double(high - low)
            laid[index].centerStep = (laid[high].center - laid[low].center) / Double(high - low)
        }
        stations = laid

        // A body with no thickness anywhere can never be drawn, so it has no extent at all.
        guard drawable else {
            extents = []
            boundingBox = .null
            return
        }
        extents =
            isStraight
            ? Self.islandExtents(
                of: laid, start: spine.point(at: spanStart).x, length: length, slopeLength: slopeLength)
            : Self.collarExtents(
                of: laid, veil: veil, spine: spine, spanStart: spanStart, length: length, isCrisp: false)

        var lowest = SIMD2<Double>(repeating: .greatestFiniteMagnitude)
        var highest = SIMD2<Double>(repeating: -.greatestFiniteMagnitude)
        for extent in extents {
            lowest = pointwiseMin(lowest, extent.lower)
            highest = pointwiseMax(highest, extent.upper)
        }
        let bleed = Double(MercuryMetrics.bleed)
        let extent = CGRect(
            x: lowest.x - bleed,
            y: lowest.y - bleed,
            width: highest.x - lowest.x + 2 * bleed,
            height: highest.y - lowest.y + 2 * bleed
        )
        // The canvas is the absolute envelope: the bleed exists so the coverage ramp is not
        // cut, never so the body can reach past the canvas.
        boundingBox = extent.intersection(canvasBounds)
    }

    /// Signed, positive inside, and `−greatestFiniteMagnitude` where there is no body to be near:
    /// where the spine has no chart, and everywhere around an empty collar.
    func value(at point: CGPoint) -> CGFloat {
        guard let sample = sample(at: SIMD2(Double(point.x), Double(point.y))) else {
            return -.greatestFiniteMagnitude
        }
        return CGFloat(sample.value)
    }

    /// Analytic gradient of ``value(at:)``, used for antialiasing and for the surface normal.
    /// Zero where ``value(at:)`` has no body to be near.
    func gradient(at point: CGPoint) -> CGVector {
        guard let sample = sample(at: SIMD2(Double(point.x), Double(point.y))) else {
            return CGVector(dx: 0, dy: 0)
        }
        return CGVector(dx: sample.gradient.x, dy: sample.gradient.y)
    }

    /// The field at `point`, or nil where the spine has no chart: under the housing, or above
    /// the screen's top edge. A collar with neither liquid nor veil has no field either: an outline
    /// nothing stands on would otherwise still be near every point beside it.
    func sample(at point: SIMD2<Double>) -> Sample? {
        guard let chart = spine.chart(at: point) else { return nil }
        guard isStraight else {
            let depth = self.depth(at: chart.arcLength)
            guard depth.value > 0 else { return nil }
            // `∇φ = φ_s ∇s + φ_n ∇n`, with `∇s = T / metric` and `∇n = N`: the metric scales only the
            // rate along the body, so a crest wrapped around a corner leans less.
            let climb = depth.slope / chart.metric * chart.tangent
            return Sample(
                value: depth.value - chart.normalOffset,
                gradient: climb - chart.normal,
                radius: depth.value,
                radiusGradient: climb
            )
        }
        return sample(chart: chart, station: stationSample(at: chart.arcLength))
    }

    /// The island's field, from a point's chart and the station sample at the chart's arc length.
    ///
    /// ``sample(at:)`` and the rasterizer both end here. The rasterizer hands in the sample it
    /// memoized for a pixel column, which is the value ``stationSample(at:)`` returns for that
    /// arc length, so the drawn pixel and the hit test still evaluate one function.
    @inline(__always)
    func sample(chart: MercurySpine.Chart, station: StationSample) -> Sample {
        let half = length / 2
        let along = chart.arcLength - middle
        let offset = chart.normalOffset - station.center
        guard along < -half || along > half else {
            let sign: Double = offset >= 0 ? 1 : -1
            // One product, so the straight spine's unit metric divides exactly as the island did.
            let rateLength = slopeLength * chart.metric
            return Sample(
                value: station.radius - abs(offset),
                gradient: (station.radiusSlope + sign * station.centerSlope) / rateLength * chart.tangent
                    - sign * chart.normal,
                radius: station.radius,
                radiusGradient: station.radiusSlope / rateLength * chart.tangent
            )
        }
        let leading = along < -half
        let delta = (along - (leading ? -half : half)) * chart.tangent + offset * chart.normal
        let distance = (delta.x * delta.x + delta.y * delta.y).squareRoot()
        return Sample(
            value: station.radius - distance,
            gradient: distance > 1e-9 ? -delta / distance : SIMD2(0, -1),
            radius: station.radius,
            radiusGradient: .zero
        )
    }

    /// The one station interpolation: the laid ribbon at arc length `s`, with `a` clamped to
    /// `[0, 1]`, so beyond either end it is that end's station. Linear between stations; the slopes
    /// are the stations' finite differences, interpolated the same way.
    @inline(__always)
    func stationSample(at arcLength: Double) -> StationSample {
        let half = length / 2
        let along = arcLength - middle
        let clamped = Swift.min(Swift.max(along, -half), half)
        let material = length > 0 ? (clamped + half) / length : 0
        let last = stations.count - 1
        let position = material * Double(last)
        let index = Swift.min(Int(position), last)
        let fraction = position - Double(index)
        let next = Swift.min(index + 1, last)
        let low = stations[index]
        let high = stations[next]
        let scale = Double(last)
        return StationSample(
            radius: Self.mix(low.radius, high.radius, fraction),
            center: Self.mix(low.center, high.center, fraction),
            radiusSlope: Self.mix(low.radiusStep, high.radiusStep, fraction) * scale,
            centerSlope: Self.mix(low.centerStep, high.centerStep, fraction) * scale
        )
    }

    /// How deep the collar stands at arc length `s`: the liquid's outer edge there, and none of it
    /// past either end of the span, over the veil around the whole housing.
    private func depth(at arcLength: Double) -> MercuryHaze.Depth {
        // The veil thins away from the screen's top edge, along the traversal on the left half and
        // against it on the right.
        let mirrored = arcLength > spine.restCenter
        let veil = MercuryHaze.veil(self.veil, at: mirrored ? spine.length - arcLength : arcLength)
        let veilSlope = mirrored ? -veil.slope : veil.slope
        guard arcLength > spanStart, arcLength < spanEnd else {
            return MercuryHaze.Depth(veil: veil.depth, veilSlope: veilSlope, body: 0, bodySlope: 0)
        }
        let station = stationSample(at: arcLength)
        return MercuryHaze.Depth(
            veil: veil.depth,
            veilSlope: veilSlope,
            body: station.center + station.radius,
            bodySlope: (station.centerSlope + station.radiusSlope) / slopeLength
        )
    }

    /// The collar's cross-section at arc length `s`: ``MercuryHaze/Section`` on the depth it stands
    /// at there. What the rasterizer covers and shades the collar by, read off the one depth the hit
    /// test reads, so its half-transparent line is the silhouette itself.
    func section(at arcLength: Double, pixelSize: Double, isCrisp: Bool) -> MercuryHaze.Section {
        let depth = self.depth(at: arcLength)
        guard depth.value > 0 else { return .none }
        return MercuryHaze.Section(depth: depth, pixelSize: pixelSize, isCrisp: isCrisp)
    }

    // MARK: - Extents

    /// The boxes a frame visits. A collar that ends in a crisp edge covers nothing past its silhouette,
    /// where a hazed one goes on for half as far again, so it has tighter boxes of its own.
    func extents(isCrisp: Bool) -> [Extent] {
        guard isCrisp, !isStraight, !extents.isEmpty else { return extents }
        return Self.collarExtents(
            of: stations, veil: veil, spine: spine, spanStart: spanStart, length: length, isCrisp: true)
    }

    /// The island's extents: each station interval, and both caps. `start` is the leading end's `x`.
    ///
    /// The edges are linear between two stations, so one box holds the interval. The ramp's reach
    /// comes from the steepest climb the edges can make along it, `|φ_s| ≤ |e_a|/max(L, 1)`, and
    /// `|∇φ| = √(1 + φ_s²)`.
    private static func islandExtents(
        of stations: [Station],
        start: Double,
        length: Double,
        slopeLength: Double
    ) -> [Extent] {
        let last = stations.count - 1
        var extents: [Extent] = []
        extents.reserveCapacity(last + 2)
        for index in 0..<last {
            let low = stations[index]
            let high = stations[index + 1]
            let rate =
                Swift.max(abs(low.centerStep) + abs(low.radiusStep), abs(high.centerStep) + abs(high.radiusStep))
                * Double(last) / slopeLength
            extents.append(
                Extent(
                    lower: SIMD2(
                        start + length * Double(index) / Double(last),
                        Swift.min(low.center - low.radius, high.center - high.radius)
                    ),
                    upper: SIMD2(
                        start + length * Double(index + 1) / Double(last),
                        Swift.max(low.center + low.radius, high.center + high.radius)
                    ),
                    rampReach: 0.5 * (1 + rate * rate).squareRoot()
                )
            )
        }
        // A cap is one exact round: its box is its disc's, and `|∇φ| = 1`. One with no radius draws
        // nothing.
        for (end, station) in [(start, stations[0]), (start + length, stations[last])] where station.radius > 0 {
            let center = SIMD2(end, station.center)
            let reach = SIMD2<Double>(repeating: station.radius)
            extents.append(Extent(lower: center - reach, upper: center + reach, rampReach: 0.5))
        }
        return extents
    }

    /// A collar's extents: the whole outline, cut where the spine hands over from one primitive to
    /// the next and at the body's stations, each piece as deep as its haze can reach, or as its
    /// silhouette stands where it ends in a crisp edge.
    ///
    /// Over a piece the liquid's edge is linear, so the deeper of its ends bounds it. The veil only
    /// thins away from the screen's top edge, so it is deepest at one of them too, and the silhouette
    /// and the haze's reach both grow with both. A piece lies on one primitive. On a straight run the region
    /// `P(s) + n·N(s)` over its arc lengths and depths is a rectangle. On a corner it is swept by a
    /// normal that never leaves one quadrant, moving at the positive speed `1 + κn` along the spine.
    /// Either way the region runs one way in `x` and one way in `y` along both `s` and `n`, so its
    /// extremes lie at its four corners, and their box holds all of it, with no sampling and no margin.
    ///
    /// Only a corner charts offsets below zero, into the sliver between the housing's circular rim
    /// and its own squarer spine, at most `spine.rimGap` deep, so a corner piece starts there.
    private static func collarExtents(
        of stations: [Station],
        veil: Double,
        spine: MercurySpine,
        spanStart: Double,
        length: Double,
        isCrisp: Bool
    ) -> [Extent] {
        let last = stations.count - 1
        let corner = spine.regions.wall
        let bottom = corner + spine.regions.corner
        let joins = [corner, bottom, spine.length - bottom, spine.length - corner]
        var extents: [Extent] = []
        extents.reserveCapacity(last + joins.count + 2)
        var start = 0.0
        var startFoot = (point: spine.point(at: start), normal: spine.frame(at: start).normal)
        var startVeil = MercuryHaze.veil(veil, at: 0).depth

        /// Lays the outline on to `end`, over which the liquid stands at most `edge` deep.
        func lay(to end: Double, edge: Double) {
            while start < end {
                let finish = joins.first { $0 > start && $0 < end } ?? end
                let finishFoot = (point: spine.point(at: finish), normal: spine.frame(at: finish).normal)
                let finishVeil = MercuryHaze.veil(veil, at: Swift.min(finish, spine.length - finish)).depth
                let deepestVeil = Swift.max(startVeil, finishVeil)
                let outer =
                    isCrisp
                    ? MercuryHaze.depth(veil: deepestVeil, body: edge)
                    : MercuryHaze.reach(veil: deepestVeil, body: edge)
                let inner = spine.frame(at: (start + finish) / 2).curvature > 0 ? -spine.rimGap : 0
                let corners = (
                    startFoot.point + inner * startFoot.normal,
                    startFoot.point + outer * startFoot.normal,
                    finishFoot.point + inner * finishFoot.normal,
                    finishFoot.point + outer * finishFoot.normal
                )
                extents.append(
                    Extent(
                        lower: pointwiseMin(pointwiseMin(corners.0, corners.1), pointwiseMin(corners.2, corners.3)),
                        upper: pointwiseMax(pointwiseMax(corners.0, corners.1), pointwiseMax(corners.2, corners.3)),
                        rampReach: isCrisp ? 0.5 : 0
                    )
                )
                (start, startFoot, startVeil) = (finish, finishFoot, finishVeil)
            }
        }

        // A swayed body's ends run up into the bezel, past the outline at either end.
        lay(to: Swift.min(spanStart, spine.length), edge: 0)
        for index in 0..<last {
            let edge = Swift.max(
                stations[index].center + stations[index].radius,
                stations[index + 1].center + stations[index + 1].radius
            )
            lay(to: Swift.min(spanStart + length * Double(index + 1) / Double(last), spine.length), edge: edge)
        }
        lay(to: spine.length, edge: 0)
        return extents
    }

    // MARK: - Helpers

    @inline(__always)
    private static func mix(_ start: Double, _ end: Double, _ fraction: Double) -> Double {
        start + (end - start) * fraction
    }
}
