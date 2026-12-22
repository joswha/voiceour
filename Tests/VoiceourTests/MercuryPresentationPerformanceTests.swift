import Foundation
import Testing

@testable import Voiceour

struct MercuryPresentationPerformanceTests {
    @Test func conductorLookupTracksTheExactMercuryFresnel() {
        var maximumError = 0.0
        for index in 0...10_000 {
            let cosine = 1e-4 + (1 - 1e-4) * Double(index) / 10_000
            let exact = MercuryOptics.exactFresnel(cosine: cosine)
            let sampled = MercuryOptics.fresnel(cosine: cosine)
            maximumError = Swift.max(maximumError, abs(exact.x - sampled.x))
            maximumError = Swift.max(maximumError, abs(exact.y - sampled.y))
            maximumError = Swift.max(maximumError, abs(exact.z - sampled.z))
        }

        #expect(maximumError < 1e-4)
        #expect(MercuryOptics.fresnel(cosine: 1e-4).min() > 0.999)
    }

    @Test func transferLookupNeverMovesAChannelByMoreThanOneCodeValue() {
        for index in 0...100_000 {
            let linear = Double(index) / 100_000
            let exact = Self.byte(MercuryOptics.exactEncodeSRGB(linear))
            let sampled = Self.byte(MercuryOptics.encodeSRGB(linear))
            #expect(abs(Int(exact) - Int(sampled)) <= 1)
            let opaque = MercuryOptics.encodedByte(linear, coverage: 1)
            #expect(abs(Int(exact) - Int(opaque)) <= 1)
        }
    }

    @Test func responseLookupPreservesAnchorsMonotonicityAndCeiling() throws {
        let response = try #require(
            MercuryDisplayResponse.solve(
                sceneMedian: 2,
                sceneHighlight: 80,
                medianTarget: 0.32,
                highlightTarget: 0.87,
                ceiling: 0.94
            )
        )
        let lookup = MercuryDisplayLookup(response: response)
        var previous = 0.0
        var maximumError = 0.0
        for index in 0...20_000 {
            let exponent = -12 + 24 * Double(index) / 20_000
            let scene = Foundation.exp(exponent)
            let mapped = lookup.map(scene)
            maximumError = Swift.max(maximumError, abs(mapped - response.map(scene)))
            #expect(mapped >= previous)
            #expect(mapped < response.ceiling)
            previous = mapped
        }

        #expect(maximumError < 1e-4)
        #expect(abs(lookup.map(response.sceneMedian) - 0.32) < 1e-4)
        #expect(abs(lookup.map(response.sceneHighlight) - 0.87) < 1e-4)

        let tints = [
            SIMD3<Double>(1, 1, 1),
            SIMD3<Double>(1.4, 0.8, 0.5),
            SIMD3<Double>(0.5, 1.3, 0.9),
            SIMD3<Double>(2.4, 0.3, 0.1),
        ]
        for index in 0...2_000 {
            let radiance = exp(-4 + 10 * Double(index) / 2_000)
            for tint in tints {
                let exact = response.map(radiance * tint)
                let sampled = lookup.map(radiance * tint)
                for channel in 0..<3 {
                    let exactByte = Self.byte(MercuryOptics.exactEncodeSRGB(exact[channel]))
                    let sampledByte = Self.byte(MercuryOptics.exactEncodeSRGB(sampled[channel]))
                    #expect(abs(Int(exactByte) - Int(sampledByte)) <= 1)
                }
            }
        }
    }

    /// The binomial view direction against the exact one, over every point the island's canvas
    /// or the largest collar canvas, around the wide notch, can shade, and every crown height a
    /// body under that layout's ceiling, on a collar over the reach of its haze and veil, can lift
    /// at the roundest crown a look can choose. The error stays inside the alternating series' first
    /// omitted term, `35q⁴/128` with `q` at the canvas's far corner under the tallest crown: about
    /// 2e-10 on the island, where `q < 0.0052`, and 3.2e-9 at the collar's far corners, where
    /// `q < 0.0105`.
    @Test func finiteEyeApproximationIsSubpixelExactAcrossEveryCanvas() {
        for layout in [RecordingOverlayLayout.island, .forDisplay(.fixtureWideNotch)] {
            let halfWidth = Double(layout.canvasRect.width) / 2
            let halfHeight = Double(layout.canvasRect.height) / 2
            let ceiling = layout.spine.maxHalfHeight
            let lifted =
                layout.kind == .collar ? MercuryHaze.reach(veil: MercuryHaze.veilDepth, body: ceiling) : ceiling
            let crown = (MercuryTune.crownAspectRange.upperBound * lifted).rounded(.up)
            let depth = MercuryMetrics.eyeDistance - crown
            let q = (halfWidth * halfWidth + halfHeight * halfHeight) / (depth * depth)
            let worst = Self.worstViewDirectionError(halfWidth: halfWidth, halfHeight: halfHeight, tallestCrown: crown)
            #expect(worst <= 35 * pow(q, 4) / 128, "\(layout.canvasRect.size)")
        }
    }

    @Test func octahedralRoomMapRoundTripsTheSphereAndExtendsItsBorder() {
        let golden = Double.pi * (3 - 5.0.squareRoot())
        for index in 0..<20_000 {
            let z = 1 - 2 * (Double(index) + 0.5) / 20_000
            let radius = Swift.max(0, 1 - z * z).squareRoot()
            let angle = golden * Double(index)
            let direction = SIMD3<Float>(
                Float(radius * cos(angle)),
                Float(radius * sin(angle)),
                Float(z)
            )
            let decoded = MercuryOctahedralMap.decode(MercuryOctahedralMap.encode(direction))
            #expect(abs(1 - (direction * decoded).sum()) < 2e-6)
        }

        for point in [
            SIMD2<Float>(-1.02, -0.4),
            SIMD2<Float>(1.02, 0.4),
            SIMD2<Float>(0.4, -1.02),
            SIMD2<Float>(-0.4, 1.02),
        ] {
            let direction = MercuryOctahedralMap.decode(point)
            #expect(direction.x.isFinite)
            #expect(direction.y.isFinite)
            #expect(direction.z.isFinite)
            #expect(abs(1 - (direction * direction).sum()) < 2e-6)
        }
    }

    @Test func displayCadenceUsesTheAttachedScreensNativeRateUpTo120Hz() {
        #expect(MercuryFrameRate.presentationFramesPerSecond(screenMaximum: 120) == 120)
        #expect(MercuryFrameRate.presentationFramesPerSecond(screenMaximum: 60) == 60)
        #expect(MercuryFrameRate.presentationFramesPerSecond(screenMaximum: 75) == 75)
        #expect(MercuryFrameRate.presentationFramesPerSecond(screenMaximum: 144) == 120)
        #expect(MercuryFrameRate.presentationFramesPerSecond(screenMaximum: 0) == 60)
        let promotion = MercuryFrameRate.preferredFrameRateRange(screenMaximum: 120)
        #expect(promotion.minimum == 120)
        #expect(promotion.maximum == 120)
        let standard = MercuryFrameRate.preferredFrameRateRange(screenMaximum: 60)
        #expect(standard.minimum == 60)
        #expect(standard.maximum == 60)
        let capped = MercuryFrameRate.preferredFrameRateRange(screenMaximum: 144)
        #expect(capped.minimum == 120)
        #expect(capped.maximum == 120)
        #expect(capped.preferred == 120)
    }

    @Test func theMagnifiedPreviewCapsPresentationButFollowsSlowerScreens() {
        for (maximum, expected) in [(120, 60), (60, 60), (48, 48), (0, 60)] {
            let range = MercuryFrameRate.preferredFrameRateRange(screenMaximum: maximum, isPreview: true)
            #expect(range.maximum == Float(expected))
            #expect(range.preferred == Float(expected))
        }
    }

    private static func worstViewDirectionError(halfWidth: Double, halfHeight: Double, tallestCrown: Double) -> Double {
        var worst = 0.0
        for horizontal in stride(from: -halfWidth, through: halfWidth, by: 1.0) {
            for vertical in stride(from: -halfHeight, through: halfHeight, by: 1.0) {
                for crownHeight in stride(from: 0.0, through: tallestCrown, by: 1.0) {
                    let exact = MercuryOptics.exactViewDirection(
                        horizontal: horizontal,
                        vertical: vertical,
                        crownHeight: crownHeight
                    )
                    let approximate = MercuryOptics.viewDirection(
                        horizontal: horizontal,
                        vertical: vertical,
                        crownHeight: crownHeight
                    )
                    let difference = exact - approximate
                    worst = Swift.max(worst, abs(difference.x), abs(difference.y), abs(difference.z))
                }
            }
        }
        return worst
    }

    private static func byte(_ value: Double) -> UInt8 {
        UInt8(Swift.min(255, Swift.max(0, Int((value * 255).rounded()))))
    }
}
