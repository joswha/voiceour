import Carbon.HIToolbox
import Foundation

/// What macOS itself does with a lone Globe press: System Settings › Keyboard › “Press 🌐 key to”.
///
/// Voiceour's key tap swallows the press that opens the emoji picker. Dictation, which listens for
/// a double press, and the input source switch are the system's own handling of the same key, so
/// the setup names them whether or not the tap is there.
public enum GlobeKeySetting: Equatable, Sendable {
    case doNothing
    case changeInputSource
    case showEmoji
    case startDictation
    /// Nothing is stored and there is one input source to type with, so macOS follows its own
    /// default for this keyboard.
    case systemDefault

    /// Read, never written: the setting is the user's.
    @MainActor
    public static func current() -> GlobeKeySetting {
        let domain = "com.apple.HIToolbox" as CFString
        CFPreferencesAppSynchronize(domain)
        return GlobeKeySetting(
            stored: CFPreferencesCopyAppValue("AppleFnUsageType" as CFString, domain) as? Int,
            inputSources: enabledInputSources()
        )
    }

    /// `inputSources` is how many the user can switch between. With more than one, a Mac whose
    /// owner never touched the setting changes the input source: read back from HIToolbox on
    /// macOS 27.4 with two layouts enabled and nothing stored.
    init(stored value: Int?, inputSources: Int) {
        self =
            switch value {
            case 0: .doNothing
            case 1: .changeInputSource
            case 2: .showEmoji
            case 3: .startDictation
            default: inputSources > 1 ? .changeInputSource : .systemDefault
            }
    }

    /// Text Input Sources answers on the main thread only.
    @MainActor
    private static func enabledInputSources() -> Int {
        let filter: [CFString: Any] = [
            kTISPropertyInputSourceCategory: kTISCategoryKeyboardInputSource as Any,
            kTISPropertyInputSourceIsSelectCapable: true,
        ]
        guard let list = TISCreateInputSourceList(filter as CFDictionary, false)?.takeRetainedValue() else { return 1 }
        return CFArrayGetCount(list)
    }
}
