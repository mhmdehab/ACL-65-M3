"""Immutable inputs to generation. The full trace is retained outside model messages."""
from dataclasses import dataclass
import hashlib
import json

from f1_assistant.contracts import (
    EvidenceReference, PredictionResult, ResolvedEntities, RetrievalResult,
)
from f1_assistant.entities.parameters import RequestedSemantics, bound_parameters
from f1_assistant.retrieval.support import SUPPORT_TEMPLATES
from f1_assistant.serialization import to_json, to_json_value


FEATURE_LABELS = {
    "grid_position": "starting grid position", "pit_lane_start": "pit-lane start",
    "has_quali_record": "availability of a qualifying result", "grid_penalty": "grid penalty",
    "q1_gap_to_fastest_pct": "percentage gap to the fastest first qualifying time",
    "q1_time_missing": "missing first qualifying time",
    "driver_prev_points": "driver's points before the race",
    "driver_prev_standing": "driver's championship position before the race",
    "driver_prev_wins": "driver's wins before the race",
    "driver_standing_available": "availability of prior driver standings",
    "constructor_prev_points": "team's points before the race",
    "constructor_prev_standing": "team's championship position before the race",
    "constructor_prev_wins": "team's wins before the race",
    "constructor_standing_available": "availability of prior team standings",
    "driver_form_races": "number of recent races in the driver's record",
    "driver_form_podium_rate": "driver's recent podium rate",
    "driver_form_mean_finish": "driver's recent average finishing position",
    "driver_form_mech_dnf_rate": "driver's recent mechanical retirement rate",
    "constructor_form_races": "number of recent races in the team's record",
    "constructor_form_podium_rate": "team's recent podium rate",
    "constructor_form_mean_finish": "team's recent average finishing position",
    "constructor_form_mech_dnf_rate": "team's recent mechanical retirement rate",
    "is_home": "racing at home",
}


SUPPORT_COLUMNS = {
    "driver_circuit_record": ("Driver", "Circuit", "Races_With_Data", "Races_With_Finish",
                             "Wins", "Podium_Races", "Best_Finish", "Mean_Finish"),
    "constructor_reliability": ("Constructor", "Entries", "Entries_With_Status", "Entries_Missing_Status",
                                "Classified_Finishes", "Classified_Finish_Rate"),
}


@dataclass(frozen=True)
class Snapshot:
    context_json: str
    trace_json: str
    reference: EvidenceReference

    @property
    def context(self):
        return json.loads(self.context_json)


def freeze(context, trace, *, retrieval_id=None, prediction_request_id=None):
    content = to_json(context)
    provenance = to_json(trace)
    digest = hashlib.sha256(to_json([content, provenance]).encode()).hexdigest()
    return Snapshot(content, provenance, EvidenceReference(
        snapshot_id=f"sha256-{digest}", content_hash=digest, retrieval_id=retrieval_id,
        prediction_request_id=prediction_request_id))


def qa_snapshot(question: str, entities: ResolvedEntities, semantics: RequestedSemantics,
                result: RetrievalResult) -> Snapshot:
    expected_template, expected = bound_parameters(result.template_id, entities, semantics)
    if expected_template != result.template_id or expected != result.parameters:
        raise ValueError("Resolved request and retrieval parameters differ")
    context = dict(task="qa", question=question, intent=result.template_id, entities=entities,
                   requested=semantics, parameters=result.parameters, status=result.status,
                   rows=result.rows, scope=result.scope)
    return freeze(context, dict(query=result.query, graph=result.graph), retrieval_id=result.retrieval_id)


def prediction_snapshot(result: PredictionResult, metadata: dict, *, support=(),
                        constructor_id=None, circuit_id=None) -> Snapshot:
    request, local = result.request, result.explanation
    model = metadata["models"][request.model_id]
    if (metadata["model_bundle"]["sha256"] != local.model_artifact_hash
            or model["shap"]["background_id"] != local.background_id
            or model["threshold"] != result.threshold or model["shap"]["method"] != local.method):
        raise ValueError("Prediction and selected model metadata differ")
    contributions = [
        dict(feature=name, label=FEATURE_LABELS[name], contribution=value)
        for name, value in zip(local.feature_names, local.contributions, strict=True)]
    top = sorted(contributions, key=lambda item: -abs(item["contribution"]))
    facts, traces = [], []
    for fact in support:
        if fact.template_id not in SUPPORT_TEMPLATES:
            raise ValueError("Unknown prediction support template")
        if request.cutoff_date is None:
            continue
        if fact.template_id == "driver_circuit_record":
            if request.driver is None or circuit_id is None:
                continue
            ids = dict(driver_id=request.driver.canonical_id, circuit_id=circuit_id)
        else:
            if constructor_id is None:
                continue
            ids = dict(constructor_id=constructor_id)
        if fact.parameters != dict(**ids, cutoff_date=request.cutoff_date):
            raise ValueError("Supporting evidence belongs to another prediction")
        if fact.status == "success" and (
                fact.scope.coverage_end is None or fact.scope.coverage_end >= request.cutoff_date):
            raise ValueError("Support must end strictly before the scored race")
        if any(set(row) != set(SUPPORT_COLUMNS[fact.template_id]) for row in fact.rows):
            raise ValueError("Unexpected prediction support columns")
        facts.append(dict(template=fact.template_id, status=fact.status, rows=fact.rows, scope=fact.scope))
        traces.append(dict(template=fact.template_id, query=fact.query, parameters=fact.parameters))
    context = dict(task="prediction", model=request.model_id, scenario=request.scenario,
                   driver=request.driver, race=request.race, cutoff_date=request.cutoff_date,
                   features=request.features, probability=result.probability, threshold=result.threshold,
                   predicted_podium=result.predicted_podium, base=local.base_value, units=local.units,
                   positive=[x for x in top if x["contribution"] > 0][:5],
                   negative=[x for x in top if x["contribution"] < 0][:5],
                   global_scope=metadata["global_shap_scope"], global_findings=model["global_shap"],
                   supporting_facts=facts)
    return freeze(context, dict(local=to_json_value(local), support=traces),
                  prediction_request_id=request.request_id)
