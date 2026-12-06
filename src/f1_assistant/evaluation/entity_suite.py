"""Entity/scope/context component suite with an oracle intent.

Measures entity resolution, ambiguity handling, context transitions, pending
completion and template binding *separately* from classifier accuracy: each case
states the intent the classifier should have produced (``oracle``). These are
pure input/output checks, not end-to-end QA or Streamlit session tests.
"""
from __future__ import annotations

from dataclasses import replace
from copy import deepcopy

from f1_assistant.contracts import IntentDecision, IntentLabel as L, ResolvedEntities, TimeScope
from f1_assistant.classification.capabilities import capability_guard
from f1_assistant.classification.understanding import ConversationContext, InputUnderstanding
from f1_assistant.entities.resolver import constructor_ref, driver_ref, race_ref


class OracleClassifier:
    """Returns the case's oracle label; still applies the shared capability guard."""
    classifier_id = "oracle"
    version = "oracle-v1"

    def __init__(self):
        self.label = None

    def classify(self, masked_text: str) -> IntentDecision:
        verdict = capability_guard(masked_text)
        if verdict.status == "unsupported":
            return IntentDecision(classifier_id="oracle", classifier_version=self.version, status="decided",
                                  label=L.OUT_OF_SCOPE, reason=f"{verdict.reason}:oracle")
        if self.label is None:
            return IntentDecision(classifier_id="oracle", classifier_version=self.version,
                                  status="clarification", label=None, reason="no_intent_evidence")
        return IntentDecision(classifier_id="oracle", classifier_version=self.version, status="decided",
                              label=L(self.label), reason="explicit_intent:oracle")


def context_from_spec(index, spec) -> ConversationContext | None:
    if spec is None:
        return None
    e = spec.get("entities", {})
    values = {}
    for slot in ("driver", "driver_a", "driver_b"):
        if slot in e:
            values[slot] = driver_ref(index, e[slot], "cache")
    if "constructor" in e:
        values["constructor"] = constructor_ref(index, e["constructor"], "cache")
    if "race" in e:
        values["race"] = race_ref(index, e["race"], "cache")
    if "scope" in e:
        values["scope"] = TimeScope(source="cache", **e["scope"])
    return ConversationContext(intent=L(spec["intent"]) if spec.get("intent") else None,
                               entities=ResolvedEntities(**values))


def _observed(result) -> dict:
    candidates = sorted(c.canonical_id for u in result.entities.unresolved for c in u.candidates)
    return {
        "status": result.status, "reason": str(result.reason), "template_id": result.template_id,
        "parameters": result.parameters,
        "missing_fields": list(result.clarification.missing_fields) if result.clarification else [],
        "candidate_ids": candidates, "pending_disposition": result.pending_disposition,
        "semantics": {"statistics": list(result.semantics.statistics), "extreme_only": result.semantics.extreme_only,
                      "extremum": result.semantics.extremum,
                      "finish_positions": list(result.semantics.finish_positions)},
        "prediction_driver": result.prediction.driver.canonical_id if result.prediction and result.prediction.driver else None,
        "prediction_race": result.prediction.race.canonical_id if result.prediction and result.prediction.race else None,
        "prediction_features": {f.feature: f.value for f in result.prediction.features} if result.prediction else None,
    }


def _compare(expected: dict, observed: dict) -> dict:
    mismatch = {}
    for key, value in expected.items():
        got = observed.get(key)
        if key == "semantics":
            sub = {k: (v, got.get(k)) for k, v in value.items() if got.get(k) != v}
            if sub:
                mismatch[key] = sub
        elif key == "candidate_ids":
            if sorted(value) != got:
                mismatch[key] = (value, got)
        elif got != value:
            mismatch[key] = (value, got)
    return mismatch


def run_entity_suite(suite: dict, index, _unused_classifier=None) -> dict:
    oracle = OracleClassifier()
    engine = InputUnderstanding(index, oracle)
    cases = []
    for case in suite["cases"]:
        context = context_from_spec(index, case.get("context"))
        pending = None
        if "pending" in case:
            first = case["pending"]
            oracle.label = first.get("oracle")
            prior = engine.understand(first["message"], context=context)
            if prior.clarification is None:
                cases.append({"id": case["id"], "passed": False,
                              "mismatch": {"setup": "pending turn did not produce a clarification"}})
                continue
            pending = prior.clarification
        oracle.label = case.get("oracle")
        snapshot = deepcopy((context, pending))
        result = engine.understand(case["message"], context=context, pending=pending)
        if (context, pending) != snapshot:
            raise AssertionError("Caller state was mutated")
        observed = _observed(result)
        mismatch = _compare(case["expected"], observed)
        cases.append({"id": case["id"], "category": case.get("category"), "message": case["message"],
                      "passed": not mismatch, "mismatch": mismatch, "observed": observed})
    passed = sum(c["passed"] for c in cases)
    by_category = {}
    for c in cases:
        cat = c.get("category") or "uncategorized"
        stats = by_category.setdefault(cat, {"total": 0, "passed": 0})
        stats["total"] += 1
        stats["passed"] += c["passed"]
    return {"suite_id": suite["suite_id"], "total": len(cases), "passed": passed, "failed": len(cases) - passed,
            "by_category": by_category, "cases": cases}
