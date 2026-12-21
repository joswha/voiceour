"""Decode the two sets of AudioPrompts lattices without looking at task text or other takes.

Use the unmodified stock and four-run mean `full.py decode` top-24 directories. The two greedy
readings are unadjusted. Only the specialist beam uses the clipped stock contrast and spelling.
"""

import argparse
import json
from pathlib import Path

import beam
import compact_lm
import desktop_tasks as tasks
import numpy as np
import qualification as q
import render
import spelling
import wave9
from train import CHECKPOINT_SHA256

from voiceour_bench.report import read_jsonl


def lattice(path: Path, ticks: int) -> tuple[np.ndarray, np.ndarray]:
    with np.load(path) as arrays:
        ids, scores = arrays["ids"], arrays["logp"]
    if (ids.dtype != np.uint16 or scores.dtype != np.float16 or ids.shape != (ticks, 24) or scores.shape != ids.shape
            or not np.isfinite(scores).all() or np.any(ids >= 16384) or np.any(scores[:, 1:] > scores[:, :-1])
            or np.any(np.diff(np.sort(ids, axis=1), axis=1) == 0)):
        raise ValueError("invalid or mistimed task lattice")
    return ids, scores


def contrast(specialist: tuple, stock: tuple) -> tuple[np.ndarray, np.ndarray]:
    """Use the least likely retained stock score when a specialist token was absent."""
    ids, values = specialist
    other, baseline = stock
    t, i, j = np.nonzero(ids[:, :, None] == other[:, None, :])
    support = np.broadcast_to(baseline[:, -1:], ids.shape).astype(float)
    support[t, i] = baseline[t, j]
    scores = values.astype(float)
    scores += 0.15 * np.clip(support - scores, -4.0, 4.0)
    scores -= np.logaddexp.reduce(scores, axis=1, keepdims=True)
    order = np.argsort(-scores, axis=1, kind="stable")
    return np.take_along_axis(ids, order, axis=1), np.take_along_axis(scores, order, axis=1)


class Decoder:
    def __init__(self, routes: Path):
        pins = tasks.plan()["pins"]
        q.checked(Path(render.__file__), pins["renderer"])
        q.checked(Path(wave9.__file__), pins["switch"])
        tok = json.loads(q.checked(beam.TOKENIZER, CHECKPOINT_SHA256["tokenizer.json"]).read_bytes())
        lexicon = q.checked(beam.SPELLING, pins["spelling"]).read_text().splitlines()
        model = compact_lm.CompactLM(q.checked(routes, pins["sparse_routes"]))
        tables = beam.tables(tok)
        self.stock = beam.Fusion(model, 0.2, 0.0, 1.0, *tables)
        self.specialist = spelling.Spelling(beam.Fusion(model, 0.3, 1.0, 1.5, *tables), tok["model"]["vocab"],
                                            frozenset(lexicon))
        self.text = beam.detokenizer(tok)

    def read(self, stock: tuple, specialist: tuple) -> dict[str, str]:
        plain = self.text(beam.greedy(stock[0]))
        focused = self.text(beam.greedy(specialist[0]))
        ordinary = self.text(beam.search(beam.frames(*stock, -12.0), 16, self.stock))
        adjusted = contrast(specialist, stock)
        technical = self.text(beam.search(beam.frames(*adjusted, -12.0), 16, self.specialist))
        use = wave9.structured(plain)
        return {"stock": plain, "specialist": focused, "switch": focused if use else plain,
                "stock-lm": ordinary, "specialist-lm": technical, "switch-lm": technical if use else ordinary}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("stock", "mean", "routes", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    rows = read_jsonl(q.checked(tasks.ROOT / "speech.jsonl", tasks.SPEECH))
    decoder = Decoder(args.routes)
    output = bytearray()
    for row in rows:
        name = row["id"] + ".npz"
        ticks = (round(row["audio_s"] * 16000) + 160) // 1280
        arms = decoder.read(lattice(args.stock / name, ticks), lattice(args.mean / name, ticks))
        output.extend(q.canonical({"id": row["id"], "arms": arms}))
    with args.output.open("xb") as stream:
        stream.write(output)


if __name__ == "__main__":
    main()
