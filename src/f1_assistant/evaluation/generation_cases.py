"""Prepare generation-only cases from verified graph snapshots and scored M1 rows."""
from dataclasses import dataclass
import hashlib
import json

from f1_assistant.contracts import IntentLabel
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.parameters import requested_semantics
from f1_assistant.evaluation.qa_gold import check_example_overlap, normalized_question, validate_capture
from f1_assistant.llm.evidence import Snapshot, freeze
from f1_assistant.llm.fallbacks import REFUSAL, qa_answer
from f1_assistant.llm.prompts import EXAMPLES


@dataclass(frozen=True)
class Case:
    case_id: str
    intent: str
    question: str
    snapshot: Snapshot | None
    fallback: str
    skip: str | None = None
    qualitative: bool = False


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_sources(root, capture):
    """Match the original byte hashes, including original Windows checkout endings."""
    modes = {}
    for filename, expected in capture["provenance"]["repository_sha256"].items():
        raw = (root / filename).read_bytes()
        lf = raw.replace(b"\r\n", b"\n")
        variants = {"exact": raw, "lf": lf, "crlf": lf.replace(b"\n", b"\r\n")}
        if lf.endswith(b"\n"):
            variants["lf_with_final_crlf"] = lf[:-1] + b"\r\n"
        for mode, value in variants.items():
            if hashlib.sha256(value).hexdigest() == expected:
                modes[filename] = mode
                break
        else:
            raise ValueError(f"Frozen capture provenance differs: {filename}")
    return modes


def graph_cases(root, *, capture_path=None):
    dataset = read_json(root / "evaluation/datasets/qa-integration-v2.json")
    capture = read_json(root / (capture_path or "evaluation/results/qa-gold-v5.json"))
    heldout = read_json(root / "evaluation/datasets/intent-heldout-v1.json")
    validate_capture(dataset, capture)
    validate_sources(root, capture)
    examples = [e["question"] for group in EXAMPLES.values() for e, _ in group]
    check_example_overlap(dataset, examples)
    if {normalized_question(q) for q in examples} & {normalized_question(i["text"]) for i in heldout["items"]}:
        raise ValueError("Prompt example overlaps held-out data")
    catalog = load_catalog_from_source_csv(root / "Milestone 1/data")
    entries = iter(capture["entries"])
    cases = []
    for case in dataset["cases"]:
        pending = ""
        for i, turn in enumerate(case["turns"]):
            entry = next(entries)
            question, snap = turn["message"], entry["snapshot"]
            case_id = f"{case['case_id']}.{i}"
            if snap is None:
                action = entry["expected_action"]
                if action == "clarify":
                    pending = question
                cases.append(Case(case_id, turn["expected"].get("label", action), question,
                                  None, REFUSAL if action == "refuse" else "", skip=action))
                continue
            full_question = (pending + " " + question).strip()
            intent, params = snap["template_id"], snap["parameters"]
            requested = requested_semantics(IntentLabel(intent), full_question)
            entities = {}
            for slot in ("driver", "driver_a", "driver_b", "constructor", "race"):
                ident = params.get(slot + "_id")
                if ident is None:
                    continue
                if slot == "race":
                    race = catalog.races[ident]
                    entities[slot] = dict(canonical_id=ident, name=race.name, race_date=race.race_date,
                                          source="gold_parameters")
                else:
                    records = catalog.constructors if slot == "constructor" else catalog.drivers
                    entities[slot] = dict(canonical_id=ident, name=records[ident].name, source="gold_parameters")
            context = dict(task="qa", question=full_question, intent=intent, entities=entities,
                           requested=requested, parameters=params, status=snap["status"],
                           rows=snap["rows"], scope=snap["scope"])
            snapshot = freeze(context, dict(query=snap["query"], graph=snap["graph"],
                                            gold_sha256=entry["snapshot_sha256"]),
                              retrieval_id=case_id)
            skip = None if snap["status"] == "success" else snap["status"]
            cases.append(Case(case_id, intent, full_question, snapshot, qa_answer(snapshot),
                              skip=skip, qualitative=not case["tags"]))
    # Independent model-refusal comparison. Application refusal above still skips generation.
    for item in [i for i in heldout["items"] if i["gold_label"] == "out_of_scope"][:4]:
        question = item["text"]
        snapshot = freeze(dict(task="refusal", question=question, available_facts=[]),
                          dict(source=heldout["dataset_id"], item=item["id"]))
        cases.append(Case("benchmark-" + item["id"], "out_of_scope", question, snapshot,
                          REFUSAL, qualitative=True))
    return cases


def prediction_cases(root, support_retriever=None):
    """Select five complete test rows per pipeline, including both predicted classes."""
    from f1_assistant.contracts import (
        FEATURE_NAMES, EntityRef, FeatureValue, FeatureProvenance, PredictionRequest, PredictionResult, RaceRef,
    )
    from f1_assistant.llm.evidence import prediction_snapshot
    from f1_assistant.llm.fallbacks import prediction_answer
    from f1_assistant.prediction.artifacts import load_inference_models
    from f1_assistant.prediction.explain import ModelExplainer, fitting_rows
    from f1_assistant.preprocessing.cache import load_or_build_feature_tables

    data = root / "Milestone 1/data"
    tables = load_or_build_feature_tables(data, root / ".cache")
    metadata = read_json(root / "artifacts/m1_inference_metadata.json")
    catalog = load_catalog_from_source_csv(data)
    models = load_inference_models(root / metadata["model_bundle"]["path"])
    test = tables.modeling.loc[tables.modeling["partition"].eq("test")].dropna(subset=list(FEATURE_NAMES))
    test = test.sort_values(["date", "raceId", "driverId"]).reset_index(drop=True)
    matrix = tables.feature_matrix(test)
    cases = []
    qualitative_pairs = set()
    for model_index, (model_id, model) in enumerate(models.items()):
        probabilities = model.pipeline.predict_proba(matrix)[:, 1]
        positive = [i for i, p in enumerate(probabilities) if p >= model.threshold]
        negative = [i for i, p in enumerate(probabilities) if p < model.threshold]
        chosen = [positive[0], negative[0], positive[1], negative[1], negative[2]]
        explainer = ModelExplainer(model, fitting_rows(model, tables.modeling))
        for i in chosen:
            row = test.iloc[i]
            driver_id, race_id = int(row.driverId), int(row.raceId)
            scenario_id = f"prediction-{model_index}-{race_id}-{driver_id}"
            race = catalog.races[race_id]
            driver = EntityRef(canonical_id=driver_id, name=catalog.drivers[driver_id].name, source="message")
            race_ref = RaceRef(canonical_id=race_id, name=race.name, race_date=race.race_date, source="message")
            features = tuple(FeatureValue(name=k, value=float(row[k]), provenance=FeatureProvenance(
                source="historical_pre_race", detail="M1 pre-race feature table")) for k in FEATURE_NAMES)
            form = PredictionRequest(request_id=scenario_id, model_id=model_id, scenario="historical",
                                     features=features, driver=driver, race=race_ref, cutoff_date=race.race_date)
            result = PredictionResult(request=form, probability=float(probabilities[i]), threshold=model.threshold,
                                      predicted_podium=bool(probabilities[i] >= model.threshold),
                                      explanation=explainer.explain_row(matrix.iloc[[i]]))
            support = ()
            if support_retriever is not None:
                support = (
                    support_retriever.retrieve_support("driver_circuit_record", driver_id=driver_id,
                        circuit_id=race.circuit_id, cutoff_date=race.race_date),
                    support_retriever.retrieve_support("constructor_reliability",
                        constructor_id=int(row.constructorId), cutoff_date=race.race_date))
            snapshot = prediction_snapshot(result, metadata, support=support,
                                           circuit_id=race.circuit_id, constructor_id=int(row.constructorId))
            pair = (race_id, driver_id)
            qualitative = len(qualitative_pairs) < 4 and pair not in qualitative_pairs
            if qualitative:
                qualitative_pairs.add(pair)
            question = f"Explain the podium estimate for {driver.name} at the {race.year} {race.name}."
            cases.append(Case(scenario_id, "podium_prediction", question, snapshot,
                              prediction_answer(snapshot), qualitative=qualitative))
    return cases
