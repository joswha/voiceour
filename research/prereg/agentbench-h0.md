# Voiceour AgentBench: first-use recognition protocol (H0, 2026-12-18)

[Voiceour](../../README.md#model-and-network-contract) ships one local recognizer. This is a research instrument, not a change to that contract. The [September program](../next-program.md) evaluated a Parakeet ensemble and taught terms. Its scores and preregistrations stand on their original inputs. They are **not** the first-use baseline. [Granite spotting wave 2](../granite-ctc-word-spotting-wave2-2026-11-06.md) supplied the targets; it did not measure recognition without hints.

## Decision and endpoints

The objective is to get technical instructions to an agent right the first time, without vocabulary setup. Freeze the incumbent at the [October multilingual Granite Q8_0 pin](../../README.md#model-and-network-contract) and this revision's text stages. A new baseline is a new series. Always compare the same audio bytes in the same order. No reference-derived vocabulary, per-clip prompts, workspace hints, history, personal terms, polish or network inference. Separate:

- **First-use product**: text after the [four deterministic stages](../../docs/text-pipeline.md#text-pipeline) with only the shipped defaults. Compare candidates with the same stages. This is the 10× endpoint. A learned model must not rewrite this text.
- **Recognizer**: raw text before cleanup, without hints or postprocessing. Use this for cross-system comparisons and to attribute gains. Never substitute it for the product endpoint. Report personalized recognition separately.

One opportunity is one distinct, labelled canonical per utterance. A hit requires the exact contiguous spelling, including case, separators and symbols, at identifier boundaries. Do not normalize before matching. Count omissions and wrong spellings as misses; count an empty transcript as missing all its targets. Report **misses / opportunities**, positive rows with every target correct, and explicitly forbidden hits on negative rows, separately. A hallucinated term never buys permission to change another word. Score critical corruptions and unsupported technical insertions independently by review before promotion. Automatic all-target success is not proof of correct intent or negation. Include ambiguous spellings in totals; flag them separately in adjudicated data. Report case-only, composition and remaining errors as surface diagnostics, not acoustic diagnoses.

| Hill | Maximum misses relative to the original incumbent on the same first-use rows | Additional evidence |
| --- | ---: | --- |
| H0 | 1 | Freeze real speech, labels, controls, incumbent and scoring rule. |
| H1 | 1/2 | Survive ordinary-language confusables. |
| H2 | 1/3 | Replicate on unseen terminology families. |
| H3 | 1/5 | Improve general recognition. |
| H4 | 1/10 | Replicate on independent speakers, devices and external comparisons. |

Use integer counts, not rounded percentages. A zero-miss baseline cannot establish a ratio. Never pool synthetic and human rows or let one benchmark mask another. **10× and state of the art are different claims.** For a leadership claim, compare with the strongest available specialist and general systems on identical inputs and settings, naming versions and the comparison class. On a fresh, sealed sample, require a paired one-sided 95% upper bound below zero for the error difference against each challenger, with multiplicity control. For a claimed factor k, require the corresponding bound for `k × candidate misses − incumbent misses` to be nonpositive. Resample whole speakers, keeping sessions intact, and check sensitivity to term families. Preregister sample size and uncertainty method from development data. No population inference from one speaker or a public diagnostic.

## Independent gates

- General English: [nine-set screen](../../docs/benchmarks.md#larger-recognizer-screen--2026-12-12) raw macro U-WER 5.52%; aim ≤5.00%, stretch ≤4.50% on that instrument. Also inspect every split, numbers, negations, silence, deletions, formatting, and the other six supported languages. The [paired promotion gate](../../docs/benchmarks.md#paired-fixed-corpus-promotion-gate) still applies. Zero new unsupported replacements, critical syntax corruptions, runtime failures or nondeterministic transcripts on qualification data.
- Efficiency: same Mac, runtime, clip mix and timing boundary for promotions. Aim ≤35 ms warm ASR p95 on the M5 Ultra reference screen; hard ceiling **both** 50 ms there and 2× the matched incumbent. Above 1.1× require at least H1. Aim ≤750 MB, maximum 1 GB of deployed model bytes. One resident recognition artifact. Before shipping, measure cold start, peak footprint, energy per audio minute, stop-to-delivery p95 by duration, and a second Apple Silicon generation. A different runtime's timing is diagnostic only.
- External: aim ≥90% then ≥95% entity recovery on the complete [VoiceCodeBench](https://huggingface.co/datasets/besimple-ai/voice-code-bench) with the [matching published verifier](https://github.com/huggingface/open_asr_leaderboard/blob/main/voice_code_bench.md). Recoverability permits unambiguous spoken forms. Our literal score is stricter and must never be reported as CTEM.

## First screen, frozen before inference

This wave is exploratory. It measures failure modes and selects research directions; no result can promote a model or establish H1–H4. Data acquisition may precede the freeze. Report actual exclusions and missing arms, not replacements chosen on scores.

1. **Technical prose.** Use labelled, single-speaker [Tech Sentences](https://huggingface.co/datasets/danielrosehill/Tech-Sentences), targeting 256 train and 96 short evaluation clips. Separate sentences, takes, audio digests and labelled terms across partitions. Never count its AI-interaction subset twice. Report actual overlaps; no claim about the original models' pretraining. Compare production Granite with Ribbon 1 verbatim, Parakeet TDT v3, Cohere Transcribe 2 Nano and Qwen3-ASR 1.7B. All receive audio only.
2. **Structured instructions.** Use every `technical_it_dev` recording in VoiceCodeBench (55), test only. Compare exact canonical surfaces in raw Granite and published Whisper large-v3, ElevenLabs Scribe v2 and GPT Live Transcribe streaming hypotheses, not their verifier decisions. Keep provider metadata, references and audio outside Git. No training, tuning, list construction or model selection on this set. Report by entity type; WER against written references here is not the benchmark's format-invariant WER.
3. **Controls.** File-only synthetic technical and confusable pairs, including ordinary uses of product names. Record forbidden activations, including case changes. Use all 24 non-speech controls and every tenth natural row starting at index 0 within each split of the December screen as a small general regression probe (20 per split). Its macro WER is **not** comparable to the full 5.52% figure. Compare with the incumbent on exactly these rows.
4. **Acoustic probe.** Contrast the pre-injection CTC readout at the self-conditioning layer with the final readout on technical prose. Count exact hits unique to each. In a separate diagnostic only, search the same fixed set of labelled terms at both depths using the existing CTC spotter. This is oracle candidate coverage, not an automatic correction. Record full-reference tokenizer length plus adjacent token repetitions against available frames. Utterance feasibility does not imply a feasible local alignment. Pursue an intermediate selector only if the intermediate head supplies new candidates for ≥10% of final misses; no threshold tuning.
5. **Specialization.** Train one supervised CTC projection adaptation using training speech only. Keep the backbone fixed, preserve case and punctuation, report unalignable rows, export a separate Q8_0 research file, and evaluate through the native decoder. The head is tied: a change also alters intermediate conditioning. Advance to a larger trial only with ≥25% fewer first-use misses, no new negative activations or non-speech outputs, ≤0.35 percentage points additional paired general macro U-WER and no runtime failures. Reject otherwise. No test-set retuning.

## Research organization

| Workstream | Evidence owed | Decision |
| --- | --- | --- |
| Data | Source rights, attribution, group splits, scripted vs spontaneous dictation, terms and confusables | Build toward 2,000 terms, 5,000 human examples and 20 independent evaluation speakers before scaling. Synthetic examples are training aids or controls only. |
| Intelligence | Per-error gains on unseen terms, training labels and checkpoint provenance | Compare domain training, pronunciation and dynamic phrase prediction with general speech replay. Test teacher distillation or sequence losses only against a supervised control. |
| Inference | Native quantized parity, decoder cost, resource distributions | Evaluate extra heads, temporal resolution or a specialist replacement only where the error analysis supports them. |
| Evaluation | Paired raw and default-stage counts, failures, negative controls and frozen comparisons | Seal speakers, sessions, templates and terminology families before qualification. Open once; any inspected data becomes development evidence. |

One owner serializes hardware work, offscreen and silent. Store downloaded inputs and their licences under `benchmarks/data/`, intermediate artifacts under `.build/agentbench/`, and only aggregate evidence and reproducible tools in Git. Keep live scheduling outside the repository. Record the hypothesis, inputs, decision thresholds and cheapest disproof before each wave. Preserve failures and use fresh evidence for a new attempt. Never use private dictations as a corpus by default.
