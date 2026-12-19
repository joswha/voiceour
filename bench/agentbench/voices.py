r"""Speak dictated scripts to files in many voices, for a recognizer's training corpus. Nothing here plays audio.

    RUN="uv --no-config run --project bench --isolated --python 3.12 --with sherpa-onnx==2.0.4 \
        --with espeakng-loader==0.2.4 --with soxr==1.0.0 python bench/agentbench/voices.py"
    $RUN list
    $RUN fetch
    $RUN synth --input FILE.jsonl --field acoustic --output DIR --manifest OUT.jsonl \
        [--reference canonical] [--rates 0.85,0.9,0.95,1] [--shares libritts=4,vctk=6,kokoro=10] \
        [--exclude-voices FILE] [--pace pauses] [--vits-noise 0.4,0.6] [--limit N] [--workers W] [--say]

Run from the repository root. `fetch` downloads three archives from the sherpa-onnx `tts-models` release into
`benchmarks/data/agentbench/voices/<backend>/`, checks each archive's byte count and SHA-256, unpacks only the pinned
members, checks those too, and writes `NOTICE.txt` beside them. `synth` reads one script per row from `--field` and
writes `DIR/<id>.wav` (16 kHz mono PCM16) and a manifest with `id`, `split` (always `train`), `audio_path`,
`audio_sha256`, `audio_bytes`, `audio_s`, `reference` (the row's `--reference` field), `voice` and `rate`. Row `i`
gets `voice_for(i)` over `--rates`, `--shares` and the voices that `--exclude-voices` leaves: shares are positive
whole numbers, a backend left out takes no part, and FILE is a JSON list or a text file of voice ids. A row with
`sentences`, a list of objects that each hold the field, or whose field is itself a list of sentences, is spoken
sentence by sentence, each at a speed within 4.5% of the row's rate, and joined by silences of 0.15-0.9 s; both are
fixed by the row's id. A clip already on disk is kept, so an interrupted run resumes; the manifest appears only when
every row is done. A kept clip is not checked against the settings: change a setting, change DIR. VITS samples
noise, so a clip is not reproducible byte for byte: the manifest pins what was made. The log ends with each backend's
script words per second of audio and with the shares, the number of excluded voices, the pace and the VITS noise.

A rate is a pace relative to the voice's own: a clip at 0.66 lasts about 1.5 times as long as at 1. The VITS models
round every token up to a whole frame, so only part of a clip follows their speed setting: asked for 0.66, LibriTTS
ran 1.32 and VCTK 1.34 times as long. `STRETCH` holds that part and `engine_speed` asks each engine for the speed
that makes up for it. Kokoro follows its setting when slowed (1.56 times at 0.66, 2.04 at 0.5) but not when sped up
(0.95 at 1.1). `say` takes words per minute and was not checked below 1.

`--pace pauses` slows a clip the way a person dictating does, by pausing rather than by drawling. Every sentence is
said phrase by phrase at the row's rate, with 0.05-0.6 s of silence between phrases, mostly short. The models leave
quiet of their own at a phrase's edges, 0.12-0.33 s on the eight edges measured, so a whole pause is about 0.2-0.9 s.
A phrase ends at punctuation or after a seeded three to eight words, never one word before punctuation, and one that
ends without punctuation is shown to the model with a comma, which reads as a clause that goes on. The default,
`--pace speed`, changes only the rate. With either, sherpa-onnx cuts every pause of 0.2 s or more that a model makes
inside one inference to a fifth.

`--vits-noise SCALE,WIDTH` sets how much the LibriTTS voice varies from take to take: SCALE is the noise of its
acoustic sampling and WIDTH the noise of its duration predictor, 0.667 and 0.8 in the voice's own settings, which
stand when the option is left out. At 0,0 a clip is the same every time. A lower WIDTH also shortens the speech,
so the same rate reads faster: three words took 65 frames at 0 and 72 and 76 at 0.6, and a four-word clip 1.18 s at
0 and 1.61 s at 0.8. The VCTK model does not take the values: the Coqui exporter stored what it is handed under
names the model never reads, so that model keeps the 0.667 and 0.8 it was exported with. Asked for 0,0 its takes
still differed, and in one process it gave the same samples for 0,0 as for 1,1. Kokoro and `say` have no such
setting.

Voices, and why each may or may not feed a recognizer:

- `libritts` (904): Piper `en_US-libritts-high`, MIT, trained from scratch on LibriTTS train-clean-360 (CC BY 4.0).
  `en_US-libritts_r-medium` is not used: it is fine-tuned from Piper's `lessac`, whose Blizzard 2013 data licence
  allows research only and names speech recognition products among the excluded uses. The `vctk`, `arctic` and other
  Piper archives in the sherpa-onnx release predate Piper's retraining away from `lessac`, so they are not used either.
- `vctk` (108): Coqui `tts_models/en/vctk/vits`, Apache-2.0, trained on VCTK 0.92 (CC BY 4.0): 62 women and 46 men
  with eleven accent labels. No voice carries an accent or sex here: the model's speaker indices do not follow its
  `speaker_ids.json` reliably, since pitch contradicted VCTK's `speaker-info.txt` for 2 of the 6 voices checked.
- `kokoro` (28): the English voices of Kokoro-82M v1.0, Apache-2.0; its card states permissive or synthetic data.
- `say` (28): macOS system voices without the novelty ones. Apple's macOS licence (section 2.F) allows them for
  personal, non-commercial use only, so `voice_for` and `synth` leave them out unless asked with `--say`.

sherpa-onnx 2.0.4 has no phonemizer and its lexicon path silently skips every word a lexicon lacks, which 89 of the 91
dev scripts contain. So text becomes phonemes here, with the espeak-ng 1.52.0 library of the `espeakng-loader` wheel
(GPL-3.0-or-later, used as a tool), and reaches the models as `phoneme_codepoints`: the alphabet Piper and Coqui
trained on, and for Kokoro the same phonemes folded into its symbols as hexgrad/misaki (Apache-2.0) does.

`speakable` rewrites a script so that a backend reads it as a person dictating would:

- A spelled run is two or more neighbours that are each one letter, one digit or a digit word (`zero`..`nine`,
  `oh`). In a run `A` and `I` are letter names: espeak-ng is shown `eh` and `i`, which it reads as those names, the
  regional `say` voices `ay`, and the other `say` voices the capitals. An `a`, `A` or `I` at a run's edge stays a
  word when every other unit is a digit word (`A one time code`, `one a day`), and so does `a` before a single unit
  (`a B tree`), unless a cue word such as `dash` or `capital` precedes it. Outside runs a capital `A` is a letter
  unless it opens a sentence, and `a` only after a cue word.
- A lone digit becomes its word. A numeral of five or more digits, or with a leading zero, is read digit by digit;
  shorter numerals and mixed tokens such as `v3` are left to the backend.
- An all-capital word is lowercased so that no backend spells it when it is an ordinary English word of four or
  more letters, allowing for a common ending, or one of the common three-letter words in `SHORT` (`MAX`, `KEY`,
  `ENV`): espeak-ng spells three-letter capitals inside mixed-case text. Other capitals, initialisms included,
  stay as written. Symbol words (`dash`, `dot`, `underscore`) are never touched.
- With `rhythm`, each run of three or more gets pause commas chosen by the seed: none, after every member, or after
  uneven groups of two to four. Everything outside the runs is identical with and without it.

Phoneme strings, durations, levels and pitch were checked; nobody has listened, and `say` shows no phonemes.
"""

import argparse
import ctypes
import hashlib
import json
import random
import re
import subprocess
import tempfile
import time
import unicodedata
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import soundfile as sf
from challenger import Pin, intact, unpack, write_verified

from voiceour_bench.datasets_prep import _audio_identity
from voiceour_bench.report import read_jsonl

DATA = Path("benchmarks/data/agentbench/voices")
SOURCE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models"
WORDS = Path(__file__).resolve().parents[2] / "Sources/VoiceCore/Resources/ordinary-words.txt"
SAMPLE_RATE = 16_000
SAY_WPM = 175
RATES = (0.92, 0.96, 1.0, 1.05, 1.1)
# The share of a clip's duration that follows the engine's speed setting, from check clips with duration noise off
# (0.62 and 0.68) and the length of the same clips with it on. A tenth more or less moves a 0.66 clip by 4%.
STRETCH = {"libritts": 0.69, "vctk": 0.67, "kokoro": 1.0}
SHARES = {"libritts": 10, "vctk": 6, "kokoro": 4}  # of every 20 items
SAY_SHARE = 2  # of every 22, only on request
# Words said between two pauses, unless punctuation comes first. With it the dev scripts come to 4.7 words a
# phrase. By signal level the dev speakers pause every 4.8 words, for 0.17-0.72 s and 0.34 s at the median.
PHRASE = (3, 8)
MARKS = ",;:.!?"
# The one backend whose model takes its sampling noise from the caller; see the module docstring for VCTK.
NOISE_BACKEND = "libritts"
Noise = tuple[float, float] | None  # the scale of the acoustic noise and the width of the duration noise
RECYCLE = 48  # clips a worker speaks before a fresh process replaces it


@dataclass(frozen=True)
class Model:
    family: str  # the sherpa-onnx configuration: "vits" or "kokoro"
    archive: Pin
    files: tuple[Pin, ...]  # the network, its tokens, then whatever else the backend keeps


@dataclass(frozen=True)
class Voice:
    id: str
    backend: str
    speaker: int | str  # the model's speaker index, or the `say` voice name
    accent: str  # empty where no reliable label exists, as is the sex
    sex: str
    licence: str


MODELS = {
    "libritts": Model(
        "vits",
        Pin(
            "vits-piper-en_US-libritts-high.tar.bz2",
            131_033_598,
            "d9d35056703fd38ed38e95c202a50f603fefdc8a92a7b6332c4f1a41616eac72",
        ),
        (
            Pin(
                "en_US-libritts-high.onnx",
                129_438_513,
                "1a6fa5ce4de0aa7e2a91baa13c683c5f13985196e0f12c4c757c05e4d2dd008b",
            ),
            Pin("tokens.txt", 763, "42d1a69ed2b91a51928a711aa228ed9f3dc021c6d359a3e9c4f37eb1d20f80bd"),
            Pin("MODEL_CARD", 255, "c478d826aae8a6332f69509271a56083b9ece014a993e16fc79cb94968106a5f"),
        ),
    ),
    "vctk": Model(
        "vits",
        Pin(
            "vits-coqui-en-vctk.tar.bz2",
            122_412_029,
            "32da47c0def9cedaa6275df058e3b57d1863ae0a0f3646a5ec8adb7562d59ded",
        ),
        (
            Pin("model.onnx", 121_519_583, "83d9bf0794a3cdf96cbed5ac7d40810631b66fce4d90730e5ea5b1dd19a464f1"),
            Pin("tokens.txt", 1_089, "32f1406ff39d355bc7c44b55c23f6efe4cd5e81fc2c2d7518cc61571b3e9082a"),
        ),
    ),
    "kokoro": Model(
        "kokoro",
        Pin(
            "kokoro-multi-lang-v1_0.tar.bz2",
            349_886_476,
            "60703707bc05ccd48d60e1eb723f38b07d6e474795a0b6a588d7220400e0f7a4",
        ),
        (
            Pin("model.onnx", 325_560_556, "b40f62b166ac8164b0627ef48a0b358eda0985e272fb03ef5252e7206305da11"),
            Pin("tokens.txt", 687, "6ebb6bb288f20f3ae8d004d3c2ca27697da27c037d75e81a60e2a6a663f95425"),
            Pin("voices.bin", 28_200_960, "1c5a5b983d3d50d8586d437a51f3faa2da7919ce76a013c081e65671a3447c29"),
            Pin("LICENSE", 11_358, "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"),
        ),
    ),
}
LICENCES = {
    "libritts": "CC BY 4.0 (LibriTTS); Piper voice MIT, trained from scratch",
    "vctk": "CC BY 4.0 (VCTK 0.92); Coqui VITS Apache-2.0",
    "kokoro": "Apache-2.0 (Kokoro-82M v1.0)",
    "say": "Apple macOS SLA 2.F: personal, non-commercial use only",
}
NOTICE = """Synthetic voices for Voiceour recognizer research. Sources and licences as read on 2026-12-18.

libritts/  Piper voice en_US-libritts-high, 904 speakers, in the sherpa-onnx export
  https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-en_US-libritts-high.tar.bz2
  Voice: https://huggingface.co/rhasspy/piper-voices (MIT), en/en_US/libritts/high. Its MODEL_CARD, kept here,
  says "Trained from scratch on train-clean-360".
  Data: LibriTTS, https://www.openslr.org/60/, CC BY 4.0. H. Zen, V. Dang, R. Clark, Y. Zhang, R. J. Weiss, Y. Jia,
  Z. Chen, Y. Wu, "LibriTTS: A Corpus Derived from LibriSpeech for Text-to-Speech", Interspeech 2019. The speech is
  from LibriVox public-domain audiobooks. Speaker sex is from speakers.tsv of https://www.openslr.org/141/ doc.tar.gz.

vctk/  Coqui TTS tts_models/en/vctk/vits, 108 VCTK speakers, in the sherpa-onnx export
  https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-coqui-en-vctk.tar.bz2
  Model: licence "apache 2.0" in TTS/.models.json of https://github.com/coqui-ai/TTS at
  dbf1a08a0d4e47fdad6172e433eeb34bc6b13b4e; the code is MPL-2.0. Speaker index 0 is not a VCTK speaker and is unused.
  Data: CSTR VCTK Corpus 0.92, https://datashare.ed.ac.uk/handle/10283/3443, CC BY 4.0. J. Yamagishi, C. Veaux,
  K. MacDonald, The Centre for Speech Technology Research, University of Edinburgh. Its speaker-info.txt lists the
  108 speakers as 62 women and 46 men: English 33, American 21, Scottish 19, Irish 9, Canadian 8, Northern Irish 6,
  South African 4, Indian 3, Australian 2, Welsh 1, New Zealand 1, unlabelled 1. Which model index is which
  speaker is not known: the order of the model's speaker_ids.json disagreed with the pitch of 2 of 6 voices checked.

kokoro/  Kokoro-82M v1.0, the 28 English voices, in the sherpa-onnx export
  https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_0.tar.bz2
  Model: https://huggingface.co/hexgrad/Kokoro-82M, Apache-2.0; LICENSE kept here. Its card says it was "trained
  exclusively on permissive/non-copyrighted audio data": public domain audio, Apache and MIT audio, and synthetic
  audio from closed TTS models of large providers. It lists two CC BY sources: Koniwa `tnc` (CC BY 3.0) and SIWIS
  (CC BY 4.0). The providers of that synthetic audio have their own terms, which the card does not address.

Phonemes  espeak-ng 1.52.0 from the espeakng-loader 0.2.4 wheel, GPL-3.0-or-later, https://github.com/espeak-ng/espeak-ng.
  Used as a tool; no espeak-ng code or data is in the audio. The folding of its phonemes into Kokoro's symbols
  follows misaki/espeak.py of https://github.com/hexgrad/misaki (Apache-2.0).

Runtime  sherpa-onnx 2.0.4, Apache-2.0, https://github.com/k2-fsa/sherpa-onnx.

Not here, and why
  Piper en_US-libritts_r-medium, and the en_GB-vctk-medium and en_US-arctic-medium archives of the sherpa-onnx
  release, are fine-tuned from Piper's lessac voice. Its data licence,
  https://www.cstr.ed.ac.uk/projects/blizzard/2013/lessac_blizzard2013/license.html, grants use "exclusively for
  Research Purposes" and excludes "the development, marketing, commercialisation, sale or licencing of voice
  synthesis or speech recognition products or services". Piper en_US-l2arctic (CC BY-NC 4.0), en_GB-semaine
  (CC BY-NC-SA 4.0) and ZipVoice (Emilia, CC BY-NC 4.0) are non-commercial.
  macOS system voices (`say`) are not stored here. The macOS licence, section 2.F, allows them "to create your own
  original content and projects for your personal, non-commercial use" and no other use.
"""

# Sex of LibriTTS train-clean-360 readers in the Piper voice's speaker order.
LIBRITTS = (
    "ffmmfmmmmfffffffmffmmfmfmffmmffmmfmmfffffmmmfffmmmmfmfmffmffffffffmfffmmmfffffmffmmmffmfmmmfmffffmffffmfmmmfffmff"
    "mmfmmffmfmfmmffffffmfmmmmfmffmfffmmffffmffmmmfmffffffffmffffmmmmffffmmmffmmfmmmffffffmmmmfmmfffmmffmfffmmfmfmmmfm"
    "mmffmmmmffffffmffmffmfmffffmffmmfmfmffmffffmmmmffmffmfffffmfmmmmfmfmfmmmfffffmmfffmffffffffmmfmfffffmmmmmfmfmmfmm"
    "mfmmfffmfffmffmfffmmfmmmmmffmmmfmffmmffffmffffmmmmfmmmmmmfmmmmmmfmmmmfmmffmmmmmmffffmmfmmmmmfmmffmmmffmmffmfffffm"
    "fmfmffmmffmfmffffffmmmfmmmmmmmmmfmffmmmmffmmmmmmmmffmfmfmmfmmfmfffmmmmmmffmmmfmmfmffffmfmmmmmmfmmfmmffmffffffmfff"
    "mmfffmmmmmfmfmffffmmfmffmmmmffmfmmfmfmfmmmmmmmffmfmmfmfmfmffffmfmfmmmmfmmffmmmmfmmfmffffmmmfffmmfmmffmfmmmmfmmffm"
    "mfmffmmmmmmmmfffffmmffmffmmfmffmfffmfmmfmfmmmfmmmffmmfffmmmfmmmfmmmffmfmmmmmffmfmfmfmmfffmfmmfmfmfmfmmfmmfmffmmmf"
    "mmmfmfmfmmmmmmmmfmmfmmmmfmfmffmmfmmmmmmfmffmfmfmmfmmmmfmmmffmmfmmmmmmfmfmffmmmfmfffffmfmmffmmmmffmmmmmmfmmfmmmmmf"
)
# Kokoro's English voices in speaker order: a/b for American or British, f/m for the sex.
KOKORO = (
    "af_alloy af_aoede af_bella af_heart af_jessica af_kore af_nicole af_nova af_river af_sarah af_sky am_adam "
    "am_echo am_eric am_fenrir am_liam am_michael am_onyx am_puck am_santa bf_alice bf_emma bf_isabella bf_lily "
    "bm_daniel bm_fable bm_george bm_lewis"
)
# The English `say` voices on this Mac (`say -v '?'`) that are not novelty voices.
SAY = (
    ("Samantha", "american", "f"), ("Fred", "american", "m"), ("Junior", "american", "m"),
    ("Kathy", "american", "f"), ("Ralph", "american", "m"), ("Daniel", "british", "m"),
    ("Karen", "australian", "f"), ("Moira", "irish", "f"), ("Tessa", "south-african", "f"),
    ("Aman", "indian", "m"), ("Rishi", "indian", "m"), ("Tara", "indian", "f"),
)  # fmt: skip
SAY_REGIONAL = (
    ("Eddy", "m"), ("Flo", "f"), ("Grandma", "f"), ("Grandpa", "m"),
    ("Reed", "m"), ("Rocko", "m"), ("Sandy", "f"), ("Shelley", "f"),
)  # fmt: skip


def registry() -> dict[str, Voice]:
    licence = LICENCES["libritts"]
    voices = [Voice(f"libritts-{n:03d}", "libritts", n, "", sex, licence) for n, sex in enumerate(LIBRITTS)]
    for n in range(1, 109):  # index 0 is a stray label in the Coqui model, not a VCTK speaker
        voices.append(Voice(f"vctk-{n:03d}", "vctk", n, "", "", LICENCES["vctk"]))
    for n, name in enumerate(KOKORO.split()):
        accent = "american" if name[0] == "a" else "british"
        voices.append(Voice(f"kokoro-{name}", "kokoro", n, accent, name[1], LICENCES["kokoro"]))
    for name, accent, sex in SAY:
        voices.append(Voice(f"say-{name.lower()}", "say", name, accent, sex, LICENCES["say"]))
    for name, sex in SAY_REGIONAL:
        for region, accent in (("US", "american"), ("UK", "british")):
            voice = f"{name} (English ({region}))"
            voices.append(Voice(f"say-{name.lower()}-{region.lower()}", "say", voice, accent, sex, LICENCES["say"]))
    return {voice.id: voice for voice in voices}


VOICES = registry()
# Each backend's voices in an order fixed by their ids, so neighbours mix sexes and accents.
ROTATION = {
    backend: tuple(
        sorted(
            (voice for voice in VOICES.values() if voice.backend == backend),
            key=lambda voice: hashlib.sha256(voice.id.encode()).digest(),
        )
    )
    for backend in (*SHARES, "say")
}


@cache
def turns(shares: tuple[tuple[str, int], ...]) -> tuple[str, ...]:
    """One round of backends, each recurring at even intervals in proportion to its share."""
    total = sum(share for _, share in shares)
    credit, order = {backend: 0 for backend, _ in shares}, []
    for _ in range(total):
        for backend, share in shares:
            credit[backend] += share
        chosen = max(credit, key=credit.get)
        credit[chosen] -= total
        order.append(chosen)
    return tuple(order)


@cache
def remaining(backend: str, exclude: frozenset[str]) -> tuple[Voice, ...]:
    """The backend's voices in rotation order without the excluded ones."""
    return tuple(voice for voice in ROTATION[backend] if voice.id not in exclude)


def voice_for(
    index: int,
    say: bool = False,
    rates: Sequence[float] = RATES,
    shares: Mapping[str, int] = SHARES,
    exclude: frozenset[str] = frozenset(),
) -> tuple[str, float]:
    """The voice and rate of item `index`: backends by `shares`, each walking all its voices outside `exclude`
    before repeating one, and a voice meeting every one of `rates` over successive laps. `say` voices take part
    only when asked. The order in which `shares` names the backends does not matter."""
    shares = {**shares, "say": SAY_SHARE} if say else shares
    order = turns(tuple((backend, shares[backend]) for backend in ROTATION if backend in shares))
    lap, slot = divmod(index, len(order))
    backend = order[slot]
    voices = remaining(backend, exclude)
    cycle, pick = divmod(lap * order.count(backend) + order[:slot].count(backend), len(voices))
    return voices[pick].id, rates[(pick + cycle) % len(rates)]


WORD = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)*")
NUMERAL = re.compile(r"(?<!\S)\d+(?=[.,;:!?]*(?:\s|$))")
DIGITS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
SPOKEN_DIGITS = {*DIGITS, "oh"}
CUES = {"dash", "hyphen", "dot", "slash", "backslash", "underscore", "letter", "lowercase", "uppercase", "capital"}
AMBIGUOUS = ("a", "A", "I")  # a word or a letter name, by context
# Three-letter words people say as words when a script writes them in capitals. Kept short on purpose: an
# initialism read as a word is a worse clip than a word spelled out.
SHORT = frozenset(
    "add all and any app bad big bin bit box bug bus but can day dev dir doc end env fix for get git hex hit hot "
    "job key len lib log low map max min mod new nil not now num off old one out pin put ram raw red row run "
    "set six sum tab tag ten the top two use var web yes zip".split()
)


def letter_names(voice: Voice) -> dict[str, str]:
    """How the voice's front end must be shown the letters it would otherwise read as words. espeak-ng reads `eh`
    as the name of A and a lowercase `i` as the stressed name of I. The regional `say` voices read `ay` exactly as
    they read a lone `A`; the other `say` voices read `ay` as `eye`, so they keep the capital."""
    if voice.backend != "say":
        return {"a": "eh", "i": "i"}
    return {"a": "ay" if voice.speaker.endswith(")") else "A", "i": "I"}


@cache
def ordinary() -> frozenset[str]:
    return frozenset(WORDS.read_text(encoding="utf-8").split())


def familiar(word: str) -> bool:
    """Whether a lowercase word, or what a common ending leaves of it, is an ordinary English word."""
    endings = (("", ""), ("s", ""), ("es", ""), ("ies", "y"), ("ed", ""), ("ing", ""))
    return any(word.endswith(end) and word.removesuffix(end) + stem in ordinary() for end, stem in endings)


def written_large(word: str) -> bool:
    """Whether an all-capital word is an ordinary word in capitals rather than an initialism."""
    if not (word.isalpha() and word.isupper()):
        return False
    return word.lower() in SHORT if len(word) == 3 else len(word) > 3 and familiar(word.lower())


def numeral(match: re.Match) -> str:
    digits = match.group()
    if len(digits) == 1 or len(digits) >= 5 or digits[0] == "0":
        return " ".join(DIGITS[int(digit)] for digit in digits)
    return digits


def unit(word: str) -> bool:
    return len(word) == 1 or word.lower() in SPOKEN_DIGITS


def pauses(count: int, seed: str) -> set[int]:
    """Positions in a run of `count` members that a pause follows: none, every one, or uneven groups of 2-4."""
    draw = hashlib.sha256(seed.encode()).digest()
    if draw[0] < 90:
        return set()
    if draw[0] < 154:
        return set(range(count - 1))
    marks, at = set(), -1
    for size in draw[1:]:
        at += 2 + size % 3
        if at >= count - 1:
            break
        marks.add(at)
    return marks


def spelled(words: list[str], joined: list[bool], cued: list[bool]) -> list[range]:
    """The spelled runs: neighbouring units where two or more remain once an edge that reads as a word is left out.
    That is `a`, `A` or `I` when every other unit is a digit word, and `a` before a single unit; a cue word before
    the run keeps its first unit a letter."""
    runs, start = [], 0
    while start < len(words):
        end = start
        while end < len(words) and unit(words[end]) and (end == start or joined[end]):
            end += 1
        first, last = start, end
        if last - first > 1 and words[first] in AMBIGUOUS and not cued[first]:
            rest = words[first + 1 : last]
            if all(len(word) > 1 for word in rest) or words[first] == "a" and len(rest) == 1:
                first += 1
        if last - first > 1 and words[last - 1] in AMBIGUOUS and all(len(word) > 1 for word in words[first : last - 1]):
            last -= 1
        if last - first > 1:
            runs.append(range(first, last))
        start = max(end, start + 1)
    return runs


def speakable(script: str, voice: str, rhythm: str | None = None) -> str:
    """`script` as `voice`'s backend must be shown it to read letters, digits and capitals the way a person
    dictating does. `rhythm` seeds the pauses inside spelled runs; prose is the same with and without it."""
    names = letter_names(VOICES[voice])
    script = NUMERAL.sub(numeral, script)
    found = list(WORD.finditer(script))
    words = [match.group() for match in found]
    gaps = [script[before.end() : after.start()] for before, after in zip(found, found[1:], strict=False)]
    joined = [False, *(gap.isspace() for gap in gaps)]
    opens = [True, *(any(mark in gap for mark in ".!?") for gap in gaps)]
    cued = [False, *(joined[n] and words[n - 1].lower() in CUES for n in range(1, len(words)))]
    spoken, inside = list(words), set()
    for ordinal, run in enumerate(spelled(words, joined, cued)):
        inside.update(run)
        for n in run:
            if len(words[n]) == 1:
                spoken[n] = names.get(words[n].lower(), words[n])
        if rhythm is not None and len(run) > 2:
            for position in pauses(len(run), f"{rhythm}:{ordinal}"):
                spoken[run[position]] += ","
    for n, word in enumerate(words):
        if n in inside:
            continue
        if word == "A" and not opens[n] or word == "a" and cued[n]:
            spoken[n] = names["a"]
        elif written_large(word):
            spoken[n] = word.lower()
    pieces, at = [], 0
    for match, word in zip(found, spoken, strict=True):
        pieces += [script[at : match.start()], word]
        at = match.end()
    return "".join(pieces) + script[at:]


@cache
def espeak() -> ctypes.CDLL:
    """The espeak-ng library, opened for phonemes only: synchronous mode never opens an audio device."""
    import espeakng_loader

    library = ctypes.CDLL(espeakng_loader.get_library_path())
    library.espeak_TextToPhonemes.restype = ctypes.c_char_p
    library.espeak_TextToPhonemes.argtypes = [ctypes.POINTER(ctypes.c_char_p), ctypes.c_int, ctypes.c_int]
    library.espeak_Initialize(2, 0, espeakng_loader.get_data_path().encode(), 0)
    return library


def ipa(text: str, language: str, tie: bool) -> str:
    """espeak-ng's IPA for one stretch without punctuation; `tie` joins diphthongs and affricates with `^`."""
    library = espeak()
    if library.espeak_SetVoiceByName(language.encode()):
        raise SystemExit(f"espeak-ng has no voice {language}")
    cursor, clauses = ctypes.c_char_p(text.encode()), []
    while cursor.value is not None:
        clauses.append(library.espeak_TextToPhonemes(ctypes.byref(cursor), 1, 0x02 | (0x5E80 if tie else 0)).decode())
    return re.sub(r"\([a-z-]+\)", "", " ".join(clause.strip() for clause in clauses))


MISAKI = (
    ("ʔˌn\u0329", "ʔn"), ("ʔn\u0329", "ʔn"), ("a^ɪ", "I"), ("a^ʊ", "W"), ("d^ʒ", "ʤ"), ("e^ɪ", "A"), ("t^ʃ", "ʧ"),
    ("ɔ^ɪ", "Y"), ("ə^l", "ᵊl"), ("ʲo", "jo"), ("ʲə", "jə"), ("ʲ", ""), ("ɚ", "əɹ"), ("r", "ɹ"), ("x", "k"),
    ("ç", "k"), ("ɐ", "ə"), ("ɬ", "l"), ("\u0303", ""),
)  # fmt: skip
MISAKI_REGION = {
    True: (("e^ə", "ɛː"), ("i^ə", "ɪə"), ("iə", "ɪə"), ("ə^ʊ", "Q")),
    False: (("o^ʊ", "O"), ("ɜːɹ", "ɜɹ"), ("ɜː", "ɜɹ"), ("ɪə", "iə"), ("ː", "")),
}
KOKORO_SPAN = 250  # symbols per inference: Kokoro is weak on short input and rushes long input


def kokoro_symbols(sound: str, british: bool) -> str:
    """Tied espeak-ng IPA in the symbols Kokoro v1.0 was trained on, as misaki's English fallback folds them. Unlike
    misaki, the British centring diphthongs are folded before the lone `e`, and a doubled `ɹ` is single, which is
    how the model's own lexicons write both."""
    for old, new in (*MISAKI, *MISAKI_REGION[british], ("e", "A"), ("o", "ɔ"), ("ɾ", "T"), ("ʔ", "t"), ("^", "")):
        sound = sound.replace(old, new)
    return re.sub(r"(\S)\u0329", r"ᵊ\1", sound).replace("ɹɹ", "ɹ")


def phonemes(text: str, voice: Voice) -> list[str]:
    """`text` as phoneme strings in the alphabet of the voice's model, one per inference: a sentence each for the
    VITS models, which were trained on single sentences, and for Kokoro as many sentences as fit `KOKORO_SPAN`."""
    kokoro = voice.backend == "kokoro"
    british = kokoro and voice.accent == "british"
    stretches = re.split(r"([,;:.!?])[,;:.!?]*(?:\s+|$)", text)
    sentences = [""]
    for stretch, mark in zip(stretches[::2], [*stretches[1::2], ""], strict=True):
        if stretch.strip():
            sound = ipa(stretch, "en" if british else "en-us", kokoro)
            if kokoro:
                sound = kokoro_symbols(sound, british)
            elif voice.backend == "libritts":  # Piper decomposes, and this voice has no syllabic mark
                sound = unicodedata.normalize("NFD", sound).replace("\u0329", "")
            sentences[-1] += sound
        sentences[-1] += mark + " "
        if mark in (".", "!", "?"):
            sentences.append("")
    packed = []
    for sentence in filter(None, map(str.strip, sentences)):
        if kokoro and packed and len(packed[-1]) + len(sentence) < KOKORO_SPAN:
            packed[-1] += " " + sentence
        else:
            packed.append(sentence)
    return packed


@cache
def engine(backend: str, noise: Noise = None):
    """The backend's model, loaded once per process after its files are rehashed. `noise` replaces the sampling
    noise of the `NOISE_BACKEND` voice and changes no other model."""
    import sherpa_onnx

    model, folder = MODELS[backend], DATA / backend
    if altered := [pin.name for pin in model.files if not intact(folder / pin.name, pin)]:
        raise SystemExit(f"{backend}: {', '.join(altered)} missing or altered in {folder}; run fetch")
    network, tokens = (str(folder / pin.name) for pin in model.files[:2])
    if model.family == "kokoro":
        voices = str(folder / "voices.bin")
        family = {"kokoro": sherpa_onnx.OfflineTtsKokoroModelConfig(model=network, voices=voices, tokens=tokens)}
    else:
        asked = {"noise_scale": noise[0], "noise_scale_w": noise[1]} if noise and backend == NOISE_BACKEND else {}
        family = {"vits": sherpa_onnx.OfflineTtsVitsModelConfig(model=network, tokens=tokens, **asked)}
    return sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(**family)))


def say(text: str, name: str, rate: float) -> np.ndarray:
    """`say` writes to a file and never to the speakers when given `-o`."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "say.wav"
        command = ["say", "-v", name, "-r", str(round(SAY_WPM * rate)), "-o", target, "--data-format=LEI16@16000"]
        subprocess.run(command, input=text, text=True, check=True)
        return sf.read(target, dtype="float32")[0]


def engine_speed(backend: str, rate: float) -> float:
    """The speed to ask an engine for so that a clip lasts 1/rate as long as at rate 1, when only `STRETCH` of it
    follows the setting."""
    share = STRETCH[backend]
    return share / (1 / rate - 1 + share)


def render(text: str, voice: str, rate: float, noise: Noise = None) -> np.ndarray:
    """`text`, already `speakable`, in `voice` at `rate` as 16 kHz mono samples."""
    spec = VOICES[voice]
    if spec.backend == "say":
        return say(text, spec.speaker, rate)
    import sherpa_onnx
    import soxr

    config = sherpa_onnx.GenerationConfig()
    config.sid, config.speed = spec.speaker, engine_speed(spec.backend, rate)
    config.phoneme_codepoints = [[ord(symbol) for symbol in sentence] for sentence in phonemes(text, spec)]
    audio = engine(spec.backend, noise).generate("", config)
    if not audio.samples:  # sherpa-onnx reports a failed synthesis as empty audio, not as an error
        raise RuntimeError(f"{voice} produced no audio for {text!r}")
    return soxr.resample(np.asarray(audio.samples, dtype=np.float32), audio.sample_rate, SAMPLE_RATE, quality="HQ")


def write(path: Path, samples: np.ndarray) -> float:
    """A PCM16 WAV that exists only once it is complete; returns its seconds."""
    partial = path.with_name(path.name + ".partial")
    sf.write(partial, samples, SAMPLE_RATE, subtype="PCM_16", format="WAV")
    partial.replace(path)
    return len(samples) / SAMPLE_RATE


def synthesize(text: str, voice: str, path: Path, rate: float = 1.0, noise: Noise = None) -> float:
    """Write `text` in `voice` to `path` as 16 kHz mono PCM16 WAV and return its seconds. Never plays audio."""
    return write(path, render(text, voice, rate, noise))


def phrases(text: str, seed: str) -> list[str]:
    """`text` in the stretches a speaker says between pauses. A stretch ends at punctuation once it has two words,
    or after a seeded count of `PHRASE` words unless the next word ends at punctuation, and a last lone word joins
    the stretch before it. A stretch that stops mid-sentence without punctuation gets a comma, so that the model
    reads a clause that goes on."""
    draw = random.Random(seed)
    words = text.split()
    found, size = [[]], draw.randint(*PHRASE)
    for word, ahead in zip(words, [*words[1:], "."], strict=True):
        found[-1].append(word)
        if word[-1] in MARKS and len(found[-1]) > 1 or len(found[-1]) >= size and ahead[-1] not in MARKS:
            found.append([])
            size = draw.randint(*PHRASE)
    if len(found) > 1 and len(found[-1]) < 2:
        found[-2:] = [found[-2] + found[-1]]
    spoken = [" ".join(stretch) for stretch in found]
    return [phrase if phrase[-1] in MARKS else phrase + "," for phrase in spoken[:-1]] + spoken[-1:]


def silence(seconds: float) -> np.ndarray:
    return np.zeros(round(seconds * SAMPLE_RATE), dtype=np.float32)


def synthesize_sentences(
    sentences: list[str],
    voice: str,
    path: Path,
    rate: float = 1.0,
    seed: str = "",
    pauses: bool = False,
    noise: Noise = None,
) -> float:
    """One clip from `sentences`, each rendered alone at a speed within 4.5% of `rate` and joined by silences of
    0.15-0.9 s, mostly short, both fixed by `seed`: a long item paced unevenly, as people pace one. With `pauses`
    a sentence is rendered phrase by phrase at its one speed, with 0.05-0.6 s of silence, mostly short, between
    its phrases."""
    draw = random.Random(seed)
    pieces = []
    for n, sentence in enumerate(sentences):
        if pieces:
            pieces.append(silence(0.15 + 0.75 * draw.random() ** 2))
        speed = rate * draw.uniform(0.96, 1.045)
        for m, phrase in enumerate(phrases(sentence, f"{seed}:{n}") if pauses else [sentence]):
            if m:
                pieces.append(silence(0.05 + 0.55 * draw.random() ** 2))
            pieces.append(render(phrase, voice, speed, noise))
    return write(path, np.concatenate(pieces))


def fetch() -> None:
    for name, model in MODELS.items():
        folder = DATA / name
        folder.mkdir(parents=True, exist_ok=True)
        missing = [pin for pin in model.files if not intact(folder / pin.name, pin)]
        if missing:
            archive = folder / model.archive.name
            if not intact(archive, model.archive):
                url = f"{SOURCE}/{model.archive.name}"
                with urlopen(url, timeout=60) as response:
                    write_verified(response, archive, model.archive, url)
            unpack(archive, folder, missing)
            archive.unlink()
        megabytes = model.archive.size / 1e6
        print(f"{name}: {len(model.files)} files verified, {len(missing)} unpacked from {megabytes:.1f} MB")
    (DATA / "NOTICE.txt").write_text(NOTICE, encoding="utf-8")


def show() -> None:
    for voice in VOICES.values():
        print(f"{voice.id:20} {voice.backend:9} {voice.accent or '-':15} {voice.sex or '-'}  {voice.licence}")
    for backend, voices in ROTATION.items():
        sexes = Counter(voice.sex for voice in voices)
        labels = Counter(voice.accent or "unlabelled" for voice in voices)
        accents = ", ".join(f"{accent} {count}" for accent, count in labels.items())
        unsexed = f", {sexes['']} of unlabelled sex" if sexes[""] else ""
        print(f"{backend}: {len(voices)} voices, {sexes['f']} female, {sexes['m']} male{unsexed}; accent {accents}")


def speak(task: tuple[str, str | list[str], str, float, str, bool, Noise]) -> tuple[dict, float]:
    """One clip's manifest fields and the seconds its synthesis took, model loading aside. A clip already on disk
    is kept."""
    item, script, voice, rate, target, pauses, noise = task
    path = Path(target)
    if VOICES[voice].backend != "say" and not path.exists():
        engine(VOICES[voice].backend, noise)
    begin = time.perf_counter()
    if path.exists():
        seconds = sf.info(path).duration
    elif isinstance(script, str) and not pauses:
        seconds = synthesize(speakable(script, voice, item), voice, path, rate, noise)
    elif isinstance(script, str):
        seconds = synthesize_sentences([speakable(script, voice, item)], voice, path, rate, item, pauses, noise)
    else:
        lines = [speakable(sentence, voice, f"{item}:{n}") for n, sentence in enumerate(script)]
        seconds = synthesize_sentences(lines, voice, path, rate, item, pauses, noise)
    spent = time.perf_counter() - begin
    clip = {"id": item, "split": "train", "audio_path": target, **_audio_identity(path), "audio_s": round(seconds, 3)}
    return clip, spent


def clips(tasks: list[tuple], workers: int) -> Iterator[tuple[dict, float]]:
    """Each task's clip and seconds, in order. A worker's memory grows with every clip it speaks, so the workers
    are replaced by fresh processes after `RECYCLE` clips each."""
    if workers == 1:
        yield from map(speak, tasks)
        return
    span = workers * RECYCLE
    for start in range(0, len(tasks), span):
        with ProcessPoolExecutor(workers) as pool:
            yield from pool.map(speak, tasks[start : start + span], chunksize=4)


def script(row: dict, field: str) -> str | list[str]:
    """What to speak: the row's sentences one at a time where it lists them, else the field as it stands."""
    if "sentences" in row:
        return [sentence[field] for sentence in row["sentences"]]
    return row[field]


def split_shares(text: str) -> dict[str, int]:
    """`libritts=4,vctk=6,kokoro=10` as shares in the registry's backend order; a backend left out takes no part."""
    given = {backend: int(share) for backend, share in (pair.split("=") for pair in text.split(","))}
    if not (given.keys() <= MODELS.keys() and all(share > 0 for share in given.values())):
        raise argparse.ArgumentTypeError(f"shares are positive whole numbers for {', '.join(MODELS)}")
    return {backend: given[backend] for backend in MODELS if backend in given}


def listed(path: Path) -> frozenset[str]:
    """The voice ids in a JSON list or in a text file that separates them by whitespace."""
    text = path.read_text(encoding="utf-8")
    names = json.loads(text) if text.lstrip().startswith("[") else text.split()
    if unknown := sorted(set(names) - VOICES.keys()):
        raise SystemExit(f"{path} names voices that do not exist: {', '.join(unknown)}")
    return frozenset(names)


def vits_noise(text: str) -> tuple[float, float]:
    scale, width = (float(value) for value in text.split(","))
    return scale, width


def synth(args: argparse.Namespace) -> None:
    rows = read_jsonl(args.input)[: args.limit]
    names = [row.get("id") or f"{args.input.stem}-{index:06d}" for index, row in enumerate(rows)]
    if len(set(names)) != len(names):
        raise SystemExit(f"{args.input} repeats an id")
    exclude = listed(args.exclude_voices) if args.exclude_voices else frozenset()
    shares = {**args.shares, "say": SAY_SHARE} if args.say else args.shares
    if emptied := [backend for backend in shares if not remaining(backend, exclude)]:
        raise SystemExit(f"every voice of {', '.join(emptied)} is excluded: leave it out of --shares")
    if args.vits_noise and NOISE_BACKEND not in shares:
        raise SystemExit(f"--vits-noise changes {NOISE_BACKEND} only, which has no share")
    args.output.mkdir(parents=True, exist_ok=True)
    tasks = []
    for index, (name, row) in enumerate(zip(names, rows, strict=True)):
        voice, rate = voice_for(index, False, args.rates, shares, exclude)
        target = str(args.output / f"{name}.wav")
        tasks.append((name, script(row, args.field), voice, rate, target, args.pace == "pauses", args.vits_noise))
    tally = Counter()
    begin = time.perf_counter()
    partial = args.manifest.with_name(args.manifest.name + ".partial")
    with partial.open("w", encoding="utf-8") as handle:
        for row, task, (clip, seconds) in zip(rows, tasks, clips(tasks, args.workers), strict=True):
            reference = row[args.reference]
            clip["reference"] = reference if isinstance(reference, str) else " ".join(reference)
            clip["voice"], clip["rate"] = task[2], task[3]
            handle.write(json.dumps(clip, ensure_ascii=False) + "\n")
            backend = VOICES[task[2]].backend
            said = task[1] if isinstance(task[1], str) else " ".join(task[1])
            tally[backend, "clips"] += 1
            tally[backend, "busy"] += seconds
            tally[backend, "audio"] += clip["audio_s"]
            tally[backend, "words"] += len(said.split())
    partial.replace(args.manifest)
    wall = time.perf_counter() - begin
    for backend in dict.fromkeys(backend for backend, _ in tally):
        count, busy, audio, words = (tally[backend, key] for key in ("clips", "busy", "audio", "words"))
        tempo, cost = f"{words / audio:.2f} words per second", f"{busy / count:.2f} s per clip, RTF {busy / audio:.3f}"
        print(f"{backend}: {count} clips, {audio:.1f} s of audio, {tempo}, {cost}")
    audio, words = (sum(tally[key] for key in tally if key[1] == kind) for kind in ("audio", "words"))
    tempo, cost = f"{words / audio:.2f} words per second", f"in {wall:.1f} s with {args.workers} workers"
    allotted = ",".join(f"{backend}={share}" for backend, share in shares.items())
    noise = "{:g},{:g} on {}".format(*args.vits_noise, NOISE_BACKEND) if args.vits_noise else "default"
    settings = f"shares {allotted}, {len(exclude)} voices excluded, pace {args.pace}, vits noise {noise}"
    print(f"{len(rows)} clips, {audio:.1f} s of audio, {tempo}, {cost}; {settings}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="every voice with its backend, accent, sex and licence")
    commands.add_parser("fetch", help="download and verify the three models, 603 MB")
    run = commands.add_parser("synth", help="speak one clip per row")
    run.add_argument("--input", type=Path, required=True)
    run.add_argument("--field", required=True, help="the layer to speak, of the row or of each of its sentences")
    run.add_argument("--reference", default="canonical", help="the field copied to the manifest as the target")
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--manifest", type=Path, required=True)
    rates = {"type": lambda text: tuple(float(rate) for rate in text.split(",")), "default": RATES}
    run.add_argument("--rates", **rates, help="paces to walk, comma-separated; 0.66 lasts 1.5 times as long as 1")
    run.add_argument("--shares", type=split_shares, default=SHARES, help="backend=share,...; default 10, 6 and 4")
    run.add_argument("--exclude-voices", type=Path, help="a JSON list or text file of voice ids never to use")
    pace = "`pauses` says a sentence phrase by phrase with 0.05-0.6 s of silence between; rates still set the speed"
    run.add_argument("--pace", choices=("speed", "pauses"), default="speed", help=pace)
    noise = f"SCALE,WIDTH: the acoustic and duration noise of the {NOISE_BACKEND} voice, 0.667,0.8 when left out"
    run.add_argument("--vits-noise", type=vits_noise, help=noise)
    run.add_argument("--limit", type=int)
    run.add_argument("--workers", type=int, default=1,
                     help="processes; each holds the models it meets and grows as it speaks, 2.3 GB after two "
                          f"minutes and 4.2 GB after 45, so each is replaced after {RECYCLE} clips")
    run.add_argument("--say", action="store_true", help="also use macOS voices: personal, non-commercial use only")
    args = parser.parse_args(argv)
    {"list": show, "fetch": fetch, "synth": lambda: synth(args)}[args.command]()


if __name__ == "__main__":
    main()
