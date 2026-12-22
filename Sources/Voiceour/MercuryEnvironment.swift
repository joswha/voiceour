import Foundation
import VoiceCore

/// Octahedral sphere chart with no per-sample trigonometry.
///
/// The map is continuous across its internal folds. `MercuryEnvironment` bakes one
/// analytic texel beyond every edge, supplying the square's spherical identification
/// while the runtime remains one ordinary bilinear lookup.
enum MercuryOctahedralMap {
    @inline(__always)
    static func encode(_ direction: SIMD3<Float>) -> SIMD2<Float> {
        let denominator =
            abs(direction.x) + abs(direction.y) + abs(direction.z)
        guard denominator > 1e-12 else { return .zero }
        let projected = direction / denominator
        guard projected.z < 0 else { return SIMD2(projected.x, projected.y) }
        return SIMD2(
            (1 - abs(projected.y)) * signNotZero(projected.x),
            (1 - abs(projected.x)) * signNotZero(projected.y)
        )
    }

    @inline(__always)
    static func decode(_ point: SIMD2<Float>) -> SIMD3<Float> {
        var direction = SIMD3(
            point.x,
            point.y,
            1 - abs(point.x) - abs(point.y)
        )
        let fold = Swift.max(-direction.z, 0)
        direction.x += direction.x >= 0 ? -fold : fold
        direction.y += direction.y >= 0 ? -fold : fold
        let length = (direction * direction).sum().squareRoot()
        return length > 1e-12 ? direction / length : SIMD3(0, 0, 1)
    }

    @inline(__always)
    private static func signNotZero(_ value: Float) -> Float {
        value < 0 ? -1 : 1
    }
}

/// A coloured light below the island: one static spherical Gaussian in the room.
///
/// It is light the mercury reflects, not paint on the body, so it follows every ripple
/// exactly as the rest of the room does and falls away where the body faces up.
struct MercuryUnderglow: Equatable, Sendable {
    /// Linear Rec.709 colour at Rec.709 luminance 1, so `strength` alone sets the power
    /// and every hue at one strength is equally bright.
    var color: SIMD3<Double>
    /// `0...1`. The lobe peaks at `peak * strength` normalized room means.
    var strength: Double

    /// Below the island and tilted toward the viewer, `(0, -sin 65°, cos 65°)`. Its
    /// reflection centres on the lower half of the crown, which reads as lit from below;
    /// a steeper axis lit only the bottom edge, which reads as an authored rim.
    static let axis = SIMD3<Double>(0, -0.906308, 0.422618)
    /// Half brightness 34° off axis: a broad fill, never a hotspot.
    static let sharpness: Double = 4
    /// Full-strength peak in normalized room means. Room of Ten lamps peak at 1.3–6.7
    /// room means, so even full strength stays a fill: the sphere mean gains
    /// `peak * strength * (1 - e^-8) / 8`, at most ten percent.
    static let peak: Double = 0.8
}

/// Everything a look changes about the light the mercury reflects, all applied once at
/// bake time so per-pixel sampling never changes.
///
/// `stock` is the shipped room byte for byte: each option is either skipped or fed
/// exactly the values the room was baked with before these options existed.
struct MercuryRoomLighting: Equatable, Sendable {
    /// Material roughness of the smooth level; ``levelRoughness`` clamps it into the table
    /// range `0.03...0.25`. The stock liquid is `0.03`.
    var finish: Float
    /// Linear-RGB room multipliers with Rec.709 luminance 1; nil is the stock room.
    var whiteBalance: SIMD3<Double>?
    /// The coloured fill below the island; nil is off.
    var underglow: MercuryUnderglow?

    static let stock = MercuryRoomLighting(
        finish: MercuryMetrics.environmentRoughness[0],
        whiteBalance: nil,
        underglow: nil
    )

    /// The roughness each prefiltered level represents, ascending. For the clamped finish
    /// `r` it is `[r, max(r, 0.09), max(r, 0.25)]`, the shipped layout at the stock
    /// finish: the finish replaces the smooth level and floors the rougher two, so no
    /// level is smoother than the material.
    var levelRoughness: [Float] {
        let shipped = MercuryMetrics.environmentRoughness
        let clamped = Swift.min(Swift.max(finish, shipped[0]), shipped[shipped.count - 1])
        return shipped.map { Swift.max(clamped, $0) }
    }
}

/// The generated room the mercury reflects.
///
/// Both worlds write into the same prefiltered linear-RGB octahedral tables, so
/// interpolation, conductor Fresnel and display response remain one code path. Both
/// rooms are static after their seed draw; the mercury surface owns all visible motion.
/// Neither world reads the desktop or contains an authored highlight path. Stock room
/// colour is low-saturation, seed-derived, luminance-neutral source variation; a look's
/// ``MercuryRoomLighting`` re-tints, roughens or adds light at bake time only.
///
/// A level's world bake is most of a room's cost and reads only the world, the seed and
/// the roughness it prefilters with, so rooms share raw levels through one small
/// process-wide cache: a colour temperature or underglow change bakes no level, a finish
/// change bakes only the levels whose roughness moved, and a room whose levels are all
/// cached draws nothing from its seed. Every lighting pass runs over the room's own copy.
@MainActor
final class MercuryEnvironment {
    private(set) var world: MercuryWorld
    /// Kept verbatim, an out-of-range finish included, so a caller can compare it with
    /// the lighting it wants without rebaking.
    let lighting: MercuryRoomLighting
    /// `lighting.levelRoughness`, resolved once for the bake and the level search.
    private let levelRoughness: [Float]

    /// The smooth level is the one every room needs. The roughest joins it in a room a collar is
    /// lit by, and the middle one only for a roughness probe; each is allocated and lit on first
    /// use.
    private let seed: UInt64
    private let smooth: UnsafeMutablePointer<SIMD3<Float>>
    private var rough: [Int: UnsafeMutablePointer<SIMD3<Float>>] = [:]
    private var referenceMean = 0.0
    private var normalization: Float = 1

    private static let resolution = MercuryMetrics.environmentResolution
    private static let storageResolution = resolution + 2
    private static let levelStride = storageResolution * storageResolution

    init(world: MercuryWorld, seed: UInt64, lighting: MercuryRoomLighting = .stock) {
        self.world = world
        self.lighting = lighting
        levelRoughness = lighting.levelRoughness
        self.seed = seed
        smooth = .allocate(capacity: Self.levelStride)
        bake(level: 0, into: smooth)
    }

    isolated deinit {
        smooth.deallocate()
        for table in rough.values { table.deallocate() }
    }

    /// Generated rooms are fixed after their seed draw. All visible production and debug
    /// motion belongs to the mercury surface, so an unchanged body has a byte-identical
    /// reflection indefinitely. The arguments remain explicit because the engine owns
    /// when a world would have advanced.
    func advance(steps: Int, frozen: Bool) {
        _ = steps
        _ = frozen
    }

    /// One lit level, read by its address. A frame takes it once, so no pixel searches for the
    /// level or checks whether it is baked. It borrows the room's storage and must not outlive it.
    @MainActor
    struct Level {
        fileprivate let table: UnsafePointer<SIMD3<Float>>

        @inline(__always)
        func radiance(_ direction: SIMD3<Float>) -> SIMD3<Float> {
            MercuryEnvironment.sample(table, direction: direction)
        }
    }

    /// The smooth level, at the look's own finish: the room as a polished body mirrors it.
    var mirrored: Level { Level(table: UnsafePointer(smooth)) }

    /// The roughest level, `0.25` whatever a look's finish: the room as the collar's haze scatters
    /// it.
    var scattered: Level { Level(table: table(for: levelRoughness.count - 1)) }

    /// Prefiltered linear-RGB radiance for tests and the debug roughness levels, blended
    /// across ``MercuryRoomLighting/levelRoughness`` of this room's lighting.
    func radiance(_ direction: SIMD3<Float>, roughness: Float) -> SIMD3<Float> {
        let (lower, upper, blend) = levelBlend(for: roughness)
        let first = Self.sample(table(for: lower), direction: direction)
        guard blend > 0 else { return first }
        let second = Self.sample(table(for: upper), direction: direction)
        return first + (second - first) * blend
    }

    private func table(for level: Int) -> UnsafePointer<SIMD3<Float>> {
        if level == 0 { return UnsafePointer(smooth) }
        if let table = rough[level] { return UnsafePointer(table) }
        let table = UnsafeMutablePointer<SIMD3<Float>>.allocate(capacity: Self.levelStride)
        bake(level: level, into: table)
        rough[level] = table
        return UnsafePointer(table)
    }

    @inline(__always)
    private static func sample(
        _ table: UnsafePointer<SIMD3<Float>>,
        direction: SIMD3<Float>
    ) -> SIMD3<Float> {
        let point = MercuryOctahedralMap.encode(direction)
        let coordinate =
            (point + SIMD2<Float>(repeating: 1))
            * (0.5 * Float(Self.resolution))
            + SIMD2<Float>(repeating: 0.5)
        let column = Swift.min(Swift.max(Int(coordinate.x), 0), Self.resolution)
        let row = Swift.min(Swift.max(Int(coordinate.y), 0), Self.resolution)
        let columnFraction = coordinate.x - Float(column)
        let rowFraction = coordinate.y - Float(row)
        let stride = Self.storageResolution
        let base = row * stride + column
        let topLeft = table[base]
        let topRight = table[base + 1]
        let bottomLeft = table[base + stride]
        let bottomRight = table[base + stride + 1]
        let top = topLeft + (topRight - topLeft) * columnFraction
        let bottom = bottomLeft + (bottomRight - bottomLeft) * columnFraction
        return top + (bottom - top) * rowFraction
    }

    /// Equal neighbouring levels, which a rough finish produces, are safe: past the end
    /// branches the search only stops on a pair that strictly brackets the roughness, so
    /// the log interval is never empty.
    private func levelBlend(for roughness: Float) -> (Int, Int, Float) {
        let levels = levelRoughness
        if roughness <= levels[0] { return (0, 0, 0) }
        if roughness >= levels[levels.count - 1] { return (levels.count - 1, levels.count - 1, 0) }
        var index = 0
        while index < levels.count - 2, roughness > levels[index + 1] { index += 1 }
        let low = Foundation.log(levels[index])
        let high = Foundation.log(levels[index + 1])
        let blend = (Foundation.log(roughness) - low) / (high - low)
        return (index, index + 1, Swift.min(Swift.max(blend, 0), 1))
    }

    // MARK: - Baking

    /// Everything a level's world bake reads besides the static texel directions and
    /// harmonic basis, so equal keys are equal raw levels. `prefilter` is the bit pattern of
    /// the roughness that bake receives: identical bits are identical input to a
    /// deterministic bake. It is that roughness, not the level's own, because Spectral
    /// Weather prefilters one finish differently at different levels.
    private struct LevelKey: Equatable {
        let world: MercuryWorld
        let seed: UInt64
        let prefilter: UInt64
    }

    /// One level as its world baked it, before any lighting pass.
    private struct CachedLevel {
        let key: LevelKey
        let texels: [SIMD3<Float>]
    }

    /// Most recently used last. A raw level depends on the lighting only through its
    /// prefilter roughness, so rooms of one seed share every level their lightings
    /// prefilter alike, whatever their colour temperature or underglow.
    private static var levelCache: [CachedLevel] = []
    /// The smooth level of each of the four rooms the engine can keep live, or both levels of two
    /// rooms that lit a collar. One level is 150 KiB.
    private static let levelCacheCapacity = 4

    /// The smooth level establishes the reference before normalization and underglow.
    /// A later level repeats the same passes in the same order, on its own storage.
    private func bake(level: Int, into destination: UnsafeMutablePointer<SIMD3<Float>>) {
        let roughness = levelRoughness[level]
        let grid = MercuryMetrics.environmentGridRoughness
        let effective = (Double(roughness) * Double(roughness) + grid * grid).squareRoot()
        let prefilter =
            world == .spectralWeather
            ? Self.weatherRoughness(roughness, level: level, effective: effective)
            : effective
        let key = LevelKey(world: world, seed: seed, prefilter: prefilter.bitPattern)
        if !restoreLevel(key, into: destination) {
            switch world {
            case .roomOfTen:
                let light = RoomOfTenWorld(seed: seed).prefiltered(roughness: prefilter)
                for (index, direction) in Self.directions.enumerated() {
                    destination[index] = light(direction)
                }
            case .spectralWeather:
                SpectralWeatherWorld(seed: seed).bake(
                    into: destination, basis: Self.harmonicBasis, roughness: prefilter)
            }
            cacheLevel(key, from: destination)
        }
        if let whiteBalance = lighting.whiteBalance {
            let scale = SIMD3<Float>(whiteBalance)
            for index in 0..<Self.levelStride { destination[index] *= scale }
        }
        let mean = Self.weightedMean(UnsafePointer(destination))
        if level == 0 {
            referenceMean = mean
            normalization = mean > 1e-12 ? Float(1 / mean) : 1
        } else if referenceMean > 1e-12, mean > 1e-12 {
            let scale = Float(referenceMean / mean)
            for index in 0..<Self.levelStride { destination[index] *= scale }
        }
        if normalization != 1 {
            for index in 0..<Self.levelStride { destination[index] *= normalization }
        }
        if let underglow = lighting.underglow, underglow.strength > 0 {
            Self.addUnderglow(underglow, roughness: effective, to: destination)
        }
    }

    /// Copies the cached raw level for `key`, if any, into `destination` and moves it to
    /// the most-recent end.
    private func restoreLevel(_ key: LevelKey, into destination: UnsafeMutablePointer<SIMD3<Float>>) -> Bool {
        guard let index = Self.levelCache.firstIndex(where: { $0.key == key }) else { return false }
        let entry = Self.levelCache.remove(at: index)
        Self.levelCache.append(entry)
        entry.texels.withUnsafeBufferPointer { texels in
            guard let base = texels.baseAddress else { return }
            destination.initialize(from: base, count: Self.levelStride)
        }
        return true
    }

    /// Keeps a copy of the raw level just baked at `source`; past capacity the least
    /// recently used level goes.
    private func cacheLevel(_ key: LevelKey, from source: UnsafeMutablePointer<SIMD3<Float>>) {
        let texels = Array(UnsafeBufferPointer(start: source, count: Self.levelStride))
        Self.levelCache.append(CachedLevel(key: key, texels: texels))
        if Self.levelCache.count > Self.levelCacheCapacity { Self.levelCache.removeFirst() }
    }

    /// Spectral Weather prefilters with the spherical heat semigroup at time `α²/4`; a
    /// Room of Ten lobe widened by the same `α` is close to time `α²/2`, twice the blur.
    /// Each stock level keeps its accepted blur, and a finish rougher than that level's
    /// stock value adds its extra variance at the Room of Ten rate,
    /// `ρ² = α_s² + 2(α² − α_s²)`, so one finish reads about equally rough in both rooms.
    private static func weatherRoughness(
        _ roughness: Float,
        level: Int,
        effective: Double
    ) -> Double {
        let stock = MercuryMetrics.environmentRoughness[level]
        guard roughness != stock else { return effective }
        let grid = MercuryMetrics.environmentGridRoughness
        let stockSquared = Double(stock) * Double(stock) + grid * grid
        return (stockSquared + 2 * (effective * effective - stockSquared)).squareRoot()
    }

    /// The underglow joins after normalization, so the room's own scalar, and with it
    /// every stock texel, never sees it, and its peak is the same fraction of the room
    /// mean in every room. Each level prefilters it exactly like a Room of Ten source:
    /// the sharpness widens to `λ / (1 + λα²)` and the finite-sphere power scale keeps
    /// its power, so every level gains the same mean. It is its own light source, so the
    /// white balance never tints it.
    private static func addUnderglow(
        _ underglow: MercuryUnderglow,
        roughness: Double,
        to destination: UnsafeMutablePointer<SIMD3<Float>>
    ) {
        let sharpness = MercuryUnderglow.sharpness
        let axis = MercuryUnderglow.axis
        let peak = MercuryUnderglow.peak * underglow.strength
        let filtered = sharpness / (1 + sharpness * roughness * roughness)
        let powerScale =
            (filtered / sharpness)
            * (1 - exp(-2 * sharpness))
            / Swift.max(1 - exp(-2 * filtered), 1e-12)
        for (index, direction) in directions.enumerated() {
            let vector = SIMD3<Double>(direction)
            let lobe = peak * powerScale * exp(filtered * ((vector * axis).sum() - 1))
            destination[index] += SIMD3<Float>(lobe * underglow.color)
        }
    }

    private static func weightedMean(_ table: UnsafePointer<SIMD3<Float>>) -> Double {
        var total = 0.0
        for direction in Self.integrationDirections {
            let value = sample(table, direction: direction)
            total +=
                0.2126 * Double(value.x)
                + 0.7152 * Double(value.y)
                + 0.0722 * Double(value.z)
        }
        return total / Double(Self.integrationDirections.count)
    }

    /// Unit direction of every bordered octahedral texel. The outer ring evaluates the
    /// analytic room just across the square's identified edge, eliminating runtime wrap.
    private static let directions: [SIMD3<Float>] = {
        var result = [SIMD3<Float>]()
        result.reserveCapacity(storageResolution * storageResolution)
        let scale = 2 / Float(resolution)
        for row in 0..<storageResolution {
            let vertical = (Float(row) - 0.5) * scale - 1
            for column in 0..<storageResolution {
                let horizontal = (Float(column) - 0.5) * scale - 1
                result.append(MercuryOctahedralMap.decode(SIMD2(horizontal, vertical)))
            }
        }
        return result
    }()

    /// Fixed uniform integration lattice for table normalization. Unlike a chart-space
    /// average, this assigns equal solid angle to every sample.
    private static let integrationDirections: [SIMD3<Float>] = {
        let count = 4_096
        let golden = Double.pi * (3 - 5.0.squareRoot())
        return (0..<count).map { index in
            let height = 1 - 2 * (Double(index) + 0.5) / Double(count)
            let radius = Swift.max(0, 1 - height * height).squareRoot()
            let angle = golden * Double(index)
            return SIMD3(
                Float(radius * cos(angle)),
                Float(radius * sin(angle)),
                Float(height)
            )
        }
    }()

    /// The real spherical-harmonic basis at every bordered texel, `l = 1...12`.
    /// Built once and only when Spectral Weather is selected.
    private static let harmonicBasis: [Float] = {
        let count = SpectralWeatherWorld.coefficientCount
        var result = [Float](repeating: 0, count: directions.count * count)
        var scratch = [Double](repeating: 0, count: count)
        for (index, direction) in directions.enumerated() {
            SpectralWeatherWorld.evaluateBasis(
                SIMD3<Double>(Double(direction.x), Double(direction.y), Double(direction.z)),
                into: &scratch
            )
            for coefficient in 0..<count {
                result[index * count + coefficient] = Float(scratch[coefficient])
            }
        }
        return result
    }()
}

// MARK: - Room of Ten

/// A static seed-drawn room: bounded spherical-Gaussian area sources over a neutral
/// bounce. The product name stays Room of Ten; the implementation uses enough source
/// samples to make every random room resolve as the same polished material.
@MainActor
final class RoomOfTenWorld {
    private struct Source {
        var sharpness: Double
        var intensity: Double
        var axis: SIMD3<Double>
        var chromaCoefficient: Double
        var tint: SIMD3<Double>
    }

    private let sources: [Source]

    /// The drawn sharpnesses, in draw order. The marginal is a declared contract.
    var sharpnesses: [Double] { sources.map(\.sharpness) }

    init(seed: UInt64) {
        let noise = MercuryNoise(seed: seed)
        let count = MercuryMetrics.roomLobeCount
        let logMinimum = log(MercuryMetrics.roomLambdaMin)
        let logMaximum = log(MercuryMetrics.roomLambdaMax)
        var sources: [Source] = []
        sources.reserveCapacity(count)
        for index in 0..<count {
            let counter = UInt64(index)
            let band = noise.uniform(
                stream: MercuryNoiseStream.roomLobes,
                counter: counter &* 3
            )
            let azimuthDraw = noise.uniform(
                stream: MercuryNoiseStream.roomLobes,
                counter: counter &* 3 &+ 1
            )
            let sharpnessDraw = noise.uniform(
                stream: MercuryNoiseStream.roomLobes,
                counter: counter &* 3 &+ 2
            )
            let height = -1 + 2 * (Double(index) + band) / Double(count)
            let radius = Swift.max(0, 1 - height * height).squareRoot()
            let azimuth = 2 * Double.pi * azimuthDraw
            let intensityDraw =
                2
                * noise.uniform(
                    stream: MercuryNoiseStream.roomIntensity,
                    counter: counter
                ) - 1
            let chromaDraw =
                2
                * noise.uniform(
                    stream: MercuryNoiseStream.roomChroma,
                    counter: counter
                ) - 1
            sources.append(
                Source(
                    sharpness: exp(
                        logMinimum + sharpnessDraw * (logMaximum - logMinimum)
                    ),
                    intensity: exp(MercuryMetrics.roomLogIntensityRange * intensityDraw),
                    axis: SIMD3(
                        radius * cos(azimuth),
                        radius * sin(azimuth),
                        height
                    ),
                    chromaCoefficient: chromaDraw,
                    tint: .one
                )
            )
        }

        let sourceMean = sources.reduce(0.0) { $0 + Self.power(of: $1) }
        let chromaMean =
            sources.reduce(0.0) {
                $0 + Self.power(of: $1) * $1.chromaCoefficient
            } / Swift.max(sourceMean, 1e-12)
        let maximumChroma = sources.reduce(0.0) {
            Swift.max($0, abs($1.chromaCoefficient - chromaMean))
        }
        let opponent = Self.opponent(noise: noise)
        let sourceShare = 1 - MercuryMetrics.roomBounceFraction
        self.sources = sources.map { source in
            let coefficient =
                (source.chromaCoefficient - chromaMean)
                / Swift.max(maximumChroma, 1e-12)
            return Source(
                sharpness: source.sharpness,
                intensity: source.intensity * sourceShare
                    / Swift.max(sourceMean, 1e-12),
                axis: source.axis,
                chromaCoefficient: coefficient,
                tint: SIMD3<Double>(repeating: 1)
                    + MercuryMetrics.roomChromaStrength * coefficient * opponent
            )
        }
    }

    /// The prefilter depends on light and roughness, not on the receiving texel.
    /// Compute its divisions and finite-sphere power correction once per source.
    func prefiltered(roughness: Double) -> (SIMD3<Float>) -> SIMD3<Float> {
        let lights = sources.map { source in
            let filtered =
                source.sharpness
                / (1 + source.sharpness * roughness * roughness)
            let powerScale =
                (filtered / source.sharpness)
                * (1 - exp(-2 * source.sharpness))
                / Swift.max(1 - exp(-2 * filtered), 1e-12)
            return (filtered, source.intensity * powerScale, source.axis, source.tint)
        }
        return { direction in
            let vector = SIMD3<Double>(direction)
            var value = SIMD3<Double>(repeating: MercuryMetrics.roomBounceFraction)
            for (filtered, intensity, axis, tint) in lights {
                let contribution = intensity * exp(filtered * ((vector * axis).sum() - 1))
                value += contribution * tint
            }
            return SIMD3<Float>(
                Float(Swift.max(value.x, Double.leastNonzeroMagnitude)),
                Float(Swift.max(value.y, Double.leastNonzeroMagnitude)),
                Float(Swift.max(value.z, Double.leastNonzeroMagnitude))
            )
        }
    }

    private static func power(of source: Source) -> Double {
        source.intensity * (1 - exp(-2 * source.sharpness))
            / (2 * source.sharpness)
    }

    /// Seed-random opponent projected onto the Rec.709 luminance-null plane.
    private static func opponent(noise: MercuryNoise) -> SIMD3<Double> {
        let random = noise.unitVector(
            stream: MercuryNoiseStream.roomChroma,
            counter: 10_000
        )
        let luminance = SIMD3<Double>(0.2126, 0.7152, 0.0722)
        let projected =
            random
            - luminance * ((random * luminance).sum() / (luminance * luminance).sum())
        let scale = Swift.max(
            abs(projected.x), Swift.max(abs(projected.y), abs(projected.z))
        )
        return projected / Swift.max(scale, 1e-12)
    }
}

// MARK: - Spectral Weather

/// A lognormal spherical-harmonic field whose every degree relaxes on its own exact
/// Ornstein-Uhlenbeck transition.
///
/// `a00` is identically zero, so the field carries no mean term of its own and the mean
/// radiance is exactly the constant the exposure solve pins. The radiance is
/// `L0 * exp(g - var(g) / 2)`, which is strictly positive and has mean `L0` at every
/// roughness — the variance correction is per level, because blurring a log field lowers
/// its variance and an uncorrected exponential would brighten as it got smoother.
@MainActor
final class SpectralWeatherWorld {
    static let maxDegree = MercuryMetrics.weatherMaxDegree
    /// `sum over l = 1...L of (2l + 1)`.
    static let coefficientCount = (maxDegree + 1) * (maxDegree + 1) - 1

    private let coefficients: [Double]
    /// Declared power spectrum, one entry per coefficient.
    private let power: [Double]
    private let degrees: [Int]

    init(seed: UInt64) {
        let generator = MercuryNoise(seed: seed)
        var degrees = [Int]()
        degrees.reserveCapacity(Self.coefficientCount)
        for degree in 1...Self.maxDegree {
            for _ in -degree...degree {
                degrees.append(degree)
            }
        }
        self.degrees = degrees

        // `A` is solved so the pointwise variance is exactly `sigma^2`: by the addition
        // theorem the variance of an isotropic field is `sum_l C_l (2l + 1) / (4 pi)`.
        var shape = 0.0
        for degree in 1...Self.maxDegree {
            shape += Self.spectrum(degree: degree) * Double(2 * degree + 1) / (4 * Double.pi)
        }
        let amplitude = MercuryMetrics.weatherSigma * MercuryMetrics.weatherSigma / shape
        let spectrum = degrees.map { amplitude * Self.spectrum(degree: $0) }
        power = spectrum

        // Draw once on the stationary measure, then keep the generated room fixed.
        coefficients = (0..<Self.coefficientCount).map { index in
            let draw = generator.gaussianPair(
                stream: MercuryNoiseStream.weatherCoefficients,
                counter: UInt64(index)
            )
            return spectrum[index].squareRoot() * draw.x
        }
    }

    /// The declared power spectrum shape, `(kappa^2 + l(l + 1))^-s`.
    private static func spectrum(degree: Int) -> Double {
        pow(
            MercuryMetrics.weatherKappaSquared + Double(degree * (degree + 1)),
            -MercuryMetrics.weatherSlope
        )
    }

    /// Prefiltering is exact multiplication by the spherical heat semigroup
    /// `T_l = exp(-l (l + 1) alpha^2 / 4)`, so the three levels are three coefficient
    /// vectors against one basis and each bake is a matrix-vector product.
    func bake(
        into destination: UnsafeMutablePointer<SIMD3<Float>>,
        basis: [Float],
        roughness: Double
    ) {
        let count = Self.coefficientCount
        var filtered = [Float](repeating: 0, count: count)
        var variance = 0.0
        for index in 0..<count {
            let degree = Double(degrees[index])
            let transfer = Foundation.exp(-degree * (degree + 1) * roughness * roughness / 4)
            filtered[index] = Float(coefficients[index] * transfer)
            variance += power[index] * transfer * transfer
        }
        // `variance` above sums the per-coefficient contributions, which by the addition
        // theorem is `4 pi` times the pointwise variance of the blurred field.
        let offset = Float(variance / (4 * Double.pi) / 2)

        let texels = basis.count / count
        basis.withUnsafeBufferPointer { rows in
            filtered.withUnsafeBufferPointer { weights in
                for texel in 0..<texels {
                    var total: Float = 0
                    let base = texel * count
                    for index in 0..<count {
                        total += rows[base + index] * weights[index]
                    }
                    destination[texel] = SIMD3<Float>(
                        repeating: Foundation.exp(total - offset)
                    )
                }
            }
        }
    }

    /// Real spherical harmonics for `l = 1...maxDegree`, in the same order as
    /// ``coefficientCount`` enumerates them.
    static func evaluateBasis(_ direction: SIMD3<Double>, into result: inout [Double]) {
        let axial = Swift.min(Swift.max(direction.z, -1), 1)
        let azimuth = atan2(direction.y, direction.x)
        let offAxis = Swift.max(0, (1 - axial) * (1 + axial)).squareRoot()
        var diagonal = 1.0
        // One Legendre recurrence per absolute order. The sine and cosine members
        // share every step and land in the original degree-major coefficient order.
        for order in 0...maxDegree {
            if order > 0 { diagonal *= -Double(2 * order - 1) * offAxis }
            let sine = sin(Double(order) * azimuth)
            let cosine = cos(Double(order) * azimuth)
            var previous = 0.0
            var current = diagonal
            for degree in order...maxDegree {
                if degree > 0 {
                    let center = degree * (degree + 1) - 1
                    let scale = scales[center + order]
                    if order == 0 {
                        result[center] = scale * current
                    } else {
                        result[center - order] = scale * sine * current
                        result[center + order] = scale * cosine * current
                    }
                }
                if degree == maxDegree { break }
                let next =
                    degree == order
                    ? axial * Double(2 * order + 1) * current
                    : (Double(2 * degree + 1) * axial * current - Double(degree + order) * previous)
                        / Double(degree + 1 - order)
                previous = current
                current = next
            }
        }
    }

    private static func normalization(degree: Int, order: Int) -> Double {
        var ratio = 1.0
        if order > 0 {
            for step in (degree - order + 1)...(degree + order) {
                ratio /= Double(step)
            }
        }
        return (Double(2 * degree + 1) / (4 * Double.pi) * ratio).squareRoot()
    }

    private static let scales: [Double] = {
        var result = [Double](repeating: 0, count: coefficientCount)
        for degree in 1...maxDegree {
            let center = degree * (degree + 1) - 1
            result[center] = normalization(degree: degree, order: 0)
            for order in 1...degree {
                result[center + order] = 2.0.squareRoot() * normalization(degree: degree, order: order)
            }
        }
        return result
    }()
}
