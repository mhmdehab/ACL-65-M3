"""Explicit real-encoder smoke test; never downloads a model."""
from pathlib import Path
import numpy as np
from f1_assistant.classification.embeddings import EncoderSettings, OfflineEncoder

ROOT = Path(__file__).resolve().parents[2]


def test_pinned_offline_encoder():
    settings = EncoderSettings.from_file(ROOT / "config/embedding-model.json")
    encoder = OfflineEncoder(settings, ROOT / ".cache/huggingface/hub")
    vectors = encoder.encode(["driver podium count", "constructor season points"])
    assert vectors.shape == (2, 384)
    assert np.isfinite(vectors).all()
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)
