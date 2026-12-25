import Testing

@testable import VoiceCore

@Suite("Literal composition")
struct LiteralCompositionTests {
    @Test func composesSpelledAndLetterByLetterText() {
        #expect(LiteralComposition.apply("spell that k u b e") == "kube")
        #expect(LiteralComposition.apply("letter-by-letter S w i f t U I") == "SwiftUI")
        #expect(LiteralComposition.apply("letter by letter v o i c e") == "voice")
    }

    @Test func emitsLiteralText() {
        #expect(LiteralComposition.apply("literal kubectl") == "kubectl")
        #expect(LiteralComposition.apply("run literal xcode") == "run xcode")
    }

    @Test func composesSnakeCase() {
        #expect(LiteralComposition.apply("snake case Hello World") == "hello_world")
        #expect(LiteralComposition.apply("use snake case Voice Capture") == "use voice_capture")
    }

    @Test func composesCamelCase() {
        #expect(LiteralComposition.apply("camel case hello WORLD") == "helloWorld")
        #expect(LiteralComposition.apply("use camel case voice capture") == "use voiceCapture")
    }

    @Test func uppercasesOnlyTheNextToken() {
        #expect(LiteralComposition.apply("capital n s pasteboard") == "N s pasteboard")
        #expect(LiteralComposition.apply("say uppercase swift now") == "say SWIFT now")
    }

    @Test func composesSpokenSymbolsWithinTokens() {
        #expect(LiteralComposition.apply("dash dash verbose") == "--verbose")
        #expect(LiteralComposition.apply("well dash known") == "well-known")
        #expect(LiteralComposition.apply("example dot com") == "example.com")
        #expect(LiteralComposition.apply("voice underscore core") == "voice_core")
    }

    /// Each word here is the noun or the verb, not the symbol.
    @Test(arguments: [
        "there is a dot next to the name",
        "draw a red dot next to it",
        "the laser sight has a red dot sight mount",
        "compute the dot product of both rows",
        "use dot product attention here",
        "white villages dot the coast",
        "connect dot to dot pictures",
        "add a dash of salt",
        "kids dash across the road",
        "put a dash between them",
        "my dash cam died",
        "the first one dash the red one",
        "these findings underscore the risk",
        "it does, however, underscore Jack's point",
        "type an underscore here",
        "the DOT rules changed",
        "we met Adam Dash there",
        "Dot McNab wrote it",
    ])
    func leavesSymbolNamesInProse(_ sentence: String) {
        #expect(LiteralComposition.apply(sentence) == sentence)
    }

    @Test(arguments: [
        ("open the kubernetes dot yaml file", "open the kubernetes.yaml file"),
        ("save the requirements dot text file", "save the requirements.text file"),
        ("go to start dot example dot org slash docs", "go to start.example.org slash docs"),
        ("call self dot name", "call self.name"),
        ("next dot js or iterator dot next", "next.js or iterator.next"),
        ("message me at t dot me slash foo", "message me at t.me slash foo"),
        ("visit www dot my dot org", "visit www.my.org"),
        ("set 10 dot 42 dot 0 dot 1", "set 10.42.0.1"),
        ("version two dot five", "version two.five"),
        ("Dot net and dot slash", ".net and dot slash"),
        ("sort by created underscore at and is underscore valid", "sort by created_at and is_valid"),
        ("call to underscore csv", "call to_csv"),
        ("the well dash known state dash of dash the dash art trick", "the well-known state-of-the-art trick"),
        ("an up dash to dash date list", "an up-to-date list"),
        ("a T dash shirt for zone dash C I think", "a T-shirt for zone-C I think"),
        ("cd dot dot slash src", "cd.. slash src"),
        ("define underscore underscore init underscore underscore", "define__init__"),
    ])
    func joinsSymbolsBetweenNames(spoken: String, written: String) {
        #expect(LiteralComposition.apply(spoken) == written)
    }

    /// An article, a preposition or another symbol's name takes no part in the code after the symbol.
    @Test(arguments: [
        ("use the dot json file", "use the .json file"),
        ("pass it with dash v please", "pass it with -v please"),
        ("the dash capital P option", "the -P option"),
        ("run it with dash dash all", "run it with --all"),
        ("the dash dash no verify flag", "the --no verify flag"),
        ("open slash dot env", "open slash .env"),
        ("slash underscore underscore tests underscore underscore slash", "slash __tests__ slash"),
    ])
    func attachesASymbolToTheCodeAfterIt(spoken: String, written: String) {
        #expect(LiteralComposition.apply(spoken) == written)
    }

    /// Joining only the characters beside the symbol would tear a code that is read out.
    @Test(arguments: [
        "room B dash two one four",
        "S K U dash O L V dash four eight",
        "one nine two dot one six eight dot one dot one",
        "case eighteen dash five two five",
        "open run dash twenty six dot csv",
        "add double dash plan",
    ])
    func leavesCodesReadOutAsSpoken(_ code: String) {
        #expect(LiteralComposition.apply(code) == code)
    }

    @Test func joinsWholeWordsBesideACodeReadOut() {
        #expect(LiteralComposition.apply("T H U B dot com") == "T H U B.com")
        #expect(LiteralComposition.apply("img underscore bip underscore F M P four") == "img_bip_F M P four")
    }

    @Test(arguments: [
        "Oslo is the capital of Norway",
        "they raised venture capital a week ago",
        "the capital expenditure and new capital budgets",
        "Capital One is a bank",
        "we don't take Capital One",
        "spelled with a capital N, okay",
        "print it in capital letters",
        "use uppercase letters and uppercase or lowercase",
        "make the title uppercase",
    ])
    func leavesCapitalInProse(_ sentence: String) {
        #expect(LiteralComposition.apply(sentence) == sentence)
    }

    @Test func raisesLettersAndCodes() {
        #expect(LiteralComposition.apply("room capital B") == "room B")
        #expect(LiteralComposition.apply("capital l capital o capital c") == "L O C")
        #expect(LiteralComposition.apply("plan capital a, then capital i.") == "plan A, then I.")
        #expect(LiteralComposition.apply("create a capital n s window") == "create a N s window")
        #expect(LiteralComposition.apply("ticket capital r2d2") == "ticket R2D2")
        #expect(LiteralComposition.apply("dash capital P here") == "-P here")
    }

    @Test func literalStillEmitsTheSymbol() {
        #expect(LiteralComposition.apply("a literal dash of") == "a - of")
        #expect(LiteralComposition.apply("literal dot") == ".")
    }

    @Test func composesOperatorsInsideSpelledText() {
        #expect(LiteralComposition.apply("spell that v one dot two dash beta") == "vone.two-beta")
        #expect(LiteralComposition.apply("spell that capital n s pasteboard") == "Nspasteboard")
    }

    @Test(arguments: [
        "This is an ordinary sentence.",
        "  Preserve repeated   spaces and newlines.\n",
        "NSPasteboard already has exact orthography.",
        "foo_bar --verbose version.2",
    ])
    func leavesOrdinaryTranscriptsExactlyUntouched(_ transcript: String) {
        #expect(LiteralComposition.apply(transcript) == transcript)
    }

    @Test func neverAltersWordsThatOnlyContainOperatorNames() {
        let transcript = "The dashboard camelcase snake_case dash_dot foo.dot dotted capitalization is literalism."
        #expect(LiteralComposition.apply(transcript) == transcript)
    }

    @Test(arguments: [
        "snake case Voice Core",
        "camel case voice core",
        "spell that v dot one",
        "dash dash verbose",
        "a dot next to the dot json file",
        "room B dash two one four",
    ])
    func isIdempotentAfterComposition(_ command: String) {
        let composed = LiteralComposition.apply(command)
        #expect(LiteralComposition.apply(composed) == composed)
    }
}
