import Testing

@testable import VoiceMac

/// The answers Voiceour keeps for a moment, and the ones it reads out of macOS's own settings.
@Suite("Access and System Settings")
struct AccessibilityGrantTests {
    /// macOS announces a change before it has stored it, and holds on to whatever it answered in
    /// between. Nobody may ask then, so a grant is seen a moment late rather than never.
    @Test func nothingAsksWhileAChangeIsBeingStored() {
        let settling = GrantSettling()
        let start = ContinuousClock.now
        var stored = AccessibilityGrant.none
        var questions = 0
        func ask(after delay: Duration) -> AccessibilityGrant {
            settling.current(at: start + delay) {
                questions += 1
                return stored
            }
        }

        #expect(ask(after: .zero) == .none)
        settling.noteChange(at: start + .seconds(1))
        #expect(ask(after: .milliseconds(1_010)) == .none)
        #expect(questions == 1)

        stored = .full
        #expect(ask(after: .milliseconds(1_400)) == .none)
        #expect(ask(after: .milliseconds(1_600)) == .full)
        #expect(questions == 2)
    }

    /// Access to every app can be seen to be there, and is answered for at once. Nobody asks macOS
    /// any sooner for that: access being taken away is seen for a moment too, and an answer taken
    /// then would outlast it.
    @Test func fullAccessIsAnsweredForBeforeAnybodyMayAsk() {
        let settling = GrantSettling()
        let start = ContinuousClock.now
        var questions = 0
        func ask(after delay: Duration, _ stored: AccessibilityGrant) -> AccessibilityGrant {
            settling.current(at: start + delay) {
                questions += 1
                return stored
            }
        }
        #expect(ask(after: .zero, .none) == .none)

        let given = start + .seconds(1)
        settling.noteChange(at: given)
        #expect(ask(after: .milliseconds(1_010), .full) == .none)
        settling.noteFullAccess(after: given)
        #expect(ask(after: .milliseconds(1_020), .full) == .full)
        #expect(questions == 1)

        // Taken away again, it is still seen while macOS stores that.
        let taken = start + .milliseconds(1_200)
        settling.noteChange(at: taken)
        settling.noteFullAccess(after: taken)
        #expect(ask(after: .milliseconds(1_600), .none) == .full)
        #expect(questions == 1)
        #expect(ask(after: .milliseconds(1_750), .none) == .none)
    }

    /// What was seen after one change says nothing about the next.
    @Test func fullAccessSeenBeforeALaterChangeIsNoAnswer() {
        let settling = GrantSettling()
        let start = ContinuousClock.now
        #expect(settling.current(at: start) { .none } == .none)
        settling.noteChange(at: start + .seconds(1))
        settling.noteChange(at: start + .milliseconds(1_100))
        settling.noteFullAccess(after: start + .seconds(1))
        #expect(settling.current(at: start + .milliseconds(1_200)) { .full } == .none)
    }

    /// A Mac whose owner never touched the Globe setting switches layouts with it once there is
    /// a second one, so the setup has to name that rather than the emoji picker.
    @Test(arguments: [
        (nil, 1, GlobeKeySetting.systemDefault),
        (nil, 2, .changeInputSource),
        (0, 2, .doNothing),
        (2, 2, .showEmoji),
        (3, 1, .startDictation),
    ])
    func anUntouchedGlobeKeyFollowsTheInputSources(stored: Int?, sources: Int, expected: GlobeKeySetting) {
        #expect(GlobeKeySetting(stored: stored, inputSources: sources) == expected)
    }

    /// Hebrew numbers the placeholder that English does not.
    @Test(arguments: ["Choose Apps for “%@” to Control", "Choose Apps for “%1$@” to Control"])
    func aTitleNamesVoiceourWhicheverPlaceholderItUses(title: String) {
        #expect(SystemSettingsLabels.naming("Voiceour", in: title) == "Choose Apps for “Voiceour” to Control")
    }
}
