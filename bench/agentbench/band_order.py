"""Reproduce the two-microphone AMI power-order diagnostic, not single-microphone recognition.

Plan from the channel timing audit with the benchmark environment. Predict in the offline full-model
training environment using only the audio manifest. Score those locked outputs against the provider.
"""

import argparse
import hashlib
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

import full
import numpy as np

SIGNALS = "a1455b8dcf41a6d605f11783be45dbd84fe7909fc736cbc759177c9f3e34451b"
FIELDS = ("id", "audio_path", "audio_sha256", "audio_bytes", "audio_s")
ARMS = ("room", "headset", "amplitude", "broadband", "groups", "order")
BANDS = 80


def plan(timing: Path) -> bytearray:
    import channel_timing
    import channels
    import qualification as q

    from voiceour_bench.report import read_jsonl

    audit = json.loads(timing.read_bytes())
    if audit["pairs_sha256"] != channels.PAIRS or audit["sample_rate"] != full.SAMPLE_RATE:
        raise ValueError("different AMI source or time scale")
    near = read_jsonl(q.checked(channels.ROOT / "pairs.jsonl", channels.PAIRS))
    signals = bytearray()
    for room, headset, clock in zip(channels.anchors(), near, audit["rows"], strict=True):
        if room["id"] != headset["far_id"] or room["id"] != clock["far_id"] or headset["role"] != clock["role"]:
            raise ValueError("different AMI pairing or timing order")
        if headset["role"] == "check":
            delay = clock["delay_samples"]
            signals.extend(q.canonical({
                "room": {k: room[k] for k in FIELDS}, "headset": {k: headset[k] for k in FIELDS},
                "lag": None if delay is None else round(delay / channel_timing.HOP),
            }))
    if q.digest(signals) != SIGNALS:
        raise ValueError("different check recordings or rounded delays")
    return signals


def variants(room: np.ndarray, headset: np.ndarray, lag: int | None) -> dict[str, np.ndarray]:
    """Use only overlapping 10 ms frames. Positive lag means the room signal arrives later.

    Order each room band by headset power, breaking headset ties by original room level, then time.
    Only the amplitude control uses the headset's actual levels. It preserves room order with time ties.
    """
    if room.shape != headset.shape or room.ndim != 2 or room.shape[1] != BANDS or not len(room):
        raise ValueError("need two matching time by 80 log-mel arrays")
    if lag is None:
        return dict.fromkeys(ARMS[2:], room)
    if abs(lag) >= len(room):
        raise ValueError("no simultaneous frames")
    start, stop = max(0, lag), len(room) + min(0, lag)
    band = room[start:stop]
    peer = headset[start - lag:stop - lag]
    groups = peer.reshape(len(peer), -1, 10).mean(axis=2, dtype=float).repeat(10, axis=1)
    envelope = np.broadcast_to(peer.mean(axis=1, keepdims=True, dtype=float), peer.shape)

    room_order = np.argsort(band, axis=0, kind="stable")
    levels = np.take_along_axis(band, room_order, axis=0)

    def assign(sorted_levels, order):
        result = np.empty_like(room)
        result[:start] = room[:start]
        result[stop:] = room[stop:]
        np.put_along_axis(result[start:stop], order, sorted_levels, axis=0)
        return result

    return {
        "amplitude": assign(np.sort(peer, axis=0), room_order),
        "broadband": assign(levels, np.lexsort((band, envelope), axis=0)),
        "groups": assign(levels, np.lexsort((band, groups), axis=0)),
        "order": assign(levels, np.lexsort((band, peer), axis=0)),
    }


def stack(mel: np.ndarray) -> np.ndarray:
    """Recompute centered differences, repeating the endpoints, then stack adjacent frames."""
    if mel.ndim != 2 or mel.shape[1] != BANDS or not len(mel) or len(mel) % 2:
        raise ValueError("expected complete pairs of 80-band frames")
    features = np.empty((len(mel), 2 * BANDS), dtype=mel.dtype)
    features[:, :BANDS] = mel
    delta = features[:, BANDS:]
    np.subtract(mel[2:], mel[:-2], out=delta[1:-1])
    delta[0] = mel[1] - mel[0]
    delta[-1] = mel[-1] - mel[-2]
    delta *= .5
    return features.reshape(1, -1, 4 * BANDS)


def predict(signals: Path, device_name: str):
    if full.file_sha256(signals) != SIGNALS:
        raise ValueError("expected the audio-only AMI check manifest")
    if device_name == "mps":
        full.bound_metal(os.environ)
    import torch

    with signals.open() as stream:
        rows = list(map(json.loads, stream))
    device = full.device_for(device_name, 4)
    processor, model = full.load(device)
    decode = full.detokenizer(json.loads((full.DEFAULT_CHECKPOINT / "tokenizer.json").read_bytes()))
    output = [{"id": row["room"]["id"], "arms": {}} for row in rows]
    hashes = {name: hashlib.sha256() for name in ARMS}
    with torch.inference_mode():
        for indices in full.by_length([row["room"]["audio_bytes"] for row in rows], 10, True, budget=6_000_000):
            batch = defaultdict(list)
            for i in indices:
                for name in ("room", "headset"):
                    clip = full.read_clip(rows[i][name])
                    batch[name].append(full.clip_features(processor, clip, "cpu"))
                room, headset = (batch[k][-1].numpy().reshape(-1, 2 * BANDS)[:, :BANDS] for k in ("room", "headset"))
                for name, view in variants(room, headset, rows[i]["lag"]).items():
                    batch[name].append(batch["room"][-1] if view is room else torch.from_numpy(stack(view)))
            for name, features in batch.items():
                for item in features:
                    hashes[name].update(item.numpy().data)
                paths = full.greedy_paths(model.encoder, features, 0, device, features=True)
                for i, ids in zip(indices, paths, strict=True):
                    output[i]["arms"][name] = decode(ids)
            full.release(device)
    print(json.dumps({k: h.hexdigest() for k, h in hashes.items()}, sort_keys=True))
    return output


def measure(rows: list[dict], predictions: list[dict]) -> dict:
    from rapidfuzz.distance import Levenshtein

    from voiceour_bench.normalizer import english_normalize

    groups = defaultdict(Counter)
    totals = {k: Counter() for k in ARMS}
    for row, item in zip(rows, predictions, strict=True):
        texts = item.get("arms")
        if (row["role"] != "check" or row["far_id"] != item.get("id") or item.get("error") is not None
                or not isinstance(texts, dict) or texts.keys() != totals.keys()
                or not all(isinstance(s, str) for s in texts.values())):
            raise ValueError("expected one complete, ordered check result per microphone pair")
        ref = english_normalize(row["reference"]).split()
        errors = {k: Levenshtein.distance(ref, english_normalize(t).split()) for k, t in texts.items()}
        base = errors["room"]
        for k, n in errors.items():
            groups[row["recording_id"]][k] += n - base
            totals[k].update(rows=1, words=len(ref), edits=n, complete=int(not n),
                             restored=int(n == 0 < base), lost=int(base == 0 < n),
                             saved=max(0, base - n), added=max(0, n - base))
    return {"meetings": len(groups), "arms": totals,
            "improved_meetings": {k: sum(g[k] < 0 for g in groups.values()) for k in ARMS}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("plan", "predict", "score"):
        cmd = commands.add_parser(name)
        cmd.add_argument("source", type=Path)
        cmd.add_argument("output", type=Path)
        if name == "predict":
            cmd.add_argument("--device", choices=full.DEVICES, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    if args.action == "plan":
        data = plan(args.source)
    elif args.action == "predict":
        results = predict(args.source, args.device)
        with args.output.open("x") as out:
            for row in results:
                print(json.dumps(row, ensure_ascii=False), file=out)
        return
    else:
        import channels
        import qualification as q

        from voiceour_bench.report import read_jsonl

        pairs = read_jsonl(q.checked(channels.ROOT / "pairs.jsonl", channels.PAIRS))
        report = measure([r for r in pairs if r["role"] == "check"], read_jsonl(args.source))
        data = q.canonical({**report, "pairs": channels.PAIRS, "predictions": q.sha(args.source)})
    with args.output.open("xb") as out:
        out.write(data)


if __name__ == "__main__":
    main()
