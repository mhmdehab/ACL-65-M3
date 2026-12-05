"""Read-only loading of the saved M1 pipelines and their metadata.

Thresholds come from the final inference bundle. Fitting seasons and the
early-stopping split come from the matching individual baseline bundles, whose
pipelines must be identical to the final ones (their 0.5 thresholds are ignored).
Nothing here calls ``fit`` or writes to the model directory.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
from typing import Literal
import warnings

import joblib
import numpy as np
from sklearn.exceptions import InconsistentVersionWarning
from sklearn.pipeline import Pipeline

from f1_assistant.contracts import BINARY_FEATURES, FEATURE_NAMES, MLModelId

BASELINE_BUNDLE_FILES: dict[MLModelId, str] = {
    MLModelId.LOGISTIC_REGRESSION: "logistic_regression_baseline.joblib",
    MLModelId.HISTOGRAM_GRADIENT_BOOSTING: "hist_gradient_boosting_baseline.joblib",
    MLModelId.NEURAL_NETWORK: "shallow_neural_network_early_stopping.joblib",
}
SHAP_METHODS: dict[MLModelId, Literal["linear", "tree", "permutation"]] = {
    MLModelId.LOGISTIC_REGRESSION: "linear",
    MLModelId.HISTOGRAM_GRADIENT_BOOSTING: "tree",
    MLModelId.NEURAL_NETWORK: "permutation",
}


@dataclass(frozen=True)
class LoadedModel:
    model_id: MLModelId
    pipeline: Pipeline
    threshold: float
    feature_columns: tuple[str, ...]
    numeric_features: tuple[str, ...]
    binary_features: tuple[str, ...]
    fit_seasons: tuple[int, int]
    stopping_seasons: tuple[int, int] | None
    validation_average_precision: float
    pipeline_hash: str
    bundle_sha256: str

    @property
    def transformed_feature_order(self) -> tuple[str, ...]:
        return tuple(self.pipeline.named_steps["preprocessing"].get_feature_names_out())

    @property
    def imputation_values(self) -> dict[str, float]:
        """Training-fitted medians for the numeric features (the M1 missing-value encoding)."""
        numeric = self.pipeline.named_steps["preprocessing"].named_transformers_["numeric"]
        imputer = numeric.named_steps["imputer"] if hasattr(numeric, "named_steps") else numeric
        return {name: float(value) for name, value in zip(self.numeric_features, imputer.statistics_)}


def _load(path: Path) -> object:
    # joblib unpickles: only the repository's own trusted M1 artifacts are passed here
    # (paths come from local configuration, never from user input). Their SHA-256 is
    # recorded in the exported metadata so substituted files are detected.
    with warnings.catch_warnings():
        warnings.simplefilter("error", InconsistentVersionWarning)
        return joblib.load(path)


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_inference_models(bundle_path: str | Path) -> dict[MLModelId, LoadedModel]:
    """Load all three final pipelines and verify them against their baseline bundles."""
    bundle_path = Path(bundle_path)
    bundle_sha = sha256_file(bundle_path)
    final = _load(bundle_path)
    if set(final) != {model.value for model in MLModelId}:
        raise ValueError(f"Unexpected model keys in {bundle_path.name}: {sorted(final)}")
    loaded: dict[MLModelId, LoadedModel] = {}
    for model_id in MLModelId:
        entry = final[model_id.value]
        pipeline = entry["pipeline"]
        if tuple(entry["feature_columns"]) != FEATURE_NAMES:
            raise ValueError(f"{model_id}: feature order differs from FEATURE_NAMES")
        if tuple(pipeline.feature_names_in_) != FEATURE_NAMES:
            raise ValueError(f"{model_id}: pipeline input order differs from FEATURE_NAMES")
        if set(entry["binary_features"]) != BINARY_FEATURES:
            raise ValueError(f"{model_id}: binary features differ from the contract")
        if entry["form_window"] != 3 or entry["positive_class"] != 1:
            raise ValueError(f"{model_id}: unexpected form window or positive class")
        if not np.array_equal(pipeline.classes_, [0, 1]):
            raise ValueError(f"{model_id}: unexpected class labels")
        threshold = float(entry["threshold"])
        if not 0 < threshold < 1:
            raise ValueError(f"{model_id}: invalid stored threshold")

        baseline = _load(bundle_path.parent / BASELINE_BUNDLE_FILES[model_id])
        pipeline_hash = joblib.hash(pipeline)
        if joblib.hash(baseline["pipeline"]) != pipeline_hash:
            raise ValueError(f"{model_id}: final and baseline pipelines differ")
        if tuple(baseline["feature_columns"]) != FEATURE_NAMES:
            raise ValueError(f"{model_id}: baseline feature order differs")
        stopping = baseline.get("stopping_seasons")
        loaded[model_id] = LoadedModel(
            model_id=model_id, pipeline=pipeline, threshold=threshold,
            feature_columns=FEATURE_NAMES,
            numeric_features=tuple(entry["numeric_features"]),
            binary_features=tuple(entry["binary_features"]),
            fit_seasons=tuple(int(year) for year in baseline["train_seasons"]),
            stopping_seasons=None if stopping is None else tuple(int(year) for year in stopping),
            validation_average_precision=float(
                baseline["validation_metrics"]["PR-AUC (average precision)"]),
            pipeline_hash=pipeline_hash, bundle_sha256=bundle_sha,
        )
    return loaded
