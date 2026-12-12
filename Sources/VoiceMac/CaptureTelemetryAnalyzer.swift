import Foundation
import VoiceCore

enum CaptureTelemetryAnalysisError: Error, Equatable, Sendable {
    case invalidWAV
    case unsupportedWAVFormat(formatCode: UInt16, bitsPerSample: UInt16)
}

/// Counts only accepted output frames. A partial 10 ms window survives a converter
/// callback or route change and closes only at its boundary or the end of the WAV.
struct CaptureTelemetryAnalyzer {
    private static let decibelFloor = -120.0
    private static let activeAmplitudeThreshold = 0.01  // -40 dBFS

    private let outputFormat: CaptureAudioFormat
    private let framesPerBuffer: Int
    private(set) var frameCount = 0
    private var clipCount = 0
    private var activeFrameCount = 0
    private var firstActiveFrame: Int?
    private var lastActiveFrame: Int?
    private var peak = 0.0
    private var bufferEnergy = 0.0
    private var bufferPeak = 0.0
    private var bufferedFrames = 0
    private var bufferRMS: [Double] = []
    private var zeroBufferCount = 0

    init(sampleRateHz: Int) {
        self.init(outputFormat: CaptureAudioFormat(sampleRateHz: sampleRateHz, channels: 1, encoding: "pcm_s16le"))
    }

    private init(outputFormat: CaptureAudioFormat) {
        self.outputFormat = outputFormat
        framesPerBuffer = max(1, outputFormat.sampleRateHz / 100)
    }

    mutating func appendPCM16(_ samples: UnsafeBufferPointer<Int16>) {
        append(frames: samples.count, channels: 1, clipThreshold: 32_767.0 / 32_768.0) {
            Double(samples[$0]) / 32_768.0
        }
    }

    static func analyzeWAV(
        data: Data,
        inputFormat: CaptureAudioFormat? = nil,
        processingMode: CaptureProcessingMode = .standard,
        routeChangeCount: Int = 0,
        droppedBufferCount: Int = 0
    ) throws -> CaptureTelemetry {
        let wav = try parseWAV(data)
        let outputFormat = CaptureAudioFormat(
            sampleRateHz: wav.sampleRateHz,
            channels: wav.channels,
            encoding: wav.encoding
        )
        var analyzer = Self(outputFormat: outputFormat)
        data.withUnsafeBytes { bytes in
            analyzer.append(
                frames: wav.frameCount,
                channels: wav.channels,
                clipThreshold: wav.clipThreshold
            ) { sampleIndex in
                wav.sample(at: sampleIndex, bytes: bytes)
            }
        }

        return analyzer.finish(
            inputFormat: inputFormat,
            processingMode: processingMode,
            routeChangeCount: routeChangeCount,
            droppedBufferCount: droppedBufferCount
        )
    }

    @inline(__always)
    private mutating func append(
        frames: Int,
        channels: Int,
        clipThreshold: Double,
        sampleAt: (Int) -> Double
    ) {
        var offset = 0
        while offset < frames {
            let count = min(framesPerBuffer - bufferedFrames, frames - offset)
            for frame in offset..<(offset + count) {
                var framePeak = 0.0
                for channel in 0..<channels {
                    let sample = sampleAt(frame * channels + channel)
                    let magnitude = abs(sample)
                    framePeak = max(framePeak, magnitude)
                    bufferEnergy += sample * sample
                    if magnitude >= clipThreshold { clipCount += 1 }
                }
                bufferPeak = max(bufferPeak, framePeak)
                if framePeak >= Self.activeAmplitudeThreshold {
                    activeFrameCount += 1
                    if firstActiveFrame == nil { firstActiveFrame = frameCount }
                    lastActiveFrame = frameCount
                }
                frameCount += 1
            }
            offset += count
            bufferedFrames += count
            if bufferedFrames == framesPerBuffer { closeBuffer() }
        }
    }

    private mutating func closeBuffer() {
        if bufferPeak == 0 { zeroBufferCount += 1 }
        peak = max(peak, bufferPeak)
        bufferPeak = 0
        let rms = sqrt(bufferEnergy / Double(bufferedFrames * outputFormat.channels))
        bufferRMS.append(rms.isFinite ? rms : 0)
        bufferedFrames = 0
        bufferEnergy = 0
    }

    mutating func finish(
        inputFormat: CaptureAudioFormat? = nil,
        processingMode: CaptureProcessingMode = .standard,
        routeChangeCount: Int = 0,
        droppedBufferCount: Int = 0
    ) -> CaptureTelemetry {
        if bufferedFrames > 0 { closeBuffer() }
        bufferRMS.sort()
        let sampleRateHz = outputFormat.sampleRateHz
        let noiseFloorDBFS = Self.decibels(Self.percentile(bufferRMS, fraction: 0.10))
        let activeLevelDBFS = Self.decibels(Self.percentile(bufferRMS, fraction: 0.90))
        let snrDB = min(240, max(0, activeLevelDBFS - noiseFloorDBFS))
        let durationMs = Self.milliseconds(frames: frameCount, sampleRateHz: sampleRateHz)
        let leadingSilenceMs: Int
        let trailingSilenceMs: Int
        if let firstActiveFrame, let lastActiveFrame {
            leadingSilenceMs = Self.milliseconds(frames: firstActiveFrame, sampleRateHz: sampleRateHz)
            trailingSilenceMs = Self.milliseconds(
                frames: frameCount - lastActiveFrame - 1,
                sampleRateHz: sampleRateHz
            )
        } else {
            leadingSilenceMs = durationMs
            trailingSilenceMs = durationMs
        }

        return CaptureTelemetry(
            inputFormat: inputFormat ?? outputFormat,
            outputFormat: outputFormat,
            clipRatio: frameCount > 0 ? Double(clipCount) / Double(frameCount * outputFormat.channels) : 0,
            activeSpeechRatio: frameCount > 0 ? Double(activeFrameCount) / Double(frameCount) : 0,
            peakDBFS: Self.decibels(peak),
            noiseFloorDBFS: noiseFloorDBFS,
            snrDB: snrDB,
            leadingSilenceMs: leadingSilenceMs,
            trailingSilenceMs: trailingSilenceMs,
            routeChangeCount: max(0, routeChangeCount),
            droppedBufferCount: max(0, droppedBufferCount),
            zeroBufferCount: zeroBufferCount,
            processingMode: processingMode
        )
    }

    private static func decibels(_ amplitude: Double) -> Double {
        guard amplitude.isFinite, amplitude > 0 else { return decibelFloor }
        return max(decibelFloor, 20 * log10(amplitude))
    }

    private static func percentile(_ sortedValues: [Double], fraction: Double) -> Double {
        guard !sortedValues.isEmpty else { return 0 }
        let index = Int((Double(sortedValues.count - 1) * fraction).rounded())
        return sortedValues[min(max(index, 0), sortedValues.count - 1)]
    }

    private static func milliseconds(frames: Int, sampleRateHz: Int) -> Int {
        guard frames > 0, sampleRateHz > 0 else { return 0 }
        return Int((Double(frames) * 1_000 / Double(sampleRateHz)).rounded())
    }

    private static func parseWAV(_ data: Data) throws -> WAVLayout {
        guard data.count >= 12,
            chunkID(data, at: 0) == "RIFF",
            chunkID(data, at: 8) == "WAVE"
        else {
            throw CaptureTelemetryAnalysisError.invalidWAV
        }

        var formatCode: UInt16?
        var channels: Int?
        var sampleRateHz: Int?
        var blockAlign: Int?
        var bitsPerSample: UInt16?
        var dataOffset: Int?
        var dataByteCount: Int?
        var offset = 12

        while offset <= data.count - 8 {
            let size = Int(readUInt32(data, at: offset + 4))
            let payloadOffset = offset + 8
            guard size >= 0, payloadOffset <= data.count, size <= data.count - payloadOffset else {
                throw CaptureTelemetryAnalysisError.invalidWAV
            }

            switch chunkID(data, at: offset) {
            case "fmt ":
                guard size >= 16 else { throw CaptureTelemetryAnalysisError.invalidWAV }
                formatCode = readUInt16(data, at: payloadOffset)
                channels = Int(readUInt16(data, at: payloadOffset + 2))
                sampleRateHz = Int(readUInt32(data, at: payloadOffset + 4))
                blockAlign = Int(readUInt16(data, at: payloadOffset + 12))
                bitsPerSample = readUInt16(data, at: payloadOffset + 14)
            case "data":
                dataOffset = payloadOffset
                dataByteCount = size
            default:
                break
            }

            let paddedSize = size + (size & 1)
            guard paddedSize <= data.count - payloadOffset else {
                throw CaptureTelemetryAnalysisError.invalidWAV
            }
            offset = payloadOffset + paddedSize
        }

        guard let formatCode,
            let channels,
            let sampleRateHz,
            let blockAlign,
            let bitsPerSample,
            let dataOffset,
            let dataByteCount,
            channels > 0,
            sampleRateHz > 0,
            blockAlign > 0
        else {
            throw CaptureTelemetryAnalysisError.invalidWAV
        }

        let bytesPerSample = Int(bitsPerSample) / 8
        guard bitsPerSample % 8 == 0,
            bytesPerSample > 0,
            blockAlign >= channels * bytesPerSample
        else {
            throw CaptureTelemetryAnalysisError.invalidWAV
        }

        let encoding: String
        let clipThreshold: Double
        switch (formatCode, bitsPerSample) {
        case (1, 8):
            encoding = "pcm_u8"
            clipThreshold = 127.0 / 128.0
        case (1, 16):
            encoding = "pcm_s16le"
            clipThreshold = 32_767.0 / 32_768.0
        case (1, 24):
            encoding = "pcm_s24le"
            clipThreshold = 8_388_607.0 / 8_388_608.0
        case (1, 32):
            encoding = "pcm_s32le"
            clipThreshold = 2_147_483_647.0 / 2_147_483_648.0
        case (3, 32):
            encoding = "pcm_f32le"
            clipThreshold = 1.0
        case (3, 64):
            encoding = "pcm_f64le"
            clipThreshold = 1.0
        default:
            throw CaptureTelemetryAnalysisError.unsupportedWAVFormat(
                formatCode: formatCode,
                bitsPerSample: bitsPerSample
            )
        }

        return WAVLayout(
            formatCode: formatCode,
            channels: channels,
            sampleRateHz: sampleRateHz,
            blockAlign: blockAlign,
            bitsPerSample: Int(bitsPerSample),
            bytesPerSample: bytesPerSample,
            dataOffset: dataOffset,
            frameCount: dataByteCount / blockAlign,
            encoding: encoding,
            clipThreshold: clipThreshold
        )
    }

    private static func chunkID(_ data: Data, at offset: Int) -> String {
        guard offset >= 0, offset <= data.count - 4 else { return "" }
        return String(decoding: data[offset..<(offset + 4)], as: UTF8.self)
    }

    private static func readUInt16(_ data: Data, at offset: Int) -> UInt16 {
        UInt16(data[offset]) | UInt16(data[offset + 1]) << 8
    }

    private static func readUInt32(_ data: Data, at offset: Int) -> UInt32 {
        UInt32(data[offset])
            | UInt32(data[offset + 1]) << 8
            | UInt32(data[offset + 2]) << 16
            | UInt32(data[offset + 3]) << 24
    }

    private struct WAVLayout {
        var formatCode: UInt16
        var channels: Int
        var sampleRateHz: Int
        var blockAlign: Int
        var bitsPerSample: Int
        var bytesPerSample: Int
        var dataOffset: Int
        var frameCount: Int
        var encoding: String
        var clipThreshold: Double

        func sample(at sampleIndex: Int, bytes: UnsafeRawBufferPointer) -> Double {
            let frame = sampleIndex / channels
            let channel = sampleIndex % channels
            let offset = dataOffset + frame * blockAlign + channel * bytesPerSample
            let value: Double

            switch (formatCode, bitsPerSample) {
            case (1, 8):
                value = Double(Int(bytes[offset]) - 128) / 128.0
            case (1, 16):
                let bits = UInt16(bytes[offset]) | UInt16(bytes[offset + 1]) << 8
                value = Double(Int16(bitPattern: bits)) / 32_768.0
            case (1, 24):
                var integer =
                    Int32(bytes[offset])
                    | Int32(bytes[offset + 1]) << 8
                    | Int32(bytes[offset + 2]) << 16
                if integer & 0x0080_0000 != 0 {
                    integer |= ~0x00ff_ffff
                }
                value = Double(integer) / 8_388_608.0
            case (1, 32):
                let bits =
                    UInt32(bytes[offset])
                    | UInt32(bytes[offset + 1]) << 8
                    | UInt32(bytes[offset + 2]) << 16
                    | UInt32(bytes[offset + 3]) << 24
                value = Double(Int32(bitPattern: bits)) / 2_147_483_648.0
            case (3, 32):
                let bits =
                    UInt32(bytes[offset])
                    | UInt32(bytes[offset + 1]) << 8
                    | UInt32(bytes[offset + 2]) << 16
                    | UInt32(bytes[offset + 3]) << 24
                value = Double(Float(bitPattern: bits))
            case (3, 64):
                var bits: UInt64 = 0
                for byte in 0..<8 {
                    bits |= UInt64(bytes[offset + byte]) << (byte * 8)
                }
                value = Double(bitPattern: bits)
            default:
                return 0
            }

            return value.isFinite ? value : 0
        }
    }
}
