import Foundation
import Testing
import VoiceCore

@Suite("Transcript polish")
struct TranscriptPolishTests {
    @Test(arguments: [
        ("", false),
        ("  Please book the quiet room for tomorrow.  ", false),
        ("\tPlease book  the\nquiet room for tomorrow morning.  ", true),
        ("Please book the quiet room for tomorrow morning early.", true),
    ])
    func requiresEightWords(text: String, expected: Bool) {
        #expect(PolishPolicy.applies(to: text, language: .english) == expected)
    }

    @Test(arguments: [(0, 2_000), (30, 2_450), (600, 11_000), (2_000, 12_000)])
    func budgetScalesWithLengthAndCapsAtTwelveSeconds(words: Int, expectedMs: Int) {
        #expect(PolishPolicy.timeoutMs(forWords: words) == expectedMs)
    }

    @Test func countsCharactersNotBytesOrUTF16Units() {
        let prefix = "Please keep the original heading on this page: "
        let limit = prefix + String(repeating: "e\u{301}", count: 6_000 - prefix.count)
        #expect(PolishPolicy.applies(to: limit, language: .english))
        #expect(!PolishPolicy.applies(to: limit + "!", language: .english))
    }

    @Test(arguments: DictationLanguage.allCases.map(Optional.some) + [nil])
    func requiresDetectedEnglish(language: DictationLanguage?) {
        let text = "Please check the windows before closing the studio."
        #expect(PolishPolicy.applies(to: text, language: language) == (language == .english))
    }

    @Test(arguments: [
        PolishRecord(outcome: .applied, model: "local", promptVersion: "brief", ms: 17, source: "So, bake it."),
        PolishRecord(outcome: .applied, refusal: .novelty, ms: 30, source: "So, bake it today.", repaired: true),
        PolishRecord(outcome: .unchanged),
        PolishRecord(outcome: .refused, refusal: .identifiers, model: "small", ms: 45),
        PolishRecord(outcome: .failed, failure: "timeout", ms: 5_000),
        PolishRecord(outcome: .failed, failure: "unavailable"),
        PolishRecord(outcome: .failed, failure: "error"),
    ])
    func recordRoundTrip(record: PolishRecord) throws {
        let data = try JSONEncoder().encode(record)
        let decoded = try JSONDecoder().decode(PolishRecord.self, from: data)
        #expect(decoded == record)
        let fields = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
        #expect(fields["promptVersion"] as? String == record.promptVersion)
        #expect(fields["refusal"] as? String == record.refusal?.rawValue)
        #expect(fields["repaired"] as? Bool == record.repaired)
        #expect(fields.keys.contains("source") == (record.outcome == .applied))
    }

    @Test func refusesUnknownHistoryOutcome() {
        let data = Data(#"{"outcome":"deferred","ms":4}"#.utf8)
        #expect(throws: DecodingError.self) { try JSONDecoder().decode(PolishRecord.self, from: data) }
    }
}
