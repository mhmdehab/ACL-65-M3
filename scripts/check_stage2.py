"""Verify Stage 2 (reusable M1 inference) and record measured evidence.

    python scripts/check_stage2.py

Runs the Stage 2 tests, regenerates and compares the committed metadata,
measures probability/AP/preprocessing parity, and writes
docs/stage2-verification.json. No model is fitted; sources and artifacts are
hashed before and after to prove they were not modified.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from importlib import metadata as importlib_metadata
import json
from pathlib import Path
import platform
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import average_precision_score  # noqa: E402

from f1_assistant.config import load_settings  # noqa: E402
from f1_assistant.prediction.artifacts import load_inference_models  # noqa: E402
from f1_assistant.prediction.explain import fitting_rows  # noqa: E402
from f1_assistant.preprocessing.features import FEATURE_BUILDER_VERSION, build_feature_tables  # noqa: E402
from f1_assistant.preprocessing.sources import load_source_tables  # noqa: E402

TESTS = ["tests/unit/test_m1_preprocessing.py", "tests/integration/test_m1_parity.py"]
PROBABILITY_TOLERANCE = 1e-9


def hash_tree(path: Path) -> dict[str, str]:
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob("*")) if p.is_file()}


def run(*args: str) -> dict:
    completed = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True)
    tail = (completed.stdout + completed.stderr).strip().splitlines()[-3:]
    return {"command": " ".join(args), "returncode": completed.returncode, "summary": tail}


def parity(settings) -> dict:
    tables = build_feature_tables(load_source_tables(settings.paths.data_dir))
    models = load_inference_models(settings.paths.model_bundle)
    m = tables.modeling
    saved = pd.read_csv(settings.paths.model_bundle.parent / "final_test_predictions.csv")
    test = m.loc[m["partition"].eq("test")].reset_index(drop=True)
    validation = m.loc[m["partition"].eq("validation")]
    per_model = {}
    for model_id, model in models.items():
        p = model.pipeline.predict_proba(tables.feature_matrix(test))[:, 1]
        ref = saved.loc[saved["Model"].eq(model_id.value)].merge(
            test[["raceId", "driverId"]].assign(p=p), on=["raceId", "driverId"], validate="one_to_one")
        ap = average_precision_score(validation["podium"].astype(int),
                                     model.pipeline.predict_proba(tables.feature_matrix(validation))[:, 1])
        fit = fitting_rows(model, m)
        medians_diff = float(np.max(np.abs(np.subtract(
            list(model.imputation_values.values()), fit[list(model.numeric_features)].median()))))
        per_model[model_id.value] = {
            "threshold": model.threshold,
            "test_rows_compared": int(len(ref)),
            "test_max_abs_probability_difference": float(np.abs(ref["p"] - ref["podium_probability"]).max()),
            "test_class_mismatches": int(((ref["p"] >= model.threshold).astype(int) != ref["predicted_podium"]).sum()),
            "validation_average_precision_difference": float(ap - model.validation_average_precision),
            "fitting_rows": int(len(fit)), "fit_seasons": list(model.fit_seasons),
            "imputation_median_max_abs_difference": medians_diff,
        }
    passed = all(r["test_rows_compared"] == 1354
                 and r["test_max_abs_probability_difference"] <= PROBABILITY_TOLERANCE
                 and r["test_class_mismatches"] == 0
                 and abs(r["validation_average_precision_difference"]) <= 1e-9
                 and r["imputation_median_max_abs_difference"] == 0 for r in per_model.values())
    return {"passed": passed, "rows": int(len(m)), "races": int(m["raceId"].nunique()),
            "podium_rows": int(m["podium"].sum()),
            "partitions": m["partition"].value_counts().to_dict(), "models": per_model}


def main() -> int:
    settings = load_settings()
    before = {**hash_tree(settings.paths.data_dir), **hash_tree(settings.paths.model_bundle.parent)}
    measured = parity(settings)
    tests = run("-m", "pytest", "-q", *TESTS)
    metadata_check = run("scripts/export_m1_metadata.py", "--check")
    after = {**hash_tree(settings.paths.data_dir), **hash_tree(settings.paths.model_bundle.parent)}
    passed = (measured["passed"] and tests["returncode"] == 0
              and metadata_check["returncode"] == 0 and before == after)
    evidence = {
        "stage": 2, "passed": passed,
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        **{name: importlib_metadata.version(name)
                           for name in ("numpy", "pandas", "scikit-learn", "shap", "joblib")}},
        "feature_builder_version": FEATURE_BUILDER_VERSION,
        "probability_tolerance": PROBABILITY_TOLERANCE,
        "parity": measured, "tests": tests, "metadata_check": metadata_check,
        "sources_and_artifacts_unchanged": before == after,
        "scope_note": ("Measured parity of M1 feature reconstruction, saved-pipeline inference and "
                       "SHAP setups. Not graph retrieval, UI validation, LLM behaviour or human review."),
    }
    target = ROOT / "docs/stage2-verification.json"
    target.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": passed, "tests": tests["summary"], "metadata": metadata_check["summary"]}, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
