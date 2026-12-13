import Foundation

/// Checks a proposed rewrite against the deterministic text, without consulting a model.
public enum PolishGuard: Sendable {
    /// The first failed check, in evaluation order. Raw values are part of the History format.
    public enum Refusal: String, Codable, Equatable, Sendable, CaseIterable {
        case empty, format, length, numbers, negations, identifiers, glossary, names, questions, novelty, omission
    }

    /// Returns nil when `output` may replace `source`. Protected surfaces are case-sensitive token sequences.
    public static func refusal(source: String, output: String, protectedSurfaces: [String] = []) -> Refusal? {
        diagnosis(source: source, output: output, protectedSurfaces: protectedSurfaces)?.refusal
    }

    /// The refusal with what triggered it: `+` marks output the source does not support, `-` source the output
    /// lost. `PolishRepair` reverts what it names, and offline calibration reads it; the app stores only the refusal.
    package static func diagnosis(
        source: String, output: String, protectedSurfaces: [String] = []
    ) -> (refusal: Refusal, cause: String?)? {
        var after = tokens(in: output)
        guard !after.isEmpty else { return (.empty, nil) }
        if invalidFormat(source: source, output: output) { return (.format, nil) }
        if source == output { return nil }

        var before = tokens(in: source)
        let ws = before.count
        let wo = after.count
        if wo > ws + max(2, ws / 10) { return (.length, "+") }
        if ws >= 12 && wo * 10 < ws * 4 { return (.length, "-") }

        let cues = markCues(in: &before)
        let outputCues = markCues(in: &after)
        let numbered = output.hasPrefix("1. ") || output.contains("\n1. ")
        if numbered { markEnumerators(in: &before) }
        var excuses = Excuses(cues)
        if let loss = countedLoss(before, after, &excuses, order: before.indices) { return loss }

        guard preservesGlossary(protectedSurfaces, before, &after, cues, &excuses) else { return (.glossary, nil) }

        let sourceWords = Set(before.lazy.map(\.folded))
        if let gained = after.first(where: { $0.isName && !sourceWords.contains($0.folded) }) {
            return (.names, "+" + gained.text)
        }
        let outputWords = Set(after.lazy.map(\.folded))
        for index in before.indices where before[index].isName && !outputWords.contains(before[index].folded) {
            if !excuses.cover(index) { return (.names, "-" + before[index].text) }
        }
        let questions = source.count { $0 == "?" }
        let proposed = output.count { $0 == "?" }
        if cues.isEmpty && proposed < questions { return (.questions, "-?") }
        if proposed > 0 {
            let original = questionOpenings(in: before, matching: after)
            let revised = questionOpenings(in: after, matching: before)
            // A recognizer-punctuated statement may keep its mark, but moving a mark from
            // an opened question to a statement must not create a new bare question.
            let bare = questions - original.punctuated
            if revised.punctuated > original.total || proposed - revised.punctuated > bare {
                return (.questions, "+?")
            }
        }
        let loss = phraseLoss(before, after)
        if loss?.refusal == .questions { return loss }

        // One unsupported word can reverse an instruction, even in a long paragraph. Check both
        // directions: the model can also change the meaning by deleting just one qualifier.
        if let word = unsupported(after, by: sourceWords, in: before, dropping: false, excuses: &excuses) {
            return (.novelty, "+" + word)
        }
        if let loss { return loss }
        if let word = unappliedCue(cues, before, outputCues, after) { return (.omission, "-" + word) }
        if let word = unsupported(
            before, by: outputWords, in: after, dropping: true, numbered: numbered, excuses: &excuses)
        {
            return (.omission, "-" + word)
        }
        return nil
    }

    /// The first word of `tokens` that `words` neither contains nor excuses.
    private static func unsupported(
        _ tokens: [Token], by words: Set<String>, in other: [Token], dropping: Bool, numbered: Bool = false,
        excuses: inout Excuses
    ) -> String? {
        var stems: Set<String>?
        lazy var conditional = other.indices.contains { conditionalEvent(other, at: $0) }
        // A leading affirmation can answer someone. Find the end of the opener run just once.
        lazy var firstContent =
            tokens.firstIndex { !openers.contains($0.folded) && !discourseWords.contains($0.folded) } ?? tokens.endIndex
        for index in tokens.indices {
            let token = tokens[index]
            let word = token.folded
            if words.contains(word) || token.isIdentifier || token.isName || token.isNegation || token.number != nil {
                continue  // Already checked, including the shared correction budget.
            }
            if dropping {
                if token.inCue || token.scaffold || functionWords.contains(word) || discourseWords.contains(word) {
                    continue
                }
                if listOrdinals.contains(word) && numbered { continue }
                if token.sentenceStart && token.comma && word == "right" { continue }
                if token.retracted || softener(tokens, at: index) || conjunction(tokens, at: index) { continue }
                if affirmations.contains(word) && index > firstContent { continue }
                // "In the event that" may shrink to "if"; the condition itself has to survive.
                if conditionalEvent(tokens, at: index) && words.contains("if") { continue }
                if writtenForms[word]?.contains(where: words.contains) == true { continue }
            } else {
                if token.isProtected || additions.contains(word) { continue }
                if word == "will" && words.contains("won't") { continue }
                if word == "if" && conditional { continue }
                if spokenForms[word]?.contains(where: words.contains) == true { continue }
            }
            // Avoid stemming the whole transcript for punctuation, formatting and filler edits.
            if stems == nil { stems = Set(words.lazy.map(stem)) }
            if stems?.contains(stem(word)) == true { continue }
            if dropping && excuses.cover(index) { continue }
            return word
        }
        return nil
    }

    private static func conditionalEvent(_ tokens: [Token], at index: Int) -> Bool {
        index >= 2 && tokens[index].folded == "event"
            && tokens[(index - 2)...].starts(with: ["in", "the", "event", "that"], by: { $0.folded == $1 })
    }

    /// "kind of" and "sort of" hedge a statement unless a determiner makes them a noun ("what kind of test").
    private static func softener(_ tokens: [Token], at index: Int) -> Bool {
        let word = tokens[index].folded
        guard word == "kind" || word == "sort", index + 1 < tokens.count, tokens[index + 1].folded == "of" else {
            return false
        }
        return index == 0 || tokens[index].sentenceStart || !determiners.contains(tokens[index - 1].folded)
    }

    /// "'cause it broke" joins clauses as "because" does; "the cause" and "will cause it" are content.
    private static func conjunction(_ tokens: [Token], at index: Int) -> Bool {
        guard tokens[index].folded == "cause", index + 1 < tokens.count else { return false }
        let next = tokens[index + 1].folded
        guard next == "it" || next == "there" || pronouns.contains(next) else { return false }
        return index == 0 || !verbFrames.contains(tokens[index - 1].folded)
    }

    // Only count question syntax at a sentence opening or in an inverted clause after a comma ("if it
    // fails, can you rerun it"). Embedded interrogatives in statements ("I wonder why ...", "tell me
    // what ...") are not permission to ask a question.
    private static func questionOpenings(in tokens: [Token], matching other: [Token]) -> (total: Int, punctuated: Int) {
        var total = 0
        var punctuated = 0
        var direct = false
        var opening = true
        var marks = other.indices.lazy.filter { other[$0].question }.makeIterator()
        for (index, token) in tokens.enumerated() {
            if token.sentenceStart {
                opening = true
                direct = false
            }
            if opening && !openers.contains(token.folded) && !(token.comma && token.text.first?.isUppercase == true) {
                opening = false
                direct =
                    interrogatives.contains(token.folded)
                    || (negativeAuxiliaries.contains(token.folded) && hasQuestionSubject(tokens, after: index))
                    || tokens[index...].starts(with: ["my", "question", "is"], by: { $0.folded == $1 })
                if direct { total += 1 }
            } else if inverted(tokens, at: index) {
                direct = true
                total += 1
            }
            if token.question {
                if let end = marks.next(), !direct, keptInversion(tokens, through: index, other, through: end) {
                    direct = true
                    total += 1
                }
                if direct { punctuated += 1 }
            }
        }
        return (total, punctuated)
    }

    /// A comma edit can change whether "does that work?" opens a question. Pair existing marks in
    /// order and count the identical inverted clause on both sides, even after earlier filler edits.
    private static func keptInversion(_ tokens: [Token], through index: Int, _ other: [Token], through end: Int) -> Bool
    {
        for (i, j) in zip((0...index).reversed(), (0...end).reversed()) {
            guard tokens[i].folded == other[j].folded else { return false }
            if j < end, extendedSubjects.contains(other[j + 1].folded), inverted(other, at: j) { return true }
            if tokens[i].sentenceStart || other[j].sentenceStart { break }
        }
        return false
    }

    private static func hasQuestionSubject(_ tokens: [Token], after index: Int) -> Bool {
        index + 1 < tokens.count && !tokens[index].comma && !tokens[index + 1].sentenceStart
            && questionSubjects.contains(tokens[index + 1].folded)
    }

    /// An auxiliary before its subject in a comma-led clause. "Do it" and "do that" are orders.
    private static func inverted(_ tokens: [Token], at index: Int) -> Bool {
        guard index > 0 else { return false }
        let connected = !tokens[index - 1].comma
        if connected {
            guard index >= 2, tokens[index - 2].comma, questionConnectors.contains(tokens[index - 1].folded)
            else { return false }
        }
        let verb = tokens[index].folded
        guard auxiliaries.contains(verb), hasQuestionSubject(tokens, after: index) else { return false }
        let subject = tokens[index + 1]
        if verb == "do" && (subject.folded == "it" || subject.folded == "this" || subject.folded == "that") {
            return false
        }
        // A direct tag can stand alone ("does it, can you check?"). With a connector it may
        // instead express agreement ("so can you"), so require the clause to continue.
        if !connected && !extendedSubjects.contains(subject.folded) { return true }
        if subject.comma { return continuesAfterFiller(tokens, at: index + 2) }
        return index + 2 < tokens.count && !tokens[index + 2].sentenceStart
    }

    /// A comma after the subject may introduce a filler, not a new clause ("so can you, and that's fine").
    private static func continuesAfterFiller(_ tokens: [Token], at index: Int) -> Bool {
        guard index + 1 < tokens.count, !tokens[index].sentenceStart, !tokens[index + 1].sentenceStart else {
            return false
        }
        switch (tokens[index].folded, tokens[index + 1].folded) {
        case ("like", _), ("um", _), ("uh", _), ("basically", _), ("just", _):
            return true
        case ("you", "know"), ("kind", "of"), ("sort", "of"), ("i", "mean"):
            return !tokens[index].comma && index + 2 < tokens.count && !tokens[index + 2].sentenceStart
        default:
            return false
        }
    }

    /// "Number one, ..., number two, ..." counts the items of a numbered list, as its markers do.
    private static func markEnumerators(in tokens: inout [Token]) {
        for index in tokens.indices.dropLast()
        where enumerators.contains(tokens[index].folded) && listCounts.contains(tokens[index + 1].folded) {
            tokens[index].scaffold = true
            tokens[index + 1].scaffold = true
        }
    }

    // A framed question may acquire an inverted opening, not lose one. Keep explicit agents
    // of conditions and deadlines too: "before they sign" is not safely reduced to "before signing".
    private static func phraseLoss(_ source: [Token], _ output: [Token]) -> (refusal: Refusal, cause: String?)? {
        typealias Phrases = (requests: [String: Int], subjects: [String: Int], repeats: [String: Int])
        func phrases(in tokens: [Token]) -> Phrases {
            var found: Phrases = ([:], [:], [:])
            var sentence: Set<String> = []
            func request(_ phrase: String) {
                found.requests[phrase, default: 0] += 1
                // "Let's wash and let's dry" may come back as "let's wash and dry".
                if !sentence.insert(phrase).inserted { found.repeats[phrase, default: 0] += 1 }
            }
            for (index, token) in tokens.enumerated() {
                if token.sentenceStart { sentence.removeAll(keepingCapacity: true) }
                let word = token.folded
                if word == "let's" || word == "please" {
                    request(word)
                } else if index > 0 && !token.sentenceStart && !tokens[index - 1].comma && pronouns.contains(word) {
                    // Filler "you know" supplies neither a request subject nor a clause subject.
                    if word == "you" && index + 1 < tokens.count && tokens[index + 1].folded == "know" { continue }
                    let previous = tokens[index - 1].folded
                    if requestVerbs.contains(previous) {
                        request(previous + " " + word)
                    } else if clauseOpeners.contains(previous) {
                        found.subjects[previous + " " + word, default: 0] += 1
                    }
                }
            }
            return found
        }
        let required = phrases(in: source)
        if required.requests.isEmpty && required.subjects.isEmpty { return nil }
        let proposed = phrases(in: output)
        func lost(_ required: [String: Int], _ proposed: [String: Int], spare: [String: Int] = [:]) -> String? {
            required.filter { proposed[$0.key, default: 0] + spare[$0.key, default: 0] < $0.value }
                .keys.min().map { "-" + $0 }
        }
        if let phrase = lost(required.requests, proposed.requests, spare: required.repeats) {
            return (.questions, phrase)
        }
        if let phrase = lost(required.subjects, proposed.subjects) { return (.omission, phrase) }
        return nil
    }

    private static func invalidFormat(source: String, output: String) -> Bool {
        if output.utf8.contains(where: { $0 < 32 && $0 != 10 && $0 != 9 }) { return true }
        if output.contains("```") && !source.contains("```") { return true }
        if output.contains("**") && !source.contains("**") { return true }
        func hasHeading(_ text: String) -> Bool {
            text.contains("# ") && text.split(whereSeparator: \.isNewline).contains { $0.hasPrefix("# ") }
        }
        return hasHeading(output) && !hasHeading(source)
    }

    private static let edges = Set(".,;:!?…()[]{}\"'“”‘’«»—–")
    private static let sentenceEnds = Set(".?!:")
    private static let abbreviations: Set<String> = ["mr", "mrs", "ms", "dr", "vs", "e.g", "i.e", "etc"]
    private static let identifierMarks = Set("/_~@#=\\`")
    private static let consonants = Set("bcdfghjklmnpqrstvwxyz")
    private static let suffixes = ["ing", "ed", "es", "s", "ly"]
    private static let numberWords: Set<String> = [
        "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "thirty", "forty",
        "fifty", "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million", "billion", "half", "quarter",
        "dozen",
    ]
    private static let negations: Set<String> = [
        "not", "no", "never", "none", "nothing", "nobody", "nowhere", "neither", "nor", "without", "cannot",
    ]
    private static let openers: Set<String> = [
        "um", "uh", "so", "okay", "ok", "well", "right", "hey", "now", "and", "but", "or", "also", "then", "plus",
        "yeah", "oh", "alright", "anyway", "actually", "basically", "like", "please",
    ]
    private static let questionConnectors: Set<String> = ["so", "and", "but", "then", "also", "or", "plus"]
    private static let modals: Set<String> = [
        "can", "could", "may", "might", "must", "shall", "should", "will", "would",
    ]
    private static let auxiliaries = modals.union([
        "is", "are", "am", "was", "were", "do", "did", "does", "have", "has", "had",
    ])
    private static let interrogatives = auxiliaries.union([
        "who", "whom", "whose", "where", "what", "which", "when", "why", "how",
        "what's", "who's", "where's", "when's", "why's", "how's",
    ])
    private static let negativeAuxiliaries: Set<String> = [
        "isn't", "aren't", "wasn't", "weren't", "doesn't", "don't", "didn't", "hasn't", "haven't", "hadn't",
        "can't", "couldn't", "won't", "wouldn't", "shouldn't",
    ]
    private static let requestVerbs: Set<String> = ["can", "could", "will", "would", "should", "shall", "let"]
    private static let pronouns: Set<String> = ["i", "you", "we", "he", "she", "they", "us"]
    private static let extendedSubjects: Set<String> = ["that", "this", "these", "those", "there"]
    private static let questionSubjects = pronouns.union(["it"]).union(extendedSubjects)
    private static let clauseOpeners: Set<String> = ["if", "unless", "when", "while", "until", "before", "after"]
    private static let prepositions: Set<String> = ["to", "from", "on", "in", "at", "for", "by", "with"]
    /// Words that reopen the phrase a correction replaces ("the summary page, sorry, the cover page").
    private static let restartDeterminers: Set<String> = [
        "the", "a", "an", "my", "your", "our", "their", "his", "her", "its", "this", "that", "these", "those",
    ]
    private static let verbFrames = modals.union(["to", "not", "that", "which"])

    // Insertion is more restrictive than deletion. Inflection and grammatical glue are useful
    // for direct questions and sentence splits; a new person, modal, direction or unit is not.
    private static let additions: Set<String> = [
        "a", "an", "the", "that", "it", "and", "but", "or", "then", "also", "just", "to", "of", "is", "are",
        "am", "was", "were", "be", "been", "being", "do", "does", "did", "doing", "done", "has", "have", "had",
        "having",
    ]
    private static let discourseWords: Set<String> = [
        "um", "uh", "er", "uhm", "erm", "hmm", "oh", "ah", "hey", "okay", "ok", "alright", "like", "basically",
        "actually",
        "cuz", "coz",
        "essentially", "literally", "honestly", "obviously", "kinda", "sorta", "gonna", "wanna", "know", "going",
        "thing", "things", "point", "reason", "question", "terms", "far", "concerned", "together", "options",
        "want", "need", "trying", "make", "sure", "finally",
    ]
    private static let affirmations: Set<String> = ["yeah", "yep", "yup"]
    private static let determiners: Set<String> = [
        "a", "an", "the", "this", "that", "these", "those", "what", "which", "some", "any", "every", "each",
        "another", "other", "same", "one", "all", "many", "several", "few", "certain", "different", "new", "its",
        "their", "our", "my", "your", "his", "her", "whatever", "whichever", "of",
    ]
    private static let listOrdinals: Set<String> = [
        "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
    ]
    private static let enumerators: Set<String> = ["number", "step"]
    private static let listCounts: Set<String> = [
        "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    ]

    // Spoken reductions and the words they stand for: "gonna" may come back as "going to".
    private static let reductions: [(spoken: String, written: [String])] = [
        ("gonna", ["going"]), ("wanna", ["want"]), ("gotta", ["got", "have"]), ("kinda", ["kind"]),
        ("sorta", ["sort"]), ("lemme", ["let", "me"]), ("gimme", ["give", "me"]), ("cause", ["because"]),
        ("cuz", ["because"]), ("coz", ["because"]),
    ]
    private static let writtenForms = Dictionary(uniqueKeysWithValues: reductions.map { ($0.spoken, $0.written) })
    private static let spokenForms: [String: [String]] = {
        var forms: [String: [String]] = [:]
        for reduction in reductions {
            for word in reduction.written { forms[word, default: []].append(reduction.spoken) }
        }
        return forms
    }()
    private static let functionWords: Set<String> = [
        "a", "an", "the", "this", "that", "these", "those", "some", "any", "all", "both", "each", "every", "few",
        "many",
        "much", "more", "most", "less", "other", "another", "such", "either",
        "about", "above", "across", "after", "against", "along", "among", "around", "at", "before", "behind", "below",
        "between", "by", "down", "during", "for", "from", "in", "into", "of", "off", "on", "onto", "out", "over",
        "through",
        "to", "under", "up", "with",
        "and", "as", "because", "but", "or", "so", "than", "though", "when", "where",
        "whether",
        "while", "yet", "although",
        "am", "are", "be", "been", "being", "is", "was", "were", "do", "does", "did", "have", "has", "had",
        "i", "me", "my", "mine", "myself", "you", "your", "yours", "yourself", "yourselves", "he", "him", "his",
        "himself",
        "she", "her", "hers", "herself", "it", "its", "itself", "we", "us", "our", "ours", "ourselves", "they", "them",
        "their", "theirs", "themselves", "who", "whom", "whose", "what", "which", "how", "why",
        "also", "then", "just", "very", "even", "still", "too", "now", "here", "there", "again", "already",
        "really", "well", "rather",
        "i'm", "you're", "we're", "they're", "he's", "she's", "it's", "that's", "there's", "here's", "what's",
        "who's", "i've", "you've", "we've", "they've",
    ]

    private struct Token {
        let text: String
        let folded: String
        let number: String?
        let isIdentifier: Bool
        let isName: Bool
        let sentenceStart: Bool
        let comma: Bool
        let question: Bool
        var retracted = false
        var inCue = false
        var inNeverMindWindow = false
        var isProtected = false
        var scaffold = false

        init(_ word: Substring, sentenceStart: Bool, comma: Bool, question: Bool) {
            self.question = question
            self.sentenceStart = sentenceStart
            self.comma = comma
            text = String(word)
            folded =
                text.utf8.allSatisfy { $0 < 128 }
                ? text.lowercased()
                : text.folding(options: .caseInsensitive, locale: nil).replacingOccurrences(of: "’", with: "'")
            if text.utf8.contains(where: { (48...57).contains($0) }) {
                number = text
            } else {
                number = numberWords.contains(folded) ? folded : nil
            }
            isIdentifier = identifier(word)
            isName =
                !sentenceStart && !isIdentifier && word.first?.isUppercase == true
                && word != "I" && !word.hasPrefix("I'") && !word.hasPrefix("I’")
        }

        var isNegation: Bool {
            !inCue && (negations.contains(folded) || folded.hasSuffix("n't"))
        }
    }

    private static func tokens(in text: String) -> [Token] {
        var result: [Token] = []
        for line in text.split(whereSeparator: \.isNewline) {
            var sentenceStart = true
            for raw in line.split(whereSeparator: \.isWhitespace) {
                if raw.startIndex == line.startIndex, raw.endIndex < line.endIndex, line[raw.endIndex] == " ",
                    isMarker(raw)
                {
                    continue
                }
                var word = raw
                var endsSentence = false
                var question = false
                while let last = word.last, edges.contains(last) {
                    if sentenceEnds.contains(last) { endsSentence = true }
                    if last == "?" { question = true }
                    word.removeLast()
                }
                while let first = word.first, edges.contains(first) {
                    if first == ".", let next = word.dropFirst().first, wordCharacter(next) { break }
                    word.removeFirst()
                }
                if !word.isEmpty {
                    let token = Token(word, sentenceStart: sentenceStart, comma: raw.last == ",", question: question)
                    result.append(token)
                    sentenceStart = endsSentence && !(raw.last == "." && abbreviations.contains(token.folded))
                } else if endsSentence {
                    sentenceStart = true
                }
            }
        }
        return result
    }

    private static func isMarker(_ word: Substring) -> Bool {
        if word == "-" || word == "*" || word == "•" { return true }
        guard word.last == "." || word.last == ")", !word.dropLast().isEmpty else { return false }
        return word.dropLast().utf8.allSatisfy { (48...57).contains($0) }
    }

    private static func wordCharacter(_ letter: Character) -> Bool {
        letter.isLetter || letter.isNumber || letter == "_"
    }

    private static func identifier(_ word: Substring) -> Bool {
        if word.hasPrefix("--") {
            if word.dropFirst(2).first?.isLetter == true { return true }
        } else if word.first == "-", word.dropFirst().first?.isLetter == true {
            return true
        }
        var capitals = 0
        var hasLowercase = false
        var followsLowercaseOrDigit = false
        for letter in word {
            if identifierMarks.contains(letter) { return true }
            if letter.isUppercase {
                if followsLowercaseOrDigit { return true }
                capitals += 1
            }
            if letter.isLowercase { hasLowercase = true }
            if letter.isLowercase || letter.isNumber { followsLowercaseOrDigit = true }
        }
        // An initial acronym can run straight into the title-cased part (JSONDecoder).
        if capitals >= 2 && (!hasLowercase || word.prefix(2).allSatisfy(\.isUppercase)) { return true }
        guard word.contains(".") else { return false }
        let parts = word.split(separator: ".", omittingEmptySubsequences: false)
        guard let suffix = parts.last, (1...5).contains(suffix.utf8.count),
            suffix.allSatisfy({ $0.isASCII && $0.isLetter })
        else { return false }
        return parts.dropLast().allSatisfy { !$0.isEmpty && $0.allSatisfy(wordCharacter) }
    }

    private struct Cue {
        /// Source positions the cue may retract.
        let window: Range<Int>
        let phrase: [String]
        /// A retraction rather than a filler: it may leave only with something it retracts.
        let strict: Bool
    }

    private static let correctionReach = 12

    private static let cuesByFirstWord: [String: [[String]]] = {
        let phrases = [
            "no wait", "no sorry", "no no", "no actually", "scratch that", "strike that", "i mean", "actually",
            "or rather", "make that", "make it", "sorry", "correction", "let me rephrase", "let me start over",
            "start over", "never mind", "wait",
        ]
        return Dictionary(grouping: phrases.map { $0.split(separator: " ").map(String.init) }, by: { $0[0] })
    }()
    /// Cues that are also plain fillers ("I mean, it works") unless the speaker restarts the phrase after them.
    private static let fillerCues: Set<[String]> = [["i", "mean"], ["actually"], ["sorry"], ["wait"]]

    /// Consume the whole cue: the `wait` in `no wait` does not buy a second allowance.
    private static func markCues(in tokens: inout [Token]) -> [Cue] {
        var cues: [Cue] = []
        var sentence = 0
        for index in tokens.indices where !tokens[index].inCue {
            let lower = max(sentence, index - correctionReach)
            if tokens[index].sentenceStart { sentence = index }
            // A bare "no" is normally a negation. Only read "X, no, Y" or "X. No, Y" as a repair when Y
            // restarts X with one of its last four words; the cue then covers that phrase alone.
            if tokens[index].folded == "no", tokens[index].comma, index > 0,
                tokens[index - 1].comma || (tokens[index].sentenceStart && !tokens[index - 1].question),
                let start = restart(in: tokens, before: index, after: index + 1), start >= lower
            {
                tokens[index].inCue = true
                for position in start..<index { tokens[position].retracted = true }
                cues.append(Cue(window: start..<index, phrase: ["no"], strict: true))
                continue
            }
            // Without a comma, require an isolated "Wait." followed by a restart, not a verb
            // as in "maybe we should wait until lunch".
            if tokens[index].folded == "wait" && !tokens[index].comma && (index == 0 || !tokens[index - 1].comma) {
                guard tokens[index].sentenceStart, !tokens[index].question,
                    index + 1 < tokens.count, tokens[index + 1].sentenceStart,
                    let start = restart(in: tokens, before: index, after: index + 1), start >= lower
                else { continue }
            }
            guard let candidates = cuesByFirstWord[tokens[index].folded] else { continue }
            for phrase in candidates where tokens[index...].starts(with: phrase, by: { $0.folded == $1 }) {
                let end = index + phrase.count
                // "... tickets by city, scratch that, by day" retracts the grouping, not tickets;
                // "... on the summary page, sorry, the cover page" retracts the page, not what goes on it.
                let parallel = parallelPhrase(in: tokens, before: index, after: end)
                let strict = !fillerCues.contains(phrase) || restart(in: tokens, before: index, after: end) != nil
                let window = max(lower, parallel ?? lower)..<index
                cues.append(Cue(window: window, phrase: phrase, strict: strict))
                if phrase == ["never", "mind"] {
                    for position in window { tokens[position].inNeverMindWindow = true }
                }
                for position in index..<end { tokens[position].inCue = true }
                break
            }
        }
        return cues
    }

    /// The first word of a retraction the output dropped while keeping everything it retracts.
    /// "Delete it. Scratch that. Print it." must not become "Delete it. Print it."
    private static func unappliedCue(
        _ cues: [Cue], _ source: [Token], _ outputCues: [Cue], _ output: [Token]
    ) -> String? {
        guard cues.contains(where: \.strict) else { return nil }
        var retained: [[String]: Int] = [:]
        for cue in outputCues { retained[cue.phrase, default: 0] += 1 }
        lazy var surplus: [String: Int] = {
            var counts: [String: Int] = [:]
            for token in source { counts[token.folded, default: 0] += 1 }
            for token in output { counts[token.folded, default: 0] -= 1 }
            return counts
        }()
        for cue in cues where cue.strict {
            if retained[cue.phrase, default: 0] > 0 {
                retained[cue.phrase, default: 0] -= 1
                continue
            }
            let applied = cue.window.contains { index in
                let word = source[index].folded
                return surplus[word, default: 0] > 0 && !functionWords.contains(word) && !discourseWords.contains(word)
            }
            if !applied { return cue.phrase[0] }
        }
        return nil
    }

    private static func parallelPhrase(in tokens: [Token], before: Int, after: Int) -> Int? {
        guard after < tokens.count,
            prepositions.contains(tokens[after].folded) || restartDeterminers.contains(tokens[after].folded)
        else { return nil }
        return restart(in: tokens, before: before, after: after)
    }

    /// Where the phrase resumed at `after` first began, within the four tokens before the cue.
    private static func restart(in tokens: [Token], before: Int, after: Int) -> Int? {
        guard after < tokens.count else { return nil }
        let word = tokens[after].folded
        return tokens[max(0, before - 4)..<before].lastIndex { $0.folded == word }
    }

    private static func preservesGlossary(
        _ surfaces: [String], _ source: [Token], _ output: inout [Token], _ cues: [Cue], _ excuses: inout Excuses
    ) -> Bool {
        guard !surfaces.isEmpty else { return true }
        var losses: [(origins: [Int], width: Int, missing: Int)] = []
        for surface in surfaces {
            let phrase = tokens(in: surface)
            guard !phrase.isEmpty else { continue }
            let origins = occurrences(of: phrase, in: source)
            let matches = occurrences(of: phrase, in: output)
            let missing = origins.count - matches.count
            if missing < 0 { return false }
            if missing > 0 { losses.append((origins, phrase.count, missing)) }
            for index in matches {
                for position in index..<(index + phrase.count) { output[position].isProtected = true }
            }
        }
        func coverLosses(_ budget: inout Excuses) -> Bool {
            for loss in losses {
                var missing = loss.missing
                for index in loss.origins where missing > 0 {
                    if budget.cover(index, count: loss.width) { missing -= 1 }
                }
                if missing > 0 { return false }
            }
            return true
        }

        // A repeated key may have spent a slot on an occurrence that survived. Prefer occurrences
        // already required by a missing compound, keeping the remaining slots for later checks.
        if losses.contains(where: { $0.width > 1 }), source.indices.contains(where: excuses.covers) {
            var shared = Excuses(cues)
            if coverLosses(&shared) {
                var order = source.indices.filter { shared.covers($0) }
                for index in source.indices where !shared.covers(index) { order.append(index) }
                if countedLoss(source, output, &shared, order: order) == nil {
                    excuses = shared
                    return true
                }
            }
        }
        return coverLosses(&excuses)
    }

    private static func occurrences(of phrase: [Token], in tokens: [Token]) -> [Int] {
        tokens.indices.filter { index in
            tokens[index].text == phrase[0].text && tokens[index...].starts(with: phrase, by: { $0.text == $1.text })
        }
    }

    private static func countedLoss(
        _ source: [Token], _ output: [Token], _ excuses: inout Excuses, order: some Collection<Int>
    ) -> (refusal: Refusal, cause: String?)? {
        if let cause = unpreserved(source, output, &excuses, order: order, key: { $0.scaffold ? nil : $0.number }) {
            return (.numbers, cause)
        }
        // A correction may collapse a repeated "never", but not erase it. "Never mind" cannot
        // excuse a real negation in the phrase it retracts.
        lazy var keepsNever = output.contains { !$0.inCue && $0.folded == "never" }
        let retractable = order.lazy.filter {
            !source[$0].inNeverMindWindow && (source[$0].folded != "never" || keepsNever)
        }
        if let cause = unpreserved(
            source, output, &excuses, order: retractable, key: { $0.isNegation ? "negation" : nil })
        {
            return (.negations, cause)
        }
        // A folded comparison here would let a model silently rename a symbol by flattening its case.
        if let cause = unpreserved(source, output, &excuses, order: order, key: { $0.isIdentifier ? $0.text : nil }) {
            return (.identifiers, cause)
        }
        return nil
    }

    /// The first key the output gained (`+`) or lost without an excuse (`-`); nil when every key survives.
    /// Count gains first. For repeated keys only the deficit needs an excuse, not every occurrence.
    private static func unpreserved(
        _ source: [Token], _ output: [Token], _ excuses: inout Excuses, order: some Collection<Int>,
        key: (Token) -> String?
    ) -> String? {
        var missing: [String: Int] = [:]
        for token in source {
            if let value = key(token) { missing[value, default: 0] += 1 }
        }
        for token in output {
            guard let value = key(token) else { continue }
            guard let count = missing[value] else { return "+" + value }
            missing[value] = count == 1 ? nil : count - 1
        }
        if missing.isEmpty { return nil }
        for index in order {
            guard let value = key(source[index]), let count = missing[value], excuses.cover(index) else {
                continue
            }
            missing[value] = count == 1 ? nil : count - 1
            if missing.isEmpty { return nil }
        }
        return missing.keys.min().map { "-" + $0 }
    }

    /// An index costs one slot even if it is, for example, both a digit token and a path.
    /// Schedule in source order against the earliest available cue so an earlier loss found by
    /// a later check can still use a nearer cue. A failed attempt leaves the budget untouched.
    private struct Excuses {
        // Index windows by the cue's first token. No window reaches back more than correctionReach.
        private let lowerBounds: [Int]
        private var owner: [Int?]

        init(_ cues: [Cue]) {
            guard let end = cues.last?.window.upperBound else {
                lowerBounds = []
                owner = []
                return
            }
            var bounds = Array(repeating: Int.max, count: end + 1)
            for cue in cues { bounds[cue.window.upperBound] = cue.window.lowerBound }
            lowerBounds = bounds
            owner = Array(repeating: nil, count: end)
        }

        func covers(_ index: Int) -> Bool {
            index < owner.count && owner[index] != nil
        }

        mutating func cover(_ start: Int, count: Int = 1) -> Bool {
            guard start + count <= owner.count else { return false }
            var undo: [(position: Int, previous: Int?)] = []
            positions: for index in start..<(start + count) where owner[index] == nil {
                var pending = index
                var cue = index
                while cue < owner.count && cue - pending < correctionReach {
                    cue += 1
                    let lower = lowerBounds[cue]
                    guard lower <= pending else { continue }
                    var used = 0
                    var latest = pending
                    for position in lower..<cue where owner[position] == cue {
                        used += 1
                        latest = position
                    }
                    // Inserting an earlier loss displaces only the latest claim on a full cue.
                    // Carry that claim forward, leaving other assignments intact.
                    if used == 3 && latest <= pending { continue }
                    if count > 1 || used == 3 { undo.append((pending, owner[pending])) }
                    owner[pending] = cue
                    if used < 3 { continue positions }
                    pending = latest
                }
                for change in undo.reversed() { owner[change.position] = change.previous }
                return false
            }
            return true
        }
    }

    private static func stem(_ folded: String) -> String {
        var word = folded[...]
        if word.hasSuffix("'s") || word.hasSuffix("’s") { word.removeLast(2) }
        for suffix in suffixes where word.hasSuffix(suffix) && word.count >= suffix.count + 3 {
            word.removeLast(suffix.count)
            break
        }
        if let last = word.last, consonants.contains(last), word.dropLast().last == last { word.removeLast() }
        if word.last == "e" { word.removeLast() }
        return String(word)
    }
}
