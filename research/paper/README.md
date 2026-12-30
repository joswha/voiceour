# Paper draft

[paper.typ](paper.typ) puts the AgentBench waves W11 to W13 together as a paper. It is
a draft for discussion, not submitted anywhere. It describes research systems.
[README](../../README.md#model-and-network-contract) owns the app's recognizer, and
[benchmarks](../../docs/benchmarks.md) owns the measurements.

The measured results in the text, the tables and the figures come from
[numbers.json](numbers.json). [numbers.py](numbers.py) writes that file from the
evidence under `benchmarks/results/` and, in a few places, from one phrase of the
benchmarks record. From the repository root:

```sh
python3 research/paper/numbers.py          # writes numbers.json
python3 research/paper/numbers.py --check  # fails if the evidence gives other numbers
uv --no-config run --no-project --python 3.12 --with typst==0.15.2 python -c \
  "import typst; typst.compile('research/paper/paper.typ', output='.build/voiceour-paper.pdf', ignore_system_fonts=True)"
```

The PDF stays out of Git.
