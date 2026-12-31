# Paper draft: how one answer key hid three years of progress

[paper.typ](paper.typ) reports what the public transcripts of 122 speech recognizers say about the
answer keys of the Open ASR Leaderboard ([W14](../prereg/agentbench-w14.md)), and tests of its findings
on other keys and on a second corpus ([W15](../prereg/agentbench-w15.md); its last part, two
transcripts by Rev, is still running). It is a draft for
discussion, not submitted or published anywhere. It is research and does not concern the
[app](../../README.md#model-and-network-contract). [Benchmarks](../../docs/benchmarks.md) owns the
measurements.

The measured results in the text, the tables and the figures come from [numbers.json](numbers.json).
[numbers.py](numbers.py) writes that file from the evidence under `benchmarks/results/`.
[figures.typ](figures.typ) draws the figures. From the repository root:

```sh
python3 research/answer-key/numbers.py          # writes numbers.json
python3 research/answer-key/numbers.py --check  # fails if the evidence gives other numbers
uv --no-config run --no-project --python 3.12 --with typst==0.15.2 python -c \
  "import typst; typst.compile('research/answer-key/paper.typ', output='.build/answer-key.pdf', ignore_system_fonts=True)"
```

The PDF stays out of Git. The tools of the paper are
[answer_key.py](../../bench/agentbench/answer_key.py), which compares transcripts and keys and
estimates error rates from careful texts of a random part,
[panel_transcribe.py](../../bench/agentbench/panel_transcribe.py), which runs seven open recognizers
on a folder of recordings, and [listen_sheet.py](../../bench/agentbench/listen_sheet.py), which makes
a page for listening where they contradict a key, writes the mended key and scores with it. `--help` explains them.
