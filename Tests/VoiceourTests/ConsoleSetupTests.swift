import Foundation
import Testing

@testable import VoiceCore
@testable import VoiceMac
@testable import Voiceour

/// The guided setup's reach past its own window: when the console opens on it, whose the
/// Fn/Globe tap is while it shows, and who holds the recorder while it tests the microphone.
@Suite("Guided setup", .serialized)
@MainActor
struct ConsoleSetupTests {
    // MARK: When it shows

    @Test func aFreshInstallOpensOnTheSetupUntilItIsFinished() {
        let fresh = makeCoordinator()
        #expect(fresh.setup != nil)

        fresh.finishSetup()
        #expect(fresh.setup == nil)
        #expect(fresh.settings.hasFinishedSetup)

        // Skipped without a dictation: Home's card still guides, and the setup stays away.
        let relaunched = makeCoordinator(settings: fresh.settings)
        #expect(relaunched.owesFirstRunGuidance)
        #expect(relaunched.setup == nil)
    }

    /// An install that dictated before this build has no `has_finished_setup` key. It is
    /// returning, not fresh.
    @Test func anInstallThatHasDictatedNeverOpensOnTheSetup() {
        let coordinator = makeCoordinator(settings: Settings(hasCompletedFirstRun: true))
        #expect(coordinator.setup == nil)
    }

    /// Closing the window is not an answer: a setup still owed keeps its place. One the reader
    /// asked for again is over when they close it.
    @Test func closingTheConsoleKeepsAnOwedSetupAndEndsAReopenedOne() {
        let fresh = makeCoordinator()
        fresh.setup?.advance()
        fresh.consoleDidClose()
        #expect(fresh.setup?.step == .microphone)

        let returning = makeCoordinator(settings: Settings(hasCompletedFirstRun: true))
        returning.openSetup()
        returning.consoleDidClose()
        #expect(returning.setup == nil)
    }

    // MARK: The key

    @Test func theKeyStepTakesTheTapAndEveryOtherMomentDictates() async throws {
        let hotkey = FakeHotkey()
        let coordinator = makeCoordinator(hotkey: hotkey)
        let setup = try #require(coordinator.setup)
        setup.advance()
        setup.advance()
        #expect(setup.step == .hotkey)

        setup.isKeyStepInFront = true
        hotkey.trigger()
        await waitUntil { setup.heardKey }
        #expect(coordinator.state == .idle)

        // The same step behind another app: the tap is a dictation there, as it always is.
        setup.isKeyStepInFront = false
        hotkey.trigger()
        await waitUntil { coordinator.state == .recording }
    }

    // MARK: The microphone check

    @Test func theMicrophoneCheckHearsAndThrowsItsRecordingAway() async throws {
        let recorder = OneCaptureRecorder(level: 0.7)
        let coordinator = makeCoordinator(recorder: recorder)
        let setup = try #require(coordinator.setup)

        coordinator.startMicrophoneCheck()
        await waitUntil { setup.heardVoice }
        #expect(setup.microphoneCheck == .listening)
        #expect(coordinator.state == .idle)

        coordinator.stopMicrophoneCheck()
        await waitUntil { coordinator.microphoneCheck == nil }
        #expect(setup.microphoneCheck == .off)
        #expect(!recorder.isCapturing)
        #expect(recorder.refusedStarts == 0)
    }

    /// The recorder holds one capture and refuses a second. Restarting the check for another
    /// microphone, and dictating over it, both have to wait for it to let go.
    @Test func aRestartAndADictationWaitForTheCheckToLetGo() async throws {
        let recorder = OneCaptureRecorder(level: 0.7)
        let coordinator = makeCoordinator(recorder: recorder)
        let setup = try #require(coordinator.setup)

        coordinator.startMicrophoneCheck()
        await waitUntil { setup.microphoneCheck == .listening }
        coordinator.startMicrophoneCheck()
        coordinator.startMicrophoneCheck()
        await waitUntil { setup.microphoneCheck == .listening }

        coordinator.start()
        await waitUntil { coordinator.state == .recording }
        #expect(recorder.refusedStarts == 0)
        #expect(coordinator.microphoneCheck == nil)
        #expect(coordinator.errorMessage == nil)
    }

    /// A microphone that opens and delivers nothing is named, not left "opening" for good.
    @Test func aSilentMicrophoneIsReported() async throws {
        let recorder = OneCaptureRecorder(level: 0, isLive: false)
        let clock = SteppingClock()
        let coordinator = makeCoordinator(recorder: recorder, runtime: clock.runtime)
        let setup = try #require(coordinator.setup)

        coordinator.startMicrophoneCheck()
        await waitUntil { coordinator.microphoneCheck == nil }
        guard case .failed(let cause) = setup.microphoneCheck else {
            Issue.record("the check ended as \(setup.microphoneCheck)")
            return
        }
        #expect(cause.contains("Desk Mic delivered no audio"))
        #expect(!recorder.isCapturing)
    }

    /// Quit exits as soon as this returns, so the check's recording has to be gone by then.
    @Test func quittingEndsTheCheckFirst() async throws {
        let recorder = OneCaptureRecorder(level: 0.7)
        let coordinator = makeCoordinator(recorder: recorder)
        let setup = try #require(coordinator.setup)
        coordinator.startMicrophoneCheck()
        await waitUntil { setup.microphoneCheck == .listening }

        await coordinator.prepareForTermination()
        #expect(!recorder.isCapturing)
    }

    // MARK: The practice sentence

    /// The step tells its reader which words will be missing, so cleanup has to remove exactly
    /// those.
    @Test func cleanupRemovesTheSlipsThePracticeStepPromises() {
        let outcome = DictationTextStage.apply(
            SetupPracticeStep.sentence, cleanupEnabled: true, glossary: Settings.defaultGlossary, repairEngine: nil
        )
        #expect(outcome.text == "Let\u{2019}s move the meeting to half past nine tomorrow.")
    }

    // MARK: Support

    private func makeCoordinator(
        recorder: AudioRecording = FakeRecorder(),
        hotkey: HotkeyBinding = FakeHotkey(),
        settings: VoiceCore.Settings = VoiceCore.Settings(),
        runtime: DictationRuntime? = nil
    ) -> DictationCoordinator {
        let directory = FileManager.default.temporaryDirectory
            .appendingPathComponent("voiceour-setup-tests-\(UUID().uuidString)", isDirectory: true)
        return DictationCoordinator(
            recorder: recorder,
            asr: FakeASR(behavior: .text("hello")),
            tracker: FakeTracker(),
            inserter: FakeInserter(outcome: .pasteAttempted),
            permissions: FakePermissions(),
            hotkey: hotkey,
            settings: settings,
            activeASRBackend: "fake",
            settingsStore: SettingsStore(url: directory.appendingPathComponent("settings.json")),
            recentSessionStore: RecentSessionStore(url: directory.appendingPathComponent("recent-sessions.json")),
            dictationStatsStore: DictationStatsStore(url: directory.appendingPathComponent("dictation-activity.json")),
            runtimeOverride: runtime
        )
    }
}

/// A recorder that, like the real one, holds one capture and refuses a second, and takes a
/// moment to let go of it.
// `lock` protects the capture flag and the refusal count.
private final class OneCaptureRecorder: AudioRecording, @unchecked Sendable {
    private let lock = NSLock()
    private let level: Float
    private let isLive: Bool
    private var capturing = false
    private var refused = 0

    init(level: Float, isLive: Bool = true) {
        self.level = level
        self.isLive = isLive
    }

    var isCapturing: Bool { lock.withLock { capturing } }
    var refusedStarts: Int { lock.withLock { refused } }

    func start() throws {
        try lock.withLock {
            guard !capturing else {
                refused += 1
                throw RecorderError.alreadyRecording
            }
            capturing = true
        }
    }

    func stop() async throws -> RecordedAudio {
        await discardRecording()
        throw RecorderError.captureFailed("Desk Mic delivered no audio")
    }

    func discardRecording() async {
        try? await Task.sleep(for: .milliseconds(30))
        lock.withLock { capturing = false }
    }

    func currentInputLevel() -> Float? { level }
    func captureIsLive() -> Bool { isLive }
}

/// A clock that moves a second every time it is read, so a deadline passes without waiting.
// `lock` protects the reading.
private final class SteppingClock: @unchecked Sendable {
    private let lock = NSLock()
    private var reading = Date(timeIntervalSince1970: 1_700_000_000)

    var runtime: DictationRuntime {
        DictationRuntime(
            now: { [self] in
                lock.withLock {
                    reading += 1
                    return reading
                }
            },
            makeUUID: { UUID() },
            sleep: { _ in await Task.yield() }
        )
    }
}
