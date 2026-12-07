from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
import numpy as np
import pytest

from f1_assistant.contracts import FEATURE_NAMES, MLModelId, LLMModelId, EntityRef, RaceRef
from f1_assistant.prediction.forms import build_draft, validate
from f1_assistant.prediction.explain import ModelExplainer, fitting_rows
from f1_assistant.session.controller import Session
from f1_assistant.session.logging import TurnStore
from f1_assistant.session.prediction import predict
from f1_assistant.ui.resources import load_runtime, load_prediction_resources
from f1_assistant.llm.groq_adapter import GroqAdapter
from f1_assistant.retrieval.support import PredictionSupportRetriever

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def resources():
    runtime = load_runtime(ROOT)
    data = load_prediction_resources(runtime, ROOT)
    yield runtime, data
    if runtime.get("driver"):
        runtime["driver"].close()


@pytest.mark.parametrize("model_id", list(MLModelId))
def test_historical_missing_values_and_manual_score_exact_row(resources, model_id, tmp_path):
    runtime, data = resources
    model = data["models"][model_id]
    population = data["tables"].modeling
    row = population.loc[population[list(FEATURE_NAMES)].isna().any(axis=1)].iloc[0]
    catalog = runtime["catalog"]
    r, d = catalog.races[int(row.raceId)], catalog.drivers[int(row.driverId)]
    draft = build_draft(data["metadata"], model_id, row=row,
        race=RaceRef(canonical_id=r.race_id, name=r.name, race_date=r.race_date, source="message"),
        driver=EntityRef(canonical_id=d.driver_id, name=d.name, source="message"))
    assert not validate(draft, data["metadata"])
    original = data["tables"].feature_matrix(population.loc[[row.name]])
    explainer = ModelExplainer(model, fitting_rows(model, population))
    state = Session()
    store = TurnStore(tmp_path, state.session_id)
    turn = predict(state, draft, str(uuid4()), LLMModelId.GPT_OSS_20B,
        metadata=data["metadata"], model=model, explainer=explainer,
        support_retriever=PredictionSupportRetriever(None), adapter=GroqAdapter(), store=store,
        outcomes=data["tables"].outcomes)
    np.testing.assert_allclose(turn.prediction.probability, model.pipeline.predict_proba(original)[0, 1], atol=1e-12)
    assert turn.observed_outcome and turn.prediction.request.scenario == "historical"
    assert turn.llm_results[0].status == "fallback"
    assert "actual_finish" not in turn.llm_results[0].prompt.text
    assert "observed_outcome" not in turn.llm_results[0].prompt.text
    assert all(s.status == "database_error" for s in turn.supporting_retrievals)
    manual = build_draft(data["metadata"], model_id)
    request, errors = manual.request(data["metadata"], "manual")
    assert not errors and request.scenario == "hypothetical" and request.race is None
    manual_turn = predict(state, manual, "manual", LLMModelId.GPT_OSS_20B,
        metadata=data["metadata"], model=model, explainer=explainer,
        support_retriever=None, adapter=GroqAdapter(), store=store, outcomes=data["tables"].outcomes)
    assert manual_turn.prediction and manual_turn.observed_outcome is None and manual_turn.supporting_retrievals is None
    assert len(store.read()) == 2
    from f1_assistant.llm.prompts import PromptTooLarge
    with patch("f1_assistant.llm.generation.build_prompt", side_effect=PromptTooLarge("Too large")):
        overflow = predict(state, manual, "overflow", LLMModelId.GPT_OSS_20B,
            metadata=data["metadata"], model=model, explainer=explainer,
            support_retriever=None, adapter=GroqAdapter(), store=store, outcomes=data["tables"].outcomes)
    assert overflow.status == "prompt_too_large" and overflow.prediction is not None
    assert overflow.llm_results is None and overflow.evidence.prediction_request_id == "overflow"
    assert store.read()[-1]["prediction"]["request"]["request_id"] == "overflow"
