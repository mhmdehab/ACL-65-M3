"""Stage 2 parity, leakage and XAI checks against the real M1 data and artifacts.

Reference values come from the saved M1 outputs (final_test_predictions.csv,
values stored inside the model bundles, and the executed notebook output).
Edge-case expectations are recomputed independently from the raw CSVs.
No test fits a model or writes to the source/model directories.
"""

from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from f1_assistant.contracts import FEATURE_NAMES, MLModelId
from f1_assistant.prediction.artifacts import load_inference_models
from f1_assistant.prediction.explain import ModelExplainer, fitting_rows, logit
from f1_assistant.prediction.metadata import METADATA_PATH, check_provenance, load_metadata
from f1_assistant.preprocessing.cache import load_or_build_feature_tables
from f1_assistant.preprocessing.features import FEATURE_GROUPS, build_feature_tables
from f1_assistant.preprocessing.mappings import classify_mechanical_status
from f1_assistant.preprocessing.population import CUTOFF_KNOWN_NONSTART_STATUSES
from f1_assistant.preprocessing.sources import SourceTables, load_source_tables

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "Milestone 1/data"
MODEL_DIR = ROOT / "Milestone 1/models"
BUNDLE = MODEL_DIR / "final_inference_models.joblib"
PROBABILITY_TOLERANCE = 1e-9   # confirmed by the user, 2026-12-05
LR, HGB, NN = MLModelId.LOGISTIC_REGRESSION, MLModelId.HISTOGRAM_GRADIENT_BOOSTING, MLModelId.NEURAL_NETWORK


def _hash_dir(path: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(path.glob("*")) if p.is_file()}


class M1Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data_hashes = _hash_dir(DATA_DIR)
        cls.model_hashes = _hash_dir(MODEL_DIR)
        cls.sources = load_source_tables(DATA_DIR)
        cls.tables = build_feature_tables(cls.sources)
        cls.m = cls.tables.modeling
        cls.models = load_inference_models(BUNDLE)

    @classmethod
    def tearDownClass(cls):
        assert _hash_dir(DATA_DIR) == cls.data_hashes, "Source CSVs changed"
        assert _hash_dir(MODEL_DIR) == cls.model_hashes, "Model artifacts changed"

    def row(self, race_id: int, driver_id: int) -> pd.Series:
        match = self.m.loc[self.m["raceId"].eq(race_id) & self.m["driverId"].eq(driver_id)]
        self.assertEqual(len(match), 1)
        return match.iloc[0]

    def race_id(self, year: int, name: str) -> int:
        races = self.sources["races"]
        return int(races.loc[races["year"].eq(year) & races["name"].eq(name), "raceId"].item())

    def driver_id(self, surname: str, forename: str) -> int:
        d = self.sources["drivers"]
        return int(d.loc[d["surname"].eq(surname) & d["forename"].eq(forename), "driverId"].item())


class PopulationParityTests(M1Fixture):
    def test_counts_match_m1(self):
        m = self.m
        self.assertEqual((len(m), m["raceId"].nunique(), int(m["podium"].sum())), (7893, 375, 1125))
        self.assertEqual(m["partition"].value_counts().to_dict(), {"train": 5760, "test": 1354, "validation": 779})
        self.assertFalse(m.duplicated(["raceId", "driverId"]).any())
        self.assertEqual(list(m.columns[8:31]), list(FEATURE_NAMES))
        missing = m[list(FEATURE_NAMES)].isna().sum()
        self.assertEqual(missing[missing > 0].to_dict(), {
            "q1_gap_to_fastest_pct": 98, "driver_prev_standing": 493, "constructor_prev_standing": 417,
            "driver_form_podium_rate": 73, "driver_form_mean_finish": 73, "driver_form_mech_dnf_rate": 73,
            "constructor_form_podium_rate": 40, "constructor_form_mean_finish": 40,
            "constructor_form_mech_dnf_rate": 40})
        self.assertEqual(int(m["pit_lane_start"].sum()), 77)
        self.assertEqual(int(m["has_quali_record"].eq(0).sum()), 23)
        self.assertEqual(int(m["grid_penalty"].ne(0).sum()), 2287)
        self.assertEqual(int(m["is_home"].sum()), 298)
        self.assertEqual(int((m["grid_position"] > m["field_size"]).sum()), 8)

    def test_known_nonstarter_policy(self):
        population = self.tables.population
        excluded = population.excluded_nonstarters
        self.assertEqual(len(excluded), 21)
        self.assertTrue(excluded["status"].isin(CUTOFF_KNOWN_NONSTART_STATUSES).all())
        self.assertTrue(excluded["podium"].eq(0).all())
        self.assertFalse(self.tables.outcomes["status"].isin(CUTOFF_KNOWN_NONSTART_STATUSES).any())
        retained_codes = population.population.loc[population.population["positionText"].isin(["W", "F"])]
        self.assertEqual(len(retained_codes), 26)   # W/F codes with another status stay in scope
        self.assertEqual(len(population.window_entrants), 7914)

    def test_outcomes_stay_separate(self):
        self.assertFalse({"best_positionOrder", "status", "points", "laps"} & set(FEATURE_NAMES))
        self.assertEqual(len(self.tables.outcomes), len(self.m))


class ProbabilityParityTests(M1Fixture):
    def test_test_partition_matches_saved_predictions(self):
        saved = pd.read_csv(MODEL_DIR / "final_test_predictions.csv")
        test = self.m.loc[self.m["partition"].eq("test")].reset_index(drop=True)
        X = self.tables.feature_matrix(test)
        for model_id, model in self.models.items():
            with self.subTest(model=model_id.value):
                probability = model.pipeline.predict_proba(X)[:, 1]
                ours = test[["raceId", "driverId", "podium"]].assign(p=probability)
                ref = saved.loc[saved["Model"].eq(model_id.value)].merge(
                    ours, on=["raceId", "driverId"], validate="one_to_one", suffixes=("_saved", ""))
                self.assertEqual(len(ref), 1354)
                self.assertLessEqual(float(np.abs(ref["p"] - ref["podium_probability"]).max()),
                                     PROBABILITY_TOLERANCE)
                self.assertTrue((ref["selected_threshold"] == model.threshold).all())
                np.testing.assert_array_equal((ref["p"] >= model.threshold).astype(int), ref["predicted_podium"])
                np.testing.assert_array_equal(ref["podium"], ref["podium_saved"])

    def test_validation_partition_reproduces_stored_average_precision(self):
        validation = self.m.loc[self.m["partition"].eq("validation")]
        X = self.tables.feature_matrix(validation)
        for model_id, model in self.models.items():
            with self.subTest(model=model_id.value):
                ap = average_precision_score(validation["podium"].astype(int), model.pipeline.predict_proba(X)[:, 1])
                self.assertAlmostEqual(ap, model.validation_average_precision, delta=1e-9)

    def test_training_rows_reproduce_fitted_preprocessing_statistics(self):
        for model_id, model in self.models.items():
            with self.subTest(model=model_id.value):
                fit = fitting_rows(model, self.m)
                self.assertEqual(len(fit), 4921 if model_id is NN else 5760)
                numeric = fit[list(model.numeric_features)]
                np.testing.assert_allclose(list(model.imputation_values.values()), numeric.median().to_numpy())
                transformer = model.pipeline.named_steps["preprocessing"].named_transformers_["numeric"]
                if hasattr(transformer, "named_steps"):
                    scaler = transformer.named_steps["scaler"]
                    imputed = numeric.fillna(pd.Series(model.imputation_values))
                    np.testing.assert_allclose(scaler.mean_, imputed.mean().to_numpy(), rtol=1e-12, atol=1e-12)
                    np.testing.assert_allclose(scaler.var_, imputed.var(ddof=0).to_numpy(), rtol=1e-10, atol=1e-12)

    def test_notebook_inference_example(self):
        row = self.row(1032, 1)   # Hamilton, 2020 Styrian GP (M1 cell 156)
        expected = dict(zip(FEATURE_NAMES, [
            1, 0, 1, 0, 0.0, 0, 12.0, 4, 0, 1, 37.0, 1, 1, 1, 3, 1 / 3, 4.0, 0.0, 3, 1 / 3, 37 / 6, 1 / 6, 0]))
        for name, value in expected.items():
            self.assertAlmostEqual(float(row[name]), value, places=6, msg=name)
        X = self.tables.feature_matrix(row.to_frame().T)
        reported = {LR: (0.645556, 0.990626), HGB: (0.763666, 0.721914), NN: (0.648976, 0.627721)}
        partial = X.copy()
        partial["q1_gap_to_fastest_pct"], partial["q1_time_missing"] = np.nan, 1.0
        for model_id, (complete_p, partial_p) in reported.items():
            pipeline = self.models[model_id].pipeline
            self.assertAlmostEqual(pipeline.predict_proba(X)[0, 1], complete_p, places=6)
            self.assertAlmostEqual(pipeline.predict_proba(partial)[0, 1], partial_p, places=6)


class RepresentativeRowTests(M1Fixture):
    """Season opener, debut, team change, missing qualifying/Q1, grid 0, plus M1 case rows."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        results = cls.sources["results"].merge(
            cls.sources["races"][["raceId", "year", "round", "name", "date"]], on="raceId")
        indy = results["name"].eq("Indianapolis 500") & results["year"].between(1950, 1960)
        status = cls.sources["status"].set_index("statusId")["status"]
        results = results.loc[~indy].assign(
            mech=lambda f: f["statusId"].map(status).map(lambda s: classify_mechanical_status(s)[0] == "mechanical"))
        order = (results[["raceId", "year", "round"]].drop_duplicates().sort_values(["year", "round"])
                 .reset_index(drop=True).reset_index().set_index("raceId")["index"])
        entries = results.groupby(["raceId", "driverId"]).agg(
            finish=("positionOrder", "min"), mech=("mech", "any"),
            constructorId=("constructorId", lambda v: v.iloc[0] if v.nunique() == 1 and v.notna().all() else pd.NA))
        entries = entries.reset_index()
        entries["order"] = entries["raceId"].map(order)
        cls.raw_entries = entries

    def brute_form(self, race_id, driver_id, constructor_id):
        e, now = self.raw_entries, self.raw_entries.loc[self.raw_entries["raceId"].eq(race_id), "order"].iloc[0]
        driver = e.loc[e["driverId"].eq(driver_id) & e["order"].lt(now)].sort_values("order").tail(3)
        team = e.loc[e["constructorId"].eq(constructor_id) & e["order"].lt(now)]
        team = team.loc[team["order"].isin(sorted(team["order"].unique())[-3:])]
        def rates(frame):
            if frame.empty:
                return (0, math.nan, math.nan, math.nan)
            return (frame["order"].nunique(), frame["finish"].le(3).mean(), frame["finish"].astype(float).mean(),
                    frame["mech"].mean())
        return rates(driver), rates(team)

    def assert_form(self, row):
        driver, team = self.brute_form(int(row["raceId"]), int(row["driverId"]), int(row["constructorId"]))
        names = ["races", "podium_rate", "mean_finish", "mech_dnf_rate"]
        for prefix, expected in (("driver", driver), ("constructor", team)):
            for name, value in zip(names, expected):
                got = float(row[f"{prefix}_form_{name}"]) if pd.notna(row[f"{prefix}_form_{name}"]) else math.nan
                if math.isnan(value):
                    self.assertTrue(math.isnan(got), f"{prefix}_form_{name}")
                else:
                    self.assertAlmostEqual(got, value, places=12, msg=f"{prefix}_form_{name}")

    def test_form_matches_brute_force_on_sample(self):
        for _, row in self.m.sample(150, random_state=0).iterrows():
            self.assert_form(row)

    def test_debut_rows(self):
        debuts = self.m.loc[self.m["driver_form_races"].eq(0)]
        self.assertEqual(len(debuts), 73)
        for _, row in debuts.head(10).iterrows():
            self.assert_form(row)
            self.assertTrue(pd.isna(row["driver_form_podium_rate"]))

    def test_team_change_uses_new_team_history(self):
        e = self.raw_entries.sort_values("order")
        e = e.assign(previous=e.groupby("driverId")["constructorId"].shift(1))
        changes = e.loc[e["previous"].notna() & e["constructorId"].ne(e["previous"])]
        keys = self.m.merge(changes[["raceId", "driverId"]], on=["raceId", "driverId"])
        self.assertGreater(len(keys), 50)
        for _, row in keys.head(15).iterrows():
            self.assert_form(row)
        teammates = self.m.groupby(["raceId", "constructorId"])["constructor_form_podium_rate"].nunique(dropna=False)
        self.assertTrue(teammates.le(1).all())

    def test_season_openers_and_previous_standings(self):
        openers = self.m.loc[self.m["round"].eq(1)]
        self.assertTrue(openers[["driver_standing_available", "constructor_standing_available"]].eq(0).all().all())
        self.assertTrue(openers[["driver_prev_points", "driver_prev_wins", "constructor_prev_points"]].eq(0).all().all())
        self.assertTrue(openers[["driver_prev_standing", "constructor_prev_standing"]].isna().all().all())
        races, standings = self.sources["races"], self.sources["driver_standings"]
        for _, row in self.m.loc[self.m["round"].gt(1)].sample(100, random_state=1).iterrows():
            season = races.loc[races["year"].eq(row["year"]) & races["round"].lt(row["round"])
                               & races["raceId"].isin(self.sources["results"]["raceId"])]
            previous = int(season.sort_values("round")["raceId"].iloc[-1])
            snap = standings.loc[standings["raceId"].eq(previous) & standings["driverId"].eq(row["driverId"])]
            if snap.empty:
                self.assertEqual(row["driver_standing_available"], 0)
            else:
                self.assertEqual((row["driver_prev_points"], row["driver_prev_standing"], row["driver_prev_wins"]),
                                 (snap["points"].item(), snap["position"].item(), snap["wins"].item()))

    def test_missing_qualifying_and_q1(self):
        quali = self.sources["qualifying"]
        no_record = self.m.loc[self.m["has_quali_record"].eq(0)]
        merged = no_record.merge(quali, on=["raceId", "driverId"], how="left", indicator=True)
        self.assertTrue(merged["_merge"].eq("left_only").all())
        self.assertTrue(no_record["grid_penalty"].eq(0).all() and no_record["q1_time_missing"].eq(1).all())
        with_record_no_q1 = self.m.loc[self.m["has_quali_record"].eq(1) & self.m["q1_time_missing"].eq(1)]
        self.assertEqual(len(with_record_no_q1), 98 - 23)
        raw_q1 = with_record_no_q1.merge(quali, on=["raceId", "driverId"])["q1"]
        self.assertTrue(raw_q1.isna().all())

    def test_grid_zero_encoding(self):
        results = self.sources["results"]
        grid0 = self.m.loc[self.m["pit_lane_start"].eq(1)]
        raw = grid0.merge(results, on=["raceId", "driverId"], suffixes=("", "_raw"))
        self.assertTrue(raw["grid"].eq(0).all())
        sizes = self.m.groupby("raceId").size()
        self.assertTrue((grid0["grid_position"].to_numpy() == grid0["raceId"].map(sizes).to_numpy()).all())

    def test_m1_local_case_rows(self):
        vettel = self.row(self.race_id(2020, "Turkish Grand Prix"), self.driver_id("Vettel", "Sebastian"))
        self.assertEqual((vettel["grid_position"], vettel["driver_prev_standing"], vettel["grid_penalty"]), (11, 14, -1))
        self.assertAlmostEqual(vettel["q1_gap_to_fastest_pct"], 4.9972, places=4)
        self.assertEqual((vettel["driver_prev_points"], vettel["constructor_form_podium_rate"]), (18.0, 0.0))
        hamilton = self.row(self.race_id(2020, "Italian Grand Prix"), self.driver_id("Hamilton", "Lewis"))
        self.assertEqual((hamilton["grid_position"], hamilton["driver_prev_standing"], hamilton["driver_prev_wins"]),
                         (1, 1, 5))
        self.assertEqual((hamilton["q1_gap_to_fastest_pct"], hamilton["driver_prev_points"],
                          hamilton["driver_form_podium_rate"], hamilton["constructor_form_podium_rate"]),
                         (0.0, 157.0, 1.0, 1.0))


class LeakageTests(M1Fixture):
    def test_same_race_and_future_outcomes_do_not_change_predictors(self):
        target = 1032   # 2020 Styrian Grand Prix (validation season)
        races = self.sources["races"]
        cutoff = races.loc[races["raceId"].eq(target), "date"].item()
        later = set(races.loc[races["date"].ge(cutoff), "raceId"])
        tables = {name: frame.copy(deep=True) for name, frame in self.sources.tables.items()}
        status = tables["status"]
        engine = int(status.loc[status["status"].eq("Engine"), "statusId"].item())
        nonstart = set(status.loc[status["status"].isin(CUTOFF_KNOWN_NONSTART_STATUSES), "statusId"])
        results = tables["results"]
        affected = results["raceId"].isin(later)
        changeable = affected & ~results["statusId"].isin(nonstart)
        # Reverse finishing order among starters only: a known non-starter with a podium
        # violates the M1 population contract (and is rejected by the builder).
        for race_id, idx in results.loc[changeable].groupby("raceId").groups.items():
            results.loc[idx, "positionOrder"] = results.loc[idx, "positionOrder"].to_numpy()[::-1]
        results.loc[changeable, "statusId"] = engine
        results.loc[affected, ["points", "laps"]] = [99.0, 1]
        for name in ("driver_standings", "constructor_standings"):
            frame = tables[name]
            rows = frame["raceId"].isin(later)
            frame.loc[rows, "points"] = frame.loc[rows, "points"] * 2 + 7
            frame.loc[rows, "wins"] = frame.loc[rows, "wins"] + 1
        perturbed = build_feature_tables(SourceTables(tables=tables, file_hashes=self.sources.file_hashes)).modeling

        def at(frame, race):
            return frame.loc[frame["raceId"].eq(race)].set_index("driverId")[list(FEATURE_NAMES)]
        pd.testing.assert_frame_equal(at(self.m, target), at(perturbed, target))
        # Sanity: the perturbation does reach a later race's history.
        next_race = 1033
        self.assertFalse(at(self.m, next_race).equals(at(perturbed, next_race)))
        self.assertTrue(self.m.loc[self.m["raceId"].eq(target), "podium"].ne(
            perturbed.loc[perturbed["raceId"].eq(target), "podium"]).any())


class ExplanationTests(M1Fixture):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.explainers = {mid: ModelExplainer(model, fitting_rows(model, cls.m)) for mid, model in cls.models.items()}

    def case(self, year, name, surname, forename):
        row = self.row(self.race_id(year, name), self.driver_id(surname, forename))
        return self.tables.feature_matrix(row.to_frame().T)

    def test_live_rows_are_additive_and_ordered(self):
        X = self.case(2020, "Turkish Grand Prix", "Vettel", "Sebastian")
        for model_id, explainer in self.explainers.items():
            with self.subTest(model=model_id.value):
                explanation = explainer.explain_row(X)   # contract validates 1e-4 additivity
                self.assertEqual(explanation.feature_names, FEATURE_NAMES)
                p = self.models[model_id].pipeline.predict_proba(X)[0, 1]
                self.assertAlmostEqual(explanation.model_output_log_odds, float(logit(p)), places=12)
                self.assertEqual(explanation.method, {LR: "linear", HGB: "tree", NN: "permutation"}[model_id])
        self.assertEqual(self.explainers[NN].background_rows, 100)
        self.assertEqual(self.explainers[LR].background_rows, 5760)

    def test_reported_m1_local_contributions(self):
        # M1 notebook markdown, step 17 (deterministic LR/HGB explanations).
        vettel = self.case(2020, "Turkish Grand Prix", "Vettel", "Sebastian")
        hamilton = self.case(2020, "Italian Grand Prix", "Hamilton", "Lewis")
        expectations = [
            (LR, vettel, {"q1_gap_to_fastest_pct": -0.355, "driver_prev_standing": -0.196, "grid_penalty": -0.169,
                          "constructor_form_mean_finish": 0.229, "grid_position": 0.109}),
            (HGB, vettel, {"grid_position": -0.955, "q1_gap_to_fastest_pct": -0.519,
                           "driver_prev_standing": -0.352, "constructor_form_mean_finish": 0.406}),
            (LR, hamilton, {"grid_position": 3.450, "driver_prev_standing": 0.767, "constructor_form_mean_finish": 0.679,
                            "driver_prev_points": 0.634, "driver_form_podium_rate": 0.568,
                            "constructor_prev_points": -0.546}),
        ]
        for model_id, X, expected in expectations:
            contributions = dict(zip(FEATURE_NAMES, self.explainers[model_id].explain_row(X).contributions))
            for name, value in expected.items():
                self.assertAlmostEqual(contributions[name], value, delta=0.0005, msg=f"{model_id} {name}")

    def test_linear_shap_matches_closed_form(self):
        X = self.case(2020, "Italian Grand Prix", "Hamilton", "Lewis")
        model = self.models[LR]
        pre, clf = model.pipeline.named_steps["preprocessing"], model.pipeline.named_steps["classifier"]
        background = pre.transform(fitting_rows(model, self.m))
        closed = clf.coef_[0] * (pre.transform(X)[0] - background.mean(axis=0))
        order = [list(pre.get_feature_names_out()).index(name) for name in FEATURE_NAMES]
        np.testing.assert_allclose(self.explainers[LR].explain_row(X).contributions, closed[order], atol=1e-10)

    def test_no_fit_on_inference_paths(self):
        targets = [(cls, name) for cls in (Pipeline, ColumnTransformer, SimpleImputer, StandardScaler,
                                           LogisticRegression, HistGradientBoostingClassifier, MLPClassifier)
                   for name in ("fit", "fit_transform", "partial_fit") if hasattr(cls, name)]
        patches = [mock.patch.object(cls, name, side_effect=AssertionError(f"{cls.__name__}.{name}"))
                   for cls, name in targets]
        for patch in patches:
            patch.start()
        try:
            models = load_inference_models(BUNDLE)
            X = self.case(2020, "Turkish Grand Prix", "Vettel", "Sebastian")
            for model_id, model in models.items():
                model.pipeline.predict_proba(X)
                ModelExplainer(model, fitting_rows(model, self.m)).explain_row(X)
        finally:
            for patch in patches:
                patch.stop()


class MetadataTests(M1Fixture):
    def test_committed_metadata_provenance_and_contents(self):
        metadata = load_metadata(ROOT / METADATA_PATH)
        check_provenance(metadata, self.sources.file_hashes, next(iter(self.models.values())).bundle_sha256,
                         data_dir=ROOT / "Milestone 1/data")
        self.assertEqual(metadata["population"]["rows"], 7893)
        ranges = {f["name"]: f for f in metadata["feature_ranges"]["features"]}
        self.assertEqual(list(ranges), list(FEATURE_NAMES))
        for name in FEATURE_NAMES:
            observed = self.m[name].dropna().astype(float)
            self.assertEqual((ranges[name]["min"], ranges[name]["max"]), (observed.min(), observed.max()))
        self.assertEqual(metadata["binary_defaults"]["rows"], 5760)
        text = json.dumps(metadata)
        self.assertNotIn("best_positionOrder", text)
        for model_id, model in self.models.items():
            record = metadata["models"][model_id.value]
            self.assertEqual(record["threshold"], model.threshold)
            self.assertEqual(record["imputation_values"], model.imputation_values)

    def test_global_shap_matches_m1_notebook_output(self):
        metadata = load_metadata(ROOT / METADATA_PATH)
        notebook_features = {   # M1 cell 144 output (3 decimals)
            LR: {"grid_position": 1.699, "driver_prev_standing": 0.362, "constructor_form_mean_finish": 0.254,
                 "constructor_prev_points": 0.248, "driver_prev_points": 0.234, "q1_gap_to_fastest_pct": 0.101},
            HGB: {"grid_position": 1.133, "driver_prev_standing": 0.393, "constructor_form_mean_finish": 0.418,
                  "q1_gap_to_fastest_pct": 0.160, "driver_form_mean_finish": 0.101},
            NN: {"grid_position": 1.365, "driver_form_podium_rate": 0.387, "constructor_prev_standing": 0.307,
                 "driver_form_mech_dnf_rate": 0.225, "driver_form_mean_finish": 0.189},
        }
        notebook_groups = {
            LR: {"grid": 1.735, "standings": 0.543, "form": 0.306, "qualifying": 0.235, "geography": 0.012},
            HGB: {"grid": 1.133, "standings": 0.463, "form": 0.526, "qualifying": 0.164, "geography": 0.001},
            NN: {"grid": 1.387, "standings": 0.676, "form": 0.581, "qualifying": 0.241, "geography": 0.024},
        }
        for model_id in MLModelId:
            summary = metadata["models"][model_id.value]["global_shap"]
            self.assertEqual(summary["rows"], 779)
            self.assertLessEqual(summary["max_additivity_error"], 1e-4)
            self.assertEqual(set(summary["mean_abs_net_by_group"]), set(FEATURE_GROUPS))
            for name, value in notebook_features[model_id].items():
                self.assertAlmostEqual(summary["mean_abs_by_feature"][name], value, delta=0.0005)
            for name, value in notebook_groups[model_id].items():
                self.assertAlmostEqual(summary["mean_abs_net_by_group"][name], value, delta=0.0005)


class CacheTests(M1Fixture):
    def test_parquet_cache_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            built = load_or_build_feature_tables(DATA_DIR, directory)
            cached = load_or_build_feature_tables(DATA_DIR, directory)
            self.assertIsNone(cached.population)
            pd.testing.assert_frame_equal(built.modeling, cached.modeling)
            pd.testing.assert_frame_equal(built.outcomes, cached.outcomes)
            pd.testing.assert_frame_equal(self.m, cached.modeling)


if __name__ == "__main__":
    unittest.main()
