"""Model-specific SHAP explanations reproducing the M1 step-17 setups (log-odds).

* Logistic regression: exact linear SHAP, independent masker over the full
  transformed fitting background (2006-2019).
* Histogram gradient boosting: TreeSHAP on the classifier's raw score.
* Neural network: permutation SHAP on logit(probability), 100 transformed
  fitting-background rows sampled with seed 0 from 2006-2017, seed 0, and
  ``max_evals = 10 * (2 * 23 + 1) = 470``.

Contributions are reordered from the transformed order (numeric then binary)
back to ``FEATURE_NAMES``. Explainers/backgrounds are cached per model; each
scored row is explained afresh. For the NN, a single-row call restarts the
seeded permutation sequence, so it can differ slightly from that row's value
inside a multi-row batch; additivity holds either way.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib

import numpy as np
import pandas as pd
import shap

from f1_assistant.contracts import FEATURE_NAMES, MLModelId, SHAPExplanation
from f1_assistant.prediction.artifacts import SHAP_METHODS, LoadedModel

XAI_RANDOM_STATE = 0
NN_BACKGROUND_ROWS = 100
NN_MAX_EVALS = 10 * (2 * len(FEATURE_NAMES) + 1)
ADDITIVITY_TOLERANCE = 1e-4


def logit(probability: np.ndarray | float) -> np.ndarray:
    """M1's log-odds transform (clipped at 1e-12)."""
    probability = np.clip(np.asarray(probability, dtype=float), 1e-12, 1 - 1e-12)
    return np.log(probability / (1 - probability))


def fitting_rows(model: LoadedModel, modeling: pd.DataFrame) -> pd.DataFrame:
    """The model's weight-fitting rows in M1 order (date, raceId, driverId)."""
    first, last = model.fit_seasons
    rows = modeling.loc[modeling["partition"].eq("train") & modeling["year"].between(first, last)]
    return rows[list(FEATURE_NAMES)].astype("Float64").astype("float64").reset_index(drop=True)


@dataclass(frozen=True)
class BatchExplanation:
    """Original-order contributions for several rows (used for global summaries)."""

    values: np.ndarray            # shape (n_rows, 23)
    base_values: np.ndarray       # shape (n_rows,)
    model_log_odds: np.ndarray    # shape (n_rows,)

    @property
    def max_additivity_error(self) -> float:
        return float(np.max(np.abs(self.base_values + self.values.sum(axis=1) - self.model_log_odds)))


class ModelExplainer:
    """Cached explainer for one saved pipeline and its M1 fitting background."""

    def __init__(self, model: LoadedModel, fit_X: pd.DataFrame) -> None:
        expected_rows = {MLModelId.NEURAL_NETWORK: (2006, 2017)}.get(model.model_id, (2006, 2019))
        if model.fit_seasons != expected_rows:
            raise ValueError(f"{model.model_id}: unexpected fitting seasons {model.fit_seasons}")
        self.model = model
        self.method = SHAP_METHODS[model.model_id]
        preprocessing = model.pipeline.named_steps["preprocessing"]
        self._preprocessing = preprocessing
        self._classifier = model.pipeline.named_steps["classifier"]
        transformed_order = list(preprocessing.get_feature_names_out())
        self._order = [transformed_order.index(name) for name in FEATURE_NAMES]
        background_t = preprocessing.transform(fit_X)
        self._verify_background(fit_X, background_t)

        if model.model_id is MLModelId.LOGISTIC_REGRESSION:
            background = background_t
            masker = shap.maskers.Independent(background, max_samples=len(fit_X))
            self._explainer = shap.LinearExplainer(self._classifier, masker)
        elif model.model_id is MLModelId.HISTOGRAM_GRADIENT_BOOSTING:
            background = None   # path-dependent TreeSHAP uses the fitted trees only
            self._explainer = shap.TreeExplainer(self._classifier)
        else:
            background = shap.utils.sample(background_t, nsamples=NN_BACKGROUND_ROWS,
                                           random_state=XAI_RANDOM_STATE)
            masker = shap.maskers.Independent(background, max_samples=NN_BACKGROUND_ROWS)
            classifier = self._classifier
            self._explainer = shap.PermutationExplainer(
                lambda z: logit(classifier.predict_proba(np.asarray(z, dtype=float))[:, 1]),
                masker, seed=XAI_RANDOM_STATE)
        digest = hashlib.sha256(np.ascontiguousarray(
            background_t if background is None else background).tobytes()).hexdigest()
        self.background_rows = len(fit_X) if background is None else len(background)
        self.background_id = (f"{model.model_id.value}|fit {model.fit_seasons[0]}-{model.fit_seasons[1]}"
                              f"|{self.background_rows} rows|sha256:{digest[:16]}")

    def _verify_background(self, fit_X: pd.DataFrame, background_t: np.ndarray) -> None:
        """The fitting rows must reproduce the imputer/scaler statistics stored in the pipeline."""
        numeric = list(self.model.numeric_features)
        medians = fit_X[numeric].median().to_numpy()
        np.testing.assert_allclose(list(self.model.imputation_values.values()), medians,
                                   err_msg=f"{self.model.model_id}: background medians differ")
        transformer = self._preprocessing.named_transformers_["numeric"]
        if hasattr(transformer, "named_steps") and "scaler" in transformer.named_steps:
            if not np.all(transformer.named_steps["scaler"].n_samples_seen_ == len(fit_X)):
                raise ValueError(f"{self.model.model_id}: background row count differs from fitting rows")
        if not np.isfinite(background_t).all():
            raise ValueError("Transformed background contains nonfinite values")

    def explain_batch(self, X: pd.DataFrame) -> BatchExplanation:
        X = X[list(FEATURE_NAMES)].astype("Float64").astype("float64")
        Xt = self._preprocessing.transform(X)
        if self.method == "permutation":
            explanation = self._explainer(Xt, max_evals=NN_MAX_EVALS, silent=True)
        elif self.method == "linear":
            explanation = self._explainer(pd.DataFrame(Xt, columns=self._preprocessing.get_feature_names_out()))
        else:
            explanation = self._explainer(Xt)
        values = np.asarray(explanation.values, dtype=float)[:, self._order]
        base = np.broadcast_to(np.asarray(explanation.base_values, dtype=float).reshape(-1),
                               (len(values),)).copy()
        model_log_odds = logit(self.model.pipeline.predict_proba(X)[:, 1])
        batch = BatchExplanation(values=values, base_values=base, model_log_odds=model_log_odds)
        if batch.max_additivity_error > ADDITIVITY_TOLERANCE:
            raise ValueError(f"{self.model.model_id}: SHAP additivity error "
                             f"{batch.max_additivity_error:.3g} exceeds {ADDITIVITY_TOLERANCE}")
        return batch

    def explain_row(self, row: pd.DataFrame) -> SHAPExplanation:
        """Live explanation of exactly one scored row; validated by the shared contract."""
        if len(row) != 1:
            raise ValueError("Explain exactly one row")
        batch = self.explain_batch(row)
        return SHAPExplanation(
            feature_names=FEATURE_NAMES, base_value=float(batch.base_values[0]),
            contributions=tuple(float(v) for v in batch.values[0]),
            model_output_log_odds=float(batch.model_log_odds[0]),
            method=self.method, background_id=self.background_id,
            model_artifact_hash=self.model.bundle_sha256,
        )
