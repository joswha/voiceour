import AppKit
import SwiftUI
import VoiceCore
import VoiceMac

// MARK: Permissions

/// Step one: the two macOS permissions, one open at a time, pasting first.
///
/// Pasting is optional, because Voiceour then copies instead; the microphone is not. The
/// trailing half shows what System Settings will ask for the permission in hand, and once both
/// are answered it says what happens to the reader's words.
struct SetupPermissionsStep: View {
    let flow: ConsoleSetupFlow
    let grants: SetupGrants
    /// False on the fake development backend, which records nothing.
    let needsMicrophone: Bool
    /// Takes the reader to the list that grants it; see `DictationCoordinator.askForPasting`.
    let allowPasting: () -> Void
    let declinePasting: () -> Void
    let allowMicrophone: () -> Void
    let openMicrophoneSettings: () -> Void

    private enum Pasting {
        case everyApp
        case chosenApps
        case declined
        case waiting
        case unasked
    }

    private var pasting: Pasting {
        switch grants.reach {
        case .everyApp: .everyApp
        case .chosenApps: .chosenApps
        case .none: flow.declinedPasting ? .declined : flow.askedForPasting ? .waiting : .unasked
        }
    }

    private var pastingIsSettled: Bool { pasting != .waiting && pasting != .unasked }
    private var microphoneIsSettled: Bool { !needsMicrophone || grants.microphone == .granted }
    private var a11y = A11y()

    init(
        flow: ConsoleSetupFlow,
        grants: SetupGrants,
        needsMicrophone: Bool,
        allowPasting: @escaping () -> Void,
        declinePasting: @escaping () -> Void,
        allowMicrophone: @escaping () -> Void,
        openMicrophoneSettings: @escaping () -> Void
    ) {
        self.flow = flow
        self.grants = grants
        self.needsMicrophone = needsMicrophone
        self.allowPasting = allowPasting
        self.declinePasting = declinePasting
        self.allowMicrophone = allowMicrophone
        self.openMicrophoneSettings = openMicrophoneSettings
    }

    var body: some View {
        page
            // One card closes and the next opens as macOS answers, and neither jumps.
            .animation(Kit.Motion.standard(a11y), value: pasting)
            .animation(Kit.Motion.standard(a11y), value: grants.microphone)
    }

    private var page: some View {
        SetupPage(
            title: ConsoleSetupFlow.Step.permissions.title,
            sentence: "Two permissions, then a short try-out.",
            goBack: nil
        ) {
            VStack(spacing: VoiceourMetrics.Space.md) {
                pastingCard
                microphoneCard
            }
        } actions: {
            Kit.Button("Continue", prominence: .primary, action: flow.advance)
                .disabled(!pastingIsSettled || !microphoneIsSettled)
                .accessibilityIdentifier("setup.continue")
        } panel: {
            if !pastingIsSettled {
                SetupPastingGuide(route: grants.route, hasAsked: flow.askedForPasting)
            } else if !microphoneIsSettled {
                SetupGuide(
                    title: grants.microphone == .denied ? "Turn the microphone on" : "What macOS asks",
                    steps: grants.microphone == .denied
                        ? [
                            "Click Open System Settings.",
                            "Turn on Voiceour in the \u{201C}\(SystemSettingsLabels.shown.microphone)\u{201D} list.",
                            "Click \u{201C}\(SystemSettingsLabels.shown.quitAndReopen)\u{201D} when macOS offers it: "
                                + "Voiceour gets the microphone only after a restart.",
                        ]
                        : ["Click Allow here.", "Click Allow in the macOS dialog."],
                    note: "macOS shows an orange dot in the menu bar whenever a microphone is open."
                )
            } else {
                SetupPrivacyFacts()
            }
        }
    }

    // MARK: Pasting

    private var pastingCard: some View {
        SetupPermissionCard(
            title: "Let Voiceour paste for you",
            caption: pastingCaption,
            pill: pastingPill,
            isDone: grants.reach != .none,
            identifier: "setup.paste"
        ) {
            switch pasting {
            case .everyApp:
                EmptyView()
            case .chosenApps:
                Kit.Button("Change Apps\u{2026}", action: allowPasting)
                    .accessibilityLabel("Change the apps Voiceour may paste into")
                    .accessibilityIdentifier("setup.paste.settings")
            case .declined:
                Kit.Button("Allow Pasting", action: allowPasting)
                    .accessibilityIdentifier("setup.paste.allow")
            case .unasked:
                Kit.Button("Allow", prominence: .primary, action: allowPasting)
                    .accessibilityLabel("Allow pasting")
                    .accessibilityIdentifier("setup.paste.allow")
                notNow
            case .waiting:
                Kit.Button("Open System Settings\u{2026}", prominence: .primary, action: allowPasting)
                    .accessibilityLabel("Open System Settings for pasting")
                    .accessibilityIdentifier("setup.paste.settings")
                notNow
            }
        }
    }

    private var notNow: some View {
        Kit.Button("Not Now", prominence: .plain, action: declinePasting)
            .accessibilityLabel("Not Now, continue without pasting")
            .accessibilityIdentifier("setup.paste.decline")
    }

    private var pastingCaption: String? {
        switch pasting {
        case .everyApp:
            nil
        case .chosenApps:
            "Voiceour pastes into the apps you chose. In all others it copies, and you press \u{2318}V."
        case .declined:
            "Your words go to the clipboard and you press \u{2318}V."
        case .unasked:
            "Your words land where your cursor is. Without this they go to the clipboard and you press \u{2318}V."
        case .waiting:
            "Your words land where your cursor is. Without this they go to the clipboard and you press \u{2318}V. "
                + "If you have allowed it and nothing changes here, quit Voiceour and open it again."
        }
    }

    private var pastingPill: (word: String, tone: Kit.Pill.Tone)? {
        switch pasting {
        case .everyApp: ("Allowed", .success)
        case .chosenApps: ("Chosen apps", .success)
        case .declined: ("Copy only", .neutral)
        case .waiting: ("Waiting for macOS", .info)
        case .unasked: ("Optional", .neutral)
        }
    }

    // MARK: Microphone

    private var microphoneCard: some View {
        SetupPermissionCard(
            title: "Let Voiceour hear you",
            caption: microphoneCaption,
            pill: microphonePill,
            isDone: microphoneIsSettled,
            identifier: "setup.microphone"
        ) {
            // Closed until pasting is answered, so only one card asks at a time.
            if pastingIsSettled, !microphoneIsSettled {
                if grants.microphone == .denied {
                    Kit.Button("Open System Settings\u{2026}", prominence: .primary, action: openMicrophoneSettings)
                        .accessibilityLabel("Open System Settings for the microphone")
                        .accessibilityIdentifier("setup.microphone.settings")
                } else {
                    Kit.Button("Allow", prominence: .primary, action: allowMicrophone)
                        .accessibilityLabel("Allow the microphone")
                        .accessibilityIdentifier("setup.microphone.allow")
                }
            }
        }
    }

    private var microphoneCaption: String? {
        guard pastingIsSettled, !microphoneIsSettled else { return nil }
        return grants.microphone == .denied
            ? "The microphone is blocked, so there is nothing to transcribe. Only System Settings can turn it on."
            : "The microphone is open only while you dictate, or test it in the next step."
    }

    private var microphonePill: (word: String, tone: Kit.Pill.Tone)? {
        if !needsMicrophone { return ("Not required", .neutral) }
        return switch grants.microphone {
        case .granted: ("Allowed", .success)
        case .denied: ("Blocked", .critical)
        case .notDetermined: ("Required", .neutral)
        }
    }
}

/// One permission: its name and where it stands, and, while it is the one in hand, why
/// Voiceour wants it and the button that asks.
private struct SetupPermissionCard<Actions: View>: View {
    private let title: String
    private let caption: String?
    private let pill: (word: String, tone: Kit.Pill.Tone)?
    private let isDone: Bool
    private let identifier: String
    private let actions: Actions
    @Environment(\.theme) private var theme

    init(
        title: String,
        caption: String?,
        pill: (word: String, tone: Kit.Pill.Tone)?,
        isDone: Bool,
        identifier: String,
        @ViewBuilder actions: () -> Actions
    ) {
        self.title = title
        self.caption = caption
        self.pill = pill
        self.isDone = isDone
        self.identifier = identifier
        self.actions = actions()
    }

    var body: some View {
        Kit.Card {
            VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
                HStack(spacing: VoiceourMetrics.Space.sm) {
                    // The pill says it in words; the mark repeats it as a shape.
                    Image(systemName: isDone ? "checkmark.circle.fill" : "circle")
                        .font(.system(size: 16, weight: .regular))
                        .foregroundStyle(isDone ? theme.success.text : theme.text3)
                        .accessibilityHidden(true)
                    Text(title)
                        .roleStyle(.heading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if let pill {
                        Kit.Pill(pill.word, tone: pill.tone, size: .regular)
                            .accessibilityIdentifier(identifier)
                    }
                }
                if let caption {
                    Text(caption)
                        .roleStyle(.body)
                        .foregroundStyle(theme.text2)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("\(identifier).detail")
                    HStack(spacing: VoiceourMetrics.Space.sm) {
                        actions
                    }
                }
            }
        }
    }
}

/// The steps System Settings takes for pasting on this macOS, with the button names it shows.
///
/// From macOS 27.3 the app has to be added by hand, and the sheet that follows offers two
/// reaches, so the steps picture it and say what the reader gets with each. What Voiceour does
/// with each warning is the permission guide's to say, beside the warnings themselves; it folds
/// out here too, for a reader who wants to know before going, or whose display leaves the guide
/// no room.
private struct SetupPastingGuide: View {
    let route: PasteGrantRoute
    /// Allow has been pressed, so the card's button now reads Open System Settings.
    let hasAsked: Bool
    @State private var showsWarnings = false
    private let labels = SystemSettingsLabels.shown

    var body: some View {
        switch route {
        case .appSwitch:
            SetupGuide(
                title: "In System Settings",
                steps: [
                    hasAsked
                        ? "Click Open System Settings here."
                        : "Click Allow here, then Open System Settings in the macOS alert.",
                    "Turn on Voiceour under \u{201C}\(labels.list)\u{201D}.",
                    "Confirm with Touch ID or your password if macOS asks.",
                ],
                note: "macOS warns about everything this access allows. \(PermissionGuideContent.purpose)"
            )
        case .protectionOverride:
            // The three steps the guide's card counts, so the two never disagree on where the
            // reader is, with every button named for a display that has no room for the card.
            SetupGuide(
                title: "In System Settings",
                steps: [
                    "Click \(hasAsked ? "Open System Settings" : "Allow") here. In "
                        + "\u{201C}\(labels.list)\u{201D}, click + and choose Voiceour under "
                        + "\u{201C}\(labels.recentlyRequested)\u{201D}, or with \u{201C}\(labels.chooseApp)\u{201D}.",
                    "Choose where Voiceour may paste, as explained below.",
                    "For chosen apps, add each with +, set it to \u{201C}\(labels.atAnyTime)\u{201D} and click "
                        + "\u{201C}\(labels.done)\u{201D}. For every app, click \u{201C}\(labels.ok)\u{201D} on the "
                        + "five warnings, then \u{201C}\(labels.allowOverride)\u{201D}.",
                ],
                note: "macOS asks for Touch ID or your password to confirm, and warns about everything this access "
                    + "allows. \(PermissionGuideContent.purpose)",
                picture: { picture }
            )
        }
    }

    private var picture: some View {
        VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
            SetupOverrideSheet(labels: labels)
            PermissionGuideChoices(choices: PermissionGuideContent.choices(labels))
            Text(PermissionGuideContent.copiesEitherWay)
                .roleStyle(.meta)
                .fixedSize(horizontal: false, vertical: true)
            Kit.Disclosure(
                "The five warnings, explained", isExpanded: $showsWarnings, identifier: "setup.paste.warnings"
            ) {
                PermissionGuideWarnings(warnings: PermissionGuideContent.warnings(labels))
            }
        }
    }
}

/// The sheet macOS 27.3 shows for a new app, so the reader knows it when it comes: both choices
/// and the way out, none of them marked, because the choice is the reader's. A picture of
/// something else's window, so it is silent to VoiceOver: the words beside it name both choices.
private struct SetupOverrideSheet: View {
    let labels: SystemSettingsLabels
    @Environment(\.theme) private var theme

    var body: some View {
        VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
            Text(labels.choiceTitle)
                .roleStyle(.label)
                .foregroundStyle(theme.text1)
            ViewThatFits(in: .horizontal) {
                HStack(spacing: VoiceourMetrics.Space.sm) {
                    button(labels.overrideProtections)
                    Spacer(minLength: VoiceourMetrics.Space.sm)
                    button(labels.cancel)
                    button(labels.chooseApps)
                }
                VStack(alignment: .leading, spacing: VoiceourMetrics.Space.sm) {
                    button(labels.overrideProtections)
                    button(labels.cancel)
                    button(labels.chooseApps)
                }
            }
        }
        .padding(VoiceourMetrics.Space.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(theme.sunken, in: RoundedRectangle(cornerRadius: Self.radius, style: .continuous))
        .environment(\.surfaceGround, SurfaceGround(theme.sunken))
        .accessibilityHidden(true)
    }

    private func button(_ title: String) -> some View {
        Text(title)
            .roleStyle(.label)
            .foregroundStyle(theme.text1)
            .lineLimit(1)
            .padding(.horizontal, VoiceourMetrics.Space.sm)
            .frame(height: VoiceourMetrics.Space.xl)
            .background(theme.hover, in: RoundedRectangle(cornerRadius: Kit.Metrics.controlRadius, style: .continuous))
            .environment(\.surfaceGround, SurfaceGround(theme.hover))
    }

    private static let radius: CGFloat = 10
}

/// Numbered steps in a card, an optional picture under them, and one line of why.
private struct SetupGuide<Picture: View>: View {
    private let title: String
    private let steps: [String]
    private let note: String
    private let picture: Picture

    init(title: String, steps: [String], note: String, @ViewBuilder picture: () -> Picture) {
        self.title = title
        self.steps = steps
        self.note = note
        self.picture = picture()
    }

    var body: some View {
        Kit.Card {
            VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
                Text(title)
                    .roleStyle(.heading)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                ForEach(Array(steps.enumerated()), id: \.offset) { index, step in
                    SetupNumberedStep(number: index + 1, text: step)
                }
                picture
                Text(note)
                    .roleStyle(.meta)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

extension SetupGuide where Picture == EmptyView {
    fileprivate init(title: String, steps: [String], note: String) {
        self.init(title: title, steps: steps, note: note) { EmptyView() }
    }
}

struct SetupNumberedStep: View {
    let number: Int
    let text: String
    @Environment(\.theme) private var theme

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: VoiceourMetrics.Space.sm) {
            Text(verbatim: "\(number)")
                .roleStyle(.label)
                .foregroundStyle(theme.accentText)
                .frame(width: Kit.Metrics.iconTileSmall, height: Kit.Metrics.iconTileSmall)
                .background(theme.accentWash, in: Circle())
                .environment(\.surfaceGround, SurfaceGround(theme.accentWash))
            Text(text)
                .roleStyle(.body)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .combine)
    }
}

/// A fact with a glyph, its name and one sentence: what the setup's closing panels are made of.
private struct SetupFact<Tile: View>: View {
    private let title: String
    private let text: String
    private let tile: Tile

    init(title: String, text: String, @ViewBuilder tile: () -> Tile) {
        self.title = title
        self.text = text
        self.tile = tile()
    }

    var body: some View {
        HStack(alignment: .top, spacing: VoiceourMetrics.Space.md) {
            tile
            VStack(alignment: .leading, spacing: VoiceourMetrics.Space.hair) {
                Text(title)
                    .roleStyle(.rowTitle)
                    .fixedSize(horizontal: false, vertical: true)
                Text(text)
                    .roleStyle(.meta)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .combine)
    }
}

extension SetupFact where Tile == Kit.IconTile {
    fileprivate init(systemImage: String, title: String, text: String) {
        self.init(title: title, text: text) { Kit.IconTile(systemImage: systemImage) }
    }
}

/// What happens to the reader's words, once both permissions are answered.
private struct SetupPrivacyFacts: View {
    var body: some View {
        Kit.Card {
            VStack(alignment: .leading, spacing: VoiceourMetrics.Space.lg) {
                Text("Your words stay on this Mac")
                    .roleStyle(.heading)
                    .accessibilityAddTraits(.isHeader)
                SetupFact(
                    systemImage: "cpu",
                    title: "Recognized here",
                    text: "Speech becomes text on this Mac. There is no account and no cloud transcription."
                )
                SetupFact(
                    systemImage: "waveform.slash",
                    title: "Recordings are not kept",
                    text: "Each one is deleted as soon as it is transcribed, cancelled or fails."
                )
                SetupFact(
                    systemImage: "clock.arrow.circlepath",
                    title: "History is a file you can clear",
                    text: "Transcripts stay in Voiceour\u{2019}s folder. Voiceour sends text off this Mac only if you "
                        + "turn on sorting in Settings \u{25B8} Memory."
                )
            }
        }
    }
}

// MARK: Microphone

/// Step two: whether the microphone Voiceour will record with hears the reader.
///
/// The microphone is open only while this step is in front and no dictation runs, and closes
/// by itself after a minute.
struct SetupMicrophoneStep: View {
    let coordinator: DictationCoordinator
    let flow: ConsoleSetupFlow
    @Environment(\.theme) private var theme
    @State private var isInFront = true
    @State private var availableMicrophones: [CoreAudioInputDevice.AvailableMicrophone] = []

    private var wantsCheck: Bool { isInFront && !coordinator.state.isActive }

    var body: some View {
        SetupPage(
            title: ConsoleSetupFlow.Step.microphone.title,
            sentence: "This tests the microphone Voiceour records with. Nothing you say here is transcribed or kept.",
            goBack: flow.goBack
        ) {
            VStack(alignment: .leading, spacing: VoiceourMetrics.Space.lg) {
                VStack(alignment: .leading, spacing: VoiceourMetrics.Space.xs) {
                    Text("Do the bars move while you speak?")
                        .roleStyle(.heading)
                        .fixedSize(horizontal: false, vertical: true)
                    Text("If they stay still, choose another microphone.")
                        .roleStyle(.body)
                        .foregroundStyle(theme.text2)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Kit.Card(padding: VoiceourMetrics.Space.md) {
                    HStack(spacing: VoiceourMetrics.Space.md) {
                        Text("Microphone")
                            .roleStyle(.body)
                            .fixedSize()
                        Spacer(minLength: 0)
                        MicrophonePicker(coordinator: coordinator, availableMicrophones: availableMicrophones)
                    }
                }
            }
        } actions: {
            Kit.Button("Continue", prominence: .primary, action: flow.advance)
                .accessibilityIdentifier("setup.continue")
        } panel: {
            Kit.Card(padding: Kit.Metrics.pagePadding) {
                VStack(spacing: VoiceourMetrics.Space.lg) {
                    SetupLevelBars(meter: flow.inputMeter)
                    status
                    if canTestAgain {
                        Kit.Button("Test Again", action: coordinator.startMicrophoneCheck)
                            .accessibilityIdentifier("setup.microphone.retry")
                    }
                }
                .frame(maxWidth: .infinity)
            }
        }
        // Read again while the step shows, because it tells the reader to choose another
        // microphone and they may have to plug that one in first.
        .task {
            while !Task.isCancelled {
                refreshMicrophones()
                try? await Task.sleep(for: .seconds(2))
            }
        }
        .onChange(of: flow.heardVoice) { _, heard in
            if heard { Kit.announce("Voiceour hears you.") }
        }
        .onChange(of: flow.microphoneCheck) { _, check in
            if case .failed(let cause) = check { Kit.announce(cause) }
        }
        .onChange(of: wantsCheck, initial: true) { _, wants in
            if wants {
                coordinator.startMicrophoneCheck()
            } else {
                coordinator.stopMicrophoneCheck()
            }
        }
        // A new choice reaches the recorder at its next start, so the check starts over.
        .onChange(of: coordinator.settings.preferredMicrophoneUID) {
            guard wantsCheck else { return }
            coordinator.startMicrophoneCheck()
        }
        .onDisappear(perform: coordinator.stopMicrophoneCheck)
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didResignActiveNotification)) { _ in
            isInFront = false
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            isInFront = true
        }
    }

    private var canTestAgain: Bool {
        switch flow.microphoneCheck {
        case .off, .failed: wantsCheck
        case .opening, .listening: false
        }
    }

    private var status: some View {
        let line: (text: String, color: Color) =
            switch flow.microphoneCheck {
            case .off: ("The microphone is closed.", theme.text2)
            case .opening: ("Opening the microphone\u{2026}", theme.text2)
            case .listening where flow.heardVoice: ("Voiceour hears you.", theme.success.text)
            case .listening: ("Listening.", theme.text2)
            case .failed(let cause): (cause, theme.critical.text)
            }
        return Text(line.text)
            .roleStyle(.body)
            .foregroundStyle(line.color)
            .multilineTextAlignment(.center)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier("setup.microphone.status")
    }

    private func refreshMicrophones() {
        let current = RenderOverrides.availableMicrophones ?? CoreAudioInputDevice.availableMicrophones()
        if current != availableMicrophones { availableMicrophones = current }
    }
}

/// The input level as a row of bars. Silent to VoiceOver: the line under it says whether
/// Voiceour hears the reader.
private struct SetupLevelBars: View {
    @ObservedObject var meter: AudioLevelMeter
    @Environment(\.theme) private var theme

    private static let count = 16

    var body: some View {
        let lit = Int((meter.level * Float(Self.count)).rounded())
        HStack(spacing: VoiceourMetrics.Space.sm) {
            ForEach(0..<Self.count, id: \.self) { index in
                Capsule()
                    .fill(index < lit ? theme.accent : theme.meterTrack)
                    .frame(width: VoiceourMetrics.Space.sm, height: 36)
            }
        }
        .accessibilityHidden(true)
    }
}

// MARK: Key

/// Step three: one tap of Fn, which lights the key instead of starting a recording.
struct SetupHotkeyStep: View {
    let flow: ConsoleSetupFlow
    /// Voiceour takes the key before macOS does, which only the permission for every app allows.
    let ownsKey: Bool
    @Environment(\.theme) private var theme
    @State private var showsHelp = false
    @State private var macOSUse = SetupHotkeyStep.currentGlobeKeySetting

    private static var currentGlobeKeySetting: GlobeKeySetting {
        RenderOverrides.globeKeySetting ?? .current()
    }

    /// What macOS does with the same key, where Voiceour cannot keep the press from it: its key
    /// tap swallows only the press that opens the emoji picker.
    private var conflict: String? {
        switch macOSUse {
        case .doNothing: nil
        case .startDictation: "macOS listens to this key too: two quick taps start its own Dictation."
        case .changeInputSource: "macOS uses this key too: a tap also switches to your next input source."
        case .showEmoji: ownsKey ? nil : "macOS uses this key too, to open its emoji picker."
        case .systemDefault: ownsKey ? nil : "macOS may act on this key too, for example by opening its emoji picker."
        }
    }

    var body: some View {
        SetupPage(
            title: ConsoleSetupFlow.Step.hotkey.title,
            sentence: "Press and release Fn, or Globe, by itself. One tap starts a dictation and the next one "
                + "finishes it. There is nothing to hold down.",
            goBack: flow.goBack
        ) {
            VStack(alignment: .leading, spacing: VoiceourMetrics.Space.lg) {
                Text(flow.heardKey ? "Voiceour heard the tap." : "Try it now: the key lights when Voiceour hears it.")
                    .roleStyle(.heading)
                    .foregroundStyle(flow.heardKey ? theme.success.text : theme.text1)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("setup.key.status")

                if let conflict {
                    conflictCard(conflict)
                }

                Kit.Disclosure("Nothing happens?", isExpanded: $showsHelp, identifier: "setup.key.help") {
                    VStack(alignment: .leading, spacing: VoiceourMetrics.Space.sm) {
                        help(
                            "Many external keyboards keep Fn to themselves. Use the Mac\u{2019}s own keyboard, or a "
                                + "keyboard with a Globe key.")
                        help("Tap the key alone. Fn together with another key is not a dictation.")
                        help("Start Dictation in the menu bar does the same as the key.")
                    }
                }
            }
        } actions: {
            if !flow.heardKey {
                Kit.Button("Continue Without It", action: flow.advance)
                    .accessibilityIdentifier("setup.key.without")
            }
            Kit.Button("Continue", prominence: .primary, action: flow.advance)
                .disabled(!flow.heardKey)
                .accessibilityIdentifier("setup.continue")
        } panel: {
            SetupKeyboard(isLit: flow.heardKey)
        }
        .onAppear { flow.isKeyStepInFront = true }
        .onDisappear { flow.isKeyStepInFront = false }
        .onChange(of: flow.heardKey) { _, heard in
            if heard { Kit.announce("Voiceour heard the tap.") }
        }
        // In another app the tap is a dictation, as it always is.
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didResignActiveNotification)) { _ in
            flow.isKeyStepInFront = false
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            flow.isKeyStepInFront = true
            // The reader may be back from changing it.
            macOSUse = Self.currentGlobeKeySetting
        }
    }

    private func conflictCard(_ conflict: String) -> some View {
        let labels = SystemSettingsLabels.shown
        let remedy =
            "In Keyboard settings, set \u{201C}\(labels.globeKey)\u{201D} to \u{201C}\(labels.doNothing)\u{201D}."
        return Kit.Card(padding: VoiceourMetrics.Space.md) {
            VStack(alignment: .leading, spacing: VoiceourMetrics.Space.sm) {
                Text("\(conflict) \(remedy)")
                    .roleStyle(.body)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("setup.key.conflict")
                Kit.Button("Open Keyboard Settings\u{2026}") { SystemSettingsPane.keyboard.open() }
                    .accessibilityIdentifier("setup.key.keyboard-settings")
            }
        }
    }

    private func help(_ text: String) -> some View {
        Text(text)
            .roleStyle(.body)
            .foregroundStyle(theme.text2)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// The bottom-left corner of a Mac keyboard with Fn picked out. Silent to VoiceOver: the step
/// says which key it is and whether it was heard.
private struct SetupKeyboard: View {
    let isLit: Bool
    @Environment(\.theme) private var theme

    var body: some View {
        Kit.Card(padding: Kit.Metrics.pagePadding) {
            VStack(alignment: .leading, spacing: Self.gap) {
                row([64, 48, 48, 48])
                row([80, 48, 48, 32])
                HStack(spacing: Self.gap) {
                    fnKey
                    key("\u{2303}", width: 48)
                    key("\u{2325}", width: 48)
                    key("\u{2318}", width: 64)
                }
            }
            .frame(maxWidth: .infinity)
        }
        .accessibilityHidden(true)
    }

    private func row(_ widths: [CGFloat]) -> some View {
        HStack(spacing: Self.gap) {
            ForEach(Array(widths.enumerated()), id: \.offset) { _, width in
                key(nil, width: width)
            }
        }
    }

    private var fnKey: some View {
        VStack(spacing: VoiceourMetrics.Space.xs) {
            Text("fn")
                .roleStyle(.rowTitle)
                .foregroundStyle(isLit ? theme.onAccent : theme.text1)
            Image(systemName: "globe")
                .font(.system(size: 12, weight: .medium))
                .foregroundStyle(isLit ? theme.onAccent : theme.text1)
        }
        .frame(width: 48, height: Self.height)
        .background(isLit ? theme.accent : theme.raised, in: Self.shape)
        .overlay { Self.shape.strokeBorder(isLit ? theme.accent : theme.focusRing, lineWidth: 2) }
        .environment(\.surfaceGround, SurfaceGround(isLit ? theme.accent : theme.raised))
    }

    private func key(_ symbol: String?, width: CGFloat) -> some View {
        Self.shape
            .fill(theme.sunken)
            .overlay { Self.shape.strokeBorder(theme.border, lineWidth: 1) }
            .overlay {
                if let symbol {
                    Text(symbol)
                        .roleStyle(.body)
                        .foregroundStyle(theme.text3)
                }
            }
            .environment(\.surfaceGround, SurfaceGround(theme.sunken))
            .frame(width: width, height: Self.height)
    }

    private static let gap = VoiceourMetrics.Space.sm
    private static let height: CGFloat = 48
    private static let shape = RoundedRectangle(cornerRadius: 8, style: .continuous)
}

// MARK: Practice

/// Step four: one real dictation, into the box beside it.
///
/// Nothing is staged. The tap, the recording, the four text stages, the delivery and the
/// History row are those of any dictation, so a sentence that lands here will land elsewhere.
struct SetupPracticeStep: View {
    let coordinator: DictationCoordinator
    @Bindable var flow: ConsoleSetupFlow
    let canPaste: Bool
    @Environment(\.theme) private var theme
    @FocusState private var isBoxFocused: Bool

    /// Said with the slips cleanup removes, so the reader sees them go.
    static let sentence = "Um, let\u{2019}s move the the meeting to half past nine tomorrow."

    /// Why a tap would be refused right now: the model is not on disk yet.
    private var isWaitingForModel: Bool { coordinator.modelReadinessRefusal != nil }
    private var isDone: Bool { flow.practiceOutcome != nil || !flow.practiceText.isEmpty }
    /// Without a key Voiceour has heard, telling the reader to tap one would leave them with
    /// nothing to try, so the step offers the menu's own command instead.
    private var usesKey: Bool { flow.heardKey }

    var body: some View {
        SetupPage(
            title: ConsoleSetupFlow.Step.practice.title,
            sentence: "This is an ordinary dictation: it is kept in your History like any other.",
            goBack: flow.goBack
        ) {
            VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
                if isWaitingForModel {
                    Text(
                        "The speech model is not ready yet, so a dictation is refused. The line below shows where it "
                            + "stands."
                    )
                    .roleStyle(.body)
                    .foregroundStyle(theme.caution.text)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("setup.practice.waiting")
                }
                SetupNumberedStep(number: 1, text: usesKey ? "Tap Fn." : "Click Start Dictation.")
                SetupNumberedStep(number: 2, text: "Read this aloud, slips included:")
                Kit.Card {
                    Text(Self.sentence)
                        .roleStyle(.reading)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("setup.practice.sentence")
                }
                SetupNumberedStep(number: 3, text: usesKey ? "Tap Fn again." : "Click Finish Dictation.")
                if !canPaste {
                    SetupNumberedStep(number: 4, text: "Press \u{2318}V to put your words in the box.")
                }
                Text(
                    (coordinator.settings.cleanupEnabled
                        ? "Voiceour leaves out the \u{201C}um\u{201D} and the repeated word. " : "")
                        + "You can also say something of your own, in English, French, German, Spanish, Portuguese, "
                        + "Italian or Japanese."
                )
                .roleStyle(.meta)
                .fixedSize(horizontal: false, vertical: true)
            }
        } actions: {
            if !isDone {
                Kit.Button("Skip This", action: flow.advance)
                    .accessibilityIdentifier("setup.practice.skip")
            }
            Kit.Button("Continue", prominence: .primary, action: flow.advance)
                .disabled(!isDone)
                .accessibilityIdentifier("setup.continue")
        } panel: {
            Kit.Card {
                VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
                    HStack {
                        Text("Your words land here")
                            .roleStyle(.heading)
                        Spacer(minLength: VoiceourMetrics.Space.sm)
                        progressPill
                    }
                    box
                    result
                    if !usesKey {
                        startButton
                    }
                }
            }
        }
        .onAppear {
            isBoxFocused = true
            // Whatever went wrong before this step is not this try's result.
            coordinator.forgetLastTake()
        }
        // The paste goes to whatever has focus when the words are ready, and a reader who works
        // the step by keyboard has just left the box for Finish Dictation.
        .onChange(of: coordinator.state) { _, state in
            if state == .finalizingAudio { isBoxFocused = true }
        }
        .onChange(of: coordinator.lastOutcome) { _, outcome in
            guard let outcome else { return }
            flow.practiceOutcome = outcome
            // The recording island speaks every other ending; a clean paste it leaves to the
            // words themselves, which land here in a box VoiceOver may not be on.
            if outcome == .pasteAttempted {
                Kit.announce(outcome.summary(in: coordinator.lastDeliveredApp).detail)
            }
        }
        .onChange(of: coordinator.lastTakeWasEmpty) { _, isEmpty in
            if isEmpty { Kit.announce(Self.emptyTake) }
        }
    }

    private static let emptyTake =
        "Voiceour heard no words that time. Try again a little closer to the microphone."

    /// The menu's Start Dictation, for a reader whose keyboard keeps Fn to itself.
    private var startButton: some View {
        Kit.Button(coordinator.state == .recording ? "Finish Dictation" : "Start Dictation", prominence: .primary) {
            coordinator.toggle()
        }
        .disabled(isWaitingForModel || (coordinator.state.isActive && coordinator.state != .recording))
        .accessibilityIdentifier("setup.practice.start")
    }

    private var box: some View {
        let shape = RoundedRectangle(cornerRadius: Kit.Metrics.controlRadius, style: .continuous)
        return TextField(
            "Practice text",
            text: $flow.practiceText,
            prompt: Text(usesKey ? "Tap Fn and speak" : "Start a dictation and speak").foregroundStyle(theme.text3),
            axis: .vertical
        )
        .textFieldStyle(.plain)
        .font(TextRole.reading.font)
        .foregroundStyle(theme.text1)
        .lineLimit(4...8)
        .focused($isBoxFocused)
        .padding(VoiceourMetrics.Space.md)
        .background { shape.fill(theme.sunken) }
        .overlay {
            shape.strokeBorder(isBoxFocused ? theme.focusRing : theme.border, lineWidth: isBoxFocused ? 2 : 1)
        }
        .environment(\.surfaceGround, SurfaceGround(theme.sunken))
        .accessibilityIdentifier("setup.practice.box")
    }

    @ViewBuilder
    private var progressPill: some View {
        if coordinator.state == .recording {
            Kit.Pill("Listening", tone: .info, size: .regular)
                .accessibilityIdentifier("setup.practice.progress")
        } else if coordinator.state.isActive {
            Kit.Pill("Working", tone: .info, size: .regular)
                .accessibilityIdentifier("setup.practice.progress")
        }
    }

    /// The delivery in the menu's own words, or what stopped it; nil while there is nothing to
    /// report, which a take given up with Escape leaves on purpose.
    private var report: (text: String, color: Color)? {
        if coordinator.state.isActive { return nil }
        if let failure = coordinator.lastFailure { return (failure.cause, theme.critical.text) }
        if coordinator.lastTakeWasEmpty { return (Self.emptyTake, theme.caution.text) }
        // The last take's own outcome, not the first one's that let the reader go on.
        guard flow.practiceOutcome != nil, let outcome = coordinator.lastOutcome else { return nil }
        let summary = outcome.summary(in: coordinator.lastDeliveredApp)
        return (summary.detail, summary.severity == .ok ? theme.success.text : theme.caution.text)
    }

    @ViewBuilder
    private var result: some View {
        if let report {
            Text(report.text)
                .roleStyle(.body)
                .foregroundStyle(report.color)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityIdentifier("setup.practice.result")
        }
    }
}

// MARK: Ready

/// The last step: the gesture, the way out of a dictation, and the one behaviour that
/// surprises, before the console opens.
struct SetupReadyStep: View {
    let title: String
    /// The reader went on before the speech model arrived, so a dictation is still refused.
    let isWaitingForModel: Bool
    let reach: PasteReach
    /// False for a reader who went on without a key Voiceour could hear.
    let usesKey: Bool
    let finish: () -> Void

    private var landing: String {
        switch reach {
        case .everyApp:
            "Your words are pasted where your cursor is."
        case .chosenApps:
            "Your words are pasted into the apps you chose and copied in all others. To add one later, dictate into "
                + "it, then click the menu bar icon."
        case .none:
            "Your words go to the clipboard. Press \u{2318}V to paste them."
        }
    }

    var body: some View {
        SetupPage(
            title: title,
            sentence: isWaitingForModel
                ? "You can dictate in any app once the speech model is here. Voiceour stays in the menu bar meanwhile."
                : "Voiceour stays in the menu bar. Close this window and dictate in any app.",
            goBack: nil
        ) {
            Kit.Card(padding: 0) {
                LoginItemRow(
                    identifier: "setup.login-item",
                    purpose: usesKey ? LoginItemRow.keyPurpose : "Starts Voiceour with the Mac."
                )
            }
        } actions: {
            Kit.Button("Open Voiceour", prominence: .primary, action: finish)
                .accessibilityIdentifier("setup.finish")
        } panel: {
            Kit.Card {
                VStack(alignment: .leading, spacing: VoiceourMetrics.Space.lg) {
                    SetupFact(
                        systemImage: usesKey ? "globe" : "mic",
                        title: usesKey
                            ? "Tap Fn, speak, tap Fn again" : "Start and finish a dictation from the menu bar",
                        text: landing
                    )
                    // Only with the access to every app does macOS hand Voiceour an Escape
                    // pressed in another one.
                    if reach == .everyApp {
                        SetupFact(
                            systemImage: "escape",
                            title: "Press Escape to discard",
                            text: "A dictation in progress is thrown away, its recording included."
                        )
                    }
                    if reach != .none {
                        SetupFact(
                            systemImage: "terminal",
                            title: "Terminals and code editors get a copy",
                            text: "In Terminal, Xcode, VS Code and most apps like them, press \u{2318}V yourself. "
                                + "The same goes for password fields."
                        )
                    }
                    SetupFact(
                        title: "Look for this in the menu bar",
                        text: "Click it to start a dictation\(usesKey ? " without the key" : ""), take a note, or open "
                            + "this window again. "
                            + "A crowded menu bar can hide it, and System Settings \u{203A} Menu Bar can too."
                    ) {
                        Text(verbatim: MenuBarLabel.glyph)
                            .font(.system(size: 18))
                            .frame(width: Kit.Metrics.iconTileRegular, height: Kit.Metrics.iconTileRegular)
                            .accessibilityLabel("The Voiceour icon, an alien face")
                    }
                }
            }
        }
    }
}
