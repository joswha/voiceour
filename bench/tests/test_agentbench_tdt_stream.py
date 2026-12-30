"""Check the boundary at which early recognition is safe, without a model or audio files."""

import subprocess
from pathlib import Path


def test_early_cut_keeps_the_tail_and_matches_offline(tmp_path):
    tests = Path(__file__).resolve().parent
    src = tests.parent / 'agentbench' / 'tdt_stream'
    exe = tmp_path / 'stream'
    subprocess.run(['c++', '-std=c++17', '-O2', '-ffp-contract=off', '-Wall', '-Wextra', '-Werror',
                    src / 'cuts.cpp', tests / 'tdt_stream.cpp', '-o', exe], check=True)
    subprocess.run([exe], check=True)
