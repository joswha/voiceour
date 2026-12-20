import ASRSidecarCore
import Foundation
import VoiceCore

/// Research probe for `research/prereg/agentbench-w10.md`: both upper halves of a switched model file
/// on the same audio.
///
/// Each manifest row is decoded once by the file's own blocks. Its alternate upper blocks then decode
/// the states that pass kept, without running the lower blocks again. Either pass reports its greedy
/// text, that text after the app's factory text stage with the pass's own term spots, and its time.
/// Which pass a row delivers is the caller's decision: the command applies no switch rule.
struct GraniteSwitchCommand {
    var input: URL
    var output: URL
    var glossary: URL
    var model: URL

    static func parse(_ arguments: [String]) throws -> GraniteSwitchCommand {
        var input: URL?
        var output: URL?
        var glossary = BenchCLI.fileURL("bench/autoresearch/repair.vocabulary.json")
        var model: URL?
        var index = arguments.startIndex
        while index < arguments.endIndex {
            let parsed = BenchCLI.splitOption(arguments[index])
            switch parsed.name {
            case "--input": input = BenchCLI.fileURL(try BenchCLI.value(for: parsed, in: arguments, index: &index))
            case "--output": output = BenchCLI.fileURL(try BenchCLI.value(for: parsed, in: arguments, index: &index))
            case "--glossary":
                glossary = BenchCLI.fileURL(try BenchCLI.value(for: parsed, in: arguments, index: &index))
            case "--model": model = BenchCLI.fileURL(try BenchCLI.value(for: parsed, in: arguments, index: &index))
            default: throw BenchError.usage("unknown option: \(arguments[index])")
            }
            index = arguments.index(after: index)
        }
        guard let input else { throw BenchError.usage("granite-switch requires --input") }
        guard let output else { throw BenchError.usage("granite-switch requires --output") }
        guard let model else { throw BenchError.usage("granite-switch requires --model") }
        return GraniteSwitchCommand(input: input, output: output, glossary: glossary, model: model)
    }

    func run() throws {
        guard !FileManager.default.fileExists(atPath: output.path) else {
            throw BenchError.io("switch output already exists: \(output.path)")
        }
        let factory = try BenchGlossary.load(glossary)
        let context = try GraniteContext(modelPath: model.path)
        guard let firstBlock = context.alternateFirstBlock else {
            throw BenchError.io("\(model.lastPathComponent) carries no alternate upper blocks")
        }
        let patterns = GraniteTermSpotting.patterns(for: factory.targets.variants, encoder: try context.makeEncoder())
        let reader = try JSONLLineReader(url: input)
        let writer = try JSONLWriter(url: output)
        try writer.write(
            SwitchMeta(
                manifestSHA256: try BenchRunner.sha256(of: input),
                audioManifestSHA256: try BenchRunner.audioManifestSHA256(of: input),
                glossarySHA256: factory.sha256,
                modelSHA256: try BenchRunner.sha256(of: model),
                alternateFirstBlock: firstBlock))
        let decoder = JSONDecoder()
        var seen = Set<String>()
        while let line = try reader.nextLine() {
            guard !line.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { continue }
            let row = try decoder.decode(PipelineInputRow.self, from: Data(line.utf8))
            guard seen.insert(row.id).inserted else { throw BenchError.io("repeated row \(row.id)") }
            let samples = try WAVFile.readSamples(at: try BenchRunner.validatedAudioURL(for: row))
            let first = try pass(context: context, factory: factory, patterns: patterns) {
                try context.transcribe(samples: samples, isCancelled: { false })
            }
            // A clip without an encoder frame keeps no states: no second pass exists for it.
            let hasFrames = context.withLastLogits { _, _ in true } ?? false
            let alternate: SwitchPass? =
                hasFrames
                ? try pass(context: context, factory: factory, patterns: patterns) {
                    try context.transcribeAlternate(isCancelled: { false })
                } : nil
            try writer.write(
                SwitchRow(
                    id: row.id, raw: first.raw, factory: first.factory, decodeUS: first.decodeUS,
                    factoryUS: first.factoryUS, alternateRaw: alternate?.raw, alternateFactory: alternate?.factory,
                    alternateDecodeUS: alternate?.decodeUS, alternateFactoryUS: alternate?.factoryUS))
        }
        print("wrote \(seen.count) granite-switch rows to \(output.path)")
    }

    /// One decode and the factory text stage over its own logits, each timed as `granite-spot
    /// --shortlists` times them.
    private func pass(
        context: GraniteContext, factory: BenchGlossary, patterns: [CTCSpotPattern],
        decode: () throws -> GraniteRawResult
    ) throws -> SwitchPass {
        let start = BenchClock.mark()
        let raw = try decode()
        let transcript = GraniteTranscriptMapping.transcript(from: raw)
        let words = transcript.segments?.first?.words?.map(\.text) ?? []
        let decodeUS = (BenchClock.mark() - start) / 1_000

        let stageStart = BenchClock.mark()
        let matches =
            context.withLastLogits { logits, frames in
                CTCWordSpotter.candidates(
                    logits: logits, frames: frames, vocabulary: context.vocabularySize, blank: context.blankId,
                    patterns: patterns)
            } ?? []
        let spots = GraniteTermSpotting.spots(from: matches, raw: raw)
        let evidence = TermSpotEvidence(words: words, spots: spots, targets: factory.targets)
        let text = factory.textStage(transcript.text, spotting: evidence)
        let factoryUS = (BenchClock.mark() - stageStart) / 1_000
        return SwitchPass(raw: transcript.text, factory: text, decodeUS: decodeUS, factoryUS: factoryUS)
    }
}

private struct SwitchPass {
    let raw: String
    let factory: String
    let decodeUS: UInt64
    let factoryUS: UInt64
}

private struct SwitchMeta: Encodable {
    let type = "granite_switch_meta"
    let manifestSHA256: String
    let audioManifestSHA256: String
    let glossarySHA256: String
    let modelSHA256: String
    let alternateFirstBlock: Int

    enum CodingKeys: String, CodingKey {
        case type
        case manifestSHA256 = "manifest_sha256"
        case audioManifestSHA256 = "audio_manifest_sha256"
        case glossarySHA256 = "glossary_sha256"
        case modelSHA256 = "model_sha256"
        case alternateFirstBlock = "alternate_first_block"
    }
}

/// The first pass as `granite-spot --shortlists` names its fields, and the alternate pass beside it;
/// the alternate fields are absent for a clip without an encoder frame.
private struct SwitchRow: Encodable {
    let id: String
    let raw: String
    let factory: String
    let decodeUS: UInt64
    let factoryUS: UInt64
    let alternateRaw: String?
    let alternateFactory: String?
    let alternateDecodeUS: UInt64?
    let alternateFactoryUS: UInt64?
}
