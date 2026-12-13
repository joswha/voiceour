import Foundation

/// Rescues a rewrite the guard refused, without a model: puts the source's text back for the edit the guard's
/// objection names, then asks the guard again.
///
/// Each round splits both texts at whitespace and aligns their words as the guard compares them, with
/// `difflib.SequenceMatcher` semantics (no junk heuristic). The edit holding what the objection gained (`+`) or
/// lost (`-`) is reverted: a word substitution or addition takes its whole output sentence back to the source;
/// a pure loss, a punctuation or capital change and a list marker stay local. A restoration that would bring back
/// a repeated phrase or a spoken ordinal in front of a list marker is declined, and so is a revert that would break
/// a list the rewrite laid out.
public enum PolishRepair: Sendable {
    /// The most edits one repair reverts before it gives up.
    public static let maximumRounds = 4

    /// The rewrite with the edits the guard objected to put back, and the number of reverts. Returned only when
    /// the guard accepts it with the same protected surfaces and its words differ from the source's. Nil when
    /// the guard accepts `output` as it is, when an objection names no edit, when a revert would restore a
    /// repeated phrase or an ordinal before a list or would break a list, or when `maximumRounds` reverts are
    /// still refused.
    public static func repaired(
        source: String, output: String, protectedSurfaces: [String] = []
    ) -> (text: String, rounds: Int)? {
        let attempt = attempt(source: source, output: output, protectedSurfaces: protectedSurfaces)
        return attempt.status == .repaired ? (attempt.text, attempt.rounds) : nil
    }

    /// How an attempt ended. Raw values are the lab prototype's status names, for parity runs.
    package enum Status: String, Sendable {
        case accepted, repaired, unlocated, unaligned
        case revertedToInput = "reverted_to_input"
        case stillRefused = "still_refused"
        case unsafeRestore = "unsafe_restore"
        case noProgress = "no_progress"
    }

    /// `text` is what the app would deliver: `output` when accepted, the repair when repaired, else `source`.
    /// `rounds` counts the reverts made, whether or not the guard accepted the last one.
    package struct Attempt: Sendable {
        package var status: Status
        package var text: String
        package var rounds: Int
    }

    package static func attempt(source: String, output: String, protectedSurfaces: [String] = []) -> Attempt {
        let before = units(in: source)
        let beforeKeys = before.map { fold($0.word) }
        var text = output
        var rounds = 0
        func end(_ status: Status) -> Attempt { Attempt(status: status, text: source, rounds: rounds) }
        while let verdict = PolishGuard.diagnosis(source: source, output: text, protectedSurfaces: protectedSurfaces) {
            if rounds == maximumRounds { return end(.stillRefused) }
            guard let target = Target(verdict.refusal, verdict.cause) else { return end(.unlocated) }
            let after = units(in: text)
            let afterKeys = after.map { fold($0.word) }
            guard let edits = edits(before, beforeKeys, after, afterKeys) else { return end(.unaligned) }
            guard let edit = locate(target, in: edits, before, beforeKeys, after, afterKeys) else {
                return end(.unlocated)
            }
            guard let scope = coupledScope(edit, beforeKeys, after, afterKeys) else { return end(.unsafeRestore) }
            let chosen = scope == .sentence ? sentenceEdits(around: edit, edits, after) : [edit]
            if chosen.contains(where: { breaksList($0, in: after) }) { return end(.unsafeRestore) }
            let revised = join(revert(chosen, from: before, in: after))
            if revised.unicodeScalars.elementsEqual(text.unicodeScalars) { return end(.noProgress) }
            text = revised
            rounds += 1
        }
        if rounds == 0 { return Attempt(status: .accepted, text: output, rounds: 0) }
        if before.map(\.word) == units(in: text).map(\.word) { return end(.revertedToInput) }
        return Attempt(status: .repaired, text: text, rounds: rounds)
    }

    // MARK: Words

    /// Words compare as Unicode scalars, as Python strings do, never by canonical equivalence.
    private typealias Word = [Unicode.Scalar]

    /// A whitespace-separated word and the break before it: 0 a space or the start, 1 a newline, 2 a blank line.
    private struct Unit {
        var breaks: Int
        var word: Word
    }

    private static func units(in text: String) -> [Unit] {
        var result: [Unit] = []
        var word = Word()
        var newlines = 0
        for scalar in text.unicodeScalars {
            if isSpace(scalar) {
                if !word.isEmpty {
                    result.append(Unit(breaks: result.isEmpty ? 0 : min(newlines, 2), word: word))
                    word.removeAll(keepingCapacity: true)
                    newlines = 0
                }
                if scalar == "\n" { newlines += 1 }
            } else {
                word.append(scalar)
            }
        }
        if !word.isEmpty { result.append(Unit(breaks: result.isEmpty ? 0 : min(newlines, 2), word: word)) }
        return result
    }

    private static func join(_ units: [Unit]) -> String {
        var scalars = String.UnicodeScalarView()
        for (index, unit) in units.enumerated() {
            if index > 0 {
                scalars.append(contentsOf: (unit.breaks == 2 ? "\n\n" : unit.breaks == 1 ? "\n" : " ").unicodeScalars)
            }
            scalars.append(contentsOf: unit.word)
        }
        return String(scalars)
    }

    private static let edges = Set(".,;:!?…()[]{}\"'“”‘’«»—–".unicodeScalars)
    private static let closers = Set("\"'”’)]»".unicodeScalars)
    private static let negations = Set(
        ["not", "no", "never", "none", "nothing", "nobody", "nowhere", "neither", "nor", "without", "cannot"]
            .map { Word($0.unicodeScalars) })
    private static let ordinals = Set(
        ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]
            .map { Word($0.unicodeScalars) })
    private static let contractedNot = Word("n't".unicodeScalars)

    /// The guard's token text: trailing edge marks off, then leading ones, except a dot before a word character.
    private static func strip(_ word: Word) -> ArraySlice<Unicode.Scalar> {
        var end = word.endIndex
        while end > word.startIndex && edges.contains(word[end - 1]) { end -= 1 }
        var start = word.startIndex
        while start < end && edges.contains(word[start]) {
            if word[start] == ".", end - start > 1, isWordCharacter(word[start + 1]) { break }
            start += 1
        }
        return word[start..<end]
    }

    private static func fold(_ word: Word) -> Word {
        lower(strip(word)).map { $0 == "’" ? "'" : $0 }
    }

    private static func leading(_ word: Word) -> (marks: ArraySlice<Unicode.Scalar>, body: ArraySlice<Unicode.Scalar>) {
        var index = word.startIndex
        while index < word.endIndex && edges.contains(word[index]) {
            if word[index] == ".", index + 1 < word.endIndex, isWordCharacter(word[index + 1]) { break }
            index += 1
        }
        return (word[..<index], word[index...])
    }

    private static func trailing(_ word: Word) -> (body: ArraySlice<Unicode.Scalar>, marks: ArraySlice<Unicode.Scalar>)
    {
        var end = word.endIndex
        while end > word.startIndex && edges.contains(word[end - 1]) { end -= 1 }
        return (word[..<end], word[end...])
    }

    private static func endsSentence(_ word: Word) -> Bool {
        guard let last = word.last(where: { !closers.contains($0) }) else { return false }
        return last == "." || last == "?" || last == "!"
    }

    /// A list marker standing alone: `-`, `*`, `•`, or decimal digits followed by `.` or `)`.
    private static func isMarker(_ word: Word) -> Bool {
        if word.count == 1 { return word[0] == "-" || word[0] == "*" || word[0] == "•" }
        guard let last = word.last, last == "." || last == ")", word.count > 1 else { return false }
        return word.dropLast().allSatisfy { $0.properties.generalCategory == .decimalNumber }
    }

    // Python's character classes (`str.isspace`, `isalnum`, `islower`) and its case mappings, Final_Sigma included.

    private static func isSpace(_ scalar: Unicode.Scalar) -> Bool {
        switch scalar.value {
        case 0x09...0x0D, 0x1C...0x20, 0x85, 0xA0, 0x1680, 0x2000...0x200A, 0x2028, 0x2029, 0x202F, 0x205F, 0x3000:
            true
        default:
            false
        }
    }

    private static func isWordCharacter(_ scalar: Unicode.Scalar) -> Bool {
        if scalar == "_" { return true }
        switch scalar.properties.generalCategory {
        case .uppercaseLetter, .lowercaseLetter, .titlecaseLetter, .modifierLetter, .otherLetter: return true
        default: return scalar.properties.numericType != nil
        }
    }

    private static func lower(_ word: ArraySlice<Unicode.Scalar>) -> Word {
        var result = Word()
        result.reserveCapacity(word.count)
        for index in word.indices {
            let scalar = word[index]
            switch scalar.value {
            case 0x41...0x5A: result.append(Unicode.Scalar(UInt8(scalar.value + 32)))
            case 0..<0x80: result.append(scalar)
            case 0x3A3: result.append(finalSigma(word, at: index) ? "\u{3C2}" : "\u{3C3}")
            default: result.append(contentsOf: scalar.properties.lowercaseMapping.unicodeScalars)
            }
        }
        return result
    }

    /// A capital sigma after a cased letter and before none, skipping case-ignorable marks, lowers to `ς`.
    private static func finalSigma(_ word: ArraySlice<Unicode.Scalar>, at index: Int) -> Bool {
        guard let previous = word[..<index].last(where: { !$0.properties.isCaseIgnorable }),
            previous.properties.isCased
        else { return false }
        guard let next = word[(index + 1)...].first(where: { !$0.properties.isCaseIgnorable }) else { return true }
        return !next.properties.isCased
    }

    private static func upper(_ scalar: Unicode.Scalar) -> Word {
        if (0x61...0x7A).contains(scalar.value) { return [Unicode.Scalar(UInt8(scalar.value - 32))] }
        return Word(scalar.properties.uppercaseMapping.unicodeScalars)
    }

    // MARK: Alignment

    /// Source span `i1..<i2` became output span `j1..<j2`; `surface` marks one aligned word whose punctuation or
    /// case alone changed.
    private struct Edit: Equatable {
        let i1, i2, j1, j2: Int
        let surface: Bool
    }

    /// Pairs scanned per alignment before a repair gives up. Real dictations of 1,000 words take well under 1% of
    /// it; only text built from a few repeated words with scattered changes approaches it.
    private static let alignmentBudget = 20_000_000

    /// The unequal spans of the folded words, then each aligned word whose raw text differs, in source order.
    private static func edits(_ before: [Unit], _ beforeKeys: [Word], _ after: [Unit], _ afterKeys: [Word]) -> [Edit]? {
        var ids: [Word: Int] = [:]
        func id(_ key: Word) -> Int {
            if let known = ids[key] { return known }
            ids[key] = ids.count
            return ids.count - 1
        }
        let a = beforeKeys.map(id)
        let b = afterKeys.map(id)
        guard let blocks = matchingBlocks(a, b, symbols: ids.count) else { return nil }
        // Opcodes come in increasing source and output order, so this list needs no sort.
        var found: [Edit] = []
        var i = 0
        var j = 0
        for block in blocks {
            if i < block.i || j < block.j { found.append(Edit(i1: i, i2: block.i, j1: j, j2: block.j, surface: false)) }
            for offset in 0..<block.size where before[block.i + offset].word != after[block.j + offset].word {
                let (si, sj) = (block.i + offset, block.j + offset)
                found.append(Edit(i1: si, i2: si + 1, j1: sj, j2: sj + 1, surface: true))
            }
            i = block.i + block.size
            j = block.j + block.size
        }
        return found
    }

    /// `SequenceMatcher.get_matching_blocks()` without junk: the longest match in each open range, earliest in
    /// `a` then in `b`, split around with an explicit stack, sorted, adjacent blocks merged, and the end sentinel.
    private static func matchingBlocks(_ a: [Int], _ b: [Int], symbols: Int) -> [(i: Int, j: Int, size: Int)]? {
        var positions = Array(repeating: [Int](), count: symbols)
        for (j, symbol) in b.enumerated() { positions[symbol].append(j) }
        // Run lengths of the previous and current row, indexed by output position + 1; touched cells are cleared.
        var previous = Array(repeating: 0, count: b.count + 1)
        var current = previous
        var previousTouched: [Int] = []
        var currentTouched: [Int] = []
        var budget = alignmentBudget

        var blocks: [(i: Int, j: Int, size: Int)] = []
        var pending = [(alo: 0, ahi: a.count, blo: 0, bhi: b.count)]
        while let range = pending.popLast() {
            var best = (i: range.alo, j: range.blo, size: 0)
            for i in range.alo..<range.ahi {
                let row = positions[a[i]]
                let start = firstIndex(in: row, notBelow: range.blo)
                var index = start
                while index < row.count, row[index] < range.bhi {
                    let j = row[index]
                    let size = previous[j] + 1
                    current[j + 1] = size
                    currentTouched.append(j + 1)
                    if size > best.size { best = (i - size + 1, j - size + 1, size) }
                    index += 1
                }
                budget -= index - start
                if budget < 0 { return nil }
                for cell in previousTouched { previous[cell] = 0 }
                swap(&previous, &current)
                swap(&previousTouched, &currentTouched)
                currentTouched.removeAll(keepingCapacity: true)
            }
            for cell in previousTouched { previous[cell] = 0 }
            previousTouched.removeAll(keepingCapacity: true)
            // Without junk the best match cannot grow at either end, so difflib's extension loops are no-ops.
            guard best.size > 0 else { continue }
            blocks.append(best)
            if range.alo < best.i && range.blo < best.j {
                pending.append((range.alo, best.i, range.blo, best.j))
            }
            if best.i + best.size < range.ahi && best.j + best.size < range.bhi {
                pending.append((best.i + best.size, range.ahi, best.j + best.size, range.bhi))
            }
        }
        blocks.sort { ($0.i, $0.j, $0.size) < ($1.i, $1.j, $1.size) }

        var merged: [(i: Int, j: Int, size: Int)] = []
        for block in blocks {
            if let last = merged.last, last.i + last.size == block.i, last.j + last.size == block.j {
                merged[merged.count - 1].size += block.size
            } else {
                merged.append(block)
            }
        }
        merged.append((a.count, b.count, 0))
        return merged
    }

    private static func firstIndex(in sorted: [Int], notBelow bound: Int) -> Int {
        var low = 0
        var high = sorted.count
        while low < high {
            let middle = (low + high) / 2
            if sorted[middle] < bound { low = middle + 1 } else { high = middle }
        }
        return low
    }

    // MARK: Locating the objection

    /// What the guard's cause names, on the source side (`lost`) or the output side.
    private struct Target {
        enum Kind {
            case question, negation
            case word(exact: Word, lowered: Word)
            case phrase([Word])
        }

        let lost: Bool
        let kind: Kind

        /// Empty, format, length and glossary refusals name no word.
        init?(_ refusal: PolishGuard.Refusal, _ cause: String?) {
            switch refusal {
            case .empty, .format, .length, .glossary: return nil
            default: break
            }
            let scalars = Word((cause ?? "").unicodeScalars)
            guard let side = scalars.first, scalars.count > 1 || (side != "+" && side != "-") else { return nil }
            lost = side == "-"
            let body = Word(scalars.dropFirst())
            if body == ["?"] {
                kind = .question
            } else if body == Word("negation".unicodeScalars) {
                kind = .negation
            } else {
                let words = body.split(whereSeparator: PolishRepair.isSpace).map(Word.init)
                if words.count == 1 {
                    kind = .word(exact: words[0], lowered: PolishRepair.lower(words[0][...]))
                } else {
                    kind = .phrase(words.map { PolishRepair.lower($0[...]) })
                }
            }
        }

        func matches(_ word: Word, key: Word) -> Bool {
            switch kind {
            case .question: word.contains("?")
            case .negation:
                PolishRepair.negations.contains(key) || key.suffix(3).elementsEqual(PolishRepair.contractedNot)
            case .word(let exact, let lowered): key == lowered || PolishRepair.strip(word).elementsEqual(exact)
            case .phrase: false
            }
        }
    }

    /// The first edit with more matches on the named side than the other, else the first with any there; for a
    /// phrase, the first occurrence on the named side that an edit overlaps or that an insertion splits.
    private static func locate(
        _ target: Target, in edits: [Edit], _ before: [Unit], _ beforeKeys: [Word], _ after: [Unit],
        _ afterKeys: [Word]
    ) -> Edit? {
        if case .phrase(let sequence) = target.kind {
            let keys = target.lost ? beforeKeys : afterKeys
            let width = sequence.count
            guard keys.count >= width else { return nil }
            for start in 0...(keys.count - width) where keys[start..<(start + width)].elementsEqual(sequence) {
                for edit in edits {
                    let (low, high) = target.lost ? (edit.i1, edit.i2) : (edit.j1, edit.j2)
                    if (low < start + width && high > start) || (low == high && start < low && low < start + width) {
                        return edit
                    }
                }
            }
            return nil
        }
        let sourceHits = before.indices.map { target.matches(before[$0].word, key: beforeKeys[$0]) }
        let outputHits = after.indices.map { target.matches(after[$0].word, key: afterKeys[$0]) }
        func counts(_ edit: Edit) -> (named: Int, other: Int) {
            let source = sourceHits[edit.i1..<edit.i2].count { $0 }
            let output = outputHits[edit.j1..<edit.j2].count { $0 }
            return target.lost ? (source, output) : (output, source)
        }
        return edits.first { counts($0).named > counts($0).other } ?? edits.first { counts($0).named > 0 }
    }

    // MARK: Reverting

    private enum Scope { case edit, sentence }

    /// A word substitution or addition reverts its sentence; a loss, a surface change or a list marker stays
    /// local. Nil declines a restoration that repeats a 2–4 word run or ends in an ordinal before list markers.
    private static func coupledScope(_ edit: Edit, _ beforeKeys: [Word], _ after: [Unit], _ afterKeys: [Word])
        -> Scope?
    {
        if edit.surface { return .edit }
        let restore = beforeKeys[edit.i1..<edit.i2].filter { !$0.isEmpty }
        let listed =
            edit.j1 < edit.j2 && after[edit.j1].breaks > 0 && after[edit.j1..<edit.j2].allSatisfy { isMarker($0.word) }
        if listed, let last = restore.last, ordinals.contains(last) { return nil }
        for width in 2...4 where restore.count >= 2 * width {
            for start in 0...(restore.count - 2 * width)
            where restore[start..<(start + width)].elementsEqual(restore[(start + width)..<(start + 2 * width)]) {
                return nil
            }
        }
        let lexical = (edit.j1..<edit.j2).contains { !isMarker(after[$0].word) && !afterKeys[$0].isEmpty }
        return lexical ? .sentence : .edit
    }

    /// True when reverting `edit` would break a list the rewrite laid out. A revert deletes its output span, so a
    /// list marker at a line start inside the span goes with it and an item loses its place in the list. The one
    /// revert that keeps its markers puts a lead-in back before them, which is right in front of a list and wrong
    /// behind one of its items, where the lead-in would join that item's line.
    private static func breaksList(_ edit: Edit, in after: [Unit]) -> Bool {
        guard !edit.surface, edit.j1 < edit.j2 else { return false }
        let span = edit.j1..<edit.j2
        let listed = after[edit.j1].breaks > 0 && after[span].allSatisfy { isMarker($0.word) }
        if listed && edit.i1 < edit.i2 {
            var lineStart = edit.j1 - 1
            while lineStart > 0 && after[lineStart].breaks == 0 { lineStart -= 1 }
            return isMarker(after[lineStart].word)
        }
        return span.contains { isMarker(after[$0].word) && ($0 == 0 || after[$0].breaks > 0) }
    }

    /// Every word edit touching the output sentences of `edit`. A sentence ends at a line break or after a word
    /// ending in `.`, `?` or `!` before closing marks; an empty output span belongs to the word that follows it.
    private static func sentenceEdits(around edit: Edit, _ edits: [Edit], _ after: [Unit]) -> [Edit] {
        guard !after.isEmpty else { return [edit] }
        var sentence: [Int] = []
        sentence.reserveCapacity(after.count)
        for (index, unit) in after.enumerated() {
            let next = index > 0 && (unit.breaks > 0 || endsSentence(after[index - 1].word))
            sentence.append((sentence.last ?? 0) + (next ? 1 : 0))
        }
        func span(_ edit: Edit) -> ClosedRange<Int> {
            if edit.j1 == edit.j2 {
                let id = sentence[min(edit.j1, after.count - 1)]
                return id...id
            }
            return sentence[edit.j1]...sentence[edit.j2 - 1]
        }
        let target = span(edit)
        let chosen = edits.filter { !$0.surface && span($0).overlaps(target) }
        return chosen.contains(edit) ? chosen : chosen + [edit]
    }

    /// Applies the reverts right to left, so earlier spans keep their positions.
    private static func revert(_ chosen: [Edit], from before: [Unit], in after: [Unit]) -> [Unit] {
        let order = chosen.indices.sorted { left, right in
            let (a, b) = (chosen[left], chosen[right])
            if (a.j1, a.i1) != (b.j1, b.i1) { return (a.j1, a.i1) > (b.j1, b.i1) }
            return left < right
        }
        return order.reduce(after) { units, index in revert(chosen[index], from: before, in: units) }
    }

    /// Puts the source's text back for one edit. The word before takes the source's trailing marks back; a
    /// restored sentence start is capitalized; the word after takes the source's leading marks and first-letter
    /// case back; a lead-in the rewrite replaced by list markers returns before the markers, ending in a colon.
    private static func revert(_ edit: Edit, from before: [Unit], in after: [Unit]) -> [Unit] {
        var output = after
        if edit.surface {
            output[edit.j1].word = before[edit.i1].word
            return output
        }
        let (i1, i2, j1, j2) = (edit.i1, edit.i2, edit.j1, edit.j2)
        var put = Array(before[i1..<i2])
        var rest = Array(output[j2...])
        if j1 > 0 && i1 > 0 {
            output[j1 - 1].word = Word(trailing(output[j1 - 1].word).body + trailing(before[i1 - 1].word).marks)
        }
        var rebuilt: [Unit]
        if put.isEmpty {
            if !rest.isEmpty {
                rest[0].breaks = output[j1].breaks
                if i2 < before.count {
                    let starts = j1 == 0 || rest[0].breaks > 0 || endsSentence(output[j1 - 1].word)
                    restoreStart(of: &rest[0], from: before[i2], sentenceStart: starts)
                }
            }
            rebuilt = Array(output[..<j1]) + rest
        } else {
            let listed = j2 > j1 && output[j1].breaks > 0 && output[j1..<j2].allSatisfy { isMarker($0.word) }
            if listed {
                put[0].breaks = 0
                put[put.count - 1].word = Word(trailing(put[put.count - 1].word).body) + [":"]
            } else {
                put[0].breaks = j1 < output.count ? output[j1].breaks : (j1 > 0 ? before[i1].breaks : 0)
                if j1 == j2 && !rest.isEmpty && i2 < before.count { rest[0].breaks = before[i2].breaks }
            }
            let starts = j1 == 0 || put[0].breaks > 0 || endsSentence(output[j1 - 1].word)
            if starts, let first = put[0].word.first, first.properties.isLowercase {
                put[0].word = upper(first) + put[0].word.dropFirst()
            }
            if !listed && !rest.isEmpty && i2 < before.count {
                let next = endsSentence(put[put.count - 1].word) || rest[0].breaks > 0
                restoreStart(of: &rest[0], from: before[i2], sentenceStart: next)
            }
            rebuilt = Array(output[..<j1]) + put + (listed ? Array(output[j1..<j2]) : []) + rest
        }
        if !rebuilt.isEmpty { rebuilt[0].breaks = 0 }
        return rebuilt
    }

    /// The word after a restored span takes the source's leading marks and first-letter case back, when its
    /// first letter is the source word's.
    private static func restoreStart(of unit: inout Unit, from source: Unit, sentenceStart: Bool) {
        let body = leading(unit.word).body
        let original = leading(source.word)
        guard let first = body.first, lower([first]) == lower(original.body.prefix(1)) else { return }
        let letter = sentenceStart ? upper(first) : Word(original.body.prefix(1))
        unit.word = Word(original.marks) + letter + body.dropFirst()
    }
}
