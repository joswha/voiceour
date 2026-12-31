"""Transcribe recordings with seven public speech recognizers, to see where a reference text needs a careful listener.

    python panel_transcribe.py recordings/ panel/
    python answer_key.py places panel/*.jsonl --key key.jsonl --share 0.28

recordings/ holds sound files that libsndfile reads (wav, flac, mp3, ogg); others are passed over. The name without
its ending is the id of the recording. Long recordings are cut at quiet points into pieces of at most 26 seconds.
panel/ gets one JSONL file per recognizer. A stopped run goes on where it was: recordings that a file names already
are not read again, so delete the files after changing a recording.

Python 3.11+. Needs torch, torchaudio, transformers 5.27+, soundfile and soxr. The seven recognizers come from seven
families, have open licences (Apache 2.0, MIT, CC BY 4.0) and 10 billion parameters together. They are loaded one
after the other from huggingface.co, without code from their repositories. The largest takes about 10 GB of memory in 32
bits (Apple graphics or processor) and 5 GB in 16 bits (NVIDIA). A batch comes on top of that. On a Mac with 32 GB or
less use --seconds 40: then the program took 13 GB at most for a batch, and by default 23 GB and more. The recognizers
were chosen without any answer key: in each family the member of at most 2.5 billion parameters that is closest to 122
recognizers on six English test sets.
"""

import argparse
import json
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ProcessPoolExecutor
from functools import cache, partial
from inspect import signature
from itertools import islice
from multiprocessing import get_context
from pathlib import Path

RATE = 16_000
PANEL = {  # repository: revision, 32 bits also on NVIDIA
    "Musci-research/Musci-ASR-qwen-1019-hf": ("90caacb67144e9f105dc1b66964789ae803b6b29", False),
    "TheStageAI/thewhisper-large-v3-turbo": ("6990767a4b1c15bd7d3a77ba6953236bc8acdb1d", False),
    "ibm-granite/granite-speech-5.0-2b": ("cf467f6cc2698739019113bc71739c4663b81d80", False),
    "hf-audio/MOSS-Transcribe-Diarize-HF": ("22dbe8f8849882d285aa5c668ea0e3b46418e827", False),
    "zai-org/GLM-ASR-Nano-2512": ("61ba4e0b3309b6656edea3e93e419f7bd5c61957", False),
    "nvidia/parakeet-tdt-0.6b-v3": ("541d1f99c6b0c3cd0b11a95167540bb8edefd82b", True),
    "nvidia/canary-1b-v2": ("d455706339a6b32e1aa40f82c713a482a0c938e2", True),
}


def cut(sound, longest: float = 26, shortest: float = 12, tail: float = 5) -> list:
    """Pieces of at most `longest` seconds, cut where it is quietest. The last one has at least `tail` seconds."""
    import numpy as np

    if len(sound) <= longest * RATE:
        return [sound]
    hop = RATE // 100
    count = len(sound) // hop
    power = np.square(sound[: count * hop].astype(np.float64).reshape(count, hop)).mean(1)
    quiet = np.convolve(np.log(power + 1e-9), np.ones(25) / 25, "same")
    borders = [0]
    while len(sound) - borders[-1] > longest * RATE:
        first = borders[-1] // hop + int(shortest * 100)
        last = min(borders[-1] // hop + int(longest * 100), count - int(tail * 100))
        borders.append((first + int(np.argmin(quiet[first:last]))) * hop)
    return [sound[a:b] for a, b in zip(borders, [*borders[1:], len(sound)], strict=True)]


def batches(sizes: list[int], seconds: float) -> Iterator[list[int]]:
    """Positions of the pieces, longest first, so that a batch padded to its longest piece stays below `seconds`."""
    batch: list[int] = []
    for i in sorted(range(len(sizes)), key=lambda i: -sizes[i]):
        if batch and (len(batch) + 1) * sizes[batch[0]] > seconds * RATE:
            yield batch
            batch = []
        batch.append(i)
    if batch:
        yield batch


def recordings(folder: Path) -> list[Path]:
    """The sound files of a folder. A file that cannot be read is named now and not after hours."""
    import soundfile

    kinds = {f".{kind.lower()}" for kind in soundfile.available_formats()}
    files = sorted(f for f in folder.iterdir() if f.suffix.lower() in kinds and not f.name.startswith("."))
    if not files:
        raise ValueError(f"{folder} has no sound files")
    names = Counter(f.stem for f in files)
    if twice := [name for name, count in names.items() if count > 1]:
        raise ValueError(f"two recordings have the name {twice[0]}")
    for f in files:
        if not soundfile.info(f).frames:
            raise ValueError(f"{f} is empty")
    return files


def load(path: Path):
    import soundfile
    import soxr

    sound, rate = soundfile.read(path, dtype="float32", always_2d=True)
    sound = sound.mean(1)
    return sound if rate == RATE else soxr.resample(sound, rate, RATE)


def reader(hub: str, device: str | None) -> Callable[[list], list[str]]:
    """Greedy decoding with the settings of the Open ASR Leaderboard's transformers script."""
    import torch
    import transformers as hf

    present = {"cuda": torch.cuda.is_available(), "mps": torch.backends.mps.is_available(), "cpu": True}
    device = device or next(name for name, there in present.items() if there)
    revision, exact = PANEL[hub]
    kind = torch.float16 if device == "cuda" and not exact else torch.float32
    config = hf.AutoConfig.from_pretrained(hub, revision=revision)
    families = ((hf.MODEL_FOR_SPEECH_SEQ_2_SEQ_MAPPING, hf.AutoModelForSpeechSeq2Seq),
                (hf.MODEL_FOR_MULTIMODAL_LM_MAPPING, hf.AutoModelForMultimodalLM),
                (hf.MODEL_FOR_TDT_MAPPING, hf.AutoModelForTDT))
    auto = next(auto for mapping, auto in families if type(config) in mapping)
    model = auto.from_pretrained(hub, revision=revision, dtype=kind).to(device).eval()
    processor = hf.AutoProcessor.from_pretrained(hub, revision=revision)
    if device == "mps":  # Metal's fast attention does not spread one query over many blocks
        for part in model.modules():
            if type(part).__name__ == "Blip2QFormerModel":
                part.set_attn_implementation("eager")
    options = {}
    if auto is not hf.AutoModelForTDT:
        # MOSS also writes times and speakers and needs more room
        options["max_new_tokens"] = {"whisper": 225, "moss_transcribe_diarize": 512}.get(config.model_type, 256)
        for name in ("suppress_tokens", "begin_suppress_tokens", "forced_decoder_ids"):
            if hasattr(model.generation_config, name):
                setattr(model.generation_config, name, None)
        if getattr(model.generation_config, "is_multilingual", False):
            options |= {"language": "en", "task": "transcribe"}
        if device == "mps":  # Metal keeps memory for every new shape, and here every word makes one

            class Tidy(hf.StoppingCriteria):
                words = 0

                def __call__(self, ids, scores, **more):
                    self.words += 1
                    if self.words % 8 == 0:
                        torch.mps.empty_cache()
                    return torch.zeros(len(ids), dtype=torch.bool, device=ids.device)

            options["stopping_criteria"] = hf.StoppingCriteriaList([Tidy()])

    @torch.inference_mode()
    def read(sounds: list) -> list[str]:
        if device == "mps":
            torch.mps.empty_cache()
        if auto is hf.AutoModelForTDT:
            given = processor(sounds, sampling_rate=RATE, padding=True, return_tensors="pt").to(device, dtype=kind)
            said = model.generate(**given, return_dict_in_generate=True).sequences
            return processor.decode(said.cpu(), skip_special_tokens=True)
        if config.model_type == "whisper":
            given = processor(sounds, sampling_rate=RATE, return_tensors="pt", padding=True, return_attention_mask=True)
            said = model.generate(**given.to(device, dtype=kind), **options)
            return processor.batch_decode(said.cpu(), skip_special_tokens=True)
        if config.model_type == "granite_speech":
            chat = [{"role": "user", "content": "<|audio|>can you transcribe the speech into a written format?"}]
            asked = processor.tokenizer.apply_chat_template(chat, tokenize=False, add_generation_prompt=True)
            given = processor([asked] * len(sounds), sounds, return_tensors="pt")
        else:
            ask = processor.apply_transcription_request
            given = ask(audio=sounds, **({"language": "en"} if "language" in signature(ask).parameters else {}))
        prompt = given["decoder_input_ids" if "decoder_input_ids" in given else "input_ids"].shape[1]
        said = model.generate(**given.to(device, dtype=kind), **options).cpu()[:, prompt:]
        if config.model_type == "qwen3_asr":  # it also writes the language
            return processor.decode(said, return_format="transcription_only")
        texts = processor.tokenizer.batch_decode(said, skip_special_tokens=True)
        if config.model_type == "moss_transcribe_diarize":  # [0.48][S01] words [2.10]
            texts = [re.sub(r"\[(S?\d+(\.\d+)?)\]", " ", text) for text in texts]
        return texts

    return read


loaded = cache(reader)  # one recognizer in each process


def work(hub: str, device: str | None, sounds: list) -> tuple[list[str], bool]:
    """Runs in a process of its own. The second value says that Metal holds a third of the memory it may have."""
    import torch

    texts = loaded(hub, device)(sounds)
    mps = torch.backends.mps.is_available()
    return texts, mps and torch.mps.driver_allocated_memory() > torch.mps.recommended_max_memory() / 3


class Renewed:
    """Calls work in another process, and in a new one after it has said that its memory is full. Metal gives a part
    of it back only when the process ends."""

    def __init__(self, work: Callable[[list], tuple[list[str], bool]]):
        self.work, self.pool = work, None

    def __call__(self, sounds: list) -> list[str]:
        self.pool = self.pool or ProcessPoolExecutor(1, mp_context=get_context("spawn"))
        texts, full = self.pool.submit(self.work, sounds).result()
        if full:
            self.close()
        return texts

    def close(self) -> None:
        if self.pool:
            self.pool.shutdown()
            self.pool = None


def transcribe(files: list[Path], out: Path, read: Callable[[list], list[str]], seconds: float) -> None:
    """Adds one line per recording that out does not have yet. About ten batches of recordings are in memory at once."""
    written = out.read_bytes() if out.exists() else b""
    whole = written[: written.rfind(b"\n") + 1]  # a stop can leave half a line
    if whole != written:
        out.write_bytes(whole)
    done = {json.loads(line)["id"] for line in whole.splitlines()}
    todo = [f for f in files if f.stem not in done]
    with out.open("a", encoding="utf-8") as sink:
        while todo:
            group, length = [], 0
            while todo and length < 10 * seconds * RATE:
                pieces = cut(load(todo[0]))
                group.append((todo.pop(0).stem, pieces))
                length += sum(map(len, pieces))
            every = [piece for _, pieces in group for piece in pieces]
            texts = [""] * len(every)
            for batch in batches([len(piece) for piece in every], seconds):
                for i, text in zip(batch, read([every[i] for i in batch]), strict=True):
                    texts[i] = text
            rest = iter(texts)
            for name, pieces in group:
                text = re.sub(r"\s+", " ", " ".join(islice(rest, len(pieces)))).strip()
                sink.write(json.dumps({"id": name, "text": text}, ensure_ascii=False) + "\n")
            sink.flush()
            print(f"{out.stem}: {len(files) - len(todo)} of {len(files)} recordings", file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("recordings", type=Path, help="folder with sound files")
    parser.add_argument("out", type=Path, help="folder for one JSONL file per recognizer")
    parser.add_argument("--only", choices=PANEL, action="append", metavar="REPOSITORY", help="one of them (repeatable)")
    parser.add_argument("--seconds", type=float, default=160, help="sound in one batch (default 160)")
    parser.add_argument("--device", help="cuda, mps or cpu; the default is the first of them that is present")
    args = parser.parse_args(argv)
    if not args.seconds > 0:
        parser.error("--seconds must be greater than zero")
    files = recordings(args.recordings)
    args.out.mkdir(parents=True, exist_ok=True)
    for hub in args.only or PANEL:
        read = Renewed(partial(work, hub, args.device))  # nothing is downloaded if nothing is left to do
        transcribe(files, args.out / f"{hub.replace('/', '-')}.jsonl", read, args.seconds)
        read.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, ImportError) as error:
        sys.exit(str(error))
