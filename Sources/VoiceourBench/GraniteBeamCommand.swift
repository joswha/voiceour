import ASRSidecarCore
import Foundation
import VoiceCore

/// Blank and eight nonblanks per frame, 32 prefixes. A prefix is interned once for the utterance:
/// extending it and holding its last symbol on the next frame must merge into the same node.
enum CTCBeam {
    static let width = 32
    static let symbols = 8

    private struct Edge: Hashable {
        let parent: Int
        let token: Int
    }

    private struct Mass {
        var blank = 0.0
        var nonblank = 0.0
        var total: Double { blank + nonblank }
    }

    private struct Prefix {
        let id: Int
        let mass: Mass
    }

    private struct Symbol {
        var id: Int
        var logit: Float
    }

    /// Insertion order breaks ties by lower token id. The blank always participates separately.
    private static func collect(
        _ best: inout [Symbol], logits: UnsafeBufferPointer<Float>, offset: Int, vocabulary: Int, blank: Int
    ) {
        best.removeAll(keepingCapacity: true)
        for id in 0..<vocabulary where id != blank {
            let score = logits[offset + id]
            if best.count == symbols && score <= best[symbols - 1].logit { continue }
            if best.count == symbols { best.removeLast() }
            var position = best.count
            while position > 0 && score > best[position - 1].logit { position -= 1 }
            best.insert(Symbol(id: id, logit: score), at: position)
        }
    }

    private static func prune(_ next: [Int: Mass], into beam: inout [Prefix]) {
        beam.removeAll(keepingCapacity: true)
        for (id, mass) in next where mass.total > 0 { beam.append(Prefix(id: id, mass: mass)) }
        beam.sort { $0.mass.total == $1.mass.total ? $0.id < $1.id : $0.mass.total > $1.mass.total }
        if beam.count > width { beam.removeLast(beam.count - width) }
        let scale = beam[0].mass.total
        for index in beam.indices {
            let entry = beam[index]
            let scaled = Mass(blank: entry.mass.blank / scale, nonblank: entry.mass.nonblank / scale)
            beam[index] = Prefix(id: entry.id, mass: scaled)
        }
    }

    static func paths(logits: UnsafeBufferPointer<Float>, vocabulary: Int, blank: Int) -> [[Int]] {
        var best: [Symbol] = []
        best.reserveCapacity(symbols)
        var beam = [Prefix(id: 0, mass: Mass(blank: 1))]
        var nodes = [Edge(parent: 0, token: -1)]
        var children: [Edge: Int] = [:]
        var next: [Int: Mass] = [:]
        next.reserveCapacity(width * (symbols + 1))
        for offset in stride(from: 0, to: logits.count, by: vocabulary) {
            collect(&best, logits: logits, offset: offset, vocabulary: vocabulary, blank: blank)
            // Every path takes one symbol on this frame. Its shared softmax denominator cancels.
            let gap = Double(logits[offset + blank])
            let peak = max(gap, Double(best[0].logit))
            let silence = exp(gap - peak)
            next.removeAll(keepingCapacity: true)
            for prefix in beam {
                next[prefix.id, default: Mass()].blank += prefix.mass.total * silence
            }
            for symbol in best {
                let weight = exp(Double(symbol.logit) - peak)
                for prefix in beam {
                    let same = nodes[prefix.id].token == symbol.id
                    if same {
                        next[prefix.id, default: Mass()].nonblank += prefix.mass.nonblank * weight
                    }
                    let extensionMass = (same ? prefix.mass.blank : prefix.mass.total) * weight
                    if extensionMass == 0 { continue }
                    let edge = Edge(parent: prefix.id, token: symbol.id)
                    let child = children[edge, default: nodes.count]
                    if child == nodes.count {
                        children[edge] = child
                        nodes.append(edge)
                    }
                    next[child, default: Mass()].nonblank += extensionMass
                }
            }
            prune(next, into: &beam)
        }
        return beam.map { prefix in
            var path: [Int] = []
            var id = prefix.id
            while id != 0 {
                path.append(nodes[id].token)
                id = nodes[id].parent
            }
            return path.reversed()
        }
    }
}

struct GraniteBeamCommand {
    let input: URL
    let output: URL

    private struct Row: Encodable {
        let id: String
        let text: String
        let greedy: [Int32]
        let paths: [[Int]]
        let decodeUS: UInt64
        let searchUS: UInt64
    }

    func run() throws {
        guard !FileManager.default.fileExists(atPath: output.path) else {
            throw BenchError.io("beam output already exists: \(output.path)")
        }
        let model = ModelCache.granite().modelURL
        let context = try GraniteContext(modelPath: model.path)
        let reader = try JSONLLineReader(url: input)
        let writer = try JSONLWriter(url: output)
        try writer.write([
            "type": "granite_beam_meta", "model_sha256": try BenchRunner.sha256(of: model),
            "manifest_sha256": try BenchRunner.sha256(of: input),
            "audio_manifest_sha256": try BenchRunner.audioManifestSHA256(of: input),
            "width": String(CTCBeam.width), "symbols": String(CTCBeam.symbols), "blank": String(context.blankId),
        ])
        let decoder = JSONDecoder()
        var seen = Set<String>()
        while let line = try reader.nextLine() {
            let row = try decoder.decode(PipelineInputRow.self, from: Data(line.utf8))
            guard seen.insert(row.id).inserted else { throw BenchError.io("duplicate id \(row.id)") }
            let samples = try WAVFile.readSamples(at: try BenchRunner.validatedAudioURL(for: row))
            let start = BenchClock.mark()
            let raw = try context.transcribe(samples: samples, isCancelled: { false })
            let text = GraniteTranscriptMapping.transcript(from: raw).text
            let decoded = BenchClock.mark()
            guard
                let paths = context.withLastLogits({ logits, _ in
                    CTCBeam.paths(logits: logits, vocabulary: context.vocabularySize, blank: Int(context.blankId))
                })
            else { throw BenchError.io("no logits for \(row.id)") }
            let elapsed = BenchClock.mark() - decoded
            try writer.write(
                Row(
                    id: row.id, text: text, greedy: raw.tokens.map(\.id), paths: paths,
                    decodeUS: (decoded - start) / 1_000, searchUS: elapsed / 1_000))
        }
    }
}
