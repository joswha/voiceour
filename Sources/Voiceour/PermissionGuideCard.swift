import SwiftUI
import VoiceCore
import VoiceMac

extension SystemSettingsLabels {
    /// What this Mac's System Settings shows, or what the harness pinned.
    @MainActor static var shown: SystemSettingsLabels { RenderOverrides.systemSettingsLabels ?? .current }
}

/// What the guide's card says at one stage.
///
/// The card explains; it does not sell. Each warning macOS shows gets what Voiceour's code does
/// with it, “not used” included, both reaches macOS offers get what the reader has with them, and
/// while pasting is asked for every card says how to decline and what is left. A change to what
/// the code reads or posts under this access changes these sentences with it (docs/runtime.md ›
/// macOS permissions and signing).
struct PermissionGuideContent: Hashable {
    /// One of the two reaches macOS offers, by the name of its button.
    struct Choice: Hashable {
        var title: String
        var detail: String
    }

    struct Warning: Hashable {
        /// As macOS words it, so the reader can match the two lists line by line.
        var title: String
        var isUsed: Bool
        var detail: String?

        /// The row as VoiceOver hears it.
        var spoken: String {
            [title, isUsed ? "Used" : "Not used", detail].compactMap { $0 }.joined(separator: ". ")
        }
    }

    /// Its number among the steps of a first grant.
    var step: Int?
    var title: String
    var text: String?
    var choices: [Choice] = []
    var route: [String] = []
    var warnings: [Warning] = []
    /// What to do about the warnings once they are read.
    var decision: String?
    var reason: String?
    var wayOut: String?

    /// `mayDecline` while there is a permission to say no to, and Not Now on the card to say it.
    init(stage: PermissionGuideStage, errand: PermissionErrand, labels: SystemSettingsLabels, mayDecline: Bool) {
        step = errand == .pasting ? stage.step : nil
        func decline(_ how: String) -> String? {
            mayDecline ? "Rather not? \(how) Voiceour then copies and you press \u{2318}V." : nil
        }
        let leaving = decline("Click Not Now.")
        let cancelling = decline("Click \u{201C}\(labels.cancel)\u{201D}, then Not Now here.")
        switch stage {
        case .add:
            title = "Add Voiceour to this list"
            text =
                "Click + under the list and choose Voiceour under \u{201C}\(labels.recentlyRequested)\u{201D}. If it "
                + "is not there, use \u{201C}\(labels.chooseApp)\u{201D}."
            reason =
                "macOS lets Voiceour press keys for you only from this list. It presses \u{2318}V, so your words "
                + "land where your cursor is."
            wayOut = leaving
        case .choice:
            title = "Choose where Voiceour may paste"
            choices = Self.choices(labels)
            reason = Self.copiesEitherWay
            wayOut = cancelling
        case .apps:
            if let app = errand.appName {
                title = "Set \(app) to \u{201C}\(labels.atAnyTime)\u{201D}"
                text =
                    "If \(app) is not in this list, click + and choose it. When it says "
                    + "\u{201C}\(labels.atAnyTime)\u{201D}, click \u{201C}\(labels.done)\u{201D}."
            } else {
                title = "Add the apps you dictate into"
                text =
                    "Click + and choose an app, such as Notes, Mail or your browser. Set each one to "
                    + "\u{201C}\(labels.atAnyTime)\u{201D}: with \u{201C}\(labels.askFirst)\u{201D}, macOS asks again "
                    + "every day. When you have them all, click \u{201C}\(labels.done)\u{201D}."
                reason =
                    "Voiceour presses \u{2318}V in these apps and checks what kind of field you are in. Terminals and "
                    + "code editors can stay out: it only copies there."
                wayOut = decline("Click \u{201C}\(labels.done)\u{201D} without adding an app, then Not Now here.")
            }
        case .warnings:
            title = "What Voiceour does with this"
            text = "The same five appear for every app that asks for this. They say what the access allows."
            warnings = Self.warnings(labels)
            decision =
                "If you agree, click \u{201C}\(labels.ok)\u{201D} on all five, then "
                + "\u{201C}\(labels.allowOverride)\u{201D}."
            wayOut = cancelling
        case .confirm:
            title = "macOS checks that it is you"
            text = "Use Touch ID or your password. It goes to macOS; Voiceour does not see it."
            wayOut = cancelling
        case .outline:
            title = "The way to allow pasting"
            route = [
                "Click + under the list and choose Voiceour.",
                "Click \u{201C}\(labels.chooseApps)\u{201D} or \u{201C}\(labels.overrideProtections)\u{201D}.",
                "Add your apps, or read the five warnings and answer them.",
                "Use Touch ID or your password when macOS asks.",
            ]
            wayOut = cancelling
        case .chosen:
            title = "Voiceour pastes into the apps you chose"
            text = "To add or remove apps, click \u{24D8} next to Voiceour in this list."
            reason =
                "To let it paste in every app instead, select Voiceour, click \u{2212} and confirm. Then add it again "
                + "with + and click \u{201C}\(labels.overrideProtections)\u{201D}."
        case .addApp:
            let app = errand.appName ?? "one more app"
            title = "Let Voiceour paste into \(app)"
            text =
                "Click \u{24D8} next to Voiceour in this list. If \(app) is not among its apps, add it with +. Then "
                + "set it to \u{201C}\(labels.atAnyTime)\u{201D} and click \u{201C}\(labels.done)\u{201D}."
            wayOut = "Rather not? Close System Settings. Voiceour keeps copying there, and you press \u{2318}V."
        case .turnOn:
            title = "Turn on Voiceour in this list"
            text =
                "The list is \u{201C}\(labels.list)\u{201D}. If Voiceour is missing, add it with +. macOS may ask for "
                + "Touch ID or your password."
            reason = "macOS describes everything this access allows. \(Self.purpose)"
            wayOut = leaving
        case .microphone:
            title = "Turn on Voiceour in this list"
            text =
                "The list is \u{201C}\(labels.microphone)\u{201D}, under Privacy & Security. macOS then offers "
                + "\u{201C}\(labels.quitAndReopen)\u{201D}: take it, because Voiceour gets the microphone only after a "
                + "restart. If the switch is on already, quit Voiceour and open it again."
            reason =
                "Voiceour opens the microphone only while you dictate, take a note or test it in the setup, and "
                + "deletes each recording once it is transcribed."
        case .reopen:
            title = "Click \u{201C}\(labels.quitAndReopen)\u{201D}"
            text =
                "macOS gives Voiceour the microphone only after a restart. If Voiceour does not come back by "
                + "itself, open it again."
        case .done(let reach):
            switch errand {
            case .pasting, .changingApps:
                title = Self.news(of: reach) ?? "Voiceour can paste now"
                text = "Taking you back to Voiceour."
            case .addingApp(let app, _):
                title = "Voiceour can now paste into \(app)"
                text = "Taking you back to \(app)."
            case .microphone:
                title = "Voiceour may use the microphone now"
                text = "Taking you back. If Voiceour hears nothing, quit it and open it again."
            }
        }
    }

    /// What macOS has just allowed; nil for nothing.
    static func news(of reach: PasteReach) -> String? {
        switch reach {
        case .none: nil
        case .chosenApps: "Voiceour can now paste into the apps you chose"
        case .everyApp: "Voiceour can paste now"
        }
    }

    /// The two reaches, in the order Apple recommends them.
    static func choices(_ labels: SystemSettingsLabels) -> [Choice] {
        [
            Choice(
                title: labels.chooseApps,
                detail: "Voiceour pastes into the apps you add and copies in all others. macOS keeps protecting the "
                    + "rest."
            ),
            Choice(
                title: labels.overrideProtections,
                detail: "Voiceour pastes in every app, and Escape discards a dictation from any of them. macOS shows "
                    + "five warnings first, because this allows far more."
            ),
        ]
    }

    /// What neither choice changes, said beside them so that nobody picks the larger one for it.
    static let copiesEitherWay = "Terminals, code editors and password fields only get a copy, whichever you choose."

    /// What Voiceour uses the access for, wherever macOS describes all of it at once.
    static let purpose =
        "Voiceour uses it to press \u{2318}V for you, to notice Fn and Escape among the keys you press, and to check "
        + "what kind of field you are in. It neither keeps nor sends the other keys."

    static func warnings(_ labels: SystemSettingsLabels) -> [Warning] {
        [
            Warning(
                title: labels.allData, isUsed: false,
                detail: "Voiceour opens none of your files, mail, messages or photos with this."
            ),
            Warning(title: labels.hiddenPhotos, isUsed: false),
            Warning(title: labels.websites, isUsed: false),
            Warning(
                title: labels.controlMac, isUsed: true,
                detail: "To press \u{2318}V for you, and to keep your Fn tap, and Escape while you dictate, from "
                    + "other apps."
            ),
            Warning(
                title: labels.monitorEverything, isUsed: true,
                detail: "To notice Fn and Escape. macOS hands it every key you press; it neither keeps nor sends the "
                    + "others. Also to recognize password fields."
            ),
        ]
    }

    /// Everything the card says, as VoiceOver hears it when the stage changes. All of it,
    /// because the card never takes focus and its reader cannot go to it.
    var announcement: String {
        ([title, text].compactMap { $0 } + choices.flatMap { [$0.title, $0.detail] } + route
            + warnings.map(\.spoken) + [decision, reason, wayOut].compactMap { $0 })
            .map { $0.hasSuffix(".") ? $0 : $0 + "." }
            .joined(separator: " ")
    }
}

/// The card beside System Settings: where the reader is, what to do there and why Voiceour asks.
struct PermissionGuideCard: View {
    private let stage: PermissionGuideStage
    private let content: PermissionGuideContent
    private let decline: (() -> Void)?
    private let hide: () -> Void
    private var fillsPanel = false
    @Environment(\.theme) private var theme

    /// `decline` nil leaves Not Now out.
    init(
        stage: PermissionGuideStage,
        errand: PermissionErrand,
        labels: SystemSettingsLabels,
        decline: (() -> Void)?,
        hide: @escaping () -> Void
    ) {
        self.stage = stage
        content = PermissionGuideContent(stage: stage, errand: errand, labels: labels, mayDecline: decline != nil)
        self.decline = decline
        self.hide = hide
    }

    /// The card as tall as the panel around it, which is on its way from one height to another
    /// while the words change: they keep their place at the top and the lower edge moves.
    func fillingPanel() -> some View {
        var card = self
        card.fillsPanel = true
        return card.clipShape(Self.shape)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
            header
            // One over the other, so the words that leave and the ones that come share a place.
            ZStack(alignment: .topLeading) {
                words
                    .id(content)
                    .transition(.opacity)
            }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(VoiceourMetrics.Space.lg)
        .frame(width: Self.width, alignment: .leading)
        .frame(maxHeight: fillsPanel ? .infinity : nil, alignment: .top)
        .background(theme.raised, in: Self.shape)
        .overlay { Self.shape.strokeBorder(theme.borderStrong, lineWidth: 1) }
        .environment(\.surfaceGround, SurfaceGround(theme.raised))
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Voiceour guide")
        .accessibilityIdentifier("guide.card")
    }

    private var words: some View {
        VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
            Text(content.title)
                .roleStyle(.heading)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("guide.title")
            if let text = content.text {
                line(text, .body)
                    .accessibilityIdentifier("guide.text")
            }
            if !content.choices.isEmpty {
                PermissionGuideChoices(choices: content.choices)
            }
            ForEach(Array(content.route.enumerated()), id: \.offset) { index, step in
                SetupNumberedStep(number: index + 1, text: step)
            }
            if !content.warnings.isEmpty {
                PermissionGuideWarnings(warnings: content.warnings)
            }
            if let decision = content.decision {
                line(decision, .body)
                    .accessibilityIdentifier("guide.decision")
            }
            if let reason = content.reason {
                line(reason, .meta)
                    .accessibilityIdentifier("guide.reason")
            }
            if !stage.isDone {
                footer
            }
        }
    }

    private var header: some View {
        HStack(spacing: VoiceourMetrics.Space.sm) {
            Text("Voiceour guide")
                .roleStyle(.label)
            Spacer(minLength: 0)
            if let step = content.step {
                Text("Step \(step) of \(PermissionGuideStage.stepCount)")
                    .roleStyle(.label)
                    .monospacedDigit()
                    .contentTransition(.opacity)
                    .accessibilityIdentifier("guide.step")
            }
            if !stage.isDone {
                Kit.IconButton(systemImage: "xmark", label: "Hide guide", action: hide)
                    .accessibilityIdentifier("guide.hide")
            }
        }
        .frame(height: Kit.Metrics.controlHeight)
    }

    @ViewBuilder
    private var footer: some View {
        if content.wayOut != nil || decline != nil {
            Kit.Rule()
            if let wayOut = content.wayOut {
                line(wayOut, .meta)
                    .accessibilityIdentifier("guide.way-out")
            }
            if let decline {
                Kit.Button("Not Now", action: decline)
                    .accessibilityLabel("Not Now, continue without pasting")
                    .accessibilityIdentifier("guide.decline")
            }
        }
    }

    private func line(_ text: String, _ role: TextRole) -> some View {
        Text(text)
            .roleStyle(role)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// With the placement's gap and margin this fits beside a centred System Settings window on
    /// a 1440 pt display.
    static let width: CGFloat = 320
    private static let shape = RoundedRectangle(cornerRadius: Kit.Metrics.cardRadius, style: .continuous)
}

/// The two reaches macOS offers and what the reader has with each. On the card beside the sheet
/// that asks, and in the setup before it.
struct PermissionGuideChoices: View {
    let choices: [PermissionGuideContent.Choice]

    var body: some View {
        VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
            ForEach(choices, id: \.title) { choice in
                VStack(alignment: .leading, spacing: VoiceourMetrics.Space.xs) {
                    Text(choice.title)
                        .roleStyle(.rowTitle)
                        .fixedSize(horizontal: false, vertical: true)
                    Text(choice.detail)
                        .roleStyle(.meta)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .accessibilityElement(children: .combine)
            }
        }
    }
}

/// macOS's five warnings in its own words, whether Voiceour uses each, and for what. On the card
/// beside them, and in the setup for a reader who wants to know first or whose display has no
/// room for the card.
struct PermissionGuideWarnings: View {
    let warnings: [PermissionGuideContent.Warning]

    var body: some View {
        VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
            ForEach(warnings, id: \.title, content: row)
        }
    }

    private func row(_ warning: PermissionGuideContent.Warning) -> some View {
        VStack(alignment: .leading, spacing: VoiceourMetrics.Space.xs) {
            HStack(alignment: .firstTextBaseline, spacing: VoiceourMetrics.Space.sm) {
                Text(warning.title)
                    .roleStyle(.rowTitle)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Kit.Pill(warning.isUsed ? "Used" : "Not used", tone: warning.isUsed ? .info : .neutral)
            }
            if let detail = warning.detail {
                Text(detail)
                    .roleStyle(.meta)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .accessibilityElement(children: .combine)
    }
}
