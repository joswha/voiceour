import ASRSidecarCore
import CryptoKit
import Foundation
import VoiceCore

/// Bind offline retrieval to the exact greedy hypothesis. The ASR input never includes retrieved terms.
struct GraniteShortlist: Decodable {
    let id: String
    let rawSHA256: String
    let terms: [String]

    enum CodingKeys: String, CodingKey {
        case id, terms
        case rawSHA256 = "raw_sha256"
    }

    func validate(rowID: String, rawText: String, reserved: Set<String>) throws {
        let hash = SHA256.hash(data: Data(rawText.utf8)).map { String(format: "%02x", $0) }.joined()
        guard id == rowID, rawSHA256 == hash else {
            throw BenchError.io("shortlist does not match the id and greedy text of \(rowID)")
        }
        let keys = Set(terms.lazy.map { $0.lowercased() })
        guard terms.count <= 16, keys.count == terms.count, keys.isDisjoint(with: reserved),
            terms.allSatisfy({
                (3...64).contains($0.count) && $0.trimmingCharacters(in: .whitespacesAndNewlines) == $0
                    && VocabularySanitizer.isSafe($0)
            })
        else { throw BenchError.io("invalid shortlist for \(rowID)") }
    }
}

private struct ReplayRow: Encodable {
    let id: String
    let raw: String
    let factory: String
    let retrieved: String
    let candidates: [String]
    let decodeUS: UInt64
    let factoryUS: UInt64
    let retrievedUS: UInt64
}

extension GraniteSpotCommand {
    /// A separate result schema: compare the frozen policy with and without extra CTC patterns,
    /// not the grid of the historical glossary experiment. Reuse one decode for both decisions.
    func replay(shortlists: URL, modelURL: URL) throws {
        guard !FileManager.default.fileExists(atPath: output.path) else {
            throw BenchError.io("shortlist output already exists: \(output.path)")
        }
        let factory = try BenchGlossary.load(glossary)
        let context = try GraniteContext(modelPath: modelURL.path)
        let encoder = try context.makeEncoder()
        let patterns = GraniteTermSpotting.patterns(for: factory.targets.variants, encoder: encoder)
        let replay = ShortlistDecoder(
            context: context, factory: factory, encoder: encoder, patterns: patterns,
            reserved: Set(factory.terms.map { $0.canonical.lowercased() }))
        let reader = try JSONLLineReader(url: input)
        let lists = try JSONLLineReader(url: shortlists)
        let writer = try JSONLWriter(url: output)
        try writer.write([
            "type": "granite_shortlist_meta",
            "manifest_sha256": try BenchRunner.sha256(of: input),
            "audio_manifest_sha256": try BenchRunner.audioManifestSHA256(of: input),
            "shortlist_sha256": try BenchRunner.sha256(of: shortlists),
            "glossary_sha256": factory.sha256,
            "model_sha256": try BenchRunner.sha256(of: modelURL),
        ])
        let decoder = JSONDecoder()
        var seen = Set<String>()
        while let line = try reader.nextLine() {
            let row = try decoder.decode(PipelineInputRow.self, from: Data(line.utf8))
            guard seen.insert(row.id).inserted else { throw BenchError.io("repeated row \(row.id)") }
            guard let next = try lists.nextLine() else { throw BenchError.io("missing shortlist for \(row.id)") }
            let list = try decoder.decode(GraniteShortlist.self, from: Data(next.utf8))
            try writer.write(replay.decode(row, list: list))
        }
        guard try lists.nextLine() == nil else { throw BenchError.io("extra shortlist rows") }
    }
}

private struct ShortlistDecoder {
    let context: GraniteContext
    let factory: BenchGlossary
    let encoder: GraniteBPEEncoder
    let patterns: [CTCSpotPattern]
    let reserved: Set<String>

    func decode(_ row: PipelineInputRow, list: GraniteShortlist) throws -> ReplayRow {
        let samples = try WAVFile.readSamples(at: try BenchRunner.validatedAudioURL(for: row))
        let start = BenchClock.mark()
        let raw = try context.transcribe(samples: samples, isCancelled: { false })
        let transcript = GraniteTranscriptMapping.transcript(from: raw)
        let words = transcript.segments?.first?.words?.map(\.text) ?? []
        let decodeUS = (BenchClock.mark() - start) / 1_000
        try list.validate(rowID: row.id, rawText: transcript.text, reserved: reserved)

        func apply(_ targets: TermSpotTargets, _ patterns: [CTCSpotPattern]) -> (text: String, spots: [TermSpot]) {
            let matches =
                context.withLastLogits { logits, frames in
                    CTCWordSpotter.candidates(
                        logits: logits, frames: frames, vocabulary: context.vocabularySize, blank: context.blankId,
                        patterns: patterns)
                } ?? []
            let spots = GraniteTermSpotting.spots(from: matches, raw: raw)
            let evidence = TermSpotEvidence(words: words, spots: spots, targets: targets)
            // Only spotting sees retrieved names. Alias matching and phonetic repair use factory terms.
            return (factory.textStage(transcript.text, spotting: evidence), spots)
        }

        let baseStart = BenchClock.mark()
        let base = apply(factory.targets, patterns).text
        let factoryUS = (BenchClock.mark() - baseStart) / 1_000
        var text = base
        var retrievedUS = factoryUS
        var candidates: [String] = []
        if !list.terms.isEmpty {
            let searchStart = BenchClock.mark()
            let terms = factory.terms + list.terms.map { ProtectedTerm(canonical: $0, spokenAliases: []) }
            let targets = TermSpotTargets(terms: terms, ordinaryWords: factory.targets.ordinaryWords)
            let result = apply(targets, GraniteTermSpotting.patterns(for: targets.variants, encoder: encoder))
            retrievedUS = (BenchClock.mark() - searchStart) / 1_000
            text = result.text
            candidates = result.spots.compactMap { spot in
                guard spot.term >= factory.targets.canonicals.count, spot.firstWord != nil else { return nil }
                return targets.canonicals[spot.term]
            }
        }
        return ReplayRow(
            id: row.id, raw: transcript.text, factory: base, retrieved: text, candidates: candidates,
            decodeUS: decodeUS, factoryUS: factoryUS, retrievedUS: retrievedUS)
    }
}
