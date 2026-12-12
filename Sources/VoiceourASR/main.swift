import ASRSidecarCore
import CGgml
import CGranite
import CQwen3
import Foundation
import Synchronization
import VoiceCore

/// Entry point of the `voiceour-asr` helper: a persistent NDJSON sidecar over stdio.
///
/// stdout is protocol-only. Everything diagnostic — ggml's own logging included — goes to
/// stderr, which is why the log callback is installed before anything else can print.
private let standardError = FileHandle.standardError

private func logLine(_ message: String) {
    try? standardError.write(contentsOf: Data((message + "\n").utf8))
}

/// Threshold for the native runtimes' own logging (ggml, Granite, Qwen3), from `VOICEOUR_ASR_LOG`.
///
/// The vendored runtime is chatty at INFO: one line per Metal pipeline it compiles, which is
/// hundreds on a cold start. Levels are ggml's own (`ggml_log_level`): DEBUG 1, INFO 2, WARN 3,
/// ERROR 4, CONT 5. `none` parks the threshold above every real level.
private struct LogState {
    var threshold: Int32 = 2
    /// Continuations inherit the preceding non-continuation line's verdict.
    var lastPassed = true
}
private let logState = Mutex(LogState())

private func installNativeLogging(_ environment: [String: String]) {
    logState.withLock { state in
        switch (environment["VOICEOUR_ASR_LOG"] ?? "info").lowercased() {
        case "debug": state.threshold = 1
        case "warn": state.threshold = 3
        case "error": state.threshold = 4
        case "none": state.threshold = 99
        default: state.threshold = 2
        }
    }
    // ggml's logger is process-wide; the callback takes no captures.
    ggml_log_set(
        { level, text, _ in
            guard let text else { return }
            logState.withLock { state in
                let raw = level.rawValue
                let pass = raw == GGML_LOG_LEVEL_CONT.rawValue ? state.lastPassed : raw >= state.threshold
                if raw != GGML_LOG_LEVEL_CONT.rawValue { state.lastPassed = pass }
                guard pass else { return }
                FileHandle.standardError.write(Data(String(cString: text).utf8))
            }
        },
        nil
    )
    granite_log_set({ level, text, _ in logNativeLine(level.rawValue, text) }, nil)
    qwen3_log_set({ level, text, _ in logNativeLine(level.rawValue, text) }, nil)
}

/// Both model sinks use DEBUG 1 … ERROR 4, with no continuations. Leave `lastPassed` to ggml:
/// a model line landing between a ggml line and its CONT fragment must not decide that fragment.
private func logNativeLine(_ level: UInt32, _ text: UnsafePointer<CChar>?) {
    guard let text else { return }
    logState.withLock { state in
        guard level >= state.threshold else { return }
        var line = String(cString: text)
        if !line.hasSuffix("\n") { line += "\n" }
        FileHandle.standardError.write(Data(line.utf8))
    }
}

private func makeBackend(_ environment: [String: String]) throws -> SidecarBackend? {
    switch environment["VOICEOUR_ASR_BACKEND"] ?? "fake" {
    case "fake":
        return FakeASRBackend(environment: environment)
    case "granite":
        return GraniteSidecarBackend(
            cache: .granite(environment: environment),
            log: logLine,
            idleUnloadMs: idleUnloadMs(environment),
            polishModelPath: environment["VOICEOUR_POLISH_MODEL"],
            polishPromptPath: environment["VOICEOUR_POLISH_PROMPT"]
        )
    default:
        return nil
    }
}

/// `VOICEOUR_IDLE_UNLOAD_MS`: unset or unparsable keeps the 30-minute default; a value <= 0
/// disables the unload entirely.
private func idleUnloadMs(_ environment: [String: String]) -> Int {
    environment["VOICEOUR_IDLE_UNLOAD_MS"].flatMap(Int.init) ?? 1_800_000
}

/// `--prove <wav>`: acquire, load, transcribe, report. The one command that proves a fresh
/// machine can go from no model to a real local transcript, and the replacement for the
/// retired `scripts/phase0_asr_proof.py`.
///
/// It drives the same backend type the protocol loop uses, `GraniteSidecarBackend`, so a green
/// `--prove` is evidence about the real path rather than about a parallel one.
private func prove(wavPath: String, environment: [String: String]) -> Int32 {
    // No idle unload: --prove is one load and one decode, and a timer would only add a way
    // for the measurement to change under it.
    let backend: SidecarBackend = GraniteSidecarBackend(
        cache: .granite(environment: environment),
        log: logLine,
        idleUnloadMs: 0
    )
    defer { backend.shutdown() }

    let loadStart = DispatchTime.now().uptimeNanoseconds
    do {
        try backend.warmUp()
    } catch {
        logLine("prove: model acquisition failed: \(error)")
        return 1
    }
    let coldLoadMs = (DispatchTime.now().uptimeNanoseconds - loadStart) / 1_000_000

    let url = URL(fileURLWithPath: wavPath)
    let attributes = try? FileManager.default.attributesOfItem(atPath: url.path)
    let byteCount = (attributes?[.size] as? NSNumber)?.intValue ?? 0
    let request = ASRTranscribeRequest(
        requestId: "prove",
        audio: ASRAudioMeta(
            path: url.path,
            format: "wav",
            sampleRateHz: WAVFile.requiredSampleRate,
            channels: WAVFile.requiredChannels,
            durationMs: 0,
            byteCount: byteCount
        ),
        expectedModel: nil,
        timeoutMs: 600_000
    )

    guard case .result(let transcript, _, _, _, let timings) = backend.transcribe(request, isCancelled: { false })
    else {
        logLine("prove: transcription did not produce a result")
        return 1
    }

    let text = transcript.text.trimmingCharacters(in: .whitespacesAndNewlines)
    print("transcript=\(text)")
    print("cold_load_ms=\(coldLoadMs) warm_inference_ms=\(timings.inference)")

    let lowercased = text.lowercased()
    guard !text.isEmpty, lowercased.contains("hello"), lowercased.contains("world") else {
        logLine("prove: transcript did not contain the expected words")
        return 1
    }
    return 0
}

// Granite runs one graph per utterance. Let Metal manage residency for its bound buffers:
// ggml's optional explicit residency sets start a 5 ms heartbeat that never stops waking
// the helper, even after the last buffer is freed. Set this before ggml discovers devices.
setenv("GGML_METAL_NO_RESIDENCY", "1", 1)

let environment = ProcessInfo.processInfo.environment

installNativeLogging(environment)

let arguments = Array(CommandLine.arguments.dropFirst())

if arguments.first == "--prove" {
    guard arguments.count == 2 else {
        logLine("usage: voiceour-asr --prove <wav>")
        exit(2)
    }
    exit(prove(wavPath: arguments[1], environment: environment))
}

let backend: SidecarBackend?
do {
    backend = try makeBackend(environment)
} catch {
    logLine("voiceour-asr startup failed: \(error)")
    exit(1)
}

let server = SidecarServer(
    backend: backend,
    output: SidecarOutput(handle: FileHandle.standardOutput),
    log: { logLine($0) },
    preloadEnabled: environment["VOICEOUR_PRELOAD"] == "1"
)
exit(server.run(input: FileHandle.standardInput))
