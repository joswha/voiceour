import Foundation
import VoiceCore
import VoiceMac

/// The live recording leg of a dictation: microphone permission, recorder
/// start/stop, input metering with auto-stop, and the serialized system-audio
/// mute chain.
///
/// Extracted from `DictationCoordinator` as an extension rather than a separate
/// collaborator because every member here publishes to the coordinator's
/// main-actor UI state. Members that were `private` are now `internal`: Swift
/// scopes `private` to one file, so an extension in another file cannot see them.
@MainActor
extension DictationCoordinator {
    /// Input level and capture liveness are polled every 40 ms.
    static let inputMeterPollNanoseconds: UInt64 = 40_000_000

    /// How long a capture may deliver nothing but digital silence before the
    /// session is ended and reported.
    ///
    /// Liveness is the first non-zero sample, so a microphone that is warming up
    /// and one that will never arrive look identical until this expires. The
    /// bound is set by the slowest warm-up measured on real hardware — a
    /// Continuity iPhone microphone took 3782 ms to deliver its first buffer,
    /// against 99 ms for a built-in and 551–1422 ms for cold AirPods Max — and
    /// the failure it catches is permanent, not slow: a built-in microphone in
    /// clamshell streamed 552 all-zero buffers in six seconds and would have
    /// streamed them until the user gave up. Without the deadline nothing ends
    /// the session: `AutoStopDetector` cannot arm until it has heard speech.
    static let captureWarmUpDeadline: TimeInterval = 6

    func beginRecording(generation: AsyncGenerationGate.Token) {
        pendingSuggestions = []
        updateTargetLabel(for: tracker.snapshot())
        let shouldMuteSystemAudio = settings.muteSystemAudioDuringCapture
        let playsCues = settings.sessionSoundsEnabled

        Task { @MainActor in
            // A cancel/restart queued ahead of this task must win: without
            // this guard a stale task would start an orphaned capture and
            // overwrite the newer session's state with .recording.
            guard generations.isCurrent(generation), state == .checkingPermissions else { return }

            let audioMuter = audioMuter
            let sessionCues = sessionCues
            let runtime = runtime
            // Started, never awaited: the microphone opens further down in this
            // same main-actor turn and must not wait for a sound.
            if playsCues {
                Task { await sessionCues.play(.listeningStarted) }
            }
            // Arm this session's restore before the mute is enqueued: from here
            // on some path owes the user a restore, whether or not the mute has
            // resolved and published `isSystemAudioMuted` yet.
            systemAudioRestore = nil
            let cueDeferral = playsCues ? SessionCue.listeningStarted.totalNanoseconds : 0
            let muteTask = enqueueMuteOperation { [self] () -> Bool in
                // Explicit `self.` inside the nested main-actor closure: implicit
                // `self` is not available in an escaping closure's nested closure.
                guard shouldMuteSystemAudio else { return false }
                if cueDeferral > 0 {
                    // The muter ramps the output device to zero over 120 ms, which
                    // would duck the start cue mid-rise. The cue gets its own
                    // window; the microphone never waits for it. The sleep lives
                    // inside the enqueued closure so `pendingMuteResult` is still
                    // armed synchronously and the FIFO order is unchanged.
                    try? await runtime.sleep(cueDeferral)
                    let ownsMute = await MainActor.run {
                        self.generations.isCurrent(generation)
                            && (self.state == .checkingPermissions || self.state == .recording)
                    }
                    // A cancel or a stop inside the cue's window must not duck the
                    // user's audio for a session that is already over.
                    guard ownsMute else { return false }
                }
                return await audioMuter.mute()
            }
            pendingMuteResult = muteTask

            let startError: Error?
            do {
                // Starting capture in parallel accepts a few tens of milliseconds of system-audio bleed.
                try recorder.start()
                state = .recording
                startInputMetering()
                startError = nil
            } catch {
                startError = error
            }

            let muted = await muteTask.value
            let ownsStart =
                generations.isCurrent(generation)
                && (startError == nil ? state == .recording : state == .checkingPermissions)
            guard ownsStart else {
                // A stale start task must not restore audio -- or clear the
                // mute flags -- after a newer generation has taken ownership
                // of the mute; a newer .checkingPermissions/.recording session
                // owns both the muter and the published mute state.
                if !(state == .checkingPermissions || state == .recording) {
                    if muted {
                        // Through the shared restore, not straight to the muter:
                        // a cancel or a quit may already have claimed this
                        // session's restore while this stale task was still
                        // awaiting its mute, and calling the muter directly here
                        // restored a second time.
                        await restoreSystemAudioIfNeeded()
                        guard
                            generations.isCurrent(generation)
                                || !(state == .checkingPermissions || state == .recording)
                        else { return }
                    }
                    isSystemAudioMuted = false
                }
                return
            }

            isSystemAudioMuted = muted
            // The device the user is listening on may offer no mute and no
            // volume control at all -- a DisplayPort monitor is the measured
            // case. Saying so beats a settings pane that promises a mute the
            // hardware silently refused.
            isSystemAudioMuteUnavailable = shouldMuteSystemAudio && !muted

            if let startError {
                await restoreSystemAudioIfNeeded()
                guard generations.isCurrent(generation), state == .checkingPermissions else { return }
                publishRecordingError(
                    .internalError,
                    failure: UserFacingDictationFailure.captureFailed(
                        reason: startError.localizedDescription
                    )
                )
            }
        }
    }

    func startInputMetering() {
        stopInputMetering(reset: false)
        inputMeter.update(level: recorder.currentInputLevel() ?? 0)
        inputMeter.setLive(recorder.captureIsLive())
        let autoStopEnabled = settings.autoStopEnabled
        let autoStopSilenceMs = settings.autoStopSilenceMs
        let runtime = runtime
        let startedAt = runtime.now()
        inputMeteringTask = Task { [weak self] in
            var autoStopDetector =
                autoStopEnabled
                ? AutoStopDetector(silenceDwellMs: autoStopSilenceMs)
                : nil
            while !Task.isCancelled {
                try? await runtime.sleep(Self.inputMeterPollNanoseconds)
                if Task.isCancelled { break }

                let shouldContinue = await MainActor.run { [weak self] () -> Bool in
                    guard let self, self.state == .recording else { return false }
                    let level = self.recorder.currentInputLevel() ?? 0
                    self.inputMeter.update(level: level)
                    if !self.inputMeter.live {
                        if self.recorder.captureIsLive() {
                            self.inputMeter.setLive(true)
                        } else if runtime.now().timeIntervalSince(startedAt) >= Self.captureWarmUpDeadline {
                            // Through the normal stop, not a bespoke abort: the recorder
                            // already rejects a capture that heard nothing, and that path
                            // restores system audio, discards the WAV and reports the
                            // device by name.
                            self.stopAndProcess()
                            return false
                        }
                    }
                    if autoStopDetector?.observe(level: level, at: runtime.now()) == true {
                        self.stopAndProcess()
                        return false
                    }
                    return true
                }
                if !shouldContinue { break }
            }
        }
    }

    // MARK: Microphone check

    /// How long the setup's microphone check listens before it closes the microphone by
    /// itself, so a setup left on screen does not keep it open.
    static let microphoneCheckLimit: TimeInterval = 60

    /// Opens the microphone so the setup can show that it hears the reader: the recorder,
    /// device choice and liveness rule of a dictation, metered and thrown away. Nothing is
    /// transcribed, muted or kept.
    ///
    /// The recorder holds one capture, so a check that replaces another, after the reader
    /// picks a different microphone, waits for the first to let go.
    func startMicrophoneCheck() {
        guard let setup, !isPreparingForTermination, !state.isActive else { return }
        let previous = microphoneCheck?.task
        previous?.cancel()
        setup.microphoneCheck = .opening
        let identity = runtime.makeUUID()
        let task = Task { @MainActor in
            await previous?.value
            let ending = Task.isCancelled ? .off : await listenForMicrophoneCheck(setup)
            guard microphoneCheck?.identity == identity else { return }
            microphoneCheck = nil
            setup.microphoneCheck = ending
        }
        microphoneCheck = (identity: identity, task: task)
    }

    func stopMicrophoneCheck() {
        microphoneCheck?.task.cancel()
    }

    /// Runs one check to its end and returns the state it leaves behind. The temporary
    /// recording is gone on every path.
    private func listenForMicrophoneCheck(_ setup: ConsoleSetupFlow) async -> ConsoleSetupFlow.MicrophoneCheck {
        do {
            try recorder.start()
        } catch {
            return .failed(UserFacingDictationFailure.captureFailed(reason: error.localizedDescription).cause)
        }
        defer { setup.inputMeter.reset() }
        let startedAt = runtime.now()
        while !Task.isCancelled {
            let elapsed = runtime.now().timeIntervalSince(startedAt)
            if recorder.captureIsLive() {
                setup.microphoneCheck = .listening
                setup.hear(level: recorder.currentInputLevel() ?? 0)
            } else if elapsed >= Self.captureWarmUpDeadline {
                return await .failed(silentMicrophoneCause())
            }
            guard elapsed < Self.microphoneCheckLimit else { break }
            try? await runtime.sleep(Self.inputMeterPollNanoseconds)
        }
        await recorder.discardRecording()
        return .off
    }

    /// Stops a capture that heard nothing the way a dictation does, because the recorder
    /// refuses it by name: which device, or that the lid is shut.
    private func silentMicrophoneCause() async -> String {
        var reason = "the microphone delivered no audio"
        do {
            let audio = try await recorder.stop()
            try? temporaryAudioRemover(audio.url)
        } catch RecorderError.captureFailed(let named) {
            reason = named
        } catch {
            reason = error.localizedDescription
        }
        return UserFacingDictationFailure.captureFailed(reason: reason).cause
    }

    func stopInputMetering(reset: Bool = true) {
        inputMeteringTask?.cancel()
        inputMeteringTask = nil
        if reset {
            inputMeter.reset()
        }
    }

    func publishRecordingError(_ code: ASRErrorCode, failure: UserFacingDictationFailure) {
        stopInputMetering()
        state = .error(code)
        lastFailure = failure
        errorMessage = failure.cause
        refreshTarget()
    }

    /// A denied microphone is a precondition that was never met, not a session
    /// that failed: nothing was captured and nothing was lost. So it reports the
    /// reason and returns to idle, the same shape as a cancel, rather than parking
    /// the coordinator in `.error` until the next successful dictation — which
    /// would leave the menu-bar dot crimson long after the user had granted
    /// permission. `errorMessage` survives the reset, and the durable readout is
    /// System → READINESS → Microphone, which offers the System Settings deep
    /// link that actually fixes it.
    func failMicrophonePermissionDenied() {
        publishRecordingError(.backendUnavailable, failure: .microphoneDenied)
        resetToIdleWhenInactive()
    }

    /// Serializes every muter operation FIFO. Actor jobs alone are not
    /// ordered, so without this a stale session's queued restore could run
    /// AFTER a newer session's mute and silently unmute a live capture.
    @discardableResult
    func enqueueMuteOperation<T: Sendable>(_ operation: @escaping @Sendable () async -> T) -> Task<T, Never> {
        let previous = muteOperationChain
        let next = Task { () -> T in
            await previous?.value
            return await operation()
        }
        muteOperationChain = Task { _ = await next.value }
        return next
    }

    /// Restores system audio exactly once per session, and every caller waits for
    /// it — including the one that did not start it.
    ///
    /// Four paths race to restore: the stop pipeline as soon as capture ends, its
    /// catch blocks when a throw beat that point, `cancel()` on its own task, and
    /// `prepareForTermination()`. Cancelling during finalizing or transcribing
    /// reaches two of them at once, so the deduplication cannot live in any single
    /// caller.
    ///
    /// The first caller creates the restore task; later callers await that same
    /// task. Awaiting rather than returning early is the part that matters:
    /// `applicationShouldTerminate` calls `Darwin.exit` as soon as
    /// `prepareForTermination()` returns, so a terminating path that merely
    /// observed "someone else is restoring" would exit with the audio still muted.
    ///
    /// The restore also waits on `pendingMuteResult`, because a quit can land in
    /// the window where the device is already muted but `isSystemAudioMuted` has
    /// not been published yet. Durable ownership from a crashed run is not this
    /// function's job: `VoiceourApp.init` attempts that recovery exactly once per
    /// launch, and `restore()` no-ops on nil ownership.
    func restoreSystemAudioIfNeeded() async {
        await beginSystemAudioRestore().value
    }

    /// Starts the restore and returns its task WITHOUT waiting for it.
    ///
    /// `SystemAudioMuter.restore()` ramps the volume back over a 120 ms fade and
    /// awaits every step. Nothing about transcription depends on that fade having
    /// finished, and 80.1% of real recorded sessions here were muted during
    /// capture, so awaiting it on the stop path put a full 120 ms fade in front of
    /// four out of five ASR calls — longer than the ASR inference itself. The
    /// caller starts the restore, lets it ramp under the transcription, and joins
    /// it only where the completed state actually matters.
    @discardableResult
    func beginSystemAudioRestore() -> Task<Void, Never> {
        if let inFlight = systemAudioRestore {
            return inFlight
        }

        let audioMuter = audioMuter
        // Created and stored without an intervening await, so two main-actor
        // callers cannot both reach the creation path.
        let restore = Task { @MainActor in
            _ = await self.pendingMuteResult?.value
            await self.enqueueMuteOperation { await audioMuter.restore() }.value
            self.isSystemAudioMuted = false
        }
        systemAudioRestore = restore
        return restore
    }

    /// The falling cue, placed where it is audible.
    ///
    /// `SystemAudioMuter.restore()` lifts the hardware mute and only then ramps
    /// the volume back over 120 ms, so a cue fired at the stop tap is either
    /// silent or swells in from zero — which reads as a backwards sound. When a
    /// mute was held the cue waits for that ramp; when none was it plays at once.
    func playListeningEndedCue(after restore: Task<Void, Never>, wasMuted: Bool) {
        guard settings.sessionSoundsEnabled else { return }
        let sessionCues = sessionCues
        Task {
            if wasMuted {
                await restore.value
            }
            await sessionCues.play(.listeningEnded)
        }
    }

    /// The cancel cue, for a caller that has already awaited this session's
    /// restore.
    ///
    /// `cancel()` awaits `restoreSystemAudioIfNeeded()` on its own task before it
    /// resets, so by the time this runs the user's audio is back at its own volume
    /// and the cue needs no ramp to wait on — unlike the stop path, which lets the
    /// restore fade under the transcription and therefore has to chain on its task.
    func playListeningCancelledCue() {
        guard settings.sessionSoundsEnabled else { return }
        let sessionCues = sessionCues
        Task { await sessionCues.play(.listeningCancelled) }
    }
}
