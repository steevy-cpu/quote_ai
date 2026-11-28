"""Experimental offline CPU retrieval with a pinned MiniLM ONNX export."""

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import onnxruntime as ort
import tokenizers
from tokenizers import Tokenizer

from app.knowledge.retrieval import CORPUS, DOCUMENTS


MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
# SHA-256 of the published ONNX archive (setup in SEMANTIC.md).
MODEL_REVISION = "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3"
MODEL_FILES = {
    "model.onnx": "4f148ba8ae9c2c7fbee4af2b132db8d06c6a6545b47fc83bbb98c3d22b8393e6",
    "tokenizer.json": "da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0",
}
DEFAULT_MODEL_DIR = Path.home() / ".cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx"
CACHE_DIR = Path(__file__).with_name(".semantic-cache")
MIN_COSINE = 0.35


@lru_cache(maxsize=1)
def _runtime(directory, revision):
    for name, expected in MODEL_FILES.items():
        with (directory / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"{name} differs from the pinned ONNX export {revision}")
    tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=256)
    tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
    session = ort.InferenceSession(str(directory / "model.onnx"), providers=["CPUExecutionProvider"])
    return tokenizer, session


def _encode(texts):
    directory = Path(os.environ.get("QUOTEAI_MODEL_DIR", DEFAULT_MODEL_DIR))
    tokenizer, session = _runtime(directory, MODEL_REVISION)
    tokens = tokenizer.encode_batch(texts)
    mask = np.asarray([row.attention_mask for row in tokens], dtype=np.int64)
    inputs = {
        "attention_mask": mask,
        "input_ids": np.asarray([row.ids for row in tokens], dtype=np.int64),
        "token_type_ids": np.asarray([row.type_ids for row in tokens], dtype=np.int64),
    }
    hidden, = session.run(["last_hidden_state"], inputs)
    pooled = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
    return pooled / np.linalg.norm(pooled, axis=1, keepdims=True)


def _passages():
    # Reread six sections so edits are visible even in a long-running process.
    passages = []
    for document in DOCUMENTS:
        markdown = (CORPUS / f"{document}.md").read_text(encoding="utf-8")
        for section in markdown.split("\n## ")[1:]:
            heading, body = section.split("\n", 1)
            chunk_id, source = heading.split(" · ", 1)
            passages.append(dict(document_id=document, chunk_id=chunk_id, text=body.strip(), source=source))
    return passages


def _cache_key(texts, revision):
    settings = [MODEL_ID, revision, "mean-mask-l2-256-v1", ort.__version__,
                tokenizers.__version__, np.__version__, texts]
    return hashlib.sha256(json.dumps(settings, ensure_ascii=False).encode()).hexdigest()


def _passage_vectors(texts):
    path = CACHE_DIR / f"{_cache_key(texts, MODEL_REVISION)}.npy"
    try:
        vectors = np.load(path, allow_pickle=False)
        if vectors.shape == (len(texts), 384) and np.allclose(np.linalg.norm(vectors, axis=1), 1):
            return vectors
    except (FileNotFoundError, EOFError, ValueError):
        pass
    vectors = _encode(texts)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=CACHE_DIR) as temp:
        staging = Path(temp) / "vectors.npy"
        np.save(staging, vectors, allow_pickle=False)
        staging.replace(path)
    return vectors


def rank(*, query):
    """Score all six sections before cutoff. Break ties by chunk ID."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be a nonblank string")
    passages = _passages()
    texts = [p["source"].split(", ", 1)[1] + " " + p["text"] for p in passages]
    query_vector = _encode([query.strip()])[0]
    scores = _passage_vectors(texts) @ query_vector
    return sorted(zip(scores, passages), key=lambda pair: (-pair[0], pair[1]["chunk_id"]))


def retrieve(*, query: str, limit: int) -> list[dict[str, str]]:
    """Experimental adapter-compatible entry point. Returns original cited sections."""
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be a positive integer")
    return [p for score, p in rank(query=query)[:limit] if score >= MIN_COSINE]
