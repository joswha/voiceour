import AppKit

/// The System Settings panes Voiceour links to. One spelling each, so two rows reporting the same
/// thing cannot drift to two URLs.
///
/// There is no Automation entry. Insertion used to deep-link there, but nothing
/// in this app drives paste through AppleScript: `PasteboardInserter` posts a
/// synthetic Cmd-V with `CGEvent`, and `SystemPermissions.synthPaste()` reads
/// the Accessibility grant, so Automation was a link to a pane that could never
/// clear the warning it was offered for.
enum SystemSettingsPane: String {
    case microphone = "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone"
    /// The link keeps its old name while the list it opens does not: Device Control and Data
    /// Access on macOS 27.0 to 27.2, System & App Protection Override from 27.3. There the
    /// list macOS calls Accessibility takes only assistive apps, so no text may send a reader
    /// to a list by that name.
    case pasting = "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
    /// Holds “Press 🌐 key to”.
    case keyboard = "x-apple.systempreferences:com.apple.Keyboard-Settings.extension"

    func open() {
        guard let url = URL(string: rawValue) else { return }
        NSWorkspace.shared.open(url)
    }
}
