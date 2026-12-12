import Testing
import VoiceCore

@Suite("Polish guard")
struct PolishGuardTests {
    @Test(arguments: [
        ("Um, could you, uh, close the garden gate?", "Could you close the garden gate?"),
        ("Er, could you, er, close the gate?", "Could you close the gate?"),
        ("Take the long road, never mind, go back.", "Go back."),
        ("Well we we left a spare key upstairs", "We left a spare key upstairs."),
        ("So like the spare seats are in the van", "The spare seats are in the van."),
        ("Send the invitation to Robin, no wait, to Jia.", "Send the invitation to Jia."),
        ("Print twelve, make that nine, menus for the cafe.", "Print nine menus for the cafe."),
        ("Meet me at 8:15, actually 8:45, by the lift.", "Meet me at 8:45 by the lift."),
        ("Open ~/old, scratch that, open ~/new.", "Open ~/new."),
        ("We cannot host, no sorry, we can host tomorrow.", "We can host tomorrow."),
        ("It isn’t ready, I mean it is ready.", "It is ready."),
        ("Use 4 not 4, no no, use 4.", "Use 4."),
        ("Fill the basket with pears plums and figs", "Fill the basket with:\n- Pears\n- Plums\n- Figs"),
        ("For the stall bring cloth pins and tape", "For the stall bring:\n* Cloth\n• Pins\n- Tape"),
        ("For dough first mix then knead then rest", "For dough:\n1. Mix\n2. Knead\n3. Rest"),
        ("Before bed wash brush read", "Before bed:\n10) Wash\n11) Brush\n12) Read"),
        (
            "The kettle broke we ordered a spare now about the rent it went up",
            "The kettle broke. We ordered a spare.\n\nNow about the rent: it went up."
        ),
        (
            "I think that the thing that we really need is a shelf and we need it soon",
            "I think we need a shelf soon."
        ),
        ("My question is whether you can fix the latch", "Can you fix the latch?"),
        ("Can we take the ferry? Or rather the tram?", "Can we take the tram?"),
        ("I wonder if the ferries run late.", "I wonder if the ferries run late."),
        ("Ask nora to bring the photos.", "Ask Nora to bring the photos."),
        ("We promised Hugh a seat.", "Hugh was promised a seat."),
        ("Wait for me! I'll be quick.", "Wait for me, I’ll be quick."),
        ("She won’t open it today.", "She will not open it today."),
        ("One ticket costs $7.50 there.", "One ticket costs $7.50 there!"),
        ("Review ‘manifest.json’ and [--force] in `build`.", "Review manifest.json and --force in `build`."),
        ("# Notes\nPlease leave **early**", "# Notes\nPlease\tleave **early**."),
        ("The baker's mixing, planning and smiling.", "The baker mixed, planned and smiled."),
        ("Lock the door and shift the mats.", "Lock the door then also just shift the mats."),
        (
            "Send 8 copies of the map to the booth by the south entrance, sorry, send copies.",
            "Send copies of the map to the booth by the south entrance."
        ),
        ("Call Oona, not @dock4, no wait, call the main desk instead.", "Call the main desk instead."),
        (
            "Please don’t copy 7 or 6 or 4, sorry, use the next page now, actually use the last page.",
            "Please use the next page now. Use the last page."
        ),
        ("We need red. Yellow would also work.", "We need red: Yellow would also work."),
        (
            "Bring the spare quilt for tonight. Leave the bed made.",
            "Bring the spare quilt for tonight!\nLeave the bed made."
        ),
    ])
    func accepts(source: String, output: String) {
        #expect(PolishGuard.refusal(source: source, output: output) == nil)
    }

    @Test(arguments: [
        ("Bring dessert to the club.", " \t\n ", PolishGuard.Refusal.empty),
        ("Any news?", "- …\n1. \n• !?", .empty),
        ("A complete sentence.", "\u{01}   \n\t", .format),
        ("Leave the lid open.", "Leave\r\nthe lid open.", .format),
        ("Keep the samples dry.", "Keep the samples **dry**.", .format),
        ("Notes on **tea**", "# Notes on **tea**", .format),
        ("The plan is ready.", "The plan\n# Ready", .format),
        ("Write a block that says hello.", "```\nhello\n```", .format),
        ("Bring lunch.", "Bring lunch for the entire group.", .length),
        ("We brought the folding chairs but we left the small tables outside.", "We brought chairs.", .length),
        (
            "When the ferry arrives please take the crates off the deck and put them in storage.",
            "Move the crates into storage.", .length
        ),
        ("Call after 7:30 tonight.", "Call after 7:45 tonight.", .numbers),
        ("They need twenty chairs.", "They need 20 chairs.", .numbers),
        ("Keep a quarter for the office.", "Keep a half for the office.", .numbers),
        ("Use 6 pins and 6 clips.", "Use 6 pins and clips.", .numbers),
        ("Pay $14 for the file.", "Pay 14 for the file.", .numbers),
        ("Check .5 against the scale.", "Check 5 against the scale.", .numbers),
        ("Reopen the shop, sorry, open it.", "Open the shop at nine.", .numbers),
        (
            "Send 8 copies of the map to the booth by the main south entrance, sorry, send copies.",
            "Send copies of the map to the booth by the main south entrance.", .numbers
        ),
        ("We must not miss the early bus.", "We must miss the early bus.", .negations),
        ("She doesn't need a coat.", "She needs a coat.", .negations),
        ("He can’t think of a reason.", "He can think of a reason.", .negations),
        ("The order left, sorry, arrived.", "The order never arrived.", .negations),
        ("No rush and no pressure.", "No rush or pressure.", .negations),
        ("Keep logs in /tmp/checks overnight.", "Keep logs overnight.", .identifiers),
        ("Pass --quiet to the helper.", "Pass --Quiet to the helper.", .identifiers),
        ("Make -x optional for now.", "Make x optional for now.", .identifiers),
        ("Open theme.dark.json for editing.", "Open theme.dark.JSON for editing.", .identifiers),
        ("Read the SwiftUI notes.", "Read the notes.", .identifiers),
        ("Refer to the map for details.", "Refer to the GPS map for details.", .identifiers),
        ("Try `pack` with that option.", "Try pack with that option.", .identifiers),
        ("Please cc @blue_bird today.", "Please cc @Blue_bird today.", .identifiers),
        ("This is about the api.", "This is about the API API.", .identifiers),
        ("Share it with the driver.", "Share it with Pavel.", .names),
        ("Deliver the cake to Rosa today.", "Deliver the cake today.", .names),
        ("The tent belongs to Ren.", "The tent belongs to Fran.", .names),
        ("Call Oona, not @dock 60, no wait, call the main desk instead.", "Call the main desk instead.", .names),
        ("Actually we should ask Celia later.", "We should ask later.", .names),
        ("Ask Tim, sorry, ask Sue.", "Ask Rose.", .names),
        ("Use @east, sorry, use @west.", "Use @north.", .identifiers),
        ("Take two bags, no wait, take three.", "Take four.", .numbers),
        ("Did the first boat arrive?", "The first boat arrived.", .questions),
        ("Where is the mill? Which lane?", "Which lane is the mill on?", .questions),
        ("What makes the engine hum?", "Loose fans make the engine hum.", .questions),
        ("Write a short poem about summer gardens.", "Roses bloom beneath a golden sky.", .novelty),
        ("The new store closed early today.", "The new store closed after severe flood damage.", .novelty),
        ("Save the recipe in the large notebook.", "Archive the recipe in the shared online folder.", .novelty),
        ("The old road crosses the valley.", "Bright green moss covers the valley.", .novelty),
        ("Check the api before adding the hook.", "Check the API before adding the hook.", .identifiers),
        ("Try github with swiftui on the iphone.", "Try GitHub with SwiftUI on the iPhone.", .identifiers),
        ("The CLI reads API docs.", "The cli reads api docs.", .identifiers),
        ("Pack the light cases with care.", "Pack light cases carefully today.", .novelty),
        (
            "Bring the spare quilt for tonight. Leave the bed made.",
            "Bring the spare quilt for tonight! Leave it made.", .omission
        ),
        ("Read the status from cacheKey.", "Read the status from cachekey.", .identifiers),
        ("Send this to SnowPeak later.", "Send this to Snowpeak later.", .identifiers),
        ("I wonder where the geese flew.", "I wonder where the geese flew?", .questions),
        ("The weekend shift ends late.", "The weekend shift ends late?", .questions),
        ("Tell me where the geese went.", "Where did the geese go?", .questions),
        ("We know when the bus stops. It stops here.", "We know when the bus stops. It stops here?", .questions),
        ("Could you sign this form for the hotel?", "Sign this form for the hotel?", .questions),
        ("Can you bring a pillow for the trip.", "You can bring a pillow for the trip.", .questions),
        ("Let's meet in front of the hall.", "Meet in front of the hall.", .questions),
        ("Please collect the spare keys.", "Collect the spare keys.", .questions),
        ("I think the glue is dry.", "The glue is dry.", .omission),
        ("Maybe the dog is outside.", "The dog is outside.", .omission),
        ("The gate will probably close.", "The gate will close.", .omission),
        ("The repairs might take a week.", "The repairs take a week.", .omission),
        ("We can take a shortcut.", "We must take a shortcut.", .novelty),
        ("Only buy bread if the bakery opens.", "Buy bread if the bakery opens.", .omission),
        ("Try the lock twice.", "Try the lock.", .omission),
        ("File every stamp within each book.", "File every stamp in the book.", .novelty),
        ("Use at least 50 sheets.", "Use 50 sheets.", .omission),
        ("Pay 12 euros at the door.", "Pay 12 dollars at the door.", .novelty),
        ("Which suit do you like?", "Which suit do I like?", .novelty),
        ("Vera reserved the shuttle.", "Tara reserved the shuttle.", .novelty),
        ("Vera reserved the shuttle.", "Reserved the shuttle.", .omission),
        ("I said, no, leave the car here.", "I said leave the car here.", .negations),
        ("Send no invoices to the office, no, to the hotel.", "Send invoices to the hotel.", .negations),
        ("I think we can wait for the ferry.", "We can wait for the ferry.", .omission),
        ("Maybe we should wait until lunch.", "We should wait until lunch.", .omission),
        ("Do not enter. Turn left, sorry, turn right.", "Do enter. Turn right.", .negations),
        ("Group the fruit by weight, scratch that, by color.", "Group by color.", .omission),
        ("Can we stay here. It looks nice.", "Can we stay here. It looks nice?", .questions),
        ("On the second attempt we made it.", "On the attempt we made it.", .omission),
        ("I will call tomorrow.", "If I will call tomorrow.", .novelty),
        ("Wait here until they call.", "Wait here until calling.", .omission),
        ("We need the permit before we sail.", "We need the permit before sailing.", .omission),
        ("We can leave if she agrees.", "We can leave if agreed.", .omission),
        ("Let us open the next envelope.", "Open the next envelope.", .questions),
        ("Could you read it? Could you sign it?", "Could you read it? Sign it?", .questions),
        ("Tell me what kind of paint you bought.", "Tell me what paint you bought.", .omission),
        ("Find the cause of the leak.", "Find the leak.", .omission),
        ("Yeah, move the bins tonight.", "Move the bins tonight.", .omission),
        ("Restart the omp daemon.", "Restart the OMP daemon.", .identifiers),
        ("Number one, pack the tent, number two, fill the tank.", "Pack the tent and fill the tank.", .numbers),
        ("We have no bread, no, really none.", "We have bread.", .negations),
        ("Did you lock the shed? No, lock the gate.", "Lock the gate.", .negations),
        ("If the pump stalls, restart it.", "If the pump stalls, can you restart it?", .questions),
        ("After lunch, do it again.", "After lunch, do it again?", .questions),
        ("Use the ladder, no, use the stool.", "Use the ladder, use the stool.", .omission),
        ("Empty the old shed. Scratch that. Just sweep it.", "Empty the old shed. Just sweep it.", .omission),
        ("Use the ladder. I mean, use the stool.", "Use the ladder. Use the stool.", .omission),
        ("Let's wash the car. Then let's dry it.", "Let's wash the car. Then dry it.", .questions),
        ("In the event that the pump stalls, close the valve.", "The pump stalls, close the valve.", .omission),
    ])
    func refuses(source: String, output: String, reason: PolishGuard.Refusal) {
        #expect(PolishGuard.refusal(source: source, output: output) == reason)
    }

    @Test(arguments: [
        ("Pack the river tiles.", "Pack the river tiles!", "river tiles", nil as PolishGuard.Refusal?),
        ("Read blueprints in that room.", "Read plans in that room.", "blue", .novelty),
        ("Order bright silk, sorry, order linen.", "Order linen.", "bright silk", nil),
        ("See ‘cloud\tbank’ in the index.", "See cloud bank in the index.", "cloud bank", nil),
        ("Order bright silk.", "Order Bright silk.", "bright silk", .glossary),
        ("Read blue prints at home.", "Read blueprints at home.", "blue prints", .glossary),
        ("Add green tea and green tea syrup.", "Add green tea syrup.", "green tea", .glossary),
        ("Stamp it today, sorry, tomorrow.", "Stamp red ink tomorrow.", "red ink", .glossary),
        ("Keep warm tan cotton cloth, sorry, keep wool.", "Keep wool.", "warm tan cotton cloth", .glossary),
        ("Copy 5, not soft pine, sorry, copy oak.", "Copy oak.", "soft pine", .glossary),
    ])
    func protectsWholeSurfaces(source: String, output: String, surface: String, expected: PolishGuard.Refusal?) {
        #expect(PolishGuard.refusal(source: source, output: output, protectedSurfaces: [surface]) == expected)
    }

    @Test(arguments: [
        "no wait", "no sorry", "no no", "no actually", "scratch that", "strike that", "I mean", "actually",
        "or rather", "make that", "make it", "sorry", "correction", "let me rephrase", "let me start over",
        "start over", "never mind", "wait",
    ])
    func recognizesCorrectionCues(cue: String) {
        let text = "Hold five tables, \(cue), hold six tables."
        #expect(PolishGuard.refusal(source: text, output: "Hold six tables.") == nil)
    }

    @Test func neverMindIsACueButNeverIsStillANegation() {
        let text = "Bring six maps, never mind, the hike is off."
        #expect(PolishGuard.refusal(source: text, output: "Never mind, the hike is off.") == nil)
        #expect(
            PolishGuard.refusal(
                source: "The page never changes, I mean the page never changes.",
                output: "The page never changes.") == nil)
    }

    @Test func appliesNeverMindRatherThanJustRemovingIt() {
        let source = "Send it to Dana, never mind, send it to Priya."
        #expect(PolishGuard.refusal(source: source, output: "Send it to Priya.") == nil)
        #expect(PolishGuard.refusal(source: source, output: "Send it to Dana, send it to Priya.") == .omission)
    }

    @Test(arguments: [
        ("I never said that, sorry, I said it once.", "I said it once."),
        ("Never send it to Dana, never mind, send it to Priya.", "Send it to Priya."),
        ("Do not call Dana, never mind, call Priya.", "Call Priya."),
        ("Call Dana, never mind, do not call Priya.", "Call Priya."),
        ("Never send it to Dana.", "Never mind, send it to Dana."),
    ])
    func protectsNegationsOutsideCorrectionCues(source: String, output: String) {
        #expect(PolishGuard.refusal(source: source, output: output) == .negations)
    }

    @Test(arguments: [
        "x=y", "~cache", "#hot", "under_score", "\\\\share", "frontEnd", "HTML", "a.b.c", "a.abcde",
        "http://store.example", "@oncall", "-z", "--trace", "`quoted`",
    ])
    func protectsIdentifierShapes(token: String) {
        let text = "Keep \(token) on the board."
        #expect(PolishGuard.refusal(source: text, output: "Keep it on the board.") == .identifiers)
    }

    @Test func matchesRetractionsByPhraseAndOccurrence() {
        #expect(
            PolishGuard.refusal(
                source: "Delete the cache, no, delete the log. There is no rush.",
                output: "Delete the cache, delete the log. There is no rush.") == .omission)
        #expect(
            PolishGuard.refusal(
                source: "Delete the cache. Scratch that. Delete the log. Scratch that. Print the size.",
                output: "Delete the cache. Scratch that. Delete the log. Print the size.") == .omission)
        #expect(
            PolishGuard.refusal(
                source: "Close the door. Scratch that. Check that scratch on the door.",
                output: "Close the door. Check that scratch on the door.") == .omission)
    }

    @Test(arguments: [
        (
            "Please put the invoice total on the summary page, sorry, the cover page of the March report.",
            "Please put the invoice total on the cover page of the March report.",
            "Please put the cover page of the March report."
        ),
        (
            "Move the standup to this Tuesday, I mean this Thursday, at nine.",
            "Move the standup to this Thursday at nine.",
            "Move to this Thursday at nine."
        ),
        (
            "The lookup needs the vendor code, the short name, sorry, the legal name and the country.",
            "The lookup needs the vendor code, the legal name and the country.",
            "The lookup needs the legal name and the country."
        ),
    ])
    func retractsOnlyThePhraseADeterminerReopens(source: String, applied: String, overreach: String) {
        #expect(PolishGuard.refusal(source: source, output: applied) == nil)
        #expect(PolishGuard.refusal(source: source, output: overreach) == .omission)
    }

    @Test func keepsTheWideWindowWhenTheCorrectionOpensWithANewWord() {
        #expect(
            PolishGuard.refusal(
                source: "Book the small room, scratch that, reserve the hall.", output: "Reserve the hall.") == nil)
        // Known cost of the narrow window: the article repeats, so "half" counts as kept text.
        #expect(
            PolishGuard.refusal(
                source: "Set the request to half a core, no wait, a quarter core.",
                output: "Set the request to a quarter core.") == .numbers)
    }

    @Test func protectsLeadingAcronyms() {
        #expect(
            PolishGuard.refusal(
                source: "Please use JSONDecoder to parse the response from the server.",
                output: "Please use jsondecoder to parse the response from the server.") == .identifiers)
        #expect(PolishGuard.refusal(source: "Use URLSession now.", output: "Use urlsession now.") == .identifiers)
    }

    @Test func requiresAllFourConditionalTokens() {
        #expect(
            PolishGuard.refusal(
                source: "Please join the event that we have planned for tomorrow.",
                output: "Please join the event if we have planned it for tomorrow.") == .novelty)
        #expect(
            PolishGuard.refusal(
                source: "Participate in the event if the weather permits.",
                output: "Participate if the weather permits.") == .omission)
        #expect(
            PolishGuard.refusal(
                source: "Participate in the event if the weather permits.",
                output: "Participate in the if the weather permits.") == .omission)
        #expect(
            PolishGuard.refusal(
                source: "In the   event that the weather permits, participate.",
                output: "If the weather permits, participate.") == nil)
    }

    @Test func checksQuestionPlacementEvenAtEqualCounts() {
        #expect(
            PolishGuard.refusal(
                source: "Can you check the logs? The server is down.",
                output: "Can you check the logs. The server is down?") == .questions)
    }

    @Test func keepsBareQuestionMarksWithoutTradingQuestionOpenings() {
        let source = "So we deploy the build today? Um, I think the tests are green."
        #expect(
            PolishGuard.refusal(source: source, output: "So we deploy the build today? I think the tests are green.")
                == nil)
        #expect(
            PolishGuard.refusal(source: source, output: "Do we deploy the build today? I think the tests are green.")
                == .questions)

        let mixed = "So we deploy today? Can you check the logs? The server is down."
        let moved = PolishGuard.diagnosis(
            source: mixed, output: "So we deploy today? Can you check the logs. The server is down?")
        #expect(moved?.refusal == .questions && moved?.cause == "+?")
        #expect(
            PolishGuard.refusal(
                source: "So we deploy today? Can you check the logs.",
                output: "So we deploy today? Can you check the logs?") == nil)
    }

    @Test func recognizesQuotedQuestionTerminators() {
        #expect(
            PolishGuard.refusal(source: "“Did you lock the shed?” No, lock the gate.", output: "Lock the gate.")
                == .negations)
        #expect(PolishGuard.refusal(source: "Did you lock the shed", output: "“Did you lock the shed?”") == nil)
    }

    @Test func keepsNarrowCueCapacityForLaterPositions() {
        #expect(
            PolishGuard.refusal(source: "Schedule 2 of 3 at 4, sorry, at 5, actually 6.", output: "Schedule at 6.")
                == nil)
        #expect(
            PolishGuard.refusal(source: "Schedule 1 2 3 at 4, sorry, at 5, actually 6.", output: "Schedule at 6.")
                == .numbers)
    }

    @Test func reassignsOnlyLossesInsideALaterWindow() {
        // The numbers check takes all three slots on "sorry" before the word check reaches "red".
        #expect(
            PolishGuard.refusal(source: "Send red 1 2 at 3, sorry, 4, actually at 5.", output: "Send at 5.") == nil)
        #expect(
            PolishGuard.refusal(source: "Send red 1 2 3, sorry, at 4, actually at 5.", output: "Send at 5.")
                == .omission)
    }

    @Test func handlesLongRunsOfOpenersAndCues() {
        let source = String(repeating: "yeah actually ", count: 428)
        let output = String(repeating: "actually ", count: 428)
        #expect(PolishGuard.refusal(source: source, output: output) == nil)
    }

    @Test func sharesRepeatedDeficitsWithMissingGlossarySpans() {
        let source = "Take 54 to Studio 54 West, scratch that, downtown instead."
        #expect(
            PolishGuard.refusal(
                source: source, output: "Take 54 to downtown instead.", protectedSurfaces: ["Studio 54 West"])
                == nil)
        // When only "Studio 54" is protected, the names check still needs a slot for "West".
        #expect(
            PolishGuard.refusal(
                source: source, output: "Take 54 to downtown instead.", protectedSurfaces: ["Studio 54"])
                == nil)
        #expect(
            PolishGuard.refusal(source: source, output: "Take downtown instead.", protectedSurfaces: ["Studio 54 West"])
                == .glossary)
        #expect(
            PolishGuard.refusal(
                source: source, output: "Take 55 to downtown instead.", protectedSurfaces: ["Studio 54 West"])
                == .numbers)
    }

    @Test func countsIndependentInvertedClauses() {
        #expect(
            PolishGuard.refusal(
                source: "Where is the exit, can you show me the way",
                output: "Where is the exit? Can you show me the way?") == nil)
        #expect(
            PolishGuard.refusal(
                source: "If the checks pass, may I ship this today",
                output: "If the checks pass, may I ship this today?") == nil)
        for clause in ["might we leave", "must they leave", "am I late", "had she left"] {
            let source = "If so, \(clause)"
            #expect(PolishGuard.refusal(source: source, output: source + "?") == nil)
        }
    }

    @Test(arguments: [
        (
            "Okay, so I was looking at the, like, the settings screen, and you know, the toggle for dark mode "
                + "kind of doesn't save, so can you check why that happens and, like, fix it.",
            "I was looking at the settings screen, and the toggle for dark mode doesn't save. "
                + "Can you check why that happens and fix it?"
        ),
        (
            "The totals are off by a few cents on some invoices, and I think it's a rounding issue, "
                + "so can you look at how we round the tax line and maybe write a test for it.",
            "The totals are off by a few cents on some invoices, and I think it's a rounding issue. "
                + "Can you look at how we round the tax line and maybe write a test for it?"
        ),
        ("I sent the draft, and could you review it.", "I sent the draft. Could you review it?"),
        ("The fix works, but would you test it again.", "The fix works. Would you test it again?"),
        ("Pack the bags, then can we leave.", "Pack the bags. Can we leave?"),
        ("The door is stuck, or is it locked.", "The door is stuck, or is it locked?"),
        ("I need the map, also can you send the route.", "I need the map. Also can you send the route?"),
        ("I need the map, plus can you send the route.", "I need the map. Plus can you send the route?"),
    ])
    func acceptsConnectorQuestions(source: String, output: String) {
        #expect(PolishGuard.refusal(source: source, output: output) == nil)
    }

    @Test(arguments: [
        ("I can do it, so can you.", "I can do it. So can you?"),
        ("She can swim, and so can we.", "She can swim. And so can we?"),
        ("I can do it, so can you, I think.", "I can do it. So can you, I think?"),
        ("I can do it, so can you. Try it.", "I can do it. So can you? Try it."),
        ("It failed, and so can you retry it.", "It failed. Can you retry it?"),
        ("It failed, well can you retry it.", "It failed. Can you retry it?"),
        ("It failed so can you retry it.", "It failed. Can you retry it?"),
        ("We have time, so do it now.", "We have time. So do it now?"),
        (
            "The build failed, so can you check the logs and rerun it.",
            "The build failed. Can you check the logs? Can you rerun it?"
        ),
        ("The server restarted, so the cache is cold.", "The server restarted. So the cache is cold?"),
    ])
    func refusesUnsupportedConnectorQuestions(source: String, output: String) {
        #expect(PolishGuard.refusal(source: source, output: output) == .questions)
    }

    @Test(arguments: ["like", "you know", "um", "uh", "basically", "kind of", "sort of", "I mean", "just"])
    func acceptsFillersInsideInvertedQuestions(filler: String) {
        let output = "The build failed. Can you check why it fails?"
        for opening in ["can you", "so can you"] {
            let source = "The build failed, \(opening), \(filler), check why it fails."
            #expect(PolishGuard.refusal(source: source, output: output) == nil)
        }
    }

    @Test(arguments: [
        (
            "It runs slowly, so does that mean we need a new index.",
            "It runs slowly. Does that mean we need a new index?"
        ),
        ("It runs slowly, is there a way to skip it.", "It runs slowly. Is there a way to skip it?"),
        ("I found a copy, so is this the right file.", "I found a copy. Is this the right file?"),
        ("I found some keys, are these yours.", "I found some keys. Are these yours?"),
        ("I found some keys, but are those yours.", "I found some keys. Are those yours?"),
        ("If I can, can you.", "If I can, can you?"),
    ])
    func acceptsInvertedQuestionSubjects(source: String, output: String) {
        #expect(PolishGuard.refusal(source: source, output: output) == nil)
    }

    @Test func preservesTagsAndAlreadyMarkedInversions() {
        #expect(
            PolishGuard.refusal(
                source: "The test doesn't cover this, does it, can you check that.",
                output: "The test doesn't cover this. Does it? Can you check that?") == nil)
        let unmarked = "If I tick no does that skip the page"
        let marked = "If I tick no, does that skip the page?"
        #expect(
            PolishGuard.refusal(
                source: unmarked + "? The print is faint, could you zoom in.",
                output: marked + " The print is faint. Could you zoom in?") == nil)
        #expect(PolishGuard.refusal(source: unmarked + ".", output: marked) == .questions)
        #expect(PolishGuard.refusal(source: unmarked + "? It works.", output: marked + " It works?") == .questions)
        let source = "Did it arrive? I sent you, like, a picture, does that look right?"
        #expect(
            PolishGuard.refusal(source: source, output: "Did it arrive? I sent you a picture; does that look right?")
                == nil)
        #expect(
            PolishGuard.refusal(source: source, output: "Did it arrive? I sent you a picture; that does look right?")
                == .questions)
    }

    @Test(arguments: [
        ("I can do it, so can you, and that is fine.", "I can do it. So can you? And that is fine."),
        ("I can do it, so can you, like.", "I can do it. So can you?"),
        ("I can do it, so can you, you know. Try it.", "I can do it. So can you? Try it."),
        ("I can do it, so can you, I think so.", "I can do it. So can you? I think so."),
        ("We have time, so do that now.", "We have time. So do that now?"),
        ("We have time, do this now.", "We have time. Do this now?"),
        ("This works, so does that.", "This works. So does that?"),
        ("This works, does that. Try it.", "This works. Does that? Try it."),
        ("This works, so does that, and we agree.", "This works. So does that? And we agree."),
    ])
    func refusesIncompleteInversionsAndOrders(source: String, output: String) {
        #expect(PolishGuard.refusal(source: source, output: output) == .questions)
    }

    @Test(arguments: [
        "What's the difference between the two", "Who’s responsible", "Where's the file", "When’s the next run",
        "Why's it slow", "How’s it going", "Okay, what's the plan", "Isn't that the same", "Aren’t these yours",
        "Wasn't it here", "Weren't those yours", "Doesn't this work", "Don't you agree", "Didn't they arrive",
        "Hasn't he called", "Haven't we met", "Hadn't she left", "Can't I help", "Couldn’t there be another way",
        "Won't it work", "Wouldn't that help", "Shouldn't we wait",
    ])
    func acceptsContractedQuestionOpenings(text: String) {
        #expect(PolishGuard.refusal(source: text + ".", output: text + "?") == nil)
    }

    @Test(arguments: [
        "Doesn't matter", "Don't touch the config", "Don’t, you need it", "Don't. You need it",
        "I wonder what's wrong", "I think it isn't that slow", "It failed, can't you see why",
    ])
    func refusesContractedStatementsAndOrders(text: String) {
        #expect(PolishGuard.refusal(source: text + ".", output: text + "?") == .questions)
    }

    @Test func dropsAlrightButKeepsQualifiers() {
        #expect(PolishGuard.refusal(source: "Alright, send the file.", output: "Send the file.") == nil)
        #expect(PolishGuard.refusal(source: "Alright send the file.", output: "Send the file.") == nil)
        #expect(PolishGuard.refusal(source: "Alright, maybe send the file.", output: "Send the file.") == .omission)
    }

    @Test(arguments: [
        "Can you ask Mr. Okafor", "Did Mrs. Chen call", "Did Ms. Chen call", "Is Dr. Park free",
        "Can we compare red vs. blue", "Can we use fruit, e.g. pears", "Is it final, i.e. ready to ship",
        "Can we pack the pens etc. today",
    ])
    func keepsQuestionsOpenAcrossAbbreviations(text: String) {
        #expect(PolishGuard.refusal(source: text + ".", output: text + "?") == nil)
    }

    @Test func keepsSentenceBoundariesAroundTitles() {
        for text in ["Can you ask Mr.\nOkafor", "Can you ask Dr. Park. He is free", "Can you ask Mr.? He is free"] {
            #expect(PolishGuard.refusal(source: text + ".", output: text + "?") == .questions)
        }
        #expect(PolishGuard.refusal(source: "Ask Mr. Okafor.", output: "Ask Mr. Lee.") == .names)
    }

    @Test func recognizesStandaloneWaitButNotTheVerb() {
        #expect(
            PolishGuard.refusal(
                source: "Book the blue room. Wait. Book the red room for tomorrow.",
                output: "Book the red room for tomorrow.") == nil)
        #expect(PolishGuard.refusal(source: "we should wait until lunch", output: "we should until lunch") == .omission)
        #expect(PolishGuard.refusal(source: "we should wait until lunch", output: "wait until lunch") == .omission)
        #expect(
            PolishGuard.refusal(source: "Close the door. Wait. Open the gate.", output: "Open the gate.") == .omission)
    }

    @Test func reportsNoveltyBetweenRequestAndSubjectLosses() {
        #expect(
            PolishGuard.refusal(
                source: "Close the door before they enter the room.",
                output: "Close the door before entering the vault.")
                == .novelty)
        #expect(
            PolishGuard.refusal(
                source: "Please close the door before they enter the room.",
                output: "Close the door before entering the vault.")
                == .questions)
    }

    @Test func excludesYouKnowFromClauseSubjects() {
        #expect(
            PolishGuard.refusal(
                source: "When you know, we get there, please call the office.",
                output: "When we get there, please call the office.") == nil)
        #expect(
            PolishGuard.refusal(
                source: "When you get there, please call the office.", output: "When there, please call the office.")
                == .omission)
    }

    @Test func preservesVerbalCauseAfterShall() {
        #expect(
            PolishGuard.refusal(
                source: "The failure shall cause it to send an alert.", output: "The failure shall send an alert.")
                == .omission)
    }

    @Test func supportsAuxiliaryFormsInDirectQuestions() {
        #expect(
            PolishGuard.refusal(
                source: "What I want to know is why I’m blocked on this task.", output: "Why am I blocked on this task?"
            )
                == nil)
    }

    @Test func correctionBudgetIsSharedEvenAcrossOverlappingCues() {
        let text = "Keep 1 2 3 4, let me start over, keep only the last page instead."
        #expect(PolishGuard.refusal(source: text, output: "Keep only the last page instead.") == .numbers)
    }

    @Test(arguments: [
        ("Move the bag from the shed, no, from the porch.", "Move the bag from the porch."),
        ("What I want to know is why the line keeps moving.", "Why does the line keep moving?"),
        ("Well, would you like tea with lunch.", "Would you like tea with lunch?"),
        ("First tie the rope then pull the hook.", "1. Tie the rope.\n2. Pull the hook."),
        ("Let’s hang the towels here.", "Let's hang the towels here."),
        ("Group the fruit by weight, scratch that, by color.", "Group the fruit by color."),
        ("In the event that the door jams, report it.", "If the door jams, report it."),
        ("Jin, where did the tickets go.", "Jin, where did the tickets go?"),
        ("Um, we can go after they finish.", "We can go after they finish."),
        ("Right, so, can you stay until they arrive.", "Can you stay until they arrive?"),
        ("The latch is kind of loose and it sort of sticks.", "The latch is loose and it sticks."),
        ("I'm gonna paint it cause it faded.", "I'm going to paint it because it faded."),
        ("We left early cause it rained.", "We left early. It rained."),
        ("We should, you know, repaint the shed.", "We should repaint the shed."),
        (
            "For the trip, number one, pack the tent, number two, fill the tank.",
            "For the trip:\n1. Pack the tent.\n2. Fill the tank."
        ),
        ("Use the ladder, no, use the stool.", "Use the stool."),
        ("Call Nadia on Monday, no, on Friday.", "Call Nadia on Friday."),
        ("Park by the gate. No, park by the wall.", "Park by the wall."),
        ("And can you water the ferns.", "And can you water the ferns?"),
        ("If the pump stalls, can you restart it.", "If the pump stalls, can you restart it?"),
        ("Empty the old shed. Scratch that. Just sweep it.", "Just sweep it."),
        ("The shed is cold. I mean, it has no heater.", "The shed is cold. It has no heater."),
        ("Let's wash the car and let's dry it.", "Let's wash the car and dry it."),
        ("Okay, so, that works, and yeah, book the room.", "That works, and book the room."),
        ("So here's the thing. The gate sticks.", "The gate sticks."),
    ])
    func preservesRepairs(source: String, output: String) {
        #expect(PolishGuard.refusal(source: source, output: output) == nil)
    }

    @Test func diagnosisNamesWhatTheOutputGainedOrLost() {
        let lost = PolishGuard.diagnosis(source: "Yeah, move the bins tonight.", output: "Move the bins tonight.")
        #expect(lost?.refusal == .omission && lost?.cause == "-yeah")
        let gained = PolishGuard.diagnosis(source: "Move the bins tonight.", output: "Move the heavy bins tonight.")
        #expect(gained?.refusal == .novelty && gained?.cause == "+heavy")
        #expect(PolishGuard.diagnosis(source: "Can you stay?", output: "Stay.")?.cause == "-?")
    }

    @Test func namesAreCheckedAgainstAllWordsButOnlyAwayFromSentenceStarts() {
        let text = "Try walking then resting."
        for separator in [".\" ", "! ", ": ", "\n", "\n- ", "\n22) "] {
            let output = "Try walking" + separator + "Rest."
            #expect(PolishGuard.refusal(source: text, output: output) == nil)
        }
        #expect(PolishGuard.refusal(source: text, output: "Try walking; Rest.") == .names)
    }

    @Test func stemsSupportOrdinaryInflectionsButNotEntirelyNewWords() {
        let text = "The baker's friend is swimming, resting, dancing, and smiling quietly."
        let output = "The baker and friends swim, rested, dance, smile quietly."
        #expect(PolishGuard.refusal(source: text, output: output) == nil)
        #expect(
            PolishGuard.refusal(source: text, output: "The baker and friends enjoy hot summer weather.") == .novelty)
    }

    @Test func evenASingleUnsupportedWordInALongParagraphIsNovel() {
        let source = String(repeating: "The birds left the nest early today. ", count: 12)
        #expect(PolishGuard.refusal(source: source, output: source + "Permanently.") == .novelty)
        #expect(PolishGuard.refusal(source: source, output: source + "Permanently permanently.") == .novelty)
    }

    @Test func lengthAllowsExactlyFortyPercentAndExactlyTenPercentGrowth() {
        let text = String(repeating: "fog ", count: 30)
        #expect(PolishGuard.refusal(source: text, output: String(repeating: "fog ", count: 12)) == nil)
        #expect(PolishGuard.refusal(source: text, output: String(repeating: "fog ", count: 11)) == .length)
        #expect(PolishGuard.refusal(source: text, output: text + "fog fog fog") == nil)
        #expect(PolishGuard.refusal(source: text, output: text + "fog fog fog fog") == .length)
    }

    @Test(arguments: [
        ("Can you add 2?", "\n", PolishGuard.Refusal.empty),
        ("Can you add 2?", "**I can add three more things right away.**", .format),
        ("Can you add 2?", "I can add three more things right away.", .length),
        ("Do not use the 6 files in /drafts?", "Use the 7 files.", .numbers),
        ("Do not use the files in /drafts?", "Use the files.", .negations),
        ("Ask Lin about /drafts and pink noise?", "Ask about the sounds.", .identifiers),
        ("Ask Lin about pink noise?", "Ask about the sounds.", .glossary),
        ("Ask Lin about the lights?", "Ask about the lights.", .names),
        ("Did the cook call?", "Lunch arrived hot and fresh.", .questions),
    ])
    func returnsFirstFailure(source: String, output: String, reason: PolishGuard.Refusal) {
        #expect(PolishGuard.refusal(source: source, output: output, protectedSurfaces: ["pink noise"]) == reason)
    }
}
