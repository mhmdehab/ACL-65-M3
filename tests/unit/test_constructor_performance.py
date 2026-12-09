"""Regression tests for subject identity, constructor statistics and conversation repair."""
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from f1_assistant.classification.embeddings import EmbeddingClassifier, Thresholds
from f1_assistant.classification.rules import RuleClassifier
from f1_assistant.classification.understanding import InputUnderstanding
from f1_assistant.contracts import IntentLabel as L, LLMModelId
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config
from f1_assistant.entities.parameters import RequestedSemantics
from f1_assistant.llm.evidence import qa_snapshot
from f1_assistant.llm.fallbacks import qa_answer
from f1_assistant.llm.groq_adapter import GroqAdapter
from f1_assistant.retrieval.adapter import GraphRetriever
from f1_assistant.session.controller import Session, chat
from f1_assistant.session.logging import TurnStore

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def index():
    return CatalogIndex(load_catalog_from_source_csv(ROOT / "Milestone 1/data"),
                        load_alias_config(ROOT / "config/entity-aliases.json"))


@pytest.fixture(params=["rules", "embeddings"])
def engine(index, request):
    classifier = RuleClassifier()
    if request.param == "embeddings":
        classifier = EmbeddingClassifier(encoder=None, prototypes=SimpleNamespace(version="regression"),
                                         index=index, thresholds=Thresholds(.7, .01))
        # A deliberately driver-biased neural result must not override explicit
        # team wording, resolved identities or conversation state.
        classifier.scores = lambda texts: [{L.DRIVER_SEASON_SUMMARY: .9, L.CONSTRUCTOR_PERFORMANCE: .3}
                                           for _ in texts]
    return InputUnderstanding(index, classifier)


@pytest.mark.parametrize("name,cid", [("mercedes amg", 131), ("Mercedes-AMG", 131),
    ("mercedesamg", 131), ("redbull", 9), ("redbullracing", 9), ("team McLaren", 1),
    ("constructor Williams", 3), ("team Brabham", 34), ("constructor March", 37)])
def test_constructor_wins_never_bind_a_driver(engine, name, cid):
    result = engine.understand(f"How many wins did {name} have?")
    assert result.status == "ready"
    assert result.effective_intent == L.CONSTRUCTOR_PERFORMANCE
    assert result.parameters == dict(constructor_id=cid, start_year=None, end_year=None, circuit_id=None)
    assert result.entities.driver is None
    assert result.semantics.statistics == ("wins",)


@pytest.mark.parametrize("name", ["McLaren", "Williams", "Brabham", "Hill"])
@pytest.mark.parametrize("metric", ["wins", "points", "podiums"])
def test_cross_kind_names_require_a_choice(engine, name, metric):
    result = engine.understand(f"How many {metric} did {name} have?")
    assert result.status == "clarification"
    assert result.entities.driver is None and result.entities.constructor is None
    assert any(set(u.slots) == {"driver", "constructor"} for u in result.entities.unresolved)
    assert "(constructor)" in result.clarification.question
    assert "(driver)" in result.clarification.question


@pytest.mark.parametrize("reply,cid", [("the constructor", 1), ("the team", 1),
    ("team McLaren", 1), ("second", 1)])
def test_constructor_choice_preserves_period_circuit_and_metric(engine, reply, cid):
    first = engine.understand("How many wins did McLaren have at Silverstone before 2020?")
    result = engine.understand(reply, pending=first.clarification)
    assert result.status == "ready" and result.pending_disposition == "completed"
    assert result.parameters == dict(constructor_id=cid, start_year=1950, end_year=2019, circuit_id=9)
    assert result.semantics.statistics == ("wins",)


@pytest.mark.parametrize("reply", ["Bruce", "Bruce McLaren", "the driver", "first"])
def test_driver_choice_still_works(engine, reply):
    first = engine.understand("How many wins did McLaren have in 1965?")
    result = engine.understand(reply, pending=first.clarification)
    assert result.status == "ready"
    assert result.parameters == dict(driver_id=360, season=1965)


def test_unanswered_choice_and_type_narrowing(engine):
    first = engine.understand("How many wins did Brabham have in 1966?")
    narrowed = engine.understand("the driver", pending=first.clarification)
    assert narrowed.status == "clarification"
    assert all(u.slots == ("driver",) for u in narrowed.entities.unresolved)
    result = engine.understand("Jack", pending=narrowed.clarification)
    assert result.status == "ready" and result.parameters == dict(driver_id=356, season=1966)
    corrected = engine.understand("the constructor", pending=narrowed.clarification)
    assert corrected.parameters == dict(constructor_id=34, start_year=1966, end_year=1966, circuit_id=None)
    first = engine.understand("How many wins did McLaren have?")
    year = engine.understand("2021", pending=first.clarification)
    assert year.status == "clarification"
    result = engine.understand("the team", pending=year.clarification)
    assert result.parameters["start_year"] == result.parameters["end_year"] == 2021


@pytest.mark.parametrize("kind,slot,ident", [("constructor", "constructor", 1), ("driver", "driver", 360)])
def test_missing_name_reply_preserves_explicit_subject_type(engine, kind, slot, ident):
    first = engine.understand(f"How many wins did the {kind} have in 2021?")
    assert first.status == "clarification"
    result = engine.understand("McLaren", pending=first.clarification)
    assert result.status == "ready" and getattr(result.entities, slot).canonical_id == ident


def test_constructor_followups_and_explicit_replacement(engine):
    first = engine.understand("How many points did Ferrari score in 2021?")
    wins = engine.understand("How many wins?", context=first.proposed_context)
    assert wins.status == "ready" and wins.semantics.statistics == ("wins",)
    assert wins.parameters == first.parameters
    team = engine.understand("What about McLaren?", context=wins.proposed_context)
    assert team.parameters == dict(constructor_id=1, start_year=2021, end_year=2021, circuit_id=None)
    assert team.semantics.statistics == ("wins",)
    year = engine.understand("And in 2020?", context=team.proposed_context)
    assert year.parameters == dict(constructor_id=1, start_year=2020, end_year=2020, circuit_id=None)
    podiums = engine.understand("How many podiums did they have?", context=year.proposed_context)
    assert podiums.parameters == year.parameters and podiums.semantics.statistics == ("podiums",)
    driver = engine.understand("How many wins did Bruce McLaren have in 1965?")
    corrected = engine.understand("the constructor", context=driver.proposed_context)
    assert corrected.parameters == dict(constructor_id=1, start_year=1965, end_year=1965, circuit_id=None)
    podiums = engine.understand("How many podiums did team McLaren have in 2021?")
    driver = engine.understand("the driver", context=podiums.proposed_context)
    assert driver.effective_intent == L.DRIVER_PODIUMS
    assert driver.parameters == dict(driver_id=360, start_year=2021, end_year=2021)


@pytest.mark.parametrize("period,start,end", [("in 2021", 2021, 2021),
    ("between 2014 and 2021", 2014, 2021), ("before 2020", 1950, 2019),
    ("across all time", None, None)])
def test_constructor_scope_and_combined_statistics(engine, period, start, end):
    result = engine.understand(f"Mercedes points wins and podiums at Silverstone {period}")
    assert result.status == "ready"
    assert result.parameters == dict(constructor_id=131, start_year=start, end_year=end, circuit_id=9)
    assert result.semantics.statistics == ("points", "wins", "podiums")


def test_result_points_are_not_an_unknown_entity(engine):
    result = engine.understand("Total the Grand Prix result points for Red Bull in 2010")
    assert result.status == "ready" and result.parameters["constructor_id"] == 9


def test_entry_lists_keep_their_intent(engine):
    result = engine.understand("Show drivers with race entries during 2019")
    assert result.status == "ready" and result.parameters == dict(season=2019)
    assert result.effective_intent == L.SEASON_DRIVERS


@pytest.mark.parametrize("question", ["What was Ferrari average finish in 2021?",
    "How reliable was Mercedes in 2021?", "How many pole positions did Mercedes have?",
    "What engine did McLaren use in 2021?"])
def test_constructor_operations_use_their_own_templates(engine, question):
    first = engine.understand("Ferrari points in 2021")
    result = engine.understand(question, context=first.proposed_context)
    assert result.status == ("refused" if "engine" in question else "ready")
    if 'engine' in question:
        assert result.parameters is None
    else:
        expected = 'constructor_average_finish' if 'average' in question else ('constructor_reliability' if 'reliable' in question else 'qualifying_pole_totals')
        assert result.template_id == expected
    assert first.proposed_context.entities.constructor.canonical_id == 6


def test_names_missing_unknown_and_historical_ambiguity(engine, index):
    assert len(L) == 10 and L("constructor_season_points") == L.CONSTRUCTOR_PERFORMANCE
    assert engine.understand("How many wins did Schumacher have?").status == "clarification"
    assert engine.understand("How many wins did driver Hill have?").status == "clarification"
    assert engine.understand("How many wins did Hunt have?").entities.driver.name == "James Hunt"
    lotus = engine.understand("Lotus points in 2012")
    assert lotus.status == "clarification"
    assert engine.understand("Lotus F1", pending=lotus.clarification).entities.constructor.canonical_id == 208
    assert not index.find("race in March with top speed")[1]
    assert index.find("Red Bull Ring")[1][0].kinds == {"location"}
    assert engine.understand("How many wins did redbullish have?").status == "clarification"
    first = engine.understand("Ferrari points in 2021")
    unknown = engine.understand("How many points did frobnitz score?", context=first.proposed_context)
    assert unknown.status == "clarification" and unknown.entities.constructor is None
    for question in ("frobnitz points", "What about frobnitz?", "How many wins did Mercedes amgg have?"):
        unknown = engine.understand(question, context=first.proposed_context)
        assert unknown.status == "clarification" and unknown.parameters is None
    missing = engine.understand("How many wins did the constructor have?")
    assert missing.clarification.missing_fields == ("constructor",)
    fresh = engine.understand("McLaren")
    assert fresh.status == "clarification" and fresh.effective_intent is None


def test_circuit_ambiguity_can_be_completed(engine):
    first = engine.understand("Mercedes wins in Barcelona before 2020")
    assert first.status == "clarification" and first.clarification.missing_fields == ("circuit",)
    result = engine.understand("Circuit de Barcelona-Catalunya", pending=first.clarification)
    assert result.status == "ready" and result.parameters["circuit_id"] == 4
    assert result.parameters["end_year"] == 2019


def graph_driver():
    driver = MagicMock()
    session = driver.session.return_value.__enter__.return_value
    tx = MagicMock()
    row = dict(Constructor="Mercedes", GP_Points=100, Wins=0, Podium_Finishes=3,
               Podium_Races=2, Entries=6, Races_With_Data=3,
               _coverage_start=date(2021, 1, 1), _coverage_end=date(2021, 3, 1))
    tx.run.return_value.single.return_value = dict(rows=[row], total=1, observations=6)
    session.execute_read.side_effect = lambda fn: fn(tx)
    return driver, tx


def test_query_evidence_fallback_and_session_idempotency(engine, tmp_path):
    driver, tx = graph_driver()
    state = Session()
    store = TurnStore(tmp_path, state.session_id)
    kwargs = dict(understanding=engine, retriever=GraphRetriever(driver), adapter=GroqAdapter(), store=store)
    models = list(LLMModelId)[:2]
    first = chat(state, "How many wins did McLaren have in 2021?", "one", models, **kwargs)
    assert first.retrieval is None and state.pending is not None
    driver.session.assert_not_called()
    refused = chat(state, "What is the weather?", "two", models, **kwargs)
    assert refused.retrieval is None and state.pending is not None
    result = chat(state, "the constructor", "three", models, **kwargs)
    assert state.pending is None and state.context.entities.constructor.canonical_id == 1
    assert result.retrieval.rows[0]["Wins"] == 0
    assert result.retrieval.scope.coverage_start == date(2021, 1, 1)
    assert "0 wins" in result.llm_results[0].answer
    assert "100 Grand Prix points" not in result.llm_results[0].answer
    assert "constructor_performance" in store.read()[-1]["retrieval"]["template_id"]
    assert chat(state, "the constructor", "three", models, **kwargs) is result
    assert tx.run.call_count == 1
    understanding = state.understanding["three"]
    snapshot = qa_snapshot("podiums", understanding.entities,
                           RequestedSemantics(statistics=("podiums", "podium_races")), result.retrieval)
    answer = qa_answer(snapshot)
    assert "3 driver podium finishes" in answer and "2 races with a podium" in answer
