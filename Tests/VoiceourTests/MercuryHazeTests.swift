import Foundation
import Testing

@testable import Voiceour

/// The collar's cross-section at the depths a body really draws, from the film it melts into to the
/// deepest chin, at both raster scales and with both kinds of edge.
struct MercuryHazeTests {
    private static let depths = [0.02, 0.3, 1, 3, 8, 17.5, 24]

    private static func sections(depth: Double) -> [MercuryHaze.Section] {
        [0.5, 1].flatMap { pixelSize in
            [false, true].map { isCrisp in
                MercuryHaze.Section(depth: depth, slope: 0.4, pixelSize: pixelSize, isCrisp: isCrisp)
            }
        }
    }

    /// What a click finds is what the eye sees: the hit test reads the silhouette, and the drawn
    /// body is half transparent exactly there, falls all the way out, and has left nothing a
    /// reader could see by its reach. A body a point deep or more is opaque at the rim, where it
    /// covers the seam; a thinner film fades by its area instead.
    @Test(arguments: depths)
    func theEdgeIsHalfTransparentExactlyOnTheSilhouette(depth: Double) {
        for section in Self.sections(depth: depth) {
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
    /// deep black to its edge, so the notch's sides only soften, and has cleared by the silhouette
    /// of a speaking chin.
    @Test func theInkKeepsAFilmBlackAndClearsUnderTheHousing() {
        for depth in Self.depths {
            for section in Self.sections(depth: depth) {
                #expect(section.light(at: 0) == 0)
                let light = section.light(at: depth)
                if depth <= 3 { #expect(light < 0.05, "\(depth) pt") }
                if depth >= 17.5 { #expect(light == 1, "\(depth) pt") }
            }
        }
    }
}
