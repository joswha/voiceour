import Foundation
import VoiceCore

/// Text-only replay for recognizers without CTC spotting. Never read a manifest or a reference here.
struct TextStageCommand {
    let input: URL
    let output: URL
    let glossary: URL

    static func parse(_ arguments: [String]) throws -> TextStageCommand {
        var paths: [String: URL] = [:]
        var index = arguments.startIndex
        while index < arguments.endIndex {
            let option = BenchCLI.splitOption(arguments[index])
            guard ["--input", "--output", "--glossary"].contains(option.name), paths[option.name] == nil else {
                throw BenchError.usage("unknown or repeated text-stage option: \(option.name)")
            }
            paths[option.name] = BenchCLI.fileURL(try BenchCLI.value(for: option, in: arguments, index: &index))
            index += 1
        }
        guard let input = paths["--input"], let output = paths["--output"], let glossary = paths["--glossary"] else {
            throw BenchError.usage("text-stage requires --input, --output and --glossary")
        }
        return TextStageCommand(input: input, output: output, glossary: glossary)
    }

    private struct Input: Decodable {
        let id: String
        let text: String
        let spelling: String
    }

    private struct Output: Encodable {
        let id: String
        let factory: String
        let recognition: String
        let variant: String
        let factoryUS: UInt64
        let variantUS: UInt64
    }

    func run() throws {
        guard !FileManager.default.fileExists(atPath: output.path) else {
            throw BenchError.io("text-stage output already exists: \(output.path)")
        }
        let reader = try JSONLLineReader(url: input)
        let writer = try JSONLWriter(url: output)
        let terms = try BenchGlossary.load(glossary)
        try writer.write([
            "type": "text_stage_meta", "input_sha256": try BenchRunner.sha256(of: input),
            "glossary_sha256": terms.sha256,
        ])
        let decoder = JSONDecoder()
        var seen = Set<String>()
        while let line = try reader.nextLine() {
            let row = try decoder.decode(Input.self, from: Data(line.utf8))
            guard !row.id.isEmpty, seen.insert(row.id).inserted else { throw BenchError.io("invalid id \(row.id)") }
            let start = BenchClock.mark()
            let factory = terms.textStage(row.text)
            let factoryUS = (BenchClock.mark() - start) / 1_000
            var recognition = row.text
            var variant = factory
            var variantUS = factoryUS
            if row.text != row.spelling {
                let begin = BenchClock.mark()
                if DictationLanguage.usesEnglishRules(DictationLanguage.detect(row.text)) {
                    recognition = row.spelling
                    variant = terms.textStage(row.spelling)
                    variantUS = (BenchClock.mark() - begin) / 1_000
                } else {
                    variantUS += (BenchClock.mark() - begin) / 1_000
                }
            }
            try writer.write(
                Output(
                    id: row.id, factory: factory, recognition: recognition, variant: variant,
                    factoryUS: factoryUS, variantUS: variantUS))
        }
    }
}
