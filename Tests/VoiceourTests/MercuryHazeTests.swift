import Foundation
import Testing

@testable import Voiceour

/// The collar's cross-section at the depths a body really draws, from the film it melts into to the
/// deepest chin, at both raster scales and with both kinds of edge, and the veil it stands on.
struct MercuryHazeTests {
    private static let depths = [0.02, 0.3, 1, 3, 8, 17.5, 24]

    /// Liquid `body` deep over a veil `veil` deep, sloping as a chin does.
    private static func sections(body: Double, veil: Double = 0) -> [MercuryHaze.Section] {
        [0.5, 1].flatMap { pixelSize in
            [false, true].map { isCrisp in
                MercuryHaze.Section(
                    depth: MercuryHaze.Depth(veil: veil, veilSlope: 0, body: body, bodySlope: 0.4),
                    pixelSize: pixelSize,
                    isCrisp: isCrisp
                )
            }
        }
    }

    /// What a click finds is what the eye sees: the hit test reads the silhouette, and the drawn
    /// body is half transparent exactly there, falls all the way out, and has left nothing a
    /// reader could see by its reach. A body a point deep or more is opaque at the rim, where it
    /// covers the seam; a thinner film fades by its area instead.
    @Test(arguments: depths)
    func theEdgeIsHalfTransparentExactlyOnTheSilhouette(depth: Double) {
        for section in Self.sections(body: depth) {
            #expect(section.coverage(at: depth) == 0.5)
            #expect(section.reach >= depth && section.reach < 2 * depth)
            let profile = stride(from: 0.0, through: 1, by: 0.01).map { section.coverage(at: $0 * section.reach) }
            #expect(zip(profile, profile.dropFirst()).allSatisfy { $0 >= $1 })
            if depth >= 1 {
                #expect(profile[0] == 1)
                #expect(section.coverage(at: section.reach) < 0.01)
            }
        }
    }

    /// The ink is the hardware's own black at the rim whatever the depth, keeps a film a few points
    /// deep black to its edge, so a body just leaving the notch is black before it lights, and has
    /// cleared by the silhouette of a speaking chin.
    @Test func theInkKeepsAFilmBlackAndClearsUnderTheHousing() {
        for depth in Self.depths {
            for section in Self.sections(body: depth) {
                #expect(section.light(at: 0) == 0)
                let light = section.light(at: depth)
                if depth <= 3 { #expect(light < 0.05, "\(depth) pt") }
                if depth >= 17.5 { #expect(light == 1, "\(depth) pt") }
            }
        }
    }

    /// Light shows only where there is liquid. The veil alone is black at every offset, however deep
    /// it stands, so it reads as the notch grown rather than as a lit frame around it, and the light
    /// rises with the liquid that lies over it.
    @Test func onlyTheLiquidLightsTheVeil() {
        let veil = MercuryHaze.veilDepth
        for section in Self.sections(body: 0, veil: veil) {
            #expect(stride(from: 0, through: section.reach, by: 0.25).allSatisfy { section.light(at: $0) == 0 })
            #expect(section.coverage(at: veil) == 0.5)
        }
        let lights = [2.0, 5, 10, 17.5].map { body in
            let section = Self.sections(body: body, veil: veil)[0]
            return section.light(at: (veil * veil + body * body).squareRoot())
        }
        #expect(zip(lights, lights.dropFirst()).allSatisfy { $0 < $1 }, "\(lights)")
        #expect(lights[0] < 0.1 && lights[3] > 0.9, "\(lights)")
    }

    /// The veil comes and goes with the body: none of it without one, all of it from 10 pt of
    /// half-height on, which every pose stands deeper than, and never less for a deeper body. It
    /// flares into the screen's top edge and only thins away from it, at the rate it reports.
    @Test func theVeilFollowsTheBodyAndFlaresIntoTheBezel() {
        #expect(MercuryHaze.veil(halfHeight: 0) == 0)
        #expect(MercuryHaze.veil(halfHeight: MercuryHaze.veilFullDepth) == MercuryHaze.veilDepth)
        let growth = stride(from: 0.0, through: 24, by: 0.1).map(MercuryHaze.veil(halfHeight:))
        #expect(zip(growth, growth.dropFirst()).allSatisfy { $0 <= $1 })

        let depth = MercuryHaze.veilDepth
        #expect(MercuryHaze.veil(depth, at: 0).depth == depth * (1 + MercuryHaze.flare))
        #expect(abs(MercuryHaze.veil(depth, at: 60).depth - depth) < 1e-3)
        for distance in stride(from: 0.5, through: 60, by: 0.5) {
            let here = MercuryHaze.veil(depth, at: distance)
            let rate =
                (MercuryHaze.veil(depth, at: distance + 1e-4).depth
                    - MercuryHaze.veil(depth, at: distance - 1e-4).depth) / 2e-4
            #expect(here.slope < 0 && abs(here.slope - rate) < 1e-6)
        }
    }
}
