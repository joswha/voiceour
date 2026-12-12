import CQwen3
import Foundation

/// Kept behind Granite's decode lock, including construction and destruction. The token budget
/// depends on both the raw input and the rendered prompt, not on the length of the shared prefix.
protocol PolishRuntimeContext: AnyObject {
    func render(_ text: String) -> (tokens: [Int32], inputCount: Int)
    func generate(prompt: [Int32], maxNewTokens: Int32, isCancelled: @escaping () -> Bool) throws -> String
}

final class Qwen3PolishContext: PolishRuntimeContext {
    static let cells = 4_096
    private let context: Qwen3Context
    private let tokenizer: Qwen3Tokenizer
    private let renderer: PolishPrompt.Renderer

    init(modelPath: String, prompt: PolishPrompt) throws {
        context = try Qwen3Context(modelPath: modelPath, threadCount: 4, contextLength: Int32(Self.cells))
        context.setPrefixReuse(true)
        tokenizer = try context.makeTokenizer()
        renderer = try PolishPrompt.Renderer(prompt, tokenizer: tokenizer, eosTokenId: context.eosTokenId)
    }

    func render(_ text: String) -> (tokens: [Int32], inputCount: Int) {
        (renderer.render(text), tokenizer.encode(text).count)
    }

    func generate(prompt: [Int32], maxNewTokens: Int32, isCancelled: @escaping () -> Bool) throws -> String {
        let defaults = qwen3_generate_default_params()
        let generation = try context.generate(
            prompt: prompt, maxNewTokens: maxNewTokens, ngram: (defaults.ngram_n, defaults.ngram_m),
            isCancelled: isCancelled)
        return String(decoding: Qwen3Tokenizer.trimmed(tokenizer.decodeBytes(generation.tokens)), as: UTF8.self)
    }
}
