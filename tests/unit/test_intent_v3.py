"""Design-contract checks; not copies of the frozen evaluation questions."""
import json
from pathlib import Path

import pytest

from f1_assistant.classification.capabilities import capability_guard
from f1_assistant.classification.rules import RuleClassifier
from f1_assistant.classification.understanding import InputUnderstanding
from f1_assistant.classification.prompt_v3 import build_classification_prompt, parse_classification_label
from f1_assistant.contracts import IntentLabel as L
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def engine():
    return InputUnderstanding(CatalogIndex(load_catalog_from_source_csv(ROOT/"Milestone 1/data"),
        load_alias_config(ROOT/"config/entity-aliases.json")), RuleClassifier())


@pytest.mark.parametrize("text", ["qualifying pole positions", "driver date of birth", "constructor reliability",
    "average finish at circuit", "fastest lap time", "recorded q3 appearances"])
def test_graph_supported_facts_not_refused(text):
    assert capability_guard(text).status == "pass"


@pytest.mark.parametrize("text, label", [
    ("count {driver} wins at {circuit} before {year}", L.DRIVER_PODIUMS),
    ("{driver} season podiums {year}", L.DRIVER_SEASON_SUMMARY),
    ("{team} season podiums {year}", L.CONSTRUCTOR_PERFORMANCE),
    ("{driver} career podiums", L.DRIVER_PODIUMS),
    ("{driver} versus {driver} teammate points", L.TEAMMATE_HEAD_TO_HEAD),
])
def test_specific_operations_precede_generic_statistics(text, label):
    assert RuleClassifier().classify(text).label == label


@pytest.mark.parametrize("text, template", [
    ("Ferrari reliability between 1980 and 1984", "constructor_reliability"),
    ("where is Monza circuit located", "circuit_location"),
    ("who qualified on pole at the 2012 Italian GP", "qualifying_pole"),
    ("Average pit stops per driver at Monza 2012", "pit_average_count"),
])
def test_missing_template_never_runs_an_unrelated_query(engine, text, template):
    response = engine.understand(text)
    assert response.status == "clarification"
    assert response.reason == "template_unavailable"
    assert response.parameters is None and response.template_id is None
    assert template in response.clarification.question


def test_existing_templates_are_reused_for_new_family_mapping(engine):
    response = engine.understand("Lewis Hamilton wins at Monza before 2018")
    assert response.status == "ready" and response.effective_intent == L.DRIVER_PODIUMS
    assert response.template_id == "driver_statistics" and response.parameters["circuit_id"] == 14
    assert response.semantics.statistics == ("wins",)
    season = engine.understand("Lando Norris podiums in 2024")
    assert season.status == "ready" and season.effective_intent == L.DRIVER_SEASON_SUMMARY
    assert season.template_id == "driver_podiums" and season.parameters["start_year"] == 2024


def test_prompt_uses_current_catalog_and_strict_parser():
    prompt = build_classification_prompt(ROOT)[0]["content"]
    for label in L:
        assert str(label) in prompt
    assert "reliability" in prompt and "Q3" in prompt
    assert parse_classification_label("probably race_podium") is None
    assert parse_classification_label("race_podium") == L.RACE_PODIUM


def test_excluded_data_does_not_trigger_refusal():
    assert capability_guard("gp points leader excluding sprint points").status == "pass"
    assert capability_guard("gp points including sprint points").status == "unsupported"


def test_graph_fact_cannot_fall_through_to_wrong_statistic():
    from f1_assistant.classification.operations_v3 import missing_template
    assert missing_template(L.DRIVER_PODIUMS, "{driver} fastest lap time") == "race_fastest_lap"


def test_season_podium_followup_keeps_cached_family(engine):
    first = engine.understand("Fernando Alonso podiums in 2010")
    follow = engine.understand("2011?", context=first.proposed_context)
    assert follow.status == "ready" and follow.effective_intent == first.effective_intent == L.DRIVER_SEASON_SUMMARY
    assert follow.parameters == dict(driver_id=4, start_year=2011, end_year=2011)
    assert follow.semantics == first.semantics


def test_rephrasing_missing_template_can_change_statistic_in_same_family(engine):
    first = engine.understand("Ferrari reliability in 2000")
    second = engine.understand("Ferrari wins in 2000", pending=first.clarification)
    assert second.status == "ready" and second.effective_intent == L.CONSTRUCTOR_PERFORMANCE
    assert second.semantics.statistics == ("wins",) and second.pending_disposition == "superseded"
