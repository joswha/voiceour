import Foundation

/// A local model that rewrites a finished dictation. Implementations run off the main actor.
public protocol TranscriptPolishing: Sendable {
    /// Throws when no polished text arrives (unavailable, timed out, failed). Cancelling the calling task
    /// cancels the request and throws `CancellationError`.
    func polish(_ text: String, timeoutMs: Int) async throws -> PolishedTranscript
}

/// The model's candidate, before the deterministic guard decides whether to deliver it.
public struct PolishedTranscript: Equatable, Sendable {
    /// The proposed replacement for the finished dictation.
    public var text: String
    /// The local model that produced the candidate.
    public var model: String
    /// The version of the rewrite instructions used by the model.
    public var promptVersion: String
    /// Time spent on inference, in milliseconds, not the stop path's total wait.
    public var inferenceMs: Int

    /// Pairs the proposed text with its inference metadata.
    public init(text: String, model: String, promptVersion: String, inferenceMs: Int) {
        self.text = text
        self.model = model
        self.promptVersion = promptVersion
        self.inferenceMs = inferenceMs
    }
}

/// Eligibility and time budget for a local rewrite of the deterministic text.
public enum PolishPolicy: Sendable {
    /// Shorter dictations bypass polish.
    public static let minimumWords = 8
    /// Maximum length of the input, in Swift characters.
    public static let maximumCharacters = 6_000

    /// Request deadline in milliseconds, scaled to the deterministic dictation.
    public static func timeoutMs(forWords words: Int) -> Int {
        min(12_000, 2_000 + 15 * words)
    }

    /// Detected English only (nil is not English), within both inclusive bounds.
    public static func applies(to text: String, language: DictationLanguage?) -> Bool {
        language == .english && text.count <= maximumCharacters && WordCount.count(in: text) >= minimumWords
    }
}

/// What polish did to one delivered dictation; stored on its History row with default camelCase keys.
public struct PolishRecord: Codable, Equatable, Sendable {
    /// A completed request can change the text, leave it alone or fail the guard. A failed request has no candidate.
    /// A refused candidate that `PolishRepair` rescues is `applied`, with `repaired` set.
    public enum Outcome: String, Codable, Sendable {
        case applied, unchanged, refused, failed
    }

    /// How the polish attempt ended.
    public var outcome: Outcome
    /// The guard's first objection to the candidate: for a refused candidate, and for a repaired one.
    public var refusal: PolishGuard.Refusal?
    /// The failure category ("timeout", "unavailable" or "error"), only when the request failed.
    public var failure: String?
    /// The local model, when known.
    public var model: String?
    /// The version of its rewrite instructions, when known.
    public var promptVersion: String?
    /// Wall time the stop path spent on polish, in milliseconds.
    public var ms: Int?
    /// The deterministic text before polish, only when the rewrite was applied.
    public var source: String?
    /// True only when the guard refused the candidate and the applied text is its accepted repair; nil otherwise.
    public var repaired: Bool?

    /// Records the outcome and the fields available for that outcome.
    public init(
        outcome: Outcome,
        refusal: PolishGuard.Refusal? = nil,
        failure: String? = nil,
        model: String? = nil,
        promptVersion: String? = nil,
        ms: Int? = nil,
        source: String? = nil,
        repaired: Bool? = nil
    ) {
        self.outcome = outcome
        self.refusal = refusal
        self.failure = failure
        self.model = model
        self.promptVersion = promptVersion
        self.ms = ms
        self.source = source
        self.repaired = repaired
    }
}
