"""Explicit deployment loading; no I/O until called, and no silent fallback."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .embeddings import EmbeddingClassifier, EncoderSettings, OfflineEncoder, PrototypeSet, Thresholds
from .rules import RuleClassifier
from .understanding import InputUnderstanding


def _artifact_sha256(path):
    content = Path(path).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(content).hexdigest()


def load_understanding(project_root, index):
    """Load the measured selected classifier using an explicitly supplied catalog.

    Reject changed frozen inputs or a catalog different from the evaluated one.
    A graph refresh requires a deliberate new evaluation/configuration version.
    """
    root = Path(project_root)
    path = root / "config/intent-classifier-v3.json"
    if not path.exists():
        path = root / "config/intent-classifier.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    frozen = config["frozen"]
    digest = hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()
    if digest != config["frozen_sha256"]:
        raise ValueError("Frozen classifier configuration integrity failure")
    for name, expected in frozen["artifact_sha256"].items():
        if _artifact_sha256(root / name) != expected:
            raise ValueError(f"Frozen classifier artifact changed: {name}")
    if index.identity != frozen["index_identity"]:
        raise ValueError("Catalog/alias identity differs from evaluated deployment")
    deployment = config.get("deployment")
    if not deployment:
        raise ValueError("Classifier comparison has not selected a deployment")
    selected = deployment["selected_classifier"]
    if selected == "rules":
        classifier = RuleClassifier()
    elif selected == "embeddings":
        settings = EncoderSettings.from_file(root / "config/embedding-model.json")
        emb = frozen["embedding"]
        classifier = EmbeddingClassifier(
            encoder=OfflineEncoder(settings, root / ".cache/huggingface/hub"),
            prototypes=PrototypeSet.load(root / emb["prototypes"]), index=index,
            thresholds=Thresholds(emb["min_similarity"], emb["min_margin"]),
            cache_dir=root / ".cache/stage4")
    else:
        raise ValueError("Unknown deployed classifier")
    return InputUnderstanding(index, classifier)
