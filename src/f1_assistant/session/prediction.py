"""Explicit Predict action; outcomes stay separate from generation evidence."""
from datetime import datetime, timezone
import pandas as pd

from f1_assistant.contracts import FEATURE_NAMES, ObservedOutcome, PredictionResult
from .records import TurnLog
from f1_assistant.llm.generation import explain_prediction


def predict(state, draft, request_id, llm_model, *, metadata, model, explainer,
            support_retriever, adapter, store, outcomes, style="zero_shot"):
    if request_id in state.turns:
        return state.turns[request_id]
    common = dict(timestamp=datetime.now(timezone.utc), session_id=state.session_id,
                  turn_id=request_id, message="Predict reviewed feature form")
    request, issues = draft.request(metadata, request_id)
    if issues:
        turn = TurnLog(**common, status="validation_error", validation_issues=issues,
                       deterministic_answer="Review the marked fields before predicting.")
        state.record(turn, store)
        return turn
    matrix = pd.DataFrame([{f.name: f.value for f in request.features}], columns=FEATURE_NAMES)
    probability = float(model.pipeline.predict_proba(matrix)[0, 1])
    result = PredictionResult(request=request, probability=probability, threshold=model.threshold,
        predicted_podium=probability >= model.threshold, explanation=explainer.explain_row(matrix))
    support = []
    if request.race is not None and request.driver is not None and draft.circuit_id is not None:
        support.append(support_retriever.retrieve_support("driver_circuit_record",
            driver_id=request.driver.canonical_id, circuit_id=draft.circuit_id,
            cutoff_date=request.cutoff_date))
    if request.cutoff_date is not None and draft.constructor_id is not None:
        support.append(support_retriever.retrieve_support("constructor_reliability",
            constructor_id=draft.constructor_id, cutoff_date=request.cutoff_date))
    output = explain_prediction(result, metadata, llm_model, adapter=adapter, style=style,
        support=tuple(support), constructor_id=draft.constructor_id, circuit_id=draft.circuit_id)
    observed = None
    if draft.historical:
        rows = outcomes.loc[(outcomes.driverId == request.driver.canonical_id) &
                            (outcomes.raceId == request.race.canonical_id)]
        if len(rows) == 1:
            observed = ObservedOutcome(driver_id=request.driver.canonical_id,
                race_id=request.race.canonical_id, actual_finish=int(rows.iloc[0].best_positionOrder),
                source="M1 outcomes table; original event, display only")
    turn = TurnLog(**common, status=output.status, prediction=result, observed_outcome=observed,
        llm_results=output.llm_results, deterministic_answer=output.deterministic_answer,
        evidence=output.snapshot.reference if output.snapshot else None,
        supporting_retrievals=tuple(support) or None)
    state.record(turn, store)
    return turn
