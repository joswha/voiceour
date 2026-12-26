import ApplicationServices
import Foundation

/// How far the access this process holds in System Settings reaches.
///
/// macOS 27.3 split the old Accessibility list in two. An app that is not an assistive
/// technology is now added to System & App Protection Override, either for every app or,
/// through Choose Apps, only for the ones the user picks. A chosen-apps grant still makes
/// `AXIsProcessTrusted()` true, but macOS drops every keystroke the process posts, in the
/// chosen apps too, and an active event tap hears no key. Pasting and the Fn/Globe tap both
/// need the whole grant, so a chosen-apps grant must never read as one.
public enum AccessibilityGrant: Equatable, Sendable {
    case none
    /// macOS 27.3 and later: trusted for the apps the user chose and for no others.
    case chosenApps
    /// Trusted for every app: the only kind before macOS 27.3.
    case full

    /// Asked fresh each time, because the user can change it while the app runs. Never prompts.
    public static func current() -> AccessibilityGrant {
        guard AXIsProcessTrusted() else { return .none }
        guard let query = everyAppQuery else { return .full }
        return AXIsProcessTrustedWithOptions([query.key: query.everyApp] as CFDictionary) ? .full : .chosenApps
    }

    /// Whether this macOS can limit a grant to chosen apps: 27.3 and later.
    public static var canBeLimited: Bool { everyAppQuery != nil }

    /// The option that asks about every app, and its value. Looked up in the running system
    /// rather than linked, so the package still builds against any macOS 27 SDK; nil on a
    /// macOS that has no such option.
    private static let everyAppQuery: (key: String, everyApp: String)? = {
        guard let key = systemConstant("kAXTrustedCheckOptionTargetBundleIdentifier"),
            let everyApp = systemConstant("kAXTrustedCheckTargetAllApplications")
        else { return nil }
        return (key, everyApp)
    }()

    private static func systemConstant(_ name: String) -> String? {
        let anyLoadedImage = UnsafeMutableRawPointer(bitPattern: -2)  // RTLD_DEFAULT
        return dlsym(anyLoadedImage, name)?.assumingMemoryBound(to: CFString.self).pointee as String?
    }
}
