import AppKit
import Darwin
import SwiftUI
import VoiceMac

@main
struct VoiceourApp: App {
    @NSApplicationDelegateAdaptor(VoiceourAppDelegate.self) private var appDelegate
    @State private var coordinator: DictationCoordinator
    private let recordingOverlay: RecordingOverlayController

    init() {
        // First statement in the process, before any side effect: the offscreen UI
        // harness must not mute audio, build a coordinator, or claim an activation
        // policy. `UIHarnessRequest` is nil unless `--ui-harness` is present, so a
        // normal launch falls straight through.
        //
        // `scripts/bundle.sh` builds without `-DUI_HARNESS`, so this block and the
        // harness objects behind it never link into the shipping binary. Such a build
        // refuses the flag: falling through would start the app itself, on the user's
        // own support directory, for a command that asked for an offscreen render.
        #if UI_HARNESS
            if CommandLine.arguments.contains(UIHarnessRequest.flag) {
                guard let request = UIHarnessRequest(arguments: CommandLine.arguments) else {
                    fputs(UIHarnessRequest.usage + "\n", stderr)
                    Darwin.exit(2)
                }
                Darwin.exit(UIHarnessMain.run(request) ? 0 : 1)
            }
        #else
            if CommandLine.arguments.contains("--ui-harness") {
                fputs("Voiceour: this build has no UI harness; build with -Xswiftc -DUI_HARNESS.\n", stderr)
                Darwin.exit(2)
            }
        #endif
        // SwiftUI constructs the live coordinator before did-finish-launching;
        // guard here too so a duplicate cannot spawn its hotkey or sidecar first.
        if VoiceourAppDelegate.terminateIfDuplicateApplication() {
            Darwin.exit(0)
        }
        SystemAudioMuter.recoverDurableOwnershipIfNeeded()
        if CommandLine.arguments.contains("--self-test") {
            let ok = VoiceourSelfTest.run()
            Darwin.exit(ok ? 0 : 1)
        }
        // Home's heatmap is this app's only tooltip, and it is a data surface:
        // hovering a square *is* the reading gesture, so AppKit's two-second
        // arming delay is the whole latency of the feature. The delay is a
        // process-wide default rather than a property of a tooltip rect, which
        // costs nothing here — there is no other tooltip to make jumpy.
        //
        // Registered, not set: the registration domain is volatile, so this
        // writes nothing to the user's preferences and a reader who has chosen
        // their own `NSInitialToolTipDelay` still outranks it.
        UserDefaults.standard.register(defaults: ["NSInitialToolTipDelay": 1])
        NSApplication.shared.setActivationPolicy(.accessory)
        let liveCoordinator = DictationCoordinator.live()
        // Before any window exists, so the console's first frame is already in the saved
        // appearance rather than flashing the system's.
        ThemeRoot.applyAppAppearance(liveCoordinator.settings.consoleAppearance)
        liveCoordinator.permissionGuide = PermissionGuideController(coordinator: liveCoordinator)
        let recordingOverlay = RecordingOverlayController(coordinator: liveCoordinator)
        recordingOverlay.bind(to: liveCoordinator.statePublisher)
        _coordinator = State(initialValue: liveCoordinator)
        self.recordingOverlay = recordingOverlay
        appDelegate.coordinator = liveCoordinator
    }

    var body: some Scene {
        MenuBarExtra {
            MenuView(coordinator: coordinator)
        } label: {
            MenuBarLabel(coordinator: coordinator)
        }
        .menuBarExtraStyle(.window)

        Window("Voiceour", id: "main") {
            ConsoleWindowView(coordinator: coordinator, initialTab: LaunchOptions.consoleSectionOverride)
        }
        .defaultSize(
            width: VoiceourMetrics.Window.defaultWidth,
            height: VoiceourMetrics.Window.defaultHeight
        )
        // The root's minimum frame is the window's minimum size.
        .windowResizability(.contentMinSize)
    }
}
