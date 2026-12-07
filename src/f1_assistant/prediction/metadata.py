"""Reproducible M1 inference metadata (versioned JSON; user decision 2026-12-05).

Contents: source/model provenance, population counts, data-derived feature
ranges, the shared binary-default reference, each model's imputation values,
and global SHAP summaries on the original 2020-2021 validation rows.

Confirmed choices recorded here:
* Ranges: observed min/max over all reconstructed 2006-2024 modeling rows.
* Binary defaults: one shared reference, the most frequent value over the
  2006-2019 training rows, used for every model.
* Imputation values are exported for all 17 numeric features per model; which
  fields the form prefills with them is decided in Stage 6.
Input validation that consumes these values is Stage 6 work.
"""

from __future__ import annotations

import json
import hashlib
import math
from pathlib import Path

import numpy as np
import pandas as pd

from f1_assistant.contracts import (
    BINARY_FEATURES, FEATURE_NAMES, FORM_COUNT_FEATURES, INTEGER_FEATURES, MLModelId, RATE_FEATURES,
)
from f1_assistant.preprocessing.features import FEATURE_BUILDER_VERSION, FEATURE_GROUPS, FeatureTables
from f1_assistant.prediction.artifacts import SHAP_METHODS, LoadedModel
from f1_assistant.prediction.explain import (
    NN_BACKGROUND_ROWS, NN_MAX_EVALS, XAI_RANDOM_STATE, BatchExplanation, ModelExplainer, fitting_rows,
)

METADATA_SCHEMA_VERSION = 1
METADATA_PATH = Path("artifacts") / "m1_inference_metadata.json"
RANGE_SCOPE = "Observed non-missing values over all reconstructed 2006-2024 modeling rows"
BINARY_DEFAULT_REFERENCE = "Most frequent value over the 2006-2019 training rows; shared by all models"
GLOBAL_SHAP_SCOPE = "Original M1 validation rows, seasons 2020-2021"


def feature_kind(name: str) -> str:
    if name in BINARY_FEATURES:
        return "binary"
    if name in RATE_FEATURES:
        return "rate"
    if name in FORM_COUNT_FEATURES:
        return "form_count"
    if name in INTEGER_FEATURES:
        return "integer"
    return "decimal"


def _number(value: float, name: str) -> int | float:
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("Metadata values must be finite")
    return int(value) if name in INTEGER_FEATURES else value


def feature_ranges(modeling: pd.DataFrame) -> list[dict]:
    group_of = {name: group for group, names in FEATURE_GROUPS.items() for name in names}
    records = []
    for name in FEATURE_NAMES:
        values = modeling[name].astype("Float64")
        observed = values.dropna()
        records.append({
            "name": name, "group": group_of[name], "kind": feature_kind(name),
            "min": _number(observed.min(), name), "max": _number(observed.max(), name),
            "observed_rows": int(len(observed)), "missing_rows": int(values.isna().sum()),
        })
    return records


def binary_defaults(modeling: pd.DataFrame) -> dict:
    train = modeling.loc[modeling["partition"].eq("train")]
    values, counts = {}, {}
    for name in sorted(BINARY_FEATURES, key=FEATURE_NAMES.index):
        frequency = train[name].astype(int).value_counts()
        if len(frequency) > 1 and frequency.iloc[0] == frequency.iloc[1]:
            raise ValueError(f"{name}: tied mode; a documented tie rule is required")
        values[name] = int(frequency.idxmax())
        counts[name] = {str(int(k)): int(v) for k, v in frequency.sort_index().items()}
    return {"reference": BINARY_DEFAULT_REFERENCE, "rows": int(len(train)),
            "values": values, "value_counts": counts}


def global_shap_summary(batch: BatchExplanation, grid_positions: np.ndarray) -> dict:
    by_feature_abs = np.abs(batch.values).mean(axis=0)
    by_feature_signed = batch.values.mean(axis=0)
    groups = {
        group: float(np.abs(batch.values[:, [FEATURE_NAMES.index(c) for c in names]].sum(axis=1)).mean())
        for group, names in FEATURE_GROUPS.items()}
    grid = batch.values[:, FEATURE_NAMES.index("grid_position")]
    return {
        "rows": int(len(batch.values)),
        "max_additivity_error": batch.max_additivity_error,
        "mean_base_value": float(batch.base_values.mean()),
        "mean_abs_by_feature": dict(zip(FEATURE_NAMES, map(float, by_feature_abs))),
        "mean_signed_by_feature": dict(zip(FEATURE_NAMES, map(float, by_feature_signed))),
        "mean_abs_net_by_group": groups,
        "grid_position_mean_shap": {
            "grid_1_to_3": float(grid[grid_positions <= 3].mean()),
            "grid_11_or_worse": float(grid[grid_positions >= 11].mean()),
        },
    }


def population_summary(tables: FeatureTables) -> dict:
    m = tables.modeling
    partitions = {}
    for name in ("train", "validation", "test"):
        rows = m.loc[m["partition"].eq(name)]
        partitions[name] = {"first_season": int(rows["year"].min()), "last_season": int(rows["year"].max()),
                            "races": int(rows["raceId"].nunique()), "rows": int(len(rows)),
                            "podium_rows": int(rows["podium"].sum())}
    summary = {"rows": int(len(m)), "races": int(m["raceId"].nunique()),
               "podium_rows": int(m["podium"].sum()), "partitions": partitions,
               "grid_zero_rows": int(m["pit_lane_start"].sum()),
               "no_qualifying_record_rows": int(m["has_quali_record"].eq(0).sum()),
               "home_rows": int(m["is_home"].sum())}
    if tables.population is not None:
        summary["excluded_known_nonstarters"] = int(len(tables.population.excluded_nonstarters))
    return summary


def build_metadata(tables: FeatureTables, models: dict[MLModelId, LoadedModel],
                   bundle_path: str, data_dir: str) -> dict:
    modeling = tables.modeling
    validation = modeling.loc[modeling["partition"].eq("validation")].reset_index(drop=True)
    X_validation = tables.feature_matrix(validation)
    grid_positions = validation["grid_position"].astype(float).to_numpy()
    model_records = {}
    for model_id, model in models.items():
        explainer = ModelExplainer(model, fitting_rows(model, modeling))
        batch = explainer.explain_batch(X_validation)
        model_records[model_id.value] = {
            "threshold": model.threshold, "pipeline_joblib_hash": model.pipeline_hash,
            "fit_seasons": list(model.fit_seasons),
            "stopping_seasons": None if model.stopping_seasons is None else list(model.stopping_seasons),
            "validation_average_precision": model.validation_average_precision,
            "transformed_feature_order": list(model.transformed_feature_order),
            "imputation_values": model.imputation_values,
            "shap": {"method": SHAP_METHODS[model_id], "units": "log_odds",
                     "background_id": explainer.background_id,
                     "background_rows": explainer.background_rows},
            "global_shap": global_shap_summary(batch, grid_positions),
        }
    return {
        "schema_version": METADATA_SCHEMA_VERSION,
        "generated_by": "scripts/export_m1_metadata.py",
        "feature_builder_version": FEATURE_BUILDER_VERSION,
        "sources": {"data_dir": data_dir, "sha256": dict(sorted(tables.source_hashes.items()))},
        "model_bundle": {"path": bundle_path,
                         "sha256": next(iter(models.values())).bundle_sha256},
        "population": population_summary(tables),
        "feature_ranges": {"scope": RANGE_SCOPE, "features": feature_ranges(modeling)},
        "binary_defaults": binary_defaults(modeling),
        "shap_setup": {"random_state": XAI_RANDOM_STATE, "nn_background_rows": NN_BACKGROUND_ROWS,
                       "nn_max_evals": NN_MAX_EVALS, "additivity_tolerance": 1e-4},
        "global_shap_scope": GLOBAL_SHAP_SCOPE,
        "models": model_records,
    }


def dumps(metadata: dict) -> str:
    return json.dumps(metadata, indent=2, sort_keys=False, allow_nan=False) + "\n"


def load_metadata(path: str | Path) -> dict:
    metadata = json.loads(Path(path).read_text(encoding="utf-8"))
    if metadata.get("schema_version") != METADATA_SCHEMA_VERSION:
        raise ValueError("Unsupported M1 metadata schema version")
    return metadata


def check_provenance(metadata: dict, source_hashes: dict[str, str], bundle_sha256: str,
                     *, data_dir: str | Path | None = None) -> None:
    """Refuse metadata generated from different source CSVs or a different model bundle."""
    if metadata["sources"]["sha256"] != dict(sorted(source_hashes.items())):
        if data_dir is None or set(source_hashes) != set(metadata["sources"]["sha256"]):
            raise ValueError("M1 metadata was generated from different source CSVs")
        # Optional explicit checkout verification: accept LF/CRLF only, never
        # changed CSV contents or hashes unrelated to the files actually loaded.
        for name, expected in metadata["sources"]["sha256"].items():
            raw = (Path(data_dir) / name).read_bytes()
            lf = raw.replace(b"\r\n", b"\n")
            variants = (raw, lf, lf.replace(b"\n", b"\r\n"))
            if (hashlib.sha256(raw).hexdigest() != source_hashes[name] or
                    expected not in {hashlib.sha256(b).hexdigest() for b in variants}):
                raise ValueError("M1 metadata was generated from different source CSV contents")
    if metadata["model_bundle"]["sha256"] != bundle_sha256:
        raise ValueError("M1 metadata was generated from a different model bundle")
    if metadata["feature_builder_version"] != FEATURE_BUILDER_VERSION:
        raise ValueError("M1 metadata was generated by a different feature-builder version")
