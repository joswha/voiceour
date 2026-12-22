import Foundation

/// How the collar leaves the notch: the housing's own black runs into the liquid, and the liquid
/// thins into haze.
///
/// A polished mirror laid against black hardware reads as trim. Its brightest band and its
/// hardest edge both fall on the seam, and the first collar looked like a chrome pipe clipped
/// around the notch. So the collar has a cross-section of its own, while the island, which
/// touches nothing, keeps the polished one. Everything here is a function of one number, the
/// depth `e` the body draws at a station: how far its outer edge stands from the spine.
///
/// Along the body:
/// - **Melt.** Each end swells from nothing over ``meltLength``, so the outline leaves the
///   hardware tangentially, as a drop hangs from an edge it wets. There is no round end to cut
///   off beside the notch. See ``melt(at:length:)``.
/// - **Swell.** The drawn waves are smoothed over ``swellLength``, and no wave outgrows the body
///   it rides on. What a blurred edge cannot show it should not draw: ripples shorter than the
///   haze is wide read as a polygon. See ``swell(mode:length:)`` and ``waveLimit(depth:)``.
///
/// Across the body, in a ``Section``:
/// - **Ink.** The black is solid at the rim and has given way to the liquid at the edge.
/// - **Haze.** The edge is a diffuse interface, half transparent exactly on the silhouette the
///   hit test reads, so what a click finds is still what the eye sees.
///
/// In its light, the room is read at its roughest level, and the metered response is opened and
/// kept from drawing more contrast than the haze left. See ``exposure`` and ``sceneContrast``.
///
/// Every profile is one quintic ``ease(_:)``, flat to second order at both ends. A ramp whose
/// slope jumps draws a Mach band where it starts and where it stops, which would put an edge
/// back into a surface made not to have one.
enum MercuryHaze {
    /// Points of arc over which each end swells from nothing to the body's full depth, or half
    /// the body where that is shorter, so a short body is one bell. From a fillet's end it spans
    /// the wall, the corner and the start of the chin: the frame is a film where it leaves the
    /// screen's top edge, and carries its weight under the housing.
    static let meltLength = 60.0
    /// The standard deviation, in points of arc, of the Gaussian the drawn waves are smoothed by.
    /// Of the 237 pt frame's eight modes it keeps 98 % of the first and 24 % of the last.
    static let swellLength = 16.0
    /// Nats a wave may lift or pinch an edge by, for each point of depth it rides on.
    ///
    /// The shimmer is a fixed number of points, so on a film just leaving the notch it was larger
    /// than the film: the drawn depth jumped between 1 and 12 pt within three frames. Held to
    /// its depth, the body wells up smoothly and waves once there is something to wave.
    static let waveRate = 0.03

    /// The fraction of the ink's span the black is solid to, and the one by which it is gone. The
    /// light keeps rising almost to the silhouette, so no lit band has an inner edge of its own.
    static let inkStart = 0.2
    static let inkEnd = 0.8
    /// Points of depth the black needs before it clears at all, joined to the body's own in
    /// quadrature. A film a few points deep stays the hardware's colour to its edge, so the
    /// notch's sides only soften, and the light gathers where the liquid does, under the housing.
    /// Lit, a thin side was a bright line between two dark ones.
    static let inkDepth = 10.0

    /// `w(e) = a·e/(1 + a·e/w∞)`, half the width the edge dissolves over: `a` of a thin body's
    /// depth, never more than `w∞` points of a deep one's. Below 1, `a` keeps the haze clear of
    /// the rim, where the body must be opaque to cover the seam.
    static let softness = 0.9
    static let softnessLimit = 20.0

    /// The share of the body's slope along the spine that reaches the surface normal. The haze
    /// scatters each reflection over a lobe wider than the waves are steep, which averages most
    /// of their lean away. A quarter still moves a sheen along each crest; from about half, the
    /// lean and a corner's turn together broke the reflection up beside it.
    static let axialTilt = 0.25

    /// The least contrast the response takes a room to have, its highlight anchor over its median.
    ///
    /// The two anchors stretch whatever a room offers onto the same two targets, so the smoother
    /// the haze made a room, the harder the response drew it: a room of 1.5, the middle of the
    /// benchmark's 64, came out as a bright line beside a dark one. The floor leaves that room its
    /// own contrast, and only a coat that splits the light, such as Oil Slick, offers more.
    static let sceneContrast = 4.0
    /// How far the haze lifts the median target: the stock 0.32 to 0.50. The ink and the edge both
    /// darken what the response lights.
    static let exposure = 1.55

    /// `6f⁵ − 15f⁴ + 10f³` on `[0, 1]`, 0 below it and 1 above.
    @inline(__always)
    static func ease(_ fraction: Double) -> Double {
        let held = Swift.min(Swift.max(fraction, 0), 1)
        return held * held * held * (held * (6 * held - 15) + 10)
    }

    /// The share of its depth a body of `length` draws `distance` points of arc in from its
    /// nearer end: nothing at the end, all of it from ``meltLength`` or the body's middle on.
    static func melt(at distance: Double, length: Double) -> Double {
        let span = Swift.min(meltLength, length / 2)
        return span > 0 ? ease(distance / span) : 0
    }

    /// The share of mode `mode` that smoothing leaves on a body of `length`:
    /// `exp(−½(kσ)²)` at the mode's wavenumber `k = mπ/L`, a Gaussian's own transform.
    static func swell(mode: Int, length: Double) -> Double {
        let phase = Double(mode) * Double.pi * swellLength / Swift.max(length, 1)
        return exp(-0.5 * phase * phase)
    }

    /// The most a wave may lift or pinch the edge of a body `depth` deep, in nats of that depth.
    static func waveLimit(depth: Double) -> Double {
        waveRate * depth
    }

    /// How far from the spine the haze of a body `depth` deep ends, `e + w(e)`. It only grows
    /// with the depth, so it bounds a whole piece of the body by its deepest point.
    static func reach(ofDepth depth: Double) -> Double {
        depth + softness * depth / (1 + depth * (softness / softnessLimit))
    }

    /// The body's cross-section at one station, read at an offset `n` from the spine.
    struct Section: Equatable {
        /// `R = e + w(e)`: where the haze ends, and the half-thickness the crown is lifted to.
        ///
        /// The crown stands on the haze's own footprint rather than on the silhouette. A crown's
        /// limb is where a mirror turns edge-on and gathers the whole room into a hard line, and
        /// at `R` the body has already vanished, so that line is never seen.
        let reach: Double
        private let depth: Double
        /// ``axialTilt`` of `dR/ds`, per point of arc.
        private let reachRate: Double
        /// `1/2w̃`, the edge's ramp, with half a pixel added to `w` in quadrature so that a film
        /// thinner than a pixel still fades by its area.
        private let edgeRate: Double
        /// The offset the black is solid to, and the reciprocal of the span it clears over.
        private let inkOffset: Double
        private let inkRate: Double

        /// Past either end of the body, where there is none. It reaches no offset at all, not even
        /// the ones below zero that a corner charts between the housing's rim and the squarer spine.
        static let none = Section()

        private init() {
            reach = -.infinity
            depth = 0
            reachRate = 0
            edgeRate = 0
            inkOffset = 0
            inkRate = 0
        }

        /// - Parameters:
        ///   - depth: `e`, positive.
        ///   - slope: `de/ds`, per point of arc.
        ///   - pixelSize: One device pixel, in points.
        ///   - isCrisp: Ends the body in one pixel's ramp instead of haze, on the same
        ///     silhouette and with the same light, for a reader who asked for less transparency
        ///     or more contrast.
        init(depth: Double, slope: Double, pixelSize: Double, isCrisp: Bool) {
            let saturation = 1 / (1 + depth * (softness / softnessLimit))
            let halfWidth = softness * depth * saturation
            self.depth = depth
            reach = depth + halfWidth
            reachRate = axialTilt * slope * (1 + softness * saturation * saturation)
            let halfPixel = pixelSize / 2
            edgeRate =
                isCrisp
                ? 0.5 / halfPixel
                : 0.5 / (halfWidth * halfWidth + halfPixel * halfPixel).squareRoot()
            let inkSpan = (depth * depth + inkDepth * inkDepth).squareRoot()
            inkOffset = inkStart * inkSpan
            inkRate = 1 / ((inkEnd - inkStart) * inkSpan)
        }

        /// The body's opacity at `offset`: whole at the rim, a half on the silhouette, nothing at
        /// ``reach``.
        @inline(__always)
        func coverage(at offset: Double) -> Double {
            ease(0.5 + (depth - offset) * edgeRate)
        }

        /// How much of the liquid's light the ink lets through at `offset`. It scales the
        /// displayed light, so the rim is exactly the hardware's black in every room and look.
        @inline(__always)
        func light(at offset: Double) -> Double {
            ease((offset - inkOffset) * inkRate)
        }

        /// The field the crown is lifted from at `offset` on `chart`: the half ellipse over the
        /// haze's footprint, `z = β·√(R² − n²)`, whose top lies along the rim, so the surface
        /// leaves the housing's face flat and falls away from it.
        ///
        /// Its lean along the body is taken per point of the spine's arc, without the chart's
        /// metric. Around a corner the metric nearly doubles within the 3 pt its bend eases in
        /// over, before the outward normal has turned. A lean that fell with it swung the
        /// reflection back and forth there, and drew a dark cut across the lip.
        @inline(__always)
        func crown(at offset: Double, on chart: MercurySpine.Chart) -> MercuryField.Sample {
            let lean = reachRate * chart.tangent
            return MercuryField.Sample(
                value: reach - offset,
                gradient: lean - chart.normal,
                radius: reach,
                radiusGradient: lean
            )
        }
    }
}
