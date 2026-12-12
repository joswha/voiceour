import Combine
import VoiceCore

// Internal rather than private so the offscreen UI harness can drive a fixed
// overlay state (see Sources/Voiceour/UIHarness/UISceneCatalog.swift).
// Behaviour is unchanged; only the access level differs.
@MainActor
final class RecordingOverlayModel: ObservableObject {
    private static let sampleCount = 11

    @Published private(set) var samples: [Float]
    @Published private(set) var state: SessionState = .idle
    @Published private(set) var captureLive = false

    @Published private(set) var isSpeaking = false
    @Published private(set) var outcome: RecordingOverlayOutcome?

    /// Where the body is laid out on the panel's display: the island, or the collar around a
    /// camera housing. A property of the display rather than of the session, so `reset()`
    /// leaves it alone.
    @Published private(set) var layout: RecordingOverlayLayout = .island

    /// The body is a free island rather than docked, so the status element offers to dock it. A
    /// property of the placement rather than of the session, so `reset()` leaves it alone, and it
    /// changes only when the placement does.
    @Published private(set) var isFree = false

    /// What the controller knows about the pointer, the frontmost window and a hand-off between
    /// displays that changes how far the collar reaches, or whether the body is asked for anything
    /// at all. Read from the screen and the hand-off rather than from the session, so `reset()`
    /// leaves it to the controller.
    @Published private(set) var poseContext = MercuryPoseContext()

    /// Toward the window the text will land in, −1…1, or, while a hand-off drains the body, toward
    /// the display it is leaving for. The controller's to keep, like the pose context.
    @Published private(set) var lean: Double = 0

    /// The kick the body takes as it emerges on the display it was handed to. A session's tokens
    /// end with it, so `reset()` clears it.
    @Published private(set) var arrival: MercuryArrival?

    /// The panel is fading out. The body stays drawn while it does, asked for the idle pose, so it
    /// swallows itself into the notch or the top edge instead of vanishing under the fade.
    @Published private(set) var isDismissing = false

    private var attackRun = 0
    private var releaseRun = 0

    var isRecording: Bool {
        state == .recording
    }

    var isListening: Bool {
        isRecording && captureLive
    }

    /// Capture has been asked for but no buffer carrying a non-zero sample has arrived.
    /// The single source of the warm-up decision: nothing re-derives it inline.
    var isWarmingUp: Bool {
        isRecording && !captureLive
    }

    var isProcessing: Bool {
        state.isOverlayProcessing
    }

    /// What the island announces. One stable labelled node's VALUE:
    /// warm-up, listening, speaking, each processing phase, each outcome.
    /// Human sentences only — `SessionState.displayName` interpolates wire
    /// codes on `.error` and insertion-reason tokens on the copy-only paths.
    var accessibilityStatus: String {
        if let outcome {
            return outcome.accessibilityStatus
        }
        if isWarmingUp {
            return "Microphone starting"
        }
        if isListening {
            return isSpeaking ? "Speaking" : "Listening"
        }
        if let derived = RecordingOverlayOutcome(state: state) {
            return derived.accessibilityStatus
        }
        return state.displayName
    }

    init() {
        samples = Array(repeating: 0, count: Self.sampleCount)
    }

    func update(_ state: SessionState) {
        self.state = state
        if !isListening {
            clearSpeechActivity()
        }
    }

    func updateCaptureLive(_ live: Bool) {
        captureLive = live
        if !isListening {
            clearSpeechActivity()
        }
    }

    /// An unchanged layout is not republished: it would re-render the body for nothing.
    func update(layout: RecordingOverlayLayout) {
        guard layout != self.layout else { return }
        self.layout = layout
    }

    func update(isFree: Bool) {
        guard isFree != self.isFree else { return }
        self.isFree = isFree
    }

    /// An unchanged context is not republished: the controller reads the pointer every frame.
    func update(poseContext: MercuryPoseContext) {
        guard poseContext != self.poseContext else { return }
        self.poseContext = poseContext
    }

    func update(lean: Double) {
        guard lean != self.lean else { return }
        self.lean = lean
    }

    func present(arrival: MercuryArrival) {
        guard arrival != self.arrival else { return }
        self.arrival = arrival
    }

    func beginDismissal() {
        guard !isDismissing else { return }
        isDismissing = true
    }

    /// A new session reversed the fade before it finished.
    func endDismissal() {
        guard isDismissing else { return }
        isDismissing = false
    }

    /// Publish the complete 440 ms buffer once per tick, never the ten intermediate shifts.
    func record(_ rawLevel: Float) {
        guard isListening, outcome == nil else { return }
        let level = Swift.min(Swift.max(rawLevel, 0), 1)
        Self.append(level, to: &samples)
        applySpeechHysteresis(level)
    }

    private static func append(_ level: Float, to samples: inout [Float]) {
        for index in 0..<(sampleCount - 1) {
            samples[index] = samples[index + 1]
        }
        samples[sampleCount - 1] = level
    }

    /// The island shows this instead of the meter or the processing word, so
    /// the samples, the capture-live flag and the speech run all go with it.
    /// The controller latches rather than `update`, because `update` also
    /// runs for states that get no dwell and owns the 1.2s dismissal.
    func present(_ outcome: RecordingOverlayOutcome) {
        self.outcome = outcome
        samples = Array(repeating: 0, count: Self.sampleCount)
        captureLive = false
        clearSpeechActivity()
    }

    /// The session's end: its state, meter, outcome, arrival and dismissal go, and the layout, the
    /// placement, the pose context and the lean, which describe the screen, stay.
    func reset() {
        state = .idle
        samples = Array(repeating: 0, count: Self.sampleCount)
        captureLive = false
        outcome = nil
        arrival = nil
        isDismissing = false
        clearSpeechActivity()
    }

    /// Attack is 2 samples at 0.10 (80ms at the meter's 25Hz) so speech is
    /// noticed quickly; release is 7 samples at 0.05 (280ms) so a breath
    /// does not concede silence. Levels strictly between the thresholds
    /// hold the current state and do not reset either run.
    private func applySpeechHysteresis(_ level: Float) {
        if level >= RecordingOverlayMetrics.Speech.attackLevel {
            attackRun += 1
            releaseRun = 0
            if !isSpeaking, attackRun >= RecordingOverlayMetrics.Speech.attackSamples {
                isSpeaking = true
            }
        } else if level <= RecordingOverlayMetrics.Speech.releaseLevel {
            releaseRun += 1
            attackRun = 0
            if isSpeaking, releaseRun >= RecordingOverlayMetrics.Speech.releaseSamples {
                isSpeaking = false
            }
        }
    }

    private func clearSpeechActivity() {
        attackRun = 0
        releaseRun = 0
        if isSpeaking {
            isSpeaking = false
        }
    }
}
