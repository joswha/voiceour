import CoreGraphics
import Foundation
import VoiceCore
import VoiceMac

/// What the reader was sent to System Settings for.
enum PermissionErrand: Equatable {
    /// Pasting, which they have not allowed yet.
    case pasting
    /// The apps Voiceour may paste into, having chosen some before.
    case changingApps
    /// One more of those apps.
    case addingApp(name: String, bundleID: String)
    case microphone

    /// The one app it is about, where it is about one.
    var appName: String? {
        if case .addingApp(let name, _) = self { name } else { nil }
    }
}

/// Where the reader stands in System Settings, as far as its windows and Voiceour's own grant
/// can tell.
///
/// Before the grant nothing may read System Settings' content, so a sheet is known by its size
/// alone. The guide therefore never claims to see what was clicked, and a sheet of an unknown
/// size gets the whole route in outline rather than a guess.
enum PermissionGuideStage: Hashable {
    /// macOS 27.3 and later: Voiceour is not on the list yet.
    case add
    /// The sheet that offers Override System Protections and Choose Apps.
    case choice
    /// The sheet of five warnings.
    case warnings
    /// The sheet that lists the apps Voiceour may paste into.
    case apps
    /// Touch ID or the password.
    case confirm
    /// Another sheet: the route in outline.
    case outline
    /// On the list for chosen apps, and the reader is back to change that.
    case chosen
    /// On the list for chosen apps, and the reader is back to add one more.
    case addApp
    /// macOS 27.0 to 27.2: a switch in the list.
    case turnOn
    case microphone
    /// The microphone's switch is on and macOS asks whether to restart Voiceour.
    case reopen
    /// Nothing is left to do. The reach is pasting's, for a reader who came for that.
    case done(PasteReach)

    init(errand: PermissionErrand, route: PasteGrantRoute, sheets: [CGRect]) {
        var sheet = sheets.first.map { Self.sheet($0.size) }
        // With apps chosen, a sheet of an unknown size is most likely the one that lists them.
        if sheet == .outline, route == .protectionOverride(chosenAppsOnly: true) { sheet = .apps }
        self =
            switch errand {
            case .microphone: sheet == nil ? .microphone : .reopen
            case _ where route == .appSwitch: .turnOn
            case .pasting: sheet ?? .add
            case .changingApps: sheet ?? .chosen
            case .addingApp: sheet ?? .addApp
            }
    }

    /// Sizes from this Mac (740 × 998 pt window, 540 × 915 pt warnings) and from published
    /// captures of macOS 27.3: the choice is 540 × 338, the warnings are 540 wide and 593 to 937
    /// tall with the reader's photos and the screen, authentication is about 260 × 337, and the
    /// chosen apps are 460 wide and 260 tall with the first of them. An alert is as narrow as
    /// authentication and not as tall.
    fileprivate static func sheet(_ size: CGSize) -> PermissionGuideStage {
        switch size.width {
        case ..<360 where size.height >= 250: .confirm
        case 440..<500: .apps
        case 500..<600 where size.height < 460: .choice
        case 500..<600 where size.height >= 540: .warnings
        default: .outline
        }
    }

    /// Its place among the three parts of a first grant on macOS 27.3; nil for everything else.
    /// Confirming has none: macOS asks once for every app, and for each chosen one along the way.
    var step: Int? {
        switch self {
        case .add: 1
        case .choice: 2
        case .warnings, .apps: 3
        case .confirm, .outline, .chosen, .addApp, .turnOn, .microphone, .reopen, .done: nil
        }
    }

    var isDone: Bool {
        if case .done = self { true } else { false }
    }

    static let stepCount = 3
}

/// One trip to System Settings: from the button that sent the reader there until they have what
/// they went for, or leave.
///
/// The guide exists only inside a trip. System Settings opened for anything else, before or
/// after, is never dimmed.
struct PermissionTrip {
    /// What macOS allows by now, as far as the errand goes.
    enum Grant: Equatable {
        case none
        /// Given, though a sheet may hold more for the reader: further apps to choose, or macOS's
        /// question whether to restart Voiceour.
        case given
        /// Given for every app, which leaves nothing to do there.
        case whole
    }

    enum Step: Equatable {
        /// Nothing to stand beside right now: the reader is in another app, or not there yet.
        case wait
        /// System Settings has come forward and its window is on the way.
        case opening
        /// What the card says beside these windows: the last stage that was certain.
        case guide(SystemSettingsWindows, PermissionGuideStage)
        /// Nothing is left to do. The windows are there while the reader still is, so taking them
        /// back finishes what they started rather than interrupting something else.
        case arrived(SystemSettingsWindows?)
        /// The reader closed System Settings, never got to it, or is back without a change.
        case over
    }

    private let errand: PermissionErrand
    /// The reader had it before and came to change it, so having it is no news.
    private let hadGrant: Bool
    private let startedAt: Date
    /// When System Settings was last in front, or the trip began.
    private var lastSeen: Date
    private var sawSettings = false
    /// What the card says, nil before System Settings was ever in front.
    private var stage: PermissionGuideStage?
    /// What its sheets say now, and since when.
    private var candidate: (stage: PermissionGuideStage, since: Date)?
    /// Whether a sheet was open at the last look. On another Space, or hidden, it stays so.
    private var isSheetOpen = false
    /// The last sheet seen open since the grant was there.
    private var lastSheet: PermissionGuideStage?
    /// Since when nothing has been left to do there.
    private var doneSince: Date?

    init(_ errand: PermissionErrand, hadGrant: Bool = false, startedAt: Date) {
        self.errand = errand
        self.hadGrant = hadGrant
        self.startedAt = startedAt
        lastSeen = startedAt
    }

    /// `isBack` while Voiceour is the active app again.
    mutating func next(
        _ reading: SystemSettingsReading, grant: Grant, route: PasteGrantRoute, isBack: Bool = false, at now: Date
    ) -> Step {
        let windows: SystemSettingsWindows? = if case .onScreen(let windows) = reading { windows } else { nil }
        if let windows {
            isSheetOpen = !windows.sheets.isEmpty
            if grant != .none, let sheet = windows.sheets.first {
                lastSheet = PermissionGuideStage.sheet(sheet.size)
            }
        }
        doneSince = isDone(grant) ? doneSince ?? now : nil
        if let doneSince, grant == .whole || now.timeIntervalSince(doneSince) >= pause {
            return .arrived(windows.flatMap { $0.isFrontmost ? $0 : nil })
        }
        // Nothing else tells that a reader who only looked at what they had is done with it.
        if hadGrant, isBack, stage != nil { return .over }

        switch reading {
        case .onScreen(let windows) where windows.isFrontmost:
            sawSettings = true
            lastSeen = now
            let read = PermissionGuideStage(errand: errand, route: route, sheets: windows.sheets)
            if read != candidate?.stage { candidate = (read, now) }
            let unchangedFor = now.timeIntervalSince(candidate?.since ?? now)
            if stage == nil || doneSince == nil && unchangedFor >= settlingTime(of: read, grant) { stage = read }
            return .guide(windows, stage ?? read)
        case .opening where stage == nil && now.timeIntervalSince(startedAt) < Self.openingTime:
            sawSettings = true
            return .opening
        case .onScreen, .offScreen, .opening:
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

    /// macOS counts chosen apps from the first one on, in a sheet that stays open for more. A
    /// reader who had some before is done once that sheet has closed, whatever they changed in it.
    private func isDone(_ grant: Grant) -> Bool {
        switch grant {
        case .none: false
        case .given: !isSheetOpen && (!hadGrant || lastSheet == .apps)
        case .whole: true
        }
    }

    /// How long nothing more may come before the reader is taken back. macOS asks whether to
    /// restart Voiceour a moment after it has stored the microphone's switch. A sheet of chosen
    /// apps may give way to the one for the password, and a grant that has just been taken away
    /// still reads as there for half a second (`GrantSettling`).
    private var pause: TimeInterval {
        guard errand == .microphone else { return 0.75 }
        return lastSheet == nil ? 1 : 0
    }

    /// How long the sheets have to say the same thing before the card says it. macOS grows one
    /// sheet into the next in place, mostly through sizes that belong to neither. And it closes
    /// the password's a moment before it has stored the grant: the card would fall back to the
    /// sheets beneath for that moment, only to say right after that all is done.
    private func settlingTime(of next: PermissionGuideStage, _ grant: Grant) -> TimeInterval {
        if stage == .confirm, grant == .none { return 0.6 }
        return next == .outline ? 0.3 : 0.05
    }

    static let patience: TimeInterval = 5 * 60
    /// System Settings takes about a second to open its window. In front without one for longer,
    /// it has been minimized or is not coming.
    private static let openingTime: TimeInterval = 4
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
    ///
    /// The card's top edge keeps one height beside the window, whatever sheet is open: macOS
    /// centres its sheets, so that height is level with the smaller ones, and a card that went up
    /// and down with each of them would never come to rest.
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
        let top = window.midY + topAboveCentre
        for side in [first, first.other] {
            if let frame = frame(card, side, of: whole, top: top, in: visible) { return (frame, side) }
        }
        if let sheet {
            for side in [first, first.other] {
                if let frame = frame(card, side, of: sheet, top: top, in: visible) { return (frame, side) }
            }
            return nil
        }
        let content = window.divided(
            atDistance: sidebarWidth, from: sidebar == .left ? .minXEdge : .maxXEdge
        ).remainder
        return frame(card, sidebar, of: content, top: min(top, window.maxY - titleBar), in: visible)
            .map { ($0, sidebar) }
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
    /// Half the height of the sheet with the choice and of the password's, 338 pt on macOS 27.
    private static let topAboveCentre: CGFloat = 169
    /// System Settings' sidebar and title bar, 232 pt and 52 pt on macOS 27.4; the card keeps a
    /// little further off the content and leaves the window's buttons free.
    private static let sidebarWidth: CGFloat = 228
    private static let titleBar: CGFloat = 60
}
