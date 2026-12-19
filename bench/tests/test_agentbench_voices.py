import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

AGENTBENCH = Path(__file__).resolve().parents[1] / "agentbench"
sys.path.insert(0, str(AGENTBENCH))
import voices  # noqa: E402

ESPEAK, KOKORO, SAY = "libritts-000", "kokoro-bf_emma", "say-samantha"


@pytest.mark.parametrize(
    ("script", "espeak", "say"),
    [
        ("spelled T A R A V O S S, because", "spelled T eh R eh V O S S, because", "spelled T A R A V O S S, because"),
        ("at be simple dot A I too", "at be simple dot eh i too", "at be simple dot A I too"),
        ("dash A then dash a and dash p", "dash eh then dash eh and dash p", "dash A then dash A and dash p"),
        ("ticket seven A is plan A", "ticket seven eh is plan eh", "ticket seven A is plan A"),
        ("the I D is x a b nine", "the i D is x eh b nine", "the I D is x A b nine"),
        ("commit a three f nine c one e", "commit eh three f nine c one e", "commit A three f nine c one e"),
    ],
)
def test_letters_are_shown_to_each_backend_as_letter_names(script, espeak, say):
    assert voices.speakable(script, ESPEAK) == voices.speakable(script, KOKORO) == espeak
    assert voices.speakable(script, SAY) == say
    assert voices.speakable(script, "say-eddy-uk") == say.replace("A", "ay")


@pytest.mark.parametrize("voice", [ESPEAK, SAY])
def test_articles_and_pronouns_beside_units_stay_words(voice):
    script = (
        "A customer gave a book to a friend. A one time code, one a day. I one hundred percent agree, "
        "and a B tree is a p value away. Extension one one eight I will check."
    )
    assert voices.speakable(script, voice) == script


@pytest.mark.parametrize(
    ("script", "spoken"),
    [
        ("call 4 1 5 5 5 5 now", "call four one five five five five now"),
        (
            "code 02139 or 91101, suite 88 at 1200 Aster.",
            "code zero two one three nine or nine one one zero one, suite 88 at 1200 Aster.",
        ),
        ("v3 dot 1 dot 9, build 3.1.9 on 10.42.0.0/16", "v3 dot one dot nine, build 3.1.9 on 10.42.0.0/16"),
    ],
)
def test_separate_digits_and_long_numerals_are_read_digit_by_digit(script, spoken):
    assert voices.speakable(script, ESPEAK) == voices.speakable(script, SAY) == spoken


def test_capital_cue_words_are_lowercased_while_initialisms_and_symbol_words_stay():
    script = "INPUT then DROP the ZONE, MAX underscore RETRIES; the URL, API, IDE, HTTP and UUID stay, double dash dot"
    spoken = "input then drop the zone, max underscore retries; the URL, API, IDE, HTTP and UUID stay, double dash dot"
    assert voices.speakable(script, ESPEAK) == voices.speakable(script, SAY) == spoken


def test_rhythm_varies_pauses_inside_spelled_runs_only_and_is_fixed_by_the_seed():
    prose = ", and keep the ordinary words exactly as they are, please."
    script = "Enter T A R A V O S S then call four one five five five five" + prose
    plain = voices.speakable(script, ESPEAK)
    variants = {voices.speakable(script, ESPEAK, f"item-{n}") for n in range(60)}
    assert len(variants) > 10
    assert plain in variants
    for variant in variants:
        assert variant.endswith(prose)
        assert variant.replace(",", "") == plain.replace(",", "")
        assert ", then" not in variant and "Enter," not in variant
    assert voices.speakable(script, ESPEAK, "item-3") == voices.speakable(script, ESPEAK, "item-3")
    assert {voices.speakable("So" + prose, ESPEAK, f"item-{n}") for n in range(60)} == {"So" + prose}


def test_voice_for_is_the_same_in_another_process_with_another_hash_seed():
    here = [list(voices.voice_for(index, say)) for say in (False, True) for index in range(300)]
    code = (
        f"import json, sys; sys.path.insert(0, {str(AGENTBENCH)!r}); import voices; "
        "print(json.dumps([voices.voice_for(index, say) for say in (False, True) for index in range(300)]))"
    )
    for seed in ("1", "2"):
        options = {"env": os.environ | {"PYTHONHASHSEED": seed}, "capture_output": True, "text": True, "check": True}
        there = subprocess.run([sys.executable, "-c", code], **options)
        assert json.loads(there.stdout) == here


def test_voice_for_walks_every_cleared_voice_by_share_before_repeating_one_and_never_a_system_voice():
    picks = [voices.voice_for(index) for index in range(20 * 91)]
    backends = Counter(voices.VOICES[voice].backend for voice, _ in picks)
    assert backends == {"libritts": 910, "vctk": 546, "kokoro": 364}
    libritts = [voice for voice, _ in picks if voice.startswith("libritts")]
    assert len(set(libritts[:904])) == 904
    assert {voice for voice, _ in picks} == {voice.id for voice in voices.VOICES.values() if voice.backend != "say"}
    assert all(first != second for (first, _), (second, _) in zip(picks, picks[1:], strict=False))
    assert Counter(rate for _, rate in picks).keys() == set(voices.RATES)


def test_voice_for_gives_a_voice_every_rate_over_its_laps_and_system_voices_only_on_request():
    kokoro = [pick for pick in map(voices.voice_for, range(20 * 35)) if pick[0].startswith("kokoro")]
    rates = {voice: {rate for name, rate in kokoro if name == voice} for voice, _ in kokoro}
    assert len(rates) == 28 and all(seen == set(voices.RATES) for seen in rates.values())
    asked = Counter(voices.VOICES[voices.voice_for(index, say=True)[0]].backend for index in range(22 * 14))
    assert asked == {"libritts": 140, "vctk": 84, "kokoro": 56, "say": 28}
    assert "non-commercial" in voices.VOICES[SAY].licence


def test_voice_assignment_without_shares_or_exclusions_is_the_one_earlier_clips_were_made_with():
    pinned = {
        False: "a8bbd3b2f8250f38605ba8d204f59c713d3ef18d3cd75a4556cb482a08e51430",
        True: "72a86cabfb45aac510eeffcf41067079e55c170eab0f41fddf65995ce3d1b864",
    }
    for say, digest in pinned.items():
        picks = [voices.voice_for(index, say) for index in range(5000)]
        assert hashlib.sha256(json.dumps(picks).encode()).hexdigest() == digest


def test_shares_set_how_often_each_backend_speaks_whatever_order_names_them():
    shares = {"kokoro": 10, "libritts": 4, "vctk": 6}
    picks = [voices.voice_for(index, shares=shares) for index in range(20 * 30)]
    assert Counter(voices.VOICES[voice].backend for voice, _ in picks[:20]) == {"libritts": 4, "vctk": 6, "kokoro": 10}
    assert Counter(voices.VOICES[voice].backend for voice, _ in picks) == {"libritts": 120, "vctk": 180, "kokoro": 300}
    assert picks == [voices.voice_for(index, shares=dict(sorted(shares.items()))) for index in range(20 * 30)]
    assert {voices.voice_for(index, shares={"kokoro": 1})[0][:6] for index in range(60)} == {"kokoro"}


def test_excluded_voices_are_never_used_and_every_other_voice_keeps_its_turn():
    plain = [voices.voice_for(index)[0] for index in range(20 * 30)]
    exclude = frozenset([*[voice for voice in plain if voice.startswith("kokoro")][:5], "libritts-480"])
    picks = [voices.voice_for(index, exclude=exclude)[0] for index in range(20 * 30)]
    assert exclude.isdisjoint(picks)
    assert [voices.VOICES[voice].backend for voice in picks] == [voices.VOICES[voice].backend for voice in plain]
    kokoro = [voice for voice in picks if voice.startswith("kokoro")]
    assert len(set(kokoro[:23])) == 23 and kokoro[23:46] == kokoro[:23]
    vctk = [voice for voice in picks if voice.startswith("vctk")]
    assert vctk == [voice for voice in plain if voice.startswith("vctk")]
    assert len({voice for voice in picks if voice.startswith("libritts")}) == 300


def test_voice_for_gives_every_voice_each_of_the_rates_it_is_given_in_equal_measure():
    slow = (0.5, 0.66, 0.8)
    picks = [voices.voice_for(index, rates=slow) for index in range(20 * 21)]
    assert [voice for voice, _ in picks] == [voices.voice_for(index)[0] for index in range(20 * 21)]
    kokoro = [pick for pick in picks if pick[0].startswith("kokoro")]
    assert all({rate for name, rate in kokoro if name == voice} == set(slow) for voice, _ in kokoro)
    for backend, share in voices.SHARES.items():
        rates = Counter(rate for voice, rate in picks if voices.VOICES[voice].backend == backend)
        assert rates == dict.fromkeys(slow, share * 7)


@pytest.mark.parametrize("rate", [0.5, 0.66, 0.95, 1.1])
def test_engine_speed_makes_up_for_the_part_of_a_clip_that_ignores_the_setting(rate):
    for backend, share in voices.STRETCH.items():
        lasting = share / voices.engine_speed(backend, rate) + 1 - share
        assert lasting == pytest.approx(1 / rate)
    assert voices.engine_speed("kokoro", rate) == pytest.approx(rate)
    assert (voices.engine_speed("libritts", rate) < rate) == (rate < 1)


def test_kokoro_symbols_fold_diphthongs_before_single_vowels():
    assert voices.kokoro_symbols("dˈe^ɪ ɡˈo^ʊ bˈɜːd wˈɔːɾɚ d^ʒˈɔ^ɪ", british=False) == "dˈA ɡˈO bˈɜɹd wˈɔTəɹ ʤˈY"
    assert voices.kokoro_symbols("ɡˈə^ʊ kˈe^ə nˈi^ə bˈɜːd", british=True) == "ɡˈQ kˈɛː nˈɪə bˈɜːd"


def test_phonemes_keep_punctuation_and_split_sentences_for_vits_but_pack_them_for_kokoro(monkeypatch):
    monkeypatch.setattr(voices, "ipa", lambda text, language, tie: text.upper() + {"en-us": "-", "en": "+"}[language])
    text = "One. Two, three! Four"
    assert voices.phonemes(text, voices.VOICES[ESPEAK]) == ["ONE-.", "TWO-, THREE-!", "FOUR-"]
    assert voices.phonemes(text, voices.VOICES[KOKORO]) == ["ONE+. TWO+, THREE+! FOUR+"]
    long = " ".join(f"Sentence number {n} is here." for n in range(12))
    packed = voices.phonemes(long, voices.VOICES[KOKORO])
    assert len(packed) > 1 and all(len(piece) < voices.KOKORO_SPAN and piece.endswith(".") for piece in packed)


@pytest.fixture
def rendered(tmp_path, monkeypatch):
    """A scratch working directory and a fake voice with no model: half a second of tone per call, recorded."""
    monkeypatch.chdir(tmp_path)
    calls = []

    def render(text, voice, rate, noise=None):
        calls.append((text, voice, rate))
        return np.full(8000, 0.25, dtype=np.float32)

    monkeypatch.setattr(voices, "render", render)
    monkeypatch.setattr(voices, "engine", lambda backend, noise=None: None)
    return calls


def run(rows, *extra):
    Path("in.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    command = ["synth", "--input", "in.jsonl", "--field", "acoustic", "--output", "wav", "--manifest", "out.jsonl"]
    voices.main([*command, *extra])
    return [json.loads(line) for line in Path("out.jsonl").read_text(encoding="utf-8").splitlines()]


def test_synth_writes_a_training_manifest_that_pins_each_clip_and_resumes_without_speaking_again(rendered):
    layered = [{"acoustic": "Spell T A R A.", "canonical": "TARA."}, {"acoustic": "Then stop.", "canonical": "Stop."}]
    rows = [
        {"id": "a", "acoustic": "dash A one", "canonical": "-A 1"},
        {"acoustic": ["Spell T A R A.", "Then stop.", "Thanks."], "canonical": ["TARA.", "Then stop.", "Thanks."]},
        {"id": "c", "acoustic": "Spell T A R A. Then stop.", "canonical": "TARA. Stop.", "sentences": layered},
    ]
    manifest = run(rows)
    fields = {"id", "split", "audio_path", "audio_sha256", "audio_bytes", "audio_s", "reference", "voice", "rate"}
    assert all(set(row) == fields and row["split"] == "train" for row in manifest)
    assert [row["id"] for row in manifest] == ["a", "in-000001", "c"]
    assert [row["reference"] for row in manifest] == ["-A 1", "TARA. Then stop. Thanks.", "TARA. Stop."]
    assert [(row["voice"], row["rate"]) for row in manifest] == [voices.voice_for(index) for index in range(3)]
    last = manifest[2]["voice"]
    assert [text for text, _, _ in rendered[-2:]] == [
        voices.speakable("Spell T A R A.", last, "c:0"),
        voices.speakable("Then stop.", last, "c:1"),
    ]
    for row in manifest:
        data = Path(row["audio_path"]).read_bytes()
        assert (len(data), hashlib.sha256(data).hexdigest()) == (row["audio_bytes"], row["audio_sha256"])
        info = sf.info(row["audio_path"])
        assert (info.samplerate, info.channels, info.subtype) == (16_000, 1, "PCM_16")
        assert info.duration == pytest.approx(row["audio_s"], abs=1e-3)
    voice, rate = manifest[0]["voice"], manifest[0]["rate"]
    assert rendered[0] == (voices.speakable("dash A one", voice, "a"), voice, rate)
    assert manifest[0]["audio_s"] == 0.5
    spoken = len(rendered)
    assert run(rows) == manifest
    assert len(rendered) == spoken


def test_synth_walks_the_given_rates_and_logs_each_backends_words_per_second(rendered, capsys):
    rows = [{"acoustic": text, "canonical": text} for text in ("dash A one", "one two three four", "stop")]
    manifest = run(rows, "--rates", "0.5,0.66")
    given = [voices.voice_for(index, rates=(0.5, 0.66)) for index in range(3)]
    assert [(row["voice"], row["rate"]) for row in manifest] == given
    assert [(voice, rate) for _, voice, rate in rendered] == given
    log = capsys.readouterr().out
    assert "libritts: 1 clips, 0.5 s of audio, 6.00 words per second" in log
    assert "vctk: 1 clips, 0.5 s of audio, 8.00 words per second" in log
    assert "3 clips, 1.5 s of audio, 5.33 words per second" in log


def test_synth_takes_shares_and_an_exclusion_list_in_either_form_and_logs_both(rendered, capsys):
    rows = [{"acoustic": "stop", "canonical": "stop"} for _ in range(6)]
    exclude = frozenset(voices.voice_for(index, shares={"libritts": 1, "kokoro": 2})[0] for index in range(2))
    Path("skip.json").write_text(json.dumps(sorted(exclude)), encoding="utf-8")
    Path("skip.txt").write_text("\n".join(sorted(exclude)) + "\n", encoding="utf-8")
    manifest = run(rows, "--shares", "kokoro=2,libritts=1", "--exclude-voices", "skip.json")
    given = [voices.voice_for(index, shares={"libritts": 1, "kokoro": 2}, exclude=exclude) for index in range(6)]
    assert [(row["voice"], row["rate"]) for row in manifest] == given
    assert exclude.isdisjoint(row["voice"] for row in manifest)
    assert "shares libritts=1,kokoro=2, 2 voices excluded, pace speed, vits noise default" in capsys.readouterr().out
    assert run(rows, "--shares", "kokoro=2,libritts=1", "--exclude-voices", "skip.txt") == manifest


REFUSED = [
    ["--shares=kokoro=0"],
    ["--shares=piper=3"],
    ["--exclude-voices=typo"],
    ["--exclude-voices=all"],
    ["--vits-noise=0.4"],
    ["--vits-noise=0.4,0.6", "--shares=vctk=6,kokoro=10"],
]


@pytest.mark.parametrize("settings", REFUSED)
def test_settings_that_cannot_be_met_are_refused_before_anything_is_spoken(rendered, settings):
    Path("typo").write_text("libritts-9999\n", encoding="utf-8")
    Path("all").write_text(" ".join(voice for voice in voices.VOICES if voice.startswith("kokoro")), encoding="utf-8")
    with pytest.raises(SystemExit):
        run([{"acoustic": "x", "canonical": "x"}], *settings)
    assert rendered == [] and not Path("out.jsonl").exists()


def test_phrases_keep_every_word_in_stretches_that_end_at_punctuation_or_a_seeded_count():
    text = "Enter the name as T eh R eh, V O S S, then run kubectl get pods dash n staging and call four one five."
    seen = set()
    for n in range(40):
        found = voices.phrases(text, f"item-{n}")
        seen.add(tuple(found))
        assert " ".join(found).replace(",", "") == text.replace(",", "")
        assert all(2 <= len(phrase.split()) <= voices.PHRASE[1] + 2 and phrase[-1] in ",." for phrase in found)
        assert found[-1].endswith("five.") and any(phrase.endswith("R eh,") for phrase in found)
        assert sum(phrase.endswith("S S,") for phrase in found) == 1
    assert len(seen) > 10
    assert voices.phrases(text, "item-3") == voices.phrases(text, "item-3")
    assert voices.phrases("Thanks.", "item-3") == ["Thanks."]
    assert voices.phrases("push it to main", "item-3")[-1].endswith("main")


def test_paused_sentences_are_said_phrase_by_phrase_at_one_speed_with_seeded_gaps(rendered):
    sentences = ["Call four one five five five five oh one zero one and ask for Mira Okafor, then stop.", "Thanks."]
    seconds = voices.synthesize_sentences(sentences, ESPEAK, Path("paused.wav"), 0.9, "item-1", pauses=True)
    spoken = [text for text, _, _ in rendered]
    assert spoken == [*voices.phrases(sentences[0], "item-1:0"), "Thanks."] and len(spoken) > 3
    speeds = [rate for _, _, rate in rendered]
    assert len(set(speeds[:-1])) == 1 and speeds[-1] != speeds[0]
    assert all(abs(rate / 0.9 - 1) < 0.046 for rate in speeds)
    samples, _ = sf.read("paused.wav", dtype="float32")
    quiet = [len(gap) / 16_000 for gap in "".join("s" if value else " " for value in samples).split("s") if gap]
    assert len(quiet) == len(spoken) - 1 and seconds == pytest.approx(0.5 * len(spoken) + sum(quiet))
    assert all(0.05 <= gap <= 0.6 for gap in quiet[:-1]) and 0.15 <= quiet[-1] <= 0.9
    again = voices.synthesize_sentences(sentences, ESPEAK, Path("again.wav"), 0.9, "item-1", pauses=True)
    other = voices.synthesize_sentences(sentences, ESPEAK, Path("other.wav"), 0.9, "item-2", pauses=True)
    assert again == seconds != other


def test_synth_with_paused_pace_speaks_phrases_of_plain_and_layered_rows_and_says_so_in_the_log(rendered, capsys):
    text = "Call four one five five five five oh one zero one and ask for Mira."
    layered = [{"acoustic": text, "canonical": "x"}, {"acoustic": "Then stop.", "canonical": "y"}]
    rows = [{"id": "a", "acoustic": text, "canonical": "x"}, {"id": "b", "canonical": "x y", "sentences": layered}]
    first, second = (row["voice"] for row in run(rows, "--pace", "pauses"))
    assert [spoken for spoken, _, _ in rendered] == [
        *voices.phrases(voices.speakable(text, first, "a"), "a:0"),
        *voices.phrases(voices.speakable(text, second, "b:0"), "b:0"),
        "Then stop.",
    ]
    assert "pace pauses" in capsys.readouterr().out


def test_synth_hands_the_vits_noise_to_every_clip_on_every_path_and_logs_it(rendered, monkeypatch, capsys):
    heard = []

    def render(text, voice, rate, noise=None):
        heard.append(noise)
        return np.full(160, 0.25, dtype=np.float32)

    def rows(name):
        layered = [{"acoustic": "One two.", "canonical": "x"}, {"acoustic": "Three.", "canonical": "y"}]
        return [
            {"id": name, "acoustic": "One two.", "canonical": "x"},
            {"id": f"{name}-layered", "canonical": "x y", "sentences": layered},
        ]

    monkeypatch.setattr(voices, "render", render)
    run(rows("tuned"), "--vits-noise", "0.4,0.6")
    run(rows("paused"), "--vits-noise", "0.4,0.6", "--pace", "pauses")
    assert len(heard) == 6 and set(heard) == {(0.4, 0.6)}
    assert capsys.readouterr().out.count("vits noise 0.4,0.6 on libritts") == 2
    run(rows("plain"))
    assert heard[6:] == [None] * 3


def test_sentences_are_joined_by_seeded_short_silences_at_seeded_speeds_near_the_rate(rendered):
    sentences = [f"Sentence {n}." for n in range(9)]
    seconds = voices.synthesize_sentences(sentences, ESPEAK, Path("long.wav"), 1.05, "item-1")
    samples, _ = sf.read("long.wav", dtype="float32")
    quiet = [len(gap) / 16_000 for gap in "".join("s" if value else " " for value in samples).split("s") if gap]
    assert len(quiet) == 8 and all(0.15 <= gap <= 0.9 for gap in quiet) and len({round(gap, 3) for gap in quiet}) > 4
    assert seconds == len(samples) / 16_000 == pytest.approx(4.5 + sum(quiet))
    speeds = [rate for _, _, rate in rendered]
    assert len(set(speeds)) == 9 and all(0.88 <= rate <= 1.15 and abs(rate / 1.05 - 1) < 0.046 for rate in speeds)
    assert voices.synthesize_sentences(sentences, ESPEAK, Path("again.wav"), 1.05, "item-1") == seconds
    assert voices.synthesize_sentences(sentences, ESPEAK, Path("other.wav"), 1.05, "item-2") != seconds


def test_repeated_ids_are_refused_before_anything_is_spoken(rendered):
    with pytest.raises(SystemExit, match="repeats an id"):
        run([{"id": "a", "acoustic": "x", "canonical": "x"}, {"id": "a", "acoustic": "y", "canonical": "y"}])
    assert rendered == [] and not Path("out.jsonl").exists()
