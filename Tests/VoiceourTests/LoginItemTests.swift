import Dispatch
import Synchronization
import Testing
import VoiceMac

@testable import Voiceour

/// “Open at login” shows what macOS holds, never only what was asked of it.
@Suite("Open at login")
@MainActor
struct LoginItemTests {
    @Test func theSwitchTurnsTheLoginItemOnAndOffAgain() async {
        let item = FakeLoginItem(.off)
        let model = LoginItemModel(item)
        model.refresh()
        #expect(!model.isOn)

        await model.setOn(true).value
        #expect(model.isOn)
        #expect(item.status() == .on)
        #expect(!model.wasRefused)

        await model.setOn(false).value
        #expect(!model.isOn)
        #expect(item.status() == .off)
        #expect(!model.wasRefused)
    }

    @Test func aRefusalLeavesTheSwitchOffAndSaysSo() async {
        let item = FakeLoginItem(.off, refusingInto: .off)
        let model = LoginItemModel(item)
        model.refresh()
        let caption = model.caption

        await model.setOn(true).value
        #expect(!model.isOn)
        #expect(model.wasRefused)
        #expect(model.caption != caption)

        item.accept()
        await model.setOn(true).value
        #expect(model.isOn)
        #expect(!model.wasRefused)
        #expect(model.caption == caption)
    }

    /// macOS also throws for a change someone already made in System Settings.
    @Test func anErrorThatLeavesTheItemAsAskedIsNoRefusal() async {
        let model = LoginItemModel(FakeLoginItem(.off, refusingInto: .on))
        model.refresh()

        await model.setOn(true).value
        #expect(model.isOn)
        #expect(!model.wasRefused)
    }

    /// macOS refuses an app the user switched off in System Settings, and only they can switch it
    /// back on there, so the row must name that cause rather than a failure.
    @Test func anItemSwitchedOffInSystemSettingsSendsTheReaderThere() async {
        let refused = LoginItemModel(FakeLoginItem(.off, refusingInto: .off))
        await refused.setOn(true).value

        let model = LoginItemModel(FakeLoginItem(.off, refusingInto: .needsApproval))
        model.refresh()
        let caption = model.caption

        await model.setOn(true).value
        #expect(!model.isOn)
        #expect(model.status == .needsApproval)
        #expect(model.caption != caption)
        #expect(model.caption != refused.caption)
    }

    @Test func aChangeMadeInSystemSettingsIsPickedUp() async {
        let item = FakeLoginItem(.off, refusingInto: .off)
        let model = LoginItemModel(item)
        await model.setOn(true).value
        #expect(model.wasRefused)

        item.changeInSystemSettings(to: .on)
        model.refresh()
        #expect(model.isOn)
        #expect(!model.wasRefused)

        item.changeInSystemSettings(to: .needsApproval)
        model.refresh()
        #expect(!model.isOn)
        #expect(model.status == .needsApproval)
    }

    /// Two quick presses: the second lands while macOS is still answering the first.
    @Test func theLastOfTwoQuickPressesWins() async {
        let item = FakeLoginItem(.off, holdingFirstRequest: true)
        let model = LoginItemModel(item)

        let change = model.setOn(true)
        await item.firstRequestArrived.wait()
        model.setOn(false)
        #expect(!model.isOn)
        item.answerFirstRequest()
        await change.value

        #expect(!model.isOn)
        #expect(item.status() == .off)
        #expect(!model.wasRefused)
    }
}

/// A login item no process registers.
private final class FakeLoginItem: LoginItemControlling {
    private struct Refusal: Error {}

    private struct State {
        var status: LoginItemStatus
        /// Where the item stands after macOS throws; nil while it does as asked.
        var refusal: LoginItemStatus?
        var holdsNextRequest: Bool
    }

    let firstRequestArrived = TestGate()
    private let firstAnswer = DispatchSemaphore(value: 0)
    private let state: Mutex<State>

    init(_ status: LoginItemStatus, refusingInto refusal: LoginItemStatus? = nil, holdingFirstRequest: Bool = false) {
        state = Mutex(State(status: status, refusal: refusal, holdsNextRequest: holdingFirstRequest))
    }

    func accept() {
        state.withLock { $0.refusal = nil }
    }

    func changeInSystemSettings(to status: LoginItemStatus) {
        state.withLock { $0.status = status }
    }

    func answerFirstRequest() {
        firstAnswer.signal()
    }

    func status() -> LoginItemStatus {
        state.withLock { $0.status }
    }

    func setEnabled(_ enabled: Bool) throws {
        let isHeld = state.withLock { state in
            defer { state.holdsNextRequest = false }
            return state.holdsNextRequest
        }
        if isHeld {
            firstRequestArrived.fire()
            firstAnswer.wait()
        }
        let isRefused = state.withLock { state in
            state.status = state.refusal ?? (enabled ? .on : .off)
            return state.refusal != nil
        }
        if isRefused { throw Refusal() }
    }

    func openSystemSettings() {}
}
