"""bench/agentbench/augment.py: what each acoustic change does to a known signal, and the manifest of a small run."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import augment  # noqa: E402

RATE = augment.SAMPLE_RATE


def tone(hertz, seconds=1.0, level=0.3):
    return (level * np.sin(2 * np.pi * hertz * np.arange(round(seconds * RATE)) / RATE)).astype(np.float32)


def band_power(samples, low, high):
    spectrum = np.abs(np.fft.rfft(samples)) ** 2
    hertz = np.fft.rfftfreq(len(samples), 1 / RATE)
    return float(spectrum[(hertz >= low) & (hertz < high)].sum())


def decibels(ratio):
    return 10 * np.log10(ratio)


def test_a_recipe_is_fixed_by_its_seed_and_always_changes_the_clip():
    chains = [augment.recipe(f"7:clip-{n}:0") for n in range(400)]
    assert chains == [augment.recipe(f"7:clip-{n}:0") for n in range(400)]
    assert all(len(chain) >= 2 and chain[-1][0] == "level" for chain in chains)
    assert augment.recipe("7:clip-0:0") != augment.recipe("8:clip-0:0")
    channels = [sum(step in ("lowpass", "telephone", "eq") for step, _ in chain) for chain in chains]
    assert max(channels) == 1
    used = {step for chain in chains for step, _ in chain}
    assert used == {"speed", "reverb", "noise", "lowpass", "telephone", "eq", "highpass", "clip", "codec", "level"}
    still = [augment.recipe(f"7:clip-{n}:0", speed=False) for n in range(400)]
    assert not any(step == "speed" for chain in still for step, _ in chain)
    for chain, kept in zip(chains, still, strict=True):
        rest = [step for step in chain if step[0] != "speed"]
        assert kept == rest or (len(rest) == 1 and [step for step, _ in kept] == ["eq", "level"])


def test_lowpass_and_highpass_keep_their_passband_and_cut_the_rest():
    mixed = tone(500) + tone(5000)
    low = augment.lowpass(mixed, 2000, 8)
    assert decibels(band_power(low, 400, 600) / band_power(mixed, 400, 600)) > -0.1
    assert decibels(band_power(low, 4900, 5100) / band_power(mixed, 4900, 5100)) < -60
    high = augment.highpass(mixed, 2000, 4)
    assert decibels(band_power(high, 400, 600) / band_power(mixed, 400, 600)) < -40
    assert decibels(band_power(high, 4900, 5100) / band_power(mixed, 4900, 5100)) > -0.2


def test_the_telephone_band_drops_what_lies_outside_it():
    mixed = tone(100) + tone(1000) + tone(6000)
    line = augment.telephone(mixed)
    assert decibels(band_power(line, 900, 1100) / band_power(mixed, 900, 1100)) > -0.1
    assert decibels(band_power(line, 50, 150) / band_power(mixed, 50, 150)) < -30
    assert decibels(band_power(line, 5900, 6100) / band_power(mixed, 5900, 6100)) < -35


def test_eq_applies_each_anchor_gain_at_its_frequency():
    mixed = tone(500) + tone(4000)
    out = augment.eq(mixed, [0.0, -6.0, 0.0, 9.0, 0.0])
    assert decibels(band_power(out, 450, 550) / band_power(mixed, 450, 550)) == pytest.approx(-6.0, abs=0.1)
    assert decibels(band_power(out, 3950, 4050) / band_power(mixed, 3950, 4050)) == pytest.approx(9.0, abs=0.1)


@pytest.mark.parametrize("colour", augment.COLOURS)
def test_noise_lands_at_the_asked_ratio_for_every_colour(colour):
    clean = tone(700, seconds=2.0)
    out = augment.noisy(clean, colour, 12.0, np.random.default_rng(3))
    assert decibels(augment.power(clean) / augment.power(out - clean)) == pytest.approx(12.0, abs=0.05)


def test_noise_colours_differ_in_where_their_energy_lies():
    rng = np.random.default_rng(5)
    share = {}
    for colour in augment.COLOURS:
        noise = augment.coloured(colour, 4 * RATE, rng)
        share[colour] = band_power(noise, 3000, 8000) / band_power(noise, 0, 8000)
    assert share["hiss"] > 0.85 > share["white"] > 0.5 > share["pink"] > share["brown"]
    assert share["hum"] < 0.05


def test_a_room_keeps_the_length_and_adds_a_tail_of_the_asked_energy():
    click = np.zeros(RATE, dtype=np.float32)
    click[100] = 1.0
    wet = augment.reverberant(click, 0.4, 6.0, np.random.default_rng(1))
    assert len(wet) == len(click)
    assert wet[100] == pytest.approx(1.0, abs=1e-4)
    tail = float(np.sum(wet[101:].astype(np.float64) ** 2))
    assert decibels(tail) == pytest.approx(-6.0, abs=0.1)
    late = float(np.sum(wet[100 + round(0.5 * RATE):].astype(np.float64) ** 2))
    assert late < 1e-6 * tail


def test_speed_shortens_and_raises_the_pitch_together():
    pytest.importorskip("soxr")
    fast = augment.sped(tone(1000, seconds=2.0), 1.1)
    assert len(fast) == pytest.approx(2 * RATE / 1.1, abs=2)
    spectrum = np.abs(np.fft.rfft(fast))
    assert np.fft.rfftfreq(len(fast), 1 / RATE)[spectrum.argmax()] == pytest.approx(1100, abs=2)


def test_clipping_flattens_peaks_and_level_sets_the_peak():
    flat = augment.clipped(tone(300), 6.0)
    assert float(np.abs(flat).max()) == 1.0
    assert float(np.mean(np.abs(flat) == 1.0)) > 0.3
    assert float(np.abs(augment.levelled(tone(300), -12.0)).max()) == pytest.approx(10 ** (-12 / 20), rel=1e-5)


@pytest.mark.parametrize(("kind", "compression"), [("mp3", 0.7), ("mp3", 0.95), ("opus", 0.7), ("opus", 0.95)])
def test_a_codec_returns_the_clip_in_its_place_and_at_its_length(kind, compression):
    clean = 0.2 * tone(800, seconds=1.5)
    clean[9000:9400] += 0.5 * np.random.default_rng(2).standard_normal(400).astype(np.float32)  # one burst to place
    out = augment.coded(clean, kind, compression)
    assert len(out) == len(clean) and out.dtype == np.float32
    match = np.correlate(out, clean[9000:9400], mode="valid")
    assert abs(int(np.argmax(np.abs(match))) - 9000) <= 8
    assert band_power(out, 700, 900) > 0.2 * band_power(out, 0, 8000)


def source(folder, name, hertz):
    path = folder / f"{name}.wav"
    sf.write(path, tone(hertz, seconds=1.2), RATE, subtype="PCM_16")
    data = path.read_bytes()
    return {"id": name, "split": "train", "audio_path": str(path), "audio_sha256": hashlib.sha256(data).hexdigest(),
            "audio_bytes": len(data), "audio_s": 1.2, "reference": f"say {name}", "voice": "v1", "rate": 0.9}


def run(tmp_path, rows, *more):
    manifest = tmp_path / "in.jsonl"
    manifest.write_text("".join(json.dumps(row) + "\n" for row in rows))
    out = tmp_path / "out.jsonl"
    augment.main(["--manifest", str(manifest), "--output", str(tmp_path / "copies"), "--out-manifest", str(out),
                  "--seed", "11", *more])
    return [json.loads(line) for line in out.read_text().splitlines()]


def test_a_run_writes_one_described_copy_per_row_and_repeats_itself(tmp_path):
    pytest.importorskip("soxr")
    rows = [source(tmp_path, f"clip-{n}", 400 + 100 * n) for n in range(6)]
    copies = run(tmp_path, rows, "--copies", "2")
    assert [copy["id"] for copy in copies] == [f"clip-{n}.x11-{k}" for n in range(6) for k in range(2)]
    for copy in copies:
        data = Path(copy["audio_path"]).read_bytes()
        info = sf.info(copy["audio_path"])
        assert (info.samplerate, info.channels, info.subtype) == (RATE, 1, "PCM_16")
        assert copy["audio_sha256"] == hashlib.sha256(data).hexdigest() and copy["audio_bytes"] == len(data)
        origin = rows[int(copy["source_id"].split("-")[1])]
        assert copy["source_sha256"] == origin["audio_sha256"] != copy["audio_sha256"]
        assert (copy["reference"], copy["voice"], copy["rate"]) == (origin["reference"], "v1", 0.9)
        chain = augment.recipe(f"11:{origin['id']}:{copy['id'][-1]}")
        assert copy["augment"] == [[step, values] for step, values in chain]
    digests = [copy["audio_sha256"] for copy in copies]
    assert len(set(digests)) == len(digests)
    for copy in copies:
        Path(copy["audio_path"]).unlink()
    (tmp_path / "out.jsonl").unlink()
    assert [copy["audio_sha256"] for copy in run(tmp_path, rows, "--copies", "2")] == digests


def test_a_run_refuses_an_existing_manifest_a_copy_as_source_and_a_repeated_id(tmp_path):
    pytest.importorskip("soxr")
    rows = [source(tmp_path, "clip-0", 500)]
    copies = run(tmp_path, rows)
    with pytest.raises(SystemExit, match="exists"):
        run(tmp_path, rows)
    (tmp_path / "out.jsonl").unlink()
    with pytest.raises(SystemExit, match="copies already"):
        run(tmp_path, copies)
    with pytest.raises(SystemExit, match="repeat an id"):
        run(tmp_path, rows + rows)


def test_replay_copies_keep_their_length_and_name_their_source_as_teacher(tmp_path):
    rows = [source(tmp_path, f"clip-{n}", 400 + 100 * n) for n in range(12)]
    copies = run(tmp_path, rows, "--replay")
    assert len(copies) == 12
    for copy, origin in zip(copies, rows, strict=True):
        assert copy["teacher"] == {key: origin[key] for key in ("audio_path", "audio_bytes", "audio_sha256")}
        assert sf.info(copy["audio_path"]).frames == sf.info(origin["audio_path"]).frames
        assert all(step != "speed" for step, _ in copy["augment"]) and copy["audio_sha256"] != origin["audio_sha256"]
