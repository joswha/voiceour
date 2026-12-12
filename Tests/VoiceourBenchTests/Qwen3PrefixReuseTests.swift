import Foundation
import Testing

@testable import ASRSidecarCore
@testable import VoiceourBench

@Suite("Qwen3 prompt prefix reuse")
struct Qwen3PrefixReuseTests {
    /// One context, swapping modes between calls. Filter to this suite when opting in so no other model runs
    /// concurrently. Compare greedy decisions including EOS, not logits: prefill shapes can change rounding.
    @Test(
        .enabled(
            if: ProcessInfo.processInfo.environment["VOICEOUR_QWEN3_INTEGRATION"] == "1"
                && ProcessInfo.processInfo.environment["VOICEOUR_QWEN3_MODEL"]?.isEmpty == false,
            "set VOICEOUR_QWEN3_INTEGRATION=1 and VOICEOUR_QWEN3_MODEL to a Qwen3 GGUF"))
    func matchesFreshGenerationAndReusesOnlyPromptCells() throws {
        let path = try #require(ProcessInfo.processInfo.environment["VOICEOUR_QWEN3_MODEL"])
        let context = try Qwen3Context(modelPath: path)
        let tokenizer = try context.makeTokenizer()
        let first = tokenizer.encode("text: The quick brown fox jumps over the lazy dog.\nout:")
        let second = tokenizer.encode("text: The quick brown fox jumps over the fence.\nout:")
        let common = zip(first, second).prefix { $0 == $1 }.count
        func generate(_ prompt: [Int32], hint: [Int32]? = nil) throws -> Qwen3Generation {
            try context.generate(
                prompt: prompt, maxNewTokens: 12, ngram: (2, 24), hint: hint.map { ($0, 8) }, isCancelled: { false })
        }

        let fresh = try generate(second)
        #expect(try generate(second).reusedTokens == 0)
        context.setPrefixReuse(true)
        #expect(try generate(first).reusedTokens == 0)
        let cached = try generate(second)
        #expect(cached.reusedTokens == common)
        #expect(cached.tokens == fresh.tokens)
        #expect(cached.decisions.map(\.token) == fresh.decisions.map(\.token))
        let repeated = try generate(second, hint: fresh.tokens)
        #expect(repeated.reusedTokens == second.count - 1)
        #expect(repeated.tokens == fresh.tokens)
        if fresh.tokens.count >= 2 && fresh.tokens.allSatisfy(tokenizer.isNormalToken) {
            #expect(try #require(repeated.hintStats).accepted > 0)
        }

        // The previous answer must not extend the reusable prompt. Shorter inputs still need fresh logits.
        let extended = second + repeated.tokens + tokenizer.encode(" More")
        #expect(try generate(extended).reusedTokens == second.count)
        #expect(try generate(second).reusedTokens == second.count - 1)
        #expect(try generate([second[0]]).reusedTokens == 0)
        #expect(try generate(first).reusedTokens == 1)

        // Cancel during a multi-batch prefill, after some old KV cells have already been overwritten.
        var polls = 0
        let long = first + Array(repeating: first[0], count: 513)
        do {
            _ = try context.generate(prompt: long, maxNewTokens: 1, ngram: nil) {
                polls += 1
                return polls == 2
            }
            Issue.record("Expected prefill cancellation")
        } catch Qwen3ContextError.cancelled {
            #expect(polls == 2)
        }
        #expect(try generate(first).reusedTokens == 0)
        #expect(throws: Qwen3ContextError.self) {
            try generate(Array(repeating: first[0], count: context.contextLength))
        }
        #expect(try generate(first).reusedTokens == 0)
        context.setPrefixReuse(false)
        #expect(try generate(first).reusedTokens == 0)
    }
}
