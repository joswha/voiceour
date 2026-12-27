import Darwin
import Foundation
import Testing

@testable import VoiceCore
@testable import VoiceMac

/// Transport tests for `SidecarASRClient`.
///
/// Process peers use the Swift `ASRSidecarStub` except for the raw future-version frame below,
/// whose tiny `/bin/sh` peer exists specifically to violate the v1 encoder's contract. No test
/// depends on Python or another optional interpreter.
@Suite("SidecarClientTests", .serialized, .timeLimit(.minutes(1)))
struct SidecarClientTests {
    @Test func sidecarLaunchEnvironmentAllowsRequiredVariablesButDropsSecrets() {
        let configuration = SidecarLaunchConfiguration.sidecar(
            executableURL: URL(fileURLWithPath: "/tmp/voiceour-asr"),
            backend: "granite",
            parentEnvironment: [
                "PATH": "/usr/bin:/bin",
                "HOME": "/Users/test",
                "VOICEOUR_MODEL_CACHE": "/tmp/model-cache",
                "HTTPS_PROXY": "https://proxy.example",
                "https_proxy": "https://lowercase-proxy.example",
                "OPENAI_API_KEY": "must-not-leak",
                "GITHUB_TOKEN": "must-not-leak",
            ]
        )

        #expect(configuration.environment["PATH"] == "/usr/bin:/bin")
        #expect(configuration.environment["HOME"] == "/Users/test")
        #expect(configuration.environment["VOICEOUR_MODEL_CACHE"] == "/tmp/model-cache")
        #expect(configuration.environment["HTTPS_PROXY"] == "https://proxy.example")
        #expect(configuration.environment["https_proxy"] == "https://lowercase-proxy.example")
        #expect(configuration.environment["VOICEOUR_ASR_BACKEND"] == "granite")
        #expect(configuration.environment["VOICEOUR_PRELOAD"] == "1")
        #expect(configuration.environment["OPENAI_API_KEY"] == nil)
        #expect(configuration.environment["GITHUB_TOKEN"] == nil)
    }

    /// The launch writes the backend and the preload switch over any inherited value, and every
    /// other Voiceour control passes through unchanged, the cache override included.
    @Test func sidecarLaunchEnvironmentWritesBackendAndPreloadAndPassesControlsThrough() {
        let configuration = SidecarLaunchConfiguration.sidecar(
            executableURL: URL(fileURLWithPath: "/tmp/voiceour-asr"),
            backend: "fake",
            parentEnvironment: [
                "PATH": "/usr/bin:/bin",
                "VOICEOUR_ASR_BACKEND": "granite",
                "VOICEOUR_PRELOAD": "0",
                "VOICEOUR_MODEL_CACHE": "/tmp/granite-cache",
            ]
        )

        #expect(configuration.environment["VOICEOUR_ASR_BACKEND"] == "fake")
        #expect(configuration.environment["VOICEOUR_PRELOAD"] == "1")
        #expect(configuration.environment["VOICEOUR_MODEL_CACHE"] == "/tmp/granite-cache")
    }

    @Test func resultWithProtocolVersionTwoIsRejectedRatherThanDelivered() async throws {
        let script = #"""
            printf '%s\n' '{"backend_id":"fake","backend_status":"ready","capabilities":{"final_utterance":true},"protocol_version":1,"sidecar_version":"0.1.0","type":"hello"}'
            IFS= read -r request
            request_id=${request#*\"request_id\":\"}
            request_id=${request_id%%\"*}
            printf '{"backend_id":"fake","model_id":"fake","model_revision":"dev","protocol_version":2,"request_id":"%s","timings_ms":{"inference":0,"load":0,"total":0},"transcript":{"language":"en","segments":null,"text":"must not be delivered"},"type":"result"}\n' "$request_id"
            """#
        let client = SidecarASRClient(
            launch: SidecarLaunchConfiguration(
                executableURL: URL(fileURLWithPath: "/bin/sh"),
                arguments: ["-c", script]
            )
        )

        let error = await thrownError {
            try await client.transcribe(sampleAudio(), timeoutMs: 2_000)
        }

        guard let clientError = error as? SidecarASRClientError else {
            Issue.record("Expected protocolError, got \(String(describing: error))")
            return
        }
        guard case .protocolError(let message) = clientError else {
            Issue.record("Expected protocolError, got \(clientError)")
            return
        }
        #expect(message.code == .incompatibleProtocol)
        #expect(message.requestId != nil)
    }

    @Test(arguments: [
        "invalid-json", "invalid-utf8", "missing-type", "non-string-type", "unknown-type",
        "utf16-be-bom", "utf16-be-no-bom", "utf32-le-bom",
        "invalid-result", "invalid-health", "invalid-error", "invalid-cancelled",
    ])
    func malformedFrameRejectsValidTailAndNextTranscribeRespawns(frame: String) async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let stateFile = temp.appendingPathComponent("malformed-process.pid")
        let client = SidecarASRClient(launch: stubLaunch("malformed-first-run", frame, stateFile.path))
        await client.warmUp()
        let pidText = try await waitForFile(stateFile, timeout: 2.0)
        let pid = try #require(pid_t(pidText))
        try #require(pid > 0)

        let outcome = await resultWithin(timeout: 2.0) {
            try await client.transcribe(sampleAudio(), timeoutMs: 10_000)
        }

        expectProtocolIncompatibility(outcome)
        #expect(await waitForProcessExit(pid, timeout: 1.5))
        let recovered = try await client.transcribe(sampleAudio(), timeoutMs: 5_000)
        #expect(recovered.transcript.text == "respawned")
        let health = try await client.health(timeoutMs: 5_000)
        #expect(health.ready)
        #expect(health.modelLoaded)
        #expect(health.cacheOk)
    }

    @Test(arguments: ["invalid-json", "invalid-polished", "wrong-version-polished"])
    func malformedFrameFailsAllPendingKindsAndNextCallRespawns(frame: String) async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let stateFile = temp.appendingPathComponent("malformed-process.pid")
        let client = SidecarASRClient(
            launch: stubLaunch("malformed-all-pending-first-run", frame, stateFile.path)
        )
        await client.warmUp()
        let pidText = try await waitForFile(stateFile, timeout: 2.0)
        let pid = try #require(pid_t(pidText))
        try #require(pid > 0)

        // The peer waits for all three requests, then appends valid replies after the bad frame.
        // The two-second observation budget is deliberately shorter than any request timeout.
        async let transcription = resultWithin(timeout: 2.0) {
            try await client.transcribe(sampleAudio(), timeoutMs: 10_000)
        }
        async let health = resultWithin(timeout: 2.0) {
            try await client.health(timeoutMs: 10_000)
        }
        async let polish = resultWithin(timeout: 2.0) {
            try await client.polish("Check the totals.", timeoutMs: 10_000)
        }
        let outcomes = await (transcription, health, polish)

        expectProtocolIncompatibility(outcomes.0)
        expectProtocolIncompatibility(outcomes.1)
        expectProtocolIncompatibility(outcomes.2)
        #expect(await waitForProcessExit(pid, timeout: 1.5))
        let recovered = try await client.transcribe(sampleAudio(), timeoutMs: 5_000)
        #expect(recovered.transcript.text == "respawned")
        let recoveredHealth = try await client.health(timeoutMs: 5_000)
        #expect(recoveredHealth.ready)
        #expect(recoveredHealth.modelLoaded)
        #expect(recoveredHealth.cacheOk)
        let recoveredPolish = try await client.polish("Check the totals.", timeoutMs: 5_000)
        #expect(recoveredPolish.text == "respawned")
    }

    @Test(arguments: [
        "invalid-json", "invalid-utf8-hello", "invalid-hello", "wrong-kind-hello",
        "utf16-be-bom-hello", "utf16-be-no-bom-hello", "utf32-le-bom-hello",
    ])
    func malformedStartupHelloThrowsIncompatibleHelloAndNextStartRecovers(frame: String) async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let stateFile = temp.appendingPathComponent("malformed-startup.pid")
        let client = SidecarASRClient(launch: stubLaunch("malformed-hello-first-run", frame, stateFile.path))

        let outcome = await resultWithin(timeout: 5.0) {
            try await client.transcribe(sampleAudio(), timeoutMs: 15_000)
        }
        if let outcome, case .failure(let error) = outcome {
            #expect(error as? SidecarASRClientError == .incompatibleHello)
        } else {
            Issue.record(
                "Expected a typed startup failure before the request timeout, got \(String(describing: outcome))")
        }
        let pidText = try await waitForFile(stateFile, timeout: 2.0)
        let pid = try #require(pid_t(pidText))
        try #require(pid > 0)
        #expect(await waitForProcessExit(pid, timeout: 1.5))

        let recovered = try await client.transcribe(sampleAudio(), timeoutMs: 5_000)
        #expect(recovered.transcript.text == "respawned")
        let health = try await client.health(timeoutMs: 5_000)
        #expect(health.ready)
        #expect(health.modelLoaded)
        #expect(health.cacheOk)
    }

    @Test func twoTranscribesReuseOneProcess() async throws {
        let client = SidecarASRClient(launch: stubLaunch("echo-turns"))
        // 15 s, not 2 s: this is the only budget CI proved too tight. The subject here is that
        // two turns reuse one process, not how long a turn may take. Every other budget in this
        // file is left alone -- most of them are what ends their own test, and inflating those
        // just makes a serialized suite wait out its own deadlines.
        let first = try await client.transcribe(sampleAudio(), timeoutMs: 15_000)
        let second = try await client.transcribe(sampleAudio(), timeoutMs: 15_000)

        #expect(first.transcript.text == "turn-1")
        #expect(second.transcript.text == "turn-2")
    }

    @Test func timeoutAfterHelloTerminatesSilentProcessPromptly() async throws {
        let temp = try makeTemporaryDirectory()
        let pidFile = temp.appendingPathComponent("pid.txt")
        let terminatedFile = temp.appendingPathComponent("terminated.txt")

        let client = SidecarASRClient(
            launch: stubLaunch("silent-after-hello", pidFile.path, terminatedFile.path)
        )
        await client.warmUp()
        let pidText = try await waitForFile(pidFile, timeout: 2.0)
        let pid = pid_t(pidText.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0
        let start = Date()
        let outcome = await resultWithin(timeout: 2.0) {
            try await client.transcribe(sampleAudio(), timeoutMs: 200)
        }
        let elapsed = Date().timeIntervalSince(start)

        guard let outcome else {
            Issue.record("Expected timeout to complete within 2 seconds")
            Darwin.kill(pid, SIGTERM)
            _ = await waitForProcessExit(pid, timeout: 1.5)
            return
        }
        guard case .failure(let error) = outcome, let sidecarError = error as? SidecarASRClientError else {
            Issue.record("Expected SidecarASRClientError.timeout, got \(outcome)")
            return
        }
        #expect(sidecarError == .timeout)
        #expect(elapsed < 2.0)

        #expect(try await waitForFile(terminatedFile, timeout: 1.5) == "terminated")
        #expect(await waitForProcessExit(pid, timeout: 1.5))
    }

    @Test func polishDeadlineSendsCancelThenKillsSilentPeerAfterGraceAndRespawns() async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let pidFile = temp.appendingPathComponent("pid")
        let terminatedFile = temp.appendingPathComponent("terminated")
        let cancelFile = temp.appendingPathComponent("cancel.json")
        let client = SidecarASRClient(
            launch: stubLaunch("silent-first-run", pidFile.path, terminatedFile.path, cancelFile.path)
        )
        await client.warmUp()
        let pidText = try await waitForFile(pidFile, timeout: 2.0)
        let pid = try #require(pid_t(pidText))
        try #require(pid > 0)

        let start = ContinuousClock.now
        let task = Task { try await client.polish("Check the totals.", timeoutMs: 200) }
        defer { task.cancel() }
        // The silent peer records only a cancel matching the pending polish id and never acknowledges it.
        let cancel = try await waitForFile(cancelFile, timeout: 5.0)
        #expect(!cancel.isEmpty)
        #expect(start.duration(to: .now) >= .milliseconds(200 + 1_500))
        let outcome = await resultWithin(timeout: 2.0) { try await task.value }
        guard case .failure(let error) = outcome else {
            Issue.record("Expected a bounded timeout after the unanswered cancel")
            return
        }
        #expect(error as? SidecarASRClientError == .timeout)
        #expect(start.duration(to: .now) >= .milliseconds(200 + 1_500 + 500))
        #expect(try await waitForFile(terminatedFile, timeout: 1.5) == "terminated")
        #expect(await waitForProcessExit(pid, timeout: 1.5))

        let recovered = try await client.polish("Try again.", timeoutMs: 5_000)
        #expect(recovered.text == "respawned")
    }

    @Test(arguments: [true, false])
    func stalledStdinBoundsPolishInterruptionAndAllowsRespawn(cancel: Bool) async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let pidFile = temp.appendingPathComponent("pid")
        let marker = temp.appendingPathComponent("unread")
        let client = SidecarASRClient(launch: stubLaunch("stalled-input-first-run", pidFile.path, marker.path))
        await client.warmUp()
        let pidText = try await waitForFile(pidFile, timeout: 2.0)
        let pid = try #require(pid_t(pidText))
        try #require(pid > 0)

        // Combining marks keep this within the grapheme limit but well beyond a pipe buffer.
        let word = "a" + String(repeating: "\u{301}", count: 128) + " "
        let text = String(repeating: word, count: PolishPolicy.maximumCharacters / 2)
        try #require(text.count == PolishPolicy.maximumCharacters && text.utf8.count > 512 * 1024)
        let start = ContinuousClock.now
        let task = Task { try await client.polish(text, timeoutMs: cancel ? 10_000 : 100) }
        defer { task.cancel() }
        try #require(try await waitForFile(marker, timeout: 2.0) == "unread")
        let interrupted = cancel ? ContinuousClock.now : start.advanced(by: .milliseconds(100 + 1_500))
        if cancel { task.cancel() }
        let outcome = await resultWithin(timeout: cancel ? 1.5 : 3.0) { try await task.value }
        guard case .failure(let error) = outcome else {
            Issue.record("Expected bounded interruption while stdin was full")
            return
        }
        if cancel {
            #expect(error is CancellationError)
        } else {
            #expect(error as? SidecarASRClientError == .timeout)
        }
        #expect(interrupted.duration(to: .now) >= .milliseconds(500))
        #expect(await waitForProcessExit(pid, timeout: 1.5))
        // The same frame must succeed, intact, on a new stream with a reader.
        let recovered = try await client.polish(text, timeoutMs: 5_000)
        #expect(recovered.text == "respawned")
    }

    @Test func closedStdinFailsTheWriteAndAllowsRespawn() async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let pidFile = temp.appendingPathComponent("pid")
        let client = SidecarASRClient(launch: stubLaunch("closed-input-first-run", pidFile.path))
        let outcome = await resultWithin(timeout: 2.0) { try await client.health(timeoutMs: 10_000) }
        guard case .failure(let error) = outcome, case .writeFailed = error as? SidecarASRClientError else {
            Issue.record("Expected writeFailed while the peer was still alive")
            return
        }
        let pidText = try await waitForFile(pidFile, timeout: 2.0)
        let pid = try #require(pid_t(pidText))
        try #require(pid > 0)
        #expect(await waitForProcessExit(pid, timeout: 1.5))
        #expect(try await client.health(timeoutMs: 5_000).ready)
    }

    @Test func cancellingPolishDuringHelloNeverSendsDictationAndKeepsThePeer() async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let pidFile = temp.appendingPathComponent("pid")
        let release = temp.appendingPathComponent("release")
        let client = SidecarASRClient(launch: stubLaunch("delayed-hello", pidFile.path, release.path))
        let task = Task { try await client.polish("Check the totals.", timeoutMs: 10_000) }
        defer { task.cancel() }
        let pid = try await waitForFile(pidFile, timeout: 2.0)
        try #require(!pid.isEmpty)
        task.cancel()
        try Data().write(to: release)
        await #expect(throws: CancellationError.self) { try await task.value }

        // The peer reports ready only if it received no other frame before this probe.
        #expect(try await client.health(timeoutMs: 5_000).ready)
        #expect(try String(contentsOf: pidFile, encoding: .utf8) == pid)
    }

    /// Try Again after a failed download. The model is fetched only as a process starts, so the
    /// live one has to go, greeted or not, and its exit must not take the new one with it.
    @Test(arguments: [true, false])
    func retryAcquisitionReplacesTheSidecarAndOutlivesTheOldOnesExit(hasGreeted: Bool) async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let pidFile = temp.appendingPathComponent("pid")
        let release = temp.appendingPathComponent("release")
        let client = SidecarASRClient(launch: stubLaunch("delayed-hello", pidFile.path, release.path))
        if hasGreeted { try Data().write(to: release) }
        let warmUp = Task { await client.warmUp() }
        let first = try await waitForFile(pidFile, timeout: 2.0)
        let firstPid = try #require(pid_t(first))
        if hasGreeted { await warmUp.value }

        await client.retryAcquisition()
        // A caller still waiting for the old process's greeting is let go with it.
        await warmUp.value
        try Data().write(to: release)

        #expect(try await client.health(timeoutMs: 5_000).ready)
        let second = try String(contentsOf: pidFile, encoding: .utf8)
        #expect(second != first)
        #expect(await waitForProcessExit(firstPid, timeout: 1.5))
        #expect(try await client.health(timeoutMs: 5_000).ready)
        #expect(try String(contentsOf: pidFile, encoding: .utf8) == second, "a third process was launched")
    }

    /// The request the old process still held must fail at once, not wait out its own deadline.
    @Test func retryAcquisitionFailsTheRequestInFlight() async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let requestFile = temp.appendingPathComponent("transcribe.json")
        let client = SidecarASRClient(
            launch: stubLaunch("record-cancel", requestFile.path, temp.appendingPathComponent("cancel.json").path)
        )
        let request = Task { try await client.transcribe(sampleAudio(), timeoutMs: 10_000) }
        defer { request.cancel() }
        try #require(try await waitForFile(requestFile, timeout: 2.0).isEmpty == false)

        await client.retryAcquisition()

        let outcome = await resultWithin(timeout: 2.0) { try await request.value }
        guard case .failure(let error) = outcome, case .processExited = error as? SidecarASRClientError else {
            Issue.record("Expected processExited for the interrupted request, got \(String(describing: outcome))")
            return
        }
    }

    @Test func alreadyCancelledPolishDoesNotStartThePeer() async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let pidFile = temp.appendingPathComponent("pid")
        let client = SidecarASRClient(launch: stubLaunch("delayed-hello", pidFile.path, temp.path))
        let task = Task {
            withUnsafeCurrentTask { $0?.cancel() }
            return try await client.polish("Check the totals.", timeoutMs: 10_000)
        }
        await #expect(throws: CancellationError.self) { try await task.value }
        #expect(!FileManager.default.fileExists(atPath: pidFile.path))
    }

    @Test func stderrFloodBeforeReplyStillSucceeds() async throws {
        // The flood is captured, not forwarded. 256 KiB as one line with no newline stalls a CI
        // log consumer; the stall backpressures through swiftpm's 64 KiB capture pipe and wedges
        // the whole test binary, which is how this test used to take CI down -- measured: under a
        // stalled consumer the run hung for a full 180 s and exactly 65,536 bytes escaped.
        // Counting here is also stronger than spraying at fd 2: the drain is asserted to have
        // kept up, not merely to have survived.
        let forwarded = FloodCounter()
        var launch = stubLaunch("stderr-flood")
        launch.stderrSink = { [forwarded] bytes in forwarded.add(bytes.count) }

        let client = SidecarASRClient(launch: launch)
        let result = try await client.transcribe(sampleAudio(), timeoutMs: 15_000)

        #expect(result.transcript.text == "after-stderr-flood")
        // More than one 64 KiB pipe buffer, which is the point: the drain kept draining while the
        // child wrote, so the child never blocked and the reply arrived. Not the full 256 KiB --
        // the reply ends the session and teardown stops the source mid-flood by design, so an
        // exact total would assert a race rather than the behaviour.
        #expect(forwarded.total > 64 * 1024)
    }

    /// The stderr sink is called from the byte source's private queue, so the
    /// count it accumulates needs a lock rather than a bare `var`.
    // `lock` protects the emitted-frame counter.
    private final class FloodCounter: @unchecked Sendable {
        private let lock = NSLock()
        private var count = 0

        var total: Int { lock.withLock { count } }

        func add(_ bytes: Int) { lock.withLock { count += bytes } }
    }

    @Test func transcribeRequestEncodingCarriesProtocolModelTimeoutAndSnakeCaseAudio() async throws {
        let temp = try makeTemporaryDirectory()
        let requestFile = temp.appendingPathComponent("request.json")

        let client = SidecarASRClient(
            launch: stubLaunch("echo-result", requestFile.path),
            expectedModel: ASRExpectedModel(
                modelId: GraniteModelContract.supersededPins[0].modelId,
                revision: GraniteModelContract.supersededPins[0].revision,
                file: GraniteModelContract.supersededPins[0].file
            )
        )
        let result = try await client.transcribe(sampleAudio(), timeoutMs: 1_234)
        #expect(result.transcript.text == "encoding-ok")

        let requestData = try Data(contentsOf: requestFile)
        let decoded = try ASRWire.decode(ASRTranscribeRequest.self, from: requestData)
        #expect(decoded.protocolVersion == 1)
        #expect(decoded.type == "transcribe")
        #expect(!decoded.requestId.isEmpty)
        #expect(decoded.expectedModel?.modelId == GraniteModelContract.supersededPins[0].modelId)
        #expect(decoded.expectedModel?.revision == GraniteModelContract.supersededPins[0].revision)
        #expect(decoded.expectedModel?.file == GraniteModelContract.supersededPins[0].file)
        #expect(decoded.timeoutMs == 1_234)

        guard let raw = try JSONSerialization.jsonObject(with: requestData) as? [String: Any],
            let audio = raw["audio"] as? [String: Any],
            let expectedModel = raw["expected_model"] as? [String: Any]
        else {
            Issue.record("Expected transcribe request object with audio and expected_model")
            return
        }
        #expect(raw["protocol_version"] as? Int == 1)
        #expect(raw["type"] as? String == "transcribe")
        #expect((raw["request_id"] as? String)?.isEmpty == false)
        #expect(expectedModel["model_id"] as? String == GraniteModelContract.supersededPins[0].modelId)
        #expect(expectedModel["revision"] as? String == GraniteModelContract.supersededPins[0].revision)
        // `file` is what tells one artifact of the pinned revision from another, so it has to
        // reach the wire under exactly that key and carry the client's own artifact — not the
        // default, which would agree with a stale sidecar by accident.
        #expect(expectedModel["file"] as? String == GraniteModelContract.supersededPins[0].file)
        #expect(raw["timeout_ms"] as? Int == 1_234)
        #expect(audio["path"] as? String == "/tmp/sidecar-client-test.wav")
        #expect(audio["format"] as? String == "wav")
        #expect(audio["sample_rate_hz"] as? Int == 16_000)
        #expect(audio["channels"] as? Int == 1)
        #expect(audio["duration_ms"] as? Int == 42)
        #expect(audio["byte_count"] as? Int == 84)
        #expect(audio["sampleRateHz"] == nil)
        #expect(audio["durationMs"] == nil)
        #expect(audio["byteCount"] == nil)
        // Decoder bias and its snapshot id were deleted with the beam decoder; the wire must
        // not carry a field no backend can honour.
        #expect(raw["bias_phrases"] == nil)
        #expect(raw["bias_snapshot_id"] == nil)
    }

    /// Granite's pin reaches the wire under exactly three snake-case keys, with Granite's own
    /// repository, revision and GGUF file.
    @Test func transcribeRequestEncodingCarriesTheGranitePin() async throws {
        let temp = try makeTemporaryDirectory()
        let requestFile = temp.appendingPathComponent("request.json")

        let client = SidecarASRClient(
            launch: stubLaunch("echo-result", requestFile.path),
            expectedModel: GraniteModelContract.expectedModel
        )
        _ = try await client.transcribe(sampleAudio(), timeoutMs: 1_234)

        let requestData = try Data(contentsOf: requestFile)
        let decoded = try ASRWire.decode(ASRTranscribeRequest.self, from: requestData)
        #expect(decoded.expectedModel == GraniteModelContract.expectedModel)

        let raw = try #require(try JSONSerialization.jsonObject(with: requestData) as? [String: Any])
        let expectedModel = try #require(raw["expected_model"] as? [String: Any])
        #expect(expectedModel.count == 3)
        #expect(expectedModel["model_id"] as? String == "vladers/granite-speech-5.0-470m-turboctc-GGUF")
        #expect(expectedModel["revision"] as? String == "bd7db273aa69a26fc81e370c84597fa738fe2ad0")
        #expect(expectedModel["file"] as? String == "granite-speech-5.0-470m-turboctc-Q8_0.gguf")
    }

    /// A client with no pinned model leaves `expected_model` off the wire
    /// instead of borrowing another backend's: a claim about weights the fake
    /// sidecar never loads would be a manifest mismatch the day it checked.
    @Test func transcribeOmitsExpectedModelWhenTheClientPinsNone() async throws {
        let temp = try makeTemporaryDirectory()
        let requestFile = temp.appendingPathComponent("request.json")

        let client = SidecarASRClient(launch: stubLaunch("echo-result", requestFile.path))
        _ = try await client.transcribe(sampleAudio(), timeoutMs: 5_000)

        let requestData = try Data(contentsOf: requestFile)
        let decoded = try ASRWire.decode(ASRTranscribeRequest.self, from: requestData)
        #expect(decoded.expectedModel == nil)

        guard let raw = try JSONSerialization.jsonObject(with: requestData) as? [String: Any] else {
            Issue.record("Expected a transcribe request object")
            return
        }
        #expect(raw["expected_model"] == nil)
    }

    /// `spot_terms` reaches the wire in order under its snake-case key when there are terms, and
    /// stays off it when there are none, so a request without spotting is the plain v1 request.
    @Test func transcribeEncodesSpotTermsOnlyWhenThereAreSome() async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let terms = [
            ASRSpotTerm(variants: ["kubectl", "Kubectl", "kubectl"]),
            ASRSpotTerm(variants: TermSpotting.variants(for: "SwiftUI")),
        ]

        let spottingFile = temp.appendingPathComponent("spotting.json")
        _ = try await SidecarASRClient(launch: stubLaunch("echo-result", spottingFile.path))
            .transcribe(sampleAudio(), timeoutMs: 5_000, spotTerms: terms)
        let spotting = try Data(contentsOf: spottingFile)
        #expect(try ASRWire.decode(ASRTranscribeRequest.self, from: spotting).spotTerms == terms)
        let raw = try #require(try JSONSerialization.jsonObject(with: spotting) as? [String: Any])
        let encoded = try #require(raw["spot_terms"] as? [[String: Any]])
        #expect(encoded.map { $0["variants"] as? [String] } == terms.map(\.variants))
        #expect(raw["spotTerms"] == nil)

        for call in ["empty", "plain"] {
            let file = temp.appendingPathComponent("\(call).json")
            let client = SidecarASRClient(launch: stubLaunch("echo-result", file.path))
            if call == "empty" {
                _ = try await client.transcribe(sampleAudio(), timeoutMs: 5_000, spotTerms: [])
            } else {
                _ = try await client.transcribe(sampleAudio(), timeoutMs: 5_000)
            }
            let data = try Data(contentsOf: file)
            #expect(try ASRWire.decode(ASRTranscribeRequest.self, from: data).spotTerms == nil)
            let object = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
            #expect(object["spot_terms"] == nil)
        }
    }

    @Test func polishSendsOnlyTheV1TextRequestAndReturnsTheCandidateAndInferenceTime() async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let requestFile = temp.appendingPathComponent("polish.json")
        let client: any TranscriptPolishing = SidecarASRClient(
            launch: stubLaunch("fixed-polished", requestFile.path), expectedModel: GraniteModelContract.expectedModel
        )
        let input = "Um, can you check the \"totals\"?\nCafé"
        let result = try await client.polish(input, timeoutMs: 2_345)
        #expect(
            result
                == PolishedTranscript(
                    text: "Can you check the totals?", model: "stub.gguf", promptVersion: "stub-v1", inferenceMs: 73
                )
        )

        let data = try Data(contentsOf: requestFile)
        let raw = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        #expect(Set(raw.keys) == ["type", "protocol_version", "request_id", "text", "timeout_ms"])
        #expect(raw["type"] as? String == "polish")
        #expect(raw["protocol_version"] as? Int == 1)
        #expect((raw["request_id"] as? String)?.isEmpty == false)
        #expect(raw["text"] as? String == input)
        #expect(raw["timeout_ms"] as? Int == 2_345)
    }

    @Test func transcribeReusesTheProcessAfterPolish() async throws {
        let client = SidecarASRClient(launch: stubLaunch("echo-turns"))
        let first = try await client.polish("Check the totals.", timeoutMs: 5_000)
        let second = try await client.transcribe(sampleAudio(), timeoutMs: 5_000)
        #expect(first.text == "turn-1")
        #expect(second.transcript.text == "turn-2")
    }

    @Test func polishedForStaleIdIsIgnored() async throws {
        let client = SidecarASRClient(launch: stubLaunch("mismatched-request-id"))
        let result = try await client.polish("Check the totals.", timeoutMs: 5_000)
        #expect(result.text == "correct")
    }

    @Test func transcribeAndPolishRejectEachOthersSuccessTerminals() async throws {
        let polished = SidecarASRClient(launch: stubLaunch("fixed-polished"))
        await #expect(throws: SidecarASRClientError.unexpectedMessage("polished")) {
            try await polished.transcribe(sampleAudio(), timeoutMs: 5_000)
        }
        let result = SidecarASRClient(launch: stubLaunch("fixed-result"))
        await #expect(throws: SidecarASRClientError.unexpectedMessage("result")) {
            try await result.polish("Check the totals.", timeoutMs: 5_000)
        }
    }

    @Test func polishEngineTimeoutPreservesWireErrorInsteadOfThrowingLocalTimeout() async throws {
        let client = SidecarASRClient(launch: stubLaunch("error-reply"))
        let error = await thrownError { try await client.polish("Check the totals.", timeoutMs: 5_000) }
        guard let clientError = error as? SidecarASRClientError, case .protocolError(let message) = clientError else {
            Issue.record("Expected the sidecar's timeout terminal, got \(String(describing: error))")
            return
        }
        #expect(message.requestId?.isEmpty == false)
        #expect(message.code == .timeout)
        #expect(message.detail == "polish deadline expired")
    }

    @Test func polishCancelledTerminalThrowsCancellationError() async throws {
        let client = SidecarASRClient(launch: stubLaunch("cancelled-reply"))
        await #expect(throws: CancellationError.self) {
            try await client.polish("Check the totals.", timeoutMs: 5_000)
        }
    }

    @Test func cancellingPolishSendsCancelWithTheSameId() async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let requestFile = temp.appendingPathComponent("polish.json")
        let cancelFile = temp.appendingPathComponent("cancel.json")
        let client = SidecarASRClient(launch: stubLaunch("record-cancel", requestFile.path, cancelFile.path))
        let task = Task { try await client.polish("Check the totals.", timeoutMs: 10_000) }
        let line = try await waitForFile(requestFile, timeout: 2.0)
        task.cancel()
        await #expect(throws: CancellationError.self) { try await task.value }

        let request = try ASRWire.decode(ASRPolishRequest.self, from: Data(line.utf8))
        let cancelLine = try await waitForFile(cancelFile, timeout: 1.0)
        let cancel = try ASRWire.decode(ASRCancelRequest.self, from: Data(cancelLine.utf8))
        #expect(cancel == ASRCancelRequest(requestId: request.requestId))
    }

    @Test func sidecarErrorMessageMapsToProtocolError() async throws {
        let client = SidecarASRClient(launch: stubLaunch("error-reply"))
        let error = await thrownError {
            try await client.transcribe(sampleAudio(), timeoutMs: 2_000)
        }

        guard let sidecarError = error as? SidecarASRClientError else {
            Issue.record("Expected protocolError, got \(String(describing: error))")
            return
        }
        guard case .protocolError(let message) = sidecarError else {
            Issue.record("Expected protocolError, got \(sidecarError)")
            return
        }
        #expect(message.code == ASRErrorCode.manifestMismatch)
        #expect(message.category == "model")
        #expect(message.retryable == false)
        #expect(message.userMessageKey == "asr.manifest_mismatch")
        #expect(message.detail == "wrong revision")
    }

    @Test func mismatchedRequestIdResultIsIgnoredUntilCorrectResultArrives() async throws {
        let client = SidecarASRClient(launch: stubLaunch("mismatched-request-id"))
        let result = try await client.transcribe(sampleAudio(), timeoutMs: 2_000)

        #expect(result.transcript.text == "correct")
    }

    @Test func cancelledTerminalMessageThrowsCancellationError() async throws {
        let client = SidecarASRClient(launch: stubLaunch("cancelled-reply"))
        let error = await thrownError {
            try await client.transcribe(sampleAudio(), timeoutMs: 2_000)
        }

        #expect(error is CancellationError)
    }

    @Test func callerCancellationSendsMatchingCancelRequest() async throws {
        let temp = try makeTemporaryDirectory()
        defer { try? FileManager.default.removeItem(at: temp) }
        let transcribeFile = temp.appendingPathComponent("transcribe.json")
        let cancelFile = temp.appendingPathComponent("cancel.json")

        let client = SidecarASRClient(
            launch: stubLaunch("record-cancel", transcribeFile.path, cancelFile.path)
        )
        let transcription = Task {
            try await client.transcribe(sampleAudio(), timeoutMs: 10_000)
        }

        let transcribeLine = try await waitForFile(transcribeFile, timeout: 2.0)
        try #require(!transcribeLine.isEmpty, "Expected the sidecar to persist the transcribe frame")
        transcription.cancel()

        let outcome = await resultWithin(timeout: 2.0) {
            try await transcription.value
        }
        guard let outcome else {
            Issue.record("Expected caller cancellation to complete within 2 seconds")
            return
        }
        guard case .failure(let error) = outcome else {
            Issue.record("Expected caller cancellation to throw, got \(outcome)")
            return
        }
        #expect(error is CancellationError)

        let cancelLine = try await waitForFile(cancelFile, timeout: 1.0)
        try #require(!cancelLine.isEmpty, "Expected the sidecar to persist the cancel frame")
        let transcribe = try ASRWire.decode(ASRTranscribeRequest.self, from: Data(transcribeLine.utf8))
        let cancel = try ASRWire.decode(ASRCancelRequest.self, from: Data(cancelLine.utf8))

        #expect(transcribe.protocolVersion == 1)
        #expect(transcribe.type == "transcribe")
        #expect(cancel.protocolVersion == 1)
        #expect(cancel.type == "cancel")
        #expect(!transcribe.requestId.isEmpty)
        #expect(cancel.requestId == transcribe.requestId)
    }

    @Test func noHelloThrowsNoHello() async throws {
        let client = SidecarASRClient(launch: stubLaunch("no-hello"))

        let error = await thrownError {
            try await client.transcribe(sampleAudio(), timeoutMs: 2_000)
        }

        guard let sidecarError = error as? SidecarASRClientError else {
            Issue.record("Expected SidecarASRClientError.noHello, got \(String(describing: error))")
            return
        }
        #expect(sidecarError == .noHello)
    }

    @Test func incompatibleHelloVersionThrowsIncompatibleHello() async throws {
        let client = SidecarASRClient(launch: stubLaunch("wrong-version-hello"))

        let error = await thrownError {
            try await client.transcribe(sampleAudio(), timeoutMs: 2_000)
        }

        guard let sidecarError = error as? SidecarASRClientError else {
            Issue.record("Expected SidecarASRClientError.incompatibleHello, got \(String(describing: error))")
            return
        }
        #expect(sidecarError == .incompatibleHello)
    }

    @Test func processExitMidRequestErrorsAndNextTranscribeRespawns() async throws {
        let temp = try makeTemporaryDirectory()
        let stateFile = temp.appendingPathComponent("already-exited.txt")

        let client = SidecarASRClient(launch: stubLaunch("exit-first-run", stateFile.path))
        let firstError = await thrownError {
            try await client.transcribe(sampleAudio(), timeoutMs: 2_000)
        }
        guard let firstSidecarError = firstError as? SidecarASRClientError else {
            Issue.record("Expected processExited SidecarASRClientError, got \(String(describing: firstError))")
            return
        }
        guard case .processExited = firstSidecarError else {
            Issue.record("Expected processExited SidecarASRClientError, got \(firstSidecarError)")
            return
        }

        let second = try await client.transcribe(sampleAudio(), timeoutMs: 2_000)
        #expect(second.transcript.text == "respawned")
    }

    @Test func sidecarFramingAgainstStubProcess() async throws {
        let client = SidecarASRClient(launch: stubLaunch("fixed-result", "stub text"))
        let result = try await client.transcribe(sampleAudio(), timeoutMs: 2_000)

        #expect(result.transcript.text == "stub text")
    }

    @Test func validUTF8ReplacementCharacterInTranscriptIsPreserved() async throws {
        let transcript = "before\u{FFFD}after"
        let client = SidecarASRClient(launch: stubLaunch("fixed-result", transcript))

        let result = try await client.transcribe(sampleAudio(), timeoutMs: 5_000)

        #expect(result.transcript.text == transcript)
    }

    @Test func sidecarHealthAgainstStubProcess() async throws {
        let client = SidecarASRClient(launch: stubLaunch("health"))

        let health = try await client.health(timeoutMs: 2_000)

        #expect(health.backendId == "fake")
        #expect(health.backendStatus == .ready)
        #expect(health.ready)
        #expect(health.modelLoaded)
        #expect(health.cacheOk)
    }

    // MARK: Request multiplexing
    //
    // The client keys pending requests by `request_id` so several can be in
    // flight on one stdio pair. Until now only sequential reuse was proven, so
    // the multiplexing itself -- the part a shared NDJSON runtime would have to
    // preserve -- was untested.

    /// Answers the SECOND request first. A client that assumed FIFO would hand
    /// each caller the other's transcript.
    @Test func twoOutstandingRequestsAnsweredOutOfOrderEachGetTheirOwnResult() async throws {
        let client = SidecarASRClient(launch: stubLaunch("out-of-order"))
        async let first = client.transcribe(sampleAudio(), timeoutMs: 5_000)
        async let second = client.transcribe(sampleAudio(), timeoutMs: 5_000)
        let results = try await [first, second]

        // Each caller's transcript carries the id the sidecar echoed back, so a
        // crossed pairing shows up as the wrong prefix.
        #expect(results.filter { $0.transcript.text.hasPrefix("first-") }.count == 1)
        #expect(results.filter { $0.transcript.text.hasPrefix("second-") }.count == 1)
        #expect(Set(results.map(\.requestId)).count == 2)
        for result in results {
            #expect(result.transcript.text.hasSuffix(result.requestId))
        }
    }

    /// Cancelling one in-flight request must not disturb the other: the sidecar
    /// answers the cancelled one with `cancelled` and still returns a result for
    /// the survivor on the same stdio pair.
    @Test func cancellingOneRequestLetsTheOtherComplete() async throws {
        let client = SidecarASRClient(launch: stubLaunch("cancel-one"))
        let cancelled = Task { try await client.transcribe(sampleAudio(), timeoutMs: 5_000) }
        let survivor = Task { try await client.transcribe(sampleAudio(), timeoutMs: 5_000) }

        // Both requests have to be on the wire before either can be cancelled,
        // and only the sidecar knows that; give the writes a bounded moment.
        try? await Task.sleep(for: .milliseconds(300))
        cancelled.cancel()

        var cancelledFailed = false
        do {
            _ = try await cancelled.value
        } catch {
            cancelledFailed = true
        }

        #expect(cancelledFailed, "the cancelled request must not return a transcript")
        #expect(try await survivor.value.transcript.text == "survivor")
    }

    /// A sidecar that exits with several requests outstanding must fail every one
    /// of them rather than leaving a caller suspended forever.
    @Test func processExitFailsEveryPendingRequest() async throws {
        let client = SidecarASRClient(launch: stubLaunch("exit-mid-request", "2"))
        let first = Task { try await client.transcribe(sampleAudio(), timeoutMs: 5_000) }
        let second = Task { try await client.transcribe(sampleAudio(), timeoutMs: 5_000) }

        var failures = 0
        for task in [first, second] {
            do {
                _ = try await task.value
            } catch {
                failures += 1
            }
        }

        #expect(failures == 2, "a dead sidecar must fail every outstanding request")
    }
}

private func makeTemporaryDirectory() throws -> URL {
    let directory = FileManager.default.temporaryDirectory
        .appendingPathComponent("SidecarClientTests")
        .appendingPathComponent(UUID().uuidString)
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    return directory
}

/// Launches `ASRSidecarStub` from the test bundle's own products directory, which is where
/// SwiftPM puts every executable product built alongside these tests.
private func stubLaunch(_ scenario: String, _ arguments: String...) -> SidecarLaunchConfiguration {
    SidecarLaunchConfiguration(
        executableURL: testProductsDirectory().appendingPathComponent("ASRSidecarStub"),
        arguments: [scenario] + arguments
    )
}

private func testProductsDirectory() -> URL {
    Bundle(for: TestBundleAnchor.self).bundleURL.deletingLastPathComponent()
}

/// Only exists to give `Bundle(for:)` a class in this test target.
private final class TestBundleAnchor {}

private func sampleAudio() -> RecordedAudio {
    RecordedAudio(
        url: URL(fileURLWithPath: "/tmp/sidecar-client-test.wav"),
        meta: ASRAudioMeta(
            path: "/tmp/sidecar-client-test.wav",
            format: "wav",
            sampleRateHz: 16_000,
            channels: 1,
            durationMs: 42,
            byteCount: 84
        )
    )
}

private func expectProtocolIncompatibility<T>(_ outcome: Result<T, Error>?) {
    guard let outcome, case .failure(let error) = outcome,
        let clientError = error as? SidecarASRClientError,
        case .protocolError(let message) = clientError
    else {
        Issue.record("Expected protocol incompatibility before the request timeout, got \(String(describing: outcome))")
        return
    }
    #expect(message.code == .incompatibleProtocol)
}

private func thrownError<T>(from operation: () async throws -> T) async -> Error? {
    do {
        _ = try await operation()
        Issue.record("Expected operation to throw")
        return nil
    } catch {
        return error
    }
}

// `lock` protects the first completed result.
private final class LockedResult<Value: Sendable>: @unchecked Sendable {
    private let lock = NSLock()
    private var stored: Result<Value, Error>?

    func set(_ result: Result<Value, Error>) {
        lock.lock()
        defer { lock.unlock() }
        guard stored == nil else { return }
        stored = result
    }

    func get() -> Result<Value, Error>? {
        lock.lock()
        defer { lock.unlock() }
        return stored
    }
}

private func resultWithin<T: Sendable>(timeout: TimeInterval, operation: @escaping @Sendable () async throws -> T) async
    -> Result<
        T, Error
    >?
{
    let result = LockedResult<T>()
    let task = Task {
        do {
            result.set(.success(try await operation()))
        } catch {
            result.set(.failure(error))
        }
    }

    let deadline = Date().addingTimeInterval(timeout)
    while Date() < deadline {
        if let completed = result.get() {
            return completed
        }
        try? await Task.sleep(nanoseconds: 50_000_000)
    }

    task.cancel()
    return result.get()
}

private func waitForFile(_ file: URL, timeout: TimeInterval) async throws -> String {
    let deadline = Date().addingTimeInterval(timeout)
    while Date() < deadline {
        if FileManager.default.fileExists(atPath: file.path) {
            return try String(contentsOf: file, encoding: .utf8)
        }
        try? await Task.sleep(nanoseconds: 50_000_000)
    }
    return FileManager.default.fileExists(atPath: file.path)
        ? try String(contentsOf: file, encoding: .utf8)
        : ""
}
