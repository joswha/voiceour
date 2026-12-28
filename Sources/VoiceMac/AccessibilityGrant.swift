import AppKit
import ApplicationServices
import Foundation

/// How far the access this process holds in System Settings reaches.
///
/// macOS 27.3 split the old Accessibility list in two. An app that is not an assistive
/// technology is now added to System & App Protection Override, either for every app or,
/// through Choose Apps, only for the ones the user picks. A chosen-apps grant makes
/// `AXIsProcessTrusted()` true as well, though macOS then answers and delivers for those apps
/// alone, and an active event tap hears no key at all. So neither may be taken for the other:
/// the Fn/Globe tap needs `full`, and reading or pasting asks ``covers(_:)`` first.
public enum AccessibilityGrant: Equatable, Sendable {
    case none
    /// macOS 27.3 and later: trusted for the apps the user chose and for no others.
    case chosenApps
    /// Trusted for every app: the only kind before macOS 27.3.
    case full

    /// Asked anew each time, because the user can change it while the app runs, except in the
    /// moment after a change (``GrantSettling``). Never prompts.
    public static func current() -> AccessibilityGrant { settling.current(read: ask) }

    /// Whether the grant reaches this app. Ask this before asking the app anything: one the
    /// user did not choose refuses, and for one they set to Ask First the request can put
    /// macOS's question on screen. Never prompts.
    static func covers(_ bundleIdentifier: String?) -> Bool {
        switch current() {
        case .none: return false
        case .full: return true
        case .chosenApps:
            guard let bundleIdentifier, let query = targetQuery else { return false }
            // No app can be among its own chosen ones, and none needs to be to read itself.
            if bundleIdentifier == Bundle.main.bundleIdentifier { return true }
            // Not while a change is being stored; see ``GrantSettling``.
            guard settling.held() == nil else { return false }
            return AXIsProcessTrustedWithOptions([query.key: bundleIdentifier] as CFDictionary)
        }
    }

    /// Whether macOS has stored access to every app by now, asked past the answer this process
    /// holds. Only that access reaches an app nobody can have chosen, because there is none by
    /// that name.
    fileprivate static func reachesEveryAppNow() -> Bool {
        guard let query = targetQuery else { return false }
        return AXIsProcessTrustedWithOptions([query.key: "com.voiceour.no-such-app"] as CFDictionary)
    }

    static func covers(pid: pid_t) -> Bool {
        covers(NSRunningApplication(processIdentifier: pid)?.bundleIdentifier)
    }

    /// Has macOS ask the user about this app, which it does for one set to Ask First.
    static func ask(about bundleIdentifier: String) {
        guard let query = targetQuery else { return }
        _ = AXIsProcessTrustedWithOptions([query.key: bundleIdentifier, promptKey: true] as CFDictionary)
    }

    /// `kAXTrustedCheckOptionPrompt`, an `extern CFStringRef` that Swift imports as a mutable
    /// global and Swift 6 refuses to read. The value was read back from the symbol on macOS 27
    /// (26A428).
    static let promptKey = "AXTrustedCheckOptionPrompt"

    private static let settling = GrantSettling.observing()

    private static func ask() -> AccessibilityGrant {
        guard AXIsProcessTrusted() else { return .none }
        guard let query = targetQuery else { return .full }
        return AXIsProcessTrustedWithOptions([query.key: query.everyApp] as CFDictionary) ? .full : .chosenApps
    }

    /// Whether this macOS can limit a grant to chosen apps: 27.3 and later.
    public static var canBeLimited: Bool { targetQuery != nil }

    /// The option that asks about particular apps, and its value for every app. Looked up in
    /// the running system rather than linked, so the package still builds against any macOS 27
    /// SDK; nil on a macOS that has no such option.
    private static let targetQuery: (key: String, everyApp: String)? = {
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
///
/// The question about a particular app always goes to macOS and is held by nobody, so it can tell
/// that access to every app is there, and that is then the answer to go by. The pause goes on all
/// the same, because access that is just being taken away is there for a moment longer too.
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

    @objc private func accessChanged() {
        let change = ContinuousClock.now
        noteChange(at: change)
        Task.detached(priority: .userInitiated) { [weak self] in
            while let self, held() != nil {
                if AccessibilityGrant.reachesEveryAppNow() { return noteFullAccess(after: change) }
                try? await Task.sleep(for: .milliseconds(10))
            }
        }
    }

    func noteChange(at instant: ContinuousClock.Instant) {
        lock.withLock { changedAt = instant }
    }

    /// Access to every app is there, seen after the change announced at `instant` and before any
    /// other.
    func noteFullAccess(after instant: ContinuousClock.Instant) {
        lock.withLock { if changedAt == instant { last = .full } }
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
