import Foundation
import VoiceCore
import VoiceMac

/// The install's runtime facts as one pasteable block.
///
/// This used to be a whole console pane of machine-facing property rows behind a
/// `--debug` flag: storage paths, a model id, probe evidence, a version and a
/// self-test command, each with its own copy button. Nobody reads a path off a
/// screen — they copy it into a bug report — so the pane collapsed into the one
/// action it existed to perform, and the facts are assembled here where they can
/// be produced without a view.
///
/// Permissions come in as parameters rather than being read here: the Settings tab
/// already resolves them through the harness's `RenderOverrides.permissions`
/// seam, and a second, unseamed read would put whichever privacy grants this Mac
/// happens to have into a report the harness is supposed to be able to pin.
@MainActor
enum DiagnosticsReport {
    static let selfTestCommand = "Voiceour --self-test"

    @MainActor
    static func text(
        coordinator: DictationCoordinator,
        microphone: PermissionState,
        accessibility: PermissionState,
        pasteReach: PasteReach
    ) -> String {
        var lines: [String] = []

        lines.append("Voiceour diagnostics")
        lines.append("")
        lines.append("APPLICATION")
        lines.append("  version: \(appVersion) (build \(appBuild))")
        lines.append("  saved sessions: \(coordinator.recentSessions.count)")
        lines.append("  agent session links: \(coordinator.settings.agentSessionBindingEnabled ? "on" : "off")")
        // The switch and a count only: what memory holds, its topics and the sessions
        // it links to stay out of a report that is made to be pasted elsewhere.
        lines.append("  keep dictations in memory: \(coordinator.settings.memoryEnabled ? "on" : "off")")
        lines.append("  memory entries: \(coordinator.memoryEntries.count)")
        // The switch and where the key comes from: never the key, and never the
        // topic names the sorting model is shown.
        lines.append("  sort entries with jev: \(coordinator.settings.organizerEnabled ? "on" : "off")")
        lines.append("  typesafe key: \(typeSafeKeyOrigin(coordinator.typeSafeKeyOrigin))")
        lines.append("  self-test: \(selfTestCommand)")

        lines.append("")
        lines.append("BACKEND")
        lines.append("  backend: \(backendValue(coordinator))")
        lines.append("  model: \(modelIdentifier(coordinator))")
        lines.append("  polish: \(coordinator.polisher == nil ? "off" : "on")")
        lines.append("  status: \(backendStatusWord(coordinator))")
        lines.append("  evidence: \(backendEvidence(coordinator))")
        lines.append("  health probe: \(healthProbe(coordinator))")
        if let payload = coordinator.backendHealthError {
            // The untouched `String(describing:)` dump, which is the form a bug
            // report wants.
            lines.append("  health error: \(payload)")
        }
        if let fraction = coordinator.modelDownloadFraction {
            lines.append(downloadLine(fraction: fraction, artifact: coordinator.activeModelArtifact))
        }
        if let failure = coordinator.acquisitionFailure {
            lines.append("  acquisition failure: \(failure.title) — \(failure.cause)")
        }

        lines.append("")
        lines.append("PERMISSIONS")
        lines.append("  microphone: \(microphone.rawValue)")
        lines.append("  accessibility: \(accessibility.rawValue)")
        lines.append("  synthetic paste: \(pasteWord(pasteReach))")
        lines.append(
            "  microphone selection: "
                + (coordinator.settings.preferredMicrophoneName
                    ?? coordinator.settings.preferredMicrophoneUID
                    ?? "automatic"))

        lines.append("")
        lines.append("STORAGE")
        lines.append("  settings: \(settingsPath)")
        lines.append("  recent sessions: \(recentSessionsPath)")
        lines.append("  dictation stats: \(dictationStatsPath)")
        lines.append("  memory: \(memoryPath(coordinator))")

        return lines.joined(separator: "\n") + "\n"
    }

    // MARK: Application

    private static var appVersion: String {
        Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "development"
    }

    private static var appBuild: String {
        Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "local"
    }

    private static func pasteWord(_ reach: PasteReach) -> String {
        switch reach {
        case .everyApp: "granted"
        case .chosenApps: "chosen apps"
        case .none: "denied"
        }
    }

    /// A source name only, so a pasted report can say why sorting did nothing
    /// without carrying the credential that would make it work.
    private static func typeSafeKeyOrigin(_ origin: TypeSafeKeySource.Origin?) -> String {
        switch origin {
        case .environment: "environment"
        case .keyFile: "key file"
        case nil: "none"
        }
    }

    // MARK: Backend

    /// One line for the saved/active pair. The only diagnostic content the two
    /// ever carried is whether they differ — the symptom of a backend switch that
    /// did not take — so agreement prints one name and disagreement prints the
    /// transition.
    @MainActor
    private static func backendValue(_ coordinator: DictationCoordinator) -> String {
        let saved = coordinator.settings.asrBackend.uppercased()
        guard coordinator.settings.asrBackend != coordinator.activeBackend else { return saved }
        return "\(saved) → \(coordinator.activeBackend.uppercased()) (drift)"
    }

    /// The model the running backend loads, with the revision it is pinned to and
    /// the artifact within it. Backends without a pinned model fall back to their
    /// descriptor's own label rather than borrowing another backend's model id.
    ///
    /// Not private: the Settings tab prints the same string as a row, and two
    /// spellings of "which model is this" is exactly the drift this replaces.
    @MainActor
    static func modelIdentifier(_ coordinator: DictationCoordinator) -> String {
        guard let descriptor = ASRBackendRegistry.builtIn.descriptor(for: coordinator.activeBackend) else {
            return coordinator.activeBackend
        }
        // The artifact is named too: a repository revision can hold several files, so without
        // it a bug report cannot say which weights produced the transcript it is about.
        return coordinator.activeModelArtifact?.identifier ?? descriptor.modelLabel
    }

    /// A missing model is a recoverable gap — download it and dictation works. An
    /// unavailable backend is not: nothing transcribes until it comes back.
    @MainActor
    private static func backendStatusWord(_ coordinator: DictationCoordinator) -> String {
        switch coordinator.backendHealth?.backendStatus {
        case .ready: "ready"
        case .modelMissing: "model missing"
        case .backendUnavailable: "backend unavailable"
        case nil: "unknown"
        }
    }

    /// A probe that has not answered leaves cache and residency unknown rather
    /// than false — the difference between "the cache is missing" and "nobody has
    /// looked" is the whole content of this line on a cold start.
    @MainActor
    private static func backendEvidence(_ coordinator: DictationCoordinator) -> String {
        let health = coordinator.backendHealth
        let cache = health.map { $0.cacheOk ? "cache OK" : "cache missing" } ?? "cache unknown"
        let model = health.map { $0.modelLoaded ? "model loaded" : "model not loaded" } ?? "model unknown"
        return "\(cache) · \(model)"
    }

    @MainActor
    private static func healthProbe(_ coordinator: DictationCoordinator) -> String {
        if coordinator.backendHealthError != nil { return "error" }
        return coordinator.backendHealth == nil ? "not probed" : "all clear"
    }

    // MARK: Storage

    /// Pinned under the offscreen UI harness so a committed fixture never
    /// contains the developer's home directory.
    private static var settingsPath: String {
        RenderOverrides.settingsPath ?? SettingsStore.defaultURL.path
    }

    private static var recentSessionsPath: String {
        RenderOverrides.recentSessionsPath ?? RecentSessionStore.defaultURL.path
    }

    private static var dictationStatsPath: String {
        RenderOverrides.dictationStatsPath ?? DictationStatsStore.defaultURL.path
    }

    /// Read from the coordinator rather than a default URL: the memory folder sits
    /// beside the History file the coordinator was built with, so a report from an
    /// isolated support directory names that directory's folder.
    @MainActor
    private static func memoryPath(_ coordinator: DictationCoordinator) -> String {
        RenderOverrides.memoryPath ?? coordinator.memoryStore.root.path
    }

    /// The human sentence inside a backend health payload.
    ///
    /// `backendHealthError` is published as `String(describing:)`, so by the time
    /// it reaches a view the structure is gone. Every error the sidecar itself
    /// raises is an `ASRErrorMessage`, which carries its one written sentence in
    /// `detail`; this lifts that field back out. Anything else — a launch
    /// failure, a decode error — has no such field and is shown whole, because
    /// then the dump is the only message there is.
    static func sentence(in payload: String) -> String {
        guard let start = payload.range(of: "detail: Optional(\"")?.upperBound else {
            return payload
        }
        var sentence = ""
        var index = start
        while index < payload.endIndex {
            let character = payload[index]
            index = payload.index(after: index)
            switch character {
            case "\"":
                return sentence
            case "\\" where index < payload.endIndex:
                sentence.append(payload[index])
                index = payload.index(after: index)
            default:
                sentence.append(character)
            }
        }
        return payload
    }
}

extension DiagnosticsReport {
    /// The report's download line, sized from the running backend's own artifact.
    static func downloadLine(fraction: Double, artifact: ASRModelArtifact?) -> String {
        let percent = Int(fraction * 100)
        guard let artifact else { return "  download: \(percent)%" }
        return "  download: \(percent)% of \(artifact.sizeBytes) bytes"
    }
}
