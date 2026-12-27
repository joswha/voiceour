import Darwin
import Dispatch
import Foundation
import VoiceCore

struct SidecarLaunchConfiguration: Sendable {
    var executableURL: URL
    var arguments: [String]
    var environment: [String: String]
    /// Where this sidecar's stderr is forwarded. Nil everywhere in production,
    /// which forwards to the host's stderr; see `forwardStderrToHost`. Scoped to
    /// one configuration rather than a process-wide override so a test that
    /// installs one cannot swallow a concurrently running suite's diagnostics.
    var stderrSink: (@Sendable (UnsafeRawBufferPointer) -> Void)?

    init(
        executableURL: URL,
        arguments: [String],
        environment: [String: String] = [:],
        stderrSink: (@Sendable (UnsafeRawBufferPointer) -> Void)? = nil
    ) {
        self.executableURL = executableURL
        self.arguments = arguments
        self.environment = environment
        self.stderrSink = stderrSink
    }

    /// Launches the bundled `voiceour-asr` helper directly.
    ///
    /// No interpreter, no project directory, no arguments: the helper is a sibling of the
    /// running executable in both a SwiftPM products directory and `Contents/MacOS`, which is
    /// what lets a copied `.app` transcribe at all.
    static func sidecar(
        executableURL: URL,
        backend: String = "fake",
        parentEnvironment: [String: String] = ProcessInfo.processInfo.environment
    ) -> SidecarLaunchConfiguration {
        // The helper receives only process basics and Voiceour controls, not unrelated API keys
        // or shell secrets. Proxy and TLS names stay allowlisted because the one permitted
        // network path — downloading the pinned model artifact — must honor the user's route
        // and trust configuration.
        let permittedNames: Set<String> = [
            "PATH", "HOME", "TMPDIR",
            "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE",
            "https_proxy", "http_proxy", "no_proxy", "ssl_cert_file",
        ]
        var environment: [String: String] = [:]
        for (name, value) in parentEnvironment
        where permittedNames.contains(name) || name.hasPrefix("VOICEOUR_") {
            environment[name] = value
        }
        environment["VOICEOUR_ASR_BACKEND"] = backend
        environment["VOICEOUR_PRELOAD"] = "1"
        return SidecarLaunchConfiguration(
            executableURL: executableURL,
            arguments: [],
            environment: environment
        )
    }
}

public enum SidecarASRClientError: Error, Equatable {
    case launchFailed(String)
    case noHello
    case incompatibleHello
    case protocolError(ASRErrorMessage)
    case unexpectedMessage(String)
    case timeout
    case processExited(String)
    case writeFailed(String)
}

/// `ASRClienting` requires `Sendable`, and this satisfies it without an escape
/// hatch: every stored property is immutable and every piece of mutable state
/// lives in the `SidecarProcessRuntime` actor below.
public final class SidecarASRClient: ASRClienting, TranscriptPolishing {
    private let runtime: SidecarProcessRuntime
    /// How this client spawns its sidecar. Internal so the registry's tests can pin
    /// what each backend's helper is told, environment included.
    let launch: SidecarLaunchConfiguration
    /// The model this client's sidecar must have loaded, echoed on every
    /// transcribe so a stale cache fails as a mismatch instead of quietly
    /// transcribing with other weights. Nil for a backend that pins no model.
    let expectedModel: ASRExpectedModel?

    init(launch: SidecarLaunchConfiguration, expectedModel: ASRExpectedModel? = nil) {
        self.runtime = SidecarProcessRuntime(launch: launch)
        self.launch = launch
        self.expectedModel = expectedModel
    }

    public convenience init(
        sidecarExecutableURL: URL,
        backend: String = ProcessInfo.processInfo.environment["VOICEOUR_ASR_BACKEND"] ?? "fake",
        expectedModel: ASRExpectedModel? = nil
    ) {
        self.init(
            launch: .sidecar(
                executableURL: sidecarExecutableURL,
                backend: backend
            ),
            expectedModel: expectedModel
        )
    }

    deinit {
        let runtime = runtime
        Task.detached { await runtime.shutdown() }
    }

    public func transcribe(_ audio: RecordedAudio, timeoutMs: Int) async throws -> ASRResult {
        try await transcribe(audio, timeoutMs: timeoutMs, spotTerms: [])
    }

    /// `spot_terms` goes on the wire only when there is something to spot.
    public func transcribe(_ audio: RecordedAudio, timeoutMs: Int, spotTerms: [ASRSpotTerm]) async throws -> ASRResult {
        let request = ASRTranscribeRequest(
            requestId: UUID().uuidString,
            audio: audio.meta,
            expectedModel: expectedModel,
            timeoutMs: timeoutMs,
            spotTerms: spotTerms.isEmpty ? nil : spotTerms
        )
        return try await runRequest(requestId: request.requestId, timeoutMs: timeoutMs) {
            try await self.runtime.transcribe(request)
        }
    }

    /// Let the engine report its own timeout before the client cancels an unresponsive request.
    public func polish(_ text: String, timeoutMs: Int) async throws -> PolishedTranscript {
        let request = ASRPolishRequest(requestId: UUID().uuidString, text: text, timeoutMs: timeoutMs)
        let replyAllowanceMs = 1_500
        let localTimeoutMs = min(timeoutMs, Int.max - replyAllowanceMs) + replyAllowanceMs
        return try await runRequest(requestId: request.requestId, timeoutMs: localTimeoutMs) {
            try await self.runtime.polish(request)
        }
    }

    public func health(timeoutMs: Int) async throws -> ASRBackendHealth {
        let request = ASRHealthRequest(requestId: UUID().uuidString)
        return try await runRequest(requestId: request.requestId, timeoutMs: timeoutMs) {
            try await self.runtime.health(request)
        }
    }

    public func warmUp() async {
        try? await runtime.warmUp()
    }

    /// Replaces the sidecar: a live one never repeats a download that failed, and the preload of a
    /// new one starts it over from the bytes already on disk.
    public func retryAcquisition() async {
        await runtime.restart()
    }

    private func runRequest<T: Sendable>(
        requestId: String,
        timeoutMs: Int,
        operation: @escaping @Sendable () async throws -> T
    ) async throws -> T {
        try Task.checkCancellation()
        let requestTask = Task.detached(priority: .userInitiated) {
            try await operation()
        }

        let raceBox = RequestRaceBox<T>()
        let timer = Self.timeout(after: timeoutMs) {
            raceBox.resolve(.timedOut, cancelling: requestTask)
        }
        let race = await withTaskCancellationHandler {
            await withCheckedContinuation { continuation in
                raceBox.install(continuation)

                Task.detached(priority: .userInitiated) {
                    do {
                        raceBox.resolve(.value(try await requestTask.value))
                    } catch {
                        raceBox.resolve(.failure(error))
                    }
                }
            }
        } onCancel: {
            raceBox.resolve(.cancelled, cancelling: requestTask)
        }
        timer.cancel()

        switch race {
        case .value(let value):
            return value
        case .failure(let error):
            if error is CancellationError {
                throw CancellationError()
            }
            throw error
        case .timedOut:
            await cleanupInterruptedRequest(requestId: requestId, requestTask: requestTask, interruption: .timeout)
            throw SidecarASRClientError.timeout
        case .cancelled:
            await cleanupInterruptedRequest(requestId: requestId, requestTask: requestTask, interruption: .cancellation)
            throw CancellationError()
        }
    }

    private func cleanupInterruptedRequest<T: Sendable>(
        requestId: String,
        requestTask: Task<T, Error>,
        interruption: RequestInterruption
    ) async {
        let cleanup = Task.detached(priority: .userInitiated) { [runtime] in
            await runtime.sendCancel(requestId: requestId)
            let completed = await Self.waitForCompletion(requestTask, milliseconds: 500)
            if !completed {
                await runtime.terminateUnresponsiveRequest(requestId: requestId, interruption: interruption)
            }
        }
        await cleanup.value
    }

    private static func waitForCompletion<T: Sendable>(_ task: Task<T, Error>, milliseconds: Int) async -> Bool {
        let raceBox = RequestRaceBox<Bool>()
        let timer = timeout(after: milliseconds) { raceBox.resolve(.value(false)) }
        let race = await withCheckedContinuation { continuation in
            raceBox.install(continuation)

            Task.detached(priority: .userInitiated) {
                _ = try? await task.value
                raceBox.resolve(.value(true))
            }
        }
        timer.cancel()
        guard case .value(let completed) = race else { return false }
        return completed
    }

    /// A completed request must not keep its transcript alive until the original deadline.
    private static func timeout(
        after milliseconds: Int, perform: @escaping @Sendable () -> Void
    ) -> Task<Void, Never> {
        Task.detached(priority: .userInitiated) {
            try? await Task.sleep(for: .milliseconds(max(milliseconds, 1)))
            if !Task.isCancelled { perform() }
        }
    }

    /// Foundation also detects UTF-16/32; this wire accepts only UTF-8 JSON.
    /// Literal NUL is forbidden by JSON and would otherwise admit BOM-free UTF-16 ASCII.
    private static func hasUTF8JSONEncoding(_ data: Data) -> Bool {
        data.withUnsafeBytes { bytes in
            var iterator = bytes.makeIterator()
            var decoder = UTF8()
            while true {
                switch decoder.decode(&iterator) {
                case .scalarValue(let scalar):
                    if scalar.value == 0 { return false }
                case .emptyInput:
                    return true
                case .error:
                    return false
                }
            }
        }
    }

    private static func messageType(from data: Data) throws -> String {
        let object = try JSONSerialization.jsonObject(with: data) as? [String: Any]
        return object?["type"] as? String ?? ""
    }

    private enum DecodedResponseFrame {
        case result(ASRResult)
        case polished(ASRPolishResult)
        case health(ASRHealthResponse)
        case error(ASRErrorMessage)
        case cancelled(ASRCancelledMessage)
    }

    private static func decodeResponseFrame(_ data: Data) throws -> DecodedResponseFrame {
        guard hasUTF8JSONEncoding(data) else {
            throw SidecarASRClientError.protocolError(
                ASRErrorMessage(
                    code: .incompatibleProtocol, requestId: nil, detail: "Invalid sidecar response encoding")
            )
        }
        switch try messageType(from: data) {
        case "result":
            let result = try ASRWire.decode(ASRResult.self, from: data)
            try requireCompatibleProtocol(result.protocolVersion, requestId: result.requestId)
            return .result(result)
        case "polished":
            let result = try ASRWire.decode(ASRPolishResult.self, from: data)
            try requireCompatibleProtocol(result.protocolVersion, requestId: result.requestId)
            return .polished(result)
        case "health":
            let health = try ASRWire.decode(ASRHealthResponse.self, from: data)
            try requireCompatibleProtocol(health.protocolVersion, requestId: health.requestId)
            return .health(health)
        case "error":
            let error = try ASRWire.decode(ASRErrorMessage.self, from: data)
            try requireCompatibleProtocol(error.protocolVersion, requestId: error.requestId)
            return .error(error)
        case "cancelled":
            let cancelled = try ASRWire.decode(ASRCancelledMessage.self, from: data)
            try requireCompatibleProtocol(cancelled.protocolVersion, requestId: cancelled.requestId)
            return .cancelled(cancelled)
        default:
            throw SidecarASRClientError.protocolError(
                ASRErrorMessage(
                    code: .incompatibleProtocol,
                    requestId: nil,
                    detail: "Unrecognized sidecar response type"
                )
            )
        }
    }

    private static func requireCompatibleProtocol(_ version: Int, requestId: String?) throws {
        guard version == asrProtocolVersion else {
            throw SidecarASRClientError.protocolError(
                ASRErrorMessage(
                    code: .incompatibleProtocol,
                    requestId: requestId,
                    detail: "protocol_version mismatch"
                )
            )
        }
    }

    private enum RequestRaceResult<T: Sendable> {
        case value(T)
        case failure(Error)
        case timedOut
        case cancelled
    }

    /// First of value/failure/timeout/cancellation wins. `@unchecked Sendable`:
    /// `lock` guards both the continuation and the result.
    private final class RequestRaceBox<T: Sendable>: @unchecked Sendable {
        private let lock = NSLock()
        private var continuation: CheckedContinuation<RequestRaceResult<T>, Never>?
        private var result: RequestRaceResult<T>?

        func install(_ continuation: CheckedContinuation<RequestRaceResult<T>, Never>) {
            lock.lock()
            if let result {
                lock.unlock()
                continuation.resume(returning: result)
                return
            }
            self.continuation = continuation
            lock.unlock()
        }

        func resolve(_ result: RequestRaceResult<T>, cancelling task: Task<T, Error>? = nil) {
            lock.lock()
            if self.result != nil {
                lock.unlock()
                return
            }
            self.result = result
            let continuation = continuation
            self.continuation = nil
            lock.unlock()
            // Claim the race before cancellation can produce its own failure. Cancel outside
            // the lock, but before waking cleanup: the request may still be waiting for hello.
            task?.cancel()
            continuation?.resume(returning: result)
        }
    }

    private enum RequestInterruption: Sendable {
        case timeout
        case cancellation

        var requestError: Error {
            switch self {
            case .timeout:
                return SidecarASRClientError.timeout
            case .cancellation:
                return CancellationError()
            }
        }
    }

    /// Handles and tasks of a sidecar that has not greeted yet. Deliberately not
    /// `Sendable`: it is created, read and torn down only inside
    /// `SidecarProcessRuntime`, and that confinement is the protection.
    private final class StartingSidecar {
        let id: UUID
        let process: Process
        let stdin: DispatchIO
        var waitingForHello: Set<String> = []
        /// Read ends the readers below own a duplicate of. Kept only to close
        /// at teardown: both descriptions carry `O_NONBLOCK` now, so a read API
        /// here would answer an empty pipe with empty data, which every caller
        /// in this file reads as end of stream.
        let stdout: FileHandle
        let stdoutReader: NDJSONLineReader
        let stderr: FileHandle
        let stderrSource: PipeByteSource
        let helloTask: Task<ASRHello, Error>

        init(
            id: UUID,
            process: Process,
            stdin: DispatchIO,
            stdout: FileHandle,
            stdoutReader: NDJSONLineReader,
            stderr: FileHandle,
            stderrSource: PipeByteSource,
            helloTask: Task<ASRHello, Error>
        ) {
            self.id = id
            self.process = process
            self.stdin = stdin
            self.stdout = stdout
            self.stdoutReader = stdoutReader
            self.stderr = stderr
            self.stderrSource = stderrSource
            self.helloTask = helloTask
        }
    }

    /// The greeted sidecar. Deliberately not `Sendable`, which is what protects
    /// the mutable `readerTask`: only `SidecarProcessRuntime` touches this box,
    /// so the actor serializes every read and write.
    private final class RunningSidecar {
        let id: UUID
        let process: Process
        let stdin: DispatchIO
        /// Close-only, for the reason spelled out on `StartingSidecar.stdout`.
        let stdout: FileHandle
        let stdoutReader: NDJSONLineReader
        let stderr: FileHandle
        let hello: ASRHello
        let stderrSource: PipeByteSource
        /// Installed by `startReader(for:)`, cancelled by `stopReaders(of:)`,
        /// both actor-isolated: the actor is this field's only writer.
        var readerTask: Task<Void, Never>?

        init(starting: StartingSidecar, hello: ASRHello) {
            self.id = starting.id
            self.process = starting.process
            self.stdin = starting.stdin
            self.stdout = starting.stdout
            self.stdoutReader = starting.stdoutReader
            self.stderr = starting.stderr
            self.hello = hello
            self.stderrSource = starting.stderrSource
        }
    }

    private enum PendingRequest {
        case transcribe(CheckedContinuation<ASRResult, Error>)
        case polish(CheckedContinuation<PolishedTranscript, Error>)
        case health(CheckedContinuation<ASRBackendHealth, Error>)

        func resumeTranscribe(_ result: ASRResult) {
            guard case .transcribe(let continuation) = self else {
                return resume(throwing: SidecarASRClientError.unexpectedMessage(result.type))
            }
            continuation.resume(returning: result)
        }

        func resumePolish(_ result: ASRPolishResult) {
            guard case .polish(let continuation) = self else {
                return resume(throwing: SidecarASRClientError.unexpectedMessage(result.type))
            }
            continuation.resume(
                returning: PolishedTranscript(
                    text: result.text,
                    model: result.model,
                    promptVersion: result.promptVersion,
                    inferenceMs: result.timingsMs.inference
                )
            )
        }

        func resumeHealth(_ health: ASRBackendHealth) {
            guard case .health(let continuation) = self else {
                return resume(throwing: SidecarASRClientError.unexpectedMessage("health"))
            }
            continuation.resume(returning: health)
        }

        func resume(throwing error: Error) {
            switch self {
            case .transcribe(let continuation):
                continuation.resume(throwing: error)
            case .polish(let continuation):
                continuation.resume(throwing: error)
            case .health(let continuation):
                continuation.resume(throwing: error)
            }
        }
    }

    private actor SidecarProcessRuntime {
        private let launch: SidecarLaunchConfiguration
        private var starting: StartingSidecar?
        private var running: RunningSidecar?
        private var pending: [String: PendingRequest] = [:]

        init(launch: SidecarLaunchConfiguration) {
            self.launch = launch
        }

        func warmUp() async throws {
            _ = try await ensureRunning()
        }

        func transcribe(_ request: ASRTranscribeRequest) async throws -> ASRResult {
            try await send(request, requestId: request.requestId, pendingRequest: PendingRequest.transcribe)
        }

        func polish(_ request: ASRPolishRequest) async throws -> PolishedTranscript {
            try await send(request, requestId: request.requestId, pendingRequest: PendingRequest.polish)
        }

        func health(_ request: ASRHealthRequest) async throws -> ASRBackendHealth {
            try await send(request, requestId: request.requestId, pendingRequest: PendingRequest.health)
        }

        /// No suspension between registration and submission: a cancel must follow its request
        /// on the same stream, even when the request itself has filled the pipe.
        private func send<Response: Sendable>(
            _ request: some Encodable & Sendable,
            requestId: String,
            pendingRequest: (CheckedContinuation<Response, Error>) -> PendingRequest
        ) async throws -> Response {
            try Task.checkCancellation()
            let sidecar = try await ensureRunning(requestId: requestId)
            try Task.checkCancellation()
            let frame: DispatchData
            do {
                frame = try await Self.encodeRequest(request)
            } catch {
                let failure = SidecarASRClientError.writeFailed(error.localizedDescription)
                writeFailed(failure, sidecarId: sidecar.id)
                throw failure
            }
            try Task.checkCancellation()
            guard running === sidecar else {
                throw SidecarASRClientError.processExited("sidecar stopped before request submission")
            }
            return try await withCheckedThrowingContinuation { continuation in
                pending[requestId] = pendingRequest(continuation)
                write(frame, to: sidecar)
            }
        }

        // Even a character-limited request can have an arbitrarily large UTF-8 representation.
        // Keep its encoding and the stream's owned copy off the runtime actor too.
        @concurrent
        private static func encodeRequest(_ request: some Encodable & Sendable) async throws -> sending DispatchData {
            try encodeFrame(request)
        }

        private static func encodeFrame(_ message: some Encodable) throws -> DispatchData {
            try ASRWire.encodeLine(message).withUnsafeBytes { DispatchData(bytes: $0) }
        }

        func sendCancel(requestId: String) {
            guard pending[requestId] != nil, let running else { return }
            do {
                write(try Self.encodeFrame(ASRCancelRequest(requestId: requestId)), to: running)
            } catch {
                // The caller will terminate if the sidecar stays silent after cancellation.
            }
        }

        private func write(_ frame: DispatchData, to sidecar: RunningSidecar) {
            let sidecarId = sidecar.id
            sidecar.stdin.write(offset: 0, data: frame, queue: .global(qos: .userInitiated)) { [weak self] _, _, code in
                guard code != 0 else { return }
                let error = NSError(domain: NSPOSIXErrorDomain, code: Int(code))
                Task { await self?.writeFailed(.writeFailed(error.localizedDescription), sidecarId: sidecarId) }
            }
        }

        private func writeFailed(_ error: SidecarASRClientError, sidecarId: UUID) {
            // A stopped stream can still deliver the completion of an interrupted write.
            guard running?.id == sidecarId else { return }
            failAllAndStop(requestId: nil, requestError: nil, otherError: error, terminate: true)
        }

        func terminateUnresponsiveRequest(requestId: String, interruption: RequestInterruption) {
            // The original child may have finished or been replaced while grace expired.
            if starting?.waitingForHello.contains(requestId) == true {
                terminateStarting()
                return
            }
            guard pending[requestId] != nil else { return }
            let reason = "sidecar did not finish request \(requestId) after cancel"
            failAllAndStop(
                requestId: requestId,
                requestError: interruption.requestError,
                otherError: SidecarASRClientError.processExited(reason),
                terminate: true
            )
        }

        func shutdown() {
            stop(reason: "sidecar client shut down")
        }

        /// Returns once the new process is launched, not once it has greeted: the next request waits
        /// for the greeting under its own deadline, so a process that never greets cannot hold a
        /// retry open. A launch that fails is reported there too, because that request launches again.
        ///
        /// No suspension between the stop and the launch: a request arriving in between would start
        /// a process of its own, and one of the two would be lost with nobody left to stop it.
        func restart() {
            stop(reason: "sidecar restarted to acquire the model again")
            starting = try? startProcess()
        }

        private func stop(reason: String) {
            failAllAndStop(
                requestId: nil,
                requestError: nil,
                otherError: SidecarASRClientError.processExited(reason),
                terminate: true
            )
            terminateStarting()
        }

        private func ensureRunning(requestId: String? = nil) async throws -> RunningSidecar {
            if let running {
                if running.process.isRunning {
                    return running
                }
                failAllAndStop(
                    requestId: nil,
                    requestError: nil,
                    otherError: SidecarASRClientError.processExited("sidecar process is no longer running"),
                    terminate: false
                )
            }

            let starting: StartingSidecar
            if let current = self.starting {
                starting = current
            } else {
                starting = try startProcess()
                self.starting = starting
            }
            if let requestId { starting.waitingForHello.insert(requestId) }
            defer { if let requestId { starting.waitingForHello.remove(requestId) } }
            return try await finishStarting(starting)
        }

        private func startProcess() throws -> StartingSidecar {
            let id = UUID()
            let process = Process()
            process.executableURL = launch.executableURL
            process.arguments = launch.arguments
            process.environment = launch.environment

            let stdin = Pipe()
            let stdout = Pipe()
            let stderr = Pipe()
            process.standardInput = stdin
            process.standardOutput = stdout
            process.standardError = stderr
            process.terminationHandler = { [weak self] process in
                let status = Int(process.terminationStatus)
                Task { await self?.processTerminated(sidecarId: id, status: status) }
            }

            // A closed read end must be a write failure, not a signal to the host process.
            let input = stdin.fileHandleForWriting
            guard fcntl(input.fileDescriptor, F_SETNOSIGPIPE, 1) != -1 else {
                throw SidecarASRClientError.writeFailed(
                    NSError(domain: NSPOSIXErrorDomain, code: Int(errno)).localizedDescription)
            }

            do {
                try process.run()
            } catch {
                throw SidecarASRClientError.launchFailed(error.localizedDescription)
            }

            // One stream per process serializes whole frames, including partial writes. Only its
            // cleanup handler may close the descriptor, after Dispatch has relinquished it.
            let writer = DispatchIO(type: .stream, fileDescriptor: input.fileDescriptor, queue: .global()) { _ in
                try? input.close()
            }

            let stderrHandle = stderr.fileHandleForReading
            let stderrSource = forwardStderrToHost(from: stderrHandle, sink: launch.stderrSink)

            let stdoutHandle = stdout.fileHandleForReading
            let stdoutReader = NDJSONLineReader(reading: stdoutHandle, label: "voiceour.sidecar.stdout")
            let helloTask = Task.detached(priority: .userInitiated) { () throws -> ASRHello in
                guard let helloLine = await stdoutReader.nextLine() else {
                    throw SidecarASRClientError.noHello
                }
                guard SidecarASRClient.hasUTF8JSONEncoding(helloLine),
                    let hello = try? ASRWire.decode(ASRHello.self, from: helloLine),
                    hello.type == "hello",
                    hello.protocolVersion == asrProtocolVersion
                else {
                    throw SidecarASRClientError.incompatibleHello
                }
                return hello
            }

            return StartingSidecar(
                id: id,
                process: process,
                stdin: writer,
                stdout: stdoutHandle,
                stdoutReader: stdoutReader,
                stderr: stderrHandle,
                stderrSource: stderrSource,
                helloTask: helloTask
            )
        }

        private func finishStarting(_ starting: StartingSidecar) async throws -> RunningSidecar {
            do {
                let hello = try await starting.helloTask.value
                if let running, running.id == starting.id {
                    return running
                }
                guard self.starting?.id == starting.id else {
                    throw SidecarASRClientError.processExited("sidecar startup was interrupted")
                }

                let running = RunningSidecar(starting: starting, hello: hello)
                self.starting = nil
                self.running = running
                startReader(for: running)
                return running
            } catch {
                if self.starting?.id == starting.id {
                    self.starting = nil
                    closeStarting(starting)
                }
                throw error
            }
        }

        private func startReader(for running: RunningSidecar) {
            let reader = running.stdoutReader
            let sidecarId = running.id
            running.readerTask = Task.detached(priority: .userInitiated) { [weak self] in
                while let line = await reader.nextLine() {
                    await self?.handleLine(line, sidecarId: sidecarId)
                }
                await self?.stdoutClosed(sidecarId: sidecarId)
            }
        }

        private func handleLine(_ line: Data, sidecarId: UUID) {
            guard running?.id == sidecarId else { return }

            let frame: DecodedResponseFrame
            do {
                frame = try SidecarASRClient.decodeResponseFrame(line)
            } catch {
                let clientError =
                    (error as? SidecarASRClientError)
                    ?? .protocolError(
                        ASRErrorMessage(
                            code: .incompatibleProtocol,
                            requestId: nil,
                            detail: "Malformed sidecar response frame"
                        )
                    )
                // This actor still owns the guarded process: no await separates decoding from
                // teardown. Fail all pending calls and discard any valid tail on this channel.
                failAllAndStop(
                    requestId: nil,
                    requestError: nil,
                    otherError: clientError,
                    terminate: true
                )
                return
            }

            switch frame {
            case .result(let result):
                guard let pending = pending.removeValue(forKey: result.requestId) else { return }
                pending.resumeTranscribe(result)
            case .polished(let result):
                guard let pending = pending.removeValue(forKey: result.requestId) else { return }
                pending.resumePolish(result)
            case .health(let response):
                guard let pending = pending.removeValue(forKey: response.requestId), let running else { return }
                pending.resumeHealth(
                    ASRBackendHealth(
                        backendId: running.hello.backendId,
                        // Derived from this probe, never from `hello`: the greeting is sent once
                        // at spawn, so reusing its status reported `model_missing` forever after
                        // a download that had already finished.
                        backendStatus: response.cacheOk ? .ready : .modelMissing,
                        ready: response.ready,
                        modelLoaded: response.modelLoaded,
                        cacheOk: response.cacheOk,
                        downloadFraction: response.downloadFraction,
                        warming: response.warming,
                        // Absent on an older sidecar, which decodes to nil and reads as "it
                        // reports nothing" — the app then falls back to its own inference.
                        lastAcquisitionError: response.lastAcquisitionError
                    ))
            case .error(let error):
                if let requestId = error.requestId {
                    guard let pending = pending.removeValue(forKey: requestId) else { return }
                    pending.resume(throwing: SidecarASRClientError.protocolError(error))
                } else {
                    failAllAndStop(
                        requestId: nil,
                        requestError: nil,
                        otherError: SidecarASRClientError.protocolError(error),
                        terminate: false
                    )
                }
            case .cancelled(let cancelled):
                guard let pending = pending.removeValue(forKey: cancelled.requestId) else { return }
                pending.resume(throwing: CancellationError())
            }
        }

        private func stdoutClosed(sidecarId: UUID) {
            guard running?.id == sidecarId else { return }
            failAllAndStop(
                requestId: nil,
                requestError: nil,
                otherError: SidecarASRClientError.processExited("sidecar stdout closed"),
                terminate: true
            )
        }

        private func processTerminated(sidecarId: UUID, status: Int) {
            if running?.id == sidecarId {
                failAllAndStop(
                    requestId: nil,
                    requestError: nil,
                    otherError: SidecarASRClientError.processExited("sidecar exited with status \(status)"),
                    terminate: false
                )
            }
        }

        private func failAllAndStop(requestId: String?, requestError: Error?, otherError: Error, terminate: Bool) {
            let sidecar = running
            running = nil

            let pendingRequests = pending
            pending.removeAll()

            if let sidecar {
                // Discard queued frames without waiting for the child to read or exit.
                sidecar.stdin.close(flags: .stop)
                if terminate {
                    terminateRunning(sidecar)
                } else {
                    // Even when the sidecar is abandoned rather than signalled,
                    // nothing will read its output again. A reader left running
                    // holds a duplicated descriptor and a task suspended in `nextLine()`.
                    stopReaders(of: sidecar)
                }
            }

            for (pendingRequestId, continuation) in pendingRequests {
                if pendingRequestId == requestId, let requestError {
                    continuation.resume(throwing: requestError)
                } else {
                    continuation.resume(throwing: otherError)
                }
            }
        }

        private func terminateRunning(_ sidecar: RunningSidecar) {
            stopReaders(of: sidecar)
            try? sidecar.stdout.close()
            try? sidecar.stderr.close()
            if sidecar.process.isRunning {
                sidecar.process.terminate()
            }
        }

        /// Stopping a reader is what ends it: each owns a duplicate of the
        /// descriptor it drains and closes that duplicate from its own cancel
        /// handler, so the closes above no longer race a read -- and no longer
        /// end one either. Cancelling the reader task only releases the pull it
        /// is suspended in; the source stop is what retires the descriptor.
        private func stopReaders(of sidecar: RunningSidecar) {
            sidecar.readerTask?.cancel()
            sidecar.stdoutReader.stop()
            sidecar.stderrSource.stop()
        }

        private func terminateStarting() {
            guard let starting else { return }
            self.starting = nil
            closeStarting(starting)
        }

        private func closeStarting(_ starting: StartingSidecar) {
            // Cancelling the hello task resumes its pull immediately. Without
            // it an abandoned startup left that task waiting on a close that
            // no longer ends the reader at all.
            starting.helloTask.cancel()
            starting.stdoutReader.stop()
            starting.stderrSource.stop()
            starting.stdin.close(flags: .stop)
            try? starting.stdout.close()
            try? starting.stderr.close()
            if starting.process.isRunning {
                starting.process.terminate()
            }
        }
    }
}
