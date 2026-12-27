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
        (CGSize(width: 260, height: 337), .confirm),
        // An app's own sheet, macOS's alert that something could not be added, and one nobody
        // has measured: the outline, not a guess.
        (CGSize(width: 460, height: 260), .outline),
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
            PermissionGuideStage(errand: .microphone, isGranted: false, route: .appSwitch, sheets: sheets)
        }
        #expect(stage(sheets: []) == .microphone)
        #expect(stage(sheets: [CGRect(x: 734, y: 300, width: 260, height: 240)]) == .reopen)
    }

    /// A grant for chosen apps cannot paste, so the guide keeps going and says how to repair it.
    @Test func aChosenAppsGrantIsNotAnArrival() {
        #expect(stage(route: .protectionOverride(chosenAppsOnly: true)) == .limited)
        #expect(stage(route: .appSwitch, sheets: [CGRect(x: 0, y: 0, width: 540, height: 338)]) == .turnOn)
    }

    private func stage(
        route: PasteGrantRoute = .protectionOverride(chosenAppsOnly: false), sheets: [CGRect] = []
    ) -> PermissionGuideStage {
        PermissionGuideStage(errand: .pasting, isGranted: false, route: route, sheets: sheets)
    }

    // MARK: Words

    /// While macOS is asking for the access, the card says how to decline and what is left, at
    /// every stage and to VoiceOver as well.
    @Test(arguments: [
        PermissionGuideStage.add, .choice, .warnings, .confirm, .outline, .limited, .turnOn,
    ])
    func everyStageThatAsksSaysHowToDecline(stage: PermissionGuideStage) throws {
        let content = PermissionGuideContent(stage: stage, errand: .pasting, labels: .english)
        let wayOut = try #require(content.wayOut)
        #expect(wayOut.contains("Not Now") && wayOut.contains("copies"))
        #expect(content.announcement.contains(wayOut))
    }

    /// VoiceOver cannot go to the card, so what the card says about each warning has to be
    /// spoken, with the ones Voiceour does use told apart.
    @Test func theAnswerToEveryWarningIsSpoken() {
        let content = PermissionGuideContent(stage: .warnings, errand: .pasting, labels: .english)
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
        PermissionGuideStage.add, .choice, .warnings, .confirm, .outline, .limited, .turnOn, .microphone, .reopen,
        .done,
    ])
    func everyCardFitsASmallDisplay(stage: PermissionGuideStage) {
        let host = NSHostingView(
            rootView: PermissionGuideCard(
                stage: stage, errand: .pasting, labels: .english, decline: {}, hide: {}))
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
    }

    // MARK: The trip

    private static let start = Date(timeIntervalSince1970: 1_700_000_000)

    @Test func theGuideShowsOnlyWhileSystemSettingsIsInFront() {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        let guide = PermissionTrip.Step.guide(windows(inFront: true), isSteady: true)
        #expect(trip.next(.notRunning, isGranted: false, at: Self.start) == .wait)
        #expect(trip.next(reading(inFront: true), isGranted: false, at: at(2)) == guide)
        #expect(trip.next(reading(inFront: false), isGranted: false, at: at(3)) == .wait)
        #expect(trip.next(.offScreen, isGranted: false, at: at(4)) == .wait)
        #expect(trip.next(reading(inFront: true), isGranted: false, at: at(5)) == guide)
    }

    /// macOS grows the sheet of two buttons into the sheet of warnings in place. A size read on
    /// the way belongs to neither, so the card waits until two readings agree.
    @Test func aSheetStillGrowingIsNotSteady() {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        let steps = [338, 460, 915, 915].map { height in
            trip.next(
                reading(inFront: true, sheets: [CGRect(x: 594, y: 85, width: 540, height: height)]),
                isGranted: false, at: at(1))
        }
        #expect(
            steps.map { step in
                guard case .guide(_, let isSteady) = step else { return nil }
                return isSteady
            } == [true, false, false, true] as [Bool?])
    }

    /// macOS asks whether to restart Voiceour a moment after it has stored the switch. The console
    /// may not come forward over that question, nor in the moment before it, and comes as soon as
    /// it is answered.
    @Test func theMicrophoneTripWaitsForTheRestartQuestion() {
        var trip = PermissionTrip(.microphone, startedAt: Self.start)
        let question = [CGRect(x: 734, y: 300, width: 260, height: 240)]
        #expect(
            trip.next(reading(inFront: true), isGranted: true, at: at(3))
                == .guide(windows(inFront: true), isSteady: true))
        #expect(
            trip.next(reading(inFront: true, sheets: question), isGranted: true, at: at(3.2))
                == .guide(windows(inFront: true, sheets: question), isSteady: false))
        #expect(trip.next(reading(inFront: true), isGranted: true, at: at(3.4)) == .arrived(windows(inFront: true)))
    }

    /// Where macOS asks nothing, the reader is not kept waiting for a question that never comes.
    @Test func aMicrophoneAllowedWithoutAQuestionArrivesToo() {
        var trip = PermissionTrip(.microphone, startedAt: Self.start)
        _ = trip.next(reading(inFront: true), isGranted: true, at: at(3))
        #expect(trip.next(reading(inFront: true), isGranted: true, at: at(4.1)) == .arrived(windows(inFront: true)))
    }

    /// Closing its window quits System Settings, and with it the trip.
    @Test func closingSystemSettingsEndsTheTrip() {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        _ = trip.next(reading(inFront: true), isGranted: false, at: at(1))
        #expect(trip.next(.notRunning, isGranted: false, at: at(2)) == .over)
    }

    /// A trip left lying must not grey System Settings when it is opened hours later for
    /// something else, whether or not the reader ever got there.
    @Test func aForgottenTripRunsOut() {
        var unanswered = PermissionTrip(.pasting, startedAt: Self.start)
        #expect(unanswered.next(.notRunning, isGranted: false, at: at(60)) == .wait)
        #expect(unanswered.next(.notRunning, isGranted: false, at: at(PermissionTrip.patience + 1)) == .over)

        var behind = PermissionTrip(.pasting, startedAt: Self.start)
        _ = behind.next(reading(inFront: true), isGranted: false, at: at(400))
        #expect(behind.next(reading(inFront: false), isGranted: false, at: at(500)) == .wait)
        #expect(
            behind.next(reading(inFront: false), isGranted: false, at: at(401 + PermissionTrip.patience)) == .over)
    }

    /// The reader is taken back only out of System Settings. Someone who has moved on to another
    /// app when the grant lands is left where they are.
    @Test func arrivingTakesTheReaderBackOnlyFromSystemSettings() {
        var trip = PermissionTrip(.pasting, startedAt: Self.start)
        #expect(trip.next(reading(inFront: true), isGranted: true, at: at(9)) == .arrived(windows(inFront: true)))
        #expect(trip.next(reading(inFront: false), isGranted: true, at: at(9)) == .arrived(nil))
        #expect(trip.next(.notRunning, isGranted: true, at: at(9)) == .arrived(nil))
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
