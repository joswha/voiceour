import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agentbench"))
import wave7  # noqa: E402


def test_size_holds_only_for_the_pins_bytes_and_under_one_gigabyte_with_the_language_model():
    same = wave7.size(505_663_136, 505_663_136, 186_073_080)
    assert same["no_size_change"] and same["under_one_gigabyte"] and same["total_bytes"] == 691_736_216
    assert not wave7.size(505_663_136, 505_663_137)["no_size_change"]
    assert wave7.size(1, 999_999_999)["under_one_gigabyte"]
    assert not wave7.size(1, 813_926_920, 186_073_080)["under_one_gigabyte"]  # exactly 1 GB is not under it


def test_the_interval_is_the_middle_95_percent():
    assert wave7.interval([float(n) for n in range(200, -1, -1)]) == (5.0, 195.0)


def test_sealed_is_worse_only_when_its_whole_wer_interval_lies_above_devs():
    dev = [(5, 100)] * 60 + [(7, 100)] * 31  # about 5.7%
    worse = wave7.part_gap(dev, [(11, 100)] * 100 + [(13, 100)] * 109, draws=2000)
    assert not worse["sealed_not_worse"] and worse["interval95"][0] > 0 and round(worse["difference"], 2) == 6.36
    better = wave7.part_gap(dev, [(3, 100)] * 209, draws=2000)
    assert better["sealed_not_worse"] and better["interval95"][1] < 0
    noisy = wave7.part_gap(dev, [(0, 100)] * 150 + [(21, 100)] * 59, draws=2000)  # 5.9%, wide: not shown worse
    assert noisy["difference"] > 0 and noisy["sealed_not_worse"]
    assert worse == wave7.part_gap(dev, [(11, 100)] * 100 + [(13, 100)] * 109, draws=2000)  # the seed fixes it


def test_the_gain_over_the_incumbent_fails_only_when_its_whole_interval_on_sealed_lies_below_devs():
    dev = [(10, 4)] * 50 + [(12, 5)] * 41  # the candidate removes 59.2% of the incumbent's errors
    lost = wave7.gain_gap(dev, [(10, 8)] * 100 + [(12, 9)] * 109, draws=2000)  # and 22.8% on sealed
    assert not lost["gain_holds"] and lost["interval95"][1] < 0 and round(lost["dev"], 1) == 59.2
    kept = wave7.gain_gap(dev, [(10, 4)] * 115 + [(12, 5)] * 94, draws=2000)  # the same mix of recordings
    assert kept["gain_holds"] and abs(kept["difference"]) < 0.1 and kept["interval95"][0] < 0 < kept["interval95"][1]
