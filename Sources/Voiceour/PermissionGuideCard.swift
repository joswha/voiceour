import SwiftUI
import VoiceMac

extension SystemSettingsLabels {
    /// What this Mac's System Settings shows, or what the harness pinned.
    @MainActor static var shown: SystemSettingsLabels { RenderOverrides.systemSettingsLabels ?? .current }
}

/// What the guide's card says at one stage.
///
/// The card explains; it does not sell. Each warning macOS shows gets what Voiceour's code does
/// with it, “not used” included, and while pasting is asked for every card says how to decline
/// and what the reader keeps. What only the smaller permission's reader loses is Voiceour's
/// limit, and is said as one. A change to what the code reads or posts under this access changes
/// these sentences with it (docs/runtime.md › macOS permissions and signing).
struct PermissionGuideContent: Equatable {
    struct Warning: Equatable {
        /// As macOS words it, so the reader can match the two lists line by line.
        var title: String
        var isUsed: Bool
        var detail: String?

        /// The row as VoiceOver hears it.
        var spoken: String {
            [title, isUsed ? "Used" : "Not used", detail].compactMap { $0 }.joined(separator: ". ")
        }
    }

    var title: String
    var text: String?
    var route: [String] = []
    var warnings: [Warning] = []
    /// What to do about the warnings once they are read.
    var decision: String?
    var reason: String?
    var wayOut: String?

    init(stage: PermissionGuideStage, errand: PermissionErrand, labels: SystemSettingsLabels) {
        switch stage {
        case .add:
            title = "Add Voiceour to this list"
            text =
                "Click + under the list and choose Voiceour under \u{201C}\(labels.recentlyRequested)\u{201D}. If it "
                + "is not there, use \u{201C}\(labels.chooseApp)\u{201D}."
            reason =
                "macOS lets Voiceour press keys for you only from this list. It presses \u{2318}V, so your words "
                + "land where your cursor is."
            wayOut = Self.leaving
        case .choice:
            title = "To paste, Voiceour needs \u{201C}\(labels.overrideProtections)\u{201D}"
            text =
                "It is the larger permission of the two. With \u{201C}\(labels.chooseApps)\u{201D}, which macOS "
                + "highlights, Voiceour only copies and you press \u{2318}V."
            reason =
                "The next screen lists everything it allows, and this card says what Voiceour does with each part."
            wayOut = Self.cancelling(labels)
        case .warnings:
            title = "What Voiceour does with this"
            text = "The same five appear for every app that asks for this. They say what the access allows."
            warnings = Self.warnings(labels)
            decision =
                "If you agree, click \u{201C}\(labels.ok)\u{201D} on all five, then "
                + "\u{201C}\(labels.allowOverride)\u{201D}."
            wayOut = Self.cancelling(labels)
        case .confirm:
            title = "Touch ID or your password turns it on"
            text =
                "This is the last step before Voiceour has the access you read about. Your password goes to macOS; "
                + "Voiceour does not see it."
            wayOut = Self.cancelling(labels)
        case .outline:
            title = "The way to allow pasting"
            route = [
                "Click + under the list and choose Voiceour.",
                "Click \u{201C}\(labels.overrideProtections)\u{201D}.",
                "Read the five warnings and answer them.",
                "Confirm with Touch ID or your password.",
            ]
            wayOut = Self.cancelling(labels)
        case .limited:
            title = "\u{201C}\(labels.chooseApps)\u{201D} is not enough for Voiceour"
            text =
                "Voiceour is on the list for chosen apps only, and then it can only copy. To let it paste, select "
                + "Voiceour, click \u{2212} and confirm. Then add it again with + and click "
                + "\u{201C}\(labels.overrideProtections)\u{201D}."
            wayOut = Self.leaving
        case .turnOn:
            title = "Turn on Voiceour in this list"
            text =
                "The list is \u{201C}\(labels.list)\u{201D}. If Voiceour is missing, add it with +. macOS may ask for "
                + "Touch ID or your password."
            reason = "macOS describes everything this access allows. \(Self.purpose)"
            wayOut = Self.leaving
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
        case .done:
            title = errand == .pasting ? "Voiceour can paste now" : "Voiceour may use the microphone now"
            text =
                errand == .pasting
                ? "Taking you back to Voiceour."
                : "Taking you back. If Voiceour hears nothing, quit it and open it again."
        }
    }

    /// What Voiceour uses the access for, wherever macOS describes all of it at once.
    static let purpose =
        "Voiceour uses it to press \u{2318}V for you, to notice Fn and Escape among the keys you press, and to check "
        + "what kind of field you are in. It neither keeps nor sends the other keys."

    private static func cancelling(_ labels: SystemSettingsLabels) -> String {
        "Rather not? Click \u{201C}\(labels.cancel)\u{201D}, then Not Now here. Voiceour then copies and you press "
            + "\u{2318}V."
    }

    private static let leaving = "Rather not? Click Not Now. Voiceour then copies and you press \u{2318}V."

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
        ([title, text].compactMap { $0 } + route + warnings.map(\.spoken)
            + [decision, reason, wayOut].compactMap { $0 })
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
    @Environment(\.theme) private var theme

    /// `decline` nil leaves Not Now out, for an errand that cannot be done without.
    init(
        stage: PermissionGuideStage,
        errand: PermissionErrand,
        labels: SystemSettingsLabels,
        decline: (() -> Void)?,
        hide: @escaping () -> Void
    ) {
        self.stage = stage
        content = PermissionGuideContent(stage: stage, errand: errand, labels: labels)
        self.decline = decline
        self.hide = hide
    }

    var body: some View {
        VStack(alignment: .leading, spacing: VoiceourMetrics.Space.md) {
            header
            Text(content.title)
                .roleStyle(.heading)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
                .accessibilityIdentifier("guide.title")
            if let text = content.text {
                line(text, .body)
                    .accessibilityIdentifier("guide.text")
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
            if stage != .done {
                footer
            }
        }
        .padding(VoiceourMetrics.Space.lg)
        .frame(width: Self.width, alignment: .leading)
        .background(theme.raised, in: Self.shape)
        .overlay { Self.shape.strokeBorder(theme.borderStrong, lineWidth: 1) }
        .environment(\.surfaceGround, SurfaceGround(theme.raised))
        .accessibilityElement(children: .contain)
        .accessibilityLabel("Voiceour guide")
        .accessibilityIdentifier("guide.card")
    }

    private var header: some View {
        HStack(spacing: VoiceourMetrics.Space.sm) {
            Text("Voiceour guide")
                .roleStyle(.label)
            Spacer(minLength: 0)
            if let step = stage.step {
                Text("Step \(step) of \(PermissionGuideStage.stepCount)")
                    .roleStyle(.label)
                    .monospacedDigit()
                    .accessibilityIdentifier("guide.step")
            }
            if stage != .done {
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
