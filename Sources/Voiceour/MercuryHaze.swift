import Foundation

/// How the collar leaves the notch: the housing's own black swells past its edge, runs into the
/// liquid, and thins into haze.
///
/// A polished mirror laid against black hardware reads as trim. Its brightest band and its
/// hardest edge both fall on the seam, and the first collar looked like a chrome pipe clipped
/// around the notch. So the collar has a cross-section of its own, while the island, which
/// touches nothing, keeps the polished one. Everything here is a function of two depths at a
/// station: how far the veil stands from the spine, and how far the liquid does.
///
/// Around the housing:
/// - **Veil.** While there is a body, the notch's own black stands ``veilDepth`` past the spine on
///   every side, up to the screen's top edge, so no straight edge of the hardware shows and the
///   notch itself seems to have grown. It flares into the bezel as the hardware does. See
///   ``veil(halfHeight:)`` and ``veil(_:at:)``. The liquid rides on it: see ``Depth``.
///
/// Along the body:
/// - **Melt.** Each end swells from nothing over ``meltLength``, so the liquid runs out into the
///   veil and hangs deepest under the middle of the notch. An end at the screen's top edge leaves
///   it already rising, so a frame is lit around the corners and dies away up the walls. See
///   ``melt(at:length:outline:)``.
/// - **Swell.** The drawn waves are smoothed over ``swellLength``, and no wave outgrows the body
///   it rides on. What a blurred edge cannot show it should not draw: ripples shorter than the
///   haze is wide read as a polygon. See ``swell(mode:length:)`` and ``waveLimit(depth:)``.
///
/// Across the body, in a ``Section``:
/// - **Ink.** The black is solid at the rim and gives way to the liquid's light toward the edge,
///   only as far as there is liquid. Under the veil alone it stays black to the edge.
/// - **Haze.** The edge is a diffuse interface, half transparent exactly on the silhouette the
///   hit test reads, so what a click finds is still what the eye sees.
///
/// In its light, the room is read at its roughest level, as the bottom run sees it all the way around,
/// and the metered response is opened and kept from drawing more contrast than the haze left. See
/// ``Section/crown(at:)``, ``exposure`` and ``sceneContrast``.
///
/// Every profile is one quintic ``ease(_:)``, flat to second order at both ends. A ramp whose
/// slope jumps draws a Mach band where it starts and where it stops, which would put an edge
/// back into a surface made not to have one.
enum MercuryHaze {
    /// Points the veil stands from the spine on every side of the housing.
    ///
    /// The hardware's walls are straight, and a film that only softened them left them in plain
    /// sight with a smudge beside them. At 10 pt the notch reads about 9 pt wider than the hardware on
    /// each side: solid for 5 pt, half gone at 9 and clear by 13. The menu bar keeps that strip: the
    /// veil is drawn there and never claimed (`MercuryHitRegion`).
    static let veilDepth = 10.0
    /// Points of the body's half-height by which the whole veil is out. Every pose stands deeper, so
    /// a live body always wears all of it, and it comes and goes with the liquid it carries.
    static let veilFullDepth = 10.0
    /// How much further the veil stands at the screen's top edge, as a share of its depth, and the
    /// points of wall over which that dies away: a liquid's meniscus against the bezel it wets, an
    /// exponential. The hardware's own walls flare into the bezel through a 5.5 pt radius, and a veil
    /// that met it square looked laid over the notch rather than grown from it.
    static let flare = 0.6
    static let flareLength = 5.0

    /// Points of arc over which each end swells from nothing to the body's full depth, or half
    /// the body where that is shorter, so a short body is one bell.
    static let meltLength = 80.0
    /// Points of that swell an end at the screen's top edge has behind it already, up in the bezel.
    ///
    /// Swelling from the edge itself, a frame stood a third of its depth where each corner meets the
    /// bottom, so its light broke off there. With this head start nine tenths of the light is left at
    /// that point, a quarter where the wall begins, and none at the edge: it goes around the corner and
    /// dies away over the wall.
    static let headStart = 20.0
    /// The standard deviation, in points of arc, of the Gaussian the drawn waves are smoothed by.
    /// Of the 232 pt frame's eight modes it keeps 98 % of the first and 22 % of the last.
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
    /// Points of depth the black needs before it clears at all, joined to the collar's own in
    /// quadrature, so a body just leaving the notch is black first and lights as it gathers.
    static let inkDepth = 10.0
    /// The most light no byte shows: on sRGB's linear foot the brightest colour times this still rounds
    /// to black, `12.92 · 255 · ℓ < ½`.
    static let leastLight = 1.5e-4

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
    /// the haze made a room, the harder the response drew it: a room of 1.3, the middle of the
    /// benchmark's 64, came out as a bright line beside a dark one. The floor leaves that room its
    /// own contrast, and only a few looks, Oil Slick most of all, offer more.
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

    /// How far the veil stands from the spine below its flare while the body is `halfHeight` deep:
    /// nothing without a body, ``veilDepth`` from ``veilFullDepth`` on.
    static func veil(halfHeight: Double) -> Double {
        veilDepth * ease(halfHeight / veilFullDepth)
    }

    /// A veil `depth` deep, flare included, `distance` points of arc below the screen's top edge,
    /// and its rate per point of arc on down the wall.
    static func veil(_ depth: Double, at distance: Double) -> (depth: Double, slope: Double) {
        let climb = depth * flare * exp(-distance / flareLength)
        return (depth + climb, -climb / flareLength)
    }

    /// The share of its depth a body of `length`, laid along the middle of an `outline`, draws
    /// `distance` points of arc in from its nearer end: nothing at the end, all of it from
    /// ``meltLength``, less any head start, or the body's middle on.
    ///
    /// The ``headStart`` is an end's at the screen's top edge, where the outline ends too. It comes in
    /// over the last points an end climbs to get there, so a body that is growing into a frame lights
    /// the corners as it reaches them, and a drop under the notch has none.
    static func melt(at distance: Double, length: Double, outline: Double) -> Double {
        let span = Swift.min(meltLength, length / 2)
        guard span > 0 else { return 0 }
        let start = Swift.max(headStart - abs(outline - length) / 2, 0)
        let risen = ease(start / span)
        return (ease((distance + start) / span) - risen) / (1 - risen)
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

    /// How far from the spine the silhouette stands where the veil stands `veil` and the liquid `body`
    /// from it. It grows with both, so the deepest of each bounds a whole piece of the collar.
    static func depth(veil: Double, body: Double) -> Double {
        (veil * veil + body * body).squareRoot()
    }

    /// How far from the spine the haze ends there.
    static func reach(veil: Double, body: Double) -> Double {
        reach(ofDepth: depth(veil: veil, body: body))
    }

    /// How deep a collar stands at one station, and how much of that is liquid.
    ///
    /// The veil and the liquid's own outer edge join in quadrature, `e = √(v² + b²)`: the deeper of
    /// the two carries the silhouette, and where they are alike it turns from one to the other with
    /// no crease.
    struct Depth: Equatable {
        /// `e`, points from the spine.
        let value: Double
        /// `de/ds`, per point of arc.
        let slope: Double
        /// `b/e`, from 0 under the veil alone toward 1 where the liquid outgrows it.
        let liquid: Double

        /// - Parameters:
        ///   - veil: `v`, and `veilSlope` its rate per point of arc.
        ///   - body: `b`, and `bodySlope` its rate per point of arc. Neither depth is negative.
        init(veil: Double, veilSlope: Double, body: Double, bodySlope: Double) {
            let joined = MercuryHaze.depth(veil: veil, body: body)
            value = joined
            slope = joined > 0 ? (veil * veilSlope + body * bodySlope) / joined : 0
            liquid = joined > 0 ? body / joined : 0
        }
    }

    /// The collar's cross-section at one station, read at an offset `n` from the spine.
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
        /// The share of the light that reaches the eye at all: none where there is only veil.
        private let glow: Double

        /// Where there is no collar at all. It reaches no offset, not even the ones below zero that
        /// a corner charts between the housing's rim and the squarer spine.
        static let none = Section()

        private init() {
            reach = -.infinity
            depth = 0
            reachRate = 0
            edgeRate = 0
            inkOffset = 0
            inkRate = 0
            glow = 0
        }

        /// - Parameters:
        ///   - depth: How deep the collar stands there. Its value is positive.
        ///   - pixelSize: One device pixel, in points.
        ///   - isCrisp: Ends the body in one pixel's ramp instead of haze, on the same
        ///     silhouette and with the same light, for a reader who asked for less transparency
        ///     or more contrast.
        init(depth: Depth, pixelSize: Double, isCrisp: Bool) {
            let edge = depth.value
            let saturation = 1 / (1 + edge * (softness / softnessLimit))
            let halfWidth = softness * edge * saturation
            self.depth = edge
            reach = edge + halfWidth
            reachRate = axialTilt * depth.slope * (1 + softness * saturation * saturation)
            let halfPixel = pixelSize / 2
            edgeRate =
                isCrisp
                ? 0.5 / halfPixel
                : 0.5 / (halfWidth * halfWidth + halfPixel * halfPixel).squareRoot()
            let inkSpan = (edge * edge + inkDepth * inkDepth).squareRoot()
            inkOffset = inkStart * inkSpan
            inkRate = 1 / ((inkEnd - inkStart) * inkSpan)
            glow = ease(depth.liquid)
        }

        /// The body's opacity at `offset`: whole at the rim, a half on the silhouette, nothing at
        /// ``reach``.
        @inline(__always)
        func coverage(at offset: Double) -> Double {
            ease(0.5 + (depth - offset) * edgeRate)
        }

        /// How much of the liquid's light the ink lets through at `offset`. It scales the
        /// displayed light, so the rim is exactly the hardware's black in every room and look, and
        /// so is the veil wherever no liquid lies over it.
        @inline(__always)
        func light(at offset: Double) -> Double {
            glow * ease((offset - inkOffset) * inkRate)
        }

        /// The field the crown is lifted from at `offset`: the half ellipse over the haze's
        /// footprint, `z = β·√(R² − n²)`, whose top lies along the rim, so the surface leaves the
        /// housing's face flat and falls away from it.
        ///
        /// It faces the room as the bottom run does, whichever way the outline has turned, and its
        /// lean along the body is taken per point of the spine's arc. The collar is one glow, not a
        /// tube bent around the housing. A normal that turned with a corner read the side of the room
        /// there, and one corner in three then kept less than half the chin's light, so the light broke
        /// off at it.
        @inline(__always)
        func crown(at offset: Double) -> MercuryField.Sample {
            MercuryField.Sample(
                value: reach - offset,
                gradient: SIMD2(reachRate, 1),
                radius: reach,
                radiusGradient: SIMD2(reachRate, 0)
            )
        }
    }
}
