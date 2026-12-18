import Foundation
import Testing

@testable import VoiceourBench

@Suite("Bounded CTC search")
struct GraniteBeamTests {
    private func paths(_ scores: [Float], vocabulary: Int = 3, blank: Int = 0) -> [[Int]] {
        scores.withUnsafeBufferPointer { CTCBeam.paths(logits: $0, vocabulary: vocabulary, blank: blank) }
    }

    @Test func repeatedLabelsRequireAnInterveningBlank() {
        #expect(paths([0, 10, 0, 0, 10, 0]).first == [1])
        #expect(paths([0, 10, 0, 10, 0, 0, 0, 10, 0]).first == [1, 1])
        #expect(paths([10, 0, 0, 10, 0, 0]).first == [])
    }

    @Test func summingEquivalentAlignmentsCanBeatTheGreedyPath() {
        // Blank wins both frames, but three alignments of 1 outweigh the empty transcript.
        #expect(paths([0.1, 0, 0.1, 0], vocabulary: 2) == [[1], []])
    }

    @Test func keepsBlankEvenBelowTheEightBestSymbolsAndBreaksTiesByID() {
        let scores: [Float] = [3, 3, 2, 1, 0, -1, -2, -3, -4, -5]
        #expect(paths(scores, vocabulary: 10, blank: 9) == [[0], [1], [2], [3], [4], [5], [6], [7], []])
    }

    @Test func threeFramesMatchExhaustiveCollapseWithNonzeroBlankID() {
        let weights = [[3, 7, 11], [13, 17, 19], [23, 29, 31]]
        var sums: [[Int]: Int] = [:]
        for first in 0...2 {
            for middle in 0...2 {
                for last in 0...2 {
                    let sequence = [first, middle, last]
                    let tokens = sequence.indices.compactMap { index in
                        let repeated = index > 0 && sequence[index] == sequence[index - 1]
                        return sequence[index] == 1 || repeated ? nil : sequence[index]
                    }
                    sums[tokens, default: 0] += weights[0][first] * weights[1][middle] * weights[2][last]
                }
            }
        }
        let scores = weights.flatMap { $0.map { log(Float($0)) } }
        #expect(paths(scores, blank: 1) == sums.keys.sorted { sums[$0]! > sums[$1]! })
    }
}
