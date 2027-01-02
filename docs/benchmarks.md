# Voiceour benchmarks

These benchmarks measure local speech recognition, deterministic cleanup, technical-term behavior, and latency through the production Swift path. The Python package under `bench/` prepares datasets, invokes `voiceour-bench`, scores rows, and writes reports under `benchmarks/results/`. It never ships.

This file is a supporting measurement appendix, not a product specification. [README.md](../README.md#model-and-network-contract) owns the recognizer and the network contract; [README.md](../README.md#verification) owns which gates a change must pass; [AGENTS.md](../AGENTS.md#developer-commands) owns command conventions. The tier, command, row-identity, metric, and gate sections describe the current tooling. Every dated section is a measurement record bound to its corpus, model pin, hardware, and OS: it is neither a product claim nor a promise about another Mac, and no experiment route described here changes the recognizer.

Preparation is deterministic first-N selection: two runs with the same `--tier` and `--n` cover the same rows. Hugging Face downloads stay in `benchmarks/data/hf-cache/`, never in `~/.cache/huggingface`; deleting that directory frees the space, and the next preparation downloads again. Latency measurements live in [performance-roadmap.md](performance-roadmap.md).

## Tiers

| tier | source | default size | purpose |
| --- | --- | ---: | --- |
| `smoke` | local macOS `say` synthesis | fixed fixture | Offline plumbing check. |
| `librispeech` | LibriSpeech `test.clean` + `test.other` from `hf-audio/open-asr-leaderboard` | 200 rows per split | Content accuracy and latency; `--n` applies per split. |
| `fleurs` | `google/fleurs`, `en_us`, `test` | 100 rows | Content plus human punctuation and casing references. |
| `techterms` | local macOS `say` synthesis | fixed fixture | Technical terms, acronyms, symbols, digits, hard negatives. Smoke evidence only. |

Those defaults apply to a direct `voiceour_bench.run` call. `make bench-stt` and `make bench-e2e` always pass `--n $(N)` with `N ?= 200`, so pass `N=100` to reproduce the FLEURS default through Make.

## Commands

From the repository root:

```sh
make bench-smoke
make bench-stt N=200
make bench-e2e N=100
make bench-techterms
make bench-gate BASELINE=benchmarks/results/<baseline>.json CANDIDATE=benchmarks/results/<candidate>.json
```

`make bench-stt`, `bench-e2e` and `bench-techterms` measure Granite, the recognizer, unless `BACKEND=fake` selects the fake path; `make bench-smoke` always uses `fake`. The runner records the loaded artifact as `model_file`.

Direct calls must pass `--no-config` so uv ignores user configuration:

```sh
cd bench
uv --no-config sync
uv --no-config run pytest
uv --no-config run python -m voiceour_bench.run --tier librispeech --mode stt --backend granite --n 64
```

`--backend` is `fake` or `granite`, and defaults to `granite`; `voiceour-bench pipeline` without one runs the registry default, also `granite`. `--mode stt` and `--mode e2e` both run `voiceour-bench pipeline` (ASR, then `CleanupEngine` under the transcript's detected language); the mode records intent, not execution. Each row's `cleaned_text` is that glossary-free cleanup. Without `--vocabulary`, `final_text` equals it. With `--vocabulary <file>` (a repair vocabulary, or a `[{"term", "heard_as"}]` word list whose heard-as forms are text-stage aliases only), the run takes the production path: each transcribe request carries the file's spot terms (`TermSpotTargets`), and `final_text` is the app's `DictationTextStage` over the result — term spotting at `TermSpottingPolicy.frozen`, literal composition, cleanup with the file's terms as the Glossary, and the app's repair engine for those terms. `make bench-gate` refuses a cross-model pair; compare two models through the [paired gate](#paired-fixed-corpus-promotion-gate).

`voiceour-bench` offers `pipeline` and `repair-verify`, plus the research probes `granite-spot` (in-process decode, CTC term spotting, the app's text stage), `granite-switch`, `granite-tokenize`, `detect-language` and `polish`. `granite-switch --input <manifest> --output <rows> --model <switched.gguf>` decodes each row with both upper halves of a [switched file](#w6-verbatim-recognizer): the file's own blocks, then its alternate upper blocks over the states that pass kept. A row holds the first pass under `granite-spot --shortlists`' field names and the alternate pass under `alternateRaw`, `alternateFactory`, `alternateDecodeUS` and `alternateFactoryUS`, which a clip without an encoder frame lacks; the command applies no switch rule. `voiceour-bench polish` loads a Qwen3 GGUF in-process with the same `CQwen3` decoder as the sidecar. It accepts raw prompts by default or a ChatML prompt with `--chat PROMPT.json`, in file or `--stdio` mode ([options and outputs](#local-polish-pass-screen--2026-11-21)).

## Row identity

Every manifest row needs a unique string `id`, an `audio_path`, the exact `audio_bytes`, and the
lowercase `audio_sha256`; `reference`, `formatted_reference`, and `audio_s` are scored when present.
The native runner verifies size and digest immediately before ASR, then pins both the exact manifest
SHA-256 and a canonical ordered audio-manifest SHA-256 in `bench_meta`. The latter hashes a domain
separator followed by each row's length-prefixed id, byte length, raw digest, and the final row count.
`report.py` rejects missing, duplicate, or unknown ids and publishes `successful_row_ids` and
`error_row_ids`. `compare.py` refuses a comparison unless tier, backend, model id, model revision,
model file, and both id sets match. The model file is part of that tuple because one model repository
revision can hold several conversions under the same id and revision, whose reports would otherwise
compare as one model; a report written before that field existed reads as `unknown` and never matches
a named artifact.

## Metrics

Let $N(\cdot)$ be the Whisper English text normalizer and $d$ Levenshtein distance.

- **U-WER**: word error rate after normalization, $d(N(r),N(h))/|N(r)|$.
- **CER**: character edit rate over normalized text.
- **Punctuation F1**: per-mark and micro/macro scores over `, . ? !`.
- **Case F1**: capitalization F1 over aligned normalized words, split into overall, sentence-initial, and non-sentence-initial buckets.
- **RTFx**: audio seconds divided by ASR wall-clock seconds; values above 1 are faster than real time.

Content metrics use `reference`; formatting metrics use only rows with a non-null `formatted_reference`. Error rows are reported, never scored as empty hypotheses.

The regression gate is candidate minus baseline U-WER <= `0.0035` (+0.35 percentage points), passed to `voiceour_bench.compare` as `--gate uwer_final:0.0035`. Read the printed provenance before trusting the delta.

### Paired fixed-corpus promotion gate

Aggregate reports are insufficient for promotion. Run the row-level paired gate on one frozen
manifest and two `voiceour-bench pipeline` result files:

```sh
cd bench
uv --no-config run voiceour-bench-paired-gate \
  ../path/manifest.jsonl ../path/incumbent.results.jsonl ../path/candidate.results.jsonl \
  --frozen-row-conditional --cluster-field speaker_id --stratum-field split \
  --seed 20260830 -B 100000 --permutation-samples 100000 \
  --ni-margin 0.0035 --benefit-margin 0.005 --format-margin 0.02 \
  --output ../path/paired-gate.json
```

Omit cluster and stratum fields only when the manifest has no honest grouping metadata. The gate
requires identical row sets, zero runtime/error rows, matching execution modes, and matching exact
manifest and audio-manifest pins. It hard-rejects a newly introduced contiguous multiword deletion.
A pass also needs at least a 0.5-point U-WER benefit at the point estimate, the less favorable of
BCa and bootstrap-t bounds to establish benefit and +0.35-point non-inferiority, the fixed-seed
whole-cluster sign-swap diagnostic, and case/punctuation lower bounds no worse than two points where
formatted references exist. Formatting F1 is recomputed from aggregate counts in every resample.

The gate deliberately refuses population claims. `--frozen-row-conditional` is a required
acknowledgement: `pass` applies only to those byte-pinned rows. Generalization requires a separately
sealed speaker/session-clustered design and a calibrated population analysis.

## Noise robustness

`bench/src/voiceour_bench/noise.py` writes additive-Gaussian-noise copies of a 64-utterance LibriSpeech subset — rows `000001` through `000032` of each split — at 20, 10, 5, and 0 dB SNR. It reads the prepared `benchmarks/data/librispeech/manifest.jsonl`, so prepare LibriSpeech with at least 32 rows per split first. Seed `20260718` is hashed with each row id and SNR through SHA-256, so regeneration is stable.

```sh
cd bench
uv --no-config run python -m voiceour_bench.noise
```

It writes WAVs and one manifest per level under `benchmarks/data/librispeech-noise/snrNN/`; it runs no recognition. Run each manifest through the release runner from the repository root, then score it:

```sh
swift build -c release --product voiceour-bench
swift build -c release --product voiceour-asr
mkdir -p .build/noise
.build/release/voiceour-bench pipeline --backend granite \
  --input benchmarks/data/librispeech-noise/snr10/manifest.jsonl \
  --output .build/noise/snr10.results.jsonl
cd bench
uv --no-config run python -m voiceour_bench.report \
  ../.build/noise/snr10.results.jsonl ../benchmarks/data/librispeech-noise/snr10/manifest.jsonl \
  --tier librispeech-noise --mode stt
```

Compare SNR levels only when row ids match.

Digital noise added after capture isolates recognition robustness; it does not model microphone directivity, room reverberation, AGC, Bluetooth routes, or clipping.

## TechTerms tier

Rows carry the canonical term, its id and class, whether the term is expected in the output, the hard-negative kind, and the synthetic speaker's id, kind and condition beside the standard pipeline fields. Term analyses add exact-canonical recall and precision, preservation, no-op behavior, candidate coverage, selector accuracy, and hard-negative false-replacement rate when the report carries that evidence.

One macOS voice synthesizes every utterance, so the tier is an engineering smoke test. Promoting a vocabulary mechanism needs held-out real speakers, microphones, acoustic conditions, and hard negatives.

## AgentBench: first-use technical dictation

[Protocol and decision rules](../research/prereg/agentbench-h0.md). [Model contract](../README.md#model-and-network-contract).
Run from the root, offscreen, with the app closed and the pinned model already cached. This research path
never records, plays speech, reads History or installs a model in the app. No microphone or live paste.
Use fresh run, training and comparison directories. Do not overlap hardware runs.

### Prepare the pilot

The following preparation includes public downloads. `tech.py` selects one take per term family and checks
the manifests it reconstructs. The [Tech Sentences](https://huggingface.co/datasets/danielrosehill/Tech-Sentences)
speaker is Daniel Rosehill (CC BY 4.0, [DOI](https://doi.org/10.57967/hf/11380)); the pilot filters labels
and converts the selected audio to 16 kHz mono PCM16. Keep `tech/provenance.json` with the local files.
[VoiceCodeBench](https://huggingface.co/datasets/besimple-ai/voice-code-bench) is test only. Keep BeSimple AI's
[licence](https://huggingface.co/datasets/besimple-ai/voice-code-bench/blob/main/LICENSE) with its recordings and
derivatives. Never use them for voice cloning. `structured.py` selects its entire technical domain, resamples
with SoXR HQ, and retrieves the published comparison transcripts, not a hosted verifier.

```sh
swift build -c release --product voiceour-asr
swift build -c release --product voiceour-bench
D=benchmarks/data/agentbench
R=.build/agentbench/h0
H=.build/agentbench/comparison
T=.build/agentbench/fit/h0
MID=.build/agentbench/mid/granite-mid.gguf
BASE="$HOME/Library/Caches/Voiceour/granite-speech-5.0-470m-turboctc-q8_0/granite-speech-5.0-470m-turboctc-Q8_0.gguf"
FIT="$T/granite-speech-5.0-470m-turboctc-research-Q8_0.gguf"
ab() { uv --no-config run --project bench python "bench/agentbench/$1.py" "${@:2}"; }
ab tech
ab agent_requests
uv --no-config run --project bench --with soxr==1.0.0 python bench/agentbench/structured.py --download
ab controls --output "$D/controls/controls.jsonl"
ab regression --download
ab challenger fetch --arm ribbon-1 --arm parakeet-tdt-0.6b-v3 --arm cohere-transcribe-2-nano --arm qwen3-asr-1.7b
```

In Bash or zsh keep these variables and functions for the following commands. `controls.py` uses `say`
to files only. Synthetic audio can differ across OS builds. `regression.py` without `--download` uses the
local December 12 screen instead. Both routes require identical IDs, references and audio digests. Relative
audio paths can differ, so use one route for every arm of a given run.

### Measure and train

`native.py` measures the sidecar without hints, then separately with `factory.json`, the five defaults from
`Settings.defaultGlossary` at the freeze. An in-process run with `granite-spot` must agree on raw text and
on the final text at the frozen point wherever both are measured. A candidate GGUF goes only to that native
probe with `--model`, never to the sidecar cache. `--diagnose` is the **only** run with evaluation spellings
as targets. It measures opportunity, not recognition. Truncating the encoder just before self-conditioning
reconstructs the intermediate readout in a separate graph. It does not measure overhead inside the full graph.

```sh
ab native "$R"
ab native "$R" --cohorts requests
export GGML_METAL_NO_RESIDENCY=1
for arm in ribbon-1 parakeet-tdt-0.6b-v3 cohere-transcribe-2-nano qwen3-asr-1.7b; do
  for group in general dev requests; do
    src="$D/tech/$group.jsonl"
    if [ "$group" = general ]; then src="$D/regression/general.jsonl"; fi
    uv --no-config run --project bench --isolated --python 3.12 \
      --with sherpa-onnx==2.0.4 --with transcribe-cpp==0.6.0 \
      python bench/agentbench/challenger.py run --arm "$arm" --input "$src" --output "$H/$arm.$group.jsonl"
  done
done
uv --no-config run --no-project --python 3.14 --with gguf==0.19.0 \
  python bench/agentbench/intermediate.py build "$MID" --model "$BASE"
ab native "$R" --diagnose "$MID"
ab lexicon "$R" --download
fit_env() {
  HF_HOME=benchmarks/data/hf-cache HF_HUB_OFFLINE=1 uv --no-config run --no-project \
    --python 3.14 --exclude-newer 2026-12-18T00:00:00Z --with torch==2.11.0 --with torchaudio==2.11.1 \
    --with transformers==5.27.1 --with gguf==0.19.0 python "$@"
}
fit_env bench/agentbench/train.py fetch
OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 fit_env bench/agentbench/train.py fit \
  --manifest "$D/tech/train.jsonl" --held-out "$D/tech/dev.jsonl" "$D/controls/controls.jsonl" \
  "$D/regression/general.jsonl" "$D/regression/noise.jsonl" "$D/vcb/technical.jsonl" \
  "$D/tech/requests.jsonl" --out "$T" --threads 1
fit_env bench/agentbench/export.py --run "$T" --base-gguf "$BASE"
ab native "$R" --fit "$FIT"
ab native "$R" --fit "$FIT" --cohorts requests
ab analyze "$R" --fit "$FIT" --middle "$MID" --challengers "$H" --output "$R/summary.json"
```

`challenger.py` pins each model and names the runtime. Ribbon 1 is an AGPL-3.0 research comparator, not
a shipping dependency. `lexicon.py` runs a separate spelling control using the historical research terms
and [CSpell software terms](https://github.com/streetsidesoftware/cspell-dicts/tree/main/dictionaries/software-terms)
(MIT, Street Side Software; retain the downloaded licence). It uses neither the per-clip targets nor user terms.
Training uses only the IBM checkpoint and training rows. The fit, exported head, and model hashes are linked
in the aggregate. Keep the two GGUFs, caches, audio, detailed reports and transcripts out of Git.

`agent_requests.py` selects a separate descriptive sample from `ai_interactions` tags in the same
public dataset, **not** another copy of its AI subset. This check was added after the main sample
was drawn and the first fit started. It excludes both H0 speech sets' sessions, sentences, audio and term
family keys and any target mentioned in their references. Like the other held-out manifests its IDs and
audio hashes serve only to check for contamination, never as training examples. It does not enter the H0 decision.

For individual pipeline runs, `ab score "$D/tech/dev.jsonl" "$R/dev.pipeline.jsonl"` measures raw text.
`ab score "$D/tech/dev.jsonl" "$R/dev.factory.jsonl" --field final_text` measures first use. Add `--output`
and a new JSON path to retain per-label decisions locally. Neither this exact-string score nor the
all-targets-correct count uses a judge. A lower WER can accompany worse technical spelling.

### W1: transfer and blind retrieval

Use the [W1 protocol](../research/prereg/agentbench-w1.md), the pilot's shell functions, release binaries,
training checkpoint, and **local December screen**. Keep the source notices, `sources.tsv` and
provenance with the downloaded inputs. `catalog.py` assembles spellings
from pinned public lists, including CSpell, Homebrew, GitHub Explore and tldr-pages. It does not import
the historical repair vocabulary. `phones.py` ranks at most 16 names per raw hypothesis by spelling,
spacing and pronunciation. The list excludes case collisions, ordinary words, short names and factory terms.

```sh
W="$D/w1"
R1=.build/agentbench/w1/evidence
ab fresh
ab replay
ab transfer
ab speakers --download
ab catalog --download
ab contrasts
ab controls --cases bench/agentbench/contrasts.jsonl --output "$W/contrasts/controls.jsonl"
ab wave1 freeze "$R1"
export OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 GGML_METAL_NO_RESIDENCY=1
fit_env bench/agentbench/upper.py --technical "$W/fresh/train.jsonl" --replay "$W/replay/train.jsonl" \
  --held-out "$W/fresh/eval.jsonl" "$W/fresh/transfer.jsonl" "$W/replay/general.jsonl" \
  "$D/controls/controls.jsonl" "$D/regression/noise.jsonl" "$W/contrasts/controls.jsonl" \
  --base-gguf "$BASE" --out "$R1/upper"
ab wave1 base "$R1"
ab wave1 upper "$R1"
for arm in cohere-transcribe-2-nano qwen3-asr-1.7b; do
  for group in fresh transfer speakers general; do
    case "$group" in
      general) src="$W/replay/general.jsonl" ;;
      transfer) src="$W/fresh/transfer.jsonl" ;;
      *) src="$W/$group/eval.jsonl" ;;
    esac
    uv --no-config run --project bench --isolated --python 3.12 --with transcribe-cpp==0.6.0 \
      --with sherpa-onnx==2.0.4 python bench/agentbench/challenger.py run \
      --arm "$arm" --input "$src" --output "$R1/$arm.$group.jsonl"
  done
done
ab wave1_score "$R1" --output "$R1/summary.json"
```

`granite-spot --shortlists <file>` accepts one `{id, raw_sha256, terms}` per input in order. The hash
covers the exact greedy UTF-8 bytes. `granite_shortlist_meta` pins the inputs. Each row reports the
factory and augmented decisions from one decode. Only acoustic spotting sees the temporary terms.
Charge Python retrieval and native decision time on the same row. The separate hypothesis pass is
for offline binding; these component sums are **not** end-to-end app measurements.
`text-stage --input <rows> --output <results> --glossary <terms>` replays the factory stages without
spots for decoders that have none. Each row supplies `id`, `text` and an independent `spelling`.
The original text's language gates the alternative. The report binds both input files by digest.

`fresh.py` and `transfer.py` use the pilot's Tech Sentences rights and conversion. The latter is a
descriptive sample of training labels in other sessions, never part of the unfamiliar-family decision.
Replay uses [FLEURS](https://huggingface.co/datasets/google/fleurs) English train (Conneau et al., 2022,
CC BY 4.0), converted to PCM16. The proxy uses English Common Voice 9.0 test, Mozilla contributors, CC0
with the Common Voice usage terms, via [Open ASR](https://huggingface.co/datasets/hf-audio/open-asr-leaderboard).
Retain the source card and never try to identify speakers. MP3 prompts with acronyms
or internal capitals are decoded, low-passed and resampled. Its contributor IDs do not occur in the
December screen. Check **all** audio for overlaps, including the separately acquired proxy, before
scoring. `syntax.py` acts only on raw text in a separate diagnostic.

### W2: common software terms

Use the [W2 protocol](../research/prereg/agentbench-w2.md) and W1 inputs. The reserve must precede
the common-term selection so that it stays separate. `ai_news.py` copies the twelve embedded WAVs
unchanged from Ronan McGovern's [AI-Terms (Public)](https://huggingface.co/datasets/Trelis/ai-terms-public),
Trelis Research, 2026 (CC BY 4.0). The author read rewritten news scripts. The source card credits
Swyx and smol.ai for topics. Check offsets against the script and collapse repeated labels per recording.
This exact score is not Trelis's entity CER. Keep the downloaded licence files and attribution with each
source. `prior.py` counts written forms in public developer documentation, not speech transcripts.
The initial download uses GitHub trees and raw files as well as archives. Preserve the local cache
under `.build/agentbench/w2/prior/` to replay without the unauthenticated API quota. The source list,
attributions and licence notices belong with the generated table, not in an app bundle.

```sh
R2=.build/agentbench/w2/evidence
ab reserve
ab common
ab ai_news
ab prior --download
ab challenger fetch --arm cohere-transcribe-2-nano --arm qwen3-asr-0.6b
wtwo() {
  uv --no-config run --project bench --isolated --python 3.12 \
    --with transcribe-cpp==0.6.0 --with sherpa-onnx==2.0.4 python bench/agentbench/wave2.py "$@"
}
wtwo freeze "$R2"
wtwo B "$R2"
wtwo N "$R2"
wtwo Q "$R2"
wtwo score "$R2" --output "$R2/summary.json"
```

`B` includes factory spotting. `N` and `Q` run unhinted and replay factory text stages without
CTC spots. The additional `+O` configuration can change case or separators, never the order or
identity of letters and digits. Abstain on any row changed by factory spotting. The timing charge
includes the lookup and any required extra text stage. Warm p50 and p95 exclude the first row.

### W3: CTC path coverage

After W2 preparation, with the original IBM `tokenizer.json` and a fresh directory:

```sh
R3=.build/agentbench/w3
ab search prepare
ab search measure "$R3"
ab search score "$R3" --output "$R3/summary.json"
```

`granite-beam --input <manifest> --output <paths>` reads the original model's logits in place.
It retains blank and the eight best nonblank symbols per frame. Sum equivalent CTC alignments,
distinguishing repeats with and without a blank, and keep the 32 highest-mass prefixes. No name
list or language model enters search. The scorer reconstructs the native greedy output from
token IDs and requires exact text parity against the unhinted sidecar on every row. It scores
the first path, never the per-row winner. Keep all paths local.

### W4: blind path selection

Use the W2 evidence directory (including its frozen table) and the W3 input manifests. No path,
target list or output from another clip is an inference input.

```sh
R4=.build/agentbench/w4
ab rescore prepare
ab rescore measure "$R4" --w2 "$R2"
ab rescore score "$R4" --w2 "$R2" --output "$R4/summary.json"
```

The W2 spelling decision takes precedence. Only when it abstains can the first eligible acoustic
alternative supply a different sequence. Verify the decision by regenerating it from token IDs and
the public table. The timing charge shares decode, factory and spelling work with the control,
adds search and path decoding on every row and charges an extra render only if required.

### Published entity comparison

`ab vcb_board --download --output .build/agentbench/board.json` downloads only the small public
VoiceCodeBench summaries named by the [snapshot](../benchmarks/results/20261218-agentbench-external.json).
Omit `--download` for offline replay. Run once per new output path. The source bucket is mutable:
missing or replaced files cannot reproduce the pinned snapshot. No audio, transcripts or judge calls
are involved. This is separate from the local technical split and the historical GPT verifier.

### W5: recognition against rendering

Use the [W5 protocol](../research/prereg/agentbench-w5.md). `vcb.py` fetches all 300 VoiceCodeBench
recordings at the leaderboard's scoring revision (1.96 GB), averages stereo channels, resamples to
16 kHz and splits speakers into `dev` and `sealed`. Read rows on `dev` only. The dataset is test-only
and its audio licence forbids voice cloning: never train or condition a model on it.

```sh
V5=.build/agentbench/w5/base
S=.build/asr-screen-20261212/results
uv --no-config run --project bench --with soxr==1.0.0 python bench/agentbench/vcb.py --download
for part in dev sealed; do
  .build/release/voiceour-bench pipeline --backend granite \
    --input "$D/vcb300/$part.jsonl" --output "$V5/$part.raw.jsonl"
  .build/release/voiceour-bench pipeline --backend granite \
    --input "$D/vcb300/$part.jsonl" --output "$V5/$part.factory.jsonl" \
    --vocabulary bench/agentbench/factory.json
done
HF_HUB_DISABLE_IMPLICIT_TOKEN=1 ab vcb_score fetch
ab vcb_score parity --output .build/agentbench/w5/score/parity.json
ab vcb_score calibrate --output .build/agentbench/w5/score/calibrate.json
ab render eval --manifest "$D/vcb300/dev.jsonl"
ab render safety
ab wave5 "$V5" --general "$S/granite-470m-prod.speech.jsonl" \
  --nonspeech "$S/granite-470m-prod.nonspeech.jsonl" \
  --screen benchmarks/data/asr-screen-20261212/speech.manifest.jsonl --output "$V5/summary.json"
uv --no-config run --project bench --with whisper-normalizer==1.0.1 \
  python bench/agentbench/general_errors.py --output .build/agentbench/w5/general/summary.json
```

`vcb_score.py` reproduces the leaderboard's normalizer and compound-merging alignment, from
`open_asr_leaderboard` and `kaldialign` (both Apache-2.0). **Its WER reference is the `acoustic`
script**, as on the leaderboard. `fetch` keeps the published runs' public transcripts and verdict
files locally (119 MB), pinned in `vcb_runs.json`. `parity` reproduces every published WER.
`calibrate` compares the deterministic `recovered` count with the published verdicts. `score`
reports both WERs and both entity counts for one transcript file. `render.py` is the deterministic
renderer of dictated structure; `eval --show` refuses rows outside `dev`. `wave5.py` refuses any
renderer other than the one frozen before `sealed` was opened, and times it once per run folder.
`general_errors.py` explains the incumbent's errors on the general reference. It needs the
normalizer version that scored the published record; the bench lock resolves an older one.

### W6: verbatim recognizer

Use the [W6 protocol](../research/prereg/agentbench-w6.md) and the pilot's shell functions. The trial
trains Granite's upper encoder blocks to write a dictation as it was said. Every clip it learns from
is synthesized or public: never a VoiceCodeBench recording, script or value. Keep the corpus, the
weights and every transcript out of Git.

```sh
W="$D/w6"
F=.build/agentbench/w6
SAY="uv --no-config run --project bench --isolated --python 3.12 --with sherpa-onnx==2.0.4 \
  --with espeakng-loader==0.2.4 --with soxr==1.0.0 python bench/agentbench/voices.py"
ab entities check
for n in 1 2 3 4; do ab entities --seed 610$n --count 2400 --variety 0.3 --output "$W/text/short$n.jsonl"; done
for n in 1 2 3; do ab entities --seed 620$n --count 200 --long --variety 0.3 --output "$W/text/long$n.jsonl"; done
ab entities --seed 6201 --count 4000 --variety 0.3 --wide --prose 0.15 --output "$W/text/wshort1.jsonl"
ab techtext --silent-marks --seed 71 --count 3000 --output "$W/text/tech1.jsonl"
$SAY fetch
FAST=0.92,0.96,1.0,1.05,1.1
SLOW=0.5,0.58,0.66,0.75,0.85,0.95
for n in short1 long1 short2 short3 short4 long2 long3 wshort1; do
  case $n in short1|long1) rates=$FAST ;; *) rates=$SLOW ;; esac
  $SAY synth --input "$W/text/$n.jsonl" --field spoken --reference acoustic \
    --output "$W/audio/$n" --manifest "$W/$n.jsonl" --rates $rates --workers 4
done
$SAY synth --input "$W/text/tech1.jsonl" --field acoustic --reference canonical \
  --output "$W/audio/tech1" --manifest "$W/tech1.jsonl" \
  --rates 0.62,0.7,0.78,0.86,0.94,1.0 --workers 4
ab pool --download
ab pool --accents --download
export PYTORCH_ENABLE_MPS_FALLBACK=1
fit_env bench/agentbench/full.py map --base-gguf "$BASE"
fit_env bench/agentbench/full.py decode --manifest "$D/pool/pool.jsonl" \
  --output "$F/pool.stock.jsonl" --stock --device mps --batch 16
fit_env bench/agentbench/full.py decode --manifest "$W/tech1.jsonl" \
  --output "$F/diag/tech1.stock.jsonl" --stock --device mps
SETS=""
for n in short2 short3 short4 long1 long2 long3 wshort1; do
  fit_env bench/agentbench/full.py decode --manifest "$W/$n.jsonl" \
    --output "$F/diag/$n.a1.jsonl" --run "$F/runs/a1" --device mps
  SETS="$SETS $n=$W/$n.jsonl=$F/diag/$n.a1.jsonl"
done
ab mix screen --max-clip-wer 0.25 --max-voice-wer 0.15 --out "$F/train" --set $SETS
ab mix voices --manifest "$W/short1.jsonl" --bad-voices "$F/train/bad-voices.json" \
  --output "$F/train/short1-v.jsonl"
ab mix voices --manifest "$W/tech1.jsonl" --bad-voices "$F/train/bad-voices.json" \
  --decode "$F/diag/tech1.stock.jsonl" --max-uwer 0.5 --output "$F/train/tech1-f.jsonl"
ab mix plain --manifest "$D/tech/train.jsonl" "$D/w1/fresh/train.jsonl" \
  --output "$F/train/techreal.jsonl"
ab mix teach --pool "$D/pool/pool.jsonl" --decode "$F/pool.stock.jsonl" --max-seconds 30 \
  --pseudo "$F/train/pseudo-a30.jsonl" --replay "$F/train/kl-b30.jsonl"
fit_env bench/agentbench/full.py train --technical "$F/train/short1-v.jsonl" \
  "$F/train/short2-f.jsonl" "$F/train/short3-f.jsonl" "$F/train/short4-f.jsonl" \
  "$F/train/wshort1-f.jsonl" "$F/train/tech1-f.jsonl" "$F/train/techreal.jsonl" \
  "$F/train/pseudo-a30.jsonl" \
  --replay "$F/train/kl-b30.jsonl" --held-out "$D/vcb300/dev.jsonl" "$D/vcb300/sealed.jsonl" \
  benchmarks/data/asr-screen-20261212/speech.manifest.jsonl \
  --blocks 12-15 --epochs 3 --lr 3e-5 --batch 8 --replay-batch 8 --kl-weight 0.5 \
  --half-cache --cache-dir "$F/cache" --device mps --out "$F/runs/c1"
fit_env bench/agentbench/full.py decode --manifest "$D/vcb300/dev.jsonl" \
  --output "$F/runs/c1/dev.jsonl" --run "$F/runs/c1" --device mps
fit_env bench/agentbench/full.py export --run "$F/runs/c1" --base-gguf "$BASE"
OPEN="dev general fresh common reserve search rescore transfer speakers news controls syntax noise"
ab wave6 measure "$F/confirm" B
ab wave6 measure "$F/confirm" V --model "$F/runs/c1/candidate.gguf" --cohorts $OPEN
ab wave6 score "$F/confirm" V --model "$F/runs/c1/candidate.gguf" --output "$F/confirm/open.json"
ab wave6 measure "$F/confirm" V --model "$F/runs/c1/candidate.gguf" --cohorts sealed
ab wave6 score "$F/confirm" V --model "$F/runs/c1/candidate.gguf" --sealed --output "$F/confirm/w6.json"
ab wave6 explore "$F/runs" --notes "$F/derived.json" --output "$F/explore.json"
```

- **Scripts.** `entities.py` writes instructions to an agent with random values of all 26 entity
  types, in three layers: `canonical` is the written text, `acoustic` the script in VoiceCodeBench's
  conventions and the training target, `spoken` the script with every numeral read out for a
  synthesizer. `--wide` adds the authored sentences of `bench/agentbench/carriers/`, eight workplace
  domains with 2,016 templates and 1,213 sentences without a value in all; `check` applies the
  authors' rules to those files and loading refuses a file that breaks one. `--prose` is the share
  of items without any value. `--natural` changes `spoken` alone: it says a word that is not
  pronounced as written the way people do, `kubectl` as "kube control" or an extension letter by
  letter, where a synthesizer shown the word reads one of its own. `--plurals` writes folders and
  routes in the plural as often as not: without it every path word is a singular noun, and a
  recognizer trained on the scripts writes `incident slash` for `incidents slash`. `--hosts` joins
  the two words of a host label from 1,483 words of the carrier files instead of the generator's
  400 nouns. `--apart` writes a URL's host label as its two words, `dot tool harbor dot`, as the
  script of an e-mail address writes a compound domain: the script names the same value, the
  leaderboard's alignment merges the two words, and a recognizer trained on the one-word label
  writes an unseen label as pieces of no word, `twoharbard`. `--holding` writes only the items that
  hold a value of the named types. `techtext.py` writes sentences that name public software from
  the W2 prior and the W1 catalogue. With `--silent-marks` no reading says a punctuation mark, so
  a spoken word never has a symbol as its
  target.
- **Voices.** `voices.py` writes files and plays nothing. Its voices are Piper
  `en_US-libritts-high` (MIT, 904 speakers), the Coqui VCTK VITS model (Apache-2.0, 108) and
  Kokoro-82M (Apache-2.0, 28). macOS system voices are licensed for personal, non-commercial use:
  `--say` adds them, and no training set may hold them. `--shares`, `--exclude-voices`,
  `--pace pauses` and `--vits-noise` change the mix, the pacing and the LibriTTS sampling noise. A
  rate below 1 slows a voice; people dictate at about 2.1 script words a second. `--workers W`
  speaks in W processes and replaces each after 48 clips, because a worker's memory grows with
  every clip it speaks.
- **Acoustic copies.** A synthesizer speaks into nothing: full band, no room, no noise, one level.
  The `dev` recordings are not like that: one speaker's energy ends near 2.5 kHz, others carry hiss
  or a bright microphone. `augment.py` writes, for each row of a synthetic manifest, a copy that
  says the same words through a drawn chain of changes: speed, a room, steady noise, a low-pass, the
  telephone band or an equalizer, a high-pass, clipping, an MP3 or Opus codec, and a level. The
  chain is fixed by `--seed`, the row's id and the copy's number, and each output row names its
  source and its chain. It runs no recognizer and never takes a held-out manifest. `--replay` writes
  copies for the replay side instead: no speed change, so a copy keeps its source's timing sample
  for sample, and each row names its source's audio as `teacher`.

  ```sh
  uv --no-config run --project bench --with soxr==1.0.0 python bench/agentbench/augment.py \
    --manifest "$F/train/short2-f.jsonl" --output "$D/w7/audio/noisy1-short2" \
    --out-manifest "$D/w7/noisy1-short2.jsonl" --seed 7101 --workers 4
  ```
- **Real speech.** `pool.py` builds the general pool: 12,600 clips and 44 hours of the train
  portions of LibriSpeech, AMI, VoxPopuli, People's Speech and FLEURS, apart from the December
  screen by speaker, recording and sentence. The frozen base recognizer supervises on it, so its
  labels are unused. `--accents` builds 71 hours of labelled accented English from 660 speakers
  (OpenSLR 70 and 83, VCTK, EdAcc, NCHLT, speechocean762; CC BY or CC BY-SA) and a 39-minute check
  set of 60 other speakers. Both verify against pinned manifests when run without `--download`.
- **Selection.** `mix.py` runs no recognizer: it reads what `full.py decode` wrote. `screen` scores
  every synthetic clip against its script with a run that trained on none of the screened clips
  (`a1` above trained on one earlier tranche). It drops a voice whose clips read above the voice
  limit, and a clip above the clip limit: such clips are mispronounced, and the untouched base
  fails on them with the same wrong words. `voices` applies that list of voices to another
  manifest. `plain` keeps the real technical rows whose reference holds no symbol or digit inside
  a word. `teach` halves the general pool: one half learns by CTC from the base's own transcript,
  the other is the replay. `numerals` and `correct` write other targets: amounts as written
  numerals, and the base's transcript corrected by the clip's reference. `apart` rewrites the
  references of clips that exist with each URL's host label as its two words: it draws every item
  again from its id, and keeps a reference that the leaderboard's scorer would count an error
  against. `sample` keeps a fixed number of rows of each corpus of a real manifest.
- **Training.** `full.py map` regenerates all 520 tensors of the pinned GGUF from IBM's checkpoint
  and compares bytes. `train` trains blocks K–15 and leaves the rest frozen: CTC on the
  `--technical` rows, and on the `--replay` rows the KL divergence from the base's posterior.
  `--replay-temperature` sharpens that posterior. A replay row that names a `teacher` is a changed
  copy of that clip: its own audio is the input, and the base's posterior on the clean clip is the
  target. `--cache-dir` keeps each clip's input to block K on disk for later runs, and `--on-disk`
  leaves it there while training, so memory does not grow with the hours of audio: a run over
  61,000 clips held 3 GB beside 24 GB of cache files. `--device` is `cpu`, `mps` or `cuda`; on CUDA
  the stock checkpoint decodes all 3,337 open clips to the text it gives on MPS. Held-out manifests
  are read only for identity: a training clip that shares an audio digest with one refuses. `decode`
  writes the floating-point model's greedy text, for exploration, and with `--lattice` the 24 most
  probable tokens of every frame. `mean` writes a run whose trained tensors are the mean of several
  runs' tensors: two runs of one recipe differ on `dev` by a tenth of a point of WER, and their
  mean scored between them there and below both on general speech. `export` writes a Q8_0 GGUF
  that differs from the pin only in the trained tensors; only that file is measured natively.
  `switched` writes one file for an engine with two upper halves: every key and tensor of the pin,
  the key `stt.granite5_ctc.alternate.first_block`, and under `alt.` the candidate's copy of each
  tensor that `export` changed. It refuses unless those are the 30 trainable tensors of every block
  from that first one on, and reads the file back against both sources.
- **Fused decoding.** `beam.py decode` searches such a lattice by CTC prefix beam search, alone or
  fused with a 4-gram over the recognizer's own 16,384 tokens. `build-lm` builds that model, 186 MB,
  from a pinned partition of the English Wikipedia and from generated dictation text of seeds no
  training run uses; it leaves out every line that shares text with a `dev` script or a reference
  of the general screen, and never reads `sealed`. `--mix routes` draws half of the dictation items
  with folders and routes in the plural as often as not and with host labels of the carrier files'
  words, as `tokens-routes.npz`, 188 MB: the other mixes hold every folder and route in the
  singular, and a search fused with them prefers `incident slash` to `incidents slash`. `--mix apart`
  is `routes` with every URL's host label as its two words, as `tokens-apart.npz`. `tune` picks
  the model weight and the word and token bonuses on one half of an instrument and scores the other
  half. This is a Python decoder over the floating-point model: no number from it is the native
  engine's.
- **English spelling in beam search.** `ab beam build-spelling` writes `spelling.txt` and
  `NOTICE-spelling` under `$D/lm/` from the local W1 catalogue, W2 forms and the first 16,384
  articles of the Wikipedia partition downloaded by `build-lm`. Keep a word of at least three
  letters if the catalogue lists it or at least three documents or articles use it. Software
  names also contribute their CamelCase parts. `ab beam decode` with `--lm` and `--spelling`
  checks the list's digest, then penalizes unfamiliar words only at a boundary or the end of
  the recording. It cannot propose a token absent from the acoustic search. The list never
  enters the app's glossary.
- **Gradients.** PyTorch 2.11.0's Metal layer norm gives wrong weight and bias gradients when its
  input needs no gradient: against the CPU's their cosine is about zero. A cached block input
  needs none and every block opens with a layer norm. So in each run trained on the Mac before
  2026-12-20, `c1` and `x1k8` among them, the first trained block's first layer norm, 2,048
  values, followed wrong gradients; every other tensor's gradient was the CPU's. In `x1k8` that
  layer norm's weight ended 17% of its norm from IBM's, against 0.3% in `x1k8b`, the same recipe on
  CUDA. The wrong values also inflated the gradient's norm: 94% to 99% of the Mac runs' steps were
  clipped, against 51% to 71% on CUDA. `posteriors` now asks for the input's gradient on Metal,
  and ten steps of the trainer's procedure then agree with a CPU copy at a cosine of 1.000000 on
  Metal, as they do on CUDA. `train` holds every device but the CPU to that: it compares the first
  three batches' gradients with a CPU copy, refuses under a cosine of 0.9999, names the tensor
  that differs most and records every cosine. The training command above therefore gives other
  weights than `c1`'s today. Decodes are not affected: the stock checkpoint's text from the two
  hosts is equal on the 91 `dev` clips and the 1,880 clips of the general manifest. The
  exploration record's note gives every figure.
- **Untrained tokens.** IBM's checkpoint never trained about 3,300 of the 16,384 rows of the tied
  CTC projection. Among them is every capital letter that continues a word, except `C`, and the
  spelled `Q`. So the recognizer cannot write `API`, `MongoDB` or `GitHub`, whatever its blocks
  learn: 20% to 89% of the target terms of each technical cohort need such a token, 76 of 85 in
  the speakers cohort. `train --head-rows bench/agentbench/head_rows.json` starts each of those 26
  rows from its lowercase twin, `--head-rows-bias` below it, and trains only them; every other row
  keeps IBM's bytes, and `export` proves it. The projection also feeds the self-conditioning after
  block 8, so the default caches at block 8; `--head-rows-late` keeps the block-K cache and is an
  approximation.
- **Memory.** On MPS `full.py` pads every clip and batch behind its mask to a multiple of 16 final
  frames, caps the Metal allocator at 0.3 of the memory macOS recommends and frees idle buffers
  after every clip and batch. PyTorch's Metal backend keeps a compiled graph per tensor shape,
  8 MB a clip length for four blocks and outside every allocator limit: unpadded, one decode of
  4,000 clips took over 100 GB and stopped the host. Padding changes no real frame: on the real
  model the padded and unpadded states of twelve clips were equal bit for bit. `--max-frames N`
  sends long clips in smaller batches: eight clips of two minutes need 11 GB of tensors under that
  cap, and a run with them stopped there. Run one such job at a time, and no other GPU job beside it.
  `full.py` moves a block input to the CPU before it narrows it to float16: on PyTorch 2.11.0 a
  slice of a 64 KiB Metal tensor that is narrowed as it crosses arrives with other values in most
  attempts, and a clip under 16 final frames is such a slice.
  A synthesis worker is not small either. On dictation clips with the three voice models a worker
  held 2.3 GB after two minutes, 3.4 GB after fourteen and 4.2 GB after 45; the cause is not found.
  Replaced after 48 clips, eight workers peak at 18.6 GB together. Twenty workers that were never
  replaced, beside one training run, took the host to 12 GB of swap, and the watchdog stopped the
  run. On one machine, synthesize and train in sequence.
- **Confirmation.** `wave6.py measure` decodes every cohort natively for one arm, twice: the second
  pass is the timed one. `score` reads completed files, writes no row text and refuses a candidate's
  `sealed` output without `--sealed`; with it, it also writes the gate decision. `explore` lists each
  run folder's floating-point scores on `dev`, the general reference and the technical cohorts, and
  the configurations that left no text to score, by their note. `score` also scores the renderer's
  text on general speech and on the non-speech controls. Its decision follows the protocol's wording
  for general speech and reports the not-inferior reading beside it. `wave7.py` holds three conditions
  of the W7 protocol that this decision does not check: the size of the recognizer and the language
  model, the interval of `sealed` against `dev`, and the one decoder setting that serves all audio,
  from the `tune` reports of `dev` and of general speech. `wave8.py` reads the W8 protocol's six
  arms. `measure` is `wave6.py measure` and one native pass over the accented check set. `cohorts`
  lists each cohort's manifest for the floating-point decodes, `stage` runs the app's text stages
  over a floating-point arm's text, and `setting` prints the one decoder setting. `score` writes
  every arm's scores, the native gates, the fused decoder's gates and the three endpoints for each
  arm; with `--sealed` it refuses any files but the candidate that `FROZEN` names in the tool.
  `explore` is `wave6.py explore` under this protocol's name.

  The W8 confirmation of the run `x1k8`. `full.py decode` and `beam.py decode` write one cohort at
  a time; `sealed` is decoded only after the candidate's digests and both settings are committed
  as `FROZEN`.

  ```sh
  F=.build/agentbench/w7
  C=.build/agentbench/w8/confirm
  LM="$D/lm/tokens-routes.npz"
  GENERAL=benchmarks/data/asr-screen-20261212/speech.manifest.jsonl
  floats() {  # NAME MANIFEST: both recognizers' greedy text and posteriors of one cohort
    fit_env bench/agentbench/full.py decode --run "$F/runs/x1k8" --manifest "$2" \
      --output "$C/V.float/$1.jsonl" --device mps --lattice "$C/lattice/V-$1"
    fit_env bench/agentbench/full.py decode --stock --manifest "$2" \
      --output "$C/B.float/$1.jsonl" --device mps --lattice "$C/lattice/B-$1"
  }
  fused() {  # NAME MANIFEST: those posteriors through the fused decoder, each at its own setting
    ab beam decode --lm "$LM" --beam 16 --lattice "$C/lattice/V-$1" --manifest "$2" \
      --output "$C/V+LM/$1.jsonl" --alpha 0.2 --beta 1 --gamma 1
    ab beam decode --lm "$LM" --beam 16 --lattice "$C/lattice/B-$1" --manifest "$2" \
      --output "$C/B+LM/$1.jsonl" --alpha 0.3 --beta 2 --gamma 1.5
  }
  ab wave8 cohorts | while read -r name manifest; do floats "$name" "$manifest"; done
  for arm in B V; do
    ab beam tune --lattice "$C/lattice/$arm-dev" --manifest "$D/vcb300/dev.jsonl" \
      --instrument dev --lm "$LM" --beams 16 --output "$C/tune-$arm-dev.json"
    ab beam tune --lattice "$C/lattice/$arm-general" --manifest "$GENERAL" \
      --instrument general --lm "$LM" --beams 16 --output "$C/tune-$arm-general.json"
    ab wave8 setting --dev "$C/tune-$arm-dev.json" --general "$C/tune-$arm-general.json"
  done
  ab wave8 cohorts | while read -r name manifest; do fused "$name" "$manifest"; done
  for arm in B.float V.float B+LM V+LM; do ab wave8 stage "$C" "$arm"; done
  fit_env bench/agentbench/full.py export --run "$F/runs/x1k8" --base-gguf "$BASE"
  OPEN=$(ab wave8 cohorts | cut -d' ' -f1)
  ab wave8 measure "$C" B --cohorts $OPEN
  ab wave8 measure "$C" V --model "$F/runs/x1k8/candidate.gguf" --cohorts $OPEN
  floats sealed "$D/vcb300/sealed.jsonl"
  fused sealed "$D/vcb300/sealed.jsonl"
  ab wave8 measure "$C" B --cohorts sealed
  ab wave8 measure "$C" V --model "$F/runs/x1k8/candidate.gguf" --cohorts sealed
  ab wave8 score "$C" --model "$F/runs/x1k8/candidate.gguf" \
    --weights "$F/runs/x1k8/weights.safetensors" --lm "$LM" --alpha 0.2 --beta 1 --gamma 1 \
    --base-setting 0.3 2 1.5 --tuned "$C/tune-V-dev.json" "$C/tune-V-general.json" --sealed \
    --output "$C/w8.json"
  ab wave8 explore "$F/runs" --notes "$F/notes.json" --output "$C/explore.json"
  ```

  `wave9.py score` simulates the W9 protocol's switched recognizer from those two native arms'
  files: one file with the pin's tensors and the candidate's trained ones, which delivers the
  candidate's text when the W5 renderer changes shipping Granite's raw text. It selects rows and
  decodes nothing: the candidate's file equals the pin outside blocks 8–15, so each text is one of
  the two arms'. Its time is an account, and its size is the pin's and the changed tensors' bytes
  from `full.py export`'s record. With `--sealed` it refuses any candidate or renderer but the
  frozen ones, and writes W6's decision with both readings of the general gate.

  ```sh
  ab wave9 score "$C" --model "$F/runs/x1k8/candidate.gguf" --export "$F/runs/x1k8/export.json" \
    --sealed --output "$C/w9.json"
  ```

  `wave10.py` reads the W10 protocol's candidate, the mean of several runs' trained tensors that
  `full.py mean` writes. `score` writes `wave8.py score`'s record for the candidate that its own
  `FROZEN` names, and adds three readings: `wave9.py`'s switched recognizer for the same file, a
  switched arm that takes the fused text where that one takes the native text, and, under
  `research`, the two fused arms against shipping Granite by W6's gates without the latency gate.
  `stage` runs the app's text stages over the fused arm's text of every cohort that `wave8.py
  stage` leaves out. The six arm folders are written as for W8, with `$F/runs/v10` in place of
  `$F/runs/x1k8`. `switch` decodes the open cohorts natively with `full.py switched`'s file, both
  passes of each clip. `rule` runs the W5 renderer on each first pass's raw text and writes
  whether the clip switches and what telling took in Python, the least of five runs. `native`
  times nothing: it reads those files against the native arms `B` and `V` of the same folder.
  It writes how many rows each pass writes as its arm wrote them, the switched recognizer that
  the rule selects from the two passes, W6's open gates for it and the time of each pass. With
  `--before` it also counts the rows that shipping Granite's own file decodes under this build
  as under the build of that folder. None of the three reads `sealed`: the second block runs
  them on a copy of the two arm folders without the `sealed` files, after `B` is decoded again
  by the build under test.

  ```sh
  C=.build/agentbench/w10/confirm
  fit_env bench/agentbench/full.py mean --runs "$F/runs/x1k8b" "$F/runs/x1k8c" "$F/runs/x1k8d" \
    "$F/runs/x1k8w90" "$F/runs/x1k8w97" --out "$F/runs/v10"
  fit_env bench/agentbench/full.py export --run "$F/runs/v10" --base-gguf "$BASE"
  ab wave10 stage "$C"
  ab wave10 stage "$C" --sealed
  ab wave10 score "$C" --model "$F/runs/v10/candidate.gguf" \
    --weights "$F/runs/v10/weights.safetensors" --lm "$LM" --export "$F/runs/v10/export.json" \
    --alpha 0.2 --beta 1 --gamma 1 --base-setting 0.3 2 1.5 \
    --tuned "$C/tune-V-dev.json" "$C/tune-V-general.json" --sealed --output "$C/w10.json"
  ab wave10 explore "$F/runs" --notes "$F/notes.json" --output "$C/explore.json"
  ```

  ```sh
  N=.build/agentbench/w10/native
  mkdir -p "$N" && rsync -a --exclude 'sealed.*' "$C/B" "$C/V" "$N/"
  rm "$N"/B/*.host.json "$N"/B/*.empty.jsonl "$N"/B/*.timed.jsonl
  find "$N/B" -name '*.seed.jsonl' ! -name 'accents.*' -delete
  fit_env bench/agentbench/full.py switched --run "$F/runs/v10" --base-gguf "$BASE"
  ab wave8 measure "$N" B --cohorts fresh common search rescore
  ab wave8 measure "$N" B --cohorts dev
  ab wave8 measure "$N" B --cohorts general reserve transfer speakers news controls syntax noise
  ab wave10 switch "$N" --model "$F/runs/v10/switched.gguf"
  ab wave10 rule "$N" --model "$F/runs/v10/switched.gguf"
  ab wave10 native "$N" --before "$C" --model "$F/runs/v10/switched.gguf" \
    --built "$F/runs/v10/switched.json" --output "$N/w10-native.json"
  ```

### W11: delegation in a sandbox

`delegation.py` prepares a research instrument, not a recorder or an agent runner. It uses
[fictional issues](../bench/agentbench/delegation/issues.json), never a user's workspace.
`audit` checks the allocation, not human participation. The 30 training slots, 10 open
development slots and 20 reserved qualification slots each require a different consenting
speaker. Each has two sessions of 25 tasks. A split reuses its 50 situations across speakers;
the three splits share no repository, task family or designated terminology family.

```sh
ab delegation audit
ab delegation cards --slot 1 --session 1
ab delegation form --slot 1 --session 1
ab delegation score --split dev < "$SCREENED_DEV_JSONL"
ab delegation score --split qualification --frozen-sha256 "$PIN" < "$SCREENED_QUALIFICATION_JSONL"
```

Obtain separate authorization for recruitment and collection. Give speakers the situations,
not the operator form or a script. `ab delegation --help` specifies the custodian's checks.
Keep recordings, consent, identities and completed forms outside the repository. Never feed
qualification or development material into training. A custodian must verify distinct people,
screen for private content, keep qualification closed and permit only the frozen run.
The scorer checks declarations and the candidate pin, not the truth of those declarations.

Report raw WER against both verbatim speech and confirmed intent, and delivered WER against
intent. An intact instruction needs nonempty delivery, every labelled critical value exact,
every reviewed constraint and polarity kept, no unsupported addition and no required correction.
ASR errors count against that share of submissions but do not enter WER. Missing assignments
remain visible; incomplete qualification is refused. Report paired sandbox outcomes separately:
typed intent and unedited delivery must start from the same verified setup after a reset.
No outcome is inferred from WER or from a missing trial.

### W11: two-sequence word risk

For an experiment in which the current recognizer's errors affect its next step, add
`--word-risk 8` to `full.py train` and `--with rapidfuzz==3.14.5 --with whisper-normalizer==0.1.12`
to the training environment. Keep the same manifests, optimizer and replay for the control,
without `--word-risk`. At each step compare the target with the current greedy transcript.
The cost is their normalized word edit count times the greedy sequence's probability among
the two, using the full CTC mass of each sequence at temperature 2. Add the weighted cost
to the technical loss before normalization by target tokens. The recorded CTC loss remains
unmodified. This is a training measure, not a change to decoding or to any evaluation score.

For a matched continuation from trained blocks, `--initial-run DIR` starts a fresh optimizer
from a completed run or mean of the same upper blocks. It does not resume a schedule. The
projection and bypass stay frozen; cache validation, replay, base loss and drift still refer to
IBM's checkpoint. The gradient check runs at the inherited weights. Keep the parent record
and apply the held-out exclusions to both generations of training inputs.

### W11: matched changes to critical values

The [contrast generator](../bench/agentbench/contrasts.py) makes 512 pairs
each for a letter, a digit, a plural ending, a host word, an identifier
word and a spoken separator. Within each pair, the two readings use the
same voice, rate and rhythm seed. Only one spoken word differs. The two
pronunciations must differ. The synthetic training and check voices are
disjoint for this experiment, not necessarily for earlier training.

Use [CMUdict](https://github.com/cmusphinx/cmudict/tree/74790861f652b15e4ac49015a90074ad62a27690)
at that revision. Keep `cmudict.dict` and `LICENSE` together in `$DICT`.
Use the W6 voice exclusion list and the original
[paired-source index](../benchmarks/results/20261221-agentbench-w11-eligibility-paired.json)
for script reproduction only. The generator checks prior texts on the Mac.
Only the resulting fictional scripts go to the synthesis host.

```sh
contrast() {
  uv --no-config run --frozen --project bench --isolated --python 3.12 \
    --with sherpa-onnx==2.0.4 --with espeakng-loader==0.2.4 --with soxr==1.0.0 \
    python bench/agentbench/contrasts.py "$@"
}
contrast prior "$PRIOR_INDEX"
contrast scripts "$DICT" .build/agentbench/w6/train/bad-voices.json "$PRIOR_INDEX" "$SCRIPTS"
contrast synth "$SCRIPTS" "$NEW_DIRECTORY"
contrast verify "$NEW_DIRECTORY"
contrast score "$NEW_DIRECTORY" "$PREDICTIONS"
```

Keep the original `takes.jsonl`, WAVs and voice licences. VITS draws are
not reproducible byte for byte. Omit both recordings if either duration
is outside 1–22 seconds. Fit only on `role=learn`, never the whole file.
For `role=check`, supply one `id` and `text` per retained row in file order.
The recognizer sees audio alone. Count a value only when its own reading
is present and its partner's is absent. Count a pair only when both pass.

### W11: FOSDEM developer speech

The [FOSDEM 2025 inventory](../bench/agentbench/fosdem.tsv) fixes 116 English developer-room
talks and both source digests per talk. Run from the repository root on the storage host:

```sh
uv --no-config run --no-project --python 3.12 --with imageio-ffmpeg==0.6.0 --with webrtcvad-wheels==2.0.14 \
  python bench/agentbench/fosdem.py --download
python3 bench/agentbench/fosdem.py --verify
```

Keep the sources and `provenance.json` with the audio in `benchmarks/data/agentbench/w11/fosdem/`.
The [recording archive](https://video.fosdem.org/2025/) and
[call](https://archive.fosdem.org/2025/news/2024-11-03-call-for-presentations/) name CC BY.
Each selected WebM also records `LICENSE=CC BY`. The
[speaker manual](https://archive.fosdem.org/2025/manuals/program/speaker/) says CC BY-SA.
Internal research only: preserve attribution and both notices, and resolve this discrepancy
before any distribution. The [archive FAQ](https://video.fosdem.org/2025/FAQ.txt) identifies
Whisper tiny as the source of the unverified VTT captions. Never treat them as human references.

The [inventory audit](../benchmarks/results/20261221-agentbench-w11-fosdem.json) covers the
originals, segments and exclusions. Use **eligible-train.jsonl** (13,143 clips, 26.33 hours)
and **eligible-dev.jsonl** (1,563 clips, 2.94 hours). Do not train on the unfiltered manifests.
Caption review excluded 19 whole sessions for possible other speakers or unreliable captions.
The remaining 88 and 9 programme presenters are disjoint, as are the sessions, audio digests
and complete case-folded caption word sequences. This is not speaker verification. Programme
spelling hints are for training review only; the development set receives none.

### W11: paired supervision

Use the [pilot commands](#measure-and-train), [W6 inputs](#w6-verbatim-recognizer)
and a fresh output directory. Transcribe the same 6,000 training clips with each pinned
challenger. Only audio goes to the recognizers. Run one accelerator job at a time.
Run the Metal teachers on the Mac. For the CUDA pass below, use `fit_env` with both
`torch` and `torchaudio` at 2.11.0 on Linux. Keep relative audio paths identical.

```sh
X=.build/agentbench/w11
F=.build/agentbench/w6
A="$F/train/pseudo-a30.jsonl"
teachers() {
  for arm in "${@:3}"; do
    uv --no-config run --project bench --isolated --python 3.12 \
      --with sherpa-onnx==2.0.4 --with transcribe-cpp==0.6.0 \
      python bench/agentbench/challenger.py run --arm "$arm" --input "$1" --output "$2/$arm.jsonl"
  done
}
teachers "$A" "$X/general" qwen3-asr-1.7b cohere-transcribe-2-nano parakeet-tdt-0.6b-v3
ab mix sample --manifest "$D/pool/pool.jsonl" --ids "$A" --per-corpus 6000 --output "$X/even.jsonl"
ab mix correct --pool "$X/even.jsonl" --decode "$F/pool.stock.jsonl" --output "$X/corrected.jsonl"
ab distill --pseudo "$A" --corrected "$X/corrected.jsonl" --teachers "$X/general" --out "$X/labels"
```

Train against one label set at a time. Compare the original with `provider` (the W7
correction, otherwise the original), `vote` (all three challengers agree on a complete
edit against the original), and `supported` (at least two agree with the W7 correction).
A missing vote cannot reduce the required support. Provider agreement on these clips
is a label diagnostic, not independent evidence of transfer.

For the technology pilot, the first 3,459 rows of the source training manifest are the
first 24 talks. The teacher decodes predate the review; `conference.py` checks the
unfiltered input digests and applies the pinned eligibility list **before** selection
and scoring. The development run excludes one talk and the training prefix excludes
three. Only the approved clips can supply a student target.

```sh
P="$D/w11/fosdem"
C="$X/conference"
head -n 3459 "$P/train.jsonl" > "$P/early.jsonl"
for part in early dev; do
  fit_env bench/agentbench/full.py decode --stock --manifest "$P/$part.jsonl" \
    --output "$C/$part/stock.jsonl" --device cuda --batch 8
  teachers "$P/$part.jsonl" "$C/$part" cohere-transcribe-2-nano parakeet-tdt-0.6b-v3
done
teachers "$P/dev.jsonl" "$C/dev" qwen3-asr-1.7b
ab conference prepare "$C/early" "$C/pilot"
$SAY synth --input "$C/pilot/scripts.jsonl" --field reference --reference reference \
  --output "$D/w11/conference/tts" --manifest "$C/synthetic.jsonl" --rates 0.85,0.93,1.0,1.05 \
  --shares libritts=6,vctk=7,kokoro=7 --exclude-voices "$F/train/bad-voices.json" --workers 5
ab conference pair "$C/pilot/accepted.jsonl" "$C/synthetic.jsonl" "$C/pairs"
ab conference compare "$C/dev" "$C/report.json" --run student "$STUDENT_DEV_DECODE"
```

Keep a training clip only when Cohere and Parakeet differ by at most 20% of the longer
normalized word sequence, and each differs from stock by at most 30%. Require complete
readings, plausible rate and length, and no W7 text overlap. Both peers must support a
change to stock. The captions do not vote. Sample across presenters, drop an invalid
pair together and use the same targets, in order, at each training size. Use only
`eligible-dev.jsonl` for the student decode. Compare with Qwen on every usable reading
and with the matching normalized words of the two peers where they agree. Neither
comparison is a human reference. Do not select transcripts on the eight technical cohorts.

### W11: additional conversational training speech

The [source record](../benchmarks/results/20261221-agentbench-w11-expansion.json)
uses whole training shards from the W5 pins, not the test inventory below.
Build the mask on the machine with the existing W5–W10 manifests and W7 text
guard. Move just the mask to the storage host for the remaining commands.

```sh
mkdir -p .build/agentbench/w11
MASK=.build/agentbench/w11/expansion-mask.json
ab expansion plan "$MASK"
ab expansion acquire "$MASK"
ab expansion build "$MASK"
ab expansion verify "$MASK"
```

Keep the provider notices and `provenance.json` with the local files. The
22 shards gave 19,018 additional recordings, 45.07 hours, across AMI headset
and distant microphones, People's Speech `clean` and English VoxPopuli.
Selection excludes the earlier pool's segments, its long recordings' source
groups, known prompts and audio, and held-out identities where available.
Verification repeats selection and checks each decoded WAV. Do not infer new
speakers from new clips: 399 of 471 named speakers also occur in the prior pool.
People's Speech has recording groups but no speaker IDs here.

### W11: matched AMI microphones

The [AMI training release](https://huggingface.co/datasets/edinburghcstr/ami/tree/46f28f2503e2ec48f8867a84eef356c70476beab)
provides a headset recording at the same timestamps as each of the 5,000 distant
microphone clips in the expansion. Keep the AMI attribution and CC BY 4.0
licence. These are additional views of the same words, not 5,000 new sentences.

Run `ab channels plan "$SOURCES"` with the W5 provenance and expansion manifest.
Move the source list to the storage host. After `ab expansion verify "$MASK"`,
run `ab channels acquire "$SOURCES"` and `ab channels verify "$SOURCES"`.
Verification rebuilds the pairing from the original training shards and
checks both WAVs, timestamps, transcript, speaker and meeting.
Matching timestamps do not guarantee that the sounds align. Before comparing
frames, run `ab channel_timing "$OUTPUT"` offline with a new output file.
Keep the per-recording results with the local data. A positive `delay_samples`
means the room microphone lags the headset at 16 kHz. A null result means
the delay was not confirmed. Do not treat it as zero or reuse one delay
for an entire meeting. The audit never changes the audio or manifest.

Use only `role=learn` for channel training. The 3,232 pairs in 17 meetings
have no speaker or meeting in common with the 1,768 pairs in six check
meetings. Those six meetings form one connected group. Do not mix in old
AMI replay: some of the check speakers occur there.

To reproduce the [power-order comparison](#agentbench-w11-when-each-frequency-band-is-strongest--2026-12-21),
start with the timing audit and use new output paths. The plan
contains only the two audio identities, paths, lengths and rounded
delay for each check pair. The recognizer does not load annotations.

```sh
ab band_order plan "$OUTPUT" "$SIGNALS"
fit_env bench/agentbench/band_order.py predict "$SIGNALS" "$READINGS" --device mps
ab band_order score "$READINGS" "$REPORT"
```

For the recorded CUDA run, use `--device cuda` and
`torchaudio==2.11.0` with `torch==2.11.0` in `fit_env`.
Keep the readings local. The command prints feature hashes
for both microphones, the level control and the three ordering
conditions. The earlier suppression comparison is separate.
Only the check pairs enter this replay. The headset supplies
information unavailable to a single-microphone recognizer.

### W11: two public dictation checks

These are **evaluation only**, one speaker per source. Never feed their
references, categories or file names to recognition. Use `ab public_probe acquire`
on the storage host and `ab public_probe verify` offline. Keep the two source
cards with the original audio. Verification binds the metadata, PCM and ordering
to the pinned releases. No third-party clips are inputs. System transcripts
enter only through the publisher's own references, described below.

- [Impact1337](https://huggingface.co/datasets/Impact1337/moroccan-accent-coding-english-speech/tree/57fec85c107b74080b2db492fa3fd160b0e47fea)
  (Apache-2.0): all 160 developer requests from the publisher's `train` partition.
  Leave the publisher's validation and test partitions unopened. Use `text`,
  not the Qwen target.
- [Mansoor, Wisal, Bhatti and Shakir](https://huggingface.co/datasets/hey-lemon/streaming-dictation-asr/tree/1aa347ee84acd5f8c83e8d0e23532c2e170062b6)
  ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)): the 116 in-house
  recordings in `data/metadata.csv`. Simulated accents do not add speakers.

**What was said is the reference of these recordings**, not the script. The
publisher's program proposed an edit to the script where several of eleven
recognizers had written the same departure. One member of the publisher's team
listened to every recording, accepted or rejected each proposal and corrected
six texts by hand ([paper](https://arxiv.org/abs/2611.16919), Appendix B).
Fillers and cut-off words are left out by the publisher's rule.
`public_probe.py` composes the texts from `data/verbatim/` of the pinned
release into `stream-spoken.jsonl` and checks its digest. `stream.jsonl` keeps
the script that the reader was given, as a second reading.

| Condition | Recordings | Words said | Word edits from script to speech |
|---|---:|---:|---:|
| Quiet | 73 | 8,594 | 356 |
| Fan noise | 17 | 1,072 | 29 |
| Whispered | 16 | 1,292 | 21 |

**Long restarts are often missing.** Repeated words belong in these references,
and many short repeats are there. But an added passage was proposed only if at
least three recognizers wrote exactly the same words, so a longer repeat with
small differences was lost. In `008-x-twitter` the reader starts the first
sentence twice, and repeats a part of one in `022-linkedin` and `080-whatsapp`.
No edit was proposed for any of the three, although 11, 11 and 10 of the
publisher's eleven saved transcripts hold the repeat. A few others were
proposed and rejected, such as `which is a common` in `052-google-docs`.
Nobody here has listened to these places. A recognizer that writes such a
restart gets insertions for words that were probably said.

Run `ab public_probe score "$PREDICTIONS" "$REPORT"` on complete JSONL in
`coding.jsonl`, then `stream.jsonl` order. Each row needs `id` and the strings
`stock`, `specialist`, `stock-lm` and `specialist-lm`. Empty transcripts count.
The stream is scored against what was said. `--reference script` gives the
second reading, which the [results of 21 December](#agentbench-w11-transfer-to-public-developer-requests--2026-12-21)
used. The scorer uses the W5 decision on `stock` for both switches. It counts exact
normalized utterances, word edits, new deletion spans and polarity marker
differences. None establishes that an agent could complete the instruction.

### W11: isolated spelling and digits

Use the [randomized readings](https://huggingface.co/datasets/sakshee05/alphanumeric-audio-dataset/tree/5d6afe2c9525e14dc93b1638818d5dfa85e36d3d)
by Sakshee Patil (MIT, 2024) only for evaluation. Keep the licence, card,
collection protocol and description. Do not retain the survey, demographics
or source response identifiers. Never request address audio. The prompts
specify intended values, not verified verbatim speech.

```sh
uv --no-config run --frozen --project bench --with soxr==1.0.0 python bench/agentbench/isolated.py acquire
ab isolated verify
ab isolated score "$BOTH" "$EARLY" "$REPORT"
```

Convert the recordings to mono 16 kHz PCM16. If a waveform has two
assignments, exclude both before recognition. Keep only complete pairs.
Pass only audio to the recognizer. Use `w11/randomized/paired.jsonl` order
for both prediction files. Both need `id`. The first gives `stock` and
`specialist` text. The second gives `early` text and the `early_switch`
and `second` booleans. The scorer calculates the late switch from `stock`.
Count a complete reading only when the entire normalized character string
matches. Also count responses with both values correct.

### W11: numerical commands

[Timers and Such 1.0](https://doi.org/10.5281/zenodo.4623772) contains
timers, alarms, arithmetic and conversions. The archived licence and
[paper](https://arxiv.org/abs/2104.01604) specify CC0 1.0. Use the
2,151 real recordings only for evaluation, including `train-real`.
The 95 session identifiers do not establish 95 different speakers.

```sh
ab numeric acquire
ab numeric verify
ab numeric score "$PREDICTIONS" "$REPORT"
```

Run acquisition on the storage host. Only pinned byte ranges for the ZIP
directory, licence, real recordings and associated labels are needed.
Verification rebuilds the selection and checks every WAV offline.
No demographic table or synthetic recording is used.

Give the recognizer only audio. Supply one prediction per row of
`w11/timers/evaluation.jsonl`, in order, with `id`, `stock`, `specialist`,
`early`, `late`, `early_switch` and `late_switch`. The last two are booleans.
The scorer checks the selected branches and recomputes the late switch.
Count exact normalized commands, raw word edits and new deletion spans.
Separately, a strict parser must recover the command type and all values,
including signs, units, operand order and time of day. A failed parse
earns no credit. Report parser coverage on the references too.

### W11: short words from real speakers

Use Pete Warden's [Speech Commands v0.02](https://arxiv.org/abs/1804.03209)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
On the storage host, `ab keywords acquire` keeps the
[original archive](https://storage.googleapis.com/download.tensorflow.org/data/speech_commands_v0.02.tar.gz),
licence and attribution. `ab keywords verify` reproduces the selection
offline and checks the original PCM in every canonical WAV.

Only the publisher's training partition supplies examples. Exclude
all validation and test speakers, duplicate audio and background noise.
Separate speakers by a second hash before sampling one take per speaker
per round. Use `role=fit` for learning and `role=check` for the
within-training comparison. The ten digits are positive examples.
The other 25 words test false activations. These short recordings
cannot establish recognition of continuous numbers.

The [source check](../benchmarks/results/20261221-agentbench-w11-keywords.json)
selected 21,760 fit recordings from 1,656 speaker groups and 2,720
check recordings from 407 other groups. None shared a waveform with
the publisher's reserved partitions. No identifier or audio hash
overlapped the 3,546 held Voiceour recordings.

### W11: computing lectures with edited captions

The [source inventory](../bench/agentbench/congress.tsv) pins 12 original
English Opus files from the Chaos Computer Club and the matching
[C3Subtitles](https://c3subtitles.de/) releases. Use them **only for
evaluation**. Keep the originals, embedded credits, licence notice and
`provenance.json` together under `w11/congress` on the storage host.
The [source checks](../benchmarks/results/20261221-agentbench-w11-congress.json)
confirmed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
in each recording and on its archival record.

```sh
for action in acquire verify; do
  uv --no-config run --no-project --python 3.12 --with imageio-ffmpeg==0.6.0 \
    --with webrtcvad-wheels==2.0.14 python bench/agentbench/congress.py "$action"
done
```

Verification repeats extraction offline. Six audio files omit part of
the video opening. Each `offset_ms` converts subtitle time to audio
time. Three independent waveform comparisons per talk agreed to
within one sample. The filters exclude possible speaker changes and
questions. They do not verify speaker identity. The 2,229 excerpts
total 5.37 hours and share no ID or waveform with the 3,546 held rows.

Give the recognizer only the audio. Supply one prediction per row
of `evaluation.jsonl`, in order, with `id` and an `arms` object.
Map each arm name to raw text and include `stock`. Score on the Mac
with the W1 catalogue, W2 document counts and the pinned manifest:

```sh
uv --no-config run --frozen --project bench --with wordfreq==3.1.1 \
  python bench/agentbench/congress_score.py "$PREDICTIONS" "$REPORT"
```

Count a spelling once per excerpt. The 3,489 nonordinary W1 terms
each appear in at least three W2 documents. A distinctive term has
an internal capital or digit, or a frequency below 10 per million
in [wordfreq](https://doi.org/10.5281/zenodo.7199437). First use
means the first retained caption with that spelling in the talk.
The [caption workflow](https://wiki.c3subtitles.de/en:postprocessing:contribute)
allows machine drafts and omissions. Disagreement does not establish
word error or unsupported speech.

### W11: mixed letters and digits

Use only human English recordings from `equations_train` in the
[pinned Speech2LaTeX release](https://huggingface.co/datasets/marsianin500/Speech2Latex/tree/404612abca0f035617fe81fa644f86b554854a80).
Keep the original card, credits and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)
notice with the five source files. Use the pronunciation as a weak
prompt, not a verbatim transcript. Do not execute or interpret formulas.

On the Mac, `ab symbols guard "$VALUES"` writes only negative fingerprints
of alphabetic development values. Keep them private. On the storage host,
use that file and the original [expansion mask](#w11-additional-conversational-training-speech)
with `soxr==1.0.0`:

```sh
ab symbols acquire "$MASK" "$VALUES"
ab symbols verify "$MASK" "$VALUES"
```

Verification reconstructs the selection and every mono 16 kHz PCM16 WAV
offline. The last source file also contains Russian speech. Select by
language and human origin before decoding. Compare held IDs and audio
digests only on the Mac. Include both roles in the qualification exclusions.
Only `role=fit` can supply training examples. Never give the recognizer
the prompt, automatic reading or source identity.

The [source check](../benchmarks/results/20261221-agentbench-w11-symbols.json)
found 241 expression fingerprints shared across the original roles.
Removing all corresponding readings left 2,496 training recordings from
20 groups and 251 check recordings from seven other groups. Of these,
1,813 and 174 respectively switch between letters and digits at least
twice. All five [annotation requirements](#agentbench-w11-spoken-letters-and-digits--2026-12-21)
still passed. No identifier or waveform matched the 303,812 earlier
training and W11 rows or the 3,546 held records.

### W11: English terms in Nepali prompts

Use the [original training partition](https://huggingface.co/datasets/devrahulbanjara/ne-en-codeswitching-asr-technical-interview/tree/06feb6aef040848bf25febc9a354612feab4e8e0)
**only for evaluation**. Keep the card, Apache 2.0 licence, attribution
and original shard together. On the storage host, use the same
negative fingerprints as for [mixed symbols](#w11-mixed-letters-and-digits):

```sh
ab embedded acquire "$MASK" "$VALUES"
ab embedded verify "$MASK" "$VALUES"
```

Verification reconstructs both manifests and all 601 mono PCM16 WAVs
offline. The [source check](../benchmarks/results/20261221-agentbench-w11-embedded.json)
found one silent waveform. Keep it as a nonspeech control and exclude
its written target from term counts. None of the 601 recording IDs
or audio hashes matched the 306,559 earlier training and W11 rows
or the 3,546 held records.

Give recognition only `w11/latin-context/speech.jsonl`. After recognition,
use `ab embedded_score "$PREDICTIONS" "$OUTPUT"` on the Mac. Supply
one row per recording in order, with `id` and `arms` mapping each
label to raw text, including `stock`. Score each documented term
once per prompt between the first and last Devanagari characters.
A term anywhere in the prompt can support an output. Report exact
case, misses of capitalized initialisms, unsupported terms and silent
output separately. Agreement with a generated prompt is not a
verbatim speech score.

### W11: five recordings per computer task

The [source check](../benchmarks/results/20261221-agentbench-w11-desktop-tasks.json)
uses the original AudioPrompts recordings and the corresponding
OSWorld instructions. Keep both Apache 2.0 licences, the card,
attribution and original MP3 files. Use the same negative
fingerprints as for [mixed symbols](#w11-mixed-letters-and-digits).
On the Linux storage host with `imageio-ffmpeg==0.6.0`, run:

```sh
ab desktop_tasks acquire "$MASK" "$VALUES"
ab desktop_tasks verify "$MASK" "$VALUES"
```

Verification repeats task selection and conversion offline.
`inventory.jsonl` covers all 1,450 exposures. For the 17 files
without a usable waveform, the exclusion key is the original
MP3 digest. Compare only IDs and audio digests with held
records on the Mac. No identifier or available digest matched
the 307,160 prior training and W11 entries or 3,546 held records.

The [290-task plan](#agentbench-w11-spoken-computer-tasks--2026-12-21)
failed source verification. Each failed MP3 had a missing frame
header and a break in the packet sequence. Do not repair it,
skip the error or use the four remaining takes from that task.
The separate complete-task comparison retains 273 groups and
1,365 recordings. Give recognition only `w11/spoken-tasks/speech.jsonl`.
Keep `evaluation.jsonl` for scoring. Never train on this source.

Use the two [top-24 lattice directories](#w6-verbatim-recognizer)
from stock Granite and the four-run mean, and the
[sparse routes model](#w11-compact-language-scores):

```sh
ab desktop_decode "$STOCK" "$MEAN" "$ROUTES" "$PREDICTIONS"
ab desktop_score "$PREDICTIONS" "$OUTPUT"
```

The switch uses the stock greedy text for both decisions.
The scorer checks a task’s numbers, initialisms, mixed-case
names and dotted words in order. Each detail needs a separate
match. Intervals resample tasks, not speakers or individual
recordings. The [results](#agentbench-w11-retaining-computer-task-details--2026-12-21)
include both raw and W5-rendered readings.

### W11: Indian English technical lectures

The [source record](../benchmarks/results/20261222-agentbench-w11-indian-lectures.json)
pins the train split of `raianand/TIE_shorts` at revision
`28c53e285feae86f4ba25d8aaeca4fd0c709784c`: NPTEL course lectures in
Indian English. The card metadata names Apache 2.0 and the card text
CC BY-SA 2.0; NPTEL has published its lectures under CC BY-SA since 2014.
Use the clips only for local training. Publish no audio, transcript or
weights trained on them.

Acquisition requested only the audio, clip ID, transcript, duration and
speaker ID columns, never the gender, caste, region, career, speech
class, discipline or topic columns, and never the validation or test
splits. Speaker IDs are stored as hashes. The 7,880 clips last 54.78
hours and come from 331 speakers. The transcripts are edited captions
with casing and punctuation, not verbatim speech: 4,744 clips (31.8
hours, 328 speakers) use only letters and plain marks, and 2,940
contain digits.

No clip ID, audio digest or whole-utterance prompt matched a held
record. No audio digest matched prior training; one prompt did. Each
clip has its own lecture key, so a held-out split must group by
speaker. The [general confirmation inventory](#w11-general-confirmation-inventory)
excludes all 7,880 clips.

### W11: acoustic word counts

`word_tail.py` replays the ordinary routes beam on the original Granite
posteriors. Supply one [beam lattice](#w6-verbatim-recognizer) per row,
with 24 labels per frame. Use a new output file for each cohort:

```sh
ab word_tail general "$GENERAL_LATTICES" "$X/general-tail.jsonl"
ab word_tail accents "$ACCENT_LATTICES" "$X/accents-tail.jsonl"
ab word_tail noise "$NOISE_LATTICES" "$X/noise-tail.jsonl"
```

Compare the ordered lattice digest with `sources` in the
[word-count record](../benchmarks/results/20261221-agentbench-w11-word-tail.json).
`text` is either `greedy` or `beam`, never a combination. `upper_tail`
is the acoustic probability bound for at least two more words than
the beam reading. It is absent from the decision (`null`) when the
lexical check alone settles the choice. This check does not replace
the [paired promotion gate](#paired-fixed-corpus-promotion-gate).

### W11: acoustic support for an extra word

`ctc_gap.gap_scores(logp, words, probes)` measures the
[support for a possible omission](#agentbench-w11-listening-for-one-more-word--2026-12-21).
Use finite character log probabilities, one row per frame.
Column 0 is blank, column 1 is the word delimiter, and
the remaining columns are letters. Omit unsupported labels
without changing the probabilities of the others. Each word is
a tuple of letter IDs. Each probe is a pair of the number of
preceding words and a word to insert.

The result gives log probabilities for the unchanged sequence,
any one nonempty word at each gap, and the requested spellings.
Every word ends with a delimiter after CTC collapse, including
the last word. Do not add probabilities across gaps. Inserting a
copy before or after a word gives the same sequence. The
calculation cannot add words to a reading.

### W11: acoustic scores for local changes

`ctc_splice.splice_scores(logp, base, edits)` compares complete
token sequences, not isolated words. Supply finite log scores
with one row per frame and blank in column 0. Keep the original
scores if unused columns are omitted. Each edit is a separate
`(start, stop, replacement)` on the collapsed nonblank `base`.
Use the same half-open offsets as Python slices.

The first result is the log probability of the original sequence.
Each following result sums all alignments for one changed sequence
in log space. An impossible sequence gives `-inf`. For example,
removing a token between identical labels requires a blank between
them. The calculation does not choose a reading or change the
[recognizer](asr.md#model-contract-and-vendor-rules).

### W11: can the recognizer spell a reading?

`ctc_surface.surface_path(ids, logp, pieces, target, floor)` checks
one proposed spelling against the saved frame scores. Use rows
with the most likely label first. Give each nonblank ID its
original bytes, including any leading space. Silent IDs have
empty bytes. Give the target as bytes too. The check folds
whitespace after joining the pieces, not between individual
bytes of a character.

The result is `None` if no path spells the target. Otherwise
`labels` gives the raw frame IDs, including repeats and blanks.
`gap` is the minimum loss in nats against the best raw path.
The floor restricts new label runs, not continued repeats or
blanks. This check does not apply the no-speech rule or rank
transcripts by their combined probability.

### W11: parallel search on saved predictions

For research on saved CTC frames, compile the optional CPU kernel
into a fresh output directory. Keep floating-point contraction off
to preserve the reference order of multiplication and addition.

```sh
mkdir -p "$X/fast"
c++ -std=c++17 -O3 -ffp-contract=off -fPIC -shared -Wall -Wextra -Werror \
  bench/agentbench/fast_beam.cpp -o "$X/fast/prefix.so"
```

In the bench Python environment, load `fast_beam.Kernel(path)` once
per worker. Pass each recording to
`kernel.search(ids, logp, width, scorers, floor)` once. It returns
one token list per scorer, in input order. Use `None` for acoustic
search alone. Each scorer must have immutable, hashable states.
Equal states must give identical future scores and transitions.
Check new scorers against `beam.search` before relying on them.
Keep matched application timing separate from research jobs.

On the CUDA research host, `fast_lattice.lattices(scores, lengths, top)`
returns a list of the same `(ids, logp)` pairs as `full.lattice`
and the number of frames checked for ties on the CPU. Supply a
batch of logits and each clip’s unpadded frame count. Only the
requested labels are retained. The [comparison](#agentbench-w11-reusing-frozen-speech-features--2026-12-21)
checks exact order as well as probability.

### W11: compact language scores

For offline search, pack the four-gram model without changing its
probabilities. Use a new output file. Keep the original data and
notice. The packed file includes the notice and source digest.

```sh
mkdir -p "$X/compact"
ab compact_lm pack "$D/lm/tokens-routes.npz" "$D/lm/NOTICE-routes" "$X/compact/routes.npz"
ab compact_lm verify "$D/lm/tokens-routes.npz" "$D/lm/NOTICE-routes" "$X/compact/routes.npz"
```

Pass `compact_lm.CompactLM(path)` to `beam.Fusion` instead of
`beam.LM` in an offline experiment. The scorer maps the packed
file directly. Its state carries each usable suffix of the
current history. Do not mix states between the two scorers.
When enough histories have no children and a zero backoff, the
packer omits their empty rows. A bitmap locates the remaining
rows without changing any token number. The same reader can
score both dense and sparse files.
The verifier checks every child range, suffix and probability
against the original. File size does not measure process memory
or recognition latency.

### W11: more takes of Tech Sentences

The W1 inputs hold 1,280 real technical sentences for training. The same [data
set](https://huggingface.co/datasets/danielrosehill/Tech-Sentences) (Daniel
Rosehill, CC BY 4.0) has 11,448 eligible takes with a known recording session
in the provider's train split. Only 43 of them pass every separation from the
evaluation sets: 1,272 are in training already and 9,964 more come from a
session that also holds an evaluation take.

777 further takes (1.05 hours, 642 terms, 132 sessions) are registered for
later training. The full term rule of `fresh.py` holds against every cohort:
no term or family key of an evaluation row occurs in a text or label, and no
label in an evaluation reference. No sentence is shared, nor any run of eight
words. The takes come from no session of the developer set, the requests,
`fresh`, `transfer` or `reserve`. They do share 60 sessions with `common`, 41
with `search` and 16 with `rescore`. Those three were drawn later, from
sessions that training already held. No recognizer had read a take before its
registration.

**How to read a gain from these takes.** Neither the old nor the new technical
rows are independent of the cohorts.

- **Sessions.** 1,218 of the 1,280 earlier rows share a recording session with
  an evaluation set that was drawn later: 612 with `common`, 483 with `search`
  and 123 with `rescore`.
- **Speaker.** One man reads all takes, and he is also the voice of every
  technical cohort but `speakers` and `news`. A gain on the other six can be a
  gain on his voice and microphones. Only other speakers can show that it
  carries over.

### W11: recordings for an independent general test

3,093 recordings (4.79 hours) are set aside for one reading by a frozen
candidate: 600 of LibriSpeech clean and 600 of other, 1,500 of AMI (headset
microphones, one second and longer) and all 393 eligible of FLEURS. They come
from the publishers' validation partitions
([LibriSpeech](https://huggingface.co/datasets/openslr/librispeech_asr),
[AMI](https://huggingface.co/datasets/edinburghcstr/ami),
[FLEURS](https://huggingface.co/datasets/google/fleurs), all CC BY 4.0). The
closed half of the [corrected
sets](#agentbench-w11-corrected-references-for-general-speech--2026-12-22)
joins them.

**Why not the test partitions.** This project has read all of them:
LibriSpeech, AMI and FLEURS in September with the recognizer of that time,
VoxPopuli and Earnings22 in November with shipping Granite, to count false
terms. As far as the index and the records show, no study of waves 6 to 11
read a test recording outside the December screen and the open corrected half,
and none of its choices rests on the older readings. But the December screen
already holds nearly every speaker of the LibriSpeech and AMI tests. The
validation partitions have other speakers.

**The draw.** Sizes, order and exclusions were fixed before the files were
opened. No recording shares its audio, its whole text, its speaker or its
meeting with a registered row; two AMI speakers of the training inputs are
left out. The draw holds 40 and 33 LibriSpeech speakers, 19 AMI speakers in 18
meetings and 149 FLEURS sentences. The publishers' texts give the same words
as the leaderboard's on the 600 December recordings of LibriSpeech and AMI.

**Limits.** Publishers of speech models may have used validation data to steer
their training, so these recordings may not be new to the makers of either
recognizer. Their difficulty can differ from the test partitions; shipping
Granite will be read on the same rows to show that. Do not train on them.

### W11: recordings for a new jargon test

65 voices who do not occur in the registered training speech, as far as a
comparison by machine can tell, are set aside for one reading by a frozen
candidate. `tutorials` has 330 clips (76.0 minutes) of 36 narrators of [Spoken
Tutorial](https://spoken-tutorial.org/) software courses (IIT Bombay, CC BY-SA
4.0). `talks` has 255 clips (62.5 minutes) of 29 speakers of ACL conference
talks, from [ACL 60/60](https://aclanthology.org/2023.iwslt-1.2/) and
[MCIF](https://huggingface.co/datasets/FBK-MT/MCIF) (both CC BY 4.0). 296
spare clips replace those that a listener drops.

**Why.** The eight technical cohorts are spent, and one man reads six of them.
The goal for jargon stays below 5.00%, now as the mean of these two cohorts,
beside the 300 VoiceCodeBench recordings.

**The choice.** The plan was frozen before any sound was fetched. The first
pool gave 25 tutorial voices instead of 35, so an amendment widened the pool,
let a comparison of voices define a speaker instead of the name, and accepted
25 as the minimum. No list was locked and no recognizer had read a clip by
then. A program chose three of four clips for documented software terms in the
published captions and every fourth by digest alone; an MCIF talk gives one
stretch of two minutes. No recognizer has read a clip. No clip shares eight
words in a row with a training text or an open evaluation text.

**Limits.** The references are published captions until a person has checked
them by ear. The speech explains; it gives no orders to an agent. Both base
recognizers trained on YODAS and may have heard some tutorials. Five tutorial
voices resemble narrators of YODAS videos that we looked at but never
registered or trained on. Do not train on any recording of these sources.

### W11: general confirmation inventory

[W7](../research/prereg/agentbench-w7.md) allows a fresh draw only after raw macro U-WER
on the nine natural December splits falls strictly below 5%. Before then, lock the source
partitions, exclusion keys and sampling rule, **not** a seed or selected rows. With fresh
output paths, use `ab qualification exclusions "$INDEX"` on the existing public manifests.
On the storage host, use `ab qualification acquire "$CACHE"` and
`ab qualification audit "$CACHE" "$INDEX" "$AUDIT"`. Only the opaque index crosses hosts.
No VoiceCodeBench rows are inputs. Do not use the test partitions as training data.

The [source inventory](../bench/agentbench/qualification_sources.json) pins the test shards
and cards. The [access terms](https://huggingface.co/datasets/hf-audio/open-asr-leaderboard/blob/de79e57adf9983993bcc72586d7313460825f5eb/README.md#access)
require prior agreements for Common Voice, GigaSpeech and SPGISpeech. Acquisition skips all
three. Only documented approvals and licensed local inputs can complete the inventory.
`qualification.py draw` requires the frozen candidate digest, exact per-split error and word
counts, complete coverage and no failures. It derives the sampling phase from the full
aggregate. Verify the exclusions cover the candidate's actual training sources before use.
A reduced draw cannot qualify.

The W11 index now excludes 327,173 original or synthesized recordings from the
[training expansion](#w11-additional-conversational-training-speech), both eligible
[FOSDEM](#w11-fosdem-developer-speech) partitions, the corresponding synthetic
pilot, the [public checks](#w11-two-public-dictation-checks), the 5,000 additional
[headset recordings](#w11-matched-ami-microphones), the 138
[isolated readings](#w11-isolated-spelling-and-digits), all 6,144
[matched value readings](#w11-matched-changes-to-critical-values),
the 2,151 [numerical commands](#w11-numerical-commands),
24,480 [short words](#w11-short-words-from-real-speakers),
2,229 [lecture excerpts](#w11-computing-lectures-with-edited-captions),
2,747 [mixed readings](#w11-mixed-letters-and-digits),
601 [technical interview recordings](#w11-english-terms-in-nepali-prompts),
all 1,450 [computer task files](#w11-five-recordings-per-computer-task),
7,880 [Indian English lecture clips](#w11-indian-english-technical-lectures),
the 7,200 synthesized clips of the
[matched voice study](#agentbench-w11-cloned-and-accented-voices-for-the-transducer-specialist--2026-12-22),
967 VoxPopuli and Earnings22 recordings with
[corrected references](#agentbench-w11-corrected-references-for-general-speech--2026-12-22),
179,044 recordings of real speech for later training, registered in six parts
(12,535 telephone turns of EVI, 27,058 clips of People's Speech, 38,841 clips
of Hacker Public Radio and 100,610 clips of YODAS videos, 340.4 hours in
22,588 voice groups),
777 more [technical takes](#w11-more-takes-of-tech-sentences),
the 3,093 recordings of the [independent general
test](#w11-recordings-for-an-independent-general-test),
the 881 clips and 367 source recordings of the [new jargon
test](#w11-recordings-for-a-new-jargon-test),
and four sets of fresh scripts, each synthesized clean and with one noisy
copy: 4,974 readings of 2,487 generated scripts (`entities.py`, seeds 8101 and
8201), 9,960 of 4,980 more (seeds 8102 and 8202), 24,914 of 12,457 scripts
whose routes, paths, commands, host names, people and places come from public
sources (seed 8401), and 6,000 of 3,000 scripts that join a letter, a digit or
a word that sounds like one (`be`, `see`, `why`) to a name (seeds 990000,
990001 and 990004). No script of the last set shares eight words in a row with
an open evaluation text, in its written or its spoken form.
Keep the original `w11/conference/synthetic.jsonl` and `w11/twins/takes.jsonl`
under the AgentBench data directory. Resynthesis does not reproduce their
audio hashes. No historical training index can authorize a draw.
A recording without a published text adds no prompt to the index. No
registered clip has the audio of anything held before, or the recording or
speaker of anything outside this speech, and no caption shares eight words in
a row with an open evaluation text. 38 clips that did were left out. The
second part continues 584 recordings and 881 groups (a host, a set of videos
or an archive item) of the first, the third 2,555 recordings and 2,708 groups
of the first two, the fourth 568 groups of the first three and the fifth 1,668
groups of the first four, always in the same split. The sixth part holds 29,360
clips (100.1 hours) whose uploaded caption has an initialism, a name of public
software catalogues or another rare name. It continues 770 groups and no
recording of the others.
The [current audit](../benchmarks/results/20261225-agentbench-w11-eligibility-jargon-2.json)
leaves 16,312 possible takes before canonical PCM checks, as many as the
[audit of the sixth part](../benchmarks/results/20261224-agentbench-w11-eligibility-real-speech-6.json) and the
[audit of the independent test](../benchmarks/results/20261224-agentbench-w11-eligibility-independent.json),
whose texts exclude 43 AMI, 1 Earnings22 and 5 LibriSpeech clean.
There were 16,361 in the
audits of the [technical takes](../benchmarks/results/20261224-agentbench-w11-eligibility-tech-speech.json),
of the [first](../benchmarks/results/20261223-agentbench-w11-eligibility-real-speech.json),
[second](../benchmarks/results/20261223-agentbench-w11-eligibility-real-speech-2.json),
[third](../benchmarks/results/20261223-agentbench-w11-eligibility-real-speech-3.json),
[fourth](../benchmarks/results/20261223-agentbench-w11-eligibility-real-speech-4.json)
and [fifth part](../benchmarks/results/20261223-agentbench-w11-eligibility-real-speech-5.json) of the real speech
and of the [letter-word scripts](../benchmarks/results/20261223-agentbench-w11-eligibility-letter-words.json).
Before that speech there were 16,383, in the
[corrected-set audit](../benchmarks/results/20261222-agentbench-w11-eligibility-corrected.json).
Short telephone captions such as `okay` exclude 22 AMI recordings.
The corrected VoxPopuli clips had taken 543 before. The [audit before it](../benchmarks/results/20261222-agentbench-w11-eligibility-real.json)
left 16,926, unchanged from the [fresh-script audit](../benchmarks/results/20261222-agentbench-w11-eligibility-risk.json),
the [Indian lecture audit](../benchmarks/results/20261222-agentbench-w11-eligibility-lectures.json),
the [computer-task audit](../benchmarks/results/20261221-agentbench-w11-eligibility-desktop.json),
the [interview audit](../benchmarks/results/20261221-agentbench-w11-eligibility-embedded.json),
the [mixed-symbol audit](../benchmarks/results/20261221-agentbench-w11-eligibility-symbols.json),
the [lecture audit](../benchmarks/results/20261221-agentbench-w11-eligibility-congress.json)
and [short-word audit](../benchmarks/results/20261221-agentbench-w11-eligibility-keywords.json).
The short word prompts exclude 11 additional AMI recordings.
The [numerical audit](../benchmarks/results/20261221-agentbench-w11-eligibility-numeric.json),
[contrast audit](../benchmarks/results/20261221-agentbench-w11-eligibility-contrast.json),
[paired-source audit](../benchmarks/results/20261221-agentbench-w11-eligibility-paired.json)
and [previous audit](../benchmarks/results/20261221-agentbench-w11-eligibility-extended.json)
all leave 16,937 possible takes across the same six unrestricted partitions.
The first W11 expansion excluded four previously eligible AMI recordings
with duplicate folded prompts. The paired recordings excluded no further takes.
No sample was drawn and no new test audio was decoded.

**What had read this speech before its registration.** An earlier version of
this section named only the first 1,156 radio and video clips and all EVI
turns. That was incomplete, and this paragraph corrects it. The two
recognizers under study had read those clips and turns, and Cohere Transcribe
2 the 1,156 clips. Whisper base had also read speech of the first two parts
for quality checks. Of the radio it read the first 29.5 s of all 474 episodes,
the borders of 58, 12 s around 120 cuts and stretches of ten episodes, and it
guessed the language from 25 s of each. In the first part its texts
contributed to the exclusion of six whole episodes and moved the cuts of six
others. In the second part they removed one clip, `hpr3472-000034`. Six
doubtful episodes, three in each of these two parts, were kept after their
text was read, and a rule that compares voices was added, which removed 17
clips. Of the videos it read 40 random clips and three or four clips from each
of 60 trial videos, which set one constant of the word timing. It guessed the
language of 684 of the 4,974 videos considered for these two parts from up to
30 s each, and 47 were refused as not English. It read no People's Speech and
nothing of any part after the second. No training had used any of this speech,
and no recognizer under study had read any part after the first.

The [initial unseeded audit](../benchmarks/results/20261220-agentbench-w11-eligibility.json) checked
27 shards across six unrestricted splits. It left 16,941 possible takes before canonical
audio checks, and selected none. Distinct FLEURS takes of one previously unseen sentence
share a cluster, as in December. Disjoint recordings are **not** disjoint speakers: only
41 and 42 eligible takes of the two LibriSpeech splits have new speakers, and none on AMI.
Other historical exposures are possible. A fresh-speaker claim needs different evidence.

## Adding a tier

1. Add preparation in `bench/src/voiceour_bench/datasets_prep.py`, then register the tier in `prepare_tier()` and `run.py`.
2. Emit 16 kHz mono WAVs with stable, unique manifest ids; preparation records each file's byte
   length and SHA-256.
3. State source, license, split, selection order, and default size.
4. Add scorer behavior only when the manifest carries its evidence.
5. Test malformed ids, missing references, and new metric boundaries.
6. Produce a report with complete row-id evidence before baselining.

## macOS 27 native model prototypes — 2026-09-16

`bench/apple27/` compares native macOS 27 model routes with the production recognizer on 140
frozen clips: FLEURS en_US (95), LibriSpeech test-other (29), and synthetic TechTerms (16). It
reuses `VoiceCore` cleanup but changes no production code, settings or signing. Reference text is
scoring-only; no model sees it.

Run from the repository root on Apple Silicon with macOS 27, Xcode 27 / Swift 6.4, `uv`,
Python 3.12, and `jq`. Core AI exports load Apple's exporters from a pinned `coreai-models`
checkout:

```sh
mkdir -p .build/apple27/upstream
git clone https://github.com/apple/coreai-models.git .build/apple27/upstream/coreai-models
git -C .build/apple27/upstream/coreai-models checkout --detach "$(jq -r '.coreai_models.revision' bench/apple27/dependencies.json)"
swift build --package-path bench/apple27 -c release
uv --no-config sync --project bench
```

Upstream and model revisions live in [dependencies.json](../bench/apple27/dependencies.json).
For each engine, review and execute both printed installation commands; the helper never
installs. Both Whisper models share `whisper`.

```sh
python3 bench/apple27/coreai_environments.py whisper
python3 bench/apple27/coreai_environments.py wav2vec2
```

Source preparation explicitly permits downloads; export is offline and verifies source and
upstream exporter digests. To export the measured static wav2vec2 candidate:

```sh
.build/apple27/envs/wav2vec2/bin/python bench/apple27/coreai_export.py prepare --download \
  --engine wav2vec2 --model wav2vec2_asr_base_960h --revision torchaudio-2.11.0 \
  --output .build/apple27/sources/wav2vec2
python3 bench/apple27/run_command.py --prefix .build/apple27/logs/export-wav2vec2 --minimum-free-gib 6 -- \
  .build/apple27/envs/wav2vec2/bin/python bench/apple27/coreai_export.py export \
  --engine wav2vec2 --model wav2vec2_asr_base_960h --revision torchaudio-2.11.0 \
  --source .build/apple27/sources/wav2vec2 --output .build/apple27/exports/wav2vec2 \
  --dtype float32 --static
```

Whisper model ids and revisions come from the same pins and use `--dtype float16` (optional
`--static` for the fixed 448-token attempt). Use separate source/output directories. See
[coreai_export.py](../bench/apple27/coreai_export.py) `prepare --help` and `export --help`;
`--local-source` replaces downloading with a locally asserted revision.

Prepare public audio without recognition: first 200 LibriSpeech rows per split, first 100
FLEURS rows, and synthesized TechTerms. Filter to 15 seconds, then freeze the corpus:

```sh
uv --no-config run --project bench python -c \
  'from voiceour_bench.datasets_prep import prepare_librispeech, prepare_fleurs, prepare_techterms; prepare_librispeech(n=200); prepare_fleurs(n=100); prepare_techterms()'
mkdir -p .build/coreai
jq -c 'select(.audio_s <= 15.0)' benchmarks/data/librispeech/manifest.jsonl > .build/coreai/librispeech.le15.manifest.jsonl
jq -c 'select(.audio_s <= 15.0)' benchmarks/data/fleurs/manifest.jsonl > .build/coreai/fleurs.le15.manifest.jsonl
uv --no-config run --project bench python bench/apple27/prepare_corpus.py --output .build/apple27/corpus
```

Inspect `corpus.json` for source hashes, counts and tiers. Dataset revisions and the synthesis
voice are not independently pinned; absolute audio paths also make regeneration a new
measurement, not a promise of identical bytes or scores. The measured natural-speech subsets
retained 29 LibriSpeech and 95 FLEURS rows. Use a new run directory; outputs refuse overwrite.
The baseline may acquire the pinned Granite model on its first run.

```sh
swift build -c release
RUN=.build/apple27/runs/$(date -u +%Y%m%dT%H%M%SZ)
python3 bench/apple27/run_command.py --prefix "$RUN/granite" --minimum-free-gib 6 -- \
  .build/release/voiceour-bench pipeline --backend granite \
  --input .build/apple27/corpus/primary.manifest.jsonl --output "$RUN/granite.jsonl"
uv --no-config run --offline --project bench python bench/apple27/summarize.py \
  --manifest .build/apple27/corpus/primary.manifest.jsonl \
  --baseline "$RUN/granite.jsonl" \
  --result granite="$RUN/granite.jsonl" \
  --output "$RUN/summary.json"
```

For other routes, use the same manifest and fresh outputs. Python scripts expose `--help`;
the Swift argument parsers are in their linked sources:

- [SpeechLab.swift](../bench/apple27/Sources/SpeechLab/SpeechLab.swift): `speech`, `dictation`, and `dictation-vocabulary` engines; the latter takes `--vocabulary .build/apple27/corpus/vocabulary.json` (12 frozen public terms in the measured run). Use `--download-assets` only to install locale assets.
- [FoundationLab.swift](../bench/apple27/Sources/FoundationLab/FoundationLab.swift): on-device AFM over baseline `--transcripts`, `--mode format|glossary`, and `--guardrails transformations`; glossary mode requires the corpus vocabulary.
- [coreai_python.py](../bench/apple27/coreai_python.py): Whisper/wav2vec2 in their matching environments, using the export's `model.aimodel` and `export.json`; measured wav2vec2 uses `--compute cpu`.

Wrap every model command with [run_command.py](../bench/apple27/run_command.py): it isolates
`TMPDIR`, records wall/CPU/RSS, enforces the free-disk floor, and removes only its child's
MPSGraph compiler scratch. [PrototypeSupport](../bench/apple27/Sources/PrototypeSupport/Support.swift)
owns the shared NDJSON contract.
PCC requires both its managed entitlement and `--allow-cloud`; these commands authorize no
cloud inference. Everything under `.build/apple27/` stays local; only curated reports are committed.

The [measured report](../benchmarks/results/20260916T075017Z-apple27-native-model-prototypes.json)
used an Apple M4 Pro, macOS 27.0, and a shared interactive desktop: exploratory, not a
promotion gate. Its baseline was the Parakeet f16 sidecar path, then the production recognizer;
its Core AI Parakeet candidate came from a static export of `nvidia/parakeet-tdt-0.6b-v3`. This
table aggregates all 140 clips; the report separates natural-speech tiers from synthetic
TechTerms. Term F1 is synthetic smoke evidence. Final U-WER and `asr_ms` p50/p95:

| candidate | U-WER | p50 | p95 | note |
| --- | ---: | ---: | ---: | --- |
| Parakeet f16 sidecar path (baseline) | 3.92% | 68 ms | 97 ms | 0 errors |
| Core AI Parakeet TDT v3 f16, static 15 s | 4.01% | 79 ms | 103 ms | 17/140 transcripts differ; encoder rel-L2 ≤ 1.8e-3 vs PyTorch |
| `SpeechTranscriber` | 5.65% | 148 ms | 289 ms | technical-term F1 0.43 vs 0.78 |
| `DictationTranscriber` + punctuation | 12.33% | 269 ms | 599 ms | glossary hints: 12.21%, term F1 0.59 |
| Core AI wav2vec2 base f32, CPU, static 15 s | 20.04% | 125 ms | 131 ms | fixed zero-padded window, so latency is length-independent; f16 export produced NaN emissions; default compute failed to load on the ANE |

Timing boundaries differed by backend and are recorded in each result file's metadata: the
Parakeet baseline's `asr_inference` excluded audio load and the Core AI Parakeet runner read PCM
before its timer started, while the two Speech rows time `transcribe` around the framework's own
file provider, decode and format conversion, so 148/289 ms is not pure inference. The scorer also
counts `empty_transcripts` — completed rows with no text on a clip that has speech — beside
`errors_or_missing`, so a recognizer that returns nothing cannot read as a clean run.
The recorded baseline ran without the wrapper, so it has no client RSS or wall measurement.

AFM 3 post-processing of the baseline transcripts leaves U-WER within noise (3.89% format,
3.86% glossary) at ~0.5 s p50 / ~0.85 s p95 added per utterance under the documented
`permissiveContentTransformations` guardrails; default guardrails refused 10–11 of 140 public
sentences as unsafe. Its edits were punctuation, case and rare-word spelling, with zero number
or negation token changes flagged. Whisper large-v3-turbo and large-v3 stopped at functional
CPU smokes (10–48 s per clip) because the dynamic decoder graph triggered per-length ANE
compilation that exhausted disk and the fixed 448-token graph failed ANE program load; their
failure records sit beside the report's run directory. Private Cloud Compute was hardware
available but blocked by the missing entitlement, and no cloud request was sent.

## Speech recognizer replacement screen — 2026-11-03

A benchmark-only screen compared Parakeet TDT 0.6B v3, then the default recognizer, with Nemotron
Labs Unified ASR 0.6B and other locally runnable recognizers available by 2026-11-03. The screen
changed no recognizer. The measurements used an Apple M4 Pro under macOS 27.0.1 on AC power, with
offscreen, file-based public and TTS audio only. Each arm is one checkpoint, precision,
runtime and frontend combination.

- Screen: 25 configurations × 1,495 rows. The rows are 1,000 human-speech rows (250 each from
  AMI IHM, FLEURS en-US, LibriSpeech clean and LibriSpeech other), 472 synthetic technical rows
  and 23 non-speech rows. Failed attempts count as empty hypotheses and were never retried.
- Confirmation: 9 configurations × 17,858 rows. These rows share no row id or audio with the
  screen, but the speakers and AMI meeting series overlap. Its corpus mix is 69% AMI, so compare
  it per corpus, not pooled against the screen.
- Performance: 80 files × 7 counterbalanced passes per arm with no other heavy local work,
  three fresh-process starts per arm, recovery probes, and ten 30–600 s concatenations.

Selected raw U-WER (%), M4 Pro warm model latency, and model-process measures:

| arm | screen human | screen jargon | confirm AMI / FLEURS / LS-clean / LS-other | p50 / p95 ms | speed vs prod | first result ms | footprint MiB | model files MB |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: |
| production v3 f16 | 4.71 | 6.13 | 11.62 / 5.02 / 1.98 / 3.71 | 53.0 / 158.2 | 1.00× | 1,190 (696 excl. adapter hashing) | 165 | 2,512 incl. arena |
| production v3 q8_0 | 4.72 | 6.21 | 11.71 / 4.96 / 1.97 / 3.74 | 52.5 / 157.1 | 1.01× | 706 (453) | 165 | 1,337 incl. arena |
| Nemotron fp16, ANE | 4.37 | 6.78 | 10.97 / 4.83 / 1.79 / 3.38 | 54.1 / 151.6 | 0.92× | 197 | 71 | 1,222 |
| Nemotron int8, ANE | 4.40 | 6.70 | 10.95 / 4.96 / 1.79 / 3.44 | 54.6 / 154.9 | 0.91× | 297 | 75 | 626 |
| Granite 5 TurboCTC Oct-21 Q8 | 3.84 | 6.52 | 8.48 / 4.50 / 1.31 / 2.67 | 38.4 / 113.6 | 1.32× | 236 | 392 | 506 |
| Qwen3-ASR 1.7B Q8 | 4.27 | 5.06 | 11.05 / 3.39 / 1.64 / 3.48 | 326.7 / 1,032.7 | 0.19× | 1,840 | 449 | 2,185 |
| Parakeet Ultra, BN-corrected | 4.55 | 6.13 | 10.78 / 4.31 / 1.83 / 3.47 | 53.3 / 158.4 | 0.99× | 604 | 161 | 2,512 incl. arena |

- **Nemotron:** improves the human-speech corpora modestly. It is slower in median model latency
  through FluidAudio CoreML (ANE 0.92×; GPU route 0.67×) and loses ground on synthetic jargon. The
  int8 encoder halves its model files.
- **Granite:** gave the best accuracy, latency and model-size tradeoff measured. It is an
  integration candidate, not a cutover:
  - It emits the documented `<|nospeech|>` control token on noise.
  - Its tested transcribe.cpp runtime ignores cancellation once inference starts.
  - It failed five 0.04–0.06 s confirmation clips.
  - It has no cross-SoC qualification. The integrated backend is measured in
    [Granite evaluation backend](#granite-evaluation-backend--2026-11-03).
- **Qwen3 1.7B:**
  - Wins on FLEURS and on technical terms.
  - Fills 22 of 23 non-speech controls with words.
  - Stopped one decode on a repetition guard.
  - Is about 5× slower.
- **Parakeet derivatives:** native Ultra, v2 and Bark Pro needed reference BatchNorm epsilon
  folding. With that correction, Ultra had the lowest error on the long concatenations: 8.1% vs
  production's 20.0%.
- **Uncertainty:** the corrected analysis builds speaker, session and sentence groups once
  globally. AMI has only four meeting-series components, so it withholds pooled human-speech
  ranges.
- **Memory:** footprint is memory charged to the recognizer process. It excludes file-mapped
  weights and CoreML or ANE service memory, so it is not a whole-system RAM ranking.
- **Energy:** only the system GPU energy counter responded. CPU, ANE and total energy are
  unmeasured.

[Results](../benchmarks/results/20261103-asr-replacement-evaluation.json) carry exact model,
runtime and corpus pins, failures, uncertainty limits, storage accounting and research
exclusions. The [count proof](../benchmarks/results/20261103-asr-replacement-proof.json) holds
the per-row counts, the grouping labels, the reproduction sources and the input digests. None
of this satisfies the
[paired promotion gate](#paired-fixed-corpus-promotion-gate): the screen has no real-speaker
dictation holdout and no cross-SoC replication.

## Granite evaluation backend — 2026-11-03

This section measures the `granite` backend through the production path: release
`voiceour-asr` with the `CGranite` port and the pinned Q8_0 GGUF. It used the frozen corpora,
adapters and machine of the [replacement screen](#speech-recognizer-replacement-screen--2026-11-03):
an Apple M4 Pro under macOS 27.0.1 on AC power. Parakeet was the default during these runs.

| arm | screen human | screen jargon | confirm AMI / FLEURS / LS-clean / LS-other | long 30–600 s | p50 / p95 ms | speed vs Parakeet | first result ms | footprint MiB | GPU J per audio min |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| production Parakeet v3 f16 | 4.71 | 6.13 | 11.62 / 5.02 / 1.98 / 3.71 | 19.97 | 54.5 / 172.6 | 1.00× | 956 (446) | 165 | 8.58 |
| production Granite Q8_0 | 3.84 | 6.52 | 8.48 / 4.50 / 1.31 / 2.67 | 11.92 | 38.0 / 116.2 | 1.37× (1.33–1.40) | 363 (161) | 261 | 6.87 |

- **Columns.**
  - U-WER is raw %, measured before the text stages.
  - Speed is the geometric mean of per-file median model-latency ratios, with a 95% bootstrap
    range.
  - First result is spawn-to-first-result over three fresh processes. The figure in parentheses
    excludes the benchmark adapter's pre-spawn artifact hashing.
  - Footprint excludes file-mapped weights: Granite maps its GGUF and Parakeet maps its arena.
  - On disk Granite needs 506 MB; Parakeet f16 needs 2,512 MB including its arena.
- **Parity.**
  - Post-integration Parakeet text is byte-identical to the pre-integration production run on all
    1,495 screen rows.
  - Granite's production text equals the transcribe.cpp runtime it was ported from on every row
    except designed changes, and raw U-WER is unchanged on every corpus:
    - 25 outputs that were only `<|nospeech|>` become empty transcripts.
    - Five confirmation clips of 0.04–0.06 s that transcribe.cpp failed now decode.
    - Two comma near-ties differ.
- **Weak spots.**
  - One of 23 non-speech controls produced text ("Il." on 8 s of silence); Parakeet produced text
    on two.
  - Granite is worse on synthetic jargon (6.52 vs 6.13) and on the 16 technical-term fixtures
    (8.65 vs 6.73).
- **Acquisition.** `voiceour-asr --prove` into an empty `VOICEOUR_MODEL_CACHE` did four things:
  downloaded the 505,663,136-byte artifact, verified its digest, wrote the five-field manifest and
  transcribed the fixture.
- **Reliability.**
  - Missing-file and wrong-rate requests fail without ending the process.
  - A cancel sent 1 ms into a 30 s request answered `cancelled` in 6.3 ms.
  - After a SIGKILL of the process group, a fresh spawn reproduces the same text.
  - Cancellation is polled only at stage boundaries, so a cancel during graph compute waits for
    it. A whole 600 s decode takes 2.3–2.5 s.

The [paired gate](#paired-fixed-corpus-promotion-gate) ran on `voiceour-bench pipeline` results
for both backends, with zero error rows and identical manifest pins:

| subset | rows | resampling unit | U-WER Parakeet → Granite | upper bound | verdict |
| --- | ---: | --- | ---: | ---: | --- |
| AMI IHM + LibriSpeech | 17,139 | 89 speakers, corpus strata | 8.36 → 6.36 | −1.56 (unstable) | reject: new multiword deletions in 263 rows |
| FLEURS en-US | 719 | row (no speaker metadata) | 5.02 → 4.50 | −0.26 | reject: new multiword deletions in 6 rows; case F1 −2.29 points |

- **Deletions.** 258 of the 263 deletion rows are AMI. Most drop verbatim repetitions or
  disfluencies that AMI references keep, but some lose content: "I don't know." became "I'.".
- **Verdict.** The gate's hard reject stands. Both subsets are public corpora, not the
  real-speaker dictation holdout the promotion rule requires.
- **Promotion blockers:**
  - the gate verdict above;
  - a real-speaker dictation holdout;
  - cross-SoC replication;
  - a self-hosted or official IBM artifact in place of the personal Hugging Face repository.

[Results](../benchmarks/results/20261103-granite-backend-evaluation.json) carry:
- the release binary digests;
- parity counts;
- per-corpus and paired accuracy;
- both gate verdicts and their deletion profile;
- latency, cold start, memory and energy;
- reliability, including one retained failed run;
- input digests.

The same day the repository owners made Granite the default recognizer by explicit decision, with
every promotion blocker above still open; Parakeet remained selectable per launch.
[README.md](../README.md#model-and-network-contract) owns the resulting contract.

## Multilingual text stage — 2026-11-06

Granite transcribes French, German, Spanish, Portuguese, Italian and Japanese as well as English, and the
text stage reads each transcript's language before applying its English-only rules;
[README.md](../README.md#what-happens-to-the-words) owns that behavior. Measured with `voiceour-bench
granite-spot` (the production in-process decode and the app's `DictationTextStage`) on FLEURS `test`,
Granite Q8_0 at `bd7db273`, an Apple M4 Pro under macOS 27.3, with the bundled seven-term glossary.
*Before* is the text stage at `55e4b3a`, which applied the English rules to every transcript; *after* is the
language-aware stage. The recognizer's text is identical in both builds on every row. WER uses Whisper's
basic text normalizer (its English normalizer for `en`); Japanese is CER with spaces removed.

Held out, rows 201–500 of each language, none seen while the detector's word lists were tuned:

| language | rows | detected | undetermined | misdetected | metric | raw | before | after | rows rewritten, before → after |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| en | 300 | 298 | 2 | 0 | WER | 4.82 | 4.89 | 4.89 | 6 → 6 |
| fr | 300 | 300 | 0 | 0 | WER | 6.65 | 6.66 | 6.65 | 1 → 0 |
| de | 300 | 298 | 2 | 0 | WER | 5.38 | 5.80 | 5.38 | 27 → 0 |
| es | 300 | 298 | 2 | 0 | WER | 4.78 | 4.83 | 4.78 | 4 → 0 |
| pt | 300 | 294 | 6 | 0 | WER | 8.71 | 9.99 | 8.73 | 87 → 1 |
| it | 300 | 298 | 2 | 0 | WER | 4.13 | 4.17 | 4.13 | 3 → 0 |
| ja | 300 | 300 | 0 | 0 | CER | 4.59 | 4.59 | 4.59 | 0 → 0 |

- **What the English rules did.** Filler removal deleted the Portuguese article *um* and the German *um* of
  *um … zu*, repeat collapse merged German *die die*, and the `capital` command consumed the Spanish noun and
  uppercased the next word (`capital bilingüe` → `BILINGÜE`).
- **Tuning rows 1–200.** The same shape: detection 1,396 of 1,400 with none wrong; Portuguese 9.03 → 7.70
  against a raw 7.70, German 5.45 → 5.07, Spanish 4.27 → 4.23; English and Japanese unchanged.
- **English misrouting.** None on the 18,330 wave-1 English transcripts the lists were tuned against
  (12,812 English, 5,518 undetermined), and none on 6,985 fresh ones: the VoxPopuli, Earnings-22 and
  GigaSpeech rows of the wave-2 word-spotting record plus its 402 synthetic sentences (6,644 English, 341
  undetermined).
- **A larger glossary.** With the 141-term jargon vocabulary instead of the seven defaults every figure is the
  same, except Spanish *before*: 4.85 over 5 rewritten rows.
- **What remains.** An undetermined transcript keeps the English rules: 14 of the 2,100 held-out rows, of
  which one Portuguese row lost its article (`prometeu um novo` → `prometeu novo`).
- **Limits.** FLEURS is read speech, 300 held-out rows per language, on one Mac. A code-switched transcript is
  classified as a whole. The raw column is the recognizer's own accuracy on this corpus, not a product claim.

## Local polish pass screen — 2026-11-21

A benchmark-only screen of local runtimes for a dictation polish model, plus a first trained model.
[research/polish-2026-11-21.md](../research/polish-2026-11-21.md) holds the full record, and the
[results](../benchmarks/results/20261121-polish-runtime-screen.json) hold every config's numbers. It changed no
product behavior: [README › What happens to the words](../README.md#what-happens-to-the-words) still holds.

```sh
swift build -c release --product voiceour-bench
.build/release/voiceour-bench polish --input bench/polish/cases/agent36.jsonl --output <out_dir> --model <qwen3.gguf>
python3 bench/polish/polishlab.py score <out_dir>/rows.jsonl
```

- `polish` loads `--model` with `--ctx N` KV cells (default 2048). Raw mode, the default, uses
  `"text: " + input + "\nout:"` without a BOS or chat template. Decoding is greedy to the GGUF's EOS;
  `--ngram-n`/`--ngram-m` (defaults 2/24) or `--no-ngram` configure drafting.
- `--chat PROMPT.json` works with `--input`/`--output` or `--stdio`. The JSON object has a nonblank `version`,
  `system`, an `examples` array of `input`/`output` pairs, `user_template` with exactly one `{text}`, and
  `assistant_prefix`. ChatML inserts `<|im_start|>` and `<|im_end|>` by vocabulary control id; the GGUF EOS
  must be `<|im_end|>`. The system turn, example pairs and final user turn use plain text between control
  ids. Each user turn fills the template once; each assistant turn starts with the prefix. `--chat builtin`
  uses the sidecar's built-in prompt. `bench/polish/prompts/` holds the frozen prompt files:
  `polish-1-q3-14b.json`, which the built-in prompt copies (a test compares them), and
  `polish-1-q3-4b-2507.json` for Qwen3-4B-Instruct-2507.
- Chat enables [KV prefix reuse](asr.md#model-contract-and-vendor-rules) between prompts; `--no-prefix-reuse`
  disables it. Raw mode does not reuse prefixes. Chat `--stdio` replies include `reused_tokens` (skipped cells).
- File mode runs two warm-ups, then `--reps` (default 3) passes over every row, timed from input string to
  output string. `rows.jsonl` holds `id`, `output`, median `ms`, `ms_all`, token counts, prefill and decode ms.
  Chat rows add the first repetition's `reused_tokens` and `guard`: `accepted` or the first
  [PolishGuard refusal](text-pipeline.md#guard) without glossary protection. A refused row also has `guard_cause`:
  the text the output gained (`+`) or lost (`-`). A refused row whose [repair](text-pipeline.md#repair) the guard
  accepts also has `repaired`, the text the app would deliver instead, and `repair_rounds`. `output` is the
  candidate even on refusal. `summary.json` holds load, first request, p50, p95, long cases G01 and G02, peak
  footprint and device; chat records the reuse setting in `notes.prefix_reuse`.
- `bench/polish/cases/agent36.jsonl` holds 36 held-out cases — fillers, self-corrections, grammar slips, spoken
  lists, safety traps, clean text and two long dictations — with the tokens each output must keep or drop. No
  training data may contain them. `polishlab.py` scores them and holds `verify` and `merge_allowed`, the
  deterministic edit check the record describes.
- `bench/polish/cases/braindump-dev.jsonl` holds 36 Rewrite development pairs. From the repository root, use
  `python3 bench/polish/braindump.py validate CASES.jsonl` to check the cases, `python3 bench/polish/braindump.py refs CASES.jsonl`
  to emit reference rows, and `python3 bench/polish/braindump.py score CASES.jsonl ROWS.jsonl` to score outputs
  by id. Cleanup tests `keep`, `drop` and `structure`; meaning tests `meaning_keep` and `meaning_forbid`.
  Empty output fails both. A joint pass needs both axes; a paired pass (`paired_joint`) needs both the required
  edit and its preservation twin to pass both axes.

Apple M4 Pro, macOS 27.3, AC power; the same weights in every runtime (`spokenly/cleanup-1` @ `cd95b502`); a
forward and a reverse pass under one exclusive lock; medians in ms:

| runtime | config | unit | p50 | G02 (155 words) |
| --- | --- | --- | ---: | ---: |
| llama.cpp b12606 (ggml 1.0) | Q8_0 + n-gram drafts | GPU | 45 | 340 |
| MLX 0.32.4 | 8-bit + prompt lookup | GPU | 43 | 311 |
| Core ML | Spokenly's int8 export, guesses | Neural Engine | 52 | 385 |
| `voiceour-bench polish` (ggml 0.19.0) | Q8_0 + n-gram drafts | GPU | 60 | 503 |
| Core AI | iOS mixed 4/8-bit + prompt lookup | Neural Engine | 65 | 514 |

- **Limits.** One Mac. 36 hand-written cases with one annotator. The trained model's test split comes from the
  generator that made its training data, so its scores there are optimistic.

## Polish model hill climb — 2026-11-21

A benchmark-only hill climb of the polish model on teacher data from `gpt-6.2-sol`.
[research/polish-2026-11-21.md › Hill climb](../research/polish-2026-11-21.md#hill-climb-with-gpt-62-sol-data)
holds the record, and the [results](../benchmarks/results/20261121-polish-hill-climb.json) hold every model's
numbers, weight hashes and training data hashes. It changed no product behavior:
[README › What happens to the words](../README.md#what-happens-to-the-words) still holds. The agent36 run and score
use the commands in [Local polish pass screen](#local-polish-pass-screen--2026-11-21); the owner's dictations ran
in the lab and only counts left it.

Q8_0 with llama.cpp b12606 in-process, n-gram drafts n2-m8; the 498 English History dictations split by a hash
of their id into a dev half (248) and a test half (250). Both now count as development evidence: test scores
influenced stopping. A rejection is a refusal of the whole output; filler removal is measured after `merge_allowed`.

| model | agent36 | dev rejected | test rejected | dev fillers removed | test fillers removed | p50 ms dev / test |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| v1 | 35 | 52 | 53 | 88.5% | 95.5% | 67 / 71 |
| v5 | 35 | 13 | 19 | 94.8% | 96.2% | 61 / 66 |

- **Verifier.** Every row in this dated table uses `bench/polish/polishlab.py` at `4c6cbdc`. Its changes moved v1 from 140
  refused outputs to 105: "essentially" became a filler, repeats may have fillers between their copies, an
  ambiguous alignment may shift, and "like" next to look/feel/stuff/something and similar words counts as content.
- **Raw filler count.** Counting every "kind of", noun uses the rules keep included ("a screen kind of thing"),
  v5 removes less than v1 on the test half: 88.8% against 90.8% (dev 83.7% against 81.0%).
- **Limits.** One speaker's 498 dictations on one Mac; 36 hand-written cases with one annotator. Most of v5's
  training pairs come from an OpenAI model, and its weights stay unpublished until the owner decides.

## Prospective polish evaluation — 2026-11-22

The previous History test score influenced the decision to continue training. Both of its halves now count as
development evidence. For a separate evaluation, `bench/polish/prospective.py freeze` records the UTC cutoff and
all existing History ids, without their text. Explicit `collect` runs save only newer English-script dictations
with unseen ids. `seal` ends collection; `status` checks the seal. The cohort stays private, outside Git. A collection
gap is possible if History's 500 entries turn over between runs. This is a bench protocol, not an app feature.
[README › What happens to the words](../README.md#what-happens-to-the-words) still applies.

For a local blind comparison, prepare one JSONL file of model outputs per system, with the same ids as the source.
`blind_review.py` includes the unchanged source, each raw output and each output after the edit merge. It samples
rows uniformly, randomizes the order for each row, and shows identical alternatives once. The reader sees the source
as context but not the model names, verifier verdicts or the separate assignment key. No page opens automatically.

For example, with `cases.jsonl` and `rows.jsonl` prepared locally and the exported answer file named `ratings.json`:

```sh
study="$HOME/polish-lab/private/blind-study"
python3 bench/polish/blind_review.py prepare --source cases.jsonl --model base=rows.jsonl --out-dir "$study"
python3 bench/polish/blind_review.py score --out-dir "$study" --answers ratings.json
```

The output directory is new, owner-only and outside Git. Open its `review.html` locally. Rate meaning and cleanup
separately, then export. The export holds ratings, not dictation text. Scoring uses the local `key.json` and withholds
per-system results until every version is rated. Uncertain judgments remain visible and are excluded from paired
usable-output comparisons. This review does not supply a lab model to the app.

`voiceour-bench polish --guided` accepts an `allowed_outputs` array on every case. The array includes the original
input and contains at most 128 distinct candidate strings. The runner returns one candidate byte for byte, including
when one candidate is a prefix of another. It checks tokenization and length before inference. It does not judge
whether the candidates preserve meaning. `--guided-stepwise` evaluates each token; ordinary guided mode batches
forced tokens between choices. Neither mode uses n-gram drafts. The ordinary greedy runner remains the default.

`voiceour-bench polish --draft-text-m <1...24>` is a separate, unconstrained experiment. It takes an optional
`draft_text` string per case (up to 4,096 UTF-8 bytes and 512 normal tokens) and verifies proposals with
the same full-model greedy decoder. It ignores invalid drafts, does not propose an EOS, and falls back to
the configured n-gram/greedy path when a draft does not align. `rows.jsonl` reports the external draft's
fed, verified and accepted counts and per-repetition encoding time. Generating the draft is external to the CLI
and is not part of its native `ms`; include that cost when comparing systems.

`voiceour-bench polish --stdio --model <qwen3.gguf> [--draft-text-m 24]` keeps the model loaded for a local
benchmark client. It opens no socket or window and writes no output files. It sends a `ready` JSON line (version 1)
after loading. Each UTF-8 input line holds `id`, `input` and, optionally, `draft_text`. The reply holds `id`, `output`,
native `ms` and draft counts. The client can time proposal generation, IPC and the edit merge around this exchange.
Requests are serial, the line limit is 64 KiB, EOF closes the session, and a malformed frame ends the run. This is
not an ASR sidecar protocol or a live dictation feature.

## Polish edit verifier v3 — 2026-11-22

`bench/polish/polishlab.py` now checks every edit through `polish_tokens.py`, `polish_fillers.py`,
`polish_corrections.py` and `polish_grammar.py`;
[research/polish-2026-11-21.md › The edit verifier](../research/polish-2026-11-21.md#the-edit-verifier) lists the
rules, and the [results](../benchmarks/results/20261122-polish-verifier3.json) hold every count.

| probe set | harmful accepted, before → now | legitimate refused, before → now |
| --- | ---: | ---: |
| round 1: 8 red-team lenses, written against the old verifier | 485/499 → 0/499 | 111/276 → 118/276 |
| round 2: blind pairs, written without the code | 7/30 → 0/30 | 4/30 → 17/30 |

- **Restraint over yield.** The new rules keep a word wherever its neighbours allow a content reading. They accept 33
  of 36 agent36 references and 638 of 874 Sol test references; most refused references delete "like" before a
  number, "just" after a subject or a sentence-opening "right".
- **Old models.** Re-scored outputs of v1 and v5: 100 and 94 refused on the History dev half, 115 and 116 on the
  previous test half. Under the earlier verifier these were 52/53 and 13/19.
- **Limits.** The probes are synthetic and written by models; passing them does not prove the rules safe on open
  language. No human has judged the refusals yet.

## Polish runner drafting sweep — 2026-11-22

`voiceour-bench polish` with v5 Q8_0 on agent36 and a seed-7 sample of 200 Sol test pairs: n-gram lookup
n ∈ {1..4} × draft length m ∈ {4, 8, 12, 16, 24, 32} and `--no-ngram`, 3 repetitions, a forward and a reverse
pass under one lock, medians in ms. Every setting's outputs were byte-identical to `--no-ngram`.

| setting | agent36 p50 | agent36 G02 | sol200 p50 | sol200 p95 | sol200 max |
| --- | ---: | ---: | ---: | ---: | ---: |
| `--no-ngram` | 77.4 | 817.9 | 146.1 | 547.5 | 1234.5 |
| n2-m8 (previous default) | 63.0 | 475.2 | 86.0 | 262.2 | 508.2 |
| n2-m24 | 61.2 | 307.2 | 65.9 | 155.3 | 248.3 |

- **Draft gate.** llama.cpp's drafter waits until the history holds n + m + 2 tokens, so at m = 24 it never drafts
  22 of the 36 agent36 prompts. Drafting from n + 2 tokens, measured A/B at n2-m24: agent36 p50 61.8 → 53.3,
  sol200 p50 66.8 → 63.9 (within the arm's 2.6 ms pass spread). Outputs stayed byte-identical. The default is now
  n2-m24 without the gate.
- **Headroom.** At the same drafted and accepted counts, llama.cpp b12606 decodes faster than this runner on
  ggml 0.19.0 (agent36 p50 41.0 against 54.4 at n1-m12); the multi-token evaluation is the gap.

## Polish candidate comparison — 2026-11-22

v6b is the candidate for local review, not a change to the app. With the same verifier (`586b288`), v6b and v5
each passed 35/36 raw hand cases and 347/414 trap cases after the merge. Refusals on the 498 historical dictations
fell from 210 to 169. Raw exact matches on the synthetic Sol test fell from 860/874 to 813/874. The
[research record](../research/polish-2026-11-21.md#model-selection-under-the-stricter-verifier) and
[counts](../benchmarks/results/20261122-polish-model-selection.json) include paired wins and losses, the 1.7B,
tagger and guided alternatives, and timing on the same runner. No public product comparison or blind human
evaluation has been run. [README › What happens to the words](../README.md#what-happens-to-the-words) still applies.

## Polish token selection on arm64 — 2026-11-22

For `voiceour-bench polish`, CQwen3 still reads the entire F32 logit row. The arm64 selector checks 16 scores at
once. It skips the scalar scan of a block only when its maximum cannot beat the current runner-up. It keeps the
original token-id order for ties. Neither the model nor the number of graph evaluations changed.

| v6b Q8_0, n2-m24 | Scalar p50 / p95 (ms) | NEON p50 / p95 (ms) |
| --- | ---: | ---: |
| 200 Sol dictations | 65.2 / 160.1 | 61.0 / 144.4 |
| 43 of those with at least 60 words | 131.5 / 211.6 | 115.2 / 184.2 |
| 36 hand cases | 55.7 / 179.6 | 54.8 / 178.5 |

Matched forward/reverse runs on the M4 Pro on AC used three warm repetitions per arm and input. Each timing is a
percentile over per-case medians of six runs. All 236 raw outputs and all 9,771 recorded first-repetition choices,
runner-ups and logits matched. All 43 long Sol rows improved. On the hand cases only the long case had a clear
gain; the median difference was within pass-order variation. Cold loading was not faster. `make test-polish-selector`
compares both chosen ids and their score bits against scalar selection, including ties and non-finite values.
This change is bench-only; [the product contract](../README.md#what-happens-to-the-words) is unchanged.

## Verified polish requests on the M4 Pro

**A warm source-only tagger can reduce request time without deciding the output.** It proposes plain text. The
bench tokenizer encodes the proposal, and v6b Q8_0 verifies up to 24 proposed tokens at a time against its full
vocabulary. A mismatch discards the remaining proposal tokens and keeps the model's choice. Both arms below use the
exact arm64 selector, n2-m24 fallback and the unchanged edit merge. The app uses neither arm.

| Warm end-to-end time (ms) | No external proposal | Verified tagger proposal |
| --- | ---: | ---: |
| 200 Sol inputs, p50 / p95 | 59.8 / 142.0 | 45.0 / 115.6 |
| 43 of those with at least 60 words, p50 | 113.2 | 82.0 |
| 36 hand cases, p50 / p95 | 50.9 / 168.2 | 29.9 / 52.7 |
| 155-word hand case, median | 288.8 | 169.1 |

Time starts with the source in the local client and stops after the edit merge. It includes tagger inference
where enabled, tokenization, JSON and pipe transfer in both directions, model inference and decoding. Each arm
used its own `--stdio` process per pass. Each percentile is over case medians from three warm repetitions in each
of two opposite arm orders, under `gpulock` on AC. Sol median and p95 fell **24.6% and 18.6%**. The hint arm's
slower pass beat the control's faster pass for both metrics. Not every input was faster: 189/200 Sol inputs and
36/36 hand cases had a lower median. These are measured single-request times, not sums of component medians.

Cold startup is a different result. For one short synthetic input, three fresh client and server processes per
arm gave median time to the first **delivered** answer of 257.6 ms without hints and 282.2 ms with hints. File
caches were not flushed. Startup, tagger import/load where needed, IPC and merge are included; the external lock
queue and process teardown are not. This measures text cleanup, not recording or ASR latency.

Across six confirmation sets (2,835 rows), the hinted v6b output and delivery matched the frozen stock control.
On 236 traced inputs, all 9,771 chosen token ids, including termination decisions, matched undrafted greedy.
Different batch shapes changed some logits and ten runner-up ids; no universal bit-parity claim follows.
A separate control on Sol measured 59.0 ms median without a proposal, 53.0 ms with the input itself as the
proposal, and 44.7 ms with a tagger proposal. A faster bypass-plus-hint arm (36.0 ms median in the four-arm
screen) changed delivered text. It is not full-model verification. The [research decision](../research/polish-2026-11-21.md#fixed-verifier-search-on-the-m4-pro)
and [aggregate results](../benchmarks/results/20261122-polish-frontier.json) include its losses, both pass orders,
the cold samples, native timings and the earlier component estimates.

On the measured Mac, run the local bench client with the frozen weights. Enter one synthetic line per request
and send EOF to stop. It keeps both models loaded and applies `merge_allowed` to each response:

```sh
L="$HOME/polish-lab"
"$L/tools/gpulock" "$L/tagger/.venv/bin/python" "$L/frontier/live.py" try --mode hint
```

For the owner, `~/polish-lab/private/frontier-diagnostic-v1/review.html` is a **retrospective** blind pilot, not a
fresh evaluation. `python3 ~/polish-lab/tools/frontier_review.py new --collect` explicitly collects eligible new
dictations and prepares a separate prospective review once 60 are available. Private inputs, pages, keys and
ratings stay on the Mac. [The product contract](../README.md#what-happens-to-the-words) does not change.

## Larger recognizer screen — 2026-12-12

A benchmark-only screen asked whether recognizers larger than the shipping Granite Speech 5.0 TurboCTC 470M are
more accurate on an Apple M5 Ultra Mac Studio (96 GB, macOS 27.3, AC power). It changed no recognizer;
[README.md](../README.md#model-and-network-contract) owns that contract. Arms ran one at a time, warm and greedy, in
each model's default language mode: production through `voiceour-bench pipeline`, transcribe.cpp 0.6.0 for six Q8_0
candidates plus a control on the pinned Granite file, and llama.cpp v1.1.1 `llama-server` for Granite Speech 5.0 2B.

The corpus holds 1,800 public clips of 0.5–30 s: 200 from each of LibriSpeech clean and other, AMI, Earnings-22,
GigaSpeech, SPGISpeech, VoxPopuli and Common Voice (`hf-audio/open-asr-leaderboard` at a pinned revision, spread across
each length-sorted split), and from FLEURS en-US. It adds 80 synthetic jargon rows (the 16 TechTerms sentences in five
macOS voices) and 24 synthesized non-speech controls. Raw U-WER (%) averages the nine natural-speech sets; Δ is
candidate minus production with a 95% paired cluster-bootstrap interval; latency is warm time per clip.

| arm | parameters | U-WER | Δ vs production | jargon (TTS) | p50 / p95 ms | non-speech controls with text |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| production Granite 5.0 TurboCTC 470M | 0.47B | 5.52 | — | 8.65 | 20 / 25 | 1/24 |
| Cohere Transcribe 2 | 2.1B | 5.35 | −0.17 [−0.44, +0.11] | 6.15 | 90 / 130 | 0/24 |
| Granite Speech 4.1 2B NAR | 2.3B | 5.39 | −0.14 [−0.35, +0.09] | 9.23 | 63 / 91 | 2/24 |
| Granite Speech 5.0 2B | 2.3B | 5.42 | −0.10 [−0.33, +0.17] | 8.08 | 145 / 278 | 24/24 |
| Granite Speech 4.1 2B | 2.3B | 5.61 | +0.09 [−0.14, +0.37] | 7.50 | 150 / 302 | 19/24 |
| Canary-Qwen 2.5B | 2.5B | 5.73 | +0.20 [−0.09, +0.51] | 7.69 | 141 / 253 | 14/24 |
| Qwen3-ASR 1.7B | 1.7B | 5.95 | +0.43 [+0.17, +0.69] | 5.96 | 133 / 247 | 0/24 |
| Cohere Transcribe 2 nano | 0.46B | 7.59 | +2.07 [+0.29, +4.97] | 6.92 | 40 / 66 | 2/24 |

- **Parity.** transcribe.cpp on the pinned Granite file reproduced production U-WER on every set.
- **Gate.** The [paired gate](#paired-fixed-corpus-promotion-gate) rejects Cohere Transcribe 2 (pooled benefit 0.16
  points against the 0.5-point margin; new multiword deletions in 17 rows) and Granite Speech 5.0 2B (0.03 points; 11
  rows). Both pass non-inferiority.
- **Cohere Transcribe 2 by set.** It is better on FLEURS (−0.89), GigaSpeech (−0.73) and synthetic jargon (−2.50),
  each interval below zero, and worse on VoxPopuli (+1.33), whose references are edited parliamentary text in the style
  Granite trained on. An `en` hint moved no set by more than 0.05 points.
- **Invented text.** Arms with an LLM decoder wrote text on non-speech controls. Granite Speech 5.0 2B also continued
  one speech clip with an invented clause and answered another with an unrelated French sentence. Cohere Transcribe 2
  nano looped to its 512-token cap on one AMI clip: transcribe.cpp's Cohere family has no repetition stop.
- **Formatting.** Granite Speech 4.1 2B NAR emits lowercase text without sentence punctuation.
- **Memory and size.** transcribe.cpp maps weights; its runner processes ended at 0.38–1.04 GiB. `llama-server` held
  11.2 GiB for Granite Speech 5.0 2B with an 8,192-token context. The 1.7–2.5B artifacts are 2.2–3.1 GB against 0.51 GB.
- **Not run.** ARK-ASR-3B, the best published open model (5.04% on seven leaderboard sets), needs PyTorch remote code
  and has no ggml or Metal runtime.
- **Limits.** Public speech, one Mac and synthetic jargon only. A recognizer change still needs the real-speaker
  dictation holdout the gate section requires.

[Results](../benchmarks/results/20261212-larger-recognizer-screen.json) carry model and runtime pins, per-set U-WER and
intervals, latency by clip length, memory, determinism checks, non-speech outputs, gate verdicts, deletion rows and the
corpus digests.

## Local polish prototype — 2026-12-12

The opt-in [polish seam](text-pipeline.md#polish) on one Apple M5 Ultra Mac Studio (96 GB, macOS 27.3, AC power).
`voiceour-bench polish --chat <prompt> --ctx 4096` runs the sidecar's `Vendor/qwen3` code: greedy, n2-m24 drafts, KV
prefix reuse. **Delivered** is the model's output when [the guard](text-pipeline.md#guard) accepts it, else the input.
C/M/J/P counts cleanup, meaning and joint passes and pairs with both cases joint. The dev set
([`braindump-dev.jsonl`](../bench/polish/cases/braindump-dev.jsonl)) and agent36 chose the prompts and the guard;
the sealed held-out set (60 cases) and the frozen synthetic challenge set (120 rows) ran once, after the freeze.

| arm | dev delivered | held-out delivered | challenge delivered | agent36 delivered | dev p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Qwen3-14B Q8_0 + `polish-1` (built-in) | 61/72/61/25 | 42/56/41/14 | 97/117/94/35 | 31/36 | 340 / 1,201 |
| Qwen3-4B-Instruct-2507 Q8_0 + its `polish-1` file | 59/71/58/23 | 44/57/43/14 | 97/117/94/34 | 32/36 | 164 / 555 |
| Claude Haiku 5.5 + `polish-1`, lab only | 59/72/59/24 | 42/56/41/13 | 98/116/94/35 | 34/36 | 726 / 18,200 |

- **Owner dictations.** On 427 History rows, counts only, the 14B proposed 292 rewrites and the guard delivered
  216; the 4B proposed 356 and 175 were delivered. 14B p50 by length: 315 ms up to 20 words, 472 ms at 21–60,
  963 ms at 61–120, 1,757 ms above 120 words; the 4B took 157, 286, 593 and 1,359 ms.
- **Guard.** It accepts 71/72 dev references and none of 78 harmful dev outputs. Refused rewrites deliver the input:
  on the challenge set the 14B's joint pass falls from 107 raw to 94 delivered.
- **Remote.** Haiku's slowest requests took about 120 s, and 17 of its 288 took over 5 s. A prompt written for it
  reached 46/60 delivered joint on held-out. Only synthetic text was sent; the app has no remote polisher.
- **Speed baseline.** Spokenly `cleanup-1` (0.6B) runs agent36 at p50 43 ms and its 155-word case in 241 ms here.
  That points to a distilled small student, not a prompted instruct model, for sub-100 ms polish.
- **Limits.** One Mac, synthetic sets, no human ratings and no live dictation. The guard is heuristic.

The [research record](../research/polish-prototype-2026-12-12.md) has the speed ladder, prompt rounds, guard
calibration and review fixes. [Results](../benchmarks/results/20261212-polish-prototype.json) carry pins, every
arm's raw and delivered scores, refusal causes, latency and the owner counts.

## Polish guard changes — 2026-12-13

Replay evidence for three changes to [the guard](text-pipeline.md#guard), on the corpora of the
[prototype record](../research/polish-prototype-2026-12-12.md): the 72 dev references, the 78 harmful dev outputs,
437 recorded model outputs on dev and agent36, 8,970 synthetic polish pairs written as training data, and the two
recorded runs on 427 owner dictations (counts only). No change moved a verdict on the dev references, the harmful
outputs or the recorded outputs.

| guard | dev references accepted | harmful dev outputs accepted | synthetic pairs accepted | owner rewrites delivered, 14B / 4B |
| --- | ---: | ---: | ---: | ---: |
| prototype of 2026-12-12 | 71/72 | 0/78 | 8,387 | 216 / 175 |
| + a question mark on a request after a connector | 71/72 | 0/78 | 8,968 | 217 / 175 |
| + question openings after fillers, demonstratives and contractions; `alright`, `er`; titles; “never mind” | 71/72 | 0/78 | 8,970 | 217 / 175 |
| + a determiner after a cue narrows its window | 71/72 | 0/78 | 8,964 | 216 / 175 |

The last row closes an over-retraction: “on the basket, sorry, the harvest” took back up to three content words
anywhere in the 12 tokens before the cue. A Qwen3-0.6B model fine-tuned on the synthetic pairs made that error on 2
of 560 held-back pairs, and two blind model judges marked both harmful; the narrowed window refuses both and moves
no other verdict on those 560 outputs. Its cost is six synthetic pairs whose article already stands inside the
retracted phrase (“half a core, no wait, a quarter core”) and one delivered rewrite of the 14B run.

## Polish model screen and student — 2026-12-13

Newer models for the [polish seam](text-pipeline.md#polish) on the same Mac. Screening ran on upstream llama.cpp
v1.1.1 behind a lab harness that reproduces all 216 frozen `voiceour-bench polish` outputs of the two Qwen3 arms;
the students also ran in `voiceour-bench polish`. Sets and scores as in the
[prototype section](#local-polish-prototype--2026-12-12), with the guard at this commit. Held-out and challenge ran
once per frozen arm; the two reference rows are the frozen outputs of 2026-12-12, rescored.

| arm | dev delivered | held-out delivered | challenge delivered | agent36 delivered | owner rewrites delivered | dev p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Qwen3-14B Q8_0 + `polish-1` (reference) | 61/72/61/25 | 42/56/41/14 | 98/117/95/36 | 31/36 | 216 | 340 / 1,201 |
| Qwen3-4B-Instruct-2507 Q8_0 + its `polish-1` file (reference) | 59/71/58/23 | 44/57/43/14 | 98/117/95/35 | 32/36 | 175 | 164 / 555 |
| Gemma 4 E4B Q8_0, 4B prompt † | 65/72/65/29 | 48/60/48/18 | 102/115/97/38 | 34/36 | 205 | 116 / 338 |
| Qwen4-35B-A3B UD-Q4_K_XL, 4B prompt † | 63/72/63/28 | 41/55/40/14 | 99/116/96/37 | 33/36 | 205 | 232 / 582 |
| Qwen4 with 128 of 256 experts per layer † | 63/71/63/27 | 38/55/37/11 | 100/116/96/38 | 35/36 | 212 | 238 / 622 |
| Qwen3-1.7B student Q8_0 + `polish-s1` | 64/72/64/28 | 49/57/48/19 | 97/117/94/35 | 31/36 | 281 | 70.5 / 204.6 |
| Qwen3-0.6B student Q8_0 + `polish-s1` | 62/72/62/26 | 47/56/46/19 | 95/117/92/33 | 31/36 | 285 | 43.8 / 130.2 |

† llama.cpp with short n-gram drafts (Qwen4 also with a primed prefix); the sidecar cannot load these models. The
other rows are `voiceour-bench polish` with its default drafts.

- **Students.** Full fine-tunes of Qwen3 on about 10,000 synthetic pairs that worker agents wrote with the guard in
  the loop: one epoch, minutes of training. They load through `VOICEOUR_POLISH_MODEL` with
  [`polish-s1-q3-student.json`](../bench/polish/prompts/polish-s1-q3-student.json) and reproduce their llama.cpp
  outputs in the in-house runner. With 48-token drafts they take 49.6/159.3 ms and 31.9/102 ms.
- **Judged review.** On 556 held-back synthetic pairs, two model judges confirmed a harm in 2 deliveries of the
  1.7B student and 3 of the 0.6B, against 5 for the Qwen3-14B, 3 for the 4B and 6 for Gemma 4 E4B. Exact matches
  with the reference: 376 and 370 against 202, 202 and 263.
- **Owner dictations.** Counts only. The guard accepts 83–84% of the students' rewrites, 74% of the 14B's and 57–58%
  of Gemma's and Qwen4's. “Like” per 1,000 delivered words: 10.3–10.7 for the students, 16.2 for the 14B, 23.2 in
  the input.
- **Qwen4.** From Q8_0 down to IQ1_S, dev delivered joint moves from 65 to 62. Six of eight active experts score
  64, four score 54; a zeroed n-gram table scores 48. Pruning by routing usage holds the development sets at half
  the experts and fails held-out; 64 experts chosen at random produce runaway text.
- **Speculation.** Upstream `ngram-simple` drafts (n 3, m 8) halve p50 on llama.cpp with identical outputs:
  Qwen3-14B 494 → 241 ms, Qwen3-4B 208 → 112 ms.
- **Specialists.** Muesli, Utter, S1-mini and cleanup-1 score 35–45 delivered joint on dev. On a 600-case sample of
  the public Kanso benchmark three of them lead before the guard (word error rate 3.9–4.5%, prompted models
  6.9–8.8%) and lose the lead after it (12.8–14.3% against 11.3–13.1%), most often because the guard refuses a
  spoken number rewritten as digits.
- **Limits.** One Mac, one pass, synthetic sets, model judges, no human rating and no live dictation. A second seed
  of the 0.6B recipe moves the owner count from 285 to 296 and the authored-test matches from 370 to 377, so those
  two numbers do not separate the students from each other. The owner counts measure delivery, not correctness.

The [research record](../research/polish-students-2026-12-13.md) has the screen tables, the Qwen4 cuts, the data
method, the student ladder, the judged review and the guard mutation test.
[Results](../benchmarks/results/20261213-polish-models.json) carry pins and counts.

## Polish hill climb — 2026-12-13

A second round on the [polish seam](text-pipeline.md#polish) the same day, with the student of the
[section above](#polish-model-screen-and-student--2026-12-13) adopted in the owner's app. It adds a development set
(**climb**: 416 cases in 208 pairs, the dev rubric, written and audited by worker agents that saw no model output),
two more waves of training data, and a rule for a new recommendation that was written down before the runs: better
than the adopted student on climb with a paired sign test of p ≤ 0.10, dev and judged harm no worse, at least 270
owner rewrites delivered, the same runtime and latency class. Only an arm that passes runs once on held-out and
challenge. The guard's rules and the sidecar are unchanged; the [repair step](text-pipeline.md#repair) is the round's
one change to the app.

| arm (Qwen3 student, Q8_0, `polish-s1`) | climb delivered | dev delivered | owner rewrites delivered | confirmed harm | held-out delivered | challenge delivered |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1.7B, data v3 (adopted) | 370/402/365/162 | 64/72/64/28 | 281 | 2 | 49/57/48/19 | 97/117/94/35 |
| 1.7B, data v4, seed 41 | 370/403/368/162 | 67/72/67/31 | 291 | 1 | — | — |
| 1.7B, data v4, seed 42 (passes the rule) | 385/405/383/177 | 66/72/66/30 | 277 | 2 | 48/57/48/19 | 98/116/94/35 |
| 1.7B, data v5, seed 41 | 384/401/380/176 | 68/72/68/32 | 267 | 2 | — | — |
| 1.7B, data v5c, seeds 41 and 42 | 383/403/380/176, 387/404/385/181 | 67/72/67/31, 69/72/69/33 | 267, 251 | 2, 2 | — | — |
| 0.6B, data v4, seeds 41 and 42 | 371/407/370/165, 372/404/369/163 | 66/72/66/30, 64/72/64/28 | 293 | 3 | — | — |
| 0.6B, data v5c | 373/401/370/167 | 67/72/67/31 | — | — | — | — |

- **One arm passes, and its sealed run is a tie.** The 1.7B on data v4 with seed 42 beats the adopted student on
  climb (27 fixes, 9 breaks, p 0.004) and reproduces its dev outputs in `voiceour-bench polish` at 74.0/228.1 ms
  (adopted: 74.4/223.2 ms in the same window). On held-out and challenge its delivered joint equals the adopted
  student's, and a local judge shows no preference on the owner's dictations. It is the better of two seeds; the
  other one scores 368 at the same validation loss.
- **Data waves.** Wave 4 (2,072 training rows on nine failure classes of the first students) lifts the 0.6B by 15–19
  climb cases on both seeds. Wave 5 (1,530 rows) cuts wordy frames by one rule and lifts the 1.7B to 380–385 on
  three runs. Those students cut the request frames in the owner's dictations (10–12 of 23 dictations against 0)
  and lose a content word more often, so the guard delivers fewer of their rewrites and they fail the owner floor.
- **Repair after a refusal.** Putting back the source words that the guard misses and asking the guard again,
  without a model call, raises the adopted student's owner deliveries from 281 to 333 and dev from 64 to 66.
  [`PolishRepair`](text-pipeline.md#repair) is its Swift port. It gives the prototype's result on all 3,732 refused
  outputs of dev, agent36 and the authored and contrast tests and on all 790 of climb, and it repairs 52 of the
  adopted student's 59 refused owner rewrites. Of those 52, 6 lose a `?` that the rewrite added, 3 differ from the
  source in punctuation and capitals alone, and none breaks a list.
- **List rule of the repair.** A revert that would delete a list marker at a line start, or put a lead-in back
  behind a list item, ends the repair. Over every measured arm on dev, the two tests and climb it declines 67 of
  2,412 repairs. Of the 67, 65 show a lost marker, a new line without a marker or a new item that ends in a colon,
  and the other 2 are one nested list that lost its first marker; none of the 298 repairs that still deliver a
  rewrite with a list shows that damage. The adopted student loses no repair (dev 66, authored 377, contrast 87,
  climb 367, 333 owner deliveries). Port and prototype agree on the 3,732 and 790 refused outputs and on 45,375
  refused fuzzed pairs.
- **Guard variants**, measured and not landed: a positional excuse for wordy frames keeps every accepted reference,
  accepts 101 of 101 invented frame cuts against 38 and changes no verdict on today's models; a variant that lets
  content-bearing discourse words go only inside a frame catches 12 harms and loses 219 good rewrites.
- **Other models.** Nineteen newer prompted models: Gemma 4 31B is the best prompted model measured (dev 68, climb
  371, 844 ms p50 on llama.cpp) and level with the adopted student on climb; Qwen3.8-27B reaches dev 66 and the
  rest stay at or below Gemma 4 E4B. Thirteen published dictation-cleanup models score 31–47 on dev. Students on
  other bases (data v3, climb):
  Granite 4.0-1B 357, MiniCPM5-1B 338, LFM2.5-350M 337, a Qwen3-4B LoRA 366, Gemma 4 E2B 355, against 365 for the
  Qwen3-1.7B and 351–355 for the 0.6B. A 149M edit tagger scores 333 at 31 ms p50.
- **Techniques.** Two epochs, checkpoint averaging, a higher learning rate and target-as-source pairs give no gain
  or lose on the 0.6B.
- **Limits.** As above; in addition the climb set comes from the model families that write the training data, the
  passing arm is one of two seeds, and the owner counts measure delivery. A local judge for the owner's dictations
  finds 57% of confirmed harms on unseen calibration halves and decides nothing here.

The [research record](../research/polish-climb-2026-12-13.md) has the rule, the student and owner tables, the data
method, the repair and guard evidence, the screens and the open decisions.
[Results](../benchmarks/results/20261213-polish-climb.json) carry pins and counts.

## AgentBench first-use screen — 2026-12-18

**Keep the shipping recognizer.** Neither a trained Granite head nor a second readout of its encoder
passed the [frozen research criteria](../research/prereg/agentbench-h0.md). This is H0, not H1 or a
leadership claim. [Commands and rights](#agentbench-first-use-technical-dictation) ·
[Aggregate results, pins and rejection reasons](../benchmarks/results/20261218-agentbench-h0.json).

### First use versus raw recognition

On the rare-term set the factory configuration got **17 of 96** exact, the same count as raw recognition.
Of 79 misses, 33 differed only in case, 11 in composition (possibly also case), and 35 did not match
either way. These are string comparisons, not diagnoses of the speaker's pronunciation. At this baseline,
H1 would require at least 57 exact hits and H4 at least 89 on the same 96 opportunities, before replication.

All systems below received audio without hints. The two term columns count exact, case-sensitive raw hits.
Technical WER and p95 use the 96 rare-term clips. General is macro raw U-WER on the **180-row probe**,
not the 1,800-row reference. The last column counts new multiword deletion hazards from the paired gate.

| Recognizer | Rare / 96 | AI-tagged / 52 | Technical WER | General | Warm p95 | New deletions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Granite 470M Q8_0 | 17 | 13 | 6.69% | 5.66% | 21 ms | — |
| Granite with trained projection, Q8_0 | 14 | 13 | 7.75% | 5.65% | 21 ms | 1 |
| Parakeet TDT v3 int8 | 35 | 13 | 7.25% | 6.49% | 146 ms | 3 |
| Ribbon 1 verbatim hybrid int8 | 38 | 19 | 5.77% | 6.11% | 163 ms | 6 |
| Cohere Transcribe 2 Nano Q8_0 | 45 | 23 | 5.28% | 6.01% | 50 ms | 1 |
| Qwen3-ASR 1.7B Q8_0 | 48 | 24 | 5.42% | 5.44% | 168 ms | 4 |

One M5 Ultra, 96 GB, macOS 27.4, AC. Durations exclude the first measured clip per arm. Granite times
the native in-process decode before spotting; stock sidecar ASR p95 was 22 ms. The two TDT exports used
four CPU threads in sherpa-onnx. The other challengers used transcribe.cpp on Metal. These are single-pass
runtime measurements, not controlled cross-engine speedups, Core ML results, or stop-to-delivery times.
All five alternatives failed the paired general-speech gate on 141 clusters in nine strata. The gate uses
pooled word counts, not the table's equally weighted split means. No runtime errors occurred.

- **Separation.** The source card describes a term-disjoint test split. At the pinned revision 1,617 of
  2,079 distinct test labels also appear among train labels, and 284 of 293 test sessions occur in train.
  The selected 256 training and 96 evaluation recordings share no session, sentence, audio digest or
  term-family key. No selected target occurs in the other split's references. They share the same speaker,
  both devices and nine microphone models. The filtering favors unusual names; it does not estimate
  typical dictation accuracy or rule out exposure during model pretraining.
- **Delegation.** Only two of the 96 clips had the `ai_interactions` tag. The separate 52-clip check covers
  24 other sessions from the same speaker. Tags include nontechnical names. Both sets are read speech with
  one scored term per clip, not spontaneous instructions or complete measures of intent.
- **Selection limit.** At least one of the five unadapted raw outputs contained the exact term on 62 clips.
  Even perfect selection among those spellings leaves 34 misses. The 1,015-entry supplemental case map
  covered a word of only two target spellings. It fixed both (`CouchDB`, `DDoS mitigation`) without losing
  a hit or editing general speech, short of the 25% reduction required. The map mixes two sources and
  overlaps the controls; this is not an independent test of CSpell or of dictionary-free recognition.

### Training and acoustic probes

- **Projection: reject.** With 22.9 minutes of training speech, three epochs (96 updates) reduced the
  training loss from 2.177 to 1.844 nats per target token. The first eight-thread job expired during
  final scoring, before saving a model. The recorded run repeated the same optimization on one CPU
  thread with all 256 clips, adding the supplemental manifest to the exclusion check. Training used
  IBM's floating-point model. Export changed 6,090 rows of the shared Q8_0 projection and its F32 bias
  vector, keeping the artifact at 505,663,136 bytes. The native candidate gained no rare-term hit and
  lost `georeferencing`, `Idemia` and `zram`. It needed at most 59 misses to advance; it had 82.
- **Controls.** Factory text scored 10/32 synthetic targets; the fit scored 11/32. Both avoided all 32
  explicitly forbidden surfaces across 31 contrast pairs. Both wrote text on the same one of 24
  non-speech clips (eight seconds of silence). This does not exclude other false substitutions.
- **Intermediate predictions: reject as the next selector.** The eight-block readout alone gained three
  greedy hits but lost eight. With all answer spellings supplied for diagnosis, 69 of the 79 final misses
  were eligible for spotting. The final head offered 53 candidates; the middle head added five, short of
  eight required. A candidate anywhere in the row need not be the right span. No reference needed more
  than half its utterance's CTC frames; local timing pressure remains unmeasured.

### Structured instructions

On 55 VoiceCodeBench technical recordings from 42 speakers, raw Granite wrote 46/260 values literally,
including 0/40 flags and 0/27 paths. Of the 214 misses, 51 contained the annotated spoken form when
case was ignored, including 22 flags. A spoken form is not a usable written flag. Positions and repeated
mentions are not scored. On the same recording IDs the released Whisper large-v3, Scribe v2 and GPT Live
Transcribe streaming outputs contained 52, 93 and 14 literal values respectively. Their input preprocessing
is not controlled against our resampling. These figures are **not** published entity recovery scores.

**Next decision.** Prioritize generation of missing technical spellings over reranking these five strings.
Compare broader technical training with general-speech replay against a pronunciation-conditioned term
head. Use independently sourced spellings, ordinary-speech contrasts, new speakers and fresh term families.
Measure spoken-syntax rendering separately. Do not tune a replacement on either opened cohort or relax
the product's protections. Qualification still needs spontaneous multi-speaker dictation, full general and
multilingual evaluation, energy, cold start, stop-to-delivery and another Apple Silicon generation.

## AgentBench W1: untaught terms — 2026-12-18

**Reject all three changes.** The best arm reduced first-use misses from 102 to 89, not to the 76
required for another trial. H1 needs at most 51 misses and H4 at most 10 on these same rows.
[Protocol](../research/prereg/agentbench-w1.md) · [Commands](#w1-transfer-and-blind-retrieval) ·
[Counts, digests and gates](../benchmarks/results/20261218-agentbench-w1.json).

The 128 new test labels came from 61 sessions of the same Tech Sentences speaker as H0. Of these
recordings, 126 were prompts for a target word. None reused known H0 sessions, sentences or audio.
Eight H0 training takes lacked a session ID. The adaptation set excluded evaluation sessions,
sentences and families. **Transfer** is an additional, non-preregistered diagnostic: 38 training
labels in new utterances across 26 other sessions. **Proxy** is the preregistered transfer check:
85 acronyms or internally capitalized names across 82 clips and 82 contributor IDs. Just 17 of those
opportunities are technical. Fourteen of 85 targets occurred in the adaptation scripts, ignoring case.
This tests transfer across speakers, not new terminology. Neither diagnostic contributes to the primary score.

| First-use configuration | New / 128 | Fixed / lost | Transfer / 38 | Proxy / 85 | Raw general | Final general | p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B: shipping Granite | 26 | — | 8 | 0 | 5.67% | 6.32% | 20.48 / 21.33 |
| C: catalogue spotting | 38 | 13 / 1 | 15 | 2 | 5.67% | 6.35% | 21.64 / 23.30 |
| U: adapted upper blocks | 26 | 4 / 4 | 8 | 0 | 6.01% | 6.85% | 20.50 / 21.56 |
| U+C: both | 39 | 16 / 3 | 17 | 10 | 6.01% | 6.88% | 21.60 / 24.00 |

General is nine-split macro U-WER on 180 different controls, not the full December reference. Timings
are warm component sums on the primary clips on one M5 Ultra. The augmented stage always ran second
on the same logits, so its time may be optimistic. The combination exceeded 1.1× B without halving
misses. None introduced a new non-speech activation on the 24 controls.

The original freeze recorded the manifests. The independent catalogue was finalized after unhinted
rival files existed but before Granite retrieval; its authors saw no labels or outputs. Both native
arms recorded the same catalogue and query digests. The replay verifies each ordered suggestion list.
The reproduction command also freezes the method files before inference.

- **Knowledge versus selection.** Of B's 102 misses, 48 differed only in case, 15 in composition and
  39 otherwise. The 44 independent sources contained 54,235 spellings, 44,025 after filtering.
  Only 28 misses had the exact spelling even before filtering. The index retained 20, retrieved 16 and
  supplied word-aligned acoustic evidence for 13. C recovered 13 but changed 12 general rows, including
  10 without case-sensitive reference support. The table occupied 585,984 bytes on disk; building the
  Python index took 454–485 ms and grew process peak memory by 77–81 MB. C's search p95 was 1.75 ms.
  Even the post-hoc union of every measured raw and factory-stage output contained only 75 of the
  128 targets. Selecting existing spellings without generating new ones cannot reach H1 here.
- **Upper blocks.** All 1,024 technical and 256 English replay recordings contributed. The split and
  complete forward agreed on the checked clip. Training CTC loss fell from 2.114 to 1.167 nats/token.
  Substituting the eight exported tensors gave 1.167 in the floating-point graph, not a native score.
  No net gain transferred even to the training labels (two fixes and two losses). The adapted model
  added one raw deletion hazard, two delivered deletion rows and a forbidden syntax activation.
- **Unhinted alternatives.** Cohere Nano and Qwen3-ASR 1.7B got 55 and 53 of the 128 raw targets
  respectively, at 40 and 131.7 ms decode p95. Their general scores were 5.81% and 5.95%. Both failed
  the paired gate, with three and five new deletion hazards. On the proxy they got 49 and 47 of 85.
  Granite missed every proxy target, 58 only by case. This is a spelling-sensitive sample by design.
- **Spoken syntax.** Raw, factory and the independent parser on raw got 1, 6 and 14 of 36. The parser
  delivered 4 flags, 2 paths and 8 identifiers. It changed no general text and activated none of the
  100 forbidden forms. Nine fixes cost one lost hit, so it failed. Development repairs to the parser
  included a missing declaration and compound path handling after file synthesis began, before any
  recognition of these pairs. Neither used the contrast recordings or their recognition outputs.

These are development results on public read speech and file-only synthetic controls. They do not
establish performance on spontaneous developer dictation or authorize a product change.

## Published VoiceCodeBench recovery — 2026-12-18

The [Open ASR results bucket](https://huggingface.co/buckets/hf-audio/asr_leaderboard_h200) had
65 standard `voice-code-bench_default_test.summary.json` runs. The [snapshot](../benchmarks/results/20261218-agentbench-external.json)
keeps 61 with Granite's exact Qwen3.8-27B verifier configuration and excludes four with another digest.
All used 300 recordings and 1,482 entities at the [scoring revision](https://github.com/huggingface/open_asr_leaderboard/blob/main/voice_code_bench.md).
The table gives **published recovery**, not local execution or exact spelling. CTEM accepts an
unambiguous spoken form even when it cannot be pasted as written.

| Published run | Recovered / 1,482 | CTEM | Complete / 300 | Flags / 44 | Commands / 50 | Paths / 51 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Granite Speech 5.0 470M TurboCTC | 860 | 58.03% | 22 | 15 | 8 | 2 |
| Qwen3-ASR 0.6B HF | 1,198 | 80.84% | 129 | 34 | 14 | 20 |
| Ribbon 1 | 1,307 | 88.19% | 170 | 40 | 35 | 33 |
| Odesa-1 Fast | 1,337 | 90.22% | 193 | 39 | 32 | 36 |

Odesa had the highest count in this snapshot, not an established lead: three entities separated
the first two runs. Its [26.6B English model](https://huggingface.co/SperoAI/odesa-1-fast) is outside
the deployment budget. The public Granite run is not our quantized binary. Neither its 622 misses nor
Odesa's 145 establish an H4 ratio. The low recovery of paths and commands points to a recognition
problem as well as a rendering problem. [Replay](#published-entity-comparison).

## AgentBench W2: common software terms — 2026-12-18

**Keep Granite.** Cohere Nano plus spelling reduced first-use misses by **40.4%**, from 141 to 84.
H1 would require at most 70 misses and H4 at most 14. Even the best count failed safety and speed.
[Protocol](../research/prereg/agentbench-w2.md) · [Commands](#w2-common-software-terms) ·
[Comparisons and digests](../benchmarks/results/20261218-agentbench-w2.json).

Common means one exact name in at least five eligible sessions of this public speaker, not the
frequency among developers. These are 192 different families from 63 sessions. No previously used
take or sentence recurs. Earlier technical evaluation sessions and label families were excluded.
Past training sets contain 129 of the labels and share 60 sessions, but **no W2 model or spelling
table uses those sets for training**. Only 15 reserve clips from 11 sessions qualified under the
stricter exclusions against all prior technical samples. Do not compare these scores with W1 as a trend.

| First use | Common / 192 | Fixed / lost | Reserve / 15 | AI news / 62 | Raw general | Final general | p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Granite | 51 | — | 4 | 33 | 5.85% | 5.83% | 20.63 / 22.43 |
| Granite + O | 74 | 26 / 3 | 5 | 39 | 5.85% | 5.83% | 20.81 / 22.89 |
| Cohere Nano | 102 | 61 / 10 | 6 | 41 | 6.11% | 6.00% | 36.35 / 47.63 |
| Cohere Nano + O | 108 | 69 / 12 | 7 | 42 | 6.07% | 5.95% | 36.37 / 47.65 |
| Qwen3-ASR 0.6B | 84 | 48 / 15 | 3 | 33 | 7.80% | 7.83% | 82.01 / 125.56 |
| Qwen3-ASR 0.6B + O | 91 | 56 / 16 | 4 | 35 | 7.75% | 7.79% | 82.03 / 125.61 |

General is another 180-row, nine-split macro U-WER probe. The probes share some speakers and
recording groups, not audio. Raw here is the recognizer before factory text stages, including the
spelling decision when enabled. Raw and final hit counts on the primary clips were identical.
Times are component sums with microsecond resolution on the short common-term clips. All three
models fit 750 MB, but the matched 2× ceiling was 44.865 ms, tighter than the absolute 50 ms.

- **O** used 230,938 written forms counted in 27,009 documents from 84 repositories plus the W1
  catalogue. The 44,067-entry table used 1,483,134 bytes. Of Granite's 141 misses, only 76 had the
  right letters and digits in order even ignoring all boundaries. Only 30 of those also had the right
  spelling in the table. On Nano these counts were 45 and 14 of 90. O fixed 9 and lost 3 of Nano's
  decisions; it also introduced two unsupported general edits and lost a literal identifier. On
  Granite it introduced three unsupported general edits. Normalized WER missed these case errors.
- **General and safety.** Both alternate recognizers failed the paired raw gate. Qwen added four
  multiword deletion hazards; Nano added none here but scored worse on pooled WER. Both activated a
  forbidden path-like spelling on ordinary speech. Nano produced speech on two new non-speech rows
  (short silence and a tone); Granite had one different nonblank silence row. Qwen had none.
- **Transfer.** AI news has another human speaker and 12 longer segments, not 12 independent speakers.
  Two repeated annotations collapsed; none were dropped for offsets or boundaries. Of the 62 targets,
  31 were labelled technical, nearly all lowercase. On the other 31 names Granite delivered 10, Nano
  16 and Qwen 9; with O the counts were 15, 18 and 12. Neither speaker is spontaneous developer speech.

**Decision for the next experiment:** separate spelling from recognition failures. A spelling table
that preserves the recognized letters cannot reach H4 here even with perfect selection. Test whether
a compact acoustic decoder can recover the missing sequences before spending more latency on ranking
names. Require new speakers and spontaneous instructions before making a general claim.

## AgentBench W3: acoustic search — 2026-12-18

**Test a scorer, not the top prefix alone.** On 128 new technical recordings, greedy and the
highest-mass prefix both got 36 exact targets. The latter changed two transcripts but fixed
no terms. The **union** of greedy and the 32 alternatives contained 21 of the 92 missing spellings.
This is hindsight, not 21 corrections. Even perfect path selection alone would leave 71 misses.

Ignoring boundaries, case and non-alphanumeric characters, the greedy transcript lacked the letters
and digits of 29 targets. Search exposed 16 of those 29, passing the second feasibility bar. Matching
across unrelated words is possible. The diagnostic overstates usable coverage by design.

Warm primary p95 rose from 21.10 to 24.04 ms including prefix search, before path detokenization,
IPC or text stages. Search alone took 2.02/3.30 ms p50/p95. On another 180 general clips, raw
macro U-WER moved from 4.98% to 4.92%; the paired gate rejected a benefit claim. No new multiword
deletion or nonblank noise control appeared. The 44 sessions did not overlap prior technical
evaluation sessions. All 44 appeared in earlier training partitions; this probe uses only the
unadapted model. No first-use or multilingual improvement is implied.
[Protocol](../research/prereg/agentbench-w3.md) · [Commands](#w3-ctc-path-coverage) ·
[Evidence](../benchmarks/results/20261218-agentbench-w3.json).

## AgentBench W4: blind path selection — 2026-12-18

**Reject this selector.** It changed six technical rows beyond spelling alone, fixing two targets
and losing two. On 69 recordings the original factory result missed 44 terms, the spelling control
37 and the selector 37. H1 needed at most 22 misses and H4 at most four.
[Protocol](../research/prereg/agentbench-w4.md) · [Commands](#w4-blind-path-selection) ·
[Evidence](../benchmarks/results/20261218-agentbench-w4.json).

| First use | Hits / 69 | Fixed / lost versus B | Raw general | Final general | Unsupported general rows | p50 / p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| B: original Granite | 25 | — | 6.67% | 7.17% | — | 21.41 / 23.16 |
| O: spelling only | 32 | 7 / 0 | 6.67% | 7.17% | 3 | 21.76 / 23.94 |
| R: spelling and beam | 32 | 9 / 2 | 6.62% | 7.13% | 4 | 24.29 / 27.76 |

These are component sums over the short technical clips, not stop-to-delivery times. The selector
cost more than 1.1× B without halving misses. It changed five of 180 general transcripts. Four failed
the strict case-sensitive reference check; this is not human adjudication. Neither experimental arm
introduced a new multiword deletion, forbidden hit or nonblank noise row. Both lost a correct syntax
target. The small WER change did not establish a general gain.

The last eligible recordings came from 25 sessions, all previously used for training but not for
evaluation. No W4 arm trained on them. After these four waves **no unused eligible single-label take
remained** in the pinned Tech Sentences splits under the session, family and sentence exclusions.
Do not recycle opened clips as a blind test. The next comparison needs independently licensed,
spontaneous developer instructions from multiple speakers and devices. Keep the distinction between
recovering what was said and rendering a command that the receiving agent can execute.

## AgentBench W5: recognition or rendering — 2026-12-18

**Rendering is not the limit; verbatim recognition is.** A deterministic renderer on a perfect
script reaches 0.26% WER against the canonical text and 982 of 1,042 exact values on `sealed`.
On shipping Granite's raw text it reaches 5.39% and 535. The renderer passed its gates.
[Protocol](../research/prereg/agentbench-w5.md) · [Commands](#w5-recognition-against-rendering) ·
[Evidence](../benchmarks/results/20261218-agentbench-w5.json).

**Instrument correction.** The leaderboard scores WER against the `acoustic` script, not the
canonical text as the protocol assumed. With that reference, its normalizer and its alignment the
scorer reproduces all 65 published runs exactly, edit counts included. So the published WER judges
verbatim raw output, and a transcript equal to the script scores 0%. The `recovered` count agrees
with the official verdicts on 98.1% of `dev` decisions, where it was tuned, and on 97.7% of
`sealed` decisions. It reads low: the best published run counts 1,331 against an official 1,337.
It is an estimate, never an official score.

| Text, `sealed` (209 recordings, 1,042 entities) | Leaderboard WER | WER vs canonical | Exact | Recovered |
| --- | ---: | ---: | ---: | ---: |
| B: Granite raw | 9.59% | 9.10% | 250 | 685 |
| B: factory delivery | 10.62% | 7.82% | 265 | 655 |
| R: renderer on B's raw text | 12.60% | 5.39% | 535 | 687 |
| The script as transcript | 0.00% | 10.09% | 95 | 1,042 |
| Ceiling: renderer on the script | 9.19% | 0.26% | 982 | 1,039 |

Native Q8 Granite scores 9.88% leaderboard WER on all 300 recordings, with 976 recovered. Its
published full-precision run scores 10.86% with 860 judged entities, estimated here at 837.

- **Renderer gates.** Under the preregistered bench normalization R removed 40.9% of B's word
  errors against the canonical text (2,593 to 1,532) and 36.0% of the values without an exact match
  (792 to 507), and lost none. It changed 29 of 1,880 general transcripts and raised no row's edit
  distance. No non-speech control changed, none of 132 forbidden forms appeared, and one call took
  0.33 ms at p95 on 10–40 word dictations. By the calibrated count R changes little (685 to 687):
  the judge already credits an unambiguous spoken form. The protocol did not foresee this. The exact
  count is the one that measures a delivered value.
- **Ceiling.** On the script the renderer left 88 word errors in 24,338 words and lost four spelled
  sequences. It was designed on two thirds of the `dev` speakers; its first look at the other third
  gave 0.55% and 154 of 167 values, before those rows were used.
- **Limits.** The renderer drops `port` and `area code` and writes `ext`, because the canonical
  layer does. Product design must decide whether delivered text should. Safety was measured on
  today's Granite transcripts; a recognizer with another output style needs the checks again.

### General reference: where the word errors are

The analysis reproduces 5.52% for shipping Granite only with whisper-normalizer 1.0.1, the version
that scored the published record. The bench lock resolves 0.1.12, under which the same transcripts
read 5.55%. Compare arms under one version.
[Counts](../benchmarks/results/20261218-agentbench-general.json).

| Cause of Granite's 1,705 word edits | Macro points |
| --- | ---: |
| Suspected reference error: at least four of the five strongest other arms write Granite's words | 1.72 |
| Ordinary content words | 1.11 |
| Names and rare words | 0.54 |
| Compounding and spelling variants | 0.45 |
| Function words and contractions | 0.43 |
| Fillers, disfluencies and partial words | 0.40 |
| Non-word output | 0.36 |
| Number and abbreviation residue | 0.32 |
| Bursts of three or more words | 0.18 |

- Errors that all seven other recognizers also make cost 3.20 points. Errors unique to Granite cost
  0.39. Errors that fewer than half of the others make cost 1.09; no measured model of any size is
  below 0.83 on that measure.
- The best arm per corpus averages 4.85%. A word-level vote of all seven others reaches 4.58% in its
  best case, and that figure uses the reference to align the arms.
- Redrawing speakers and sessions gives a standard error of 0.32 points. A confirmation on another
  draw must be paired against Granite on the same rows.
- **Reading.** Passing below 5.00% on this reference needs the avoidable errors at or below 0.57
  points. The evidence does not show a route to that for one on-device recognizer. Three levers
  remain worth a measurement: non-word output, names and rare words, and training toward a
  multi-model vote.

## AgentBench W6: verbatim recognizer — 2026-12-19

**A recognizer trained on synthetic and public speech alone writes the dictated script: 3.47%
leaderboard WER on `sealed`, natively, where shipping Granite scores 9.59%.** It fails the general,
first-use and control gates, so it merits no product work.
[Protocol](../research/prereg/agentbench-w6.md) · [Commands](#w6-verbatim-recognizer) ·
[Confirmation](../benchmarks/results/20261219-agentbench-w6.json) ·
[Exploration](../benchmarks/results/20261219-agentbench-w6-exploration.json).

The candidate `c1` trains Granite's blocks 12–15 for three epochs, 51 minutes, on 21,256 clips: 46 hours
of synthetic dictation, 4.3 hours of synthetic and 1.6 hours of real speech that names software, and
16.5 hours of general speech with the base's own transcript as target. Another 16.4 hours of general
speech hold it to the base's posterior. V is its Q8_0 file, the pin's size, in the native engine with
greedy decoding; B is shipping Granite. `sealed` was opened once, after
[W7](../research/prereg/agentbench-w7.md) was committed.

| Raw text | `dev` (440 entities) | `sealed` (1,042) | All 300 (1,482) |
| --- | ---: | ---: | ---: |
| B: leaderboard WER | 10.56% | 9.59% | 9.88% |
| V: leaderboard WER | 4.17% | 3.47% | 3.68% |
| B: word errors | 1,169 | 2,470 | 3,639 |
| V: word errors | 462 | 893 | 1,355 |
| B: recovered entities | 291 | 685 | 976 |
| V: recovered entities | 367 | 862 | 1,229 |

| Delivered text: raw through the W5 renderer, all 300 | WER vs canonical | Exact | Recovered |
| --- | ---: | ---: | ---: |
| B | 5.55% | 784 | 986 |
| V | 4.15% | 1,131 | 1,237 |

- **`sealed` WER: pass.** 3.47%, and 893 word errors against 2,470: 63.8% fewer.
- **`sealed` entities: pass.** 862 of 1,042 recovered, 82.7% against 65.7%.
- **General speech: fail.** Raw macro U-WER 6.06% against 5.55%, and every corpus is worse. The paired
  gate rejects with 13 new multiword deletions. Factory text scores 6.47% against 5.95% with 18. The
  non-speech controls are unchanged: one of 24 is nonblank for both arms. The protocol asks for
  delivered text under the same checks, and the confirmation record does not hold it. Scored
  afterwards from the same decodes, in a [record of the open cohorts
  only](../benchmarks/results/20261219-agentbench-w6-open.json), the renderer's text gives 6.08%
  against 5.55%: the paired gate rejects it with 13 new multiword deletions, and no non-speech
  control becomes nonblank. The protocol's two clauses conflict: its paired gate passes only with a
  0.5-point benefit, so it rejects shipping Granite against itself. V fails either reading.
- **First-use technical dictation: fail.** Exact misses after the factory stages rise on four of
  eight cohorts (fresh 102 to 105, reserve 11 to 12, search 92 to 94, rescore 44 to 51), fall on two
  (common 141 to 135, transfer 30 to 27) and stay on two. Raw U-WER rises on all eight. One new
  forbidden form appears on the syntax controls. The two cohorts that improve share their speaker
  and most of their target terms with the 1,099 real rows V trained on; no audio or sentence is
  shared.
- **Latency: the first pass failed; the matched passes hold.** The first timed pass gave warm p95
  53.8 ms for V against 46.1 ms for B, 1.17 times and above 50 ms. Its arms were timed 70 minutes
  apart while this session's own training and decoding jobs used the GPU. Both arms were then timed
  back to back: 24.0 ms against 22.6 ms, 1.06 times, and in the reverse order 23.1 ms against
  22.7 ms. The record's decision uses the back-to-back pass. Transcripts are identical in all
  passes.

**Endpoints.** The jargon endpoint's leaderboard half is met natively: 3.68% on all 300 recordings.
Its cohort half is not: V's raw U-WER is 5.53% to 11.92% on the eight technical cohorts, each above
B's. The state-of-the-art estimate is not reached: 3.68% against 3.10%, and 1,229 recovered against
1,337. Four types hold 122 of the 253 values not recovered: URLs (22 of 62 recovered), file paths
(17 of 51), postal addresses (16 of 40) and commands (26 of 50). General speech moves away from
its endpoint.

| Exploration on `dev`, floating point | WER | Recovered of 440 | General macro U-WER |
| --- | ---: | ---: | ---: |
| Stock checkpoint | 10.59% | 287 | 5.537% |
| a1: 2,400 dictation clips | 4.67% | 350 | 6.600% |
| a2: 5,200 clips with long ones, replay weight 0.95 | 5.23% | 318 | 6.027% |
| a3: 7,200 dictation clips | 4.15% | 374 | 6.354% |
| a4: a3 with amounts written as numerals | 4.31% | 362 | 6.308% |
| a5: a3 and the base's transcripts of 6,000 general clips | 4.43% | 358 | 5.902% |
| c1: screened voices, authored carriers, software names, a5's general clips | 4.16% | 366 | 6.057% |
| c1 through prefix beam search fused with the token 4-gram, one setting per instrument | 3.72% | 377 | 5.763% |

- **A plateau.** Tripling the dictation took `dev` WER from 4.67% to 4.15% (a1 to a3). From there
  1.6 times the clips, eight workplace domains of authored carrier sentences, a voice screen and
  speech that names software moved it to 4.16%. The mean of a3's and a5's weights scores 4.12% and
  5.949%, better than the candidate on both instruments, with one entity fewer; the candidate was
  chosen as the single trained run. The record lists every derived variant.
- **Where the errors are.** Words inside entity spans fall from 42% wrong to 8%. Carrier words are
  4.05% wrong for the candidate and 4.00% for the stock model, where the best published runs have
  2.2%; the earlier mixes had 4.2%. On `dev` the candidate writes `incident slash`
  for `incidents slash` and misreads tool names that a synthesizer mispronounced in training. It
  writes none of the 20 capital words of the scripts: `ID` needs a token IBM never trained and comes
  out as `I D`, which the scorer joins to a spelled identifier after it.
- **Decoder.** The fused search removes a tenth of c1's `dev` word errors and recovers 11 more
  entities at settings tuned on another run. It is not part of V.
- **Limits.** `recovered` is the calibrated estimate and reads low; only the leaderboard's judge
  gives an official entity score. The factory stages are not made for a verbatim script: V's
  factory text scores 11.67% leaderboard WER, so V's delivered text is the renderer's. Four starts
  of the candidate with 905 long clips stopped at the Metal memory cap; `c1` trained without them.
  Git does not prove the order of events: the candidate's digests first appear in the commit that
  holds its results, and only local file times place the `sealed` decode after W7's commit.
  `score --sealed` can be repeated; it ran once. The record holds no model size: the candidate file
  is 505,663,136 bytes, the pin's. The decision does not test whether `sealed` is as good as `dev`.
- **Deviations from the protocol.** The first-use rule was applied to eight technical cohorts; H0's
  two labelled cohorts, 96 and 52 rows, were not measured. Entity types and domains are broken down
  over all 300 recordings, not for `dev` and `sealed` apart. Exploration scored the technical
  cohorts for three runs, where the protocol names `dev` and the general reference. The candidate
  also learns by CTC from the base's own transcripts of 6,000 general clips, beyond the teacher's
  posterior that the protocol names; no label is used.
- **Corrections to W7's background.** That protocol stays as written. Three of its figures are
  wrong: the general macro rises by 0.36 to 1.06 points, not 0.37; the candidate's general macro
  is 6.057%, not 6.058%; `dev` has 26 speakers, not 27.

## AgentBench W8: deeper recognizer, fused decoder — 2026-12-19

**Trained from block 8 with acoustically changed copies of its dictation clips, the recognizer
scores 3.57% leaderboard WER on all 300 recordings natively and 3.14% through the fused decoder,
where the best published run scores 3.10%.** It recovers 1,298 of 1,482 entities against that
run's 1,337, so the state-of-the-art estimate is not reached. It fails the general, first-use and
control gates as W6's candidate did, so it merits no product work. The fused decoder passes its
four gates.
[Protocol](../research/prereg/agentbench-w8.md) · [Commands](#w6-verbatim-recognizer) ·
[Confirmation](../benchmarks/results/20261219-agentbench-w8.json) ·
[Exploration](../benchmarks/results/20261219-agentbench-w8-exploration.json).

The candidate `x1k8` trains Granite's blocks 8–15 for two epochs, 82 minutes, on 32,881 clips: the
21,256 clips of W6's candidate and one acoustically changed copy of each of its 11,625 synthetic
dictation clips. 6,000 general clips hold it to the base's posterior. V8 is its Q8_0 file, the
pin's size, in the native engine with greedy decoding; B is shipping Granite. The `.float` arms are
the greedy text of the floating-point models. The `+LM` arms are their posteriors through
`beam.py` with `tokens-routes.npz`, each at the one setting W7's rule gives it: 0.2 / 1 / 1 for
the candidate, 0.3 / 2 / 1.5 for the stock checkpoint. `sealed` was opened once, after the
protocol, the candidate's digests and both settings were pushed.

| Raw text: leaderboard WER, recovered entities | `dev` (440) | `sealed` (1,042) | All 300 (1,482) |
| --- | ---: | ---: | ---: |
| B, native | 10.56%, 291 | 9.59%, 685 | 9.88%, 976 |
| V8, native | 4.03%, 375 | 3.38%, 880 | 3.57%, 1,255 |
| B.float | 10.59%, 287 | 9.53%, 690 | 9.85%, 977 |
| V8.float | 3.98%, 377 | 3.37%, 881 | 3.56%, 1,258 |
| B+LM | 9.62%, 304 | 8.72%, 739 | 8.99%, 1,043 |
| V8+LM | 3.45%, 388 | 3.00%, 910 | 3.14%, 1,298 |

| Arm | Delivered text, all 300: WER vs canonical | Exact | Recovered | General macro U-WER | Accented check set |
| --- | ---: | ---: | ---: | ---: | ---: |
| B, native | 5.55% | 784 | 986 | 5.55% | 13.86% |
| V8, native | 3.95% | 1,164 | 1,265 | 6.21% | 14.56% |
| B+LM | 5.02% | 850 | 1,050 | 5.59% | 13.73% |
| V8+LM | 3.49% | 1,198 | 1,309 | 5.81% | 13.91% |

W6's gates, for V8 against B:

- **`sealed` WER: pass.** 3.38%, and 870 word errors against 2,470: 64.8% fewer.
- **`sealed` entities: pass.** 880 of 1,042 recovered, 84.5% against 65.7%.
- **General speech: fail.** Raw macro U-WER 6.21% against 5.55%, and every corpus is worse. The
  paired gate rejects with 21 new multiword deletions. Factory text scores 6.65% against 5.95% with
  29, the renderer's text 6.22% against 5.55% with 21. The not-inferior reading fails as well. One
  of 24 non-speech controls is nonblank for both arms.
- **First-use technical dictation: fail.** Exact misses after the factory stages rise on five of
  eight cohorts (fresh 102 to 104, common 141 to 143, reserve 11 to 13, search 92 to 93, rescore
  44 to 50), fall on one (transfer 30 to 29) and stay on two. Raw U-WER rises on all eight. One new
  forbidden form appears on each of the two control sets.
- **Latency: pass.** Warm p95 34.3 ms against 43.3 ms for B, both arms timed back to back. This
  session's training job was suspended for that pass and another session's jobs ran on the
  machine; W6's quiet pass gave 24.0 ms and 22.6 ms. The first pass ran beside the training job
  and is not used. Transcripts are identical in both passes.
- **Size: pass.** 505,663,136 bytes, the pin's.

W7's gates, for V8+LM against V8.float:

- **`sealed`: pass.** 773 word errors against 869, 11.0% fewer, and 910 recovered entities
  against 881.
- **General speech: pass.** 5.81% against 6.18%, and no non-speech control gains text.
- **Technical cohorts: pass.** Exact misses after the app's text stages fall on seven cohorts
  (fresh 104 to 102, common 143 to 129, reserve 13 to 11, search 93 to 84, rescore 50 to 44,
  transfer 29 to 27, news 29 to 27) and stay at 85 on speakers. No new forbidden form appears.
- **Size: pass.** 694 MB with the 188 MB language model.

The decoder is a Python search over the floating-point model: 0.004 s per second of `dev` audio
and 0.030 s per second of general speech at beam 16. On the stock checkpoint it removes 8.5% of
the `sealed` word errors, 2,245 against 2,454, raises general macro U-WER from 5.54% to 5.59% and
leaves text on one more non-speech control.

**Endpoints.** The jargon endpoint's leaderboard half is met natively: 3.57% on all 300 recordings.
Its cohort half is not. After the renderer no technical cohort is under 5.00% for V8 (5.70% to
13.89%) or for V8+LM (5.61% to 12.85%); shipping Granite has one, `rescore` at 4.90%. The
state-of-the-art estimate is not reached, and only in research decoding does it come near:
V8+LM's 3.14% is 14 word errors of 36,828 words above 3.10%, and its 1,298 recovered entities are
39 below 1,337. `sealed` is not worse than `dev` for any arm. Six types hold 128 of V8+LM's 184
values not recovered: URLs (27 of 62 recovered), file paths (29 of 51), postal addresses (19 of
40), e-mail addresses (45 of 65), account or record numbers (49 of 65) and commands (36 of 50).
General speech is under 5.00% for no arm: the stock checkpoint's 5.54% is the lowest, and every
arm of the candidate is above it.

| Exploration on `dev`, floating point | WER | Recovered of 440 | General macro U-WER |
| --- | ---: | ---: | ---: |
| Stock checkpoint | 10.59% | 287 | 5.537% |
| d1: W7's first mix, 26 head rows and labelled real speech | 4.23% | 370 | 6.226% |
| g1: labelled real speech alone | 9.44% | 173 | 6.081% |
| r1: replay drawn once from 67,866 clips | 4.09% | 376 | 6.761% |
| g2m: changed replay copies taught by the base on the clean clip | 11.74% | 252 | 6.071% |
| x1: W6's candidate's clips and a changed copy of each dictation clip | 4.14% | 371 | 6.162% |
| x1k8: x1 from block 8, the candidate | 3.98% | 377 | 6.178% |
| v1: 13,449 more dictation clips, their copies, 41,697 replay clips | 3.91% | 373 | 6.208% |
| v2: v1 with every URL's host label as two words | 4.04% | 369 | 6.185% |
| Mean of v1 and v2 | 3.98% | 373 | 6.085% |
| v2k8: v2 from block 8, finished after the candidate was frozen | 4.04% | 377 | 6.837% |
| v2k8b: v2k8's recipe again, on CUDA | 3.89% | 374 | 6.390% |
| x1k4: the candidate's clips from block 4 | 3.98% | 376 | 6.536% |
| x1k8b: the candidate's recipe again, on CUDA | 4.04% | 371 | 6.142% |
| x1k8 fused with `tokens-routes.npz`, one setting per instrument | 3.51% | 387 | 5.808% |
| x1k8b fused the same way | 3.59% | 376 | 5.819% |

- **What moved `dev`.** Depth: the same clips from block 8 instead of block 12 take WER from 4.14%
  to 3.98% and entities from 371 to 377. The changed copies alone leave W6's candidate where it
  was, 4.14% and 371 against 4.16% and 366. More dictation, a larger replay and host labels apart
  stay inside the difference between two runs of one recipe: `v1` and `v2` differ in the targets
  of 4,318 of 59,779 clips and by 0.12 points when fused. From block 8 that larger mix (`v2k8`)
  is no better than the candidate on `dev`, 4.04% and 377, and worse on general speech. From
  block 4 the candidate's own clips (`x1k4`) score 3.98% and 376: depth past block 8 adds nothing.
- **The candidate trained with one faulty gradient, and exact ones change little.** Every run on
  the Mac gave the first trained block's first layer norm wrong gradients
  ([Gradients](#w6-verbatim-recognizer)), and the candidate carries that layer norm as it ended.
  The candidate's recipe on CUDA (`x1k8b`) reaches a lower training loss, 0.082 nats per token
  against 0.136, and no better text: 4.04% and 371 on `dev`, fused 3.59% and 376 against the
  candidate's 3.51% and 387, and 6.14% on general speech against 6.18%. The other replication,
  `v2k8b`, scores 3.89% and 374 against `v2k8`'s 4.04% and 377, and 6.39% on general speech
  against 6.84%. So two runs of one recipe differ by up to 11 fused entities, and the candidate's
  `dev` score is the better of two draws.
- **Nothing holds general speech.** Every trained run scores 6.07% to 6.84% against 5.54%:
  labelled real speech, a replay eleven times as large, and replay copies taught by the clean
  clip included. The runs on CUDA, whose gradients are the CPU's, score 6.14% to 6.76%. Moving
  the candidate's trained tensors half way to IBM's leaves general speech at 5.73% and recovers
  263 entities on `dev`, fewer than the base. A second pass in which a public language model
  chooses among the search's four best prefixes at each pause lowers `dev` WER from 3.57% to
  3.38% and leaves the stock checkpoint's general macro U-WER at 5.41%; the prefix nearest the
  reference would score 4.11%. At the candidate's frozen setting that pass lowers `dev` WER from
  3.45% to 3.34% and recovers 382 entities, six fewer than the search it replaces.
- **W7's additions do not help.** The 26 head rows and labelled real speech leave `dev` where W6's
  candidate was, so W7 froze no candidate.
- **Limits.** `recovered` is the calibrated estimate and reads low; only the leaderboard's judge
  gives an official entity score. `score --sealed` can be repeated; it ran once. Commit `839d061`
  holds the candidate's digests and both settings, and the record came after it; only local file
  times place the `sealed` decodes between the two. The latency pass did not have the machine to
  itself.
- **Deviations from the protocol.** The protocol asks for the latency pass when no other job runs
  on the machine: this session's jobs were stopped, another session's were not. Entity types and
  domains are broken down over all 300 recordings, not for `dev` and `sealed` apart. The run
  `v2k8` finished after the candidate was frozen and `sealed` was opened.

## AgentBench W9: switched recognizer — 2026-12-20

**A recognizer that holds V8's upper blocks beside the shipping ones, and uses them when the
renderer finds spoken structure, scores 3.65% leaderboard WER on all 300 recordings and leaves
general speech at 5.59% against 5.55%.** Every W6 gate holds for it when the not-inferior reading
of the general gate decides. The protocol's wording rejects it, as it rejects shipping Granite
against itself, so the decision is that it merits no product work until the owner rules on the
reading. It is a simulation: its rows are selected from the two arms' files.
[Protocol](../research/prereg/agentbench-w9.md) · [Commands](#w6-verbatim-recognizer) ·
[Confirmation](../benchmarks/results/20261220-agentbench-w9.json) ·
[Open cohorts](../benchmarks/results/20261220-agentbench-w9-open.json).

S is one file: the pin's tensors and a second copy of the 240 tensors that W8's candidate trained,
all in blocks 8–15. It decodes with IBM's upper blocks. When the W5 renderer changes that raw
text, it runs V8's upper blocks on the same lower-block states and delivers their text. Both
files hold the same bytes outside those tensors, so each text S delivers is B's or V8's native
text of the clip, and the record selects rows of the files W8 decoded: no audio was decoded again.
`sealed` was read once for S, after the protocol and the frozen parts were pushed.

| Raw text: leaderboard WER, recovered entities | `dev` (440) | `sealed` (1,042) | All 300 (1,482) |
| --- | ---: | ---: | ---: |
| B, native | 10.56%, 291 | 9.59%, 685 | 9.88%, 976 |
| V8, native | 4.03%, 375 | 3.38%, 880 | 3.57%, 1,255 |
| S, switched | 4.03%, 375 | 3.48%, 877 | 3.65%, 1,252 |

| Arm | Delivered text, all 300: WER vs canonical | Exact | Recovered | General macro U-WER | Accented check set |
| --- | ---: | ---: | ---: | ---: | ---: |
| B, native | 5.55% | 784 | 986 | 5.55% | 13.86% |
| V8, native | 3.95% | 1,164 | 1,265 | 6.21% | 14.56% |
| S, switched | 4.00% | 1,158 | 1,261 | 5.59% | 13.86% |

- **What switches.** All 91 `dev` recordings and 205 of 209 `sealed` ones. Of general speech 29 of
  1,880 clips, of the eight technical cohorts 4 of 664 rows, of the accented check set 6 of 544,
  of the two control sets 1 of 62 and 21 of 72, and no non-speech control.
- **`sealed` WER: pass.** 3.48%, and 897 word errors against 2,470: 63.7% fewer.
- **`sealed` entities: pass.** 877 of 1,042 recovered, 84.2% against 65.7%.
- **General speech: fail by the protocol's wording, pass by the not-inferior reading.** Raw macro
  U-WER 5.59% against 5.55%. The paired gate rejects for the missed 0.5-point benefit alone,
  without a new multiword deletion; factory text reads the same at 5.98% against 5.95%. The
  renderer's text, 5.58% against 5.55%, has one new multiword deletion. One of 24 non-speech
  controls is nonblank for both arms.
- **First-use technical dictation: pass.** Exact misses after the factory stages equal B's on all
  eight cohorts.
- **Controls: pass.** No new forbidden form on either set.
- **Latency: pass, by an account.** None of the 517 rows of the latency population switches, so
  S's warm p95 is B's 43.3 ms and the renderer's time: 44.1 ms. On a switched row the account
  charges half of V8's decode time for the second upper half.
- **Size.** 739,955,424 bytes: under 1 GB, and not the pin's size.

**Endpoints.** The jargon endpoint's leaderboard half is met: 3.65% on all 300 recordings. The
rest stand where B and V8 leave them: one technical cohort under 5.00% after the renderer, 3.65%
and 1,252 entities against the published 3.10% and 1,337, and general speech at 5.59%.

- **What it shows.** One set of weights does not serve both kinds of speech: V8 fails the
  general, first-use and control gates, and no training run of W6 to W8 held general speech. Two
  upper halves and a deterministic switch do. Exact values in delivered text rise from 784 to
  1,158 of 1,482 while general speech moves by 0.03 points.
- **Limits.** The text is exact and the engine is not built: native engine work is outside this
  research. The latency gate reads an account, and its half is an estimate. A dictation that
  switches costs about half a decode more, and nearly every `dev` and `sealed` recording switches.
  Four `sealed` recordings do not switch and keep B's text: S has 27 more word errors there than
  V8 and three entities fewer. The 29 general clips that switch cost 0.03 points. The fused
  decoder is not part of S. Whether one file with two upper halves counts as one resident
  recognizer is the owner's ruling, as is the reading of the general gate.

## AgentBench W10: mean of five runs — 2026-12-20

**The mean of five runs' trained tensors scores 3.26% leaderboard WER natively on all 300
recordings, where one run scored 3.57%. Behind W9's switch it scores 3.33% and leaves general
speech at 5.56% against 5.55%.** Every W6 gate holds for that switched arm when the not-inferior
reading of the general gate decides; the protocol's wording rejects it, so it merits no product
work until the owner rules. Fused, the mean scores 3.04%, under the best published 3.10%, and
recovers 1,292 entities, under the published 1,337: no state of the art. The fused decoder no
longer passes W7's gates for this recognizer. The switched arms are simulations; a
[native engine](#agentbench-w10-native-switched-engine--2026-12-20) reproduces S on the open
cohorts.
[Protocol](../research/prereg/agentbench-w10.md) · [Commands](#w6-verbatim-recognizer) ·
[Confirmation](../benchmarks/results/20261220-agentbench-w10.json) ·
[Open cohorts](../benchmarks/results/20261220-agentbench-w10-open.json) ·
[Exploration](../benchmarks/results/20261220-agentbench-w10-exploration.json).

V10's 240 trained tensors are the mean of those of five runs of W8's clips, every run whose
gradients were the CPU's: three of W8's recipe (`x1k8b` on CUDA, `x1k8c` and `x1k8d` on Metal after
the [gradient repair](#w6-verbatim-recognizer)) and two with 41,697 replay clips weighted 0.9 and
0.97 (`x1k8w90`, `x1k8w97`, CUDA). The file has the pin's size. S delivers V10's native text when
the W5 renderer changes shipping Granite's raw text, and S+LM delivers V10's fused text there.
`sealed` was read once for all arms, after the protocol and the frozen files were pushed.

| Raw text: leaderboard WER, recovered entities | `dev` (440) | `sealed` (1,042) | All 300 (1,482) |
| --- | ---: | ---: | ---: |
| B, native | 10.56%, 291 | 9.59%, 685 | 9.88%, 976 |
| V10, native | 3.68%, 377 | 3.08%, 891 | 3.26%, 1,268 |
| S, switched | 3.68%, 377 | 3.19%, 887 | 3.33%, 1,264 |
| V10+LM, fused | 3.39%, 383 | 2.89%, 909 | 3.04%, 1,292 |
| S+LM, switched and fused | 3.39%, 383 | 2.98%, 906 | 3.10%, 1,289 |

| Arm | Delivered text, all 300: WER vs canonical | Exact | Recovered | General macro U-WER | Accented check set |
| --- | ---: | ---: | ---: | ---: | ---: |
| B, native | 5.55% | 784 | 986 | 5.55% | 13.86% |
| V10, native | 3.65% | 1,165 | 1,275 | 5.77% | 14.16% |
| S, switched | 3.70% | 1,158 | 1,270 | 5.56% | 13.86% |
| V10+LM, fused | 3.41% | 1,188 | 1,298 | 5.60% | 13.84% |
| S+LM, switched and fused | 3.45% | 1,182 | 1,295 | 5.55% | 13.86% |

- **Against one run.** Natively the mean has 1,200 word errors on all 300 recordings where V8 had
  1,316, and 1,268 entities where V8 had 1,255. The switched arm has 1,228 errors and 1,264
  entities against W9's 1,343 and 1,252. Fused, the two candidates are level: 3.04% and 1,292
  against V8+LM's 3.14% and 1,298.
- **V10 alone: fails, as V8 did.** `sealed` WER 3.08% with 67.9% fewer word errors than B,
  entities 85.5% against 65.7%, no new text on the non-speech controls, warm p95 23.0 ms against
  23.1 ms and the pin's size: those hold. General speech does not: 5.77% against 5.55%, and 12
  new multiword deletions. It misses more first uses than B on three cohorts (`reserve` 13
  against 11, `rescore` 49 against 44, `news` 30 against 29) and writes one new forbidden form.
- **S: every gate holds under the not-inferior reading.** `sealed` 3.19%, 821 word errors against
  2,470, and 887 of 1,042 entities. General speech 5.556% against 5.554%: the paired gate rejects
  for the missed 0.5-point benefit alone, with no new multiword deletion on raw, factory or
  rendered text. First-use misses equal B's on all eight cohorts, no new forbidden form, and the
  time account gives 23.2 ms against 23.1 ms. The file would hold 739,955,424 bytes.
- **S+LM: the same gates hold for its text.** `sealed` 2.98% and 906 entities, general speech
  5.548%, no new multiword deletion, B's first-use misses and no new forbidden form. With the
  language model its files hold 927,857,718 bytes. This arm has no time: its switched rows come
  from the Python decoder.
- **V10+LM alone: fails general speech and the controls.** Its macro U-WER is 5.60%, and against
  B's text it has 10 new multiword deletions and one new forbidden form. It misses no more first
  uses than B on any cohort.
- **The fused decoder: fails W7's gates here.** It removes 6.1% of V10's `sealed` word errors, 745
  against 793, where the gate asks 10% and where it removed 11.0% of V8's. Entities rise from 891
  to 909 and general speech falls from 5.78% to 5.60%. Against V10's greedy text it adds one
  forbidden form on the `syntax` controls.
- **Latency.** Both native arms decoded the four short cohorts again, back to back with no other
  job of this session on the machine: p95 23.1 ms for B and 23.0 ms for V10. W8's pass read 43.3
  ms for B on the same machine a day earlier; each pass compares its own two arms.
- **`sealed` against `dev`.** No arm is worse on `sealed`: every interval of the difference
  includes zero.

**Endpoints.** The jargon endpoint's leaderboard half is met by every arm of the candidate, 3.04%
to 3.33% on all 300 recordings; one technical cohort of eight is under 5.00% after the renderer.
The state-of-the-art estimate is not met: the fused arm's 3.04% is under the published 3.10%,
and its 1,292 entities are under the published 1,337. General speech is under 5.00% for no arm.

| Exploration on `dev`, floating point | WER | Recovered of 440 | General macro U-WER |
| --- | ---: | ---: | ---: |
| x1k8c: W8's recipe on Metal after the repair | 3.88% | 376 | 6.032% |
| x1k8d: the same, another seed | 3.79% | 374 | 5.967% |
| x1k8w90: 41,697 replay clips weighted 0.9, on CUDA | 3.99% | 370 | 6.271% |
| x1k8w97: the same, weighted 0.97 | 4.08% | 366 | 6.381% |
| Mean of x1k8c and x1k8d | 3.69% | 377 | 5.895% |
| Mean of x1k8b, x1k8c and x1k8d | 3.71% | 376 | 5.933% |
| Mean of those three and x1k8w90 | 3.65% | 377 | 5.822% |
| Mean of the five exact runs: V10's weights | 3.63% | 377 | 5.784% |
| Mean of those five and x1k8 | 3.71% | 376 | 5.825% |
| Mean of two, fused at the exploration settings | 3.43% | 385 | 5.717% |
| Mean of three, fused | 3.40% | 386 | 5.744% |
| Mean of four, fused | 3.26% | 389 | 5.645% |
| V10's weights, fused | 3.36% | 387 | 5.546% |
| Mean of six, fused | 3.31% | 389 | 5.574% |
| g1e: labelled real speech alone, on CUDA | 10.12% | 176 | 6.134% |

- **Four runs of one recipe.** `x1k8`, `x1k8b`, `x1k8c` and `x1k8d` score 3.79% to 4.04% and 371
  to 377 greedy, and 3.44% to 3.59% and 376 to 387 fused. V8's 387 was the best of four draws.
  With the repair Metal trains as CUDA does: `x1k8c` and `x1k8d` end at 0.084 and 0.083 nats per
  token, `x1k8b` at 0.082, where V8's run ended at 0.136.
- **Why a mean helps.** Two runs of the recipe move the weights in directions whose cosine is
  0.62: the rest of each run's movement is its own. Each mean in the table scores a lower WER
  than every run in it, greedy and fused, and the mean of five moves the weights about three
  quarters as far as its runs do.
- **A heavier replay does not hold greedy text.** Weighted 0.9 and 0.97 over seven times the
  clips, the replay leaves greedy general speech at 6.27% and 6.38%, against 6.14% at 0.5. The
  fused text of those runs is better there, 5.64% and 5.66% against 5.82%.
- **Labelled real speech with exact gradients.** `g1e` repeats `g1` on CUDA: general macro U-WER
  rises to 6.13%, as it did to 6.08% under Metal's faulty gradient.
- **An unswitched arm deletes words.** Every trained arm read so far, fused or not, has 7 to 21
  new multiword deletions against shipping Granite's general text, even where its macro U-WER is
  Granite's. Of eleven read in one fused mean, four fall on numbers, one is a dropped clause of
  more than ten words and six are two words. The record's note lists the arms.
- **Published runs on `dev`.** By the local estimator the three best published runs recover 385
  to 387 of `dev`'s 440 entities; V10+LM recovers 383 and V8+LM 388. So `dev` alone does not show
  the distance to the published 1,337.
- **Limits.** Three of the five runs share a seed and a batch plan. The rule that takes every
  exact run was written after the means of two to six runs had been read on `dev`, and V10 is not
  the best of them there. S and S+LM are selected from other arms' rows: the
  [native engine](#agentbench-w10-native-switched-engine--2026-12-20) reproduces S on the open
  cohorts only, and no native fused decoder exists. Four `sealed` recordings do not switch: S has
  28 more word errors there than V10 and four entities fewer. The latency of S is an account
  here and a measurement in that section. Whether one file with two upper halves counts as one
  resident recognizer is the owner's ruling, as is the reading of the general gate.

## AgentBench W10: native switched engine — 2026-12-20

**The 739,972,288-byte file and W5's switch reproduce W10's simulated selection on all 3,337
open clips. A dictation that switches pays for both passes: on `dev`, where every clip switches,
the measured parts total 124.1 ms at p95 against shipping Granite's 89.6 ms.**
W6's latency gate holds as written, 25.4 ms against 25.0 ms, because no clip of its four short
cohorts switches. `sealed` was not decoded again, so S's `sealed` figures stay W10's simulation.
The switch rule runs in Python and no product path calls the alternate pass: this is an engine
for research, and it changes nothing for the pinned model.
[Protocol](../research/prereg/agentbench-w10.md) · [Commands](#w6-verbatim-recognizer) ·
[Record](../benchmarks/results/20261220-agentbench-w10-native.json) ·
[Engine contract](asr.md#model-contract-and-vendor-rules).

`full.py switched` writes the pin's 520 tensors, the key that names block 8 and V10's 240 trained
tensors under `alt.`. The engine decodes with the pin's blocks and keeps the states that enter
block 8; on request it runs V10's blocks 8 to 15 and the tied head over those states.
`voiceour-bench granite-switch` ran both passes on every open clip, and `wave10.py native` read
them against B and V10, the two native arms that W10 decoded from two files. The switched
recognizer takes the alternate pass where the W5 renderer changes the first pass's raw text: 152
of the 3,337 clips.

| Clips with the same text | First pass against B | Alternate pass against V10 | Switched against the simulation |
| --- | ---: | ---: | ---: |
| Raw text, of 3,337 | 3,337 | 3,336 | 3,337 |
| After the app's text stages, of 2,793 | 2,793 | 2,792 | 2,793 |

| Decode, rule and selected text stages, ms: p50, p95 | Shipping Granite | Switched file |
| --- | ---: | ---: |
| Four short cohorts, 513 clips, none switches | 21.9, 25.0 | 22.1, 25.4 |
| The same clips if each switched | — | 32.3, 37.9 |
| `dev`, 90 clips, each switches | 64.6, 89.6 | 92.3, 124.1 |

- **Text.** The first pass writes B's text on every clip, raw and after the app's text stages.
  The alternate pass differs from V10's own file on one clip of general speech by one word, `w`
  for `v`. That clip does not switch, so the switched recognizer's text is the simulation's on
  every clip. The accented check set has no staged text. A [comparison of the logits](../benchmarks/results/20261220-agentbench-w10-decoding.json)
  isolates the difference on that clip to Metal fusion. At frame 51 the full graph prefers `v`
  by 0.00070 and the upper graph `w` by 0.00294. Turning off graph reordering leaves the same
  difference. Turning off fusion makes all 64 frames equal, as on CPU. Neither setting changed
  in the engine.
- **Accuracy on the open cohorts.** With the same text come the simulation's figures: `dev`
  3.68% leaderboard WER and 377 of 440 entities, general macro U-WER 5.556% against 5.554%, the
  accented check set 13.86%.
- **W6's open gates.** No new text on the non-speech controls, B's first-use misses on all eight
  cohorts, no new forbidden form, and the latency gate. The general gate rejects for the missed
  0.5-point benefit alone, with no new multiword deletion, and holds under the not-inferior
  reading.
- **What a switch costs.** The short cohorts' first and alternate passes take 22.0 and 11.5 ms
  at the median, each including its text stages. A switched row pays for both decodes, the rule
  and only the alternate text stages. If every short clip switched, p95 would be 37.9 ms, under
  50 ms but 1.52 times Granite's p95 where W6 allows 1.1 times. On `dev` the two decodes take
  55.1 and 28.2 ms at the median. Both files decoded the short cohorts and `dev` minutes apart
  with no other job of this session running. The Python rule was timed separately with training
  paused: the least of five calls per clip, median 0.15 ms on short clips and 1.58 ms on `dev`.
  The table sums measured parts per clip, not end-to-end sidecar times. It excludes the first
  clip of each cohort.
- **Size.** The file is under 1 GB: 234,292,288 bytes of alternate tensors beside the pin, and
  16,864 bytes more than W10's account of 739,955,424.
- **The pinned file.** A file without the key gets the graph it had. Under this build shipping
  Granite's own file wrote all 2,793 clips of W6's open cohorts as under the build before it:
  text, frame count and term spots, five of those clips with a spot and its scores.
- **Limits.** One machine and one pass. `sealed` was not read: on the open cohorts one alternate
  text in 3,337 differs from V10's by a word, so a `sealed` text can differ from the
  simulation's. The rule is the frozen W5 renderer in Python on the first pass's raw text: no
  native rule exists, the sidecar protocol does not carry the alternate pass, and the app loads
  no switched file. Both passes share one loaded file; whether that is one resident recognizer
  is the owner's ruling, as is the reading of the general gate.

## AgentBench W10: spelling and decoder alternatives — 2026-12-20

**A penalty for unfamiliar words recovered four more entities on `dev`, two URLs and two
e-mail addresses. It lost none.** These are development results on 91 recordings, not a new
confirmation. No arm reached the general or technical goals under the device limits.
[Open record](../benchmarks/results/20261220-agentbench-w10-decoding.json) ·
[Model contract](asr.md#model-contract-and-vendor-rules).

| Floating-point V10, routes 4-gram, beam 16 | `dev` WER | Word errors | Recovered of 440 |
| --- | ---: | ---: | ---: |
| W10 setting (0.2 / 1 / 1) | 3.39% | 375 | 383 |
| With the spelling penalty | 3.29% | 364 | 387 |
| With the penalty and extra credit for letters near symbols | 3.25% | 360 | 386 |
| Exploration setting (0.3 / 1 / 1.5) | 3.36% | 372 | 387 |
| With the spelling penalty | 3.28% | 363 | 391 |
| With the penalty and extra credit for letters near symbols | 3.27% | 362 | 390 |

The primary trial with extra letter credit at W10's setting missed its threshold of 390.
The simpler penalty alone gained one, two and one entity on the three speaker groups at
both settings. The groups are a check on concentration, not independent validation. The
132,056-word list takes 1,166,467 bytes. The switched file, language model and list together
take 929,041,049 bytes. To replay the penalty on the open V10 lattices, after the
[W1 catalogue](#w1-transfer-and-blind-retrieval), W2 counts and W10 inputs are present:

```sh
ab beam build-spelling
ab beam decode --lattice "$C/lattice/V-dev" --manifest "$D/vcb300/dev.jsonl" --lm "$LM" \
  --alpha 0.3 --beta 1 --gamma 1.5 --beam 16 --spelling --output "$C/spelling-dev.jsonl"
```

| V10 with spelling at the exploration setting | General raw macro U-WER | New multiword deletions | Technical cohorts below 5% of 8 | New forbidden forms |
| --- | ---: | ---: | ---: | ---: |
| On every clip | 5.619% | 10 | 1 | 1 |
| On W5 switches only, otherwise native Granite | 5.548% | 0 | 1 | 0 |
| On W5 switches only, otherwise stock with the 4-gram | 5.373% | 6 | 2 | 1 |

The three arms agree on `dev`. The last uses 0.2 / 0 / 1 without the spelling penalty
on ordinary speech. Only the middle arm matches all eight first-use counts without a new
forbidden form, deletion hazard or nonblank noise control. The general gate still rejects it
for the missed 0.5-point benefit. All fused rows use Python search, not a native decoder.

- **Earlier switch.** W5 on the intermediate CTC prediction selects V10 on only 76 of 91
  `dev` clips. Counting digits, alphanumeric codes, operators and spelled letters instead
  selects it on all 91 and just 13 of 1,880 general clips, but loses a first-use hit on the
  news cohort. Neither simulation justifies changing the engine.
- **Other evidence.** Combining the two heads' posteriors, reweighting by token frequency,
  favoring plural route components and varying input speed all missed their development
  thresholds. The speed probe loaded the same C objects in a process without the Metal tensor
  API. It did not reproduce the benchmark's text on unchanged audio and is not a native comparison.
- **Right context.** On stock Granite, a masked [ALBERT](https://huggingface.co/albert/albert-base-v2/tree/8e2f239c5f8a2c0f253781ca60135db913e5c80c)
  chose among four continuations at each pause. With each half's settings applied to the
  other, general macro U-WER rose from 5.402% to 5.408%: 13 edits removed and 15 introduced.
- **A vote is not a single recognizer.** Eight [December models](#larger-recognizer-screen--2026-12-12)
  voted on normalized words aligned to the most central hypothesis, without reference words.
  Their vote scored 4.717%. Even with that vote available at inference, choosing the closest
  of Granite's four continuations at each pause scored 5.067%, or 5.009% with 16. Neither
  reached the 4.90% threshold for training a smaller selector. No distillation or disjoint
  confirmation follows from this diagnostic.

## AgentBench W10: decoder transfer checks — 2026-12-20

**No new confirmation.** Choosing a decoder on two groups of `dev` speakers and scoring it
on the third gave 3.15% leaderboard WER and 392 of 440 entities over the three rotations.
None of the 16 settings reached the screen's 397 entities. The groups check selection on
`dev`, not generalization beyond a set used in the design. `sealed` stayed closed.
[Record](../benchmarks/results/20261220-agentbench-w10-transfer.json) ·
[Decoder controls](#agentbench-w10-spelling-and-decoder-alternatives--2026-12-20) ·
[Model contract](asr.md#model-contract-and-vendor-rules).

- **Spelling.** The same penalty improved recovery in nine of ten runs and tied in one,
  losing no entity. Those 25 gains were only five distinct entities. Voting among the five
  runs whose weights make up V10 got 385 entities; averaging their frame probabilities got
  374. The mean of their weights got 391.
- **Technical context.** A second 4-gram trained on the 27,009 public W2 documents added
  44,239,286 bytes. With the switched model, both language models and the spelling list that
  makes 973,280,335 bytes. Letting recent words set the mixture on ordinary speech improved
  only one technical cohort by at least 0.4 points against stock with the original 4-gram.
  Two of eight were below 5%, and one new forbidden form appeared.
- **Combined decoder.** The 16 arms vary the mean (four runs or five), language model
  (mixture or original), spelling penalty (single or double) and use of the stock head's
  acoustic evidence. The fewest errors on all `dev` rows were 341 of 11,072 words (3.08%),
  with 392 entities; the most entities were 393. These are selected results on open rows.
- **Learned selectors.** Small classifiers chose among eight acoustic continuations at each
  pause. On general speech the selector trained on 4,699 public clips removed 54 errors on
  1,301 held-out training clips. On the December reference it removed 50 but added 51,
  raising macro U-WER from 5.403% to 5.416%. A selector trained on 7,468 generated dictations
  reduced misses from 771 to 681 on 2,361 other generated clips. On real `dev` speech it
  recovered 382 entities, against 386 for the first choice at each pause and 391 without
  committing at pauses.

## AgentBench W10: replay and specialist controls — 2026-12-20

**Keep W10 as the research baseline.** Less replay did not beat the prior greedy range.
Three epochs helped fused WER, but not enough to beat W10. The software specialist recovered
more names but lost words on general speech. None of the new means recovered 397 entities on
`dev`, the threshold for considering a new confirmation. `sealed` was not scored.
[Matched runs and input digests](../benchmarks/results/20261220-agentbench-w10-ablation.json) ·
[Training and scoring](#w6-verbatim-recognizer) · [Model contract](asr.md#model-contract-and-vendor-rules).

| Same 32,881 clips, blocks 8–15 | Replay weight | Epochs | `dev` greedy WER | Greedy recovered / 440 | `dev` fused WER | Fused recovered / 440 | General greedy macro U-WER |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CUDA control `x1k8b` | 0.5 | 2 | 4.04% | 371 | 3.59% | 376 | 6.142% |
| `x1k8w10` | 0.1 | 2 | 4.02% | 376 | 3.61% | 380 | 6.226% |
| `x1k8w02` | 0.02 | 2 | 4.21% | 373 | 3.65% | 378 | 6.263% |
| `x1k8w10e3` | 0.1 | 3 | 3.82% | 377 | 3.41% | 383 | 6.184% |
| Metal control `x1k8c` | 0.5 | 2 | 3.88% | 376 | 3.59% | 384 | 6.032% |
| `x1k8w10c` | 0.1 | 2 | 3.92% | 371 | 3.65% | 377 | 6.227% |
| `x1k8w00c` | 0 | 2 | 4.02% | 376 | 3.62% | 382 | 6.474% |
| `x1k8hc`, 26 extra projection rows | 0.5 | 2 | 3.88% | 371 | 3.60% | 381 | 5.998% |

Within each host the clips, seed and batch plan match. The third epoch also changes the
learning-rate schedule. The Metal runs passed the per-run gradient check; the CUDA runs used
the same trainer as `x1k8b`, checked separately. Fused `dev` uses the routes model at
0.3 / 1 / 1.5 without the spelling penalty. No training times are compared.

- **Averaging.** Adding the broader `v2k8b` mix to four or five of W10's runs, or the four
  two-epoch weak runs to W10 with or without `v2k8b`, gave 3.22–3.31% and 389–391 entities
  after spelling. The ten-run mean gave the lowest WER and 389 entities.
- **General speech alone.** Without the accented set, training on 5,895 public corrections
  gave 6.047% raw macro U-WER. One tenth the learning rate and a stronger replay gave 5.597%.
  Fused at 0.2 / 0 / 1 they scored 5.608% and 5.383%, against 5.364% for stock, with 15, 7
  and 6 new multiword deletions respectively against native Granite.
- **Developer prose alone.** Training on the same 9,021 developer clips with and without W7's
  26 projection rows isolates their effect. On the common-term cohort with the same decoder,
  misses fell from stock's 135 to 123 without the extra rows and 89 with them. With those rows
  only one of eight cohorts was below 5% rendered U-WER. General macro U-WER rose to 5.788%,
  with 11 new multiword deletions and four new forbidden forms on the controls.
- **Native posteriors.** Greedy reconstruction matched the earlier native outputs on all
  3,337 open recordings for each upper half and the separate intermediate readout. Python
  search over those Metal scores, with spelling only where W5 switched, gave 3.28% and
  392 entities on `dev` and 5.363% on general speech. Giving the intermediate prediction
  15% of each clipped log-probability difference gave 3.33%, 390 and 5.366%. Neither arm
  avoided new multiword deletions or met the eight-cohort goal. These are not native timings.

## AgentBench W11: keeping alternative spellings through pauses — 2026-12-21

**No new confirmation.** The extra language-model score helped some words but did not
reliably recover more complete values. The general search still lost words.
[Measurements and settings](../benchmarks/results/20261221-agentbench-w11-search.json) ·
[W10 baseline](#agentbench-w10-decoder-transfer-checks--2026-12-20) ·
[Model contract](asr.md#model-contract-and-vendor-rules).

- On the 91 open VoiceCodeBench recordings the four-run mean with the W10 spelling
  penalty and stock evidence made 348 errors and recovered 393 of 440 values. Adding a
  prior over the last five spoken word classes gave 350 and 392 in speaker-held rotations.
- Retaining local alternatives through pauses exposed 405 recoverable values **with an
  oracle**, not in a recognizer. An offline [SmolLM2-135M](https://huggingface.co/HuggingFaceTB/SmolLM2-135M/tree/93efa2f097d58c2a74874c7e644dbc9b0cee75a2)
  scored those paths with left and right context without generating words. Scoring the
  spoken text, its W5 rendering or both yielded 345 errors and 392 recoveries after
  selection on the other speaker groups. No fixed setting exceeded 394. The extra model
  would exceed the size budget alongside the switched file and original decoder.
- On the stock native posteriors, rejecting any path that deleted a word of the greedy
  transcript reduced new multiword deletion hazards from six to one. The gate compares
  against **reference** spans, so even a substitution can expose a longer deletion.
  Selecting the contextual score and guards on other general clusters gave 5.430% raw
  macro U-WER and one new hazard. The lowest observed rate without a new hazard was
  5.466%, short of a 0.10-point gain over 5.554%. These are Python searches, not native
  timings. No technical cohort or sealed recording selected a setting.

## AgentBench W11: fictional workspace context — 2026-12-21

**Reject filename bias on these controls.** A list of existing files can silently turn
a request for a new file into a request for an existing one.
[Sandbox results](../benchmarks/results/20261221-agentbench-w11-sandbox.json) ·
[Fictional tasks](#w11-delegation-in-a-sandbox) · [Model contract](asr.md#model-contract-and-vendor-rules).

This is a separate synthetic test, not a first-use score. The ten fictional training
projects supplied five paths each. Three requests per path and two sets of controls made
450 recordings from 271 synthetic voices. No real workspace was read. The controls include
similarly spelled paths deliberately missing from the list; they do not estimate how often
those occur in use.

With the four-run mean, spelling prior and a literal matcher, 84 of 150 indexed paths were
exact. Crediting a complete spoken path by two nats in the acoustic search raised this to
89, but added six wrong existing paths on the missing-file controls. Five nats gave 92
exact and ten new wrong paths. The entire 50-file list did as well as the correct project.
On the stock checkpoint, allowing one character of mismatch in lookup also added wrong
paths. Neither result warrants changing recognition, vocabulary or workspace access.

## AgentBench W11: quality of public training labels — 2026-12-21

**Keep the recordings, not their captions as targets.** On 1,563 eligible development
clips, four independent decoding runs differed from the captions by 12.31% to 14.93%
of the 28,002 normalized caption words. These are disagreements, not measured error rates.
[Inputs and counts](../benchmarks/results/20261221-agentbench-w11-labels.json) ·
[Paired controls](#w11-paired-supervision) · [Sources](#w11-fosdem-developer-speech).

- Of the first 24 training talks, 21 passed session review. Of their 3,051 clips,
  2,656 passed the rate, overlap and teacher checks. Two independent recognizers supported
  changes to Granite on 1,142 of those clips. The first 2,176 in presenter rotation
  supply 4.47 hours before pairing. None shares audio or an ID with the held-out manifests.
- On the nine other talks, Cohere and Parakeet agreed on the complete normalized words
  of 800 clips. Granite differed there by 470 edits in 14,016 words. Qwen supplied a
  separate reading of all 1,563 clips; Granite differed by 1,946 edits in 28,055 words.
  Agreement selects easier audio. Catalogue token counts measure possible terminology
  density, not correctness or the number of human-verified names.
- On the unrelated 6,000 general training clips, requiring all three challengers to
  agree on a change still raised disagreement with the provider from 7,367 to 7,570
  edits. Requiring two plus a provider correction lowered it to 6,534. Those corrections
  use the very labels they are measured against. Only transfer to other speech can
  establish a recognition benefit.

## AgentBench W11: spelling from the middle of the encoder — 2026-12-21

**No readout passed.** Reopening the search at pauses made 411 of 440 values
reachable one at a time. No fixed choice among the tested readouts recovered more
than 394. The gate requires 397 with at most 352 word errors, both at one fixed
setting and with selection on other speakers.
[Settings and counts](../benchmarks/results/20261221-agentbench-w11-readouts.json) ·
[Earlier search](#agentbench-w11-keeping-alternative-spellings-through-pauses--2026-12-21) ·
[Model contract](asr.md#model-contract-and-vendor-rules).

Four small CTC heads read the same frozen input to block 8. Each scored only
alternatives already proposed by the recognizer. The development and general
columns use **different** searches. Both report three rotations, choosing settings
on the other two groups of speakers or recording clusters. These are open data.

| Readout | Training clips | `dev` word errors | Recovered of 440 | General raw macro U-WER | New multiword deletions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Letters and digits, W8 mix | 32,879 | 340 | 392 | 5.455% | 1 |
| Letters and digits, human speech | 32,879 | 345 | 392 | 5.431% | 1 |
| Wordpieces, combined speech | 59,864 | 344 | 390 | 5.464% | 1 |
| Word events, combined speech | 59,856 | 346 | 394 | 5.430% | 3 |

- Matching clip counts did not match hours. The human mix supplied 60.90 hours.
  The combined mix supplied 158.85 hours after removing 5,895 overlaps and one
  unalignable target. Eight more targets did not fit the word-event frame rate.
- The human character head reached 5.276% without a deletion guard, but added five
  multiword deletions against shipping Granite. Its best setting without a new
  deletion gave 5.464%. The separate event detector chose the specialist early on
  only 89 of 91 `dev` recordings and one of 1,880 general recordings.
- The wider search admitted 5,889 alternatives. Selecting among compact readouts
  on the other speakers gave 3.12% and 391 recoveries. Adding the over-budget
  language model gave 3.00% and 393. Neither is a result on all 300 recordings.

## AgentBench W11: transferring technical words across talks — 2026-12-21

**Reject the word bonus.** It reduced misses but increased unsupported words.
The [paired counts by talk](../benchmarks/results/20261221-agentbench-w11-terms.json)
measure disagreement with other recognizers, not human accuracy.
[Public speech](#w11-fosdem-developer-speech) · [Model contract](asr.md#model-contract-and-vendor-rules).

The candidate list contained 4,608 words from W1, W2 and the 88 eligible training
talks. Neither evaluation titles nor repository hints entered the search. The
decoder credited a completed word by 1.5 nats. The score counts occurrences of
nonordinary W1 words, including words outside the candidate list.

| Stock Granite on nine other talks | Proxy words | Word edits | Term opportunities | Missed | Unsupported |
| --- | ---: | ---: | ---: | ---: | ---: |
| Routes beam, Qwen reading | 28,055 | 1,882 | 886 | 90 | 60 |
| With bonus, Qwen reading | 28,055 | 1,876 | 886 | 80 | 81 |
| Routes beam, two recognizers agree | 14,016 | 452 | 432 | 19 | 13 |
| With bonus, two recognizers agree | 14,016 | 440 | 432 | 16 | 14 |

Against Qwen the bonus reduced misses on six talks, but added unsupported words
on seven. With the software specialist, misses fell from 102 to 70 and unsupported
words rose from 76 to 110. Both comparisons use the same beam without the bonus
as the control. No first-use or qualification data selected the list.

## AgentBench W11: adapting or compressing the specialist — 2026-12-21

**Keep the four-run mean for development.** Neither more structured dictation
nor a compressed change preserved its recognition and met the safety criteria.
[Training, paired counts and compression](../benchmarks/results/20261221-agentbench-w11-specialist.json) ·
[W10](../research/prereg/agentbench-w10.md) · [Model contract](asr.md#model-contract-and-vendor-rules).

- **Additional dictation.** One clean or noisy recording of each of 3,731 additional
  scripts supplied 20.05 hours. Both runs started at the same weights and made
  645 updates with 2,580 replay draws. With spelling and stock acoustic evidence,
  the parent made 348 errors and recovered 393 values on `dev`. Continuing with CTC
  gave 374 and 386. Including word risk gave 383 and 383. Each gained seven values
  but lost 14 and 17 respectively. Neither improved two of the three speaker groups.
- **Compression.** The separate comparison below uses spelling **without** stock
  evidence on `dev` and greedy recognition on general speech. Each rank-64 update
  took 40,606,216 bytes. Calibration used 192 structured and 192 ordinary training
  recordings. The strongest protection penalty left 1.12% of the original squared
  change in linear layer outputs on the ordinary calibration audio. That did not
  prevent new multiword deletions. The factors were folded into floating-point
  weights for recognition. These are not measurements of a native factorized engine.

| Update | `dev` word errors | Recovered of 440 | General raw macro U-WER | New multiword deletions |
| --- | ---: | ---: | ---: | ---: |
| Full four-run mean | 355 | 392 | 5.822% | 12 |
| Truncated by weight alone | 371 | 388 | 5.807% | 13 |
| Weighted by structured speech | 381 | 388 | 5.835% | 15 |
| With ordinary speech penalty 0.25 | 376 | 389 | 5.685% | 7 |
| With ordinary speech penalty 1 | 386 | 392 | 5.609% | 7 |

## AgentBench W11: agreement between acoustic readings — 2026-12-21

**Agreement did not remove the deletion risk.** The
[alternative paths and safety counts](../benchmarks/results/20261221-agentbench-w11-consensus.json)
are offline comparisons, not changes to the [model contract](asr.md#model-contract-and-vendor-rules).

- **Frame timing.** Prepending 0, 20, 40 or 60 ms of silence changed which words
  survived the beam. Averaging sequence log probabilities over all four starts
  gave 5.293% general raw macro U-WER, against 5.364% without a shift. It added
  five multiword deletions against shipping Granite. On the separate specialist
  search the same rule lost two `dev` values and added six word errors.
- **Local alternatives.** The two character heads and the extra 40 ms reading
  supplied competing word sequences. Rejecting changes that exposed a deletion
  against a longer competitor did not protect against the actual reference.
  Selection on other clusters gave 5.476% and three new multiword deletions.
  Only unchanged Granite avoided new deletions in the fixed comparisons.
- **Technical words.** Requiring both character heads to support the word bonus
  changed ten conference clips. Against the Qwen reading, misses fell from 90 to
  84 but unsupported terms rose from 60 to 63. On the two-recognizer agreement
  subset, misses fell from 19 to 17 with 13 unsupported terms either way.
  Only the unmodified beam passed the selection constraints on training talks.

## AgentBench W11: predicting the next spoken piece — 2026-12-21

**The new decoder reduced word errors but did not recover enough values.**
The [transducer study](../benchmarks/results/20261221-agentbench-w11-monotone.json)
uses the [combined training pool](#agentbench-w11-spelling-from-the-middle-of-the-encoder--2026-12-21)
and the same open paths. The [shipping recognizer](asr.md#model-contract-and-vendor-rules)
does not use this decoder.

The readout uses the last four emitted pieces to predict the next one. Unlike
CTC, it can emit the same label twice without an intervening blank. It sums over
all emission timings. Exhaustive short sequences checked both the probabilities
and gradients. The 1,857,791 parameters took 7,434,324 bytes. Training used all
59,864 clips and 14,984 updates.

| Reopened paths on `dev` | Word errors | Recovered of 440 |
| --- | ---: | ---: |
| Original winner | 348 | 393 |
| Fixed readout weight 0.05, length bonus 0.5 | 343 | 395 |
| Weight and bonus selected on other speakers | 335 | 393 |
| Same selection procedure with history disabled at scoring | 334 | 392 |

No fixed setting reached 397 recoveries. On ordinary speech the separate
cluster-held selection gave 5.453% raw macro U-WER and one new multiword
deletion. Its best fixed setting without a new deletion gave 5.484%.

## AgentBench W11: matched general speech students — 2026-12-21

**No student advanced.** None reduced general raw macro U-WER by 0.10 points
against the matched stock decoder. Every trained arm introduced multiword deletions.
[Results by corpus, uncertainty and model identities](../benchmarks/results/20261221-agentbench-w11-students.json) ·
[Training labels](#agentbench-w11-quality-of-public-training-labels--2026-12-21) ·
[Model contract](asr.md#model-contract-and-vendor-rules).

All six runs used the same 6,000 recordings (16.54 hours), 6,112 draws from the
separate replay pool and 1,528 optimizer steps. They trained blocks 12–15 for two
epochs on CUDA, with peak learning rate 0.000003 and replay weight 0.8. The fused
search used the routes model at 0.2 / 0 / 1 and beam 16. Both deletion columns
compare to shipping Granite. The averages exclude the 80 synthetic controls.

| Training labels | Greedy U-WER | New deletions | Fused U-WER | New deletions |
| --- | ---: | ---: | ---: | ---: |
| Stock checkpoint, no training | 5.537% | 0 | 5.364% | 6 |
| Stock transcripts | 5.540% | 3 | 5.357% | 6 |
| Provider corrections | 5.616% | 2 | 5.375% | 8 |
| All three independent recognizers agree | 5.538% | 4 | 5.407% | 7 |
| Two agree with a provider correction | 5.572% | 3 | 5.378% | 6 |
| Provider corrections and word risk | 5.592% | 4 | 5.388% | 8 |
| Two plus provider and word risk | 5.562% | 3 | 5.370% | 6 |

With the same labels, adding word risk lowered greedy U-WER by 0.024 and
0.010 points respectively. At most three of nine corpora improved in any
fused comparison with stock. These single-seed comparisons do not support
increasing the training volume for either objective.

## AgentBench W11: learning from competing paths — 2026-12-21

**Reject both objectives.** A better choice between two transcripts did not
give a better recognizer when all tokens competed.
[Pair counts and open results](../benchmarks/results/20261221-agentbench-w11-preference.json) ·
[Model contract](asr.md#model-contract-and-vendor-rules).

On W6 replay speech with provider labels, 4,682 training clips yielded 3,594
pairs. Another 1,294 clips from separate speaker or recording groups yielded
959 check pairs. A clip could supply two pairs. The small heads changed only
the input to the final projection. Each trained for six epochs on the same
pairs and took 524,776 bytes.

| Objective | Net edits saved on check pairs | General greedy U-WER | New deletions | Fused U-WER | New deletions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Stock, no updates | 0 | 5.537% | 0 | 5.364% | 6 |
| Prefer the lower-error path | 38 | 5.774% | 12 | 5.491% | 11 |
| Minimize expected edits on the pair | 25 | 11.860% | 64 | 8.327% | 58 |

General speech used the full 16,384-token projection. An additional diagnostic
fit two weights on the check pairs and limited the resulting score changes to
existing stock paths. With guard selection on other clusters it gave 5.442%
and one new multiword deletion. No result justified a larger training run.

## AgentBench W11: transfer to public developer requests — 2026-12-21

**Reject the fused switch on these checks.** It made more errors on developer
requests and produced text on one additional nonspeech clip.
[Frozen settings and counts](../benchmarks/results/20261221-agentbench-w11-public.json) ·
[Sources and scoring](#w11-two-public-dictation-checks) · [Model contract](asr.md#model-contract-and-vendor-rules).

Both branches used W10's switched file. The stock and specialist beams used
the routes model at 0.2 / 0 / 1 and 0.3 / 1 / 1.5 respectively, with spelling
only on the specialist. The W5 decision selected the specialist twice on the
developer requests and 11 times on quiet speech. No settings were selected here.

| Speech | Recordings | Stock greedy raw U-WER | Fused switch raw U-WER | New multiword deletions |
| --- | ---: | ---: | ---: | ---: |
| Developer requests | 160 | 5.18% | 5.36% | 0 |
| Quiet dictation | 73 | 6.89% | 6.67% | 2 |
| Fan noise | 17 | 5.64% | 5.27% | 0 |
| Whispered | 16 | 13.89% | 14.43% | 10 |

On developer requests the stock beam alone made 115 edits in 2,315 words
(4.97%). It preserved 85 complete normalized requests, against 82 for greedy
and 84 for the fused switch. On quiet speech the fused switch improved that
count from three to four. The quiet, fan and whisper sets contain different
mixes of scripts. Do not compare their rates as a controlled noise experiment.

## AgentBench W11: choosing the upper blocks before decoding twice — 2026-12-21

**The decisions transferred; the timing did not.** All three training seeds
kept 91 of 91 specialist decisions on `dev`, with only two second passes.
The [route and native measurements](../benchmarks/results/20261221-agentbench-w11-routing.json)
do not qualify a change to the [engine](asr.md#model-contract-and-vendor-rules).

The simulation combined the W10 intermediate cues, a discrete reading of
spoken events and a classifier using their probabilities. Three positive
signals chose the specialist directly. Two deferred to the existing W5 switch
on stock text. Fewer chose stock. Each training seed selected the specialist
on zero or one general recording and lost no first-use hits.

The first seed also ran on the native switched file. A separate probe stopped
the Metal graph after eight blocks and ran the event readout with Accelerate.
The host applied the rule and started the chosen upper graph. A second version
skipped the event readout when neither the intermediate cue nor W5 allowed a
switch. It needed the readout on only 184 of 3,337 open recordings. Both versions
made identical decisions and produced identical transcripts. Five transcripts
differed from the earlier native branch selected in the simulation.

| Raw engine p95 on 513 warm short recordings | Stock | Split graph | Ratio |
| --- | ---: | ---: | ---: |
| Read events first, stock measured first | 21.67 ms | 24.09 ms | 1.112 |
| Read events first, stock measured last | 21.31 ms | 24.92 ms | 1.169 |
| Defer events, stock measured first | 21.52 ms | 24.01 ms | 1.116 |
| Defer events, stock measured last | 20.88 ms | 23.78 ms | 1.139 |

These times include the host decision but exclude the factory text stages.
Every ratio exceeded 1.10. A separate factory replay found no new forbidden
form, first-use loss or nonspeech output. General raw macro U-WER was 5.551%,
with no new multiword deletion. The paired benefit gate failed and the
non-inferiority reading held. Only one technical cohort was below 5% rendered
U-WER. Whether two upper halves count as one resident recognizer remains open.

## AgentBench W11: separating values from surrounding prose — 2026-12-21

**Fewer word errors did not imply more complete instructions.**
The [comparisons](../benchmarks/results/20261221-agentbench-w11-spans.json)
hold the [reopened acoustic paths](#agentbench-w11-spelling-from-the-middle-of-the-encoder--2026-12-21)
fixed. No language model generated text. These are not measurements of the
[shipping recognizer](asr.md#model-contract-and-vendor-rules).

The detector learned to distinguish value spans from prose on 5,871 generated
scripts using nearby word classes and spoken cues. On 972 other generated
scripts it detected 36,573 of 37,789 units inside values with 652 false alarms.
Those are synthetic labels, not estimates of accuracy on human speech.

| Selection on other `dev` speakers | Word errors | Leaderboard WER | Recovered of 440 | All values recovered, of 91 recordings |
| --- | ---: | ---: | ---: | ---: |
| Compact transducer and span detector | 332 | 3.00% | 393 | 53 |
| With [SmolLM2-135M](https://huggingface.co/HuggingFaceTB/SmolLM2-135M/tree/93efa2f097d58c2a74874c7e644dbc9b0cee75a2) | 327 | 2.95% | 393 | 54 |
| With [SmolLM2-1.7B](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B/tree/effd688a12921b4cc83e3312b6feb579f70f9c71) | 325 | 2.94% | 394 | 54 |

Neither added model fits alongside the switched file and the original search
files in the measured formats. On separate general speech, replacing part of
the 4-gram score or adding a long-context score gave 5.390% and 5.407% for the
two model sizes after cluster selection. The smaller model added one multiword
deletion and the larger added none. Neither reached the 5.25% research screen.

## AgentBench W11: quality of the full conference pool — 2026-12-21

**The larger archive supplies little new terminology per recording.**
The [source audit](../benchmarks/results/20261221-agentbench-w11-supply.json)
applies the [pilot filters](#w11-paired-supervision) to all eligible training
talks. It does not evaluate a student or add recordings to training.
[Model contract](asr.md#model-contract-and-vendor-rules).

| Training talks | Clips | Admitted | Changed labels | Shared catalogue words | Shared words absent from Granite |
| --- | ---: | ---: | ---: | ---: | ---: |
| First 21 presenters | 3,051 | 2,656 | 1,142 | 1,801 | 82 |
| Other 67 presenters | 10,092 | 9,023 | 3,618 | 5,460 | 272 |

The last two columns count distinct words per clip that Cohere and Parakeet
both transcribed, before filtering. Across all clips, 354 of 7,261 such
occurrences were absent from Granite. Another 264 appeared only in Granite.
Neither difference identifies the correct word. The 11,679 clips admitted
by the filters represent 23.65 hours. There were 16 text-overlap exclusions.

## AgentBench W11: combining independent acoustic scores — 2026-12-21

**The gains on synthetic voices did not transfer to human speech.**
The [calibration study](../benchmarks/results/20261221-agentbench-w11-corroboration.json)
kept the four-run beam and all three auxiliary recognizers fixed. It used
the beam score, two character scores, a label-history score, length changes
and their interactions with the estimated probability of a value. None of
the recognizers had trained on these 3,731 additional synthetic recordings.
[Model contract](asr.md#model-contract-and-vendor-rules).

Fit on 50,156 alternatives from 2,849 recordings. On another 882 recordings
from 149 synthetic voices, select the rule that minimizes word errors plus
three times missed values. The selected rule reduced errors from 1,250 to
1,205 and misses from 462 to 431.

| Human development speech | Word errors / 11,072 | Values recovered / 440 |
| --- | ---: | ---: |
| Original beam | 348 | 393 |
| Rule selected on synthetic speech | 353 | 393 |
| Selection on the other speaker groups | 346 | 394 |

The fixed rule gained two values in one speaker group and lost two in
another. No setting reached 397. Do not advance to confirmation.

## AgentBench W11: limits of teacher-guided search — 2026-12-21

**Even direct access to other recognizers did not provide a safe training
target.** This [diagnostic](../benchmarks/results/20261221-agentbench-w11-teacher-limit.json)
used three or eight recognizers on each December recording. Neither fits
the [deployment contract](asr.md#model-contract-and-vendor-rules).
These results do not authorize a new general draw.

Align the complete native Granite beam winner to its frame scores. At pauses,
reopen a local beam of width 16 with the original left context and score the
next eight tokens of the continuation. This produced 61,816 alternatives
with different normalized words. Prefer changes that reduce the distance to
the teachers' word vote. The veto rejects a result if any teacher's reading
indicates a new multiword deletion relative to stock.

| Output | General macro U-WER | New deletion spans |
| --- | ---: | ---: |
| Original beam | 5.3547% | 6 |
| Three teachers selecting local paths | 4.9959% | 5 |
| Three with veto | 5.0120% | 4 |
| Eight teachers selecting local paths | 4.9963% | 9 |
| Eight with veto | 5.0138% | 2 |

No selection met the 4.90% research threshold with zero new deletion spans.
The threshold allows for some loss when a smaller model learns the selections.
The macro excludes 80 synthetic controls. The deletion check includes them.

## AgentBench W11: combining different tokenizations — 2026-12-21

**Combining paths for one spelling lost two developer values.** The
[spelling study](../benchmarks/results/20261221-agentbench-w11-spellmass.json)
keeps the existing beam's text choices. It sums the probabilities of all
alignments of the same spelling in the 24 stored labels per frame. This
includes tokenizations that the beam discarded. The primary comparison
ignores case, spaces and sentence punctuation when grouping spellings.
It does not change the [shipping recognizer](asr.md#model-contract-and-vendor-rules).

On development speech, the primary rule gave 356 errors and 391 complete
values. The original beam gave 348 and 393. All three speaker rotations
selected the original beam. On general speech the corresponding unguarded
comparison gave 5.3405% versus 5.3547% macro U-WER. Three new multiword
deletions remained. Selection on other groups gave 5.4195% and three new
deletions. Neither result met the research thresholds.

## AgentBench W11: pronunciation evidence at two depths — 2026-12-21

**Neither depth recovered 397 values.** The
[pronunciation study](../benchmarks/results/20261221-agentbench-w11-phones.json)
trained two equal-sized readouts on the same 38,788 recordings (130.63 hours).
It used [CMUdict](https://github.com/cmusphinx/cmudict/tree/74790861f652b15e4ac49015a90074ad62a27690)
without stress, with word boundaries and a letter fallback. Keep its licence
with the dictionary. No pronunciation was supplied to the
[shipping recognizer](asr.md#model-contract-and-vendor-rules).

Select on other speakers for development speech and other clusters for
general speech. Each of the general comparisons added one multiword deletion.

| Input to the readout | Word errors / 11,072 | Values / 440 | General macro U-WER |
| --- | ---: | ---: | ---: |
| Before block 4 | 345 | 394 | 5.4657% |
| Before block 8 | 347 | 393 | 5.4797% |
| Mean of the two log probabilities | 343 | 394 | 5.4614% |

Even the best fixed choice for each input recovered only 395 values.
The lowest unguarded general result was 5.2910%, with six new deletions.
The development and general comparisons used separate searches.

## AgentBench W11: isolated readings by 69 response groups — 2026-12-21

**Early switching improved complete digit strings but not spelling.**
The [paired study](../benchmarks/results/20261221-agentbench-w11-isolated.json)
used [randomized prompts](#w11-isolated-spelling-and-digits).
One of 70 response groups assigned the same audio to both tasks.
Neither assignment was scored. The remaining 138 recordings received no
text hints. The [shipping recognizer](asr.md#model-contract-and-vendor-rules)
did not change.

| Greedy recognition | Complete digit strings / 69 | Complete spellings / 69 | Both correct / 69 |
| --- | ---: | ---: | ---: |
| Stock | 54 | 46 | 36 |
| Specialist | 61 | 46 | 42 |
| Late switch | 58 | 45 | 38 |
| Early switch with fallback | 59 | 45 | 39 |

Compared with stock, early switching gained five digit strings and lost
none. It gained two spellings and lost three. It preserved every reading
the late switch got right. The requirement for gains over stock on both
tasks failed. These isolated values do not measure complete instructions.

## AgentBench W11: matched conference training — 2026-12-21

**Real speech reduced disagreement more than synthesized readings of the
same text. It failed the transfer and deletion requirements.** The
[paired study](../benchmarks/results/20261221-agentbench-w11-conference.json)
used [weak supervision](#w11-paired-supervision) from 21 training talks
and tested on nine other talks. These counts describe disagreement with
other recognizers, not human word errors. The
[shipping model](asr.md#model-contract-and-vendor-rules) did not change.

| Training source | Clips | Hours | Edits against Qwen / 28,055 | Edits on agreement subset / 14,016 | General macro U-WER | New deletion spans |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Stock CUDA | 0 | 0 | 1,946 | 470 | 5.5373% | 0 |
| Real | 512 | 1.06 | 1,759 | 374 | 5.5657% | 5 |
| Synthetic | 512 | 0.80 | 1,815 | 415 | 5.6235% | 5 |
| Real | 2,048 | 4.20 | 1,704 | 359 | 5.6069% | 10 |
| Synthetic | 2,048 | 3.18 | 1,785 | 403 | 5.6103% | 6 |
| Mixed | 2,048 | 3.70 | 1,715 | 375 | 5.6478% | 5 |

Qwen did not supply training labels. On all 1,563 eligible clips, the real
arms reduced disagreement against Qwen by 3.09% and 4.54% relative to the
matched synthetic arms. Both missed 5%. On the 800 clips where Cohere and
Parakeet agreed, reductions were 9.88% and 10.92%. Both recognizers also
supplied training labels on other talks. All four paired 95% intervals
favored real speech when resampling the nine talks.

The smaller comparison used 128 optimizer steps and 512 replay draws per
arm. The larger one used 512 steps and 2,048 draws. Both used seed 20261221.
The targets and their order matched, but duration determined batch membership.
The mixed arm used 1,030 real recordings. All five students added multiword
deletions against native stock. Do not expand this recipe.

## AgentBench W11: terminology from the current recording — 2026-12-21

**Words in the same recording did not reliably identify the right technical
term.** The [context study](../benchmarks/results/20261221-agentbench-w11-topic.json)
counted word associations in public documentation and training captions.
Only words in the first recognition pass could support a term in the next
pass. No notes, session history or workspace supplied hints.
[Model contract](asr.md#model-contract-and-vendor-rules).

| Selection on nine other talks | Misses against Qwen / 886 | Unsupported against Qwen | Misses on agreement subset / 432 | Unsupported on agreement subset |
| --- | ---: | ---: | ---: | ---: |
| Original beam | 90 | 60 | 19 | 13 |
| Unconditional term preference | 80 | 81 | 16 | 14 |
| Strongest supporting word | 82 | 69 | 16 | 15 |
| Second strongest supporting word | 85 | 66 | 16 | 14 |

These are machine comparisons, not verified references. The median recording
supported 2,032 possible terms with one cue and 1,518 with two. Both settings
introduced extra unsupported terms, as did their higher-weight controls.

## AgentBench W11: learning from simultaneous microphones — 2026-12-21

**Every model increased word errors on distant speech.** The
[channel comparison](../benchmarks/results/20261221-agentbench-w11-channels.json)
trained on 3,232 [matched AMI pairs](#w11-matched-ami-microphones) with no
text labels or replay. It asked each model to match the headset's acoustic
features on distant audio and leave them unchanged on headset audio.
Recognition received one microphone at a time. The
[shipping recognizer](asr.md#model-contract-and-vendor-rules) did not change.

| Correction | Distant errors / 26,266 | Headset errors / 26,266 | General macro U-WER | New deletion spans |
| --- | ---: | ---: | ---: | ---: |
| None | 2,282 | 1,380 | 5.5373% | 0 |
| Recording statistics before block 4 | 2,709 | 1,371 | 5.5107% | 1 |
| Three frames before block 4 | 2,821 | 1,378 | 5.4942% | 2 |
| Recording statistics before block 8 | 2,430 | 1,383 | 5.5910% | 1 |
| Three frames before block 8 | 2,373 | 1,382 | 5.5775% | 2 |

Both microphone columns use the same 1,768 utterances from six other
meetings. Those meetings share participants. The general comparisons
use matched floating-point recognition. Each paired 95% interval includes
zero change. All four models added deletions against native stock.

## AgentBench W11: detecting wrong words and incomplete fields — 2026-12-21

**Better error detection did not preserve more values.** Both studies
selected only existing acoustic paths. Neither generated words or changed
the [shipping recognizer](asr.md#model-contract-and-vendor-rules).

The [whole-field study](../benchmarks/results/20261221-agentbench-w11-fields.json)
learned 888 patterns of letters, digits, operators and other word classes
from 9,995 independent synthetic scripts. The primary rule reduced misses
from 462 to 455 on 882 synthetic recordings. On human development speech
it recovered 392 values, one fewer than the original beam. All three
speaker rotations retained the original beam.

The [error detector study](../benchmarks/results/20261221-agentbench-w11-detector.json)
compared Google's [ELECTRA small discriminator](https://huggingface.co/google/electra-small-discriminator/tree/fa8239aadc095e9164941d05878b98afe9b953c3)
before and after learning from actual recognition errors, following
[Futami et al.](https://arxiv.org/abs/2110.01857). The fit used alternatives
from 12,167 human and 2,849 synthetic recordings. On separate human training
groups, average precision for erroneous tokens increased from 0.146 to 0.425.
Omitted words have no token to classify.

| Selection on other groups | Word errors / 11,072 | Values / 440 | General macro U-WER |
| --- | ---: | ---: | ---: |
| Original discriminator | 347 | 393 | 5.4509% |
| Adapted discriminator | 342 | 391 | 5.4534% |

Each general comparison added one multiword deletion. Neither detector
met the development or general requirements. No confirmation followed.

## AgentBench W11: independent readings of additional training speech — 2026-12-21

**Few provider corrections had independent support.** In the
[training audit](../benchmarks/results/20261221-agentbench-w11-training-quality.json),
Granite and Parakeet agreed against the provider on 2,750 recordings.
Parakeet agreed with the provider against Granite on 506, accounting for
718 possible word edits. These are whole normalized readings, not verified
corrections or evaluation WER. Parakeet returned 123 empty normalized readings.

| Training source | Recordings | Granite disagreement | Parakeet disagreement | Provider changes supported by Parakeet |
| --- | ---: | ---: | ---: | ---: |
| AMI headset | 4,018 | 4.29% | 10.63% | 94 |
| AMI distant | 5,000 | 9.40% | 20.89% | 112 |
| People's Speech | 5,000 | 10.53% | 11.54% | 151 |
| VoxPopuli | 5,000 | 3.89% | 5.06% | 149 |

Use the named speaker or, when unknown, the recording to check for earlier
exposure in the W5 pool. Of the 506 changes, only 202 came from new groups:
one for each AMI microphone, 141 for People's Speech and 59 for VoxPopuli.
The [source record](#w11-additional-conversational-training-speech) covers
different segments, not necessarily different speakers.

## AgentBench W11: teaching recognition from a second microphone — 2026-12-21

**Cleaner speech helped the teacher but not the student.** On the same 5,000
training intervals, stock Granite made 3,281 edits against the provider on
headset audio versus 6,480 on distant audio. The headset improved 1,710
readings and worsened 371.

The [posterior study](../benchmarks/results/20261221-agentbench-w11-posterior.json)
kept the [microphone split](#w11-matched-ami-microphones) and matched
probabilities over all 16,384 labels. One rule kept only frames within two
steps of a nonblank teacher prediction, following
[Hilmes et al.](https://www.isca-archive.org/interspeech_2025/hilmes25_interspeech.html).
Another also combined those probabilities in groups of three frames before
comparison. Neither used the headset at recognition time.

| Training target | Distant errors / 26,266 | Headset errors / 26,266 | General macro U-WER | New deletion spans |
| --- | ---: | ---: | ---: | ---: |
| Stock control | 2,282 | 1,380 | 5.5373% | 0 |
| All frames | 2,451 | 1,449 | 6.2271% | 22 |
| Near nonblank predictions | 2,463 | 1,476 | 6.2867% | 18 |
| Near nonblank predictions, grouped | 2,463 | 1,420 | 5.7031% | 4 |

Reject all three. No change to the [shipping model](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: emission counts and independent timing — 2026-12-21

**Neither recognizing the expected number of characters nor allowing
different emission times improved complete values.** The
[count calibration](../benchmarks/results/20261221-agentbench-w11-moments.json)
fit two or 24 coefficients on independent training groups. It compared
expected counts of letters, digits and word starts with the training text
without requiring a label on each audio frame. The larger fit reduced
word errors on 882 synthetic checks from 1,618 to 1,556. On human
development speech it lost two values. On general speech the matched beam
rose from 5.3547% to 5.4529% macro U-WER and added four deletion spans
against native stock.

The [independent timing study](../benchmarks/results/20261221-agentbench-w11-joint.json)
compared 170,208 complete token sequences in 1,773 regions. Stock and
specialist predictions could support the same sequence at different times.
Combining their log probabilities gained three values but lost 30, for
366 of 440. Averaging the probabilities gave 392. Both studies selected
the original beam on all three speaker rotations. No confirmation or
[shipping model](asr.md#model-contract-and-vendor-rules) change followed.

## AgentBench W11: matched speech across three training seeds — 2026-12-21

**Real speech reduced overall disagreement, but synthetic speech missed
fewer technical terms against Qwen.** The
[replication](../benchmarks/results/20261221-agentbench-w11-conference-replication.json)
kept the [original pairs](#agentbench-w11-matched-conference-training--2026-12-21)
and repeated both sizes with seeds 20261222 and 20261223. Repeated seeds
do not add independent speakers. Both references are machine readings.

| Training source | Clips | Qwen edits across seeds | Missed catalogue terms / 886 | Internal word deletions |
| --- | ---: | ---: | ---: | ---: |
| Real | 512 | 1,742–1,759 | 98–102 | 388–407 |
| Synthetic | 512 | 1,815–1,852 | 90–96 | 489–520 |
| Real | 2,048 | 1,704–1,734 | 100–106 | 342–374 |
| Synthetic | 2,048 | 1,783–1,804 | 92–94 | 425–443 |

Real speech reduced internal deletions in all six matched comparisons.
The count excludes deletion runs at either end of the reference. The 5%
relative improvement over synthetic speech held in one comparison against
Qwen and all six on the agreement subset. All 12 paired models added new
multiword deletions on general speech. The original decision stands.
[Model contract](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: selecting a branch after the full stock pass — 2026-12-21

**The intact graph met both short raw-engine timing limits.** The
[native probe](../benchmarks/results/20261221-agentbench-w11-unsplit.json)
kept the [earlier selection rule](#agentbench-w11-choosing-the-upper-blocks-before-decoding-twice--2026-12-21)
but finished stock recognition before deciding whether to run the alternate
upper blocks. It matched the previous decisions, stock text and expected
text of the selected branch on all 3,337 open recordings. The split graph
had differed from the selected branch on five.

| Short raw-engine p95, 513 warm samples | Stock | Intact graph | Ratio |
| --- | ---: | ---: | ---: |
| Stock first | 21.30 ms | 22.45 ms | 1.054 |
| Stock last | 21.61 ms | 22.39 ms | 1.036 |

No short recording selected the specialist. Forcing all short recordings
to switch gave 35.21 ms p95. Every one of the 108 actual switches required
a second pass through the upper blocks. On the 91 longer development
recordings, all switched. Their single comparison gave 123.04 ms p95
versus 72.35 ms for stock.

These are not W6 timings. The factory stages ran separately. No first-use
hit was lost. No new forbidden form, nonspeech output or multiword deletion
appeared. Raw general macro U-WER was 5.5513%. The general benefit gate
failed and the non-inferiority reading held. Only one technical cohort
was below 5% rendered U-WER. No change to the
[shipping engine](asr.md#model-contract-and-vendor-rules) follows.

## AgentBench W11: matching words and training on whole values — 2026-12-21

**The whole-word model recovered 395 values at its fixed setting.**
The [word study](../benchmarks/results/20261221-agentbench-w11-word-match.json)
compared the sound of each word with a vector calculated from its spelling,
inspired by [Jeon](https://arxiv.org/abs/2306.11473). It trained on 1,378,405
word occurrences in 59,864 recordings. The fixed setting gave 341 word
errors. Speaker rotations gave 347 errors and 393 of 440 values. Selection
on other general groups gave 5.4044% macro U-WER and one new deletion span.

A separate [training comparison](../benchmarks/results/20261221-agentbench-w11-regional.json)
used 10,725 regions with 50,156 alternatives from independent synthetic
speech. It taught the specialist to prefer fewer word errors, with or
without an extra cost for each lost value. Both models then decoded with
the full vocabulary, not the training lists.

| Objective | Missed synthetic values / 1,537 | Synthetic recordings with all values / 882 | Human word errors / 11,072 | Human values / 440 |
| --- | ---: | ---: | ---: | ---: |
| Unchanged specialist | 462 | 462 | 348 | 393 |
| Words | 435 | 487 | 349 | 393 |
| Words and complete values | 426 | 496 | 351 | 393 |

Each update gained one human value and lost another. Neither justified
confirmation or a [model change](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: learning from natural speech alternatives — 2026-12-21

**The improvement was concentrated in People's Speech.** The
[natural speech experiment](../benchmarks/results/20261221-agentbench-w11-real-lists.json)
trained on 994,961 alternatives in 82,850 regions of 12,167 recordings.
One model learned the provider's preferences. The other required Parakeet
to agree on the direction of each change. Both used the same schedule
and tested with the full vocabulary.

| Fused recognition | Errors on 3,103 training checks | Of those, People's Speech | General macro U-WER | New deletion spans |
| --- | ---: | ---: | ---: | ---: |
| Stock | 4,509 | 3,065 | 5.3643% | 6 |
| Provider | 4,275 | 2,819 | 5.4209% | 9 |
| Provider with independent support | 4,342 | 2,886 | 5.3707% | 6 |

Across the other three training sources combined, each model added 12
errors. The checks used different speaker or recording groups from the
fit and excluded high initial disagreement. They do not replace the
[independent draw](#w11-general-confirmation-inventory). All greedy and
fused comparisons failed the improvement and safety requirements.
[Model contract](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: when to keep the original reading — 2026-12-21

**The fixed safety rule helped, but selection on other groups failed.**
The [abstention study](../benchmarks/results/20261221-agentbench-w11-abstention.json)
first required agreement across six readings of the same audio. Even
unanimity left a new deletion. A substitution shifted an existing
two-word deletion by one reference position. The original gate still
counts it, even though word edit distance improved.

A separate predictor learned from 13,221 training recordings to flag
adjacent word errors in the original reading. On 3,375 other recordings,
it flagged 790 and found 528 of 900 cases. The fixed rule keeps the
original reading at a predicted probability of 0.50 or more. Otherwise it
permits the beam only without lexical deletions or digit and polarity changes.

| General speech | Macro U-WER | New deletion spans | Perfect readings gained | Perfect readings lost |
| --- | ---: | ---: | ---: | ---: |
| Native stock | 5.5538% | 0 | 0 | 0 |
| Fixed risk rule | 5.4415% | 0 | 28 | 13 |
| Selection on other groups | 5.4549% | 1 | 27 | 11 |

The last row gained 0.0989 percentage points, below the 0.10 research
requirement before rounding. This is not a confirmation result or a
change to the [shipping recognizer](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: plausible spellings inside compound names — 2026-12-21

**A language score could not recover most missing values from this search.**
The [compound study](../benchmarks/results/20261221-agentbench-w11-compounds.json)
found a single alternative that restored a missing value in 18 of 47
cases, even with the reference available for diagnosis. Only two such
alternatives were within one natural log unit of the original score.

The actual comparison used no references to choose words. It scored
whole spellings and possible pairs of component words with
[Robyn Speer's wordfreq](https://doi.org/10.5281/zenodo.7199437).
Keep the [3.1.1 release](https://pypi.org/project/wordfreq/3.1.1/)
with its data credits, including OpenSubtitles and the freely available
SUBTLEX lists by Marc Brysbaert and colleagues. No list is distributed here.

The fixed rule increased developer word errors from 348 to 350 and kept
393 of 440 values. General macro U-WER rose from 5.3547% to 5.3737%.
Both readings had six new deletion spans against native stock. All three
developer speaker groups selected the original reading. This result
does not justify a [recognizer change](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: similar sounds from earlier training speech — 2026-12-21

**Fewer errors on the accent check did not mean better general recognition.**
The [retrieval experiment](../benchmarks/results/20261221-agentbench-w11-retrieval.json)
kept 211,971 examples from uncertain frames in public training speech.
At each uncertain frame it found up to 32 similar examples with the same
two competing labels. It changed only their relative probabilities.
The table occupied 14,725,822 bytes. It used no user history.

| Three seeds, greedy recognition | Accent errors on 544 clips | Of those, EDACC | General macro U-WER | New deletion spans |
| --- | ---: | ---: | ---: | ---: |
| Matched original | 775 | 694 | 5.5373% | 0 |
| All 32,879 training recordings | 756–757 | 674–675 | 5.6219–5.6348% | 2–3 |
| Omit 3,531 EDACC recordings | 764–769 | 684–686 | 5.6073–5.6516% | 0 |
| Omit 3,531 other recordings | 755–757 | 672–674 | 5.6106–5.6381% | 2–4 |

These are repeated samples of training frames and projections, not three
new test sets. The source comparison matched recording counts, not time.
With the language model, every full table also increased general error
and introduced eight deletion spans. None qualified for a
[recognizer change](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: context across attention boundaries — 2026-12-21

**Changing which frames could attend to each other lost complete values.**
The [attention study](../benchmarks/results/20261221-agentbench-w11-attention.json)
kept the audio, frame times, weights and decoder settings fixed.
The upper layers normally start a new attention window every 128 frames.
The alternatives moved every other window by 64 frames, used overlapping
windows or placed boundaries near likely pauses.

| Window choice | Developer word errors | Values of 440 | General macro U-WER with language model | New deletion spans |
| --- | ---: | ---: | ---: | ---: |
| Unchanged | 348 | 393 | 5.3643% | 6 |
| Stagger upper layers | 357 | 389 | 5.3766% | 10 |
| Stagger from layer 1 | 364 | 386 | 5.3707% | 12 |
| Overlap | 348 | 390 | 5.3600% | 8 |
| Prefer pauses | 366 | 389 | 5.4286% | 9 |

Overlapping windows recovered four values but lost seven. Selection on
other speakers recovered 390 values. Every changed layout also added
deletion spans with greedy recognition. The
[shipping recognizer](asr.md#model-contract-and-vendor-rules) is unchanged.

## AgentBench W11: two people reading the same sentence — 2026-12-21

**Learning from a second reader increased errors on other voices.**
The [paired reading study](../benchmarks/results/20261221-agentbench-w11-readers.json)
formed 6,087 pairs from the public accent training pool. One recording
in each pair matched the provider's words under stock recognition.
The comparison used the estimated time of each token's first occurrence
in each reading. The speakers did not need to talk at the same speed.

The check used 3,980 recordings of 1,356 prompts from 84 other speakers.
Neither the speakers nor the prompts entered this fit. The pool had
already been used in earlier research.

| With the language model | Check errors on 40,046 words | Prompts correct for all readers | General macro U-WER | New deletion spans |
| --- | ---: | ---: | ---: | ---: |
| Stock | 860 | 1,009 | 5.3643% | 6 |
| Transcript only | 899 | 1,007 | 5.5376% | 7 |
| Transcript and target token | 923 | 1,002 | 5.6037% | 3 |
| Transcript and other reader's probabilities | 907 | 1,007 | 5.5791% | 3 |

OpenSLR 83 accounted for 36 of the 47 additional errors in the last
row. The same comparison without the language model added 123 errors.
No arm justified a [recognizer change](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: language evidence inside the recognizer — 2026-12-21

**No setting recovered a developer value that the original missed.**
The [feedback experiment](../benchmarks/results/20261221-agentbench-w11-feedback.json)
applied the existing language model halfway through recognition. It
compared the probabilities of the same paths with and without language
evidence. The primary setting kept the probability of a blank unchanged.
An independent calculation checked 5,460 short paths.

The fixed rule changed 13 greedy readings. General macro U-WER moved
from 5.5373% to 5.5363%. With the final language model it moved from
5.3643% to 5.3647%, with six new deletion spans in each case.
All speaker groups selected the original developer reading, with 348
word errors and 393 of 440 values. This result does not justify a
[recognizer change](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: spoken encyclopedia supply — 2026-12-21

**The English annotations did not support the proposed training sets.**
The [source audit](../benchmarks/results/20261221-agentbench-w11-encyclopedia.json)
used only the English annotations from the University of Hamburg's
[Spoken Wikipedia Corpora 2.0](https://doi.org/10.25592/uhhfdm.1875)
([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)).
No recordings were downloaded or decoded.

Of 176,259 sentences in 1,314 articles, 2,983 passed the timing, word,
length and reader checks. They contained 152 distinct matches to the
technical catalogue. With timing required only on a word and its four
neighbours, 408 spellings matched. Only 194 had at least three reader
credits. Matches do not establish technical meaning.

The annotations marked 1,843 separately timed letters in eligible
acronyms but no eligible digit strings read one digit at a time.
These are limits of the selection rule, not claims about the audio.
Source: Köhn, Stegen and Baumann, *Mining the Spoken Wikipedia for
Speech Data and Beyond*, LREC 2016.
[Corpus and schema](https://nats.gitlab.io/swc/) ·
[Alignment method](https://doi.org/10.1007/s10579-017-9410-y).

## AgentBench W11: when one word changes a value — 2026-12-21

**The paired loss reduced substitutions on synthetic speech, not errors
on developer recordings.** The [three-seed comparison](../benchmarks/results/20261221-agentbench-w11-contrasts.json)
trained on 2,531 [pairs](#w11-matched-changes-to-critical-values) from
657 voices. Each pair differed by one spoken word. The additional loss
penalized preferring the other script in either direction. Recognition
received neither script.

The check used 541 pairs from 165 other synthetic voices. The last two
columns use the same 91 human recordings in each run.

| Model | Other value heard | Neither value heard | Both readings correct / 541 | Developer errors | Values / 440 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original | 43 | 333 | 275 | 348 | 393 |
| Transcript loss | 34–35 | 286–287 | 303–305 | 365–371 | 387–390 |
| Transcript and paired loss | 26–27 | 291–296 | 307–308 | 361–363 | 388–392 |

Compared with transcript training alone, the paired loss prevented
eight or nine substitutions. It also left four to nine more readings
without either complete value. Most substitutions involved singular
and plural endings. Each paired interval for the total difference in
misses included zero. All developer speaker groups selected the original
model. No new [confirmation](../research/prereg/agentbench-w7.md) ran.

## AgentBench W11: reducing late reflections — 2026-12-21

**The signal change saved too few words on distant microphones.**
The [single-channel experiment](../benchmarks/results/20261221-agentbench-w11-delayed.json)
estimated late reflections from earlier samples in the same recording.
It used [delayed linear prediction](https://ieeexplore.ieee.org/document/5547558/)
without the headset signal, recognizer training or access to a reference.

| Subtraction | Distant errors | Headset errors | General macro U-WER | New deletion spans |
| --- | ---: | ---: | ---: | ---: |
| None | 2,282 | 1,380 | 5.5373% | 0 |
| Half | 2,275 | 1,376 | 5.5645% | 3 |
| Full | 2,277 | 1,373 | 5.5178% | 6 |

Each microphone comparison covered the same 26,266 reference words.
The six meetings share speakers. Neither setting reduced distant errors
by 5% or preserved the deletion record of the
[unchanged recognizer](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: real commands with numbers — 2026-12-21

**No alternative preserved more complete commands than stock.**
The [numerical speech study](../benchmarks/results/20261221-agentbench-w11-numeric.json)
compared the same [2,151 real commands](#w11-numerical-commands) from
95 sessions. No recording entered training. One published training
prompt matched an earlier training sentence after punctuation removal.
No waveform matched a prior exposure.

| Native recognition | Complete normalized commands | Word errors / 13,456 | Exact intent and all values | Unparsed |
| --- | ---: | ---: | ---: | ---: |
| Stock | 1,397 | 1,345 | 1,565 | 565 |
| Specialist | 1,337 | 1,547 | 1,505 | 628 |
| Late switch | 1,396 | 1,356 | 1,555 | 574 |
| Early switch | 1,395 | 1,360 | 1,565 | 566 |

The early switch selected the specialist 17 times. It gained one
complete value match and lost another. On the 240 `test-real` commands,
stock matched all values 179 times and the early switch 178 times.

An unparsed command is not necessarily a recognition error. The parser
rejected 176 stock readings whose normalized words matched. It matched
2,149 of the original labels. Two labels represented thirds at higher
precision. No command was executed. This separate check does not
replace [general confirmation](#w11-general-confirmation-inventory).

## AgentBench W11: isolated digits versus continuous numbers — 2026-12-21

**Better single-word recognition did not recover another complete number.**
The [digit study](../benchmarks/results/20261221-agentbench-w11-digit-transfer.json)
compared two readouts of the same acoustic features across three seeds.
One allowed a digit to span several frames. The other required one
frame per digit. Both used the same [real words](#w11-short-words-from-real-speakers).

| Readout | Correct single digits / 1,920 | Activations on 800 other words | Complete strings alone / 69 | Complete strings with the recognizer / 69 |
| --- | ---: | ---: | ---: | ---: |
| Multiple frames | 1,839–1,850 | 29–30 | 16–22 | 61 |
| Single frame | 1,753–1,814 | 24–32 | 3–6 | 61 |

The original recognizer already recovered 61 strings in this comparison.
Neither readout improved the 393 developer values. Limiting the change
to competition between digits preserved general recognition. Allowing
competition against other words increased general error in every run.
Neither approach justified a [model change](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: keeping distinct spellings during search — 2026-12-21

**More distinct spellings did not recover another developer value.**
The [prefix study](../benchmarks/results/20261221-agentbench-w11-prefix-groups.json)
kept up to four token sequences for each of 16 spellings before each
search cut. They shared a rank but retained separate acoustic and
language probabilities. A second rule ignored word boundaries too.

Both rules and the ordinary 64-sequence search gave 350 developer word
errors and 393 of 440 values. The original 16-sequence search gave
348 errors and the same values. General macro U-WER ranged from
5.3522% to 5.3587%. All four searches introduced six or seven deletion
spans against [native stock](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: when to join single words — 2026-12-21

**Joining words before the encoder helped the digit detector, but not
the complete recognizer.** The [sequence study](../benchmarks/results/20261221-agentbench-w11-word-streams.json)
used identical recordings, crops and training schedules in three
conditions. Each group contained words recorded by one speaker.
Only the training features were joined. No new audio was synthesized.

| Three seeds | Complete virtual strings / 291 | Complete real numbers from detector / 69 | Complete real numbers from recognizer / 69 |
| --- | ---: | ---: | ---: |
| Separate words | 148–165 | 10–17 | 61 |
| Join after two encoder layers | 185–195 | 12–18 | 61 |
| Join before the encoder | 245–256 | 35–39 | 61 |

The early grouping recovered 19 to 25 more real numbers than separate
words. It also emitted digits on 63 to 64 of the 69 letter readings.
Even with the reference, choosing one eligible change could recover
only 62 numbers. No arm improved the developer or general result.
The [recognizer](asr.md#model-contract-and-vendor-rules) is unchanged.

## AgentBench W11: scoring each prefix against the full recording — 2026-12-21

**The character score saved 14 word errors but no additional values
overall.** The [prefix comparison](../benchmarks/results/20261221-agentbench-w11-prefix-fusion.json)
scored the growing transcript before each search cut. The character
detector could place each letter anywhere in the recording, independently
of the recognizer's timing. Both models used the same lower encoder.

All three speaker rotations selected the joint character score. It saved
eight and seven word errors in two groups and added one in the third.
That gave 334 errors in 11,072 words (3.02%) and 393 of 440 values.
Two gains and two losses left 54 complete recordings. In a separate
general comparison, raw macro U-WER fell from 5.3547% to 5.2807%,
but new deletion spans rose from six to seven.

The [digit detector](#agentbench-w11-when-to-join-single-words--2026-12-21)
still gave 61 of 69 complete numbers in all three runs. Neither result
qualified for confirmation.

## AgentBench W11: hiding local speech features — 2026-12-21

**The remaining context did not identify correct alternatives reliably.**
The [occlusion study](../benchmarks/results/20261221-agentbench-w11-occlusion.json)
hid three adjacent encoder frames at a time, then measured the prediction
at the center. The other frames can still carry information about the
hidden speech. The study did not remove words from the audio.

Giving more weight to predictions that survived the mask reduced greedy
general macro U-WER from 5.5373% to 5.5166%. The paired 95% interval
for the change was −0.07 to +0.04 points. Giving them less weight raised
the rate to 5.5961%. With the language model, both rules increased
errors and deletion spans. Neither recovered a new developer value.

## AgentBench W11: estimating deletion risk from other readings — 2026-12-21

**A sample of possible readings missed a deletion risk in two of three
runs.** The [safety comparison](../benchmarks/results/20261221-agentbench-w11-sampled-safety.json)
used only the recognizer's own probabilities to sample 64 readings
per changed recording at each of two temperatures. A proposed change
could expose a new multiword deletion against one of those readings.
In that case the rule retained the original transcript.

With the character score and the stricter checks, general macro U-WER
was 5.3866% to 5.3891%. Only one random seed avoided all new deletion
spans. Selection on the other recording groups added one or two spans
in all three runs. No seed qualified.

## AgentBench W11: checking every path within a probability limit — 2026-12-21

**The wider search prevented a deletion by declining the change.**
The [deterministic comparison](../benchmarks/results/20261221-agentbench-w11-path-bounds.json)
kept the original words if more than 8,192 possible readings needed
checking. The primary check covered paths at least 1% as likely as
the best path. With the character score it gave 5.4060% general macro
U-WER and one new deletion span. Selection on other groups also left one.

At 0.1% of the best path probability, neither decoder introduced a new
span. The character version declined 49 changes because the search was
too large. Enforcing only that limit and the existing word, digit and
polarity checks also avoided every new span. The explicit comparison
with other readings rejected five more changes without removing a hazard.

## AgentBench W11: learning individual words or the full transcript — 2026-12-21

**The full transcript was the only training target that passed both
machine comparisons.** This [word study](../benchmarks/results/20261221-agentbench-w11-partial-terms.json)
used 4,957 [eligible training clips](#w11-paired-supervision) with
6,602 agreed technical words and 106 words that only Granite reported.
The partial targets specified whether a word occurred, without specifying
its location or the words around it. Each training method used identical
recordings at two sizes. No term list went to the decoder.

| Larger training set, with the language model | Misses against Qwen / 886 | Unsupported against Qwen | Word edits against Qwen | Misses on teacher agreement |
| --- | ---: | ---: | ---: | ---: |
| Original | 90 | 60 | 1,882 | 19 |
| Agreed words only | 83 | 70 | 1,889 | 13 |
| Include negative examples | 83 | 67 | 1,883 | 13 |
| Full transcript | 85 | 57 | 1,759 | 15 |

Qwen supplied a separate reading of 1,563 clips from nine other talks.
Cohere and Parakeet agreed on 800 clips. Neither comparison establishes
human accuracy. The smaller full-transcript fit used 1,024 clips and
missed 86 and 16 words respectively. This first run justified replication,
not a change to the [recognizer](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: volunteer subtitles for technical talks — 2026-12-21

**No recordings were downloaded.** The [supply audit](../benchmarks/results/20261221-agentbench-w11-subtitle-supply.json)
found 41 English titles in the [DebConf subtitle project](https://salsa.debian.org/debconf-video-team/debconfsubs).
Each title had two subtitle formats. The [transcription instructions](https://wiki.debian.org/Teams/DebConf/Video/Subtitles/tips)
allow corrections to grammar and omissions of fillers. The subtitles
cannot establish verbatim word error rates.

For a separate word check, 26 titles passed the caption, recording and
presenter filters. Five also had a verified event statement linking to
the [recording licence](https://meetings-archive.debian.net/pub/debian-meetings/LICENSE).
The other events remain unresolved. The five titles contained 78 distinct
documented spellings and 106 title–spelling pairs, below the required
100 and 250. Only three titles had 40 or more occurrences, against eight
required.

## AgentBench W11: transfer from talks with technical words — 2026-12-21

**The conference gains repeated, but ordinary speech lost words.**
The [replication](../benchmarks/results/20261221-agentbench-w11-partial-transfer.json)
kept the [full-transcript control](#agentbench-w11-learning-individual-words-or-the-full-transcript--2026-12-21)
and repeated both training sizes with two more seeds. On nine other
talks, the larger fits missed 84 to 85 of 886 catalogue words against
Qwen, down from 90. Misses on the two-teacher agreement subset fell
from 19 to 14 or 15. These are machine comparisons.

With the language model, all six fits raised general macro U-WER and
introduced four to six multiword deletion spans against native Granite.
The larger fits saved 39 to 40 word edits on the accent check, all
on EDACC. They also added four to six deletion spans there. The combined
speaker-held result stayed at 393 of 440 developer values in each run.

## AgentBench W11: probability of missing words — 2026-12-21

**The general screen improved, but the accent check exposed a new
deletion.** The [word-count check](#w11-acoustic-word-counts) sums
all acoustic paths in the saved lattice. It keeps the original reading
if the probability bound for two extra words exceeds 1%. It also
rejects lexical deletions and changes to digits or polarity markers.

| December screen | Raw macro U-WER | New multiword deletion spans |
| --- | ---: | ---: |
| Native Granite | 5.5538% | 0 |
| Routes beam with lexical checks alone | 5.3927% | 1 |
| Same beam with the word-count check | 5.3964% | 0 |
| Selection on other recording groups | 5.4180% | 0 |

The fixed rule gained 31 perfect readings and lost 13. The paired 95%
interval for the general change was −0.24 to −0.08 points. On 544 accent
checks, edits fell from 774 to 765, but one new multiword deletion
appeared. None of the 24 nonspeech controls gained text. This
[research result](../benchmarks/results/20261221-agentbench-w11-word-tail.json)
does not qualify the decoder for deployment.

## AgentBench W11: word-count checks on complete requests — 2026-12-21

**Fewer errors did not guarantee the right instruction.** The
[transfer study](../benchmarks/results/20261221-agentbench-w11-tail-controls.json)
kept the [word-count rule](#w11-acoustic-word-counts) fixed. No command
was executed and no recording supplied training data.

| Timers and Such, 2,151 real commands | Word edits | All words correct | All values correct | Parsed with wrong values |
| --- | ---: | ---: | ---: | ---: |
| Original | 1,345 | 1,397 | 1,565 | 21 |
| Routes beam | 1,090 | 1,489 | 1,717 | 31 |
| Beam with checks | 1,208 | 1,451 | 1,666 | 25 |

The [strict parser](#w11-numerical-commands) accepted 105 more correct
commands but rejected four previously correct ones. Four previously
unparsed requests acquired incorrect values. On 160 public coding
requests, 85 were intact instead of 82, but one new unsupported
catalogue word appeared. On 69 paired responses the checked beam
gained one spelling and kept the same 54 complete digit strings.

## AgentBench W11: marking the first character of each word — 2026-12-21

**Six fits recovered only two distinct values that the original beam
missed.** The [replication](../benchmarks/results/20261221-agentbench-w11-initial-characters.json)
compared the [character score](#agentbench-w11-scoring-each-prefix-against-the-full-recording--2026-12-21)
with a version that distinguishes initial letters and digits. Both
used the same 32,879 recordings and three training seeds.

| Three seeds | Developer word errors | Values / 440 | General macro U-WER | New deletion spans |
| --- | ---: | ---: | ---: | ---: |
| Original beam | 348 | 393 | 5.3547% | 6 |
| Plain characters | 333–339 | 393–395 | 5.2807–5.3217% | 6–7 |
| Mark initial characters | 333–341 | 393–395 | 5.2841–5.3139% | 5–9 |

Each fit reduced word errors, but even choosing separately for each
value with the reference available would recover only 395. None
reached the required 397. These are separate open developer and
general searches, not a result on all 300 recordings.

## AgentBench W11: word frequencies in written identifiers — 2026-12-21

**Common path and domain words did not recover more values.** The
[component study](../benchmarks/results/20261221-agentbench-w11-path-roles.json)
counted 8,407 components in domain names, paths, extensions and flags
from the [public documentation](#w2-common-software-terms). It used
no workspace context. A different reading had to match the original
after rendering except for one component.

On 26 of 91 developer recordings, a competing reading met those
conditions. Even choosing by reference could recover at most 395 of
440 values. Selection on other speakers recovered 393 with 349 word
errors, one more error than the original beam. The fixed rule also
left misses unchanged on 882 generated recordings.

## AgentBench W11: possible omissions of adjacent words — 2026-12-21

**The extra check prevented new deletion spans but did not protect
every number.** After the [word-count check](#w11-acoustic-word-counts),
the [adjacency study](../benchmarks/results/20261221-agentbench-w11-adjacent.json)
looked for two consecutive words absent from the proposal, at least
one present in the original. It rejected a change when more than 1%
of the acoustic probability indicated such a pair.

The fixed rule and all three group selections gave 5.4269% general
macro U-WER. Neither the general nor the accent check had a new
multiword deletion. The rule kept 83 of 160 coding requests intact
and introduced no unsupported catalogue words.

On 2,151 numerical commands the parser gained 84 correct readings
but lost three. Incorrect interpretations rose from 21 to 23. These
are the same open recordings, not an independent confirmation.

## AgentBench W11: spoken values across complete paths — 2026-12-21

**Removing the decoder’s probability cutoff made only one more
missed spoken form possible.** The [path study](../benchmarks/results/20261221-agentbench-w11-spoken-paths.json)
measured the probability of each spoken value after recognition.
It required complete words at both ends. The measurement did not
give the recognizer a reference or produce a new transcript.

The original search missed 47 of 440 values. With the usual cutoff,
39 missed spoken forms were possible somewhere in the recording.
Only ten had a path within three nats of the best acoustic path.
Seven of those ten already had a local alternative that recovered
the value. A possible spoken form does not establish a correct
instruction or a higher score.

## AgentBench W11: agreement across speech regions — 2026-12-21

**The wider search found two more possible values but recovered
neither.** The [regional comparison](../benchmarks/results/20261221-agentbench-w11-region-pairs.json)
added 742 alternatives and carried the language and spelling scores
across 4,515 regions. It chose the transcript with the highest
expected number of correct pairs of neighboring regions.

That choice recovered the same 393 values with 351 word errors,
three more than the original. Without the language and spelling
scores it gained three values but lost 20. All three selections
on other speakers kept the original search.

## AgentBench W11: frequency variation with fixed timing — 2026-12-21

**Averaging frequency changes did not preserve more developer
values.** The [frequency comparison](../benchmarks/results/20261221-agentbench-w11-frequency-views.json)
shifted the frequency bands in both directions without changing
the number or timing of frames. It combined the original and shifted
readings at four different points in the recognizer.

Combining them after the two downsampling stages gave 5.3334%
general macro U-WER with language scores, against 5.3643% without
the shifts. Five new multiword deletion spans remained. This rule
and selection on other speakers each recovered 393 of 440 values.
No single rule reached the 397 values possible by choosing separately
for each value with the reference.

## AgentBench W11: combining two Granite releases — 2026-12-21

**None of 18 combinations preserved accuracy on every source.**
The [encoder comparison](../benchmarks/results/20261221-agentbench-w11-encoder-bridge.json)
joined the first two, four or eight blocks of one release to the
remaining blocks of the other. It learned the conversion from 1,024
or 4,096 training recordings without using their transcripts.

On 3,103 separate training checks, the closest combination gave
3,545 word errors against 3,486 for the intact English model. On
distant microphones alone it raised errors from 197 to 224. These
are comparisons with provider labels. Pretraining may overlap them.

The [original English release](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc/tree/947f59af40db9791170a0628cf0f3f4812d720f1)
alone gave 5.6677% general macro U-WER and recovered 260 of 440
developer values. It added 37 multiword deletion spans and produced
text on all 24 nonspeech controls.

## AgentBench W11: mixed letters and digits in AN4 — 2026-12-21

**No eligible code switched twice between letters and digits.**
The [source check](../benchmarks/results/20261221-agentbench-w11-mixed-supply.json)
used only the randomized training prompts in
[CMU Sphinx AN4](https://github.com/cmusphinx/an4).
Section 2.2 of [Acero's dissertation](https://www.microsoft.com/en-us/research/wp-content/uploads/1990/09/acero_thesis.pdf)
distinguishes those prompts from the personal responses.

The 95 eligible strings from 50 groups each changed class once.
The study required at least 25 strings with two changes and two
digits. Counting longer number words did not supply any. No audio
was acquired.

## AgentBench W11: predicting unchanged neighbors — 2026-12-21

**Neither model recovered more values.** The
[neighbor comparison](../benchmarks/results/20261221-agentbench-w11-neighbors.json)
asked which acoustic reading made the same surrounding words more
predictable. It hid one neighboring word at a time. The models
scored the original words without generating text.

On 91 developer recordings, [ELECTRA](https://huggingface.co/google/electra-small-generator)
recovered 391 values. [ModernBERT](https://huggingface.co/answerdotai/ModernBERT-base)
recovered 393 but exceeded the size limit. Selection on other speakers
gave 392 for each model, against 393 originally. On general speech,
the checked selections gave 5.4062% and 5.4082% macro U-WER,
respectively, without new multiword deletion spans.

## AgentBench W11: volunteer captions for computing talks — 2026-12-21

**Twelve talks met the text and archival licence checks.** The
[source review](../benchmarks/results/20261221-agentbench-w11-caption-roster.json)
matched completed [C3Subtitles](https://mirror.selfnet.de/c3subtitles/congress/)
files to original English talks. It excluded translations, repeated
presenter credits and presenters in the earlier conference inventory.
The [caption rules](https://wiki.c3subtitles.de/en:styleguide) allow
omissions, so the text cannot establish verbatim accuracy.

The 12 talks had 247 documented spellings. A separate check for
rarer words, internal capitals or numbers retained 154 spellings.
Each audiovisual record listed CC BY 4.0 at the TIB AV-Portal.
The [recording archive](https://media.ccc.de/about.html) specifies
that the licence in each file applies. No recording was acquired
for this text review.

## AgentBench W11: repetitions in one recording — 2026-12-21

**A second occurrence did not improve recognition overall.** The
[repetition study](../benchmarks/results/20261221-agentbench-w11-local-echo.json)
compared uncertain sounds to confident readings at least 13 frames
away in the same recording. It kept no information for later requests.

The fixed rule gained one developer value and lost one. Selection on
other speakers recovered 392 of 440 values. General macro U-WER with
language scores increased from 5.3547% to 5.3759%. Six new multiword
deletion spans remained.

## AgentBench W11: a language model for earnings calls — 2026-12-21

**Better text prediction did not transfer to general speech.** The
[comparison](../benchmarks/results/20261221-agentbench-w11-call-language.json)
used only the anonymized [MAEC transcripts](https://github.com/Earnings-Call-Dataset/MAEC-A-Multimodal-Aligned-Earnings-Conference-Call-Dataset-for-Financial-Risk-Prediction).
The [authors](https://doi.org/10.1145/3340531.3412879) report permission
to release them under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
After duplicate and overlap exclusions, 177,077 sentences supplied
the new model. On 42,028 sentences from 245 other ticker groups,
token cross entropy fell 25.74%. Ticker groups do not verify identity.

Giving the new model a 5% prior for each complete utterance saved
five word edits on Earnings22 and SPGISpeech but added eight elsewhere.
Its probability exceeded half on 130 AMI and 125 Earnings22 readings.
No corpus label informed recognition.

With the acoustic word-count check, all three held groups selected
the fixed per-token mixture instead. General macro U-WER fell from
5.3964% to 5.3920% without new multiword deletion spans. The gain
missed the required 0.10 percentage points.

## AgentBench W11: protecting spoken quantities — 2026-12-21

**One correct command still became impossible to parse.** Its
normalized words did not change. The [quantity check](../benchmarks/results/20261221-agentbench-w11-quantities.json)
kept the original reading when the proposed one changed a number
or an attached operator, separator or unit. Only the scorer used
the [Timers and Such](https://doi.org/10.5281/zenodo.4623772) command grammar.

On 2,151 commands, the check preserved 1,564 of 1,565 correct
interpretations and added 14. It introduced no new wrong interpretation.
The net gain of 13 fell short of 25, and complete normalized commands
fell from 1,397 to 1,390. Checking the adjacent words too did not
prevent the loss. Protecting only the numbers lost three correct parses.

General macro U-WER was 5.4433% with the fixed rule and 5.4457%
with selection on other clusters. Neither added a multiword deletion
span. The general improvement did not offset the command failures.

## AgentBench W11: consistency across two masked readings — 2026-12-21

**Consistency training raised general errors at both sizes.** The
[matched comparison](../benchmarks/results/20261221-agentbench-w11-cross-view.json)
trained the last two encoder blocks on the same real recordings
in the same order. Following [Yao et al.](https://arxiv.org/abs/2410.05101),
the third condition asked the predictions to agree across two
different time and frequency masks. Recognition used unmasked audio.

| Training | General macro U-WER with language scores | New multiword deletion spans vs native |
| --- | ---: | ---: |
| Unchanged CUDA control | 5.3643% | 6 |
| Clean, 1,536 recordings | 5.3773% | 6 |
| Masked, 1,536 | 5.4083% | 5 |
| Masked with consistency, 1,536 | 5.4127% | 10 |
| Clean, 6,000 | 5.3578% | 5 |
| Masked, 6,000 | 5.3889% | 5 |
| Masked with consistency, 6,000 | 5.4652% | 11 |

The larger consistency model also lost one developer value when
it supplied the stock correction. Selection on other speakers
recovered the original 393 of 440 values. Selection on other
general clusters chose native output in all three language-score
comparisons.

Two preliminary versions failed the 0.9999 CPU/CUDA gradient
cosine check. Even at identical weights, disabling gradients for
the teacher changed CUDA logits by up to 0.00116. Matching the
forward computations before detaching the teacher output removed
that difference. All 18 preliminary checks and their 18 training
repeats passed, with a minimum cosine of 0.9999895. No weight
from either failed version entered the comparison.

## AgentBench W11: transfer to other computing lectures — 2026-12-21

**Only one of three training seeds passed the transfer check.** The
[comparison](../benchmarks/results/20261221-agentbench-w11-lecture-transfer.json)
used six existing FOSDEM models on 2,229 [lecture excerpts](#w11-computing-lectures-with-edited-captions).
The excerpts were for evaluation only. Recognition received only
audio. All rows below use the same language scores.

| Training recordings | Seed | Distinctive misses / 291 | First misses / 155 | Catalogue words absent from captions | Caption edits / 56,423 words |
| --- | --- | ---: | ---: | ---: | ---: |
| Stock | — | 41 | 23 | 62 | 5,761 |
| 1,024 | 20261221 | 38 | 23 | 63 | 5,781 |
| 1,024 | 20261222 | 39 | 23 | 64 | 5,791 |
| 1,024 | 20261223 | 38 | 23 | 63 | 5,803 |
| 4,957 | 20261221 | 39 | 23 | 63 | 5,758 |
| 4,957 | 20261222 | 36 | 21 | 62 | 5,750 |
| 4,957 | 20261223 | 38 | 23 | 64 | 5,757 |

Two larger fits cut distinctive misses by at least 5%. Only one
also avoided an increase in catalogue words absent from the captions.
All three 95% intervals for the change in distinctive misses included
zero when resampling the 12 talks. These are differences from edited
captions, not verified transcription errors. The earlier general
deletion failures still apply.

## AgentBench W11: expected word edits on continuous paths — 2026-12-21

**Minimizing expected word edits left four new deletion spans.**
The [path comparison](../benchmarks/results/20261221-agentbench-w11-flow-risk.json)
kept competing readings together when they had the same unfinished
word, language history and last acoustic token. It calculated
expected edits in short intervals, but required a continuous path
through the entire recording. No interval forced a pause.

On general speech, macro U-WER fell from 5.3547% to 5.3156%
before the word-count check. The checked result was 5.3995%.
Selection on other clusters favored exact agreement within each
interval and gave 5.3855% with no new deletion spans. That missed
the 5.25% research threshold.

Expected word edits gave 351 developer errors and the original
393 of 440 values. Selection on other speakers recovered 392.
Only 394 values appeared across all six decisions combined.

## AgentBench W11: spoken and typed dictation prompts — 2026-12-21

**Only eight prompts differed after normalization.** The
[text review](../benchmarks/results/20261221-agentbench-w11-dual-prompts.json)
used the original dictation track of BuilderHelm AI's
[ZenVoice Speech Bench v1](https://huggingface.co/datasets/BuilderHelm/ZenVoice-Speech-Bench-v1/tree/d27405f1a3e2b24a5f4e6e16f67fecddbd981e21)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
The publisher retained 182 of 200 prompts. The intended spoken
and typed forms differed on 32, but only 14 word edits remained
after normalization. The comparison required at least 15 distinct
prompt pairs with different normalized words. No audio was acquired.

## AgentBench W11: independent spelling checks near numbers — 2026-12-21

**A plausible spelling still produced a wrong interpretation.** The
[spelling study](../benchmarks/results/20261221-agentbench-w11-word-witness.json)
compared the same complete readings on 5,013 open controls. Where
either reading contained a number, a change needed an unknown word
that the alternative replaced with known spellings. The check used
the W10 spelling list, [CMUdict](https://github.com/cmusphinx/cmudict)
and the earlier number vocabulary. It never rewrote a word.

Requiring similar spellings kept all 1,565 correct interpretations
and gained eight, but one previously unparsed command became wrong.
Allowing any known spelling gained 21 with the same risk. Preserving
every letter prevented that error but gained only one correct parse.
The minimum was 25. General macro U-WER was 5.4614% for the fixed
rule and on other clusters. Neither reached the 0.10-point margin.

## AgentBench W11: estimating shared recording conditions — 2026-12-21

**A better estimate of shared sound made recognition worse.** The
[paired study](../benchmarks/results/20261221-agentbench-w11-session-space.json)
matched different utterances from the same recording session and,
where available, the same speaker. The control changed partners
across sessions within each source. Neither used a second recording
during recognition.

The larger fit used 800 pairs. On 1,222 other pairs, it reduced
the squared error in predicting the partner's early features by
28.5% against the shuffled control. Subtracting half the estimate
increased word errors from 4,511 to 4,566 on 3,103 training checks.
The smaller fit and both later-layer fits also increased errors.
Shared features can include spoken content. No model advanced to
the general screen.

## AgentBench W11: similar words in software conversations — 2026-12-21

**Better prediction of missing text recovered no additional spoken
terms.** The [comparison](../benchmarks/results/20261221-agentbench-w11-sound-context.json)
used 1,630 [Changelog Media LLC transcripts](https://github.com/thechangelog/transcripts/tree/44a0e16c5919d332e05de481919fbfca90a2c90b)
from six series under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
It used no podcast audio. After exclusions, 434,668 sentences supplied
training examples and 96,290 from other episodes supplied checks.
Episodes can share speakers.

The text test hid a word and supplied four neighbors on each side.
The answer was always in a group of similar consonant spellings.
These groups do not establish that the words sound identical.

| Selection rule | Errors / 993,183 words | Errors / 28,510 software words |
| --- | ---: | ---: |
| Training frequency | 291,544 | 7,483 |
| Context with random competitors | 106,385 | 4,304 |
| Context with similar and random competitors | 94,263 | 4,242 |

On the nine FOSDEM development talks, 2,141 of 38,167 acoustic
alternatives qualified for a single-word comparison. Even knowing
the machine references, these alternatives offered only five more
term occurrences against Qwen and one against the agreement subset.
The fixed rule changed 25 normalized readings and left 90 and 19
misses, respectively. It added one unsupported term against Qwen.
Neither machine comparison measures human accuracy.

## AgentBench W11: when to listen for the next word piece — 2026-12-21

**Using earlier labels reduced word errors, but one speaker
group lost a value.** The [attention comparison](../benchmarks/results/20261221-agentbench-w11-prefix-clock.json)
trained two models on the same 59,864 recordings. One estimated
the next position by counting likely emissions. The other also
used the identities of the preceding pieces. Neither received
the next piece or its correct timing. Both scored existing
acoustic alternatives without generating words.

| Developer readings | Word errors | Values recovered / 440 |
| --- | ---: | ---: |
| Original search | 348 | 393 |
| Word-piece CTC | 342 | 394 |
| Attention by count | 522 | 356 |
| Attention with earlier labels | 340 | 394 |
| Selection on other speakers | 345 | 393 |

The fixed conditional result gained two values and lost one.
The 95% interval for the net gain was −2 to +4 across speakers.
With the acoustic word-count check, all three general rotations
selected conditional attention. Macro U-WER was 5.3889% without
new deletion spans. Neither research threshold held.

## AgentBench W11: connected numbers in simulated commands — 2026-12-21

**The eligible instructions covered only six digits.** The
[supply check](../benchmarks/results/20261221-agentbench-w11-readback-supply.json)
examined the 10,078 original [ATCOSIM](https://www.spsc.tugraz.at/databases-and-tools/atcosim-air-traffic-control-simulation-speech-corpus.html)
annotations from EUROCONTROL Experimental Centre and Graz University
of Technology under their [research permission](https://www2.spsc.tugraz.at/databases/ATCOSIM/DOC/license.txt).
It acquired no audio.

The conservative value exclusions removed 4,152 otherwise eligible
instructions, including matches on single words. Two separate counts
left 395 training and 270 check prompts. The training side contained
57 distinct runs of at least three digits, against 300 required.
These limits apply to the filtered selection, not the source corpus.

## AgentBench W11: limits of choosing complete readings — 2026-12-21

**No selector on these checked readings can reach 5%.** The
[feasibility calculation](../benchmarks/results/20261221-agentbench-w11-selection-bound.json)
used the reference to take the fewest possible errors on each
recording, never combining fragments. With fixed denominators,
those minima give an exact lower bound on macro U-WER for each
set of choices. They are **not recognizer results**.

| Cumulative choices, including native | Unrestricted minimum | No new deletion spans | Also require the word-count check |
| --- | ---: | ---: | ---: |
| 2, ordinary beam | 5.1422% | 5.1514% | 5.3035% |
| 7, continuous paths | 5.0673% | 5.0803% | 5.2515% |
| 8, character prefix | 4.9961% | 5.0091% | 5.2241% |
| 13, other character fits | 4.9407% | 4.9564% | 5.1995% |
| 16, word pieces and attention | 4.8992% | 4.9122% | 5.1737% |

With the deletion condition alone, 147 of 1,800 natural recordings
could improve. Getting below 5% would require improvements on at
least 111, even without losses elsewhere. With both checks, only
95 could improve. No reference-selected output was saved or used
to train a selector. The independent draw remains unopened.

## AgentBench W11: combining the original and focused specialists — 2026-12-21

**Matching the two specialists more closely did not preserve
developer values.** The [weight comparison](../benchmarks/results/20261221-agentbench-w11-curvature.json)
used [Fisher weighting](https://arxiv.org/abs/2111.09832) to estimate
how changes to the upper blocks affected recognition probabilities.
Each pair contained an earlier and a focused training instruction
in the same synthetic voice, with durations within 25% of each other.

The larger fit used 1,024 pairs from 345 voices. On another 256 pairs
from 77 separate voices, average divergence from the two teachers
fell 15% relative to equal weighting. These recordings were separate
from calibration, not from earlier training.

| Specialist | Developer word errors | Values recovered / 440 |
| --- | ---: | ---: |
| Original four-run mean | 348 | 393 |
| Focused continuation | 374 | 386 |
| Equal weighting | 359 | 388 |
| Joint fit, 256 pairs | 350 | 389 |
| Joint fit, 1,024 pairs | 369 | 386 |
| One weight per block | 361 | 388 |
| Independent weights | 361 | 389 |

The larger joint fit gained four values and lost eleven.
All three speaker rotations chose the original four-run mean.

## AgentBench W11: reopening local frame choices — 2026-12-21

**The new choices included better readings, but the scoring rule
did not find enough of them.** The [local search](../benchmarks/results/20261221-agentbench-w11-local-frame.json)
varied one frame anywhere or two frames up to four positions apart.
It rescored each resulting sequence over the complete recording.
The checked rule rejected unsafe alternatives before ranking.

| Frames reconsidered | Unchecked macro U-WER | New deletion spans | Checked macro U-WER | New spans after checks |
| --- | ---: | ---: | ---: | ---: |
| One | 5.4302% | 3 | 5.4729% | 0 |
| Up to two | 5.3620% | 3 | 5.4264% | 0 |

All three cluster rotations kept the earlier checked beam at
5.3964%. A separate calculation used the reference to measure
what a selector could achieve without adding deletion spans.
With native as a fallback, the first four checked choices gave
a minimum of 4.8632% and the full set gave 3.9387%. These bounds
justify a training experiment, not a new general draw.

## AgentBench W11: predicting which local choice saves words — 2026-12-21

**None of six learned rules beat the original local ranking on
general speech.** The [comparison](../benchmarks/results/20261221-agentbench-w11-local-ranking.json)
trained on 125,470 alternatives from 9,481 recordings. A smaller
comparison used the first 2,048 recordings. The primary rule counted
an edit gain only when the publisher's reference and an independent
recognizer agreed on its direction. No teacher ran during selection.

| Selection, larger fits | Edits on 3,103 training checks | General macro U-WER |
| --- | ---: | ---: |
| Native | 4,511 | 5.5538% |
| Original checked local ranking | 4,521 | 5.4264% |
| Publisher labels | 4,495 | 5.4908% |
| Supported labels without dictionaries | 4,505 | 5.5591% |
| Supported labels | 4,518 | 5.5784% |

The training check excluded shared sessions and favored recordings
with low initial disagreement. Each learned rule added one deletion
span there and none on general speech. Selection on other general
clusters kept the earlier checked beam at 5.3964%.

## AgentBench W11: teacher votes on local choices — 2026-12-21

**Even eight recognizers did not identify enough safe changes.**
The [teacher diagnostic](../benchmarks/results/20261221-agentbench-w11-local-family.json)
used archived readings from four model families. The primary rule
required a reduction in disagreement after removing any one family.
It could select only a reading in the new local search.

On the full set of alternatives, the rule gave 5.0219% general
macro U-WER and six new deletion spans. After the word-count
check it gave 5.2010% and two new spans. No voting method met
the 4.90% margin without new spans. This comparison exceeds the
device limits and does not justify training a smaller model
on these votes.

## AgentBench W11: matched real and synthetic sounds — 2026-12-21

**Moving real speech closer to synthetic speech increased recognition
errors.** The [paired comparison](../benchmarks/results/20261221-agentbench-w11-event-shift.json)
matched word pieces across lectures and synthesized readings of
the same training text. It estimated the average difference at
the first emission of each piece and separately on the remaining
frames. Recognition needed no matching recording.

With 1,024 training pairs, all 137 pairs from other presenters and
synthetic voices showed a difference in the measured direction.
Applying half the difference reduced squared distance at word-piece
emissions by 20.6%. Disagreement with the weak labels on real speech
rose from 174 to 180 edits.

On developer speech, errors rose from 348 to 361. The change
gained three values and lost four. Selection on other speakers
kept the original specialist in all three groups.

## AgentBench W11: spoken letters and digits — 2026-12-21

**The training annotations passed all five supply checks.** The
[range audit](../benchmarks/results/20261221-agentbench-w11-symbol-supply.json)
read only metadata from the 30 `equations_train` shards of
[Speech2LaTeX](https://huggingface.co/datasets/marsianin500/Speech2Latex/tree/404612abca0f035617fe81fa644f86b554854a80)
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
It identified 21,681 English human readings using the
[authors’ source distinction](https://arxiv.org/html/2508.03542v2#S3.SS3).
It excluded synthetic speech and did not request test data or audio.

| Requirement | Fit (minimum) | Check (minimum) |
|---|---:|---:|
| Eligible annotations | 2,992 (1,024) | 437 (128) |
| Source groups | 20 (12) | 7 (4) |
| Distinct folded prompts | 1,560 (400) | 376 (75) |
| Letters occurring at least ten times | 23 (16) | 22 (12) |
| Prompts switching between letters and digits at least twice | 2,204 (200) | 316 (32) |

The two sets share no source group, sentence ID or folded prompt.
Different IDs can still denote the same formula. The automatic reading
had to preserve at least 75% of the prompt’s symbol events in order.
Neither text is a verified transcript. These counts establish neither
usable audio nor recognition accuracy.

## AgentBench W11: mixed symbol transfer — 2026-12-21

**Better agreement on read prompts did not preserve more developer
instructions.** The [comparison](../benchmarks/results/20261221-agentbench-w11-symbol-transfer.json)
kept 1,536 synthetic training recordings common to four fits. Each
added 256 or 1,024 synthetic or human readings. The human additions
came from 1,774 fitting recordings with matching prompt and automatic
symbol sequences and at least 75% ordered support from stock Granite.
Training counts and steps matched, not content or audio duration.

The readout reported individual letters, digits and intervening
speech. On all 251 [held readings](#w11-mixed-letters-and-digits),
the larger human fit reduced symbol edits from 555 to 128 against
1,370 prompt symbols. Stock recognition already made 127 such edits.
Three of the seven groups supplied 245 readings.

| Developer beam | Word edits | Recovered / 440 | Complete recordings / 91 |
|---|---:|---:|---:|
| Original | 348 | 393 | 54 |
| Human, 1,024, identity score | 349 | 391 | 53 |
| Human, 1,024, joint sequence score | 344 | 394 | 55 |
| Selection on other speakers | 346 | 394 | 55 |

The primary identity score compared acoustic support with the training
frequency within each symbol class. Exact digit strings stayed at
61 of 69 and exact spellings fell from 49 to 48. General macro U-WER
was 5.3571% with five new deletion spans. Even the union of all nine
developer readings covered only 395 values. No further confirmation.

## AgentBench W11: independent token timing — 2026-12-21

**A second recognizer improved local ranking but missed the 4.90%
threshold for teaching a smaller model.** The
[timing study](../benchmarks/results/20261221-agentbench-w11-duration.json)
used [NVIDIA Parakeet TDT v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/tree/541d1f99c6b0c3cd0b11a95167540bb8edefd82b)
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
It summed the probabilities of token durations and alignments for
each proposed reading, without using a second transcript.

The first eight checked local choices plus native gave 13,314
proposals. Parakeet could not reproduce 887 spellings exactly with
its tokenizer. The comparison kept native when it could not score
the original or had no competing reading. All 1,880 rows remained.

| Decision | General macro U-WER | New deletion spans |
|---|---:|---:|
| Checked local ranking | 5.4264% | 0 |
| Independent timing alone | 5.5192% | 0 |
| Combined with local ranking | 5.3827% | 0 |
| Selection on other clusters | 5.4087% | 0 |

Both ending rules passed checks against 5,273,702 enumerated paths.
The comparison needs two recognizers and cannot qualify for deployment.

## AgentBench W11: one-word contrasts in GRID — 2026-12-21

**No same-speaker pair changed just the letter or just the digit.**
The [annotation audit](../benchmarks/results/20261221-agentbench-w11-grid-supply.json)
used only the word alignments in [Cooke et al.’s GRID release](https://doi.org/10.5281/zenodo.3625687)
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).
It set aside the four [LipNet](https://arxiv.org/abs/1611.01599)
unseen groups. Among the remaining 30,000 commands, 43,920 pairs
shared a source group and all four surrounding words. Both symbol
words differed in every pair.

After separating groups and surrounding phrases and excluding
protected values, 8,500 such pairs remained. The timed labels and
an independent count from filenames agreed. Neither the 800 required
training pairs nor the 64 check pairs were available. No audio or
video was acquired.

## AgentBench W11: acoustic windows in long instructions — 2026-12-21

**Keep the complete recording.** In the [window comparison](../benchmarks/results/20261221-agentbench-w11-waveform-windows.json),
the encoder processed short sections separately. The decoder kept
one continuous history and all 74,462 original output steps. The
primary rule put boundaries at low energy and included 1.28 seconds
of real speech on each side as context.

| Encoder input | Word edits | Recovered / 440 | Complete recordings / 91 |
|---|---:|---:|---:|
| Complete recording | 348 | 393 | 54 |
| Quiet boundaries with context | 405 | 366 | 40 |
| Equal lengths with context | 419 | 361 | 38 |
| Quiet boundaries without context | 528 | 306 | 16 |
| Complete recording features, then quiet boundaries with context | 398 | 368 | 42 |

The primary rule gained seven values but lost 34. All three
speaker rotations retained the original. The extra context increased
encoded time steps by 31.4%. This is not a latency measurement.

## AgentBench W11: prediction without a second encoder — 2026-12-21

**The smaller language score fit the size limit but lost developer
values.** The [prediction study](../benchmarks/results/20261221-agentbench-w11-prediction-prior.json)
kept [Parakeet's](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/tree/541d1f99c6b0c3cd0b11a95167540bb8edefd82b)
label predictor and used fixed statistics from 512 training recordings
instead of a second live encoder. The combined files took 965,212,168
bytes. This does not measure execution time.

On 171,465 tokens from 3,103 separate training checks, the primary
score reduced cross entropy by 35.9% against token frequencies alone.
Using no acoustic statistics reduced it by 37.0%.

The primary score raised general macro U-WER from 5.4264% to 5.4367%
on the checked local choices, without new deletion spans. The tokenizer
could not reproduce 54 of 91 original developer readings exactly.
Those recordings kept the original text. Across all requests, the
score lost two values, gained none and increased word edits from
348 to 349. None of the six settings recovered a new value.

## AgentBench W11: short context with original timing — 2026-12-21

**The extra acoustic evidence recovered no new value after selection
on other speakers.** The [comparison](../benchmarks/results/20261221-agentbench-w11-label-transport.json)
kept the full recording's frame times, blank probabilities and possible
token extensions. It matched nonblank evidence from the shorter windows
in order, within two frames. Only relative token probabilities changed.

Giving more weight to evidence unique to the full instruction increased
word edits from 348 to 356 without changing the 393 recovered values.
Selection on other speakers gave 350 edits and 393 values. Even the
union of all eight decisions recovered only 394 of 440 values.

## AgentBench W11: spoken quantity readbacks — 2026-12-21

**Only two of 128 simulated calls contained a qualifying pair.**
The [annotation pilot](../benchmarks/results/20261221-agentbench-w11-readback-pilot.json)
checked 2,143 turns from [HarperValleyBank](https://github.com/cricketclub/gridspace-stanford-harper-valley/tree/0bd721e877c4a85d8c13ff837e68661ea6200a98).
The [authors](https://arxiv.org/html/2010.13929v2#S2.SS1) generated
the names and values for these calls.

Both roles had to say the same multiword number and unit in
nonoverlapping turns. The pilot required 12 matching calls, ten
distinct forms and six matches with different surrounding words.
It found two of each. The audit stopped without requesting further
transcripts, recordings or surveys.

## AgentBench W11: English terms inside mixed speech — 2026-12-21

**The training prompts passed all five terminology checks.** The
[annotation audit](../benchmarks/results/20261221-agentbench-w11-embedded-supply.json)
used only the transcript column and metadata from
[devrahulbanjara's technical interview release](https://huggingface.co/datasets/devrahulbanjara/ne-en-codeswitching-asr-technical-interview/tree/06feb6aef040848bf25febc9a354612feab4e8e0)
under [Apache 2.0](https://www.apache.org/licenses/LICENSE-2.0).
It requested no audio, validation or test data.

Of 639 training prompts, 601 passed the text exclusions and had
Latin text between Devanagari characters. Across 334 prompts, 162
nonordinary catalogue terms also supported by public documentation
gave 530 prompt–term pairs. Of these, 109 were short forms in capitals.
Fifty-three terms appeared in at least three prompts.

The publisher describes human readings of generated scripts.
Neither exact pronunciation nor speaker independence follows from
the annotations. Reserve the source for evaluation only. Term
agreement here cannot establish English WER.

## AgentBench W11: mixed-language term transfer — 2026-12-21

**No model passed the transfer check.** The [comparison](../benchmarks/results/20261221-agentbench-w11-embedded-transfer.json)
used only audio during recognition. Among 600 [non-silent recordings](#w11-english-terms-in-nepali-prompts),
333 prompts contained 529 documented English term targets. These
included 109 short forms in capitals. One further waveform contained
only zeros for 12.54 seconds. All 16 raw conditions produced text on it.

| Same routes beam | Misses / 529 | Misses on capitals / 109 | All targets present / 333 | New unsupported terms vs stock |
|---|---:|---:|---:|---:|
| Stock | 250 | 35 | 153 | 0 |
| Lecture fit 4,957, seed 20261221 | 247 | 32 | 156 | 6 |
| Lecture fit 4,957, seed 20261222 | 248 | 32 | 155 | 6 |
| Lecture fit 4,957, seed 20261223 | 248 | 33 | 155 | 6 |
| Four-run specialist | 252 | 54 | 146 | 53 |

Each larger lecture fit needed at least 5% fewer misses without
new unsupported terms. None achieved either requirement. The three
smaller fits also increased misses. These are spelling comparisons
with generated prompts, not whole-sentence accuracy or English WER.

## AgentBench W11: number context without number identities — 2026-12-21

**The check preserved every correct interpretation but introduced
two incorrect meanings.** The [comparison](../benchmarks/results/20261221-agentbench-w11-number-context.json)
trained forward and reverse word models on 59,864 earlier training
transcripts. Both saw one common symbol in place of each number
or repeat marker. The primary rule required tenfold support in
both directions for changes involving numbers. It kept the original
markers in order but allowed additional words.

On 2,151 numerical commands, correct interpretations rose from
1,565 to 1,596. Complete normalized requests rose from 1,397 to
1,422. One previously unparsed request acquired an incorrect
meaning. Another changed from one wrong interpretation to another.

General macro U-WER was 5.4532% with the fixed rule and 5.4451%
with selection on other clusters. Neither added a deletion span.
The numerical safety failure rules out use despite those gains.

## AgentBench W11: competing spoken quantities — 2026-12-21

**The acoustic check recovered 35 numerical meanings without losing a
correct interpretation or introducing a new wrong one.** It still missed
the general improvement requirement. The [comparison](../benchmarks/results/20261221-agentbench-w11-number-competition.json)
kept changes supported by both number-blind language models. Two
earlier pronunciation models checked the 76 changes involving numbers
across all 5,013 controls. The primary rule required the proposed
reading to beat the original and each alternative that omitted or
replaced one number marker. None of those alternatives could be delivered.

| Decision | Correct interpretations / 2,151 | Complete normalized commands | General macro U-WER |
|---|---:|---:|---:|
| Native | 1,565 | 1,397 | 5.5538% |
| Both pronunciation models prefer the change | 1,598 | 1,425 | 5.4655% |
| Mean log probability beats every competitor | 1,600 | 1,429 | 5.4606% |
| Both models beat every competitor | 1,593 | 1,419 | 5.4621% |

The primary rule gained 34 complete normalized commands and lost two.
The fixed and cluster-held general improvements were 0.0932 and
0.0883 points, respectively, without new deletion spans. Both missed
the 0.10-point research threshold. These are previously used controls.

## AgentBench W11: when a change leaves quantities alone — 2026-12-21

**The primary rule lost one correct interpretation. A stricter
comparison passed the limited research checks.** The
[context study](../benchmarks/results/20261221-agentbench-w11-local-numbers.json)
allowed an earlier acoustic proposal without the pronunciation veto
when each number and the three words on either side stayed the same.
The stricter rule also protected operators and units connected to
numbers. All 936 protected forward and reverse scores matched in
the 120 changes it restored.

The stricter rule retained all 1,565 correct interpretations and
recovered 45 more, with no new wrong meaning. Complete normalized
commands rose from 1,397 to 1,429, including 34 gains and two losses.
Both local rules gave 5.4467% general macro U-WER. Selection on other
clusters kept the stricter rule in all three groups. It improved
40 natural recordings and worsened 20, without new deletion spans.

The stricter rule was a secondary comparison on previously examined
controls. Its 0.1071-point general improvement meets the 0.10-point
research check, not the general accuracy or promotion requirements.

## AgentBench W11: acoustic evidence for local changes — 2026-12-21

**Learning which recording frames supported a change did not improve
general recognition.** The [comparison](../benchmarks/results/20261221-agentbench-w11-occupancy.json)
summed all alignments for each reading. Differences in the probability
of each frame label identified which acoustic features to compare.
Training used only the 4,607 of 9,481 recordings where a checked
choice matched the normalized provider text. Checks included all
recordings, whether or not a match was possible.

On 3,103 separate training checks, the original local ranking made
4,521 edits. The larger fit made 4,520 with acoustic features and
4,583 without them. On the general reference, the acoustic fit raised
macro U-WER from 5.4264% to 5.5817% and added two deletion spans.
Selection on other clusters retained the earlier checked beam in
all three groups.

## AgentBench W11: quantity safety across training seeds — 2026-12-21

**The clean numerical result did not repeat.** The
[replication](../benchmarks/results/20261221-agentbench-w11-number-repeat.json)
kept the connected rule unchanged and trained both pronunciation
models again with two further seeds. Each fit used the same
38,788 recordings and 9,712 optimizer steps.

| Seed | Correct interpretations / 2,151 | New wrong interpretations | General macro U-WER |
|---|---:|---:|---:|
| 20261221 | 1,610 | 0 | 5.4467% |
| 20261222 | 1,612 | 1 | 5.4467% |
| 20261223 | 1,611 | 1 | 5.4402% |

All three runs kept the original 1,565 correct interpretations and
added no general deletion span. Their outputs differed on ten
numerical commands and one general recording. Each new seed gave
an incorrect meaning to a previously unparsed request. Selecting
the first seed would hide that risk.

## AgentBench W11: quantity safety at different onsets — 2026-12-21

**Agreement across training seeds did not protect numerical meanings.**
The [onset test](../benchmarks/results/20261221-agentbench-w11-quantity-onset.json)
kept every original sample of the same 2,151 commands and varied only
the initial silence. Each comparison used greedy recognition at the
same offset. The agreement rule kept greedy unless all three pairs
of pronunciation models agreed on the change.

| Initial silence | Correct with greedy | Correct with agreement | Correct meanings lost | New wrong meanings |
|---|---:|---:|---:|---:|
| 0 ms | 1,565 | 1,609 | 0 | 0 |
| 20 ms | 1,568 | 1,613 | 0 | 0 |
| 40 ms | 1,561 | 1,605 | 1 | 1 |
| 60 ms | 1,552 | 1,602 | 0 | 1 |

Every seed also failed individually at 40 and 60 ms. Greedy
recognition itself gave the correct interpretation at all four
offsets for only 1,354 commands. The offsets test sensitivity
to timing, not generalization to new speakers.

## AgentBench W11: one encoder for transcription and word timing — 2026-12-21

**Word timing did not improve recognition.** The
[comparison](../benchmarks/results/20261221-agentbench-w11-timed-nano.json)
used [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/tree/d99838e261282b5198596c33d7a106ca66230ff0)
in English verbatim mode. One encoder supplied both scores.
Each recording had one greedy reading and eight beam readings.
The timing score summed all possible alignments of each reading.

| Selection | General macro U-WER | New deletion spans | New nonspeech outputs / 24 |
|---|---:|---:|---:|
| Shipping Granite | 5.5538% | 0 | 0 |
| Nano greedy | 5.9622% | 16 | 1 |
| Nano beam | 5.8933% | 18 | 1 |
| Nano attention and timing | 7.7420% | 10 | 3 |
| Nano timing alone | 7.6008% | 16 | 2 |

With the answers available, choosing the fewest errors per recording
would give 4.1875%. But on eight recordings, every available reading
added a deletion span. No ranking of these readings can pass that
safety check. The original files totaled 915,656,201 bytes. This
CUDA comparison did not measure native memory use or latency.

## AgentBench W11: mixed symbols in public speech — 2026-12-21

**Only two eligible annotations contained a mixed sequence.** The
[supply check](../benchmarks/results/20261221-agentbench-w11-public-runs.json)
used eight previously acquired [People’s Speech training files](https://huggingface.co/datasets/MLCommons/peoples_speech/tree/f10597c5d3d3a63f8b6827701297c3afdf178272/clean).
It required at least four consecutive symbols, including two separate
letters and either a digit or an internal separator such as “slash”.

Only 12 of 14,938 annotations met that criterion before exclusions.
Of the 7,467 eligible annotations, 69 contained three consecutive
letters, but only two contained a mixed sequence. Both came from
recordings already represented in earlier work. The minimum was
32 eligible sequences. No further files were requested. The labels
do not establish how the speakers pronounced the symbols.

## AgentBench W11: filtering before the acoustic clock slows — 2026-12-21

**Filtering did not protect numerical meanings.** The
[comparison](../benchmarks/results/20261221-agentbench-w11-alias-filter.json)
removed rapid changes before either or both stages that halve the
frame rate. The opposite control amplified those changes. All
conditions used the same frame times and one pass per encoder branch.

| Filter | Correct at all four offsets / 2,151 | Requests with a new wrong meaning | Developer values / 440 | Greedy general macro U-WER | New deletion spans |
|---|---:|---:|---:|---:|---:|
| None | 1,355 | 0 | 393 | 5.5373% | 0 |
| Both stages | 1,295 | 15 | 389 | 5.7912% | 12 |
| First stage | 1,344 | 11 | 388 | 5.6222% | 7 |
| Second stage | 1,332 | 10 | 395 | 5.4854% | 4 |
| Amplify at both | 1,315 | 16 | 387 | 5.8779% | 9 |

Numerical comparisons used unmodified floating-point recognition at
the same offset. General deletion counts used shipping Granite.
The second stage alone gained three developer values but lost one
in the third speaker group. Selection on other speakers gave 392
values and 354 word errors, against 393 and 348 without filtering.

## AgentBench W11: gaps between pronunciation labels — 2026-12-21

**The gaps were predictable, but the predictions did not improve
recognition.** The [timing study](../benchmarks/results/20261221-agentbench-w11-phone-gaps.json)
kept both pronunciation models fixed. It counted blank frames
between successive labels. These gaps are not measurements of how
long the speaker made each sound.

The larger fit used 1,266,819 transitions from 9,481 recordings.
On 364,983 transitions from 3,103 other recordings, knowing the
two labels improved gap prediction for both models on all four
sources. Recognition then summed over all possible timings.

| Selection | Developer word errors | Values / 440 | General macro U-WER |
|---|---:|---:|---:|
| Original search | 348 | 393 | 5.4264% |
| Pronunciation alone | 344 | 395 | 5.4062% |
| With gaps, 1,024 recordings | 345 | 395 | 5.4350% |
| With gaps, 9,481 recordings | 347 | 395 | 5.4315% |
| Selection on other groups | 347 | 394 | 5.4555% |

The two searches used different alternatives. No row above added
a general deletion span. Even with the answers available, the seven
developer settings together covered only 396 values. The minimum
for a new confirmation is 397 with a single setting and on other
speaker groups.

## AgentBench W11: estimating repeatable weight changes — 2026-12-21

**Keep the four-run mean.** The
[weight study](../benchmarks/results/20261221-agentbench-w11-delta-denoise.json)
compared three runs on the same recordings with different seeds.
It reduced changes in directions where those runs disagreed.
The fourth run used more replay and kept its quarter share.

| Developer comparison | Word errors / 11,072 | Values / 440 |
|---|---:|---:|
| Original four-run mean | 348 | 393 |
| Mean without the fourth run | 353 | 392 |
| Reduce changes by direction | 358 | 389 |
| Same total size of change per matrix, one scale | 366 | 390 |
| Restore the original size after reducing by direction | 352 | 393 |
| Selection on other speakers | 351 | 392 |

Predicting an omitted run from the other two reduced squared
weight error by 5.1% to 9.5% against their mean. A single scale
per matrix did better in all three omissions. Neither improvement
in weight prediction yielded more complete developer values.

## AgentBench W11: similar sounds in developer values — 2026-12-21

**Eleven more values were possible, but few alternatives helped.**
The [calculation](../benchmarks/results/20261221-agentbench-w11-near-sounds.json)
used the answers to measure the opportunity, not to produce text.
It allowed at most one change per recording and no lost value.
The total word error limit was 352. Sound differences came from
dictionary pronunciations, not measured speech.

| Difference from the original reading | Alternatives | Could gain a value | Could lose a value | Maximum extra values |
|---|---:|---:|---:|---:|
| Final “s” or “z” sound only | 157 | 0 | 17 | 0 |
| One sound | 1,108 | 6 | 241 | 6 |
| One or two sounds | 2,295 | 12 | 387 | 11 |
| All alternatives | 5,889 | 26 | 674 | 14 |

These sets overlap. The 11 possible gains came from 11 recordings
across all three speaker groups. Starting instead from the
[pronunciation control](#agentbench-w11-gaps-between-pronunciation-labels--2026-12-21)
with 395 values left eight possible gains within two sound changes.
This warrants testing whether the audio distinguishes those choices.

## AgentBench W11: similar words from real recordings — 2026-12-21

**The extra acoustic evidence lost five correct developer values
and gained none.** The [comparison](../benchmarks/results/20261221-agentbench-w11-natural-sounds.json)
paired words from different recordings of the same training source.
Each pair differed by one or two dictionary sounds. The model
heard each recording separately and chose between the two sounds
or sound sequences. The surrounding words could differ.

The larger fit used 32,768 pairs. Another 4,096 pairs shared
neither recording groups nor pronunciation pairs with the fit.
The check used the providers’ labels. It did not establish the
exact sounds that the speakers made.

| Input | Correct choices / 8,192 | Both directions correct / 4,096 | Developer word errors | Values / 440 |
|---|---:|---:|---:|---:|
| Pronunciation scores alone, no new model | — | — | 344 | 395 |
| Pronunciation probabilities | 7,939 | 3,844 | 353 | 390 |
| Speech spectrum | 6,737 | 2,743 | 348 | 394 |
| Both with early encoder features | 7,912 | 3,818 | 348 | 390 |

None of the six fits at 8,192 or 32,768 pairs recovered a new
value against the pronunciation scores alone. All three speaker
rotations kept those original scores. No new confirmation followed.

## AgentBench W11: similar words proposed by the recognizer — 2026-12-21

**The same model performed much worse when the recognizer supplied
the competing words.** The [comparison](../benchmarks/results/20261221-agentbench-w11-hard-phrases.json)
kept the [six models](#agentbench-w11-similar-words-from-real-recordings--2026-12-21)
fixed. Of 3,103 check recordings, 2,820 had a competing reading
within two dictionary sounds. Only the highest-ranked eligible
competitor entered the comparison.

The provider’s text and Parakeet agreed on the direction of the
change in 1,605 cases. They favored the competitor in 187 and the
original in 1,418. The combined model chose the competitor in 94
of the former and retained the original in 981 of the latter.
Giving those two rates equal weight yielded 59.72%, against
96.58% on the balanced word pairs.

Adding the original recognition score saved 72 supported word
edits but introduced 170. Across all comparisons, disagreement
with the provider increased by 130 edits. These are differences
from existing annotations and another recognizer, not verified
human error counts.

## AgentBench W11: calibrating the strongest competing reading — 2026-12-21

**The calibrated rule missed both accuracy targets.** The
[comparison](../benchmarks/results/20261221-agentbench-w11-hard-response.json)
used 5,204 training choices where the provider and Parakeet agreed
which reading had fewer word errors. It combined the original
recognition score with the three acoustic comparisons. On other
training groups it saved three supported edits but increased
disagreement with the provider by eight edits overall.

| Selection | Developer word errors | Values / 440 | General macro U-WER | New deletion spans |
|---|---:|---:|---:|---:|
| Original pronunciation and general controls | 344 | 395 | 5.3964% | 0 |
| Calibrated on 1,301 choices | 342 | 395 | 5.4004% | 0 |
| Calibrated on 5,204 choices | 344 | 394 | 5.4010% | 0 |
| Selection on other groups | 344 | 395 | 5.4089% | 0 |

With the answers available, the minimum general rate was 4.999486%.
That calculation allowed native, the checked beam and one checked
rival per recording, without new deletion spans. One extra word
error, even on the largest corpus, raises it to 5.001781%.
This is not a recognition result. No independent draw followed.

## AgentBench W11: enforcing the tokenizer’s merge order — 2026-12-21

**Removing all detected tokenization conflicts recovered no new
developer value.** Following [Vieira et al.](https://icml.cc/virtual/2025/poster/44596),
the [decoder study](../benchmarks/results/20261221-agentbench-w11-canonical-pairs.json)
checked whether the original tokenizer could produce adjacent
pieces in that order. Two pieces can conflict even if they do not
merge directly. The tokenizer can join their parts earlier.

| Search | General readings with conflicts / 1,880 | Checked general macro U-WER | Developer values / 440 |
|---|---:|---:|---:|
| Original | 30 | 5.3964% | 393 |
| Penalize direct conflicts | 23 | 5.3964% | 393 |
| Penalize conflicts in merge order | 16 | 5.3939% | 393 |
| Exclude conflicts | 0 | 5.3974% | 393 |

The check covered ordinary pieces, not special tokens or raw
byte sequences. All 10,156 raw readings agreed with independent
word-level checks. Selection on other clusters gave 5.3964%.
The penalty still left one new deletion span on the accent check.

## AgentBench W11: more frames for faster speech — 2026-12-21

**The rate estimate improved, but changing the clock lost words.**
The [experiment](../benchmarks/results/20261221-agentbench-w11-cadence.json)
tested [variable frame spacing](https://arxiv.org/abs/2509.04685)
without changing the number of encoder frames. It allocated more
frames to intervals with more predicted pronunciation labels.
Only the speech spectrum supplied that estimate during recognition.

On 85,674 intervals from 3,103 other training recordings, the
larger fit reduced squared count error by 39.2% against uniform
spacing. Energy alone reduced it by 24.7%. The counts came from
pronunciation models, not human sound timings.

| Frame spacing | Developer word errors | Values / 440 | Greedy general macro U-WER | New deletion spans |
|---|---:|---:|---:|---:|
| Uniform | 348 | 393 | 5.5373% | 0 |
| Energy alone | 359 | 391 | 5.5665% | 4 |
| Spectrum, 1,024 recordings | 365 | 386 | 5.5683% | 6 |
| Spectrum, 9,481 recordings | 367 | 387 | 5.5807% | 5 |
| Reverse allocation | 382 | 388 | 5.6535% | 4 |

The larger spectral fit lost two values in each speaker group
and recovered none. With language scores, general macro U-WER
rose from 5.3643% to 5.4273%. Both had six new deletion spans.

## AgentBench W11: isolated software pronunciations — 2026-12-21

**Too few terms recurred across recording groups.** The
[metadata audit](../benchmarks/results/20261221-agentbench-w11-libre-index.json)
checked 112,140 file titles in the
[English Lingua Libre category](https://commons.wikimedia.org/wiki/Category:Lingua_Libre_pronunciation-eng).
It compared unambiguous single-word titles with 3,489 independently
documented software spellings.

| Requirement | Minimum | Found |
|---|---:|---:|
| Terms in at least three groups | 128 | 39 |
| Distinct group and term combinations | 512 | 645 |
| Groups with at least 12 terms | 8 | 10 |
| Capital spellings in at least two groups | 24 | 3 |

The 650 eligible titles contained 444 distinct terms. A filename
does not verify the pronunciation, the speaker or the file licence.
No recordings were requested.

## AgentBench W11: keeping agreed speech in order — 2026-12-21

**Whole transcripts came closer to Qwen on all nine talks, but
technical terms missed the target.** The
[experiment](../benchmarks/results/20261221-agentbench-w11-ordered-labels.json)
kept the agreed parts of each training transcript in order.
Where the teachers disagreed, the recognizer could emit any
number of pieces, including none. The method draws on
[partial sequence training](https://arxiv.org/abs/2201.12208).

Of 4,957 training clips, 3,883 had at least one gap. The comparison
kept 138,958 of 146,449 original pieces. A control shifted the
gaps halfway along each transcript. All fits used the same batches.

| Training labels | Edits against Qwen / 28,055 | Missed terms / 886 | Unsupported terms | Misses on agreement subset / 432 |
|---|---:|---:|---:|---:|
| Stock, no training | 1,882 | 90 | 60 | 19 |
| Complete transcripts | 1,759 | 85 | 57 | 15 |
| Shifted gaps | 1,760 | 85 | 59 | 15 |
| Gaps at disagreements | 1,707 | 86 | 60 | 15 |

The reduction against Qwen was 175 edits. Resampling the nine
talks gave a 95% interval of 109 to 241 fewer edits. The term
check required at most 85 misses. These are machine comparisons,
not human accuracy. The lecture models did not advance.

## AgentBench W11: listening to a disputed phrase — 2026-12-21

**Fewer word errors did not mean more correct values.** The
[listening comparison](../benchmarks/results/20261221-agentbench-w11-listening.json)
asked a second recognizer to score 5,889 alternatives in 1,773
regions. [Cohere Transcribe 2 Nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano/tree/d99838e261282b5198596c33d7a106ca66230ff0)
scored the original and each alternative twice. The second pass
hid the disputed interval from the decoder. The surrounding
encoder states could still contain information about that speech.

| Open developer comparison | Edits / 11,072 words | Values / 440 | Recordings with every value / 91 |
|---|---:|---:|---:|
| Original beam | 348 | 393 | 54 |
| Difference between the two scores, weight 0.25 | 337 | 392 | 55 |
| Full window alone, weight 0.25 | 325 | 393 | 54 |
| Full window alone, weight 0.50 | 317 | 395 | 55 |
| Selection on other speakers | 326 | 393 | 54 |

Speaker-held selection gained five values and lost five. The
paired 95% interval was 6 to 38 fewer word edits. No rule
recovered the 399 values required to train a smaller model.
The Nano release, stock model and language model alone took
1,609,221,631 bytes. This two-encoder comparison cannot qualify.

## AgentBench W11: learning corrections in context — 2026-12-21

**The gain on one training source did not transfer to general speech.**
The [comparison](../benchmarks/results/20261221-agentbench-w11-conditional-corrections.json)
used 1,950 recordings totaling 7.27 hours. The partial target left
gaps where Parakeet disagreed with a corrected transcript. The
conditional fit learned the extra information in the corrections
beyond the words already supported by both recognizers.

| Training, with the same language model | Edits on separate source checks / 76,149 words | General macro U-WER | New deletion spans |
|---|---:|---:|---:|
| Stock | 4,509 | 5.3643% | 6 |
| Complete transcripts | 4,323 | 5.6425% | 17 |
| Partial transcripts | 4,246 | 5.5153% | 5 |
| Conditional corrections | 4,317 | 5.4641% | 7 |

On 3,103 separate recordings, the conditional fit removed 223
disagreements with People's Speech labels but added 31 across
the other three sources. These are provider comparisons, not
verified human accuracy. On the nine natural December sets, the
paired 95% interval was 0.02 to 0.19 points worse than stock.
The smaller fit on 487 clips also increased general errors.
Deletion spans compare each reading with native Granite.

## AgentBench W11: adjusting the spectrum of each reading — 2026-12-21

**The adjustment did not improve recognition on other readers.**
The [experiment](../benchmarks/results/20261221-agentbench-w11-equalizer.json)
measured how eight small changes to the frequency bands affected
recognition loss on 6,087 pairs of readings. It learned an adjustment
from differences between people reading the same words. Recognition
then used only the current recording, with no second pass.

| With language scores | Word errors / 40,046 | Correct recordings / 3,980 | Prompts correct for all readers / 1,356 |
|---|---:|---:|---:|
| Stock | 860 | 3,410 | 1,009 |
| Matched, 1,521 pairs | 866 | 3,401 | 1,002 |
| Matched, 6,087 pairs | 866 | 3,404 | 1,005 |
| Same recordings without pairing | 868 | 3,400 | 1,000 |
| Shuffled pairs | 866 | 3,403 | 1,003 |
| Inverted adjustment | 872 | 3,403 | 1,001 |

The larger matched fit gained 16 correct recordings and lost 22.
Resampling the 84 readers gave a 95% interval from 15 fewer word
errors to 26 more. Without language scores, errors rose from 962
to 979. Neither size advanced to the general benchmark.

## AgentBench W11: hearing the boundaries of technical terms — 2026-12-21

**The recognizer missed fewer terms but added unsupported words.**
The [comparison](../benchmarks/results/20261221-agentbench-w11-junctures.json)
used 16,463 spellings from public documentation. On 69 of 1,563
lecture clips, the search offered a different number of words in
a short phrase. Two pronunciation models scored the word count
without requiring a particular pronunciation inside that phrase.

| Recognition rule | Misses against Qwen / 886 | Unsupported | Misses on agreement subset / 432 | Unsupported |
|---|---:|---:|---:|---:|
| Stock beam | 90 | 60 | 19 | 13 |
| Prefer documented terms by 1.5 nats | 82 | 82 | 18 | 16 |
| Require odds of at least four in both models | 87 | 64 | 18 | 14 |

Both models supported 14 changes. Against Qwen, these gained
four terms and lost one. Neither machine comparison met the
requirement for no increase in unsupported terms. No general
or independent lecture evaluation followed.

## AgentBench W11: alternative pronunciations — 2026-12-21

**No alternative pronunciation changed the selected text.** The
[study](../benchmarks/results/20261221-agentbench-w11-pronunciation-variants.json)
kept both pronunciation models fixed. It summed the probabilities
of all permitted readings of a sentence, including different ways
to say letters and numbers. After removing stress marks, 8,175 of
126,052 dictionary words had more than one pronunciation.

On developer speech, 49 of 5,889 alternatives changed their score
relative to the original by more than one nat. All six pronunciation
rules still gave the same text on every recording. They retained
344 word errors and 395 of 440 values. On general speech, the
same rules gave 5.4062% macro U-WER with no new deletion spans.
Selection on other recording groups gave 5.4065%.

## AgentBench W11: spoken file names and options — 2026-12-21

**Too few written values had matching captions.** The
[metadata pilot](../benchmarks/results/20261221-agentbench-w11-radio-metadata.json)
selected 96 programming episodes from the
[Hacker Public Radio archive](https://hackerpublicradio.org/eps/index.html).
It checked the licence of each episode separately from the
[site default](https://hackerpublicradio.org/about.html#free_culture).

The notes supplied 215 episode and value combinations in 34 shows.
Only 13 shows supplied subtitles through the permitted links.
They covered at most 78 combinations in nine contributor groups.
The minimum was 128 matches in 12 groups.

Each available subtitle file had at least one timing problem.
Keeping individually valid segments instead of requiring a complete
file gave 13 matches in 2,523 segments. Eleven matches included
spoken punctuation. These were automatic captions, not verified
readings. No recordings were requested.

## AgentBench W11: when the room microphone falls behind — 2026-12-21

**A delay within one meeting hid most of the benefit of a second
microphone.** The [signal comparison](../benchmarks/results/20261221-agentbench-w11-room-delay.json)
checked all 5,000 [paired AMI recordings](#w11-matched-ami-microphones).
The room signal lagged the headset by 172 to 178 ms in 71 check
recordings. Both halves of each recording confirmed the delay.
The median delay of that entire meeting was less than 5 ms.

| Greedy recognition on 1,768 pairs | Word edits / 26,266 | Correct recordings |
|---|---:|---:|
| Room microphone | 2,282 | 816 |
| Headset | 1,380 | 1,020 |
| Reduce room sound using the original timestamps | 2,653 | 849 |
| Reduce room sound using each pair's measured delay | 2,003 | 876 |

The second comparison followed the timing investigation. On the 71
affected recordings, edits fell from 736 to 90 after alignment.
Across all six meetings, the reduction against the room microphone
alone was 12.2%, below the 15% requirement. No single-input model
was trained. The six meetings share participants. The test needed
both signals and does not measure the [shipping recognizer](asr.md).

## AgentBench W11: sound shared by two microphones — 2026-12-21

**The phase comparison removed 80 word errors but gave only one
more correct recording.** The
[experiment](../benchmarks/results/20261221-agentbench-w11-shared-phase.json)
reduced room sound where the signals lost coherence across seven
successive frames. It kept the room waveform unchanged for all
18 recordings without a confirmed delay.

On the same 1,768 pairs, this gave 2,202 word edits against 2,282
on the room microphone alone. Reordering the same reductions by
amplitude similarity gave 2,217. Neither matched the 2,003 edits
from [aligned level differences](#agentbench-w11-when-the-room-microphone-falls-behind).
The 3.5% reduction missed the 15% requirement for training.

## AgentBench W11: sensitivity to individual training runs — 2026-12-21

**Omitting one run at a time did not identify enough corrections.**
The [comparison](../benchmarks/results/20261221-agentbench-w11-omit-runs.json)
kept the heavy replay run at one quarter of the total weight.
It omitted each of three matched runs in turn and recomputed
the probability of every competing sequence across all timings.
All three choices agreed in 1,695 of 1,773 regions.

| Open developer comparison | Word edits | Values / 440 | Recordings with every value / 91 |
|---|---:|---:|---:|
| Original beam | 348 | 393 | 54 |
| Jackknife estimate of the ranking | 352 | 393 | 54 |
| Majority of the three omissions | 346 | 395 | 56 |
| Selection on other speakers | 346 | 394 | 55 |

Both majority gains came from one speaker group. Even with
the answers available, all nine rules together covered only
395 values. The test needed several sets of model weights.
It did not qualify a compact recognizer.

## AgentBench W11: independent sounds from the waveform — 2026-12-21

**A second phoneme model saved four word edits but lost one
complete value.** The [comparison](../benchmarks/results/20261221-agentbench-w11-waveform-phones.json)
used [Facebook's Wav2Vec2 phoneme model](https://huggingface.co/facebook/wav2vec2-lv-60-espeak-cv-ft/tree/ae45363bf3413b374fecd9dc8bc1df0e24c3b7f4)
to score existing readings directly from recorded sound. All
19,294 candidate pronunciations fit its alphabet and time limits.

| Selection | Developer word edits | Values / 440 | General macro U-WER |
|---|---:|---:|---:|
| Original pronunciation models | 344 | 395 | 5.4062% |
| Independent waveform model | 347 | 395 | 5.4145% |
| Both sources | 340 | 394 | 5.4123% |
| Selection on other groups | 343 | 394 | 5.4124% |

General speech used the checked local alternatives. None of these
rules added a deletion span. The waveform model alone exceeded
1 GB, and the comparison missed both requirements for teaching
a smaller model.

## AgentBench W11: limits of mixing pronunciation scores — 2026-12-21

**No fixed pair of nonnegative weights can reach 397 developer
values on these alternatives.** The
[feasibility analysis](../benchmarks/results/20261221-agentbench-w11-pronunciation-bound.json)
kept the 5,889 alternatives and the two
[pronunciation scores](#agentbench-w11-independent-sounds-from-the-waveform)
fixed. It accounted for every possible ranking winner, including
ties, across all finite nonnegative weights.

The 91 recordings had 1,875 distinct possible readings in total.
Two independent calculations put recovery at **at most 396 of 440**
even without limiting word errors. One allowed a different mix for
each recording as long as the sum of the weights stayed fixed.

Choosing both weights separately for each recording with the
answers available could cover 403 values within 352 word errors.
That is not a recognition result. The limit does not apply to
other acoustic scores or a different set of alternatives.

## AgentBench W11: limits of fixed general decoder weights — 2026-12-21

**No fixed weighting reaches 5.00% on the existing two-frame
search.** The [analysis](../benchmarks/results/20261221-agentbench-w11-decoder-weight-bound.json)
kept every token sequence in the
[local search](#agentbench-w11-reopening-local-frame-choices).
It covered every positive acoustic weight, every nonnegative
language weight and both signs of the word and token bonuses.
Even ties could favor the reference.

| Natural December speech | Sequences | Lower bound on macro U-WER | Independent lower bound |
|---|---:|---:|---:|
| Before the lexical check | 107,547 | 5.0006% | 5.0013% |
| After the lexical check | 72,927 | 5.0084% | 5.0090% |

Both calculations rounded the bounds down for display. They
stopped when every remaining region of weights excluded success.
The bounds are not measured recognition rates. Neither calculation
required deletion safety or counted synthetic controls. The result
does not cover a different search, input-dependent weights or a
separate decision to keep the original reading.

## AgentBench W11: language strength for each recording — 2026-12-21

**Even knowing the answers could not get the checked search below
5%.** The [analysis](../benchmarks/results/20261221-agentbench-w11-language-strength.json)
varied one multiplier on the combined language score and token
bonus separately for each recording. It always allowed the original
reading. Both columns exclude new multiword deletion spans.

| Multiplier | Minimum macro U-WER before lexical check | Minimum after lexical check |
|---|---:|---:|
| Zero to twice the original | 5.1088% | 5.2570% |
| Any nonnegative value | 4.8112% | 5.0128% |

These are reference-selected minima, not recognition rates.
Only 74 natural recordings could improve within the proposed
range after both checks. The experiment stopped before estimating
a multiplier from the recording.

## AgentBench W11: searching from both ends — 2026-12-21

**Searching from the end changed few decisions.** The
[experiment](../benchmarks/results/20261221-agentbench-w11-backward-search.json)
used the same language model in both directions. It joined partial
readings near an uncertain frame and scored each complete sequence
over all its possible timings. The two directions agreed on 85 of
91 developer recordings and 1,863 of 1,880 general inputs.

| Search | Developer word edits | Values / 440 | General macro U-WER | After lexical check |
|---|---:|---:|---:|---:|
| Forward | 348 | 393 | 5.3547% | 5.3964% |
| Backward | 351 | 392 | 5.3621% | 5.4055% |
| Both directions and joined readings | 350 | 393 | 5.3505% | 5.4014% |

All three general searches had six new deletion spans before
the lexical check and none after it. Choosing among the checked
readings with the answers available could give 3.9534%. That
is a limit on the alternatives, not the result of a recognizer.

## AgentBench W11: estimating the recognizer’s own token frequencies — 2026-12-21

**Replacing the token bonus lost eleven developer values.** The
[experiment](../benchmarks/results/20261221-agentbench-w11-event-prior.json)
estimated how often each token followed another in the recognizer’s
output. It used the probabilities of all timings on the retained
labels of 9,481 real and 2,849 synthetic training recordings.
It discounted frequent transitions when applying the language model.

| Rule | Developer word edits | Values / 440 | General macro U-WER after lexical check |
|---|---:|---:|---:|
| Original bonus | 348 | 393 | 5.3964% |
| Single-token frequencies | 357 | 391 | 5.4266% |
| Pairs on the most likely frame paths | 398 | 383 | 5.4337% |
| Pairs across all timings | 393 | 382 | 5.4301% |

The last rule also increased missed values from 462 to 473 on
882 separate synthetic recordings. None of the checked rules
introduced a new multiword deletion on general speech.

### Offline search throughput

Ten Mac workers ran 35,736 searches on 5,956 saved inputs in
54.71 seconds, excluding startup. Search and conversion to text took
98% of the measured time inside the workers. On the same 60 short
training clips, ten workers took 0.34 seconds on average, against
0.65 seconds for five. The two orders gave identical text. This
measures research throughput, not application latency.

## AgentBench W11: faster offline search — 2026-12-21

**The [optional CPU kernel](#w11-parallel-search-on-saved-predictions)
preserved all 35,736 previous results.** It also reproduced all
29,898 lexical decisions. The [comparison](../benchmarks/results/20261221-agentbench-w11-parallel-beam.json)
kept the Python language and spelling rules unchanged.

| Training speech | Python | Compiled search | Throughput ratio |
|---|---:|---:|---:|
| Natural | 0.344 s | 0.100 s | 3.43 |
| Synthetic | 1.108 s | 0.291 s | 3.80 |

Each time is the mean of two runs in opposite orders, with
ten workers, 60 recordings and six searches per recording.
Every timed token sequence matched. The comparison includes
loading the saved predictions, not recognition from audio.
It does not measure training or application speed.

The first timings coincided with a separate file transfer. The
[repeat](../benchmarks/results/20261221-agentbench-w11-source-agreement.json)
after that transfer gave throughput ratios of 3.72 for natural
speech and 3.34 for synthetic speech, with the same decisions.

## AgentBench W11: agreement between training sources — 2026-12-21

**Reducing conflicts between training sources did not improve
general recognition.** The [comparison](../benchmarks/results/20261221-agentbench-w11-source-agreement.json)
used 1,950 earlier corrections. It compared pooling, equal source
weights and removing the part of each update that opposed the other
sources. The two AMI microphones counted as one source.

| Training | Disagreements on 3,103 training checks | General macro U-WER | New deletion spans |
|---|---:|---:|---:|
| Stock | 4,509 | 5.3643% | 6 |
| Pooled | 4,301 | 5.6360% | 17 |
| Equal weights | 4,386 | 5.6111% | 14 |
| Projected updates | 4,377 | 5.6118% | 14 |

Compared with stock, projection removed 204 word disagreements
on People’s Speech but added 22 on VoxPopuli and 50 on AMI.
Those are comparisons with provider text. The measured general
regression was 0.248 points, with a paired 95% interval of
0.13 to 0.37 points.

## AgentBench W11: reusing frozen speech features — 2026-12-21

**All 1,341,298 frame predictions matched the original label order
and scores.** The [CUDA comparison](../benchmarks/results/20261221-agentbench-w11-cuda-transfer.json)
kept the 24 highest scores on the GPU and checked the next score
for a tie. Only 167 frames needed full scores on the CPU to
preserve its tie order. The explicit score and index transfers
fell from 87.90 GB to 0.275 GB. On a 1,656-frame training batch,
this extraction ran 4.78 times as fast in the two-order comparison.

The 6,933 recordings required 157.45 seconds to read and encode.
Reloading, checking and returning their saved features to the GPU
took 5.94 seconds with a warm cache. The full-precision cache
occupies 6.86 GB on the research host. It separates training,
training checks and general speech. Reuse requires the same frozen
encoder, input identities, batch layout and precision. These are
research stage times, not application measurements.

## AgentBench W11: technical sequences in research meetings — 2026-12-21

**The training annotations had 190 eligible turns, fewer than the
640 needed.** The [supply check](../benchmarks/results/20261221-agentbench-w11-meeting-supply.json)
used the [ICSI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/icsi/)
under [CC BY 4.0](https://groups.inf.ed.ac.uk/ami/icsi/license.shtml).
It counted 121,267 segments in the 70 meetings on the
[training list](https://lhotse.readthedocs.io/en/latest/_modules/lhotse/recipes/icsi.html).
It excluded digit exercises, overlapping speech and incomplete turns.

Of the 190 turns, 187 contained separated initials and three
combined letters and digits. The proposed training and check
groups shared no participant keys or complete texts, but shared
nine meetings and 13 target sequences. No audio was acquired.

## AgentBench W11: feedback at the edges of a sound — 2026-12-21

**Counting each run of repeated labels once gained one developer
value in one speaker group.** The [comparison](../benchmarks/results/20261221-agentbench-w11-event-feedback.json)
fed the middle of the recognizer the probability of starting
or ending a run instead of repeating the same label. The mean
of the two estimates recovered 394 of 440 values with 347 edits.
Selection on other speakers returned 393 with 348 edits.

On general speech the mean gave 5.3597% against 5.3643% for the
original beam. Both had six new deletion spans. All 2,062 original
prediction files matched, and the accelerated search matched
the Python decoder on all 2,067 token comparisons.

## AgentBench W11: separating label choice from word starts — 2026-12-21

**Most of the gain against training transcripts came from changing
the probability of groups, not from choosing a better label
within a group.** The [comparison](../benchmarks/results/20261221-agentbench-w11-group-mass.json)
separated blanks, muted labels, word starts and continuations.
It used the same correction learned from 1,950 recordings.

| What changed | Provider disagreements | General macro U-WER | New deletion spans |
|---|---:|---:|---:|
| Nothing | 4,509 | 5.3643% | 6 |
| Only the label within each group | 4,528 | 5.4560% | 8 |
| Only group probabilities | 4,343 | 5.6579% | 17 |
| Both | 4,323 | 5.6425% | 17 |

Neither component improved general recognition. The research
host reused the saved features and ran the beam beside the
predictions. It sent 2.20 MB of distinct readings and indices
instead of the 341.05 MB of frame scores. All 29,898 original
control readings matched.

## AgentBench W11: checking a recording-specific update — 2026-12-21

**The numerical check stopped the experiment before recognition.**
The [test](../benchmarks/results/20261221-agentbench-w11-entropy-proof.json)
asked whether confident frames could guide a change to the same
recording. Metal and CPU gradients agreed in direction. The slope
estimated from two points differed by 2.90% from the local
derivative, above the 2% limit.

With double precision throughout, the difference was still 2.88%.
Halving the distance twice reduced it to 0.76% and then 0.19%.
The slope varied across the interval. These checks did not change
the original acceptance rule or produce an accuracy measurement.

## AgentBench W11: training on complete spellings — 2026-12-21

**Allowing different token sequences for one spelling helped
on the training checks but not on general speech.** The
[experiment](../benchmarks/results/20261221-agentbench-w11-surface-training.json)
kept every space, digit, punctuation mark and operator in each
target. The last condition also accepted upper and lower case
for ASCII letters. All three updates used the same 1,950 examples.

| Training target | Provider disagreements | General macro U-WER | New deletion spans |
|---|---:|---:|---:|
| Stock, no update | 4,509 | 5.3643% | 6 |
| One token sequence | 4,323 | 5.6425% | 17 |
| All sequences with the same spelling | 4,305 | 5.6147% | 17 |
| Also accept either letter case | 4,309 | 5.6320% | 19 |

Outside People’s Speech, the last condition added 84 disagreements
against stock. All 29,898 original control readings matched.
With the saved features, the four new training runs took 89.2 seconds.
Generating predictions for seven arms took 27.3 seconds and
searching them took 25.8 seconds. These times exclude setup.

## AgentBench W11: initials and full names in the same talk — 2026-12-21

**No eligible pair occurred in a single training talk.** The
[supply check](../benchmarks/results/20261221-agentbench-w11-initialism-supply.json)
found 82 unambiguous definitions in 27,009 distinct software
documents. It required two recognizers to agree on the short form
and on the full name in separate clips from one talk.

The existing word-run fingerprints reproduced all 11,679 FOSDEM
training admissions without reading evaluation text. Seven
eligible clips had full names and 68 had short forms. Two codes
occurred in both forms, but only across different talks. This
measures machine text, not how the presenters pronounced a name.

## AgentBench W11: guiding the search before a word ends — 2026-12-21

**The eight-recognizer teacher narrowly crossed 5% but failed
its safety and accuracy requirements.** This [diagnostic](../benchmarks/results/20261221-agentbench-w11-teacher-prefix.json)
used agreement between earlier recognizers to guide the stock
beam before it discarded alternatives. Each final reading had
to come from the original acoustic predictions.

| Guide | General macro U-WER | New multiword deletion spans |
|---|---:|---:|
| At word completion | 5.058903% | 3 |
| While the word is incomplete | 4.999407% | 4 |
| Incomplete word with the original lexical check instead | 5.166229% | 1 |

The first two rules protected digit and negation markers and
rejected deletions that any of the eight readings revealed.
Even one more error on the largest natural source would put
the second result above 5%. The teacher needed at most 4.90%
with no new spans to justify training. It is not a single
recognizer and cannot start an independent qualification draw.

## AgentBench W11: distance within an attention window — 2026-12-21

**Keep the original distances.** This [test](../benchmarks/results/20261221-agentbench-w11-distance-cues.json)
changed how the last eight layers looked up the separation
between frames. It left the audio, frame times and boundaries
of each 128-frame window unchanged.

| Distance scale | Developer word edits | Values / 440 | General macro U-WER | New deletion spans |
|---|---:|---:|---:|---:|
| Original | 348 | 393 | 5.3643% | 6 |
| Three quarters | 375 | 386 | 5.3916% | 10 |
| Five quarters | 363 | 390 | 5.3744% | 6 |
| Zero | 509 | 377 | 7.0043% | 16 |

The three-quarter scale gained two values and lost nine.
All three speaker rotations kept the original distances.

## AgentBench W11: when to apply the spelling penalty — 2026-12-21

**Earlier spelling checks recovered no additional developer
values.** The [comparison](../benchmarks/results/20261221-agentbench-w11-spelling-lookahead.json)
applied the penalty while a word was still incomplete, but
only when no continuation could avoid it. Completed sequences
kept their original scores.

The change left all 882 synthetic checks unchanged. It saved
one word edit on the 91 developer recordings. Both the original
and early checks recovered 393 of 440 values. Applying a
provisional penalty even on prefixes that could become known
words did not raise this count.

## AgentBench W11: reusing words from the same request — 2026-12-21

**Literal repetition cannot supply 397 developer values on the
current alternatives.** The [bound](../benchmarks/results/20261221-agentbench-w11-copy-capacity.json)
allowed a new spelling only if the original reading contained
it elsewhere as one or more complete words. It ignored spaces
and case and required at least three letters or digits.

Of 5,889 alternatives, 400 qualified. With the answers available,
earlier words alone could support at most 393 of 440 values.
Later words alone could support 394. Using both directions and
combining changes could support at most 395, even without a
word-error limit. That bound credited every value on the one
recording with too many combinations to enumerate. No selector
was trained.

## AgentBench W11: protecting already correct speech — 2026-12-21

**Protecting uncertain but correct readings did not restore general
accuracy.** The [comparison](../benchmarks/results/20261221-agentbench-w11-unchanged-speech.json)
paired 562 training corrections with separate readings from the
same source and duration range. On those readings, Granite,
Parakeet and the provider agreed on the normalized words.

| Additional speech during training | Provider disagreements | General macro U-WER | New deletion spans |
|---|---:|---:|---:|
| Stock, no training | 4,509 | 5.3643% | 6 |
| Corrections alone | 4,398 | 5.4394% | 5 |
| Random correct readings | 4,375 | 5.5145% | 7 |
| Most uncertain correct readings | 4,368 | 5.5148% | 6 |

The last rule saved 186 discrepancies on People’s Speech but
added 45 elsewhere. The general regression was 0.151 points,
with a paired 95% interval of 0.04 to 0.29 points.

## AgentBench W11: padding at the end of speech — 2026-12-21

**A second padding mask did not change the upper encoder.**
The [boundary check](../benchmarks/results/20261221-agentbench-w11-padding-boundary.json)
found zeros at all 91,422,720 padded positions inspected before
temporal convolution. Clearing those positions again or changing
their inputs before the existing mask left all 36 prediction
tables unchanged. Deliberately changing the zeros after masking
affected the last three frames or fewer in all 160 padded
test cases.

Processing one recording at a time was not numerically identical
to processing batches. Only ten tables matched byte for byte.
The largest hidden-state difference was 0.00654, above the 0.001
warning level. Four lower-ranked label positions changed, but
the first label matched on all 8,980 frames. This check did not
measure word errors.

## AgentBench W11: keeping native words near disagreements — 2026-12-21

**The eight-recognizer vote still lost two reference spans
after local protection.** The [comparison](../benchmarks/results/20261221-agentbench-w11-local-conservation.json)
kept original word forms and aligned each recording without its
reference. It tested whether to use these votes for training,
not whether to run eight recognizers on the device.

| How the vote was constrained | General macro U-WER | New deletion spans |
|---|---:|---:|
| No protection | 4.7259% | 14 |
| Keep digits and negation markers | 4.7418% | 13 |
| Also protect supported words and losses of two or more words | 4.7624% | 8 |
| Never shorten a changed passage | 4.8659% | 4 |
| Also keep native wording around conflicting word counts | 4.9706% | 2 |
| Restore the entire recording instead | 5.0466% | 2 |

The local rule changed 327 recordings without deleting a word
relative to the native output. One insertion and a separate
set of three substitutions each exposed a new two-word deletion
when aligned to the reference. Both recordings had fewer word
errors overall. All three cluster selections kept native speech
recognition at 5.5538%. No student was trained.

## AgentBench W11: characters from a separate waveform encoder — 2026-12-21

**Neither layer supplied enough additional complete values.**
The [experiment](../benchmarks/results/20261221-agentbench-w11-waveform-characters.json)
kept [Wav2Vec2 Base 960h](https://huggingface.co/facebook/wav2vec2-base-960h/tree/22aad52d435eb6dbaf354bdad9b0da84ce7d6156)
frozen. Identical character readouts learned from 712 or 2,849
synthetic recordings. The 882 synthetic checks came from 149
other voices. Each proposed change was scored as a complete
utterance, with all character alignments included.

| Additional score | Missed synthetic values of 1,537 | Developer word edits | Recovered of 440 |
|---|---:|---:|---:|
| Original reading | 462 | 348 | 393 |
| Original alternative margins alone | 461 | 351 | 393 |
| Publisher readout | 459 | 350 | 394 |
| Layer 6, smaller fit | 458 | 346 | 395 |
| Layer 12, smaller fit | 460 | 348 | 395 |
| Layer 6, full fit | 456 | 346 | 395 |
| Layer 12, full fit | 460 | 348 | 395 |

The full layer 6 fit saved six synthetic misses against a
requirement of 24. It favored a correcting alternative for ten
of the 18 missed developer values that a single change could
recover. It also favored damaging alternatives for 38 correct
values. Selection on other speakers recovered 395 values with
347 word edits. Even with the answers, the seven outputs together
contained only 395 values. The two-model comparison exceeds the
device budget. No student was trained.

## AgentBench W11: changing a word without moving it — 2026-12-21

**The original emission times leave enough choices to test a
word classifier.** The [supply check](../benchmarks/results/20261221-agentbench-w11-clock-supply.json)
kept one competing spelling per eligible word. It changed one
label across its entire run of frames, preserving blank frames,
repeats and word boundaries.

The provider and Parakeet had to agree under every minimum-cost
alignment. They supported 259 changes and 13,989 original words
on 9,481 training recordings. On 3,103 separate recordings they
supported 100 changes and 5,011 original words. These are counts
of agreement, not human verification.

With the reference available, combinations of 3,653 alternatives
on the December screen could reach 4.7852% general macro U-WER
without new multiword deletion spans. That calculation kept
15 recordings with more than 4,096 combinations unchanged.
Giving those recordings zero errors instead yielded an optimistic
bound of 4.5905%. Neither number measures recognition.

## AgentBench W11: when a teacher also misses a word — 2026-12-21

**Testing for a missing word removed the new deletion spans but
left general macro U-WER above 5%.** The [comparison](../benchmarks/results/20261221-agentbench-w11-omission-uncertainty.json)
treated each of eight readings as potentially incomplete.
It tested every insertion position with each word in the panel
and one unknown word. These probes only tested alignments.
They could not add words to a transcript.

| Protection on the eight readings | General macro U-WER | New deletion spans |
|---|---:|---:|
| Keep digits and negation markers | 4.7418% | 13 |
| Also check losses under all best alignments | 4.7745% | 6 |
| Also allow for one missing word | 5.0501% | 0 |

The last check ruled out another 433 combinations. In 175 cases
the unknown word alone did not reveal the risk. All three cluster
selections chose this rule. It improved on native recognition by
0.504 percentage points but missed the 4.90% requirement for a
training teacher.

## AgentBench W11: the last encoder block — 2026-12-21

**Amplifying the last block’s preference between labels lost
two developer values.** The [comparison](../benchmarks/results/20261221-agentbench-w11-last-block.json)
kept the blank probability unchanged at every frame. It compared
amplification with reversing the adjustment and with changing
only the spread of the scores.

| Adjustment | General macro U-WER | New deletion spans | Developer edits | Recovered of 440 |
|---|---:|---:|---:|---:|
| Original beam | 5.3643% | 6 | 348 | 393 |
| Amplify | 5.3978% | 9 | 355 | 391 |
| Reverse | 5.3686% | 7 | 351 | 393 |
| Spread only | 5.3625% | 6 | 349 | 393 |

The first run hit the memory limit before decoding. The repeat
used fixed groups of 128 frames under the same limit and matched
all 7,805 earlier files byte for byte. All speaker selections
kept the original beam. All general cluster selections kept
native recognition.

## AgentBench W11: agreement on when a word was spoken — 2026-12-21

**Agreement on timing did not improve word selection.** The
[classification trial](../benchmarks/results/20261221-agentbench-w11-clock-affinity.json)
used the [fixed word positions](#agentbench-w11-changing-a-word-without-moving-it--2026-12-21).
It compared scoring each encoder depth independently with also
measuring how often both depths favored the same alignment.

| Evidence at full training size | Provider disagreements | General macro U-WER | New deletion spans |
|---|---:|---:|---:|
| Original reading | 4,511 | 5.5538% | 0 |
| Original margin and language scores | 4,499 | 5.5207% | 0 |
| Also use both depths independently | 4,536 | 5.5147% | 1 |
| Also use timing agreement | 4,536 | 5.5147% | 1 |

Timing agreement changed two of the 3,103 training checks but
none of the 1,880 general readings. Selection on other recording
groups gave 5.5264% and one new deletion span. The timing check
used the floating-point model in addition to the native output.

## AgentBench W11: compact four-gram storage — 2026-12-21

**The [packed model](#w11-compact-language-scores) saved 91,159,728
bytes without changing any of 5,956 search results.** The
[comparison](../benchmarks/results/20261221-agentbench-w11-compact-routes.json)
checked all 16,590,743 stored n-grams and a missing continuation
for every one of the 9,195,718 nonempty histories. Every decoded
token and all 4,983 lexical decisions matched.

| Research files | Original bytes | Packed bytes |
|---|---:|---:|
| Routes four-gram | 187,902,294 | 96,742,566 |
| With switched recognizer and spelling list | 929,041,049 | 837,881,321 |

This leaves 162,118,679 bytes under the file limit. The comparison
does not establish the speed of a native decoder.

## AgentBench W11: identifier and dictation licences — 2026-12-21

**Neither release was admitted.** The [source check](../benchmarks/results/20261221-agentbench-w11-dictation-rights.json)
found a noncommercial licence on both the [Sheffield Numbers
Spoken Language Corpus](https://doi.org/10.15131/shef.data.19673772.v3)
and [Voice Arena Dictation](https://huggingface.co/datasets/VoiceArena/Dictation_Dataset/tree/ab671bb28d33defac2955fda2a588e75599a368b).
Voice Arena also publishes only a test partition. No recordings
or individual annotations were requested.

## AgentBench W11: listening for a phrase inside a request — 2026-12-21

**Allowing unrelated speech outside the phrase saved one word
edit but no additional values.** The [comparison](../benchmarks/results/20261221-agentbench-w11-anchored-phones.json)
kept both pronunciation models fixed. It scored the probability
that a proposed phrase occurred at least once, counting overlapping
occurrences only once per possible reading.

| Speech required to match | Developer edits | Recovered of 440 |
|---|---:|---:|
| Whole recording | 344 | 395 |
| Changed words alone | 345 | 394 |
| Changed words and one common word on each side | 343 | 395 |

Selection on other speakers gave 346 edits and 394 values.
Only one of the three speaker groups gained a value.

## AgentBench W11: compact scoring of speech alternatives — 2026-12-21

**The files fit, but the scoring change failed its accuracy checks.**
The [experiment](../benchmarks/results/20261221-agentbench-w11-compact-language.json)
stored [SmolLM2-135M](https://huggingface.co/HuggingFaceTB/SmolLM2-135M/tree/93efa2f097d58c2a74874c7e644dbc9b0cee75a2)
in 138,771,825 bytes including scales and tokenizer files. It
scored existing alternatives only. Replaying all 5,889 language
differences with the [compact four-gram](#w11-compact-language-scores)
reproduced both fixed decisions on every developer recording.

With the switched recognizer, spelling list, speech readout and
span detector, the measured files total 984,099,484 bytes.
The test restored the packed weights to floating point for scoring.
It did not measure resident memory or native latency.

When the span detector protected structured values, both precisions
gave 327 word edits and 393 of 440 values. Without that protection,
the fixed language adjustment went from 346 to 347 edits. It lost
one correct value and gained another.

## AgentBench W11: scoring a gap with words on both sides — 2026-12-21

**Right context recovered one developer value but added one word
edit.** The [comparison](../benchmarks/results/20261221-agentbench-w11-infill.json)
used [Qwen2.5-Coder-0.5B](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B/tree/8123ea2e9354afb7ffcc6c8641d1b2f5ecf18301)
to score existing acoustic alternatives. It used the publisher’s
[infill order](https://github.com/QwenLM/Qwen2.5-Coder/blob/f20915b7/examples/Qwen2.5-Coder-fim.py)
without generating text. Each reading was scored with and without
the following words. The change in odds favored 394 of 440 values
at 349 word edits. Selection on other speakers gave 393 values
at 351 edits.

On the checked general alternatives, the same rule gave 5.4167%
macro U-WER without new deletion spans. All three group selections
preferred the earlier checked beam at 5.3964%. Neither cleared
the 4.90% requirement for a training teacher.

## AgentBench W11: mixing portions of completed readings — 2026-12-21

**Even a selector that knew the answers could recover only 395
of 440 values.** The [bound](../benchmarks/results/20261221-agentbench-w11-arbitration-bound.json)
allowed any combination of the portions already selected by the
pronunciation and label-history decoders. It tested each resulting
request as a whole.

The acoustic alternatives gave 377 combinations across 91 requests.
Adding the compact language decisions raised the count to 1,313.
All combinations were checked. Neither set could reach 397 values,
even without a word-error limit. No selector was fitted.

## AgentBench W11: mixing compact acoustic scores — 2026-12-21

**No fixed nonnegative weights on the pronunciation and label-history
scores could recover 397 developer values.** The [weight analysis](../benchmarks/results/20261221-agentbench-w11-compact-mixture-bound.json)
combined scores before choosing a word, rather than combining
the portions already chosen by each decoder.

Two independent calculations found the same 52,323 possible
decision patterns over all 91 recordings, including ties. Even
without an edit limit, the maximum was 396 of 440 values. The
prespecified equal mixture recovered 395 with 340 word edits.
Selection on other speakers recovered 395 with 344 edits.

## AgentBench W11: groups of 64 language weights — 2026-12-21

**Smaller groups reproduced every decision with span protection,
but not the other language decisions.** The [comparison](../benchmarks/results/20261221-agentbench-w11-grouped-language.json)
kept the [earlier scoring rules](#agentbench-w11-compact-scoring-of-speech-alternatives--2026-12-21).
It stored one scale per 64 weights instead of one per row.
Mean absolute error in 5,889 score differences fell from 0.20895
to 0.15161 nats. The files total 991,688,935 bytes.

With span protection the result stayed at 327 word edits and
393 of 440 values. Without that protection the fixed rule added
one word edit, as did selection on other speakers. No individual
value was lost relative to the original floating-point scores.

## AgentBench W11: limiting extra labels on room recordings — 2026-12-21

**Fewer insertions came at the cost of more deletions.** The
[paired study](../benchmarks/results/20261221-agentbench-w11-paired-counts.json)
used 1,941 AMI training pairs where the headset reading matched
the provider’s words and passed the exclusions. Following
[Zhou and Xiong](https://arxiv.org/abs/2611.03900v1), it penalized
the room model only when its expected label count exceeded the
headset estimate. Recognition used one recording at a time.

| Room speech on six other meetings | Insertions | Substitutions | Deletions | Total edits |
|---|---:|---:|---:|---:|
| Stock | 369 | 1,005 | 908 | 2,282 |
| Ordinary CTC training | 356 | 1,030 | 921 | 2,307 |
| Also limit excess labels | 350 | 1,018 | 941 | 2,309 |

Only one of the six meetings improved against stock. These
meetings share speakers. On general speech the count penalty
raised macro U-WER from 5.5373% to 5.6405% and introduced four
new multiword deletion spans against native recognition.

## AgentBench W11: two settings for acoustic disagreement — 2026-12-21

**Even with the answers, the best split recovered only 397 of
440 developer values.** The [calibration check](../benchmarks/results/20261221-agentbench-w11-conditional-bound.json)
compared the pronunciation and label-history scores at 1,773
regions. Their first choices differed at 19.

The check split recordings by total disagreement, average
disagreement or the fraction of different choices. It tried
every cut without splitting ties. Each side could use any
[fixed mixture](../benchmarks/results/20261221-agentbench-w11-compact-mixture-bound.json)
or keep the original reading. All three limits remained 397
with the word-error and speaker-group requirements.

The feasibility test required 399 before trying a recognition
rule. Without any ordering or word-error limit, assigning each
recording to the better of two shared settings could recover
402. Both calculations need the answers. Neither is an accuracy
result on new speakers.

## AgentBench W11: allowing incorrect training labels — 2026-12-21

**Fewer disagreements with training transcripts did not predict
better recognition.** The [comparison](../benchmarks/results/20261221-agentbench-w11-redraw.json)
allowed a 2% chance of replacing each label before merging
repeats and removing blanks. It summed over all replacements
during training. Recognition used no replacements.

| Training on 1,950 recordings | Edits on 3,103 separate training checks | General macro U-WER | New deletion spans |
|---|---:|---:|---:|
| Stock, no training | 4,509 | 5.3643% | 6 |
| Ordinary CTC | 4,323 | 5.6425% | 17 |
| Equal chances for nonblank labels | 4,311 | 5.7001% | 11 |
| Frequencies from training speech | 4,274 | 5.6742% | 11 |
| Also use frequencies from the same recording | 4,274 | 5.6861% | 9 |

The last rule removed 284 disagreements on People’s Speech and
added 49 elsewhere. On the nine natural sources, it corrected
23 entire readings but lost 58 previously correct ones. Macro
U-WER rose by 0.32 points, with a paired 95% interval of 0.19
to 0.46 points. All rows used the same language model.

## AgentBench W11: scoring earlier words during search — 2026-12-21

**The extra acoustic score recovered two values, with or without
the previous four labels.** The [prefix comparison](../benchmarks/results/20261221-agentbench-w11-history-prefix.json)
scored each finished word before removing less likely paths.
The [second readout](#agentbench-w11-predicting-the-next-spoken-piece--2026-12-21)
could place its labels at different times from Granite.

| Search | Developer word edits | Values / 440 | General macro U-WER | New deletion spans |
|---|---:|---:|---:|---:|
| Original | 348 | 393 | 5.3547% | 6 |
| With label history | 342 | 395 | 5.3692% | 4 |
| Same readout without label history | 341 | 395 | 5.3645% | 4 |

Selection on other speakers gave 343 word edits and 395 values,
two short of the development minimum. All three general rotations
kept native recognition to avoid new deletions. A second calculation
verified 4,174 complete likelihoods, including repeated labels.

## AgentBench W11: lecture rights and missing spoken words — 2026-12-21

**Neither source passed the [supply check](../benchmarks/results/20261221-agentbench-w11-omitted-speech.json).**
No recordings were requested.

- The [SlideSpeech paper](https://arxiv.org/abs/2309.05396) lists
  435 computer science videos in its training material. The
  [project licence](https://slidespeech.github.io/#Download)
  names the metadata. The authors
  describe the corpus as intended for academic research only.
  That did not establish permission to use the recordings here.
- The [speechocean762 training annotations](https://github.com/jimbozhang/speechocean762/tree/613968e3b0b789fc33936fb5eba1973176ba7d11)
  gave no pair of readings of the same prompt. The check needed
  64 pairs with one or two words missing in one reading. Across
  15,849 word occurrences rated by five judges, none received four
  “no voice” scores. All 2,500 prompts were distinct even without
  spaces and punctuation. This includes 420 readings initially
  excluded because the sentence and word annotations differed.

## AgentBench W11: attention to likely blanks — 2026-12-21

**Reducing attention to likely blanks recovered no additional
developer values.** The [comparison](../benchmarks/results/20261221-agentbench-w11-blank-attention.json)
kept every speech frame. It used the blank probability halfway
through recognition to adjust attention in the last eight layers.

| Attention adjustment | Developer word edits | Values / 440 | General macro U-WER | New deletion spans |
|---|---:|---:|---:|---:|
| None | 348 | 393 | 5.3643% | 6 |
| Less attention to likely blanks | 350 | 393 | 5.3823% | 6 |
| More attention to likely blanks | 346 | 394 | 5.3474% | 6 |
| Shift the reduction by half a window | 347 | 393 | 5.3663% | 7 |

The reverse adjustment gained one value in just one speaker
group. All three general rotations kept native recognition.

One probability score exceeded the rounding limit before the
first comparison could start. Restoring the original batch shape
for the middle-layer probabilities and their projection reproduced
all 2,062 original prediction files byte for byte before scoring.

## AgentBench W11: storing only useful four-gram rows — 2026-12-21

**The [sparse table](#w11-compact-language-scores) saved another
11,295,755 bytes without changing a decoded token.** The
[comparison](../benchmarks/results/20261221-agentbench-w11-sparse-routes.json)
removed 4,424,080 empty history rows but kept their tokens and
probabilities. The file fell from 96,742,566 to 85,446,811 bytes,
including the source notice.

Verification covered all 16,590,743 stored scores and one missing
continuation for each of 9,195,718 nonempty histories. All 5,956
recognition results and 4,983 lexical checks matched the previous
table. This measures file size, not memory use or latency.

## AgentBench W11: matched examples of missing words — 2026-12-21

**Neither [pairing method](../benchmarks/results/20261221-agentbench-w11-gap-supply.json)
found enough examples for training.** The two checks measure
different kinds of disagreement. Neither verifies what a person said.

- Among 35,714 eligible training transcripts, 1,685 pairs differed
  by exactly one interior word. Without reusing recordings, at most
  92 pairs remained. They covered 69 shorter phrases. Training
  required 256 pairs and 128 phrases.
- On the [paired microphones](#w11-matched-ami-microphones), the room
  transcript lacked words present in both the headset transcript
  and the provider’s text. There were 128 gaps with an unambiguous
  match on both sides. At most 67 had separate matched controls
  from the same meeting. Only three of those gaps contained
  multiple words. Training required 128 pairs, including 16 with
  multiple words missing.

## AgentBench W11: a ninth bit for language weights — 2026-12-21

**More precise scores still changed recognition.** The
[nine-bit comparison](../benchmarks/results/20261221-agentbench-w11-signed-language.json)
kept the [groups of 64](#agentbench-w11-groups-of-64-language-weights--2026-12-21)
and stored a separate sign bit. Mean absolute error across
5,889 language score differences fell from 0.15161 to 0.06460 nats.
The [smaller four-gram](#agentbench-w11-storing-only-useful-four-gram-rows--2026-12-21)
left space for the 163,205,721-byte language archive. The combined
files total 997,237,625 bytes. Scoring used restored floating-point
weights, so this is not a memory or latency result.

The fixed language rule gained one value and saved one word edit
against the original precision. Two other settings and selection
on other speakers each added one edit. With span protection the
fixed rule kept 327 word edits and 393 of 440 values. No setting
reached the required 397 values.

## AgentBench W11: checking disputed words against sound — 2026-12-21

**The extra acoustic check still allowed four new multiword
deletions.** On 173 recordings, the two [omission checks](#agentbench-w11-when-a-teacher-also-misses-a-word--2026-12-21)
disagreed. [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo/tree/41f01f3fe87f28c78e2fbf8b568835947dd65ed9)
scored the two existing readings without generating text.
Both readings already contained evidence from the original audio.

| How Whisper chose between them | General macro U-WER | New deletion spans |
|---|---:|---:|
| Always keep the more conservative reading | 5.0501% | 0 |
| Higher score on the recording | 4.8050% | 6 |
| Higher score on silence | 4.8493% | 3 |
| Higher score on reversed audio | 4.8524% | 4 |
| Require stronger odds on the recording than on both controls | 4.9308% | 4 |

The [fixed rule](../benchmarks/results/20261221-agentbench-w11-waveform-verification.json)
accepted 73 changes. It saved 61 word edits and added 22 on natural
speech. All three group rotations kept the conservative reading.
The comparison used nine recognizers. It missed the 4.90% training
threshold and cannot start another general draw.

Three WAV files contained 4,096 bytes outside the audio samples,
not 44. The first run stopped before recognition. Reading the
frame count from each file preserved all 173 comparisons.

## AgentBench W11: word order in software documentation — 2026-12-21

**Fewer terms were missing, but more unsupported terms appeared.**
The [phrase test](../benchmarks/results/20261221-agentbench-w11-phrase-order.json)
used 136,552 ordered word pairs from 27,009 software documents.
Each pair appeared in at least three documents. Only a complete
pair received credit during recognition.

| Credit on nine talks | Misses vs Qwen / 886 | Unsupported vs Qwen | Misses on agreement subset / 432 | Unsupported on subset |
|---|---:|---:|---:|---:|
| None | 90 | 60 | 19 | 13 |
| Individual terms | 82 | 82 | 18 | 16 |
| Pairs in documented order | 87 | 67 | 18 | 14 |
| Pairs in reverse order | 88 | 63 | 18 | 13 |
| Pairs in either order | 86 | 66 | 18 | 14 |

The agreement subset contains 800 clips where Cohere and
Parakeet agreed on all normalized words. Both comparisons use
machine readings, not verified transcripts. Neither supported
further testing of the documented order.

## AgentBench W11: limits of stronger acoustic evidence — 2026-12-21

**No monotone rule on the three [sound scores](#agentbench-w11-checking-disputed-words-against-sound--2026-12-21)
could meet the 4.90% teacher requirement without new deletions.**
The [calculation](../benchmarks/results/20261221-agentbench-w11-acoustic-order.json)
asked when to accept the less conservative reading. Accepting
a change also required accepting every change with at least as
much support on all three measures: the original recording and
its score advantages over silence and reversed speech.

Even with the answers, the lowest general macro U-WER without
new spans or marker changes was 4.97762%. Requiring separate
nonnegative thresholds gave 4.98415% across all 1,539,644
threshold combinations. These bounds apply to the 173 disputed
recordings and the fixed readings elsewhere. Neither is a
recognizer result.

## AgentBench W11: timing disputed spellings — 2026-12-21

**Adding internal timestamps saved 21 word edits but recovered
no more complete values.** The [comparison](../benchmarks/results/20261221-agentbench-w11-timestamp-anchors.json)
asked [Whisper](https://huggingface.co/openai/whisper-large-v3-turbo/tree/41f01f3fe87f28c78e2fbf8b568835947dd65ed9)
to score Granite’s alternatives on the same recorded speech.
Of 5,889 alternatives, 4,940 preserved the original and
competing token sequences across the proposed boundaries.
All 91 development recordings contributed comparisons.

| Timing information | Word edits / 11,072 | Values / 440 |
|---|---:|---:|
| Original search | 348 | 393 |
| Second recognizer without timestamps | 327 | 394 |
| Start and end of the window | 327 | 395 |
| Also mark the disputed section | 327 | 393 |
| Move the internal marks closer together | 325 | 394 |
| Selection on other speakers | 330 | 394 |

Marking the disputed section gained two values and lost two.
Even choosing the best complete reading per recording with
the answers gave only 396. The two-recognizer comparison
needed at least 399 to justify training a smaller model.

## AgentBench W11: completing the final acoustic frame — 2026-12-21

**One more opportunity to emit a label did not recover
the last word more often.** The [comparison](../benchmarks/results/20261221-agentbench-w11-last-frame.json)
added just enough silence to complete the last partial frame.
This applied to 70 of 91 developer recordings and 1,532 of
1,880 general inputs. The recording start never moved.

| With language scores | Developer edits | Values / 440 | General macro U-WER | New deletion spans |
|---|---:|---:|---:|---:|
| Original | 348 | 393 | 5.3643% | 6 |
| Complete the frame | 347 | 394 | 5.3907% | 6 |
| Same silence, discard the extra label position | 347 | 394 | 5.3896% | 6 |
| Add a full 80 ms instead | 347 | 393 | 5.3994% | 6 |

Discarding the extra label position gave identical normalized
developer words to keeping it. Each approach got the last word
right on 88 recordings. On natural general speech, completing
the frame corrected four final words and lost five. Without
language scores it introduced two new multiword deletion spans.

## AgentBench W11: plausible missing words — 2026-12-21

**The new teacher met the word error target but lost three
multiword spans.** The [comparison](../benchmarks/results/20261221-agentbench-w11-plausible-omissions.json)
kept the same eight readings. A hypothetical missing word
could prevent a change, but could never enter the transcript.
The new rule tested an insertion only if its total distance
from the eight readings did not exceed the largest total for
an actual reading.

| Insertions tested | General macro U-WER | New deletion spans |
|---|---:|---:|
| None | 4.7745% | 6 |
| Within the observed distance limit | 4.8807% | 3 |
| All | 5.0501% | 0 |

The limit retained 1,758,125 of 6,363,811 insertion checks.
All three cluster selections tested every insertion. This
avoided new spans but missed the 4.90% requirement. No
recognizer was trained on the selections.

## AgentBench W11: feeding confident predictions back — 2026-12-21

**Reusing confident predictions lost one developer value.**
The [experiment](../benchmarks/results/20261221-agentbench-w11-recurrent-feedback.json)
ran the upper half of Granite twice. On the second pass,
the middle layer received the final predictions where a
nonblank word piece had at least 95% probability.
The [repeated blocks in Miskal](https://huggingface.co/freyavoice/miskal-en)
motivated the test. No Miskal weights were used.

| Feedback | Developer edits | Values / 440 | General macro U-WER | New deletion spans |
|---|---:|---:|---:|---:|
| Original | 348 | 393 | 5.3643% | 6 |
| Confident predictions | 352 | 392 | 5.3708% | 6 |
| All predictions | 349 | 392 | 5.3641% | 6 |
| Confident predictions one frame later | 347 | 394 | 5.3721% | 5 |
| Keep the middle layer’s preferred label | 347 | 394 | 5.3718% | 6 |

Selection on other speakers recovered 391 values. All three
general selections with language scores kept native recognition.
The first check expected the 240 tensors of the exported
format instead of the 248 in the source checkpoint.
Checking the names in both formats resolved the discrepancy.
All original decisions matched.

## AgentBench W11: estimating steady background noise — 2026-12-21

**Removing estimated background noise did not beat a uniform
reduction in power.** The [test](../benchmarks/results/20261221-agentbench-w11-background-power.json)
estimated the background in each frequency band from the
quietest fifth of the recording in that band. Each control
removed the same total power per frame as the proposed change.

| Power removed | Developer edits | Values / 440 | General macro U-WER | New deletion spans |
|---|---:|---:|---:|---:|
| None | 348 | 393 | 5.3643% | 6 |
| By frequency band | 347 | 394 | 5.3593% | 6 |
| Shift the estimate by 40 bands | 353 | 394 | 5.3641% | 9 |
| Same fraction across bands | 348 | 394 | 5.3282% | 7 |

All three changes recovered the same extra developer value.
On natural speech the proposed change saved 26 word edits
and added 22. Three of the original six deletion spans
disappeared, but three others appeared.

## AgentBench W11: device instructions under noise — 2026-12-21

**The [HANNA release](https://zenodo.org/records/7933500)
does not list enough separately labelled requests.** The
[inventory](../benchmarks/results/20261221-agentbench-w11-device-supply.json)
checked the ten speaker archives through their file listings.
They list ten original files and 2,000 versions with
[added noise](https://zenodo.org/api/records/7933500/files/audio_data_generator.py/content).
They do not list transcripts or individual command boundaries.

The comparison required 16 separately labelled requests from
each of at least eight speakers. Versions of one recording
with different background sounds cannot supply independent
requests. No audio or archive was downloaded.

## AgentBench W11: spoken computer tasks — 2026-12-21

**The [source and evaluation plan](../benchmarks/results/20261221-agentbench-w11-desktop-supply.json)
selected 290 tasks with five recordings each.** The
[Talk2Agent study](https://arxiv.org/abs/2609.38867) identifies
the [AudioPrompts recordings](https://huggingface.co/datasets/ElocinZhan/AudioPrompts/tree/d3397563e56515351453b51e1f3440230001a0b7)
as readings of computer instructions. Match the recording names
directly to [OSWorld](https://github.com/xlang-ai/OSWorld/tree/a797318ec0dee393b77e83ba981d31a41a169e69/evaluation_examples)
as it stood before publication. Both sources use Apache 2.0.

Of 351 recorded tasks, 20 lacked a matching task identifier.
Another 20 had repeated files. The content exclusions removed
21 more. Reserve all 1,450 files for evaluation only.
The [integrity check](#w11-five-recordings-per-computer-task)
subsequently excluded 17 whole tasks before recognition.
Keep all five readings together when comparing results.
The take number does not identify a speaker.

The original written task can differ from the spoken script.
Agreement with it measures retention of requested words, not
verbatim accuracy or completion of the task. Do not execute
tasks or use the instructions as recognition hints.

## AgentBench W11: retaining computer task details — 2026-12-21

**The switch lost 44 complete sets of details and restored
11 before rendering.** The [comparison](../benchmarks/results/20261221-agentbench-w11-desktop-transfer.json)
kept [273 tasks with five intact recordings each](#w11-five-recordings-per-computer-task).
Of those, 162 tasks had identifiable details, for 810
opportunities to retain the complete ordered list.

| Raw reading | Edits vs written task / 38,100 | Exact readings / 1,365 | All details / 810 | All details on five takes / 162 |
|---|---:|---:|---:|---:|
| Stock greedy | 7,046 | 447 | 468 | 51 |
| Stock with language scores | 6,940 | 457 | 471 | 55 |
| Specialist with language scores | 8,549 | 361 | 308 | 36 |
| Switch with language scores | 7,974 | 451 | 435 | 53 |

After W5 rendering, the switch saved 58 edits against stock
greedy but introduced nine multiword deletion spans and 23
new number mismatches. Reject the switch. Written tasks can
differ from what people said. These counts do not measure
verbatim WER or successful desktop actions.

## AgentBench W11: when all five readings disagree with the task — 2026-12-21

**Stock Granite missed the same written word position on all
five recordings at 511 of 7,620 positions.** The
[alignment check](../benchmarks/results/20261221-agentbench-w11-repeated-task-words.json)
used every minimum-edit alignment of the [fixed readings](#agentbench-w11-retaining-computer-task-details--2026-12-21).
Those positions occurred in 80 tasks and accounted for 2,555
of 7,046 raw edits. At 105 positions every alignment required
a deletion. At 18 every alignment required the same replacement.

On six tasks, all five normalized readings agreed with one
another but differed from the written instruction. This cannot
distinguish a consistent recognition error from a difference
between the written task and what people read aloud.

## AgentBench W11: estimating sound confusions within a recording — 2026-12-21

**The correction made the expected pronunciation more likely
but increased the errors in the selected sounds.** The
[training comparison](../benchmarks/results/20261221-agentbench-w11-distant-confusions.json)
kept both pronunciation models fixed. It estimated a correction
for each 2.4-second interval using predictions outside that
interval and an additional 0.8 seconds on each side.

| Model input | Original label edits | Frequency estimates only | Frequencies and estimated confusions |
|---|---:|---:|---:|
| Before block 4 | 79,416 | 79,654 | 79,739 |
| Before block 8 | 40,647 | 40,794 | 40,845 |

The larger fit used 8,686 recordings. The check used 3,103
others with 368,086 target labels. The targets came from
dictionary pronunciations of the providers’ words, not
measurements of individual sounds. Neither model qualified
for a word recognition test.

## AgentBench W11: listening between output frames — 2026-12-21

**The extra acoustic information recovered no additional developer
values.** The [comparison](../benchmarks/results/20261221-agentbench-w11-half-step-context.json)
gave the first attention block after downsampling access to the
intermediate 40 ms states. The output interval stayed at 80 ms.
One control averaged neighboring states. The other shuffled the
extra key and value pairs inside each attention window.

| Input to attention | Developer word edits | Values of 440 | General macro U-WER with language model | New deletion spans |
|---|---:|---:|---:|---:|
| Original | 348 | 393 | 5.3643% | 6 |
| Intermediate states | 349 | 393 | 5.3501% | 6 |
| Interpolated states | 353 | 394 | 5.3404% | 7 |
| Shuffled pairs | 349 | 393 | 5.3569% | 7 |
| Selection on other groups | 353 | 391 | 5.5538% | 0 |

The intermediate states removed one deletion span but introduced
another. The paired 95% interval for the general change was
−0.092 to +0.035 percentage points. All three general selections
kept native recognition. Without language scores, greedy recognition
improved from 5.5373% to 5.4896% with no new spans. That separate
check fell short of a tenth of a point. Neither screen passed.

## AgentBench W11: alternating voices during training — 2026-12-21

**Alternating voices at each word reduced overall disagreement
but did not improve technical terms.** The
[matched comparison](../benchmarks/results/20261221-agentbench-w11-word-handoff.json)
paired 1,074 conference clips with synthetic readings of their
machine transcripts. It exchanged intermediate acoustic states,
not recorded audio. Each method used all 172,453 frames once
per epoch and kept the same target words in the same order.

The table gives misses, unsupported terms and word edits with
the language model. The nine separate talks supplied 1,563 clips.
Cohere and Parakeet agreed on all normalized words in 800 of them.

| Training method | Against Qwen | Against the agreement subset |
|---|---:|---:|
| Stock, no training | 90 / 60 / 1,882 | 19 / 13 / 452 |
| Whole recordings | 88 / 56 / 1,799 | 17 / 10 / 415 |
| One change of voice | 88 / 58 / 1,783 | 17 / 11 / 402 |
| Change at every word | 93 / 63 / 1,812 | 19 / 13 / 423 |

Both training controls missed fewer terms than the alternating
method on both comparisons. With the first 268 pairs, that method
also missed two more Qwen terms than stock. These comparisons
measure agreement with other recognizers, not accuracy against
verified human transcripts.

## AgentBench W11: including minority readings — 2026-12-21

**The eight-recognizer comparison reached 5.0019%, not below
5%.** The [expanded search](../benchmarks/results/20261221-agentbench-w11-minority-readings.json)
kept the previous checks for a word that any recognizer might
have missed. It also considered alternatives that lost the vote.
Combining two changes required at least one unchanged word between
them. The search examined 76,616 of 90,451 possible combinations
of multiple changes. One recording reached the search limit.

| Available readings | Natural word edits | General macro U-WER | New deletion spans |
|---|---:|---:|---:|
| Native | 1,718 | 5.5538% | 0 |
| Native and parts of the vote | 1,579 | 5.0501% | 0 |
| Also consider complete protected readings | 1,574 | 5.0316% | 0 |
| Also combine changes across readings | 1,565 | 5.0019% | 0 |

All three cluster selections chose the expanded search. It kept
every protected number and negation marker. The paired 95% interval
for the change against the earlier vote was −0.13 to +0.04
percentage points. The result missed the 4.90% requirement for
training a smaller recognizer. No independent sample was drawn.

## AgentBench W11: when a label fits the speech — 2026-12-21

**The timing score saved five developer word edits but recovered
no more complete values.** This [comparison](../benchmarks/results/20261221-agentbench-w11-label-clock.json)
used [Parakeet TDT v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/tree/541d1f99c6b0c3cd0b11a95167540bb8edefd82b)
to score existing Granite alternatives. The control averaged
each label’s probability over time for the same preceding tokens.
It kept the original probabilities of blanks and durations.
Subtracting the control score measured the effect of when
each label was likely.

| Additional score | Word edits | Values of 440 | Complete recordings of 91 |
|---|---:|---:|---:|
| None, original search | 348 | 393 | 54 |
| Full transducer | 336 | 390 | 53 |
| Time-averaged control | 349 | 390 | 52 |
| Full score minus control | 343 | 393 | 55 |
| Selection on other speakers | 346 | 390 | 52 |

The tokenizer preserved 4,985 of 5,889 comparisons exactly.
The timing score gained one value and lost another. Even with
the answers, the eight outputs together covered only 394
values. The two-recognizer method did not qualify to teach a
smaller model.

## AgentBench W11: estimating channel statistics from each recording — 2026-12-21

**Keep the original normalization.** The
[recording comparison](../benchmarks/results/20261221-agentbench-w11-recording-statistics.json)
combined the first two convolution blocks’ stored statistics
with measurements from the current recording. Each channel used
only valid frames. The stored statistics had the weight of
512 frames. No information carried over to the next recording.

| Statistics changed | Developer edits | Values of 440 | General macro U-WER with language model | New deletion spans |
|---|---:|---:|---:|---:|
| Neither | 348 | 393 | 5.3643% | 6 |
| Mean and variance | 355 | 394 | 5.3958% | 8 |
| Mean only | 354 | 391 | 5.3901% | 8 |
| Variance only | 353 | 390 | 5.3859% | 8 |
| Selection on other groups | 353 | 393 | 5.5538% | 0 |

Changing both statistics gained two developer values but lost
one. It introduced three deletion spans and removed one against
the original search. The first run exceeded the memory limit
before decoding. Separate sequential runs stayed within the
same limit and reproduced every previously stored score array
byte for byte.

## AgentBench W11: separating calls and tracing number recordings — 2026-12-21

**Neither source qualified for the proposed training comparison.**
The [source audit](../benchmarks/results/20261221-agentbench-w11-call-provenance.json)
used publisher documentation and preparation scripts. It acquired
no recordings.

- [Vystadial English](https://lindat.mff.cuni.cz/repository/items/6d3b78ce-c25d-4f38-bdee-35ce14f8bfcd)
  has a training partition. Its [Kaldi scripts](https://lindat.mff.cuni.cz/repository/items/d08982ac-19d2-43d6-b6ab-bec8703f3f2b)
  use each recording’s filename as its speaker key. The
  [number in the filename](https://github.com/UFAL-DSG/alex/blob/master/alex/corpustools/cued-audio2ufal-audio.py)
  denotes a dialogue turn. All 500 recordings in the preview
  had different timestamps. The inspected material did not identify
  which turns belonged to the same call across partitions.
- The [multi-digit study](https://arxiv.org/html/2402.01931v1)
  reports 2,713 excerpts from Timers and Such. Those recordings
  remain evaluation-only, including excerpts. The
  [repository](https://github.com/chiragchh/SpokenMultiDigitVarietyDataset)
  count alone does not establish each file’s origin.

## AgentBench W11: restoring parts of the specialist — 2026-12-21

**Keep the complete trained upper blocks.** The
[component comparison](../benchmarks/results/20261221-agentbench-w11-upper-branches.json)
restored one group of original weights at a time in blocks 8
through 15. A control reduced all trained changes by the same
factor. Its total squared change matched the model with the
original convolutions.

| Upper blocks | Developer edits | Values of 440 | Complete recordings of 91 |
|---|---:|---:|---:|
| Four-run mean | 348 | 393 | 54 |
| Restore convolutions | 397 | 361 | 39 |
| Restore attention | 406 | 365 | 41 |
| Restore both feed-forward modules | 443 | 361 | 36 |
| Reduce all changes uniformly | 366 | 390 | 56 |

Restoring the convolutions gained seven values but lost 39.
Each group of restored weights reduced recovery in all three
speaker groups. All three selections kept the four-run mean.
These results concern whole groups of weights, not the need
for any individual layer.

## AgentBench W11: limits of the protected reading choices — 2026-12-21

**Removing the search limit did not improve either minimum.**
This [calculation](../benchmarks/results/20261221-agentbench-w11-menu-minimum.json)
used the answers, unlike the [recognition comparison](#agentbench-w11-including-minority-readings--2026-12-21).
It checked the original 97,434 choices and another 13,835
combinations on the one recording that reached the limit.
Every selection had to preserve markers and pass both the
omission checks and the actual reference deletion check.

| Selection | Natural word edits | General macro U-WER |
|---|---:|---:|
| Recognizer, without answers | 1,565 | 5.0019% |
| With answers, no greater total distance to the eight readings on each recording | 1,523 | 4.8656% |
| With answers, any distance | 1,271 | 4.0115% |

All 2,122 alternatives with a lower distance failed the omission
checks. The 42 edits saved at the original distance came from
ties on 32 natural recordings. Neither minimum shows how to
choose the right words without the answers.

## AgentBench W11: checking which recordings trained a public model — 2026-12-21

**The [release audit](../benchmarks/results/20261221-agentbench-w11-release-lineage.json)
excluded two comparisons before any weights were downloaded.**

- [Orukeet](https://huggingface.co/oruk/orukeet) by Oruk builds
  on NVIDIA Parakeet TDT v3. Its Q8 file fits the size limit.
  The [r3 training record](https://github.com/Oruk-AI/orukeet/blob/main/training/librispeech_ft/README.md)
  lists all 2,939 LibriSpeech `test-other` recordings for training
  and selection. That includes the 200 source recordings in
  the December screen. Drawing other recordings from that
  partition cannot restore independence.
- [VoiceCode ASR](https://huggingface.co/KhawajaAfnan/voicecode-asr)
  reports training v14 on 105 clips from the source of our
  [spelling and number check](#w11-isolated-spelling-and-digits).
  The exact file overlap is unknown. Its smaller listed GGUF
  and required audio projection total 1,749,178,560 bytes,
  above the 1 GB limit.

## AgentBench W11: two additional speech recognizers — 2026-12-21

**Both extra readings increased general word errors.** The
[comparison](../benchmarks/results/20261221-agentbench-w11-additional-readers.json)
ran [Parakeet TDT v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/tree/541d1f99c6b0c3cd0b11a95167540bb8edefd82b)
and [Whisper large-v3-turbo](https://huggingface.co/openai/whisper-large-v3-turbo/tree/41f01f3fe87f28c78e2fbf8b568835947dd65ed9)
separately on all 1,880 open recordings. Each additional reading
could prevent a change under the same omission checks.

| Readings | Natural word edits | General macro U-WER | New deletion spans |
|---|---:|---:|---:|
| Earlier eight | 1,565 | 5.0019% | 0 |
| Add Parakeet | 1,578 | 5.0433% | 1 |
| Add Whisper | 1,582 | 5.0645% | 0 |
| Both added, rank only the earlier choices | 1,585 | 5.0816% | 0 |
| Both added, also propose changes | 1,588 | 5.0886% | 0 |

With ten readings, the expanded search helped 13 natural
recordings and hurt 27. The paired 95% interval against the
earlier eight was +0.03 to +0.15 percentage points.
All three cluster selections kept the earlier method. Neither
method qualified to teach a smaller recognizer.

## AgentBench W11: breaking ties by recognizer priority — 2026-12-21

**No fixed priority order could reach 4.90%.** The
[calculation](../benchmarks/results/20261221-agentbench-w11-reader-priority.json)
kept only readings with the lowest total distance to the eight
recognizers that passed the omission checks. On 115 recordings
more than one reading remained. Each priority order preferred
the smallest distance to its first recognizer, then its second,
and so on.

The 40,320 orders produced 1,923 distinct sets of decisions.
None added a deletion span or changed a protected marker.
Although 10,308 orders gave a general macro U-WER below 5%,
the minimum was 4.98865%. That was only 0.01325 percentage
points better than the earlier method. The minimum uses the
answers to compare orders. No order was retained for recognition.

## AgentBench W11: agreement between common pauses — 2026-12-21

**Agreement on a correction did not protect complete values.**
The [comparison](../benchmarks/results/20261221-agentbench-w11-branch-pauses.json)
aligned the five [upper-block readings](#agentbench-w11-restoring-parts-of-the-specialist--2026-12-21)
at 2,793 common pauses. Within each reading, every feasible
alignment had to agree on the number of labels before the cut.
Two of the three restored versions had to propose the same
change. The original acoustic scores allowed 233 of 236 changes.

| Selection | Developer word edits | Values of 440 | Complete recordings of 91 |
|---|---:|---:|---:|
| Original | 348 | 393 | 54 |
| Two agree and the change is possible | 370 | 382 | 47 |
| All three agree and the change is possible | 340 | 394 | 55 |
| Two agree with the uniform control and the change is possible | 342 | 396 | 57 |
| Selection on other speakers | 346 | 394 | 55 |

The primary rule gained six values but lost 17. Even the
control with 396 recoveries missed the open minimum of 397.
With the answers, choosing which of the 233 changes to accept
could recover 400 values. No further evaluation was authorized
by that calculation.

## AgentBench W11: approximating temporal filters — 2026-12-21

**A direct comparison found a new deletion that the counts
against native recognition missed.** The
[filter study](../benchmarks/results/20261221-agentbench-w11-temporal-filters.json)
approximated 6,144 of Granite’s 12,288 seven-tap filters in
blocks 2 through 7 with localized sinusoids. The approach
drew on [Orukeet by Oruk](https://huggingface.co/oruk/orukeet),
based on NVIDIA Parakeet TDT v3. It used no Orukeet weights
and no training recordings.

| Filter change | Developer edits | Values of 440 | General macro U-WER | New spans against native | New spans against original beam |
|---|---:|---:|---:|---:|---:|
| None | 348 | 393 | 5.3643% | 6 | 0 |
| Apply the approximation | 346 | 393 | 5.3536% | 5 | 1 |
| Reverse the correction | 344 | 394 | 5.3879% | 6 | 2 |
| Shift the correction by two taps | 347 | 394 | 5.3826% | 5 | 1 |

The approximation removed one span from the six flagged against
native recognition. On another span, the original beam avoided
a multiword deletion that both native recognition and the
approximation made. All three general selections kept native
recognition. Neither accuracy screen passed.

## AgentBench W11: when each frequency band is strongest — 2026-12-21

**Timing from a second microphone reduced word discrepancies
by 30.81%.** The [paired comparison](../benchmarks/results/20261221-agentbench-w11-band-order.json)
kept every measured room level in its original frequency band.
It placed the highest room level at the time of the highest
headset level, then the second highest, and so on. The
[delay check](#agentbench-w11-when-the-room-microphone-falls-behind--2026-12-21) determined the
overlap. The 18 pairs without a confirmed delay stayed unchanged.

| Input to Granite | Word edits of 26,266 | Complete matches of 1,768 |
|---|---:|---:|
| Room microphone | 2,282 | 816 |
| Headset | 1,380 | 1,020 |
| Earlier suppression using headset levels | 2,003 | 876 |
| Headset levels in room order | 4,647 | 408 |
| One headset order for all 80 bands | 26,154 | 7 |
| One order per ten bands | 13,494 | 84 |
| Separate order for each band | 1,579 | 970 |

Separate ordering reduced discrepancies in all six meetings.
It restored 241 complete readings and lost 87 against the
provider annotations. These meetings share participants.
The result supports testing whether one microphone can predict
that order. It does not show a gain with one microphone.

## AgentBench W11: estimating the order from one microphone — 2026-12-21

**The estimated order was closer to the headset target, but
recognition got worse in all six meetings.** The
[one-input comparison](../benchmarks/results/20261221-agentbench-w11-estimated-order.json)
trained on 2,798 [AMI pairs](#w11-matched-ami-microphones) with
confirmed delays. No training speaker or meeting appeared in
the check. The headset supplied the target order during training.
Each recognition run used only one microphone.

| Training target | Pairs | Room edits | Complete room readings | Headset edits |
|---|---:|---:|---:|---:|
| No change | 0 | 2,282 | 816 | 1,380 |
| Ranks with shuffled time | 699 | 5,185 | 408 | 1,471 |
| Levels | 699 | 4,440 | 472 | 1,405 |
| Ranks | 699 | 6,111 | 315 | 1,555 |
| Ranks with shuffled time | 2,798 | 5,375 | 369 | 1,503 |
| Levels | 2,798 | 4,290 | 450 | 1,425 |
| Ranks | 2,798 | 6,189 | 304 | 1,535 |

After recognition, the full rank estimator reduced squared rank
error by 21.56% against the [two-input target](#agentbench-w11-when-each-frequency-band-is-strongest--2026-12-21).
Each frequency band retained exactly its original set of levels.
Against the provider text, the estimator restored 27 complete
room readings and lost 539. Deletions increased from 908 to 2,647.
It failed all seven requirements. No model advanced to general speech.

## AgentBench W11: limiting how far each level moves — 2026-12-21

**Restricting each move to a 320 ms interval retained about
one third of the 703 edits saved by unrestricted ordering.**
The [timing comparison](../benchmarks/results/20261221-agentbench-w11-local-order.json)
still used both microphones. It sorted the room levels for
each frequency band separately within each interval.
A second set of 320 ms intervals started 160 ms later.
Both sets included partial intervals at the ends.

| Allowed interval | Word edits of 26,266 | Complete matches of 1,768 |
|---|---:|---:|
| No change | 2,282 | 816 |
| 80 ms | 2,229 | 813 |
| 320 ms | 2,055 | 849 |
| 320 ms, shifted | 2,051 | 832 |
| 1,280 ms | 1,758 | 908 |
| Entire overlap | 1,579 | 970 |

Both 320 ms comparisons saved about 10% of room edits.
Neither reached 15%, recovered one third of the 902-edit
room-to-headset difference or beat [suppression](#agentbench-w11-when-the-room-microphone-falls-behind--2026-12-21).
The longer interval was a control. Metal reproduced all three
CUDA control token streams despite differences in the input features.

## AgentBench W11: limits of agreement between branches — 2026-12-21

**No fixed rule based only on which branches agreed could
recover 399 developer values.** The [exhaustive comparison](../benchmarks/results/20261221-agentbench-w11-branch-agreement.json)
kept the same 233 supported changes between
[common pauses](#agentbench-w11-agreement-between-common-pauses--2026-12-21).
Each rule accepted or rejected every occurrence of the same
agreement pattern together. Both families distinguished what
the dissenting branch and the uniform control chose.

| Information about the majority | Patterns | Rules | Maximum values of 440 |
|---|---:|---:|---:|
| Number of branches | 10 | 1,024 | 396 |
| Which branches | 21 | 2,097,152 | 398 |

These limits held even without restrictions on word errors,
complete readings or gains by speaker group. Allowing a different
choice for each recording raised both limits to 400.
With branch identities, 2,560 rules reached 397 values within
352 edits, gained in at least two speaker groups and lost in none.
Counting those rules used the answers. No rule was selected.

## AgentBench W11: separating level and frequency changes — 2026-12-21

**Changing the frequency pattern alone accounted for most of
the loss with [estimated order](#agentbench-w11-estimating-the-order-from-one-microphone--2026-12-21).**
The [comparison](../benchmarks/results/20261221-agentbench-w11-power-components.json)
split each 10 ms change into the mean change across 80 bands
and the differences from that mean. The first part preserved
the differences between bands. The second preserved the frame's
mean log level.

| Change to the room recording | Edits with estimated order | Edits with measured headset order |
|---|---:|---:|
| None | 2,282 | 2,282 |
| Change all bands equally | 2,453 | 2,532 |
| Change only the frequency pattern | 5,947 | 1,868 |
| Apply both parts | 6,189 | 1,579 |

The frequency change alone added 3,665 edits with one microphone
but saved 414 with two. The two parts did not act independently.
With headset timing, applying both saved 539 more edits than
the sum of their separate effects. Changing all bands equally
increased discrepancies in all six meetings with either guide.

## AgentBench W11: transferring attention from the original recognizer — 2026-12-21

**Using the original recognizer's attention weights lost 15
developer values overall.** The [comparison](../benchmarks/results/20261221-agentbench-w11-stock-attention.json)
kept the [specialist](#agentbench-w11-restoring-parts-of-the-specialist--2026-12-21)
but changed what it borrowed at each of the last eight layers.
The attention weights determine how much each frame contributes.
The value vectors contain the information those frames supply.

| What the specialist borrowed | Word edits of 11,072 | Values of 440 | All values correct of 91 |
|---|---:|---:|---:|
| Nothing | 348 | 393 | 54 |
| Attention weights from the original run | 399 | 378 | 50 |
| Value vectors from the original run | 547 | 310 | 17 |
| Both from the original run | 798 | 303 | 15 |
| Original attention parameters applied to specialist features | 346 | 392 | 55 |
| Selection on other speakers | 351 | 392 | 55 |

Transferring attention weights gained nine values and lost 24.
All three speaker groups lost values overall. Even though the
two runs together contained 402 correct values, choosing entire
recordings with the answers could recover at most 400.
Neither the fixed comparison nor selection reached 399.

## AgentBench W11: similar readings from different recognizers — 2026-12-21

**Giving similar readings less weight added 29 natural word
errors.** The [comparison](../benchmarks/results/20261221-agentbench-w11-reader-similarity.json)
measured agreement within one recording at a time. Two readings
were similar if their distance was small compared with their
average distances to the full group. The study kept the
[original alternatives](#agentbench-w11-including-minority-readings--2026-12-21)
and all checks for possible missing words.

| How the eight readings counted | Natural errors | General macro U-WER |
|---|---:|---:|
| Equal weight | 1,565 | 5.00190% |
| Less weight for similar readings | 1,594 | 5.12510% |
| Count each distinct reading once | 1,609 | 5.17840% |
| More weight for similar readings | 1,557 | 4.96149% |

No comparison added a multiword deletion or changed a protected
marker. All three group selections and all ten source selections
gave similar readings more weight. That control saved eight
errors on LibriSpeech other. Changes elsewhere canceled in the
natural error count. It missed the 4.90% requirement for a teacher.
Eight recognizers do not meet the device budget. No new sample was drawn.

## AgentBench W11: listening for one more word — 2026-12-21

**The acoustic check saved 49 word edits but allowed two new
multiword deletions.** The [comparison](../benchmarks/results/20261221-agentbench-w11-acoustic-insertions.json)
kept the same 173 disagreements between the two
[omission checks](#agentbench-w11-when-a-teacher-also-misses-a-word--2026-12-21).
[Wav2Vec2 Base 960h](https://huggingface.co/facebook/wav2vec2-base-960h/tree/22aad52d435eb6dbaf354bdad9b0da84ce7d6156)
could represent all eight readings on 139 of them. The other
34 kept the more conservative reading.

For each possible loss, the [letter calculation](#w11-acoustic-support-for-an-extra-word)
compared the probability of a reading with an extra word to
the probability without it. A ratio of 1% or more for any
reader at any disputed gap prevented the change. The fixed rule
allowed 105 changes. Independent calculations agreed on all
37,362 probability sums, including the reversed-frame control.

| What could prevent a change | General macro U-WER | New deletion spans |
|---|---:|---:|
| Every earlier omission check | 5.0501% | 0 |
| A supported omission that could cause a loss | 4.8633% | 2 |
| Any word at a disputed gap | 4.9624% | 1 |
| Any word at any gap | 5.0236% | 0 |
| Selection on other recording groups | 5.0049% | 1 |

Neither the fixed rule nor selection met both requirements.
This comparison used nine recognizers. It did not qualify
a local recognizer or authorize a new sample.

## AgentBench W11: when a replacement keeps the word count — 2026-12-21

**A change that deleted no words from either earlier reading
could still lose two or more consecutive reference words.**
The [alignment comparison](../benchmarks/results/20261221-agentbench-w11-nonshortening.json)
started with the [similarity control](#agentbench-w11-similar-readings-from-different-recognizers--2026-12-21).
It required a closer match to the group, the
[acoustic check](#agentbench-w11-listening-for-one-more-word--2026-12-21)
and no deletions under any best alignment from either native
recognition or the control.

The 52 accepted changes saved 36 natural word edits and added
13. General macro U-WER fell from 4.96149% to 4.87583%.
Comparing both readings to the reference revealed two new
deletion spans against each baseline. All three group selections
and all ten source selections kept the earlier control.
Neither result qualified for training.

## AgentBench W11: matched word order in authored instructions — 2026-12-21

**The authored scripts alone supplied too few training pairs.**
The [source check](../benchmarks/results/20261221-agentbench-w11-script-supply.json)
paired each generated instruction with the same words in random
order. It checked the written, acoustic, expanded and shuffled
forms against the protected word runs and value fingerprints.

Of 16,384 training draws, 12,647 had a protected value match
in at least one form. One was a duplicate. The remaining
3,736 pairs supplied 1,184,473 character and end targets per
condition. The minimum was 8,192 pairs and two million targets.
The 512 separate checks did not count toward either minimum.
No model was trained on this set alone.

## AgentBench W11: agreement on the words to change — 2026-12-21

**Requiring three confirmations recovered no additional values
overall.** The [comparison](../benchmarks/results/20261221-agentbench-w11-word-confirmations.json)
accepted a replacement only when every best word alignment
agreed on its boundaries. A change needed an
[attention reading](#agentbench-w11-transferring-attention-from-the-original-recognizer--2026-12-21),
a convolution or feed-forward reading, and the
[uniform control](#agentbench-w11-restoring-parts-of-the-specialist--2026-12-21)
to supply the same words.

The rule made 47 changes in 33 recordings. It gained three
developer values and lost three. Complete readings increased
from 54 to 56 of 91. Selection on other speakers recovered
392 of 440 values with 344 word edits.

Even choosing any compatible subset of the changes with
the answers could recover at most 396 values. Removing the
uniform check raised the limit to 398, below the 399 required
for this teacher comparison.

## AgentBench W11: learning word order from software conversations — 2026-12-21

**The models recognized shuffled text but did not recover
more developer values.** A separate [mixed comparison](../benchmarks/results/20261221-agentbench-w11-letter-order.json)
kept the [original minimums and exclusions](#agentbench-w11-matched-word-order-in-authored-instructions--2026-12-21).
It paired 2,048 authored instructions and 6,144 passages from
[Changelog Media LLC and contributors](https://github.com/thechangelog/transcripts/tree/44a0e16c5919d332e05de481919fbfca90a2c90b)
with permutations of their words. The passages came from
1,328 training episodes. Keep the text and model files with
the attribution and [CC BY-SA 4.0 licence](https://creativecommons.org/licenses/by-sa/4.0/).

At each size, one letter model learned the original order and
one learned the shuffled order. Their score difference favored
the original on 503 of 512 separate scripts and all 512 passages
from 295 other episodes at full size. The two files totaled
1,396,352 bytes. Neither model could propose new words.

| How earlier acoustic alternatives were scored | Synthetic misses of 1,537 | Developer edits of 11,072 | Values of 440 |
|---|---:|---:|---:|
| Original search | 462 | 348 | 393 |
| Earlier margins alone | 461 | 351 | 393 |
| Score difference after 2,048 pairs | 460 | 350 | 393 |
| Score difference after 8,192 pairs | 461 | 353 | 393 |

Neither size reduced synthetic misses by 5%. All three speaker
selections kept the original. The eight sets of complete readings
together contained only 394 correct values.

## AgentBench W11: interaction between groups of layers — 2026-12-21

**Combining the separate changes from two groups of layers
lost 31 developer values overall.** The [comparison](../benchmarks/results/20261221-agentbench-w11-layer-interactions.json)
kept the input to the last eight layers fixed. It tested
the first four and last four adapted layers separately.
It added the two changes to the original label scores, then
compared the sum with running all eight adapted layers together.

| Adaptation | Word edits of 11,072 | Values of 440 | Complete readings of 91 |
|---|---:|---:|---:|
| All eight layers together | 348 | 393 | 54 |
| First four only | 851 | 309 | 18 |
| Last four only | 460 | 343 | 29 |
| Sum of separate changes | 413 | 362 | 42 |
| Double the difference between the joint result and the sum | 417 | 366 | 35 |

The sum gained seven values and lost 38. All three speaker
groups selected the intact specialist. A reporting error
interrupted the calculation when no combination of the intact
and summed readings could reach 399. An independent calculation
confirmed the limit of 398 without changing any reading.

## AgentBench W11: Odesa Mini size and precision — 2026-12-21

**Odesa-1 Mini exceeds the device budget even at four bits
per parameter.** The [release check](../benchmarks/results/20261221-agentbench-w11-mini-release.json)
verified eight original [SperoAI files](https://huggingface.co/SperoAI/odesa-1-mini/tree/ccc89bf1a71db2c3f97f521a0a2b59862a6b71a7)
under Apache 2.0. Its 2,038,052,480 parameters would require
1,019,026,240 bytes at that width, before any other data.
The [publisher's nine sets](https://huggingface.co/SperoAI/odesa-1-mini/blob/ccc89bf1a71db2c3f97f521a0a2b59862a6b71a7/README.md)
include URGENT24 and Monsoon, not Common Voice and FLEURS.
Their average does not measure the December endpoint.

The original weights use BF16. Conversion to FP16 changed
316,358 values, including 2,033 that became zero. The check
refused that conversion before any recording entered the model.
FP32 preserved every weight exactly. These checks establish
neither recognition accuracy nor application performance.

## AgentBench W11: vocabulary changes in TheWhisper — 2026-12-21

**The two tokenizers are not interchangeable.** The
[release check](../benchmarks/results/20261221-agentbench-w11-whisper-vocabularies.json)
compared the public [TheStage AI checkpoint](https://huggingface.co/TheStageAI/thewhisper-large-v3-turbo/tree/6990767a4b1c15bd7d3a77ba6953236bc8acdb1d)
with [OpenAI Whisper](https://huggingface.co/openai/whisper-large-v3-turbo/tree/41f01f3fe87f28c78e2fbf8b568835947dd65ed9).
Of 51,866 IDs, 582 represent different symbols. Both vocabularies
give the same ID and spelling to every token on OpenAI's list of
88 exclusions. The text decoder can emit 82 of those without the
list. The other six lie outside its output range.

This permits a comparison with and without the list **within**
each model. A comparison between releases also changes the
vocabulary. The 12 public files total 3,240,018,501 bytes.
Keep TheStage AI's [CC BY 4.0 attribution](https://creativecommons.org/licenses/by/4.0/)
and OpenAI's MIT notice. The [training report](https://app.thestage.ai/blog/TheWhisper-tech-report?id=7)
does not establish separation from the December recordings.
No SDK, subscription or hosted recognition was used.

## AgentBench W11: hiding fifths of each recording — 2026-12-21

**The correction added 66 general word edits and lost two
developer values overall.** This [comparison](../benchmarks/results/20261221-agentbench-w11-five-input-masks.json)
adapted [Mask the Bias](https://arxiv.org/abs/2305.03837) to Granite.
Five passes each hid a different fifth of the input features
before the first layer. A sixth used the full input. Where a
mask changed the predictions substantially, the decoder reduced
the influence of labels still likely without that speech.

| Correction | General macro U-WER with word-count check | Developer word edits of 11,072 | Values of 440 |
|---|---:|---:|---:|
| None | 5.4051% | 348 | 393 |
| Five masks | 5.7008% | 361 | 391 |
| Same corrections shifted in time | 5.8630% | 367 | 390 |
| Include likely blank frames | 5.7245% | 367 | 391 |

The five masks saved 32 natural word edits and added 98.
The paired 95% interval for the increase was 0.094 to 0.608
percentage points. One new multiword deletion appeared against
the matched control. All three developer speaker groups selected
the unmodified search. The independent replay matched all
7,884 searches. This is not a [device timing result](asr.md#model-contract-and-vendor-rules).

## AgentBench W11: when two sounds differ in voicing — 2026-12-21

**Treating eight pairs of sounds as equivalent did not change
any developer reading.** The [comparison](../benchmarks/results/20261221-agentbench-w11-voicing-classes.json)
kept both [pronunciation models](#agentbench-w11-pronunciation-evidence-at-two-depths--2026-12-21)
fixed. It summed the probability of complete pronunciations
that differed only in voicing. It combined sounds after removing
repeats and blanks. For example, consecutive P and B still
counted as two sounds, unlike two consecutive P labels.

The check covered 488,280 short paths and reproduced 71,176
likelihoods by reversing both the frame scores and the target
labels. Combining the pairs earlier or assigning different partners also left the
developer result at 344 word edits and 395 of 440 values.
All three speaker groups selected the original pronunciation
score. On general speech the proposed rule changed four readings,
saved one word edit and added two. Macro U-WER rose from 5.4062%
to 5.4093% without new multiword deletions.

## AgentBench W11: independent corroboration by Odesa Mini — 2026-12-21

**The primary rule added three multiword deletion spans.**
The [comparison](../benchmarks/results/20261221-agentbench-w11-mini-corroboration.json)
kept the [eight-reader control](#agentbench-w11-similar-readings-from-different-recognizers--2026-12-21)
unless another complete reading reduced disagreement with the
group and passed both deletion checks against Odesa's words.
The primary rule also required that reading to lie on a shortest
word-edit path from the control to Odesa. The checks against
Odesa did not detect the losses against the reference.

| Rule | Natural edits | General macro U-WER | New spans against native | Marker changes |
|---|---:|---:|---:|---:|
| Eight-reader control | 1,557 | 4.96149% | 0 | 0 |
| Shortest path | 1,508 | 4.81869% | 3 | 0 |
| Require the same complete lexical reading as Odesa | 1,524 | 4.88548% | 0 | 0 |
| Odesa alone | 1,650 | 5.41259% | 22 | 78 |

Exact agreement admitted 54 of 173 disputed readings. It saved
46 natural edits and added 13 against the eight-reader control.
All three cluster selections and all ten source selections chose
exact agreement. This was a control, not a replacement for the
failed primary. Nine recognizers exceed the device budget.
No training or independent draw follows from this result.

Four processes stopped at the 16 GB combined memory limit.
The completed runs kept all prior verified decisions and used
the [original weights in FP32](#agentbench-w11-odesa-mini-size-and-precision--2026-12-21).
Releasing idle memory between layers preserved all measured
cache entries and scores on two earlier batches. The uncached
check matched all 40,658 decisions on 1,880 recordings, including
the end tokens. One empty reading stayed in the scores.

## AgentBench W11: which confirmed readings Granite can spell — 2026-12-21

**The seven-nat budget ruled out 130 of 389 changes.**
The [calculation](../benchmarks/results/20261221-agentbench-w11-stock-spelling.json)
asked whether the [exact-agreement control](#agentbench-w11-independent-corroboration-by-odesa-mini--2026-12-21)
could be reproduced from the 24 saved stock labels per frame.
It used the [least costly raw path](#w11-can-the-recognizer-spell-a-reading)
with the proposed spelling. A match ignored ASCII letter case
and treated common sentence punctuation as word boundaries.
When no path qualified, the original greedy reading remained.

| Limits on the path | Changes possible | General macro U-WER | New spans against the control |
|---|---:|---:|---:|
| All listed labels | 375 | 4.97904% | 3 |
| Also use the usual −12 extension floor | 368 | 4.97739% | 3 |
| Also limit total loss against greedy to seven nats | 259 | 5.23258% | 11 |

No row added a deletion span against native recognition. Under
the last two limits, requiring the exact raw spelling instead
allowed 218 changes. With the seven-nat limit, even choosing
between the 259 replacements and native with the answers gave
5.05829%. This bound applies only to those choices. Every row
still needed nine recognizers to propose the target.

## AgentBench W11: separating Whisper adaptation from symbol suppression — 2026-12-21

**The adapted release saved 593 natural word edits against the
original with both decoders open, but made 71 more than Granite.**
The [matched comparison](../benchmarks/results/20261221-agentbench-w11-whisper-suppression.json)
kept each release's [own vocabulary](#agentbench-w11-vocabulary-changes-in-thewhisper--2026-12-21).
It changed only the availability of the same 82 ordinary symbols
within that release. Both retained the first-step exclusions.

| Greedy English decoder | Natural edits | General macro U-WER | New spans against native | Marker changes |
|---|---:|---:|---:|---:|
| Native Granite | 1,718 | 5.5538% | 0 | 0 |
| OpenAI, symbols blocked | 2,377 | 8.0794% | 117 | 71 |
| OpenAI, symbols available | 2,382 | 8.0923% | 117 | 72 |
| TheStage AI, symbols blocked | 1,780 | 5.8481% | 24 | 84 |
| TheStage AI, symbols available | 1,789 | 5.8733% | 26 | 85 |

Allowing the symbols changed 48 original readings and 45 adapted
readings. It increased edits in both. The uncached check matched
all 162,627 token decisions. All 1,880 original blocked readings
matched the earlier run exactly. The public checkpoint with
symbols available failed the accuracy and safety requirements.
This comparison does not establish independent training data.

## AgentBench W11: different symbols between the same words — 2026-12-21

**The original human recordings supplied 456 training pairs
and 41 check pairs.** The [supply check](../benchmarks/results/20261221-agentbench-w11-symbol-contexts.json)
kept the [Speech2LaTeX partitions](#w11-mixed-letters-and-digits).
Each pair had two different letters or two different digits
between the same two words in prompts from one source group.
The rest of the prompts could differ. No recording occurred twice.

| Partition | Letter pairs | Digit pairs | Source groups |
|---|---:|---:|---:|
| Training | 289 | 167 | 18 |
| Check | 33 | 8 | 3 |

Two matching procedures and a minimum vertex cover confirmed
the largest pair counts under the fixed split of sentence IDs.
The two partitions shared 21 letter types and seven digit types.
Agreement between the prompt and the automatic symbol reading
did not verify what the speaker said. The counts justify testing
paired training, not a recognition claim.

## AgentBench W11: mixing filtered and original speech — 2026-12-21

**The equal mixture increased room microphone discrepancies
by 36 edits.** This [comparison](../benchmarks/results/20261221-agentbench-w11-single-filter.json)
used [DeepFilterNet3 by Schröter and colleagues](https://arxiv.org/abs/2305.08227)
on one [AMI microphone](#w11-matched-ami-microphones) at a time.
It compared equal mixing with full filtering and with sample
rate conversion alone. Unlike the [learned mixture](https://arxiv.org/abs/2501.02452)
of Cui and colleagues, the proportion was fixed. Keep the
[MIT notice](https://github.com/Rikorose/DeepFilterNet/blob/7b14b895fe7fc42cab72b4a4c1e49c982bd6404b/LICENSE-MIT)
with the original weights.

| Input to stock Granite | Room edits | Complete room matches of 1,768 | Headset edits |
|---|---:|---:|---:|
| Original | 2,282 | 816 | 1,380 |
| Convert to 48 kHz and back to 16 kHz | 2,292 | 811 | 1,370 |
| Full filtering | 6,116 | 288 | 1,501 |
| Equal mixture | 2,318 | 807 | 1,368 |

Full filtering increased room discrepancies in all six meetings.
Room deletions rose from 908 to 3,371. The mixture restored
40 complete room readings but lost 49. Both microphone columns
compare with the same 26,266 provider words. These meetings
share speakers. No filter advanced to general speech.

## AgentBench W11: learning which recording contains each symbol — 2026-12-21

**All six models already distinguished every check pair.**
The [training comparison](../benchmarks/results/20261221-agentbench-w11-symbol-assignments.json)
kept both recordings in each [matched pair](#agentbench-w11-different-symbols-between-the-same-words--2026-12-21)
intact. The paired loss favored the original assignment of two
symbols over swapping them. The separate loss compared each
recording with the other symbol independently. Each fit also
used the same 1,536 synthetic training examples.

| Training objective | Symbol edits with 114 training pairs | Symbol edits with 456 training pairs |
|---|---:|---:|
| Original labels only | 220 | 140 |
| Also compare each alternative separately | 225 | 138 |
| Also compare both assignments together | 221 | 145 |

These counts compare complete recognition with 1,370 prompt
symbols on 251 human readings. The narrower check offered only
two choices on each of 41 pairs. It could not distinguish the
models. The six decoders agreed word for word on 90 of 91
developer requests. Each gave 344 word edits and recovered
394 of 440 values. Each gained one value in each of the first
two speaker groups and lost one in the third. No further evaluation followed.

## AgentBench W11: changing acoustic sources during a pause — 2026-12-21

**Changing sources after two blanks gained one developer
value but lost another.** The [comparison](../benchmarks/results/20261221-agentbench-w11-source-paths.json)
allowed each path to use either the specialist or the original
model. On a new choice, the specialist had probability 0.85.
The search added the probabilities of all source choices for each
retained prefix. A change did not reset the text or repeat history.

| How often the source could change | Developer word edits | Values of 440 | Complete requests of 91 |
|---|---:|---:|---:|
| Earlier decoder with fixed correction | 348 | 393 | 54 |
| Never, one source per path | 368 | 391 | 54 |
| Every frame | 356 | 390 | 54 |
| After the first blank in each run | 353 | 393 | 55 |
| After the second blank in each run | 352 | 393 | 55 |

Two calculations agreed on all 364 winning paths. All three
speaker groups kept the earlier decoder. Even including the
specialist alone, the six sets of readings contained only 394
correct values in total.

## AgentBench W11: learning an input filter from recognition loss — 2026-12-21

**The learned filter added 48 room word edits, including 35
more deletions.** The [comparison](../benchmarks/results/20261221-agentbench-w11-recognition-filter.json)
kept Granite fixed. It measured how each input level affected
the recognition loss on [1,941 AMI training pairs](#agentbench-w11-limiting-extra-labels-on-room-recordings--2026-12-21).
Each band used increases and decreases over the preceding 10,
20, 40, 80 and 160 ms. Changes were limited to 2 dB.
Recognition used one microphone at a time.

| Filter | Room edits | Complete room matches of 1,768 | Headset edits |
|---|---:|---:|---:|
| None | 2,282 | 816 | 1,380 |
| Preceding levels, 485 pairs | 2,329 | 809 | 1,372 |
| Preceding levels, 1,941 pairs | 2,330 | 794 | 1,389 |
| Following levels, 1,941 pairs | 2,316 | 805 | 1,384 |
| Constant per band, 1,941 pairs | 2,289 | 812 | 1,371 |

The full past-level filter saved 120 edits and added 168 against
the provider text. Only two of six meetings improved. The middle
95% of the meeting resamples gave one to 93 more edits.
The meetings share speakers. No filter advanced to general speech.

## AgentBench W11: a public coding-agent dictation set — 2026-12-21

**The test partition contained 28 distinct sentence IDs,
fewer than the required 32.** The [metadata check](../benchmarks/results/20261221-agentbench-w11-delegation-metadata.json)
examined the publisher's standalone [Claude Dictations release](https://huggingface.co/datasets/Hebrish/Claude-Dictations/tree/3e33c4cc5bac7a7deec6e05d47fccca7d5a4aa58).
None of its 29 take IDs matched the 18,249 public Tech Sentences
IDs. Both sets have the same contributor.

The [publisher](https://huggingface.co/datasets/Hebrish/Dataset-Index/blob/aea74253be8bea14b8975682146fb02a2a1187ee/README.md)
permits reuse. The card specifies CC BY 4.0 with separate
sentence attribution. No test take matched the earlier
Tech Sentences rules for establishing that attribution.
No audio was requested and no training row was substituted.

## AgentBench W11: checking technical spellings at different start times — 2026-12-21

**Requiring support at three other start times lost five
technical terms overall against Qwen.** The [comparison](../benchmarks/results/20261221-agentbench-w11-term-onsets.json)
kept the [original proposals](#agentbench-w11-hearing-the-boundaries-of-technical-terms--2026-12-21).
It accepted a change only if its spelling cost less than the
original on all three readings with 20, 40 and 60 ms of added
initial silence. No reading received a term bonus during this check.

| Selection on nine FOSDEM talks | Misses against Qwen of 886 | Unsupported | Misses on agreement subset of 432 | Unsupported |
|---|---:|---:|---:|---:|
| Stock beam | 90 | 60 | 19 | 13 |
| Check original start only | 98 | 57 | 19 | 10 |
| Check three other starts | 95 | 59 | 19 | 11 |
| Check three other starts, positive bonuses only | 87 | 62 | 17 | 13 |

The primary rule changed 44 readings. Even with the answers,
the permitted choices could not reduce Qwen misses below 87.
The required 5% reduction needed 85 or fewer. The second
comparison uses 800 clips where Cohere and Parakeet agreed.
Neither comparison measures human transcription accuracy.

## AgentBench W11: keeping every spoken value in order — 2026-12-21

**Only three of 37 incomplete requests had a low-cost path
that also preserved the words next to each value.** The
[joint check](../benchmarks/results/20261221-agentbench-w11-ordered-detail.json)
used the answers to measure what the existing recognizer could
spell. It produced no new transcript. On 47 of 91 requests the
annotation list was not in spoken order. Each script gave one
unambiguous placement of its values without reusing words.

| Requirement on the 37 incomplete requests | Possible | Within three nats of the best frame assignment |
|---|---:|---:|
| [Each value on a separate path](#agentbench-w11-spoken-values-across-complete-paths--2026-12-21) | 30 | 7 |
| All values in spoken order on one path | 30 | 6 |
| Also keep one word on each side when present | 30 | 3 |
| Reverse the order of the values | 0 | 0 |

Two calculations agreed on 1,638 comparisons. Removing the
extension cutoff allowed one more complete set. That set cost
more than three nats. The minimum for another search was eight requests
with their neighboring words. This check requires the scripted
words. The leaderboard estimate also credits equivalent forms.

## AgentBench W11: compact TranscribePsy2 files — 2026-12-21

**The Q8_0 file fits the size limit. Its blank label differs
from the original model’s.** The [release check](../benchmarks/results/20261221-agentbench-w11-verbatim-transducer.json)
verified Tether AI Research’s [two verbatim files](https://huggingface.co/qvac/TranscribePsy2-0.6B-ggufs/tree/73eabe20227ab95d3bc4610331e62758df8614a0).
Keep the Apache 2.0 licence, the publisher’s attributions and the
CC BY 4.0 credit for [NVIDIA Parakeet TDT v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3/tree/541d1f99c6b0c3cd0b11a95167540bb8edefd82b).

| TranscribePsy2-0.6B | File bytes | Blank label |
|---|---:|---:|
| F16 | 1,407,570,464 | 8,202 |
| Q8_0 | 749,639,392 | 8,202 |

All 8,192 previous spellings retained their numbers. Ten new
symbols precede the blank. Neither file includes the editing mode.
Two calculations checked all 1,354 stored arrays. A separate
double-precision calculation checked all 24 layers of both models
on synthetic inputs. These are not timing or recognition results.
The [training description](https://huggingface.co/qvac/TranscribePsy2-0.6B/tree/262713ce81f8284619a16847a53c98554b07ee4c)
names several evaluation corpora. File-level overlap is unknown.

## AgentBench W11: giving spoken instructions more time — 2026-12-21

**Slowing speech lost ten developer values overall.** The
[comparison](../benchmarks/results/20261221-agentbench-w11-grain-clock.json)
increased the duration by one eighth. It aligned overlapping
80 ms sections by waveform similarity and blended them without
changing the sample rate. The same 91 instructions then supplied
83,772 recognition frames instead of 74,462.

| Input | Word errors of 11,072 | Values of 440 | Complete requests of 91 |
|---|---:|---:|---:|
| Original | 348 | 393 | 54 |
| Longer, without alignment | 388 | 384 | 51 |
| Shorter, with alignment | 381 | 382 | 46 |
| Longer, by interpolating band levels | 373 | 388 | 54 |
| Longer, with alignment | 394 | 383 | 51 |

The longer aligned version gained five values and lost 15.
The paired 95% interval across speakers was three to 17 fewer
values. All three selections on other speakers retained the
original recording. No further evaluation followed.

## AgentBench W11: limits of counting vowel sounds — 2026-12-21

**Even with the answers, choosing by vowel count could gain
only four developer values.** The [calculation](../benchmarks/results/20261221-agentbench-w11-vowel-limit.json)
kept the highest-ranked alternative for each different count
in a region. It allowed one change per request, no lost value
and at most 352 word edits across the 91 recordings.

| Available changes | Choices | Maximum gains over 393 values |
|---|---:|---:|
| Highest score per different vowel count | 741 | 4 |
| Any different vowel count | 1,316 | 6 |
| Highest score per different vowel sequence | 1,845 | 9 |
| All original alternatives | 5,889 | 14 |

Only two of the four possible gains were missing from the
[pronunciation control](#agentbench-w11-gaps-between-pronunciation-labels--2026-12-21).
The count test required eight gains, including four beyond that
control. No detector was trained. The counts come from dictionary
pronunciations, not measured syllables.

## AgentBench W11: the worst case across microphone responses — 2026-12-21

**Protecting against the worst simulated microphone response
recovered no additional developer value.** The
[comparison](../benchmarks/results/20261221-agentbench-w11-channel-regret.json)
raised or lowered the frequency bands along three smooth curves,
by up to 3 dB, without moving a frame. It then measured how much
each of six changed inputs altered the [complete probability](#w11-acoustic-scores-for-local-changes)
of 5,889 existing alternatives.

| How the seven inputs were combined | Word errors of 11,072 | Values of 440 | Complete requests of 91 |
|---|---:|---:|---:|
| Original search | 348 | 393 | 54 |
| Mean score | 347 | 394 | 55 |
| Best worst score | 348 | 393 | 54 |
| Most first places | 351 | 393 | 54 |
| Reverse the measured changes | 351 | 393 | 54 |
| Smallest worst regret | 347 | 393 | 54 |

Regret is the shortfall against the best alternative for the
same input. All seven rules together contained 394 correct
values. Selection on other speakers returned the original count.
The rule needed 397 values. No further evaluation followed.

## AgentBench W11: TranscribePsy2 against its parent — 2026-12-21

**The adapted transducer beat its parent but not Granite on
general speech.** The [comparison](../benchmarks/results/20261221-agentbench-w11-verbatim-comparison.json)
ran the [two verified files](#agentbench-w11-compact-transcribepsy2-files--2026-12-21)
and NVIDIA Parakeet TDT v3 with greedy decoding, the same input
features and no language model. The first developer row uses the
specialist and its language model. The other rows had no
developer training.

| Model | General macro U-WER | New deletion spans | Developer edits of 11,072 | Values of 440 |
|---|---:|---:|---:|---:|
| Granite | 5.5538% | 0 | 348 | 393 |
| Parakeet TDT v3 | 6.5417% | 34 | 1,059 | 344 |
| TranscribePsy2 F16 | 6.2144% | 22 | 742 | 364 |
| TranscribePsy2 Q8_0 | 6.2092% | 22 | 741 | 362 |

TranscribePsy2 improved on Granite only for GigaSpeech and FLEURS.
Unadapted Granite recovered [287 of the same 440 values](#agentbench-w6-verbatim-recognizer--2026-12-19).

On the nine open lectures the Q8_0 file missed 80 of 886 technical
terms against Qwen, where Granite missed 90. It had the same 60
unsupported terms and 324 fewer word edits. Its parent supplied
half of the second lecture check, so that check favors it. These
are machine comparisons, not human accuracy.

The general and developer requirements failed. The weights ran in
floating point on CUDA, so this does not measure a native engine.

## AgentBench W11: training TranscribePsy2 on the specialist speech — 2026-12-22

**Training recovered 20 more developer values, but general speech
became worse.** The [comparison](../benchmarks/results/20261222-agentbench-w11-transducer-specialist.json)
trained the upper half, predictor and joint head of
[TranscribePsy2](#agentbench-w11-transcribepsy2-against-its-parent--2026-12-21)
on the 13 manifests of the [W8 replication `x1k8b`](#agentbench-w8-deeper-recognizer-fused-decoder--2026-12-19).
It kept that run’s optimizer, schedule and batch limits. The loss
was the exact likelihood over all token and duration alignments.
The transducer readings are greedy and use no language model.

| Reading | Developer edits of 11,072 | Values of 440 | Complete requests of 91 | General macro U-WER | New deletion spans |
|---|---:|---:|---:|---:|---:|
| Granite specialist, mean of runs, with language model | 348 | 393 | 54 | | |
| Shipping Granite | | | | 5.5538% | 0 |
| TranscribePsy2, no developer training | 742 | 364 | 39 | 6.2144% | 22 |
| Trained on a quarter of the recordings | 372 | 383 | 49 | 6.5244% | 26 |
| Trained on all 32,838 recordings | 355 | 384 | 52 | 6.6247% | 26 |

Two single Granite runs of this recipe recovered 371 and 376 values
with greedy decoding. The full transducer run needed 397 values and
at most 352 edits. It failed both limits. On the open lectures it
missed 90 terms against Qwen, where the untrained model missed 82.

The published tokenizer file lists the ten digits as added tokens,
so the library writes `5th` as `5 th`. Training used a corrected
encoder that equals the publisher’s embedded SentencePiece model on
all 32,873 texts.

## AgentBench W11: a language model for the transducer — 2026-12-22

**With a four-gram, the untrained transducer recovered 387 of 440
developer values.** The [search study](../benchmarks/results/20261222-agentbench-w11-transducer-language.json)
built the [routes four-gram](#w6-verbatim-recognizer) from the same text
over TranscribePsy2’s own pieces. The search adds the probabilities
of equal token histories at equal frames. It can also subtract the
transducer’s own label prior. Its settings were fixed. The untrained
model’s developer readings chose one of them before any trained model
was searched.

| Reading | Developer edits of 11,072 | Values of 440 | Complete requests of 91 | General macro U-WER |
|---|---:|---:|---:|---:|
| Granite specialist with its language model | 348 | 393 | 54 | |
| Untrained transducer, greedy | 742 | 364 | 39 | 6.2144% |
| Untrained, search without a language model | 808 | 375 | 44 | 6.0181% |
| Untrained, chosen setting | 437 | 387 | 51 | 6.1979% |
| Trained, greedy | 355 | 384 | 52 | 6.6247% |
| Trained, same setting | 333 | 391 | 54 | 6.4033% |
| Trained, setting chosen on other speakers | 336 | 391 | 54 | |

The trained transducer needed 397 values and failed. It is one
training run, and the Granite row is a mean of several. At a weight
of 0.3 without enough reward per piece, the four-gram deleted speech:
one setting made 3,778 errors on the untrained model. Both files and
the spelling list total 912 MB. The search has no native engine and
no latency measurement.

## AgentBench W11: between the published and the trained transducer — 2026-12-22

**Three quarters of the way to the trained weights recovered 398
developer values, seven more than the trained weights.** The
[comparison](../benchmarks/results/20261222-agentbench-w11-transducer-path.json)
tested fixed points on the straight line between published
TranscribePsy2 and the [trained transducer](#agentbench-w11-training-transcribepsy2-on-the-specialist-speech--2026-12-22).
No model was trained. The search used the
[locked language setting](#agentbench-w11-a-language-model-for-the-transducer--2026-12-22).

| Position | Developer edits of 11,072 | Values of 440 | Complete requests of 91 | General macro U-WER |
|---|---:|---:|---:|---:|
| 0, published | 437 | 387 | 51 | 6.1979% |
| 0.25 | 378 | 393 | 53 | 6.1621% |
| 0.5, fixed in advance | 337 | 395 | 52 | 6.1490% |
| 0.75 | 323 | 398 | 55 | 6.2682% |
| 1, trained | 333 | 391 | 54 | 6.4033% |
| Chosen on other speakers | 323 | 398 | 55 | |

Training changed which values were correct: each end recovered at
least 16 values that the other missed. The five points together
recovered 408. Both frozen gates failed. The fixed point missed the
minimum of 397 values. The choice on other speakers took 0.75 every
time, but one of the three speaker groups lost one value against the
[Granite specialist](#agentbench-w10-spelling-and-decoder-alternatives--2026-12-20).
Developer readings chose this point, so only a new candidate on
separate recordings can confirm it.

## AgentBench W11: which half of the transducer learned — 2026-12-22

**The encoder carried the gain. The trained label predictor and joint
head added almost nothing.** The [grid](../benchmarks/results/20261222-agentbench-w11-transducer-sides.json)
combined the encoder of each [weight position](#agentbench-w11-between-the-published-and-the-trained-transducer--2026-12-22)
with the label side of every position, on stored encoder frames.
Each cell shows values of 440 and word edits of 11,072.

| Encoder position | Published label side | Label side at 0.5 | Trained label side |
|---|---:|---:|---:|
| 0, published | 387 / 437 | 387 / 428 | 389 / 425 |
| 0.25 | 393 / 382 | 392 / 374 | 394 / 367 |
| 0.5 | 397 / 337 | 395 / 337 | 397 / 327 |
| 0.75 | 397 / 322 | 398 / 321 | 398 / 325 |
| 1, trained | 392 / 328 | 392 / 329 | 391 / 333 |

The combination fixed in advance, encoder 0.5 with the trained label
side, recovered 397 values but lost one value in one of three speaker
groups. The choice on other speakers also gave 397 and the same loss.
Both frozen gates failed. The [four-gram](#agentbench-w11-a-language-model-for-the-transducer--2026-12-22)
was the same in every cell.

## AgentBench W11: cloned and accented voices for the transducer specialist — 2026-12-22

**Both new voice sources made the specialist worse than new readings of the
same scripts by the existing synthesizers.** The [study](../benchmarks/results/20261222-agentbench-w11-clone-voices.json)
continued the [full specialist](#agentbench-w11-training-transcribepsy2-on-the-specialist-speech--2026-12-22)
for two epochs on 2,169 technical scripts and 600 self-labelled general
recordings, with three seeds per arm. The scripts were those that the
screen kept in all three arms. Cloned speech came from Qwen3-TTS 0.6B with
whole reference clips of 1,044 licensed speakers. Accented speech used the
control's voices and rates with rule-based phoneme changes for five
second-language groups.

Each cell lists the three seeds at the fusion plan's locked setting. Cost
is word edits plus three per missing value, averaged over the seeds.

| Arm | Speech | Word edits | Values of 440 | Complete | Cost | Against control (95% interval) |
|---|---:|---|---|---|---:|---|
| Start, the full specialist | | 333 | 391 | 54 | 480 | |
| Control, three existing synthesizers | 10.94 h | 335, 335, 338 | 393, 392, 393 | 55, 54, 55 | 478.0 | |
| Cloned licensed voices | 8.99 h | 394, 393, 389 | 384, 385, 384 | 49, 50, 50 | 559.0 | +81.0 (45.3 to 119.0) |
| Rule-based accents | 10.97 h | 403, 407, 391 | 384, 381, 386 | 48, 46, 49 | 569.3 | +91.3 (56.3 to 129.7) |

Every seed pair favoured the control. The accents also lost 18.7 of 2,151
real commands and 3.0 of 138 spelled strings on average. Neither arm
advances, so the accent reading of the remaining scripts was stopped. The
[general confirmation inventory](#w11-general-confirmation-inventory)
excludes all 7,200 synthesized clips.

## AgentBench W11: training only the transducer's label side — 2026-12-22

**Training the label side alone made the transducer worse.** The
[study](../benchmarks/results/20261222-agentbench-w11-transducer-label-side.json)
kept the published encoder frozen. It trained the projection, label
predictor and joint head (17 million values) on the 32,838 specialist
recordings, from encoder outputs cached once on CUDA. A frozen rule
chose the peak rate from three seed-1 runs by their held-out training
checks: 3e-4. Two more seeds of that rate and the mean of all three
followed. The table uses the fusion plan's locked setting.

| System | Word edits | Values of 440 | Complete | General macro U-WER |
|---|---:|---:|---:|---:|
| Published transducer | 437 | 387 | 51 | 6.1979% |
| Rate 3e-5 | 410 | 383 | 47 | 6.3808% |
| Rate 1e-4 | 416 | 377 | 45 | 6.4065% |
| Rate 3e-4, seeds 1, 2 and 3 | 441, 441, 443 | 371, 369, 370 | 44, 40, 42 | 6.5175%, 6.4498%, 6.4591% |
| Mean of the three 3e-4 runs | 437 | 369 | 43 | 6.4194% |

The mean lost values in all three speaker groups and failed the frozen
gate. Lower rates did less harm, but no rate helped. With the
[two-sided grid](#agentbench-w11-which-half-of-the-transducer-learned--2026-12-22),
this shows that the specialist's gain needs the encoder.

## AgentBench W11: three runs of the transducer recipe — 2026-12-22

**The three runs agreed closely, and their weight mean was weaker than
each run.** The [replication](../benchmarks/results/20261222-agentbench-w11-transducer-replication.json)
trained the [full specialist recipe](#agentbench-w11-training-transcribepsy2-on-the-specialist-speech--2026-12-22)
twice more. The seed changed only the order of the batches. The mean
takes each trained tensor's average. The table uses Metal frames and the
fusion plan's locked setting. Held values use the setting chosen on the
other speaker groups.

| System | Greedy values | Word edits | Values of 440 | Complete | Net by speaker group | Held values | General macro U-WER |
|---|---:|---:|---:|---:|---|---:|---:|
| Seed 20261221 | 384 | 333 | 391 | 54 | +1, 0, −3 | 391 | 6.4033% |
| Seed 20261222 | 384 | 341 | 392 | 54 | +1, +1, −3 | 390 | 6.3662% |
| Seed 20261223 | 382 | 333 | 392 | 55 | +2, 0, −3 | 392 | 6.3309% |
| Mean of the three | 383 | 331 | 389 | 52 | 0, −1, −3 | 385 | 6.3951% |

Every system lost 3 values in the third speaker group, so both frozen
gates failed. Averaging gave Granite about 10 more values; it gave this
transducer fewer. The first run repeated its earlier CUDA result exactly
on Metal frames.

## AgentBench W11: three quarters of the way to the three-run mean — 2026-12-22

**The fixed point failed again by one value in one speaker group.** The
[blend](../benchmarks/results/20261222-agentbench-w11-transducer-blend.json)
fixed three points between the published weights and the
[three-run mean](#agentbench-w11-three-runs-of-the-transducer-recipe--2026-12-22)
before any reading. The 0.75 point was the primary, because a
[single run](#agentbench-w11-between-the-published-and-the-trained-transducer--2026-12-22)
had done best there.

| Point | Word edits | Values of 440 | Complete | Net by speaker group | General macro U-WER |
|---|---:|---:|---:|---|---:|
| 0.5 | 338 | 396 | 53 | +5, +1, −3 | 6.1519% |
| 0.75, primary | 319 | 397 | 55 | +4, +1, −1 | 6.2357% |
| 1, the mean | 331 | 389 | 52 | 0, −1, −3 | 6.3951% |

The primary met the value, edit and complete thresholds, but the third
speaker group lost one value against the Granite specialist. Every
transducer system so far has lost values in that group, so the loss is
systematic. The 1 point wrote the mean's frames exactly.

## AgentBench W11: real lecture speech for the transducer specialist — 2026-12-22

**Real lecture speech made the fused specialist worse than new synthetic
readings.** The [study](../benchmarks/results/20261222-agentbench-w11-lecture-study.json)
continued the full specialist for two epochs on 1,404
[Indian English lecture clips](#w11-indian-english-technical-lectures)
(9.28 hours, 300 speakers) and the 600 general recordings of the
[voice study](#agentbench-w11-cloned-and-accented-voices-for-the-transducer-specialist--2026-12-22),
with three seeds. The control is that study's locked control arm, with
the same start, budget, settings and reading. Captions with digits or
other marks were left out, as were clips outside 1.2 to 4.5 caption
words per second.

| Arm | Word edits | Values of 440 | Complete | Cost | Against control (95% interval) | Acoustic setting: edits, values |
|---|---|---|---|---:|---|---|
| Start, the full specialist | 333 | 391 | 54 | 480 | | 353, 384 |
| Control, synthetic scripts | 335, 335, 338 | 393, 392, 393 | 55, 54, 55 | 478.0 | | 351 to 353, 385 to 386 |
| Lecture clips | 393, 391, 390 | 381, 376, 379 | 49, 46, 49 | 575.3 | +97.3 (60.0 to 136.0) | 333 to 337, 386 to 388 |

Every seed pair favoured the control. The lecture arm also lost 7.3 of
138 spelled strings and 35.7 of 2,151 commands, and general speech rose
to 6.51% (start 6.40%). Without the four-gram, the lecture runs had
fewer word edits than the control; the loss came with the language
setting, which was fixed on the published transducer. The plan judged
only that setting, so the acoustic result selects nothing.

## AgentBench W11: a language setting for each lecture run — 2026-12-22

**With its own language setting, the lecture arm only matched the
control.** The [analysis](../benchmarks/results/20261222-agentbench-w11-lecture-settings.json)
read every run of the [lecture study](#agentbench-w11-real-lecture-speech-for-the-transducer-specialist--2026-12-22)
with greedy decoding and the fusion plan's 12 settings. Each speaker
group used the setting with the lowest developer cost on the other two
groups. The lecture result suggested this test, so a pass would only
have been exploratory.

| Arm | Held word edits | Held values of 440 | Lowest-cost setting on all speakers | Edits and values there | Spelled strings of 138 |
|---|---|---|---|---|---|
| Start | 336 | 391 | 10 | 329, 391 | 102 |
| Control | 344, 405, 336 | 391, 389, 390 | 10 | 330 to 331, 391 to 392 | 102 |
| Lecture clips | 342, 349, 336 | 387, 385, 386 | acoustic, no four-gram | 333 to 337, 386 to 388 | 99 to 100 |

The lecture runs chose the acoustic setting in eight of nine speaker
groups. Their mean held cost was 504.3 against 511.7 for the control
(95% interval −70.7 to 46.3; seed pairs +10, −44 and +12), and they lost
2.3 spelled strings, more than the one-percent limit. Lecture training
improved the acoustic reading but removed the language model's benefit.

## AgentBench W11: training only the transducer's sound side — 2026-12-22

**Freezing the label side did not keep the language setting valid.** The
[study](../benchmarks/results/20261222-agentbench-w11-transducer-sound-side.json)
started from the [0.75 blend point](#agentbench-w11-three-quarters-of-the-way-to-the-three-run-mean--2026-12-22),
the best fused transducer so far. It trained only encoder blocks 12 to
23 and the projection, for two epochs and three seeds per arm. The
lecture arm used the [lecture study](#agentbench-w11-real-lecture-speech-for-the-transducer-specialist--2026-12-22)'s
clips and the control the voice study's synthetic control clips. Every
run kept the start's label predictor and joint head exactly.

| System | Fused: edits | Fused: values of 440 | Acoustic: edits | Acoustic: values | Fused general macro U-WER |
|---|---|---|---|---|---|
| Start, 0.75 blend | 319 | 397 | 355 | 388 | 6.2357% |
| Control | 345, 344, 345 | 391, 391, 392 | 355 to 358 | 384 to 386 | 6.2562% to 6.3285% |
| Lecture clips | 373, 375, 378 | 387, 384, 383 | 347 to 352 | 389 to 390 | 6.4421% to 6.5007% |

The lecture arm cost 50.7 more than the control (95% interval 11.0 to
93.7) in word edits plus three per missing value; every seed pair agreed.
Without the four-gram, the lecture runs had the most values, so the loss
comes from the interplay with the language model, not from the sound
itself. Both arms cost more than the start: more likelihood training
moves the model away from the blend's advantage. No run passed the gate.

## AgentBench W11: training on the fused search's own errors — 2026-12-22

**The gain did not transfer from synthetic to real speech.** The
[study](../benchmarks/results/20261222-agentbench-w11-expected-risk.json)
trained the [0.75 blend point](#agentbench-w11-three-quarters-of-the-way-to-the-three-run-mean--2026-12-22)
to lower the expected cost of its own fused readings, with the four-gram
and all bonuses in the loop. The cost was word edits plus three per
missing value on 2,487 noisy readings of fresh generated scripts, and
word distance to human references on 1,500 general training clips. The
likelihood control used the same clips. Up to nine readings per clip came
from the start's own search. The loss matched double-precision autograd
within 0.04%. A frozen rule on held-out training checks chose a weight of
1.0 for the likelihood term.

| System | Check cost, scripts | Fused: edits | Fused: values of 440 | Fused general macro U-WER |
|---|---:|---|---|---|
| Start, 0.75 blend | 200 | 319 | 397 | 6.2357% |
| Likelihood control, three seeds | | 345, 346, 343 | 388, 388, 389 | 6.3074% to 6.3134% |
| Expected risk, three seeds | 166 | 353, 345, 348 | 388, 388, 389 | 6.2933% to 6.3070% |

On developer recordings the risk arm matched the control (difference 4.0,
95% interval −2.0 to 10.0), and both cost about 50 more than the start.
Continued training on generated and pool speech undoes the blend's
advantage, whatever the objective. The next experiments change the
fusion or the training from the published weights instead.

## AgentBench W11: fusion weights for the best transducer — 2026-12-22

**The language weights were not what limited the blend.** The fusion
plan had chosen its setting on the unadapted transducer, which needs the
four-gram far more than the trained one. The [study](../benchmarks/results/20261222-agentbench-w11-fusion-weights.json)
searched 180 fixed settings on the unchanged
[0.75 blend point](#agentbench-w11-three-quarters-of-the-way-to-the-three-run-mean--2026-12-22):
four-gram weight 0.2 to 0.6, subtraction of the predictor's own prior 0
to 0.45, and three word and piece bonuses each.

| Setting | Word edits | Values of 440 | Complete | Net by speaker group |
|---|---:|---:|---:|---|
| Locked, from the unadapted model | 319 | 397 | 55 | +4, +1, −1 |
| Best on all speakers | 315 | 397 | 55 | +4, +1, −1 |
| Chosen on the other two groups | 342 | 395 | 53 | +3, 0, −1 |

The held choice failed the gate. The best setting only halves the word
bonus and saves four edits; a stronger four-gram or more prior
subtraction never won. At that setting general speech stayed at 6.2332%
(6.2357% locked).

## AgentBench W11: lecture runs at three quarters of the path — 2026-12-22

**Moving back toward the published weights did not restore the lecture
runs' fused readings.** The [study](../benchmarks/results/20261222-agentbench-w11-lecture-path.json)
read each lecture run and each control run of the voice study at the
0.75 point, without training. All eight systems were locked before
scoring.

| System at 0.75 | Fused: edits | Fused: values of 440 | Complete | Third speaker group | Acoustic: edits, values |
|---|---|---|---|---:|---|
| Lecture runs, three seeds | 360, 356, 360 | 387, 388, 387 | 52, 52, 52 | −8, −6, −6 | 338 to 341, 389 |
| Control runs, three seeds | 322, 321, 321 | 397, 399, 399 | 55, 56, 56 | −1, −1, −1 | 358 to 365, 387 to 388 |
| 0.75 blend | 319 | 397 | 55 | −1 | 355, 388 |

The lecture arm cost 70.3 more than the control (95% interval 43.3 to
99.3) and lost spelled strings and commands. Lecture speech leaves the
recipe. The control runs match the blend, and every system still loses one
value in the third speaker group, so none passed the gate.

## AgentBench W11: a four-gram with real routes, names and commands — 2026-12-22

**Better text alone did not help the fused search.** URLs are the largest
loss of the best transducer: it recovers 10 of 21, as the Granite
specialist does. It writes `claim slash` for `claims slash` and `cartdoc`
for `cartdock`. The recipe explains part of this. Of its 26,881 specialist
scripts about 750 hold a full URL, and nearly every folder is a singular
noun. In [real REST routes](https://github.com/APIs-guru/openapi-directory/tree/f04b8d0bcd39c52e1cf3ad7a5fe744709832ae49)
those nouns are plural in 77% of the uses before a record ID.

A new script generator takes routes from that directory, file names from
64 public repositories, commands from
[tldr-pages](https://github.com/tldr-pages/tldr/tree/8f429a0d92bde95296de63c566b5fdcd326f6f59),
the word pairs of real domain names, and U.S. Census names and cities. The
[study](../benchmarks/results/20261222-agentbench-w11-real-four-gram.json)
first used its text in the four-gram alone, in place of the half with
singular folders.

| Four-gram, 0.75 blend | Word edits | Values of 440 | Complete | Net by speaker group | General macro U-WER |
|---|---:|---:|---:|---|---:|
| Current | 319 | 397 | 55 | +4, +1, −1 | 6.2357% |
| Real sources | 323 | 396 | 54 | +2, +3, −2 | 6.2345% |

The cost rose by 7 (95% interval −14 to 26), so the frozen rule kept the
current model. Exact scores show why: in the five wrong singulars the
acoustic model alone leads by 2.0 to 9.7 nats, more than a four-gram at
weight 0.3 can return. The recognizer has to learn these forms.

## AgentBench W11: how far the lost values are from winning — 2026-12-22

**The search misses none of them: the recognizer prefers its own wrong
reading every time, and 11 of 37 are within 5 nats.** The
[measurement](../benchmarks/results/20261222-agentbench-w11-value-gaps.json)
replaced the misheard words of each developer value that the
[0.75 blend](#agentbench-w11-three-quarters-of-the-way-to-the-three-run-mean--2026-12-22)
loses and scored both readings exactly, over all alignments and with the
four-gram and bonuses.

| Lead of the wrong reading | Values |
|---|---:|
| Below 0, a search error | 0 |
| 0 to 5 nats | 11 |
| 5 to 10 nats | 10 |
| 10 to 20 nats | 14 |
| 20 nats and more | 2 |

Five near misses are URLs: `cartdock`, `supplydock`, `spareshelf`,
`lakeroute` and a plural `claims`. The recipe taught part of this. Its
scripts write the generator's nouns 1,626 times as a singular folder or
route and 38 times as a plural. Six lost values had no correction that the
scorer accepted. The next studies change the training scripts.

## AgentBench W11: more clips of the weak value types — 2026-12-22

**Twelve thousand more clips of the old kind recovered no further URL.** Of the
43 developer values that the
[0.75 blend](#agentbench-w11-three-quarters-of-the-way-to-the-three-run-mean--2026-12-22)
loses, 30 are URLs, commands, addresses, file paths and code symbols. The
[study](../benchmarks/results/20261222-agentbench-w11-weak-types.json) added
12,410 existing clips that `entities.py` had made for those types to the
transducer's recipe and trained the first of three seeds. A frozen rule
stopped the arm if that run cost more than all three control runs. Cost is
word edits plus three per missing value.

| 0.75 of the way to | Word edits | Values of 440 | Complete | Net by speaker group | Cost |
|---|---:|---:|---:|---|---:|
| Control, seed 1 | 323 | 398 | 55 | +4, +2, −1 | 449 |
| Control, seed 2 | 318 | 397 | 54 | +3, +2, −1 | 447 |
| Control, seed 3 | 315 | 396 | 55 | +4, +1, −2 | 447 |
| With the added clips, seed 1 | 314 | 394 | 54 | +2, +1, −2 | 452 |

The run lost 12 of 21 URLs, the controls 10 or 11. A later count explains part
of this: 2,882 of the added clips also write a generator noun as a singular
folder or route. The other two seeds were not trained, and the clips stay out
of later recipes.

The same check found two scripts, in four clips, that share eight words in a
row with a developer recording: `before you run rails db migrate version
equals` and `as point millimoles per liter and keep the`. They are in the
recipe that the W7 and later specialists share, so every specialist result on
developer speech above includes them. Later recipes leave them out.

## AgentBench W11: corrected references for general speech — 2026-12-22

**Part of the general error is in the references, and correcting it removes
Granite's lead over the transducer.** The December screen uses the original
VoxPopuli text, an edited record of parliamentary speeches. Artificial Analysis
has published a [manually corrected text](https://artificialanalysis.ai/articles/aa-wer-v2)
for 628 of those test recordings, and the public leaderboard now uses it. The
[measurement](../benchmarks/results/20261222-agentbench-w11-corrected-references.json)
rescored stored readings on the 53 screen recordings that the set covers. Their
original text is 8.22% wrong against the corrected one.

| Reading | 53 recordings, original text | Corrected text | Nine-corpus macro, original | Corrected |
|---|---:|---:|---:|---:|
| Shipping Granite | 6.52% | 4.89% | 5.5538% | 5.3683% |
| Stock Granite with a four-gram | 6.59% | 4.96% | 5.3643% | 5.2107% |
| Published transducer, greedy | 8.36% | 2.20% | 6.2144% | 5.5553% |
| Published transducer, acoustic search | 8.22% | 2.20% | 6.0181% | 5.3696% |
| 0.75 blend, primary setting | 8.29% | 2.41% | 6.2357% | 5.5571% |
| Parakeet TDT v3, greedy | 7.51% | 3.40% | 6.5417% | 6.1044% |

The corrected macro reads VoxPopuli on these 53 recordings and AMI on the 160
that the corrected AMI set keeps. That set only drops segments shorter than one
second. The transducer's acoustic search is now level with Granite: 0.00 points
apart (95% interval −0.27 to +0.29), against 0.46 worse (0.22 to 0.71) on the
original references. No reading is below 5.00% on either. This rests on 53
recordings of one corpus and one company's review.

The complete corrected VoxPopuli and Earnings22 sets are now registered as
evaluation-only: 491 clips (1.97 h) for development measurements, 476 (1.91 h)
for one confirmation. They were split by session or call before any reading
against the corrected text. The recordings were not new: in November shipping
Granite had read both complete test partitions to [count false
terms](../research/granite-ctc-word-spotting-wave2-2026-11-06.md). An earlier
version of this page said that no recognizer had read them. The general gate
still uses the original references. Whether corrected ones may decide it is
open.

## AgentBench W11: a search that fits the latency budget — 2026-12-22

**The transducer's beam search now needs about 2.5 ms of one core per second
of audio, and no text changed.** The research kernel took 14 to 25 ms, too much
for a budget of 50 ms per short dictation. Nearly all of it went to matrix
products: for commands 65% to the joint network and 29% to the label predictor.
The [new kernel](../benchmarks/results/20261222-agentbench-w11-fast-search.json)
scores all labels once in 8-bit numbers with a certified error bound and only
the labels that can matter again in full precision. It runs the predictor on
16-bit numbers and scores every waiting history in one pass.

| Set, four-gram setting | ms per audio second, before | After | p95 per recording, before | After | Faster |
|---|---:|---:|---:|---:|---:|
| Short commands | 20.7 | 2.7 | 154 ms | 20 ms | 7.7× |
| Developer instructions | 14.5 | 2.1 | 1577 ms | 226 ms | 6.8× |
| General speech | 16.6 | 2.4 | 293 ms | 39 ms | 6.9× |
| Spelled strings | 24.9 | 2.8 | 436 ms | 44 ms | 8.8× |

Times are thread CPU time on a busy M5 Ultra, both kernels in turn. Without
Apple's matrix unit the gain is about five times. All 17,040 stored readings of
two systems came out the same, and so did 4,760 readings of a third system that
the development never used. On random networks, where rounding decides ties, it
differed from the definition in 5 of 432 cases and the old kernel in 2. This
measures the search alone. The encoder, an 8-bit file and the app are not part
of it.

## AgentBench W11: baselines on the corrected half — 2026-12-22

**On corrected text the published transducer reads the nine corpora at 4.84%
and stock Granite at 5.25%.** The open half of the
[corrected sets](#agentbench-w11-corrected-references-for-general-speech--2026-12-22)
replaces the 53 VoxPopuli recordings with 312 and adds three complete
Earnings22 calls. The other seven corpora are as before. The
[scores](../benchmarks/results/20261222-agentbench-w11-corrected-open-half.json)
were computed twice.

| Reading | VoxPopuli | Earnings22 | AMI | Nine corpora, corrected | Original | Against stock Granite (95%) |
|---|---:|---:|---:|---:|---:|---:|
| Stock Granite, greedy | 4.20% | 8.67% | 6.29% | 5.249% | 5.537% |  |
| Granite specialist V10, greedy | 4.01% | 7.58% | 6.54% | 5.269% | 5.784% | +0.02 (−0.12 to +0.16) |
| Published transducer, greedy | 1.59% | 5.56% | 7.89% | 5.002% | 6.214% | −0.25 (−0.53 to +0.07) |
| Published transducer, acoustic search | 1.64% | 5.49% | 7.52% | 4.836% | 6.018% | −0.41 (−0.69 to −0.11) |
| Published transducer, four-gram setting | 1.97% | 5.83% | 8.45% | 5.053% | 6.198% | −0.20 (−0.49 to +0.14) |
| 0.75 blend, acoustic search | 1.62% | 5.63% | 7.64% | 5.016% | 6.246% | −0.23 (−0.52 to +0.10) |
| 0.75 blend, four-gram setting | 1.91% | 5.77% | 8.45% | 5.059% | 6.236% | −0.19 (−0.50 to +0.17) |

Most of the lead comes from the Earnings22 calls. Without that corpus the
transducer and Granite do not differ. Granite stays better on AMI. The
technical 0.75 blend is at 5.02% to 5.06%, just above the target.

Three calls give a weak interval, and the publisher does not say whether
recognizers helped to write the corrected text. The transducer's training list
names VoxPopuli, AMI, LibriSpeech and Common Voice, and overlap with these
recordings is unknown. The closed half stays unread. The general gate is
unchanged.

## AgentBench W11: Fluid Speech Pro and its average with the transducer — 2026-12-22

**A newer relative of the transducer reads our nine corpora no better, and
averaging the two makes them worse.** [Fluid Speech Pro](https://huggingface.co/FluidVoice-Labs/fluid-speech-pro/tree/46027a3bffc5817ce8f9b29add0a062610134a90)
has the same architecture and parent, Parakeet TDT v3, and is ahead of Granite
on two public test sets of spontaneous speech. The
[comparison](../benchmarks/results/20261222-agentbench-w11-fluid-speech-pro.json)
rebuilt it from the published tensors, with and without the extra block of its
full release, and read it like the other transducers.

| Model, acoustic search | December references | Corrected (`strict`) | Developer edits | Values of 440 |
|---|---:|---:|---:|---:|
| Published TranscribePsy2 | 6.0181% | 5.3696% | 808 | 375 |
| Fluid Speech Pro, full release | 6.1459% | 5.4823% | 972 | 359 |
| Fluid Speech Pro, without the block | 6.1137% | 5.4695% | 974 | 358 |

With the four-gram setting it recovers 381 to 383 developer values, and
TranscribePsy2 387. The base of the technical work stays.

The second test averaged the weights at one, two and three quarters of the way
to Fluid, with and without the technical change. A frozen rule chose the system
on other recordings. The chosen quarter mix read 5.4411%, 0.07 points worse
than TranscribePsy2 (95% interval 0.01 to 0.14 worse). With the technical
change the mixes kept 392 to 396 values against 397. The two models are not
independent: their changes from the parent point the same way, with a cosine of
0.69. Neither publisher excludes overlap with public test sets.

## AgentBench W11: training scripts with real routes, commands and names — 2026-12-22

**Scripts from public sources fixed the plural folders and lost as many other
values.** The [study](../benchmarks/results/20261222-agentbench-w11-real-scripts.json)
added 12,000 clips to the transducer's recipe. Their scripts take routes, file
paths, commands, host names and people from the
[public sources](#agentbench-w11-a-four-gram-with-real-routes-names-and-commands--2026-12-22)
of the four-gram study. It took out 1,364 old clips whose scripts write a
generator noun as a singular folder or route. A frozen rule stopped the arm if
its first run cost more than all three control runs.

| 0.75 of the way to | Word edits | Values of 440 | Complete | Net by speaker group | Cost |
|---|---:|---:|---:|---|---:|
| Control, three seeds | 323, 318, 315 | 398, 397, 396 | 55, 54, 55 | third group −1, −1, −2 | 449, 447, 447 |
| With real scripts, seed 1 | 327 | 396 | 54 | +4, +1, −2 | 459 |

The run now writes `claims slash` in two of the values, `cartdock` and
`cash underscore receipt`, which no control did. It lost an address, an email
address and two record numbers that every control had. General speech was within
0.06 points of the controls. The other two seeds were not trained.

## AgentBench W11: what a second opinion could return — 2026-12-22

**The lost values are errors of hearing, not of language.** The
[measurement](../benchmarks/results/20261222-agentbench-w11-second-opinion.json)
scored 37 lost values of the best transducer in both forms, as it wrote them and
corrected, with two published language models. Neither chose a setting.

| Language model, beside the four-gram | Returned at weight 0.3 | At 0.5 | At 1.0 |
|---|---:|---:|---:|
| [SmolLM2-135M](https://huggingface.co/HuggingFaceTB/SmolLM2-135M/tree/93efa2f097d58c2a74874c7e644dbc9b0cee75a2) | 1 of 37 | 1 | 3 |
| [SmolLM2-1.7B](https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B/tree/effd688a12921b4cc83e3312b6feb579f70f9c71), too large to ship | 2 of 37 | 2 | 7 |

These are upper limits, because the same weight would also change correct words.
A second recognizer returns more. The Granite specialist recovers 392 values and
the transducer 397, but not the same ones: 379 are common to both and 410 are in
at least one. Two resident recognizers exceed the size and time budget, so this
is a target for training, not a design.

## AgentBench W11: one language setting does not fit every arm — 2026-12-23

**The locked language setting hid what more varied data added to the sound side,
and a free choice of the setting is too unstable to replace it.** The
[exploration](../benchmarks/results/20261223-agentbench-w11-language-settings.json)
read 15 finished transducer systems at 74 settings of the four-gram, the two
length rewards and the model's own prior. Cost is word edits plus three per
missing value on the 91 developer recordings, so lower is better.

| System, 0.75 of the way | Locked setting | No language model | Mean of five settings | Chosen by the other speaker groups |
|---|---:|---:|---:|---:|
| Recipe, seed 1 | 449 (398 values) | 513 | 460.6 | 468 (395) |
| With focused clips, seed 1 | 452 (394) | 484 | 455.2 | 558 (390) |
| With real scripts, seed 1 | 459 (396) | 494 | 459.0 | 477 (394) |
| Control of the lecture study, mean of three | 444 (399) | 524 | 464.6 | 437 (399) |
| With real lectures, mean of three | 508 (389) | 494 | 485.4 | 461 (400) |

Each of the three arms with other data reads better than its control without a
language model, and each lost that lead at the setting that was fixed for the
recipe. The lecture arm recovers 400 values at one setting that all three group
choices agree on. For a single run the choice made on two speaker groups cost
up to 106 more on the third. Later studies therefore read every system at five
fixed settings and compare the means.

Averages of finished runs did not help. The recipe's three runs averaged with
the run on real scripts cost 454 to 457 at the locked setting, against 448 for
the recipe's mean. The average of the lecture and control means cost 453.

## AgentBench W11: a joint decision of three recognizers as teacher — 2026-12-23

**Exact scores of two recognizers and the vote of a third give better words than
either specialist alone.** Where the texts of the transducer and of Granite
differ, both score both wordings. Cohere Transcribe votes and can add its own
words. No language model writes text. The rule makes training labels; the
[record](../benchmarks/results/20261223-agentbench-w11-joint-teacher.json) has
its weights and all counts.

| System | Developer edits | Values of 440 | Complete | Cost | December references | Corrected (`strict`) |
|---|---:|---:|---:|---:|---:|---:|
| Transducer, 0.75 blend | 319 | 397 | 55 | 448 | 6.2357% | 5.5571% |
| Granite specialist | 369 | 389 | 52 | 522 | 5.7882% | 5.6345% |
| Cohere alone | 839 | 381 | 51 | 1,016 | 5.3820% | 4.6834% |
| Transducer and Granite | 285 | 398 | 55 | 411 | 5.5494% | 5.1189% |
| With Cohere's vote | 274 | 404 | 58 | 382 | 5.5143% | 4.9197% |
| With its vote and words | 269 | 408 | 62 | 365 | 5.4383% | 4.8115% |
| The same, weight chosen on other groups | 271 | 408 | 62 | 367 | 5.4273% | 4.9085% |

In the last row Cohere lowers the developer cost of the pair by 44 (95% interval
11 to 80) and `strict` by 0.21 points (0.11 to 0.32). Cohere alone stays better
on general speech, by 0.23 points (0.04 to 0.42). In 7,449 EVI clips that say a
date, postcode or name, the label of the two specialists has the exact value in
6,642, the transducer in 6,495 and Granite in 6,368.

The rule labelled 41,313 clips of real speech, 139 hours. The labels lose 8,196
of the transducer's 1.36 million words and gain 1,816. Of the lost words 2,057
are fillers, repeats or false starts, and 1,836 make way for fewer words or a
joined form. Nothing replaces the other 4,303. A part of them was probably
spoken: on the open sets 6 of 43 such words stand in the reference.

The rule was fitted, corrected and measured on the same open sets, and the
weights of captions and show notes were not fitted. One agent judged 50 random
changes from text evidence, not from sound: 39 right, 4 wrong, 7 unclear. Three
resident recognizers cannot ship. Whether a model learns from the labels is not
measured here.

## AgentBench W11: real speech with commands, addresses and codes — 2026-12-23

**Four public collections give 149,684 clips, 495 hours, of real voices that
say commands, addresses, codes and numbers.** The technical part of every
earlier specialist was synthetic. The
[record](../benchmarks/results/20261223-agentbench-w11-real-speech-sources.json)
has the counts, refusals and checks of each source for the first three parts,
and the audits of the [fourth](../benchmarks/results/20261223-agentbench-w11-eligibility-real-speech-4.json)
and [fifth part](../benchmarks/results/20261223-agentbench-w11-eligibility-real-speech-5.json)
those of 36,504 more YODAS clips.

| Collection | Licence as published | Clips | Hours | Speakers or groups |
|---|---|---:|---:|---|
| [YODAS 3.1](https://huggingface.co/datasets/espnet/yodas3.1/tree/0f84863482334602de47c4bfe2ff8f0b1dd25a46), tutorials and other talks | CC BY 4.0 on the card, CC BY 3.0 in the announcement | 71,250 | 240.3 | 17,822 voice groups |
| [Hacker Public Radio](https://hackerpublicradio.org/), technical episodes | CC BY-SA 4.0 | 38,841 | 122.4 | 123 hosts |
| [People's Speech](https://huggingface.co/datasets/MLCommons/peoples_speech/tree/f10597c5d3d3a63f8b6827701297c3afdf178272), `clean` and `dirty` | CC BY, no version named per clip | 27,058 | 108.5 | 13,429 archive items |
| [EVI](https://github.com/PolyAI-LDN/evi-paper), telephone turns | CC BY 4.0 | 12,535 | 23.8 | 1,080 caller groups |

Published captions chose the clips, and show notes chose the radio episodes.
Most captions are themselves the output of recognizers, so the labels come from
the [joint decision of three recognizers](#agentbench-w11-a-joint-decision-of-three-recognizers-as-teacher--2026-12-23).
About one clip in eight, with whole groups of speakers, is held out for checks.
The [confirmation inventory](#w11-general-confirmation-inventory)
excludes all clips from every later evaluation.

No person listened to the clips. YODAS names no channel, so only the dataset
can be credited, and the licence of a single video cannot be checked. Hacker
Public Radio asks for the same licence for adapted works. Whether weights
trained on these two sources may be released is open, so every selection keeps
them separable. A People's Speech group is one archive item, so a voice can
occur on both sides of its split. The YODAS voice groups come from a voice
comparison. The fourth and fifth parts use a stricter rule, because the
earlier one chained 547 videos of the fourth part by different speakers.
Captions often split a joined name in a web address into ordinary words, so
they are no reliable written form of such names. The cuts of four radio
episodes are not proven, and training leaves these episodes out from the
second round on.

## AgentBench W11: teacher labels for general speech, transducer — 2026-12-23

**93 hours of a better recognizer's transcripts improved meetings and made
other readings worse, so general speech stayed at 5.38%.** The frozen
[study](../benchmarks/results/20261223-agentbench-w11-general-teacher.json)
trained the upper half of the published transducer for one pass on 42,168 clips
with transcripts of Cohere Transcribe 2, which reads the nine corpora at 4.68%.

| Share of the way, acoustic search | Corrected (`strict`) | December | AMI, corrected | Common Voice | LibriSpeech `other` | Developer values, four-gram |
|---|---:|---:|---:|---:|---:|---:|
| 0, published | 5.370% | 6.018% | 7.52% | 7.93% | 2.99% | 387 |
| 0.25 | 5.379% | 6.024% | 7.34% | 7.93% | 3.23% | 388 |
| 0.5 | 5.375% | 6.024% | 7.03% | 8.09% | 3.14% | 393 |
| 0.75 | 5.426% | 6.082% | 6.97% | 8.25% | 3.23% | 392 |
| 1 | 5.412% | 6.080% | 6.60% | 8.46% | 3.52% | 392 |
| Chosen on other groups | 5.384% | 6.035% | 7.09% | 7.98% | 3.23% |  |

The chosen reading is 0.014 points worse than the published transducer (95%
interval −0.053 to +0.082). The rule needed at least 0.1 points better, so the
teacher's labels are rejected for the general clips of later recipes. The run
moved toward meeting speech, a quarter of its clips, and paid for it elsewhere.
It had no developer speech, yet from half of the way on the four-gram reading
recovers five or six more developer values than the published model. One seed
was trained.

## AgentBench W11: one pass over a broad set with real speech, transducer — 2026-12-23

**One pass over 302 hours, 81 of them real speech, beat the earlier recipe with
every seed, but one group of speakers still loses values.** The frozen
[study](../benchmarks/results/20261223-agentbench-w11-broad-speech.json) joined
the recipe's clips, the clips of weak value types, the scripts with public
routes and 24,806 clips of the
[four real collections](#agentbench-w11-real-speech-with-commands-addresses-and-codes--2026-12-23).
Their labels come from the
[joint decision of three recognizers](#agentbench-w11-a-joint-decision-of-three-recognizers-as-teacher--2026-12-23).
Every system is read at five fixed language settings. Cost is word edits plus
three per missing value, averaged over the settings.

| 0.75 of the way to | Cost | Edits, four-gram settings | Values of 440 | Without language model | December general | Spelled strings of 138 | Commands of 2,151 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Recipe, three seeds | 460.6, 463.8, 469.6 | 314 to 327 | 393 to 399 | 385 to 387 | 6.19% to 6.31% | 104.8 | 1,752 |
| Broad set, three seeds | 451.2, 453.2, 452.2 | 315 to 326 | 398 to 400 | 388 to 389 | 6.06% to 6.22% | 109.4 | 1,744 |
| Recipe, mean of three | 461.2 | 315 to 324 | 396 to 398 | 388 | 6.21% to 6.32% | 105.0 | 1,753 |
| Broad set, mean of three | 448.8 | 312 to 325 | 399 to 400 | 390 | 6.06% to 6.20% | 109.4 | 1,745 |

The three seeds cost 12.5 less on average (95% interval −31.5 to +3.7), and all
three pairs favor the broad set, so the frozen rule accepts it. The whole way to
the run costs more, 464.6 to 472.2. The published model stays ahead on general
speech with 6.02%.

No system goes on to a confirmation. With the setting chosen on the other
speaker groups, the broad mean reads 399 values with 317 edits and gains 6 and 2
values against the Granite specialist in two groups. In the third it loses 2,
and the gate allows no loss.

The mean loses 40 values at most settings, and every run of the recipe loses
nearly the same ones. Web addresses lead with 11 of 21. Most fail on one word:
a plural before `slash`, a joined name such as `cartdock`, or `b simple` for `be
simple`. A second round with more real speech and scripts for such words is in
training. The study does not separate real speech, variety, one pass and more
steps.

## AgentBench W11: a native engine for the transducer — 2026-12-23

**The transducer specialist now runs natively, fits the size limit and reads
short dictations faster than the app's recognizer.** A research engine in C++ and
Metal reads a WAV file, runs the encoder and searches with the four-gram. The
[measurement](../benchmarks/results/20261223-agentbench-w11-native-transducer.json)
used the [0.75 blend](#agentbench-w11-three-quarters-of-the-way-to-the-three-run-mean--2026-12-22)
as an 8-bit file. Model, four-gram and spelling list take 912,710,272 bytes.

| Warm decode of 200 short clips, quiet M5 Ultra | p50 | p95 | Against Granite's p95 |
|---|---:|---:|---:|
| Shipping Granite, alternating | 19.1 ms | 20.6 to 20.7 ms | |
| Transducer, one search thread | 10.8 ms | 16.6 ms | 0.80 |
| Two search threads | 9.6 ms | 13.2 ms | 0.64 |
| Four search threads | 9.0 ms | 12.2 ms | 0.59 |

The latency gate asks for at most 50 ms and at most 1.1 times Granite. The clips
have the durations of the gate's four short cohorts, but none of those
recordings was decoded. At p95 the encoder takes 6.2 ms and the search 6.6 to
10.6 ms. The first version ran the encoder through ggml and took about five times
as long. For short clips ggml's matrix kernel waits more than it computes on this
GPU, so the engine has its own kernels.

| Reading at the main setting | Edits | Values of 440 | December general | Corrected (`strict`) | Strings | Commands |
|---|---:|---:|---:|---:|---:|---:|
| PyTorch, stored | 315 | 396 | 6.210% | 5.537% | 103 | 1,764 |
| Engine, 16-bit file | 315 | 396 | 6.210% | 5.537% | 103 | 1,764 |
| Engine, 8-bit file | 311 | 397 | 6.196% | 5.539% | 103 | 1,764 |

With the 16-bit file, 21 of 21,300 texts at five settings differ from the stored
ones. PyTorch gives the stored text for all 21 on another processor, and 16-bit
rounding explains 14.

The kernels need the matrix units of an M5, and no other Mac was measured. After
a pause of 300 ms before every clip both engines are slower: p95 is 55.7 ms, and
55.2 ms for Granite. On a busy processor the search was often slower than
Granite. The engine is not part of the app.

## AgentBench W11: several looks with the same weights — 2026-12-23

**Reading changed copies of a recording does not help, because the same weights
repeat their errors.** The engine leaves time for a second pass, so the
[exploration](../benchmarks/results/20261223-agentbench-w11-several-looks.json)
gave the [broad mean](#agentbench-w11-one-pass-over-a-broad-set-with-real-speech-transducer--2026-12-23)
the developer recordings at four other speeds and with a later start. Cost is
word edits plus three per missing value, averaged over the five settings.

| Copy, or vote of three | Cost | Values with any of the copies |
|---|---:|---:|
| Unchanged | 448.8 | 399 to 400 |
| Speed 0.9, 0.95, 1.05, 1.1 | 446.0, 456.4, 461.4, 456.4 | |
| Start 40 ms later | 448.2 | |
| Unchanged, 0.95 and 1.05 | 451.4 | 401 to 402 |
| Unchanged, 0.9 and 1.1 | 448.4 | 401 to 402 |
| Unchanged, 0.9 and the later start | 447.6 | 401 to 403 |

Every copy reads about as well as the original, and a vote moves the cost by at
most 2.6. Together three copies recover at most four more values, while the
transducer and the Granite specialist together recover 410. New evidence has to
come from other training or from language.

## AgentBench W11: a small neural language model beside the four-gram — 2026-12-23

**A 135M language model that reads the open wordings of the transducer's search
removes a tenth of the word edits, but returns almost no values.** The search
leaves a few wordings per place. The
[exploration](../benchmarks/results/20261223-agentbench-w11-neural-language.json)
wrote each one in its rendered form, scored it with
[SmolLM2-135M](https://huggingface.co/HuggingFaceTB/SmolLM2-135M) and added that
to the scores of the sound and the four-gram. Weights were chosen on other groups
of speakers than they are read on.

| Reading, search of width 8 | Edits | Values of 440 | Complete | Cost | December general | Corrected (`strict`) |
|---|---:|---:|---:|---:|---:|---:|
| Broad mean, fixed four-gram setting | 312 | 399 | 54 | 435 | 6.06% | 5.39% |
| Weights chosen anew, no neural model | 318 | 398 | 54 | 444 | 6.04% | 5.43% |
| With SmolLM2-135M, one setting for both sets | 280 | 400 | 56 | 400 | 5.94% | 5.43% |
| With SmolLM2-135M, a setting for each set | 283 | 400 | 56 | 403 | 5.89% | 5.33% |
| With the model trained on our text, a setting for each | 320 | 401 | 55 | 437 | 5.90% | 5.30% |

One setting costs 35 less than the fixed four-gram (95% interval −67 to −7).
Training the model on 8.2 million tokens of our own text moved the gain: the
developer edits came back, while values and general speech improved. On the first
run of the second round, with weights frozen on the broad mean, the trained model
gave 306 edits, 402 values and 5.33%.

Larger models up to 0.6B gained about as much, the spoken form gained less, and a
wider search added nothing. For 21 of the 41 values that this search loses the
right words are among its wordings, at most 6.5 nats behind. The model returns 3
of them and loses 2 others. In 4 bits it takes 76 MB, and all files stay below
1 GB, but plain rounding loses a third to a half of the gain. No native time was
measured.

## AgentBench W11: asking several transducers at once — 2026-12-23

**Several of our transducers together read no better than the average of their
weights.** The [exploration](../benchmarks/results/20261223-agentbench-w11-transducer-ensembles.json)
tried two ways: one search that averages their answers at every frame, and
exact scores of whole wordings by each member.

| Developer cost, mean of five settings | One system or weight average | Frame by frame, mean of logarithms | Mean of probabilities |
|---|---:|---:|---:|
| Three broad runs, 0.75 of the way | 448.8 | 465.4 | 504.0 |
| Three broad runs, the whole way | 470.2 | 517.2 | 552.8 |
| Published model and the whole way, 0.3 and 0.7 | 448.8 | 448.8 | 503.4 |

The members write the same labels at different times. Two seeds share nearly all
labels of 40 recordings, but one in five falls on another frame, so a mix repeats
or drops words. Whole wordings avoid this, yet the other runs repeat the same
errors, and the published model damages more than it repairs. A second upper half
in the file is not worth its size.

## AgentBench W11: what the transducer learns from its teacher — 2026-12-23

**On voices that no training used, the second round writes the teacher's words in
one of five places that the teacher corrects.** The 91 developer recordings are
too few to compare training recipes. This
[measure](../benchmarks/results/20261223-agentbench-w11-held-real-speech.json)
uses 8,325 held-out clips of real speech, 29 hours of 1,502 voice groups, with
the [teacher's](#agentbench-w11-a-joint-decision-of-three-recognizers-as-teacher--2026-12-23)
labels. The teacher corrects the earlier specialist in 4,147 places and keeps
its words against Granite in 11,395.

| One run | Corrected places learned | Kept places kept | Word edits per 1,000, no language model | In web addresses |
|---|---:|---:|---:|---:|
| Recipe without real speech | 3.8% | 98.2% | 30.3 | 130.6 |
| First round, 81 hours of real speech | 17.9% | 92.5% | 27.2 | 104.5 |
| Second round, 213 hours | 19.3% | 92.1% | 26.4 | 93.1 |
| Second round, the whole way | 23.8% | 89.9% | 25.7 | 75.8 |

The second round learns 1.4 points more than the first (95% interval 0.6 to
2.2). More speech of the same kind helps, but slowly. The first row cannot be
compared fairly, because the labels start from the mean of that recipe's runs.
The labels are a recognizer's decision, some are wrong, and Cohere had not read
these clips.

The teacher recovers eight developer values that the broad mean loses, and it
loses none. All eight stand among the wordings of the transducer's own search,
at most 4.7 nats behind. So the transducer hears them and judges wrongly. The
next step is a small model that listens to the encoder and judges those wordings.

## AgentBench W11: Granite as a judge of the transducer's wordings — 2026-12-23

**With the Granite specialist and a small language model as judges, the
transducer passes the developer gate in an exploration, and all files fit in
998 MB.** The transducer's search leaves a few wordings per place. In this
[exploration](../benchmarks/results/20261223-agentbench-w11-granite-judge.json)
our Granite specialist scored each one by its exact CTC sum over the recording,
in Granite's own writing. That score joined the sound, the four-gram and
[SmolLM2-135M](#agentbench-w11-a-small-neural-language-model-beside-the-four-gram--2026-12-23).
One setting served both sets, chosen on other groups of speakers than it was
read on.

| Reading of the broad mean | Edits | Values of 440 | Complete | Cost | December general | Corrected (`strict`) |
|---|---:|---:|---:|---:|---:|---:|
| Fixed four-gram setting | 312 | 399 | 54 | 435 | 6.06% | 5.39% |
| With the language model | 280 | 400 | 56 | 400 | 5.94% | 5.43% |
| With Granite | 293 | 402 | 58 | 407 | 5.65% | 5.21% |
| With both | 258 | 404 | 58 | 366 | 5.48% | 5.12% |
| With both, no four-gram | 261 | 400 | 56 | 381 | 5.47% | 5.13% |
| With both, rounded | 256 | 402 | 57 | 370 | 5.53% | 5.17% |

Both judges together cost 69 less than the four-gram alone (95% interval 29 to
113). Against the Granite specialist the three speaker groups gain 7, 4 and 0
values. With the weights frozen on the broad mean, the first run of the second
round read 261 edits, 405 values and 5.09%. The last row has the transducer in 4
bits, Granite in 5 and the language model in 8: 998,384,224 bytes with the
four-gram and the spelling list. Its cost is not reliably higher than unrounded
(6, interval −12 to 25).

Native programs then read the nine corpora with
[corrected references](#agentbench-w11-baselines-on-the-corrected-half--2026-12-22),
the open half in the two corpora that have one. No weight was chosen with it.

| Native program | Corrected nine corpora (`full`) | Without Earnings22 | December general |
|---|---:|---:|---:|
| Transducer and language model, 977 MB | 5.01% | 4.84% | 5.94% |
| The same with Granite, 998 MB | 4.73% | 4.63% | 5.49% |

Granite lowers `full` by 0.29 points (0.14 to 0.45). It also drops small words of
free speech: on corrected VoxPopuli the pair loses 107 of 8,744 words, the
transducer alone 38. On developer requests it loses fewer, 16 against 24.

This is an exploration on open recordings that also gave the idea. A file with
two recognizers needs the owner's decision, and the pair's time on a quiet Mac is
not measured yet.

## AgentBench W11: a small decoder that listens to the transducer — 2026-12-24

**A 139M decoder that hears the transducer's encoder chooses better wordings for
unseen voices, but not on the open recordings.** The
[study](../benchmarks/results/20261224-agentbench-w11-listening-judge.json) gave
SmolLM2-135M the outputs of two encoder blocks before the text. It was trained by
likelihood on the transducer's own clips, then to choose among the transducer's
open wordings on clips that the transducer had not seen. All rows use the same
wordings, with weights chosen on other groups. The held voices are the
[clips where the two specialists differ](#agentbench-w11-what-the-transducer-learns-from-its-teacher--2026-12-23),
with labels that now count Cohere's votes.

| First run of the second round | Held voices, word edits | Developer edits | Values of 440 | Cost | December general |
|---|---:|---:|---:|---:|---:|
| Four-gram, weights chosen anew | 8,247 | 309 | 401 | 426 | 5.99% |
| With SmolLM2, text only | not read | 287 | 397 | 416 | 5.95% |
| With the decoder, trained by likelihood | 7,990 | 281 | 400 | 401 | 6.10% |
| With the decoder, trained to choose | 7,503 | 298 | 400 | 418 | 6.09% |
| The same, once with and once without sound | 7,663 | 285 | 400 | 405 | 6.04% |

On the held voices the decoder that learned to choose saves 744 edits against the
four-gram (95% interval 523 to 989). On equal clips, learning to choose saves 314
more than likelihood alone (209 to 423). On the open recordings no row is reliably
better than the four-gram. Beside the
[Granite specialist](#agentbench-w11-granite-as-a-judge-of-the-transducers-wordings--2026-12-23)
and SmolLM2 its sound changes the cost by +4 (−5 to 16).

Writing by itself it makes 7.45% word errors on the held voices, the transducer
3.77%. It hears through the same encoder, which has often settled on the wrong
word already. The held labels are decisions of recognizers, not of listeners.

One gain needs no network. A constant per word instead of one per piece, with a
smaller four-gram weight, removes 1,021 of 9,268 edits on the held voices (729 to
1,346). On the open sets the same setting costs nothing measurable.

## AgentBench W11: one pass over real speech for the Granite specialist — 2026-12-24

**Granite gained more from this speech than the transducer did, and it now passes
the developer gate alone.** The frozen
[study](../benchmarks/results/20261224-agentbench-w11-granite-union.json) gave
the Granite specialist the clips of the transducer's second round, 117,027 clips
or 441 hours, in one pass with three seeds. For real speech the target is
Granite's own reading with the
[teacher's](#agentbench-w11-a-joint-decision-of-three-recognizers-as-teacher--2026-12-23)
words where the two really differ. All rows use the four-gram search.

| Granite alone | Edits | Values of 440 | Complete | Cost | December general | Corrected (`full`) | Commands of 2,151 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Published weights | 1,097 | 304 | 19 | 1,505 | 5.49% | 5.18% | |
| Earlier specialist, mean of three | 369 | 389 | 52 | 522 | 5.79% | 5.34% | 1,735 |
| New specialist, mean of three | 336 | 398 | 56 | 462 | 5.82% | 5.25% | 1,755 |
| New, 0.75 of the way | 329 | 399 | 58 | 452 | 5.65% | 5.13% | 1,758 |
| The same with SmolLM2 as judge | 302 | 401 | 59 | 419 | 5.61% | 5.09% | 1,799 |

The new mean costs 60 less than the earlier one (95% interval 34 to 87) and has 9
more values (3 to 15). Web addresses rise from 9 to 14 of 21. General speech did
not change measurably. The 0.75 point and the last row were chosen or built after
the reading, so they need new recordings.

As a [judge of the transducer's wordings](#agentbench-w11-granite-as-a-judge-of-the-transducers-wordings--2026-12-23)
the new mean costs 10 less than the earlier one on the broad mean (−29 to +9) and
17 less on the second round's run (−40 to +4). The frozen rule prefers it, but a
better judge is not proven.

If a file may hold only one recognizer, Granite is now an option. With SmolLM2 it
is level with the transducer and SmolLM2 on developer requests (cost 419 against
402, interval of the difference −35 to +68). It reads December better by 0.31
points (0.08 to 0.57). Its weak side is technical names: it misses 67 of 96 exact
terms, the transducer 40. The study does not separate real speech, new scripts
and more steps.

## AgentBench W11: two recognizers in one native program — 2026-12-24

**One native program now reads with the transducer, Granite and a small language
model, fits in 995.8 MB and is about as fast as the app's recognizer. The new
networks miss one frozen condition by one string, so the earlier pair stays the
candidate.** The research engine runs the transducer and its four-gram search.
[Granite and SmolLM2-135M](#agentbench-w11-granite-as-a-judge-of-the-transducers-wordings--2026-12-23)
then choose among the wordings that the search leaves open. All numbers are in
the [evidence file](../benchmarks/results/20261224-agentbench-w11-native-pair.json).

| Native reading | Edits | Values of 440 | Net by speaker group | December general | Nine corrected corpora (`full`) | Strings of 138 | Commands of 2,151 | Technical terms missed of 96 |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| Earlier pair | 258 | 403 | +6, +4, 0 | 5.47% | 4.68% | 114 | 1,848 | 44 |
| Pair with the new networks | 262 | 408 | +9, +5, +1 | 5.46% | 4.64% | **112** | 1,842 | 43 |
| New transducer and SmolLM2, no Granite | 283 | 401 | +8, +3, **−3** | 5.96% | 4.95% | **110** | **1,811** | 40 |

The new networks are the mean of two transducer runs, 0.75 of the way from the
published weights, and the
[mean of three Granite runs](#agentbench-w11-one-pass-over-real-speech-for-the-granite-specialist--2026-12-24).
The plan was written before they were read. It allows each second measure to lose
one percent of its recordings, one string here. Bold numbers miss it or the
developer gate, so neither new system goes on to the technical cohorts. The
strings differ little: the pair with only one of the two transducer runs read
113. On developer requests the new pair has 5 more values than the earlier one
(95% interval 1 to 9). On `full` the two are level (−0.05 points, −0.20 to 0.09).

Without Granite, `full` is 0.31 points worse (0.17 to 0.48).

December, the technical terms and seven of the nine corpora of the earlier pair are
the study's texts, not native ones. For the new systems the two agree up to
near-ties.

### Speed

| Warm decode of 200 short clips, 24 December | p50 | p95 | Against Granite's p95 |
|---|---:|---:|---:|
| Earlier pair | 14.4 ms | 19.6 ms | 0.95 |
| Pair with the new file types | 15.4 ms | 21.0 ms | 1.01 |
| Transducer and SmolLM2, no Granite | 12.9 ms | 17.5 ms | 0.85 |
| Granite's network alone, without a search | 4.2 ms | 5.2 ms | 0.26 |
| Earlier pair, 300 ms of rest before each clip | 35.0 ms | 54.4 ms | 0.96 |

Shipping Granite read every clip in turn in the same process, with a p95 of 20.4
to 20.8 ms, and 56.9 ms with the rests. The gate asks for 50 ms and 1.1 times
Granite, and is read without rests. The second row has one transducer run where
the candidate has the mean of two, in files of the same types and sizes. Other
programs used 12% of the GPU before the pass. On a busy GPU the pair's p95 was 1.12 to
1.3 times Granite's. Everything ran on one M5 Ultra; the kernels need an M5.

### Rounding with error feedback

**A matrix is rounded column by column, and each error is passed on to the
columns still open. At 5 bits the networks then read almost as if unrounded.**
The method is [GPTQ](https://arxiv.org/abs/2210.17323), here inside ggml's K
formats, so file types and kernels stay the same. Where a matrix has a bias, the
bias takes up the mean error. The statistics come from 160 to 480 training clips.
On other training clips the damage to a matrix's output falls to 0.43 of ggml's
weighted rounding for the transducer and to 0.34 for Granite, averaged over the
types of matrix.

| Transducer, one run, with the same judges | MB | Developer recordings of 91 that read differently | Edits | Values | Cost | December general | Terms missed of 96 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Unrounded | | 0 | 250 | 407 | 349 | 5.50% | |
| 8 bits | 669 | 9 | 252 | 407 | 351 | 5.51% | 45 |
| 5 bits, feedback | 441 | 17 | 250 | 406 | 352 | 5.54% | 44 |
| 5 bits | 441 | 34 | 254 | 408 | 350 | 5.53% | 46 |
| 4 bits, feedback | 365 | 34 | 259 | 404 | 367 | | 44 |
| 4 bits, position matrices 3 | 362 | 52 | 257 | 401 | 374 | 5.52% | 41 |

With feedback the first search changes in fewer recordings, but the scores do not
follow in step. The old 4 bits cost 25 more on developer requests (4 to 48), yet
miss 4 terms fewer than 8 bits (1 to 8). Shifts of this size may come with any
small change to a network. So 5 bits were chosen for the distance to the unrounded
network, not for a score.

The room for it came from the four-gram file. The back-off targets of its leaves
can be looked up instead of stored, and its child offsets fit in two bytes, which
saves 49 of 163 MB. All 619,402 scores compared are bit-equal.

| Files of the new pair | MB |
|---|---:|
| Transducer, 5 bits | 441.1 |
| Granite, 5 bits | 329.5 |
| Four-gram and spelling list | 114.3 |
| SmolLM2-135M, 6 bits | 110.5 |
| Catalogue names | 0.4 |

### Rules of the choice

Each row takes one part out of the new pair and leaves all weights as they are.

| Without | Developer cost | December general | Terms missed of 96 |
|---|---|---|---|
| Granite as judge | +63 (31 to 99) | +0.52 (0.37 to 0.69) | −3 (−8 to 1) |
| SmolLM2 | +41 (16 to 67) | +0.17 (0.05 to 0.30) | +2 (−3 to 7) |
| Charge for lost words | +9 (−1 to 22) | +0.05 (0.00 to 0.11) | 0 |
| Word families | 0 | 0 | +5 (1 to 10) |
| Reward for names | −2 (−5 to 0) | 0 | +1 (0 to 3) |

- **Charge for lost words:** a wording pays for every word less than the search's
  best reading has there. The judges had dropped small words of free speech.
- **Word families:** wordings that differ only in case or outer punctuation count
  as one for the judges. Inside a family the search and SmolLM2 decide, because
  the measures that set the judges' weights do not see case.
- **Silence:** a text appears only if the transducer hears a word without the
  four-gram's help and Granite hears one too. Of 567 made sounds the pair writes
  words on 3 and the transducer with SmolLM2 on 7. The limits were 6 for 432
  sounds like those in training and 11 for the other 135; both hold. In 13,963
  stored readings of real recordings, and in 1,378 callers' recordings read
  natively, the rule removed no text.
- **Names:** a wording gains 2 for each word that is exactly one of 36,007 names
  of public software catalogues.

The reward passed a test fixed beforehand on two other voices, with unrounded
networks. The rounded program then read the same clips.

| Two public voices | Words | Edits, study | Names right | Names wrong | Edits, native | Names right | Names wrong |
|---|---:|---|---|---|---|---|---|
| 160 requests to a coding agent | 2,315 | 112 → 111 | 59 → 62 | 12 → 12 | 108 → 107 | 60 → 63 | 11 → 11 |
| 106 dictations | 10,958 | 444 → 438 | 153 → 156 | 16 → 17 | 438 → 438 | 152 → 155 | 16 → 20 |

In the system without Granite the reward cost 4 developer edits (1 to 8) and
returned no term, so it is not used there. With an earlier Granite run as judge
it returned 3 to 4 of the 96 terms, with the mean of three only 1.

On the same public voices the new pair makes 4.3% word errors in the requests. In
the dictations it makes 4.2% in quiet, 2.2% with fan noise and 4.4% whispered.
All ten clips without speech stay empty.

### Checks and limits

- The engine writes the study's text for all 2,067 developer, general and
  technical recordings without Granite. With Granite 8 differ, at near-ties
  between two implementations of the same network.
- **Chosen after looking at open recordings:** all weights, the charge for lost
  words, the families, the size of the reward and its absence without Granite, 5
  bits instead of 4, and the silence rule. The 96 technical sentences helped to
  choose the reward and no longer test it.
- **Fixed before reading:** the rule that names the candidate, its conditions and
  the test of the reward.
- A file with two recognizers needs the owner's decision. Nothing here is part of
  the app.

## AgentBench W11: two more rounds of real speech for the transducer — 2026-12-24

**Real speech beyond the first 81 hours brought almost nothing on developer
requests, and less with every round on unseen voices.** The second round held 442
hours, 214 of them real, and trained one run. The third held 524 hours, 295 of
them real, and trained two. Recipe, labels and reading are those of the
[first round](#agentbench-w11-one-pass-over-a-broad-set-with-real-speech-transducer--2026-12-23);
the third also has 800 made clips without speech. All numbers are in the
[evidence file](../benchmarks/results/20261224-agentbench-w11-more-real-speech.json).
Word edits on held voices are the measure of
[what the transducer learns](#agentbench-w11-what-the-transducer-learns-from-its-teacher--2026-12-23),
here with revised labels.

| 0.75 of the way to | Developer cost | Values of 440, four-gram settings | December general | Commands of 2,151 | Held voices, word edits per 1,000 |
|---|---:|---:|---:|---:|---:|
| First round, two of three runs | 451.2, 453.2 | 398 to 400 | 6.06% to 6.22% | 1,744 | 23.7 |
| Second round, one run | 443.8 | 398 to 401 | 6.11% to 6.24% | 1,749 | 22.6 |
| Third round, two runs | 451.8, 447.4 | 399 to 401 | 6.06% to 6.29% | 1,746 | 22.4, 22.4 |
| Third round, mean of the two | 448.6 | 400 to 402 | 6.12% to 6.24% | 1,746 | 22.4 |

The two runs of the third round cost 2.6 less than the same seeds of the first
(95% interval −15.0 to +9.2). On held voices the second round makes 1.05 edits
fewer per 1,000 words than the first (0.66 to 1.45), and the mean of the third
0.27 fewer than the second (−0.04 to 0.60). The frozen rule of the third round
needs three runs. The third run gave way to a study that trains all 24 blocks of
the encoder, so the rule decides nothing.

As the reader in the
[native pair](#agentbench-w11-two-recognizers-in-one-native-program--2026-12-24),
unrounded and with the new Granite specialist, the choice between the rounds
matters as little.

| Transducer in the pair | Edits | Values of 440 | Cost | December general |
|---|---:|---:|---:|---:|
| First round, mean of three | 257 | 406 | 359 | 5.43% |
| Second round, one run | 256 | 404 | 364 | 5.45% |
| Third round, first run | 255 | 408 | 351 | 5.46% |
| Third round, mean of two | 260 | 408 | 356 | 5.43% |

The upper half of the encoder seems to have taken what this speech can teach it.
Whether the frozen lower half is the limit is the question of the study in
training.

## AgentBench W11: training Granite on the pair's own choices — 2026-12-24

**Granite learned to choose among the transducer's wordings on unseen voices, but
the pair reads developer requests and December no better.** In the pair,
[Granite judges the wordings](#agentbench-w11-granite-as-a-judge-of-the-transducers-wordings--2026-12-23)
that the transducer's search leaves open, yet both networks were trained on whole
texts. This frozen
[study](../benchmarks/results/20261224-agentbench-w11-pair-choice.json) trained
Granite on the choice itself, on 30,055 fresh clips of real speech with 48,496
open places. The control sees the same clips with the likelihood of the text
alone. Three arms had two seeds each and started from the
[mean of three Granite runs](#agentbench-w11-one-pass-over-real-speech-for-the-granite-specialist--2026-12-24).
`learned` also fits the weights of the decision. `choice` keeps the weights of the
native pair.

| Against the control, mean of two seeds | `learned` | `choice` |
|---|---|---|
| Developer cost, first round's transducer | 359.0 → 358.5 (−11.5 to 10) | 359.0 → 360.5 (−4 to 6.5) |
| December general, the same | 5.489% → 5.496% | 5.489% → 5.496% |
| Developer cost, second round's transducer | 365.0 → 366.0 | 365.0 → 363.5 |
| Held voices, word edits | 8,792 → 8,625 (−243 to −98) | 8,792 → 8,520 (−376 to −179) |

By the frozen rule neither arm passes, and the start stays the judge. On the held
voices both arms make 1.4% to 3.1% fewer edits against the labels. When the
weights of the decision are chosen on those voices too, most of the gain of
`choice` disappears (−16, −79 to 51) and part of the gain of `learned` stays (−71,
−123 to −19). The labels lean on an earlier transducer and an earlier Granite, so
even this part is not proven.

400 made clips without speech had an empty target. With them all three arms write
words on 4 or 5 of the 567 made sounds, the start on 13. The pair needs no such
training, because its silence rule already leaves 3.

A first form of the plan computed the speech batches in half precision. Its first
run stopped before any step, because one gradient missed the check against the
CPU (cosine 0.992). The plan was frozen again in single precision, with nothing
else changed. The developer set can hardly tell the arms apart: 8 to 13 of the 91
recordings read differently. A next attempt needs labels from other recognizers
or people, so the same step for the transducer is not taken.

## AgentBench W11: names that sound like ordinary words — 2026-12-24

**A reward for catalogue names returned nine more names and wrote none into an
ordinary sentence.** In the
[native pair](#agentbench-w11-two-recognizers-in-one-native-program--2026-12-24) a
wording gains 2 for each word that is exactly a name of public software
catalogues. The open sets showed little gain and could not show the risk. So a
[test](../benchmarks/results/20261224-agentbench-w11-names-by-sentence.json) with a
rule fixed beforehand used 80 pairs that sound alike, such as `go to` and `goto`.
Each pair stands in one ordinary and one technical sentence, read by two synthetic
voices. The sentences were written for this test and hold no word of the open
sets' references but `JSON`.

| 160 clips each | Pair with the reward | Pair without it | Shipping Granite |
|---|---:|---:|---:|
| Ordinary sentences: a technical name written | 2 | 2 | 0 |
| Ordinary sentences: word edits | 12 | 12 | 43 |
| Technical sentences: exact name | 55 | 46 | 13 |
| Technical sentences: ordinary words instead | 67 | 72 | 96 |
| Technical sentences: word edits | 158 | 169 | 232 |

The reward changes nine texts, and all nine become right (+9 names, 95% interval 3
to 16). It therefore stays. The two wrong names are the same sentence in both
voices: the pair writes `1Password` for "one password", with or without the
reward.

No system gets 44 of the 80 names right in any voice. Most pairs sound the same,
so only the sentence can tell them apart, and a small language model rarely does.
None wrong in 80 pairs still allows a true rate of up to about 4%. The speech is
clean and synthetic, and the ordinary sentences hold no other listed word.

## AgentBench W11: long dictations with two recognizers — 2026-12-24

**The transducer cannot read a long dictation in one piece, because its memory
grows with the square of the length. The engine now cuts recordings over 90
seconds at sentence ends or pauses. In recordings of up to 32 minutes no cut lost
a sentence or split a word.** All numbers are in the
[evidence file](../benchmarks/results/20261224-agentbench-w11-long-dictations.json).

| Length | Pair, whole | Pair, cut at 90 s | Shipping Granite |
|---|---:|---:|---:|
| 25 seconds | 0.53 GB | 0.53 GB | 0.29 GB |
| 3 minutes | 2.01 GB | — | 0.49 GB |
| 5.5 minutes | 3.83 GB | — | 0.67 GB |
| 32 minutes | not possible | 1.54 GB | 2.70 GB |

These are the largest memory footprints of the process, one run each.

A recording of up to 90 seconds is read as before: 1,071 recordings gave the same
result in every field. A longer one is read in pieces of 45 to 90 seconds, and the
last piece has at least 22.5. The cut goes into the quietest 0.3 seconds at a
place where the transducer hears a sentence end. If no sentence end has a real
pause, the quietest 0.3 seconds of the range decides.

### Joined recordings

No open set has dictations this long. So 73 public dictations (62 minutes) and 160
coding prompts (17 minutes) were joined, whole clip after whole clip, with 0.7
seconds of their own background between them.

| Length | Speech, word errors | The same clips one by one | Coding, word errors | One by one | Passages left out | One by one |
|---|---:|---:|---:|---:|---:|---:|
| Pair, 2 to 4 minutes | 4.17% | 4.22% | 3.76% | 4.28% | 2 | 2 |
| Pair, 8 to 12 minutes | 4.13% | 4.22% | 3.89% | 4.28% | 2 | 2 |
| Pair, 19 to 32 minutes | 4.04% | 4.22% | 3.93% | 4.28% | 2 | 2 |
| Shipping Granite, 2 to 4 minutes | 5.63% | 5.54% | 5.31% | 5.18% | 13 | 14 |
| Shipping Granite, 8 to 12 minutes | 5.46% | 5.54% | 5.66% | 5.18% | 11 | 14 |
| Shipping Granite, 19 to 32 minutes | 5.59% | 5.54% | 5.57% | 5.18% | 10 | 14 |

A passage is a run of three or more words that is missing. The pair's two are also
missing when their clip is read alone.

The three sets of lengths hold 189 cuts. In the four words on each side of them the
pair makes 72 errors, against 68 in the same words read clip by clip. About half of
these cuts fall between two joined clips, where a cut is easy.

Made recordings of 200 seconds of silence or noise, and half a second of loud
speech repeated for 120 seconds, gave no text. Two requests with 150 seconds of
silence or noise between them were both read in full. The transducer without Granite
behaves the same on the longest recordings: 4.21% against 4.31% for speech.

### Cuts inside one dictation

87 public dictations last 20 seconds to 3 minutes and have no joins. They were read
whole and with several length limits.

| Longest piece | Recordings cut | Cuts | Errors whole | Errors cut | Difference |
|---|---:|---:|---:|---:|---:|
| 20 s | 87 | 241 | 431 | 474 | +0.42 points |
| 30 s | 62 | 129 | 367 | 380 | +0.15 points |
| 60 s | 27 | 35 | 240 | 247 | +0.13 points |
| **90 s** | 11 | 12 | 147 | 145 | −0.07 points |
| 120 s | 3 | 3 | 60 | 64 | +0.42 points |

At 60 seconds one amount got a wrong digit. The last two rows have too few cuts to
rank them; 90 seconds needs less memory than 120.

Two other rules were worse. Cutting at the quietest place without looking for a
sentence end gave +0.20 points at 60 seconds and split one number in two. Letting a
piece hear 10 seconds of its neighbours gave up to +1.78 points, because words at
the cuts were lost.

On the developer set the cut changes the seven requests over 90 seconds. The pair
with the new networks goes from 262 to 257 edits and from 408 to 410 values, the
earlier pair from 258 to 260 edits and from 403 to 405 values.

### Limits

- The recordings over 3 minutes are joined clips, and the coding material ends at
  19 minutes. No real dictation of that length was read.
- A cut inside a sentence leaves a full stop and a capital letter there. This was
  so at 5 of the 12 cuts inside one dictation. In one developer request it also
  joined a word to an address.
- The cut costs time. The pair took 0.2 to 0.4 seconds for a minute of speech on a
  shared GPU, shipping Granite about 0.1.

## AgentBench W11: the two recognizers on Macs before M5 — 2026-12-24

**The pair now also runs without the matrix unit that came with the M5's GPU, and
reads almost the same texts. But it does 2.25 times the arithmetic of the shipping
recognizer, so it cannot be as fast where the GPU sets the pace.**

Eight kernels used the matrix unit through Metal's tensor operations. Each now has
a second form with ordinary 8 by 8 matrices. The engine chooses once, by the name of
the GPU. With the matrix unit nothing changes. Without it, 1,085 of 1,089 recordings
give the same final text, and the developer set has the same 257 edits and 410
values. This includes the search with the instructions of older processors.

| Matrix products for one second of speech | Thousand million multiply-adds | Against shipping Granite |
|---|---:|---:|
| Transducer | 7.45 | 1.04 |
| Granite | 7.16 | 1.00 |
| Small language model, at most | 1.48 | 0.21 |
| **Pair** | 16.09 | **2.25** |

The count is for 202 short clips and leaves out norms, activations and the search.
On an M5 Ultra the pair keeps up, because its kernels start faster than the shipping
engine's and short clips do not fill the GPU. On a small GPU the arithmetic decides.
The transducer alone already needs 1.04 times shipping Granite's, so only a very
small language model would still fit under the gate of 1.1.

No Mac before the M5 was measured.

### Timing without the matrix unit — 2026-12-25

**With the matrix unit off on both sides, the pair's p95 on short clips is 2.45
times shipping Granite's. That is far above the gate of 1.1.** The
[timing](../benchmarks/results/20261225-agentbench-w11-older-macs-timing.json) had the M5 Ultra read
every clip with both systems in turn, three rounds, without rests and without the
cut at 90 seconds. Other programs used 0% to 11% of the GPU before the pass.

| Median length | Unit on: pair p95 | Shipping p95 | Ratio | Unit off: pair p95 | Shipping p95 | Ratio |
|---|---:|---:|---:|---:|---:|---:|
| 4.7 s | 21.8 ms | 21.3 ms | 1.03 | 45.1 ms | 18.4 ms | 2.45 |
| 10.6 s | 37.2 ms | 24.9 ms | 1.49 | 79.0 ms | 26.0 ms | 3.04 |
| 25.6 s | 78.9 ms | 34.3 ms | 2.30 | 173.1 ms | 42.1 ms | 4.12 |
| 49.5 s | 168.4 ms | 54.0 ms | 3.12 | 383.5 ms | 81.7 ms | 4.70 |

The gate is about short dictation. On longer clips the pair is slower than shipping
Granite even on the M5 Ultra. At 49.5 seconds its median is 115 ms against 48: about
46 ms for the transducer's network, 50 for the search and 18 for the language model.

This stands in for older Macs only in part. An M5 Ultra has 64 GPU cores and more
memory bandwidth than most of them, so their times will be longer. No Mac before
the M5 was measured.

One by-product: on the short clips shipping Granite itself is faster without ggml's
tensor path, with a p50 of 15.7 to 15.8 ms against 19.5 to 19.6, in two passes each.
From about 25 seconds on it is slower without it.

## AgentBench W11: training the whole encoder of the transducer — 2026-12-25

**Training all 24 blocks of the encoder instead of the upper 12 lowered the
training loss by 4% to 6%, but new voices are read no better.** The frozen
[study](../benchmarks/results/20261225-agentbench-w11-full-depth.json) kept the
data, the recipe and the seeds of the
[third round](#agentbench-w11-two-more-rounds-of-real-speech-for-the-transducer--2026-12-24)
and added 693 real technical sentences. One of two runs was trained to its end.

| 0.75 of the way to | Developer cost | Values of 440, four-gram settings | Without language model | December general | Held voices, word edits per 1,000 |
|---|---:|---:|---:|---:|---:|
| Upper half, same seed | 451.8 | 399 to 400 | 387 | 6.06% to 6.23% | 22.35 |
| Upper half, other seed | 447.4 | 400 to 401 | 388 | 6.08% to 6.29% | 22.41 |
| Whole encoder | 437.2 | 401 to 403 | 393 | 6.03% to 6.16% | 22.70 |

Alone it reads the developer requests at the lowest cost of any run. But the rule
also asks for fewer edits on held voices than the same seed of the upper half,
and it makes 0.35 more (95% interval −0.08 to 0.78). So the rule rejects it.

Those labels start from the text of an earlier transducer, so they favor networks
close to it. A second test used references that people wrote: 9,229 clips of 3,502
voice groups, 31 hours, with uploaded captions that no network had learned from.
Its rule was fixed after the rejection and before any of the clips was read for it.

| Against captions, 305,652 words | Upper half, mean of two | Whole encoder | Difference |
|---|---:|---:|---|
| Without language model | 12.94% | 12.93% | −0.02 (−0.05 to 0.01) |
| Four-gram setting | 13.12% | 13.12% | 0.00 (−0.03 to 0.03) |

Captions are edited text, so most of these errors are differences of style. The
two networks read 89% of the clips with the same number of errors. In the
[native pair](#agentbench-w11-two-recognizers-in-one-native-program--2026-12-24)'s
decision the gain on developer requests is gone too: a cost of 376 with the new
Granite specialist, against 351 and 356 for the third round's first run and mean.

The second run was stopped after a quarter of its steps, because nothing was left
for it to decide. The transducer of the third round stays. Neither more speech of
this kind nor more trained layers helps now. The next study uses real speech that
was chosen for technical names.

## AgentBench W11: training the whole encoder of the Granite specialist — 2026-12-25

**Training all 16 blocks of Granite's encoder made it a worse judge and a worse
recognizer of developer requests, even in the run with the lower training loss.**
The frozen
[study](../benchmarks/results/20261225-agentbench-w11-granite-depth.json) kept
the data, the recipe and a seed of the
[pass over real speech](#agentbench-w11-one-pass-over-real-speech-for-the-granite-specialist--2026-12-24),
which trains blocks 8 to 15. It added 693 real technical sentences and 800 made
clips without speech, 1.3% of the clips.

The first run trained every block at the recipe's rate. Its loss led while the
rate rose, fell behind at the peak and ended level with the control. A rule fixed
before any reading then gave the second night to another run: blocks 0 to 7 at a
third of the rate, the same seed. That cured the training. The reading did not
follow.

| Against the same seed | Loss, last 2,000 steps | As a judge: cost | Values of 440 | December general | Alone at 0.75: cost | Corrected (`full`) |
|---|---:|---:|---:|---:|---:|---:|
| Blocks 8 to 15 | 0.154 | 366 | 405.0 | 5.46% | 472 | 5.12% |
| All blocks, one rate | 0.155 | 387.5 | 401.5 | 5.57% | 510 | 5.19% |
| All blocks, lower half at a third | 0.147 | 389.5 | 400.5 | 5.51% | 503 | 4.95% |

The judge columns are means beside two transducers of the third round, with
weights chosen on other speakers. There the second run costs 23.5 more than the
control (95% interval 3 to 47), the first 21.5 more (5 to 41). Alone the
differences are +31 (−2 to +67) and +38 (−1 to +77). By the frozen rule full depth
is closed for Granite in both uses.

The second run does help general speech a little: on nine corrected corpora it is
0.17 points better at 0.75, and on 8,325 clips of held voices 0.09 edits per 100
words at the whole way (0.00 to 0.17), against labels of an earlier teacher. It
writes words on 1 of 567 made sounds instead of 11, but it has also seen clips
without speech, so that says nothing about depth.

The [transducer](#agentbench-w11-training-the-whole-encoder-of-the-transducer--2026-12-25)
gave the same picture. One reading fits both: the lower blocks learn the training
voices and scripts, not the words of new requests. This is a guess; the study
does not test it. Each arm has one run.

To fit the 8 GB card, AdamW's averages lay in the computer's memory and visited
the card while the next step's forward ran: 1.4 seconds a step instead of 1.9,
with the same arithmetic. A fault in a script stopped the second night for an
hour in a planned gap; the run went on from its saved state.

## AgentBench W11: real speech with initialisms and rare names — 2026-12-25

**29,360 clips, 100 hours, of 5,536 voices say initialisms, names of public
software catalogues or other rare names.** The [native
pair](#agentbench-w11-two-recognizers-in-one-native-program--2026-12-24) misses
43 of 96 exact terms in the open technical sentences, and ordinary real speech
no longer helps. So the sixth part of the [real
speech](#agentbench-w11-real-speech-with-commands-addresses-and-codes--2026-12-23)
was chosen for such words. All counts are in the [evidence
file](../benchmarks/results/20261225-agentbench-w11-names-speech.json).

The source is again [YODAS
3.1](https://huggingface.co/datasets/espnet/yodas3.1/tree/0f84863482334602de47c4bfe2ff8f0b1dd25a46),
published under CC BY 4.0 on the card and CC BY 3.0 in the announcement. It
names no channel, so only the dataset can be credited, and the licence of a
single video cannot be checked. Whether weights trained on it may be released
stays open, as for the earlier parts.

| Step | Videos | Clips | Hours |
|---|---:|---:|---:|
| Unused videos with uploaded captions in sentences | 20,022 |  | 4,931 |
| Chosen by their captions | 13,877 |  | 4,279 |
| Fetched and cut | 13,765 | 63,689 | 215.9 |
| Selected and registered | 6,463 | 29,360 | 100.1 |

Unlike most captions of the earlier parts, these were uploaded with the video.
They are edited text, and who or what wrote them is not known. They carry no
word times, so clips are cut at pauses on the edges of the caption's own
segments, and the caption is the whole text of its clip. No recognizer read a
clip before the registration. A classifier refused 1,884 videos as not English,
662 have a synthetic voice, and in 525 the captions are out of step with the
sound. 51 clips share words with an open evaluation text, one of them with the
independent general test.

Words and voices with few clips came first. A word has at most 40 clips, three
of them from one voice, and a third of the clips hold only a rare name. 19
frequent words exceed 40, because they stand beside rarer ones. The clips hold
5,289 initialisms, 1,360 catalogue names and 13,301 rare names. Most have a
single voice: 3,383, 726 and 12,580.

**Even the best of three recognizers writes only 78% of the initialisms and 39%
of the rare names as the caption does.** The table counts each use of such a
word.

| Class, uses | Reader | Same form | Case or spacing | Number or mark in words | Sounds alike | Other words | Nothing |
|---|---|---:|---:|---:|---:|---:|---:|
| Initialisms, 21,582 | Transducer, four-gram | 70.3% | 5.4% | 3.7% | 2.6% | 16.7% | 1.3% |
|  | Granite specialist | 4.7% | 69.6% | 0.2% | 3.1% | 21.0% | 1.4% |
|  | Cohere Transcribe 2 | 77.8% | 3.5% | 1.1% | 2.2% | 14.1% | 1.3% |
| Catalogue names, 7,073 | Transducer, four-gram | 79.1% | 7.6% | 0.8% | 2.8% | 8.9% | 0.9% |
|  | Granite specialist | 55.1% | 24.5% | 0.6% | 4.6% | 14.1% | 1.2% |
|  | Cohere Transcribe 2 | 81.0% | 8.8% | 0.2% | 2.3% | 6.7% | 1.0% |
| Rare names, 16,560 | Transducer, four-gram | 28.3% | 6.7% | 0.0% | 23.2% | 40.2% | 1.6% |
|  | Granite specialist | 23.7% | 5.2% | 0.0% | 22.4% | 46.9% | 1.9% |
|  | Cohere Transcribe 2 | 39.4% | 5.4% | 0.0% | 21.3% | 32.3% | 1.5% |

The labels are the [joint
decision](#agentbench-w11-a-joint-decision-of-three-recognizers-as-teacher--2026-12-23)
of the three, with the caption as a further reader. It gives the caption's form
of an initialism in 68.8% of the uses, less than Cohere alone. Two layers
therefore take target words from the caption. The first changes how a word is
written, the second which word it is.

| Layer | The caption's words win where | Uses | Labels | Blind check |
|---|---|---:|---:|---|
| Spelling | they differ only in case or spacing | 2,229 | 3,164 with the next row | right in 19 of 20 |
|  | they sound alike | 1,564 |  | right in 16 of 20 |
| Second witness | Cohere wrote exactly the same words | 1,673 | 1,523 | right in 23 of 25, 5 undecided |

The spelling layer also asks that the form is a catalogue name or stands twice
in the captions of the video or voice. Initialisms that differ only in case or
spacing need no second use. The misses are mostly typing errors in captions. Two
exceptions were added after its check and changed 32 labels.

Training takes 14,082 clips, 48.1 hours, of 3,378 voices: those whose label
writes every such word as the caption does. In 6,623 others some word stays
unconfirmed, and 1,020 fail the rules of the earlier rounds.

Two lists measure what a network learns. `held-f` has 4,459 clips, 15.2 hours,
of 833 voices, drawn by digest and never trained on in this study. It leaves out
612 videos that also have a voice in the training. The earlier parts did train
on 132 of these voices, so new voices are also scored apart. `watch-f` has the
460 clips of 94 new voices that the registration holds out. A use does not count
if the three recognizers agree on something else there that does not sound like
it. That leaves 6,738 of 6,940 uses and 642 of 683. Both lists were fixed before
any trained network read them.

No person listened to the clips. Agreement with a caption is not accuracy,
because captions are edited and contain errors. The blind checks were made by
the agent that wrote the rules, from the text and without sound. Cohere took
part in the choice of the uses that count, so its own recall on these lists is
not independent. Voices come from a comparison by machine.

## AgentBench W11: a training stage on names for the transducer — 2026-12-25

**A short stage on this speech raised the exact recall of such words by 1.4
points on held voices, almost only in how they are written.** The frozen plan
(`670a8e1c…`) starts from the mean of the [third
round's](#agentbench-w11-two-more-rounds-of-real-speech-for-the-transducer--2026-12-24)
two runs and trains the upper half of the encoder for one more pass over 97
hours. Half of them are the 14,082 clips of the [names
speech](#agentbench-w11-real-speech-with-initialisms-and-rare-names--2026-12-25),
the rest is drawn from what the start had learned. The two arms differ only in
the peak learning rate, 1e-5 and 3e-5. All numbers are in the [evidence
file](../benchmarks/results/20261225-agentbench-w11-names-speech.json).

| `held-f`, 6,738 uses, 0.75 of the way | Start | 1e-5 | 3e-5 | 3e-5 against the start (95%) |
|---|---:|---:|---:|---|
| Exact, no language model | 60.5% | 61.9% | 62.1% | +1.5 (0.9 to 2.3) |
| Exact, four-gram | 61.3% | 62.2% | 62.5% | +1.2 (0.7 to 1.7) |
| Any case or spacing, no language model | 67.2% | 67.5% | 67.4% | +0.2 (−0.2 to 0.6) |
| Any case or spacing, four-gram | 67.4% | 67.5% | 67.7% | +0.3 (−0.1 to 0.7) |
| Initialisms, exact, no language model | 74.9% | 77.3% | 77.1% | +2.3 (1.2 to 3.7) |
| Initialisms, any case or spacing, no language model | 81.3% | 81.5% | 81.1% | −0.2 (−0.9 to 0.4) |
| Catalogue names, exact, no language model | 80.6% | 80.4% | 81.0% | +0.4 (−0.7 to 1.5) |
| Rare names, exact, no language model | 30.7% | 31.4% | 31.8% | +1.1 (0.5 to 1.7) |
| New voices, exact, no language model | 58.7% | 60.1% | 60.2% | +1.4 (0.7 to 2.4) |
| Word errors, no language model | 10.27% | 10.14% | 10.14% | −0.13 (−0.21 to −0.07) |
| Word errors, four-gram | 10.14% | 10.10% | 10.05% | −0.09 (−0.14 to −0.04) |

By the frozen rule both arms are safe, and the second is taken. Its mean exact
recall over both settings is 62.30%, against 62.08% for the first and 60.92% for
the start (+1.38, 0.91 to 1.92). The arms are close (0.22 apart, 0.03 to 0.42).

The gain is mostly the capitals of initialisms. Without regard to case and
spacing only rare names improve, by 0.7 points without a language model (0.1 to
1.4). Words that are not in the training gain as well (+1.2 exact, 0.6 to 1.7).
The 460 clips of `watch-f` point the same way, +1.4 without a language model
(0.0 to 3.0) and +1.1 with the four-gram (−0.2 to 2.4), but they are too few to
decide.

| Open sets, 0.75 of the way | Start | 1e-5 | 3e-5 |
|---|---:|---:|---:|
| Developer cost, mean of five settings | 448.6 | 444.8 | 444.6 |
| Values of 440, four-gram settings | 400 to 402 | 400 to 402 | 399 to 401 |
| December general, four-gram settings | 6.12% to 6.24% | 6.12% to 6.20% | 6.13% to 6.22% |
| Commands of 2,151 | 1,746 | 1,741 | 1,740 |
| Spelled strings of 138 | 110 | 110 | 110 |
| Earlier held voices, word edits per 1,000, no language model | 22.4 | 22.5 | 22.4 |
| The same with the four-gram | 23.1 | 23.6 | 24.0 |

The lower developer cost is within chance (−4.0, −15.4 to 8.2). On the held
voices of the earlier parts the second arm makes 0.84 more edits per 1,000 words
with the four-gram (0.51 to 1.24) and as many without it. Those labels start
from an earlier transducer and favor networks near it, but the loss is a
warning. The rule did not ask about it.

In the native pair with the present Granite specialist the new transducer is not
accepted yet.

| Pair, 5-bit files | Start | 1e-5 | 3e-5 | Needed |
|---|---:|---:|---:|---|
| Developer edits | 262 | 256 | 257 | at most 352 |
| Developer values of 440 | 408 | 409 | 410 | at least 397 |
| December general | 5.46% | 5.50% | 5.53% |  |
| Spelled strings of 138 | **112** | **111** | **111** | at least 113 |
| Commands of 2,151 | 1,842 | 1,834 | 1,833 | at least 1,827 |
| Caller values of 1,378 | 1,333 | 1,332 | 1,334 | at least 1,315 |
| Exact terms missed in 96 sentences, pair and its own first search | 43, 44 | **46, 42** | 44, 45 | no more than the first search |
| Word errors in these sentences | 4.58% | 4.65% | **5.00%** | below 5.00% |
| `held-f`, exact recall | 61.4% | 62.6% | 62.9% | reported only |
| `held-f`, word errors | 10.00% | 9.92% | 9.86% | reported only |

Bold values miss their condition. The start misses one too. Weights chosen anew
for the second arm do not repair this: 112 strings, 1,823 commands and again
5.00%. On `held-f` the pair keeps the gain (+1.4 exact, 0.9 to 2.0). In its
rendered text the gain is +1.0 (0.6 to 1.4), and the start itself is 2.6 points
higher there, because the rendering already writes many initialisms right.

These readings also show a weakness of the pair itself. Its choice among
wordings loses 2.2 to 2.5 points of exact recall on initialisms against the
transducer's own search and wins 3.3 to 3.7 on rare names, with the start and
with both arms. With [names scored in Granite's own
case](#agentbench-w11-granite-as-a-judge-in-its-own-writing--2026-12-25) the
loss on initialisms is gone (+0.1, −0.7 to 0.9, with the second arm), and the
gain on rare names stays (+3.4, 2.2 to 4.7).

A first start with the first label file and 13,244 clips was stopped after 72 of
3,362 steps, when the second label file was ready. It was never read. Each arm
is one run with the same seed. The arms were chosen on `held-f`, whose clips
come from the same source and the same choice of words as the training, so the
gain on other technical speech is not known. The references are captions that
nobody has checked against the sound.

## AgentBench W11: Granite as a judge in its own writing — 2026-12-25

**The judge lost initialisms because it was asked in a writing it had never
learned. Asked in its own, it finds 1.2 points more of all target words, at no
cost and without training.** Two stages of training on names were tried beside
it, and neither is used. All numbers are in the [evidence
file](../benchmarks/results/20261225-agentbench-w11-granite-names.json).

In the [native pair](#agentbench-w11-two-recognizers-in-one-native-program--2026-12-24)
Granite scores each wording that the transducer leaves open. The transducer
writes `JSON`. Granite's training rows hold about 24,000 initialisms in small
letters and 540 in capitals, so it writes `json`. The [names
speech](#agentbench-w11-real-speech-with-initialisms-and-rare-names--2026-12-25)
has enough such words to show what this does: 6,738 target words of 833 held
voices, with uploaded captions as reference.

| `held-f`, exact recall, beside the third round's mean | Transducer's first search | Pair as it was | Pair, new writing | New against old (95%) |
|---|---:|---:|---:|---|
| All target words | 61.3% | 61.0% | 62.1% | +1.2 (0.8 to 1.5) |
| Initialisms, 3,273 | 75.8% | 72.8% | 75.4% | +2.5 (1.9 to 3.2) |
| Catalogue names, 1,129 | 82.9% | 81.4% | 81.5% | +0.1 (−0.4 to 0.6) |
| Rare names, 2,336 | 30.6% | 34.5% | 34.2% | −0.3 (−0.5 to −0.1) |
| Word errors | 10.14% | 9.99% | 9.91% | −0.08 (−0.12 to −0.05) |

The pair gained rare names, but wrote 3.0 points fewer initialisms than the
transducer alone (1.9 to 4.1). These numbers come from unrounded networks, so the
program's own differ a little.

**The writing.** A word that comes from the transducer, stands where the two texts
differ and has a capital behind its first character is put into Granite's case
before it is scored. Without a small letter it becomes small (`APIs` to `apis`),
otherwise only its first character stays (`GitHub` to `Github`). The user still
gets the transducer's writing. It is one step on the text, so each wording needs one sum as
before. Adding up the probabilities of both writings gave the same results.

**The rule** was written after the loss was seen and before any changed judge was
read on these clips. It asked for at least half of the lost initialisms back
beside two transducers, with small limits on everything else. Both passed. Beside
the transducer of the [names
stage](#agentbench-w11-a-training-stage-on-names-for-the-transducer--2026-12-25)
the gain is +1.1 for all target words (0.8 to 1.5) and +2.3 for initialisms (1.7
to 2.9).

| Open sets | Beside the third round's mean, old and new | Beside the names stage, old and new |
|---|---:|---:|
| Developer cost | 364, 365 | 355, 355 |
| December general | 5.45%, 5.43% | 5.45%, 5.45% |
| Spelled strings of 138 | 113, 113 | 112, 112 |
| Commands of 2,151 | 1,846, 1,836 | 1,846, 1,844 |

A first test, the evening before, had only the open sets. It showed nothing, and
the change was dropped. Those recordings hardly hold such words: the writing touches
2% of their open places, against 10% on the names clips.

**Training with capitals.** The first stage taught Granite the label's writing:
14,074 names clips and as many hours of what it knew, 96 hours, one pass from the
present specialist. Its frozen rule let the developer cost rise by 5 at most.

| Pair against its start | Developer cost | All target words, exact (95%) | Rule |
|---|---:|---|---|
| Capitals, rate 1e-5 | +13 | +0.4 (−0.1 to 0.8) | not safe |
| Capitals, rate 3e-5 | +5 | +0.8 (0.4 to 1.2) | accepted, at two limits |
| Small letters, rate 1e-5 | +10 | +0.4 (0.2 to 0.7) | not safe |
| Small letters, rate 3e-5 | +6 | +0.5 (0.2 to 0.8) | not safe |

The accepted arm brings nothing beyond the new writing: with both writings it
finds 62.0% of the target words, the untrained start 62.1%. And it harms Granite
alone. Without regard to case Granite found 80.8% of the initialisms before, 74.2%
after, and 55.7% in the arm with the lower rate. A likely reason is that the
evidence for a word is split between two writings during the change, so letters
get lost. The cost of Granite alone rises from 462 to 519.

**Training with small letters.** The second stage used the same clips with names
in Granite's own case, and the new writing for the start and both arms. Granite
alone now hears more initialisms at the lower rate (+1.7 without regard to case,
0.9 to 2.5). The pair gains about half a point, both intervals above zero. Both
arms miss the limit on developer cost, by 5 and by 1. The intervals of the cost
include zero (−6 to 27 and −12 to 24), but the rule counts the value itself, and
this was the second attempt on the same held voices. Beside the transducer of the
names stage, which did not decide, the lower rate costs 3 more and gains 0.4
(0.2 to 0.7).

What is left is the writing. The specialist from the
[pass over real speech](#agentbench-w11-one-pass-over-real-speech-for-the-granite-specialist--2026-12-24)
stays the judge. The held voices chose this writing, so they cannot confirm it;
new recordings must.

## AgentBench W11: complete systems on new voices, recorded requests and long dictations — 2026-12-25

**On 9,229 clips of 3,502 new voice groups the [native
pair](#agentbench-w11-two-recognizers-in-one-native-program--2026-12-24) makes 0.2
points fewer word errors than shipping Granite, but only after the app's text
stages.** Three checks compare complete systems on speech that chose nothing. All
counts are in the [evidence
file](../benchmarks/results/20261225-agentbench-w11-complete-systems.json).

The clips are those of the [caption
test](#agentbench-w11-training-the-whole-encoder-of-the-transducer--2026-12-25).
Their references are captions that people edited, and none of these four systems
learned from them.

| Against captions, 305,652 words | Raw text | Minus shipping (95%) | After the app's stages | Minus shipping (95%) |
|---|---:|---|---:|---|
| Shipping Granite | 12.37% |  | 12.47% |  |
| Standing pair | 12.40% | +0.03 (−0.08 to 0.13) | 12.29% | −0.18 (−0.27 to −0.08) |
| Pair, third round | 12.54% | +0.17 (0.06 to 0.29) | 12.27% | −0.19 (−0.28 to −0.10) |
| Third round without Granite | 12.70% | +0.33 (0.21 to 0.45) | 12.38% | −0.08 (−0.18 to 0.02) |

The pair writes more of what was said. It leaves out 7,280 words where shipping
Granite leaves out 8,564, and writes 12,013 that the captions lack against 9,429.
Many are repeated words, which a caption drops and the app's stages remove. So
the raw comparison charges the pair for keeping them.

The [recorded computer tasks](#agentbench-w11-spoken-computer-tasks--2026-12-21)
are read aloud by five people each. The research renderer writes numbers and
symbols before the count.

| 1,365 readings of 273 tasks, rendered | Edits of 38,100 words | Exact | All details of 810 | All details on five takes of 162 |
|---|---:|---:|---:|---:|
| Shipping Granite | 6,038 | 465 | 499 | 54 |
| Standing pair | 5,685 | 490 | 533 | 64 |
| Pair, third round | 5,774 | 487 | 521 | 67 |
| Third round without Granite | 5,709 | 494 | 538 | 73 |

Against shipping Granite the standing pair saves 353 edits (155 to 602) and keeps
all details in 34 more readings (4 to 63). It is no safer with numbers: 18
readings gain theirs and 19 lose one. Without the renderer it keeps all details
in only 365 readings, shipping Granite in 470, because it writes numbers and
symbols as spoken words. The app has no such renderer.

| Public dictations, two voices | Recordings | Words | Shipping | Standing pair | Pair, third round |
|---|---:|---:|---:|---:|---:|
| Up to 8 s | 144 | 2,048 | 5.3% | 4.4% | 4.2% |
| 8 to 20 s | 32 | 818 | 4.8% | 4.0% | 4.0% |
| 20 to 40 s | 31 | 2,073 | 5.4% | 3.6% | 3.3% |
| 40 to 80 s | 28 | 3,487 | 4.8% | 3.7% | 3.7% |
| 80 to 177 s | 15 | 3,555 | 6.1% | 4.5% | 4.9% |

Word errors do not grow with the length. Passages of two or more words are left
out 36 times by shipping Granite, 19 times by the standing pair and 8 times by the
pair of the third round. Whispered takes are not counted here.

### What the app's text stages do to spoken forms

**On the developer recordings the app's present stages lose 108 of the 408 values
that the pair of the third round writes, and 15 of shipping Granite's 291.** Two
rules explain most of it. Each was switched off by giving the words concerned a
private mark before the stages and removing it afterwards.

| Values of 440 | Shipping | Standing pair | Pair, third round |
|---|---:|---:|---:|
| Raw text | 291 | 405 | 408 |
| After the app's stages | 276 | 300 | 300 |
| Equal digits and letters in a row are kept | 276 | 341 | 343 |
| Command words stay words | 290 | 299 | 299 |
| Both | 290 | 391 | 392 |
| Research renderer first, then the stages | 297 | 402 | 405 |

- **Repeats:** equal words in a row become one, so "five five six" becomes "five
  six". Shipping Granite mostly writes digits as figures, so this hardly touches
  it.
- **Commands:** "dash", "dot" and "underscore" become marks inside a spoken code,
  and "capital" is deleted and puts the next word in capitals. In the caption
  clips "capital" was an ordinary word in all 26 cases, and 25 of the deletions
  add an error, for shipping Granite as well.

A recognizer that writes spoken forms therefore needs its rendering before these
stages. Nothing in the app was changed.

### Limits

Captions are edited text, and nobody checked them against the sound. The clips
were chosen for initialisms and rare names, so they are not everyday speech. The
tasks are read from a script. The two public voices are the ones that tested the
reward for names. The pairs that learned from the [names
speech](#agentbench-w11-real-speech-with-initialisms-and-rare-names--2026-12-25)
are not in the first table, because 4,433 of its clips were in their training.

## AgentBench W11: spelled strings without a vote of the language models — 2026-12-25

**Taking the vote on spelled letters away from the language models does not help:
597 of 720 clips are right instead of 595. The rule stays out.** All numbers are in
the [evidence file](../benchmarks/results/20261225-agentbench-w11-spelled-letters.json).

The [pair of the third round](#agentbench-w11-two-recognizers-in-one-native-program--2026-12-24)
reads 112 of the 138 open spelled strings, one fewer than its conditions ask for. In
one string that it loses, both recognizers alone hear `B E A T R I Z`, but the choice
among wordings takes `B E A T R I C K`. People spell a name because it is not the
usual one, so a model of written text might be a bad judge of its letters.

The rule: three or more single letters or digits in a row are a spelled run. Two
wordings that differ only in signs of such runs get the same score from the
four-gram and SmolLM2, the higher of the two. The transducer's own score and Granite
decide between them.

The idea came from the 138 strings, so they could not test it. The
[test](../benchmarks/results/20261225-agentbench-w11-spelled-letters.json) was
registered before the program had the rule and before any clip existed: 360 strings
drawn by program, each read by two of four synthetic voices, alone, after a short lead
or inside a sentence. The rule had to win clips, with a 95% interval that does not reach
below zero.

| Clips with the exact string | Clips | Pair | Pair with the rule | Transducer alone | Granite judge alone | Shipping Granite |
|---|---:|---:|---:|---:|---:|---:|
| Names, spelled letter by letter | 320 | 229 | 228 | 211 | 222 | 159 |
| Codes of letters and digits | 200 | 168 | 171 | 163 | 156 | 133 |
| Numbers, digit by digit | 200 | 198 | 198 | 197 | 198 | 183 |
| **All** | 720 | **595** | **597** | 571 | 576 | 475 |

The rule wins seven clips and loses five (+2, 95% interval −5 to 9), so it misses the
first condition. The developer requests, commands, callers and the 138 strings were
not read with it.

The language models are rarely the cause. In 97 of the pair's 125 wrong clips
neither recognizer alone has the string right. Better letters must therefore come
from the recognizers. The choice among wordings helps as it is: the pair has 24 clips
more than the transducer alone.

The speech is clean and synthetic, and both networks have trained on other clips of
these synthesizers. Two voices are much harder than the others (260 of 360 clips
right against 335 of 360).

## AgentBench W11: the pairs held against the conditions — 2026-12-25

**Of nine pairs of a transducer and a Granite judge, one holds every condition on the
open recordings, and it misses the limit for the score. So no pair goes on yet.** All
numbers are in the [evidence file](../benchmarks/results/20261225-agentbench-w11-pairs.json).

The plan was fixed before the networks were read. A pair must hold every condition
before the technical cohorts are read. All pairs were read by the native program on
rounded files. SmolLM2, the four-gram and the reward for catalogue names are the same
in all but the standing pair, which has no reward.

| Transducer | Granite judge | Values, ≥397 | Edits, ≤352 | Complete, ≥54 | Net by speaker group | Strings, ≥113 | Commands, ≥1,827 | Callers, ≥1,315 | Terms missed / first search | U-WER, <5.00% | Score, ≤0.9812 |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|
| Standing | Standing | 405 | 260 | 59 | +7, +4, +1 | 114 | 1,848 | 1,329 | **44 / 43** | 4.93% | 0.9958 |
| Third round | Mean of three runs | 410 | 257 | 63 | +10, +5, +2 | **112** | 1,842 | 1,333 | 43 / 44 | 4.58% | 0.9712 |
| Names, low rate | Mean of three runs | 409 | 256 | 64 | +10, +6, 0 | **111** | 1,834 | 1,332 | **46 / 42** | 4.65% | 0.9775 |
| Names, high rate | Mean of three runs | 410 | 257 | 64 | +10, +6, +1 | **111** | 1,833 | 1,334 | 44 / 45 | **5.00%** | 0.9770 |
| Names, high rate, new weights | Mean of three runs | 410 | 254 | 64 | +10, +6, +1 | **112** | **1,823** | 1,335 | 44 / 45 | **5.00%** | 0.9704 |
| Names, high rate, new weights | Names, high rate | 409 | 264 | 65 | +11, +5, 0 | 113 | **1,817** | 1,337 | 43 / 45 | **5.28%** | **0.9901** |
| Third round | Names, high rate | 408 | 260 | 62 | +11, +3, +1 | 114 | 1,842 | 1,334 | 43 / 44 | 4.86% | **0.9820** |
| Names, high rate | Mean, Granite's case | 410 | 257 | 64 | +10, +6, +1 | **111** | 1,833 | 1,333 | 43 / 45 | **5.00%** | 0.9760 |
| Third round | Mean, Granite's case | 410 | 257 | 63 | +10, +5, +2 | **112** | 1,842 | 1,332 | 42 / 44 | 4.58% | 0.9707 |

Bold numbers miss a limit. Every pair also writes words on at most 4 of 567 made
sounds, where up to 17 are allowed. The terms are the 96 technical sentences. A pair
may not miss more of them than its own transducer's first search.

The score is the mean of the developer cost and the December word error rate, each
divided by the standing pair's value in the study. Lower is better. The first plan
used it only to choose between pairs. The plan of the names stage added a limit: a
pair with a new part may score at most 0.01 above the pair with the start of that
stage, which is 0.9712. That limit was set for the later pairs at 06:17, before any
pair with a new Granite was read. The standing pair is not bound by it.

Two pairs have newly chosen weights, as the plan asks when these read at least as well
on held-out recordings. The weights come from the same developer and December
recordings as the score, so the scores of these two are too good.

No limit was changed after a reading. The standing pair misses the condition on terms
by one sentence. This was seen only now, because the native program had not read these
sentences with it before.

Scoring names in Granite's own case hardly touches these sets: no string and no
command changes, one caller does, and so do 10 or 11 of 1,880 December texts and 5 of
the 96 sentences. The native program matches the study's step on 40,792 pairs of
texts and has the study's new text in all 14 cases where the study changes one.

Most misses are by one or two recordings, so they do not show that a pair is worse
than the standing one. But the more pairs are tried, the more likely one passes by
chance. A pass here is therefore weak evidence. The evidence must come from
recordings that no pair has read.

A last stage trained Granite on the names speech with names in its own small
letters. Neither arm passed its rule: both cost more than 5 on the developer
requests. So no tenth pair was read, and whether one of these pairs goes on is for
the owner to decide.

## AgentBench W11: the final pair on the open sets — 2026-12-25

**`sealed` stays closed: the final pair fails two open gates, `controls` and
`latency`. On the eight technical cohorts it makes 5.42% word errors on average,
where the goal is below 5.00% and shipping Granite makes 6.88%. On general
speech with corrected references it makes 4.64% against 5.27%, below the goal of
5.00%, but only on open data.** All numbers are in the [evidence
file](../benchmarks/results/20261225-agentbench-w11-final-confirmation.json).

The arm is two networks in one file: the transducer of the third round and the
mean of three Granite runs, with SmolLM2-135M, a four-gram, a spelling list and
catalogue names. Granite scores names [in its own
writing](#agentbench-w11-granite-as-a-judge-in-its-own-writing--2026-12-25).
Both systems ran natively on one M5 Ultra.

**How it was chosen.** [Nine
pairs](#agentbench-w11-the-pairs-held-against-the-conditions--2026-12-25) were
held against conditions on open data, and none could go on by the rules. The
only pair that held every condition missed a stricter limit for the score, which
was added that morning before it was read. At 09:49 the owner let this arm go
on, although it spells 112 of 138 strings right where 113 are asked. He also
ruled that it may not lose clearly more passages than shipping Granite, where
the earlier wording was "no more". No other limit was changed.

### Gates

| Gate | Pair | Limit | Holds |
|---|---:|---:|---|
| Words on made sounds, agreed / other kinds | 0 / 3 | 6 / 11 | yes |
| New text on the noise set | 0 | 0 | yes |
| Cohorts with more exact misses than shipping Granite | 0 of 8 | 0 | yes |
| New forbidden forms, `controls` / `syntax` | 0 / **1** | 0 / 0 | **no** |
| Warm latency, p95 | **25.18 ms** | 24.07 ms | **no** |
| Size | 995,765,359 bytes | 1,000,000,000 | yes |
| December, original references, above shipping | −0.10 points | +0.10 | yes |
| December, corrected references, above shipping | −0.63 points | +0.10 | yes |
| Passages of real lost words | not counted | not clearly more | open |

The last three rows form the general gate for the opening. It is formally open:
the files for the judges exist, but nobody judged them, because the count could
no longer open anything. The older general gate for product work fails: the gain
is below 0.5 points, and 20 passages of two or more words are newly left out.

**`controls`.** The recognizer wrote the sentence right. The app's present text
stage then turned a spoken "dot" between two ordinary words into a full stop.
This is a [fault already
reported](#agentbench-w11-complete-systems-on-new-voices-recorded-requests-and-long-dictations--2026-12-25).
The gate reads the delivered text, so it counts.

**`latency`.** The three rounds agree, so this is not chance. The quiet pass of
24 December gave 1.01 times shipping Granite for the decode alone, where this
one gives 1.16, but it read 200 other clips. The cohorts leave 102 wordings open
for each clip where those left 55, at the same length. The transducer's own
search takes 2.7 ms longer on them and SmolLM2 0.5 ms. The expectation from the
other clips was too optimistic.

| Warm, 515 clips, three rounds | p50 | p95 | p95 by round |
|---|---:|---:|---:|
| Pair | 19.05 ms | 25.18 ms | 25.27, 25.18, 24.99 |
| Shipping Granite | 19.91 ms | 21.88 ms | 21.82, 21.83, 22.07 |
| Pair, 300 ms of rest before each clip | 47.09 ms | 65.56 ms | |
| Shipping Granite, the same | 42.42 ms | 60.64 ms | |

Decode and text stages count. The pair takes 1.15 times as long, and 1.1 is
allowed; it stays below the other limit of 50 ms. The passes with rests are
reported only. Both passes counted as quiet, with a load of 3 to 6 and other
programs on 13 to 20% of the GPU.

### The technical cohorts

| Cohort | Recordings | Word errors, pair | Shipping | Difference (95%) | Exact misses, pair | Shipping |
|---|---:|---:|---:|---|---:|---:|
| `fresh` | 128 | 3.99% | 6.84% | −4.07 to −1.64 | 62 | 102 |
| `common` | 192 | 5.29% | 7.66% | −3.27 to −1.47 | 77 | 141 |
| `reserve` | 15 | 4.31% | 7.66% | −7.74 to +0.49 | 10 | 11 |
| `search` | 128 | 4.11% | 5.33% | −2.40 to −0.06 | 51 | 92 |
| `rescore` | 69 | 3.21% | 4.90% | −2.89 to −0.54 | 31 | 44 |
| `transfer` | 38 | 4.96% | 6.11% | −2.58 to +0.18 | 18 | 30 |
| `speakers` | 82 | 11.11% | 10.53% | −1.72 to +3.07 | 33 | 85 |
| `news` | 12 | 6.39% | 5.97% | −0.59 to +1.61 | 25 | 29 |
| **Mean, goal below 5.00%** | | **5.42%** (4.70 to 6.22) | 6.88% (6.10 to 7.80) | −2.16 to −0.78 | | |

Word errors are read after the research renderer. The range expected for the
pair at 08:17, before any cohort was read, was 4.4 to 5.3% for the mean and 8 to
10% for `speakers`; for the earlier pair it had been 4.6 to 5.4% at 06:20.
**Both results lie outside the range for this arm, on the wrong side.** The
other seven were expected between 4 and 6.5%; `fresh` and `rescore` are lower.

**The gain is large on one voice.** One man reads the first six cohorts and also
the real technical sentences in the training data, partly in the same sessions.
There the pair makes 4.31% against 6.42% (difference −2.10, −2.97 to −1.33). On
`speakers` and `news`, which other people read, it makes 8.75% against 8.25%
(+0.50, −0.76 to +1.90), though it misses fewer exact terms on both. The two
sets have only 94 recordings, and they differ in more than the voice. On 544
recordings of accented speech the pair is better: 10.85% against 13.86% (−3.93
to −2.12). So on other voices the pair writes more exact terms, but fewer word
errors on technical speech are not shown there.

### Developer and general speech

| | Pair | Shipping Granite |
|---|---:|---:|
| Values recovered on the 91 developer recordings, of 440 | 410 | 291 |
| Word edits of 11,072 words | 257 | 1,169 |
| Complete requests | 63 | 16 |
| December, original references | 5.46% | 5.55% |
| December, nine corrected corpora (`full`) | 4.64% | 5.27% |

The developer recordings helped to choose every part, so these numbers are
optimistic. The difference on `full` is −0.63 points (−0.93 to −0.31). Most of
it comes from Earnings22, which has three calls; without that corpus it is
−0.32.

### What follows

- **`sealed` and the independent recordings were not read.** No protocol was
  frozen.
- **The cohorts are spent as a test.** A transducer has now read them. They no
  longer test any arm that is changed because of these numbers.
- **The jargon goal is out of reach for this arm.** It asks for the mean of the
  eight cohorts and for all 300 VoiceCodeBench recordings, both below 5.00%. The
  first part is read.

The intervals redraw single recordings. Many share a session, so the true ranges
are wider.

## AgentBench W11: a faster native engine with the same texts — 2026-12-25

**The new engine writes the same texts as the one before, and on 96 open technical
clips its p95 falls from 26.1 to 22.3 ms. That is 1.02 times shipping Granite, where
1.1 times is allowed. The cohorts that decide have not been timed with it.** All
numbers are in the [evidence file](../benchmarks/results/20261225-agentbench-w11-faster-engine.json).

The pair of the third round had missed the limit for latency on the four timing
cohorts: 25.2 ms against 21.9 ms for shipping Granite, 1.15 times. This stage looked
for the time without touching the arithmetic.

**Where the time was lost.** Granite's work goes to the GPU right behind the
transducer's. The queue only kept the order in which the two began, so steps of both
ran side by side for a while, and both took longer. Now Granite's first step waits for
the transducer's last one.

The price is that Granite finishes later in short searches. On the 202 clips with the
lengths of the timing cohorts it is often still at work when the search ends. Of the
200 that count, 12 got slower, by at most 2.1 ms. None of these has more than three
open wordings, so they are not the clips that set the p95. No technical clip got
slower.

The beam search changed in two ways. Its second thread now prepares results that will
probably be needed soon. And the search reads the label weights in the format of the
model file, 680 instead of 2,560 bytes for each label. An 8-bit integer times a
16-bit scale fits into a 32-bit float without rounding, so these are the same weights
as before.

| Mean over 52 technical clips with 9 or more open wordings, ms | Before | Now |
|---|---:|---:|
| Transducer, until its frames are there | 8.3 | 6.8 |
| Beam search | 9.2 | 8.3 |
| SmolLM2 | 3.7 | 3.4 |
| Whole clip | 21.4 | 18.7 |

**Same texts.** Both engines read 11,987 open recordings: the 7,068 behind the nine
conditions and 4,919 held-out ones. Not one field differs, from each recognizer's own
reading to the final text. On 654 December clips every score of the search is the same
bit for bit, with one, two and four threads.

**Timing.** Shipping Granite ran in the same process, clip by clip in turn. Each engine
made two passes of three rounds, and the first two clips of each round do not count.

| p95, ms | Before | Now | Shipping Granite | Now / Granite | Before / Granite |
|---|---:|---:|---:|---:|---:|
| 202 clips with the lengths of the timing cohorts | 20.9 | 17.8 | 21.0 | 0.85 | 1.01 |
| 96 technical clips | 26.1 | 22.3 | 21.8 | 1.02 | 1.21 |
| Of these, clips with 9 or more open wordings | 26.7 | 23.2 | 21.8 | 1.06 | 1.23 |

What this does not show:

- The failed confirmation stands. The timing cohorts were not read again, and only
  they can answer the condition.
- The Mac was not quiet by the rule of the confirmation. Other programs used 33% of
  the GPU before the start, and 25% is allowed. The load was within its limit.
- The times leave out the app's text stages, about 1.2 ms at p95 for either side.
- No pass rested between clips, so the first dictation after a pause was not timed
  with the new engine.

With four search threads instead of two, one pass over the technical clips gave
21.4 ms, 0.99 times Granite. This is for information; the engine keeps two.

## AgentBench W11: the second confirmation of the final pair — 2026-12-25

**On VoiceCodeBench the final pair passes both closed gates: 2.07% word errors
on the 209 `sealed` recordings, and 2.15% with 1,382 of 1,482 values on all 300,
where the best runs on the Open ASR Leaderboard have 3.10% and 1,337. The
independent test of general speech misses: 5.15%, where the goal is below
5.00%.** All numbers are in the [evidence
file](../benchmarks/results/20261225-agentbench-w11-second-confirmation.json).
The [protocol](../research/prereg/agentbench-w11.md) was frozen and pushed
before `sealed` was read.

The arm is the one of the [first
attempt](#agentbench-w11-the-final-pair-on-the-open-sets--2026-12-25): two
networks in one file, a transducer and a Granite specialist, with SmolLM2-135M,
a four-gram, a spelling list and catalogue names. Its files have 995,765,359
bytes together. Both systems ran natively on one M5 Ultra.

### Why there was a second attempt

The first attempt failed two open gates, `controls` and `latency`, so `sealed`
stayed closed. Both faults were then repaired. At 16:49 the owner ruled that the
repair of the text stages lands on `main` and that the confirmation is repeated.

- **The app's text stages.** They had turned a spoken "dot" in prose into a full
  stop. Now the words for symbols stay words in prose, and repeated digits and
  letters are kept. Both systems go through the repaired stages. On `syntax` the
  forbidden forms fall from 23 to 0 for each of them.
- **The engine.** The new one is [faster and writes the same
  texts](#agentbench-w11-a-faster-native-engine-with-the-same-texts--2026-12-25).

The networks, the weights, the gate code and all limits stayed as they were.
Before the text stages, none of the pair's 4,395 open texts differs from the
first attempt. **So the open gates below only show that the two repairs work.**
They were made because of these failures, and the same recordings then tested
them.

### The open gates

| Gate | Pair | Limit | Holds |
|---|---:|---:|---|
| Words on made sounds, agreed / other kinds | 0 / 3 | 6 / 11 | yes |
| New text on the noise set | 0 | 0 | yes |
| Cohorts with more exact misses than shipping Granite | 0 of 8 | 0 | yes |
| New forbidden forms, `controls` / `syntax` | 0 / 0 | 0 / 0 | yes, before **0 / 1** |
| Warm latency, p95 | 22.27 ms | 24.18 ms | yes, before **25.18 ms** |
| Size | 995,765,359 bytes | 1,000,000,000 | yes |
| December, original references, above shipping | −0.10 points | +0.10 | yes |
| December, corrected references, above shipping | −0.63 points | +0.10 | yes |
| Passages of real lost words | 1 | not clearly more than 2 | yes |

| Latency, 517 clips | p50 | p95 | p95 by round |
|---|---:|---:|---:|
| Pair | 16.74 ms | 22.27 ms | 22.58, 22.25, 21.98 |
| Shipping Granite | 19.87 ms | 21.98 ms | 22.26, 21.87, 21.84 |
| Pair, 300 ms of rest before each clip | 37.86 ms | 58.57 ms | |
| Shipping Granite, the same | 41.44 ms | 58.94 ms | |

At p95 the pair takes 1.01 times as long, and 1.1 is allowed; before it was
1.15. Decode and text stages count. The passes with rests are reported only.

**The judges' count.** Six fresh judges read 57 cases without knowing the
systems, three with each version of the instructions. With the sharper version,
which decides, the pair loses 1 passage and shipping Granite 2. With the first
version it is 2 against 4. In each group of three, all agreed on 56 cases. The
pair had to lose "not clearly more"; "no more" would have held as well. These
cases were known from 24 December, so the count is no new test.

### VoiceCodeBench

| `sealed`, 209 recordings | Pair | Shipping Granite | Limit | Holds |
|---|---:|---:|---|---|
| Word errors | **2.07%** (1.39 to 3.24) | 9.59% (8.92 to 10.36) | at most 5.00% | yes |
| Word edits | 534 | 2,470 | at most 60% of shipping | yes, 22% |
| Values of 1,042 | **972**, 93.3% | 685, 65.7% | 10 points above shipping | yes, +27.5 |
| Complete recordings | 153 | 22 | | |

| All 300 recordings | Pair | Shipping Granite | Best on the leaderboard |
|---|---:|---:|---:|
| Word errors | **2.15%** (1.62 to 2.98) | 9.88% | 3.10% |
| Values of 1,482 | **1,382** | 976 | 1,337 |
| Complete recordings | 216 | 38 | |

- **The earlier arms** did not reach both values. The best one, the fused mean
  of [W10](#agentbench-w10-mean-of-five-runs--2026-12-20), made 3.04% with 1,292
  values.
- **This is our own count, not an official score.** Our copy of the scoring
  gives the word errors of the published runs exactly. Its count of values is an
  estimate and reads slightly low.
- **91 of the 300 recordings helped to choose the pair.** On them it makes
  2.32%, so `sealed` is not worse. On `sealed` alone the interval reaches 3.24%,
  which is above the published 3.10% for all 300.
- **After the app's text stages** the pair keeps 968 values on `sealed` and
  shipping Granite 683. The pair's word errors rise to 4.21%, because the
  leaderboard expects every spoken word, and the stages write marks for some
  words and remove repeats.
- **`sealed` was opened in W6, W8, W9 and W10 for other weights.** None of those
  is in this pair, but its Granite network follows the recipe of W8.

### The independent test of general speech

Six of the nine corpora are replaced by 3,569 other recordings and chunks that
no research arm of W6 to W11 had read. The mean of the nine decides. Shipping
Granite had read the VoxPopuli and Earnings22 part once, in November.

| Word errors | Pair | Shipping Granite | Difference (95%) | Earlier rows, pair / shipping |
|---|---:|---:|---|---:|
| **Mean of nine, goal below 5.00%** | **5.15%** (4.55 to 5.78) | 5.66% (4.80 to 6.66) | −0.51 (−1.04 to +0.01) | 4.64% / 5.27% |
| Mean of the six new ones | 4.55% | 5.10% | −0.55 (−1.35 to +0.20) | |
| LibriSpeech clean | 1.65% | 1.28% | **+0.37** (+0.13 to +0.62) | 1.13% / 0.91% |
| LibriSpeech other | 2.82% | 2.54% | +0.28 (−0.04 to +0.54) | 2.49% / 2.58% |
| AMI | 9.94% | 9.06% | **+0.88** (+0.09 to +1.55) | 7.15% / 6.29% |
| FLEURS | 4.11% | 4.74% | −0.63 (−1.13 to −0.14) | 3.74% / 4.42% |
| VoxPopuli | 2.60% | 4.50% | −1.90 (−2.33 to −1.49) | 2.63% / 4.20% |
| Earnings22, three calls | 6.16% | 8.46% | −2.30 (−7.25 to +2.26) | 5.52% / 8.64% |

**The test is missed, and the general goal is not confirmed.** The 4.64% of the
first attempt came from recordings that had been read many times. The new ones
are harder for both systems: the mean rises by 0.51 points for the pair and by
0.39 for shipping Granite. AMI alone accounts for 0.31 of each. That explains
part of the miss and does not change it.

### Expected and found

The numbers were written at 16:50, before the second attempt was read.

| Measure | Expected | Range | Found | In the range |
|---|---:|---|---:|---|
| Latency, p95 against shipping Granite | 1.03 | 0.98 to 1.08 | 1.01 | yes |
| New forbidden forms | 0 | | 0 | yes |
| `sealed`, word errors | 2.3% | 2.0 to 2.7 | 2.07% | yes |
| `sealed`, values | 952 | 935 to 968 | 972 | no, better |
| All 300, word errors and values | 2.3%, 1,362 | | 2.15%, 1,382 | |
| Independent test, mean of nine | 4.8% | 4.5 to 5.1 | 5.15% | **no, worse** |
| Pair minus shipping on the six new corpora | −0.3 | −0.7 to +0.1 | −0.55 | yes |

### What can be claimed

- **Shown:** on VoiceCodeBench one download of 996 MB with two networks makes
  about a fifth of shipping Granite's word errors and recovers 27.5 points more
  of the values on `sealed`. On clips of about 5 seconds the warm speed is almost
  the same. At [50 seconds](#timing-without-the-matrix-unit--2026-12-25) an
  earlier engine of the pair took 2.4 times shipping Granite's median. By our own
  count the pair is better than every run on the Open ASR Leaderboard on both
  measures. On 28 December the leaderboard had 71 runs, and none of the six new
  ones changed the best values.
- **Not shown: the best published result.** This section claimed it until 28
  December, and that was wrong. In a study of 28 August the benchmark's publisher
  reports 1,405 values and 237 complete recordings on the same 300 for a
  [fine-tuned Inkling](https://besimple.ai/blogs/inkling-post-training). That
  model has [975 billion
  parameters](https://thinkingmachines.ai/news/introducing-inkling/) and learned
  from 100 hours of speech in the style of the benchmark. Another judge counted
  its values. Its 1.61% word errors leave the values out, so they cannot be
  compared with 2.15%.
- **Not shown: below 5% on general speech.** The independent test missed it.
- **Not shown: below 5% on jargon.** That goal also asks for the mean of the
  eight technical cohorts, which is 5.42% as before. Read a second time, it is
  no independent result.
- **Not shown: a lead over shipping Granite on general speech.** Both intervals
  on the new recordings include zero. On AMI and clean LibriSpeech the pair is
  worse.
- **The gate for product work fails**, as in the first attempt: on December the
  gain is below 0.5 points, and 20 passages of two or more words are newly left
  out. The shipping model stays.
- **One reported check fails as well.** Granite and the language models choose
  among the transducer's wordings. That should cost no exact term on any cohort
  against the transducer alone. On `reserve`, with 15 recordings, the pair
  misses 10 terms and the transducer alone 8. On the other seven cohorts it
  misses the same number or fewer. The check is no gate.

**`sealed`, the independent recordings and the eight cohorts are now spent** for
this arm and for any arm that is changed because of these numbers. A new jargon
test from other voices is being prepared.

The intervals for VoiceCodeBench redraw single recordings, though 85 people
speak the 300. [Redrawing speakers](#agentbench-w13-controls-for-the-developer-result--2026-12-30)
widens them. Those of the independent test redraw speakers, sentences, speeches
and calls.

## AgentBench W12: choosing among the pair's alternatives — 2026-12-30

**Neither a larger code model nor another recognizer's vote earns another
round.** The [record](../benchmarks/results/20261230-agentbench-w12-selection.json)
uses open recordings only. Nothing here changes the [app's recognizer](../README.md#model-and-network-contract).

The [W11 pair](../research/prereg/agentbench-w11.md) leaves 1,526 choices open
on 91 developer recordings. A diagnostic gave each choice the change in errors
it makes alone, then applied the best choices together and scored the complete
texts. It left **140 word edits and 18 missed values**, against 260 and 32 in
the replay. Of eight missed URLs, one remained. The diagnostic uses the answers.
It is neither a recognizer nor a bound on combinations of changes.

| Open readings | Developer edits | Values of 440 | Complete of 91 | December, original nine | Eight without VoxPopuli | Exact terms missed of 96 |
|---|---:|---:|---:|---:|---:|---:|
| W11 native | 257 | 410 | 63 | 5.46% | 5.35% | 42 |
| Replay, the comparison | 260 | 408 | 62 | 5.46% | 5.35% | 43 |
| Half the language score from a code model | 255 | 408 | 62 | 5.43% | 5.32% | 37 |
| All of it, diagnostic | 255 | 409 | 61 | 5.40% | 5.30% | 36 |
| Cohere's vote | 263 | 405 | 61 | 5.39% | 5.24% | |
| Half and the vote together, diagnostic | 253 | 407 | 60 | 5.33% | 5.20% | |

- The replay has the same choices for every arm. Its texts differ from native
  on nine developer recordings, six December recordings and one technical
  sentence. It does not cut long developer recordings as the native engine does.
- [Qwen2.5-Coder-1.5B](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B/tree/df3ce67c0e24480f20468b6ef2894622d69eb73b)
  scored the rendered alternatives through 64 following tokens, like SmolLM2.
  Half its weight saved six exact terms (95% interval 2 to 11), but these
  sentences have one voice. It saved five developer edits (−3 to 13).
- [Cohere Transcribe 2](https://huggingface.co/CohereLabs/cohere-transcribe-2.0)
  gave up to three nats for agreement, by the earlier joint teacher's rule.
  It lowered errors on the eight by 0.111 points (0.020 to 0.200), but lost
  three developer values. No matching technical reading was used.
- **Decision fixed before scoring:** lose no values. Either save 15 units of
  developer cost (edits plus three per miss) with at most 0.05 points lost on
  the eight, or gain 0.12 points there at a cost of at most five units. Only
  half and the vote separately could pass. Intervals redraw speakers or
  clusters within each corpus 4,000 times. Both additions exceed the size limit.

### External comparison and registration

The [public bucket](https://huggingface.co/buckets/hf-audio/asr_leaderboard_h200)
now has 76 VoiceCodeBench summaries. Neither best figure changed: 3.10% and
1,337 values. The [Inkling study](https://besimple.ai/blogs/inkling-post-training)
reports 1,405 and 237 complete recordings, with another judge. Its word error
rate omits the values. The W11 estimate on all 300 is not an official score.

**Before recognition**, a separate test of conversational Indian English was
registered: the entire [Voice Arena Monsoon public en-IN partition](https://huggingface.co/datasets/VoiceArena/MonsoonASR-Open-ASR-leaderboard-en-IN/tree/bc1da7b42ef6e2853123c97bf6d22067e4802d11)
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). The four files
hold 2,102 clips of 1,444 speakers, 5.62 hours. SoXR HQ resampled the mono PCM
from 44.1 to 16 kHz. No audio digest matches the W11 inventory. One whole text
matches a training text and stays. The W12 exclusion list supplements W11's
index. Do not train on this source.

Read shipping Granite and the W11 pair once, and at most one new pair if its
pilot and the W11 native conditions pass. The continuation takes precedence
over the calibration. Pool normalized word errors by the leaderboard rule.
Redraw speakers 10,000 times. A gain needs the upper 95% limit for the paired
difference below zero. A clear lead over the best published 2.73% needs at
most 2.457% and an upper limit below 2.73%. This tests transfer, not the
nine-corpus or jargon goal.

## AgentBench W12: faster transducer training on CUDA — 2026-12-30

**A training step took 9.25% less time on a GeForce RTX 2070 SUPER.** The
first pass over the joint network ran 1.82 times as fast. This is a
[training measurement](../benchmarks/results/20261230-agentbench-w12-training.json),
not a change to the [app](../README.md#model-and-network-contract) or evidence
of lower word error rates.

The first pass scores 696,881 combinations of audio frame and label history
in eight batches. Only 12,306 carry enough probability to enter the gradient
pass. The new calculation rounds the inputs of the first matrix products to
16 bits, keeps their sums and the normalization in 32 bits and scores the
retained nodes again in 32 bits. Their expected counts weight the change in
log probability to correct the loss. This costs no third pass. The counts
and the gradient are still approximations.

| Sum of batch medians in seconds | Original | Layout change only | Mixed precision |
|---|---:|---:|---:|
| First pass, eight batches | 1.199 | 1.036 | 0.658 |
| Training step, four batches | 2.838 | 2.749 | 2.575 |

The layout change folds in the bias and separates label and duration
products. The first pass has nine timed rounds, the step four, with rotating
order. Steps use cached lower blocks and include backward propagation,
clipping and AdamW at zero learning rate. Peak allocation was 6.45 GB for
all three. A full training run was not timed.

The largest relative loss difference was below 0.00000013, the lowest
gradient cosine above 0.99999 and the largest relative norm difference below
0.000055. The checks include repeated labels, an empty target and a wide
range of input values. Two batches also compare every trained tensor.
An overflowing input was refused. The fixed thresholds were 1.5 times the
first-pass speed, 5% less time per step, loss error below 0.0001, cosine at
least 0.9999 and norm error below 0.001.

The timing is for the research prototype. The reusable
[loss](../bench/agentbench/tdt_loss.py) and [posterior kernel](../bench/agentbench/tdt_posterior.cpp)
are checked against an enumeration of all legal paths on tiny inputs:

```sh
cd bench
uv --no-config run --with torch==2.11.0 pytest -q tests/test_agentbench_tdt_loss.py
```

**A separate M5 Ultra test missed its speed target.** Keeping the upper
blocks' activations instead of recomputing them gave a median time ratio of
0.893 on eight paired batches. The limit was 0.85. Ratios ranged from 0.36
to 3.15. This measures the forward and backward passes and clipping, not the
optimizer. The Mac trainer keeps recomputation.

## AgentBench W12: transfer to new speakers and three stopped trials — 2026-12-30

**The W11 pair makes 3.40% word errors on Voice Arena Monsoon, down from
4.46% for shipping Granite. It misses the public leader's 2.73%.** None of
the new trials earned a place in this comparison. The
[record](../benchmarks/results/20261230-agentbench-w12-transfer.json) holds
the decisions and the digests. Nothing changes in the [app](../README.md#model-and-network-contract).

### Monsoon en-IN

Both systems read all [2,102 registered clips](#external-comparison-and-registration)
once. They had the same 48,869 reference words. Only the raw output counts.

| Recognizer | Replacements | Dropped words | Added words | Word errors (95%) |
|---|---:|---:|---:|---:|
| Shipping Granite | 1,123 | 772 | 285 | 4.46% (4.23 to 4.69) |
| W11 pair | 920 | 382 | 360 | 3.40% (3.21 to 3.59) |

The pair saves 518 errors, 1.06 percentage points (0.89 to 1.23),
redrawing the 1,444 speakers together on both sides. The improvement on
these speakers passes. The separate target of at most 2.457% fails.
The [public result](https://huggingface.co/buckets/hf-audio/asr_leaderboard_h200)
is for AISpeech ASR Pro, not a paired comparison. Our count is local.
No prior recording matched by digest. The speakers may still occur in
pretraining. This measures conversation in Indian English, not jargon or the
original nine-corpus goal. This partition is now used.

### More training for the transducer

The transducer took one pass over 2,000 AMI headset clips, 1,000 LibriSpeech
clips and 2,400 clips of earlier training material including 160 without
speech. Human words replaced the model's own labels on meetings and reading.
The pair took 75% of the weight change after 708 steps on the M5 Ultra.
Both transducers in this comparison used eight bits, not the five of the
registered pair.

| Open comparison | Start | After training | Required |
|---|---:|---:|---|
| Meetings, first search, dropped words | 217 | 196 | At least 10% fewer |
| Meetings, pair, word errors | 6.62% | 6.45% | Interval below zero for the change |
| Audiobook errors, held and December | 238 | 246 | No increase |
| December mean of nine, original | 5.471% | 5.469% | At least 0.10 points lower |
| Developer values of 440 | 411 | 406 | At most two lost |
| Developer edits plus three per miss | 341 | 369 | At most 12 more |

The 400 meetings clips and 300 audiobook clips were held out of this
training pass. They are selected training-partition clips, not another
independent draw. The meeting change spans −0.43 to +0.27 points at 95%.
Both arms left 200 quiet clips blank. There was no second setting or seed.

### Better choices and spelling

- **A fitted choice among the same alternatives fails.** Thirty coefficients
  adjust the scores by text shape and the strength of the models' votes.
  They learned from 6,860 places on 4,959 separate training clips, not from
  VoiceCodeBench. Against the replay, developer edits rise from 260 to 279,
  values fall from 408 to 407 and December rises from 5.46% to 5.54%.
- **Writing alone recovers too few names.** A rule learned from training
  captions and the software catalogue changes case, spacing and hyphens
  after rendering. On 4,402 initialisms and catalogue names in `held-f` it
  raises exact recall from 81.42% to 83.03%. The gain is 1.61 points
  (0.96 to 2.36), below the required 2.5. Developer values after rendering
  fall from 411 to 409. Two errors in the measurement code required reading
  stored texts again with the same rule.
- Of the original 818 misses, 250 differ only in writing and 21 in how a
  number or mark is written. In 464 of the other 547, neither recognizer's
  own best reading has the name. The references are captions, not checked
  transcripts.

The record also checks the reusable CUDA loss against the timed prototype
on one 70,992-node batch. Both kept 1,332 nodes. Their relative loss
difference was below 0.00000002. This is a numerical check, not another timing.

## AgentBench W12: lower precision for gradients only — 2026-12-30

**The two CUDA changes together cut training-step time by 20.1% against the
original trainer on four more batches.** This [second measurement](../benchmarks/results/20261230-agentbench-w12-gradient.json)
compares all three ways on the same batches. It does not multiply speedups
from different studies. Nothing changes in the [app](../README.md#model-and-network-contract).

| Sum of four batch medians | Seconds | Time saved against original |
|---|---:|---:|
| Original trainer | 3.298 | |
| Mixed joint loss | 2.968 | 10.0% |
| Mixed joint loss and feed-forward gradients | 2.634 | 20.1% |

In the 12 trained encoder blocks the second change uses 16-bit inputs to
the two backward matrix products of each of 48 feed-forward projections.
The sums, stored weights and forward pass stay in 32 bits. Scaling the
incoming gradient by 1,024 before rounding protects small values. Clipping
with `error_if_nonfinite=True` must reject overflow before the update.
The optional `GradientLinear` in [tdt_loss.py](../bench/agentbench/tdt_loss.py)
takes an existing bias-free projection and shares its weight.

The second change saved another 11.24% against the mixed loss alone, over
the required 10%. The two gave identical forward losses. Against the
original trainer, relative loss errors were below 0.00000009, gradient
cosines above 0.99999 and relative norm errors below 0.00005. Peak allocation
stayed at 6.43 GB. All fixed limits held.

The four batches follow the eight of the first measurement in the same
training order. Each has 70,000 to 105,000 nodes. The first launch stopped
before measurement because it expected a bias. The measurement used the
actual bias-free layers. On one batch the reusable implementation also
passed the checks on all trained tensors. As before, the optimizer's rate
was zero. Only training a model can show what happens after many updates.

## AgentBench W12: when a further reader cannot supply the words — 2026-12-30

**Fourteen of 32 missing values did not occur in any of the readings
checked.** The [diagnostic](../benchmarks/results/20261230-agentbench-w12-choices.json)
uses the open developer replay, not an independent test and not the
[app's output](../README.md#model-and-network-contract).

| What the diagnostic can use | Additional values found |
|---|---:|
| One changed place in the selected text | 13 |
| Two neighbouring places or the earlier hindsight reading | 1 |
| The separate Granite and Cohere readings | 3 |
| The native pair or its first search | 1 |

This credits each value wherever found, even in incompatible readings.
It is not a score anyone could obtain by that rule. The two other
recognizers had to add five values to justify expanding the proposals.
They added three. Of the 14 still missing, five were postal or email
addresses, three were commands and four were product or reference codes.
Other combinations were not searched.

**Scoring the audio directly did not pass either.** On the CUDA host,
[Cohere Transcribe 2](https://huggingface.co/CohereLabs/cohere-transcribe-2.0/tree/e7a14c47621a0b2f905fe22e42f601ac0e218201)
scored the same alternatives with the audio. The comparison added 0.6
times the log probability change to the choice of words, not of casing.
It summed probabilities of distinct spoken and written forms, including
the form in the model's own writing.

All 91 developer recordings exceed 35 seconds. The scorer could not
reliably place words across chunk boundaries. It scored only 705 of
3,690 alternatives. The fixed minimum was 75%, so **there is no developer
result**. Before scoring, a separate rule covered this case.

- On the 96 technical sentences, misses fell from 43 to 41 and word edits
  from 66 to 61. The cost did not rise, as required.
- On 360 general clips, 40 per corpus spread over four length groups, the
  mean without VoxPopuli had to fall by 0.10 points. It rose from 5.416%
  to 5.423% (change −0.19 to +0.29 points at 95%). The mean of all nine
  rose from 5.529% to 5.548%. No remaining clips were read.

The next comparison needs more than a vote among the present readings.
The [published training study](https://besimple.ai/blogs/inkling-post-training)
used 100 hours of targeted human speech and a separate replay set. Its
training data is not part of the public benchmark. VoiceCodeBench stays
test-only.

## AgentBench W12: 48 updates with each CUDA trainer — 2026-12-30

**The two changes together saved 19.8% of the update time at a nonzero
learning rate.** The [paired run](../benchmarks/results/20261230-agentbench-w12-updates.json)
starts each trainer from the same transducer weights. Unlike the
[fixed-weight measurement](#agentbench-w12-lower-precision-for-gradients-only--2026-12-30),
the two copies can now move apart.

| Same 48 training batches | Original | Mixed loss and gradients |
|---|---:|---:|
| Update time, seconds | 37.21 | 29.83 |
| Loss on eight separate batches, before | 797.082 | 797.082 |
| Loss on those batches, after | 494.840 | 494.772 |

The trainers took turns going first in blocks of eight steps, with fresh
AdamW states, a peak rate of 0.00001 and clipping at one. Both read the same
382 training clips. The clocks exclude switching trainers and loading the
weights and optimizer states. The original full-precision loss measures both
endpoints on 63 other clips. These are training-partition clips, not an
independent speech test.

The cumulative training losses differ by 0.004% and the endpoint losses by
0.014%, below the 1% limits. The cosine of the two weight changes is 0.999976,
above the required 0.99. This does not show equal accuracy or stability over
an epoch. Neither copy is a candidate for the [app](../README.md#model-and-network-contract).

## AgentBench W12: process long dictations before the stop — 2026-12-30

**For seven recordings of eight minutes or more, the median wait after
the end fell from 1,750 ms to 174 ms.** The
[replay](../benchmarks/results/20261230-agentbench-w12-stream.json) made
exactly the same cuts and texts. It took more work overall. The
[app](../README.md#model-and-network-contract) has not changed.

The W11 pair cuts a long recording at a sentence end or a quiet pause
between 45 and 90 seconds, leaving at least 22.5 seconds for the last
piece. Once the unprocessed sound reaches 112.5 seconds, more sound cannot
move the first cut. The [research scheduler](../bench/agentbench/tdt_stream/stream.h)
then reads that piece. At the stop it reads the rest and renders the whole
text once. An earlier start at 90 seconds changed cuts or texts in 60 of
76 long cases in the CPU check.

| Length | Recordings | Median wait, all work after stop | Median wait, early work | Slowest wait, early work |
|---|---:|---:|---:|---:|
| Up to 90 s | 76 | 106 ms | 105 ms | 208 ms |
| 90 to 112.5 s | 8 | 298 ms | 286 ms | 340 ms |
| 112.5 to 480 s | 32 | 669 ms | 169 ms | 343 ms |
| At least 480 s | 7 | 1,750 ms | 174 ms | 281 ms |

No work moved earlier on the 84 shortest recordings. On the seven longest,
the ratio of medians was 10.06, against a minimum of three, and the early
median stayed below one second. **Total active wall time rose 30%** there.
CPU time rose 52% and the sum of GPU pass times rose 9%. GPU passes can
overlap. These are not energy measurements.

The M5 Ultra replay used public dictations in 100 ms blocks, 87 original
recordings and 36 joined ones. Every recording over three minutes was
joined. The two schedules ran in turn with 300 ms of rest before a unit of
work. The reported wait places the measured work on the recording clock,
including any unfinished early work. Each long recording counts once by
its median over three rounds. The other lengths have one round.

Separately, a 604.7-second file ran at real speed. After eight early
pieces, the last 104.6 seconds needed another cut and two readings.
The wait was 270 ms. All 289 comparisons against the frozen offline reader
matched, including both networks' readings, the silence decision, final
texts and cut positions. No microphone, playback or app text stages were
involved.

## AgentBench W12: a matched test of generated codes — 2026-12-30

**Can training on new combinations of recorded speech improve exact
recognition on other people?** The
[design](../benchmarks/results/20261230-agentbench-w12-remix-design.json)
fixes one method and a decision before training. It is not a change to
the [app](../README.md#model-and-network-contract).

The source is the English training part of [EVI](https://github.com/PolyAI-LDN/evi-paper),
[Spithourakis and others, 2022](https://arxiv.org/abs/2204.13496),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Use postcode
turns with evidence for the prompted value, an aligned boundary between
groups and a quiet join. Exchange the last groups between training callers.
The control joins each first group back to its own last group, with the
same treatment of the join. Both arms use the same material equally often.
There is no voice cloning or training on evaluation audio.

The trial requires at least 96 suitable turns from 70 caller groups.
Train the same transducer for one pass with the same replay and order in
each arm. Read only the point 75% of the way from the start to each result.
Compare all three at eight bits with the same judges.

**Only human speech can justify scaling.** Count 336 postcodes from other
callers and 138 randomized strings from 69 people. Require at least five
more exact strings than both the starting pair and the control, with both
paired 95% intervals above zero and neither source worse than the start.
The developer, general, technical and silence limits in the design must
also hold. A miss ends this method. The clips are open evaluation material,
not independent proof of a leaderboard result.

### Result: no gain over the matched control

**Do not scale the method.** On real speech the new combinations got
one more string right than the start, but one fewer than the control.
Both trained pairs also lost four developer values. The [full
record](../benchmarks/results/20261230-agentbench-w12-remix.json) includes
every failed condition.

| Human recordings | Starting pair | Original groups joined back | New combinations |
|---|---:|---:|---:|
| Postcodes of 336 | 323 | 325 | 325 |
| Random numbers of 69 | 63 | 63 | 63 |
| Random spellings of 69 | 50 | 50 | 49 |
| **All exact strings of 474** | **436** | **438** | **437** |
| Developer values of 440 | 411 | 407 | 407 |
| Developer word edits | 254 | 254 | 256 |
| December mean of nine, original | 5.471% | 5.451% | 5.472% |
| Exact terms missed of 96 | 43 | 42 | 42 |

The 95% interval for the gain in strings is −2.05 to +4.20 against
the start and −4.25 to +2.04 against the control. The 10,000 paired
redraws kept each of 180 callers together and both readings of each of
69 randomized responses together. No new text appeared on 567 made
sounds. The eight-bit start here is not the five-bit W11 candidate.

**What changed.** Of 1,364 available training turns, 430 met the
alignment and audio rules. We used 320 from 297 callers. A 10 ms fade
on each side of a pause preceded both kinds of join. Four permutations
gave 1,280 distinct new strings. The control used each of 320 recordings
four times. Every block appeared equally often on both sides. Each arm
had 2.854 hours of this speech, 11,480 target pieces, the same 640 replay
clips and 272 training steps. Only the new combinations change voice
within a recording. More distinct strings and the voice change are not
separated by this comparison.

**Limits.** The publisher's recognition alternatives, the training label
and a separate CTC reading agreed on each donor. Three turns matched a
different card from the listed one, identified from other responses in
the call. The test postcodes also rely on the publisher's recognition
alternatives. Nobody checked the labels by ear. A draft timing filter
allowed 400 ms from the last word onset to the pause. The generator
fixed this at 800 ms from measured word durations before synthesis.
No scoring limit changed.

## AgentBench W13: a third recognizer breaks the tie — 2026-12-30

**On 7,784 unread recordings a vote of three recognizers makes 0.28 points fewer
word errors than the W11 pair (−0.36 to −0.19). It does not beat shipping Granite
there.** The [protocol](../research/prereg/agentbench-w13.md) was pushed before
any system here had read a recording. All numbers are in the
[evidence](../benchmarks/results/20261230-agentbench-w13-third-reader.json).
Nothing changes in the [app](../README.md#model-and-network-contract).

The W11 pair lets Granite judge the transducer's wordings, but Granite's own
words are lost where the transducer never proposed them. Now
[Cohere Transcribe 2 nano](https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano)
reads too. Where Granite and nano have the same other words, they overrule the
pair. The [rule](../bench/agentbench/third_vote.py) has no parameter. Text with
spoken structure stays with the pair.

| Word errors, original references | Pair | With the vote | Change (95%) | Shipping Granite |
|---|---:|---:|---|---:|
| LibriSpeech clean | 1.51% | 1.39% | −0.11 (−0.20 to −0.04) | 1.40% |
| LibriSpeech other | 2.80% | 2.64% | −0.16 (−0.25 to −0.08) | 2.33% |
| AMI, headsets | 10.42% | 9.48% | −0.94 (−1.33 to −0.61) | 8.88% |
| Earnings22, three calls | 8.63% | 8.37% | −0.26 (−0.38 to 0.00) | 9.06% |
| VoxPopuli | 6.55% | 6.48% | −0.07 (−0.18 to +0.04) | 5.91% |
| FLEURS | 3.42% | 3.32% | −0.11 (−0.41 to +0.20) | 4.47% |
| **Mean of six** | **5.56%** | **5.28%** | **−0.28 (−0.36 to −0.19)** | 5.34% |
| Mean of five without VoxPopuli | 5.36% | 5.04% | −0.32 (−0.42 to −0.22) | 5.23% |

| Gate | Found | Holds |
|---|---|---|
| Primary: at most −0.10 against the pair, interval below zero | −0.28 (−0.36 to −0.19) | yes |
| Second: against shipping Granite on five corpora, interval below zero | −0.19 (−0.36 to +0.01) | **no** |
| Third: no more passages of two or more words dropped than restored | 19 against 116 | yes |

The expected change was −0.28. The vote changes 823 clips: 527 get better and
167 worse. It is also better than each reader alone: 0.51 points below nano
(0.36 to 0.69) and 0.41 below the pair's own Granite (0.21 to 0.58).

**The pair itself is worse than shipping Granite here**, by 0.21 points (0.06
to 0.39). In the meetings it drops 1,884 of 41,943 words, shipping Granite 1,185.

**Against public runs on the same clips**, with one normalizer:

| | Public runs | Pair | With the vote | Shipping Granite, local |
|---|---:|---:|---:|---:|
| Five corpora, no FLEURS | 50 | 7th | 5th | 3rd |
| LibriSpeech and AMI | 100 | 13th | 8th | 6th |
| AMI alone | 133 | 30th | 19th | 13th |

On the open December clips these places had been 5th and 2nd over five corpora.
The selection of the pair on those clips explains such a difference.

- **Developer requests do not change.** All 91 open ones hold spoken structure.
- **Cost.** The third reader adds 456 million parameters. The rule needs it only
  where Granite's own words differ from the pair's text, on 27% of the December
  clips. In the [December screen](#larger-recognizer-screen--2026-12-12) it took
  40 ms at the median. No native version of the vote exists.
- **How the rule was found.** Seven public readers were tried in three forms of
  the vote on open data, and exact scores in twelve settings. The held-out clips
  among that data are weak evidence, because Granite's makers trained on the same
  partitions.
- **After the test**, a vote of the pair, its Granite, shipping Granite and nano
  read the opened half at 5.17%. This was tried after the result was known. The
  LibriSpeech and AMI clips of the other half then served a [second
  test](#agentbench-w13-how-far-voting-goes--2026-12-30); its 1,715 clips of the
  other three corpora stay closed.
- **A fault to know:** torch 2.11.0 wrote wrong tokens on Metal with its fast
  attention when no clip of a batch needed padding, in 14 of 24 rows. The program
  uses plain attention and scores every reading again without a cache.

## AgentBench W13: the earliest moment at which a cut is certain — 2026-12-30

**A cut in a long dictation can be proved final up to 22.5 seconds earlier than
W12 made it. On the 16 recordings where that matters most, the median wait after
the end fell from 289 ms to 102 ms, with the same texts.** All numbers are in the
[evidence](../benchmarks/results/20261230-agentbench-w13-earliest-cut.json). The
[app](../README.md#model-and-network-contract) has not changed.

[W12](#agentbench-w12-process-long-dictations-before-the-stop--2026-12-30) waits
until 112.5 seconds of a piece have arrived, because then no more sound can move
its cut. But the frozen reader sees a later stop only through the end of its
search range, in steps of 10 ms. So 90 seconds after the start at most 2,251 cuts
are possible, and all can be computed at once. The cut is final from the point
where all later stops give the same one. One sample earlier, some stop would
still give another cut. So no rule that never takes a cut back can be earlier.

| | Cuts | Median moment | Mean |
|---|---:|---:|---:|
| W12, fixed | 203 | 112.5 s | 112.5 s |
| Certain by the pauses alone | 203 | 90.2 s | 96.4 s |
| Certain with the real sentence ends, for the cuts at one | 153 | 90.0 s | 95.1 s |

- **Proof by exhaustion.** Every one of 229,600 stops on short pieces, every
  step at real size, and all 203 stored cuts on 123 recordings: no difference,
  and no certificate that could be earlier. One certificate takes 0.25 ms.
- **On the GPU**, 16 recordings were read three times in both ways. These are
  all recordings whose last cut W12 makes after the stop. The new wait was 0.35
  of the old at the median, at best 0.30 and at worst 0.77. All 96 texts and cuts
  match the frozen reader.
- The last cut of 14 of the 16 was certain before the stop. The predictions for
  the sentence ends were written down first, and all held.
- **Cost.** All work together took 19% more wall time and 31% more processor
  time than W12's way on these recordings.
- The 16 were chosen because W12 is late there, so their ratio is no mean gain.
  Nine are natural dictations and seven are joined clips. Of all 203 cuts, 191
  lie in joined recordings. The earlier cut improves no word.

## AgentBench W13: controls for the developer result — 2026-12-30

**The pair misses 30 of the 440 open developer values, and 11 of these are in no
one of 79 public runs.** This section holds checks that a reader of the W11 result
should ask for. They use open recordings only. All numbers are in the
[evidence](../benchmarks/results/20261230-agentbench-w13-controls.json). None
concerns the [app](../README.md#model-and-network-contract).

**Local choice against a list of whole texts.** Ordinary rescoring takes the N best
texts of the first search and scores each one completely: Granite's CTC sum over the
recording and the language model on the written text. With the same networks and
weights it needs very long lists for these requests. The
[scores](../benchmarks/results/20261230-agentbench-w13-rescoring.json) come from a
replay without cuts and without families of wordings, under a plan written first.

| Whole texts scored for each recording | Developer edits | Values of 440 | Texts of 91 unlike the local choice | December |
|---|---:|---:|---:|---:|
| 1, no judge | 316 | 402 | 75 | 6.13% |
| 16 | 280 | 405 | 48 | 5.49% |
| 64 | 283 | 403 | 37 | 5.44% |
| 1,024 | 266 | 407 | 32 | |
| **Every place on its own** | **260** | **408** | | **5.46%** |

The local choice scores 41 alternatives for each developer recording. The search finds
17 places in one, 14 of them with a choice, and their wordings combine to two million
texts at the median. Short December clips have two such places, and a list of 64 does
as well there. Scoring the 64 best local combinations once more as whole texts changes
little: 256 edits and 407 values. The first version of this table, of the same day,
held sums of single-place scores and called them whole texts. That was wrong, though
its numbers differ by at most five edits.

**What no recognizer finds.** By the official judge, 12 of the 440 values are in
none of 61 judged public runs. The pair has one of them. All public runs together
hold 428 values, the best single one 389, the pair 410 by the local count. Of the
14 values that [no reading checked in W12](#agentbench-w12-when-a-further-reader-cannot-supply-the-words--2026-12-30)
had, five are in any public run and at most three in one run. A further public
reader was therefore not tried for developer speech. Nobody has listened to the
values that all systems miss.

**Speakers.** VoiceCodeBench has 85 speakers. On the open part, redrawing the 26
speakers instead of the 91 recordings moves the upper limit for word errors 1.17
times as far from the value. The same factor would put the upper limit for all
300 at about 3.12%, just above the published 3.10%. The lead in values does not
depend on this.

**How words are counted.** The pair makes 78% fewer errors than shipping Granite
on the open part, for all 26 speakers. Joining split words changes this by at
most 2 points. But half of the edits saved are the names of symbols, because
the script writes `dot` where Granite writes the mark. With the cheaper of the
two published forms for every value the pair makes 63% fewer errors (56 to 71).
Against the written text the raw pair is worse, 12.35% against 9.64%. After the
research renderer it is better, 2.44% against 5.94%. The counts of values accept
the spoken form too. In their exact written form the raw pair has only 49 of the
440 values and shipping Granite 113; after the research renderer 381 and 249.

**Two more ideas failed their frozen gates.**

- A panel of four large public recognizers with learned trust lowered December
  by 0.32 points (0.23 to 0.42), but missed one more synthetic term. A plain vote
  of the same readings gained 0.46.
- Invented decoy names were to set a safe threshold for catalogue names near what
  both networks heard. No threshold qualified: 70 real names won places against
  113 decoys, and none of the 70 had been said.

**What the benchmark is.** VoiceCodeBench is scripted workplace dictation in eight
domains. 55 of its 300 recordings are technical, and this record calls all of them
developer requests. On the 14 open technical ones the pair makes 2.05% word errors
and recovers 58 of 66 values, shipping Granite 12.92% and 31. The leaderboard scores
word errors against the script as spoken. The [benchmark's
paper](https://arxiv.org/abs/2608.28916) now accepts either form of each value; its
best word error rate, 4.3%, is another measure than the pair's 2.15%.

**Published numbers that this record had not named.** The [benchmark's
paper](https://arxiv.org/abs/2608.28916) gives 91.8% of the values and 68.7%
complete recordings for its best system. The pair has 93.25% and 72.0%, by our
own count and not by the same judge. Since 16 October the publisher ranks
systems on a [private set](https://besimple.ai/leaderboards/voice-code-bench).
So no result here is a place in the current standings.

## AgentBench W13: how far voting goes — 2026-12-30

**On 5,837 unread clips of LibriSpeech and AMI an equal vote of five recognizers
makes 2.70% word errors. The best of 100 public runs makes 3.04% on the same
clips. The W11 pair is not needed for this.** The
[protocol](../research/prereg/agentbench-w13-vote.md) was pushed before any
system here had read a recording. All numbers are in the
[evidence](../benchmarks/results/20261230-agentbench-w13-vote.json). Nothing
changes in the [app](../README.md#model-and-network-contract).

The [rule](../bench/agentbench/equal_vote.py) has no parameter: at a place of the
text the wording with the most readers wins, and a tie keeps the text. Five
readers are the pair, shipping Granite, and the published leaderboard texts of
Granite Speech 4.1 2B, Cohere Transcribe 03-2026 and MOSS Transcribe preview 2B.
Four small readers are shipping Granite, the pair, the pair's own Granite and
Cohere Transcribe 2 nano.

| Word errors, half B | LibriSpeech clean | LibriSpeech other | AMI, headsets | Mean | Place among 100 public runs |
|---|---:|---:|---:|---:|---:|
| **Five readers** | 1.11% | 2.20% | 4.78% | **2.70%** | 1st |
| Four small readers | 1.27% | 2.66% | 5.17% | 3.04% | level with the best |
| Best public run, Cohere Transcribe 03-2026 | 1.24% | 2.54% | 5.34% | 3.04% | |
| Shipping Granite | 1.26% | 2.78% | 5.43% | 3.16% | 4th |
| Pair with the [third reader](#agentbench-w13-a-third-recognizer-breaks-the-tie--2026-12-30) | 1.48% | 2.87% | 5.76% | 3.37% | 7th |
| Pair | 1.63% | 3.03% | 6.55% | 3.74% | 11th |

| Gate | Found (95%) | Holds |
|---|---|---|
| Five readers minus the best public run of half A, at most −0.15 | −0.34 (−0.44 to −0.25) | yes |
| Five readers below every public run on the three sets | 1st of 100 | yes |
| Five readers below every public run on AMI | 1st of 133, −0.35 (−0.52 to −0.22) | yes |
| Four small readers minus shipping Granite, below zero | −0.12 (−0.19 to −0.06) | yes |

- **The pair adds little.** The other four of the five alone make 2.75% here and
  were ahead by 0.04 points on half A. The pair is in the vote because the rule
  leaves text with spoken structure to it, all 91 open developer requests.
- **The pair alone is worse than shipping Granite on these corpora**, by 0.58
  points (0.43 to 0.74) here and 0.71 on half A. It drops words in meetings.
- **The third reader's gain repeats:** −0.36 points against the pair (−0.43 to
  −0.29).
- **Cost.** The five have about 8.5 billion parameters. Three of them were not run
  here: their texts come from the leaderboard. The four small ones have about 2.2
  billion and ran on this Mac. Neither vote is fast or small enough for the app.
- The members were chosen on half A and December. 352 of 495 sets of four voters
  around the pair would have beaten the best public run on half A.
- AMI has seven speakers in half B. The publishers may have trained on parts of
  these corpora. The leaderboard has not scored the votes.
- **No vote was tested against the goal of 5% for general speech.** On the goal's
  measure, nine corpora with corrected references, the open clips give the vote of
  three [4.42%](../benchmarks/results/20261230-agentbench-w13-general-goal.json),
  the four small ones 4.55%, the pair 4.64% and shipping Granite 5.27%. These clips
  helped to choose the systems. On W11's new recordings the pair was 0.51 points
  worse than on them, so a vote could land on either side of 5%. That test was to
  be read once, and it is spent.

### Which references to trust

**Against the original VoxPopuli text the vote of five would be first of 77
public runs. Against the corrected text of the same 312 clips it is 20th.** The
original text is an edited record of the speeches and 6.7% away from the
[corrected one](#agentbench-w11-corrected-references-for-general-speech--2026-12-22).

| 312 open VoxPopuli clips | Original references | Place | Corrected references | Place |
|---|---:|---:|---:|---:|
| Pair | 5.51% | 13th | 2.63% | 13th |
| Shipping Granite | 5.48% | 12th | 4.20% | 47th |
| Cohere Transcribe 2 nano | 6.41% | 32nd | 1.70% | 3rd |
| Vote of five | 4.81% | 1st | 3.17% | 20th |

The ten public runs that are best against the original text take places 26 to 45
against the corrected one. Voting strengthens what recognizers have learned from
such records. So the test of five readers left VoxPopuli out, and no lead against
these references is claimed. It also puts the first W13 test in another light:
there the pair was 0.21 points worse than shipping Granite over six corpora with
original references, but on corrected VoxPopuli text it makes 1.57 points fewer
errors (1.20 to 1.93).

## AgentBench W14: answer keys on trial — 2026-12-31

**The recognizers of a leaderboard order each other better than a flawed answer
key does. On an unread half of VoxPopuli the rank correlation with a human
correction is 0.92 for the mean distance to the other recognizers and −0.01 for
the official key.** 18 of 21 [gates](../research/prereg/agentbench-w14.md) that
were pushed first hold. The data are the public transcripts of 122 recognizers;
nothing here concerns the [app](../README.md#model-and-network-contract). All
numbers are in the [evidence](../benchmarks/results/20261231-agentbench-w14-keys.json)
and in a [table of every recognizer](../benchmarks/results/20261231-agentbench-w14-models.json).

"Crowd distance" is the mean word distance of a transcript to those of all other
single models, by the leaderboard's own scorer. It uses no key.

| Second half | Found | Holds |
|---|---|---|
| A1. 99 models below 5% on VoxPopuli: correlation with the corrected key, crowd minus official key | +0.94 (0.77 to 1.07) | yes |
| A2. 47 better models on Earnings22: the same against Rev's key, three new calls; six calls | +0.25; +0.34 (0.19 to 0.49) | yes |
| A3. 42 models: correlation with error rates on private recordings, crowd minus public key, mean of five sets | +0.11 (0.09 to 0.12), ahead on 4 of 5 | yes |
| B1. Places per 100 key words that 80% of the crowd contradicts with one voice, GigaSpeech and LibriSpeech clean | 2.18 and 0.48 | yes |
| B2. Words of the original VoxPopuli key that half of the crowd contradicts with one voice: wrong; share of wrong words found | 92%; 82% | yes |
| B3. Place by crowd distance of the original and of the corrected VoxPopuli key among 123 | 106 and 33 | yes |
| B4. Models that beat the human correction under the original VoxPopuli key | 54 of 122 | yes |
| C1, C4. Correlation of the original key with the human correction, 61 better models; the same predicted from the first half | −0.17; −0.18 | yes |
| C2. Writing the key's contradicted words against places gained under the key, median of six sets | 0.54 (0.48 to 0.60) | yes |
| C3. That habit from set to set | 0.27 (0.13 to 0.34) | yes |
| D1. Equal vote of three models, 5.0 billion parameters, against the best single model | −0.24 points (−0.30 to −0.18) | yes |
| D2. Vote of three permissive models, 1.9 billion, against its strongest member | −0.24 (−0.38 to −0.12) | yes |
| D3. Vote of five permissive models, 2.9 billion, against the best single model | −0.06 (−0.20 to +0.17) | **no** |
| D4. The vote of D1 within 0.15 points of the published ensemble of 20.4 billion | +0.08 (0.03 to 0.13) | yes |
| D5. The vote chosen with the wrong key beats that key's best model under it | +0.08 (−0.27 to +0.43) | **no** |
| E1. As a third reader a model of 140 million parameters gains more than one of 2 billion | −0.05 (−0.27 to +0.12) | **no** |
| E2. It gains at least 0.05 points over the first model alone | 0.22 (0.12 to 0.36) | yes |
| F1. Independent voters that 122 models are worth | 2.17 (2.03 to 2.31) | yes |
| F2. Errors correlate more within a family than between families | +0.13 and +0.15 | yes |

A2 rests on redrawn blocks. If whole calls are redrawn, the interval for the six
calls includes zero (−0.11 to +0.47).

**The amount of doubtful words does not say how well a key orders recognizers.**
This part was found after the gates, on both halves. If every place that half of the
crowd contradicts takes the crowd's words, the keys of GigaSpeech and of original
VoxPopuli change by about the same share of their words, 5 to 6%. The first gives the best order of all sets (0.92 and 0.93 with
the private scores), the second the worst (0.34 and 0.35). GigaSpeech's errors
cost every model about the same. VoxPopuli's are written by some models and not
by others.

**An editing style can do the same.** SPGISpeech is an edited
text whose [style guide](https://arxiv.org/abs/2508.05554) leaves out fillers and
stutters. Only 1.5% of its words are contradicted, but its order agrees poorly with
the private scores (0.54). Without the added words the agreement is 0.70 and
0.72; the crowd has 0.83 and 0.82. Granite Speech 5.0 470M exists in two versions.
On the second half of SPGISpeech the one that also learned from SPGISpeech and
GigaSpeech takes place 9 by the key, the other place 67. By crowd distance the two
are at places 36 and 68, and on LibriSpeech never more than seven places apart.

**The crowd repairs a key.** With every place changed where half of the models say
one and the same other thing, the original VoxPopuli key falls from 6.0% to 2.0%
wrong words on the second half, and orders the 99 models with 0.92 instead of
−0.01. With the stricter limit of 80% the words improve to 3.2%, the order hardly
(0.23). A repair flatters every model, though: on the corrected VoxPopuli key it
lowers the median error rate by 0.9 points, on GigaSpeech by 3.8.

**Choosing a recognizer for one's own audio.** Of five random recognizers from the
better 60, the one closest to the other four is 0.36 points worse than the best of
the five on the second half. The one that is best on the other public sets is 0.36
worse, a random one 1.17, and the one that the original VoxPopuli key names 2.17
on that set.

**Where the crowd is no better.** One yardstick made of all five sets gives 0.946
for the crowd and 0.942 for the keys. In ten other languages the crowd distance on
one set predicts the order on another set as well as that set's key does and not
better: 0.735 and 0.737 over 36 pairs of sets. A single excellent judge is
better than the crowd (0.99 against 0.92), and models with rare habits lose places
that they do not deserve to lose.

**Against published ensembles** the frozen votes reach their level with fewer
parameters, not more: on the second half 3.53% with 5.0 billion and 3.50% with 9.1
billion, against 3.44% for AISpeech pro with 20.4 billion.

The tool is [answer_key.py](../bench/agentbench/answer_key.py). It ranks recognizers
without a key, by the mean distance to all others or against the vote of a
[small panel](#agentbench-w14-a-panel-of-five-as-judge--2026-12-31), lists contradicted
places, measures the credit and repairs a key. A
[paper draft](../research/answer-key/README.md) puts W14 together for discussion.

**Corrections after four reviews.** All numbers are in the
[checks](../benchmarks/results/20261231-agentbench-w14-checks.json).

- *Overlap.* C2 and C3 also use 515 recordings of the larger original VoxPopuli set.
  158 of them occur in the first half of the corrected set, which the protocol had
  missed. Without all speeches concerned C2 is 0.54 (0.48 to 0.60) and C3 0.26 (0.14
  to 0.30).
- *A look before the protocol.* A check of the scorer compared error totals of whole
  sets with the published scores, 344 of 347 within 0.01 points. It used both halves,
  as the published scores do.
- *One model twice.* Two of the 122 runs belong to one repository. Without one of
  them no result changes by more than 0.01.
- *Families.* With whole families of the 42 judged models redrawn, the gain of A3 is
  0.11 (0.03 to 0.16) instead of 0.11 (0.09 to 0.12).
- *An earlier version of this section* gave the repaired key's order for 98 models
  chosen on the second half (0.91, −0.08, 0.20) instead of the frozen 99.
- *The rule behind C4* predicts −0.18 from the first half's inputs and +0.10 from the
  second half's; found was −0.17. The inputs are not sharp with 314 clips.
- *The crowd's style.* Seven judges that add many words and seven that add few,
  equally good otherwise, put the same 42 models in unrelated orders on SPGISpeech
  (−0.22), and in similar ones on AMI (0.79).
- *After a second round of reviews.* C4 is a weak test: a forecast of zero would have
  passed as well. The statement about one model twice holds for the correlations in the
  checks; the count of later recognizers ahead changes from 39 to 38. One model was
  wrongly listed as naming VoxPopuli, and seven months of release were corrected; none
  crosses the end of 2023. The planned forecast of the rule for the subjects of MMLU was
  worse (mean error 0.011) than predicting 1 for all (0.008).
- *Another benchmark.* On [MMLU with corrected
  answers](https://arxiv.org/abs/2406.04127) the official key orders 79 language
  models almost perfectly (0.9995) and their agreement worse (0.955). Only 13% of the
  answers that half of them contradict are wrong. The method is not a general recipe.

Nobody has listened to the contradicted places of GigaSpeech, AMI, LibriSpeech and
SPGISpeech. Where two recognizers scored both wordings against the sound, they
took the crowd's side at 81 of 89 places of GigaSpeech. They belong to the crowd,
and on AMI they also prefer shorter texts when the recording runs backwards.

## AgentBench W14: three years of hidden progress — 2026-12-31

**By the original VoxPopuli key none of the 99 public recognizers released after 2023
beats the best one of that year. By the human correction of the same 628 recordings 39
of them beat every earlier one, and the lowest error rate falls from 3.19% to 1.33%.**
This was found after both halves were open, without a plan. It scores today's
transcripts and is not the history of the leaderboard, which replaced this key on
7 July 2026. The numbers of every model are in the
[checks](../benchmarks/results/20261231-agentbench-w14-checks.json), and the first
figure of the [paper draft](../research/answer-key/README.md) shows them.

| Best of 23 recognizers up to December 2023 and of the later ones | Earlier | Later | Later ones ahead of every earlier one |
|---|---:|---:|---:|
| 628 recordings, original key | 4.68% | 4.83% | 0 of 99 |
| 628 recordings, human correction | 3.19% | 1.33% | 39 of 99 |
| 628 recordings, distance to the 23 earlier ones | 7.01% | 6.34% | 28 of 99 |
| All 1,842 recordings of the English test, original key, 74 recognizers | 5.12% | 5.22% | 0 of 51 |

- **How certain it is.** With speeches redrawn, a later recognizer beats every earlier
  one in 9% of the draws by the original key and in all by the correction. With the
  best ones chosen on one half and compared on the other, the later one makes 1.82
  (1.39 to 2.29) and 2.07 (1.62 to 2.55) points fewer errors by the correction, and by
  the original key 0.39 (0.00 to 0.78) and 0.15 (−0.01 to 0.31) points more, which may
  be no difference.
- **The date says nothing about the score.** Among the later recognizers the rank
  correlation of month and error rate is 0.02 and 0.01 on the two halves by the original
  key, and −0.40 and −0.40 by the correction. On the second half the newer of two accurate
  ones released at least a year apart is better in 48% and in 69% of 2,371 pairs.
- **One maker holds the old record.** Without the models of NVIDIA the later ones beat
  the earlier ones by both keys (71 and 69 of 87). Without both runs of Milk Labs, whose
  makers used public benchmarks during development, and the second version of one model
  36 of 96 lead by the correction, with 1.44%.
- **Who names the corpus.** 51 of the 99 accurate recognizers name VoxPopuli as a
  training source. On the second half their median place is 39 by the original key and 67
  by the correction; that of the other 48 is 60 and 34. At equal errors by the correction those
  that name it have 0.79 (0.19 to 1.32) points fewer errors by the original key, with
  families of models redrawn. Inside the seven families of both kinds it is 0.29 (−0.20
  to 0.49). This is a comparison and no proof of a cause.
- **No key was needed to see it.** Judged only by the 23 earlier recognizers, the later
  ones stand in an order that agrees with the correction at 0.95.
- **Significant in opposite directions.** On the second half the original key finds a
  significant difference for 3,592 of the 4,851 pairs of accurate recognizers (95%
  interval without zero, speeches redrawn). The correction finds the same in 35% of them
  and the opposite, also significant, in 38%. With one random model from each of 31
  families it is 40% and 33%. The mean distance to all recognizers decides 3,526 pairs;
  the correction agrees in 86% and reverses 27. On Earnings-22 Rev's professional key
  decides 797 of 1,081 pairs; 58% are confirmed and 18% reversed.
- **Other sets.** On GigaSpeech 45 of 98 later recognizers beat every earlier one by the
  present key, on AMI 66 of 99, on SPGISpeech 41 of 98, on LibriSpeech other 2 of 76.
- Months of release come from checkpoint histories, release notes and papers, and are
  approximate. `accurate` means less than 5% errors by the correction on the first half.
  Both groups count 99 by chance; 88 recognizers belong to both.

## AgentBench W14: a panel of five as judge — 2026-12-31

**The five recognizers closest to all others elect a text by vote, and the distance to
that text orders 99 recognizers on VoxPopuli almost exactly as the human correction
does: rank correlation 0.989 (0.974 to 0.992).** The mean distance to all has 0.924 and
the original key −0.01. Nobody from the judged model's family has a vote, and no key is
used. The form was chosen on the first half. Plan and predictions were hashed, not
published, before the second half was read for it once.

| Second half | Mean distance to all | Panel of five | Panel minus mean distance | Predicted |
|---|---:|---:|---|---:|
| VoxPopuli, 99 accurate recognizers | 0.924 | 0.989 | +0.065 (0.038 to 0.095) | +0.055 |
| VoxPopuli, the 20 best of the first half | 0.65 | 0.88 | +0.24 (0.07 to 0.45) | +0.15 |
| Earnings-22, 47 recognizers, three new calls | 0.82 | 0.83 | +0.01 (−0.11 to 0.09) | +0.05 |
| Private scores, mean of five sets | 0.86 | 0.81 | −0.05 (−0.07 to −0.03) | −0.04 |

- **Pairs.** The panel decides 3,488 of the 4,851 pairs. The correction confirms 95% of
  these verdicts and reverses none.
- **Not a better judge of general quality.** Against the private scores it is behind the
  mean distance on all five sets, most on SPGISpeech (0.65 against 0.82), because five
  recognizers have one style. It stays ahead of the public keys, by 0.06 (0.04 to 0.07).
- `answer_key.py rank --panel 5` does this. It leaves out only the judged recognizer and
  gives nearly the same order (0.990 and 0.982 on the two halves of VoxPopuli).

## AgentBench W15: a second corpus from the parliament — 2026-12-31

**On other recordings, with a careful text by other people, the official text again orders good
recognizers almost at random, and the recognizers order each other well without any text. But
here the official text hides only a part of the progress. 19 of 23 predictions held.**
[Europarl-ASR](https://github.com/mllpresearch/Europarl-ASR) has 412 English speeches by 33 speakers of
the European Parliament, 16.6 hours, with the official text and a verbatim text that its authors
published in 2021. The [protocol](../research/prereg/agentbench-w15.md) was published before any
recognizer was compared with one of the two texts. 61 recognizers read the recordings on our
machines, and every program of the protocol scored them once. All numbers are in the
[evidence](../benchmarks/results/20261231-agentbench-w15.json).

| | Prediction | Result | Held |
|---|---|---|---|
| E1 | Accurate recognizers: rank correlation of the order by the official text with the order by the verbatim text at most 0.50 | 0.20 (0.10 to 0.30) | yes |
| E2 | Mean distance to all others, no key: at least 0.80, and at least 0.30 ahead of the official text, interval above 0 | 0.96; +0.77 (+0.67 to +0.86) | yes |
| E3 | Vote of five, no key: at least 0.90 | 0.95 (0.93 to 0.97) | yes |
| E4 | Best later minus best earlier recognizer: by the official text not significantly better, by the verbatim text at least 0.5 points better, interval below 0 | −0.76 (−1.04 to −0.65); −2.32 (−2.53 to −2.03) | **no** |
| E5 | Significant pairs that the verbatim text reverses: at least 20% by the official text, at most 5% without a key | 38%; 2.1% | yes |
| E6 | Words of the official text that half of the recognizers contradict: at least 80% changed in the verbatim text | 79.9% (76.2% to 83.1%) | **no** |
| E7 | Points gained by this official text and by the original VoxPopuli key: rank correlation at least 0.70 | 0.83 (0.79 to 0.86) | yes |
| E8 | At equal errors, recognizers that name VoxPopuli have fewer errors by the official text | −0.80 (−1.68 to +0.35) | **no** |
| M1 | This advantage outside VoxPopuli's training part is at least half of that inside | −0.67; −0.88 | yes |
| S2 | Three recognizers with a switch: the edited mode has fewer errors by the official text and more by the verbatim one | 6 of 6 signs | yes |
| T1 | Official text corrected only where 30% of the recognizers agree against it: at least 0.95 | 0.99 (0.98 to 0.99) | yes |
| T2 | As many random places: at least 0.30 less | 0.27 | yes |
| T3 | At most 15 such places in 100 words | 6.3 | yes |
| T4 | Five recognizers point, 40 draws: median at least 0.95, lowest at least 0.80 | 0.99; 0.95 | yes |
| T5 | Seven recognizers point, 100 draws: median at least 0.97, at least 95 draws reach 0.90 | 0.99; 100 | yes |
| T6 | The named seven point: at least 0.95 | 0.99 | yes |
| T7 | Their mended key with a tenth checked completely: at least 90% of the error rates within 0.5 points | 99.7% | yes |
| T8 | Alarm: agreement with the vote of five below 0.90 for the official text with its interval, at least 0.90 for the verbatim one | 0.29 (0.20 to 0.37); 0.95 | yes |
| T9 | Shorter list: at least 0.95 with at most 70% of the places heard | 0.99; 42.6% | yes |
| T10 | Winner by the official text at place 10 or worse, by the mended key at place 3 or better | 39; 3 | yes |
| T11 | Places where six of seven agree against the key: at least 2.0 in 100 words, in the verbatim text at most 1.0 | 3.85; 1.44 | **no** |
| T12 | No key, one transcript as the start: at least 0.95, and no more to hear than from the official text | 0.98; 2.7 and 2.9 | yes |
| T13 | Random words at the places where the official text is wrong close at least half of the gap to 1; its own changes at random places reach at least 0.95 | 81%; 1.00 | yes |

- **E4 failed: progress shows through.** By the verbatim text the lowest error rate falls from
  5.48% (up to 2023) to 3.16% (later), and 29 of the 44 later recognizers beat every earlier one.
  By the official text it falls from 10.52% to 9.76%, a third as much, and 12 do. On VoxPopuli
  the original key showed no progress at all.
- **E6 failed by a hair.** 79.9% (76.2% to 83.1%) of the contradicted words had been changed; the
  limit was 80%.
- **T11 failed in one half.** The official text has 3.85 places in 100 words where at least six
  of the named seven agree against it. The verbatim text has 1.44, and at most 1.0 was
  predicted. It was made by correcting the official one, so some errors may remain, or the seven
  share a habit against it.
- **E8 failed because the interval holds zero.** The recognizers that name VoxPopuli among their
  training sources have 0.80 points fewer errors by the official text at equal errors by the
  verbatim one, but the interval reaches from 1.68 fewer to 0.35 more when families of models are
  redrawn.
- **No sign of memory, and no proof against it.** On speeches whose official text stands at least
  half in VoxPopuli's training part this advantage is 0.67 points, on speeches of which less than
  a tenth stands there 0.88. The two groups differ in other ways too, so this cannot separate
  memory from style.
- **What recognizers share with the official text is mostly what it leaves out.** Random words
  at all its wrong places close 81% of the gap between its correlation and 1. If the left-out
  words stay left out, only 8% is closed.
- **The listener.** With the shorter list of the named seven he hears 2.85 places in 100 words.
  The order reaches 0.985, and the best recognizer by this key, Ribbon 1, is place 3 by the
  verbatim text; the best by the official text is place 39 of 49. From the transcript of
  Musci-ASR, which is closest to the other six, the order is 0.984 with 2.73 places; from the
  other six starts 0.981 to 0.991. But Musci-ASR then wins itself (real place 7), and from four
  other starts the winner is place 8, 0.39 points behind.
- **The shorter list costs more here.** 20.7% of the 8,072 words and gaps that are changed unheard
  are not as in the verbatim text (1.9% to 9.6% on the first recordings). The error rates of the
  seven fall 0.29 points more than those of 14 accurate outsiders, and 0.16 more if every marked
  place is heard. The outsiders alone are ordered at 0.965.
- **Without the recognizers whose documents name VoxPopuli** as a training source, as judged and as
  judges, 21 accurate ones remain. The official text orders them at 0.34, the plain word distance
  to the others of this group at 0.96. What the others have learned from, their documents may not say.
- **An independent recount** with other programs found the same errors for all 61 recognizers by
  both texts, the same intervals within 0.01 and the same 19 predictions held. Its objections:
  92% of the words of the verbatim text stand unchanged in the official one, so it is no
  independent proof of what was said; the lead of Ribbon 1 by the mended text is 16 errors, and it
  wins only 46% of the redraws of speakers.
- **What nobody marks stays wrong.** The text mended by the shorter list still lacks 1,276 words
  of the verbatim one, mostly small ones; one in five repeats its neighbor. The error rates are
  1.38 points too low at the median, and the five best recognizers, which write more of these
  words, lose 0.4 points against the next five. By this text the first six stand within 0.1 points.
- **The switch is clear here.** Between verbatim and edited mode the errors of Ribbon 1,
  TranscribePsy2 0.6B and Fluid Speech Pro fall by 1.13, 0.56 and 0.54 points by the official
  text and rise by 0.90, 0.52 and 0.46 by the verbatim one. No interval holds zero. Ribbon 1
  moves from place 26 to 7 of 49 by the official text and from place 3 to 15 by the verbatim one.
  (Corrected on 31 December: place 16 had counted its own verbatim run. The evidence keeps the
  number of the program.)
- **Who took part.** 65 recognizers were planned. The rule of one point on 60 known recordings
  left out wav2vec 2.0 large 960h, Whisper large v3 and Gemma 4 E2B, and Luciole 8B could not be
  loaded. 49 of the 61 count as accurate, by W14's rule: below 5% word errors by the correction
  on the first half of VoxPopuli.
- **One restart.** A helper script stopped `score_few.py` after seven minutes, before it had
  written a result. It was started again with the same draws; no other program ran twice.

## AgentBench W15: crowd-worker keys and one switch — 2026-12-31

**Our prediction failed: a key typed by crowd workers does not order recognizers well,
even with few errors.** The [protocol](../research/prereg/agentbench-w15.md) expected a
rank correlation of at least 0.85 with the order by a careful text. The majority text of
seven workers gives 0.595 and 0.569 on the two parts of LibriSpeech, the text of one
worker 0.522 and 0.582 (limit 0.75). The keys come from CrowdSpeech, the careful text is
the book. All numbers are in the
[evidence](../benchmarks/results/20261231-agentbench-w15.json).

| Flawed key | Accurate recognizers | Wrong words | Order by this key | As many random changes, lowest of 20 draws | No key: mean distance to all | No key: vote of five |
|---|---:|---:|---|---:|---:|---:|
| VoxPopuli, record of the parliament | 99 | 6.3% | −0.03 (−0.16 to 0.10) | 0.997 | 0.93 | 0.99 |
| LibriSpeech clean, seven workers | 78 | 5.2% | 0.59 (0.45 to 0.72) | 0.999 | 0.92 | 0.96 |
| LibriSpeech clean, one worker | 78 | 16.7% | 0.52 (0.37 to 0.68) | 0.998 | 0.92 | 0.96 |
| LibriSpeech other, seven workers | 77 | 10.4% | 0.57 (0.46 to 0.66) | 0.999 | 0.95 | 0.99 |
| LibriSpeech other, one worker | 77 | 23.9% | 0.58 (0.45 to 0.69) | 0.998 | 0.95 | 0.99 |

The table uses all 628 recordings of VoxPopuli and the whole LibriSpeech tests, with the
first run's reading mistake corrected. As first run the four correlations were 0.587,
0.496, 0.558 and 0.585; the protocol says why. Both predictions fail either way. What
follows was found afterwards, without a plan.

- **Random errors change few ranks.** As many changes of the same kinds at random places
  leave a correlation of 0.997 or more, even with one change for every four words.
- **Shared errors seem to do much of the harm.** A recognizer pays least for a wrong key if it
  makes the same error at the same place. Two changes to each key test this. With its changes moved to random other places the order returns to 0.99 or more. With
  random words at the same places, also where the key left out a word, it returns to 0.774 on
  VoxPopuli, 0.936 and 0.940 on test-clean and 0.976 and 0.977 on test-other: 78% to 94% of the
  loss. Nobody can then profit by writing the key's error. On the three Earnings-22 calls it
  goes from 0.484 to 0.661, 34% of the loss. If left-out words stay left out, VoxPopuli returns
  only to 0.248. The two changes do not split the loss into causes: a moved error also leaves the
  difficult words, and an omission becomes a wrong word. An independent recount found the same values.
- **People and recognizers fail at the same words.** Of the words that every accurate
  recognizer gets right on test-clean a worker misses 12%; of the 703 words that at least
  half of them miss, 84%. A recognizer with one point more errors by the book has on
  average 0.69 points more by the seven workers' key there, and 0.45 on test-other.
- **More workers help little.** From one worker to seven the wrong words fall from 17% to
  5%, and the correlation rises from 0.48 to 0.59 (test-clean).
- **The choice of the book explains little.** If the book takes the workers' words
  wherever half of the recognizers have them too, the keys of seven reach 0.68 and 0.60
  and the crowd 0.96 and 0.97. Judges that do not name LibriSpeech as training material
  agree with the book at 0.85 and 0.89.
- **One switch.** Ribbon 1, TranscribePsy2 0.6B and Fluid Speech Pro can write verbatim or
  edited text. As predicted, the edited mode lowers the errors of all three on VoxPopuli
  by the original key and raises them by the correction. Only for Ribbon 1 do the
  intervals leave out zero: −0.67 (−0.86 to −0.49) and +0.98 (0.81 to 1.16) points. The
  switch moves it from place 51 to 24 of 99 by the original key and from place 12 to 32 by
  the correction. The other two change by less than 0.1 points. All three descend from
  Parakeet TDT 0.6B v3, and the switch turns on learned weights, not only a rule for
  writing.

## AgentBench W15: how many errors a key has — 2026-12-31

**Seven recognizers are enough for a first sign that a key has many errors.** We counted the places
where at least six of the [named seven](#agentbench-w15-where-to-listen--2026-12-31) agree on
the same alternative to a key, both halves of every set. This is a search on open recordings.

| Key | Places in 100 words | The careful text of the same recordings |
|---|---:|---:|
| VoxPopuli, record of the parliament | 2.7 | 0.5 |
| LibriSpeech clean, seven workers, one worker | 2.9, 7.9 | 0.5 |
| LibriSpeech other, seven workers, one worker | 4.3, 9.2 | 0.8 |
| Earnings-22, transcript by Rev, three calls | 2.5 | 0.6 |
| AMI, present key | 1.6 | |
| GigaSpeech, present key | 3.0 | |
| SPGISpeech, present key | 0.8 | |

- **Nobody has listened to the present keys.** On the flawed keys the careful text has the
  same words as the recognizers at 90% to 98% of these words and gaps.
- **It counts strong disagreements, not errors.** Conventions, an editing style or mistakes
  that the seven share can cause them too. The scorer forgives 6% of the places on
  GigaSpeech and 3% on the original VoxPopuli key (split compounds). An independent recount
  found the same rates.
- **Many disputed places do not make a bad order.** GigaSpeech has more such places than the record of
  the parliament, but it raises no alarm in the next section.
- `listen_sheet.py make` prints the number.

## AgentBench W15: an alarm for flawed keys — 2026-12-31

**Whether a key orders recognizers badly shows without a careful text. For all six flawed
keys that we have, the order by the key disagrees with the order by a vote of five
recognizers; for the careful texts of the same recordings it agrees.** This is a search on
open recordings; its test [held on Europarl-ASR](#agentbench-w15-a-second-corpus-from-the-parliament--2026-12-31). The values are rank correlations of the
accurate recognizers with the [vote of five](#agentbench-w14-a-panel-of-five-as-judge--2026-12-31).

| Flawed key | Key against vote of five | Careful text against vote of five | The same among the half closest to all others |
|---|---:|---:|---|
| VoxPopuli, record of the parliament | 0.02 | 0.99 | −0.45 and 0.98 |
| LibriSpeech clean, seven workers | 0.73 | 0.96 | 0.27 and 0.90 |
| LibriSpeech clean, one worker | 0.67 | 0.96 | 0.07 and 0.90 |
| LibriSpeech other, seven workers | 0.60 | 0.99 | 0.14 and 0.96 |
| LibriSpeech other, one worker | 0.61 | 0.99 | 0.26 and 0.96 |
| Earnings-22, transcript by Rev, three calls | 0.42 | 0.946 | 0.67 and 0.95 |

- **The present keys raise no alarm**: AMI 0.959, GigaSpeech 0.955, SPGISpeech 0.989,
  LibriSpeech 0.962 and 0.991, corrected Earnings-22 0.981, corrected VoxPopuli 0.989.
- **It is no independent proof.** The vote of five is close to the careful order and these
  keys are not, so the two orders must disagree. New is only that nobody needs the careful
  text to see it. Nor does silence mean a key without errors: the named seven contradict
  GigaSpeech at 5.9 places in 100 words and the original VoxPopuli key at 5.7.
- The five judges here come from five families, and none from the judged one. The half of the
  Earnings-22 recognizers was chosen with the correction.
- **It needs many recognizers.** With 40 of the accurate ones, drawn at random 1,000 times,
  the original VoxPopuli key gives 0.30 or less in 95% of the draws and the correction 0.91
  or more. With 20 one draw in twenty gives the correction less than 0.62.
- **An alarm is no verdict.** It says that somebody should listen. Judges that learned from
  the same material can share a mistake against a right key, and a key whose habits they
  share raises none.
- **The public tool** has a simpler vote: `answer_key.py rank *.jsonl --key key.jsonl --panel
  5` prints `key_panel_spearman`. With all 94 to 122 recognizers, weak ones included, it is
  0.44, 0.85, 0.80, 0.72, 0.72 and 0.86 for the six flawed keys in the order of the table,
  and between 0.96 and 0.99 for the careful texts.

## AgentBench W15: letter recognizers as the listener — 2026-12-31

**Five letter recognizers are no substitute for the person who listens.** At every place
where 30% of the other recognizers agree against a flawed key, the five
[ears](#agentbench-w14-ears-that-cannot-know-the-keys--2026-12-31) chose between the wording
of the key and that of the crowd by the likelihood of the sound. The plan was fixed by a
hash before any score (`e899cf1d347c78d4…`): a
substitute needs a rank correlation of 0.95 on all six keys. Three of six reach it.

| Flawed key | Not mended | The crowd's words | The ears' choice | The better of the two | The careful text's words | Ears keep the key where it was better |
|---|---:|---:|---:|---:|---:|---:|
| VoxPopuli, record of the parliament | −0.031 | 0.965 | 0.975 | 0.978 | 0.987 | 35% of 147 |
| LibriSpeech clean, seven workers | 0.595 | 0.956 | 0.936 | 0.971 | 0.991 | 46% of 153 |
| LibriSpeech clean, one worker | 0.522 | 0.947 | 0.934 | 0.965 | 0.994 | 43% of 120 |
| LibriSpeech other, seven workers | 0.569 | 0.977 | 0.961 | 0.985 | 0.996 | 48% of 246 |
| LibriSpeech other, one worker | 0.582 | 0.971 | 0.971 | 0.985 | 0.998 | 42% of 194 |
| Earnings-22, transcript by Rev, three calls | 0.484 | 0.609 | 0.765 | 0.959 | 0.972 | 48% of 167 |

- **They mostly repeat the crowd.** Where the crowd had the better wording, the ears took it
  in 92% to 97% of the places, and in 66% on Earnings-22. Where the key had it, they kept it
  in fewer than half.
- **Two wordings are often enough.** Somebody who always chose the better one would reach
  0.959 or more on every key.
- **A coin** that takes the crowd's wording as often as the ears gives 0.957 on VoxPopuli,
  0.94 to 0.97 on LibriSpeech and 0.673 on Earnings-22 (0.591 to 0.745 in 90% of 100 draws;
  not in the plan). So the ears help on VoxPopuli and Earnings-22, but not on LibriSpeech.
- **Expected were** 0.975 on VoxPopuli, 0.97 and 0.98 on LibriSpeech and 0.85 on Earnings-22.
- **Two audio language models are no substitute either.** Voxtral Mini 3B 2507 and Gemma 4 E4B
  heard the same places of VoxPopuli and Earnings-22 and chose between the two wordings, each of
  the 1,533 questions twice with the wordings exchanged (plan `ebb91e0127c86f47…`, limit 0.95 on
  both keys). Voxtral gives 0.915 and 0.646, Gemma 0.827 and 0.746, the majority of the ears and
  both 0.941 and 0.816. The crowd's words alone give 0.965 and 0.609. In 62.2% of the questions
  Voxtral's answer changed when the wordings changed places, in 40.5% Gemma's. Expected were 0.97
  and 0.80. Gemma stopped in its first run, because Metal returned a wrong position; the second
  run reads such an index on the processor.
- The crowd leaves out the relatives of the ears, so its values differ a little from the
  section below. Places with digits take the crowd's words.

## AgentBench W15: where to listen — 2026-12-31

**In a simulation, the words of a careful text at a few places, chosen by recognizers,
give nearly the order of the whole careful text.** On VoxPopuli we corrected the original
key only where at least 30% of 122 recognizers agree on one alternative, 5.3 places in 100
words. The mended key orders the 99 accurate recognizers with a correlation of 0.99 (0.98
to 0.99) with the whole correction, instead of −0.03. As many random places give 0.01.
Nobody listened: the program copied the careful text's words, and the time a person needs
was not measured. This is a search on open recordings without a plan; its test
[held on Europarl-ASR](#agentbench-w15-a-second-corpus-from-the-parliament--2026-12-31).

| Key | Before | Places in 100 words | Mended there | As many random places | Seven recognizers point: middle, and 95% of draws above | Words they touch |
|---|---:|---:|---|---:|---|---:|
| VoxPopuli, record of the parliament | −0.03 | 5.3 | 0.99 (0.98 to 0.99) | 0.01 | 0.992, 0.947 | 8% |
| LibriSpeech clean, seven workers | 0.59 | 4.0 | 0.99 (0.98 to 0.99) | 0.66 | 0.994, 0.988 | 6% |
| LibriSpeech other, seven workers | 0.57 | 6.7 | 1.00 (0.99 to 1.00) | 0.72 | 0.998, 0.995 | 11% |
| Earnings-22, transcript by Rev, three calls, 47 recognizers | 0.48 | 7.5 | 0.97 (0.93 to 0.98) | 0.52 | 0.993, 0.985 | 14% |

- **Seven, not five.** In the last columns seven accurate recognizers of different
  families were drawn 400 times (100 times on Earnings-22), and a place counts if at least
  two agree against the key.
  Five give 0.982, 0.988 and 0.995 in the middle, but on VoxPopuli 5% of the draws stay
  below 0.85. `answer_key.py places seven/*.jsonl --key key.jsonl --share 0.28` lists such
  places.
- **Nobody has to know the good ones.** Seven drawn from all 122 (100 and 99 on LibriSpeech)
  give 0.994, 0.995 and 0.998, and from the half that is closest to all others 0.994,
  0.997 and 0.999.
- **A named panel.** [panel_transcribe.py](../bench/agentbench/panel_transcribe.py) runs seven
  recognizers with open licences, 10 billion parameters together. A rule chose them without
  a key and without VoxPopuli: the member of every family, of at most 2.5 billion parameters
  and loaded by `transformers`, that is closest to all others on six other sets. Pointing to
  the places they give 0.996, 0.994 and 0.998, and 0.991 on Rev's transcript.
- **A shorter list.** Where at least six of the named seven agree on one alternative, their
  words can be taken unheard. That leaves 3.0 of 5.7 places in 100 words on VoxPopuli, 1.3 of
  4.2 and 2.8 of 7.1 on the two keys by seven workers, and 6.2 of 8.7 on Earnings-22. The
  order stays at 0.995, 0.992, 0.997 and 0.989. With seven drawn at random from all, 200
  times, 5% of the draws are below 0.951, 0.985, 0.994 and 0.965. A limit of five was not
  safe on Earnings-22 (0.869). An independent recount found the same values. Of the words
  and gaps changed unheard 1.9% to 4.5% are not as in the careful text, and 9.6% on
  Earnings-22. By such a key the error rates of the seven fall 0.03 to 0.08 points more than
  those of other families, 0.02 to 0.04 even if all places are heard. The places cannot be
  skipped: if they keep the words of the key, VoxPopuli reaches 0.95 and Earnings-22 0.79.
- **On a key that is right already** the shorter list changes 0.5 to 0.8 places in 100 words
  unheard. That was tried with the four careful texts themselves and a listener who confirms
  every place. The order stays at 0.995 or more, but the median error rate falls by 0.4 to
  0.7 points. `--accept 0` lets the listener hear every place.
- **Who is first.** The best accurate recognizer by the six flawed keys takes places 25 to 56
  by the careful text (44 of 47 by Rev's transcript), up to 4.4 points behind the best. The
  best one by the mended keys takes places 1 to 3, at most 0.12 points behind. With seven
  drawn at random from all, 200 times, the median place is 1 to 3 and the worst 11, on
  VoxPopuli, 0.43 points behind.
- **No key at all.** The transcript of one of the named seven can stand in for a missing key,
  with the shorter list made from it. With each of the seven as the start the order is 0.994 to
  0.998 on VoxPopuli, 0.984 to 0.992 and 0.994 to 0.997 on LibriSpeech and 0.986 to 0.995 on
  Earnings-22. From the start that is closest to the other six there are 3.01, 1.14, 2.46 and
  5.75 places in 100 words to hear; from the flawed keys 3.04, 1.28, 2.83 and 6.17. With seven
  drawn from all, 200 times, 5% of the draws are below 0.955, 0.977, 0.985 and 0.833. On
  Earnings-22 that is worse than from Rev's transcript (0.965). An independent recount found the
  same values, and 0.875 there with other draws. The test
  [held on Europarl-ASR](#agentbench-w15-a-second-corpus-from-the-parliament--2026-12-31).
- **The start favors itself.** Its error rate falls up to 0.34 points more than those of
  accurate outsiders, and up to 0.79 on Earnings-22. In 5 of 28 cases it won, though its real
  place was 2 to 5. If a random fifth of the places to hear keep the words of the start, it
  gains 0.3 to 1.7 points; if half of them do, it wins in 73% to 100% of the trials. Without
  the start and its family the winner still takes place 1 to 3 and 1 to 5 at the median. An
  independent recount found the same (2,531 of 2,800 trials won by the start if half is missed).
  So it must not compete, unless [a part is checked completely](#agentbench-w15-a-fifth-checked-completely--2026-12-31).
- **A page for the listener.** [listen_sheet.py](../bench/agentbench/listen_sheet.py) makes one
  HTML page. It plays each place of the shorter list, offers the wordings of the key and of the
  recognizers without saying whose they are, and has a random fifth of the recordings checked
  completely. `apply` writes the mended key, `score` gives the corrected error rates. On VoxPopuli,
  with the named seven and the correction's words as answers, it takes 452 places unheard and
  leaves 413 to 438 to hear in 628 recordings, beside 126 complete checks (ten draws). That is 23%
  to 25% of the words. If everything is heard, it leaves 754 to 803. The right wording is on offer
  in 92% to 94% of the places to hear, and the order by the mended key is 0.997 or 0.998. Raw
  transcripts with capitals, punctuation and digits work too: 574 places to hear and an order of
  0.996 with the built-in preparation, 425 and 0.997 with `--normalizer` and a copy of the
  leaderboard's repository. The page was tried without sound in Chromium, Firefox and WebKit. A
  person has not used it yet.
- **Fair to outsiders.** If only recognizers are ordered whose family is not among the
  seven, the middle correlations are 0.993, 0.994 and 0.998.
- **The places matter.** As many words and gaps drawn at random give 0.04, 0.69 and 0.79;
  drawn only next to words where two recognizers differ, 0.14, 0.82 and 0.91.
- **The listener matters.** If one marked place in five stays as it was, the middle is
  0.96, 0.98 and 0.99. Crowd workers cannot take the listener's place: a LibriSpeech key
  by three workers (0.56 and 0.52) reaches only 0.67 and 0.69 with the words of three
  others at the marked places.
- **The level stays a little too low.** By a mended key the recognizers have 0.3 to 0.5
  points fewer errors at the median than by the careful text. The next section corrects that.
- **A strict rule is not enough.** Mended only where 80% agree, the VoxPopuli key reaches
  0.20.
- **Without a listener it is not safe.** With the crowd's words at the same places the
  first three keys reach 0.96, 0.96 and 0.97, but Rev's only 0.65. That also moves any key
  toward the crowd, a good one too.

## AgentBench W15: a fifth checked completely — 2026-12-31

**A random fifth of the recordings, checked completely, repairs most of the faults that a
mended key keeps, and gives a margin for every error rate.** On the fifth we count the errors
of each recognizer by the careful text and by a cheap measure that exists for all recordings:
the key that the shorter list has mended, or the vote of five, which needs no key. The
difference corrects the cheap count, for each recognizer on its own, and a ratio turns the
counts into an error rate. This is a difference estimator, as in prediction-powered inference.
It is a search on open recordings without a plan. Its published
test on [two transcripts by Rev](#agentbench-w15-two-transcripts-by-rev--2026-12-31) held.

| Flawed key | Order with a fifth: the fifth alone | Vote of five | Shorter list | Margin in points: the fifth alone | Vote of five | Shorter list | Part that gives the last margin without the list: vote, alone |
|---|---:|---:|---:|---:|---:|---:|---:|
| VoxPopuli, record of the parliament | 0.949 | 0.990 | 0.997 | 0.64 | 0.35 | 0.23 | 36%, 68% |
| LibriSpeech clean, seven workers | 0.972 | 0.988 | 0.996 | 0.28 | 0.18 | 0.15 | 27%, 49% |
| LibriSpeech other, seven workers | 0.992 | 0.996 | 0.999 | 0.45 | 0.25 | 0.21 | 26%, 54% |
| Earnings-22, three calls in 35 blocks | 0.877 | 0.955 | 0.985 | 1.74 | 0.81 | 0.45 | 49%, 83% |
| Europarl-ASR, official text | 0.990 | 0.995 | 0.998 | 0.54 | 0.33 | 0.21 | 41%, 70% |

Medians of 1,000 draws of the fifth, accurate recognizers, a simulated listener.

- **The faults.** Of the error rates estimated with the shorter list 90% are within 0.25 points
  of the right ones, and within 0.5 on Earnings-22. By the mended key alone 90% were 0.3 to 1.6
  points too low. The seven had up to 0.28 points of advantage and have 0.00 in the median draw.
  In six of 35 cases the recognizer that wrote the start had won though another was better; now
  it wins there in 0% to 18% of the draws.
- **The margins** hold the right rate in 93% to 96% of the cases, 89% on Earnings-22. From one
  start on LibriSpeech clean they hold in only 78%, because this recognizer wrote nothing for one
  long recording. On VoxPopuli 92% of the pairs are decided, 0.1% of them against the careful
  text. The margins are about which recordings were checked, not about other speakers or
  recordings or a listener's mistakes.
- **The best are still close.** Among the ten best 26% to 75% of the pairs are decided, up to 4.7%
  of them the wrong way. The first by the estimate is the best one in 65% to 100% of the draws and at
  most 0.15 points behind in 95% of them.
- **What the shorter list is worth.** Its places hold 2% to 11% of the words. For the same margin
  26% to 49% of the recordings must be checked completely with the vote of five, and 49% to 83% if
  only the checked part counts. The vote does a large part of the work alone.
- **Weak recognizers gain more.** For the recognizers that are not among the accurate ones the
  margin with the vote instead of the fifth alone falls from 0.99 to 0.33 points on VoxPopuli,
  from 0.35 to 0.18 and from 0.62 to 0.24 on LibriSpeech, from 2.94 to 0.72 on Earnings-22 and
  from 0.88 to 0.30 on Europarl-ASR, and it holds in 90% to 95% of the cases.
- **Seven recognizers are enough for the vote.** If five of the named seven elect the text, the
  orders are 0.991, 0.987, 0.996, 0.938 and 0.996 and the margins 0.34, 0.19, 0.27, 0.89 and 0.32
  points, in the order of the table. If five of the worst recognizers do, the margins are 1.1 to 1.4
  times as wide as from the fifth alone, but they still hold in 90% to 95% of the cases.
- **A plain random draw is good enough.** Recordings drawn with chances by their length, or by
  the distance of the recognizers to the vote, give no narrower margins for the same number of
  words (0.24 to 0.29 points instead of 0.21 to 0.23 with the shorter list on VoxPopuli and
  Europarl-ASR). A fifth that is spread evenly over the lengths or over the disagreement of the
  recognizers has the same errors as a plain draw.
- **More cheap counts add little.** If the vote of five and the mean distance to all others count
  together, with weights fitted on the fifth, the margins shrink by 4% to 6% on VoxPopuli and
  LibriSpeech, by 10% on Earnings-22 and by 21% on Europarl-ASR. The errors by the flawed key add
  nearly nothing. The public command keeps the simple rule.
- **Recordings that nobody transcribes make a benchmark larger.** Careful recordings (a fifth of
  each set) and others without a text were drawn with replacement, and the vote of five counted
  on all. With as many without a text as careful ones, the margins for new recordings are as
  narrow as with 1.4 to 1.5 times as many careful ones, with four times as many 1.8 to 2.3 times,
  with nine times as many 2.0 to 2.9 times. With four times as many they hold in 93% to 95% of
  the cases. They take every recording as independent. If whole speakers are drawn, they hold in
  only 56% to 76% on LibriSpeech and Europarl-ASR (33 to 40 speakers), and in 49% to 72% without
  the added recordings. `estimate --new-recordings` and `score --new-recordings` print them.
- **At least 50 recordings.** With few checks of short recordings the margins are too narrow. On
  VoxPopuli and both LibriSpeech tests the margins of pairs hold the right difference in 28% to
  53% of the cases with 5 checked recordings, 69% to 88% with 20, 89% to 94% with 50 and 92% to
  95% with 70. Fifty is a rough lower limit: 20% and 24% of the decided pairs of the ten best
  still stand the wrong way round on VoxPopuli and LibriSpeech clean. Both public commands say so
  when fewer than 50 are checked.
- **The fifth must be right.** If the fifth has the flawed text instead of the careful one, with
  the vote of five, the order falls to −0.01 on VoxPopuli, to 0.51 to 0.56 on LibriSpeech with
  the texts of the hired workers, to 0.43 on Earnings-22 and to 0.21 on Europarl-ASR. The margins
  then hold the right rate in 0% to 8% of the cases.
- **What else can go wrong.** If the person finds four of five differences that are left on Europarl-ASR,
  the rates stay 0.29 points too low at the median and a quarter of the seven's advantage remains.
  With a twentieth of the recordings the own correction makes the order by the shorter list worse on
  four of the five sets, because it adds more noise than it removes.
- **An independent recount** with other programs, other draws and `kaldialign` found the same values.
- **The public commands.** `answer_key.py draw` draws the part, and `estimate *.jsonl --checked
  part.jsonl` uses the vote of five. With all 122 recognizers and a fifth of VoxPopuli the order
  was 0.977 to 0.993 in ten draws, the margin 0.28 to 0.39. `listen_sheet.py score` uses the
  mended key: 0.995 to 0.998 and 0.20 to 0.25 in five draws. Another agent followed the post with
  60 invented recordings: its own counts gave the same rates and margins, which held in 93% of
  200 other draws.
- **A try with real sound.** The whole chain of the post ran on 24 open recordings of VoxPopuli
  (256 s): the seven recognizers took 89 s on the Mac Studio, then `draw`, `estimate`, `make`,
  `score` with a simulated listener and `apply`. It showed two faults. On Apple graphics MOSS
  took more than 27 GB for the first batches, because Metal keeps memory for every new shape.
  `panel_transcribe.py` now reads in a process of its own and replaces it when it holds a third
  of what Metal may use; the transcripts of MOSS stayed the same on 60 recordings. And with five
  checked recordings the margins were 0.0, so the commands now warn below 50.
- **The whole way on two hours.** The seven recognizers then read all 628 recordings on the Mac
  Studio (96 GB) in 17 minutes: 24 to 258 s for each, up to nine processes one after the other,
  at most 40 GB for one. With their transcripts as further voters, ten accurate recognizers drawn
  twenty times and a fifth with the words of the correction, `estimate` was 0.11 points off at
  the median, its margins (0.38 at the median) held in 198 of 200 cases, and the order of the ten
  agreed at 0.988, at worst 0.939.

## AgentBench W15: progress at the top — 2026-12-31

**A vote of five recognizers orders the accurate ones nearly as a careful text does, but it does
not see progress at the top.** Every accurate recognizer got better versions of itself: each of
its errors against the careful text is repaired with the same chance, everything else stays. A
yardstick sees the better version if it charges it fewer errors than the old one. With everything
repaired it is the careful text itself, a perfect recognizer. This is a search on open recordings
without a plan. Its published
test on [two transcripts by Rev](#agentbench-w15-two-transcripts-by-rev--2026-12-31) held, but for the shorter
list.

| Flawed key | Place of a perfect recognizer: flawed key | Distance to all | Vote of five | Errors of the ten best that the vote makes too | Better versions that the vote sees, half repaired: ten best | Others | Pairs of the ten best that the careful text decides, and the vote's side in them |
|---|---:|---:|---:|---:|---:|---:|---:|
| VoxPopuli, record of the parliament | 54 of 100 | 30 | 16 | 57% | 0 of 10 | 77 of 89 | 13 of 13 |
| LibriSpeech clean, seven workers | 62 of 79 | 53 | 35 | 61% | 0 of 10 | 30 of 68 | 5 of 5 |
| LibriSpeech other, seven workers | 60 of 78 | 37 | 19 | 51% | 0 of 11 | 52 of 66 | 21 of 23 |
| Earnings-22, three calls in 35 blocks | 5 of 48 | 10 | 4 | 39% | 6 of 10 | 37 of 37 | 12 of 12 |
| Europarl-ASR, official text | 11 of 50 | 33 | 26 | 68% | 0 of 10 | 21 of 39 | 15 of 34 |

- **Why.** A repaired error usually brings a recognizer closer to the vote where the vote is
  right, and moves it away where the vote has made the same error. On the four sets with a zero
  all 41 better versions have more errors by the vote than the old ones, none as many. With 10%,
  25% or all of the errors repaired the vote sees none of the better versions of the ten best
  either, except on Earnings-22 (50% to 70%). The distance to all others sees none on the same
  four sets and 10% to 20% on Earnings-22.
- **Flawed keys hide progress.** With half of the errors repaired the error rate of the accurate
  recognizers falls by 1.7 points at the median by the corrected VoxPopuli text. By the original
  key it rises by 0.08 points: 42 of 99 better versions have fewer errors, 57 more. By the
  LibriSpeech keys of seven workers 10 of 78 and 15 of 77 have fewer. The transcript by Rev sees
  41 of 47 and shows 0.58 of 3.24 points, the official text of Europarl-ASR 38 of 49 and 0.34 of
  2.44 points. If the crowd is right where 80% agree, the five keys see 53, 47, 55, 43 and 34.
- **If the crowd is right.** Some of the shared errors may be errors of the careful text. If the
  crowd is right wherever at least 80% of all recognizers have the same other wording, the vote
  sees 5 of 11, 6 of 10, 9 of 10, 9 of 10 and 0 of 10 of these better versions, in the order of
  the table, and a perfect recognizer takes place 4, 1, 1, 2 and 16. These are 0.4 to 0.8 places
  in 100 words, and 1.3 on Europarl-ASR. Only a listener can say who is right there.
- **Real recognizers.** Among those of today the vote mostly takes the right side. Of the pairs
  of the ten best that the careful text decides it has 51 of 53 on four sets, but 15 of 34 on
  Europarl-ASR. There the ten best often share small words with the vote: _the_, _a_ and _and_,
  dropped, added or exchanged.
- **A listener sees it.** By the key that the shorter list has mended a perfect recognizer is
  first on all five sets. Of the better versions of the ten best, half repaired, this key sees
  10, 2, 11, 10 and 9 in the order of the table. With a random fifth checked completely and the
  vote, 97% to 100% of these cases are decided right and none wrong.
- **The vote helps little to compare the best.** If a tenth of the errors is repaired, the fifth
  alone decides 65% to 100% of the cases right, with the vote 28% to 100%. Of the pairs of the
  ten best real recognizers the fifth alone decides 11% to 58%, with the vote 11% to 44%, with
  the shorter list 27% to 76%. A weight for the vote that is fitted for each pair gives 13% to
  60%, but the margins hold a little less often (86% on Earnings-22, 91% to 95% elsewhere).
  `estimate --panel 0` counts the checked recordings alone.
- **An independent recount** with another aligner, another vote and other draws found the four
  zeros in 123 of 128 draws of the repairs; in the others the vote saw one of ten on VoxPopuli.
  If exactly half of the scored errors are repaired it sees one of ten there in 20 of 64 draws.
  Ten best that were chosen on one half and tested on the other half give the same picture (0.4,
  0.0, 0.1, 6.3 and 0.0 of ten). The ten best come from three to six families: of the best
  recognizers of ten different families the vote sees 2, 0, 3, 7 and 1.

## AgentBench W15: two transcripts by Rev — 2026-12-31

**Two careful transcripts of the same recordings order the recognizers differently, and a random
fifth checked completely gives the right order and honest margins by each of them. 10 of 13
predictions held.** Rev has published 26 recordings, 16 podcasts and ten calls of Earnings-22,
27.3 hours, with two transcripts each: one verbatim, one lightly edited for readers. 56
recognizers with at most four billion parameters read them on our machines, 44 of them accurate.
The [protocol](../research/prereg/agentbench-w15.md) was published in three parts: R1 to R3
before any recognizer had read the recordings, R4 to R13 before any transcript was compared with
one by Rev. Every program ran once. All numbers are in the
[evidence](../benchmarks/results/20261231-agentbench-w15.json).

| | Prediction | Result | Held |
|---|---|---|---|
| R1 | The orders of the accurate recognizers by the two transcripts: rank correlation at most 0.90 | 0.59 (0.27 to 0.82) | yes |
| R2 | Of the pairs that both transcripts decide, at least 3% in opposite directions | 18.5% | yes |
| R3 | Three recognizers with a switch: the edited mode has fewer errors by the edited transcript and more by the verbatim one | 6 of 6 signs | yes |
| R4 | No key, shorter list alone from the transcript closest to the other six: at least 0.95 with the edited transcript, less than 0.95 with the verbatim one | 0.94; 0.98 | **no** |
| R5 | With a random fifth checked completely: at least 0.98 with both | 0.998; 0.998 | yes |
| R6 | Verbatim: estimated minus right error rate, 5% and 95%, within 1 point of zero with the fifth; without it the 95% point below −2 | −0.22 to +0.23; −2.5 | yes |
| R7 | Verbatim: the margins hold in at least 90% of the cases, and at most 1% of the decided pairs stand the wrong way round | 95%; 0.0% | yes |
| R8 | Vote of five, no listener: at least 0.90 with the edited transcript, and at least 0.05 less with the verbatim one | 0.77; 0.92 | **no** |
| R9 | Verbatim, half of the errors repaired: the vote of five sees at most 20% of the better versions of the ten best | 0% | yes |
| R10 | By the vote of five a perfect recognizer takes place 10 or worse (verbatim) and 2 or worse (edited) | 38; 39 | yes |
| R11 | The vote with a fifth decides these better versions right in at least 95% of the cases and wrong in at most 1%, with both transcripts | 100%; 0% | yes |
| R12 | The shorter list alone sees at least 80% of the better versions of the ten best with the edited transcript | 10% | **no** |
| R13 | Of the pairs of the ten best that the verbatim transcript decides, the vote puts at most 75% the same way round | 5 of 8 | yes |

- **Two right keys.** If the edited transcript is the key, the verbatim one has 11.8% word
  errors. The orders agree at 0.59 (0.27 to 0.82). Both transcripts decide 578 pairs, 19% of them
  in opposite directions.
- **One switch.** With its edited mode TranscribePsy2 0.6B goes from place 25 to place 1 of 44 by
  the edited transcript and from place 2 to 24 by the verbatim one, Ribbon 1 from 20 to 1 and
  from 4 to 22, Fluid Speech Pro from 29 to 5 and from 6 to 25. These places do not count the
  recognizer itself; the evidence keeps the numbers of the program, which counted its own
  verbatim run too, so there the places by the verbatim transcript are one higher. The best of
  all 56 by the verbatim transcript is TheWhisper large v3 turbo (7.55%), by the edited one
  Whisper large v3 turbo (7.69%), its base model.
- **What failed.** R4 and R8 expected that the other recognizers side with the edited transcript.
  They side with the verbatim one: the shorter list alone reaches 0.98 and 0.94, the vote of five
  0.92 and 0.77. R12: the listener hears only disputed places, and what nearly all seven do in
  the same way stays in the key.
- **The mix and the word rules (later, without a plan).** On the 16 podcasts alone the orders
  agree at 0.82, on the ten calls at 0.11; without any one recording at 0.53 to 0.66. The rules
  of the leaderboard drop hesitations and write numbers in one way. With the hesitations kept the
  agreement is 0.22, with the numbers as written 0.77, and with three smaller changes 0.47 to
  0.58.
- **Training data (later, without a plan).** The ten calls belong to Earnings-22. Six of the 44 name
  it as training data, five of them by IBM. On the calls the three newest of IBM stand 1st to 3rd by
  the verbatim transcript and 22nd to 30th by the edited one. Without the six the orders agree at
  0.55 (podcasts 0.81, calls 0.15).
- **Counted again.** Separately written programs, on whole recordings and with another aligner,
  give 0.59, 107 of 576 pairs, the same places but for one that differs by one, and the same
  outcome for R5 and R7 to R10. The program for R7 took the ratio of careful words to the words
  of the recognizers as known; by the formula of the paper the margins hold in 95.1% (verbatim)
  and 95.4% (edited).
- **No key, and a fifth.** The start is the transcript of the one of the seven that is closest to
  the other six. With the shorter list alone the error rates by the verbatim transcript are −3.7
  to −2.5 points off (5% and 95%). With a fifth checked completely it is −0.22 to +0.23, and the
  orders reach 0.998 (edited) and 0.998 (verbatim).
- **Progress at the top.** With half of the errors repaired the vote sees 0 of 10 better versions
  of the ten best with the verbatim transcript and 0 of 10 with the edited one, the distance to
  all others 0 of 10 and 0 of 10, the shorter list 8 of 10 and 1 of 10. Of the better versions of
  the 34 other accurate recognizers the vote sees 7 and 4. It makes the same error at 64% and 61%
  of the changed places of the ten best. Without a prediction: if the crowd is right wherever 80%
  of all recognizers agree (2.6 and 2.0 places in 100 words), the vote sees 1 of 10 and 0 of 10.

## AgentBench W15: other rules for words — 2026-12-31

**On VoxPopuli the findings hold under every set of rules for words that we tried. On
Europarl-ASR a comparison needs common rules for numbers.** All numbers of W14 and W15 use the
rules of the leaderboard's normalizer: hesitations dropped, contractions expanded, numbers and
spellings written in one way. We counted the main comparisons again with other rules on both
sides, without a plan: all 122 public runs on the first half of VoxPopuli, and our 61 runs on
Europarl-ASR.

| Rules | VoxPopuli: original key | Vote of five | Pairs reversed | Later ones ahead, original key and correction | Europarl-ASR: official text | Vote of five | Pairs reversed | Progress in points, official and verbatim |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| leaderboard | −0.03 | 0.98 | 38% | 0, 43 | 0.20 | 0.95 | 38% | 0.8, 2.3 |
| hesitations kept | −0.08 | 0.95 | 40% | 0, 43 | 0.12 | 0.83 | 42% | 0.8, 2.7 |
| contractions as written | −0.21 | 0.98 | 45% | 0, 41 | 0.18 | 0.95 | 39% | 0.8, 2.6 |
| numbers as written | −0.11 | 0.98 | 40% | 0, 44 | 0.28 | 0.75 | 33% | 2.2, 1.7 |
| only lowercase, no punctuation | −0.48 | 0.95 | 55% | 0, 32 | 0.17 | 0.71 | 37% | 2.3, 2.1 |

Rank correlations are with the order of the accurate recognizers by the careful text, under the
same rules. "Pairs reversed" are of the significant differences by the flawed key.

- **VoxPopuli.** By the original key no later recognizer beats the best earlier one under any of
  these rules; by the correction 32 to 44 do.
- **Europarl-ASR.** The official text has 2,657 digits and the verbatim one 114, because it
  writes numbers as words. If all numbers stay as they are written, every recognizer pays for its
  habit: the vote of five falls from 0.95 to 0.75, and the official text shows more progress than
  the verbatim one.
- **The public program.** Its built-in rule (lowercase, no punctuation) is the last row. For
  English use `--normalizer`. `answer_key.py` and `listen_sheet.py` now warn if some files write
  digits and others words.

## AgentBench W14: first place without hearing — 2026-12-31

**A program that sees only the transcripts of other recognizers, and was trained on
half of each answer key, has 3.15% word errors on the other half of five benchmarks.
The best published ensemble with public transcripts has 3.44%.** Its lead is 0.30
points (0.21 to 0.39). It moves 0.29 points away from what most recognizers wrote.
This is an experiment about answer keys and no entry for a leaderboard: it needs
half of a test key. The plan with predicted numbers was hashed before the second
half was read for it, but not published before, unlike the
[gates](#agentbench-w14-answer-keys-on-trial--2026-12-31). All numbers are in the
[evidence](../benchmarks/results/20261231-agentbench-w14-arbiter.json); a second
program trained it again and counted the same rates with the leaderboard's scorer.

The arbiter starts from the frozen equal vote of seven recognizers. Wherever 94
recognizers differ from it, 56 small decision trees choose one of their wordings.

| Second half | Equal vote | Arbiter | Change by the key | Change of the distance to the crowd |
|---|---:|---:|---|---|
| AMI | 4.65% | 4.37% | −0.27 (−0.41 to −0.18) | +0.18 |
| GigaSpeech | 5.77% | 4.90% | −0.87 (−1.18 to −0.59) | +1.09 |
| SPGISpeech | 1.55% | 1.39% | −0.16 (−0.18 to −0.14) | +0.08 |
| Earnings22, corrected key | 4.02% | 3.73% | −0.29 (−0.47 to −0.10) | −0.02 |
| VoxPopuli, corrected key | 1.51% | 1.34% | −0.17 (−0.33 to −0.01) | +0.12 |
| **Mean of the five** | **3.50%** | **3.15%** | −0.35 (−0.43 to −0.28) | +0.29 (0.23 to 0.36) |

- **The same clips, two keys.** Trained on the original VoxPopuli key the arbiter is
  first of 126 by that key, with 372 errors instead of the vote's 519. Its errors by
  the corrected key rise from 133 to 328, place 58. Its lead by the original key is
  not certain (0.24 points, −0.02 to +0.45). Trained on the corrected key it has 118
  true errors, place 3, and place 54 by the original key.
- **It learns whom to believe.** On the present keys it does as well without the words
  (3.14%), and without knowing who wrote what it gains nothing (3.50%). Trained on the
  keys of the other sets it is worse than the vote (4.03%). On the original VoxPopuli
  key the words alone help too (445 errors instead of 519).
- **Whom it believes.** The recognizer that helps it most beside the seven is Hojo
  ASR V1 on GigaSpeech, the Granite version trained with SPGISpeech on SPGISpeech,
  and Cohere Transcribe 03-2026 for the original VoxPopuli key. Seen among all 94,
  these three stand behind 74%, 84% and 81% of the changes that it accepts there.
- **Seven are enough.** With the seven voters alone, 9.1 billion parameters, it has
  3.34% and is 0.10 points (0.02 to 0.18) ahead of the ensemble with 20.4 billion.
- **What it does not show.** On the two corrected sets the gain is real. For
  GigaSpeech, AMI and SPGISpeech nobody can say yet how much is better recognition
  and how much is the habit of the key.

## AgentBench W14: ears that cannot know the keys — 2026-12-31

**Five letter recognizers that have learned to write only from read books or
telephone talk hear the crowd's words at 89% of the places where 80% of the
recognizers contradict the GigaSpeech key.** On the original VoxPopuli key it is
99%, on SPGISpeech 91% and on AMI 89% (majority of the five, both halves). Errors in
the keys would explain this, but shared mistakes and conventions of writing can do it
too. Only listening can settle how many of the places are errors of the key.

The ears are wav2vec 2.0, HuBERT and data2vec models with a CTC output and no
language model, fine-tuned on LibriSpeech (four) or Switchboard (one). Each compares
two texts of a clip that differ at one place, by the full likelihood. The majority
of the five decides. They and their relatives have no vote in the crowd here. The
plan with predicted numbers was hashed before any score existed, not published. All
numbers are in the [checks](../benchmarks/results/20261231-agentbench-w14-checks.json).

| Places | Number | The ears prefer the new wording |
|---|---:|---|
| VoxPopuli, the human correctors took the crowd's wording | 793 | 97% (96 to 99) |
| VoxPopuli, the human correctors kept the key against half of the crowd | 69 | 75% (65 to 85) |
| Wordings of 20 to 50% of the recognizers that the corrected keys reject | 1,223 | 35% (32 to 38) |
| GigaSpeech, 80% of the crowd against the key | 3,549 | 89% (88 to 90) |
| GigaSpeech, 50 to 65% | 1,257 | 63% (61 to 66) |
| SPGISpeech, 80% | 3,054 | 91% (90 to 92) |
| AMI, 80% | 1,417 | 89% (88 to 90) |
| Changes of the [arbiter](#agentbench-w14-first-place-without-hearing--2026-12-31) that learned the original VoxPopuli key | 273 | 7% (4 to 10) |
| Changes of the arbiter on GigaSpeech | 3,985 | 36% (33 to 41) |
| On SPGISpeech; on AMI | 2,043; 363 | 29%; 35% |
| On corrected VoxPopuli; on corrected Earnings22 | 57; 62 | 42%; 47% |

- **A planned estimate is withdrawn.** The plan turned these shares into a share of
  wrong keys. The ears err more where the crowd errs (second row), so it is not used.
- **Played backwards** the ears choose between two exchanged words by chance (44% to 55%
  for the crowd's on the six sets). If a word is added or missing they take the shorter
  text in 99% of the cases. So exchanged words are the cleanest comparison: at the
  places that 80% contradict on GigaSpeech they side with the crowd at 92% of 2,203.
- **Places that hardly anybody doubts** (a control added after two ears had been seen):
  at least 80% of the crowd has the key's wording and one rival has 5 to 20%. The ears
  prefer the key's wording at 88% on VoxPopuli, 74% on GigaSpeech, 79% on SPGISpeech,
  73% on AMI, 79% on Earnings22 and 98% and 97% on LibriSpeech. The predictions were 90%,
  88%, 88%, 80%, 82% and 92%. By the rule of the plan the ears are not as reliable on
  GigaSpeech as on VoxPopuli, so their lower agreement with the crowd there does not
  show that this key is better.
- **On the arbiter's changes the ears are no help.** On corrected VoxPopuli they support
  13 of the 32 changes that the correction calls better and 8 of the 20 that it calls
  worse. So the shares in the last four rows do not tell good changes from bad ones.
- **Rare wordings.** On GigaSpeech 30% of the arbiter's changes put in a wording that
  fewer than 5% of 94 recognizers have. Counted one by one they bring 43% of the errors
  that all changes save (404 of 933; together the changes save more, 1,342). On the two
  corrected sets it never makes such a change.
- **Words that the SPGISpeech key lacks.** Where half of the crowd adds words, the
  ears hear them at 85% of 1,425 places.
- **A vote that listens fails.** The ears decided close votes of the frozen seven, with
  one weight for all sets. On the first half the best weight gained 0.01 points (4.106%
  against 4.118%); the plan's limit was 0.05. The second half was not read for it.
- **A fault to know.** With torch 2.11 on Metal, a boolean index write in the library's
  encoders returned garbage under load, and memory grew with every batch. The program
  uses a masked fill, counts lengths on the CPU and restarts from checkpoints. Its
  verdicts equal those of a CPU run on all 1,651 places of VoxPopuli.

## AgentBench W14: a third small reader on new general speech — 2026-12-31

**On nine corpora the W11 pair makes 4.51% word errors by the present scorer of
the Open ASR Leaderboard (4.10 to 4.96), and 5.07% by the rules that W11 had
registered.** Four of the nine come from recordings that no system here had read.
A third reader of 116 MB does not lower it. The
[protocol](../research/prereg/agentbench-w14.md) was pushed first, and all numbers
are in the [evidence](../benchmarks/results/20261231-agentbench-w14-general.json).
The [app](../README.md#model-and-network-contract) has not changed.

T is the pair (P) with Moonshine streaming small in 6 bits as a third reader, 996 MB
together. B is shipping Granite.

| Word errors, present scorer | P | T | B | T minus P |
|---|---:|---:|---:|---|
| LibriSpeech clean, 1,500 new clips | 1.06% | 1.00% | 0.92% | −0.07 (−0.13 to −0.01) |
| LibriSpeech other, 1,500 | 2.19% | 2.21% | 2.20% | +0.01 (−0.06 to +0.10) |
| AMI, 3,000 | 9.48% | 9.21% | 8.95% | −0.26 (−0.41 to −0.09) |
| FLEURS, 153 | 3.23% | 3.42% | 4.10% | +0.19 (−0.03 to +0.39) |
| **Mean of four** | **3.99%** | **3.96%** | **4.04%** | −0.03 (−0.10 to +0.04) |
| Mean of nine | 4.51% | 4.51% | | −0.01 (−0.07 to +0.05) |
| Mean of nine, W11's rules | 5.07% | 5.00% | | −0.07 (−0.14 to 0.00) |

| Gate | Found | Holds |
|---|---|---|
| G1. T minus P on four corpora, interval below zero | −0.03 (−0.10 to +0.04) | **no** |
| G2. T minus B, interval below zero | −0.08 (−0.25 to +0.07) | **no** |
| G3. T on nine corpora below 5.00% | 4.51% (4.09 to 4.96) | yes |
| G4. T drops no more passages of two or more words than it restores | 27 against 69 | yes |

- **The nine** are the four above, the December rows of GigaSpeech, SPGISpeech and
  Common Voice, which are open development data, and the pair's stored W11 rates on
  corrected VoxPopuli and Earnings22. W11's test was built in the same way.
- **What the scorer changes.** The present one counts split compounds as correct
  and normalizes more spellings. Much of what a third reader gained under the old
  rules was of this kind.
- All 92 speakers of the new LibriSpeech and AMI clips also occur, with other
  clips, in W11's test. No clip of them was used for training or development.

**Two spent tests on the present scale.** The stored readings of W11's independent
test and of its eight technical sets were counted again with the present scorer.
This is [post hoc](../benchmarks/results/20261231-agentbench-w14-rescore.json); the
registered results stay the registered results.

| | Registered rules | Present scorer |
|---|---:|---|
| General speech, nine corpora, P | 5.15% | 4.56% (3.95 to 5.22) |
| The same, shipping Granite | 5.66% | 5.25% |
| Technical speech, eight sets, P | 5.42% | 3.59% (3.05 to 4.18) |
| The same, shipping Granite | 6.88% | 5.13% |

The technical sets had been read before and share a speaker with the training
speech, so no scorer can make them an independent proof.

## AgentBench W16: the pair on general speech that nobody here tuned on — 2027-01-02

**On 34 hours of new general speech the W11 pair makes fewer word errors than shipping
Granite: 3.60% against 6.16% on speeches in the European Parliament, and 8.16% against
10.26% on podcasts.** All six predictions of the
[protocol](../research/prereg/agentbench-w16.md) held. It was pushed before either system
read a recording. The numbers are in the
[evidence](../benchmarks/results/20270102-agentbench-w16-general.json), and nothing changes in
the [app](../README.md#model-and-network-contract).

| Word errors, percent | Pair | Shipping Granite | Difference (95%) |
|---|---:|---:|---|
| Europarl-ASR, 16.6 hours, verbatim text | 3.60 | 6.16 | −2.55 (−2.91 to −2.20) |
| The same, edited text | 10.23 | 9.75 | +0.49 (+0.10 to +0.79) |
| The same, either wording is right | 2.55 | 3.77 | −1.22 (−1.53 to −0.95) |
| 16 podcasts by Rev, 17.6 hours, verbatim text | 8.16 | 10.26 | −2.10 (−2.72 to −1.54) |
| The same, edited text | 10.65 | 9.66 | +0.99 (+0.20 to +1.97) |
| The same, either wording is right | 4.86 | 5.45 | −0.59 (−0.92 to −0.22) |
| Ten earnings calls, 9.7 hours, verbatim text | 5.97 | 3.29 | +2.68 (+1.97 to +3.51) |

- **Style is a part of the lead.** Granite tidies what people say. By an edited text it is
  ahead. Where the two texts of a recording differ and either wording counts as right, about
  half of the lead stays on the speeches and over a quarter on the podcasts.
- **Why earlier tests showed no lead.** Six of the nine corpora of the general goal are named
  as training data on
  [IBM's card](https://huggingface.co/ibm-granite/granite-speech-5.0-470m-turboctc#training-data):
  LibriSpeech clean and other, AMI, VoxPopuli, Common Voice and Earnings-22. On AMI and clean
  LibriSpeech the pair is [behind](#agentbench-w14-a-third-small-reader-on-new-general-speech--2026-12-31).
  In W11's read-once test the mean of nine was −0.51 points (−1.04 to +0.01) by the registered
  rules and −0.69 (−1.23 to −0.17) by the present scorer, after the fact.
- **The calls are no fair test.** They belong to Earnings-22. By the verbatim text the public
  Granite makes the fewest errors of seven compared recognizers on each of the ten. Whether
  these calls were in its training part is not known.
- **Dropped words (after the score).** At words that both texts of a recording have, the pair
  leaves out 100 passages of two or more words on the speeches and Granite 216. On the podcasts
  it is 571 against 939, and 86 against 83 for five or more words.
- **Time.** A piece of 19 seconds at the median took the pair 30 ms (p95 53) and Granite 26 ms
  (p95 30) on the M5 Ultra.
- **Limits.** One parliament and 16 podcasts, each with texts by one source. The rates of public
  relatives on these recordings were known. Both systems come from models whose training lists
  name VoxPopuli, which has speeches of the same parliament. Meetings stay a weakness of the
  pair.
