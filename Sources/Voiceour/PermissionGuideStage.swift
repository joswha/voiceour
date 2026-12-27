import CoreGraphics
import Foundation
import VoiceCore
import VoiceMac

/// What the reader was sent to System Settings for.
enum PermissionErrand: Equatable {
    case pasting
    case microphone
}

/// Where the reader stands in System Settings, as far as its windows and Voiceour's own grant
/// can tell.
///
/// Before the grant nothing may read System Settings' content, so a sheet is known by its size
/// alone. The guide therefore never claims to see what was clicked, and a sheet of an unknown
/// size gets the whole route in outline rather than a guess.
enum PermissionGuideStage: Equatable {
    /// macOS 27.3 and later: Voiceour is not on the list yet.
    case add
    /// The sheet that offers Override System Protections and Choose Apps.
    case choice
    /// The sheet of five warnings.
    case warnings
    /// Touch ID or the password.
    case confirm
    /// Another sheet: the route in outline.
    case outline
    /// On the list for chosen apps only, which cannot paste.
    case limited
    /// macOS 27.0 to 27.2: a switch in the list.
    case turnOn
    case microphone
    /// The microphone's switch is on and macOS asks whether to restart Voiceour.
    case reopen
    /// macOS granted it.
    case done

    init(errand: PermissionErrand, isGranted: Bool, route: PasteGrantRoute, sheets: [CGRect]) {
        self =
            switch (errand, isGranted, route) {
            case (_, true, _): .done
            case (.microphone, false, _): sheets.isEmpty ? .microphone : .reopen
            case (.pasting, false, .appSwitch): .turnOn
            case (.pasting, false, .protectionOverride(chosenAppsOnly: true)): .limited
            case (.pasting, false, .protectionOverride(chosenAppsOnly: false)):
                sheets.first.map { Self.sheet($0.size) } ?? .add
            }
    }

    /// Sizes from this Mac (740 × 998 pt window, 540 × 915 pt warnings) and from published
    /// captures of macOS 27.3: the choice is 540 × 338, the warnings are 540 wide and 593 to 937
    /// tall with the reader's photos and the screen, authentication is about 260 × 337, and an
    /// app's own sheet is 460 wide. An alert is as narrow as authentication and not as tall.
    private static func sheet(_ size: CGSize) -> PermissionGuideStage {
        switch size.width {
        case ..<360 where size.height >= 250: .confirm
        case 500..<600 where size.height < 460: .choice
        case 500..<600 where size.height >= 540: .warnings
        default: .outline
        }
    }

    /// Its place among the four parts of the macOS 27.3 route; nil where there is one part only.
    var step: Int? {
        switch self {
        case .add: 1
        case .choice: 2
        case .warnings: 3
        case .confirm: 4
        case .outline, .limited, .turnOn, .microphone, .reopen, .done: nil
        }
    }

    static let stepCount = 4
}

/// One trip to System Settings: from the button that sent the reader there until macOS grants
/// what they went for, or they leave.
///
/// The guide exists only inside a trip. System Settings opened for anything else, before or
/// after, is never dimmed.
struct PermissionTrip {
    enum Step: Equatable {
        /// Nothing to stand beside right now: System Settings is still opening, or the reader is
        /// in another app.
        case wait
        /// Not steady while a sheet is changing size: macOS grows one sheet into the next in
        /// place, and a size in between belongs to neither.
        case guide(SystemSettingsWindows, isSteady: Bool)
        /// Granted. The windows are there while the reader still is, so taking them back to
        /// Voiceour finishes what they started rather than interrupting something else.
        case arrived(SystemSettingsWindows?)
        /// The reader closed System Settings, or never got to it.
        case over
    }

    private let errand: PermissionErrand
    /// When System Settings was last in front, or the trip began.
    private var lastSeen: Date
    private var sawSettings = false
    /// The sizes of the last reading's sheets, nil before the first.
    private var sheetSizes: [CGSize]?
    /// When the microphone was first seen allowed, and whether macOS has asked about it since.
    private var allowedAt: Date?
    private var wasAsked = false

    init(_ errand: PermissionErrand, startedAt: Date) {
        self.errand = errand
        lastSeen = startedAt
    }

    mutating func next(_ reading: SystemSettingsReading, isGranted: Bool, at now: Date) -> Step {
        if isGranted {
            guard case .onScreen(let windows) = reading, windows.isFrontmost else { return .arrived(nil) }
            return errand == .microphone && isQuestionDue(windows, at: now) ? guide(windows) : .arrived(windows)
        }
        switch reading {
        case .onScreen(let windows) where windows.isFrontmost:
            sawSettings = true
            lastSeen = now
            return guide(windows)
        case .onScreen, .offScreen:
            sawSettings = true
        case .notRunning:
            // Closing its window quits System Settings.
            if sawSettings { return .over }
        }
        // Long enough to answer the alert that macOS 27.0 to 27.2 puts first and to look
        // something up in another app; short enough that a forgotten trip never dims System
        // Settings the next time it is opened.
        return now.timeIntervalSince(lastSeen) < Self.patience ? .wait : .over
    }

    /// Whether macOS is asking, or about to ask, to restart Voiceour. It does so a moment after
    /// it has stored the switch, and nothing may come between the reader and that question.
    private mutating func isQuestionDue(_ windows: SystemSettingsWindows, at now: Date) -> Bool {
        if !windows.sheets.isEmpty {
            wasAsked = true
            return true
        }
        let since = allowedAt ?? now
        allowedAt = since
        return !wasAsked && now.timeIntervalSince(since) < Self.questionDelay
    }

    private static let questionDelay: TimeInterval = 1

    private mutating func guide(_ windows: SystemSettingsWindows) -> Step {
        let sizes = windows.sheets.map(\.size)
        defer { sheetSizes = sizes }
        return .guide(windows, isSteady: sheetSizes == nil || sheetSizes == sizes)
    }

    static let patience: TimeInterval = 5 * 60
}

/// Where the guide's card stands beside System Settings.
///
/// Never over a sheet, whose warnings the reader has to be able to read whole, and over the
/// window itself only where a small display leaves no other room: the sidebar, or the margin a
/// sheet already covers up. Rectangles are AppKit global coordinates, +y up.
enum PermissionGuidePlacement {
    enum Side: Equatable {
        case left
        case right

        var other: Side { self == .left ? .right : .left }
    }

    /// `sidebar` is the side System Settings keeps its sidebar on. `preferring` is where the card
    /// already stands, so it changes sides only when it no longer fits. Nil when the display has
    /// no room: a card that covered a warning would be worse than none.
    static func place(
        card: CGSize,
        window: CGRect,
        sheet: CGRect?,
        visible: CGRect,
        sidebar: Side = .left,
        preferring: Side? = nil
    ) -> (frame: CGRect, side: Side)? {
        guard card.height <= visible.height - 2 * margin else { return nil }
        let first = preferring ?? .right
        let whole = sheet.map(window.union) ?? window
        for side in [first, first.other] {
            if let frame = frame(card, side, of: whole, top: (sheet ?? window).maxY, in: visible) {
                return (frame, side)
            }
        }
        if let sheet {
            for side in [first, first.other] {
                if let frame = frame(card, side, of: sheet, top: sheet.maxY, in: visible) { return (frame, side) }
            }
            return nil
        }
        let content = window.divided(
            atDistance: sidebarWidth, from: sidebar == .left ? .minXEdge : .maxXEdge
        ).remainder
        return frame(card, sidebar, of: content, top: window.maxY - titleBar, in: visible).map { ($0, sidebar) }
    }

    private static func frame(
        _ card: CGSize, _ side: Side, of keepClear: CGRect, top: CGFloat, in visible: CGRect
    ) -> CGRect? {
        let x = side == .right ? keepClear.maxX + gap : keepClear.minX - gap - card.width
        guard x >= visible.minX + margin, x + card.width <= visible.maxX - margin else { return nil }
        let highest = min(top, visible.maxY - margin) - card.height
        return CGRect(origin: CGPoint(x: x, y: max(highest, visible.minY + margin)), size: card)
    }

    /// Between the card and what it must leave clear.
    static let gap: CGFloat = 16
    /// Between the card and the edge of the display.
    static let margin: CGFloat = 12
    /// System Settings' sidebar and title bar, 232 pt and 52 pt on macOS 27.4; the card keeps a
    /// little further off the content and leaves the window's buttons free.
    private static let sidebarWidth: CGFloat = 228
    private static let titleBar: CGFloat = 60
}
