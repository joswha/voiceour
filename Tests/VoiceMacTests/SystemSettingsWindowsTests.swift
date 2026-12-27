import CoreGraphics
import Testing

@testable import VoiceMac

/// Which windows of a front-to-back list are System Settings', and what lies under them. The
/// frames are ones macOS 27.4 reported while the sheet of warnings was open.
struct SystemSettingsWindowsTests {
    private typealias Window = SystemSettingsWindowReader.Window

    private let settings: pid_t = 7_306
    private let paneExtension: pid_t = 7_310
    private let main = CGRect(x: 494, y: 33, width: 740, height: 998)
    private let warnings = CGRect(x: 594, y: 85, width: 540, height: 915)

    @Test func theSheetAndWhatLiesBehindAreFound() throws {
        let list = [
            Window(number: 93, owner: settings, frame: warnings),
            Window(number: 92, owner: paneExtension, frame: warnings),
            Window(number: 89, owner: settings, frame: main),
            Window(number: 88, owner: paneExtension, frame: main),
            Window(number: 60, owner: 6_702, frame: CGRect(x: 282, y: 133, width: 1_164, height: 820)),
        ]
        let found = try #require(arrangement(list))
        #expect(found.main == main)
        #expect(found.sheets == [warnings])
        // The extension's twin of the main window is the rearmost: a grey window put between the
        // two would lie over part of what System Settings shows.
        #expect(found.rearmost == 88)
        #expect(found.behind == 60)
    }

    /// While the window is dragged or resized its twin follows late, and the grey window still has
    /// to go under both. A window further back that merely has the same size is not a twin.
    @Test func aTwinThatLagsBehindStillCounts() throws {
        let late = main.offsetBy(dx: -40, dy: 12)
        let found = try #require(
            arrangement([
                Window(number: 89, owner: settings, frame: main),
                Window(number: 88, owner: paneExtension, frame: late),
                Window(number: 60, owner: 6_702, frame: CGRect(x: 282, y: 133, width: 1_164, height: 820)),
                Window(number: 41, owner: 512, frame: main),
            ])
        )
        #expect(found.rearmost == 88)
        #expect(found.behind == 60)
    }

    /// The sheet keeps its height when the window is small, so it can be the larger of the two.
    @Test func aSheetTallerThanItsWindowIsStillTheSheet() throws {
        let small = CGRect(x: 494, y: 200, width: 740, height: 470)
        let tall = CGRect(x: 594, y: 230, width: 540, height: 825)
        let found = try #require(
            arrangement([
                Window(number: 2, owner: settings, frame: tall),
                Window(number: 1, owner: settings, frame: small),
            ])
        )
        #expect(found.main == small)
        #expect(found.sheets == [tall])
        #expect(found.behind == nil)
    }

    /// Its menu bar strips are ordinary windows of System Settings' as well, as wide as the
    /// display. Taking one for the main window would stand the guide against the menu bar.
    @Test func theMenuBarStripIsNotTheMainWindow() throws {
        let strip = CGRect(x: 0, y: 0, width: 1_728, height: 33)
        let list = [
            Window(number: 86, owner: settings, frame: strip),
            Window(number: 89, owner: settings, frame: main),
        ]
        #expect(try #require(arrangement(list)).main == main)
        #expect(arrangement([Window(number: 86, owner: settings, frame: strip)]) == nil)
    }

    /// Nothing is guided by another app's window, however much it looks like System Settings.
    @Test func anotherAppsWindowsCountForNothing() {
        #expect(arrangement([Window(number: 5, owner: 41, frame: main)]) == nil)
    }

    private func arrangement(_ windows: [Window]) -> SystemSettingsWindows? {
        SystemSettingsWindowReader.arrangement(of: windows, owner: settings, isFrontmost: true)
    }
}
