"""Exercise the configured offline encoder and complete conversation interpretation."""
from pathlib import Path

import pytest

from f1_assistant.classification.deployment import load_understanding
from f1_assistant.classification.rules import RuleClassifier
from f1_assistant.classification.understanding import InputUnderstanding
from f1_assistant.contracts import IntentLabel as L
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module", params=["rules", "embeddings"])
def engine(request):
    index = CatalogIndex(load_catalog_from_source_csv(ROOT / "Milestone 1/data"),
                         load_alias_config(ROOT / "config/entity-aliases.json"))
    return InputUnderstanding(index, RuleClassifier()) if request.param == "rules" else load_understanding(ROOT, index)


@pytest.mark.parametrize("message,cid", [
    ("How many wins did mercedes amg have?", 131),
    ("How many wins did team mclaren have?", 1),
    ("How many points did constructor Williams score in 1996?", 3),
    ("Count podiums for RedBullRacing before 2020", 9),
    ("What did the constructor March score in 1976?", 37),
])
def test_real_classifiers_preserve_constructor_type(engine, message, cid):
    result = engine.understand(message)
    assert result.status == "ready" and result.effective_intent == L.CONSTRUCTOR_PERFORMANCE
    assert result.parameters["constructor_id"] == cid and result.entities.driver is None


def test_actual_classifier_clarification_and_followup(engine):
    first = engine.understand("How many wins did mclaren have at Silverstone before 2020?")
    assert first.status == "clarification"
    result = engine.understand("the constructor", pending=first.clarification)
    assert result.status == "ready"
    assert result.parameters == dict(constructor_id=1, start_year=1950, end_year=2019, circuit_id=9)
    followup = engine.understand("And in 2021?", context=result.proposed_context)
    assert followup.parameters == dict(constructor_id=1, start_year=2021, end_year=2021, circuit_id=9)
    assert followup.semantics.statistics == ("wins",)
    points = engine.understand("How many points?", context=followup.proposed_context)
    assert points.parameters == followup.parameters and points.semantics.statistics == ("points",)
    podiums = engine.understand("What about podiums?", context=points.proposed_context)
    assert podiums.effective_intent == L.CONSTRUCTOR_PERFORMANCE
    assert podiums.semantics.statistics == ("podiums",)
    ambiguous = engine.understand("How many points did Williams have in 1996?")
    assert ambiguous.status == "clarification"
    driver = engine.understand("Jonathan", pending=ambiguous.clarification)
    assert driver.parameters == dict(driver_id=395, season=1996)
