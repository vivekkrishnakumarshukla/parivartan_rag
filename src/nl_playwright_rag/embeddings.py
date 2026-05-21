from __future__ import annotations

import hashlib

import numpy as np

from .config import Settings, require_api_keys


class EmbeddingClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = None
        if not settings.offline_mode:
            require_api_keys(settings, need_chat=False, need_embeddings=True)
            from openai import OpenAI
            self.client = OpenAI(api_key=settings.openai_api_key)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self.settings.offline_mode:
            return [stable_hash_embedding(t) for t in texts]
        if self.client is None:
            raise RuntimeError("OpenAI client is not initialized")
        response = self.client.embeddings.create(
            model=self.settings.openai_embedding_model,
            input=texts,
        )
        return [item.embedding for item in response.data]

    def embed_text(self, text: str) -> list[float]:
        return self.embed_texts([text])[0]


def stable_hash_embedding(text: str, dims: int = 256) -> list[float]:
    """Deterministic local embedding for offline smoke tests only."""
    vec = np.zeros(dims, dtype=np.float32)
    words = [w.strip().lower() for w in text.split() if w.strip()]
    for w in words:
        digest = hashlib.sha256(w.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % dims
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = float(np.linalg.norm(vec)) or 1.0
    return (vec / norm).tolist()
