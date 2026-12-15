"""Embeddings for meaning-based retrieval.

The local embedder is deterministic and needs no provider, so indexing and retrieval
work offline. When the user configures an embedding model, the gateway is used instead
and the cost lands in the same ledger as every other model call.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import re
from typing import Any

TOKEN = re.compile(r"[a-z0-9]+")


class HashingEmbedder:
    """A fixed-size hashed bag of words and bigrams, normalised to unit length."""

    name = "local-hash-256"

    def __init__(self, dimensions: int = 256) -> None:
        """Set the vector size."""
        self.dimensions = dimensions

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one unit vector per text."""
        return [self._one(text) for text in texts]

    def _one(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        tokens = TOKEN.findall(text.lower())
        features = tokens + [f"{a}_{b}" for a, b in itertools.pairwise(tokens)]
        for feature in features:
            digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
            value = int.from_bytes(digest, "big")
            index = value % self.dimensions
            vector[index] += 1.0 if (value >> 63) & 1 else -1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]


class GatewayEmbedder:
    """Embed through the model gateway, so keys, retries and cost are central."""

    def __init__(self, gateway: Any, model: str) -> None:
        """Bind the embedder to a gateway and a registered embedding model."""
        self._gateway = gateway
        self._model = model
        self.name = f"gateway:{model}"

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one vector per text through the gateway."""
        return self._gateway.embed(texts, model=self._model).vectors


def cosine(left: list[float], right: list[float]) -> float:
    """Return cosine similarity, tolerating vectors of different lengths."""
    if not left or not right:
        return 0.0
    length = min(len(left), len(right))
    dot = sum(left[index] * right[index] for index in range(length))
    left_norm = math.sqrt(sum(value * value for value in left[:length])) or 1.0
    right_norm = math.sqrt(sum(value * value for value in right[:length])) or 1.0
    return dot / (left_norm * right_norm)
