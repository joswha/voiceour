import Foundation
import Testing

@testable import Voiceour

/// The line the body lies along, held to independent constructions of the same geometry.
///
/// Everything the collar draws, hits and shades reads its position through this chart. So
/// each property is checked against something the spine did not compute: the outline rebuilt
/// here from the housing rect, a brute-force nearest point over a 0.01 pt resampling, and
/// finite differences of the chart itself.
struct MercurySpineTests {
    /// A camera housing as the collar layout hangs it: centred on x = 0 and flush with the top
    /// of a canvas `height + 24 + 3` pt tall, under the collar's 24 pt ceiling.
    private struct Housing {
        static let ceiling = 24.0

        var width: Double
        var height: Double
        var cornerRadius: Double

        var outline: MercurySpine.Outline {
            let top = (height + Self.ceiling + 3) / 2
            return MercurySpine.Outline(
                minX: -width / 2,
                maxX: width / 2,
                bottom: top - height,
                top: top,
                cornerRadius: cornerRadius,
                maxHalfHeight: Self.ceiling
            )
        }
    }

    /// The two notch housings the display fixtures pin, with `ρ = 0.44 × height`.
    private static let realistic = [
        Housing(width: 185, height: 32, cornerRadius: 0.44 * 32),
        Housing(width: 220, height: 38, cornerRadius: 0.44 * 38),
    ]

    /// Housings whose nominal corner does not fit: one too short for any wall, and one too
    /// narrow for any bottom run.
    private static let clamped = [
        Housing(width: 185, height: 12, cornerRadius: 16),
        Housing(width: 20, height: 32, cornerRadius: 0.44 * 32),
    ]

    private static var everyHousing: [Housing] { realistic + clamped }

    // MARK: - The island

    /// The island is the canvas x axis: `s = x + L/2` and `n = y` exactly, everywhere. It has no
    /// housing to border.
    @Test func straightSpineIsTheIslandAxis() {
        let length = 168.0
        let spine = MercurySpine(straightLength: length)
        #expect(spine.kind == .straight(length: length))
        #expect(spine.length == length)
        #expect(spine.restCenter == length / 2)
        #expect(spine.regions == MercurySpine.Regions(bottom: length, corner: 0, wall: 0))
        #expect(spine.point(at: spine.restCenter) == SIMD2<Double>.zero)

        var mismatches = 0
        for x in stride(from: -130.0, through: 130.0, by: 0.37) {
            for y in stride(from: -40.0, through: 40.0, by: 1.3) {
                let expected = MercurySpine.Chart(
                    arcLength: x + length / 2,
                    normalOffset: y,
                    tangent: SIMD2(1, 0),
                    normal: SIMD2(0, 1),
                    metric: 1,
                    isHorizontal: true,
                    rimDistance: .infinity
                )
                if spine.chart(at: SIMD2(x, y)) != expected { mismatches += 1 }
            }
            let s = x + length / 2
            let frame = spine.frame(at: s)
            if spine.point(at: s) != SIMD2(s - length / 2, 0) || frame.tangent != SIMD2(1, 0)
                || frame.normal != SIMD2(0, 1) || frame.curvature != 0
            {
                mismatches += 1
            }
        }
        #expect(mismatches == 0)
    }

    // MARK: - The collar curve

    /// The primitives tile the spine: `bottom + 2 (corner + wall) = S`, the straight runs at their
    /// closed-form lengths and each corner at the eased arc its footprint fixes.
    @Test func regionsTileTheSpine() throws {
        for housing in Self.everyHousing {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let regions = spine.regions
            let corner = outline.cornerRadius
            let sum = regions.bottom + 2 * (regions.corner + regions.wall)
            #expect(abs(sum - spine.length) <= 1e-12 * spine.length)
            #expect(spine.restCenter == spine.length / 2)
            #expect(abs(regions.bottom - (outline.maxX - outline.minX - 2 * corner)) <= 1e-12)
            #expect(abs(regions.corner - EasedBend.arc(radius: corner)) <= 1e-9 * corner)
            #expect(abs(regions.wall - (outline.top - outline.bottom - corner)) <= 1e-12)
            #expect(regions.bottom >= 0 && regions.wall >= 0)
        }
        let island = MercurySpine(straightLength: 180)
        #expect(island.regions.bottom == island.length)
    }

    /// A corner too big for its housing shrinks until the wall, or the bottom run, is exactly
    /// zero long. A corner that fits is laid as given.
    @Test func cornerRadiusClampsSoNoRunIsNegative() throws {
        for housing in Self.realistic {
            let laid = try #require(Self.laidOutline(of: MercurySpine(collar: housing.outline)))
            #expect(laid == housing.outline)
        }
        let short = MercurySpine(collar: Self.clamped[0].outline)
        let shortOutline = try #require(Self.laidOutline(of: short))
        #expect(shortOutline.cornerRadius == 12)
        #expect(short.regions.wall == 0)

        let narrow = MercurySpine(collar: Self.clamped[1].outline)
        let narrowOutline = try #require(Self.laidOutline(of: narrow))
        #expect(narrowOutline.cornerRadius == 10)
        #expect(narrow.regions.bottom == 0)
    }

    /// At each region boundary, `point(at:)` is the endpoint the two primitives share, read off
    /// the outline, and the tangent is the one they share there.
    @Test func primitiveEndpointsMeetAtRegionBoundaries() throws {
        for housing in Self.everyHousing {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let corner = outline.cornerRadius
            let expected: [(point: SIMD2<Double>, tangent: SIMD2<Double>)] = [
                (SIMD2(outline.minX, outline.top), SIMD2(0, -1)),
                (SIMD2(outline.minX, outline.bottom + corner), SIMD2(0, -1)),
                (SIMD2(outline.minX + corner, outline.bottom), SIMD2(1, 0)),
                (SIMD2(outline.maxX - corner, outline.bottom), SIMD2(1, 0)),
                (SIMD2(outline.maxX, outline.bottom + corner), SIMD2(0, 1)),
                (SIMD2(outline.maxX, outline.top), SIMD2(0, 1)),
            ]
            let joins = Self.joins(of: spine)
            var worstPoint = 0.0
            var worstTangent = 0.0
            for (s, join) in zip(joins, expected) {
                worstPoint = max(worstPoint, Self.norm(spine.point(at: s) - join.point))
                worstTangent = max(worstTangent, Self.norm(spine.frame(at: s).tangent - join.tangent))
            }
            #expect(worstPoint <= 1e-12, "endpoint off by \(worstPoint) pt")
            #expect(worstTangent <= 1e-12, "tangent off by \(worstTangent)")
            #expect(abs(joins[joins.count - 1] - spine.length) <= 1e-12)
        }
    }

    /// The curve is G² at every join, and its frame is the curve's own: `dP/ds = T`,
    /// `dT/ds = −κN` and `dN/ds = κT`, with `N = (T.y, −T.x)` and κ, at each primitive's
    /// middle, the plateau's `1/R_p` on a corner or 0.
    @Test func collarIsG2WithExactCurvature() throws {
        for housing in Self.everyHousing {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let joins = Self.joins(of: spine)
            let corner = outline.cornerRadius

            // Across each join: no gap, and no more turn than the corner's plateau allows.
            let step = 1e-7
            let sharpest = 1 / EasedBend.plateauRadius(radius: corner)
            var worstGap = 0.0
            var worstTurn = 0.0
            for join in joins.dropFirst().dropLast() {
                let gap = Self.norm(spine.point(at: join + step) - spine.point(at: join - step))
                let turn = Self.norm(spine.frame(at: join + step).tangent - spine.frame(at: join - step).tangent)
                worstGap = max(worstGap, gap - 2 * step)
                worstTurn = max(worstTurn, turn - 2 * step * sharpest)
            }
            #expect(worstGap <= 1e-12, "join gap \(worstGap) pt beyond the arc between samples")
            #expect(worstTurn <= 1e-12, "join turn \(worstTurn) beyond the curvature bound")

            let curvatures = [0, sharpest, 0, sharpest, 0]
            var wrongCurvature = 0
            for (index, curvature) in curvatures.enumerated() where joins[index + 1] > joins[index] {
                if abs(spine.frame(at: (joins[index] + joins[index + 1]) / 2).curvature - curvature) > 1e-9
                    * abs(curvature)
                {
                    wrongCurvature += 1
                }
            }
            #expect(wrongCurvature == 0)

            let h = 1e-4
            var worstVelocity = 0.0
            var worstTurning = 0.0
            var worstNormalTurning = 0.0
            var worstFrame = 0.0
            for k in 0...4000 {
                let s = spine.length * Double(k) / 4000
                guard joins.allSatisfy({ abs($0 - s) > 2 * h }) else { continue }
                let frame = spine.frame(at: s)
                let before = spine.frame(at: s - h)
                let after = spine.frame(at: s + h)
                let velocity = (spine.point(at: s + h) - spine.point(at: s - h)) / (2 * h)
                let turning = (after.tangent - before.tangent) / (2 * h)
                let normalTurning = (after.normal - before.normal) / (2 * h)
                worstVelocity = max(worstVelocity, Self.norm(velocity - frame.tangent))
                worstTurning = max(worstTurning, Self.norm(turning + frame.curvature * frame.normal))
                worstNormalTurning = max(worstNormalTurning, Self.norm(normalTurning - frame.curvature * frame.tangent))
                let rightNormal = SIMD2(frame.tangent.y, -frame.tangent.x)
                worstFrame = max(worstFrame, abs(Self.norm(frame.tangent) - 1) + Self.norm(frame.normal - rightNormal))
            }
            #expect(worstVelocity <= 1e-7, "dP/ds off T by \(worstVelocity)")
            #expect(worstTurning <= 1e-7, "dT/ds off −κN by \(worstTurning)")
            #expect(worstNormalTurning <= 1e-7, "dN/ds off κT by \(worstNormalTurning)")
            #expect(worstFrame <= 1e-14)
        }
    }

    /// Both sides are one geometry: the curve, its frame and its chart all mirror across the
    /// housing's axis, with the arc length running back from the far end.
    @Test func collarIsSymmetricAboutTheHousingAxis() throws {
        for (index, housing) in Self.everyHousing.enumerated() {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let joins = Self.joins(of: spine)
            var worstPoint = 0.0
            var worstTangent = 0.0
            var curvatureBreaks = 0
            for k in 0...2000 {
                let s = spine.length * Double(k) / 2000
                let opposite = spine.length - s
                worstPoint = max(
                    worstPoint, Self.norm(spine.point(at: opposite) - Self.mirror(spine.point(at: s), outline)))
                let frame = spine.frame(at: s)
                let mirrored = spine.frame(at: opposite)
                worstTangent = max(
                    worstTangent, Self.norm(mirrored.tangent - SIMD2(frame.tangent.x, -frame.tangent.y)))
                // The ramps' curvature is read at `s` and `S − s`, which round apart.
                if joins.allSatisfy({ abs($0 - s) > 1e-9 }), abs(frame.curvature - mirrored.curvature) > 1e-12 {
                    curvatureBreaks += 1
                }
            }
            #expect(worstPoint <= 1e-12)
            #expect(worstTangent <= 1e-12)
            #expect(curvatureBreaks == 0)

            let noise = MercuryNoise(seed: 0x4D49_5252_4F52_0000 | UInt64(index))
            let box = Self.canvasBox(outline)
            var worstChart = 0.0
            var nilMismatches = 0
            for counter in UInt64(0)..<4000 {
                let point = Self.draw(noise, counter: counter, in: box)
                switch (spine.chart(at: point), spine.chart(at: Self.mirror(point, outline))) {
                case (nil, nil):
                    continue
                case (let chart?, let image?):
                    worstChart = max(
                        worstChart,
                        abs(chart.arcLength + image.arcLength - spine.length),
                        abs(chart.normalOffset - image.normalOffset),
                        Self.norm(image.normal - SIMD2(-chart.normal.x, chart.normal.y))
                    )
                default:
                    nilMismatches += 1
                }
            }
            #expect(nilMismatches == 0)
            #expect(worstChart <= 1e-12)
        }
    }

    // MARK: - The chart

    /// Every offset the collar can draw, out to its deepest haze, charts back to the `(s, n)` it was
    /// laid at: what is drawn has a unique nearest point everywhere, beside a wall right up to the
    /// screen's top edge included.
    @Test func chartRoundTripsEveryOffsetTheCollarCanDraw() {
        for housing in Self.everyHousing {
            let spine = MercurySpine(collar: housing.outline)
            var worstArc = 0.0
            var worstOffset = 0.0
            var misses = 0
            for k in 0...4000 {
                let s = spine.length * Double(k) / 4000
                let normal = spine.frame(at: s).normal
                for fraction in [1.0 / 64, 0.25, 0.5, 0.75, 1] {
                    let offset = Self.deepestHaze * fraction
                    guard let chart = spine.chart(at: spine.point(at: s) + offset * normal) else {
                        misses += 1
                        continue
                    }
                    worstArc = max(worstArc, abs(chart.arcLength - s))
                    worstOffset = max(worstOffset, abs(chart.normalOffset - offset))
                }
            }
            #expect(misses == 0)
            #expect(worstArc <= 1e-9, "arc length round trip off by \(worstArc)")
            #expect(worstOffset <= 1e-9, "normal offset round trip off by \(worstOffset)")
        }
    }

    /// The closed-form chart is the exact nearest point.
    ///
    /// Random points outside the housing and within 20 pt of the curve, against a brute-force
    /// scan of the outline resampled every 0.01 pt. Distances agree to 1e-6 on straight runs,
    /// where the resampling lies on the curve, and to 1e-4 on arcs, where a chord sags under
    /// 3e-6. On arcs, the foot point and arc length agree to 0.02 pt: projected onto a chord, a
    /// point `n` off the arc lands up to `n·spacing/2ρ` from its true foot.
    @Test func chartIsTheBruteForceNearestPoint() throws {
        let corpora = Self.realistic.map { ($0, 10_000) } + Self.clamped.map { ($0, 2_000) }
        for (index, (housing, count)) in corpora.enumerated() {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let oracle = ResampledOutline(outline: outline, spacing: 0.01)
            let noise = MercuryNoise(seed: 0x4E45_4152_4553_5400 | UInt64(index))
            let box = (
                minX: outline.minX - 22,
                maxX: outline.maxX + 22,
                minY: outline.bottom - 20,
                maxY: outline.top
            )
            var accepted = 0
            var misses = 0
            var wrongSide = 0
            var worstStraight = 0.0
            var worstCurved = 0.0
            var worstStraightFoot = 0.0
            var worstCurvedFoot = 0.0
            var counter: UInt64 = 0
            while accepted < count, counter < UInt64(4 * count) {
                let point = Self.draw(noise, counter: counter, in: box)
                counter += 1
                guard !Self.isInsideHousing(point, outline) else { continue }
                let nearest = oracle.nearest(to: point)
                guard nearest.distance <= 20 else { continue }
                accepted += 1
                guard let chart = spine.chart(at: point) else {
                    misses += 1
                    continue
                }
                let distanceError = abs(abs(chart.normalOffset) - nearest.distance)
                let foot = point - chart.normalOffset * chart.normal
                let footError = max(Self.norm(foot - nearest.foot), abs(chart.arcLength - nearest.arcLength))
                if nearest.nearArc {
                    worstCurved = max(worstCurved, distanceError)
                    worstCurvedFoot = max(worstCurvedFoot, footError)
                } else {
                    worstStraight = max(worstStraight, distanceError)
                    worstStraightFoot = max(worstStraightFoot, footError)
                }
                if nearest.distance > 1e-3, (chart.normalOffset > 0) != (nearest.side > 0) {
                    wrongSide += 1
                }
            }
            #expect(accepted == count)
            #expect(misses == 0)
            #expect(wrongSide == 0)
            #expect(worstStraight <= 1e-6, "straight-run distance off by \(worstStraight)")
            #expect(worstCurved <= 1e-4, "arc distance off by \(worstCurved)")
            #expect(worstStraightFoot <= 1e-6, "straight-run foot off by \(worstStraightFoot)")
            #expect(worstCurvedFoot <= 2e-2, "arc foot off by \(worstCurvedFoot)")
        }
    }

    /// `∇s = T/(1 + κn)` and `∇n = N`, by central differences of the chart itself. This is
    /// the curvilinear metric the field's normal relies on.
    @Test func chartGradientIsTheCurvilinearMetric() {
        for housing in Self.everyHousing {
            let spine = MercurySpine(collar: housing.outline)
            let joins = Self.joins(of: spine)
            let h = 1e-5
            var worstMetric = 0.0
            var worstArcGradient = 0.0
            var worstOffsetGradient = 0.0
            var misses = 0
            for k in 0..<400 {
                let s = spine.length * (Double(k) + 0.5) / 400
                guard joins.allSatisfy({ abs($0 - s) > 0.05 }) else { continue }
                let frame = spine.frame(at: s)
                for offset in [0.5, 1.5, 3.0] {
                    let point = spine.point(at: s) + offset * frame.normal
                    guard let chart = spine.chart(at: point),
                        let east = spine.chart(at: point + SIMD2(h, 0)),
                        let west = spine.chart(at: point - SIMD2(h, 0)),
                        let north = spine.chart(at: point + SIMD2(0, h)),
                        let south = spine.chart(at: point - SIMD2(0, h))
                    else {
                        misses += 1
                        continue
                    }
                    worstMetric = max(worstMetric, abs(chart.metric - (1 + frame.curvature * offset)))
                    let arcGradient =
                        SIMD2(east.arcLength - west.arcLength, north.arcLength - south.arcLength) / (2 * h)
                    let offsetGradient =
                        SIMD2(east.normalOffset - west.normalOffset, north.normalOffset - south.normalOffset) / (2 * h)
                    worstArcGradient = max(worstArcGradient, Self.norm(arcGradient - chart.tangent / chart.metric))
                    worstOffsetGradient = max(worstOffsetGradient, Self.norm(offsetGradient - chart.normal))
                }
            }
            #expect(misses == 0)
            #expect(worstMetric <= 1e-12, "metric off 1 + κn by \(worstMetric)")
            #expect(worstArcGradient <= 1e-6, "∇s off T/metric by \(worstArcGradient)")
            #expect(worstOffsetGradient <= 1e-6, "∇n off N by \(worstOffsetGradient)")
        }
    }

    /// Nil is exactly the rounded housing, extended up into the bezel, plus everything above
    /// the screen's top edge. Every other point below the top edge has a chart.
    @Test func chartIsNilExactlyInsideTheHousingAndAboveTheScreen() throws {
        for (index, housing) in Self.everyHousing.enumerated() {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let noise = MercuryNoise(seed: 0x484F_5553_494E_4700 | UInt64(index))
            var box = Self.canvasBox(outline)
            box.maxY += 10
            var excluded = 0
            var charted = 0
            var wrong = 0
            for counter in UInt64(0)..<20_000 {
                let point = Self.draw(noise, counter: counter, in: box)
                let isExcluded = point.y > outline.top || Self.isInsideHousing(point, outline)
                if isExcluded { excluded += 1 } else { charted += 1 }
                if (spine.chart(at: point) == nil) != isExcluded { wrong += 1 }
            }
            #expect(wrong == 0)
            #expect(excluded > 1000 && charted > 1000)
        }
    }

    /// The inner half of the ribbon falls under the black housing. Nothing there is drawn or hit, so
    /// the hardware's edge is the visible contact line. Only one sliver lies outside the housing: the
    /// strip, at most ``MercurySpine/rimGap`` deep, between a corner's circular rim and the squarer
    /// spine laid along it. That strip charts back to its own foot, so the body still meets the
    /// hardware.
    @Test func innerHalfLiesUnderTheHousing() throws {
        for housing in Self.everyHousing {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let joins = Self.joins(of: spine)
            var sampled = 0
            var drawn = 0
            var sliver = 0
            var strays = 0
            for k in 0...2000 {
                let s = spine.length * Double(k) / 2000
                let onCorner = (joins[1] < s && s < joins[2]) || (joins[3] < s && s < joins[4])
                let normal = spine.frame(at: s).normal
                for depth in [0.05, 0.25, 2, 8] {
                    let point = spine.point(at: s) - depth * normal
                    sampled += 1
                    guard let chart = spine.chart(at: point) else { continue }
                    if Self.isInsideHousing(point, outline) {
                        drawn += 1
                    } else if onCorner, depth <= spine.rimGap, abs(chart.arcLength - s) <= 1e-9,
                        abs(chart.normalOffset + depth) <= 1e-9
                    {
                        sliver += 1
                    } else {
                        strays += 1
                    }
                }
            }
            #expect(sampled > 3000)
            #expect(drawn == 0)
            #expect(strays == 0)
            #expect(sliver > 0)
        }
    }

    /// The wall alone charts everything beside it, however far out, up to the screen's top edge: `s`
    /// is how far down the point lies and `n` how far out. The veil stands there at its full depth,
    /// so a point handed to anything else would cut a notch in it and leave the hardware's straight
    /// wall in sight.
    @Test func theWallChartsEverythingBesideItUpToTheScreensTopEdge() throws {
        for housing in Self.realistic {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            var wrong = 0
            for outside in stride(from: 0.0, through: Self.deepestHaze, by: 0.5) {
                for depth in stride(from: 0.0, to: spine.regions.wall - 0.01, by: 0.25) {
                    let y = outline.top - depth
                    let left = spine.chart(at: SIMD2(outline.minX - outside, y))
                    let right = spine.chart(at: SIMD2(outline.maxX + outside, y))
                    guard let left, let right,
                        abs(left.arcLength - depth) <= 1e-12, abs(left.normalOffset - outside) <= 1e-12,
                        abs(right.arcLength - (spine.length - depth)) <= 1e-12,
                        abs(right.normalOffset - outside) <= 1e-12,
                        left.normal == SIMD2(-1, 0), right.normal == SIMD2(1, 0), left.metric == 1, right.metric == 1
                    else {
                        wrong += 1
                        continue
                    }
                }
            }
            #expect(wrong == 0)
        }
    }

    /// Past either end the walls run straight on up into the bezel, where nothing is charted: a body
    /// that sways along its spine carries its end out of sight, not over the menu bar.
    @Test func theWallsRunOnIntoTheBezelPastEitherEnd() throws {
        for housing in Self.realistic {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            for beyond in [0.5, 4.0, MercuryMetrics.maxSway] {
                let left = spine.point(at: -beyond)
                let right = spine.point(at: spine.length + beyond)
                #expect(Self.norm(left - SIMD2(outline.minX, outline.top + beyond)) <= 1e-12)
                #expect(Self.norm(right - SIMD2(outline.maxX, outline.top + beyond)) <= 1e-12)
                #expect(spine.frame(at: -beyond).tangent == SIMD2(0, -1))
                #expect(spine.frame(at: spine.length + beyond).tangent == SIMD2(0, 1))
                #expect(spine.chart(at: left) == nil && spine.chart(at: right) == nil)
            }
        }
    }

    /// Along the bottom run `s` depends on `x` alone, so the rasterizer may share one station sample
    /// per pixel column there. The walls and corners are not horizontal.
    @Test func horizontalRunsShareOneStationPerColumn() throws {
        for housing in Self.everyHousing {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let corner = outline.cornerRadius

            func sharesOneStation(_ points: [SIMD2<Double>]) -> Bool {
                let charts = points.compactMap { spine.chart(at: $0) }
                return charts.count == points.count
                    && charts.allSatisfy { $0.isHorizontal && $0.arcLength == charts[0].arcLength }
            }

            var wrong = 0
            // The slab's edge columns lie on the corner's boundary, where both primitives name the
            // same foot; stay a little inside it, and always include the axis.
            let middle = (outline.minX + outline.maxX) / 2
            let inside = stride(from: outline.minX + corner + 0.05, through: outline.maxX - corner - 0.05, by: 0.37)
            for x in [middle] + inside {
                let column = [0.0, 5, 17].map { SIMD2(x, outline.bottom - $0) }
                if !sharesOneStation(column) { wrong += 1 }
            }
            #expect(wrong == 0)

            let joins = Self.joins(of: spine)
            var horizontal = 0
            for k in 1..<400 {
                let along = joins[2] * Double(k) / 400
                for s in [along, spine.length - along] {
                    let point = spine.point(at: s) + spine.frame(at: s).normal
                    if spine.chart(at: point)?.isHorizontal != false { horizontal += 1 }
                }
            }
            #expect(horizontal == 0)
        }
    }

    // MARK: - The eased bends

    /// Every corner eases in and out: `κ` is continuous across every join and across each
    /// ramp's hand-over to its plateau, to 1e-9. It keeps its circle's footprint, `ρ` across and `ρ`
    /// down, and squares the circle off by `0.04873ρ` at its middle, ``MercurySpine/rimGap``. Its arc
    /// is `1.62051ρ` and its plateau turns at `1.14038/ρ`.
    @Test func bendsAreCurvatureContinuousAndKeepTheirFootprint() throws {
        for housing in Self.everyHousing {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let joins = Self.joins(of: spine)
            let cornerRamp = 0.15 * spine.regions.corner
            var handOvers = Array(joins.dropFirst().dropLast())
            handOvers += [
                joins[1] + cornerRamp, joins[2] - cornerRamp, joins[3] + cornerRamp, joins[4] - cornerRamp,
            ]
            var worstJump = 0.0
            for s in handOvers {
                worstJump = max(
                    worstJump, abs(spine.frame(at: s + 1e-9).curvature - spine.frame(at: s - 1e-9).curvature))
            }
            #expect(worstJump <= 1e-9, "curvature jumps by \(worstJump)")

            let corner = outline.cornerRadius
            #expect(Self.norm(spine.point(at: joins[2]) - spine.point(at: joins[1]) - SIMD2(corner, -corner)) <= 1e-12)
            #expect(abs(spine.regions.corner / corner - 1.62051) <= 1e-5)
            #expect(abs(spine.frame(at: (joins[1] + joins[2]) / 2).curvature * corner - 1.14038) <= 1e-5)

            // The corner's widest gap to the housing's circle, sampled, against `rimGap`.
            let centre = SIMD2(outline.minX + corner, outline.bottom + corner)
            var gap = -Double.infinity
            for k in 0...4000 {
                gap = max(
                    gap,
                    Self.norm(spine.point(at: joins[1] + spine.regions.corner * Double(k) / 4000) - centre) - corner)
            }
            #expect(abs(gap - spine.rimGap) <= 1e-9)
            #expect(abs(spine.rimGap - EasedBend.middleGap(radius: corner)) <= 1e-9)
            #expect(abs(spine.rimGap / corner - 0.04873) <= 1e-5)
        }
    }

    /// `rimDistance` is the point's distance outside the housing's own circular-cornered outline,
    /// rebuilt here from its rect.
    @Test func rimDistanceIsTheDistanceOutsideTheCircularHousing() throws {
        for (index, housing) in Self.everyHousing.enumerated() {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let noise = MercuryNoise(seed: 0x5249_4D44_4953_5400 | UInt64(index))
            let box = Self.canvasBox(outline)
            var charted = 0
            var worst = 0.0
            for counter in UInt64(0)..<20_000 {
                let point = Self.draw(noise, counter: counter, in: box)
                guard let chart = spine.chart(at: point) else { continue }
                charted += 1
                worst = max(worst, abs(chart.rimDistance - Self.distanceOutsideHousing(point, outline)))
            }
            #expect(charted > 2_000)
            #expect(worst <= 1e-12, "rimDistance off by \(worst)")
        }
    }

    /// Newton finds every ramp's foot within four steps anywhere the collar's deepest haze reaches.
    /// These are the steps the chart itself takes, and their feet are the chart's.
    @Test func rampFeetConvergeWithinFourNewtonSteps() throws {
        for housing in Self.everyHousing {
            let spine = MercurySpine(collar: housing.outline)
            let outline = try #require(Self.laidOutline(of: spine))
            let joins = Self.joins(of: spine)
            let corner = outline.cornerRadius
            let cornerRamp = 0.15 * spine.regions.corner
            var steps: [Int: Int] = [:]
            var mismatched = 0
            func record(_ foot: MercurySpine.RampFoot, chart: MercurySpine.Chart, at expected: Double) {
                steps[foot.newtonSteps ?? 0, default: 0] += 1
                if abs(chart.arcLength - expected) > 1e-9 { mismatched += 1 }
            }
            for x in stride(from: outline.minX - Self.deepestHaze, through: outline.minX + corner, by: 0.17) {
                for y in stride(from: outline.bottom - Self.deepestHaze, through: outline.bottom + corner, by: 0.17) {
                    guard let chart = spine.chart(at: SIMD2(x, y)) else { continue }
                    if chart.arcLength > joins[1], chart.arcLength < joins[1] + cornerRamp {
                        let foot = spine.rampFoot(across: outline.minX - x, along: outline.bottom + corner - y)
                        record(foot, chart: chart, at: joins[1] + cornerRamp * foot.fraction)
                    } else if chart.arcLength > joins[2] - cornerRamp, chart.arcLength < joins[2] {
                        let foot = spine.rampFoot(across: outline.bottom - y, along: outline.minX + corner - x)
                        record(foot, chart: chart, at: joins[2] - cornerRamp * foot.fraction)
                    }
                }
            }
            #expect(steps.values.reduce(0, +) > 1_000)
            #expect(steps.keys.allSatisfy { (1...4).contains($0) }, "Newton steps \(steps.sorted { $0.key < $1.key })")
            #expect(mismatched == 0)
        }
    }

    // MARK: - Helpers

    private static func laidOutline(of spine: MercurySpine) -> MercurySpine.Outline? {
        guard case .collar(let outline) = spine.kind else { return nil }
        return outline
    }

    /// How far from the spine the haze ends where a chin at the ceiling hangs from the flared veil,
    /// which is deeper than any station can draw: the flare is beside the walls, the chin under them.
    private static let deepestHaze = MercuryHaze.reach(
        veil: MercuryHaze.veil(MercuryHaze.veilDepth, at: 0).depth, body: Housing.ceiling)

    /// The six arc lengths at which one primitive hands over to the next, from the top of the left
    /// wall to the top of the right one.
    private static func joins(of spine: MercurySpine) -> [Double] {
        let regions = spine.regions
        let pieces = [regions.wall, regions.corner, regions.bottom, regions.corner, regions.wall]
        var joins = [0.0]
        for piece in pieces {
            joins.append(joins[joins.count - 1] + piece)
        }
        return joins
    }

    /// Strictly inside the rounded housing, extended up into the bezel, from the outline alone.
    private static func isInsideHousing(_ point: SIMD2<Double>, _ outline: MercurySpine.Outline) -> Bool {
        guard point.x > outline.minX, point.x < outline.maxX, point.y > outline.bottom else { return false }
        let corner = outline.cornerRadius
        let centreX = Swift.min(Swift.max(point.x, outline.minX + corner), outline.maxX - corner)
        let centreY = Swift.max(point.y, outline.bottom + corner)
        return hypot(point.x - centreX, point.y - centreY) < corner
    }

    /// How far a point lies outside the housing's own outline: its circular-cornered rect,
    /// extended up into the bezel.
    private static func distanceOutsideHousing(_ point: SIMD2<Double>, _ outline: MercurySpine.Outline) -> Double {
        let corner = outline.cornerRadius
        if point.y >= outline.bottom + corner { return Swift.max(outline.minX - point.x, point.x - outline.maxX) }
        if point.x >= outline.minX + corner, point.x <= outline.maxX - corner { return outline.bottom - point.y }
        let centreX = Swift.min(Swift.max(point.x, outline.minX + corner), outline.maxX - corner)
        return hypot(point.x - centreX, point.y - (outline.bottom + corner)) - corner
    }

    private static func mirror(_ point: SIMD2<Double>, _ outline: MercurySpine.Outline) -> SIMD2<Double> {
        SIMD2(outline.minX + outline.maxX - point.x, point.y)
    }

    private static func norm(_ vector: SIMD2<Double>) -> Double {
        hypot(vector.x, vector.y)
    }

    private typealias Box = (minX: Double, maxX: Double, minY: Double, maxY: Double)

    /// Everything around the housing the collar's haze can reach.
    private static func canvasBox(_ outline: MercurySpine.Outline) -> Box {
        (
            outline.minX - deepestHaze, outline.maxX + deepestHaze, outline.bottom - deepestHaze, outline.top
        )
    }

    private static func draw(_ noise: MercuryNoise, counter: UInt64, in box: Box) -> SIMD2<Double> {
        SIMD2(
            box.minX + (box.maxX - box.minX) * noise.uniform(stream: 0, counter: counter),
            box.minY + (box.maxY - box.minY) * noise.uniform(stream: 1, counter: counter)
        )
    }
}

/// The spine's outline rebuilt from the housing's rect and resampled every `spacing` of arc,
/// with a brute-force nearest point over every segment.
///
/// Nothing here reads the spine's evaluators. Each bend comes from its curvature profile alone
/// (``EasedBend``), its points integrated here by Simpson's rule, and arc length comes from
/// each primitive's own length. Segments of a straight run lie on it, so distances there are
/// exact, while a chord sags at most `spacing²κ/8` off a bend.
///
/// The scan prunes by bounding boxes, groups of blocks first and then blocks of segments, and
/// skips one only when its box is already farther away than some point of the curve. So it
/// returns exactly what an exhaustive scan would.
private struct ResampledOutline {
    struct Nearest {
        var distance: Double
        var foot: SIMD2<Double>
        var arcLength: Double
        /// The nearest segment, or one beside it, lies on an arc. The oracle is then only as
        /// good as the chord's sag.
        var nearArc: Bool
        /// Positive on the right of the traversal, the side the spine's normal points to.
        var side: Double
    }

    private enum Piece {
        case line(SIMD2<Double>, SIMD2<Double>)
        /// A bend of footprint `radius` from `start`, leaving along `direction` and turning
        /// counter-clockwise.
        case bend(start: SIMD2<Double>, direction: SIMD2<Double>, radius: Double)
    }

    private typealias Box = (minX: Double, maxX: Double, minY: Double, maxY: Double)

    /// Segments per block, and blocks per group.
    private static let blockSize = 64
    private static let groupSize = 8

    private var xs: [Double] = []
    private var ys: [Double] = []
    private var arcLengths: [Double] = []
    /// One entry per segment.
    private var onArc: [Bool] = []
    private var blocks: [Box] = []
    private var groups: [Box] = []

    init(outline: MercurySpine.Outline, spacing: Double) {
        let corner = outline.cornerRadius
        let (left, right, top, bottom) = (outline.minX, outline.maxX, outline.top, outline.bottom)
        let pieces: [Piece] = [
            .line(SIMD2(left, top), SIMD2(left, bottom + corner)),
            .bend(start: SIMD2(left, bottom + corner), direction: SIMD2(0, -1), radius: corner),
            .line(SIMD2(left + corner, bottom), SIMD2(right - corner, bottom)),
            .bend(start: SIMD2(right - corner, bottom), direction: SIMD2(1, 0), radius: corner),
            .line(SIMD2(right, bottom + corner), SIMD2(right, top)),
        ]
        var start = 0.0
        for piece in pieces {
            let pieceLength: Double
            let isBend: Bool
            switch piece {
            case .line(let from, let to):
                pieceLength = hypot(to.x - from.x, to.y - from.y)
                isBend = false
            case .bend(_, _, let radius):
                pieceLength = EasedBend.arc(radius: radius)
                isBend = true
            }
            guard pieceLength > 0 else { continue }
            let count = Int((pieceLength / spacing).rounded(.up))
            // A bend's drift `∫(sin θ, cos θ)`, accumulated interval by interval.
            var drift = SIMD2<Double>.zero
            for index in (xs.isEmpty ? 0 : 1)...count {
                let fraction = Double(index) / Double(count)
                let point: SIMD2<Double>
                switch piece {
                case .line(let from, let to):
                    point = from + fraction * (to - from)
                case .bend(let origin, let direction, _):
                    if index > 0 {
                        drift += EasedBend.drift(from: Double(index - 1) / Double(count), to: fraction, steps: 8)
                    }
                    let across = SIMD2(-direction.y, direction.x)
                    point = origin + pieceLength * (drift.y * direction + drift.x * across)
                }
                xs.append(point.x)
                ys.append(point.y)
                arcLengths.append(start + fraction * pieceLength)
                if index > 0 { onArc.append(isBend) }
            }
            start += pieceLength
        }
        blocks = boxes(spanning: Self.blockSize)
        groups = boxes(spanning: Self.blockSize * Self.groupSize)
    }

    func nearest(to point: SIMD2<Double>) -> Nearest {
        let groupSpan = Self.blockSize * Self.groupSize
        // Every group's and block's first vertex lies on the curve, so each one bounds the answer.
        var bound = Double.infinity
        for group in groups.indices {
            bound = Swift.min(bound, squaredDistance(from: point, toVertex: group * groupSpan))
        }
        let reachable = groups.indices.filter { squaredDistance(from: point, to: groups[$0]) <= bound }
        for group in reachable {
            for block in blockIndices(of: group) {
                bound = Swift.min(bound, squaredDistance(from: point, toVertex: block * Self.blockSize))
            }
        }
        var closest = (squared: Double.infinity, segment: 0, fraction: 0.0)
        for group in reachable where squaredDistance(from: point, to: groups[group]) <= bound {
            for block in blockIndices(of: group) where squaredDistance(from: point, to: blocks[block]) <= bound {
                let first = block * Self.blockSize
                for index in first..<Swift.min(first + Self.blockSize, onArc.count) {
                    let ax = xs[index]
                    let ay = ys[index]
                    let ex = xs[index + 1] - ax
                    let ey = ys[index + 1] - ay
                    let along = ((point.x - ax) * ex + (point.y - ay) * ey) / (ex * ex + ey * ey)
                    let clamped = Swift.min(Swift.max(along, 0), 1)
                    let fx = ax + clamped * ex - point.x
                    let fy = ay + clamped * ey - point.y
                    let squared = fx * fx + fy * fy
                    if squared < closest.squared {
                        closest = (squared, index, clamped)
                        bound = Swift.min(bound, squared)
                    }
                }
            }
        }
        let segment = closest.segment
        let start = SIMD2(xs[segment], ys[segment])
        let edge = SIMD2(xs[segment + 1], ys[segment + 1]) - start
        let foot = start + closest.fraction * edge
        let neighbours = Swift.max(segment - 1, 0)...Swift.min(segment + 1, onArc.count - 1)
        return Nearest(
            distance: closest.squared.squareRoot(),
            foot: foot,
            arcLength: arcLengths[segment] + closest.fraction * (arcLengths[segment + 1] - arcLengths[segment]),
            nearArc: onArc[neighbours].contains(true),
            side: (point.x - foot.x) * edge.y - (point.y - foot.y) * edge.x
        )
    }

    /// Bounding boxes of consecutive runs of `span` segments, each including its closing vertex.
    private func boxes(spanning span: Int) -> [Box] {
        stride(from: 0, to: onArc.count, by: span).map { first in
            var box = (minX: xs[first], maxX: xs[first], minY: ys[first], maxY: ys[first])
            for vertex in first...Swift.min(first + span, onArc.count) {
                box.minX = Swift.min(box.minX, xs[vertex])
                box.maxX = Swift.max(box.maxX, xs[vertex])
                box.minY = Swift.min(box.minY, ys[vertex])
                box.maxY = Swift.max(box.maxY, ys[vertex])
            }
            return box
        }
    }

    private func blockIndices(of group: Int) -> Range<Int> {
        group * Self.groupSize..<Swift.min((group + 1) * Self.groupSize, blocks.count)
    }

    private func squaredDistance(from point: SIMD2<Double>, toVertex vertex: Int) -> Double {
        let dx = xs[vertex] - point.x
        let dy = ys[vertex] - point.y
        return dx * dx + dy * dy
    }

    /// Zero inside the box, and a lower bound for every segment the box holds.
    private func squaredDistance(from point: SIMD2<Double>, to box: Box) -> Double {
        let dx = Swift.max(Swift.max(box.minX - point.x, point.x - box.maxX), 0)
        let dy = Swift.max(Swift.max(box.minY - point.y, point.y - box.maxY), 0)
        return dx * dx + dy * dy
    }
}

/// The eased bend rebuilt from its curvature profile alone, as the spine is specified: over
/// the first and last `q = 0.15` of its arc the curvature rises as `sin²` from 0 to the
/// plateau's, which holds between them; the whole turns a quarter turn and keeps the footprint
/// of a circle of radius `r`. Nothing here reads the spine: the turn is closed form, and every
/// position is integrated here by composite Simpson.
private enum EasedBend {
    static let rampShare = 0.15
    /// The plateau's turn per unit of the bend's arc fraction, `π/2(1 − q)`.
    static let plateauTurn = Double.pi / (2 * (1 - rampShare))
    /// Each ramp's whole turn, `θ_q`.
    static let rampTurn = plateauTurn * rampShare / 2

    /// The turn at the arc fraction `t`.
    static func turn(at t: Double) -> Double {
        let q = rampShare
        if t <= q { return plateauTurn * (t / 2 - q / (2 * Double.pi) * sin(Double.pi * t / q)) }
        if t >= 1 - q { return Double.pi / 2 - turn(at: 1 - t) }
        return plateauTurn * (t - q / 2)
    }

    /// `∫(sin θ, cos θ)` over the arc fractions `from…to`, by composite Simpson in `steps` panels.
    static func drift(from start: Double, to end: Double, steps: Int) -> SIMD2<Double> {
        let width = (end - start) / Double(steps)
        var sum = SIMD2<Double>.zero
        for index in 0...steps {
            let weight: Double = index == 0 || index == steps ? 1 : (index % 2 == 1 ? 4 : 2)
            let angle = turn(at: start + Double(index) * width)
            sum += weight * SIMD2(sin(angle), cos(angle))
        }
        return sum * (width / 3)
    }

    /// `r/S`, the footprint per unit of arc.
    static let footprint = drift(from: 0, to: 1, steps: 40_000).y

    static func arc(radius: Double) -> Double { radius / footprint }

    static func plateauRadius(radius: Double) -> Double { arc(radius: radius) / plateauTurn }

    /// How far the bend's middle stands outside its circle: the plateau's centre lies `R_p`
    /// back along the normal where the first ramp ends, `c` from the circle's centre on each
    /// axis, so the middle is `√2·c + R_p` from it.
    static func middleGap(radius: Double) -> Double {
        let arc = arc(radius: radius)
        let rampEnd = arc * drift(from: 0, to: rampShare, steps: 4_000)
        let inset = radius - rampEnd.x - plateauRadius(radius: radius) * cos(rampTurn)
        return 2.0.squareRoot() * inset + plateauRadius(radius: radius) - radius
    }
}
