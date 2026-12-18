# AgentBench W4: can public spelling evidence select a better acoustic path?

[W3](agentbench-w3.md) passed both coverage bars but the top prefix fixed no terms. Test one reference-blind selector, with the original [first-use endpoint](agentbench-h0.md#decision-and-endpoints). No new training, language hints, personal terms, polish, model changes or edits to production code. Keep the [W2 spelling prior](agentbench-w2.md) unchanged and test the extra effect of changing the recognized letter sequence, not just its case.

## Fixed arms

- **B**: shipping Granite and the original five factory terms, including acoustic spotting. Require identical baseline text against the production-path runner and verify unhinted greedy reconstruction.
- **O**: W2 spelling on the greedy text. As in W2, keep factory delivery on a row changed by factory spotting; apply spelling only under the raw text's English rules. Use the same rule for R.
- **R**: use O when it changes the text. Otherwise take the first W3 path, in acoustic rank order, whose only difference from greedy is one contiguous span of one to five words on each side and whose new span spells a name from O's table ignoring case and spaces. Require different letters, identical digits, the same surrounding punctuation, no change to structured tokens, negations or protected names, and a non-dictionary cue or spelled capitals in the original span. Allow at most one such replacement and preserve all text outside it. Reject conflicting changes rather than combining paths. No tuning on any evaluation labels or outputs. No unverified suggestions to the model. Compare after factory stages, never the best output per row.

## Last sample and decision

Use all remaining eligible Tech Sentences clips under W3's exclusions **also excluding W3**, in SHA-256 order with seed `rescore-v1`, at most one per family. An inventory found only 72 takes before deduplication. Use 180 more general clips at ranks 3, 13, …, 193 of each natural split; reject audio overlap with earlier general probes. Keep all 24 non-speech rows and both synthetic control sets. Do not relax exclusions or pool diagnostic populations.

Report B, O and R on matched rows. To justify further beam work require R to fix at least 5% of O's remaining misses net, with no lost hit relative to O, and to cut at least 25% of B's misses. Require no lost syntax hit, new forbidden hit, new nonblank noise, unsupported general edit, new multiword deletion or >0.35 percentage point increase in general macro U-WER against B, separately checking raw and final. Report [integer H1–H4 thresholds](agentbench-h0.md). Charge matched decode and factory time, prior lookup and any second text pass per row. Charge R the entire beam search, detokenization and selection even when it abstains. Exclude first row per process. Require ≤50 ms and ≤2× B p95; above 1.1× B require half the misses. Record unsupported changes even when normalized WER does not change. These offline component sums can reject but not promote.

This completes the available separated technical sessions of this speaker for this series. Another attempt needs independent evidence, not threshold tuning on opened rows. [Benchmarks](../../docs/benchmarks.md) owns the commands, attribution and results.
