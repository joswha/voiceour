import AVFoundation
import ApplicationServices
import CoreGraphics
import Foundation
import VoiceCore

public struct SystemPermissions: PermissionsChecking, Sendable {
    public init() {}

    public func microphone() -> PermissionState {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: .granted
        case .denied, .restricted: .denied
        case .notDetermined: .notDetermined
        @unknown default: .denied
        }
    }

    public func requestMicrophone() async -> Bool {
        await AVCaptureDevice.requestAccess(for: .audio)
    }

    public func synthPaste() -> PermissionState {
        // Where a grant can be limited, its reach alone decides: macOS drops a Cmd-V posted
        // under a chosen-apps grant, and the post-event preflight repeats the first answer it
        // gave this process, so it would miss a grant that changed while the app runs.
        if AccessibilityGrant.canBeLimited { return accessibility() }
        return (CGPreflightPostEventAccess() || AccessibilityGrant.allowsReading) ? .granted : .denied
    }

    public func requestSynthPaste() async -> Bool {
        if synthPaste() == .granted { return true }
        if CGRequestPostEventAccess(), synthPaste() == .granted { return true }

        // The SDK exposes this constant as a mutable CFString global.
        let promptKey = "AXTrustedCheckOptionPrompt"
        let options = [promptKey: true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(options)
        // Not the call's own answer: it is true under a chosen-apps grant, which cannot paste.
        return synthPaste() == .granted
    }

    public func accessibility() -> PermissionState {
        AccessibilityGrant.current() == .full ? .granted : .denied
    }

    public func pasteGrantRoute() -> PasteGrantRoute {
        guard AccessibilityGrant.canBeLimited else { return .appSwitch }
        return .protectionOverride(chosenAppsOnly: AccessibilityGrant.current() == .chosenApps)
    }
}
