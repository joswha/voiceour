import Foundation
import VoiceCore

/// The one terminal answer a decode request produces.
///
/// Exactly one of these is emitted per `transcribe` or `polish`, the protocol’s core promise;
/// modelling it as a value keeps that promise checkable instead of relying on every code
/// path remembering to write to stdout once.
public enum SidecarTerminal: Sendable {
    case result(
        transcript: ASRTranscript,
        backendId: String,
        modelId: String,
        modelRevision: String,
        timings: ASRTimings
    )
    case polished(text: String, model: String, promptVersion: String, timings: ASRTimings)
    /// `fatal` means the process cannot serve another request: ggml's Metal device is poisoned
    /// and logs "recreate the backend to recover", which is not something this process can do.
    /// The server exits on it so the client's tested respawn path produces a clean context.
    case failure(code: ASRErrorCode, detail: String?, fatal: Bool)
    case cancelled
}

/// What every sidecar backend must answer.
///
/// Deliberately synchronous and thread-confined: `health()` is called from the reader thread
/// while a decode may be running; `transcribe` and `polish` run on the same serial decode queue.
public protocol SidecarBackend: AnyObject, Sendable {
    var backendId: String { get }
    /// Status reported in `hello`, before any request arrives.
    func startupStatus() -> BackendStatus
    func health() -> ASRBackendHealth
    func transcribe(_ request: ASRTranscribeRequest, isCancelled: @escaping @Sendable () -> Bool) -> SidecarTerminal
    func polish(_ request: ASRPolishRequest, isCancelled: @escaping @Sendable () -> Bool) -> SidecarTerminal
    /// Acquire and warm whatever the first real request would otherwise pay for.
    /// Runs on a background thread; network work must not touch the decode queue.
    func warmUp() throws
    /// Release native resources before the process exits.
    ///
    /// Not optional hygiene for a model-backed backend: ggml's Metal device is owned by a C++
    /// static, and `exit()` runs its destructor, which asserts that no residency set still
    /// holds a buffer. A live context at exit turns a clean shutdown into SIGABRT.
    func shutdown()
}

extension SidecarBackend {
    public func polish(_ request: ASRPolishRequest, isCancelled: @escaping @Sendable () -> Bool) -> SidecarTerminal {
        if isCancelled() { return .cancelled }
        return .failure(code: .backendUnavailable, detail: "backend does not support polish", fatal: false)
    }

    public func warmUp() throws {}
    public func shutdown() {}
}

/// Request validation shared by every backend, in the order the Python `base.py` applied it.
public enum SidecarRequestValidation {
    public enum Outcome {
        case audioPath(URL)
        case failure(code: ASRErrorCode, detail: String?)
    }

    /// Bounds on `spot_terms`. The app sends at most `VocabularyCompiler`'s 100 terms, each a
    /// canonical of at most 64 characters with its case forms and derived spacings; the bench
    /// sends a whole research vocabulary. Anything past these is not a vocabulary.
    static let maxSpotTerms = 1_000
    static let maxSpotVariants = 64
    static let maxSpotVariantCharacters = 256

    /// An empty `expected_model` field is a wildcard, so an older client that only pins the
    /// model id keeps working against a sidecar whose revision moved.
    public static func validate(
        _ request: ASRTranscribeRequest,
        modelId: String,
        modelRevision: String,
        modelFile: String
    ) -> Outcome {
        if let expected = request.expectedModel {
            if !expected.modelId.isEmpty, expected.modelId != modelId {
                return .failure(code: .manifestMismatch, detail: "expected_model model_id mismatch")
            }
            if !expected.revision.isEmpty, expected.revision != modelRevision {
                return .failure(code: .manifestMismatch, detail: "expected_model revision mismatch")
            }
            // The one field that distinguishes the artifacts of a single pinned revision, and so
            // the only one that catches a sidecar still holding the previously selected weights.
            if !expected.file.isEmpty, expected.file != modelFile {
                return .failure(code: .manifestMismatch, detail: "expected_model file mismatch")
            }
        }
        if let detail = spotTermsProblem(request.spotTerms) {
            return .failure(code: .invalidRequest, detail: detail)
        }
        let path = URL(fileURLWithPath: request.audio.path)
        guard FileManager.default.fileExists(atPath: path.path) else {
            return .failure(code: .audioNotFound, detail: path.path)
        }
        guard request.audio.format.lowercased() == "wav" else {
            return .failure(code: .unsupportedAudioFormat, detail: request.audio.format)
        }
        return .audioPath(path)
    }

    /// Why `spot_terms` is unusable, or nil when it is absent or within bounds: at most
    /// `maxSpotTerms` terms, each with 1...`maxSpotVariants` non-empty variants of at most
    /// `maxSpotVariantCharacters` characters.
    static func spotTermsProblem(_ terms: [ASRSpotTerm]?) -> String? {
        guard let terms else { return nil }
        guard terms.count <= maxSpotTerms else { return "spot_terms holds more than \(maxSpotTerms) terms" }
        for (index, term) in terms.enumerated() {
            guard (1...maxSpotVariants).contains(term.variants.count) else {
                return "spot_terms[\(index)] must hold 1 to \(maxSpotVariants) variants"
            }
            guard term.variants.allSatisfy({ !$0.isEmpty && $0.count <= maxSpotVariantCharacters }) else {
                return
                    "spot_terms[\(index)] variants must be non-empty and at most \(maxSpotVariantCharacters) characters"
            }
        }
        return nil
    }
}
