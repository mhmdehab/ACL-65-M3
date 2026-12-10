"""Stage 4 component acceptance; held-out questions never drive these tests."""
from copy import deepcopy
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from f1_assistant.classification.embeddings import (
    EmbeddingUnavailable, EncoderSettings, OfflineEncoder, PrototypeSet, Thresholds,
    decide, label_scores, prototype_cache_key, prototype_vectors, validate_vectors,
)
from f1_assistant.classification.rules import RuleClassifier
from f1_assistant.classification.understanding import InputUnderstanding
from f1_assistant.contracts import IntentLabel as L
from f1_assistant.entities.catalog import (
    CatalogUnavailable, CircuitRecord, ConstructorRecord, DriverRecord, RaceRecord,
    build_catalog, catalog_from_json, catalog_to_json, load_catalog_from_graph,
    load_catalog_from_source_csv,
)
from f1_assistant.entities.index import CatalogIndex, load_alias_config, parse_alias_config
from f1_assistant.entities.normalization import normalize_text
from f1_assistant.evaluation.entity_suite import run_entity_suite
from f1_assistant.evaluation import intent as ev

ROOT = Path(__file__).resolve().parents[2]
SUITE = json.loads((ROOT / "evaluation/datasets/entity-component-v2.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def source_index():
    return CatalogIndex(load_catalog_from_source_csv(ROOT / "Milestone 1/data"),
                        load_alias_config(ROOT / "config/entity-aliases.json"))


@pytest.fixture
def fixture_index():
    catalog = build_catalog(
        drivers=[DriverRecord(driver_id=1, forename="Alex", surname="Example", driver_ref="alex"),
                 DriverRecord(driver_id=2, forename="Sam", surname="Example", driver_ref="sam")],
        constructors=[ConstructorRecord(constructor_id=1, name="Test Team", constructor_ref="test")],
        circuits=[CircuitRecord(circuit_id=1, name="Test Circuit", location="Test City", country="Testland")],
        races=[RaceRecord(race_id=1, year=2020, round=1, name="Test Grand Prix",
                          race_date=date(2020, 1, 1), circuit_id=1),
               RaceRecord(race_id=2, year=2020, round=2, name="Other Grand Prix",
                          race_date=date(2020, 2, 1), circuit_id=1)], source="fixture")
    aliases = parse_alias_config({"version": "fixture", "blocked_single_token_mentions": {"tokens": []}})
    return CatalogIndex(catalog, aliases)


@pytest.mark.parametrize("case", SUITE["cases"], ids=lambda c: c["id"])
def test_entity_component_cases(case, source_index):
    report = run_entity_suite({"suite_id": "test", "cases": [case]}, source_index)
    assert report["failed"] == 0, report["cases"]


def test_injected_collisions_boundaries_and_snapshot(fixture_index):
    assert len(fixture_index.lookup("Example")) == 2
    assert len(fixture_index.lookup("Alex Example")) == 1
    assert not fixture_index.find("Examples")[1]
    payload = catalog_to_json(fixture_index.catalog)
    assert catalog_from_json(payload).provenance.content_sha256 == fixture_index.catalog.provenance.content_sha256
    with pytest.raises(TypeError):
        fixture_index.catalog.drivers[3] = None


def test_normalization():
    assert normalize_text("  SÉRGIO—Pérez's  ") == "sergio perez"
    assert normalize_text("O’Connor") == "oconnor"
    assert normalize_text("A &amp; B") == "a b"


def test_alias_validation(fixture_index):
    aliases = parse_alias_config({"version": "bad", "drivers": {"bad": [999]},
                                 "blocked_single_token_mentions": {"tokens": []}})
    with pytest.raises(ValueError, match="unknown"):
        CatalogIndex(fixture_index.catalog, aliases)


def test_pending_race_year_and_no_mutation(source_index):
    engine = InputUnderstanding(source_index, RuleClassifier())
    pending = engine.understand("Who won the  British Grand Prix?").clarification
    assert pending.missing_fields == ("season",)
    before = deepcopy(pending)
    result = engine.understand("2018", pending=pending)
    assert result.status == "ready"
    assert result.entities.race.race_date.year == 2018
    assert result.entities.race.name == "2018 British Grand Prix"
    assert result.pending_disposition == "completed"
    assert pending == before


def test_followup_preserves_extremum(source_index):
    engine = InputUnderstanding(source_index, RuleClassifier())
    first = engine.understand("Fastest pit stop at the 2018 Italian Grand Prix")
    assert first.status == "ready" and first.semantics.extremum == "minimum"
    followup = engine.understand("2019", context=first.proposed_context)
    assert followup.status == "ready" and followup.parameters["extreme_only"] is True
    assert followup.semantics == first.semantics
    assert followup.entities.race.canonical_id != first.entities.race.canonical_id


@pytest.mark.parametrize("text,label", [
    ("points for {driver} in {year}", L.DRIVER_SEASON_SUMMARY),
    ("count podiums for {driver}", L.DRIVER_PODIUMS),
    ("points for {team} in {year}", L.CONSTRUCTOR_PERFORMANCE),
    ("compare {driver} and {driver}", L.TEAMMATE_HEAD_TO_HEAD),
    ("who won the {race}", L.RACE_PODIUM),
    ("who gained places", L.GRID_FINISH_GAINS),
    ("fastest pit stops", L.FASTEST_PIT_STOPS),
    ("drivers in {year}", L.SEASON_DRIVERS),
    ("predict a podium for {driver}", L.PODIUM_PREDICTION),
    ("weather tomorrow", L.OUT_OF_SCOPE),
])
def test_rules_all_labels(text, label):
    assert RuleClassifier().classify(text).label == label


@pytest.mark.parametrize("text", ["tell me about f1", "podiums and pit stops"])
def test_rules_uncertainty(text):
    assert RuleClassifier().classify(text).status == "clarification"


def test_missing_components(tmp_path):
    result = InputUnderstanding(None, RuleClassifier()).understand("podiums")
    assert result.status == "component_error" and str(result.reason) == "catalog_unavailable"
    settings = EncoderSettings.from_file(ROOT / "config/embedding-model.json")
    with pytest.raises(EmbeddingUnavailable, match="cache not found"):
        OfflineEncoder(settings, tmp_path / "absent").load()
    with pytest.raises(CatalogUnavailable):
        load_catalog_from_graph(None)


def test_scores_distinct_labels_and_inclusive_thresholds():
    scores = label_scores([0.75, 0.74, 0.50], (L.DRIVER_PODIUMS, L.DRIVER_PODIUMS, L.RACE_PODIUM))
    result = decide(scores, Thresholds(0.75, 0.25))
    assert result.label == L.DRIVER_PODIUMS and result.margin == 0.25
    assert decide(scores, Thresholds(0.750001, 0.25)).status == "clarification"
    assert decide(scores, Thresholds(0.75, 0.250001)).status == "clarification"
    assert decide(scores, Thresholds(0, 0), guard_status="unsupported",
                  guard_reason="unsupported_capability:test").label == L.OUT_OF_SCOPE
    assert decide(scores, Thresholds(0, 0), guard_status="mixed",
                  guard_reason="mixed_supported_unsupported:test").status == "clarification"
    assert decide({L.OUT_OF_SCOPE: 0.99, L.RACE_PODIUM: 0.1}, Thresholds(0, 0)).status == "clarification"


@pytest.mark.parametrize("vectors", [np.array([[np.nan, 0]]), np.zeros((1, 2)), np.ones((1, 3))])
def test_bad_vectors(vectors):
    with pytest.raises(EmbeddingUnavailable):
        validate_vectors(vectors, 1, 2)


def test_cache_reuse_and_invalidation(tmp_path, fixture_index):
    settings = EncoderSettings("fixture", "rev1", 2, "cpu", "safetensors")
    protos = PrototypeSet("v1", "hash1", (L.RACE_PODIUM,), ("race podium",))
    calls = []
    def encode(texts):
        calls.append(texts)
        return np.array([[1.0, 0.0]], dtype=np.float32)
    encoder = SimpleNamespace(settings=settings, encode=encode)
    first = prototype_vectors(protos, encoder, fixture_index, tmp_path)
    second = prototype_vectors(protos, encoder, fixture_index, tmp_path)
    assert not first[2] and second[2] and len(calls) == 1
    assert first[1] != prototype_cache_key(replace(protos, sha256="hash2"), settings, fixture_index)
    assert first[1] != prototype_cache_key(protos, replace(settings, revision="rev2"), fixture_index)
    next(tmp_path.glob("*.npz")).write_bytes(b"corrupt")
    assert not prototype_vectors(protos, encoder, fixture_index, tmp_path)[2]
    assert len(calls) == 2


def test_metrics_errors_and_abstentions():
    preds = [{"gold": "race_podium", "output": "race_podium"},
             {"gold": "race_podium", "output": "clarification"},
             {"gold": "race_podium", "output": "component_error"},
             {"gold": "out_of_scope", "output": "race_podium"}]
    m = ev.compute_metrics(preds)
    assert m["accuracy"] == 0.25 and m["clarification_rate"] == 0.25
    assert m["component_errors"] == 1 and m["unsupported_acceptances"] == 1
    assert sum(m["confusion_matrix"]["row_totals"].values()) == 3
    assert len(m["confusion_matrix"]["rows"]) == 10
    assert len(m["confusion_matrix"]["columns"]) == 11
    assert ev.select_deployment({"rules": m, "embeddings": m})["selected"] == "rules"
    better = dict(m, correct=2, accuracy=0.5)
    assert ev.select_deployment({"rules": m, "embeddings": better})["selected"] == "embeddings"


def test_overlap_and_exclusive_outputs(tmp_path):
    with pytest.raises(ValueError, match="overlap"):
        ev.check_split_overlap(prototypes=["Who won?"], development=["WHO WON"], heldout=[], qa_dataset=None)
    path = tmp_path / "record.json"
    ev.write_new_json(path, {"a": 1})
    with pytest.raises(FileExistsError):
        ev.write_new_json(path, {"a": 2})
    assert json.loads(path.read_text()) == {"a": 1}


def test_development_schema_rejects_duplicates():
    dataset = json.loads((ROOT / "evaluation/datasets/intent-development-v1.json").read_text())
    ev.validate_development(dataset)
    dataset["items"].append(dataset["items"][0])
    with pytest.raises(ValueError, match="unique"):
        ev.validate_development(dataset)


def test_calibration_tie_break():
    scored = [{"gold": "race_podium", "scores": {"race_podium": 0.75, "driver_podiums": 0.25},
               "guard_status": "pass", "guard_reason": None}]
    best, rows = ev.search_thresholds(scored, decide, [0.5, 0.75, 0.9], [0, 0.25])
    assert len(rows) == 6
    assert best["min_similarity"] == 0.5 and best["min_margin"] == 0


@pytest.mark.parametrize("incomplete", [False, True])
def test_graph_catalog_pagination(incomplete):
    from f1_assistant.entities.catalog import _GRAPH_QUERIES
    records = {
        "drivers": [{"id": 1, "forename": "Alex", "surname": "Example", "ref": "alex"},
                    {"id": 2, "forename": "Sam", "surname": "Example", "ref": "sam"}],
        "constructors": [{"id": 1, "name": "Test Team", "ref": "test"}],
        "circuits": [{"id": 1, "name": "Test Circuit", "location": "Test City", "country": "Testland"}],
        "races": [{"id": 1, "year": 2020, "round": 1, "name": "Test Grand Prix",
                   "date": date(2020, 1, 1), "circuit_id": 1}],
    }
    calls = []
    class Session:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def execute_read(self, fn): return fn(self)
        def run(self, query, **params):
            calls.append((query, params))
            for table, queries in _GRAPH_QUERIES.items():
                if query == queries[0]:
                    n = len(records[table]) + (1 if incomplete and table == "drivers" else 0)
                    return SimpleNamespace(single=lambda strict: {"n": n})
                if query == queries[1]:
                    return records[table][params["skip"]:params["skip"] + params["limit"]]
            raise AssertionError(query)
    def session(**options):
        assert options["default_access_mode"] == "READ"
        return Session()
    driver = SimpleNamespace(session=session)
    if incomplete:
        with pytest.raises(CatalogUnavailable, match="incomplete"):
            load_catalog_from_graph(driver, page_size=1)
    else:
        catalog = load_catalog_from_graph(driver, page_size=1)
        assert len(catalog.drivers) == 2
        assert any(p.get("skip") == 2 for _, p in calls)
        assert all(q.startswith("MATCH") for q, _ in calls)


def test_imports_have_no_application_io():
    import subprocess
    import sys
    code = '''
import importlib, pathlib, socket
def denied(*args, **kwargs):
    raise AssertionError("Unexpected application I/O on import")
pathlib.Path.read_text = denied
pathlib.Path.read_bytes = denied
pathlib.Path.open = denied
socket.create_connection = denied
modules = ["entities.catalog", "entities.index", "entities.resolver", "entities.analysis",
           "entities.temporal", "entities.parameters", "classification.capabilities",
           "classification.rules", "classification.embeddings", "classification.understanding",
           "classification.deployment"]
for module in modules:
    importlib.import_module("f1_assistant." + module)
import sys
assert "sentence_transformers" not in sys.modules
assert "neo4j" not in sys.modules
assert "groq" not in sys.modules
'''
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_deployment_rejects_tampered_config(tmp_path):
    from f1_assistant.classification.deployment import load_understanding
    (tmp_path / "config").mkdir()
    (tmp_path / "config/intent-classifier.json").write_text(json.dumps({
        "frozen": {}, "frozen_sha256": "tampered"}))
    with pytest.raises(ValueError, match="integrity"):
        load_understanding(tmp_path, None)


def test_deployment_accepts_windows_newlines_in_frozen_artifacts(tmp_path):
    import hashlib
    from f1_assistant.classification.deployment import load_understanding

    artifact = b'{"value": 1}\n'
    (tmp_path / "artifact.json").write_bytes(artifact.replace(b"\n", b"\r\n"))
    frozen = {
        "artifact_sha256": {"artifact.json": hashlib.sha256(artifact).hexdigest()},
        "index_identity": "unused",
    }
    config = {
        "frozen": frozen,
        "frozen_sha256": hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest(),
        "deployment": {"selected_classifier": "rules"},
    }
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    (config_dir / "intent-classifier.json").write_text(json.dumps(config), encoding="utf-8")

    assert isinstance(load_understanding(tmp_path, SimpleNamespace(identity="unused")).classifier,
                      RuleClassifier)


def test_win_total_preserves_scope_and_circuit_after_driver_choice(source_index):
    from f1_assistant.contracts import RetrievalResult, RetrievalScope
    from f1_assistant.llm.evidence import qa_snapshot
    from f1_assistant.llm.fallbacks import qa_answer

    engine = InputUnderstanding(source_index, RuleClassifier())
    first = engine.understand("How many wins did Hamilton have at Silverstone before 2020?")
    assert first.status == "clarification"
    assert first.clarification.missing_fields == ("driver",)
    assert "season" not in first.clarification.question.lower()
    result = engine.understand("Lewis", pending=first.clarification)
    assert result.status == "ready"
    assert result.pending_disposition == "completed"
    assert result.template_id == "driver_statistics"
    assert result.parameters == dict(driver_id=1, circuit_id=9, start_year=1950, end_year=2019)
    assert result.semantics.statistics == ("wins",)
    repeat = engine.understand("Before 2020", context=result.proposed_context)
    assert repeat.status == "ready" and repeat.parameters == result.parameters
    retrieval = RetrievalResult(retrieval_id="win-total", template_id=result.template_id,
        parameters=result.parameters, query="fixed", status="success",
        rows=({"Driver": "Lewis Hamilton", "GP_Points": 0, "Wins": 6, "Entries": 13},),
        scope=RetrievalScope(requested=result.entities.scope, description="fixture",
                            coverage_start=None, coverage_end=None, observation_count=13))
    answer = qa_answer(qa_snapshot("original", result.entities, result.semantics, retrieval))
    assert "6 wins at Silverstone Circuit" in answer
    assert "2019" in answer and "Grand Prix points" not in answer


@pytest.mark.parametrize("scope,start,end", [("before 2020",1950,2019),
    ("up to 2020",1950,2020), ("after 2018",2019,2026), ("in 2019",2019,2019)])
def test_filtered_win_total_bounds(source_index, scope, start, end):
    engine = InputUnderstanding(source_index, RuleClassifier())
    result = engine.understand(f"How many wins did Lewis Hamilton have at Silverstone {scope}?")
    assert result.status == "ready"
    if scope == "after 2018":
        end = source_index.catalog.seasons[-1]
    assert result.parameters == dict(driver_id=1, circuit_id=9, start_year=start, end_year=end)


def test_embedding_win_count_rule_avoids_unrelated_similarity_result(source_index):
    from f1_assistant.classification.embeddings import EmbeddingClassifier
    classifier = EmbeddingClassifier(
        encoder=None, prototypes=SimpleNamespace(version="fixture"), index=source_index,
        thresholds=Thresholds(.7, .01))
    # No encoder is available: an explicit wins question must take the rule path.
    result = InputUnderstanding(source_index, classifier).understand(
        "How many wins did Hamilton have at Silverstone before 2020?")
    assert result.effective_intent == L.DRIVER_PODIUMS
    assert result.clarification.missing_fields == ("driver",)


@pytest.mark.parametrize("question", [
    "How many wins did Lewis Hamilton have at Silverstone before 2020?",
    "How many races did Lewis Hamilton win at Silverstone before 2020?",
    "What was Lewis Hamilton's victory total at Silverstone before 2020?",
    "What was Lewis Hamilton\u2019s victory total at Silverstone before 2020?",
])
@pytest.mark.parametrize("classifier_kind", ["rules", "embeddings"])
def test_win_count_paraphrases(source_index, question, classifier_kind):
    from f1_assistant.classification.embeddings import EmbeddingClassifier
    classifier = RuleClassifier() if classifier_kind == "rules" else EmbeddingClassifier(
        encoder=None, prototypes=SimpleNamespace(version="fixture"), index=source_index,
        thresholds=Thresholds(.7, .01))
    result = InputUnderstanding(source_index, classifier).understand(question)
    assert result.status == "ready"
    assert result.effective_intent == L.DRIVER_PODIUMS
    assert result.parameters == dict(driver_id=1, circuit_id=9, start_year=1950, end_year=2019)
    assert result.semantics.statistics == ("wins",)


@pytest.mark.parametrize("period", ["between 2020-2022", "between 2020 and 2022",
    "from 2020 to 2022", "2020-2022", "between 2020\u20132022", "2020\u20142022"])
@pytest.mark.parametrize("classifier_kind", ["rules", "embeddings"])
def test_win_total_year_ranges(source_index, period, classifier_kind):
    from f1_assistant.classification.embeddings import EmbeddingClassifier
    classifier = RuleClassifier() if classifier_kind == "rules" else EmbeddingClassifier(
        encoder=None, prototypes=SimpleNamespace(version="fixture"), index=source_index,
        thresholds=Thresholds(.7, .01))
    result = InputUnderstanding(source_index, classifier).understand(
        f"How many wins did Lewis Hamilton have {period}?")
    assert result.status == "ready"
    assert result.effective_intent == L.DRIVER_SEASON_SUMMARY
    assert result.parameters == dict(driver_id=1, circuit_id=None, start_year=2020, end_year=2022)
    assert result.semantics.statistics == ("wins",)


@pytest.mark.parametrize("word", ["bet", "bets", "betting", "bettor", "bookmakers", "wager"])
def test_betting_guard_still_rejects_betting(word):
    from f1_assistant.classification.capabilities import capability_guard
    result = capability_guard(f"{word} on {{driver}} wins between {{year}} and {{year}}")
    assert result.status == "unsupported"
    assert "betting" in result.categories


def test_between_years_followup(source_index):
    engine = InputUnderstanding(source_index, RuleClassifier())
    first = engine.understand("How many wins did Lewis Hamilton have before 2020?")
    result = engine.understand("Between 2020-2022", context=first.proposed_context)
    assert result.status == "ready"
    assert result.parameters == dict(driver_id=1, circuit_id=None, start_year=2020, end_year=2022)
