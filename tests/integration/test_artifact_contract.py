"""Read-only schema and synthetic inference checks for the trusted M1 artifact.

These checks verify setup compatibility, not historical feature/probability
or SHAP parity. The baseline fixture was measured before dependency setup.
"""

from pathlib import Path
import hashlib
import json
import unittest
import warnings

import joblib
import pandas as pd
from sklearn.exceptions import InconsistentVersionWarning

from f1_assistant.contracts import BINARY_FEATURES, FEATURE_NAMES, MLModelId


class ArtifactContractTests(unittest.TestCase):
    def test_model_ids_feature_order_and_binary_fields_match_final_bundle(self):
        root = Path(__file__).resolve().parents[2]
        bundle = joblib.load(root / "Milestone 1/models/final_inference_models.joblib")
        self.assertEqual(set(bundle), {model.value for model in MLModelId})
        for name, model in bundle.items():
            with self.subTest(model=name):
                self.assertEqual(tuple(model["feature_columns"]), FEATURE_NAMES)
                self.assertEqual(set(model["binary_features"]), BINARY_FEATURES)
                self.assertEqual(model["form_window"], 3)
                self.assertEqual(tuple(model["pipeline"].feature_names_in_), FEATURE_NAMES)

    def test_synthetic_inference_matches_before_dependency_setup(self):
        root = Path(__file__).resolve().parents[2]
        fixture = json.loads((root / "tests/fixtures/synthetic_inference_baseline.json")
                             .read_text(encoding="utf-8"))
        artifact = root / "Milestone 1/models/final_inference_models.joblib"
        self.assertEqual(hashlib.sha256(artifact.read_bytes()).hexdigest(), fixture["artifact_sha256"])
        with warnings.catch_warnings():
            warnings.simplefilter("error", InconsistentVersionWarning)
            bundle = joblib.load(artifact)
        for name, item in bundle.items():
            with self.subTest(model=name):
                frame = pd.DataFrame([fixture["synthetic_row"]], columns=FEATURE_NAMES)
                probability = float(item["pipeline"].predict_proba(frame)[0, 1])
                expected = fixture["outputs"][name]
                self.assertAlmostEqual(probability, expected["probability"], delta=1e-12)
                self.assertEqual(item["threshold"], expected["threshold"])
                self.assertEqual(probability >= item["threshold"],
                                 expected["probability"] >= expected["threshold"])


if __name__ == "__main__":
    unittest.main()
