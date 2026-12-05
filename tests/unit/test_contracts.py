"""Contract tests use synthetic evidence, never historical gold facts."""

from dataclasses import replace
from datetime import date, datetime, timezone
import json
import unittest

from f1_assistant.contracts import (
    FEATURE_NAMES, EntityRef, EvidenceEdge, EvidenceGraph,
    EvidenceNode, EvidenceReference, FeatureProvenance, FeatureValue, IntentDecision,
    IntentLabel, IntentScore, LLMModelId, LLMResult, MLModelId, ObservedOutcome,
    PredictionRequest, PredictionResult, PromptRecord, RaceRef, ResolvedEntities,
    RetrievalResult, RetrievalScope, SHAPExplanation, TimeScope, TokenUsage,
    TurnLog, UnresolvedEntity,
)
from f1_assistant.serialization import to_json, to_json_value


def feature_row():
    provenance = FeatureProvenance(source="user_edit", detail="Synthetic test input")
    return tuple(FeatureValue(name=name, value=0, provenance=provenance)
                 for name in FEATURE_NAMES)


def request():
    return PredictionRequest(
        request_id="prediction-1", model_id=MLModelId.LOGISTIC_REGRESSION,
        scenario="hypothetical", features=feature_row(),
    )


def explanation():
    return SHAPExplanation(
        feature_names=FEATURE_NAMES, base_value=0.0, contributions=(0.0,) * 23,
        model_output_log_odds=0.0, method="linear",
        background_id="synthetic-background", model_artifact_hash="synthetic-hash",
    )


def retrieval():
    return RetrievalResult(
        retrieval_id="retrieval-1", template_id="driver_season_summary",
        query="RETURN $wins AS Wins", parameters={"wins": 0}, status="success",
        rows=({"Wins": 0},),
        scope=RetrievalScope(
            requested=TimeScope(kind="season", source="message", season=2021),
            description="Synthetic GP rows", coverage_start=None, coverage_end=None,
            observation_count=1,
        ),
    )


def llm_result():
    return LLMResult(
        provider="groq", model_id=LLMModelId.GPT_OSS_20B,
        prompt=PromptRecord(version="test-1", style="zero_shot",
                            text="Synthetic prompt", generation_settings={}),
        evidence=(EvidenceReference(snapshot_id="snapshot-1", content_hash="hash-1",
                                    retrieval_id="retrieval-1"),),
        answer="Zero wins in the supplied synthetic rows.", status="generated",
        latency_ms=10.0, usage=None,
    )


def turn(**changes):
    values = dict(timestamp=datetime(2026, 12, 5, tzinfo=timezone.utc),
                  session_id="session-1", turn_id="turn-1",
                  message="Synthetic question", status="answered")
    values.update(changes)
    return TurnLog(**values)


class IntentAndEntityTests(unittest.TestCase):
    def test_exact_ten_labels_and_clarification_outside_labels(self):
        self.assertEqual({label.value for label in IntentLabel}, {
            "driver_season_summary", "driver_podiums", "constructor_season_points",
            "teammate_head_to_head", "race_podium", "grid_finish_gains",
            "fastest_pit_stops", "season_drivers", "out_of_scope", "podium_prediction",
        })
        decision = IntentDecision(classifier_id="rules", classifier_version="test",
                                  status="clarification", label=None, reason="Ambiguous")
        self.assertIsNone(decision.label)
        with self.assertRaises(ValueError):
            replace(decision, status="decided")
        with self.assertRaises(ValueError):
            replace(decision, label="clarification")

    def test_scores_cannot_compare_examples_of_same_label_as_two_intents(self):
        score = IntentScore(label=IntentLabel.RACE_PODIUM, score=0.8)
        with self.assertRaises(ValueError):
            IntentDecision(classifier_id="embeddings", classifier_version="test",
                           status="clarification", label=None, reason="Tie",
                           scores=(score, score))

    def test_time_scopes_cannot_mix_career_season_range_or_cutoff(self):
        TimeScope(kind="career", source="message")
        TimeScope(kind="before_date", source="message", cutoff_date=date(2024, 1, 1))
        for values in (
            dict(kind="career", season=2021),
            dict(kind="season", season=2021, cutoff_date=date(2021, 5, 1)),
            dict(kind="year_range", start_year=2024, end_year=2020),
            dict(kind="year_range", start_year=2020),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                TimeScope(source="message", **values)

    def test_ambiguous_driver_candidates_and_replacement_slots_survive(self):
        unresolved = UnresolvedEntity(
            mention="Schumacher", slots=("driver_a", "driver_b"), reason="ambiguous",
            candidates=(EntityRef(canonical_id=1, name="Candidate A", source="message"),
                        EntityRef(canonical_id=2, name="Candidate B", source="message")),
        )
        entities = ResolvedEntities(unresolved=(unresolved,))
        payload = to_json_value(entities)
        self.assertEqual(payload["unresolved"][0]["slots"], ["driver_a", "driver_b"])
        self.assertEqual(len(payload["unresolved"][0]["candidates"]), 2)
        self.assertIsNone(payload["driver_a"])


class RetrievalTests(unittest.TestCase):
    def test_valid_zero_is_success_and_no_data_is_separate(self):
        result = retrieval()
        self.assertEqual(result.rows[0]["Wins"], 0)
        self.assertEqual(result.status, "success")
        empty = replace(result, status="no_data", rows=(),
                        scope=replace(result.scope, observation_count=0))
        self.assertEqual(empty.status, "no_data")
        with self.assertRaises(ValueError):
            replace(result, scope=empty.scope)

    def test_database_failure_does_not_claim_zero_observations(self):
        result = retrieval()
        failed = replace(result, status="database_error", rows=(),
                         scope=replace(result.scope, observation_count=None))
        self.assertIsNone(failed.scope.observation_count)
        with self.assertRaises(ValueError):
            replace(failed, scope=replace(failed.scope, observation_count=0))

    def test_display_ceiling_preserves_explicit_truncation_metadata(self):
        result = retrieval()
        bounded = replace(result, rows=({"Driver": "Synthetic"},) * 100,
                          scope=replace(result.scope, truncated=True,
                                        total_matching_rows=101))
        self.assertTrue(bounded.scope.truncated)
        with self.assertRaises(ValueError):
            replace(bounded, rows=bounded.rows + ({"Driver": "Extra"},))

    def test_graph_edges_reference_actual_supplied_nodes(self):
        node = EvidenceNode(key="driver:1", labels=("Driver",), properties={"driverId": 1})
        edge = EvidenceEdge(key="edge:1", source="result:1", target="driver:1",
                            relationship="BY_DRIVER")
        with self.assertRaises(ValueError):
            EvidenceGraph(nodes=(node,), edges=(edge,))
        result = EvidenceNode(key="result:1", labels=("Result",), properties={})
        graph = EvidenceGraph(nodes=(node, result), edges=(edge,))
        self.assertEqual(to_json_value(graph)["edges"][0]["relationship"], "BY_DRIVER")


class PredictionTests(unittest.TestCase):
    def test_complete_ordered_feature_row_required(self):
        original = request()
        for features in (
            original.features[:-1], original.features[::-1],
            original.features[:-1] + (original.features[0],),
        ):
            with self.subTest(names=[f.name for f in features]), self.assertRaises(ValueError):
                replace(original, features=features)

    def test_nonfinite_blank_and_unknown_features_rejected(self):
        feature = feature_row()[0]
        for value in (None, "", float("nan"), float("inf"), float("-inf"), True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                replace(feature, value=value)
        with self.assertRaises(ValueError):
            replace(feature, name="actual_finish")

    def test_only_plan_defined_feature_bounds_are_enforced_here(self):
        provenance = feature_row()[0].provenance
        for name, value in (
            ("pit_lane_start", 2), ("is_home", -1),
            ("driver_form_races", 4), ("constructor_form_races", 1.5),
            ("driver_form_podium_rate", 1.01), ("driver_form_mech_dnf_rate", -0.01),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                FeatureValue(name=name, value=value, provenance=provenance)
        FeatureValue(name="grid_penalty", value=-3, provenance=provenance)
        # Field-size bounds come later from reconstructed M1 data, not a guessed 20.
        FeatureValue(name="grid_position", value=26, provenance=provenance)

    def test_imputed_missing_measurement_keeps_source_and_flag(self):
        feature = FeatureValue(
            name="q1_gap_to_fastest_pct", value=1.25,
            provenance=FeatureProvenance(source="training_default",
                                         detail="Synthetic saved-imputer value", imputed=True),
        )
        self.assertTrue(to_json_value(feature)["provenance"]["imputed"])

    def test_known_race_requires_correct_cutoff(self):
        race = RaceRef(canonical_id=1, name="Synthetic race", source="message",
                       race_date=date(2024, 5, 1))
        driver = EntityRef(canonical_id=1, name="Synthetic driver", source="message")
        with self.assertRaises(ValueError):
            replace(request(), scenario="historical")
        valid = replace(request(), scenario="historical", race=race, driver=driver,
                        cutoff_date=race.race_date)
        with self.assertRaises(ValueError):
            replace(valid, cutoff_date=date(2024, 5, 2))

    def test_shap_order_units_and_additivity(self):
        original = explanation()
        for changes in (
            {"feature_names": FEATURE_NAMES[::-1]},
            {"contributions": (0.0,) * 22},
            {"units": "percentage_points"},
            {"model_output_log_odds": 0.001},
            {"base_value": float("nan")},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(original, **changes)
        replace(original, model_output_log_odds=0.00001)

    def test_class_uses_inclusive_threshold(self):
        result = PredictionResult(request=request(), probability=0.5, threshold=0.5,
                                  predicted_podium=True, explanation=explanation())
        with self.assertRaises(ValueError):
            replace(result, predicted_podium=False)
        with self.assertRaises(ValueError):
            replace(result, probability=1.1)

    def test_actual_finish_is_separate_from_prediction_payload(self):
        result = PredictionResult(request=request(), probability=0.5, threshold=0.5,
                                  predicted_podium=True, explanation=explanation())
        outcome = ObservedOutcome(driver_id=1, race_id=1, actual_finish=3,
                                  source="Synthetic observed outcome")
        log = turn(status="predicted", prediction=result, observed_outcome=outcome)
        self.assertNotIn("actual_finish", to_json(log.prediction))
        self.assertEqual(to_json_value(log)["observed_outcome"]["actual_finish"], 3)


class LoggingAndSerializationTests(unittest.TestCase):
    def test_skipped_stages_remain_explicit_null_and_timestamp_has_zone(self):
        log = turn(status="clarification", deterministic_answer="Which driver?")
        payload = json.loads(to_json(log))
        for key in ("retrieval", "prediction", "llm_results", "observed_outcome"):
            self.assertIsNone(payload[key])
        self.assertEqual(payload["schema_version"], "1")
        self.assertTrue(payload["timestamp"].endswith("+00:00"))
        with self.assertRaises(ValueError):
            replace(log, timestamp=datetime(2026, 12, 5))

    def test_refusal_and_no_data_skip_live_generation(self):
        for status in ("refused", "no_data"):
            with self.subTest(status=status), self.assertRaises(ValueError):
                turn(status=status, llm_results=(llm_result(),))
        with self.assertRaises(ValueError):
            turn(status="refused", retrieval=retrieval())

    def test_two_models_share_retrieval_and_evidence_snapshot(self):
        first = llm_result()
        second = replace(first, model_id=LLMModelId.GPT_OSS_120B)
        turn(retrieval=retrieval(), llm_results=(first, second))
        for changed_ref in (
            replace(first.evidence[0], retrieval_id="wrong-retrieval"),
            replace(first.evidence[0], snapshot_id="different-snapshot"),
        ):
            with self.subTest(ref=changed_ref), self.assertRaises(ValueError):
                turn(retrieval=retrieval(),
                     llm_results=(first, replace(second, evidence=(changed_ref,))))

    def test_fallbacks_expose_only_fixed_error_text(self):
        result = llm_result()
        fallback = replace(result, status="fallback", answer="Deterministic fact.",
                           error_message="API connection error")
        self.assertEqual(fallback.status, "fallback")
        with self.assertRaises(ValueError):
            replace(fallback, error_message="Raw provider exception")
        with self.assertRaises(ValueError):
            replace(result, error_message="API connection error")

    def test_comparison_cannot_change_prompt_between_models(self):
        first = llm_result()
        second = replace(first, model_id=LLMModelId.GPT_OSS_120B,
                         prompt=replace(first.prompt, text="A different prompt"))
        with self.assertRaises(ValueError):
            turn(retrieval=retrieval(), llm_results=(first, second))

    def test_unknown_usage_is_not_fabricated_and_cache_has_no_new_latency(self):
        result = llm_result()
        self.assertIsNone(to_json_value(result)["usage"])
        self.assertIsNone(to_json_value(TokenUsage(input_tokens=10))["output_tokens"])
        with self.assertRaises(ValueError):
            TokenUsage(output_tokens=-1)
        with self.assertRaises(ValueError):
            replace(result, cache_hit=True)
        replace(result, cache_hit=True, latency_ms=None)

    def test_dates_are_normalized_without_mutating_query_parameters(self):
        parameters = {"cutoff_date": date(2024, 5, 1), "year": 2024}
        self.assertEqual(to_json_value(parameters), {"cutoff_date": "2024-05-01", "year": 2024})
        self.assertIsInstance(parameters["cutoff_date"], date)

    def test_unknown_objects_invalid_json_and_secret_fields_fail_closed(self):
        for value in (object(), {"bad": float("nan")}, {1: "bad"},
                      {"nested": {"GROQ_API_KEY": "synthetic-secret"}},
                      {"password": "synthetic-secret"}):
            with self.subTest(type=type(value)), self.assertRaises((ValueError, TypeError)):
                to_json(value)

    def test_json_is_deterministic_and_single_line(self):
        self.assertEqual(to_json({"b": 2, "a": 1}), to_json({"a": 1, "b": 2}))
        self.assertEqual(len(to_json({"message": "First line\nSecond line"}).splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
