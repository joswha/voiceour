# AgentBench W9: does a switched recognizer write the dictated script and keep general speech?

This record freezes the confirmation of a recognizer that holds two upper halves and chooses between them for each dictation. [W8](agentbench-w8.md)'s candidate V8 writes the dictated script and fails W6's general, first-use and control gates, as [W6](agentbench-w6.md)'s candidate did: the same weights cannot serve both kinds of speech. No `sealed` outcome of a switched recognizer shaped this design. The switch is the renderer frozen in [W5](agentbench-w5.md), and it was read on the open cohorts alone. W6's gates and W7's endpoints stand; this record states what changes. Research only: the [shipping model contract](../../README.md#model-and-network-contract) stands.

## What the open cohorts show

Everything below is from the [open record](../../benchmarks/results/20261220-agentbench-w9-open.json): the native text of shipping Granite (B) and of V8's Q8_0 file on every open cohort, as W8 decoded it, and the switched recognizer S selected from the two.

- **The switch.** S delivers V8's text when the W5 renderer changes B's raw text, and B's text otherwise. All 91 `dev` recordings switch. Of general speech 29 of 1,880 clips switch, of the eight technical cohorts 4 of 664 rows, of the accented check set 6 of 544 and of the non-speech controls none. The control sets that mention symbols switch more: 1 of 62 and 21 of 72.
- **Dictation.** On `dev` S scores V8's 4.03% leaderboard WER and 375 of 440 entities, where B scores 10.56% and 291.
- **General speech.** Raw macro U-WER is 5.59% for S against 5.55% for B and 6.21% for V8. The paired gate rejects S for the missed 0.5-point benefit alone, without a new multiword deletion. On the renderer's text it finds one.
- **First use and controls.** Exact misses after the factory stages equal B's on all eight technical cohorts. No new forbidden form appears on either control set and no non-speech control gains text.
- **Latency and size.** None of the 517 rows of W6's latency population switches, so S's account adds the renderer's time alone. The file would hold 739,955,424 bytes.

## Frozen design

- **Parts.** Shipping Granite, and V8's Q8_0 file as W8 froze and confirmed it. `full.py export` proves that file equal to the pin outside its 240 trained tensors, and all of those belong to blocks 8–15.
- **One file.** S holds the pin's tensors and a second copy of those 240 tensors: the pin's 505,663,136 bytes and 234,292,288 more.
- **The switch.** S decodes with IBM's upper blocks. If the W5 renderer changes that raw text, S runs V8's upper blocks on the same states of blocks 0–7 and delivers that text. The rule reads B's raw text and nothing else.
- **Simulation.** No switched engine exists. Blocks 0–7 are the same bytes in both files, so each text S delivers is exactly B's or V8's native text of that clip, and `wave9.py score` selects rows of the two arms' completed files. It decodes nothing.
- **Time.** S's time is an account: B's decode time on every row, the renderer's time for the switch as measured while scoring, and on a switched row half of V8's decode time for its eight upper blocks, with V8's text-stage time in place of B's. The half is an estimate.

The frozen candidate is `wave9.FROZEN`, committed with this record:

| | |
| --- | --- |
| V8's Q8_0 file (`candidate.gguf`) SHA-256 | `4b61bbbd02aae83696d3be1cb2fc158fe9c27f5224b0bbc9423ece143e5e0ea1` |
| Renderer (`render.py`) SHA-256 | `9b8fa0d1317481860390231bfe53148365bd7d6f8a85ef57b314f0a3799a9bc6` |
| Share of V8's decode time charged on a switched row | 0.5 |

## Confirmation

Open `sealed` once for S. No audio is decoded again: `wave9.py score --sealed` selects among the `sealed` rows that W8 decoded natively for B and V8, and B's raw text of each recording decides its switch. The tool refuses any candidate file or renderer but the frozen ones. Report for S what W8 reports for a native arm, the share of every cohort that switched, and W5's three endpoints as W7 reads them.

S merits native product work only if W6's gates hold for it against B and its file is under 1 GB: it cannot have the pin's size. Two readings are decided as before:

- **General speech, W6's gate.** The protocol's wording decides: a macro U-WER at most 0.10 points above B's and a paired gate that passes. That gate passes only with a 0.5-point benefit, so shipping Granite fails it against itself, and S can gain nothing on speech where it delivers B's text. The record therefore also states whether every gate holds when the not-inferior reading takes that wording's place: the macro tolerance, no new multiword deletion, and no reason to reject but the missed benefit. That statement decides nothing here. Which reading governs is the owner's ruling.
- **`sealed` at least as good as `dev`.** As in W8.

A failed gate is published with its counts. Expectations, stated before the trial: most `sealed` recordings switch, so S scores near V8's 3.38% and 880 of 1,042 entities there, and W6's `sealed` gates hold. The general gate fails by the protocol's wording and holds by the not-inferior reading. The first-use, control and latency gates hold. The leaderboard half of the jargon endpoint is met; the technical cohorts below 5.00%, the state-of-the-art estimate and general speech below 5.00% are not: S delivers B's text there, or V8's.

Limits known before the trial: the latency gate reads an account, not a measurement, and a dictation that switches costs about half a decode more. The renderer's text of general speech has one new multiword deletion on the open cohorts, and W6's decision reads the raw text. S is a design for one file; whether it counts as one resident recognizer is the owner's ruling.
