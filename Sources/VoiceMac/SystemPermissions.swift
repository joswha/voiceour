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
        // Where a grant can be limited, its reach alone decides: the post-event preflight says
        // no under a chosen-apps grant, and it repeats the first answer it gave this process,
        // so it would miss a grant that changed while the app runs.
        if !AccessibilityGrant.canBeLimited, CGPreflightPostEventAccess() { return .granted }
        return accessibility()
    }

    public func synthPaste(into bundleID: String?) -> PermissionState {
        guard AccessibilityGrant.canBeLimited else { return synthPaste() }
        return AccessibilityGrant.covers(bundleID) ? .granted : .denied
    }

    public func requestSynthPaste(into bundleID: String) {
        AccessibilityGrant.ask(about: bundleID)
    }

    public func requestSynthPaste() async -> Bool {
        if synthPaste() == .granted { return true }
        if CGRequestPostEventAccess(), synthPaste() == .granted { return true }

        _ = AXIsProcessTrustedWithOptions([AccessibilityGrant.promptKey: true] as CFDictionary)
        // Not the call's own answer: it is true under a chosen-apps grant as well.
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
