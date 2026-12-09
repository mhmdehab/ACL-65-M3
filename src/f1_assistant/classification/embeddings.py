"""Offline MiniLM similarity classifier with cached, versioned prototype vectors.

* The pinned revision from ``config/embedding-model.json`` is loaded explicitly
  with ``local_files_only=True``, CPU, Safetensors, no remote code and no token.
  A missing cache raises ``EmbeddingUnavailable``; nothing is downloaded.
* Each label's score is the maximum cosine similarity over its examples; the
  margin is top-1 minus the best score of a *different* label.
* ``decided`` iff ``top >= min_similarity`` and ``margin >= min_margin``
  (inclusive). Otherwise: clarification. A top ``out_of_scope`` prototype without
  guard evidence is also a clarification; refusal always needs the guard.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import hashlib
import json
import math
from pathlib import Path

from f1_assistant.contracts import IntentDecision, IntentLabel as L, IntentScore
from f1_assistant.entities.index import CatalogIndex, mask_message
from f1_assistant.entities.normalization import NORMALIZATION_VERSION
from .capabilities import GUARD_VERSION, capability_guard

EMBEDDING_CLASSIFIER_VERSION = "embeddings-v3"
# Placeholders are rendered as plain words before encoding.
PLACEHOLDER_WORDS = {
    "{driver}": "driver", "{team}": "team", "{driver_or_team}": "driver or team",
    "{circuit}": "circuit", "{race}": "grand prix", "{year}": "season", "{entity}": "name",
}


class EmbeddingUnavailable(RuntimeError):
    """The pinned encoder (or its cache) cannot be used; never a classification."""


def embedding_text(masked_text: str) -> str:
    return " ".join(PLACEHOLDER_WORDS.get(token, token) for token in masked_text.split())


@dataclass(frozen=True)
class EncoderSettings:
    model_id: str
    revision: str
    embedding_dimension: int
    device: str
    weights_format: str

    @classmethod
    def from_file(cls, path) -> "EncoderSettings":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(**data)

    def fingerprint(self) -> dict:
        return {"model_id": self.model_id, "revision": self.revision, "dim": self.embedding_dimension,
                "device": self.device, "weights": self.weights_format, "normalize_embeddings": True}


class OfflineEncoder:
    """Lazy wrapper; constructing it performs no I/O."""

    def __init__(self, settings: EncoderSettings, cache_folder: str | Path):
        self.settings = settings
        self.cache_folder = Path(cache_folder)
        self._model = None

    def load(self):
        if self._model is not None:
            return self._model
        if self.settings.device != "cpu" or self.settings.weights_format != "safetensors":
            raise EmbeddingUnavailable("Encoder settings must be CPU + safetensors")
        if not self.cache_folder.exists():
            raise EmbeddingUnavailable(
                "Pinned MiniLM cache not found. Run scripts/prepare_embedding.py explicitly "
                "(network) once; classification never downloads automatically.")
        try:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer(
                self.settings.model_id, revision=self.settings.revision, device="cpu",
                cache_folder=str(self.cache_folder), token=False, trust_remote_code=False,
                local_files_only=True, model_kwargs={"use_safetensors": True})
        except Exception as error:  # library raises OSError/ValueError/HF errors for a missing cache
            raise EmbeddingUnavailable("Pinned MiniLM could not be loaded from the offline cache") from error
        if model.get_sentence_embedding_dimension() != self.settings.embedding_dimension:
            raise EmbeddingUnavailable("Encoder dimension does not match the pinned manifest")
        self._model = model
        return model

    def encode(self, texts: list[str]):
        import numpy as np
        model = self.load()
        vectors = model.encode(list(texts), batch_size=64, convert_to_numpy=True,
                               normalize_embeddings=True, show_progress_bar=False)
        return validate_vectors(np.asarray(vectors, dtype=np.float32), len(texts),
                                self.settings.embedding_dimension)


def validate_vectors(vectors, count: int, dim: int):
    import numpy as np
    if vectors.shape != (count, dim):
        raise EmbeddingUnavailable(f"Unexpected embedding shape {vectors.shape}")
    if not np.isfinite(vectors).all():
        raise EmbeddingUnavailable("Non-finite embedding values")
    norms = np.linalg.norm(vectors, axis=1)
    if count and not np.allclose(norms, 1.0, atol=1e-3):
        raise EmbeddingUnavailable("Embeddings are not L2-normalized")
    return vectors


# ---------------------------------------------------------------- prototypes
@dataclass(frozen=True)
class PrototypeSet:
    version: str
    sha256: str
    labels: tuple[L, ...]          # one per example
    texts: tuple[str, ...]         # original example text

    @classmethod
    def load(cls, path) -> "PrototypeSet":
        raw = Path(path).read_bytes()
        data = json.loads(raw.decode("utf-8"))
        labels, texts = [], []
        for label, examples in data["examples"].items():
            for text in examples:
                labels.append(L(label))
                texts.append(text)
        missing = set(L) - set(labels)
        if missing:
            raise ValueError(f"Prototype set lacks labels: {sorted(missing)}")
        return cls(version=data["version"], sha256=hashlib.sha256(raw).hexdigest(),
                   labels=tuple(labels), texts=tuple(texts))


def prototype_cache_key(prototypes: PrototypeSet, settings: EncoderSettings, index: CatalogIndex) -> str:
    payload = {"prototypes": prototypes.sha256, "encoder": settings.fingerprint(),
               "normalization": NORMALIZATION_VERSION, "index": index.identity,
               "placeholders": PLACEHOLDER_WORDS, "classifier": EMBEDDING_CLASSIFIER_VERSION}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def prototype_vectors(prototypes: PrototypeSet, encoder: OfflineEncoder, index: CatalogIndex,
                      cache_dir: str | Path | None):
    """Encode once; reuse a cache file only when its key and contents validate."""
    import numpy as np
    key = prototype_cache_key(prototypes, encoder.settings, index)
    texts = [embedding_text(mask_message(index, t)) for t in prototypes.texts]
    dim = encoder.settings.embedding_dimension
    path = Path(cache_dir) / f"prototypes-{key[:24]}.npz" if cache_dir else None
    if path is not None and path.exists():
        try:
            with np.load(path, allow_pickle=False) as data:
                if str(data["key"]) == key and list(data["texts"]) == texts:
                    return validate_vectors(data["vectors"].astype(np.float32), len(texts), dim), key, True
        except (OSError, KeyError, ValueError, EmbeddingUnavailable):
            pass  # stale or corrupt cache -> re-encode
    vectors = encoder.encode(texts)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez(path, key=np.array(key), texts=np.array(texts), vectors=vectors)
    return vectors, key, False


# ------------------------------------------------------------------ decision
@dataclass(frozen=True)
class Thresholds:
    min_similarity: float
    min_margin: float

    def __post_init__(self):
        for value in (self.min_similarity, self.min_margin):
            if not math.isfinite(value):
                raise ValueError("Thresholds must be finite")


def label_scores(similarities, labels: tuple[L, ...]) -> dict[L, float]:
    best: dict[L, float] = {}
    for label, score in zip(labels, similarities):
        score = float(score)
        if label not in best or score > best[label]:
            best[label] = score
    return best


def decide(scores: dict[L, float], thresholds: Thresholds, *, guard_status: str = "pass",
           guard_reason: str | None = None, classifier_version: str = EMBEDDING_CLASSIFIER_VERSION
           ) -> IntentDecision:
    """Pure decision rule shared by live classification and offline calibration."""
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    score_records = tuple(IntentScore(label=label, score=round(value, 6)) for label, value in ranked)
    top_label, top = ranked[0]
    margin = top - ranked[1][1] if len(ranked) > 1 else top
    margin = max(0.0, margin)
    common = dict(classifier_id="embeddings", classifier_version=classifier_version,
                  scores=score_records, margin=round(margin, 6))
    if guard_status == "unsupported":
        return IntentDecision(status="decided", label=L.OUT_OF_SCOPE, reason=guard_reason, **common)
    if guard_status == "mixed":
        return IntentDecision(status="clarification", label=None, reason=guard_reason, **common)
    if top < thresholds.min_similarity or margin < thresholds.min_margin:
        return IntentDecision(status="clarification", label=None,
                              reason=f"uncertain_classification:top={top:.4f},margin={margin:.4f}", **common)
    if top_label == L.OUT_OF_SCOPE:
        return IntentDecision(status="clarification", label=None,
                              reason="possible_unsupported_without_guard_evidence", **common)
    return IntentDecision(status="decided", label=top_label,
                          reason=f"explicit_intent:{top_label}:top={top:.4f},margin={margin:.4f}", **common)


class EmbeddingClassifier:
    classifier_id = "embeddings"

    def __init__(self, *, encoder: OfflineEncoder, prototypes: PrototypeSet, index: CatalogIndex,
                 thresholds: Thresholds | None, cache_dir=None):
        self.encoder, self.prototypes, self.index = encoder, prototypes, index
        self.thresholds = thresholds
        self.cache_dir = cache_dir
        self.version = f"{EMBEDDING_CLASSIFIER_VERSION}+{GUARD_VERSION}+{prototypes.version}"
        self._vectors = None
        self.cache_key = None
        self.cache_hit = None

    def _ensure(self):
        if self._vectors is None:
            self._vectors, self.cache_key, self.cache_hit = prototype_vectors(
                self.prototypes, self.encoder, self.index, self.cache_dir)
        return self._vectors

    def scores(self, masked_texts: list[str]) -> list[dict[L, float]]:
        vectors = self._ensure()
        queries = self.encoder.encode([embedding_text(t) for t in masked_texts])
        sims = queries @ vectors.T
        return [label_scores(row, self.prototypes.labels) for row in sims]

    def classify(self, masked_text: str) -> IntentDecision:
        if self.thresholds is None:
            raise EmbeddingUnavailable("Embedding thresholds have not been calibrated")
        verdict = capability_guard(masked_text)
        # Explicit statistics preserve their subject type. Both classifiers use
        # the same patterns; ambiguous driver/team identities are resolved later.
        from .rules import RuleClassifier
        from .operations_v3 import template_operation
        rule = RuleClassifier().classify(masked_text)
        if (verdict.status == "pass" and rule.status == "decided" and (rule.label in
                (L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS, L.CONSTRUCTOR_PERFORMANCE, L.SEASON_DRIVERS)
                or template_operation(masked_text) is not None)):
            return IntentDecision(status="decided", label=rule.label,
                                  classifier_id=self.classifier_id, classifier_version=self.version,
                                  reason=f"explicit_intent:{rule.label}:operation_rule")
        scores = self.scores([masked_text])[0]
        reason = None if verdict.reason is None else f"{verdict.reason}:{','.join(verdict.categories)}"
        return decide(scores, self.thresholds, guard_status=verdict.status, guard_reason=reason,
                      classifier_version=self.version)
