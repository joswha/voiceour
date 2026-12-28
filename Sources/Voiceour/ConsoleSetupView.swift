import AppKit
import SwiftUI
import VoiceCore
import VoiceMac

/// The guided setup a fresh install opens on, in place of the console's tabs: the two macOS
/// permissions, a microphone check, one tap of the Fn key and one real dictation.
///
/// Each step is two halves: what to do on the leading side, and what it looks like on the
/// trailing one. Every state shown is read from macOS or from the app — a permission's mark
/// appears when macOS grants it, the key lights when the binder hears it, and the practice
/// sentence is an ordinary dictation. Nothing is ticked by hand and nothing is demanded: the
/// whole setup can be skipped, after which Home's "Get started" card carries what is left.
struct ConsoleSetupView: View {
    private let coordinator: DictationCoordinator
    private let flow: ConsoleSetupFlow

    /// Real TCC state in production; the harness pins a fixed answer through the seam Home and
    /// Settings read.
    private let permissions: PermissionsChecking = RenderOverrides.permissions ?? SystemPermissions()

    /// Nil until the first reading, so grants that were there already are not announced as news.
    @State private var readGrants: SetupGrants?
    private var grants: SetupGrants { readGrants ?? SetupGrants() }
    private var a11y = A11y()

    init(coordinator: DictationCoordinator, flow: ConsoleSetupFlow) {
        self.coordinator = coordinator
        self.flow = flow
    }

    var body: some View {
        Kit.Screen {
            VStack(spacing: 0) {
                header
                // Each step fades in over the one it replaces, which goes at once: its microphone
                // check and its hold on the Fn key end with it.
                ZStack {
                    step
                        .id(flow.step)
                        .transition(.asymmetric(insertion: .opacity, removal: .identity))
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .animation(Kit.Motion.quick(a11y), value: flow.step)
                modelStrip
            }
        }
        .onAppear {
            coordinator.setupDidAppear()
            // The probe whose repolling keeps the download's percentage moving.
            coordinator.refreshBackendHealth()
            refreshGrants()
        }
        // System Settings sits in front while a permission is given, so returning to this
        // window cannot be the only moment the answer is read: the mark is there before it is.
        .task(id: flow.step) {
            while flow.step == .permissions, !Task.isCancelled {
                refreshGrants()
                try? await Task.sleep(for: .milliseconds(250))
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            refreshGrants()
        }
        // Continue stays under the VoiceOver cursor while everything above it changes.
        .onChange(of: flow.step) { _, step in
            Kit.announce(step == .ready ? readyTitle : step.title)
        }
        .onChange(of: readGrants) { before, now in
            // A grant given in System Settings is the guide's to announce.
            guard let before, let now, coordinator.permissionGuide?.isGuiding != true else { return }
            if now.reach != before.reach, let news = PermissionGuideContent.news(of: now.reach) {
                Kit.announce("\(news).")
            }
            if now.microphone == .granted, before.microphone != .granted {
                Kit.announce("Voiceour may use the microphone now.")
            }
        }
    }

    // MARK: Header

    private var header: some View {
        VStack(spacing: 0) {
            ZStack {
                phases
                HStack {
                    Spacer()
                    if flow.step != .ready {
                        Kit.Button("Skip Setup", prominence: .plain) {
                            coordinator.finishSetup()
                        }
                        .help("Go to the console. Settings \u{25B8} Readiness can open this again.")
                        .accessibilityIdentifier("setup.skip")
                    }
                }
            }
            .padding(.horizontal, VoiceourMetrics.Space.lg)
            .frame(height: Self.headerHeight)

            Kit.Meter(fraction: Double(stepNumber) / Double(ConsoleSetupFlow.Step.allCases.count))
        }
    }

    private var phases: some View {
        HStack(spacing: VoiceourMetrics.Space.sm) {
            ForEach(ConsoleSetupFlow.Phase.allCases, id: \.self) { phase in
                if phase != .setUp {
                    SetupPhaseSeparator()
                }
                SetupPhaseLabel(phase: phase, isCurrent: phase == flow.step.phase)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Setup")
        .accessibilityValue(
            "\(flow.step.phase.rawValue), step \(stepNumber) of \(ConsoleSetupFlow.Step.allCases.count)"
        )
        // A group publishes no value; static text does.
        .accessibilityAddTraits(.isStaticText)
        .accessibilityIdentifier("setup.progress")
    }

    private var stepNumber: Int { flow.step.rawValue + 1 }

    private static let headerHeight: CGFloat = 44

    // MARK: Steps

    @ViewBuilder
    private var step: some View {
        switch flow.step {
        case .permissions:
            SetupPermissionsStep(
                flow: flow,
                grants: grants,
                needsMicrophone: coordinator.activeBackend != "fake",
                allowPasting: allowPasting,
                declinePasting: coordinator.declinePasting,
                allowMicrophone: allowMicrophone,
                openMicrophoneSettings: coordinator.openMicrophoneSettings
            )
        case .microphone:
            SetupMicrophoneStep(coordinator: coordinator, flow: flow)
        case .hotkey:
            SetupHotkeyStep(flow: flow, ownsKey: grants.reach == .everyApp)
        case .practice:
            SetupPracticeStep(coordinator: coordinator, flow: flow, canPaste: grants.reach != .none)
        case .ready:
            SetupReadyStep(
                title: readyTitle,
                isWaitingForModel: isWaitingForModel,
                reach: grants.reach,
                usesKey: flow.heardKey
            ) {
                coordinator.finishSetup()
            }
        }
    }

    /// A dictation started now would be refused, because the model is not on disk yet.
    private var isWaitingForModel: Bool { coordinator.modelReadinessRefusal != nil }
    private var readyTitle: String {
        isWaitingForModel ? "Almost ready" : ConsoleSetupFlow.Step.ready.title
    }

    // MARK: Speech model

    /// The model downloads while the reader goes through the setup, so its progress stays in
    /// view on every step until the practice dictation can use it.
    @ViewBuilder
    private var modelStrip: some View {
        let readout = ConsoleReadiness.backend(coordinator)
        if readout.severity != .ok {
            VStack(spacing: 0) {
                Kit.Rule()
                HStack(spacing: VoiceourMetrics.Space.md) {
                    Text("Speech model")
                        .roleStyle(.rowTitle)
                        .fixedSize()
                    Text(readout.detail)
                        .roleStyle(.meta)
                        .lineLimit(2)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if let progress = readout.progress {
                        Kit.Meter(fraction: progress, style: .download)
                            .frame(width: Self.modelMeterWidth)
                            .accessibilityIdentifier("setup.model.progress")
                    }
                    Kit.Pill(
                        Kit.Pill.sentence(readout.label),
                        tone: Kit.Pill.Tone(readout.severity),
                        size: .regular
                    )
                    .accessibilityIdentifier("setup.model")
                    if let remediation = readout.remediation?.identified("setup.model.action") {
                        Kit.Button(remediation.title, action: remediation.perform)
                            .accessibilityLabel(remediation.accessibilityLabel)
                            .accessibilityIdentifier(remediation.identifier)
                    }
                }
                .padding(.horizontal, Kit.Metrics.pagePadding)
                .padding(.vertical, VoiceourMetrics.Space.sm)
                .frame(minHeight: Self.headerHeight)
            }
        }
    }

    private static let modelMeterWidth: CGFloat = 160

    // MARK: Permissions

    private func refreshGrants() {
        let current = SetupGrants(
            microphone: permissions.microphone(),
            reach: permissions.pasteReach,
            route: permissions.pasteGrantRoute()
        )
        if current != readGrants {
            readGrants = current
        }
    }

    /// The first press leaves an older macOS to its own alert, whose button opens the list; a
    /// later one, under a button that says it opens System Settings, opens it.
    private func allowPasting() {
        let hasAsked = flow.askedForPasting
        flow.declinedPasting = false
        flow.askedForPasting = true
        coordinator.askForPasting(openingList: hasAsked)
    }

    private func allowMicrophone() {
        Task {
            _ = await permissions.requestMicrophone()
            refreshGrants()
        }
    }
}

/// What macOS allows Voiceour right now, read together so a step never mixes two moments.
struct SetupGrants: Equatable {
    var microphone: PermissionState = .notDetermined
    var reach: PasteReach = .none
    var route: PasteGrantRoute = .appSwitch
}

private struct SetupPhaseLabel: View {
    let phase: ConsoleSetupFlow.Phase
    let isCurrent: Bool
    @Environment(\.theme) private var theme

    var body: some View {
        Text(phase.rawValue)
            .roleStyle(isCurrent ? .rowTitle : .body)
            .foregroundStyle(isCurrent ? theme.text1 : theme.text2)
            .fixedSize()
    }
}

private struct SetupPhaseSeparator: View {
    @Environment(\.theme) private var theme

    var body: some View {
        Image(systemName: "chevron.right")
            .font(.system(size: 10, weight: .semibold))
            .foregroundStyle(theme.text3)
    }
}

/// One step's page: its words over its actions on the leading side, and its picture on a
/// `sunken` trailing side. The words scroll and the actions do not, so Continue is on screen
/// in the smallest window; both sides start at one height, so a title never moves between
/// steps.
struct SetupPage<Content: View, Actions: View, Panel: View>: View {
    private let title: String
    private let sentence: String
    private let goBack: (() -> Void)?
    private let content: Content
    private let actions: Actions
    private let panel: Panel
    @Environment(\.theme) private var theme
    /// Starts at the first-launch window, so a console at its default size draws its final
    /// layout on the first pass.
    @State private var isWide = true
    @State private var isTall = true

    /// `goBack` nil leaves the Back button out: the first step has nowhere to go back to.
    init(
        title: String,
        sentence: String,
        goBack: (() -> Void)?,
        @ViewBuilder content: () -> Content,
        @ViewBuilder actions: () -> Actions,
        @ViewBuilder panel: () -> Panel
    ) {
        self.title = title
        self.sentence = sentence
        self.goBack = goBack
        self.content = content()
        self.actions = actions()
        self.panel = panel()
    }

    var body: some View {
        HStack(spacing: 0) {
            VStack(spacing: 0) {
                ScrollView {
                    VStack(alignment: .leading, spacing: Kit.Metrics.sectionGap) {
                        VStack(alignment: .leading, spacing: VoiceourMetrics.Space.xs) {
                            Text(title)
                                .roleStyle(.display)
                                .fixedSize(horizontal: false, vertical: true)
                                .accessibilityAddTraits(.isHeader)
                                .accessibilityIdentifier("setup.title")
                            Text(sentence)
                                .roleStyle(.body)
                                .foregroundStyle(theme.text2)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        content
                    }
                    .frame(maxWidth: Self.measure, alignment: .leading)
                    .padding(Kit.Metrics.pagePadding)
                    .padding(.top, topInset)
                    .frame(maxWidth: .infinity)
                }

                HStack(spacing: VoiceourMetrics.Space.sm) {
                    if let goBack {
                        Kit.Button("Back", systemImage: "chevron.left", prominence: .plain, action: goBack)
                            .accessibilityIdentifier("setup.back")
                            // A plain button draws no plate, so its glyph lines up with the words.
                            .padding(.leading, -VoiceourMetrics.Space.md)
                    }
                    Spacer(minLength: 0)
                    actions
                }
                .frame(maxWidth: Self.measure)
                .padding(.horizontal, Kit.Metrics.pagePadding)
                .padding(.vertical, VoiceourMetrics.Space.lg)
                .frame(maxWidth: .infinity)
            }
            .frame(maxWidth: .infinity)

            ScrollView {
                panel
                    .frame(maxWidth: Self.measure)
                    .padding(Kit.Metrics.pagePadding)
                    .padding(.top, topInset)
                    .frame(maxWidth: .infinity)
            }
            .frame(width: isWide ? 560 : 400)
            .background(theme.sunken)
            .overlay(alignment: .leading) { Kit.Rule(.vertical) }
            .environment(\.surfaceGround, SurfaceGround(theme.sunken))
        }
        .onGeometryChange(for: CGSize.self) {
            $0.size
        } action: { size in
            isWide = size.width >= Kit.Metrics.railBelow
            isTall = size.height >= Self.tallFrom
        }
    }

    /// Room above the content where the window has it to spare.
    private var topInset: CGFloat { isTall ? 72 : 0 }

    /// The page height from which the longest step still fits under the taller inset.
    private static var tallFrom: CGFloat { 640 }

    /// The widest either side's content grows, so a line of guidance stays a comfortable read.
    private static var measure: CGFloat { 440 }
}
