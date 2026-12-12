import AVFoundation
import Foundation

/// Converts microphone buffers to the app's WAV format, following the source
/// format when the hardware changes underneath.
///
/// The recorder writes the converted buffers to the one WAV the sidecar reads.
///
/// A route change is handled by the data rather than by a notification. When a
/// buffer arrives in a new format the previous converter is drained first, so its
/// resampling tail is kept instead of being dropped at the seam, and only then is
/// a replacement built. `AVCaptureSession` re-negotiates its own device, so the
/// format description on the sample buffer is the earliest and most reliable
/// notice that anything moved.
final class CaptureConverter {
    let targetFormat: AVAudioFormat

    /// True once a source format arrived that no converter could be built for.
    ///
    /// A converter that cannot follow the hardware stops contributing audio, so the
    /// recording ends short rather than wrong. The recorder's stop-path validation
    /// (`MicrophoneRecorder.recordingFailure`) reads this flag and refuses the
    /// silently short capture instead of transcribing it.
    private(set) var didFailToFollowFormat = false

    /// The first error `AVAudioConverter` reported, or nil.
    ///
    /// A conversion that fails mid-utterance contributes nothing from that point
    /// on, and the WAV it leaves behind is short rather than wrong-looking. The
    /// recorder's stop-path validation reads this and refuses the capture instead
    /// of transcribing its prefix. First-writer-wins, like the capture's own
    /// latch: the first cause is the one that explains the recording.
    private(set) var conversionFailure: String?

    private var converter: AVAudioConverter?
    private var scratch: AVAudioPCMBuffer?
    private let makeConverter: (AVAudioFormat, AVAudioFormat) -> AVAudioConverter?

    /// `makeConverter` exists so the unrecoverable branch is provable. Every
    /// format `AVAudioConverter` actually refuses is platform-dependent trivia, so
    /// a test that hunted for one would assert about the OS rather than about this
    /// type; injecting the refusal asserts about the behaviour that matters.
    init(
        targetFormat: AVAudioFormat,
        makeConverter: @escaping (AVAudioFormat, AVAudioFormat) -> AVAudioConverter? = {
            AVAudioConverter(from: $0, to: $1)
        }
    ) {
        self.targetFormat = targetFormat
        self.makeConverter = makeConverter
    }

    /// The output is borrowed only until `emit` returns. Drain the previous
    /// format first so the writer sees every frame once, in capture order.
    func convert(_ buffer: AVAudioPCMBuffer, emit: (AVAudioPCMBuffer) -> Void) {
        if let existing = converter, existing.inputFormat != buffer.format {
            pump(existing, input: nil, emit: emit)
            converter = nil
        }
        if converter == nil {
            converter = makeConverter(buffer.format, targetFormat)
            if converter == nil {
                didFailToFollowFormat = true
            }
        }
        guard let converter else { return }
        pump(converter, input: buffer, emit: emit)
    }

    /// The final tail once capture has stopped. Safe to call more than once.
    func drain(emit: (AVAudioPCMBuffer) -> Void) {
        guard let converter else { return }
        self.converter = nil
        pump(converter, input: nil, emit: emit)
    }

    private func pump(
        _ converter: AVAudioConverter,
        input: AVAudioPCMBuffer?,
        emit: (AVAudioPCMBuffer) -> Void
    ) {
        var pending = input
        let endOfStream = input == nil
        let ratio = targetFormat.sampleRate / max(converter.inputFormat.sampleRate, 1)
        let capacity = AVAudioFrameCount(max(256, (Double(input?.frameLength ?? 0) * ratio).rounded(.up) + 64))
        if (scratch?.frameCapacity ?? 0) < capacity {
            scratch = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: capacity)
        }
        guard let output = scratch else {
            conversionFailure = conversionFailure ?? "could not allocate the conversion buffer"
            return
        }
        while true {
            output.frameLength = 0
            var consumed = false
            var error: NSError?
            let status = converter.convert(to: output, error: &error) { _, outStatus in
                if endOfStream, pending == nil {
                    outStatus.pointee = .endOfStream
                    return nil
                }
                if consumed || pending == nil {
                    outStatus.pointee = endOfStream ? .endOfStream : .noDataNow
                    return nil
                }
                consumed = true
                let next = pending
                pending = nil
                outStatus.pointee = .haveData
                return next
            }
            if output.frameLength > 0 {
                emit(output)
            }
            switch status {
            case .haveData:
                continue
            case .inputRanDry:
                if endOfStream { continue }
                return
            case .endOfStream:
                return
            case .error:
                conversionFailure = conversionFailure ?? (error?.localizedDescription ?? "audio conversion failed")
                return
            @unknown default:
                return
            }
        }
    }
}
