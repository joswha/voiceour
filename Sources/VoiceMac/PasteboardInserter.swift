import AppKit
import CoreGraphics
import Foundation
import VoiceCore

public final class PasteboardInserter: TextInserting, Sendable {
    private let permissions: PermissionsChecking
    private let tracker: TargetTracking
    private let postPaste: @Sendable () -> Bool
    private let scheduleTransientClear: @Sendable (Int) -> Void
    private let permissionRequestGate = OneShotPermissionRequestGate()

    public init(
        permissions: PermissionsChecking,
        tracker: TargetTracking,
        postPaste: @escaping @Sendable () -> Bool = { PasteboardInserter.postCommandV() },
        scheduleTransientClear: @escaping @Sendable (Int) -> Void = PasteboardInserter.defaultTransientClear
    ) {
        self.permissions = permissions
        self.tracker = tracker
        self.postPaste = postPaste
        self.scheduleTransientClear = scheduleTransientClear
    }

    @concurrent
    public func insert(_ text: String, into target: TargetSnapshot) async -> InsertionOutcome {
        // Policy decisions -- may this class be pasted into, and what does each
        // refusal report -- belong to `InsertionSafetyPolicy`. What is left here
        // is mechanism: pasteboard writes, the permission request, the identity
        // re-checks, and posting the key event.
        //
        // A copy-only disposition still depends on the write landing: when the
        // pasteboard refuses it the text was delivered nowhere, so every branch
        // below reports `pasteboardWriteFailed` rather than claiming a copy.
        if Task.isCancelled { return .failed(reason: "cancelled") }
        let safeText =
            InsertionSafetyPolicy.stripsTrailingNewline(for: target.safety)
            ? stripSingleTrailingNewline(text)
            : text
        if case .copyOnly(let classReason) = InsertionSafetyPolicy.disposition(for: target.safety) {
            guard GeneralPasteboard.copy(safeText, concealed: target.safety == .secure) != nil else {
                return .failed(reason: InsertionSafetyPolicy.pasteboardWriteFailed)
            }
            // Without the access no focus can be inspected, so every ordinary app arrives as
            // `.unknownRisky`. Blaming the field would then follow every dictation and never
            // name what the user can fix. Only the reason changes: the target stays unread, so
            // it stays copy-only. Asked of the reading access itself: before macOS 27.3 the
            // paste preflight keeps its first answer for the life of the process, and would
            // vouch for an access that has been taken away.
            if target.safety == .unknownRisky, permissions.accessibility() != .granted {
                guard permissions.pasteReach == .chosenApps else {
                    return .copiedOnly(reason: InsertionSafetyPolicy.missingSynthPastePermission)
                }
                if permissions.synthPaste(into: target.bundleId) != .granted {
                    return copiedForAppNotChosen(target)
                }
            }
            return .copiedOnly(reason: classReason)
        }
        let isForChosenApps = permissions.pasteReach == .chosenApps
        if isForChosenApps {
            guard permissions.synthPaste(into: target.bundleId) == .granted else {
                guard GeneralPasteboard.copy(safeText) != nil else {
                    return .failed(reason: InsertionSafetyPolicy.pasteboardWriteFailed)
                }
                return copiedForAppNotChosen(target)
            }
        } else if permissions.synthPaste() != .granted {
            let permissionGranted: Bool
            if permissionRequestGate.claim() {
                permissionGranted = await permissions.requestSynthPaste()
            } else {
                permissionGranted = false
            }
            if Task.isCancelled { return .failed(reason: "cancelled") }
            guard permissionGranted else {
                guard GeneralPasteboard.copy(safeText) != nil else {
                    return .failed(reason: InsertionSafetyPolicy.pasteboardWriteFailed)
                }
                return .copiedOnly(reason: InsertionSafetyPolicy.missingSynthPastePermission)
            }
        }
        guard tracker.stillMatches(target) else {
            guard GeneralPasteboard.copy(safeText) != nil else {
                return .failed(reason: InsertionSafetyPolicy.pasteboardWriteFailed)
            }
            return .copiedOnly(reason: InsertionSafetyPolicy.targetChangedBeforeCopy)
        }
        if Task.isCancelled { return .failed(reason: "cancelled") }
        guard let changeCount = GeneralPasteboard.copy(safeText, transient: true) else {
            return .failed(reason: InsertionSafetyPolicy.pasteboardWriteFailed)
        }
        guard tracker.stillMatches(target) else {
            return .copiedOnly(reason: InsertionSafetyPolicy.targetChangedAfterCopy)
        }
        // Past the write the clipboard IS the delivery, so both remaining exits
        // are copy-only rather than failures — and neither schedules the
        // transient clear, which would take the text back.
        if Task.isCancelled { return .copiedOnly(reason: InsertionSafetyPolicy.cancelledAfterCopy) }
        // Under a chosen-apps grant macOS delivers no key an app posts to itself, and Voiceour
        // cannot be one of its own chosen apps, so its own fields take the command instead.
        let isOwnField = isForChosenApps && target.pid == getpid()
        let isPosted = isOwnField ? await Self.pasteIntoOwnField() : postPaste()
        guard isPosted else { return .copiedOnly(reason: InsertionSafetyPolicy.postEventFailed) }
        // Under that grant macOS drops a key meant for an app that was not chosen, and gives no
        // sign of it. The app in front was, but the key goes to whatever takes keys, which can be
        // another app's panel over it. So the words stay on the clipboard, in case that is where
        // they were wanted.
        if !isForChosenApps || isOwnField { scheduleTransientClear(changeCount) }
        return .pasteAttempted
    }

    /// The text is on the clipboard, and macOS may ask about this app next: it does so for one
    /// the user set to Ask First, and shows nothing for one they did not choose. After the copy,
    /// because its question takes the focus.
    private func copiedForAppNotChosen(_ target: TargetSnapshot) -> InsertionOutcome {
        if let bundleID = target.bundleId { permissions.requestSynthPaste(into: bundleID) }
        return .copiedOnly(reason: InsertionSafetyPolicy.appNotChosen)
    }

    @MainActor
    private static func pasteIntoOwnField() -> Bool {
        paste(into: NSApplication.shared.target(forAction: #selector(NSText.paste(_:))))
    }

    /// Every field that takes text is an editable text view. A transcript that can only be
    /// selected answers to the command as well, and ignores it.
    @MainActor
    static func paste(into responder: Any?) -> Bool {
        guard let field = responder as? NSTextView, field.isEditable else { return false }
        field.paste(nil)
        return true
    }

    /// After a successful synthetic paste, wait 1.5 seconds for the target to
    /// service Cmd-V, then drop the dictated text from the clipboard. The
    /// change-count guard leaves anything copied in the meantime untouched.
    public static let defaultTransientClear: @Sendable (Int) -> Void = { changeCount in
        Task.detached(priority: .utility) {
            try? await Task.sleep(nanoseconds: 1_500_000_000)
            GeneralPasteboard.clearIfUnchanged(since: changeCount)
        }
    }

    private func stripSingleTrailingNewline(_ text: String) -> String {
        if text.hasSuffix("\r\n") { return String(text.dropLast(2)) }
        if text.hasSuffix("\n") || text.hasSuffix("\r") { return String(text.dropLast()) }
        return text
    }

    public static func postCommandV() -> Bool {
        guard let down = CGEvent(keyboardEventSource: nil, virtualKey: 9, keyDown: true),
            let up = CGEvent(keyboardEventSource: nil, virtualKey: 9, keyDown: false)
        else {
            return false
        }
        down.flags = .maskCommand
        up.flags = .maskCommand
        // Under a chosen-apps grant macOS refuses every post at the HID tap, which names no
        // app. One at the session tap it checks against the app in front.
        let tap: CGEventTapLocation = AccessibilityGrant.current() == .chosenApps ? .cgSessionEventTap : .cghidEventTap
        down.post(tap: tap)
        up.post(tap: tap)
        return true
    }
}

// `lock` protects the one-shot permission request flag.
private final class OneShotPermissionRequestGate: @unchecked Sendable {
    private let lock = NSLock()
    private var wasClaimed = false

    func claim() -> Bool {
        lock.lock()
        defer { lock.unlock() }
        guard !wasClaimed else { return false }
        wasClaimed = true
        return true
    }
}
