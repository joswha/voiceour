// Offscreen UI harness. Compiled only when `UI_HARNESS` is defined.
#if UI_HARNESS

    import AppKit
    import CoreGraphics
    import Foundation
    import ImageIO
    import UniformTypeIdentifiers
    import VoiceCore

    /// A bench for the recording island's mercury body, and the collar it becomes around a
    /// camera housing, rendered straight through the production rasterizer with no window, no
    /// SwiftUI and no session.
    ///
    /// The scene catalog can only ever pin one frame of one state at a time, and driving
    /// the real app to look at the body is slow, non-reproducible and only ever shows the
    /// state the app happens to be in. This mode renders every state, every ground, every
    /// world, every named look and the garage's metals, coats, room lighting and body kit,
    /// plus strips of consecutive frames, into a handful of contact sheets, so the look can
    /// be judged and iterated on directly.
    ///
    /// It writes no goldens and gates nothing. It is a debugging instrument.
    @MainActor
    enum MercurySheet {
        static func run(_ request: UIHarnessRequest) -> Bool {
            let directory = request.outputDirectory.appendingPathComponent("mercury", isDirectory: true)
            do {
                try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            } catch {
                fputs("mercury-sheet: cannot create \(directory.path): \(error)\n", stderr)
                return false
            }

            let calibration = MercuryCalibration.shared
            let collar = UIFixtures.collarLayout(on: .fixtureNotch)
            // Built only when asked for, so `--only collar-notch` answers in seconds.
            let catalog: [(name: String, make: () -> Sheet)] = [
                ("states", { states(named: "states", on: .island) }),
                ("motion", { motion(named: "motion", on: .island) }),
                ("outcome-motion", outcomeMotion), ("worlds", worlds),
                ("looks", { looks(named: "looks", on: .island) }), ("metals", metals), ("coats", coats),
                ("lighting", lighting), ("body", bodyKit), ("adaptations", adaptations),
                ("comparison", comparison), ("candidate-motion", candidateMotion),
                ("candidate-worlds", candidateWorlds), ("room-sweep", roomSweep),
                ("selected-room-worlds", selectedRoomWorlds), ("chroma-sweep", chromaSweep),
                ("collar-states", { states(named: "collar-states", on: collar) }),
                ("collar-motion", { motion(named: "collar-motion", on: collar) }),
                ("collar-looks", { looks(named: "collar-looks", on: collar) }),
                ("collar-notch", { closeUp(on: collar) }),
                ("collar-emergence", { emergence(on: collar) }),
            ]
            let selected = catalog.filter { request.matches(id: $0.name, tags: []) }
            guard !selected.isEmpty else {
                fputs("mercury-sheet: no sheet matched --only \(request.only.joined(separator: ","))\n", stderr)
                return false
            }
            var written: [String] = []
            for entry in selected {
                let sheet = entry.make()
                guard let image = compose(sheet) else {
                    fputs("mercury-sheet: \(sheet.name) produced no image\n", stderr)
                    return false
                }
                let url = directory.appendingPathComponent("\(sheet.name).png")
                guard write(image, to: url) else {
                    fputs("mercury-sheet: cannot write \(url.path)\n", stderr)
                    return false
                }
                written.append(url.lastPathComponent)
            }
            if written.contains("collar-notch.png") {
                reportOverhang(on: collar)
            }
            guard selected.count == catalog.count else {
                print("mercury-sheet: wrote \(written.joined(separator: ", ")) in \(directory.path)")
                return true
            }

            print(
                "mercury-sheet: drive=\(format(calibration.gains.drive))"
                    + " snake=\(format(calibration.gains.snake))"
                    + " prominence=\(format(MercuryCalibration.measured.crestProminence))pt"
                    + " mirror=\(format(MercuryCalibration.measured.mirrorCorrelation))"
            )
            for world in MercuryWorld.allCases {
                print("mercury-sheet: \(world.rawValue) \(contrastReport(look: roomLook(world)))")
            }
            print("mercury-sheet: wrote \(written.joined(separator: ", ")) in \(directory.path)")
            return true
        }

        // MARK: - Sheets

        /// Every state on four grounds, laid out on `layout`: the island, or the collar with
        /// the island's seed and room, so a collar row and its island row share the room and
        /// the session's noise and differ only by the layout: the spine, the canvas, the pose
        /// ladder that layout selects, and the response metered on that layout's bodies.
        private static func states(named name: String, on layout: RecordingOverlayLayout) -> Sheet {
            Sheet(
                name: name,
                columns: Ground.allCases.map { $0.title(on: layout) },
                rows: Pose.allCases.map { pose in
                    // One body, four grounds: the ground is a composite, not a re-render.
                    let image = body(pose: pose, layout: layout)
                    return Row(
                        title: pose.title,
                        cells: Ground.allCases.map { Cell(ground: $0, body: image) }
                    )
                },
                layout: layout
            )
        }

        /// Consecutive frames of the speaking body, so the travelling crest train and the
        /// specular sweep are visible as motion rather than inferred from one still. On the
        /// collar the same train runs around the chin and into the walls.
        private static func motion(named name: String, on layout: RecordingOverlayLayout) -> Sheet {
            let frames = 8
            let stride = 9
            let state = State(
                pose: .speaking,
                look: .stock,
                seed: MercuryMetrics.defaultSeed,
                layout: layout
            )
            let session = Session(state: state)
            var rows: [Row] = []
            for frame in 0..<frames {
                session.advance(steps: frame == 0 ? 600 : stride)
                let image = session.render(appearance: .standard)
                rows.append(
                    Row(
                        title: frame == 0 ? "settled" : "+\(frame * stride) steps",
                        cells: [Ground.dark, .light].map { Cell(ground: $0, body: image) }
                    )
                )
            }
            return Sheet(
                name: name, columns: [Ground.dark, .light].map { $0.title(on: layout) }, rows: rows, layout: layout)
        }

        /// The poses a session spends its time in, twice as large as the other sheets, on the two
        /// desks that ask the most of the collar's sides and of its chin, and the speaking one once
        /// more in the crisp edge a reader who reduces transparency gets.
        private static func closeUp(on layout: RecordingOverlayLayout) -> Sheet {
            let grounds: [Ground] = [.dark, .light]
            let crisp = MercuryAppearance(increasedContrast: false, reducedTransparency: true)
            let bodies: [(title: String, pose: Pose, appearance: MercuryAppearance)] =
                [Pose.warming, .listening, .speaking, .processing].map { ($0.title, $0, .standard) }
                + [("crisp speaking", .speaking, crisp)]
            return Sheet(
                name: "collar-notch",
                columns: grounds.map { $0.title(on: layout) },
                rows: bodies.map { entry in
                    let image = body(pose: entry.pose, appearance: entry.appearance, layout: layout)
                    return Row(title: entry.title, cells: grounds.map { Cell(ground: $0, body: image) })
                },
                layout: layout,
                zoom: 2
            )
        }

        /// A listening body from its first frames, so how it leaves the notch can be judged as
        /// motion: the settled sheets only ever show it grown.
        private static func emergence(on layout: RecordingOverlayLayout) -> Sheet {
            let grounds: [Ground] = [.dark, .light]
            let session = Session(
                state: State(pose: .listening, look: .stock, seed: MercuryMetrics.defaultSeed, layout: layout),
                emerging: true
            )
            var elapsed = 0
            return Sheet(
                name: "collar-emergence",
                columns: grounds.map { $0.title(on: layout) },
                rows: [4, 8, 14, 22, 34, 60, 120].map { step in
                    session.advance(steps: step - elapsed)
                    elapsed = step
                    let image = session.render(appearance: .standard)
                    return Row(
                        title: "\(step * 1_000 / 120) ms",
                        cells: grounds.map { Cell(ground: $0, body: image) }
                    )
                },
                layout: layout
            )
        }

        /// Transition frames for the two outcome poses with one-shot impulses. The settled
        /// state sheet cannot witness these because its deterministic reset starts after
        /// the gesture has already latched.
        private static func outcomeMotion() -> Sheet {
            let seed = MercuryMetrics.defaultSeed
            let gains = MercuryCalibration.shared.gains
            let room = MercuryEnvironment(world: .roomOfTen, seed: seed)
            let response = MercuryCalibration.shared.displayResponse(
                for: room,
                bodySeed: seed,
                layout: .island
            )
            let rasterizer = MercuryRasterizer()
            return Sheet(
                name: "outcome-motion",
                columns: ["before", "+2 steps", "+8 steps", "+20 steps"],
                rows: [Pose.lurch, .collapse].map { pose in
                    let transition = pose.drive(on: .island)
                    var neutralPose = transition.pose
                    neutralPose.gesture = nil
                    let neutral = MercurySimulation.Drive(
                        pose: neutralPose,
                        samples: transition.samples,
                        reduceMotion: true
                    )
                    let simulation = MercurySimulation(seed: seed, gains: gains)
                    simulation.reset(to: neutral)
                    var previousStep = 0
                    let cells = [0, 2, 8, 20].map { step in
                        if step > previousStep {
                            simulation.advance(
                                steps: step - previousStep,
                                drive: transition
                            )
                            previousStep = step
                        }
                        let field = MercuryField(
                            geometry: simulation.geometry,
                            spine: RecordingOverlayLayout.island.spine,
                            canvas: RecordingOverlayLayout.island.canvasRect.size
                        )
                        return Cell(
                            ground: .dark,
                            body: rasterizer.image(
                                field: field,
                                environment: room,
                                response: response,
                                appearance: .standard,
                                scale: MercuryMetrics.rasterScale
                            )
                        )
                    }
                    return Row(title: pose.title, cells: cells)
                }
            )
        }

        /// Four rooms per world at the speaking pose: the per-session variety a reader
        /// actually sees, and the check that no room is a black hole or a white blob. Each
        /// world is chosen the way Settings chooses it, as the stock look in that room.
        private static func worlds() -> Sheet {
            let seeds: [UInt64] = [
                MercuryMetrics.defaultSeed, 0x1d3a_7f21_9c4e_b806, 0xa07b_5514_ee92_3fd1, 0x6c19_e83d_402f_a75b,
            ]
            return Sheet(
                name: "worlds",
                columns: seeds.enumerated().map { "room \($0.offset)" },
                rows: MercuryWorld.allCases.map { world in
                    let look = roomLook(world)
                    return Row(
                        title: world.displayName,
                        cells: seeds.map { seed in
                            Cell(
                                ground: .dark,
                                body: body(pose: .speaking, look: look, seed: seed)
                            )
                        }
                    )
                }
            )
        }

        /// Every named look on every ground at the speaking pose, laid out on `layout`,
        /// through the path a session latches: the look's room lighting, paint table, metered
        /// response and body. On the collar the body kit redraws the edges and height along the
        /// housing's own length.
        private static func looks(named name: String, on layout: RecordingOverlayLayout) -> Sheet {
            Sheet(
                name: name,
                columns: Ground.allCases.map { $0.title(on: layout) },
                rows: IslandLook.allCases.map { look in
                    let image = body(
                        pose: .speaking,
                        look: MercuryLook(island: look.appearance),
                        layout: layout
                    )
                    return Row(
                        title: look.displayName,
                        cells: Ground.allCases.map { Cell(ground: $0, body: image) }
                    )
                },
                layout: layout
            )
        }

        /// Every metal bare and under the clear lacquer, on the darkest and lightest grounds.
        private static func metals() -> Sheet {
            let coats: [IslandCoat] = [.none, .clear]
            let grounds: [Ground] = [.dark, .light]
            return Sheet(
                name: "metals",
                columns: grounds.flatMap { ground in
                    coats.map { "\($0.displayName) / \(ground.title)" }
                },
                rows: IslandMetal.allCases.map { metal in
                    let images = coats.map { coat in
                        body(
                            pose: .speaking,
                            look: islandLook {
                                $0.metal = metal
                                $0.select(coat: coat)
                            }
                        )
                    }
                    return Row(
                        title: metal.displayName,
                        cells: grounds.flatMap { ground in
                            images.map { Cell(ground: ground, body: $0) }
                        }
                    )
                }
            )
        }

        /// Every coat at its default film, and Candy at its default dye, over titanium and
        /// over stock mercury, on the darkest and lightest grounds.
        private static func coats() -> Sheet {
            let metals: [IslandMetal] = [.titanium, .mercury]
            let grounds: [Ground] = [.dark, .light]
            return Sheet(
                name: "coats",
                columns: grounds.flatMap { ground in
                    metals.map { "\($0.displayName) / \(ground.title)" }
                },
                rows: IslandCoat.allCases.map { coat in
                    let images = metals.map { metal in
                        body(
                            pose: .speaking,
                            look: islandLook {
                                $0.metal = metal
                                $0.select(coat: coat)
                            }
                        )
                    }
                    return Row(
                        title: coat.film.map { "\(coat.displayName) \($0.stock) nm" }
                            ?? coat.displayName,
                        cells: grounds.flatMap { ground in
                            images.map { Cell(ground: ground, body: $0) }
                        }
                    )
                }
            )
        }

        /// Room colour temperature at both limits and at stock, each without and with the
        /// default underglow, on the darkest and lightest grounds.
        private static func lighting() -> Sheet {
            let temperatures = [
                IslandGrids.temperature.range.lowerBound,
                IslandGrids.temperature.stock,
                IslandGrids.temperature.range.upperBound,
            ]
            let underglows = [false, true]
            let grounds: [Ground] = [.dark, .light]
            return Sheet(
                name: "lighting",
                columns: grounds.flatMap { ground in
                    underglows.map { "underglow \($0 ? "on" : "off") / \(ground.title)" }
                },
                rows: temperatures.map { temperature in
                    let images = underglows.map { underglow in
                        body(
                            pose: .speaking,
                            look: islandLook {
                                $0.temperature = temperature
                                $0.underglow = underglow
                            }
                        )
                    }
                    let kelvin = MercuryWhiteBalance.kelvin(temperature: Double(temperature) / 100)
                    return Row(
                        title: "\(Int(kelvin.rounded())) K (\(temperature))",
                        cells: grounds.flatMap { ground in
                            images.map { Cell(ground: ground, body: $0) }
                        }
                    )
                }
            )
        }

        /// The body kit's corners — size, build and taper at both ends of their ranges — in
        /// the speaking pose under the lowest, stock and highest crown, and in the listening
        /// and warming poses, which the kit redraws too, under the stock crown.
        private static func bodyKit() -> Sheet {
            let crownGrid = IslandGrids.crown
            let crowns = [crownGrid.range.lowerBound, crownGrid.stock, crownGrid.range.upperBound]
            let size = IslandGrids.size.range
            let build = IslandGrids.build.range
            let taper = IslandGrids.taper.range
            var rows: [Row] = []
            for drawnSize in [size.upperBound, size.lowerBound] {
                for drawnBuild in [build.upperBound, build.lowerBound] {
                    for drawnTaper in [taper.lowerBound, taper.upperBound] {
                        func kit(crown: Int) -> MercuryLook {
                            islandLook {
                                $0.size = drawnSize
                                $0.build = drawnBuild
                                $0.taper = drawnTaper
                                $0.crown = crown
                            }
                        }
                        let speaking = crowns.map {
                            Cell(ground: .dark, body: body(pose: .speaking, look: kit(crown: $0)))
                        }
                        let stockCrown = kit(crown: crownGrid.stock)
                        let poses = [Pose.listening, .warming].map {
                            Cell(ground: .dark, body: body(pose: $0, look: stockCrown))
                        }
                        rows.append(
                            Row(
                                title: "s\(drawnSize) b\(drawnBuild) t\(drawnTaper)",
                                cells: speaking + poses
                            )
                        )
                    }
                }
            }
            return Sheet(
                name: "body",
                columns: crowns.map { "speaking / crown \($0)" }
                    + [Pose.listening, .warming].map { "\($0.title) / crown \(crownGrid.stock)" },
                rows: rows
            )
        }

        private static func adaptations() -> Sheet {
            let variants: [(String, MercuryAppearance)] = [
                ("standard", .standard),
                ("increase contrast", MercuryAppearance(increasedContrast: true)),
            ]
            return Sheet(
                name: "adaptations",
                columns: Ground.allCases.map(\.title),
                rows: variants.map { variant in
                    let image = body(pose: .speaking, appearance: variant.1)
                    return Row(
                        title: variant.0,
                        cells: Ground.allCases.map { Cell(ground: $0, body: image) }
                    )
                }
            )
        }

        /// Shipping and candidate from the same simulation state and room.
        private static func comparison() -> Sheet {
            Sheet(
                name: "comparison",
                columns: ["shipping / dark", "candidate / dark", "shipping / light", "candidate / light"],
                rows: Pose.allCases.map { pose in
                    let session = Session(
                        state: State(pose: pose, look: .stock, seed: MercuryMetrics.defaultSeed)
                    )
                    session.advance(steps: 600)
                    let shipping = session.render(appearance: .standard)
                    let candidate = session.renderPrototype()
                    return Row(
                        title: pose.title,
                        cells: [
                            Cell(ground: .dark, body: shipping),
                            Cell(ground: .dark, body: candidate),
                            Cell(ground: .light, body: shipping),
                            Cell(ground: .light, body: candidate),
                        ]
                    )
                }
            )
        }

        private static func candidateMotion() -> Sheet {
            let session = Session(
                state: State(
                    pose: .speaking,
                    look: .stock,
                    seed: MercuryMetrics.defaultSeed
                )
            )
            var rows: [Row] = []
            for frame in 0..<8 {
                session.advance(steps: frame == 0 ? 600 : 9)
                rows.append(
                    Row(
                        title: frame == 0 ? "settled" : "+\(frame * 9) steps",
                        cells: [
                            Cell(ground: .dark, body: session.render(appearance: .standard)),
                            Cell(ground: .dark, body: session.renderPrototype()),
                        ]
                    )
                )
            }
            return Sheet(
                name: "candidate-motion",
                columns: ["shipping", "candidate"],
                rows: rows
            )
        }

        private static func candidateWorlds() -> Sheet {
            let seeds: [UInt64] = [
                MercuryMetrics.defaultSeed,
                0x1d3a_7f21_9c4e_b806,
                0xa07b_5514_ee92_3fd1,
                0x6c19_e83d_402f_a75b,
            ]
            var shipping: [Cell] = []
            var candidate: [Cell] = []
            for seed in seeds {
                let session = Session(
                    state: State(pose: .speaking, look: .stock, seed: seed)
                )
                session.advance(steps: 600)
                shipping.append(Cell(ground: .dark, body: session.render(appearance: .standard)))
                candidate.append(Cell(ground: .dark, body: session.renderPrototype()))
            }
            return Sheet(
                name: "candidate-worlds",
                columns: seeds.indices.map { "room \($0)" },
                rows: [
                    Row(title: "shipping", cells: shipping),
                    Row(title: "candidate", cells: candidate),
                ]
            )
        }

        /// Material search over room statistics, all rendered through the fixed candidate
        /// crown and display response. Each cell pools the same two live poses for its
        /// exposure solve and renders the same speaking body/seed.
        private static func roomSweep() -> Sheet {
            let seed = MercuryMetrics.defaultSeed
            let gains = MercuryCalibration.shared.gains
            let meterFields = Session.meterFields(seed: seed, gains: gains)
            let speakingDrive = Pose.speaking.drive(on: .island)
            let simulation = MercurySimulation(seed: seed, gains: gains)
            simulation.reset(to: speakingDrive)
            simulation.advance(steps: 600, drive: speakingDrive)
            let field = MercuryField(
                geometry: simulation.geometry,
                spine: RecordingOverlayLayout.island.spine,
                canvas: RecordingOverlayLayout.island.canvasRect.size
            )
            let rasterizer = MercuryPrototypeRasterizer()
            let sharpnesses: [(Double, Double)] = [(12, 180), (20, 600), (40, 1200)]
            let sourceCounts = [16, 32, 48]
            let bounceFractions = [0.04, 0.10]
            let intensitySpreads = [0.55, 0.85]
            var rows: [Row] = []
            for sourceCount in sourceCounts {
                for intensitySpread in intensitySpreads {
                    var cells: [Cell] = []
                    for sharpness in sharpnesses {
                        for bounce in bounceFractions {
                            let parameters = MercuryPrototypeRoom.Parameters(
                                sourceCount: sourceCount,
                                minimumSharpness: sharpness.0,
                                maximumSharpness: sharpness.1,
                                intensitySpread: intensitySpread,
                                bounceFraction: bounce
                            )
                            let room = MercuryPrototypeRoom(seed: seed, parameters: parameters)
                            let response = rasterizer.response(
                                fields: meterFields,
                                environment: room,
                                scale: MercuryMetrics.rasterScale
                            )
                            cells.append(
                                Cell(
                                    ground: .dark,
                                    body: response.flatMap {
                                        rasterizer.image(
                                            field: field,
                                            environment: room,
                                            response: $0,
                                            scale: MercuryMetrics.rasterScale
                                        )
                                    }
                                )
                            )
                        }
                    }
                    rows.append(
                        Row(
                            title: "M\(sourceCount) σ\(format(intensitySpread))",
                            cells: cells
                        )
                    )
                }
            }
            let columns = sharpnesses.flatMap { sharpness in
                bounceFractions.map {
                    "λ\(Int(sharpness.0))-\(Int(sharpness.1)) b\(format($0))"
                }
            }
            return Sheet(name: "room-sweep", columns: columns, rows: rows)
        }

        private static func selectedRoomWorlds() -> Sheet {
            let seeds: [UInt64] = [
                MercuryMetrics.defaultSeed,
                0x1d3a_7f21_9c4e_b806,
                0xa07b_5514_ee92_3fd1,
                0x6c19_e83d_402f_a75b,
                0xf24d_0b6a_9137_5ce8,
                0x3e85_c9f0_71ab_2d64,
                0xc913_a745_6e82_b0df,
                0x74be_21d8_f0c6_395a,
            ]
            let scalar = selectedRoomParameters(chroma: 0)
            let chromatic = selectedRoomParameters(chroma: 0.07)
            return Sheet(
                name: "selected-room-worlds",
                columns: seeds.indices.map { "room \($0)" },
                rows: [
                    selectedRoomRow(title: "scalar", parameters: scalar, seeds: seeds),
                    selectedRoomRow(title: "subtle chroma", parameters: chromatic, seeds: seeds),
                ]
            )
        }

        private static func selectedRoomRow(
            title: String,
            parameters: MercuryPrototypeRoom.Parameters,
            seeds: [UInt64]
        ) -> Row {
            let gains = MercuryCalibration.shared.gains
            let rasterizer = MercuryPrototypeRasterizer()
            return Row(
                title: title,
                cells: seeds.map { seed in
                    let room = MercuryPrototypeRoom(seed: seed, parameters: parameters)
                    let fields = Session.meterFields(seed: seed, gains: gains)
                    let response = rasterizer.response(
                        fields: fields,
                        environment: room,
                        scale: MercuryMetrics.rasterScale
                    )
                    return Cell(
                        ground: .dark,
                        body: response.flatMap {
                            rasterizer.image(
                                field: fields[1],
                                environment: room,
                                response: $0,
                                scale: MercuryMetrics.rasterScale
                            )
                        }
                    )
                }
            )
        }

        private static func selectedRoomParameters(
            chroma: Double
        ) -> MercuryPrototypeRoom.Parameters {
            MercuryPrototypeRoom.Parameters(
                sourceCount: 32,
                minimumSharpness: 20,
                maximumSharpness: 600,
                intensitySpread: 0.55,
                bounceFraction: 0.30,
                chromaStrength: chroma
            )
        }

        private static func chromaSweep() -> Sheet {
            let seeds: [UInt64] = [
                MercuryMetrics.defaultSeed,
                0x1d3a_7f21_9c4e_b806,
                0xa07b_5514_ee92_3fd1,
                0x6c19_e83d_402f_a75b,
            ]
            let strengths = [0.0, 0.06, 0.10, 0.14]
            let gains = MercuryCalibration.shared.gains
            let rasterizer = MercuryPrototypeRasterizer()
            return Sheet(
                name: "chroma-sweep",
                columns: strengths.map { "chroma \(format($0))" },
                rows: seeds.enumerated().map { roomIndex, seed in
                    let fields = Session.meterFields(seed: seed, gains: gains)
                    return Row(
                        title: "room \(roomIndex)",
                        cells: strengths.map { strength in
                            let room = MercuryPrototypeRoom(
                                seed: seed,
                                parameters: selectedRoomParameters(chroma: strength)
                            )
                            let response = rasterizer.response(
                                fields: fields,
                                environment: room,
                                scale: MercuryMetrics.rasterScale
                            )
                            return Cell(
                                ground: .dark,
                                body: response.flatMap {
                                    rasterizer.image(
                                        field: fields[1],
                                        environment: room,
                                        response: $0,
                                        scale: MercuryMetrics.rasterScale
                                    )
                                }
                            )
                        }
                    )
                }
            )
        }

        // MARK: - Rendering one body

        private static func body(
            pose: Pose,
            look: MercuryLook = .stock,
            seed: UInt64 = MercuryMetrics.defaultSeed,
            appearance: MercuryAppearance = .standard,
            layout: RecordingOverlayLayout = .island
        ) -> CGImage? {
            let session = Session(state: State(pose: pose, look: look, seed: seed, layout: layout))
            session.advance(steps: 600)
            return session.render(appearance: appearance)
        }

        /// The stock island with `change` applied, mapped the way the island maps it.
        private static func islandLook(_ change: (inout IslandAppearance) -> Void) -> MercuryLook {
            var island = IslandAppearance.stock
            change(&island)
            return MercuryLook(island: island)
        }

        /// The stock look in `world`: how Settings chooses a room.
        private static func roomLook(_ world: MercuryWorld) -> MercuryLook {
            islandLook { $0.room = world }
        }

        /// What the body's pixels actually span, over four rooms of one look.
        ///
        /// The look question this bench exists for is "does it read as metal", and metal
        /// is a *spread*: bright where the reflection catches a source, near-black where it
        /// does not. A median on its own cannot tell a mercury ridge from a grey lozenge,
        /// and neither can an eye that has been staring at both.
        private static func contrastReport(look: MercuryLook) -> String {
            let seeds: [UInt64] = [
                MercuryMetrics.defaultSeed, 0x1d3a_7f21_9c4e_b806, 0xa07b_5514_ee92_3fd1, 0x6c19_e83d_402f_a75b,
            ]
            var spans: [String] = []
            for seed in seeds {
                let session = Session(state: State(pose: .speaking, look: look, seed: seed))
                session.advance(steps: 600)
                let values = session.luminance().sorted()
                guard values.count > 20 else { continue }
                spans.append(
                    "p5=\(format(values[values.count / 20]))"
                        + " p50=\(format(values[values.count / 2]))"
                        + " p95=\(format(values[values.count * 19 / 20]))"
                )
            }
            return spans.joined(separator: " | ")
        }

        private struct State {
            var pose: Pose
            var look: MercuryLook
            var seed: UInt64
            /// Where the body is laid out. The response is metered on this layout's own
            /// bodies, as the engine meters it, so a collar row is lit as the collar is.
            var layout: RecordingOverlayLayout = .island
        }

        /// One body in its look plus the room it reflects, advanced together exactly as the
        /// engine advances them.
        @MainActor
        private final class Session {
            private let simulation: MercurySimulation
            private let environment: MercuryEnvironment
            private let paint: MercuryPaintLookup
            private let shippingResponse: MercuryDisplayResponse
            private let rasterizer = MercuryRasterizer()
            private let prototypeRasterizer = MercuryPrototypeRasterizer()
            /// Metered on first use: only the stock comparison sheets draw the candidate,
            /// which knows no look, so a look sheet never pays for it.
            private lazy var prototypeResponse: MercuryDisplayResponse? =
                prototypeRasterizer.response(
                    fields: Session.meterFields(seed: seed, gains: MercuryCalibration.shared.gains),
                    environment: environment,
                    scale: MercuryMetrics.rasterScale
                )
            private let seed: UInt64
            private let drive: MercurySimulation.Drive
            private let layout: RecordingOverlayLayout
            private let emerging: Bool
            private var started = false

            init(state: State, emerging: Bool = false) {
                self.emerging = emerging
                let calibration = MercuryCalibration.shared
                let look = state.look
                simulation = MercurySimulation(
                    seed: state.seed,
                    gains: calibration.gains,
                    tune: look.tune
                )
                let generatedRoom = MercuryEnvironment(
                    world: look.world,
                    seed: state.seed,
                    lighting: look.lighting
                )
                environment = generatedRoom
                paint = MercuryPaintLookup.lookup(for: look.paint)
                shippingResponse = calibration.displayResponse(
                    for: generatedRoom,
                    bodySeed: state.seed,
                    layout: state.layout,
                    look: look
                )
                seed = state.seed
                drive = state.pose.drive(on: state.layout)
                layout = state.layout
            }

            func advance(steps: Int) {
                if !started {
                    simulation.reset(to: drive, emerging: emerging)
                    started = true
                }
                simulation.advance(steps: steps, drive: drive)
                environment.advance(steps: steps, frozen: drive.reduceMotion)
            }

            func render(appearance: MercuryAppearance) -> CGImage? {
                rasterizer.image(
                    field: field,
                    environment: environment,
                    response: shippingResponse,
                    appearance: appearance,
                    paint: paint,
                    scale: appearance.rasterScale(on: layout)
                )
            }

            func renderPrototype() -> CGImage? {
                guard let prototypeResponse else { return nil }
                return prototypeRasterizer.image(
                    field: field,
                    environment: environment,
                    response: prototypeResponse,
                    scale: MercuryMetrics.rasterScale
                )
            }

            /// Display luminance of every in-body pixel, through the shipping shading path.
            func luminance() -> [Double] {
                rasterizer.sampleSceneRadiance(
                    field: field,
                    environment: environment,
                    paint: paint,
                    scale: MercuryMetrics.rasterScale
                ).map { sample in
                    MercuryDisplayResponse.luminance(
                        shippingResponse.map(
                            SIMD3(
                                Double(sample.x),
                                Double(sample.y),
                                Double(sample.z)
                            )
                        )
                    )
                }
            }

            func prototypeLuminance() -> [Double] {
                guard let prototypeResponse else { return [] }
                return prototypeRasterizer.luminance(
                    field: field,
                    environment: environment,
                    response: prototypeResponse,
                    scale: MercuryMetrics.rasterScale
                )
            }

            private var field: MercuryField {
                MercuryField(
                    geometry: simulation.geometry,
                    spine: layout.spine,
                    canvas: layout.canvasRect.size
                )
            }

            static func meterFields(
                seed: UInt64,
                gains: MercuryGains
            ) -> [MercuryField] {
                [Pose.listening, .speaking].map { pose in
                    let drive = pose.drive(on: .island)
                    let simulation = MercurySimulation(seed: seed, gains: gains)
                    simulation.reset(to: drive)
                    simulation.advance(steps: 600, drive: drive)
                    return MercuryField(
                        geometry: simulation.geometry,
                        spine: RecordingOverlayLayout.island.spine,
                        canvas: RecordingOverlayLayout.island.canvasRect.size
                    )
                }
            }
        }

        // MARK: - States the bench covers

        @MainActor
        private enum Pose: CaseIterable {
            case warming
            case listening
            case speaking
            case processing
            case gathered
            case lurch
            case collapse

            var title: String {
                switch self {
                case .warming: return "warming"
                case .listening: return "listening"
                case .speaking: return "speaking"
                case .processing: return "processing"
                case .gathered: return "copied"
                case .lurch: return "paste failed"
                case .collapse: return "error"
                }
            }

            /// Built from the production ladder, never from copied numbers: the model carries
            /// `layout`, and the drive is the one `MercuryRibbon` asks of the engine for it,
            /// so a collar state gets the collar's pose and length limit exactly as the panel
            /// would.
            func drive(on layout: RecordingOverlayLayout) -> MercurySimulation.Drive {
                let model = RecordingOverlayModel()
                model.update(layout: layout)
                switch self {
                case .warming:
                    model.update(.recording)
                    feed(model, MercurySpeechMeter.syllable)
                case .listening:
                    model.update(.recording)
                    model.updateCaptureLive(true)
                    feed(model, MercurySpeechMeter.quietRoom)
                case .speaking:
                    model.update(.recording)
                    model.updateCaptureLive(true)
                    feed(model, MercurySpeechMeter.syllable)
                case .processing:
                    model.update(.transcribing)
                case .gathered:
                    latch(model, .copiedOnly(reason: "target_terminal"))
                case .lurch:
                    latch(model, .insertFailed(reason: "no focused element"))
                case .collapse:
                    latch(model, .error(.inferenceFailed))
                }
                return .target(for: model, reduceMotion: false)
            }

            private func feed(_ model: RecordingOverlayModel, _ levels: [Float]) {
                for level in levels { model.record(level) }
            }

            private func latch(_ model: RecordingOverlayModel, _ state: SessionState) {
                model.update(state)
                if let outcome = RecordingOverlayOutcome(state: state) {
                    model.present(outcome)
                }
            }
        }

        /// What the island is floating over. The body is transparent mercury, so what it
        /// is composited against is half of whether it reads.
        private enum Ground: CaseIterable {
            case dark
            case light
            case mid
            case text

            var title: String {
                switch self {
                case .dark: return "near-black"
                case .light: return "near-white"
                case .mid: return "mid-grey"
                case .text: return "dense text"
                }
            }

            /// The column over bodies laid out on `layout`. A collar's cell makes a desk of the ground,
            /// the window under a menu bar.
            func title(on layout: RecordingOverlayLayout) -> String {
                guard layout.kind == .collar else { return title }
                switch self {
                case .dark: return "light bar, dark window"
                case .light: return "dark bar, light window"
                case .mid: return "clear bar"
                case .text: return "full screen"
                }
            }

            /// The menu bar over this ground, `nil` where the ground shows through it. A full-screen
            /// app leaves the strip beside the notch black.
            private var menuBar: (fill: CGFloat, titles: CGFloat?)? {
                switch self {
                case .dark: return (0.93, 0.12)
                case .light: return (0.13, 0.92)
                case .mid: return nil
                case .text: return (0, nil)
                }
            }

            /// The menu bar's strip across the top of a collar's cell, with menu titles on one side
            /// of the notch and status items on the other, where macOS lays them out closest to it.
            func drawMenuBar(_ context: CGContext, band: CGRect, housing: CGRect) {
                guard let menuBar else { return }
                context.setFillColor(gray: menuBar.fill, alpha: 1)
                context.fill(band)
                guard let white = menuBar.titles else { return }
                let graphics = NSGraphicsContext(cgContext: context, flipped: false)
                NSGraphicsContext.saveGraphicsState()
                NSGraphicsContext.current = graphics
                let attributes: [NSAttributedString.Key: Any] = [
                    .font: NSFont.systemFont(ofSize: 13),
                    .foregroundColor: NSColor(white: white, alpha: 1),
                ]
                let menu = NSAttributedString(string: "Help", attributes: attributes)
                menu.draw(at: CGPoint(x: housing.minX - 14 - menu.size().width, y: band.midY - 8))
                NSAttributedString(string: "98%", attributes: attributes)
                    .draw(at: CGPoint(x: housing.maxX + 14, y: band.midY - 8))
                NSGraphicsContext.restoreGraphicsState()
            }

            func fill(_ context: CGContext, rect: CGRect) {
                switch self {
                case .dark:
                    context.setFillColor(gray: 0.075, alpha: 1)
                    context.fill(rect)
                case .light:
                    context.setFillColor(gray: 0.95, alpha: 1)
                    context.fill(rect)
                case .mid:
                    context.setFillColor(gray: 0.45, alpha: 1)
                    context.fill(rect)
                case .text:
                    context.setFillColor(gray: 0.11, alpha: 1)
                    context.fill(rect)
                    drawText(context, rect: rect)
                }
            }

            /// A stand-in for the editor and terminal windows the island actually floats
            /// over: high-frequency light-on-dark detail, which is the hardest ground for
            /// a silhouette to survive.
            private func drawText(_ context: CGContext, rect: CGRect) {
                let font = NSFont.monospacedSystemFont(ofSize: 8, weight: .regular)
                let attributes: [NSAttributedString.Key: Any] = [
                    .font: font,
                    .foregroundColor: NSColor(white: 0.62, alpha: 1),
                ]
                let line = String(repeating: "let mercury = field.value(at: point) ", count: 6)
                let graphics = NSGraphicsContext(cgContext: context, flipped: false)
                NSGraphicsContext.saveGraphicsState()
                NSGraphicsContext.current = graphics
                var vertical = rect.maxY - 11
                while vertical > rect.minY {
                    NSAttributedString(string: line, attributes: attributes)
                        .draw(at: CGPoint(x: rect.minX + 4, y: vertical))
                    vertical -= 11
                }
                NSGraphicsContext.restoreGraphicsState()
            }
        }

        // MARK: - Layout

        private struct Cell {
            var ground: Ground
            var body: CGImage?
        }

        private struct Row {
            var title: String
            var cells: [Cell]
        }

        private struct Sheet {
            var name: String
            var columns: [String]
            var rows: [Row]
            /// What every cell's body is laid out on. Its canvas sets the cell, and a collar's
            /// cells also carry the hardware the collar is worn on.
            var layout: RecordingOverlayLayout = .island
            /// Pixels per ``MercurySheet/scale`` pixel: 2 draws a cell twice as large.
            var zoom: CGFloat = 1
        }

        private static let labelWidth: CGFloat = 110
        private static let headerHeight: CGFloat = 18
        /// Ground around the canvas in each cell: the island's 196×34 canvas in a 216×56 cell. A
        /// collar's cell also shows the menu bar beside the notch.
        private static func cellMargin(for layout: RecordingOverlayLayout) -> CGSize {
            layout.kind == .collar ? CGSize(width: 60, height: 22) : CGSize(width: 20, height: 22)
        }
        private static let scale: CGFloat = 2

        private static func compose(_ sheet: Sheet) -> CGImage? {
            let canvasSize = sheet.layout.canvasRect.size
            let margin = cellMargin(for: sheet.layout)
            let cellSize = CGSize(width: canvasSize.width + margin.width, height: canvasSize.height + margin.height)
            let scale = Self.scale * sheet.zoom
            let width = labelWidth + cellSize.width * CGFloat(sheet.columns.count)
            let height = headerHeight + cellSize.height * CGFloat(sheet.rows.count)
            guard
                let context = CGContext(
                    data: nil,
                    width: Int(width * scale),
                    height: Int(height * scale),
                    bitsPerComponent: 8,
                    bytesPerRow: 0,
                    space: CGColorSpaceCreateDeviceRGB(),
                    bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
                )
            else { return nil }
            context.scaleBy(x: scale, y: scale)
            // The panel's layer magnifies a hazed collar's one pixel per point linearly.
            context.interpolationQuality = .low
            context.setFillColor(gray: 0.02, alpha: 1)
            context.fill(CGRect(x: 0, y: 0, width: width, height: height))

            for (column, title) in sheet.columns.enumerated() {
                label(
                    title,
                    in: context,
                    at: CGPoint(x: labelWidth + CGFloat(column) * cellSize.width + 8, y: height - 13),
                    white: 0.75
                )
            }

            for (index, row) in sheet.rows.enumerated() {
                let top = height - headerHeight - CGFloat(index + 1) * cellSize.height
                label(
                    row.title,
                    in: context,
                    at: CGPoint(x: 8, y: top + cellSize.height / 2 - 5),
                    white: 0.62
                )
                for (column, cell) in row.cells.enumerated() {
                    let frame = CGRect(
                        x: labelWidth + CGFloat(column) * cellSize.width,
                        y: top,
                        width: cellSize.width,
                        height: cellSize.height
                    )
                    let canvas = CGRect(
                        x: frame.midX - canvasSize.width / 2,
                        y: frame.midY - canvasSize.height / 2,
                        width: canvasSize.width,
                        height: canvasSize.height
                    )
                    context.saveGState()
                    context.clip(to: frame.insetBy(dx: 1, dy: 1))
                    cell.ground.fill(context, rect: frame)
                    let hardware = Hardware(under: sheet.layout, canvas: canvas)
                    if let hardware {
                        let band = CGRect(
                            x: frame.minX,
                            y: canvas.maxY - sheet.layout.bandHeight,
                            width: frame.width,
                            height: sheet.layout.bandHeight
                        )
                        cell.ground.drawMenuBar(context, band: band, housing: hardware.housing)
                    }
                    if let body = cell.body {
                        context.draw(body, in: canvas)
                    }
                    hardware?.draw(in: context, cell: frame)
                    context.restoreGState()
                }
            }
            return context.makeImage()
        }

        /// The hardware a collar is worn on, in its own black: the camera housing, which hangs from
        /// the screen's top edge, and the bezel above that edge.
        ///
        /// A screenshot never shows it, because the panel draws every pixel under it. This is the
        /// one a photograph of a 16-inch MacBook Pro's panel measured: 0.75 pt narrower on each side
        /// than macOS reports and 0.6 pt shallower, turned through 9 pt corners, and flared into the
        /// bezel through 5.5 pt ones.
        ///
        /// A composite like the ground, never part of the render, and laid over the body, as the
        /// hardware is: it hides whatever the body draws under it, and it leaves in sight whatever a
        /// body too small for it fails to cover.
        private struct Hardware {
            private static let sideInset: CGFloat = 0.75
            private static let bottomInset: CGFloat = 0.6
            private static let corner: CGFloat = 9
            private static let flare: CGFloat = 5.5

            /// Up to the screen's top edge.
            let housing: CGRect

            /// Nil on the island, which is worn on nothing.
            init?(under layout: RecordingOverlayLayout, canvas: CGRect) {
                guard layout.kind == .collar else { return nil }
                // The status element hangs directly under the reported housing, exactly as wide.
                let reported = layout.statusRect
                let depth = reported.minY - Self.bottomInset
                housing = CGRect(
                    x: canvas.midX - reported.width / 2 + Self.sideInset,
                    y: canvas.maxY - depth,
                    width: reported.width - 2 * Self.sideInset,
                    height: depth
                )
            }

            func draw(in context: CGContext, cell: CGRect) {
                let (left, right, bottom, top) = (housing.minX, housing.maxX, housing.minY, housing.maxY)
                let path = CGMutablePath()
                path.move(to: CGPoint(x: left - Self.flare, y: top))
                path.addArc(
                    tangent1End: CGPoint(x: left, y: top), tangent2End: CGPoint(x: left, y: bottom),
                    radius: Self.flare)
                path.addArc(
                    tangent1End: CGPoint(x: left, y: bottom), tangent2End: CGPoint(x: right, y: bottom),
                    radius: Self.corner)
                path.addArc(
                    tangent1End: CGPoint(x: right, y: bottom), tangent2End: CGPoint(x: right, y: top),
                    radius: Self.corner)
                path.addArc(
                    tangent1End: CGPoint(x: right, y: top), tangent2End: CGPoint(x: right + Self.flare, y: top),
                    radius: Self.flare)
                path.closeSubpath()
                context.setFillColor(gray: 0, alpha: 1)
                context.addPath(path)
                context.fillPath()
                context.fill(CGRect(x: cell.minX, y: top, width: cell.width, height: cell.maxY - top))
            }
        }

        /// Prints how far past the hardware each pose shows, beside the notch halfway down its wall
        /// and under its middle, in points: how much larger the notch looks. Black is the solid
        /// extension of the hardware itself, half is the silhouette, and haze is the last trace.
        private static func reportOverhang(on layout: RecordingOverlayLayout) {
            let canvas = layout.canvasRect
            guard let housing = Hardware(under: layout, canvas: canvas)?.housing else { return }
            for pose in [Pose.warming, .listening, .speaking, .processing] {
                guard let image = body(pose: pose, layout: layout), let data = image.dataProvider?.data as Data? else {
                    continue
                }
                let density = CGFloat(image.width) / canvas.width
                /// The farthest `distance` along a ray from the hardware whose pixel passes `test`.
                func reach(_ point: (CGFloat) -> CGPoint, _ test: (_ alpha: Int, _ brightest: Int) -> Bool) -> String {
                    var farthest: CGFloat = 0
                    for step in 1...160 {
                        let distance = CGFloat(step) / 4
                        let at = point(distance)
                        let column = Int(at.x * density)
                        let row = Int(at.y * density)
                        guard column >= 0, column < image.width, row >= 0, row < image.height else { break }
                        let index = row * image.bytesPerRow + column * 4
                        let brightest = Int(data[index..<index + 3].max() ?? 0)
                        guard test(Int(data[index + 3]), brightest) else { break }
                        farthest = distance
                    }
                    return String(format: "%.1f", farthest)
                }
                let depth = canvas.maxY - housing.minY
                let rays: [(String, (CGFloat) -> CGPoint)] = [
                    ("beside", { CGPoint(x: housing.minX - $0, y: depth / 2) }),
                    ("below", { CGPoint(x: canvas.midX, y: depth + $0) }),
                ]
                let readings = rays.map { name, ray in
                    "\(name) black=\(reach(ray) { $0 > 242 && $1 < 32 })"
                        + " half=\(reach(ray) { alpha, _ in alpha >= 128 })"
                        + " haze=\(reach(ray) { alpha, _ in alpha > 5 })"
                }
                print("mercury-sheet: \(pose.title) \(readings.joined(separator: " | ")) pt")
            }
        }

        private static func label(_ text: String, in context: CGContext, at point: CGPoint, white: CGFloat) {
            let graphics = NSGraphicsContext(cgContext: context, flipped: false)
            NSGraphicsContext.saveGraphicsState()
            NSGraphicsContext.current = graphics
            NSAttributedString(
                string: text,
                attributes: [
                    .font: NSFont.monospacedSystemFont(ofSize: 9, weight: .medium),
                    .foregroundColor: NSColor(white: white, alpha: 1),
                ]
            ).draw(at: point)
            NSGraphicsContext.restoreGraphicsState()
        }

        private static func write(_ image: CGImage, to url: URL) -> Bool {
            guard
                let destination = CGImageDestinationCreateWithURL(
                    url as CFURL,
                    UTType.png.identifier as CFString,
                    1,
                    nil
                )
            else { return false }
            CGImageDestinationAddImage(destination, image, nil)
            return CGImageDestinationFinalize(destination)
        }

        private static func format(_ value: Double) -> String {
            String(format: "%.4f", value)
        }
    }

#endif
