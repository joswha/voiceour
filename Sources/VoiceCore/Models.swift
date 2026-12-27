import Foundation

public enum CasePolicy: String, Codable, Equatable, Sendable, CaseIterable {
    case exact
    case lower
    case title
}

public struct ProtectedTerm: Codable, Equatable, Identifiable, Sendable {
    public var id: String { termId }
    public var termId: String
    public var canonical: String
    public var spokenAliases: [String]
    public var casePolicy: CasePolicy
    public var protected: Bool
    public var source: TermSource
    public var labeledAliases: [AliasLabel]
    public var tombstonedAt: Date?

    enum CodingKeys: String, CodingKey {
        case termId = "term_id"
        case canonical
        case spokenAliases = "spoken_aliases"
        case casePolicy = "case_policy"
        case protected
        case source
        case labeledAliases = "labeled_aliases"
        case tombstonedAt = "tombstoned_at"
    }

    public init(
        canonical: String,
        spokenAliases: [String],
        casePolicy: CasePolicy = .exact,
        protected: Bool = true,
        termId: String? = nil,
        source: TermSource = .bundled,
        labeledAliases: [AliasLabel] = [],
        tombstonedAt: Date? = nil
    ) {
        self.canonical = canonical
        self.termId = termId ?? canonical
        self.spokenAliases = spokenAliases
        self.casePolicy = casePolicy
        self.protected = protected
        self.source = source
        self.labeledAliases = labeledAliases
        self.tombstonedAt = tombstonedAt
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let canonical = try container.decode(String.self, forKey: .canonical)
        self.canonical = canonical
        termId = try container.decodeIfPresent(String.self, forKey: .termId) ?? canonical
        spokenAliases = try container.decodeIfPresent([String].self, forKey: .spokenAliases) ?? []
        casePolicy = try container.decodeIfPresent(CasePolicy.self, forKey: .casePolicy) ?? .exact
        protected = try container.decodeIfPresent(Bool.self, forKey: .protected) ?? true
        source = try container.decodeIfPresent(TermSource.self, forKey: .source) ?? .bundled
        labeledAliases = try container.decodeIfPresent([AliasLabel].self, forKey: .labeledAliases) ?? []
        tombstonedAt = try container.decodeIfPresent(Date.self, forKey: .tombstonedAt)
    }

    public var renderedCanonical: String {
        switch casePolicy {
        case .exact:
            canonical
        case .lower:
            canonical.lowercased()
        case .title:
            canonical.split(separator: " ").map { word in
                let lower = word.lowercased()
                return lower.prefix(1).uppercased() + lower.dropFirst()
            }.joined(separator: " ")
        }
    }
}

public struct Settings: Codable, Equatable, Sendable {
    public var cleanupEnabled: Bool
    /// The backend the last launch resolved, and under `--debug` the Backend picker's saved
    /// choice. `granite` is the local recognizer and the default; `fake` runs only when chosen
    /// through `--asr-backend`, `VOICEOUR_ASR_BACKEND` or the debug pane, for development and
    /// the offscreen harness. A release launch never restores this value
    /// (`LaunchOptions.persistedBackend`).
    public var asrBackend: String
    /// Read by no backend: kept, with its `asr_model_variant` key, for VoiceCore's external
    /// consumers (see `ASRModelVariant`), so their settings files round-trip it.
    ///
    /// Stored as its raw tag and resolved through `ASRModelVariant.resolved`, so an unknown
    /// value degrades to the default instead of throwing — a decode failure here would
    /// quarantine the whole settings file over one unknown word.
    public var asrModelVariant: ASRModelVariant
    public var glossary: [ProtectedTerm]
    public var muteSystemAudioDuringCapture: Bool
    public var sessionSoundsEnabled: Bool
    public var autoStopEnabled: Bool
    public var autoStopSilenceMs: Int
    /// The capture device dictations record from, as its durable CoreAudio UID,
    /// or nil for automatic choice (the system default input, with the
    /// Bluetooth-headset redirect the capture policy documents). A UID that no
    /// longer resolves at recording time falls back to automatic rather than
    /// failing the dictation.
    public var preferredMicrophoneUID: String?
    /// The device's human name at the moment it was chosen, so Settings can
    /// still name an unplugged selection — a bare UID is hardware plumbing no
    /// surface should show.
    public var preferredMicrophoneName: String?
    /// Whether this install has ever completed a dictation.
    ///
    /// Written once, from the stop pipeline, at the point a transcript exists and
    /// delivery is about to begin. Read only by Home's first-run guidance card and
    /// by the launch that opens the console on it.
    ///
    /// An absent key decodes to `false`, exactly like every other field here. The
    /// flag records a measured event, and a key that was never written is no
    /// evidence that the event happened — inferring "already onboarded" from
    /// silence would be a fabrication. An install upgrading into this build is
    /// still not shown onboarding, because ``DictationPolicy/owesFirstRunGuidance``
    /// additionally requires both durable records to be empty, and an install that
    /// has dictated has at least one of them.
    public var hasCompletedFirstRun: Bool
    /// Whether the guided setup was finished or skipped. False on an install that still owes
    /// first-run guidance, the console opens on the setup instead of its tabs.
    public var hasFinishedSetup: Bool
    /// Whether the user answered Not Now when Voiceour asked for the access pasting needs.
    /// Nothing asks macOS for it again until they ask Voiceour to.
    public var hasDeclinedPasting: Bool
    /// How the recording island looks: material, room lighting, body kit and motion law,
    /// chosen in Settings ▸ Island. A session latches it when the session begins.
    ///
    /// ``IslandAppearance`` decodes field by field, and a value that is not an object at all
    /// decodes to stock here: nothing about the island's look may quarantine the file that
    /// holds the user's glossary.
    public var island: IslandAppearance
    /// Whether a dictation pasted into Tern is bound to the omp or Claude Code session
    /// running in Tern's focused pane. Off unless turned on.
    public var agentSessionBindingEnabled: Bool
    /// Whether each newly delivered dictation is also kept in the durable memory folder.
    /// Off unless turned on: memory outlives History's cap, so keeping it is the user's
    /// choice. Notes are kept whatever this says, and turning it off erases nothing.
    public var memoryEnabled: Bool
    /// Whether each entry that newly enters memory is labelled by the TypeSafe sorting model.
    /// Off unless turned on: labelling sends the entry's text off this Mac, so it is the
    /// user's choice, and it does nothing until a TypeSafe key is set.
    public var organizerEnabled: Bool
    /// How the console and the menu look: follow macOS, or keep Light or Dark. The
    /// recording island keeps its own looks whatever this says.
    ///
    /// Decoded as a raw tag and resolved, so an unknown or mistyped value reads as
    /// `.system` instead of quarantining the file.
    public var consoleAppearance: ConsoleAppearance
    /// The accent colour the console and the menu act in. Decoded like
    /// ``consoleAppearance``; an unknown value reads as `.green`.
    public var consoleAccent: ConsoleAccent

    enum CodingKeys: String, CodingKey {
        case cleanupEnabled = "cleanup_enabled"
        case asrBackend = "asr_backend"
        case asrModelVariant = "asr_model_variant"
        case glossary
        case muteSystemAudioDuringCapture = "mute_system_audio_during_capture"
        case sessionSoundsEnabled = "session_sounds_enabled"
        case autoStopEnabled = "auto_stop_enabled"
        case autoStopSilenceMs = "auto_stop_silence_ms"
        case preferredMicrophoneUID = "preferred_microphone_uid"
        case preferredMicrophoneName = "preferred_microphone_name"
        case hasCompletedFirstRun = "has_completed_first_run"
        case hasFinishedSetup = "has_finished_setup"
        case hasDeclinedPasting = "has_declined_pasting"
        case island
        case agentSessionBindingEnabled = "agent_session_binding_enabled"
        case memoryEnabled = "memory_enabled"
        case organizerEnabled = "organizer_enabled"
        case consoleAppearance = "console_appearance"
        case consoleAccent = "console_accent"
    }

    public init(
        cleanupEnabled: Bool = true,
        asrBackend: String = "granite",
        asrModelVariant: ASRModelVariant = .default,
        glossary: [ProtectedTerm] = Settings.defaultGlossary,
        muteSystemAudioDuringCapture: Bool = true,
        sessionSoundsEnabled: Bool = true,
        autoStopEnabled: Bool = false,
        autoStopSilenceMs: Int = 2500,
        preferredMicrophoneUID: String? = nil,
        preferredMicrophoneName: String? = nil,
        hasCompletedFirstRun: Bool = false,
        hasFinishedSetup: Bool = false,
        hasDeclinedPasting: Bool = false,
        island: IslandAppearance = .stock,
        agentSessionBindingEnabled: Bool = false,
        memoryEnabled: Bool = false,
        organizerEnabled: Bool = false,
        consoleAppearance: ConsoleAppearance = .system,
        consoleAccent: ConsoleAccent = .green
    ) {
        self.cleanupEnabled = cleanupEnabled
        self.asrBackend = asrBackend
        self.asrModelVariant = asrModelVariant
        self.glossary = glossary
        self.muteSystemAudioDuringCapture = muteSystemAudioDuringCapture
        self.sessionSoundsEnabled = sessionSoundsEnabled
        self.autoStopEnabled = autoStopEnabled
        self.autoStopSilenceMs = autoStopSilenceMs
        self.preferredMicrophoneUID = preferredMicrophoneUID
        self.preferredMicrophoneName = preferredMicrophoneName
        self.hasCompletedFirstRun = hasCompletedFirstRun
        self.hasFinishedSetup = hasFinishedSetup
        self.hasDeclinedPasting = hasDeclinedPasting
        self.island = island
        self.agentSessionBindingEnabled = agentSessionBindingEnabled
        self.memoryEnabled = memoryEnabled
        self.organizerEnabled = organizerEnabled
        self.consoleAppearance = consoleAppearance
        self.consoleAccent = consoleAccent
    }

    public init(from decoder: Decoder) throws {
        let defaults = Settings()
        let container = try decoder.container(keyedBy: CodingKeys.self)
        cleanupEnabled = try container.decodeIfPresent(Bool.self, forKey: .cleanupEnabled) ?? defaults.cleanupEnabled
        asrBackend = try container.decodeIfPresent(String.self, forKey: .asrBackend) ?? defaults.asrBackend
        asrModelVariant = ASRModelVariant.resolved(
            try container.decodeIfPresent(String.self, forKey: .asrModelVariant)
        )
        glossary = try container.decodeIfPresent([ProtectedTerm].self, forKey: .glossary) ?? defaults.glossary
        muteSystemAudioDuringCapture =
            try container.decodeIfPresent(Bool.self, forKey: .muteSystemAudioDuringCapture)
            ?? defaults.muteSystemAudioDuringCapture
        sessionSoundsEnabled =
            try container.decodeIfPresent(Bool.self, forKey: .sessionSoundsEnabled)
            ?? defaults.sessionSoundsEnabled
        autoStopEnabled = try container.decodeIfPresent(Bool.self, forKey: .autoStopEnabled) ?? defaults.autoStopEnabled
        autoStopSilenceMs =
            try container.decodeIfPresent(Int.self, forKey: .autoStopSilenceMs) ?? defaults.autoStopSilenceMs
        preferredMicrophoneUID = try container.decodeIfPresent(String.self, forKey: .preferredMicrophoneUID)
        preferredMicrophoneName = try container.decodeIfPresent(String.self, forKey: .preferredMicrophoneName)
        hasCompletedFirstRun =
            try container.decodeIfPresent(Bool.self, forKey: .hasCompletedFirstRun)
            ?? defaults.hasCompletedFirstRun
        hasFinishedSetup =
            try container.decodeIfPresent(Bool.self, forKey: .hasFinishedSetup)
            ?? defaults.hasFinishedSetup
        hasDeclinedPasting =
            try container.decodeIfPresent(Bool.self, forKey: .hasDeclinedPasting)
            ?? defaults.hasDeclinedPasting
        island =
            (try? container.decodeIfPresent(IslandAppearance.self, forKey: .island))
            ?? defaults.island
        agentSessionBindingEnabled =
            try container.decodeIfPresent(Bool.self, forKey: .agentSessionBindingEnabled)
            ?? defaults.agentSessionBindingEnabled
        memoryEnabled =
            try container.decodeIfPresent(Bool.self, forKey: .memoryEnabled)
            ?? defaults.memoryEnabled
        organizerEnabled =
            try container.decodeIfPresent(Bool.self, forKey: .organizerEnabled)
            ?? defaults.organizerEnabled
        // `try?` as well as `resolved`: a number or an object under either key is a type
        // mismatch, which `decodeIfPresent` throws, and nothing about the console's look
        // may quarantine the file that holds the glossary.
        consoleAppearance = ConsoleAppearance.resolved(
            (try? container.decodeIfPresent(String.self, forKey: .consoleAppearance)) ?? nil
        )
        consoleAccent = ConsoleAccent.resolved(
            (try? container.decodeIfPresent(String.self, forKey: .consoleAccent)) ?? nil
        )
    }

    public static let defaultGlossary: [ProtectedTerm] = [
        ProtectedTerm(canonical: "NSPasteboard", spokenAliases: ["n s pasteboard", "ns paste board"]),
        ProtectedTerm(canonical: "CGEvent", spokenAliases: ["c g event", "cg event"]),
        ProtectedTerm(canonical: "AXUIElement", spokenAliases: ["a x ui element", "ax ui element"]),
        ProtectedTerm(canonical: "AVAudioEngine", spokenAliases: ["a v audio engine", "av audio engine"]),
        ProtectedTerm(canonical: "kubectl", spokenAliases: ["cube cuddle", "kube cuddle"], casePolicy: .exact),
    ]
}
