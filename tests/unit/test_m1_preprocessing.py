"""Synthetic tests for the extracted M1 cleaning and feature rules."""

import math
import unittest

import numpy as np
import pandas as pd

from f1_assistant.preprocessing.features import build_form_features
from f1_assistant.preprocessing.mappings import (
    classify_home_country, classify_mechanical_status, driver_country_lookup,
)
from f1_assistant.preprocessing.population import resolve_driver_race_entries
from f1_assistant.preprocessing.sources import duration_to_seconds, parse_semantic_column


class SemanticTypingTests(unittest.TestCase):
    def test_durations_and_missing_markers(self):
        parsed = duration_to_seconds(pd.Series(["1:35.347", "83.1", r"\N", "", "+5.478", "1:02:03.5"]))
        self.assertAlmostEqual(parsed[0], 95.347)
        self.assertAlmostEqual(parsed[1], 83.1)
        self.assertTrue(parsed[2:5].isna().all())
        self.assertAlmostEqual(parsed[5], 3723.5)

    def test_integer_typing_rejects_fractions_and_keeps_zero(self):
        parsed = parse_semantic_column(pd.Series(["0", "3", "2.5", r"\N"]), "integer")
        self.assertEqual(str(parsed.dtype), "Int64")
        self.assertEqual(parsed[0], 0)
        self.assertTrue(pd.isna(parsed[2]) and pd.isna(parsed[3]))


class DuplicateResolutionTests(unittest.TestCase):
    """Copies the M1 step-7 adversarial fixture."""

    def setUp(self):
        self.fixture = pd.DataFrame([
            [10, 1, 101, 5, 1, 2], [11, 1, 101, 8, 2, 3],
            [12, 1, 102, 0, 3, 4], [13, 1, 102, 0, 3, 4],
            [14, 2, 103, 7, 4, 8], [15, 2, 103, pd.NA, 4, 9],
            [16, 2, 104, 0, 5, 10], [17, 2, 104, 6, 5, 1],
            [18, 2, 105, 2, 6, 5],
        ], columns=["resultId", "raceId", "driverId", "grid", "constructorId", "positionOrder"]).astype("Int64")

    def test_consensus_attribution_and_labels(self):
        result, audit = resolve_driver_race_entries(self.fixture)
        by_driver = result.set_index("driverId")
        self.assertEqual(len(result), 5)
        self.assertEqual(by_driver.loc[101, "podium"], 1)
        self.assertTrue(pd.isna(by_driver.loc[101, "grid"]) and pd.isna(by_driver.loc[101, "constructorId"]))
        self.assertEqual(by_driver.loc[102, "grid"], 0)
        self.assertTrue(pd.isna(by_driver.loc[103, "grid"]) and pd.isna(by_driver.loc[104, "grid"]))
        self.assertEqual(by_driver.loc[105, "grid"], 2)
        self.assertEqual(audit.set_index("driverId").loc[102, "label_representative_resultId"], 12)

    def test_order_and_outcome_invariance(self):
        base, _ = resolve_driver_race_entries(self.fixture)
        shuffled, _ = resolve_driver_race_entries(self.fixture.sample(frac=1, random_state=7))
        pd.testing.assert_frame_equal(base, shuffled)
        altered = self.fixture.copy()
        altered["positionOrder"] = list(reversed(self.fixture["positionOrder"].tolist()))
        changed, _ = resolve_driver_race_entries(altered)
        pd.testing.assert_frame_equal(base[["raceId", "driverId", "grid", "constructorId"]],
                                      changed[["raceId", "driverId", "grid", "constructorId"]])

    def test_missing_label_is_rejected(self):
        broken = self.fixture.copy()
        broken.loc[0, "positionOrder"] = pd.NA
        with self.assertRaises(ValueError):
            resolve_driver_race_entries(broken)


class MappingTests(unittest.TestCase):
    def test_mechanical_taxonomy(self):
        for label in ["Engine", "Gearbox", "ERS", "Cooling system", "Mechanical"]:
            self.assertEqual(classify_mechanical_status(label), ("mechanical", True))
        for label in ["Accident", "Disqualified", "Did not qualify", "Finished", "+1 Lap", "+49 Laps"]:
            self.assertEqual(classify_mechanical_status(label)[0], "non_mechanical")
        for label in ["Retired", "Puncture", "Out of fuel"]:
            self.assertEqual(classify_mechanical_status(label), ("uncertain", True))
        self.assertEqual(classify_mechanical_status("New unknown cause"), ("uncertain", False))

    def test_home_country_rules(self):
        self.assertIs(classify_home_country(("United States", "Italy"), "Italy"), True)
        self.assertIs(classify_home_country(("United Kingdom",), "France"), False)
        self.assertTrue(pd.isna(classify_home_country((), "South Africa")))
        lookup = driver_country_lookup(pd.DataFrame({"driverId": [1, 2], "nationality": ["British", "Rhodesian"]}))
        self.assertEqual(lookup["home_countries"].tolist(), [("United Kingdom",), ()])
        with self.assertRaises(ValueError):
            driver_country_lookup(pd.DataFrame({"driverId": [3], "nationality": ["Martian"]}))


def _history(rows):
    frame = pd.DataFrame(rows, columns=["raceId", "driverId", "constructorId", "year", "round",
                                        "finish", "mechanical"])
    frame["podium"] = (frame["finish"] <= 3).astype(float)
    frame["finish"] = frame["finish"].astype(float)
    frame["mechanical"] = frame["mechanical"].astype(float)
    frame["constructorId"] = frame["constructorId"].astype("Int64")
    return frame.sort_values(["year", "round", "driverId"]).reset_index(drop=True)


class FormLeakageTests(unittest.TestCase):
    # Drivers 1 and 2 share constructor 10; driver 3 debuts with constructor 10 in race 5.
    ROWS = [
        (1, 1, 10, 2020, 1, 1, 0), (1, 2, 10, 2020, 1, 5, 0),
        (2, 1, 10, 2020, 2, 4, 1), (2, 2, 10, 2020, 2, 2, 0),
        (3, 1, 10, 2020, 3, 9, 0), (3, 2, 10, 2020, 3, 3, 0),
        (4, 1, 10, 2020, 4, 2, 0), (4, 2, 10, 2020, 4, 7, 0),
        (5, 1, 10, 2020, 5, 1, 0), (5, 3, 10, 2020, 5, 8, 0),
    ]

    def keys(self, race):
        return pd.DataFrame({"raceId": [race, race], "driverId": [1, 3 if race == 5 else 2],
                             "constructorId": pd.array([10, 10], dtype="Int64")})

    def test_last_three_strictly_earlier_races(self):
        form = build_form_features(_history(self.ROWS), self.keys(5)).set_index("driverId")
        self.assertEqual(form.loc[1, "driver_form_races"], 3)
        self.assertAlmostEqual(form.loc[1, "driver_form_podium_rate"], 1 / 3)   # races 2-4: 4, 9, 2
        self.assertAlmostEqual(form.loc[1, "driver_form_mean_finish"], 5.0)
        self.assertAlmostEqual(form.loc[1, "driver_form_mech_dnf_rate"], 1 / 3)
        # Constructor: races 2-4, six entries: finishes 4,2,9,3,2,7; podiums (2, 3, 2) 3 of 6.
        self.assertAlmostEqual(form.loc[1, "constructor_form_podium_rate"], 3 / 6)
        self.assertAlmostEqual(form.loc[1, "constructor_form_mean_finish"], 27 / 6)
        self.assertEqual(form.loc[1, "constructor_form_races"], 3)
        # Debut: no driver history; team form is identical for teammates.
        self.assertEqual(form.loc[3, "driver_form_races"], 0)
        self.assertTrue(math.isnan(form.loc[3, "driver_form_podium_rate"]))
        self.assertAlmostEqual(form.loc[3, "constructor_form_podium_rate"], 3 / 6)

    def test_current_and_future_outcomes_do_not_change_features(self):
        baseline = build_form_features(_history(self.ROWS), self.keys(4))
        altered = [list(row) for row in self.ROWS]
        for row in altered:
            if row[0] >= 4:        # same race (incl. teammate) and every later race
                row[5], row[6] = 20, 1
        changed = build_form_features(_history(altered), self.keys(4))
        pd.testing.assert_frame_equal(baseline, changed)

    def test_earlier_outcome_does_change_features(self):
        baseline = build_form_features(_history(self.ROWS), self.keys(4))
        altered = [list(row) for row in self.ROWS]
        altered[4][5] = 1          # driver 1, race 3
        changed = build_form_features(_history(altered), self.keys(4))
        self.assertFalse(np.allclose(baseline["driver_form_podium_rate"], changed["driver_form_podium_rate"]))


if __name__ == "__main__":
    unittest.main()
