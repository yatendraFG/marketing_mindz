"""Turns text into numbers that describe its meaning, on this PC.

Texts with a similar meaning get similar numbers. The model is free, and is
downloaded once (65 MB). After that no internet is needed, and no text ever
leaves the PC.

The backend loads it at the first search and keeps it (about 180 MB). The
worker runs this file as a separate program, which gives the memory back:

    python -m app.embeddings < texts.json > vectors.json
"""

import base64
import json
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from threading import Lock

# Must be set before numpy is loaded. Saves about 240 MB of memory.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

from app.config import settings

# This model finds better answers when a question starts like this.
QUESTION = "Represent this sentence for searching relevant passages: "
THREADS = 2  # leaves the rest of the processor for other programs
BATCH = 4  # larger ones need more memory, and are not faster
_loading = Lock()


class ModelUnavailable(Exception):
    """The model is not on this PC yet, and could not be downloaded."""


@cache
def _load():
    from fastembed import TextEmbedding

    options = {"cache_dir": str(settings.model_dir), "threads": THREADS}
    try:
        return TextEmbedding(
            settings.embedding_model, local_files_only=True, **options
        )
    except Exception:  # not downloaded yet
        return TextEmbedding(settings.embedding_model, **options)


def _embed(texts: list[str]) -> list[bytes]:
    try:
        with _loading:  # two first searches must not load it twice
            model = _load()
    except Exception as error:
        raise ModelUnavailable(type(error).__name__) from error
    vectors = model.embed(texts, batch_size=BATCH)
    return [vector.astype("<f4").tobytes() for vector in vectors]


def embed_question(question: str) -> bytes:
    if settings.demo:  # slower, but the small server cannot keep the model loaded
        return embed_in_separate_program([QUESTION + question])[0]
    return _embed([QUESTION + question])[0]


def embed_in_separate_program(texts: list[str]) -> list[bytes]:
    """For the worker: slower to start, but gives the memory back."""
    try:
        result = subprocess.run(
            [sys.executable, "-W", "ignore", "-m", "app.embeddings"],
            cwd=Path(__file__).parents[1],
            input=json.dumps(texts).encode(),
            capture_output=True,
            timeout=300 + len(texts),  # the first run may download the model
        )
        vectors = json.loads(result.stdout)
    except (subprocess.TimeoutExpired, ValueError) as error:
        raise ModelUnavailable(type(error).__name__) from error
    return [base64.b64decode(vector) for vector in vectors]


@contextmanager
def _one_at_a_time():
    """The small server of the demo has no memory for two models at once."""
    if not settings.demo or sys.platform == "win32":
        yield
        return
    import fcntl

    with open(Path(tempfile.gettempdir()) / "marketmind-model.lock", "w") as file:
        fcntl.flock(file, fcntl.LOCK_EX)  # freed when this program ends
        yield


def main() -> None:
    with _one_at_a_time():
        vectors = _embed(json.load(sys.stdin.buffer))
    print(json.dumps([base64.b64encode(vector).decode() for vector in vectors]))


if __name__ == "__main__":
    main()
