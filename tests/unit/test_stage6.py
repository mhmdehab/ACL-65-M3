from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch
import json

import pytest

from f1_assistant.classification.rules import RuleClassifier
from f1_assistant.classification.understanding import InputUnderstanding
from f1_assistant.contracts import LLMModelId, MLModelId
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config
from f1_assistant.llm.groq_adapter import GroqAdapter
from f1_assistant.llm.prompts import PromptTooLarge
from f1_assistant.prediction.forms import build_draft, validate
from f1_assistant.retrieval.adapter import GraphRetriever
from f1_assistant.session.controller import Session, chat
from f1_assistant.session.logging import TurnStore, PersistenceError
from f1_assistant.session.records import TurnLog
from f1_assistant.ui.resources import UnavailableUnderstanding

ROOT = Path(__file__).resolve().parents[2]
MODELS = list(LLMModelId)[:2]


@pytest.fixture(scope="module")
def understanding():
    catalog = load_catalog_from_source_csv(ROOT / "Milestone 1/data")
    index = CatalogIndex(catalog, load_alias_config(ROOT / "config/entity-aliases.json"))
    return InputUnderstanding(index, RuleClassifier())


def run(state, message, understanding, tmp_path, request_id="turn", retriever=None):
    return chat(state, message, request_id, MODELS, understanding=understanding,
        retriever=retriever or GraphRetriever(None), adapter=GroqAdapter(),
        store=TurnStore(tmp_path, state.session_id))


def test_clarification_preserved_by_refusal_consumed_once(understanding, tmp_path):
    state = Session()
    run(state, "How many points did the driver score in 2021?", understanding, tmp_path, "a")
    assert state.pending
    pending = state.pending
    run(state, "What is the weather forecast?", understanding, tmp_path, "b")
    assert state.pending == pending and state.turns["b"].retrieval is None
    spy = Mock(wraps=GraphRetriever(None))
    result = run(state, "Lewis Hamilton", understanding, tmp_path, "c", spy)
    assert result.retrieval.parameters == {"driver_id": 1, "season": 2021}
    assert state.pending is None
    assert run(state, "Lewis Hamilton", understanding, tmp_path, "c", spy) is result
    assert spy.retrieve.call_count == 1
    assert len(TurnStore(tmp_path, state.session_id).read()) == 3
    assert Session().turns == {} and Session().context.entities is None


def test_component_error_persists_null_stages(tmp_path):
    state = Session()
    turn = run(state, "Points?", UnavailableUnderstanding(), tmp_path)
    assert turn.status == "component_error"
    stored = TurnStore(tmp_path, state.session_id).read()[0]
    assert stored["retrieval"] is stored["prediction"] is stored["llm_results"] is None
    assert stored["deterministic_answer"] == "Input understanding is unavailable."


def test_persistence_retry_does_not_reexecute(understanding, tmp_path):
    state = Session()
    store = Mock()
    store.append.side_effect = PersistenceError("Cannot save")
    turn = chat(state, "weather forecast", "id", MODELS, understanding=understanding,
                retriever=Mock(), adapter=Mock(), store=store)
    assert state.unsaved == {"id"} and state.persistence_error
    state.save(TurnStore(tmp_path, state.session_id))
    state.save(TurnStore(tmp_path, state.session_id))
    assert not state.unsaved and len(TurnStore(tmp_path, state.session_id).read()) == 1


def test_prompt_too_large_keeps_evidence(understanding, tmp_path):
    from f1_assistant.contracts import RetrievalResult, RetrievalScope
    result = RetrievalResult(retrieval_id="r", template_id="driver_season_summary", query="fixed",
        parameters={"driver_id": 1, "season": 2021}, status="success",
        rows=({"Driver": "Lewis Hamilton", "Season": 2021, "GP_Points": 1, "Wins": 0, "Entries": 1},),
        scope=RetrievalScope(requested=None, description="test", observation_count=1, coverage_start=None, coverage_end=None))
    retriever = Mock()
    retriever.retrieve.return_value = result
    state = Session()
    with patch("f1_assistant.llm.generation.build_prompt", side_effect=PromptTooLarge("Too large")):
        turn = run(state, "How many points did Lewis Hamilton score in 2021?", understanding, tmp_path,
                   retriever=retriever)
    assert turn.status == "prompt_too_large" and turn.llm_results is None
    assert turn.evidence.retrieval_id == "r" and turn.retrieval == result
    assert TurnStore(tmp_path, state.session_id).read()[0]["status"] == "prompt_too_large"


@pytest.fixture(scope="module")
def metadata():
    return json.loads((ROOT / "artifacts/m1_inference_metadata.json").read_text())


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), -1, 1000, 1.5])
def test_invalid_grid_never_produces_request(metadata, value):
    draft = build_draft(metadata, MLModelId.LOGISTIC_REGRESSION)
    draft.edit("grid_position", value)
    request, issues = draft.request(metadata, "id")
    assert request is None and any(i.field == "grid_position" for i in issues)


def test_defaults_edits_model_refresh_and_semantics(metadata):
    draft = build_draft(metadata, MLModelId.LOGISTIC_REGRESSION)
    assert not validate(draft, metadata)
    before = draft.revision
    draft.edit("driver_prev_points", 12.0)
    assert before != draft.revision
    updated = build_draft(metadata, MLModelId.NEURAL_NETWORK, previous=draft)
    assert updated.values["driver_prev_points"] == 12 and updated.provenance["driver_prev_points"].source == "user_edit"
    draft.edit("driver_standing_available", 0)
    assert any(i.field == "driver_prev_points" for i in validate(draft, metadata))
    draft.edit("has_quali_record", 0)
    assert any(i.field == "q1_time_missing" for i in validate(draft, metadata))


def test_log_idempotency_and_conflicts(tmp_path):
    state = Session()
    turn = TurnLog(timestamp=datetime.now(timezone.utc), session_id=state.session_id, turn_id="x",
                   message="q", status="component_error", deterministic_answer="Unavailable")
    store = TurnStore(tmp_path, state.session_id)
    store.append(turn)
    store.append(turn)
    assert len(store.read()) == 1
    from dataclasses import replace
    with pytest.raises(PersistenceError):
        store.append(replace(turn, message="different"))


def test_metadata_newlines_are_not_a_content_bypass(tmp_path):
    import hashlib
    from f1_assistant.prediction.metadata import check_provenance
    from f1_assistant.preprocessing.features import FEATURE_BUILDER_VERSION
    digest = lambda b: hashlib.sha256(b).hexdigest()
    path = tmp_path / "example.csv"
    path.write_bytes(b"a,b\n1,2\n")
    meta = {"sources": {"sha256": {path.name: digest(b"a,b\r\n1,2\r\n")}},
            "model_bundle": {"sha256": "model"}, "feature_builder_version": FEATURE_BUILDER_VERSION}
    hashes = {path.name: digest(path.read_bytes())}
    check_provenance(meta, hashes, "model", data_dir=tmp_path)
    with pytest.raises(ValueError):
        check_provenance(meta, hashes, "model")
    path.write_bytes(b"a,b\n1,3\n")
    with pytest.raises(ValueError):
        check_provenance(meta, {path.name: digest(path.read_bytes())}, "model", data_dir=tmp_path)


def test_old_turn_records_still_reload(tmp_path):
    from f1_assistant.contracts import TurnLog as OriginalTurnLog
    state = Session()
    turn = OriginalTurnLog(timestamp=datetime.now(timezone.utc), session_id=state.session_id,
                           turn_id="old", message="weather", status="refused", deterministic_answer="No knowledge")
    store = TurnStore(tmp_path, state.session_id)
    store.append(turn)
    assert store.read()[0]["schema_version"] == "1"
