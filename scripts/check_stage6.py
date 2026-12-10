"""Exercise the deployed classifier and application controller on the reserved QA set.

Default: frozen graph snapshots and missing-key fallback, no provider/network calls.
--live: read-only Neo4j retrieval, still no live language-model calls.
"""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

from f1_assistant.classification.understanding import ConversationContext
from f1_assistant.contracts import (
    ClarificationRequest, EvidenceEdge, EvidenceGraph, EvidenceNode, IntentDecision, IntentLabel,
    LLMModelId, ResolvedEntities, RetrievalResult, RetrievalScope, TimeScope,
)
from f1_assistant.entities.resolver import driver_ref, constructor_ref, race_ref
from f1_assistant.entities.parameters import RequestedSemantics
from f1_assistant.evaluation.generation_cases import validate_sources
from f1_assistant.evaluation.qa_gold import validate_capture
from f1_assistant.llm.groq_adapter import GroqAdapter
from f1_assistant.retrieval.templates import bind_template
from f1_assistant.serialization import to_json_value
from f1_assistant.session.controller import Session, chat
from f1_assistant.session.logging import TurnStore
from f1_assistant.ui.resources import load_runtime


def entities(index, params):
    values = {}
    for slot in ("driver", "driver_a", "driver_b"):
        if slot + "_id" in params:
            values[slot] = driver_ref(index, params[slot + "_id"], "cache")
    for slot, function in (("constructor", constructor_ref), ("race", race_ref)):
        if slot + "_id" in params:
            values[slot] = function(index, params[slot + "_id"], "cache")
    if "season" in params:
        values["scope"] = TimeScope(kind="season", source="cache", season=params["season"])
    elif params.get("start_year") is not None:
        values["scope"] = TimeScope(kind="year_range", source="cache",
                                   start_year=params["start_year"], end_year=params["end_year"])
    return ResolvedEntities(**values)


def initialize(spec, index):
    state = Session()
    if spec["intent"]:
        state.context = ConversationContext(intent=IntentLabel(spec["intent"]),
            entities=entities(index, spec["parameters"]), semantics=RequestedSemantics())
    if spec["pending"]:
        p = spec["pending"]
        decision = IntentDecision(classifier_id="fixture", classifier_version="qa-starting-state-v1",
                                  status="decided", label=IntentLabel(p["intent"]), reason="starting_state")
        state.pending = ClarificationRequest(request_id=str(uuid4()),
            original_message=f"Give driver points and wins in {p['parameters']['season']}.",
            question="Which driver?", decision=decision, entities=entities(index, p["parameters"]),
            missing_fields=tuple(s.removesuffix("_id") for s in p["missing"]))
    return state


def decode_snapshot(snapshot):
    s = dict(snapshot["scope"])
    if s["requested"]:
        s["requested"] = TimeScope(**s["requested"])
    for key in ("coverage_start", "coverage_end"):
        if s[key]:
            s[key] = date.fromisoformat(s[key])
    s["notes"] = tuple(s["notes"])
    graph = snapshot["graph"]
    if graph:
        graph = EvidenceGraph(nodes=tuple(EvidenceNode(**n) for n in graph["nodes"]),
                              edges=tuple(EvidenceEdge(**e) for e in graph["edges"]))
    return RetrievalResult(**{k: snapshot[k] for k in ("template_id", "query", "parameters", "status")},
        retrieval_id=str(uuid4()), rows=tuple(snapshot["rows"]), scope=RetrievalScope(**s), graph=graph)


class SnapshotRetriever:
    def __init__(self, capture):
        self.snapshots = [e["snapshot"] for e in capture["entries"] if e["snapshot"]]
        self.calls = 0

    def retrieve(self, template_id, **params):
        self.calls += 1
        bound = bind_template(template_id, **params)[1]
        for s in self.snapshots:
            if s["template_id"] == template_id and s["parameters"] == bound:
                return decode_snapshot(s)
        return RetrievalResult(retrieval_id=str(uuid4()), template_id=template_id,
            parameters=bound, query=bind_template(template_id, **params)[0],
            status="database_error", rows=(), scope=RetrievalScope(requested=None,
                description="Offline harness has no frozen snapshot for this selected query",
                coverage_start=None, coverage_end=None, observation_count=None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--capture", type=Path, default=Path("evaluation/results/qa-gold-v5.json"),
                        help="Verified gold capture to compare with current application turns")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output path; verification evidence is immutable")
    root = Path(__file__).resolve().parents[1]
    dataset = json.loads((root / "evaluation/datasets/qa-integration-v2.json").read_text(encoding="utf-8"))
    capture = json.loads((root / args.capture).read_text(encoding="utf-8"))
    validate_capture(dataset, capture)
    validate_sources(root, capture)
    runtime = load_runtime(root)
    retriever = runtime["retriever"] if args.live else SnapshotRetriever(capture)
    records = []
    try:
        for case in dataset["cases"]:
            state = initialize(case["starting_state"], runtime["index"])
            store = TurnStore(root / ".cache/stage6/qa-logs", state.session_id)
            steps = []
            for i, item in enumerate(case["turns"]):
                old_context, old_pending = state.context, state.pending
                request_id = str(uuid4())
                turn = chat(state, item["message"], request_id, list(LLMModelId)[:2],
                    understanding=runtime["understanding"], retriever=retriever, adapter=GroqAdapter(), store=store)
                expected = item["expected"]
                u = state.understanding[request_id]
                passed = u.status == {"retrieve": "ready", "clarify": "clarification", "refuse": "refused"}[expected["action"]]
                if expected["action"] == "retrieve":
                    bound = bind_template(expected["template_id"], **expected["parameters"])[1]
                    passed &= bool(turn.retrieval and turn.retrieval.template_id == expected["template_id"]
                        and turn.retrieval.parameters == bound and turn.retrieval.status == expected["retrieval_status"])
                    gold = next(e["snapshot"] for e in capture["entries"] if e["case_id"] == case["case_id"] and e["turn_index"] == i)
                    passed &= bool(turn.retrieval and to_json_value(turn.retrieval.rows) == gold["rows"])
                if expected.get("preserve_state"):
                    passed &= state.context == old_context and state.pending == old_pending
                # Repeat the identical action ID: no execution and no extra log.
                replay = chat(state, item["message"], request_id, list(LLMModelId)[:2],
                    understanding=None, retriever=None, adapter=None, store=store)
                assert replay is turn and len(store.read()) == i + 1
                steps.append(dict(message=item["message"], expected=expected, status=turn.status,
                    understanding_status=u.status, reason=str(u.reason), parameters=u.parameters,
                    passed=bool(passed), turn=to_json_value(turn)))
            records.append(dict(case_id=case["case_id"], passed=all(t["passed"] for t in steps), turns=steps))
            print(case["case_id"], records[-1]["passed"], flush=True)
    finally:
        if runtime.get("driver"):
            runtime["driver"].close()
    report = dict(timestamp=datetime.now(timezone.utc).isoformat(),
        gold_capture=str(args.capture),
        retrieval="live Neo4j" if args.live else "frozen query-generated snapshots",
        classifier="versioned deployed classifier", provider="missing-key deterministic fallback; zero live calls",
        cases=len(records), passed=sum(r["passed"] for r in records), results=records,
        limitation="Regression/application integration, not fresh unbiased generalization or live LLM quality.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{report['passed']}/{report['cases']} cases passed")


if __name__ == "__main__":
    main()
