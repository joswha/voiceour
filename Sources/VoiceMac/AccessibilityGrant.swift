import ApplicationServices
import Foundation

/// How far the access this process holds in System Settings reaches.
///
/// macOS 27.3 split the old Accessibility list in two. An app that is not an assistive
/// technology is now added to System & App Protection Override, either for every app or,
/// through Choose Apps, only for the ones the user picks. A chosen-apps grant still makes
/// `AXIsProcessTrusted()` true, but macOS drops what the process posts at the HID event tap,
/// where Voiceour posts Cmd-V, and an active event tap hears no key. Pasting and the Fn/Globe
/// tap, as Voiceour does them, both need the whole grant, so a chosen-apps grant must never
/// read as one.
public enum AccessibilityGrant: Equatable, Sendable {
    case none
    /// macOS 27.3 and later: trusted for the apps the user chose and for no others.
    case chosenApps
    /// Trusted for every app: the only kind before macOS 27.3.
    case full

    /// Asked anew each time, because the user can change it while the app runs, except in the
    /// moment after a change (``GrantSettling``). Never prompts.
    public static func current() -> AccessibilityGrant { settling.current(read: ask) }

    /// Whether Voiceour may read another app's focus at all, for which a grant of either reach
    /// will do: macOS then answers for the apps it covers.
    static var allowsReading: Bool { settling.held().map { $0 != .none } ?? AXIsProcessTrusted() }

    private static let settling = GrantSettling.observing()

    private static func ask() -> AccessibilityGrant {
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

/// Keeps the last answer for a moment after macOS announces a change.
///
/// `AXIsProcessTrusted()` holds one answer for the whole process and asks macOS again only at
/// the first call after the notification below. macOS posts that a few milliseconds before the
/// change is stored, so a call in between takes the old answer and holds it until the next
/// change: a grant just given would go unseen until Voiceour was relaunched. Measured by
/// https://github.com/hidekingerz/tatami/pull/59; whoever polls for a grant is bound to hit it.
// `lock` protects both properties.
final class GrantSettling: NSObject, @unchecked Sendable {
    private let lock = NSLock()
    private var last: AccessibilityGrant?
    private var changedAt: ContinuousClock.Instant?

    static func observing() -> GrantSettling {
        let settling = GrantSettling()
        // At once, because AppKit otherwise holds the notification back until Voiceour is the
        // active app, and the change is made in System Settings.
        DistributedNotificationCenter.default().addObserver(
            settling,
            selector: #selector(accessChanged),
            name: Notification.Name("com.apple.accessibility.api"),
            object: nil,
            suspensionBehavior: .deliverImmediately
        )
        return settling
    }

    @objc private func accessChanged() { noteChange(at: .now) }

    func noteChange(at instant: ContinuousClock.Instant) {
        lock.withLock { changedAt = instant }
    }

    /// The answer to go by while a change is being stored; nil when macOS may be asked.
    func held(at now: ContinuousClock.Instant = .now) -> AccessibilityGrant? {
        lock.withLock {
            guard let changedAt, now - changedAt < Self.pause else { return nil }
            return last
        }
    }

    func current(at now: ContinuousClock.Instant = .now, read: () -> AccessibilityGrant) -> AccessibilityGrant {
        if let held = held(at: now) { return held }
        let answer = read()
        lock.withLock { last = answer }
        return answer
    }

    static let pause = Duration.milliseconds(500)
}
