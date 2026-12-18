import CryptoKit
import Foundation
import Testing

@testable import VoiceourBench

@Suite("Offline retrieval evidence")
struct GraniteShortlistTests {
    private func list(_ terms: [String]) -> GraniteShortlist {
        let digest = SHA256.hash(data: Data("use sqlite".utf8)).map { String(format: "%02x", $0) }.joined()
        return GraniteShortlist(id: "row", rawSHA256: digest, terms: terms)
    }

    @Test func rejectsEvidenceFromAnotherDecode() {
        let proposal = list(["SQLite"])
        #expect(throws: BenchError.self) {
            try proposal.validate(rowID: "another", rawText: "use sqlite", reserved: [])
        }
        #expect(throws: BenchError.self) {
            try proposal.validate(rowID: "row", rawText: "use SQLite", reserved: [])
        }
    }

    @Test(
        arguments: [
            ["Node", "node"], ["abc\u{202e}def"], ["KubeCtl"], [String(repeating: "a", count: 65)],
            (0...16).map { "app\($0)" },
        ])
    func rejectsAmbiguousUnsafeOrOversizedCandidates(terms: [String]) {
        #expect(throws: BenchError.self) {
            try list(terms).validate(rowID: "row", rawText: "use sqlite", reserved: ["kubectl"])
        }
    }
}
