import Foundation
import Testing

@testable import VoiceCore

@Suite("VoiceCore")
struct VoiceCoreTests {
    @Test func cleanupPairs() throws {
        let data = try Data(contentsOf: repoRoot().appendingPathComponent("fixtures/text/cleanup_pairs.json"))
        let pairs = try JSONDecoder().decode([CleanupPair].self, from: data)
        #expect(pairs.count >= 8)
        for pair in pairs {
            #expect(CleanupEngine.clean(pair.raw, glossary: Settings.defaultGlossary) == pair.expected, "\(pair.name)")
        }
    }

    @Test func cleanupReducesSilentOrFillerOnlyCaptureToEmpty() {
        // The coordinator treats a blank cleaned transcript as "nothing captured" and skips
        // insertion. These are the inputs that must reduce to empty.
        #expect(CleanupEngine.clean("", glossary: []).isEmpty)
        #expect(CleanupEngine.clean("   \n\t ", glossary: []).isEmpty)
        #expect(CleanupEngine.clean("um uh um", glossary: []).isEmpty)
        // A genuine word must survive so a real capture is never mistaken for empty.
        #expect(!CleanupEngine.clean("hello", glossary: []).isEmpty)
    }

    /// A glossary alias rewrites every future utterance, so a surface that does
    /// not mean its canonical everywhere must not be applied. Every case here
    /// was taken from real dictation history, where these rules were live and
    /// corrupting ordinary speech.
    @Test func glossaryRefusesAliasesThatCannotGeneralize() {
        func taught(_ canonical: String, _ surface: String) -> ProtectedTerm {
            TermMutation.confirmingAlias(
                surface,
                on: ProtectedTerm(canonical: canonical, spokenAliases: []),
                at: Date(timeIntervalSince1970: 5)
            )
        }

        // A bare-integer canonical: the suggestion engine offered "one" as a
        // mishearing of "1" and four such rules were accepted in 22 seconds.
        // They rewrote prose that had nothing to do with counting.
        let one = taught("1", "one")
        #expect(!Glossary.aliasCanGeneralize("one", canonical: "1"))
        #expect(CleanupEngine.clean("we want one-to-one parity", glossary: [one]) == "we want one-to-one parity")
        #expect(CleanupEngine.clean("pick one of them", glossary: [one]) == "pick one of them")

        // Ragged partial coverage was the visible symptom: only 1, 2, 5 and 6
        // had been taught, so a spoken count came out half-converted.
        let counting = [taught("1", "one"), taught("2", "two"), taught("5", "five"), taught("6", "six")]
        #expect(
            CleanupEngine.clean("one two three four five six", glossary: counting)
                == "one two three four five six")

        // A single-character alias fires on every stray letter.
        let zed = taught("Zed", "Z")
        #expect(!Glossary.aliasCanGeneralize("Z", canonical: "Zed"))
        #expect(CleanupEngine.clean("the Z axis moved", glossary: [zed]) == "the Z axis moved")

        // The guard is narrow: a real multi-word mishearing still canonicalizes,
        // and a term still normalises its own surface.
        #expect(Glossary.aliasCanGeneralize("cube cuddle", canonical: "kubectl"))
        let kubectl = taught("kubectl", "cube cuddle")
        #expect(CleanupEngine.clean("run cube cuddle now", glossary: [kubectl]) == "run kubectl now")
        #expect(CleanupEngine.clean("run KUBECTL now", glossary: [kubectl]) == "run kubectl now")
    }

    /// Filler stripping and repeat collapsing both run before canonicalization, so
    /// a surface taught out of a raw transcript — which carries whatever the
    /// recogniser emitted, hesitations and stutters included — had the very span it
    /// needs in order to match rewritten out from under it. The correction the user
    /// taught then silently did nothing, forever after.
    @Test func cleanupSheltersSurfacesThatSpellTheirOwnDisfluency() {
        func taught(_ canonical: String, _ surface: String) -> ProtectedTerm {
            TermMutation.confirmingAlias(
                surface,
                on: ProtectedTerm(canonical: canonical, spokenAliases: []),
                at: Date(timeIntervalSince1970: 5)
            )
        }

        let hesitation = taught("kubectl", "cube uh cuddle")
        #expect(
            CleanupEngine.clean("please run cube uh cuddle now", glossary: [hesitation]) == "please run kubectl now")

        let wordStutter = taught("kubectl", "cube cube cuddle")
        #expect(CleanupEngine.clean("run cube cube cuddle now", glossary: [wordStutter]) == "run kubectl now")

        let phraseStutter = taught("Ubuntu", "boon to boon to")
        #expect(CleanupEngine.clean("use boon to boon to now", glossary: [phraseStutter]) == "use Ubuntu now")

        // The shelter is span-scoped, not a blanket amnesty: the same disfluency
        // outside an occurrence of the surface is still cleaned away.
        #expect(
            CleanupEngine.clean("uh please run cube uh cuddle uh now", glossary: [hesitation])
                == "please run kubectl now")
        let stutterOutside = taught("Ubuntu", "the the Ubun")
        #expect(
            CleanupEngine.clean("the the use the the Ubun now", glossary: [stutterOutside])
                == "the use Ubuntu now")

        // A glossary with nothing fragile in it leaves both passes exactly as they
        // were: no surface is sheltered, so ordinary disfluency still goes.
        let plain = ProtectedTerm(canonical: "kubectl", spokenAliases: ["cube cuddle"])
        #expect(CleanupEngine.clean("please uh run cube cuddle now", glossary: [plain]) == "please run kubectl now")
        #expect(CleanupEngine.clean("please please run cube cuddle now", glossary: [plain]) == "please run kubectl now")
    }

    @Test(arguments: [
        "extension five five six",
        "call one oh oh five",
        "seven seven one zero seven seven one zero",
        "double five double five",
        "dial 5 5 0 0",
        "gate B B two",
        "A A R P sent it",
        "H T T P S colon slash slash example.com",
        "C plus plus",
        "deploy double dash double dash target",
    ])
    func cleanupKeepsRepeatedCharactersOfACode(_ code: String) {
        #expect(CleanupEngine.clean(code, glossary: []) == code)
    }

    @Test(arguments: [
        ("I I think so", "I think so"),
        ("a a red car", "a red car"),
        ("oh oh I forgot", "oh I forgot"),
        ("a dash dash of salt", "a dash of salt"),
        ("a one a one percent cut", "a one percent cut"),
        ("one of one of them", "one of them"),
        ("we should we should go", "we should go"),
        ("the the plan", "the plan"),
    ])
    func cleanupStillCollapsesStutters(spoken: String, cleaned: String) {
        #expect(CleanupEngine.clean(spoken, glossary: []) == cleaned)
    }

    @Test func glossaryCanonicalizationAndTermLock() throws {
        let terms = [ProtectedTerm(canonical: "NSPasteboard", spokenAliases: ["n s pasteboard", "ns paste board"])]
        #expect(Glossary.canonicalize("use n s pasteboard", terms: terms) == "use NSPasteboard")
        #expect(
            Glossary.validateTermLock(original: "use NSPasteboard", candidate: "use NSPasteboard safely", terms: terms))
        #expect(
            !Glossary.validateTermLock(original: "use NSPasteboard", candidate: "use pasteboard safely", terms: terms))
    }

    @Test func safetyClassifier() {
        let ordinary = TargetFocusInspection.inspected(role: nil, subrole: nil)
        #expect(SafetyClassifier.classify(bundleId: "com.apple.Terminal", focus: ordinary) == .terminal)
        #expect(SafetyClassifier.classify(bundleId: "com.jetbrains.intellij", focus: ordinary) == .codeEditor)
        #expect(SafetyClassifier.classify(bundleId: "com.1password.1password", focus: ordinary) == .secure)
        #expect(SafetyClassifier.classify(bundleId: "com.apple.TextEdit", focus: ordinary) == .normalText)
        #expect(
            SafetyClassifier.classify(
                bundleId: "com.apple.TextEdit",
                focus: .inspected(role: nil, subrole: "AXSecureTextField")
            ) == .secure
        )
        #expect(SafetyClassifier.classify(bundleId: nil, focus: ordinary) == .unknownRisky)
    }

    @Test func ghosttyBundleClassifiesAsTerminal() {
        let focus = TargetFocusInspection.inspected(role: nil, subrole: nil)

        #expect(
            SafetyClassifier.classify(bundleId: "com.mitchellh.ghostty", focus: focus)
                == .terminal
        )
    }

    /// Terminals whose bundle ids come from their own build configurations: Hyper's
    /// electron-builder `appId`, Tabby's, Rio's `Info.plist`, and cmux's installed bundle.
    /// Missing from the list, each one received a synthesized Cmd-V instead of a copy.
    @Test(arguments: ["co.zeit.hyper", "org.tabby", "com.raphaelamorim.rio", "com.cmuxterm.app"])
    func moreTerminalsClassifyAsTerminal(bundleId: String) {
        let focus = TargetFocusInspection.inspected(role: nil, subrole: nil)

        #expect(SafetyClassifier.classify(bundleId: bundleId, focus: focus) == .terminal)
    }

    @Test func zedBundleClassifiesAsCodeEditor() {
        let focus = TargetFocusInspection.inspected(role: nil, subrole: nil)

        #expect(
            SafetyClassifier.classify(bundleId: "dev.zed.Zed", focus: focus)
                == .codeEditor
        )
    }

    /// An unreadable focus is absent information, not evidence of an ordinary
    /// field, so it must not resolve to the one class that permits pasting. A
    /// known bundle whose own class is already restrictive keeps that class.
    @Test func unavailableFocusInspectionFailsClosed() {
        #expect(SafetyClassifier.classify(bundleId: "com.apple.TextEdit", focus: .unavailable) == .unknownRisky)
        #expect(SafetyClassifier.classify(bundleId: nil, focus: .unavailable) == .unknownRisky)
        #expect(SafetyClassifier.classify(bundleId: "com.apple.Terminal", focus: .unavailable) == .terminal)
        #expect(SafetyClassifier.classify(bundleId: "com.1password.1password", focus: .unavailable) == .secure)
    }

    /// The counterpart: an app that answers "nothing is focused" has told us
    /// something, and nothing focused cannot be a password field taking
    /// keystrokes. Every restrictive class still outranks it.
    @Test func noFocusedElementClassifiesByBundleRatherThanFailingClosed() {
        #expect(SafetyClassifier.classify(bundleId: "com.hnc.Discord", focus: .noFocusedElement) == .normalText)
        #expect(SafetyClassifier.classify(bundleId: nil, focus: .noFocusedElement) == .unknownRisky)
        #expect(SafetyClassifier.classify(bundleId: "com.apple.Terminal", focus: .noFocusedElement) == .terminal)
        #expect(SafetyClassifier.classify(bundleId: "com.microsoft.VSCode", focus: .noFocusedElement) == .codeEditor)
        #expect(
            SafetyClassifier.classify(bundleId: "com.1password.1password", focus: .noFocusedElement) == .secure)
        #expect(
            SafetyClassifier.classify(
                bundleId: "com.hnc.Discord",
                focus: .noFocusedElement,
                secureInputActive: true
            ) == .secure
        )
    }

    @Test func insertionOutcomeSeverityDistinguishesDeliveryOutcomes() {
        #expect(InsertionOutcome.pasteAttempted.summary(in: "TextEdit").severity == .ok)
        #expect(InsertionOutcome.copiedOnly(reason: "target_terminal").summary(in: "Ghostty").severity == .warn)
        #expect(
            InsertionOutcome.failed(reason: InsertionSafetyPolicy.pasteboardWriteFailed).summary(in: nil).severity
                == .crit)
    }

    /// Every reason a delivery can report: the class refusals the policy derives,
    /// its named constants, and `PasteboardInserter`'s cancel before the write.
    private static var producibleInsertionReasons: [String] {
        let classRefusals = TargetSafetyClass.allCases.compactMap { safety -> String? in
            guard case .copyOnly(let reason) = InsertionSafetyPolicy.disposition(for: safety) else { return nil }
            return reason
        }
        return classRefusals + [
            InsertionSafetyPolicy.targetChangedBeforeCopy,
            InsertionSafetyPolicy.targetChangedAfterCopy,
            InsertionSafetyPolicy.missingSynthPastePermission,
            InsertionSafetyPolicy.appNotChosen,
            InsertionSafetyPolicy.postEventFailed,
            InsertionSafetyPolicy.pasteboardWriteFailed,
            InsertionSafetyPolicy.cancelledAfterCopy,
            "cancelled",
        ]
    }

    /// The humanizer would put a log word such as "Target codeEditor" on the menu,
    /// so no reason the app produces may reach it, with or without an app name.
    @Test func everyProducibleDeliveryReasonHasItsOwnSentence() {
        let reasons = Self.producibleInsertionReasons
        for reason in reasons {
            for app in ["Ghostty", nil] as [String?] {
                let sentence = insertionReasonSentence(reason, app: app)
                #expect(sentence != nil, "\(reason) falls through to the humanizer")
                #expect(sentence?.contains("_") == false, "\(reason)")
            }
        }
    }

    @Test func outcomeDetailsNameTheAppWhenGiven() {
        #expect(InsertionOutcome.pasteAttempted.summary(in: "Tern").detail.contains("Tern"))
        for safety in [TargetSafetyClass.terminal, .codeEditor] {
            let outcome = InsertionOutcome.copiedOnly(reason: InsertionSafetyPolicy.targetClassReason(safety))
            #expect(outcome.summary(in: "Ghostty").detail.hasPrefix("Ghostty "), "\(safety)")
        }
    }

    /// Without an app, or with a blank one, each detail is still a whole sentence:
    /// capitalised, closed, and with no gap where the name would have gone.
    @Test func outcomeDetailsReadAsSentencesWithoutAnApp() {
        let reasons = Self.producibleInsertionReasons
        let outcomes: [InsertionOutcome] =
            [.pasteAttempted]
            + reasons.map { InsertionOutcome.copiedOnly(reason: $0) }
            + reasons.map { InsertionOutcome.failed(reason: $0) }
        for app in [nil, "", "  "] as [String?] {
            for outcome in outcomes {
                let detail = outcome.summary(in: app).detail
                #expect(detail.first?.isUppercase == true, "\(outcome)")
                #expect(detail.hasSuffix("."), "\(outcome)")
                #expect(!detail.contains("  "), "\(outcome)")
                #expect(!detail.hasPrefix(" "), "\(outcome)")
            }
        }
    }

    @Test func settingsJSONMissingMuteFieldsEnablesMute() throws {
        let partialJSON = """
            {
              "cleanup_enabled": false,
              "asr_backend": "mlx"
            }
            """

        let settings = try JSONDecoder().decode(Settings.self, from: Data(partialJSON.utf8))

        #expect(settings.cleanupEnabled == false)
        #expect(settings.asrBackend == "mlx")
        #expect(settings.muteSystemAudioDuringCapture == true)
    }

    /// A model variant this build has never heard of degrades to the default rather than
    /// throwing. Throwing here would quarantine the whole settings file — glossary, mute
    /// choice and all — over one unrecognised word written by a build the user has since
    /// rolled back from.
    @Test func settingsJSONWithAnUnknownModelVariantKeepsTheDefaultAndTheRestOfTheFile() throws {
        let json = """
            {
              "asr_backend": "granite",
              "asr_model_variant": "q3_k_xxs",
              "mute_system_audio_during_capture": false
            }
            """

        let settings = try JSONDecoder().decode(Settings.self, from: Data(json.utf8))

        #expect(settings.asrModelVariant == .default)
        #expect(settings.asrBackend == "granite")
        #expect(settings.muteSystemAudioDuringCapture == false)
    }

    /// A settings file without the key decodes to the default tag.
    @Test func settingsJSONWithoutAModelVariantKeepsTheDefault() throws {
        let settings = try JSONDecoder().decode(Settings.self, from: Data(#"{"asr_backend": "granite"}"#.utf8))

        #expect(settings.asrModelVariant == .default)
    }

    /// The persisted form is the raw tag, not the case name: no backend reads it, but VoiceCore's
    /// external consumers round-trip the `asr_model_variant` key through this coder.
    @Test func settingsModelVariantRoundTripsThroughItsPersistedTag() throws {
        var settings = Settings()
        settings.asrModelVariant = .q8

        let data = try JSONEncoder().encode(settings)
        #expect(String(decoding: data, as: UTF8.self).contains(#""asr_model_variant":"q8_0""#))

        let decoded = try JSONDecoder().decode(Settings.self, from: data)
        #expect(decoded.asrModelVariant == .q8)
        #expect(decoded == settings)
    }

    /// The microphone choice persists as the durable device UID plus the name
    /// that can still label it while unplugged, and a file written before the
    /// selection existed decodes to automatic device choice.
    @Test func settingsMicrophoneSelectionRoundTripsAndDefaultsToAutomatic() throws {
        var settings = Settings()
        settings.preferredMicrophoneUID = "usb-yeti"
        settings.preferredMicrophoneName = "Yeti Stereo Microphone"

        let data = try JSONEncoder().encode(settings)
        let text = String(decoding: data, as: UTF8.self)
        #expect(text.contains(#""preferred_microphone_uid":"usb-yeti""#))
        #expect(text.contains(#""preferred_microphone_name":"Yeti Stereo Microphone""#))

        let decoded = try JSONDecoder().decode(Settings.self, from: data)
        #expect(decoded == settings)

        let legacy = try JSONDecoder().decode(Settings.self, from: Data(#"{"asr_backend": "granite"}"#.utf8))
        #expect(legacy.preferredMicrophoneUID == nil)
        #expect(legacy.preferredMicrophoneName == nil)
    }

    /// `mute_scope` was a real key until the muter stopped caring which
    /// transport the output device used. Every installed settings file still
    /// carries it, so decoding has to ignore it rather than fail.
    @Test func settingsJSONWithRetiredMuteScopeKeyStillDecodes() throws {
        let json = """
            {
              "asr_backend": "granite",
              "mute_system_audio_during_capture": true,
              "mute_scope": "builtInOutputOnly"
            }
            """

        let settings = try JSONDecoder().decode(Settings.self, from: Data(json.utf8))

        #expect(settings.asrBackend == "granite")
        #expect(settings.muteSystemAudioDuringCapture == true)
    }

    /// `scope` and `cloud_eligible` were real per-term keys — one until vocabulary
    /// stopped being scoped at all, the other until the cloud refiner it gated was
    /// deleted. Ledgers written by those builds still carry them, `scope` as an
    /// object, so decoding has to ignore an unknown key of any shape rather than
    /// fail and quarantine the user's whole glossary.
    @Test func settingsJSONWithRetiredTermKeysStillDecodes() throws {
        let json = """
            {
              "asr_backend": "granite",
              "glossary": [
                {
                  "canonical": "Kubernetes",
                  "spoken_aliases": ["cube are netes"],
                  "source": "manualImport",
                  "scope": {"kind": "project_id", "value": "proj-x"},
                  "cloud_eligible": false
                }
              ]
            }
            """

        let settings = try JSONDecoder().decode(Settings.self, from: Data(json.utf8))

        let term = try #require(settings.glossary.first)
        #expect(settings.glossary.count == 1)
        #expect(term.canonical == "Kubernetes")
        #expect(term.spokenAliases == ["cube are netes"])
        #expect(term.source == .manualImport)
    }

    /// `mercury_world` picked the island's room from a `--debug`-only comparison picker
    /// until the room became part of the island's look (`island.room`). Settings files
    /// written in between still carry it, so decoding has to ignore it rather than fail —
    /// and must not migrate it: a debug comparison is not a look anyone chose.
    @Test func settingsJSONWithRetiredMercuryWorldKeyStillDecodes() throws {
        let json = """
            {
              "asr_backend": "granite",
              "mute_system_audio_during_capture": false,
              "mercury_world": "spectral_weather"
            }
            """

        let settings = try JSONDecoder().decode(Settings.self, from: Data(json.utf8))

        #expect(settings.asrBackend == "granite")
        #expect(settings.muteSystemAudioDuringCapture == false)
        #expect(settings.island == .stock)
        let reencoded = String(decoding: try JSONEncoder().encode(settings), as: UTF8.self)
        #expect(!reencoded.contains("mercury_world"))
    }

    /// A settings file written by a pre-overhaul build carries every retired key plus a
    /// persisted `fake` backend. Decode must ignore the relics, keep the user's glossary
    /// verbatim, and preserve `asr_backend` as written — only `DictationCoordinator.live()`
    /// refuses persisted `fake` for release users.
    @Test func settingsJSONFromPreOverhaulBuildDecodesWithGlossaryIntact() throws {
        let legacyJSON = """
            {
              "refiner_enabled": true,
              "refiner_provider": "omp",
              "refiner_model": "gpt-4o-mini",
              "refiner_timeout_ms": 8000,
              "speech_locale": "en_US",
              "typing_speed_wpm": 320,
              "asr_backend": "fake",
              "glossary": [
                {
                  "canonical": "Ghostty",
                  "spoken_aliases": ["ghost tea"]
                }
              ]
            }
            """

        let settings = try JSONDecoder().decode(Settings.self, from: Data(legacyJSON.utf8))

        #expect(settings.asrBackend == "fake")
        #expect(settings.glossary.count == 1)
        #expect(settings.glossary.first?.canonical == "Ghostty")
        #expect(settings.glossary.first?.spokenAliases == ["ghost tea"])
        #expect(settings.cleanupEnabled == Settings().cleanupEnabled)
        #expect(settings.muteSystemAudioDuringCapture == true)
        #expect(settings.autoStopEnabled == Settings().autoStopEnabled)
    }

    @Test func settingsStoreRoundTripPersistsCustomMuteValues() throws {
        let fixture = temporaryCoreTestFile(named: "settings.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }
        let store = SettingsStore(url: fixture.url)
        let settings = Settings(asrBackend: "mlx", muteSystemAudioDuringCapture: false)

        try store.save(settings)
        let loaded = try store.load()

        #expect(loaded.asrBackend == "mlx")
        #expect(loaded.muteSystemAudioDuringCapture == false)
    }

    @Test func settingsStoreRestrictsPermissionsAfterEveryAtomicSave() throws {
        let fixture = temporaryCoreTestFile(named: "settings.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }
        let fileManager = FileManager.default
        let store = SettingsStore(url: fixture.url)

        try store.save(Settings(asrBackend: "fake"))
        #expect(try posixPermissions(at: fixture.directory) == 0o700)
        #expect(try posixPermissions(at: fixture.url) == 0o600)

        try fileManager.setAttributes([.posixPermissions: 0o755], ofItemAtPath: fixture.directory.path)
        try fileManager.setAttributes([.posixPermissions: 0o644], ofItemAtPath: fixture.url.path)
        try store.save(Settings(asrBackend: "mlx"))

        #expect(try posixPermissions(at: fixture.directory) == 0o700)
        #expect(try posixPermissions(at: fixture.url) == 0o600)
    }

    @Test func recentSessionJSONMissingOutcomeDecodesNil() throws {
        let partialJSON = """
            {
              "id": "00000000-0000-0000-0000-000000000101",
              "createdAt": 42,
              "text": "partial transcript"
            }
            """

        let session = try JSONDecoder().decode(RecentSession.self, from: Data(partialJSON.utf8))

        #expect(session.id == UUID(uuidString: "00000000-0000-0000-0000-000000000101")!)
        #expect(session.createdAt == Date(timeIntervalSinceReferenceDate: 42))
        #expect(session.text == "partial transcript")
        #expect(session.mutedDuringCapture == false)
        #expect(session.outcome == nil)
        #expect(session.polish == nil)
        #expect(session.stages == nil)
    }

    @Test func recentSessionOutcomeWrittenBeforeAppNamesDecodesNilName() throws {
        let legacyJSON = """
            {
              "id": "00000000-0000-0000-0000-000000000105",
              "createdAt": 42,
              "text": "delivered before names were persisted",
              "outcome": {
                "disposition": "paste_attempted",
                "targetSafety": "normalText",
                "targetBundleId": "com.apple.TextEdit"
              }
            }
            """

        let session = try JSONDecoder().decode(RecentSession.self, from: Data(legacyJSON.utf8))
        let outcome = try #require(session.outcome)

        #expect(outcome.targetBundleId == "com.apple.TextEdit")
        #expect(outcome.targetAppName == nil)
        #expect(AppDisplayName.label(bundleId: outcome.targetBundleId, name: outcome.targetAppName) == "TextEdit")
    }

    @Test func recentSessionStageTimingsRoundTrip() throws {
        let stages = SessionStageTimings(
            captureMs: 2_400,
            asrMs: 125,
            insertMs: 18,
            startLatencyMs: 42,
            stopReleaseToInsertionOutcomeMs: 211,
            asrBackendId: "granite-ctc",
            asrLoadMs: 7,
            asrInferenceMs: 103,
            asrTotalMs: 110
        )
        let session = RecentSession(text: "observed transcript", stages: stages)

        let encoded = try JSONEncoder().encode(session)
        let decoded = try JSONDecoder().decode(RecentSession.self, from: encoded)

        #expect(decoded.stages == stages)
    }

    @Test func aSessionCarryingTheLeastConfidentWordRoundTrips() throws {
        let json = """
            {
              "id": "00000000-0000-0000-0000-000000000103",
              "createdAt": 42,
              "text": "please run kubectl on the pod",
              "leastConfidentWord": { "text": "wrold", "score": 0.41 }
            }
            """

        let session = try JSONDecoder().decode(RecentSession.self, from: Data(json.utf8))

        #expect(session.leastConfidentWord == LeastConfidentWord(text: "wrold", score: 0.41))
        let reencoded = try JSONEncoder().encode(session)
        let decoded = try JSONDecoder().decode(RecentSession.self, from: reencoded)
        #expect(decoded.leastConfidentWord == session.leastConfidentWord)
    }

    @Test func aSessionWrittenWithoutTheLeastConfidentWordDecodesNil() throws {
        let json = """
            {
              "id": "00000000-0000-0000-0000-000000000104",
              "createdAt": 42,
              "text": "no confidence recorded"
            }
            """

        let session = try JSONDecoder().decode(RecentSession.self, from: Data(json.utf8))

        #expect(session.leastConfidentWord == nil)
    }

    /// One row written before the later fields existed and after `asrPath` stopped
    /// existing. `asrPath` was a diagnostic no production ASR client ever filled
    /// in, so rows on disk still name it: an absent key has to decode nil and a
    /// retired one has to be ignored, or one stale row quarantines the whole
    /// history file.
    @Test func sessionStageTimingsDecodeMissingFieldsAsNilAndIgnoreRetiredKeys() throws {
        let partialJSON = """
            {
              "id": "00000000-0000-0000-0000-000000000102",
              "createdAt": 42,
              "text": "partially timed transcript",
              "stages": {
                "captureMs": 2400,
                "asrMs": 125,
                "insertMs": 18,
                "startLatencyMs": 42,
                "asrPath": "streamed"
              }
            }
            """

        let session = try JSONDecoder().decode(RecentSession.self, from: Data(partialJSON.utf8))
        let stages = try #require(session.stages)

        #expect(stages.asrMs == 125)
        #expect(stages.stopReleaseToInsertionOutcomeMs == nil)
        #expect(stages.asrBackendId == nil)
        #expect(stages.asrLoadMs == nil)
        #expect(stages.asrInferenceMs == nil)
        #expect(stages.asrTotalMs == nil)
    }

    @Test func recentSessionStoreLoadMissingFileReturnsEmptyHistory() throws {
        let fixture = temporaryCoreTestFile(named: "recent-sessions.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }

        let store = RecentSessionStore(url: fixture.url, limit: 5)

        #expect(try store.load() == [])
    }

    @Test func malformedPolishMetadataDoesNotQuarantineHistory() throws {
        let fixture = temporaryCoreTestFile(named: "recent-sessions.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }
        let store = RecentSessionStore(url: fixture.url)
        let json = """
            [{"id":"00000000-0000-0000-0000-000000000106","createdAt":42,
              "text":"delivered text","rawTranscript":"raw text","polish":{"outcome":"unknown"}}]
            """
        try FileManager.default.createDirectory(at: fixture.directory, withIntermediateDirectories: true)
        try Data(json.utf8).write(to: fixture.url)

        let row = try #require(try store.load().first)
        #expect(row.text == "delivered text")
        #expect(row.rawTranscript == "raw text")
        #expect(row.polish == nil)
    }

    @Test func recentSessionStoreSaveRoundTripsTextFlagsAndOutcomeNewestFirst() throws {
        let fixture = temporaryCoreTestFile(named: "recent-sessions.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }
        let store = RecentSessionStore(url: fixture.url, limit: 5)
        let older = Date(timeIntervalSince1970: 1_700_000_000)
        let newer = Date(timeIntervalSince1970: 1_700_000_120)
        let exactText = "  First line\nSecond \"quoted\" line\t☕️  "
        let outcome = RecentSessionOutcomeMetadata(
            disposition: .copiedOnly,
            reason: "target_terminal",
            targetSafety: .terminal,
            targetBundleId: "com.apple.Terminal",
            targetAppName: "Terminal"
        )

        try store.save([
            RecentSession(createdAt: older, text: "older session", mutedDuringCapture: false),
            RecentSession(createdAt: newer, text: exactText, mutedDuringCapture: true, outcome: outcome),
        ])
        let reloaded = try store.load()

        #expect(reloaded.map(\.text) == [exactText, "older session"])
        #expect(reloaded.map(\.createdAt) == [newer, older])
        #expect(reloaded.map(\.mutedDuringCapture) == [true, false])
        #expect(reloaded.first?.outcome == outcome)
        #expect(reloaded.last?.outcome == nil)
    }

    @Test func recentSessionStoreRestrictsPermissionsAfterEveryAtomicSave() throws {
        let fixture = temporaryCoreTestFile(named: "recent-sessions.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }
        let fileManager = FileManager.default
        let store = RecentSessionStore(url: fixture.url, limit: 5)

        try store.save([RecentSession(text: "first private transcript")])
        #expect(try posixPermissions(at: fixture.directory) == 0o700)
        #expect(try posixPermissions(at: fixture.url) == 0o600)

        try fileManager.setAttributes([.posixPermissions: 0o755], ofItemAtPath: fixture.directory.path)
        try fileManager.setAttributes([.posixPermissions: 0o644], ofItemAtPath: fixture.url.path)
        try store.save([RecentSession(text: "replacement private transcript")])

        #expect(try posixPermissions(at: fixture.directory) == 0o700)
        #expect(try posixPermissions(at: fixture.url) == 0o600)
    }

    @Test func recentSessionWordCountUsesWhitespaceDelimitedWords() {
        let cases: [(name: String, text: String, expectedWordCount: Int)] = [
            ("whitespace only", " \n\t  \r\n", 0),
            ("mixed whitespace", "alpha beta\n gamma\t\tdelta\n\nemoji ☕️", 6),
        ]

        for testCase in cases {
            let session = RecentSession(text: testCase.text)

            #expect(session.wordCount == testCase.expectedWordCount, "\(testCase.name) word count")
        }
    }

    @Test func recentSessionStoreReloadsPersistedSessionsNewestFirst() throws {
        let fixture = temporaryCoreTestFile(named: "recent-sessions.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }
        let store = RecentSessionStore(url: fixture.url, limit: 5)
        let oldest = RecentSession(
            id: UUID(uuidString: "00000000-0000-0000-0000-000000000001")!, createdAt: Date(timeIntervalSince1970: 1),
            text: "oldest")
        let newest = RecentSession(
            id: UUID(uuidString: "00000000-0000-0000-0000-000000000002")!, createdAt: Date(timeIntervalSince1970: 3),
            text: "newest")
        let middle = RecentSession(
            id: UUID(uuidString: "00000000-0000-0000-0000-000000000003")!, createdAt: Date(timeIntervalSince1970: 2),
            text: "middle")

        try store.save([oldest, newest, middle])

        #expect(try store.load() == [newest, middle, oldest])
    }

    @Test func recentSessionStoreDefaultLimitRetainsMoreThanOldMenuCap() throws {
        let fixture = temporaryCoreTestFile(named: "recent-sessions.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }
        let store = RecentSessionStore(url: fixture.url)
        let base = Date(timeIntervalSince1970: 1_700_003_000)
        let sessions = (0..<25).map { offset in
            RecentSession(
                createdAt: base.addingTimeInterval(Double(offset)),
                text: "default session \(offset)"
            )
        }

        try store.save(sessions)
        let reloaded = try store.load()

        #expect(reloaded.count == 25)
        #expect(reloaded.first?.text == "default session 24")
        #expect(reloaded.last?.text == "default session 0")
    }

    @Test func recentSessionStoreSnapshotNormalizesNewestFirstAndCapsAtLimit() throws {
        let fixture = temporaryCoreTestFile(named: "recent-sessions.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }
        let store = RecentSessionStore(url: fixture.url, limit: 500)
        let base = Date(timeIntervalSince1970: 1_700_010_000)
        let sessions = (0..<525).map { offset in
            RecentSession(
                createdAt: base.addingTimeInterval(Double(offset)),
                text: "snapshot session \(offset)"
            )
        }

        let normalized = store.normalized(sessions)
        try store.save(sessions)

        #expect(normalized.count == 500)
        #expect(normalized.first?.text == "snapshot session 524")
        #expect(normalized.last?.text == "snapshot session 25")
        #expect(try store.load() == normalized)
    }

    @Test func recentSessionStoreEmptySnapshotRemovesExistingFile() throws {
        let fixture = temporaryCoreTestFile(named: "recent-sessions.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }
        let store = RecentSessionStore(url: fixture.url, limit: 5)
        try store.save([RecentSession(text: "saved")])
        #expect(FileManager.default.fileExists(atPath: fixture.url.path))

        try store.save([])

        #expect(!FileManager.default.fileExists(atPath: fixture.url.path))
        #expect(try store.load() == [])
    }

    @Test func recentSessionStoreClearRemovesFileAndLeavesEmptyHistory() throws {
        let fixture = temporaryCoreTestFile(named: "recent-sessions.json")
        defer { try? FileManager.default.removeItem(at: fixture.directory) }
        let store = RecentSessionStore(url: fixture.url, limit: 5)

        try store.save([RecentSession(createdAt: Date(timeIntervalSince1970: 1_700_002_000), text: "saved session")])
        #expect(FileManager.default.fileExists(atPath: fixture.url.path))

        try store.clear()

        #expect(!FileManager.default.fileExists(atPath: fixture.url.path))
        #expect(try store.load() == [])

        try store.clear()
        #expect(try store.load() == [])
    }

    @Test func noOpSystemAudioMuterNeverReportsAudioMuted() async {
        let muter: SystemAudioMuting = NoOpSystemAudioMuter()

        #expect(await muter.mute() == false)
        await muter.restore()
    }

    @Test func supportDirectoryOverrideNamesTheDirectoryItIsGiven() {
        let pinned = URL.voiceourSupportDirectory(
            environment: ["VOICEOUR_SUPPORT_DIR": "/tmp/voiceour-sample"]
        )
        // The override owns the path it names: no `Voiceour` component is appended.
        #expect(pinned.path == "/tmp/voiceour-sample")

        // An empty value is not a path, so it leaves the real base in place.
        let blank = URL.voiceourSupportDirectory(environment: ["VOICEOUR_SUPPORT_DIR": ""])
        #expect(blank.lastPathComponent == "Voiceour")
        #expect(URL.voiceourSupportDirectory(environment: [:]).path == blank.path)
    }

    private func posixPermissions(at url: URL) throws -> Int {
        let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
        let permissions = try #require(attributes[.posixPermissions] as? NSNumber)
        return permissions.intValue & 0o777
    }

}

private struct CleanupPair: Decodable {
    var name: String
    var raw: String
    var expected: String
}
