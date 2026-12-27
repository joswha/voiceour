import Foundation
import ServiceManagement
import os

/// Whether macOS opens Voiceour when the user logs in.
public enum LoginItemStatus: Equatable, Sendable {
    case off
    case on
    /// Registered, but the user switched it off in System Settings. Only they can switch it
    /// back on, and only there.
    case needsApproval
    /// macOS cannot open this copy of Voiceour at login, so there is nothing to change.
    case unavailable
}

/// The app's own login item. macOS is its only store: the user can change it in System Settings
/// at any time, so a copy kept in Voiceour's settings would be wrong the moment they did.
public protocol LoginItemControlling: Sendable {
    func status() -> LoginItemStatus
    /// Asks macOS for a change. An error does not say how things stand, because macOS also throws
    /// when the item already is as asked: read `status()` afterwards, whatever this did.
    func setEnabled(_ enabled: Bool) throws
    /// Opens System Settings at its login items.
    func openSystemSettings()
}

/// The running app as a login item, through ServiceManagement.
public struct MainAppLoginItem: LoginItemControlling {
    /// Why macOS refused, which the row in Settings has no words for:
    ///
    ///     log stream --predicate 'subsystem == "com.voiceour.app" AND category == "login-item"'
    private static let log = Logger(subsystem: "com.voiceour.app", category: "login-item")

    public init() {}

    public func status() -> LoginItemStatus {
        // The bare executable `make dev` runs is no app, so macOS has nothing to open.
        guard Bundle.main.bundleIdentifier != nil else { return .unavailable }
        switch SMAppService.mainApp.status {
        case .enabled: return .on
        case .requiresApproval: return .needsApproval
        // `notFound` is how macOS answers for an app that has never been registered, not only for
        // one it cannot find. Read as unavailable, no fresh install could ever turn this on.
        case .notRegistered, .notFound: return .off
        @unknown default: return .unavailable
        }
    }

    public func setEnabled(_ enabled: Bool) throws {
        do {
            if enabled {
                try SMAppService.mainApp.register()
            } else {
                try SMAppService.mainApp.unregister()
            }
        } catch {
            let request = enabled ? "register" : "unregister"
            Self.log.error("\(request, privacy: .public) failed: \(String(describing: error), privacy: .public)")
            throw error
        }
    }

    public func openSystemSettings() {
        SMAppService.openSystemSettingsLoginItems()
    }
}
