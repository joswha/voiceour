import AppKit
import SwiftUI
import VoiceMac

/// “Open at login”: whether Voiceour starts with the Mac. Settings ▸ Dictation and the setup's
/// last step both show it, so it brings no group or card of its own.
struct LoginItemRow: View {
    private let identifier: String
    @State private var model: LoginItemModel
    @Environment(\.theme) private var theme

    static let keyPurpose = "Starts Voiceour with the Mac, so Fn works after a restart."

    /// `identifier` names the switch; Open Login Items… takes it with `.open-settings` appended.
    /// `purpose` is the caption while there is nothing to report.
    init(identifier: String, purpose: String = Self.keyPurpose) {
        self.identifier = identifier
        _model = State(
            initialValue: LoginItemModel(RenderOverrides.loginItem ?? MainAppLoginItem(), purpose: purpose))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Kit.SettingRow(
                "Open at login",
                caption: model.caption,
                captionColor: model.wasRefused ? theme.critical.text : nil
            ) {
                Toggle("Open at login", isOn: isOn)
                    .toggleStyle(.switch)
                    .labelsHidden()
                    .disabled(model.status == .unavailable)
                    .accessibilityIdentifier(identifier)
            }

            // Under the caption rather than beside the switch: together they outgrow half a
            // narrow row, and the switch would leave its place whenever the button came or went.
            if model.status == .needsApproval {
                Kit.Button("Open Login Items\u{2026}", action: model.openSystemSettings)
                    .accessibilityIdentifier("\(identifier).open-settings")
                    .padding(.horizontal, VoiceourMetrics.Space.md)
                    .padding(.bottom, VoiceourMetrics.Space.md)
            }
        }
        .onAppear { model.refresh() }
        // System Settings can change it while Voiceour is behind.
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            model.refresh()
        }
    }

    private var isOn: Binding<Bool> {
        Binding(
            get: { model.isOn },
            set: { wanted in
                let change = model.setOn(wanted)
                Task {
                    await change.value
                    // VoiceOver has already read the switch as changed, and it falls back silently.
                    if model.wasRefused { Kit.announce(model.caption) }
                }
            }
        )
    }
}

/// What the “Open at login” row shows: the login item as macOS last reported it, and the change
/// the user just asked for until macOS answers.
@MainActor
@Observable
final class LoginItemModel {
    private(set) var status = LoginItemStatus.off
    /// macOS did not do what the last press asked.
    private(set) var wasRefused = false

    /// The position the user put the switch in, until macOS answers. Observed, so every answer
    /// redraws the switch: a second refusal in a row changes nothing else, and the native switch
    /// would stay where it was pressed.
    private var requested: Bool?
    @ObservationIgnored private var change: Task<Void, Never>?
    private let item: any LoginItemControlling
    private let purpose: String

    init(_ item: any LoginItemControlling, purpose: String = LoginItemRow.keyPurpose) {
        self.item = item
        self.purpose = purpose
    }

    var isOn: Bool { requested ?? (status == .on) }

    var caption: String {
        switch status {
        case .needsApproval:
            "Voiceour is switched off in System Settings. Turn it on there to open it at login."
        case .unavailable:
            "This could not be changed, because macOS cannot open this copy of Voiceour at login."
        case .off, .on:
            wasRefused ? "This could not be changed. Try Login Items in System Settings instead." : purpose
        }
    }

    /// Reads what macOS holds. A refusal is forgotten once the state has moved on without it.
    func refresh() {
        let current = item.status()
        guard current != status else { return }
        status = current
        wasRefused = false
    }

    /// Asks macOS to turn the login item on or off. The task ends once macOS has answered the
    /// newest request: a press made while an earlier one is out is asked next, never dropped.
    @discardableResult
    func setOn(_ wanted: Bool) -> Task<Void, Never> {
        requested = wanted
        if let change { return change }
        let task = Task {
            while let next = requested { await ask(for: next) }
            change = nil
        }
        change = task
        return task
    }

    func openSystemSettings() {
        item.openSystemSettings()
    }

    /// The request waits on another process, so it leaves the main actor: a slow answer there
    /// would hold up the Fn key and the recording island. The state read afterwards is the
    /// answer, never the error, which macOS also throws when there was nothing left to change.
    private func ask(for wanted: Bool) async {
        _ = await Task.detached(priority: .userInitiated) { [item] in try? item.setEnabled(wanted) }.value
        guard requested == wanted else { return }
        requested = nil
        refresh()
        wasRefused = isOn != wanted
    }
}
