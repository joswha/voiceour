import Foundation
import Testing
import VoiceCore

@testable import ASRSidecarCore

@Suite("SidecarLifecycleTests", .timeLimit(.minutes(1)))
struct SidecarLifecycleTests {
    @Test(arguments: [false, true])
    func polishSharesIdsCancellationAndEOFDrain(cancel: Bool) throws {
        let backend = ScriptedPreloadBackend()
        let input = Pipe()
        let output = Pipe()
        let server = SidecarServer(
            backend: backend, output: SidecarOutput(handle: output.fileHandleForWriting),
            log: { _ in }, preloadEnabled: false)
        let completed = DispatchSemaphore(value: 0)
        Thread.detachNewThread {
            let status = server.run(input: input.fileHandleForReading)
            #expect(status == 0)
            completed.signal()
        }
        let request = ASRPolishRequest(requestId: "same", text: "Um, clean.", timeoutMs: 5000)
        try input.fileHandleForWriting.write(contentsOf: ASRWire.encodeLine(request))
        try #require(backend.polishStarted.wait(timeout: .now() + 2) == .success)
        let duplicate = ASRTranscribeRequest(
            requestId: "same",
            audio: ASRAudioMeta(
                path: "unused", format: "wav", sampleRateHz: 16000, channels: 1, durationMs: 0, byteCount: 0),
            expectedModel: nil, timeoutMs: 5000)
        try input.fileHandleForWriting.write(contentsOf: ASRWire.encodeLine(duplicate))
        if cancel {
            try input.fileHandleForWriting.write(contentsOf: ASRWire.encodeLine(ASRCancelRequest(requestId: "same")))
        }
        try input.fileHandleForWriting.close()
        #expect(waitUntil(timeout: 1) { server.isShuttingDown })
        #expect(completed.wait(timeout: .now()) == .timedOut)
        #expect(!backend.snapshot.shutdownCalled)
        backend.finishPolish.signal()
        try #require(completed.wait(timeout: .now() + 2) == .success)
        #expect(backend.snapshot.shutdownCalled)
        try output.fileHandleForWriting.close()
        let data = try #require(try output.fileHandleForReading.readToEnd())
        let frames = data.split(separator: 0x0A)
        try #require(frames.count == 3)  // hello, duplicate rejection, one terminal for the original
        let error = try ASRWire.decode(ASRErrorMessage.self, from: frames[1])
        #expect(error.code == .invalidRequest && error.requestId == "same")
        if cancel {
            let cancelled = try ASRWire.decode(ASRCancelledMessage.self, from: frames[2])
            #expect(cancelled.type == "cancelled" && cancelled.requestId == "same")
        } else {
            let result = try ASRWire.decode(ASRPolishResult.self, from: frames[2])
            #expect(result.type == "polished" && result.requestId == "same")
            #expect(result.text == "Clean." && result.model == "test.gguf")
            #expect(result.promptVersion == "custom" && result.timingsMs.inference == 20)
        }
    }

    @Test func queuedPolishSpendsItsOriginalBudgetAndCancellationWinsOverExpiry() throws {
        let backend = ScriptedPreloadBackend()
        let input = Pipe()
        let output = Pipe()
        let server = SidecarServer(
            backend: backend, output: SidecarOutput(handle: output.fileHandleForWriting),
            log: { _ in }, preloadEnabled: false)
        let completed = DispatchSemaphore(value: 0)
        Thread.detachNewThread {
            let status = server.run(input: input.fileHandleForReading)
            #expect(status == 0)
            completed.signal()
        }
        func enqueue(_ id: String, _ budget: Int) throws {
            let request = ASRPolishRequest(requestId: id, text: "Clean.", timeoutMs: budget)
            try input.fileHandleForWriting.write(contentsOf: ASRWire.encodeLine(request))
        }
        try enqueue("blocker", 5_000)
        try #require(backend.polishStarted.wait(timeout: .now() + 2) == .success)
        try enqueue("expired", 1)
        try enqueue("cancel", 1)
        try enqueue("negative", .min)
        try enqueue("live", .max)
        try input.fileHandleForWriting.write(contentsOf: ASRWire.encodeLine(ASRCancelRequest(requestId: "cancel")))
        try input.fileHandleForWriting.close()
        // EOF proves that all requests and the cancel were read. Hold the gate past both short deadlines.
        try #require(waitUntil(timeout: 1) { server.isShuttingDown })
        Thread.sleep(forTimeInterval: 0.02)
        backend.finishPolish.signal()
        backend.finishPolish.signal()
        try #require(completed.wait(timeout: .now() + 2) == .success)
        try output.fileHandleForWriting.close()
        let data = try #require(try output.fileHandleForReading.readToEnd())
        let frames = data.split(separator: 0x0A)
        try #require(frames.count == 6)  // hello, then exactly one terminal per queued request
        #expect(try ASRWire.decode(ASRPolishResult.self, from: frames[1]).requestId == "blocker")
        for (index, id) in [(2, "expired"), (4, "negative")] {
            let error = try ASRWire.decode(ASRErrorMessage.self, from: frames[index])
            #expect(error.code == .timeout && error.requestId == id)
        }
        let cancelled = try ASRWire.decode(ASRCancelledMessage.self, from: frames[3])
        #expect(cancelled.type == "cancelled" && cancelled.requestId == "cancel")
        #expect(try ASRWire.decode(ASRPolishResult.self, from: frames[5]).requestId == "live")
        let budgets = backend.snapshot.polishBudgets
        #expect(Set(budgets.keys) == ["blocker", "live"])
        let remaining = try #require(budgets["live"])
        #expect(remaining > 0 && remaining <= Int.max - 10)
    }

    @Test func eofDuringScriptedPreloadWaitsForItAndSkipsModelWork() throws {
        let backend = ScriptedPreloadBackend()
        let input = Pipe()
        let output = Pipe()
        let server = SidecarServer(
            backend: backend,
            output: SidecarOutput(handle: output.fileHandleForWriting),
            log: { _ in },
            preloadEnabled: true
        )
        let run = LockedRunResult()
        let runCompleted = DispatchSemaphore(value: 0)

        Thread.detachNewThread {
            run.store(server.run(input: input.fileHandleForReading))
            runCompleted.signal()
        }

        #expect(backend.acquisitionStarted.wait(timeout: .now() + 1) == .success)
        try input.fileHandleForWriting.close()
        #expect(waitUntil(timeout: 1) { server.isShuttingDown })
        #expect(runCompleted.wait(timeout: .now()) == .timedOut)

        backend.allowAcquisitionToFinish.signal()

        #expect(runCompleted.wait(timeout: .now() + 1) == .success)
        #expect(run.value == 0)
        let state = backend.snapshot
        #expect(!state.modelLoadStarted)
        #expect(!state.decodeStarted)
        #expect(!state.shutdownWhilePreloading)
        #expect(state.shutdownCalled)
    }

    /// The fatal-decode exit path shares `joinPreloadForShutdown` with EOF: the
    /// shutdown flag is raised before the join so the preload thread bails out of
    /// model work, and the join reports success once that thread finishes within
    /// grace. Exit codes themselves stay covered by the gated process tests.
    @Test func joinPreloadForShutdownWaitsForTheScriptedPreload() throws {
        let backend = ScriptedPreloadBackend()
        let input = Pipe()
        let output = Pipe()
        let server = SidecarServer(
            backend: backend,
            output: SidecarOutput(handle: output.fileHandleForWriting),
            log: { _ in },
            preloadEnabled: true
        )
        let run = LockedRunResult()
        let runCompleted = DispatchSemaphore(value: 0)
        Thread.detachNewThread {
            run.store(server.run(input: input.fileHandleForReading))
            runCompleted.signal()
        }
        #expect(backend.acquisitionStarted.wait(timeout: .now() + 1) == .success)

        let join = LockedRunResult()
        let joinCompleted = DispatchSemaphore(value: 0)
        Thread.detachNewThread {
            join.store(server.joinPreloadForShutdown() ? 1 : 0)
            joinCompleted.signal()
        }

        // The flag goes up before the wait, so the preload observes it…
        #expect(waitUntil(timeout: 1) { server.isShuttingDown })
        // …and the join stays blocked until the preload thread actually finishes.
        #expect(joinCompleted.wait(timeout: .now()) == .timedOut)

        backend.allowAcquisitionToFinish.signal()

        #expect(joinCompleted.wait(timeout: .now() + 1) == .success)
        #expect(join.value == 1)
        let state = backend.snapshot
        #expect(!state.modelLoadStarted)
        #expect(!state.decodeStarted)

        // EOF joins again after the latch; run() must return promptly, not
        // block on a semaphore whose one signal was already consumed.
        try input.fileHandleForWriting.close()
        #expect(runCompleted.wait(timeout: .now() + 2) == .success)
        #expect(run.value == 0)
    }
}

// `lock` protects preload activity and recorded lifecycle state.
private final class ScriptedPreloadBackend: SidecarBackend, ShutdownAwareSidecarPreloading, @unchecked Sendable {
    struct State {
        var modelLoadStarted = false
        var decodeStarted = false
        var shutdownWhilePreloading = false
        var shutdownCalled = false
        var polishBudgets: [String: Int] = [:]
    }

    let backendId = "scripted-preload"
    let acquisitionStarted = DispatchSemaphore(value: 0)
    let allowAcquisitionToFinish = DispatchSemaphore(value: 0)

    private let lock = NSLock()
    private var state = State()
    private var preloadActive = false

    var snapshot: State { lock.withLock { state } }

    func startupStatus() -> BackendStatus { .ready }

    func health() -> ASRBackendHealth {
        ASRBackendHealth(
            backendId: backendId,
            backendStatus: .ready,
            ready: true,
            modelLoaded: false,
            cacheOk: true
        )
    }

    let polishStarted = DispatchSemaphore(value: 0)
    let finishPolish = DispatchSemaphore(value: 0)

    func polish(_ request: ASRPolishRequest, isCancelled: @escaping @Sendable () -> Bool) -> SidecarTerminal {
        lock.withLock { state.polishBudgets[request.requestId] = request.timeoutMs }
        polishStarted.signal()
        #expect(finishPolish.wait(timeout: .now() + 5) == .success)
        if isCancelled() { return .cancelled }
        return .polished(
            text: "Clean.", model: "test.gguf", promptVersion: "custom",
            timings: ASRTimings(load: 0, inference: 20, total: 20))
    }

    func transcribe(
        _ request: ASRTranscribeRequest,
        isCancelled _: @escaping @Sendable () -> Bool
    ) -> SidecarTerminal {
        .failure(code: .internalError, detail: "unused in this test", fatal: false)
    }

    func warmUp() throws {
        try warmUp(isShuttingDown: { false })
    }

    func warmUp(isShuttingDown: @escaping @Sendable () -> Bool) throws {
        lock.withLock { preloadActive = true }
        defer { lock.withLock { preloadActive = false } }
        acquisitionStarted.signal()
        allowAcquisitionToFinish.wait()

        guard !isShuttingDown() else { return }
        lock.withLock { state.modelLoadStarted = true }
        guard !isShuttingDown() else { return }
        lock.withLock { state.decodeStarted = true }
    }

    func shutdown() {
        lock.withLock {
            state.shutdownWhilePreloading = preloadActive
            state.shutdownCalled = true
        }
    }
}

// `lock` protects the server's recorded exit value.
private final class LockedRunResult: @unchecked Sendable {
    private let lock = NSLock()
    private var stored: Int32?

    var value: Int32? { lock.withLock { stored } }

    func store(_ value: Int32) {
        lock.withLock { stored = value }
    }
}

private func waitUntil(timeout: TimeInterval, condition: () -> Bool) -> Bool {
    let deadline = Date().addingTimeInterval(timeout)
    while Date() < deadline {
        if condition() { return true }
        Thread.sleep(forTimeInterval: 0.01)
    }
    return condition()
}
