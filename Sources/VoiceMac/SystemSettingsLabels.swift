import Foundation

/// The words System Settings shows where Voiceour sends a reader, so a guide names each button
/// the way this Mac spells it, whatever its language. A sentence quotes them: Voiceour's own
/// words are English, and German calls one of these buttons just “Apps”.
///
/// Read from the panes' own strings. Each label falls back on its own to the English of macOS
/// 27.3, so a string Apple renames or removes costs one label and no more.
public struct SystemSettingsLabels: Equatable, Sendable {
    /// The list's title, which is also the pane's.
    public var list: String
    public var recentlyRequested: String
    public var chooseApp: String
    public var overrideProtections: String
    public var chooseApps: String
    /// What each chosen app is set to, and the button that closes their sheet. macOS 27.4 calls
    /// the second “Always”.
    public var askFirst: String
    public var atAnyTime: String
    public var done: String
    /// The title of the sheet with those two buttons, already naming Voiceour.
    public var choiceTitle: String
    /// The five warnings, in the order the sheet lists them.
    public var allData: String
    public var hiddenPhotos: String
    public var websites: String
    public var controlMac: String
    public var monitorEverything: String
    public var ok: String
    public var allowOverride: String
    public var cancel: String
    /// The Microphone list, and the button macOS offers there once the switch is on.
    public var microphone: String
    public var quitAndReopen: String
    /// Keyboard settings: what a lone Globe press does, and the choice that leaves it to apps.
    public var globeKey: String
    public var doNothing: String

    /// What macOS 27.3 shows in English.
    public static let english = SystemSettingsLabels { _, _, english in english }

    /// What this Mac shows, read once: the system's language cannot change while the app runs.
    public static let current: SystemSettingsLabels = {
        let panes: [Pane: Reader] = [
            .privacy: Reader(extensionNamed: "SecurityPrivacyExtension"),
            .keyboard: Reader(extensionNamed: "KeyboardSettings"),
        ]
        return SystemSettingsLabels(
            list: AccessibilityGrant.canBeLimited ? "System & App Protection Override" : Self.listBeforeOverride
        ) { pane, key, english in
            panes[pane]?.label(key, english: english) ?? english
        }
    }()

    /// The list's English before macOS 27.3, which changed the title and kept its key.
    public static let listBeforeOverride = "Device Control and Data Access"

    enum Pane: Hashable {
        case privacy
        case keyboard
    }

    init(
        list englishList: String = "System & App Protection Override",
        _ label: (_ pane: Pane, _ key: String, _ english: String) -> String
    ) {
        list = label(.privacy, "ACCESSIBILITY", englishList)
        recentlyRequested = label(.privacy, "ACCESSIBILITY_ADD_MENU_RECENTLY_REQUESTED", "Recently Requested")
        chooseApp = label(.privacy, "ACCESSIBILITY_ADD_MENU_CHOOSE_APP", "Choose App\u{2026}")
        overrideProtections = label(.privacy, "ACCESSIBILITY_ADD_BYPASS", "Override System Protections")
        chooseApps = label(.privacy, "ACCESSIBILITY_ADD_CHOOSE_APPS", "Choose Apps")
        askFirst = label(.privacy, "ACCESSIBILITY_DESTINATION_ASK", "Ask First")
        atAnyTime = label(.privacy, "ACCESSIBILITY_DESTINATION_ALLOWED", "At Any Time")
        done = label(.privacy, "Done", "Done")
        choiceTitle = Self.naming(
            "Voiceour",
            in: label(.privacy, "ACCESSIBILITY_ADD_TITLE %@", "Choose Apps for \u{201C}%@\u{201D} to Control")
        )
        allData = label(.privacy, "BYPASS_REVIEW_ALL_DATA", "Read, Change, Delete, and Export All Your Data")
        hiddenPhotos = label(.privacy, "BYPASS_REVIEW_HIDDEN_PHOTOS", "View Hidden and Recently Deleted Photos")
        websites = label(.privacy, "BYPASS_REVIEW_WEBSITES", "View History and Browse As You on Websites")
        controlMac = label(.privacy, "ACCESSIBILITY_BYPASS_CONTROL_MAC_TITLE", "Control Your Mac, Apps, and Settings")
        monitorEverything = label(.privacy, "ACCESSIBILITY_BYPASS_MONITOR_TITLE", "Read and Monitor Everything")
        ok = label(.privacy, "BYPASS_APPROVAL_OK", "OK")
        allowOverride = label(.privacy, "ACCESSIBILITY_BYPASS_ALLOW", "Allow System & App Protection Override")
        cancel = label(.privacy, "Cancel", "Cancel")
        microphone = label(.privacy, "MICROPHONE", "Microphone")
        quitAndReopen = label(.privacy, "QUIT_APP", "Quit & Reopen")
        // The key carries the text-style selector its own strings do.
        globeKey = label(.keyboard, "Press \u{1F310}\u{FE0E} key to", "Press \u{1F310}\u{FE0E} key to")
        doNothing = label(.keyboard, "Do Nothing", "Do Nothing")
    }

    /// Hebrew numbers the placeholder its key does not.
    static func naming(_ app: String, in title: String) -> String {
        title.replacingOccurrences(of: "%1$@", with: app).replacingOccurrences(of: "%@", with: app)
    }

    /// One pane's strings, in the language System Settings itself uses. A bundle asked without
    /// naming one answers in the languages this app is translated into, which is English alone.
    private struct Reader {
        private let bundle: Bundle?
        private let language: String?

        init(extensionNamed name: String) {
            bundle = Bundle(path: "/System/Library/ExtensionKit/Extensions/\(name).appex")
            language = bundle.flatMap {
                Bundle.preferredLocalizations(from: $0.localizations, forPreferences: Locale.preferredLanguages).first
            }
        }

        func label(_ key: String, english: String) -> String {
            guard let bundle, let language else { return english }
            return bundle.localizedString(
                forKey: key, value: english, table: "Localizable",
                localizations: [Locale.Language(identifier: language)]
            )
        }
    }
}
