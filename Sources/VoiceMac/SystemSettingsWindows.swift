import AppKit
import CoreGraphics

/// Where System Settings stands on screen, in the window list's own terms.
///
/// Rectangles are global Quartz coordinates: points, origin at the primary display's top-left,
/// +y down.
public struct SystemSettingsWindows: Equatable, Sendable {
    /// The app's one main window.
    public var main: CGRect
    /// The sheets over it, frontmost first.
    public var sheets: [CGRect]
    /// The rearmost window System Settings shows here. A window ordered below it lies under
    /// everything of System Settings', the menus and file panels the window list leaves out
    /// included.
    public var rearmost: CGWindowID
    /// The ordinary window directly behind `rearmost`, nil when there is none.
    public var behind: CGWindowID?
    /// Whether System Settings is the app in front.
    public var isFrontmost: Bool

    public init(main: CGRect, sheets: [CGRect], rearmost: CGWindowID, behind: CGWindowID?, isFrontmost: Bool) {
        self.main = main
        self.sheets = sheets
        self.rearmost = rearmost
        self.behind = behind
        self.isFrontmost = isFrontmost
    }
}

public enum SystemSettingsReading: Equatable, Sendable {
    case notRunning
    /// Running with no main window on screen: minimized, on another Space, or still starting.
    case offScreen
    /// The app in front, with no main window on screen yet.
    case opening
    case onScreen(SystemSettingsWindows)
}

public protocol SystemSettingsWindowReading: Sendable {
    func read() -> SystemSettingsReading
}

/// Reads the window list, which answers for another app's windows without any permission: their
/// bounds, owner, level and order, never a title or a pixel. That is what lets a guide follow
/// System Settings while the reader is still there to grant the first permission.
public struct SystemSettingsWindowReader: SystemSettingsWindowReading {
    public static let bundleIdentifier = "com.apple.systempreferences"

    public init() {}

    public func read() -> SystemSettingsReading {
        let instances = NSRunningApplication.runningApplications(withBundleIdentifier: Self.bundleIdentifier)
        guard let settings = instances.first(where: { !$0.isTerminated }) else { return .notRunning }
        let owner = settings.processIdentifier
        let isFrontmost = NSWorkspace.shared.frontmostApplication?.processIdentifier == owner
        guard
            let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
                as? [[String: Any]],
            let windows = Self.arrangement(
                of: list.compactMap(Window.init),
                owner: owner,
                isFrontmost: isFrontmost
            )
        else { return isFrontmost ? .opening : .offScreen }
        return .onScreen(windows)
    }

    /// One ordinary window of the list.
    struct Window: Equatable {
        var number: CGWindowID
        var owner: pid_t
        var frame: CGRect

        init(number: CGWindowID, owner: pid_t, frame: CGRect) {
            self.number = number
            self.owner = owner
            self.frame = frame
        }

        /// Nil for a window at another level: menus, the menu bar, the Dock and floating panels
        /// neither are System Settings' windows nor take part in the order below them.
        init?(_ entry: [String: Any]) {
            guard (entry[kCGWindowLayer as String] as? NSNumber)?.intValue == 0,
                let number = (entry[kCGWindowNumber as String] as? NSNumber)?.uint32Value,
                let owner = (entry[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value,
                let bounds = entry[kCGWindowBounds as String] as? [String: Any],
                let frame = CGRect(dictionaryRepresentation: bounds as CFDictionary)
            else { return nil }
            self.init(number: number, owner: owner, frame: frame)
        }
    }

    /// Picks System Settings' windows out of a front-to-back list, or nil without a main window.
    ///
    /// The main window is the widest one, not the largest: the sheet of warnings is narrower but
    /// can be taller than the window it belongs to. The panes are drawn by extensions, which own
    /// a twin right behind each window, so a twin counts as System Settings' too when it comes to
    /// what lies furthest back.
    static func arrangement(of windows: [Window], owner: pid_t, isFrontmost: Bool) -> SystemSettingsWindows? {
        let own = windows.filter { $0.owner == owner && $0.frame.width >= 200 && $0.frame.height >= 200 }
        guard let main = own.max(by: { $0.frame.width < $1.frame.width }), main.frame.width >= Self.mainMinWidth
        else { return nil }
        let sheets = own.filter { window in
            window.number != main.number && window.frame.width < main.frame.width
                && window.frame.intersects(main.frame)
                && abs(window.frame.midX - main.frame.midX) <= Self.sheetCentreTolerance
        }
        let numbers = [main.number] + sheets.map(\.number)
        guard var last = windows.lastIndex(where: { numbers.contains($0.number) }) else { return nil }
        while last + 1 < windows.count, isTwin(windows[last + 1].frame, of: main.frame) { last += 1 }
        return SystemSettingsWindows(
            main: main.frame,
            sheets: sheets.map(\.frame),
            rearmost: windows[last].number,
            behind: last + 1 < windows.count ? windows[last + 1].number : nil,
            isFrontmost: isFrontmost
        )
    }

    /// A twin follows a window that is being resized or dragged a little late, so its frame is
    /// only near the window's. Another app's window that happens to match merely stays ungreyed.
    private static func isTwin(_ frame: CGRect, of window: CGRect) -> Bool {
        abs(frame.minX - window.minX) <= twinLag && abs(frame.maxX - window.maxX) <= twinLag
            && abs(frame.minY - window.minY) <= twinLag && abs(frame.maxY - window.maxY) <= twinLag
    }

    private static let twinLag: CGFloat = 80
    /// Below this a window of System Settings' is a sheet or a prompt standing alone while the
    /// main window is still on its way.
    private static let mainMinWidth: CGFloat = 640
    /// A sheet is centred on its window.
    private static let sheetCentreTolerance: CGFloat = 24
}
