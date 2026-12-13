import Testing
import VoiceCore

@Suite("Polish repair")
struct PolishRepairTests {
    @Test(arguments: [
        // A lost phrase comes back on its own; the rewrite's other edits stay.
        (
            PolishGuard.Refusal.omission, "Um, could you water the ferns on the balcony and then lock the shed",
            "Could you water the ferns and then lock the shed?",
            "Could you water the ferns on the balcony and then lock the shed?"
        ),
        (
            .novelty, "So the bakery opens at nine. Uh, the café opens a bit later",
            "The bakery opens at nine. The café opens much later.",
            "The bakery opens at nine. Uh, the café opens a bit later."
        ),
        (
            .questions, "So the deck is basically done. Can you send me the slides before lunch",
            "The deck is done. Send me the slides before lunch.",
            "The deck is done. Can you send me the slides before lunch."
        ),
        (
            .names, "Tell the team that the parcel arrived. Um, the courier left it by the gate",
            "Tell Priya's team that the parcel arrived. The courier left it by the gate.",
            "Tell the team that the parcel arrived. The courier left it by the gate."
        ),
        (
            .numbers, "We need like twelve chairs. Um, the reading room opens at noon",
            "We need 12 chairs. The reading room opens at noon.",
            "We need like twelve chairs. The reading room opens at noon."
        ),
        (
            .identifiers, "Run the build with the verbose flag. Uh, then check config.yaml afterwards",
            "Run the build with --verbose. Then check config.yaml afterwards.",
            "Run the build with the verbose flag. Uh, then check config.yaml afterwards."
        ),
        // The lost negation returns to its place; the dropped opener stays dropped.
        (
            .negations, "So I don't think the gate needs a new lock. Um, the hinge is fine",
            "I think the gate needs a new lock. The hinge is fine.",
            "I don't think the gate needs a new lock. The hinge is fine."
        ),
    ])
    func revertsTheEditTheObjectionNames(
        refusal: PolishGuard.Refusal, source: String, candidate: String, expected: String
    ) throws {
        #expect(PolishGuard.refusal(source: source, output: candidate) == refusal)
        let repair = try #require(PolishRepair.repaired(source: source, output: candidate))
        #expect(repair.text == expected)
        #expect(repair.rounds == 1)
    }

    /// Both "ring the bell and then ring the bell" runs of the source match the candidate's first eight words.
    /// The earliest wins, as in difflib, so only the replaced "and" returns and the final period stays.
    @Test func alignsToTheEarliestOfEqualMatches() throws {
        let repair = try #require(
            PolishRepair.repaired(
                source: "ring the bell and then ring the bell and then ring the bell",
                output: "Ring the bell and then ring the bell gently then ring the bell."))
        #expect(repair.text == "Ring the bell and then ring the bell and then ring the bell.")
    }

    @Test func aSubstitutionTakesItsWholeSentenceBack() throws {
        let repair = try #require(
            PolishRepair.repaired(
                source: "So basically the kettle is broken today. We should um order a new kettle",
                output: "The kettle is cracked today. We should order a new kettle."))
        #expect(repair.text == "So basically the kettle is broken today. We should order a new kettle.")
    }

    @Test(arguments: [
        // Restoring the lost request would bring back the stutter "we should we should".
        ("I think we should we should rename the folder before lunch", "I think rename the folder before lunch."),
        // Restoring "first" would put a spoken ordinal in front of the first list marker.
        (
            "Tomorrow first buy milk, second call Dana, third book the hall.",
            "Tomorrow:\n- Buy milk\n- Call Dana\n- Book the hall"
        ),
    ])
    func declinesARestorationThatDoublesAPhraseOrAListOrdinal(source: String, candidate: String) {
        #expect(PolishGuard.refusal(source: source, output: candidate) != nil)
        #expect(PolishRepair.repaired(source: source, output: candidate) == nil)
    }

    @Test(arguments: [
        // The edit that holds "oven" also holds the marker of the next item: reverting it would leave
        // "- The tent," and then "The stove and the lantern" on a line without a marker.
        (
            "For the trip we need the tent, the stove and the lantern.",
            "For the trip we need:\n- The tent\n- The oven\n- The lantern"
        ),
        // An added word takes its whole line back, and the line's own marker with it.
        (
            "Tomorrow buy milk, call Dana and book the hall.",
            "Tomorrow:\n- Buy milk\n- Call Dana today\n- Book the hall"
        ),
        // A lost item would return as a lead-in on the line of the item before it: "- The tent, the stove and:".
        (
            "We need the tent, the stove and the lantern.",
            "We need:\n- The tent\n- The lantern"
        ),
    ])
    func declinesARevertThatWouldBreakAList(source: String, candidate: String) {
        #expect(PolishGuard.refusal(source: source, output: candidate) != nil)
        #expect(PolishRepair.repaired(source: source, output: candidate) == nil)
    }

    /// A lead-in the rewrite dropped in front of the list still returns: the line it joins is no list item.
    @Test func putsALeadInBackInFrontOfItsList() throws {
        let repair = try #require(
            PolishRepair.repaired(
                source: "For the trip pack the tent, the stove and the lantern.",
                output: "For the trip:\n- The tent\n- The stove\n- The lantern"))
        #expect(repair.text == "For the trip pack:\n- The tent\n- The stove\n- The lantern")
    }

    @Test(arguments: [
        (
            "For the long trip we need the tent, the stove and the lantern.",
            "For the short trip we need:\n- The tent\n- The stove\n- The lantern",
            "For the long trip we need:\n- The tent\n- The stove\n- The lantern", 1
        ),
        (
            "So the roof leaks near the chimney and the gutter is full of leaves. Um, anyway, about the garden, the "
                + "hedge needs cutting before the party.",
            "The roof leaks near the chimney, and the gutter is full of wet leaves.\n\nAbout the garden: the hedge "
                + "needs cutting before the party.",
            "So the roof leaks near the chimney, and the gutter is full of leaves.\n\nUm, anyway, about the garden: "
                + "the hedge needs cutting before the party.", 2
        ),
    ])
    func keepsListMarkersAndParagraphBreaks(source: String, candidate: String, expected: String, rounds: Int) throws {
        let repair = try #require(PolishRepair.repaired(source: source, output: candidate))
        #expect(repair.text == expected)
        #expect(repair.rounds == rounds)
    }

    @Test func stopsAfterFourReverts() throws {
        let sentences = [
            ("The red van is parked outside.", "The rose van is parked outside."),
            ("The blue tent is packed.", "The navy tent is packed."),
            ("The green kettle is full.", "The lime kettle is full."),
            ("The yellow lamp is lit.", "The gold lamp is lit."),
            ("The white door is shut.", "The cream door is shut."),
        ]
        func pair(_ count: Int) -> (source: String, candidate: String) {
            let chosen = sentences.prefix(count)
            return (
                (["Uh, we start at nine."] + chosen.map(\.0)).joined(separator: " "),
                (["We start at nine."] + chosen.map(\.1)).joined(separator: " ")
            )
        }
        let four = pair(4)
        let repair = try #require(PolishRepair.repaired(source: four.source, output: four.candidate))
        #expect(repair.rounds == PolishRepair.maximumRounds)
        #expect(repair.text == "We start at nine. " + sentences.prefix(4).map(\.0).joined(separator: " "))
        let five = pair(5)
        #expect(PolishGuard.refusal(source: five.source, output: five.candidate) == .novelty)
        #expect(PolishRepair.repaired(source: five.source, output: five.candidate) == nil)
    }

    @Test(arguments: [
        // Accepted as it is: nothing to repair.
        ("Um, the bus leaves at ten from the north gate", "The bus leaves at ten from the north gate.", []),
        // A length refusal names no word.
        ("Okay so the kettle is broken and we should order a new one today", "The kettle is broken.", []),
        // A glossary refusal names no word either.
        ("Book the quiet room for Friday, um, before noon", "Book the room for Friday before noon.", ["quiet room"]),
        // The only revert gives back the source's own words.
        (
            "So the kettle is broken and we should order a new one",
            "So the kettle is cracked and we should order a new one", []
        ),
    ])
    func nilWhenNothingCanBeRepaired(source: String, candidate: String, surfaces: [String]) {
        #expect(PolishRepair.repaired(source: source, output: candidate, protectedSurfaces: surfaces) == nil)
    }

    /// Mutated candidates, some with a protected surface: whatever comes back is a text the guard accepts with
    /// those surfaces and whose words differ from the source's.
    @Test func neverReturnsATextTheGuardRefuses() {
        let pairs = [
            ("Um, could you water the ferns on the balcony and then lock the shed", "Could you water the ferns."),
            (
                "So the bakery opens at nine. Uh, the café opens a bit later",
                "The bakery opens at nine. The café opens."
            ),
            ("We need like twelve chairs. Um, the reading room opens at noon", "We need 12 chairs. The room opens."),
            ("So I don't think the gate needs a new lock. Um, the hinge is fine", "I think the gate needs a lock."),
            ("For the long trip we need the tent, the stove and the lantern.", "We need:\n- The tent\n- The stove"),
            (
                "Book the quiet room for Friday, um, before noon. Tell Dana",
                "Book the quiet room for Friday. Tell Dana."
            ),
        ]
        let pool = ["Robin", "7", "never", "not", "--force", "notes.json", "quickly", "please", "you", "first", "?"]
        var random = SplitMix(seed: 7)
        var repairs = 0
        for index in 0..<48 {
            let (source, start) = pairs[index % pairs.count]
            var words = start.split(separator: " ", omittingEmptySubsequences: false).map(String.init)
            for _ in 0...random.next(below: 3) {
                let at = random.next(below: words.count)
                switch random.next(below: 6) {
                case 0 where words.count > 1: words.remove(at: at)
                case 1: words.insert(pool[random.next(below: pool.count)], at: at)
                case 2: words[at] = pool[random.next(below: pool.count)]
                case 3: words[at] = words[at].uppercased()
                case 4: words[at] += [".", ",", "?", ":"][random.next(below: 4)]
                default: words.insert("\n-", at: at)
                }
            }
            let candidate = words.joined(separator: " ")
            let surfaces = index % 3 == 0 ? ["quiet room"] : index % 3 == 1 ? ["Dana"] : []
            guard let repair = PolishRepair.repaired(source: source, output: candidate, protectedSurfaces: surfaces)
            else { continue }
            repairs += 1
            #expect(PolishGuard.refusal(source: source, output: candidate, protectedSurfaces: surfaces) != nil)
            #expect(PolishGuard.refusal(source: source, output: repair.text, protectedSurfaces: surfaces) == nil)
            #expect(repair.text.split(whereSeparator: \.isWhitespace) != source.split(whereSeparator: \.isWhitespace))
            #expect((1...PolishRepair.maximumRounds).contains(repair.rounds))
        }
        #expect(repairs >= 8)
    }
}

/// A seeded generator, so the mutations are the same on every run.
private struct SplitMix {
    var state: UInt64

    init(seed: UInt64) { state = seed }

    mutating func next(below bound: Int) -> Int {
        state &+= 0x9E37_79B9_7F4A_7C15
        var z = state
        z = (z ^ (z >> 30)) &* 0xBF58_476D_1CE4_E5B9
        z = (z ^ (z >> 27)) &* 0x94D0_49BB_1331_11EB
        return Int((z ^ (z >> 31)) % UInt64(bound))
    }
}
