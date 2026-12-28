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
    /// Voiceour under Recently Requested, and macOS drops it from there after a few minutes. That
    /// takes effect long before anybody can click +, so the list does not wait for it to open.
    /// Before that macOS a request raises an alert with its own way to the list, so there a press
    /// does one or the other: opened together, System Settings and the guide's grey would come up
    /// over the question. `openingList` false leaves the way to the alert.
    ///
    /// With chosen apps Voiceour is on the list already: there is nothing to ask for, only the
    /// apps to change.
    func askForPasting(openingList: Bool = true) {
        let permissions = permissions
        let isChange = permissions.pasteReach == .chosenApps
        let raisesAlert = permissions.pasteGrantRoute() == .appSwitch
        rememberPastingAnswer(declined: false)
        if !raisesAlert || openingList { SystemSettingsPane.pasting.open() }
        permissionGuide?.begin(isChange ? .changingApps : .pasting)
        guard !isChange, !raisesAlert || !openingList else { return }
        Task { _ = await permissions.requestSynthPaste() }
    }

    /// Takes the reader to the Microphone list, the only place a refused microphone can be
    /// allowed again. The menu offers it after a silent recording as well, when there is nothing
    /// there to switch on and so nothing to guide to.
    func openMicrophoneSettings() {
        SystemSettingsPane.microphone.open()
        if permissions.microphone() != .granted { permissionGuide?.begin(.microphone) }
    }

    /// Takes the reader to that list for one more app, where they chose the ones Voiceour may
    /// paste into.
    func allowPasting(into app: String, bundleID: String) {
        // Taken off the list since the menu made its offer, Voiceour has to be added first.
        guard permissions.pasteReach != .none else { return askForPasting() }
        SystemSettingsPane.pasting.open()
        permissionGuide?.begin(.addingApp(name: app, bundleID: bundleID))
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
/// The card is one card for the whole trip. It keeps its place while macOS's sheets come and go
/// beside it: its words fade from one stage to the next and its lower edge glides to where they
/// end. Only a window that is being moved takes it along.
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
    private let words = PermissionGuideWords()
    /// What the card says in this trip, and its size with it. Kept while the guide is hidden, so
    /// coming back to an unchanged stage neither rebuilds the card nor speaks it again.
    private var said: (page: PermissionGuideWords.Page, size: CGSize)?
    /// The window the card stands beside, and the place it has there or is gliding to; nil while
    /// it is hidden.
    private var place: (window: CGRect, card: CGRect)?
    private var side: PermissionGuidePlacement.Side?
    /// The titles spoken in this trip. macOS returns to the sheet of chosen apps after every
    /// password, and hearing the whole card again each time would only be in the way.
    private var spoken: Set<String> = []
    /// Whether the display is grey, or turning grey.
    private var isDimmed = false
    /// The display the reader pressed the button on, where System Settings most likely opens.
    private var origin: NSScreen?

    init(coordinator: DictationCoordinator, reader: SystemSettingsWindowReading = SystemSettingsWindowReader()) {
        self.coordinator = coordinator
        self.reader = reader
        words.hide = { [weak self] in self?.end() }
        words.decline = { [weak self] in self?.decline() }
    }

    var isGuiding: Bool { trip != nil }

    func begin(_ errand: PermissionErrand) {
        end()
        // The launches that may put nothing in front of the reader; see ``ConsolePresentation``.
        guard ConsolePresentation.managesPresentation else { return }
        origin = NSApp.keyWindow?.screen ?? NSScreen.main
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
        var lastReading: SystemSettingsReading?
        var changedAt = Date()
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
            let reading = reader.read()
            if reading != lastReading {
                lastReading = reading
                changedAt = now
            }
            switch trip.next(
                reading, grant: grant, route: permissions.pasteGrantRoute(), isBack: NSApp.isActive, at: now)
            {
            case .wait:
                hide()
            case .opening:
                dim(origin, under: nil)
            case .guide(let windows, let stage):
                show(
                    stage, for: errand, mayDecline: errand == .pasting && grant == .none, beside: windows)
            case .arrived(let windows):
                // The menu's offer to add this app has been taken.
                if errand.appName != nil { coordinator?.lastDeliveredBundleID = nil }
                await sayGoodbye(errand, reach, beside: windows)
                return
            case .over:
                dismiss()
                return
            }
            // Every frame while anything moves, and 30 times a second at rest, so that a new sheet
            // never waits for its words. A look costs about 0.2 ms.
            let isMoving = now.timeIntervalSince(changedAt) < 0.5
            try? await Task.sleep(for: .milliseconds(isMoving ? 8 : 33))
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
        // Long enough to read three words, and longer where they have to be heard.
        let isOver = ContinuousClock.now + .milliseconds(NSWorkspace.shared.isVoiceOverEnabled ? 1_500 : 700)
        while let beside = windows, ContinuousClock.now < isOver {
            show(.done(reach), for: errand, mayDecline: false, beside: beside)
            try? await Task.sleep(for: .milliseconds(16))
            guard !Task.isCancelled else { return }
            if case .onScreen(let now) = reader.read(), now.isFrontmost { windows = now } else { windows = nil }
        }
        dismiss()
        guard windows != nil else { return }
        guard case .addingApp(_, let bundleID) = errand else {
            ConsolePresentation.returnFromSystemSettings(afterPress: false)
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
        ConsolePresentation.returnFromSystemSettings(afterPress: true)
    }

    // MARK: - The windows

    private func show(
        _ stage: PermissionGuideStage, for errand: PermissionErrand, mayDecline: Bool,
        beside windows: SystemSettingsWindows
    ) {
        let height = CGDisplayBounds(CGMainDisplayID()).height
        let frame = { RecordingOverlayFocusTracker.appKitFrame(quartz: $0, primaryDisplayHeight: height) }
        let window = frame(windows.main)
        let card = card ?? makeCard()
        guard let screen = Self.screen(holding: window),
            let placed = PermissionGuidePlacement.place(
                card: say(PermissionGuideWords.Page(stage: stage, errand: errand, mayDecline: mayDecline)),
                window: window,
                sheet: windows.sheets.isEmpty ? nil : windows.sheets.map(frame).reduce(CGRect.null) { $0.union($1) },
                visible: screen.visibleFrame,
                sidebar: Self.sidebarSide,
                preferring: side
            )
        else {
            // At once, because a card that has just lost its room may lie on what took it.
            hide(fading: false)
            return
        }
        dim(screen, under: windows)
        side = placed.side
        defer { place = (window, placed.frame) }
        guard let place else {
            card.setFrame(placed.frame, display: true)
            card.ignoresMouseEvents = false
            reveal(card) { card.orderFrontRegardless() }
            return
        }
        guard place.card != placed.frame else { return }
        // For longer or shorter words it glides. Beside a window that moves it moves along, and to
        // another side it goes at once, because its way there leads across the sheets.
        let glides = place.window == window && place.card.minX == placed.frame.minX && !prefersReducedMotion
        NSAnimationContext.runAnimationGroup { context in
            context.duration = glides ? VoiceourMotion.deliberateDuration : 0
            context.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
            card.animator().setFrame(placed.frame, display: true)
        }
    }

    /// Greys the display: under System Settings' windows, or, before there are any, over
    /// everything the reader is about to leave.
    private func dim(_ screen: NSScreen?, under windows: SystemSettingsWindows?) {
        guard let screen else { return }
        let scrim = scrim ?? makeScrim()
        if scrim.frame != screen.frame { scrim.setFrame(screen.frame, display: true) }
        let order = {
            if let windows {
                scrim.order(.below, relativeTo: Int(windows.rearmost))
            } else {
                scrim.orderFrontRegardless()
            }
        }
        if !isDimmed {
            isDimmed = true
            reveal(scrim, order)
        } else if let windows, windows.behind.map(Int.init) != scrim.windowNumber {
            // Ordering below another app's window is a placement, not a bond: a window that comes
            // forward in between ends it, so it is put right as soon as it is seen.
            order()
        }
    }

    private func reveal(_ panel: NSPanel, _ order: () -> Void) {
        // One that is still fading out turns back from where it is.
        if !panel.isVisible { panel.alphaValue = 0 }
        order()
        fade(panel, to: 1)
    }

    private func hide(fading: Bool = true) {
        if place != nil, let card {
            place = nil
            // On its way out it is above the app the reader has turned to, whose clicks these are.
            card.ignoresMouseEvents = true
            fade(card, to: 0, over: fading ? nil : 0) { [weak self] in
                if self?.place == nil { card.orderOut(nil) }
            }
        }
        if isDimmed, let scrim {
            isDimmed = false
            fade(scrim, to: 0, over: fading ? nil : 0) { [weak self] in
                if self?.isDimmed != true { scrim.orderOut(nil) }
            }
        }
    }

    private func dismiss() {
        hide()
        said = nil
        spoken = []
        side = nil
    }

    private func fade(
        _ panel: NSPanel, to alpha: CGFloat, over duration: TimeInterval? = nil,
        then finish: (@MainActor @Sendable () -> Void)? = nil
    ) {
        NSAnimationContext.runAnimationGroup { context in
            context.duration = prefersReducedMotion ? 0 : duration ?? VoiceourMotion.standardDuration
            panel.animator().alphaValue = alpha
        } completionHandler: {
            MainActor.assumeIsolated { finish?() }
        }
    }

    /// Puts `page` on the card and answers the size the card has with it. A new stage is spoken
    /// whole the first time and by its title after that.
    private func say(_ page: PermissionGuideWords.Page) -> CGSize {
        if let said, said.page == page { return said.size }
        guard let coordinator else { return .zero }
        let appearance = coordinator.settings.consoleAppearance
        let accent = coordinator.settings.consoleAccent
        let size = NSHostingView(
            rootView: page.card(decline: {}, hide: {}).themeRoot(appearance: appearance, accent: accent)
        ).fittingSize
        let fades = place != nil && !prefersReducedMotion
        withAnimation(fades ? .smooth(duration: VoiceourMotion.deliberateDuration) : nil) {
            words.page = page
            words.appearance = appearance
            words.accent = accent
        }
        if page.stage != said?.page.stage || page.errand != said?.page.errand {
            let content = page.content
            Kit.announce(spoken.insert(content.title).inserted ? content.announcement : content.title)
        }
        said = (page, size)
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
        let host = PermissionGuideHostingView(rootView: PermissionGuidePanelCard(words: words))
        // The panel's height is the placement's, and between two stages it is neither's.
        host.sizingOptions = []
        panel.contentView = host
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

/// What the card in the panel says. The panel and its view stay for the whole trip and only this
/// changes under them, which is what lets one stage fade into the next.
@Observable @MainActor
private final class PermissionGuideWords {
    struct Page: Equatable {
        var stage: PermissionGuideStage
        var errand: PermissionErrand
        var mayDecline: Bool

        @MainActor var content: PermissionGuideContent {
            PermissionGuideContent(stage: stage, errand: errand, labels: .shown, mayDecline: mayDecline)
        }

        @MainActor func card(decline: @escaping () -> Void, hide: @escaping () -> Void) -> PermissionGuideCard {
            PermissionGuideCard(
                stage: stage, errand: errand, labels: .shown, decline: mayDecline ? decline : nil, hide: hide)
        }
    }

    var page: Page?
    var appearance = ConsoleAppearance.system
    var accent = ConsoleAccent.green
    @ObservationIgnored var decline: () -> Void = {}
    @ObservationIgnored var hide: () -> Void = {}
}

/// The card, filling a panel that may still be on its way to the card's height.
private struct PermissionGuidePanelCard: View {
    let words: PermissionGuideWords

    var body: some View {
        if let page = words.page {
            page.card(decline: words.decline, hide: words.hide)
                .fillingPanel()
                .themeRoot(appearance: words.appearance, accent: words.accent)
        }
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
private final class PermissionGuideHostingView: NSHostingView<PermissionGuidePanelCard> {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}
