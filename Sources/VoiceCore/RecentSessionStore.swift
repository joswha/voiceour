import Foundation

public enum RecentSessionInsertionDisposition: String, Codable, Equatable, Sendable {
    case pasteAttempted = "paste_attempted"
    case copiedOnly = "copied_only"
    case failed
}

public struct RecentSessionOutcomeMetadata: Codable, Equatable, Sendable {
    public var disposition: RecentSessionInsertionDisposition
    public var reason: String?
    public var targetSafety: TargetSafetyClass?
    public var targetBundleId: String?
    /// Localized name of the delivery target, captured at delivery so History
    /// and Home can name the app without asking the workspace later. Absent on
    /// rows written before names were persisted.
    public var targetAppName: String?

    public init(
        disposition: RecentSessionInsertionDisposition,
        reason: String? = nil,
        targetSafety: TargetSafetyClass? = nil,
        targetBundleId: String? = nil,
        targetAppName: String? = nil
    ) {
        self.disposition = disposition
        self.reason = reason
        self.targetSafety = targetSafety
        self.targetBundleId = targetBundleId
        self.targetAppName = targetAppName
    }
}

public struct SessionStageTimings: Codable, Equatable, Sendable {
    /// Wall-clock microphone capture duration for the session's audio, as
    /// reported by the recorder at finalize. Absent for sessions recorded
    /// before this field existed; treat only positive values as measured.
    public var captureMs: Int?
    public var asrMs: Int?
    public var insertMs: Int?
    public var startLatencyMs: Int?
    public var stopReleaseToInsertionOutcomeMs: Int?
    public var asrBackendId: String?
    public var asrLoadMs: Int?
    public var asrInferenceMs: Int?
    public var asrTotalMs: Int?

    public init(
        captureMs: Int? = nil,
        asrMs: Int? = nil,
        insertMs: Int? = nil,
        startLatencyMs: Int? = nil,
        stopReleaseToInsertionOutcomeMs: Int? = nil,
        asrBackendId: String? = nil,
        asrLoadMs: Int? = nil,
        asrInferenceMs: Int? = nil,
        asrTotalMs: Int? = nil
    ) {
        self.captureMs = captureMs
        self.asrMs = asrMs
        self.insertMs = insertMs
        self.startLatencyMs = startLatencyMs
        self.stopReleaseToInsertionOutcomeMs = stopReleaseToInsertionOutcomeMs
        self.asrBackendId = asrBackendId
        self.asrLoadMs = asrLoadMs
        self.asrInferenceMs = asrInferenceMs
        self.asrTotalMs = asrTotalMs
    }
}

/// The raw word the decoder was least sure of, and its per-token probability.
/// Not calibrated and never treated as one: it exists so a reader who spots a
/// wrong word can teach it, with the evidence attached.
public struct LeastConfidentWord: Codable, Equatable, Sendable {
    public var text: String
    public var score: Double

    public init(text: String, score: Double) {
        self.text = text
        self.score = score
    }
}

public struct RecentSession: Codable, Equatable, Identifiable, Sendable {
    public var id: UUID
    public var createdAt: Date
    public var text: String
    public var mutedDuringCapture: Bool
    public var outcome: RecentSessionOutcomeMetadata?
    public var rawTranscript: String?
    /// Only present when local polish ran; malformed metadata never invalidates the dictation.
    public var polish: PolishRecord?
    public var stages: SessionStageTimings?
    public var leastConfidentWord: LeastConfidentWord?
    /// The agent session this row's text was pasted into; nil when none was bound.
    /// Binding a row clears its miss: a row never holds both.
    public var agentSession: AgentSessionBinding? {
        didSet { if agentSession != nil { unlinked = nil } }
    }
    /// Why an eligible paste was not bound; nil when it was bound, when
    /// linking was not attempted, or when the reason is unknown. Never held
    /// beside a binding: setting it on a bound row leaves it nil.
    public var unlinked: AgentLinkMiss? {
        didSet { if agentSession != nil { unlinked = nil } }
    }
    public var wordCount: Int { WordCount.count(in: text) }

    enum CodingKeys: String, CodingKey {
        case id
        case createdAt
        case text
        case mutedDuringCapture
        case outcome
        case rawTranscript
        case polish
        case stages
        // The pre-overhaul wire name, so histories written before the overhaul
        // regain the field on decode.
        case leastConfidentWord
        case agentSession
        case unlinked
    }

    public init(
        id: UUID = UUID(),
        createdAt: Date = Date(),
        text: String,
        mutedDuringCapture: Bool = false,
        outcome: RecentSessionOutcomeMetadata? = nil,
        rawTranscript: String? = nil,
        polish: PolishRecord? = nil,
        stages: SessionStageTimings? = nil,
        leastConfidentWord: LeastConfidentWord? = nil,
        agentSession: AgentSessionBinding? = nil,
        unlinked: AgentLinkMiss? = nil
    ) {
        self.id = id
        self.createdAt = createdAt
        self.text = text
        self.mutedDuringCapture = mutedDuringCapture
        self.outcome = outcome
        self.rawTranscript = rawTranscript
        self.polish = polish
        self.stages = stages
        self.leastConfidentWord = leastConfidentWord
        self.agentSession = agentSession
        self.unlinked = agentSession == nil ? unlinked : nil
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        id = try container.decode(UUID.self, forKey: .id)
        createdAt = try container.decode(Date.self, forKey: .createdAt)
        text = try container.decode(String.self, forKey: .text)
        mutedDuringCapture = try container.decodeIfPresent(Bool.self, forKey: .mutedDuringCapture) ?? false
        outcome = try container.decodeIfPresent(RecentSessionOutcomeMetadata.self, forKey: .outcome)
        rawTranscript = try container.decodeIfPresent(String.self, forKey: .rawTranscript)
        polish = try? container.decodeIfPresent(PolishRecord.self, forKey: .polish)
        stages = try container.decodeIfPresent(SessionStageTimings.self, forKey: .stages)
        leastConfidentWord = try container.decodeIfPresent(LeastConfidentWord.self, forKey: .leastConfidentWord)
        // A malformed binding never quarantines History: the row keeps its text
        // and loses only the binding.
        agentSession = try? container.decodeIfPresent(AgentSessionBinding.self, forKey: .agentSession)
        // A miss a later build named, or a value of the wrong type, reads as
        // unknown; a row stored with both a binding and a miss reads as bound.
        let unlinked = try? container.decodeIfPresent(AgentLinkMiss.self, forKey: .unlinked)
        self.unlinked = agentSession == nil ? unlinked : nil
    }
}

extension RecentSessionOutcomeMetadata {
    public init(outcome: InsertionOutcome, target: TargetSnapshot) {
        switch outcome {
        case .pasteAttempted:
            self.init(
                disposition: .pasteAttempted,
                targetSafety: target.safety,
                targetBundleId: target.bundleId,
                targetAppName: target.appName
            )
        case .copiedOnly(let reason):
            self.init(
                disposition: .copiedOnly,
                reason: reason,
                targetSafety: target.safety,
                targetBundleId: target.bundleId,
                targetAppName: target.appName
            )
        case .failed(let reason):
            self.init(
                disposition: .failed,
                reason: reason,
                targetSafety: target.safety,
                targetBundleId: target.bundleId,
                targetAppName: target.appName
            )
        }
    }
}

public struct RecentSessionStore: Sendable {
    public var url: URL
    public var limit: Int

    public init(url: URL = RecentSessionStore.defaultURL, limit: Int = 500) {
        self.url = url
        self.limit = limit
    }

    public func load() throws -> [RecentSession] {
        guard FileManager.default.fileExists(atPath: url.path) else {
            return []
        }

        let data = try Data(contentsOf: url)
        let decoder = JSONDecoder()
        let sessions = try decoder.decode([RecentSession].self, from: data)
        return normalized(sessions)
    }

    public func save(_ sessions: [RecentSession]) throws {
        let sessions = normalized(sessions)
        guard !sessions.isEmpty else {
            try clear()
            return
        }

        try writeVoiceourPrivateJSON(sessions, to: url)
    }

    public func clear() throws {
        try removeVoiceourPrivateState(at: url)
    }

    public static var defaultURL: URL {
        URL.voiceourSupportDirectory().appendingPathComponent("recent-sessions.json")
    }

    public func normalized(_ sessions: [RecentSession]) -> [RecentSession] {
        let cappedLimit = max(0, limit)
        let sorted = sessions.enumerated().sorted { lhs, rhs in
            if lhs.element.createdAt != rhs.element.createdAt {
                return lhs.element.createdAt > rhs.element.createdAt
            }
            return lhs.offset < rhs.offset
        }.map(\.element)

        return Array(sorted.prefix(cappedLimit))
    }
}
