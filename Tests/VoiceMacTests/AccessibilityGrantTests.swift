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
