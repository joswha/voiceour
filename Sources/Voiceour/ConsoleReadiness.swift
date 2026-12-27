import SwiftUI
import VoiceCore
import VoiceMac

/// One readiness readout: the word the pill carries, its rung on the severity
/// ladder, the sentence that explains it, and the one remediation the console can
/// offer for it.
///
/// A value rather than a view so the two surfaces that report readiness cannot
/// describe the same state differently. Settings renders these as setting rows on
/// its Readiness and Capture pages; Home's "Get started" checklist renders the
/// same values. Both draw the word as a `Kit.Pill` in sentence case
/// (`Kit.Pill.sentence`), toned by `Kit.Pill.Tone(_:)`. The words are decided
/// once, here.
struct ConsoleReadout {
    /// The rung a readout sits on.
    ///
    /// * `.crit` — the app cannot do its job at all. Microphone denied is the only
    ///   state in this window that qualifies: with no audio in, no amount of
    ///   retrying produces a transcript.
    /// * `.warn` — it works, degraded. A key tap macOS also reacts to, a transcript
    ///   that lands on the clipboard instead of in the field, a model that
    ///   cold-loads on first use, a grant that has not been asked for yet.
    ///
    /// Accessibility denied is deliberately *not* `.crit`. It is the default state
    /// of a freshly installed app (`AXIsProcessTrusted()` is false until the user
    /// adds the app), and both capabilities it gates degrade rather than stop: the
    /// Fn tap falls back to passive, insertion falls back to copy-only. Painting a
    /// fresh install crimson would flatten the ladder from the other end.
    enum Severity {
        case neutral
        case ok
        case warn
        case crit
    }

    var label: String
    var severity: Severity
    var detail: String
    /// The 0...1 fraction this state is measuring, when it measures one. Set only by the
    /// downloading branch: the surfaces render a `Kit.Meter` from it instead of each deciding for
    /// itself what is acquiring, which is the same reason the sentences live here.
    var progress: Double? = nil
    var remediation: ConsoleRemediation?
}

/// What the console can do about a readout that is not healthy.
struct ConsoleRemediation {
    var title: String
    var accessibilityLabel: String
    var identifier: String
    var perform: () -> Void
}

extension ConsoleRemediation {
    /// The same action under a surface-local identifier.
    ///
    /// Two surfaces may offer one remediation; two nodes may not answer to one
    /// identifier, because every harness query rejects a multiple match rather
    /// than silently retargeting. The title, the accessibility label and the
    /// action are the part that has to stay shared.
    func identified(_ identifier: String) -> ConsoleRemediation {
        var copy = self
        copy.identifier = identifier
        return copy
    }
}

/// The console's one readiness vocabulary: what the backend, the microphone, the
/// key tap and insertion are doing, in the user's words.
///
/// Extracted from the Settings tab when Home's first-run card began reporting the
/// same three states. Sharing the values rather than the sentences is the point:
/// a second spelling of "42% of 1.26 GB fetched" is a second thing to keep in
/// step, and the two surfaces would have drifted at the first edit.
@MainActor
enum ConsoleReadiness {

    // MARK: Remediation

    /// The remediation for a backend with no failure of its own to report: re-run
    /// the health probe in place, which is the check the readout is asking for. It
    /// downloads nothing; `retryModel` does.
    /// `refreshBackendHealth` clears `backendHealthError` before it probes, so the
    /// row flips to CHECKING… and back on its own.
    static func recheck(_ coordinator: DictationCoordinator) -> ConsoleRemediation {
        ConsoleRemediation(
            title: "Re-check",
            accessibilityLabel: "Re-check backend health",
            identifier: "system.backend.recheck",
            perform: { coordinator.refreshBackendHealth() }
        )
    }

    /// The remediation for a model that failed to arrive or load: start the
    /// acquisition over. It answers to `recheck`'s identifier because the two are
    /// one button in one place, whose word follows what pressing it will do.
    static func retryModel(_ coordinator: DictationCoordinator) -> ConsoleRemediation {
        ConsoleRemediation(
            title: "Try Again",
            accessibilityLabel: "Try Again with the speech model",
            identifier: "system.backend.recheck",
            perform: { coordinator.retryModelAcquisition() }
        )
    }

    /// The way to a permission only System Settings can give. `open` takes the permission guide
    /// along, so the reader is not left alone with what macOS says there.
    static func systemSettings(
        label: String,
        identifier: String,
        open: @escaping () -> Void
    ) -> ConsoleRemediation {
        ConsoleRemediation(
            title: "Open System Settings…",
            accessibilityLabel: label,
            identifier: identifier,
            perform: open
        )
    }

    // MARK: Backend identity

    /// How the running backend describes itself. A saved id from a future build
    /// resolves to no descriptor, so a readout falls back to the id rather than
    /// naming a backend that is not running.
    static func activeDescriptor(_ coordinator: DictationCoordinator) -> ASRBackendDescriptor? {
        ASRBackendRegistry.builtIn.descriptor(for: coordinator.activeBackend)
    }

    /// Spelled exactly as the Backend picker labels it, so the sentence and the
    /// option the reader chose share one vocabulary.
    static func activeBackendName(_ coordinator: DictationCoordinator) -> String {
        activeDescriptor(coordinator)?.displayName ?? coordinator.activeBackend.uppercased()
    }

    static func activeModelLabel(_ coordinator: DictationCoordinator) -> String {
        activeDescriptor(coordinator)?.modelLabel ?? coordinator.activeBackend
    }

    /// A byte count as `0.51 GB`, decimal and locale-independent, so every surface that
    /// sizes a download (this readout, Settings ▸ Model) spells it one way and no
    /// committed golden encodes the developer's region.
    static func gigabytes(_ bytes: Int64) -> String {
        String(format: "%.2f GB", Double(bytes) / 1_000_000_000)
    }

    /// The downloading readout's sentence: the running backend's model label, sized from
    /// its own artifact, or the bare label for a backend without a pinned artifact.
    static func downloadDetail(modelLabel: String, artifact: ASRModelArtifact?) -> String {
        artifact.map { "\(modelLabel) — \(gigabytes($0.sizeBytes))." } ?? "\(modelLabel)."
    }

    // MARK: Readouts

    static func backend(_ coordinator: DictationCoordinator) -> ConsoleReadout {
        let backendName = activeBackendName(coordinator)
        if coordinator.activeBackend == "fake" {
            return ConsoleReadout(
                label: "DEV READY",
                severity: .ok,
                detail:
                    "Fake backend is ready for first launch and does not require microphone access or a model "
                    + "download."
            )
        } else if let failure = coordinator.acquisitionFailure {
            // The published acquisition failure outranks every readout below it,
            // and it is the sidecar's own verdict wherever it has one — DISK FULL,
            // DOWNLOAD FAILED, DOWNLOAD DAMAGED, MODEL FAILED — with the inferred
            // DOWNLOAD FAILED and ENGINE OFFLINE behind it. Without this branch the
            // row fell through to MODEL NEEDED or CHECK NEEDED and every dictation
            // failed with a raw code.
            //
            // A full disk and another version's model are critical though they can be tried
            // again: until the reader makes room, every attempt ends the same way.
            let code = coordinator.backendHealth?.lastAcquisitionError?.code
            let needsReader = code == .insufficientDiskSpace || code == .manifestMismatch
            return ConsoleReadout(
                label: failure.title.uppercased(),
                severity: failure.isRetryable && !needsReader ? .warn : .crit,
                detail: failure.cause,
                remediation: failure.isRetryable ? retryModel(coordinator) : recheck(coordinator)
            )
        } else if let fraction = coordinator.modelDownloadFraction {
            let detail = downloadDetail(
                modelLabel: activeModelLabel(coordinator), artifact: coordinator.activeModelArtifact)
            return ConsoleReadout(
                label: "DOWNLOADING",
                severity: .neutral,
                detail: detail,
                progress: fraction
            )
        } else if coordinator.isBackendWarming {
            // Ahead of READY on purpose: `ready` is already true while the model is
            // loading, so the honest state during a 3.5 s cold load is "warming",
            // not "ready".
            return ConsoleReadout(
                label: "WARMING",
                severity: .neutral,
                detail: "\(backendName) is loading its model and compiling Metal pipelines."
            )
        } else if coordinator.backendHealth?.cacheOk == true && coordinator.backendHealth?.ready == true {
            return ConsoleReadout(
                label: "READY",
                severity: .ok,
                detail: "\(backendName) is configured for local transcription."
            )
        } else if coordinator.backendHealth == nil, coordinator.backendHealthError == nil {
            // The probe starts from the reporting surface's own onAppear, so "no
            // verdict yet" is a loading state, not a fault: it must not paint as a
            // warning.
            return ConsoleReadout(
                label: "CHECKING…",
                severity: .neutral,
                detail: "Probing the local backend for cache and model health."
            )
        } else if coordinator.backendHealth == nil {
            return ConsoleReadout(
                label: "CHECK NEEDED",
                severity: .warn,
                detail: probeFailureDetail(coordinator),
                remediation: recheck(coordinator)
            )
        } else if coordinator.backendHealth?.cacheOk == true {
            // On disk and not ready: it failed to load for a dictation, which reports that
            // through its own failure and not through the acquisition's.
            let failure = UserFacingDictationFailure(code: .modelLoadFailed, detail: nil)
            return ConsoleReadout(
                label: failure.title,
                severity: .warn,
                detail: failure.cause,
                remediation: retryModel(coordinator)
            )
        } else {
            // A sidecar that reports no model, no progress and no failure is fetching
            // nothing and will not start to: the cache was emptied under it.
            return ConsoleReadout(
                label: "MODEL NEEDED",
                severity: .warn,
                // Not "may cold-load or download on first real transcription": since
                // `start()` gained its readiness preflight, a tap with no usable model
                // is refused before recording, so no dictation will ever trigger that
                // download. What the reader needs is why the tap does nothing.
                detail:
                    "\(backendName) has no usable copy of \(activeModelLabel(coordinator)), so a dictation tap "
                    + "is refused instead of recording. Try Again downloads it.",
                remediation: retryModel(coordinator)
            )
        }
    }

    /// The probe's own sentence when it published one. `backendHealthError` is a
    /// `String(describing:)` dump, so the readable half is lifted back out of it;
    /// the whole dump reaches a bug report through Copy Diagnostics instead of
    /// being pasted into a settings row.
    static func probeFailureDetail(_ coordinator: DictationCoordinator) -> String {
        let standing = "The local backend did not answer its health probe. Re-check before starting real dictation."
        guard let payload = coordinator.backendHealthError else { return standing }
        return "\(standing) \(DiagnosticsReport.sentence(in: payload))"
    }

    static func microphone(
        _ coordinator: DictationCoordinator,
        _ state: PermissionState
    ) -> ConsoleReadout {
        if coordinator.activeBackend == "fake" {
            return ConsoleReadout(
                label: "NOT REQUIRED",
                severity: .neutral,
                detail: "Fake mode uses synthetic audio for development and tests."
            )
        } else if state == .granted {
            return ConsoleReadout(
                label: "GRANTED",
                severity: .ok,
                detail: "Real recording can start without a microphone prompt."
            )
        } else if state == .notDetermined {
            return ConsoleReadout(
                label: "WILL PROMPT",
                severity: .warn,
                detail: "macOS may ask for microphone access when the first real recording starts."
            )
        } else {
            return ConsoleReadout(
                label: "DENIED",
                severity: .crit,
                detail: "Turn the microphone on for Voiceour in System Settings, then quit Voiceour and open it again.",
                remediation: systemSettings(
                    label: "Open System Settings for the microphone",
                    identifier: "system.microphone.settings",
                    open: coordinator.openMicrophoneSettings
                )
            )
        }
    }

    /// How to turn a grant for chosen apps only into one that works. Said wherever the missing
    /// access is, because a reader who gave that grant believes they have allowed Voiceour.
    private static var limitedGrantRemedy: String {
        let labels = SystemSettingsLabels.shown
        return "Voiceour is on the list for chosen apps only. To let it paste and keep the key from other apps, "
            + "remove it there and add it again with \u{201C}\(labels.overrideProtections)\u{201D}."
    }

    static func capture(
        _ coordinator: DictationCoordinator, _ accessibility: PermissionState, route: PasteGrantRoute
    ) -> ConsoleReadout {
        if accessibility == .granted {
            return ConsoleReadout(
                label: "ACTIVE TAP",
                severity: .ok,
                detail: "Standalone Fn/Globe taps can be consumed before macOS shows its popup."
            )
        }
        return ConsoleReadout(
            label: "PASSIVE FALLBACK",
            severity: .warn,
            detail: route == .protectionOverride(chosenAppsOnly: true)
                ? "macOS may also react to the key. \(limitedGrantRemedy)"
                : "The key still starts and finishes a dictation. Until Voiceour is allowed to control your Mac, "
                    + "macOS may react to it too, and Escape in another app does not reach Voiceour.",
            remediation: systemSettings(
                label: "Open System Settings for key capture",
                identifier: "system.capture.settings",
                open: { coordinator.askForPasting() }
            )
        )
    }

    static func insertion(
        _ coordinator: DictationCoordinator, _ synthPaste: PermissionState, route: PasteGrantRoute
    ) -> ConsoleReadout {
        if synthPaste == .granted {
            return ConsoleReadout(
                label: "PASTE READY",
                severity: .ok,
                detail: "Eligible text targets can receive Cmd-V after dictation."
            )
        }
        return ConsoleReadout(
            label: "COPY-ONLY RISK",
            severity: .warn,
            detail: route == .protectionOverride(chosenAppsOnly: true)
                ? "Your words are only copied. \(limitedGrantRemedy)"
                : "Voiceour will keep transcripts on the clipboard when synthetic paste is unavailable or unsafe.",
            remediation: systemSettings(
                label: "Open System Settings for pasting",
                identifier: "system.insertion.settings",
                open: { coordinator.askForPasting() }
            )
        )
    }
}
