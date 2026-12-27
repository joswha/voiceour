import Foundation
import VoiceCore
import VoiceMac

/// The stop pipeline: ASR, deterministic cleanup, optional local polish, insertion,
/// term suggestion retrieval and session telemetry. It consumes the single
/// per-utterance `VocabularySnapshot` compiled before ASR.
///
/// Extracted from `DictationCoordinator` as an extension rather than a separate
/// collaborator because every member here publishes to the coordinator's
/// main-actor UI state. Members that were `private` are now `internal`: Swift
/// scopes `private` to one file, so an extension in another file cannot see them.
@MainActor
extension DictationCoordinator {
    /// Maps retriever candidates over `transcript` into suggestion-only entries.
    /// Skips spans that already read as their canonical and de-duplicates by
    /// term + surface so the pending list stays free of overlapping repeats.
    nonisolated static func suggestions(in transcript: String, snapshot: VocabularySnapshot) -> [TermSuggestion] {
        let characters = Array(transcript)
        var results: [TermSuggestion] = []
        var seen = Set<String>()
        for candidate in CandidateRetriever.retrieve(in: transcript, snapshot: snapshot) {
            if let suggestion = suggestion(for: candidate, characters: characters, seen: &seen) {
                results.append(suggestion)
            }
        }
        return results
    }

    nonisolated static func suggestion(
        for candidate: TermCandidate,
        characters: [Character],
        seen: inout Set<String>
    ) -> TermSuggestion? {
        let end = candidate.spanStart + candidate.spanLength
        guard candidate.spanLength > 0,
            candidate.spanStart >= 0,
            end <= characters.count
        else { return nil }
        let misheard = String(characters[candidate.spanStart..<end])
            .trimmingCharacters(in: .whitespacesAndNewlines)
        guard !misheard.isEmpty else { return nil }
        // A span that already reads as the canonical needs no correction.
        if misheard.lowercased() == candidate.canonical.lowercased() { return nil }
        // Never offer a rule the glossary would refuse to apply. Accepting a
        // suggestion writes an unconditional rewrite of every future utterance,
        // so a surface that cannot generalize is not a correction the user can
        // meaningfully consent to — offering it produced four live digit rules
        // in one 22-second click-through.
        guard Glossary.aliasCanGeneralize(misheard, canonical: candidate.canonical) else { return nil }
        let dedupeKey = "\(candidate.termId)|\(misheard.lowercased())"
        guard seen.insert(dedupeKey).inserted else { return nil }
        return TermSuggestion(
            id: "\(candidate.termId)|\(candidate.spanStart)|\(candidate.spanLength)",
            misheard: misheard,
            canonical: candidate.canonical,
            termId: candidate.termId
        )
    }

    func repairEngine(for activeTerms: [ProtectedTerm]) -> VocabularyRepairEngine? {
        guard !activeTerms.isEmpty else { return nil }
        let canonicals = activeTerms.map(\.canonical)
        if let cachedVocabularyRepairEngine,
            cachedVocabularyRepairEngine.canonicals == canonicals
        {
            return cachedVocabularyRepairEngine.engine
        }

        let vocabulary = RepairVocabulary.fromActiveTerms(
            activeTerms,
            ordinaryWords: RepairVocabulary.bundledOrdinaryWords
        )
        let engine = VocabularyRepairEngine(vocabulary: vocabulary)
        cachedVocabularyRepairEngine = CachedVocabularyRepairEngine(
            canonicals: canonicals,
            engine: engine
        )
        return engine
    }

    func removeTemporaryAudio(_ audioURL: inout URL?) {
        guard let url = audioURL else { return }
        do {
            try temporaryAudioRemover(url)
            audioURL = nil
        } catch {
            do {
                try temporaryAudioRemover(url)
                audioURL = nil
            } catch {
                // Leave local ownership intact when both attempts fail.
            }
        }
    }

    func finishCancelledProcessing(generation: AsyncGenerationGate.Token) {
        state = .cancelled
        refreshTarget()
        resetToIdleWhenInactive(generation: generation)
    }

    /// Ends a take that held no words the way a cancel ends, and says so apart from one: the
    /// user did not ask for this.
    private func finishEmptyTake(generation: AsyncGenerationGate.Token) {
        lastTakeWasEmpty = true
        finishCancelledProcessing(generation: generation)
    }

    /// Ends a failed or cancelled stop path.
    ///
    /// `discardRecording()` is called here, on the one path that owns the recorder
    /// for this session. A throw before `recorder.stop()` returned — a cancellation
    /// that landed mid-finalize, a capture that failed — otherwise leaves the
    /// microphone session running and its WAV on disk with nothing left to claim
    /// them. It is idempotent and identity-checked, so calling it after a
    /// successful stop is a no-op.
    func finishFailedProcessing(
        generation: AsyncGenerationGate.Token,
        state failedState: SessionState,
        failure: UserFacingDictationFailure? = nil
    ) async {
        await recorder.discardRecording()
        await restoreSystemAudioIfNeeded()
        guard generations.isCurrent(generation) else { return }
        if failedState == .cancelled {
            finishCancelledProcessing(generation: generation)
            return
        }
        state = failedState
        lastFailure = failure
        errorMessage = failure?.cause
        refreshTarget()
    }

    /// Keeps wire diagnostics and transport failures on the app's existing recovery taxonomy.
    private func processingFailureDetails(for error: Error) -> (code: ASRErrorCode, detail: String?) {
        if let message = error as? ASRErrorMessage {
            return (message.code, message.detail)
        }
        guard let clientError = error as? SidecarASRClientError else {
            return (.internalError, error.localizedDescription)
        }
        switch clientError {
        case .protocolError(let message):
            return (message.code, message.detail)
        case .timeout:
            return (.timeout, nil)
        case .launchFailed(let detail), .processExited(let detail), .writeFailed(let detail):
            return (.backendUnavailable, detail)
        case .noHello:
            return (.backendUnavailable, "The speech engine did not send a greeting.")
        case .incompatibleHello:
            return (.incompatibleProtocol, "The speech engine sent an incompatible greeting.")
        case .unexpectedMessage(let type):
            return (.incompatibleProtocol, "Unexpected speech engine response: \(type)")
        }
    }

    /// Only cancellation can abort delivery. A refusal the repair cannot rescue, or a failure, records why the
    /// deterministic text won, never the rejected candidate or a raw error message.
    private func requestPolish(
        _ source: String, using polisher: any TranscriptPolishing, activeTerms: [ProtectedTerm]
    ) async throws -> (text: String, record: PolishRecord) {
        let span = StopPath.signposter.beginInterval(StopPath.Stage.polish)
        defer { StopPath.signposter.endInterval(StopPath.Stage.polish, span) }
        let started = runtime.now()
        func elapsedMs() -> Int { Int(runtime.now().timeIntervalSince(started) * 1000) }

        let candidate: PolishedTranscript
        do {
            let timeoutMs = PolishPolicy.timeoutMs(forWords: WordCount.count(in: source))
            candidate = try await polisher.polish(source, timeoutMs: timeoutMs)
            try Task.checkCancellation()
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            let failure: String
            switch processingFailureDetails(for: error).code {
            case .cancelled: throw CancellationError()
            case .timeout: failure = "timeout"
            case .modelNotInstalled, .modelLoadFailed, .backendUnavailable: failure = "unavailable"
            default: failure = "error"
            }
            return (source, PolishRecord(outcome: .failed, failure: failure, ms: elapsedMs()))
        }

        // The guard and the repair are pure text work whose cost grows with the dictation; they stay off the
        // main actor so a long transcript cannot stall the UI or Escape.
        let output = candidate.text
        let surfaces = activeTerms.map(\.canonical)
        let decision = await Task.detached(priority: .userInitiated) {
            let refusal = PolishGuard.refusal(source: source, output: output, protectedSurfaces: surfaces)
            // A refused rewrite can still be delivered once the edits the guard objects to are put back.
            let repaired = refusal.flatMap { _ in
                PolishRepair.repaired(source: source, output: output, protectedSurfaces: surfaces)?.text
            }
            return (refusal: refusal, repaired: repaired)
        }.value
        let outcome: PolishRecord.Outcome
        if decision.refusal == nil {
            outcome = output == source ? .unchanged : .applied
        } else {
            outcome = decision.repaired == nil ? .refused : .applied
        }
        let record = PolishRecord(
            outcome: outcome, refusal: decision.refusal, model: candidate.model, promptVersion: candidate.promptVersion,
            ms: elapsedMs(), source: outcome == .applied ? source : nil, repaired: decision.repaired.map { _ in true }
        )
        return (outcome == .applied ? decision.repaired ?? output : source, record)
    }

    func processStop(generation: AsyncGenerationGate.Token, stopReleaseStarted: Date) async {
        var audioURL: URL?
        defer { removeTemporaryAudio(&audioURL) }
        // The host's focused pane, or why it could not be read, captured
        // before the paste. Handed to `startAgentSessionBinding` once the
        // outcome is recorded, or to `startNoteSessionLink` once a note is
        // saved; every exit before that cancels it.
        var agentFocusCapture: (task: Task<Result<AgentFocusCapture, AgentLinkMiss>, Never>, boundAt: Date)?
        defer { agentFocusCapture?.task.cancel() }
        // The mute resolves concurrently with recorder start; await the pending
        // decision so the recorded session captures the true muted state even
        // when stop outruns the mute's flag publication.
        let mutedDuringCapture = await pendingMuteResult?.value ?? false
        let totalSpan = StopPath.signposter.beginInterval(StopPath.Stage.total)
        defer { StopPath.signposter.endInterval(StopPath.Stage.total, totalSpan) }
        do {
            try ensureCurrentProcessing(generation)
            let finalizeSpan = StopPath.signposter.beginInterval(StopPath.Stage.finalizeAudio)
            let audio = try await recorder.stop()
            StopPath.signposter.endInterval(StopPath.Stage.finalizeAudio, finalizeSpan)
            audioURL = audio.url
            // Audio comes back the moment capture ends, not when transcription
            // finishes. Every other restore path is a safety net for a throw that
            // beat this point; the restore is idempotent per session. Started, not
            // awaited: its 120 ms volume fade does not gate transcription, and
            // awaiting it here delayed every ASR call on a muted session by longer
            // than the inference itself.
            let systemAudioRestored = beginSystemAudioRestore()
            playListeningEndedCue(after: systemAudioRestored, wasMuted: mutedDuringCapture)
            try ensureCurrentProcessing(generation)

            // No-speech gate, before inference rather than after. ASR models do not
            // return nothing for noise, they invent: 8 s of quiet dither measured
            // here yields "Esta mañana está en su mayor mayor mayor." from the
            // default backend and "嗯。" from ark-0.6b. `shouldSkipTranscript` cannot
            // catch that because it is not whitespace, and this app pastes it into
            // the user's document. Placing the gate here also saves the inference.
            if DictationPolicy.capturedSpeechIsAbsent(
                telemetry: audio.telemetry,
                isSynthetic: audio.isSynthetic
            ) {
                finishEmptyTake(generation: generation)
                return
            }

            // One vocabulary snapshot per utterance, compiled here and held for
            // the rest of the stop path. `settings.glossary` stays mutable across
            // the ASR await, so compiling again later let an edit mid-transcription
            // make the glossary cleanup and suggestion retrieval disagree.
            let vocabularySpan = StopPath.signposter.beginInterval(StopPath.Stage.vocabulary)
            let vocabulary = VocabularyCompiler.compile(
                persistent: settings.glossary,
                ephemeral: []
            )
            StopPath.signposter.endInterval(StopPath.Stage.vocabulary, vocabularySpan)

            // Spotting rides the transcribe call: the sidecar searches the decode's own logits
            // for every target's spellings, and the text stage alone decides what changes.
            let activeTerms = vocabulary.terms
            let spotTargets =
                settings.cleanupEnabled
                ? TermSpotTargets(terms: activeTerms, ordinaryWords: RepairVocabulary.bundledOrdinaryWords) : nil

            state = .transcribing
            let asrStarted = runtime.now()
            let result = try await asr.transcribe(
                audio,
                timeoutMs: 30_000,
                spotTerms: spotTargets?.spotTerms ?? []
            )
            let asrMs = Int(runtime.now().timeIntervalSince(asrStarted) * 1000)
            try ensureCurrentProcessing(generation)
            removeTemporaryAudio(&audioURL)

            state = .cleaning
            let cleanupSpan = StopPath.signposter.beginInterval(StopPath.Stage.cleanup)
            let rawTranscript = result.transcript.text
            let textStage = DictationTextStage.apply(
                rawTranscript,
                spotting: spotTargets.map { TermSpotEvidence(transcript: result.transcript, targets: $0) },
                cleanupEnabled: settings.cleanupEnabled,
                glossary: activeTerms,
                repairEngine: settings.cleanupEnabled ? repairEngine(for: activeTerms) : nil
            )
            let englishRules = DictationLanguage.usesEnglishRules(textStage.language)
            let deterministic = textStage.text
            StopPath.signposter.endInterval(StopPath.Stage.cleanup, cleanupSpan)
            try ensureCurrentProcessing(generation)

            if DictationPolicy.shouldSkipTranscript(deterministic) {
                finishEmptyTake(generation: generation)
                return
            }

            // A rewrite must neither manufacture nor erase the spoken note command.
            // Only the later delivery snapshot decides whether that command takes effect.
            let note =
                captureIntent == .note
                ? deterministic : NotePrefix.strip(from: deterministic, language: textStage.language)
            var polished: (text: String, record: PolishRecord)?
            if let polisher, settings.cleanupEnabled, captureIntent == .deliver,
                PolishPolicy.applies(to: deterministic, language: textStage.language), note == nil
            {
                // A fresh look at the target, so a password field never reaches the model.
                // The Accessibility read can stall on an unresponsive app; it runs off the main
                // actor so Escape stays live, and the session is rechecked once it returns.
                let tracker = tracker
                let secure = await Task.detached(priority: .userInitiated) {
                    tracker.snapshot().safety == .secure
                }.value
                try ensureCurrentProcessing(generation)
                if !secure {
                    polished = try await requestPolish(deterministic, using: polisher, activeTerms: activeTerms)
                }
            }
            try ensureCurrentProcessing(generation)
            var finalText = polished?.text ?? deterministic
            lastTranscript = finalText
            let stages = SessionStageTimings(
                captureMs: audio.meta.durationMs,
                asrMs: asrMs,
                insertMs: nil,
                startLatencyMs: recorder.lastStartLatencyMs(),
                asrBackendId: result.backendId,
                asrLoadMs: result.timingsMs.load,
                asrInferenceMs: result.timingsMs.inference,
                asrTotalMs: result.timingsMs.total
            )
            // The decoder's least sure word, from the RAW transcript's words —
            // cleanup may have rewritten them, and the evidence must name what
            // the model actually emitted. Unconditional: the score itself
            // conveys strength, so no display threshold is applied here.
            let leastConfidentWord = (result.transcript.segments?.flatMap { $0.words ?? [] } ?? [])
                .compactMap { word in word.confidence.map { (text: word.text, score: $0) } }
                .min { $0.score < $1.score }
                .map { LeastConfidentWord(text: $0.text, score: $0.score) }
            // The delivery target decides whether this dictation is recorded at all,
            // so it is snapshotted before the journal rather than just before the
            // paste. `PasteboardInserter` re-checks target identity itself before it
            // writes the pasteboard and again before posting Cmd-V, so an app switch
            // inside this window still degrades to copy-only rather than pasting
            // somewhere unintended. A session started as a note has no delivery
            // to get ready for; a spoken note cannot know it is one until the
            // target is read, and the target also decides whether it may be one.
            if captureIntent == .deliver {
                state = .readyToInsert
            }
            let insertionTarget = tracker.snapshot()
            updateTargetLabel(for: insertionTarget)
            // Started before the journal write and the paste, so the pane that
            // had focus is read before the text lands; the binding task compares
            // it with the pane that has focus after.
            if agentSessionBindingApplies(to: insertionTarget) {
                let sessions = agentSessions
                agentFocusCapture = (
                    task: Task { await sessions.capture(target: insertionTarget) },
                    boundAt: runtime.now()
                )
            }

            if let note, captureIntent == .note || insertionTarget.safety != .secure {
                // Delivered nowhere: no History row, no ledger fold, no
                // pasteboard write, no paste. The focus capture above is the
                // one thing it shares with a delivery, handed to the note's
                // link or cancelled by the `defer`.
                lastTranscript = note
                guard let noteID = recordNote(text: note, captureSeconds: Double(audio.meta.durationMs) / 1000)
                else {
                    finishCancelledProcessing(generation: generation)
                    return
                }
                completeFirstRun()
                if !Task.isCancelled, generations.isCurrent(generation) {
                    lastSavedNoteID = noteID
                }
                if let capture = agentFocusCapture {
                    agentFocusCapture = nil
                    startNoteSessionLink(noteID: noteID, target: insertionTarget, before: capture.task)
                }
                state = .noteSaved
                refreshTarget()
                resetToIdleWhenInactive(generation: generation)
                return
            }

            // Focus may have moved to a secure field while the polisher was running.
            if insertionTarget.safety == .secure, polished?.record.outcome == .applied {
                finalText = deterministic
                lastTranscript = finalText
            }

            // A secure field is the one target whose text must not outlive the
            // dictation. The transcript is still delivered — concealed, copy-only —
            // but nothing about it is written to history: a password the user spoke
            // into a password field would otherwise sit in plain text in
            // recent-sessions.json, searchable, until 500 dictations evicted it.
            let sessionID: RecentSession.ID?
            if insertionTarget.safety == .secure {
                sessionID = nil
            } else {
                let journalSpan = StopPath.signposter.beginInterval(StopPath.Stage.journal)
                // Both durable records, folded in one main-actor turn and then
                // written through the one ordered tail, so they agree about what
                // happened at every instant Home can read them: a secure target
                // reaches neither, and every delivery disposition reaches both —
                // the words were spoken and transcribed whether or not the paste
                // landed.
                sessionID = await recordDeliveredDictation(
                    text: finalText,
                    rawTranscript: rawTranscript,
                    polish: polished?.record,
                    mutedDuringCapture: mutedDuringCapture,
                    stages: stages,
                    leastConfidentWord: leastConfidentWord,
                    deliveredTo: insertionTarget.bundleId.map {
                        DictationAppIdentity(bundleId: $0, name: insertionTarget.appName)
                    }
                )
                StopPath.signposter.endInterval(StopPath.Stage.journal, journalSpan)
                try ensureCurrentProcessing(generation)
            }

            // The first run ends here: one line below the two durable records and
            // one line outside the branch that writes them. Every gate that makes
            // this a real dictation has already held — the no-speech gate, the empty
            // transcript gate, every generation check — and a secure target, which
            // reaches neither record, passes through this line exactly like a
            // journalled one. See `completeFirstRun()`.
            completeFirstRun()

            let insertStarted = runtime.now()
            let insertSpan = StopPath.signposter.beginInterval(StopPath.Stage.insert)
            let outcome = await inserter.insert(finalText, into: insertionTarget)
            StopPath.signposter.endInterval(StopPath.Stage.insert, insertSpan)
            let insertMs = Int(runtime.now().timeIntervalSince(insertStarted) * 1000)
            let stopReleaseToInsertionOutcomeMs = Int(runtime.now().timeIntervalSince(stopReleaseStarted) * 1000)
            // Publish before the durable checkpoint so the UI sees the outcome
            // while a snapshot write is still in flight, but only for the
            // session still on screen: a cancel that raced the insertion must
            // not resurrect an outcome, even though the completed side effect
            // below is still recorded in history.
            let outcomeIsCurrent = !Task.isCancelled && generations.isCurrent(generation)
            if outcomeIsCurrent {
                lastOutcome = outcome
                lastDeliveredRowID = sessionID
                lastDeliveredApp = Self.deliveredAppName(for: insertionTarget)
                lastDeliveredBundleID = insertionTarget.bundleId
            }
            await updateRecentSessionOutcome(
                id: sessionID,
                outcome: RecentSessionOutcomeMetadata(outcome: outcome, target: insertionTarget),
                insertMs: insertMs,
                stopReleaseToInsertionOutcomeMs: stopReleaseToInsertionOutcomeMs
            )
            // Started, never awaited: delivery, state and suggestions do not wait
            // for the binding, and a cancel of this session leaves it running.
            if let capture = agentFocusCapture {
                agentFocusCapture = nil
                startAgentSessionBinding(
                    rowID: sessionID,
                    target: insertionTarget,
                    outcome: outcome,
                    boundAt: capture.boundAt,
                    before: capture.task
                )
            }
            try ensureCurrentProcessing(generation)
            // Suggestion-only: propose term corrections for the completed
            // dictation. Never edits finalText or the inserted target. The
            // fallback scan is O(spans x terms x aliases) (~0.4-2.9 s at 40
            // words on a 57-term glossary), so it runs off the main actor and
            // commits only if no newer session has started: start() takes a new
            // .recordingStart token, and cancel/error paths invalidate .processing.
            let spawnStartToken = generations.currentToken(.recordingStart)
            suggestionTask?.cancel()
            // Retrieval matches English phonetics; another language's words would
            // only propose rules the user has no reason to accept.
            if englishRules {
                suggestionTask = Task.detached(priority: .utility) { [weak self, deterministic, vocabulary] in
                    let suggestions = Self.suggestions(in: deterministic, snapshot: vocabulary)
                    await MainActor.run { [weak self] in
                        guard let self,
                            !Task.isCancelled,
                            self.generations.isCurrent(generation),
                            self.generations.isCurrent(spawnStartToken)
                        else { return }
                        self.pendingSuggestions = suggestions
                    }
                }
            }
            state = DictationPolicy.sessionState(for: outcome)
            refreshTarget()
            resetToIdleWhenInactive(generation: generation)
        } catch is CancellationError {
            await finishFailedProcessing(
                generation: generation,
                state: .cancelled
            )
        } catch let error as RecorderError {
            let reason: String
            if case .captureFailed(let latched) = error {
                reason = latched
            } else {
                reason = error.localizedDescription
            }
            await finishFailedProcessing(
                generation: generation,
                state: .error(.internalError),
                failure: .captureFailed(reason: reason)
            )
        } catch {
            let failure = processingFailureDetails(for: error)
            await finishFailedProcessing(
                generation: generation,
                state: .error(failure.code),
                failure: UserFacingDictationFailure(
                    code: failure.code,
                    detail: failure.detail,
                    acquisitionFraction: modelDownloadFraction
                )
            )
        }
    }
}
