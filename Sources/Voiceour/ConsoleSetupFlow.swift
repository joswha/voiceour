import Observation
import VoiceCore

/// Where the guided setup stands: the step on screen and what each step has learned.
///
/// Owned by `DictationCoordinator.setup` rather than by the view, because two steps reach past
/// the window: the key step takes the Fn/Globe tap, and the microphone step holds the
/// recorder. Nothing here is stored. A relaunch starts at the first step, which shows every
/// grant already given and passes in one press.
@Observable @MainActor
final class ConsoleSetupFlow {
    enum Step: Int, CaseIterable {
        case permissions
        case microphone
        case hotkey
        case practice
        case ready

        /// The part of the setup a step belongs to, as the header names it.
        var phase: Phase {
            switch self {
            case .permissions, .microphone: .setUp
            case .hotkey, .practice: .tryIt
            case .ready: .ready
            }
        }

        /// The step's heading, and what VoiceOver hears when the step comes up.
        var title: String {
            switch self {
            case .permissions: "Set up Voiceour on this Mac"
            case .microphone: "Say something"
            case .hotkey: "Tap Fn"
            case .practice: "Dictate your first sentence"
            case .ready: "You\u{2019}re ready"
            }
        }
    }

    enum Phase: String, CaseIterable {
        case setUp = "Set up"
        case tryIt = "Try it"
        case ready = "Ready"
    }

    /// What the microphone step's check is doing.
    enum MicrophoneCheck: Equatable {
        case off
        /// The capture started and has delivered no audio yet.
        case opening
        case listening
        /// The check could not hear anything; the cause, as a sentence.
        case failed(String)
    }

    private(set) var step: Step = .permissions
    /// The reader chose to go on without the paste permission, now or in an earlier launch.
    var declinedPasting: Bool
    /// The paste permission was asked for, so System Settings has something to show.
    var askedForPasting = false

    var microphoneCheck: MicrophoneCheck = .off
    /// Published apart from the flow, at the metering cadence, so only the bars redraw.
    let inputMeter = AudioLevelMeter()
    /// Latched once the check hears something as loud as speech, for that check alone: a second
    /// microphone has to prove itself.
    private(set) var heardVoice = false

    /// True while the key step is on screen and Voiceour is the active app.
    var isKeyStepInFront = false
    /// Whether the next Fn/Globe tap belongs to the key step rather than starting a dictation.
    var isListeningForKey: Bool { step == .hotkey && isKeyStepInFront }
    private(set) var heardKey = false

    /// What the practice box holds.
    var practiceText = ""
    /// How the practice dictation was delivered, once one was.
    var practiceOutcome: InsertionOutcome?

    init(declinedPasting: Bool = false) {
        self.declinedPasting = declinedPasting
    }

    func advance() {
        move(by: 1)
    }

    func goBack() {
        move(by: -1)
    }

    /// A new check begins, on whatever microphone is chosen now.
    func beginMicrophoneCheck() {
        microphoneCheck = .opening
        heardVoice = false
    }

    func hear(level: Float) {
        inputMeter.update(level: level)
        if level >= Self.voiceLevel, !heardVoice {
            heardVoice = true
        }
    }

    func keyWasHeard() {
        heardKey = true
    }

    private func move(by offset: Int) {
        guard let next = Step(rawValue: step.rawValue + offset) else { return }
        step = next
    }

    /// The meter level that reads as a voice near the microphone, about −47 dBFS: over a quiet
    /// room and under ordinary speech.
    private static let voiceLevel: Float = 0.4
}
