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
    let allowPasting: () -> Void
    let allowMicrophone: () -> Void

    private enum Pasting {
        case granted
        /// macOS 27.3 and later: allowed for chosen apps only, which cannot paste.
        case limited
        case declined
        case waiting
        case unasked
    }

    private var pasting: Pasting {
        if grants.canPaste { return .granted }
        if flow.declinedPasting { return .declined }
        if grants.route == .protectionOverride(chosenAppsOnly: true) { return .limited }
        return flow.askedForPasting ? .waiting : .unasked
    }

    private var pastingIsSettled: Bool { pasting == .granted || pasting == .declined }
    private var microphoneIsSettled: Bool { !needsMicrophone || grants.microphone == .granted }

    var body: some View {
        SetupPage(
            title: "Set up Voiceour on this Mac",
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
                SetupPastingGuide(route: grants.route)
            } else if !microphoneIsSettled {
                SetupGuide(
                    title: grants.microphone == .denied ? "Turn the microphone on" : "What macOS asks",
                    steps: grants.microphone == .denied
                        ? [
                            "Click Open System Settings.",
                            "Turn on Voiceour in the Microphone list, then come back here.",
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
            isDone: pasting == .granted,
            identifier: "setup.paste"
        ) {
            switch pasting {
            case .granted:
                EmptyView()
            case .declined:
                Kit.Button("Allow Pasting", action: allowPasting)
                    .accessibilityIdentifier("setup.paste.allow")
            case .unasked:
                Kit.Button("Allow", prominence: .primary, action: allowPasting)
                    .accessibilityLabel("Allow pasting")
                    .accessibilityIdentifier("setup.paste.allow")
                notNow
            case .waiting, .limited:
                Kit.Button("Open System Settings\u{2026}", prominence: .primary) {
                    PrivacySettings.accessibility.open()
                }
                .accessibilityLabel("Open System Settings for pasting")
                .accessibilityIdentifier("setup.paste.settings")
                notNow
            }
        }
    }

    private var notNow: some View {
        Kit.Button("Not Now", prominence: .plain) {
            flow.declinedPasting = true
        }
        .accessibilityLabel("Continue without pasting")
        .accessibilityIdentifier("setup.paste.decline")
    }

    private var pastingCaption: String? {
        switch pasting {
        case .granted:
            nil
        case .limited:
            "Voiceour was added with Choose Apps. macOS then drops the paste in every app, the chosen ones "
                + "included, so it has to be added again."
        case .declined:
            "Your words go to the clipboard and you press \u{2318}V."
        case .waiting, .unasked:
            "Your words land where your cursor is. Without this they go to the clipboard and you press \u{2318}V."
        }
    }

    private var pastingPill: (word: String, tone: Kit.Pill.Tone)? {
        switch pasting {
        case .granted: ("Allowed", .success)
        case .limited: ("Limited", .caution)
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
                    Kit.Button("Open System Settings\u{2026}", prominence: .primary) {
                        PrivacySettings.microphone.open()
                    }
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
/// From macOS 27.3 the app has to be added by hand, and the sheet that follows highlights the
/// one choice that cannot work, so the steps name the right button and picture it.
private struct SetupPastingGuide: View {
    let route: PasteGrantRoute

    var body: some View {
        switch route {
        case .appSwitch:
            SetupGuide(
                title: "In System Settings",
                steps: [
                    "Click Allow here, then Open System Settings in the macOS alert.",
                    "Turn on Voiceour under Device Control and Data Access.",
                    "Confirm with Touch ID or your password if macOS asks.",
                ],
                note: Self.purpose
            )
        case .protectionOverride(chosenAppsOnly: false):
            SetupGuide(
                title: "In System Settings",
                steps: [
                    "Click Allow here. System & App Protection Override opens.",
                    "Click + under the list and choose Voiceour, under Recently Requested.",
                    Self.overrideStep,
                    Self.confirmStep,
                ],
                note: Self.purpose
            ) {
                SetupOverrideSheet()
            }
        case .protectionOverride(chosenAppsOnly: true):
            SetupGuide(
                title: "Add Voiceour again",
                steps: [
                    "Click Open System Settings, select Voiceour in the list and click \u{2212}.",
                    "Click + and choose Voiceour once more.",
                    Self.overrideStep,
                    Self.confirmStep,
                ],
                note: Self.purpose
            ) {
                SetupOverrideSheet()
            }
        }
    }

    private static let overrideStep =
        "Click Override System Protections. Not Choose Apps, although macOS highlights it."
    private static let confirmStep =
        "Click OK beside each warning, then Allow System & App Protection Override, and enter your password."
    /// The warnings describe everything the access allows, so the guide says what it is for.
    private static let purpose =
        "macOS warns about everything this access could do. Voiceour uses it to press \u{2318}V for you, to notice "
        + "Fn and Escape, and to check that the field in focus is not a password."
}

/// The sheet macOS 27.3 shows for a new app, with the button to press ringed. A picture of
/// something else's window, so it is silent to VoiceOver: the steps name both buttons.
private struct SetupOverrideSheet: View {
    @Environment(\.theme) private var theme

    var body: some View {
        VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
            Text("Choose Apps for \u{201C}Voiceour\u{201D} to Control")
                .roleStyle(.label)
                .foregroundStyle(theme.text1)
            ViewThatFits(in: .horizontal) {
                HStack(spacing: VoiceourMetrics.Space.sm) {
                    override
                    Spacer(minLength: VoiceourMetrics.Space.sm)
                    chooseApps
                }
                VStack(alignment: .leading, spacing: VoiceourMetrics.Space.sm) {
                    override
                    chooseApps
                }
            }
        }
        .padding(VoiceourMetrics.Space.md)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(theme.sunken, in: RoundedRectangle(cornerRadius: Self.radius, style: .continuous))
        .environment(\.surfaceGround, SurfaceGround(theme.sunken))
        .accessibilityHidden(true)
    }

    private var override: some View {
        button("Override System Protections")
            .overlay {
                RoundedRectangle(cornerRadius: Kit.Metrics.controlRadius + 3, style: .continuous)
                    .strokeBorder(theme.focusRing, lineWidth: 2)
                    .padding(-3)
            }
            .padding(3)
    }

    private var chooseApps: some View {
        button("Choose Apps")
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

private struct SetupNumberedStep: View {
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
private struct SetupFact: View {
    let systemImage: String
    let title: String
    let text: String

    var body: some View {
        HStack(alignment: .top, spacing: VoiceourMetrics.Space.md) {
            Kit.IconTile(systemImage: systemImage)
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
                    text: "Transcripts stay in Voiceour\u{2019}s folder. Text leaves this Mac only if you turn on "
                        + "sorting in Settings \u{25B8} Memory."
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
            title: "Say something",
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
        .onAppear(perform: refreshMicrophones)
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
            refreshMicrophones()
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
        availableMicrophones = RenderOverrides.availableMicrophones ?? CoreAudioInputDevice.availableMicrophones()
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
    let canPaste: Bool
    @Environment(\.theme) private var theme
    @State private var showsHelp = false

    var body: some View {
        SetupPage(
            title: "Tap Fn",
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

                Kit.Disclosure("Nothing happens?", isExpanded: $showsHelp, identifier: "setup.key.help") {
                    VStack(alignment: .leading, spacing: VoiceourMetrics.Space.sm) {
                        help(
                            "Many external keyboards keep Fn to themselves. Use the Mac\u{2019}s own keyboard, or a "
                                + "keyboard with a Globe key.")
                        help("Tap the key alone. Fn together with another key is not a dictation.")
                        help("Start Dictation in the menu bar does the same as the key.")
                        if !canPaste {
                            help(
                                "macOS may act on the key as well, because pasting is not allowed. In System Settings "
                                    + "\u{203A} Keyboard, set what the \u{1F310} key does to Do Nothing.")
                        }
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
        // In another app the tap is a dictation, as it always is.
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didResignActiveNotification)) { _ in
            flow.isKeyStepInFront = false
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            flow.isKeyStepInFront = true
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
    @Environment(\.theme) private var theme
    @FocusState private var isBoxFocused: Bool

    /// Said with the slips cleanup removes, so the reader sees them go.
    static let sentence = "Um, let\u{2019}s move the the meeting to half past nine tomorrow."

    /// Why a tap would be refused right now: the model is not on disk yet.
    private var isWaitingForModel: Bool { coordinator.modelReadinessRefusal != nil }
    private var isDone: Bool { flow.practiceOutcome != nil || !flow.practiceText.isEmpty }

    var body: some View {
        SetupPage(
            title: "Dictate your first sentence",
            sentence: "This is an ordinary dictation: it is kept in your History like any other.",
            goBack: flow.goBack
        ) {
            VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
                if isWaitingForModel {
                    Text(
                        "The speech model is not ready yet, so a tap is refused. The line below shows where it stands."
                    )
                    .roleStyle(.body)
                    .foregroundStyle(theme.caution.text)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("setup.practice.waiting")
                }
                SetupNumberedStep(number: 1, text: "Tap Fn.")
                SetupNumberedStep(number: 2, text: "Read this aloud, slips included:")
                Kit.Card {
                    Text(Self.sentence)
                        .roleStyle(.reading)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityIdentifier("setup.practice.sentence")
                }
                SetupNumberedStep(number: 3, text: "Tap Fn again.")
                Text("Voiceour leaves out the \u{201C}um\u{201D} and the repeated word.")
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
                }
            }
        }
        .onAppear { isBoxFocused = true }
        .onChange(of: coordinator.state) { _, state in
            // The paste goes to whatever has focus when the words are ready.
            if state == .recording { isBoxFocused = true }
        }
        .onChange(of: coordinator.lastOutcome) { _, outcome in
            if let outcome { flow.practiceOutcome = outcome }
        }
    }

    private var box: some View {
        let shape = RoundedRectangle(cornerRadius: Kit.Metrics.controlRadius, style: .continuous)
        return TextField(
            "Practice text",
            text: $flow.practiceText,
            prompt: Text("Tap Fn and speak").foregroundStyle(theme.text3),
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

    /// The delivery in the menu's own words, or what stopped it.
    @ViewBuilder
    private var result: some View {
        if !coordinator.state.isActive {
            if let failure = coordinator.lastFailure {
                line(failure.cause, color: theme.critical.text)
            } else if let summary = flow.practiceOutcome?.summary(in: coordinator.lastDeliveredApp) {
                line(summary.detail, color: summary.severity == .ok ? theme.success.text : theme.caution.text)
            }
        }
    }

    private func line(_ text: String, color: Color) -> some View {
        Text(text)
            .roleStyle(.body)
            .foregroundStyle(color)
            .fixedSize(horizontal: false, vertical: true)
            .accessibilityIdentifier("setup.practice.result")
    }
}

// MARK: Ready

/// The last step: the gesture, the way out of a dictation, and the one behaviour that
/// surprises, before the console opens.
struct SetupReadyStep: View {
    let canPaste: Bool
    let finish: () -> Void

    var body: some View {
        SetupPage(
            title: "You\u{2019}re ready",
            sentence: "Voiceour stays in the menu bar. Close this window and dictate in any app.",
            goBack: nil
        ) {
            EmptyView()
        } actions: {
            Kit.Button("Open Voiceour", prominence: .primary, action: finish)
                .accessibilityIdentifier("setup.finish")
        } panel: {
            Kit.Card {
                VStack(alignment: .leading, spacing: VoiceourMetrics.Space.lg) {
                    SetupFact(
                        systemImage: "globe",
                        title: "Tap Fn, speak, tap Fn again",
                        text: canPaste
                            ? "Your words are pasted where your cursor is."
                            : "Your words go to the clipboard. Press \u{2318}V to paste them."
                    )
                    SetupFact(
                        systemImage: "escape",
                        title: "Press Escape to discard",
                        text: "A dictation in progress is thrown away, its recording included."
                    )
                    if canPaste {
                        SetupFact(
                            systemImage: "terminal",
                            title: "Terminals and code editors get a copy",
                            text: "In Terminal, Xcode, VS Code and others like them, press \u{2318}V yourself. "
                                + "The same goes for password fields."
                        )
                    }
                    SetupFact(
                        systemImage: "menubar.rectangle",
                        title: "Find it in the menu bar",
                        text: "Start a dictation without the key, take a note, or open this window again."
                    )
                }
            }
        }
    }
}
