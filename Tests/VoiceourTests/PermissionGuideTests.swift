import AppKit
import SwiftUI
import Testing

@testable import VoiceCore
@testable import VoiceMac
@testable import Voiceour

/// The guide beside System Settings: which stage a window arrangement means, where the card may
/// stand, and when the trip is over.
@Suite("Permission guide")
struct PermissionGuideTests {
    // MARK: Stages

    /// Sizes from this Mac and from published captures of macOS 27.3. The warnings grow with the
    /// reader's photos and the screen.
    @Test(arguments: [
        (CGSize(width: 540, height: 338), PermissionGuideStage.choice),
        (CGSize(width: 540, height: 593), .warnings),
        (CGSize(width: 540, height: 915), .warnings),
        (CGSize(width: 540, height: 937), .warnings),
        (CGSize(width: 460, height: 260), .apps),
        (CGSize(width: 260, height: 337), .confirm),
        // macOS's alert that something could not be added, and two nobody has measured: the
        // outline, not a guess.
        (CGSize(width: 260, height: 220), .outline),
        (CGSize(width: 540, height: 500), .outline),
        (CGSize(width: 700, height: 600), .outline),
    ])
    func aSheetIsKnownByItsSize(size: CGSize, expected: PermissionGuideStage) {
        #expect(stage(sheets: [CGRect(origin: .zero, size: size)]) == expected)
    }

    @Test func theFrontmostSheetDecides() {
        let prompt = CGRect(x: 734, y: 300, width: 260, height: 337)
        let warnings = CGRect(x: 594, y: 85, width: 540, height: 915)
        #expect(stage(sheets: [prompt, warnings]) == .confirm)
        #expect(stage(sheets: []) == .add)
    }

    /// The microphone's own sheet asks whether to restart Voiceour, whatever its size.
    @Test func theMicrophoneListsSheetIsTheRestart() {
        func stage(sheets: [CGRect]) -> PermissionGuideStage {
            PermissionGuideStage(errand: .microphone, route: .appSwitch, sheets: sheets)
        }
        #expect(stage(sheets: []) == .microphone)
        #expect(stage(sheets: [CGRect(x: 734, y: 300, width: 260, height: 240)]) == .reopen)
    }

    private static let slack = PermissionErrand.addingApp(name: "Slack", bundleID: "com.tinyspeck.slackmacgap")

    /// A reader who chose apps before is shown where to change them, and a sheet nobody has
    /// measured is taken for the one that lists them.
    @Test func aReaderWhoChoseAppsIsShownTheirList() {
        let chosen = PasteGrantRoute.protectionOverride(chosenAppsOnly: true)
        let unknown = [CGRect(x: 0, y: 0, width: 620, height: 700)]

        #expect(stage(.changingApps, route: chosen) == .chosen)
        #expect(stage(Self.slack, route: chosen) == .addApp)
        for errand in [PermissionErrand.pasting, .changingApps, Self.slack] {
            #expect(stage(errand, route: chosen, sheets: unknown) == .apps)
            #expect(stage(errand, route: chosen, sheets: [CGRect(x: 0, y: 0, width: 260, height: 337)]) == .confirm)
        }
    }

    /// Before macOS 27.3 there is a switch and no sheet to know.
    @Test func aSwitchHasOneStage() {
        #expect(stage(route: .appSwitch, sheets: [CGRect(x: 0, y: 0, width: 540, height: 338)]) == .turnOn)
    }

    private func stage(
        _ errand: PermissionErrand = .pasting,
        route: PasteGrantRoute = .protectionOverride(chosenAppsOnly: false),
        sheets: [CGRect] = []
    ) -> PermissionGuideStage {
        PermissionGuideStage(errand: errand, route: route, sheets: sheets)
    }

    // MARK: Words

    /// While macOS is asking for the access, the card says how to decline and what is left, at
    /// every stage and to VoiceOver as well.
    @Test(arguments: [
        PermissionGuideStage.add, .choice, .apps, .warnings, .confirm, .outline, .turnOn,
    ])
    func everyStageThatAsksSaysHowToDecline(stage: PermissionGuideStage) throws {
        let content = PermissionGuideContent(stage: stage, errand: .pasting, labels: .english, mayDecline: true)
        let wayOut = try #require(content.wayOut)
        #expect(wayOut.contains("Not Now") && wayOut.contains("copies"))
        #expect(content.announcement.contains(wayOut))
    }

    /// The card of a reader who came to change the access has no Not Now, so its words may not
    /// send them looking for one.
    @Test(arguments: [
        PermissionGuideStage.choice, .apps, .warnings, .confirm, .outline, .chosen, .addApp, .done(.chosenApps),
    ])
    func aCardWithoutNotNowDoesNotMentionIt(stage: PermissionGuideStage) {
        for errand in [PermissionErrand.pasting, .changingApps, Self.slack] {
            let content = PermissionGuideContent(stage: stage, errand: errand, labels: .english, mayDecline: false)
            #expect(!content.announcement.contains("Not Now"))
        }
    }

    /// Only a first grant is walked step by step. macOS asks for the password in the middle of
    /// choosing apps, once for each, so a number there would run backwards.
    @Test func onlyAFirstGrantCountsItsSteps() {
        func step(_ stage: PermissionGuideStage, _ errand: PermissionErrand = .pasting) -> Int? {
            PermissionGuideContent(stage: stage, errand: errand, labels: .english, mayDecline: false).step
        }
        #expect([.add, .choice, .apps, .warnings].map { step($0) } == [1, 2, 3, 3])
        #expect(step(.confirm) == nil)
        #expect(step(.apps, .changingApps) == nil)
        #expect(step(.apps, Self.slack) == nil)
    }

    /// The reader decides between the two on this card, and VoiceOver cannot go to it.
    @Test func bothChoicesAreSpoken() {
        let content = PermissionGuideContent(stage: .choice, errand: .pasting, labels: .english, mayDecline: true)
        #expect(content.choices.count == 2)
        for choice in content.choices {
            #expect(content.announcement.contains("\(choice.title). \(choice.detail)"))
        }
    }

    /// VoiceOver cannot go to the card, so what the card says about each warning has to be
    /// spoken, with the ones Voiceour does use told apart.
    @Test func theAnswerToEveryWarningIsSpoken() {
        let content = PermissionGuideContent(stage: .warnings, errand: .pasting, labels: .english, mayDecline: true)
        #expect(content.warnings.count == 5)
        for warning in content.warnings {
            #expect(content.announcement.contains("\(warning.title). \(warning.isUsed ? "Used" : "Not used")."))
        }
    }

    // MARK: Placement

    private static let card = CGSize(width: 320, height: 600)

    /// Every display a Mac laptop offers, with System Settings centred under its sheet of
    /// warnings. The card may be left out, but it may never lie on the warnings.
    @Test(arguments: [
        CGSize(width: 1_024, height: 665), CGSize(width: 1_147, height: 745), CGSize(width: 1_280, height: 832),
        CGSize(width: 1_352, height: 878), CGSize(width: 1_440, height: 900), CGSize(width: 1_470, height: 956),
        CGSize(width: 1_512, height: 982), CGSize(width: 1_728, height: 1_117), CGSize(width: 2_560, height: 1_440),
    ])
    func theCardNeverCoversTheWarnings(display: CGSize) {
        let visible = CGRect(x: 0, y: 64, width: display.width, height: display.height - 64 - 33)
        let window = CGRect(
            x: (display.width - 740) / 2, y: visible.minY, width: 740, height: min(998, visible.height))
        let height = min(915, visible.height - 20)
        let sheet = CGRect(x: window.midX - 270, y: window.maxY - 20 - height, width: 540, height: height)

        guard
            let placed = PermissionGuidePlacement.place(
                card: CGSize(width: 320, height: 560), window: window, sheet: sheet, visible: visible)
        else {
            #expect(display.width < 1_280, "no card at \(display.width) pt")
            return
        }
        #expect(!placed.frame.intersects(sheet))
        #expect(visible.contains(placed.frame))
    }

    /// macOS opens, grows and closes its sheets beside the card. The card's words change with
    /// them, and so does its height, but it never follows one up or down.
    @Test func theCardKeepsItsPlaceWhateverSheetIsOpen() throws {
        let window = CGRect(x: 494, y: 86, width: 740, height: 998)
        let visible = CGRect(x: 0, y: 64, width: 1_728, height: 1_020)
        let sheets: [CGRect?] = [
            nil, CGRect(x: 594, y: 416, width: 540, height: 338), CGRect(x: 594, y: 117, width: 540, height: 915),
            CGRect(x: 734, y: 417, width: 260, height: 337),
        ]
        let corners = try zip(sheets, [303, 387, 597, 230]).map { sheet, height in
            let placed = try #require(
                PermissionGuidePlacement.place(
                    card: CGSize(width: 320, height: CGFloat(height)), window: window, sheet: sheet, visible: visible))
            return CGPoint(x: placed.frame.minX, y: placed.frame.maxY)
        }
        #expect(Set(corners.map { "\($0)" }).count == 1)
        // Level with the smaller sheets, which are centred on the window.
        #expect(corners[0].y == window.midY + 169)
    }

    @Test func theCardStandsClearOfTheWholeWindowWhereTheDisplayHasRoom() throws {
        let window = CGRect(x: 494, y: 86, width: 740, height: 998)
        let placed = try #require(
            PermissionGuidePlacement.place(
                card: Self.card, window: window, sheet: nil, visible: CGRect(x: 0, y: 64, width: 1_728, height: 1_020))
        )
        #expect(placed.side == .right)
        #expect(!placed.frame.intersects(window))
    }

    /// Dragging the window across the middle must not make the card hop from side to side, and
    /// dragging it to the edge must not push the card off the display.
    @Test func theCardKeepsItsSideUntilItNoLongerFits() throws {
        let visible = CGRect(x: 0, y: 64, width: 1_728, height: 1_020)
        func place(x: CGFloat, preferring side: PermissionGuidePlacement.Side) throws -> PermissionGuidePlacement.Side {
            try #require(
                PermissionGuidePlacement.place(
                    card: Self.card, window: CGRect(x: x, y: 86, width: 740, height: 900), sheet: nil, visible: visible,
                    preferring: side)
            ).side
        }
        #expect(try place(x: 494, preferring: .left) == .left)
        #expect(try place(x: 100, preferring: .left) == .right)
        #expect(try place(x: 900, preferring: .right) == .left)
    }

    /// A card taller than the display is left out, so its words may only grow this far: the room
    /// between the menu bar and the Dock on a 13-inch MacBook Air at its second largest text size.
    @MainActor
    @Test(arguments: [
        PermissionGuideStage.add, .choice, .apps, .warnings, .confirm, .outline, .chosen, .addApp, .turnOn,
        .microphone, .reopen, .done(.everyApp),
    ])
    func everyCardFitsASmallDisplay(stage: PermissionGuideStage) {
        // With the longest name an app is likely to have, on the one card that names it.
        let errand =
            stage == .addApp
            ? PermissionErrand.addingApp(name: "Adobe Premiere Pro 2026 (Beta)", bundleID: "com.adobe.PremierePro")
            : .pasting
        let host = NSHostingView(
            rootView: PermissionGuideCard(
                stage: stage, errand: errand, labels: .english, decline: {}, hide: {}))
        host.sizingOptions = [.intrinsicContentSize]
        let size = host.fittingSize
        #expect(size.width == PermissionGuideCard.width)
        #expect(size.height > 80 && size.height <= 745 - 33 - 64 - 2 * PermissionGuidePlacement.margin)
    }

    /// With no sheet the list and its + are what the reader needs, so on a small display the card
    /// may take the sidebar's place and nothing else's, on the side the sidebar is.
    @Test(arguments: [PermissionGuidePlacement.Side.left, .right])
    func onASmallDisplayTheCardTakesOnlyTheSidebar(sidebar: PermissionGuidePlacement.Side) throws {
        let visible = CGRect(x: 0, y: 64, width: 1_280, height: 735)
        let window = CGRect(x: 270, y: 64, width: 740, height: 735)
        let placed = try #require(
            PermissionGuidePlacement.place(
                card: CGSize(width: 320, height: 320), window: window, sheet: nil, visible: visible, sidebar: sidebar)
        )
        #expect(placed.side == sidebar)
        let content = window.divided(atDistance: 232, from: sidebar == .left ? .minXEdge : .maxXEdge).remainder
        #expect(!placed.frame.intersects(content))

        // A sheet takes that room, and the card goes beside it at the same height.
        let sheet = CGRect(x: window.midX - 270, y: window.midY - 169, width: 540, height: 338)
        let beside = try #require(
            PermissionGuidePlacement.place(
                card: CGSize(width: 320, height: 320), window: window, sheet: sheet, visible: visible, sidebar: sidebar,
                preferring: sidebar))
        #expect(!beside.frame.intersects(sheet))
        #expect(beside.frame.maxY == placed.frame.maxY)
    }

    // MARK: The trip

    private static let start = Date(timeIntervalSince1970: 1_700_000_000)

    @Test func theGuideShowsOnlyWhileSystemSettingsIsInFront() {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        let guide = PermissionTrip.Step.guide(windows(inFront: true), .add)
        #expect(trip.next(.notRunning, grant: .none, at: Self.start) == .wait)
        #expect(trip.next(reading(inFront: true), grant: .none, at: at(2)) == guide)
        #expect(trip.next(reading(inFront: false), grant: .none, at: at(3)) == .wait)
        #expect(trip.next(.offScreen, grant: .none, at: at(4)) == .wait)
        #expect(trip.next(reading(inFront: true), grant: .none, at: at(5)) == guide)
    }

    /// The press is answered while System Settings takes its second to open. In front without a
    /// window at any other time, it has been minimized, and there is nothing to stand beside.
    @Test func theDisplayDimsOnlyWhileSystemSettingsIsOpening() {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        #expect(trip.next(.offScreen, grant: .none, at: at(0.1)) == .wait)
        #expect(trip.next(.opening, grant: .none, at: at(0.2)) == .opening)
        #expect(trip.next(reading(inFront: true), grant: .none, at: at(1.2)) == .guide(windows(inFront: true), .add))
        #expect(trip.next(.opening, grant: .none, at: at(1.4)) == .wait)

        var stuck = PermissionTrip(.pasting, startedAt: Self.start)
        #expect(stuck.next(.opening, grant: .none, at: at(5)) == .wait)
    }

    /// The sheets System Settings showed on a trip recorded on macOS 27.4: seconds from its window
    /// being there, and each sheet's top and size. The choice slides in and grows into the
    /// warnings, those grow once more as the photos load, the password opens over them, and both
    /// close.
    private static let recording: [(at: TimeInterval, sheets: [(top: CGFloat, width: CGFloat, height: CGFloat)])] = [
        (0, []), (4.15, [(335, 540, 338)]), (4.19, [(341, 540, 338)]), (4.23, [(349, 540, 338)]),
        (4.27, [(357, 540, 338)]), (4.39, [(363, 540, 338)]), (5.71, [(361, 540, 341)]), (5.75, [(351, 540, 361)]),
        (5.78, [(325, 540, 413)]), (5.82, [(309, 540, 445)]), (5.87, [(279, 540, 506)]), (5.90, [(243, 540, 578)]),
        (5.94, [(217, 540, 629)]), (5.98, [(200, 540, 663)]), (6.02, [(191, 540, 682)]), (9.36, [(174, 540, 716)]),
        (9.46, [(128, 540, 807)]), (9.53, [(91, 540, 882)]), (9.65, [(85, 540, 915)]),
        (15.12, [(375, 242, 314), (85, 540, 915)]), (15.20, [(361, 264, 342), (85, 540, 915)]),
        (15.28, [(363, 260, 337), (85, 540, 915)]), (17.06, [(369, 251, 326), (85, 540, 915)]),
        (17.22, [(380, 235, 304), (85, 540, 915)]), (17.26, [(85, 540, 915)]), (17.38, [(77, 540, 915)]),
        (17.55, [(53, 540, 915)]), (17.70, []),
    ]
    /// When macOS had stored the grant, 0.34 s after the password's sheet had closed.
    private static let granted: TimeInterval = 17.61

    /// A recorded trip read every 8 ms, as the guide reads it.
    private func replay(
        _ recording: [(at: TimeInterval, sheets: [(top: CGFloat, width: CGFloat, height: CGFloat)])] = Self.recording,
        grantedAt: TimeInterval?, until end: TimeInterval
    ) -> [(at: TimeInterval, step: PermissionTrip.Step)] {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        return stride(from: 0, to: end, by: 0.008).map { second in
            let sheets = recording.last { $0.at <= second }?.sheets ?? []
            let frames = sheets.map { CGRect(x: 864 - $0.width / 2, y: $0.top, width: $0.width, height: $0.height) }
            let grant: PermissionTrip.Grant = if let grantedAt, second >= grantedAt { .whole } else { .none }
            return (second, trip.next(reading(inFront: true, sheets: frames), grant: grant, at: at(second)))
        }
    }

    /// Each sheet gets its words once and at once: none while a sheet passes through sizes that
    /// belong to no stage, and no way back through the sheets beneath while macOS is still
    /// storing what the password has just allowed.
    @Test func theRecordedTripShowsEachStageOnce() throws {
        var stages: [(stage: PermissionGuideStage, at: TimeInterval)] = []
        var arrival: TimeInterval?
        for (second, step) in replay(grantedAt: Self.granted, until: 18) where arrival == nil {
            switch step {
            case .guide(_, let stage): if stage != stages.last?.stage { stages.append((stage, second)) }
            case .arrived: arrival = second
            case .wait, .opening, .over: Issue.record("the guide left at \(second) s")
            }
        }
        #expect(stages.map(\.stage) == [.add, .choice, .warnings, .confirm])
        // Seconds after the choice opened, after it had grown into the warnings, and after the
        // password opened.
        for (index, opened) in [(1, 4.15), (2, 6.02), (3, 15.12)] where stages.indices.contains(index) {
            #expect(stages[index].at - opened < 0.07)
        }
        #expect(try #require(arrival) - Self.granted < 0.01)
    }

    /// A reader who cancels the password is back at the sheet beneath it, a moment later than
    /// after any other sheet.
    @Test func aCancelledPasswordLeadsBackToTheWarnings() throws {
        // The warnings stay open: only a grant closes them too.
        let steps = replay(Self.recording.dropLast(), grantedAt: nil, until: 20)
        let back = try #require(
            steps.first { second, step in
                guard second > 17.26, case .guide(_, let stage) = step else { return false }
                return stage != .confirm
            })
        guard case .guide(_, .warnings) = back.step else {
            Issue.record("the card went on to \(back.step)")
            return
        }
        #expect((0.6..<0.65).contains(back.at - 17.26))
    }

    /// A size that belongs to no stage is most likely one on the way to another, so it takes
    /// longer to be believed than a sheet that is known.
    @Test func anUnknownSheetHasToStay() {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        let unknown = [CGRect(x: 594, y: 200, width: 540, height: 500)]
        func stage(_ second: TimeInterval, _ sheets: [CGRect]) -> PermissionGuideStage? {
            guard
                case .guide(_, let stage) = trip.next(
                    reading(inFront: true, sheets: sheets), grant: .none, at: at(second))
            else { return nil }
            return stage
        }
        #expect(stage(1, []) == .add)
        #expect(stage(2, unknown) == .add)
        #expect(stage(2.2, unknown) == .add)
        #expect(stage(2.31, unknown) == .outline)
    }

    /// macOS asks whether to restart Voiceour a moment after it has stored the switch. The console
    /// may not come forward over that question, nor in the moment before it, and comes as soon as
    /// it is answered.
    @Test func theMicrophoneTripWaitsForTheRestartQuestion() {
        var trip = PermissionTrip(.microphone, startedAt: Self.start)
        let question = [CGRect(x: 734, y: 300, width: 260, height: 240)]
        #expect(
            trip.next(reading(inFront: true), grant: .given, at: at(3)) == .guide(windows(inFront: true), .microphone))
        _ = trip.next(reading(inFront: true, sheets: question), grant: .given, at: at(3.2))
        #expect(
            trip.next(reading(inFront: true, sheets: question), grant: .given, at: at(3.3))
                == .guide(windows(inFront: true, sheets: question), .reopen))
        #expect(trip.next(reading(inFront: true), grant: .given, at: at(3.4)) == .arrived(windows(inFront: true)))
    }

    /// Where macOS asks nothing, the reader is not kept waiting for a question that never comes.
    @Test func aMicrophoneAllowedWithoutAQuestionArrivesToo() {
        var trip = PermissionTrip(.microphone, startedAt: Self.start)
        // An alert from before the switch was turned on is not the question.
        _ = trip.next(reading(inFront: true, sheets: Self.alert), grant: .none, at: at(2))
        guard case .guide = trip.next(reading(inFront: true), grant: .given, at: at(3)) else {
            Issue.record("the question may still come")
            return
        }
        #expect(trip.next(reading(inFront: true), grant: .given, at: at(4.1)) == .arrived(windows(inFront: true)))
    }

    private static let apps = [CGRect(x: 634, y: 85, width: 460, height: 300)]
    private static let password = [CGRect(x: 734, y: 300, width: 260, height: 337)]
    private static let alert = [CGRect(x: 734, y: 300, width: 260, height: 220)]

    /// macOS counts a grant for chosen apps from the first one on, in a sheet the reader still
    /// has open for the others. Going to another app or another Space meanwhile is no goodbye,
    /// and neither is the moment between that sheet and the one for the password.
    @Test func theTripWaitsForTheSheetOfAppsToClose() {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        let guide = PermissionTrip.Step.guide(windows(inFront: true, sheets: Self.apps), .apps)
        #expect(trip.next(reading(inFront: true, sheets: Self.apps), grant: .given, at: at(3)) == guide)
        #expect(trip.next(reading(inFront: false, sheets: Self.apps), grant: .given, at: at(9)) == .wait)
        #expect(trip.next(.offScreen, grant: .given, at: at(12)) == .wait)
        #expect(trip.next(reading(inFront: true, sheets: Self.apps), grant: .given, at: at(20)) == guide)

        let between = PermissionTrip.Step.guide(windows(inFront: true), .apps)
        #expect(trip.next(reading(inFront: true), grant: .given, at: at(21)) == between)
        _ = trip.next(reading(inFront: true, sheets: Self.password), grant: .given, at: at(21.2))
        #expect(
            trip.next(reading(inFront: true, sheets: Self.password), grant: .given, at: at(21.3))
                == .guide(windows(inFront: true, sheets: Self.password), .confirm))
        // With the grant there already, nothing holds the card back from the sheet beneath.
        _ = trip.next(reading(inFront: true, sheets: Self.apps), grant: .given, at: at(25))
        #expect(trip.next(reading(inFront: true, sheets: Self.apps), grant: .given, at: at(25.1)) == guide)

        #expect(trip.next(reading(inFront: true), grant: .given, at: at(26)) == between)
        #expect(trip.next(reading(inFront: true), grant: .given, at: at(26.8)) == .arrived(windows(inFront: true)))
    }

    /// The reader has chosen apps already, so the grant says nothing: they are done when they
    /// close the sheet they came for. Closing the password's, on the way to taking Voiceour off
    /// the list, or some alert in another pane, is not that.
    @Test func changingTheAppsEndsWithTheirSheet() {
        var trip = PermissionTrip(.changingApps, hadGrant: true, startedAt: Self.start)
        _ = trip.next(reading(inFront: true), grant: .given, at: at(1))
        #expect(trip.next(reading(inFront: true), grant: .given, at: at(30)) == .guide(windows(inFront: true), .chosen))
        for (index, other) in [Self.password, Self.alert].enumerated() {
            let opened = 31 + TimeInterval(index) * 3
            _ = trip.next(reading(inFront: true, sheets: other), grant: .given, at: at(opened))
            _ = trip.next(reading(inFront: true), grant: .given, at: at(opened + 1))
            #expect(
                trip.next(reading(inFront: true), grant: .given, at: at(opened + 2))
                    == .guide(windows(inFront: true), .chosen))
        }

        _ = trip.next(reading(inFront: true, sheets: Self.apps), grant: .given, at: at(38))
        _ = trip.next(reading(inFront: true), grant: .given, at: at(50))
        #expect(trip.next(reading(inFront: true), grant: .given, at: at(51)) == .arrived(windows(inFront: true)))
    }

    /// A reader who only looked is done once they are back in Voiceour. Left waiting, the trip
    /// would grey System Settings when the next button there opens it for something else. One who
    /// has nothing yet may still be on their way.
    @Test func comingBackEndsATripThatHadNothingToAskFor() {
        var looked = PermissionTrip(.changingApps, hadGrant: true, startedAt: Self.start)
        #expect(looked.next(.notRunning, grant: .given, isBack: true, at: at(0.3)) == .wait)
        _ = looked.next(reading(inFront: true), grant: .given, at: at(2))
        #expect(looked.next(reading(inFront: false), grant: .given, at: at(5)) == .wait)
        #expect(looked.next(reading(inFront: false), grant: .given, isBack: true, at: at(6)) == .over)

        var asking = PermissionTrip(.pasting, startedAt: Self.start)
        _ = asking.next(reading(inFront: true), grant: .none, at: at(2))
        #expect(asking.next(reading(inFront: false), grant: .none, isBack: true, at: at(6)) == .wait)
    }

    /// Closing its window quits System Settings, and with it the trip.
    @Test func closingSystemSettingsEndsTheTrip() {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        _ = trip.next(reading(inFront: true), grant: .none, at: at(1))
        #expect(trip.next(.notRunning, grant: .none, at: at(2)) == .over)
    }

    /// A trip left lying must not grey System Settings when it is opened hours later for
    /// something else, whether or not the reader ever got there.
    @Test func aForgottenTripRunsOut() {
        var unanswered = PermissionTrip(.pasting, startedAt: Self.start)
        #expect(unanswered.next(.notRunning, grant: .none, at: at(60)) == .wait)
        #expect(unanswered.next(.notRunning, grant: .none, at: at(PermissionTrip.patience + 1)) == .over)

        var behind = PermissionTrip(.pasting, startedAt: Self.start)
        _ = behind.next(reading(inFront: true), grant: .none, at: at(400))
        #expect(behind.next(reading(inFront: false), grant: .none, at: at(500)) == .wait)
        #expect(behind.next(reading(inFront: false), grant: .none, at: at(401 + PermissionTrip.patience)) == .over)
    }

    /// The reader is taken back only out of System Settings. Someone who has moved on to another
    /// app when the grant lands is left where they are.
    @Test func arrivingTakesTheReaderBackOnlyFromSystemSettings() {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        #expect(trip.next(reading(inFront: true), grant: .whole, at: at(9)) == .arrived(windows(inFront: true)))
        #expect(trip.next(reading(inFront: false), grant: .whole, at: at(9)) == .arrived(nil))
        #expect(trip.next(.notRunning, grant: .whole, at: at(9)) == .arrived(nil))
    }

    private func at(_ seconds: TimeInterval) -> Date { Self.start.addingTimeInterval(seconds) }

    private func reading(inFront: Bool, sheets: [CGRect] = []) -> SystemSettingsReading {
        .onScreen(windows(inFront: inFront, sheets: sheets))
    }

    private func windows(inFront: Bool, sheets: [CGRect] = []) -> SystemSettingsWindows {
        SystemSettingsWindows(
            main: CGRect(x: 494, y: 33, width: 740, height: 998), sheets: sheets, rearmost: 88, behind: nil,
            isFrontmost: inFront)
    }
}

extension PermissionTrip {
    /// On macOS 27.3 and later, before any app was chosen.
    fileprivate mutating func next(
        _ reading: SystemSettingsReading, grant: Grant, isBack: Bool = false, at now: Date
    ) -> Step {
        next(reading, grant: grant, route: .protectionOverride(chosenAppsOnly: false), isBack: isBack, at: now)
    }
}
