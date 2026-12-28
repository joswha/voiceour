// swift-tools-version: 6.4
import PackageDescription

// Feature guards for the vendored ggml sources under Vendor/ggml (Vendor/ggml/NOTICE.md).
// They mirror the upstream CMake configuration this vendor drop was verified against:
// -DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON -DGGML_BLAS=ON with the Accelerate vendor.
// The union of per-CMake-target defines is safe on one SwiftPM target: they are feature
// guards, and ggml-backend-reg.cpp needs GGML_USE_{CPU,BLAS,METAL} to register backends.
let ggmlDefines: [(String, String?)] = [
    ("_DARWIN_C_SOURCE", nil),
    ("GGML_SCHED_MAX_COPIES", "4"),
    ("GGML_USE_CPU", nil),
    ("GGML_USE_BLAS", nil),
    ("GGML_USE_METAL", nil),
    // CMake-generated in upstream (ggml/CMakeLists.txt:6-9, :410-411); pinned here because
    // SwiftPM has no configure step. Values are ggml 0.19.0 at whisper.cpp 592feef0.
    ("GGML_VERSION", "\"0.19.0\""),
    ("GGML_COMMIT", "\"592feef04a1802b18cbeffd0fd0eb5d02570c2ec\""),
    ("GGML_USE_ACCELERATE", nil),
    ("GGML_USE_CPU_REPACK", nil),
    ("ACCELERATE_NEW_LAPACK", nil),
    ("ACCELERATE_LAPACK_ILP64", nil),
    ("GGML_BLAS_USE_ACCELERATE", nil),
    ("GGML_METAL_EMBED_LIBRARY", nil),
]

// "embed" carries ggml-metal-embed.metal, which ggml-metal-embed.c pulls in with .incbin;
// the assembler resolves that name through -I, so the directory must be searchable.
let ggmlHeaderPaths = ["src", "src/ggml-cpu", "src/ggml-metal", "embed"]

let ggmlCSettings: [CSetting] =
    ggmlDefines.map { CSetting.define($0.0, to: $0.1) }
    + ggmlHeaderPaths.map { CSetting.headerSearchPath($0) }
    + [
        // ggml-metal-device.m / ggml-metal-context.m are manual retain/release.
        // SwiftPM compiles .m with ARC on by default, which upstream CMake does not.
        .unsafeFlags(["-fno-objc-arc"]),
        .define("NDEBUG", .when(configuration: .release)),
    ]

let ggmlCxxSettings: [CXXSetting] =
    ggmlDefines.map { CXXSetting.define($0.0, to: $0.1) }
    + ggmlHeaderPaths.map { CXXSetting.headerSearchPath($0) }
    + [.define("NDEBUG", .when(configuration: .release))]

// CGranite: Voiceour's adapted transcribe.cpp Granite Speech 5 TurboCTC port (Vendor/granite/NOTICE.md).
// It uses only CGgml's public headers plus Accelerate (cblas/vDSP), hence the new-LAPACK guard.
let graniteDefines: [(String, String?)] = [
    ("ACCELERATE_NEW_LAPACK", nil)
]

let graniteCSettings: [CSetting] =
    graniteDefines.map { CSetting.define($0.0, to: $0.1) }
    + [.define("NDEBUG", .when(configuration: .release))]

let graniteCxxSettings: [CXXSetting] =
    graniteDefines.map { CXXSetting.define($0.0, to: $0.1) }
    + [.define("NDEBUG", .when(configuration: .release))]

// CQwen3: Voiceour's adapted llama.cpp Qwen3 decoder (Vendor/qwen3/NOTICE.md).
// It uses only CGgml's public headers; voiceour-asr and voiceour-bench link it.
let qwen3CxxSettings: [CXXSetting] = [.define("NDEBUG", .when(configuration: .release))]

let package = Package(
    name: "voiceour",
    platforms: [.macOS(.v27)],
    products: [
        .executable(name: "Voiceour", targets: ["Voiceour"]),
        .executable(name: "voiceour-bench", targets: ["VoiceourBench"]),
        .executable(name: "voiceour-asr", targets: ["VoiceourASR"]),
        .library(name: "VoiceCore", targets: ["VoiceCore"]),
        .library(name: "VoiceMac", targets: ["VoiceMac"]),
    ],
    targets: [
        .target(
            name: "CGgml",
            path: "Vendor/ggml/ggml",
            exclude: [
                "embed/ggml-metal-embed.metal",
                "embed/regenerate.sh",
                "src/ggml-metal/ggml-metal.metal",
            ],
            sources: ["src", "embed"],
            publicHeadersPath: "include",
            cSettings: ggmlCSettings,
            cxxSettings: ggmlCxxSettings,
            linkerSettings: [
                .linkedFramework("Accelerate"),
                .linkedFramework("Foundation"),
                .linkedFramework("Metal"),
                .linkedFramework("MetalKit"),
            ]
        ),
        .target(
            name: "CGranite",
            dependencies: ["CGgml"],
            path: "Vendor/granite",
            exclude: ["NOTICE.md", "LICENSE"],
            sources: ["src"],
            publicHeadersPath: "include",
            cSettings: graniteCSettings,
            cxxSettings: graniteCxxSettings,
            linkerSettings: [
                .linkedFramework("Accelerate"),
                .linkedLibrary("c++"),
            ]
        ),
        .target(
            name: "CQwen3",
            dependencies: ["CGgml"],
            path: "Vendor/qwen3",
            exclude: ["NOTICE.md", "LICENSE"],
            sources: ["src"],
            publicHeadersPath: "include",
            cxxSettings: qwen3CxxSettings,
            linkerSettings: [.linkedLibrary("c++")]
        ),
        .executableTarget(
            name: "Voiceour",
            dependencies: ["VoiceCore", "VoiceMac", "VoiceOrganizer"]
        ),
        .target(
            name: "VoiceCore",
            resources: [.process("Resources/ordinary-words.txt")]
        ),
        .target(
            name: "VoiceMac",
            dependencies: ["VoiceCore"]
        ),
        .target(
            name: "VoiceOrganizer",
            dependencies: ["VoiceCore"]
        ),
        .target(
            name: "ASRSidecarCore",
            dependencies: ["VoiceCore", "CGranite", "CQwen3"],
            linkerSettings: [.linkedFramework("Foundation")]
        ),
        .executableTarget(
            name: "VoiceourASR",
            dependencies: ["ASRSidecarCore", "CGgml", "CQwen3", "VoiceCore"]
        ),
        .executableTarget(
            name: "ASRSidecarStub",
            dependencies: ["VoiceCore"]
        ),
        .executableTarget(
            name: "VoiceourBench",
            dependencies: ["VoiceCore", "VoiceMac", "ASRSidecarCore", "CGgml", "CQwen3"]
        ),
        .testTarget(
            name: "VoiceCoreTests",
            dependencies: [
                "VoiceCore"
            ]
        ),
        // Linked into the bundles that start AppKit, which would otherwise end them early.
        .target(name: "CTestRunLoop", path: "Tests/CTestRunLoop"),
        .testTarget(
            name: "VoiceMacTests",
            dependencies: [
                "VoiceMac",
                "VoiceCore",
                "CTestRunLoop",
            ]
        ),
        .testTarget(
            name: "VoiceOrganizerTests",
            dependencies: [
                "VoiceOrganizer",
                "VoiceCore",
            ]
        ),
        .testTarget(
            name: "VoiceourTests",
            dependencies: [
                "Voiceour",
                "VoiceMac",
                "VoiceCore",
                "CTestRunLoop",
            ]
        ),
        .testTarget(
            name: "ASRSidecarCoreTests",
            dependencies: [
                "ASRSidecarCore",
                "CGgml",
                "VoiceCore",
            ]
        ),
        .testTarget(
            name: "VoiceourBenchTests",
            dependencies: [
                "ASRSidecarCore",
                "VoiceourBench",
                "VoiceCore",
            ]
        ),
        .testTarget(
            name: "VoiceourASRTests",
            dependencies: [
                "VoiceCore"
            ]
        ),
    ],
    cLanguageStandard: .gnu11,
    cxxLanguageStandard: .gnucxx17
)
