import Combine
import Foundation
import Observation
import VoiceCore
import VoiceMac
import VoiceOrganizer

/// Publishes the microphone input level and capture-live flag, which update at
/// the metering cadence (25Hz while recording). These live on a dedicated
/// `ObservableObject` rather than directly on `DictationCoordinator` because a
/// publish there invalidates all ~12 console view bodies observing the
/// coordinator, none of which display these values: the metering tick alone
/// would force a whole-tree re-render 25 times a second during recording. It is
/// Combine-published because its sole consumer is the AppKit-side recording
/// overlay controller.
@MainActor
public final class AudioLevelMeter: ObservableObject {
    @Published public private(set) var level: Float = 0
    @Published public private(set) var live: Bool = false

    func update(level: Float) {
        self.level = level
    }

    func setLive(_ live: Bool) {
        self.live = live
    }

    func reset() {
        level = 0
        live = false
    }
}

struct CachedVocabularyRepairEngine {
    let canonicals: [String]
    let engine: VocabularyRepairEngine
}

@Observable @MainActor
public final class DictationCoordinator {
    public internal(set) var state: SessionState = .idle {
        didSet {
            stateSubject.send(state)
            // Escape belongs to the focused app at every other moment, so the
            // binder only claims it while the overlay is on screen.
            hotkey.setCancelArmed(state.isActive)
            // Every way a session ends or is refused lands on an inactive
            // state, so the intent cannot outlive the session it was for.
            if !state.isActive, captureIntent != .deliver {
                captureIntent = .deliver
            }
        }
    }
    public var settings: VoiceCore.Settings
    /// The island look a Settings ▸ Island control is still moving, or nil when nothing is
    /// pending. `stageIsland(_:)` moves it; `commitIsland()` lands it in `settings`.
    ///
    /// Kept apart from `settings` for two reasons. Observation tracks each stored property
    /// on its own, so a drag that writes here invalidates only the views that read the
    /// draft — the Island section and its showroom — instead of every console body that
    /// reads `settings`. And one gesture is one edit: staging writes nothing, so a drag
    /// costs one `saveSettings()` when it ends rather than one per tick.
    public internal(set) var islandDraft: IslandAppearance?
    public private(set) var targetLabel: String = "No target"
    public internal(set) var lastOutcome: InsertionOutcome?
    /// The History row the outcome on screen belongs to; nil for a secure target or a note.
    /// Set and cleared with `lastOutcome`, so the menu never pairs one dictation's outcome
    /// with another's link.
    public internal(set) var lastDeliveredRowID: RecentSession.ID?
    /// The display name of the app that outcome went to (`AppDisplayName.label`), nil when unknown.
    public internal(set) var lastDeliveredApp: String?
    /// The same app's bundle identifier, for the menu's offer to let Voiceour paste there.
    var lastDeliveredBundleID: String?
    /// A request to show one thread in the Journal; the console consumes it and sets it back to nil.
    public var pendingJournalThread: AgentSessionKey?
    /// The guided setup, while the console shows it in place of its tabs; nil otherwise. See
    /// `openSetup()` and `finishSetup()`.
    var setup: ConsoleSetupFlow? {
        didSet { updateAccessAsking() }
    }
    /// Whether the reader has the setup in front of them. An owed setup outlives its window.
    @ObservationIgnored
    private var isSetupOnScreen = false {
        didSet { updateAccessAsking() }
    }
    /// What goes with the reader to System Settings. Nil unless the app wires it, so no test,
    /// scene or flow can put a window over the screen.
    @ObservationIgnored
    var permissionGuide: (any PermissionGuiding)?
    /// What the session in flight is for; `.deliver` while idle. Set by an
    /// accepted `start(intent:)` and reset whenever the session ends.
    public internal(set) var captureIntent: CaptureIntent = .deliver
    /// The memory entry the last session saved as a note, read with
    /// `lastOutcome` by the menu's report. Cleared by the next start.
    public internal(set) var lastSavedNoteID: UUID?
    public internal(set) var lastTranscript: String = ""
    /// The last failure's plain-language cause, for surfaces that show one line.
    public internal(set) var errorMessage: String?
    /// The same failure with its title, retry-ability and destination, for the menu
    /// row that has to offer an action rather than just a sentence.
    public internal(set) var lastFailure: UserFacingDictationFailure?
    /// The last take held no words, so it ended with neither an outcome nor a failure. False
    /// after one the user gave up.
    public internal(set) var lastTakeWasEmpty = false
    /// `lastFailure` is a start refused because the model could not serve it; see
    /// `dropModelRefusal()`.
    private var wasRefusedForModel = false
    /// Surface-local refusals for the Glossary tab — a collision, a bad word
    /// list. Never read by the menu: a glossary refusal is not a dictation
    /// failure, and one crimson headline cannot serve both. `start()` does not
    /// clear it; the next glossary action does.
    public internal(set) var glossaryNotice: String?
    public private(set) var backendHealth: ASRBackendHealth?
    public private(set) var backendHealthError: String?
    public internal(set) var recentSessions: [RecentSession] = []
    /// Lifetime dictation counts, published for the Home tab. Aggregates only:
    /// the transcripts themselves live in `recentSessions`, which is capped.
    public internal(set) var dictationStats = DictationStatsLedger()
    /// Everything the memory folder holds, oldest first. Loaded at launch
    /// whatever `settings.memoryEnabled` says: the switch decides only whether
    /// new dictations fold in, never whether kept ones show.
    public internal(set) var memoryEntries: [MemoryEntry] = []
    public internal(set) var memoryTopics: [MemoryTopic] = []
    /// Increments on every memory change, so a view can key its reload on one
    /// integer rather than compare an uncapped array.
    public internal(set) var memoryRevision: Int = 0
    /// The notes agents saved under the memory folder's `agents/`, newest
    /// modification first. Read only: Voiceour never writes there. Loaded by
    /// `refreshAgentNotes()` when the Journal asks, not at launch, because an
    /// agent may save one at any moment and only the Journal shows them.
    public internal(set) var agentNotes: [AgentNote] = []
    /// The Sort Entries run in flight, or the last one finished; nil before
    /// any. See `sortEntries()`.
    public internal(set) var organizerRun: OrganizerRun?
    /// Increments on every TypeSafe key save, so a view that shows
    /// `typeSafeKeyOrigin` re-reads the key file the save just changed.
    var typeSafeKeyRevision: Int = 0
    public internal(set) var isSystemAudioMuted: Bool = false
    /// True when the last capture asked for a mute the output device could not
    /// provide. Sticky until the next capture answers the question again.
    public internal(set) var isSystemAudioMuteUnavailable: Bool = false
    public internal(set) var pendingSuggestions: [TermSuggestion] = []
    public private(set) var isProcessingInFlight: Bool = false

    private let stateSubject = CurrentValueSubject<SessionState, Never>(.idle)
    public var statePublisher: AnyPublisher<SessionState, Never> {
        stateSubject.eraseToAnyPublisher()
    }

    /// Dedicated meter for the 25Hz input-level / capture-live stream; see
    /// `AudioLevelMeter`.
    public let inputMeter = AudioLevelMeter()

    let recorder: AudioRecording
    let asr: ASRClienting
    let polisher: (any TranscriptPolishing)?
    let tracker: TargetTracking
    let inserter: TextInserting
    let permissions: PermissionsChecking
    private let hotkey: HotkeyBinding
    private let settingsStore: SettingsStore
    let recentSessionStore: RecentSessionStore
    let recentSessionSnapshotSave: @Sendable (RecentSessionStore, [RecentSession]) throws -> Void
    let dictationStatsStore: DictationStatsStore
    let memoryStore: MemoryStore
    let memoryLoad: @Sendable (MemoryStore) -> MemoryLoad
    let memoryWrite: @Sendable (MemoryStore, MemoryWrite) throws -> Void
    let memoryClear: @Sendable (MemoryStore) throws -> Void
    /// Reads the notes under `agents/`; runs off the main actor.
    let memoryAgentNotesLoad: @Sendable (MemoryStore) -> [AgentNote]
    /// Writes the agent skill for an install press; the harness passes a no-op
    /// so no scene or flow writes into a memory folder.
    let memorySkillWrite: @Sendable (MemoryStore) throws -> Void
    /// Labels memory entries; `NoEntryOrganizing` unless the app wires the
    /// TypeSafe client, so no test or fixture can reach the network.
    let organizer: EntryOrganizing
    /// Where the TypeSafe key comes from; read before any labelling starts.
    let typeSafeKeys: TypeSafeKeySource
    let audioMuter: SystemAudioMuting
    let sessionCues: SessionCuePlaying
    let agentSessions: AgentSessionResolving
    let agentSessionReader: AgentSessionReading
    /// Reads the local agents' own prompt logs for Link Earlier Dictations;
    /// `NoAgentPromptEvidenceReading` unless the app wires the real reader, so
    /// no test or fixture reads `~/.omp` or `~/.claude`.
    let promptEvidence: AgentPromptEvidenceReading
    /// Each binding task in flight, keyed by the History row or the note it
    /// links; see `startAgentSessionBinding` and `startNoteSessionLink`. The
    /// identity guards removal against a newer owner.
    @ObservationIgnored
    var agentBindingTasks: [UUID: (identity: UUID, task: Task<Void, Never>)] = [:]
    /// The agent-session refresh pass in flight; see `refreshAgentSessions()`.
    @ObservationIgnored
    var agentRefreshTask: Task<Void, Never>?
    /// A refresh was asked for while one was in flight; it runs when that one lands.
    @ObservationIgnored
    var agentRefreshRerunRequested = false
    /// The Link Earlier Dictations run in flight, or the last one finished;
    /// nil before any and after the run's rows were forgotten. See
    /// `linkEarlierDictations()`.
    public internal(set) var linkEarlierRun: LinkEarlierRun?
    /// The Link Earlier Dictations task in flight. The identity keeps a
    /// cancelled run that is still draining from landing over a newer one.
    @ObservationIgnored
    var linkEarlierTask: (identity: UUID, task: Task<Void, Never>)?
    /// Each per-entry labelling task in flight, keyed by the memory entry it
    /// labels; see `organizeNewMemoryEntry(_:)`. The identity guards removal
    /// against a newer owner.
    @ObservationIgnored
    var organizerTasks: [UUID: (identity: UUID, task: Task<Void, Never>)] = [:]
    /// The Sort Entries run in flight; see `sortEntries()`. The identity keeps
    /// a cancelled run that is still draining from publishing over a newer one.
    @ObservationIgnored
    var organizerRunTask: (identity: UUID, task: Task<Void, Never>)?
    /// The agent-notes load in flight; see `refreshAgentNotes()`.
    @ObservationIgnored
    var agentNotesTask: Task<Void, Never>?
    /// A load was asked for while one was in flight; it runs when that one lands.
    @ObservationIgnored
    var agentNotesRerunRequested = false
    let temporaryAudioRemover: @Sendable (URL) throws -> Void
    let runtime: DictationRuntime
    private let activeASRBackend: String
    var inputMeteringTask: Task<Void, Never>?
    /// The setup's microphone check, while it holds the recorder; see `startMicrophoneCheck()`.
    /// The identity keeps a check that is still letting go from speaking for a newer one.
    @ObservationIgnored
    var microphoneCheck: (identity: UUID, task: Task<Void, Never>)?
    private var processingTask: Task<Void, Never>?
    private var processingTaskIdentity: UUID?
    var suggestionTask: Task<Void, Never>?
    /// The vocabulary-dependent engine reused while snapshot canonicals stay unchanged.
    @ObservationIgnored
    var cachedVocabularyRepairEngine: CachedVocabularyRepairEngine?
    private var backendHealthTask: Task<Void, Never>?
    /// Repoll chain that runs only while the backend is downloading or warming.
    private var backendAcquisitionPollTask: Task<Void, Never>?
    /// Guards refreshBackendHealth against duplicate sidecar probes: skip a
    /// fresh probe while one is in flight or within backendHealthTTL of the
    /// last completion. Settings probes from `onAppear` on every entry and the
    /// menu probes when it opens, so bare switches would otherwise fan out dupes.
    private var backendHealthProbeInFlight = false
    /// True from a Try Again until its sidecar has been replaced; see `retryModelAcquisition()`.
    private var isRetryingModelAcquisition = false
    /// True from a Try Again until a health answer arrives; see `modelReadinessRefusal`.
    private var isAwaitingRetriedModel = false
    /// How many more silent answers after a Try Again earn another probe; see
    /// `scheduleAcquisitionRepollIfNeeded(_:)`.
    private var silentRetryPollsLeft = 0
    /// Ten seconds of polling, against a gap that lasts as long as a thread takes to start.
    static let silentRetryPollLimit = 5
    private var backendHealthLastRefresh: Date?
    private let backendHealthTTL: TimeInterval = 5
    /// Generation counters for async work a newer request supersedes. One
    /// primitive with named scopes, so every guard on the stop path compares a
    /// token against its own scope rather than a hand-compared `Int`.
    var generations = AsyncGenerationGate()
    var isPreparingForTermination = false
    /// FIFO tail for complete recent-session snapshots. Each detached element
    /// contains its own failure so one bad write cannot poison later work.
    var recentSessionPersistenceTail: Task<Bool, Never>?
    private var isCancellingRecording = false
    /// FIFO chain for muter operations; see enqueueMuteOperation.
    var muteOperationChain: Task<Void, Never>?
    /// The in-flight mute decision for the newest recording session; the stop
    /// path awaits it so session metadata records the true muted state.
    var pendingMuteResult: Task<Bool, Never>?
    /// This session's single system-audio restore, created by whichever path
    /// claims it first. Every later caller awaits *this* task rather than
    /// starting another.
    ///
    /// A bare Boolean is not enough. It would let a terminating path observe
    /// "already claimed" and return while a cancel's restore was still in
    /// flight, and `applicationShouldTerminate` calls `Darwin.exit` the moment
    /// `prepareForTermination()` returns — leaving the user's audio muted until
    /// the next launch recovered durable ownership.
    ///
    /// Also deliberately not keyed on `isSystemAudioMuted`: that is published UI
    /// state, set only after the mute task resolves, so during the window where
    /// the device is already muted but the flag has not been published a
    /// guard on it skipped the restore entirely.
    var systemAudioRestore: Task<Void, Never>?

    public init(
        recorder: AudioRecording,
        asr: ASRClienting,
        tracker: TargetTracking,
        inserter: TextInserting,
        permissions: PermissionsChecking,
        hotkey: HotkeyBinding,
        settings: VoiceCore.Settings = VoiceCore.Settings(),
        activeASRBackend: String? = nil,
        settingsStore: SettingsStore = SettingsStore(),
        recentSessionStore: RecentSessionStore = RecentSessionStore(),
        dictationStatsStore: DictationStatsStore = DictationStatsStore(),
        // Nil derives the folder from History's own directory, so a test or
        // fixture that isolates History isolates memory with it.
        memoryStore: MemoryStore? = nil,
        memoryLoad: @escaping @Sendable (MemoryStore) -> MemoryLoad = { $0.load() },
        memoryWrite: @escaping @Sendable (MemoryStore, MemoryWrite) throws -> Void = { try $0.apply($1) },
        memoryClear: @escaping @Sendable (MemoryStore) throws -> Void = { try $0.clear() },
        // Default reads the folder's `pages-format`; a fixture that states its
        // memory reports the current stamp so launch rebuilds nothing.
        memoryPagesFormat: @escaping @Sendable (MemoryStore) -> String? = { $0.pagesFormat() },
        memorySkillWrite: @escaping @Sendable (MemoryStore) throws -> Void = { try $0.writeAgentSkill() },
        memoryAgentNotesLoad: @escaping @Sendable (MemoryStore) -> [AgentNote] = { $0.loadAgentNotes() },
        organizer: EntryOrganizing = NoEntryOrganizing(),
        // Nil reads the environment, then `typesafe.key` beside History, so a
        // test or fixture that isolates History isolates the key file too.
        typeSafeKeys: TypeSafeKeySource? = nil,
        recentSessionSnapshotSave: @escaping @Sendable (RecentSessionStore, [RecentSession]) throws -> Void = {
            store, sessions in
            try store.save(sessions)
        },
        audioMuter: SystemAudioMuting = NoOpSystemAudioMuter(),
        sessionCues: SessionCuePlaying = NoOpSessionCuePlayer(),
        agentSessions: AgentSessionResolving = NoAgentSessionResolving(),
        agentSessionReader: AgentSessionReading = NoAgentSessionReading(),
        promptEvidence: AgentPromptEvidenceReading = NoAgentPromptEvidenceReading(),
        polisher: (any TranscriptPolishing)? = nil,
        temporaryAudioRemover: @escaping @Sendable (URL) throws -> Void = { url in
            try FileManager.default.removeItem(at: url)
        },
        runtimeOverride: DictationRuntime? = nil
    ) {
        self.recorder = recorder
        self.asr = asr
        self.polisher = polisher
        self.tracker = tracker
        self.inserter = inserter
        self.permissions = permissions
        self.hotkey = hotkey
        self.settings = settings
        self.activeASRBackend = activeASRBackend ?? settings.asrBackend
        self.settingsStore = settingsStore
        self.recentSessionStore = recentSessionStore
        self.recentSessionSnapshotSave = recentSessionSnapshotSave
        self.dictationStatsStore = dictationStatsStore
        let supportDirectory = recentSessionStore.url.deletingLastPathComponent()
        let resolvedMemoryStore =
            memoryStore ?? MemoryStore(root: supportDirectory.appendingPathComponent("memory", isDirectory: true))
        self.memoryStore = resolvedMemoryStore
        self.memoryLoad = memoryLoad
        self.memoryWrite = memoryWrite
        self.memoryClear = memoryClear
        self.memoryAgentNotesLoad = memoryAgentNotesLoad
        self.memorySkillWrite = memorySkillWrite
        self.organizer = organizer
        self.typeSafeKeys =
            typeSafeKeys
            ?? TypeSafeKeySource(
                environment: ProcessInfo.processInfo.environment,
                keyFile: supportDirectory.appendingPathComponent("typesafe.key")
            )
        self.audioMuter = audioMuter
        self.sessionCues = sessionCues
        self.agentSessions = agentSessions
        self.agentSessionReader = agentSessionReader
        self.promptEvidence = promptEvidence
        self.temporaryAudioRemover = temporaryAudioRemover
        self.runtime = runtimeOverride ?? .live
        // Three durable records, each moved aside rather than overwritten when
        // it cannot be read: the next snapshot would otherwise replace it with
        // empty state and destroy whatever was still recoverable. `errorMessage`
        // is set below, after the hotkey wiring, because the property is only
        // meaningful once the coordinator exists.
        var loadFailure: String?
        do {
            self.recentSessions = try recentSessionStore.load()
        } catch {
            self.recentSessions = []
            let moved = quarantineUnreadableVoiceourState(at: recentSessionStore.url)
            loadFailure =
                moved.map { "Dictation history could not be read — kept as \($0.lastPathComponent)." }
                ?? "Dictation history could not be read and could not be set aside."
        }
        let statsFileExisted = FileManager.default.fileExists(atPath: dictationStatsStore.url.path)
        do {
            self.dictationStats = try dictationStatsStore.load()
        } catch {
            self.dictationStats = DictationStatsLedger()
            let moved = quarantineUnreadableVoiceourState(at: dictationStatsStore.url)
            // Never overwrite a history quarantine already reported above: two
            // corrupt files is one launch, one line, and the transcripts are the
            // loss worth naming.
            loadFailure =
                loadFailure
                ?? moved.map { "Dictation stats could not be read — kept as \($0.lastPathComponent)." }
                ?? "Dictation stats could not be read and could not be set aside."
        }
        // Memory loads whether or not new dictations fold into it: what the
        // folder holds is the user's and always shows. An absent folder is an
        // empty load and creates nothing. An unreadable file is moved aside so
        // no later write can mistake its absence from memory for a deletion.
        let memory = memoryLoad(resolvedMemoryStore)
        self.memoryEntries = memory.entries
        self.memoryTopics = memory.topics
        for unreadable in memory.unreadable {
            let moved = quarantineUnreadableVoiceourState(at: unreadable)
            loadFailure =
                loadFailure
                ?? moved.map { "Memory could not be read — kept as \($0.lastPathComponent)." }
                ?? "Memory could not be read and could not be set aside."
        }
        // Pages of an older format or another zone are rebuilt once, as the
        // tail's first element, so the launch never waits for them and every
        // later diff starts from pages this build wrote.
        enqueueMemoryPagesRebuild(pagesFormat: memoryPagesFormat, sweep: memory.unreadable.isEmpty)
        // One-time migration: durable state of two deleted subsystems. Left on
        // disk, the retired `dictation-stats.json` is a per-day, per-app record
        // of every dictation — with transcript quotes in it — that no surface can
        // show or clear, and `omp-rpc/` is a credential-adjacent home directory
        // for a refiner subprocess this build never spawns. The lifetime ledger
        // this build keeps is a different, smaller file (see
        // `DictationStatsStore`), so this sweep stays. Removal is best-effort and
        // silent: neither is load-bearing, and a failure must not cost a launch.
        for retired in ["dictation-stats.json", "omp-rpc"] {
            try? FileManager.default.removeItem(at: supportDirectory.appendingPathComponent(retired))
        }
        self.hotkey.onToggle { [weak self] in
            Task { @MainActor in self?.hotkeyTapped() }
        }
        self.hotkey.onCancel { [weak self] in
            Task { @MainActor in
                // The armed flag is a cached mirror of `state`; re-check it here so a
                // session that ended between the keypress and this hop is not "cancelled"
                // from idle, which would flash a spurious Cancelled state.
                guard let self, self.state.isActive else { return }
                self.cancel()
            }
        }
        self.errorMessage = loadFailure
        // First launch with a ledger: seed it from the transcripts still on
        // disk, so a reader who has been dictating for months does not open Home
        // to a zero. The journal is capped at 500 rows, so this recovers a
        // partial history and every dictation after it is counted exactly once.
        if !statsFileExisted {
            backfillDictationStats()
        } else if dictationStats.totalSessions > 0 && dictationStats.apps.isEmpty {
            // A ledger written before per-app tallies existed. Seed just the app
            // buckets from the transcripts still on disk; the totals in the file
            // already counted these sessions. `totalSessions > 0` keeps the
            // quarantine path above — which deliberately does not backfill
            // totals — from ranking apps against zeroed tiles.
            backfillAppStats()
        }
        // The persisted microphone choice reaches the recorder here, so the very
        // first recording honors it; `selectMicrophone` keeps it current after.
        recorder.setPreferredCaptureDevice(uid: settings.preferredMicrophoneUID)
        refreshTarget()
        if owesSetup {
            setup = ConsoleSetupFlow(declinedPasting: settings.hasDeclinedPasting)
            // This launch opens the console on it.
            isSetupOnScreen = true
        }
        // Said outright, because an initializer's own assignments need not reach the observers.
        updateAccessAsking()
    }

    public var activeBackend: String { activeASRBackend }

    /// The weights the running sidecar loads: the active backend's own artifact. Nil for the
    /// fake backend and for an id no descriptor claims. Every size and identity readout reads this.
    public var activeModelArtifact: ASRModelArtifact? {
        ASRBackendRegistry.builtIn.descriptor(for: activeASRBackend)?.modelArtifact
    }

    /// True while this install still owes its reader the first-run guidance: the
    /// card Home shows above its figures, and the launch that opens the console on
    /// it. Derived, never stored, so the two durable records the rule reads stay the
    /// only state involved.
    public var owesFirstRunGuidance: Bool {
        DictationPolicy.owesFirstRunGuidance(
            hasCompletedFirstRun: settings.hasCompletedFirstRun,
            journaledSessions: recentSessions.count,
            ledgerSessions: dictationStats.totalSessions
        )
    }

    /// Retires the first-run guidance on the first dictation that produced a
    /// transcript and reached delivery.
    ///
    /// Called from the stop pipeline beside the two durable records, but
    /// deliberately *outside* the branch that writes them: a secure delivery target
    /// reaches neither the journal nor the ledger, and a reader whose first
    /// dictation landed in a password field has still learned the gesture. Retiring
    /// only where the ledger is folded would leave the card explaining a gesture the
    /// reader had already used.
    ///
    /// A refused start, a cancel and a failed decode never arrive here at all —
    /// none of them reaches this point in `processStop` — so the flag means what it
    /// says. Idempotent and quiet: a second dictation pays for no settings write.
    func completeFirstRun() {
        guard !settings.hasCompletedFirstRun else { return }
        settings.hasCompletedFirstRun = true
        saveSettings()
    }

    /// True while the console should open on the guided setup by itself: an install that
    /// still owes first-run guidance and has neither finished nor skipped the setup.
    var owesSetup: Bool {
        owesFirstRunGuidance && !settings.hasFinishedSetup
    }

    /// Shows the setup from its first step, for a reader who asks for it again.
    func openSetup() {
        setup = ConsoleSetupFlow(declinedPasting: settings.hasDeclinedPasting)
        isSetupOnScreen = true
    }

    /// The console shows the setup, whether it was just made or waited for the window.
    func setupDidAppear() {
        isSetupOnScreen = true
    }

    /// Finishes or skips the setup: the console returns to its tabs and never opens on the
    /// setup by itself again.
    func finishSetup() {
        permissionGuide?.end()
        stopMicrophoneCheck()
        setup = nil
        guard !settings.hasFinishedSetup else { return }
        settings.hasFinishedSetup = true
        saveSettings()
    }

    /// The console closed. A setup that is still owed waits at its step for the next opening;
    /// one the reader reopened, or already dictated through, has nothing left to insist on.
    func consoleDidClose() {
        permissionGuide?.end()
        stopMicrophoneCheck()
        isSetupOnScreen = false
        if !owesSetup {
            setup = nil
        }
    }

    /// The reader answered Not Now, on the setup or on the guide beside System Settings. Kept
    /// across launches, so nothing makes macOS ask them again until they ask Voiceour to.
    func declinePasting() {
        permissionGuide?.end()
        setup?.declinedPasting = true
        rememberPastingAnswer(declined: true)
    }

    func rememberPastingAnswer(declined: Bool) {
        guard settings.hasDeclinedPasting != declined else { return }
        settings.hasDeclinedPasting = declined
        updateAccessAsking()
        saveSettings()
    }

    /// The setup asks for the paste access itself, so while the reader is looking at it nothing
    /// else does.
    private func updateAccessAsking() {
        hotkey.setMayAskForAccess(!(setup != nil && isSetupOnScreen) && !settings.hasDeclinedPasting)
    }

    /// The Fn/Globe tap. The setup's key step takes it while it is on screen, so the tap that
    /// proves the key works records nothing.
    private func hotkeyTapped() {
        if let setup, setup.isListeningForKey {
            setup.keyWasHeard()
        } else {
            toggle()
        }
    }

    /// Fraction of the pinned model this backend has downloaded, or nil when no
    /// acquisition is in flight. Read by the menu as well as the console: a 1.26 GB
    /// download that is only visible on one settings tab looks like a hung app.
    public var modelDownloadFraction: Double? {
        backendHealth?.downloadFraction
    }

    /// True while the backend is loading the model and compiling pipelines.
    public var isBackendWarming: Bool {
        backendHealth?.warming == true
    }

    /// Why the backend cannot serve dictation, in the user's terms, or nil when it
    /// can. Fed by the health probe and by `warmUp()`, whose failure has nowhere
    /// else to surface: a download that cannot start would otherwise leave the app
    /// looking idle while every dictation failed with a raw code.
    public internal(set) var acquisitionFailure: UserFacingDictationFailure?

    /// Why a session started right now could not be transcribed, or nil when it could.
    ///
    /// A tap during the first run's download used to enter `recording`: the overlay said
    /// WARMING, the reader spoke a whole sentence, and only the *second* tap — the stop —
    /// reached the sidecar and came back `model_not_installed`. The utterance was gone.
    /// Refusing before `recording` costs a tap and saves an utterance.
    ///
    /// Only the artifact's absence refuses, which is what `cacheOk` reports. A backend
    /// that has the weights on disk and is warming a context is 2-3 s from ready and the
    /// decode already waits for it, so refusing that would be the regression this avoids.
    /// Health that has never resolved is not evidence either: nothing has been measured,
    /// and the sidecar stays the authority on its own readiness. After a Try Again it is:
    /// the failure that led there is the last thing known about the model, so a tap is
    /// refused until a health answer says otherwise. A probe that fails is not an answer.
    var modelReadinessRefusal: UserFacingDictationFailure? {
        guard isAwaitingRetriedModel || backendHealth?.cacheOk == false else { return nil }
        // One vocabulary across every surface: while an acquisition failure stands, the
        // refusal repeats it rather than demoting DOWNLOAD FAILED to "not finished yet".
        if let acquisitionFailure { return acquisitionFailure }
        guard !isAwaitingRetriedModel else { return .engineStarting }
        return UserFacingDictationFailure(
            code: .modelNotInstalled,
            detail: nil,
            acquisitionFraction: backendHealth?.downloadFraction
        )
    }

    /// Starts the model acquisition the first dictation would otherwise wait for,
    /// and keeps the readout moving while it runs.
    public func warmUpBackend() {
        let asr = asr
        Task { [weak self] in
            await asr.warmUp()
            await MainActor.run {
                guard let self else { return }
                // `warmUp` cannot throw through the port, so its outcome is read from
                // the health probe that follows it.
                self.refreshBackendHealth(force: true)
            }
        }
    }

    /// Tries a failed model acquisition again, which neither a health probe nor `warmUp()` does:
    /// the first only asks, and the second leaves a live sidecar as it is.
    ///
    /// Whatever speaks for the old attempt goes first. A probe or repoll still in flight would
    /// fail with the sidecar it asked and publish that over the new attempt, and the health it
    /// left would keep the old verdict on screen. The readout says CHECKING until the probe that
    /// follows, whose repoll chain then shows the download moving or publishes the new failure.
    func retryModelAcquisition() {
        guard !state.isActive, !isProcessingInFlight, !isPreparingForTermination, !isRetryingModelAcquisition
        else { return }
        isRetryingModelAcquisition = true
        isAwaitingRetriedModel = true
        silentRetryPollsLeft = Self.silentRetryPollLimit
        backendHealthTask?.cancel()
        backendHealthTask = nil
        backendHealthProbeInFlight = false
        backendAcquisitionPollTask?.cancel()
        backendAcquisitionPollTask = nil
        // A dictation lost to the model or the engine was lost to the ones being replaced.
        if wasRefusedForModel || lastFailure?.destination == .voiceSettings { forgetLastTake() }
        acquisitionFailure = nil
        backendHealth = nil
        backendHealthError = nil
        let asr = asr
        Task { [weak self] in
            await asr.retryAcquisition()
            guard let self else { return }
            self.isRetryingModelAcquisition = false
            self.refreshBackendHealth(force: true)
        }
    }

    /// The menu's Try Again. Warming up leaves a live sidecar as it is, and that sidecar never
    /// repeats an acquisition, so a missing model that nothing is fetching takes the full retry,
    /// and so does a dictation lost to the model or the engine, whose report goes with them.
    func tryModelAgain() {
        let isLost =
            acquisitionFailure != nil || modelReadinessRefusal != nil || lastFailure?.destination == .voiceSettings
        if isLost, !isAcquiringModel {
            retryModelAcquisition()
        } else {
            warmUpBackend()
        }
    }

    private var isAcquiringModel: Bool { modelDownloadFraction != nil || isBackendWarming }

    /// Withdraws the reason a tap was refused for the missing model, once the model's own state
    /// can speak for itself.
    ///
    /// The refusal sits in `lastFailure`, which the menu and the setup's practice step read ahead
    /// of that state, and otherwise only the next tap clears it: "still downloading — 43% done"
    /// would stand over a moving download, over one that failed, and over a model that is ready.
    /// Where nothing else would be said (no model, no progress and no failure) a reason stays, and
    /// it is the one that holds now: "starting again" is over once the engine has answered.
    private func dropModelRefusal() {
        guard wasRefusedForModel, state == .idle else { return }
        if let refusal = modelReadinessRefusal, acquisitionFailure == nil, !isAcquiringModel {
            lastFailure = refusal
            errorMessage = refusal.cause
        } else {
            forgetLastTake()
        }
    }

    /// Takes the last take's failure, or its lack of words, off every surface.
    func forgetLastTake() {
        guard !state.isActive else { return }
        if errorMessage == lastFailure?.cause { errorMessage = nil }
        lastFailure = nil
        lastTakeWasEmpty = false
        wasRefusedForModel = false
        if case .error = state { state = .idle }
    }

    enum AcquisitionChange: Equatable {
        case none
        /// The sidecar named its own unresolved acquisition failure.
        case reported(code: ASRErrorCode, detail: String?)
        /// Acquisition was running and stopped without producing a cache.
        case downloadFailed(detail: String?)
        /// The sidecar did not answer at all and no cached model exists.
        case unreachable(detail: String?)
        case cleared
    }

    /// Pure so the rules are testable without a sidecar.
    ///
    /// `health.lastAcquisitionError` is the sidecar's own verdict and outranks every
    /// inference below it: the backend caught the error, so believing it is strictly
    /// better than reading a transition. It is also the only thing that can see an
    /// acquisition that failed *before the first probe* — a refusal such as
    /// `insufficient_disk_space` fails in microseconds, leaving no "was acquiring"
    /// edge to infer from and `previous == nil` when the answer arrives.
    ///
    /// An acquisition in flight still outranks the latch, because the latch holds the
    /// *last* failure and a running retry has not failed yet. Below that the original
    /// inference stands for a sidecar that reports nothing: `warmUp` resets
    /// `downloadFraction` and `warming` in a `defer`, so a failed download is the
    /// transition "was acquiring, now neither, cache still absent". A probe that never
    /// answered is a different fault — nothing was downloading, the engine is simply
    /// not there — and must not read as a failed download.
    static func acquisitionTransition(
        previous: ASRBackendHealth?,
        current: ASRBackendHealth?,
        transportError: String?
    ) -> AcquisitionChange {
        if let current {
            if current.downloadFraction != nil || current.warming == true { return .cleared }
            if let reported = current.lastAcquisitionError {
                return .reported(code: reported.code, detail: reported.detail)
            }
            if current.cacheOk { return .cleared }
            let wasAcquiring = previous?.downloadFraction != nil || previous?.warming == true
            if wasAcquiring { return .downloadFailed(detail: nil) }
            return .none
        }
        // Transport failure: only a fault when the model is not already on disk.
        if let transportError, previous?.cacheOk != true {
            return .unreachable(detail: transportError)
        }
        return .none
    }

    /// One mapping from transition to published failure, shared by both probe
    /// completions, and one vocabulary: every case resolves through the single
    /// code-to-sentence table. `.unreachable` reuses the wire's `backend_unavailable`
    /// row so Settings, the menu and the diagnostics report all say ENGINE OFFLINE
    /// rather than blaming a download that never ran, and `.downloadFailed` — the
    /// inference, for a sidecar that names nothing — reuses `model_download_failed`,
    /// which is what a sidecar that does name it reports.
    private func applyAcquisitionTransition(_ change: AcquisitionChange) {
        switch change {
        case .reported(let code, let detail):
            acquisitionFailure = UserFacingDictationFailure(code: code, detail: detail)
        case .downloadFailed(let detail):
            acquisitionFailure = UserFacingDictationFailure(code: .modelDownloadFailed, detail: detail)
        case .unreachable(let detail):
            acquisitionFailure = UserFacingDictationFailure(code: .backendUnavailable, detail: detail)
        case .cleared:
            acquisitionFailure = nil
        case .none:
            break
        }
    }

    public func refreshBackendHealth(timeoutMs: Int = 3_000, force: Bool = false) {
        // Collapse duplicate probes: `onAppear` fires this on every entry to the
        // Settings tab, and the menu fires it when it opens. Skip while a probe is
        // in flight, or if the last completion (success or failure) landed within
        // the TTL. `force` is the acquisition repoll, whose whole job is to beat it.
        // A retry holds every probe back until it sends its own: one that reached the
        // sidecar being replaced would report that sidecar's end as the engine's.
        if backendHealthProbeInFlight || isRetryingModelAcquisition { return }
        if !force, let last = backendHealthLastRefresh,
            runtime.now().timeIntervalSince(last) < backendHealthTTL
        {
            return
        }
        backendHealthProbeInFlight = true
        backendHealthTask?.cancel()
        backendHealthError = nil
        let asr = asr
        backendHealthTask = Task { [weak self] in
            do {
                let health = try await asr.health(timeoutMs: timeoutMs)
                guard !Task.isCancelled else { return }
                await MainActor.run {
                    guard !Task.isCancelled else { return }
                    let previous = self?.backendHealth
                    self?.backendHealth = health
                    self?.isAwaitingRetriedModel = false
                    self?.backendHealthError = nil
                    self?.backendHealthLastRefresh = self?.runtime.now()
                    self?.backendHealthProbeInFlight = false
                    self?.applyAcquisitionTransition(
                        Self.acquisitionTransition(previous: previous, current: health, transportError: nil)
                    )
                    self?.dropModelRefusal()
                    self?.scheduleAcquisitionRepollIfNeeded(health)
                }
            } catch {
                guard !Task.isCancelled else { return }
                await MainActor.run {
                    guard !Task.isCancelled else { return }
                    let previous = self?.backendHealth
                    self?.backendHealth = nil
                    self?.backendHealthError = String(describing: error)
                    self?.backendHealthLastRefresh = self?.runtime.now()
                    self?.backendHealthProbeInFlight = false
                    self?.applyAcquisitionTransition(
                        Self.acquisitionTransition(
                            previous: previous, current: nil, transportError: String(describing: error)
                        )
                    )
                    self?.dropModelRefusal()
                    self?.backendAcquisitionPollTask?.cancel()
                    self?.backendAcquisitionPollTask = nil
                }
            }
        }
    }

    /// Keeps the readiness readout moving while the backend downloads or warms.
    ///
    /// A percentage that only advances when the user re-enters the Settings tab is not progress
    /// reporting. The chain stops on its own the moment neither condition holds, so a resting
    /// backend costs nothing.
    ///
    /// After a Try Again it also outlasts silence. The new sidecar can answer before its preload
    /// thread has begun, with no model, no progress and no failure; stopping there would leave
    /// MODEL NEEDED over a download that is running. Bounded, because a sidecar that never says
    /// more would otherwise be polled for as long as the app runs.
    private func scheduleAcquisitionRepollIfNeeded(_ health: ASRBackendHealth) {
        let isAcquiring = health.downloadFraction != nil || health.warming == true
        let isSilent = !isAcquiring && !health.cacheOk && health.lastAcquisitionError == nil
        guard isAcquiring || (isSilent && silentRetryPollsLeft > 0) else {
            silentRetryPollsLeft = 0
            backendAcquisitionPollTask?.cancel()
            backendAcquisitionPollTask = nil
            return
        }
        silentRetryPollsLeft = isSilent ? silentRetryPollsLeft - 1 : 0
        guard backendAcquisitionPollTask == nil else { return }
        let runtime = runtime
        backendAcquisitionPollTask = Task { [weak self] in
            // The injectable runtime sleep, never a raw Task.sleep: the flow harness pins it.
            try? await runtime.sleep(2_000_000_000)
            await MainActor.run {
                guard let self, !Task.isCancelled else { return }
                self.backendAcquisitionPollTask = nil
                self.refreshBackendHealth(force: true)
            }
        }
    }

    public static func live() -> DictationCoordinator {
        Task.detached(priority: .utility) {
            RecordingScavenger.sweep(directory: CaptureTemporaryFile.directory)
            // Gigabytes of retired recognizer weights; off-main so a slow volume never
            // delays launch.
            RetiredModelCacheSweep.sweep()
        }

        let store = SettingsStore()
        // A settings file that cannot be decoded is moved aside rather than
        // silently replaced: it holds the user's glossary, and the first
        // `saveSettings()` after this would overwrite it with defaults.
        var settingsFailure: String?
        var settings: VoiceCore.Settings
        do {
            settings = try store.load()
        } catch {
            settings = VoiceCore.Settings()
            let moved = quarantineUnreadableVoiceourState(at: store.url)
            settingsFailure =
                moved.map {
                    "Settings could not be read — reset to defaults, old file kept as \($0.lastPathComponent)."
                }
                ?? "Settings could not be read — reset to defaults."
        }
        let launchOptions = VoiceCore.LaunchOptions(arguments: CommandLine.arguments.dropFirst())
        let env = ProcessInfo.processInfo.environment

        let registry = ASRBackendRegistry.builtIn
        let backend = VoiceCore.LaunchOptions.resolvedBackend(
            launchArgument: launchOptions.asrBackend,
            environment: env["VOICEOUR_ASR_BACKEND"],
            persisted: settings.asrBackend,
            validBackendIDs: registry.backendIDs,
            allowsDevBackend: LaunchOptions.showsDebugPanes,
            defaultBackend: registry.defaultDescriptor.id
        )
        settings.asrBackend = backend

        let permissions = SystemPermissions()
        let tracker = WorkspaceTargetTracker()
        let components = registry.liveComponents(
            for: backend,
            context: ASRBackendContext(sidecarExecutableURL: ASRBackendContext.siblingSidecarURL())
        )
        let recorder = components.recorder
        let asr = components.client
        let inserter = PasteboardInserter(permissions: permissions, tracker: tracker)
        let audioMuter: SystemAudioMuting =
            components.usesSystemAudioMuter
            ? SystemAudioMuter()
            : NoOpSystemAudioMuter()
        let sessionCues = SessionCuePlayer()
        // One key source for the coordinator and the client, so the key Settings
        // saves is the key the next request sends. `typesafe.key` sits beside
        // `settings.json` in the support directory.
        let typeSafeKeys = TypeSafeKeySource(environment: env)
        let coordinator = DictationCoordinator(
            recorder: recorder,
            asr: asr,
            tracker: tracker,
            inserter: inserter,
            permissions: permissions,
            hotkey: KeyboardShortcutsBinder(),
            settings: settings,
            activeASRBackend: backend,
            settingsStore: store,
            organizer: TypeSafeOrganizer(key: { typeSafeKeys.key() }),
            typeSafeKeys: typeSafeKeys,
            audioMuter: audioMuter,
            sessionCues: sessionCues,
            agentSessions: LiveAgentSessionResolver(homeDirectory: FileManager.default.homeDirectoryForCurrentUser),
            agentSessionReader: AgentSessionFileReader(homeDirectory: FileManager.default.homeDirectoryForCurrentUser),
            promptEvidence: AgentPromptEvidenceReader(homeDirectory: FileManager.default.homeDirectoryForCurrentUser),
            polisher: env["VOICEOUR_POLISH_MODEL"]?.isEmpty == false ? asr as? any TranscriptPolishing : nil
        )
        if let settingsFailure {
            coordinator.errorMessage = settingsFailure
        }
        // Acquisition starts at launch and reports through the coordinator, so the
        // menu can show a first run's download instead of failing every dictation
        // with a raw `model_not_installed` while it runs.
        coordinator.warmUpBackend()
        // Same reason, for sound: the process's first audio start costs an order of
        // magnitude more than every later one, and the start cue has 140 ms before
        // the muter ducks the device. Paid here rather than on the first dictation.
        Task { await sessionCues.warmUp() }
        return coordinator
    }

    public func toggle() {
        switch state {
        case .idle, .pasteAttempted, .copiedOnly, .insertFailed, .noteSaved, .error, .cancelled:
            start()
        case .recording:
            stopAndProcess()
        case .finalizingAudio, .transcribing, .cleaning, .readyToInsert:
            return
        default:
            cancel()
        }
    }

    /// Starts a session whose words go where `intent` says: delivered to the
    /// focused target, or saved to memory as a note. The hotkey, the island
    /// and the harness start with `.deliver`.
    public func start(intent: CaptureIntent = .deliver) {
        guard !isPreparingForTermination else { return }
        guard !isCancellingRecording else { return }
        // A live recording or in-flight processing owns the recorder; starting
        // over it would race the old session's stop/cleanup (the old task's
        // generation checks only cover its own pipeline, not the recorder).
        guard state != .recording, !isProcessingInFlight else { return }
        // The recorder holds one capture. A dictation outranks the setup's microphone check,
        // so the check lets go of it first.
        if let check = microphoneCheck {
            check.task.cancel()
            Task { @MainActor in
                await check.task.value
                self.start(intent: intent)
            }
            return
        }
        let generation = generations.begin(.recordingStart)
        errorMessage = nil
        lastFailure = nil
        lastTakeWasEmpty = false
        wasRefusedForModel = false
        lastOutcome = nil
        lastDeliveredRowID = nil
        lastDeliveredApp = nil
        lastDeliveredBundleID = nil
        lastSavedNoteID = nil
        lastTranscript = ""
        captureIntent = intent
        inputMeter.setLive(false)
        stopInputMetering()
        state = .checkingPermissions

        guard activeASRBackend != "fake" else {
            beginRecording(generation: generation)
            return
        }

        // Before the microphone, because a dictation the model cannot serve should
        // not also ask a fresh install for microphone access it has no use for yet.
        // A first run therefore meets one thing at a time: the download, then the
        // permission, then dictation.
        if let refusal = modelReadinessRefusal {
            failModelNotReady(refusal)
            return
        }

        switch permissions.microphone() {
        case .granted:
            beginRecording(generation: generation)
        case .denied:
            failMicrophonePermissionDenied()
        case .notDetermined:
            Task { @MainActor in
                let granted = await self.permissions.requestMicrophone()
                guard self.generations.isCurrent(generation), self.state == .checkingPermissions else { return }
                if granted {
                    self.beginRecording(generation: generation)
                } else {
                    self.failMicrophonePermissionDenied()
                }
            }
        }
    }

    /// Starts a session that saves what the user says as a note and delivers
    /// it nowhere.
    public func startNote() {
        start(intent: .note)
    }

    /// Reports a refused start and returns to idle, the same shape as a denied
    /// microphone: a precondition that was never met, so nothing was captured and
    /// nothing was lost. `.modelNotInstalled` is the code the sidecar would have
    /// answered with, and `errorMessage`/`lastFailure` outlive the reset so the menu
    /// still carries the reason after the state has gone quiet again.
    private func failModelNotReady(_ failure: UserFacingDictationFailure) {
        publishRecordingError(.modelNotInstalled, failure: failure)
        wasRefusedForModel = true
        resetToIdleWhenInactive()
        // After a Try Again only an answer ends the refusals. Its probe may have failed, and
        // nothing else asks while the menu and the console are closed.
        if isAwaitingRetriedModel { refreshBackendHealth(force: true) }
    }

    public func stopAndProcess() {
        guard state == .recording, !isProcessingInFlight else { return }
        let stopReleaseStarted = runtime.now()
        stopInputMetering()
        state = .finalizingAudio
        let generation = generations.begin(.processing)
        let identity = runtime.makeUUID()
        processingTaskIdentity = identity
        isProcessingInFlight = true
        let task = Task { [weak self] in
            guard let self else { return }
            await self.processStop(generation: generation, stopReleaseStarted: stopReleaseStarted)
            guard self.processingTaskIdentity == identity else { return }
            self.processingTask = nil
            self.processingTaskIdentity = nil
            self.isProcessingInFlight = false
        }
        processingTask = task
    }

    @MainActor
    private func cancelActiveWork() {
        generations.invalidate(.processing)
        generations.invalidate(.recordingStart)
        processingTask?.cancel()
        suggestionTask?.cancel()
        suggestionTask = nil
        backendHealthTask?.cancel()
        backendHealthTask = nil
        backendAcquisitionPollTask?.cancel()
        backendAcquisitionPollTask = nil
        backendHealthProbeInFlight = false
        stopInputMetering()
        state = .cancelled
        refreshTarget()
    }

    public func cancel() {
        // Exactly one owner of the discard per session. While recording, this path
        // owns the recorder: no processing task exists yet. From .finalizingAudio
        // onward the pipeline owns it — `cancelActiveWork` cancels the processing
        // task, and the pipeline's cancellation/catch path discards. Both
        // discarding raced each other: the pipeline's `recorder.stop()` could
        // return the WAV that this path had already deleted.
        let ownsRecorder = state == .recording
        // Captured before `cancelActiveWork` publishes `.cancelled`: only a
        // session that was actually in flight was discarded, and Escape reaching
        // an idle coordinator must not announce a cancel that cancelled nothing.
        let discardedASession = state.isActive
        cancelActiveWork()

        if ownsRecorder {
            isCancellingRecording = true
            let recorder = recorder
            Task { @MainActor in
                await recorder.discardRecording()
                await self.restoreSystemAudioIfNeeded()
                self.isCancellingRecording = false
                // After the restore, never at the tap: the muter lifts the hardware
                // mute and only then ramps the volume back, so a cue played here
                // is heard at the user's own volume rather than swelling in.
                if discardedASession {
                    self.playListeningCancelledCue()
                }
                self.resetToIdleWhenInactive()
            }
        } else {
            Task { @MainActor in
                await self.restoreSystemAudioIfNeeded()
                if discardedASession {
                    self.playListeningCancelledCue()
                }
                self.resetToIdleWhenInactive()
            }
        }
    }

    public func prepareForTermination() async {
        // A Settings ▸ Island control can still hold a staged look at quit — a slider held
        // through ⌘Q, a colour well inside its quiet period — and the caller exits the
        // moment this returns. Committing first queues that write ahead of the persistence
        // tail the drain below captures, so it lands before exit. Restart takes this path too.
        commitIsland()
        isPreparingForTermination = true
        let shouldDiscardRecording = state == .recording || state == .finalizingAudio
        cancelActiveWork()
        permissionGuide?.end()
        // Awaited: the check removes its own temporary recording as it ends.
        stopMicrophoneCheck()
        await microphoneCheck?.task.value
        // Never awaited: a binding or refresh landing after this point writes
        // nothing, and a `tern` it spawned is terminated on cancellation.
        cancelAgentSessionWork()
        // The same for sorting: a label landing after this point writes
        // nothing, and its request is cancelled with its task.
        generations.invalidate(.organizing)
        cancelOrganizerWork()
        let persistenceDrain = recentSessionPersistenceTail

        if shouldDiscardRecording {
            isCancellingRecording = true
            await recorder.discardRecording()
            isCancellingRecording = false
        }

        await restoreSystemAudioIfNeeded()
        _ = await persistenceDrain?.value
    }

    /// Persists settings on the journal's FIFO rather than on the main actor.
    ///
    /// Every caller is a UI edit — a toggle, a slider, a taught term — and a
    /// synchronous write would put an atomic file replacement plus two `chmod`s on
    /// the keystroke path. Queued behind the same tail as history so the two
    /// durable files cannot be written out of order relative to each other, and a
    /// failure is reported instead of discarded: `try?` would make a full disk or a
    /// revoked permission look exactly like a successful save.
    public func saveSettings() {
        let store = settingsStore
        let snapshot = settings
        let previous = recentSessionPersistenceTail
        let next = Task.detached(priority: .utility) { () -> Bool in
            _ = await previous?.value
            do {
                try store.save(snapshot)
                return true
            } catch {
                return false
            }
        }
        recentSessionPersistenceTail = next
        Task { @MainActor [weak self] in
            guard await next.value == false, let self else { return }
            self.errorMessage = "Settings could not be saved."
        }
    }

    /// The Settings-tab microphone choice: persists both halves — the durable UID
    /// and the name that can still label it while unplugged — and pushes the UID
    /// to the recorder so the next recording opens the chosen device. Nil returns
    /// to automatic device choice.
    public func selectMicrophone(uid: String?, name: String?) {
        settings.preferredMicrophoneUID = uid
        settings.preferredMicrophoneName = name
        saveSettings()
        recorder.setPreferredCaptureDevice(uid: uid)
    }

    /// The island look as it stands: the draft while a Settings ▸ Island control is moving,
    /// else the committed one. The showroom renders it and a session latches it when the
    /// session begins, so a dictation started mid-drag shows exactly what the preview did.
    public var effectiveIsland: IslandAppearance {
        islandDraft ?? settings.island
    }

    /// Stages `appearance` as the island draft. Writes nothing.
    ///
    /// Snapped first, so the showroom never previews a value no control can hold. A draft
    /// equal to the committed look is dropped rather than kept: moving a control back to
    /// where it started leaves nothing pending, and nothing to write.
    public func stageIsland(_ appearance: IslandAppearance) {
        let snapped = appearance.snapped()
        islandDraft = snapped == settings.island ? nil : snapped
    }

    /// Lands the pending island draft in `settings` with one `saveSettings()` and clears it.
    ///
    /// - Returns: the committed look before and after, so the caller can register one undo
    ///   step that restores `before`; nil when nothing is pending, which writes nothing.
    @discardableResult
    public func commitIsland() -> (before: IslandAppearance, after: IslandAppearance)? {
        guard let draft = islandDraft else { return nil }
        let before = settings.island
        // Settings first, so `effectiveIsland` never reads the old look in between.
        settings.island = draft
        islandDraft = nil
        saveSettings()
        return (before: before, after: draft)
    }

    /// The one write for a term the user authored or edited by hand. The Glossary
    /// row's editor and History's Teach both land here, so a term created by
    /// either is the same record.
    ///
    /// `termId` is the caller's claim about what it showed. A non-nil id means the
    /// caller listed the whole set of spoken forms, so `spokenForms` IS the set and
    /// a form the user deleted in the editor is gone. A nil id means the caller
    /// listed nothing — History's teach names a canonical it may never have seen —
    /// so the forms are added to whatever term already holds that spelling, never
    /// substituted for its own. That distinction is the whole reason
    /// the additive branch confirms each form instead of setting the list:
    /// teaching `cube control` onto bundled `kubectl` must not delete the two
    /// surfaces kubectl ships with.
    ///
    /// An existing term keeps the provenance it already had. Teaching a surface
    /// onto a shipped term makes the *alias* the user's, not the term, and
    /// rewriting `source` here would hand the whole shipped entry to
    /// `clearLearnedVocabulary`, which would then delete a bundled default the
    /// user had only ever added a mishearing to.
    ///
    /// Suggestion-only phase: never edits text that was already inserted.
    ///
    /// One live term per spelling, ledger-wide: a rename that lands on a spelling
    /// another term already holds is refused rather than merged, because two rows
    /// with one canonical make canonicalization depend on term order and the
    /// second row is unreachable in a list that names terms by their spelling.
    ///
    /// - Returns: `false` when the canonical sanitizes to nothing, when the new
    ///   spelling already belongs to another term, or when `commitGlossary`
    ///   refuses the proposal. Nothing is written in any of the three cases. The
    ///   two refusals name themselves in `glossaryNotice`; an unusable canonical
    ///   is the caller's own empty field and sets no notice.
    @discardableResult
    public func commitTerm(
        termId: String?,
        canonical: String,
        spokenForms: [String]
    ) -> Bool {
        guard let cleanCanonical = VocabularySanitizer.sanitize(canonical) else { return false }
        let cleanForms = spokenForms.compactMap { VocabularySanitizer.sanitize($0) }
        let key = cleanCanonical.lowercased()
        var proposed = settings.glossary
        if let termId, let index = proposed.firstIndex(where: { $0.termId == termId }) {
            if let clash = proposed.first(where: {
                $0.termId != termId && $0.tombstonedAt == nil
                    && $0.canonical.lowercased() == key
            }) {
                glossaryNotice = "“\(clash.canonical)” is already a term. Open it to add a spoken form."
                return false
            }
            var term = proposed[index]
            term.canonical = cleanCanonical
            term.tombstonedAt = nil
            proposed[index] = TermMutation.settingAliases(cleanForms, on: term)
        } else if let index = proposed.firstIndex(where: { $0.canonical.lowercased() == key }) {
            var term = proposed[index]
            term.tombstonedAt = nil
            for form in cleanForms {
                term = TermMutation.confirmingAlias(form, on: term)
            }
            proposed[index] = term
        } else {
            var term = ProtectedTerm(
                canonical: cleanCanonical,
                spokenAliases: [],
                termId: makeUniqueTermId(preferred: cleanCanonical),
                source: .explicitCorrection
            )
            for form in cleanForms {
                term = TermMutation.confirmingAlias(form, on: term)
            }
            proposed.append(term)
        }
        return commitGlossary(proposed)
    }

    /// Accepts a pending suggestion: confirms the misheard surface as an alias
    /// of its term so future dictation canonicalizes it, then drops it from the
    /// pending list. Never mutates the already-inserted target text.
    public func acceptSuggestion(id: String) {
        guard let suggestion = pendingSuggestions.first(where: { $0.id == id }) else { return }
        if let index = settings.glossary.firstIndex(where: { $0.termId == suggestion.termId }) {
            var proposed = settings.glossary
            proposed[index] = TermMutation.confirmingAlias(suggestion.misheard, on: proposed[index])
            guard commitGlossary(proposed) else { return }
        }
        pendingSuggestions.removeAll { $0.id == id }
    }

    /// Commits a proposed glossary, or refuses it and says why.
    ///
    /// An alias that also names another term's canonical or alias makes
    /// canonicalization depend on term order: the same dictation would resolve
    /// differently after a reorder. The vocabulary is small and user-authored, so
    /// the whole proposal is validated rather than the one edited row — a teach can
    /// collide with a term the user forgot they had.
    @discardableResult
    func commitGlossary(_ proposed: [ProtectedTerm]) -> Bool {
        guard VocabularySanitizer.aliasesAreUnambiguous(in: proposed) else {
            glossaryNotice = "That spoken form already belongs to another term."
            return false
        }
        settings.glossary = proposed
        saveSettings()
        return true
    }

    /// Rejects a pending suggestion: records a rejected label for the surface on
    /// its term (so it is not proposed again) and drops it from the pending list.
    public func rejectSuggestion(id: String) {
        guard let suggestion = pendingSuggestions.first(where: { $0.id == id }) else { return }
        if let index = settings.glossary.firstIndex(where: { $0.termId == suggestion.termId }) {
            settings.glossary[index] = TermMutation.rejectingAlias(
                suggestion.misheard,
                on: settings.glossary[index]
            )
            saveSettings()
        }
        pendingSuggestions.removeAll { $0.id == id }
    }

    /// True when `clearLearnedVocabulary()` would change something.
    ///
    /// Derived from the clear rather than restated as a `source` predicate: a
    /// surface taught onto a bundled default leaves that term's provenance
    /// alone, so any hand-written test for "is there learned vocabulary" drifts
    /// out of agreement with the button it enables.
    public var hasLearnedVocabulary: Bool {
        glossaryWithoutLearnedVocabulary() != settings.glossary
    }

    /// Removes every user-learned term (explicit corrections, manual imports,
    /// app profiles) and restores the bundled defaults that survive to their
    /// shipped surfaces, then clears any pending suggestions.
    public func clearLearnedVocabulary() {
        settings.glossary = glossaryWithoutLearnedVocabulary()
        suggestionTask?.cancel()
        pendingSuggestions = []
        saveSettings()
    }

    /// The glossary with everything the user added taken back out.
    ///
    /// Filtering on `source` alone is not enough: teach and accept-suggestion
    /// write an alias onto whatever term already holds the canonical without
    /// changing its provenance, so a mishearing taught onto a bundled default
    /// would outlive the clear it was supposed to be caught by. A default the
    /// user deleted from the ledger stays deleted — this restores surfaces, it
    /// does not resurrect rows.
    private func glossaryWithoutLearnedVocabulary() -> [ProtectedTerm] {
        let shipped = Dictionary(
            Settings.defaultGlossary.map { ($0.termId, $0) },
            uniquingKeysWith: { first, _ in first }
        )
        return settings.glossary.compactMap { term in
            switch term.source {
            case .explicitCorrection, .manualImport, .appProfile:
                return nil
            case .bundled:
                guard let restored = shipped[term.termId] else {
                    // An orphaned default: shipped by an older build and since
                    // removed from `defaultGlossary`. There is no shipped surface
                    // set to restore it to, so it falls back to its canonical
                    // alone. Stripping only `labeledAliases` would clear the
                    // user's own confirmations while preserving stale aliases
                    // from a version that no longer exists — exactly backwards,
                    // and would make a damaging alias unremovable by the button
                    // whose whole job is removing it: a removed default shipped
                    // `Cloud` as an alias of `Claude`, which rewrote every
                    // "Google Cloud" the user dictated into "Google Claude".
                    // The row survives because the canonical may still be a term
                    // the user relies on; only the unshipped surfaces go.
                    var stripped = term
                    stripped.labeledAliases = []
                    stripped.spokenAliases = []
                    return stripped
                }
                return restored
            }
        }
    }

    /// Imports a user-selected word list and merges the sanitized terms into the
    /// glossary. Surfaces failures on `glossaryNotice`.
    public func importWordList(from url: URL) {
        do {
            let imported = try WordListImporter.importWordList(from: url)
            let merged = glossaryMerging(
                imported.map { term in
                    var namespaced = term
                    namespaced.termId = "wordlist:\(term.canonical)"
                    return namespaced
                })
            // Validated post-merge, because the importer sees only the file: an
            // imported canonical can collide with an alias the user taught earlier,
            // and accepting that pair would make canonicalization order-dependent.
            guard VocabularySanitizer.aliasesAreUnambiguous(in: merged) else {
                glossaryNotice = "That word list collides with a spoken form already in the glossary."
                return
            }
            settings.glossary = merged
            glossaryNotice = nil
            saveSettings()
        } catch let error as LocalizedError {
            glossaryNotice = error.errorDescription ?? String(describing: error)
        } catch {
            glossaryNotice = error.localizedDescription
        }
    }

    public func refreshTarget() {
        updateTargetLabel(for: tracker.snapshot())
    }

    func updateTargetLabel(for snapshot: TargetSnapshot) {
        let app = AppDisplayName.label(bundleId: snapshot.bundleId, name: snapshot.appName)
        switch snapshot.safety {
        case .normalText:
            targetLabel = "Will paste into \(app)"
        default:
            targetLabel = "Will copy for \(app)"
        }
    }

    /// The name a delivery's outcome cites, or nil when the snapshot names no
    /// app: the menu then says "Pasted." rather than "Pasted into Unknown app."
    static func deliveredAppName(for snapshot: TargetSnapshot) -> String? {
        let label = AppDisplayName.label(bundleId: snapshot.bundleId, name: snapshot.appName)
        return label == AppDisplayName.label(bundleId: nil, name: nil) ? nil : label
    }

    /// The glossary with `terms` merged in, replacing an existing row when its
    /// `termId` matches or when it is an imported row whose canonical matches
    /// case-insensitively, and appending the rest. Both rules are needed for a
    /// re-import to stay idempotent: ledgers written by earlier builds hold
    /// imported rows under `project:<uuid>/…` ids that no fresh import can
    /// reproduce, so id matching alone would append a duplicate on every re-import.
    ///
    /// Returns the proposal rather than assigning it: the caller validates first.
    private func glossaryMerging(_ terms: [ProtectedTerm]) -> [ProtectedTerm] {
        var merged = settings.glossary
        var indexByTermId: [String: Int] = [:]
        var importedIndexByCanonical: [String: Int] = [:]
        for (index, term) in merged.enumerated() {
            indexByTermId[term.termId] = index
            if term.source == .manualImport {
                importedIndexByCanonical[term.canonical.lowercased()] = index
            }
        }
        for term in terms {
            if let index = indexByTermId[term.termId] ?? importedIndexByCanonical[term.canonical.lowercased()] {
                merged[index] = term
            } else {
                indexByTermId[term.termId] = merged.count
                importedIndexByCanonical[term.canonical.lowercased()] = merged.count
                merged.append(term)
            }
        }
        return merged
    }

    /// Returns `preferred` when free, otherwise a `#N`-suffixed variant, so a new
    /// term never collides with an existing term id.
    private func makeUniqueTermId(preferred: String) -> String {
        let existing = Set(settings.glossary.map(\.termId))
        guard existing.contains(preferred) else { return preferred }
        var suffix = 2
        while existing.contains("\(preferred)#\(suffix)") { suffix += 1 }
        return "\(preferred)#\(suffix)"
    }

    func ensureCurrentProcessing(_ generation: AsyncGenerationGate.Token) throws {
        try Task.checkCancellation()
        if !generations.isCurrent(generation) {
            throw CancellationError()
        }
    }

    func resetToIdleWhenInactive(generation: AsyncGenerationGate.Token? = nil) {
        Task { @MainActor in
            if let generation, !self.generations.isCurrent(generation) { return }
            if !self.state.isActive { self.state = .idle }
        }
    }

}
