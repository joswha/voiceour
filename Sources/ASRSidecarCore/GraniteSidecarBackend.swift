import Foundation
import VoiceCore

/// What the backend needs from a loaded Granite model; `GraniteContext` in production, a
/// scripted stand-in in tests that cannot load the 506 MB artifact.
protocol GraniteRuntimeContext: AnyObject {
    /// CTC output dimension, the blank included.
    var vocabularySize: Int { get }
    var blankId: Int32 { get }
    func transcribe(samples: [Float], isCancelled: @escaping () -> Bool) throws -> GraniteRawResult
    /// Runs `body` over the last run's frame-major CTC logits; nil when that run produced no frame.
    func withLastLogits<Result>(
        _ body: (_ logits: UnsafeBufferPointer<Float>, _ frames: Int) throws -> Result
    ) rethrows -> Result?
    /// Releases the graph once both the token copy and any spotting are complete.
    func clearResult()
    func makeEncoder() throws -> GraniteBPEEncoder
}

extension GraniteContext: GraniteRuntimeContext {}

/// The spotting patterns of one loaded context: its tokenizer, built once, and the patterns of the
/// last `spot_terms` it was asked for. The app sends the same list until its vocabulary changes.
private final class GraniteSpotTables {
    weak var context: (any GraniteRuntimeContext)?
    let encoder: GraniteBPEEncoder
    var variants: [[String]] = []
    var patterns: [CTCSpotPattern] = []

    init(context: any GraniteRuntimeContext) throws {
        self.context = context
        self.encoder = try context.makeEncoder()
    }

    func patterns(for terms: [[String]]) -> [CTCSpotPattern] {
        if terms != variants {
            patterns = GraniteTermSpotting.patterns(for: terms, encoder: encoder)
            variants = terms
        }
        return patterns
    }
}

/// The recognizer: Granite Speech 5 TurboCTC over the pinned Q8_0 GGUF.
///
/// Observable contract: health and readiness, preload acquisition and its latched failure,
/// request-path refusal while the model is missing, the load-failure digest re-verification and
/// single re-acquisition, idle unload, cancellation and fatal-failure semantics, over a single
/// artifact. It never prunes: its cache holds one artifact and nothing beside it is its business.
///
/// State shared by the reader thread (`health`), decode queue (`transcribe`, `polish`) and preload thread
/// (`warmUp`) lives behind `stateLock`. `decodeLock` serializes the whole lifetime of a
/// borrowed context, from load through spotting, with idle release and teardown.
public final class GraniteSidecarBackend: SidecarBackend, ShutdownAwareSidecarPreloading, @unchecked Sendable {
    public let backendId = "granite-ctc"

    private let cache: ModelCache
    private let log: (String) -> Void
    private let contextFactory: (String) throws -> any GraniteRuntimeContext
    private let polishModelPath: String?
    private let polishPromptPath: String?
    private let polishContextFactory: (String, PolishPrompt) throws -> any PolishRuntimeContext

    private struct LoadedPolish {
        let runtime: any PolishRuntimeContext
        let model: String
        let version: String
    }

    private let stateLock = NSLock()
    /// Never held by health, or over the preload download. Loading and freeing a context
    /// must not overlap: contexts share ggml's Metal device.
    private let decodeLock = NSLock()
    /// Guarded by `decodeLock`. Rebuilt when the loaded context changes.
    private var spotTables: GraniteSpotTables?
    private var context: (any GraniteRuntimeContext)?
    private var polishContext: LoadedPolish?
    private var loadMs = 0
    private var loadFailed = false
    /// 0...1 while `warmUp` is acquiring the artifact; nil at every other moment.
    private var downloadFraction: Double?
    /// True from `warmUp` entry until it returns, the download included.
    private var warmingInProgress = false
    /// Why the last acquisition did not finish, or nil when none has failed since the last
    /// success. Cleared where `loadFailed` is cleared, because the same event settles both.
    private var lastAcquisitionError: ASRAcquisitionFailure?
    /// When the last decode finished, or the model was loaded. Drives the idle unload.
    private var lastDecodeEndedAt = DispatchTime.now()
    private var idleTimer: DispatchSourceTimer?
    /// Whether this process has already spent its one automatic re-acquisition.
    private var reacquisitionSpent = false
    /// The shutdown latch the server hands to `warmUp`, kept so the automatic re-acquisition
    /// bails out of model work on EOF exactly as the preload thread does.
    private var shutdownProbe: (@Sendable () -> Bool)?

    /// Idle time after which the loaded model is released, or <= 0 to keep it forever.
    private let idleUnloadMs: Int
    private let idleQueue = DispatchQueue(label: "voiceour.asr.granite.idle")
    /// Samples of silence the preload decodes once, so the first dictation does not pay the
    /// process's Metal pipeline materialisation.
    static let warmUpSampleCount = 8_000
    /// What the preload polishes once, so the first request reuses the prompt prefix and warm decode graphs.
    static let polishWarmUpText = "Hello there."

    public convenience init(
        cache: ModelCache,
        log: @escaping (String) -> Void,
        idleUnloadMs: Int = 1_800_000,
        polishModelPath: String? = nil,
        polishPromptPath: String? = nil
    ) {
        self.init(
            cache: cache,
            log: log,
            idleUnloadMs: idleUnloadMs,
            polishModelPath: polishModelPath,
            polishPromptPath: polishPromptPath,
            contextFactory: { try GraniteContext(modelPath: $0) }
        )
    }

    init(
        cache: ModelCache,
        log: @escaping (String) -> Void,
        idleUnloadMs: Int,
        polishModelPath: String? = nil,
        polishPromptPath: String? = nil,
        polishContextFactory: @escaping (String, PolishPrompt) throws -> any PolishRuntimeContext =
            Qwen3PolishContext.init,
        contextFactory: @escaping (String) throws -> any GraniteRuntimeContext
    ) {
        self.cache = cache
        self.log = log
        self.idleUnloadMs = idleUnloadMs
        self.contextFactory = contextFactory
        self.polishModelPath = polishModelPath.flatMap { $0.hasPrefix("/") ? $0 : nil }
        self.polishPromptPath = polishPromptPath
        self.polishContextFactory = polishContextFactory
    }

    public func startupStatus() -> BackendStatus {
        cache.cacheOK() ? .ready : .modelMissing
    }

    public func health() -> ASRBackendHealth {
        let cacheOk = cache.cacheOK()
        stateLock.lock()
        let loaded = context != nil
        let failed = loadFailed
        let fraction = downloadFraction
        let warming = warmingInProgress
        let acquisitionError = lastAcquisitionError
        stateLock.unlock()
        return ASRBackendHealth(
            backendId: backendId,
            backendStatus: cacheOk ? .ready : .modelMissing,
            ready: cacheOk && !failed,
            modelLoaded: loaded,
            cacheOk: cacheOk,
            downloadFraction: fraction,
            // Nil rather than false once loaded, so an idle-unloaded backend does not read as
            // warming when it is simply resting.
            warming: warming && !loaded ? true : nil,
            lastAcquisitionError: acquisitionError
        )
    }

    /// Downloads the artifact if needed, loads the model, and runs one throwaway decode.
    public func warmUp() throws {
        try warmUp(isShuttingDown: { false })
    }

    func warmUp(isShuttingDown: @escaping @Sendable () -> Bool) throws {
        guard !isShuttingDown() else { return }
        withState {
            $0.warmingInProgress = true
            $0.shutdownProbe = isShuttingDown
        }
        defer {
            withState {
                $0.warmingInProgress = false
                $0.downloadFraction = nil
            }
        }
        do {
            try cache.ensureModel { fraction in
                self.withState { $0.downloadFraction = fraction }
                self.log(String(format: "VOICEOUR_PRELOAD download %.0f%%", fraction * 100))
            }
        } catch {
            withState { $0.lastAcquisitionError = Self.acquisitionFailure(for: error) }
            throw error
        }
        withState { $0.downloadFraction = nil }
        guard !isShuttingDown() else { return }
        try decodeLock.withLock {
            guard !isShuttingDown() else { return }
            // A request may have won the race and already exercised Granite. It does not
            // remove the need to preload a configured polish model.
            if currentContext() == nil {
                try warmGranite(isShuttingDown: isShuttingDown)
            }
            guard let polishModelPath, polishContext == nil, !isShuttingDown() else { return }
            do {
                _ = try loadPolishContext(polishModelPath) { runtime in
                    let prompt = runtime.render(Self.polishWarmUpText)
                    _ = try runtime.generate(prompt: prompt.tokens, maxNewTokens: 8, isCancelled: isShuttingDown)
                }
                scheduleIdleUnload()
            } catch {
                // A bad development override must not latch a Granite acquisition failure.
                log("VOICEOUR_PRELOAD polish load or prime failed; retrying on first use")
            }
        }
    }

    private func warmGranite(isShuttingDown: () -> Bool) throws {
        let loaded: any GraniteRuntimeContext
        do {
            loaded = try loadContext()
        } catch {
            withState { $0.lastAcquisitionError = Self.acquisitionFailure(for: error) }
            throw error
        }
        defer { scheduleIdleUnload() }
        guard !isShuttingDown() else { return }
        // The throwaway decode is an optimization, not an acquisition failure.
        _ = try decode(
            loaded,
            samples: [Float](repeating: 0, count: Self.warmUpSampleCount),
            isCancelled: { false }
        )
    }

    /// The wire shape of an acquisition failure. `ModelCacheError` carries its own code so the
    /// taxonomy stays in one place; anything else here came out of the context build.
    static func acquisitionFailure(for error: Error) -> ASRAcquisitionFailure {
        if let cacheError = error as? ModelCacheError {
            return ASRAcquisitionFailure(code: cacheError.wireCode, detail: cacheError.description)
        }
        return ASRAcquisitionFailure(code: .modelLoadFailed, detail: String(describing: error))
    }

    private func withState(_ body: (GraniteSidecarBackend) -> Void) {
        stateLock.lock()
        body(self)
        stateLock.unlock()
    }

    /// Drop native resources before the process exits, not during ggml's static teardown.
    public func shutdown() {
        decodeLock.withLock { releaseContext() }
    }

    /// Called only under `decodeLock`. Keep the final native release outside `stateLock`
    /// so health does not have to wait for the device to free its buffers.
    private func releaseContext() {
        idleTimer?.cancel()
        idleTimer = nil
        spotTables = nil
        stateLock.lock()
        let released = (context, polishContext)
        context = nil
        polishContext = nil
        stateLock.unlock()
        withExtendedLifetime(released) {}
    }

    // MARK: - Optional local polish

    /// Called under `decodeLock`. The override is read once per load, off the reader thread.
    private func loadPolishContext(
        _ path: String, prime: ((any PolishRuntimeContext) throws -> Void)? = nil
    ) throws -> LoadedPolish {
        if let polishContext { return polishContext }
        let prompt: PolishPrompt
        if let polishPromptPath, !polishPromptPath.isEmpty {
            prompt = try .load(URL(fileURLWithPath: polishPromptPath))
        } else {
            prompt = .builtin
        }
        let loaded = LoadedPolish(
            runtime: try polishContextFactory(path, prompt),
            model: URL(fileURLWithPath: path).lastPathComponent, version: prompt.version)
        // A failed graph can permanently poison this runtime. Prime before publishing it so
        // a throw releases it under decodeLock, without ever holding stateLock for teardown.
        try prime?(loaded.runtime)
        withState { $0.polishContext = loaded }
        return loaded
    }

    public func polish(
        _ request: ASRPolishRequest,
        isCancelled: @escaping @Sendable () -> Bool
    ) -> SidecarTerminal {
        let started = DispatchTime.now()
        if isCancelled() { return .cancelled }
        guard let polishModelPath else {
            return .failure(code: .modelNotInstalled, detail: nil, fatal: false)
        }
        guard request.text.count <= PolishPolicy.maximumCharacters, !request.text.allSatisfy(\.isWhitespace) else {
            return .failure(code: .invalidRequest, detail: nil, fatal: false)
        }

        // The budget includes waiting for model ownership and any cold load. Qwen3 polls this
        // same deadline before each graph. Check again after the final graph, which cannot abort.
        func interruption() -> SidecarTerminal? {
            if isCancelled() { return .cancelled }
            if Self.elapsedMs(from: started, to: .now()) >= request.timeoutMs {
                return .failure(code: .timeout, detail: nil, fatal: false)
            }
            return nil
        }

        // Preload can own the device for seconds. Never wait that long to observe a stop,
        // and keep the deadline monotonic rather than relying on a wall-clock lock timeout.
        while !decodeLock.try() {
            if let terminal = interruption() { return terminal }
            Thread.sleep(forTimeInterval: 0.005)
        }
        defer { decodeLock.unlock() }
        if let terminal = interruption() { return terminal }
        let loaded: LoadedPolish
        let loadStart = DispatchTime.now()
        do {
            loaded = try loadPolishContext(polishModelPath)
        } catch {
            return interruption() ?? .failure(code: .modelLoadFailed, detail: nil, fatal: false)
        }
        defer { scheduleIdleUnload() }
        if let terminal = interruption() { return terminal }
        let inferenceStart = DispatchTime.now()
        let prompt = loaded.runtime.render(request.text)
        let remaining = Qwen3PolishContext.cells - prompt.tokens.count
        guard remaining > 0 else {
            return .failure(code: .invalidRequest, detail: nil, fatal: false)
        }
        let limit = min(remaining, prompt.inputCount * 3 / 2 + 64)
        do {
            let text = try loaded.runtime.generate(prompt: prompt.tokens, maxNewTokens: Int32(limit)) {
                interruption() != nil
            }
            if let terminal = interruption() { return terminal }
            let load = Self.elapsedMs(from: loadStart, to: inferenceStart)
            let inference = Self.elapsedMs(from: inferenceStart, to: .now())
            return .polished(
                text: text, model: loaded.model, promptVersion: loaded.version,
                timings: ASRTimings(load: load, inference: inference, total: load + inference))
        } catch Qwen3ContextError.cancelled {
            return interruption() ?? .cancelled
        } catch Qwen3ContextError.invalidArgument {
            return .failure(code: .invalidRequest, detail: nil, fatal: false)
        } catch {
            // A failed native graph can poison the same device used by Granite.
            return .failure(code: .inferenceFailed, detail: nil, fatal: true)
        }
    }

    public func transcribe(
        _ request: ASRTranscribeRequest,
        isCancelled: @escaping @Sendable () -> Bool
    ) -> SidecarTerminal {
        if isCancelled() { return .cancelled }
        return decodeLock.withLock {
            transcribeLocked(request, isCancelled: isCancelled)
        }
    }

    private func transcribeLocked(
        _ request: ASRTranscribeRequest,
        isCancelled: @escaping @Sendable () -> Bool
    ) -> SidecarTerminal {
        let samples: [Float]
        let context: any GraniteRuntimeContext
        switch prepare(request) {
        case .failure(let code, let detail): return .failure(code: code, detail: detail, fatal: false)
        case .ready(let decoded, let loaded):
            samples = decoded
            context = loaded
        }
        defer { scheduleIdleUnload() }

        if isCancelled() { return .cancelled }

        // A crash-recovery-truncated WAV can legitimately decode to zero samples: nothing is
        // wrong with the device, there is simply nothing to transcribe, and nothing to spot.
        if samples.isEmpty {
            let loadMs = stateLock.withLock { self.loadMs }
            var transcript = GraniteTranscriptMapping.emptyTranscript
            transcript.termSpots = request.spotTerms.map { _ in [] }
            return result(transcript, loadMs: loadMs, inferenceMs: 0)
        }

        let started = DispatchTime.now().uptimeNanoseconds
        let decoded: (raw: GraniteRawResult, spots: [TermSpot]?)
        do {
            decoded = try decode(context, samples: samples, isCancelled: isCancelled, spotTerms: request.spotTerms)
        } catch {
            // The abort callback's answer and a client cancel that raced a failure both mean the
            // reader asked for this to stop: answer that rather than an inference failure.
            if isCancelled() { return .cancelled }
            switch error as? GraniteContextError {
            case .cancelled?:
                return .cancelled
            case .invalidArgument(let detail)?:
                return .failure(code: .unsupportedAudioFormat, detail: detail, fatal: false)
            default:
                // The Metal device may be poisoned; only a fresh process recovers it.
                return .failure(code: .inferenceFailed, detail: String(describing: error), fatal: true)
            }
        }
        let inferenceMs = Int((DispatchTime.now().uptimeNanoseconds - started) / 1_000_000)

        if isCancelled() { return .cancelled }

        let loadMs = stateLock.withLock { self.loadMs }
        var transcript = GraniteTranscriptMapping.transcript(from: decoded.raw)
        transcript.termSpots = decoded.spots
        return result(transcript, loadMs: loadMs, inferenceMs: inferenceMs)
    }

    private func result(_ transcript: ASRTranscript, loadMs: Int, inferenceMs: Int) -> SidecarTerminal {
        .result(
            transcript: transcript,
            backendId: backendId,
            modelId: GraniteModelContract.modelId,
            modelRevision: GraniteModelContract.revision,
            timings: ASRTimings(load: loadMs, inference: inferenceMs, total: loadMs + inferenceMs)
        )
    }

    private enum Preparation {
        case ready([Float], any GraniteRuntimeContext)
        case failure(code: ASRErrorCode, detail: String?)
    }

    /// Everything that can fail before the decode, in the order every backend applies it:
    /// request shape, model availability, audio decoding, model load.
    private func prepare(_ request: ASRTranscribeRequest) -> Preparation {
        let audioURL: URL
        switch SidecarRequestValidation.validate(
            request,
            modelId: GraniteModelContract.modelId,
            modelRevision: GraniteModelContract.revision,
            modelFile: cache.artifact.file
        ) {
        case .audioPath(let url): audioURL = url
        case .failure(let code, let detail): return .failure(code: code, detail: detail)
        }

        // Never blocks on the download: a cold acquisition cannot fit inside the client's 30 s
        // transcribe timeout, and the preload thread is already fetching.
        guard cache.cacheOK() else {
            return .failure(
                code: .modelNotInstalled,
                detail: "\(GraniteModelContract.modelId) is still being acquired; retry once it has finished"
            )
        }

        let samples: [Float]
        do {
            samples = try WAVFile.readSamples(at: audioURL)
        } catch {
            return .failure(code: .unsupportedAudioFormat, detail: String(describing: error))
        }

        do {
            return .ready(samples, try loadContext())
        } catch let error as ModelCacheError {
            if case .manifestMismatch = error {
                return .failure(code: .manifestMismatch, detail: error.description)
            }
            return loadFailure(error.description)
        } catch {
            return loadFailure(String(describing: error))
        }
    }

    /// Maps a model-load failure, first asking whether the cached bytes are still the pinned
    /// artifact: `cacheOK()` compares the manifest and byte count only, so a load failure is the
    /// one moment a bit-rotted cache can be told apart from a broken runtime.
    private func loadFailure(_ detail: String) -> Preparation {
        guard !cache.verifyModelDigestOnDisk() else {
            return .failure(code: .modelLoadFailed, detail: detail)
        }
        log("cached model failed digest re-verification after a load failure; removing it")
        cache.removeModelAndManifest()
        reacquireOnce()
        return .failure(
            code: .modelNotInstalled,
            detail: "cached model failed digest re-verification and was removed; it will be re-downloaded"
        )
    }

    /// Re-acquires the artifact the load-failure path just deleted, at most once per process.
    ///
    /// The deletion leaves the sidecar with no weights at all, and nothing else in the process
    /// would fetch them again: every later `transcribe` would answer `model_not_installed` —
    /// which the app presents as "the speech model has not finished downloading yet" — until the
    /// reader found the menu's retry or relaunched. This is what makes that sentence, and the
    /// promise in the failure detail, true.
    ///
    /// Off the caller's thread because the caller is a decode inside the client's 30 s timeout,
    /// which a fresh half-gigabyte transfer cannot fit. Latched at one attempt because an
    /// automatic re-download must never become a loop; it cannot become one on its own either,
    /// since `ensureModel` verifies the digest before the bytes are moved into place, so a load
    /// failure over freshly fetched bytes finds a matching digest and reports a broken runtime
    /// instead of deleting them again. The latch is the second brake, not the only one.
    private func reacquireOnce() {
        stateLock.lock()
        let claimed = !reacquisitionSpent
        reacquisitionSpent = true
        let isShuttingDown = shutdownProbe ?? { false }
        stateLock.unlock()
        guard claimed, !isShuttingDown() else { return }

        log("re-acquiring the removed model once; the next dictation can use it")
        Thread.detachNewThread { [self] in
            do {
                try warmUp(isShuttingDown: isShuttingDown)
            } catch {
                log("automatic re-acquisition failed: \(error)")
            }
        }
    }

    /// `decodeLock` stays held until the caller has finished using the loaded context.
    private func loadContext() throws -> any GraniteRuntimeContext {
        if let existing = currentContext() { return existing }

        let started = DispatchTime.now().uptimeNanoseconds
        do {
            let created = try contextFactory(cache.modelURL.path)
            let elapsed = Int((DispatchTime.now().uptimeNanoseconds - started) / 1_000_000)
            stateLock.lock()
            context = created
            loadMs = elapsed
            loadFailed = false
            // The artifact is here and it loads, so whatever the last attempt tripped over is
            // settled: the same event clears both latches.
            lastAcquisitionError = nil
            stateLock.unlock()
            return created
        } catch {
            stateLock.lock()
            loadFailed = true
            stateLock.unlock()
            throw error
        }
    }

    // MARK: - Idle unload

    /// Whether a loaded model has now been idle long enough to release.
    ///
    /// Split out from the timer so the decision is testable without a loadable model; the
    /// process-level behaviour is covered by the integration test in `SidecarProcessTests`.
    static func isIdleUnloadDue(idleUnloadMs: Int, contextLoaded: Bool, idleMs: Int) -> Bool {
        idleUnloadMs > 0 && contextLoaded && idleMs >= idleUnloadMs
    }

    func shouldUnloadNow(now: DispatchTime) -> Bool {
        stateLock.lock()
        let loaded = context != nil || polishContext != nil
        let idleMs = Self.elapsedMs(from: lastDecodeEndedAt, to: now)
        stateLock.unlock()
        return Self.isIdleUnloadDue(idleUnloadMs: idleUnloadMs, contextLoaded: loaded, idleMs: idleMs)
    }

    private static func elapsedMs(from start: DispatchTime, to end: DispatchTime) -> Int {
        guard end.uptimeNanoseconds > start.uptimeNanoseconds else { return 0 }
        return Int((end.uptimeNanoseconds - start.uptimeNanoseconds) / 1_000_000)
    }

    /// One deadline shared by both models. Reusing the source moves it on each
    /// decode without waking a resting process periodically.
    private func scheduleIdleUnload() {
        guard idleUnloadMs > 0 else { return }
        let now = DispatchTime.now()
        withState { $0.lastDecodeEndedAt = now }
        if idleTimer == nil {
            let timer = DispatchSource.makeTimerSource(queue: idleQueue)
            timer.setEventHandler { [weak self] in self?.unloadIfIdle() }
            idleTimer = timer
            timer.activate()
        }
        idleTimer?.schedule(deadline: now + .milliseconds(idleUnloadMs))
    }

    private func unloadIfIdle() {
        let elapsed: Int? = decodeLock.withLock {
            guard let idleTimer else { return nil }
            let now = DispatchTime.now()
            // Dispatch can fire early, or an old event can be queued behind a decode.
            // Recheck under the same ownership as the release, never before taking it.
            guard shouldUnloadNow(now: now) else {
                idleTimer.schedule(deadline: lastDecodeEndedAt + .milliseconds(idleUnloadMs))
                return nil
            }
            releaseContext()
            return Self.elapsedMs(from: lastDecodeEndedAt, to: now)
        }
        if let elapsed {
            log("idle unload after \(elapsed)ms; the next dictation reloads the model")
        }
    }

    private func currentContext() -> (any GraniteRuntimeContext)? {
        stateLock.lock()
        defer { stateLock.unlock() }
        return context
    }

    /// Called under `decodeLock`. The last consumer of the graph is the spotter, not
    /// the greedy token copy. Neither the returned tokens nor spots borrow its storage.
    private func decode(
        _ context: any GraniteRuntimeContext,
        samples: [Float],
        isCancelled: @escaping () -> Bool,
        spotTerms: [ASRSpotTerm]? = nil
    ) throws -> (raw: GraniteRawResult, spots: [TermSpot]?) {
        let raw = try context.transcribe(samples: samples, isCancelled: isCancelled)
        defer { context.clearResult() }
        return (raw, spotTerms.flatMap { spots(for: $0, in: context, raw: raw) })
    }

    /// The renderable spots for `terms` over the run that produced `raw`. Nil when spotting
    /// itself fails: the transcript is still owed, so it goes out without `term_spots`. Called
    /// with `decodeLock` held.
    private func spots(for terms: [ASRSpotTerm], in context: any GraniteRuntimeContext, raw: GraniteRawResult)
        -> [TermSpot]?
    {
        let tables: GraniteSpotTables
        if let existing = spotTables, existing.context === context {
            tables = existing
        } else {
            do {
                tables = try GraniteSpotTables(context: context)
            } catch {
                log("term spotting unavailable: \(error)")
                return nil
            }
            spotTables = tables
        }
        let patterns = tables.patterns(for: terms.map(\.variants))
        let candidates =
            context.withLastLogits { logits, frames in
                CTCWordSpotter.candidates(
                    logits: logits,
                    frames: frames,
                    vocabulary: context.vocabularySize,
                    blank: context.blankId,
                    patterns: patterns
                )
            } ?? []
        return GraniteTermSpotting.spots(from: candidates, raw: raw).filter { $0.firstWord != nil }
    }
}
