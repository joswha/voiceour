/// Tells a dictated `dash`, `dot`, `underscore`, `capital` or `uppercase` from the ordinary word.
///
/// The words around it decide. A symbol joins two names (`example dot com`); beside an article, a
/// preposition or another function word it is an ordinary noun or verb (`a dot next to it`). A code
/// read out one letter or digit at a time stays as it was said, because only the two characters
/// beside the symbol would join (`B dash two one four`).
struct SpokenSymbols {
    /// The sides on which a symbol closes up to its neighbor.
    struct Join: Equatable {
        var left: Bool
        var right: Bool
    }

    /// The whitespace-separated words of the transcript.
    private let words: [Substring]
    private var joins: [Int: Join] = [:]

    init(_ transcript: String) {
        words = transcript.split(whereSeparator: \.isWhitespace)
        var index = 0
        while index < words.count {
            index = symbol(at: index) == nil ? index + 1 : readChain(from: index)
        }
    }

    /// How the symbol word at `index` is written, or nil when it stays a word.
    func join(at index: Int) -> Join? {
        joins[index]
    }

    /// Whether `capital` or `uppercase` at `index` raises the word after it: one letter, or a mix of
    /// letters and digits. After an article or `with` a letter counts only when more of a code follows
    /// (`a capital N S`, but `with a capital N`). `uppercase` also raises a plain word, unless a function
    /// word or a noun for text beside it makes it an adjective (`in uppercase letters`).
    func raisesNextWord(at index: Int) -> Bool {
        guard index + 1 < words.count, isCommand(at: index), Self.isPlain(words[index + 1].first) else { return false }
        let word = words[index + 1]
        let core = Self.core(word)
        guard let first = core.first(where: { !$0.isNumber }) else { return false }
        let previous = operand(endingAt: index - 1)?.lowered ?? ""

        if core.count == 1 || !Self.isPlain(core.dropFirst().first) {
            let next = Self.isPlain(word.last) ? index + 2 : words.count
            let inCode = next < words.count && (isSpelled(at: next) || isCapital(at: next) || symbol(at: next) != nil)
            if Self.determiners.contains(previous) || previous == "with" { return inCode }
            return inCode || next == words.count || !(first == "a" || first == "I" || first == "i")
        }
        guard core.contains(where: \.isLowercase) else { return false }
        if core.contains(where: \.isNumber) { return !Self.determiners.contains(previous) }
        return words[index].lowercased() == "uppercase" && !Self.functionWords.contains(previous)
            && !Self.isFunctionWord(core) && !Self.textNouns.contains(core.lowercased())
    }

    // MARK: Chains

    /// What stands on one side of a symbol word: a word, or a letter with its `capital`.
    private struct Operand {
        let words: Range<Int>
        let core: String
        let lowered: String
        /// No punctuation mark follows it.
        let isOpen: Bool
    }

    /// Decides every symbol of the chain that starts with the symbol word at `first`, such as
    /// `start dot example dot org`, and returns the index after its last symbol. Two symbols with a
    /// name between them are evidence of their own; a lone symbol needs it from its neighbors.
    private mutating func readChain(from first: Int) -> Int {
        var runs: [Range<Int>] = []
        var operands = [operand(endingAt: first - 1)]
        var index = first
        while true {
            let start = index
            while symbol(at: index) != nil { index += 1 }
            runs.append(start..<index)
            let next = operand(startingAt: index)
            operands.append(next)
            guard let next, next.isOpen, !Self.symbolNames.contains(next.lowered),
                symbol(at: next.words.upperBound) != nil
            else { break }
            index = next.words.upperBound
        }

        let spelled = continuesBefore(operands[0]) || continuesAfter(operands[operands.count - 1])
        let inner = operands.dropFirst().dropLast().compactMap(\.self)
        let hasDot = runs.contains { $0.contains { symbol(at: $0) == "dot" } }
        // `state dash of dash the dash art` and `www dot my dot org`, but not `connect dot to dot`.
        let chained =
            inner.contains { !Self.isFunctionWord($0.core) }
            || (!inner.isEmpty && operands[0].map { !Self.isBoundary($0.lowered) } == true
                && (!hasDot || operands[operands.count - 1].map { startsCode($0, after: "dot") } == true))

        for (position, run) in runs.enumerated() {
            let left = operands[position]
            let right = operands[position + 1]
            let join: Join?
            if run.count > 1 {
                join = Self.join(of: run.count, left: left, right: right)
            } else if (spelled && Self.isReadOut(left, right))
                || left.map({ SpokenCharacters.multiples.contains($0.lowered) }) == true
            {
                join = nil
            } else if chained {
                join = Join(
                    left: position > 0 || left.map { joins($0, before: words[run.lowerBound], chained: true) } == true,
                    right: right.map { !Self.symbolNames.contains($0.lowered) } == true)
            } else {
                join = loneJoin(at: run.lowerBound, left: left, right: right)
            }
            guard let join else { continue }
            for symbol in run {
                joins[symbol] = Join(
                    left: symbol > run.lowerBound || join.left, right: symbol < run.upperBound - 1 || join.right)
            }
        }
        return index
    }

    /// Whether a symbol in a chain with a read-out end stands inside the code: beside a number word, or
    /// between two letters. A whole word still joins, as in `T H U B dot com`.
    private static func isReadOut(_ left: Operand?, _ right: Operand?) -> Bool {
        let sides = [left, right].compactMap(\.self)
        return sides.contains { SpokenCharacters.numberWords.contains($0.lowered) }
            || (sides.count == 2 && sides.allSatisfy { SpokenCharacters.isPiece($0.core) })
    }

    /// Adjacent symbol words (`dash dash verbose`, `underscore underscore init`) are always symbols,
    /// except in a stuttered `a dash dash of`.
    private static func join(of count: Int, left: Operand?, right: Operand?) -> Join? {
        if let left, right?.lowered == "of", determiners.contains(left.lowered) { return nil }
        return Join(
            left: count > 2 || left.map { !isFunctionWord($0.core) && !symbolNames.contains($0.lowered) } == true,
            right: right.map { !symbolNames.contains($0.lowered) } == true)
    }

    private func loneJoin(at index: Int, left: Operand?, right: Operand?) -> Join? {
        guard let right, !Self.symbolNames.contains(right.lowered) else { return nil }
        let symbol = words[index].lowercased()
        if Self.compounds[symbol]?.contains(right.lowered) == true { return nil }
        guard let left, joins(left, before: words[index], chained: false) else {
            // `the dot json file`, `with dash k`: the code after the symbol takes it alone.
            return startsCode(right, after: symbol) ? Join(left: false, right: true) : nil
        }
        if symbol == "underscore", left.lowered == "to", !Self.isCode(right.core) { return nil }
        let endsName = Self.nameEndings[symbol]?.contains(right.lowered) == true || left.lowered == "www"
        if (Self.isFunctionWord(right.core) && !endsName) || isNextTo(right) { return nil }
        let isNoun = symbol == "dot" && Self.dotAdjectives.contains(left.lowered) && !startsCode(right, after: symbol)
        return isNoun ? nil : Join(left: true, right: true)
    }

    /// Whether `operand` with the symbol before it is a flag, a file ending or a hidden file by itself.
    /// A capitalized word is a name (`Dot McNab`).
    private func startsCode(_ operand: Operand, after symbol: String) -> Bool {
        if symbol == "dot", Self.dottedNames.contains(operand.lowered) { return true }
        let isName = operand.core.first?.isUppercase == true && operand.core.contains(where: \.isLowercase)
        return !isName && Self.isCode(operand.core)
    }

    /// Whether `left` can be the first part of a joined name. Identifiers begin with function words
    /// (`is underscore valid`), and so do hyphenated words of three parts or more (`up dash to dash date`).
    private func joins(_ left: Operand, before symbol: Substring, chained: Bool) -> Bool {
        if Self.isBoundary(left.lowered) { return false }
        switch symbol.lowercased() {
        case "underscore": return !Self.conjunctions.contains(left.lowered)
        case "dash" where chained: return true
        default: return !Self.isFunctionWord(left.core)
        }
    }

    /// The preposition `next to`; `iterator dot next` is a name.
    private func isNextTo(_ operand: Operand) -> Bool {
        operand.lowered == "next" && operand.isOpen && operand.words.upperBound < words.count
            && words[operand.words.upperBound].lowercased() == "to"
    }

    // MARK: Words

    /// The symbol word at `index`. A capital away from a sentence start marks a name (`Adam Dash`,
    /// `DOT`), and `literal` before it has its own rule.
    private func symbol(at index: Int) -> String? {
        guard index < words.count, let first = words[index].first, "dDuU".contains(first) else { return nil }
        let word = words[index].lowercased()
        guard Self.symbolWords.contains(word), isCommand(at: index),
            index == 0 || words[index - 1].lowercased() != "literal"
        else { return nil }
        return word
    }

    private func isCommand(at index: Int) -> Bool {
        let word = words[index]
        guard let first = word.first, first.isUppercase else { return true }
        return !word.dropFirst().contains(where: \.isUppercase)
            && (index == 0 || !Self.isPlain(words[index - 1].last))
    }

    private func isCapital(at index: Int) -> Bool {
        let word = words[index].lowercased()
        return (word == "capital" || word == "uppercase") && index + 1 < words.count
            && Self.core(words[index + 1]).count == 1
    }

    private func operand(endingAt index: Int) -> Operand? {
        guard index >= 0, Self.isPlain(words[index].last) else { return nil }
        let start = index > 0 && isCapital(at: index - 1) ? index - 1 : index
        let core = Self.core(words[index])
        return Operand(words: start..<index + 1, core: String(core), lowered: folded(core, at: index), isOpen: true)
    }

    private func operand(startingAt index: Int) -> Operand? {
        guard index < words.count, Self.isPlain(words[index].first) else { return nil }
        let last = isCapital(at: index) ? index + 1 : index
        let core = Self.core(words[last])
        return Operand(
            words: index..<last + 1, core: String(core), lowered: folded(core, at: last),
            isOpen: Self.isPlain(words[last].last))
    }

    /// Lower case, except for the letter `A` of a code: only a sentence opens with the article `A`.
    private func folded(_ core: Substring, at index: Int) -> String {
        core == "A" && index > 0 && Self.isPlain(words[index - 1].last) ? "A" : core.lowercased()
    }

    /// Whether the word at `index` is a piece of a code read out. `I` before a word is the pronoun.
    private func isSpelled(at index: Int) -> Bool {
        guard let operand = operand(startingAt: index), SpokenCharacters.isPiece(operand.core) else { return false }
        return operand.core != "I" || !operand.isOpen || operand.words.upperBound == words.count
            || isSpelled(at: operand.words.upperBound)
    }

    private func continuesBefore(_ operand: Operand?) -> Bool {
        guard let operand, SpokenCharacters.isPiece(operand.core),
            let previous = self.operand(endingAt: operand.words.lowerBound - 1)
        else { return false }
        return SpokenCharacters.isPiece(previous.core) || previous.lowered == "point"
            || SpokenCharacters.multiples.contains(previous.lowered)
    }

    private func continuesAfter(_ operand: Operand?) -> Bool {
        guard let operand, operand.isOpen, SpokenCharacters.isPiece(operand.core) else { return false }
        return isSpelled(at: operand.words.upperBound)
    }

    /// A word that nothing joins to on its right: an article or the name of another symbol.
    private static func isBoundary(_ word: String) -> Bool {
        determiners.contains(word) || symbolNames.contains(word)
    }

    private static func isPlain(_ character: Character?) -> Bool {
        character.map { $0.isLetter || $0.isNumber } == true
    }

    private static func core(_ word: Substring) -> Substring {
        guard let first = word.firstIndex(where: { isPlain($0) }), let last = word.lastIndex(where: { isPlain($0) })
        else { return "" }
        return word[first...last]
    }

    private static func isFunctionWord(_ word: some StringProtocol) -> Bool {
        let base = word.prefix { $0 != "'" && $0 != "’" }
        // The letter `A` of a code is not the article; `n't` ends only function words.
        return word != "A"
            && (functionWords.contains(base.lowercased()) || word.hasSuffix("n't") || word.hasSuffix("n’t"))
    }

    /// Whether prose would not write `word`: one letter, letters mixed with digits or marks, capitals
    /// inside, or a lower-case word that is no form of an ordinary one.
    private static func isCode(_ word: String) -> Bool {
        guard let first = word.first, word.contains(where: \.isLetter) else { return false }
        if word.count == 1 { return word != "a" && word != "I" && word != "i" }
        if word.dropFirst().contains(where: { !$0.isLetter ? !"'’-".contains($0) : $0.isUppercase }) { return true }
        guard first.isLowercase, !isFunctionWord(word) else { return false }
        let ordinary = RepairVocabulary.bundledOrdinaryWords
        if ordinary.contains(word) { return false }
        // The list holds base forms.
        return !inflections.contains { ending, base in
            word.count > ending.count + 2 && word.hasSuffix(ending)
                && ordinary.contains(word.dropLast(ending.count) + base)
        }
    }

    // MARK: Closed lists

    static let symbolWords: Set<String> = ["dash", "dot", "underscore"]
    /// Other symbols and layout said by name. They stay words, so nothing joins to them.
    private static let symbolNames: Set<String> = [
        "slash", "backslash", "colon", "semicolon", "comma", "equals", "plus", "minus", "hyphen", "tilde", "star",
        "asterisk", "space", "bracket", "parenthesis", "quote", "hash", "percent", "ampersand", "forward", "double",
        "triple", "dash", "dot", "underscore",
    ]
    private static let determiners: Set<String> = [
        "a", "an", "the", "this", "that", "these", "those", "each", "every", "any", "all", "some", "another",
    ]
    private static let conjunctions: Set<String> = [
        "and", "or", "but", "nor", "so", "then", "also", "with", "of", "for",
    ]
    private static let functionWords: Set<String> = determiners.union(conjunctions).union([
        "my", "your", "his", "her", "its", "our", "their",
        "i", "you", "he", "she", "it", "we", "they", "me", "him", "us", "them", "who", "whom", "whose", "which", "what",
        "where", "when", "why", "how", "if", "than", "because", "while", "as", "not", "no", "only", "just", "too",
        "very",
        "is", "are", "was", "were", "be", "been", "being", "am", "do", "does", "did", "has", "have", "had", "can",
        "could",
        "will", "would", "shall", "should", "may", "might", "must", "to", "in", "on", "at", "by", "from", "into",
        "onto",
        "up", "down", "out", "off", "over", "under", "across", "through", "around", "along", "about", "after", "before",
        "behind", "between", "above", "below", "near", "inside", "outside", "toward", "towards", "past", "during",
        "until", "here", "there", "now", "again", "still",
    ])
    /// Function words that end a name: `created underscore at`, `t dot me`.
    private static let nameEndings: [String: Set<String>] = ["underscore": ["at", "by"], "dot": ["me", "us"]]
    /// Ordinary words that are also file extensions or domains.
    private static let dottedNames: Set<String> = [
        "net", "io", "dev", "git", "sh", "bash", "zip", "bat", "doc", "jar", "log", "lock", "tar", "text", "vim",
        "cache",
        "local",
    ]
    /// Adjectives of the noun `dot`: `a red dot sight`.
    private static let dotAdjectives: Set<String> = [
        "polka", "red", "blue", "green", "yellow", "orange", "pink", "purple", "black", "white", "gray", "grey",
        "little",
        "small", "tiny", "big", "single",
    ]
    /// Nouns that make a compound with the symbol's name: `dot product`, `dash cam`.
    private static let compounds: [String: Set<String>] = [
        "dot": ["product", "products", "matrix", "notation"],
        "dash": ["cam", "cams", "board", "boards"],
    ]
    private static let textNouns: Set<String> = [
        "letter", "letters", "character", "characters", "word", "words", "text", "form", "forms", "version",
    ]
    private static let inflections = [
        ("s", ""), ("es", ""), ("ies", "y"), ("d", ""), ("ed", ""), ("ing", ""), ("ing", "e"),
    ]
}

/// The pieces of a code read out one at a time.
enum SpokenCharacters {
    enum Kind {
        /// A digit, a number word, a single letter or a symbol said by name.
        case character
        /// A word that is one only beside another character: `a`, `I`, `oh`, `double`, `dash`.
        case companion
    }

    static let numberWords: Set<String> = [
        "zero", "oh", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty", "thirty", "forty",
        "fifty", "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "million", "billion",
    ]
    static let multiples: Set<String> = ["double", "triple"]
    private static let symbols: Set<String> = [
        "slash", "backslash", "colon", "equals", "plus", "minus", "hyphen", "tilde", "star", "asterisk", "hash",
    ]
    private static let companions = multiples.union(SpokenSymbols.symbolWords).union([
        "a", "i", "oh", "point", "hundred", "thousand", "million", "billion",
    ])

    /// One letter, but not the article `a`, or a number word.
    static func isPiece(_ word: String) -> Bool {
        if word.count == 1 { return word != "a" && word.first?.isLetter == true }
        return numberWords.contains(word.lowercased())
    }

    /// The kind of a lower-case word, or nil when it is no part of a code.
    static func kind(_ word: String) -> Kind? {
        if companions.contains(word) { return .companion }
        if numberWords.contains(word) || symbols.contains(word) || (word.count == 1 && word.allSatisfy(\.isLetter)) {
            return .character
        }
        return word.contains(where: \.isNumber) && !word.contains(where: \.isLetter) ? .character : nil
    }
}
