import AppKit
import SwiftUI
import VoiceCore
import VoiceMac

/// Goes with a reader to System Settings and brings them back.
@MainActor
protocol PermissionGuiding: AnyObject {
    /// Whether a trip is under way, on screen or waiting for System Settings to come forward.
    var isGuiding: Bool { get }
    func begin(_ errand: PermissionErrand)
    func end()
}

extension DictationCoordinator {
    /// Takes the reader to the list that grants the access pasting needs.
    ///
    /// From macOS 27.3 every press also asks for it, which shows nothing: asking is what puts
    /// Voiceour under Recently Requested, and macOS drops it from there after a few minutes.
    /// Before that a request raises an alert with its own way to the list, so there a press does
    /// one or the other: opened together, System Settings and the guide's grey would come up over
    /// the question. `openingList` false leaves the way to the alert.
    ///
    /// With chosen apps Voiceour is on the list already: there is nothing to ask for, only the
    /// apps to change.
    func askForPasting(openingList: Bool = true) {
        let permissions = permissions
        let isChange = permissions.pasteReach == .chosenApps
        rememberPastingAnswer(declined: false)
        permissionGuide?.begin(isChange ? .changingApps : .pasting)
        Task {
            let raisesAlert = permissions.pasteGrantRoute() == .appSwitch
            if !isChange, !raisesAlert || !openingList { _ = await permissions.requestSynthPaste() }
            if !raisesAlert || openingList { SystemSettingsPane.pasting.open() }
        }
    }

    /// Takes the reader to the Microphone list, the only place a refused microphone can be
    /// allowed again. The menu offers it after a silent recording as well, when there is nothing
    /// there to switch on and so nothing to guide to.
    func openMicrophoneSettings() {
        if permissions.microphone() != .granted { permissionGuide?.begin(.microphone) }
        SystemSettingsPane.microphone.open()
    }

    /// Takes the reader to that list for one more app, where they chose the ones Voiceour may
    /// paste into.
    func allowPasting(into app: String, bundleID: String) {
        // Taken off the list since the menu made its offer, Voiceour has to be added first.
        guard permissions.pasteReach != .none else { return askForPasting() }
        permissionGuide?.begin(.addingApp(name: app, bundleID: bundleID))
        SystemSettingsPane.pasting.open()
    }
}

/// Greys the display behind System Settings and stands a card beside it that says, stage by
/// stage, what to do there and why Voiceour asks.
///
/// Two windows, and neither ever comes between the reader and macOS. The grey one is ordered
/// directly under System Settings, so no warning, menu or file panel of its is dimmed or
/// covered; it takes no clicks, so a press on it reaches the app beneath and that app's coming
/// forward puts the guide away. The card never lies over a sheet (``PermissionGuidePlacement``),
/// and where it has no room the grey stays away too: unexplained, it would only be in the way.
/// Neither takes focus: System Settings stays the active app throughout.
///
/// macOS sends no notice when another app's window moves or opens a sheet, so the window list is
/// read again and again, but only during a trip the reader began.
@MainActor
final class PermissionGuideController: PermissionGuiding {
    private weak var coordinator: DictationCoordinator?
    private let reader: SystemSettingsWindowReading
    private var trip: Task<Void, Never>?
    private var scrim: PermissionGuidePanel?
    private var card: PermissionGuidePanel?
    private var host: PermissionGuideHostingView?
    /// What the card was last built for. Kept while the guide is hidden, so coming back to an
    /// unchanged stage neither rebuilds the card nor speaks it again.
    private var built: (stage: PermissionGuideStage, mayDecline: Bool, size: CGSize)?
    /// The titles spoken in this trip. macOS returns to the sheet of chosen apps after every
    /// password, and hearing the whole card again each time would only be in the way.
    private var spoken: Set<String> = []
    private var side: PermissionGuidePlacement.Side?
    private var isShown = false

    init(coordinator: DictationCoordinator, reader: SystemSettingsWindowReading = SystemSettingsWindowReader()) {
        self.coordinator = coordinator
        self.reader = reader
    }

    var isGuiding: Bool { trip != nil }

    func begin(_ errand: PermissionErrand) {
        end()
        // The launches that may put nothing in front of the reader; see ``ConsolePresentation``.
        guard ConsolePresentation.managesPresentation else { return }
        trip = Task { [weak self] in
            await self?.follow(errand)
            // A cancelled trip has already been replaced or ended by whoever cancelled it.
            if !Task.isCancelled { self?.trip = nil }
        }
    }

    func end() {
        trip?.cancel()
        trip = nil
        dismiss()
    }

    // MARK: - The trip

    private func follow(_ firstErrand: PermissionErrand) async {
        guard let permissions = coordinator?.permissions else { return }
        var errand = firstErrand
        var trip = PermissionTrip(errand, hadGrant: Self.grant(for: errand, permissions) != .none, startedAt: Date())
        var lastFrame: CGRect?
        var movedAt = Date.distantPast
        while !Task.isCancelled, coordinator != nil {
            let now = Date()
            let reach = permissions.pasteReach
            if errand != .microphone, errand != .pasting, reach == .none {
                // Taken off the list, which is how a reach is changed, Voiceour has to be added
                // like a new app. The card sends the reader to Recently Requested for that, and
                // macOS lists there only what asked without any access.
                _ = await permissions.requestSynthPaste()
                guard !Task.isCancelled else { return }
                errand = .pasting
                trip = PermissionTrip(errand, startedAt: now)
            }
            let grant = Self.grant(for: errand, permissions)
            switch trip.next(reader.read(), grant: grant, isBack: NSApp.isActive, at: now) {
            case .wait:
                hide()
            case .guide(let windows, let isSteady):
                if windows.main != lastFrame {
                    lastFrame = windows.main
                    movedAt = now
                }
                let stage = PermissionGuideStage(
                    errand: errand, route: permissions.pasteGrantRoute(), sheets: windows.sheets)
                show(
                    isSteady ? stage : built?.stage ?? stage, for: errand,
                    mayDecline: errand == .pasting && grant == .none, beside: windows)
            case .arrived(let windows):
                // The menu's offer to add this app has been taken.
                if errand.appName != nil { coordinator?.lastDeliveredBundleID = nil }
                await sayGoodbye(errand, reach, beside: windows)
                return
            case .over:
                dismiss()
                return
            }
            // Every frame while the window is being dragged, so the card keeps up with it; ten
            // times a second at rest, which is as soon as a new sheet needs its words.
            let isMoving = now.timeIntervalSince(movedAt) < 0.5
            try? await Task.sleep(for: .milliseconds(!isShown ? 300 : isMoving ? 16 : 100))
        }
    }

    private static func grant(
        for errand: PermissionErrand, _ permissions: PermissionsChecking
    ) -> PermissionTrip.Grant {
        if errand == .microphone { return permissions.microphone() == .granted ? .given : .none }
        switch permissions.pasteReach {
        case .none: return .none
        case .everyApp: return .whole
        case .chosenApps:
            guard case .addingApp(_, let bundleID) = errand else { return .given }
            return permissions.synthPaste(into: bundleID) == .granted ? .given : .none
        }
    }

    /// Says it worked and takes the reader back, which is where the setup goes on. Someone who
    /// goes to another app first is left there.
    private func sayGoodbye(
        _ errand: PermissionErrand, _ reach: PasteReach, beside windows: SystemSettingsWindows?
    ) async {
        var windows = windows
        let isOver = ContinuousClock.now + .milliseconds(1_200)
        while let beside = windows, ContinuousClock.now < isOver {
            show(.done(reach), for: errand, mayDecline: false, beside: beside)
            try? await Task.sleep(for: .milliseconds(100))
            guard !Task.isCancelled else { return }
            if case .onScreen(let now) = reader.read(), now.isFrontmost { windows = now } else { windows = nil }
        }
        dismiss()
        guard windows != nil else { return }
        guard case .addingApp(_, let bundleID) = errand else {
            ConsolePresentation.returnFromSystemSettings()
            return
        }
        // Where they were dictating, not Voiceour, unless they have quit it since. Opened, because
        // an app that is not the active one cannot bring another forward.
        let running = NSRunningApplication.runningApplications(withBundleIdentifier: bundleID).first
        guard let app = running?.bundleURL else { return }
        _ = try? await NSWorkspace.shared.openApplication(at: app, configuration: NSWorkspace.OpenConfiguration())
    }

    /// Not Now on the card is the setup's own Not Now: the reader has answered, so they go back.
    private func decline() {
        end()
        coordinator?.declinePasting()
        ConsolePresentation.returnFromSystemSettings()
    }

    // MARK: - The windows

    private func show(
        _ stage: PermissionGuideStage, for errand: PermissionErrand, mayDecline: Bool,
        beside windows: SystemSettingsWindows
    ) {
        let height = CGDisplayBounds(CGMainDisplayID()).height
        let frame = { RecordingOverlayFocusTracker.appKitFrame(quartz: $0, primaryDisplayHeight: height) }
        let window = frame(windows.main)
        let scrim = scrim ?? makeScrim()
        let card = card ?? makeCard()
        guard let screen = Self.screen(holding: window),
            let placed = PermissionGuidePlacement.place(
                card: build(stage, for: errand, mayDecline: mayDecline),
                window: window,
                sheet: windows.sheets.isEmpty ? nil : windows.sheets.map(frame).reduce(CGRect.null) { $0.union($1) },
                visible: screen.visibleFrame,
                sidebar: Self.sidebarSide,
                preferring: side
            )
        else {
            hide()
            return
        }
        if !isShown {
            scrim.alphaValue = 0
            card.alphaValue = 0
        }

        if scrim.frame != screen.frame { scrim.setFrame(screen.frame, display: true) }
        // Ordering below another app's window is a placement, not a bond: a window that comes
        // forward in between ends it, so it is put right as soon as it is seen.
        if !scrim.isVisible || windows.behind.map(Int.init) != scrim.windowNumber {
            scrim.order(.below, relativeTo: Int(windows.rearmost))
        }

        side = placed.side
        if card.frame != placed.frame { card.setFrame(placed.frame, display: true) }
        if !card.isVisible { card.orderFrontRegardless() }

        guard !isShown else { return }
        isShown = true
        NSAnimationContext.runAnimationGroup { context in
            context.duration = prefersReducedMotion ? 0 : VoiceourMotion.standardDuration
            scrim.animator().alphaValue = 1
            card.animator().alphaValue = 1
        }
    }

    /// At once rather than faded: the reader has turned to something else.
    private func hide() {
        guard isShown else { return }
        isShown = false
        scrim?.orderOut(nil)
        card?.orderOut(nil)
    }

    private func dismiss() {
        hide()
        built = nil
        spoken = []
        side = nil
    }

    /// The card's size at `stage`, its content rebuilt only when it changes. A new stage is spoken
    /// whole the first time and by its title after that.
    private func build(
        _ stage: PermissionGuideStage, for errand: PermissionErrand, mayDecline: Bool
    ) -> CGSize {
        if let built, built.stage == stage, built.mayDecline == mayDecline { return built.size }
        guard let coordinator, let host else { return .zero }
        let labels = SystemSettingsLabels.shown
        host.rootView = AnyView(
            PermissionGuideCard(
                stage: stage,
                errand: errand,
                labels: labels,
                decline: mayDecline ? { [weak self] in self?.decline() } : nil,
                hide: { [weak self] in self?.end() }
            )
            .themeRoot(
                appearance: coordinator.settings.consoleAppearance,
                accent: coordinator.settings.consoleAccent
            )
        )
        let size = host.fittingSize
        if built?.stage != stage {
            let content = PermissionGuideContent(
                stage: stage, errand: errand, labels: labels, mayDecline: mayDecline)
            Kit.announce(spoken.insert(content.title).inserted ? content.announcement : content.title)
        }
        built = (stage, mayDecline, size)
        return size
    }

    private func makeScrim() -> PermissionGuidePanel {
        let panel = PermissionGuidePanel.make()
        panel.level = .normal
        // Dark enough to say which window matters, light enough to read the rest by.
        panel.backgroundColor = NSColor.black.withAlphaComponent(0.45)
        panel.ignoresMouseEvents = true
        panel.setAccessibilityElement(false)
        scrim = panel
        return panel
    }

    private func makeCard() -> PermissionGuidePanel {
        let panel = PermissionGuidePanel.make()
        // Above ordinary windows and below everything else: macOS's prompts, some of which float
        // no higher than a panel does, its menus, file panels and alerts.
        panel.level = NSWindow.Level(rawValue: NSWindow.Level.normal.rawValue + 1)
        panel.backgroundColor = .clear
        panel.hasShadow = true
        let host = PermissionGuideHostingView(rootView: AnyView(EmptyView()))
        host.sizingOptions = [.intrinsicContentSize]
        panel.contentView = host
        self.host = host
        card = panel
        return panel
    }

    // MARK: - The Mac

    private static func screen(holding window: CGRect) -> NSScreen? {
        func overlap(_ screen: NSScreen) -> CGFloat {
            let shared = screen.frame.intersection(window)
            return shared.isNull ? 0 : shared.width * shared.height
        }
        return NSScreen.screens.max { overlap($0) < overlap($1) }
    }

    /// System Settings mirrors itself for a right-to-left system language. Voiceour, in English
    /// only, does not, so its own direction says nothing about it.
    private static var sidebarSide: PermissionGuidePlacement.Side {
        let language = Locale.Language(identifier: Locale.preferredLanguages.first ?? "en")
        return language.characterDirection == .rightToLeft ? .right : .left
    }

    private var prefersReducedMotion: Bool {
        RenderOverrides.reduceMotion ?? NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    }
}

/// A window that never takes focus from System Settings, or a place in ⌘-Tab or Mission Control.
private final class PermissionGuidePanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }

    static func make() -> PermissionGuidePanel {
        let panel = PermissionGuidePanel(
            contentRect: .zero,
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        panel.isOpaque = false
        panel.hasShadow = false
        panel.hidesOnDeactivate = false
        panel.isMovable = false
        panel.isReleasedWhenClosed = false
        panel.animationBehavior = .none
        // On every Space, so the guide follows a System Settings that is moved to another one; it
        // hides wherever System Settings is not.
        panel.collectionBehavior = [
            .canJoinAllSpaces, .transient, .ignoresCycle, .fullScreenAuxiliary, .canJoinAllApplications,
        ]
        return panel
    }
}

/// The panel never becomes key, so without this the first press on a button would only be
/// swallowed.
private final class PermissionGuideHostingView: NSHostingView<AnyView> {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}
