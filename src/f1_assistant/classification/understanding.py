"""Public Stage 4 interface: classify + resolve one message with explicit context.

``InputUnderstanding.understand`` is pure with respect to caller state: it reads
the supplied ``ConversationContext`` / pending ``ClarificationRequest`` and
returns proposals. It never executes Cypher, scores a podium model, calls an
LLM, or stores session state. Stage 6 owns the session, decides whether to
adopt ``proposed_context``, keeps or clears pending clarifications according to
``pending_disposition``, and guarantees exactly-once resumption.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import StrEnum
import hashlib
import json
import re
from typing import Literal, Protocol

from f1_assistant.contracts import (
    ClarificationRequest, EntityRef, IntentDecision, IntentLabel as L, ResolvedEntities,
    UnresolvedEntity,
)
from f1_assistant.entities.analysis import FeatureMention, MessageAnalysis, analyze
from f1_assistant.entities.catalog import CatalogUnavailable
from f1_assistant.entities.index import CatalogIndex, mask_message
from f1_assistant.entities.normalization import normalize_text
from f1_assistant.entities.parameters import RequestedSemantics, bound_parameters, requested_semantics
from f1_assistant.entities.resolver import (
    Issue, Resolution, circuit_ref, constructor_ref, driver_ref, resolve,
)
from .embeddings import EmbeddingUnavailable


class Reason(StrEnum):
    EXPLICIT_INTENT = "explicit_intent"
    CONTEXT_FOLLOWUP = "context_followup"
    PENDING_COMPLETION = "pending_completion"
    UNSUPPORTED_CAPABILITY = "unsupported_capability"
    NON_F1_REQUEST = "non_f1_request"
    MIXED_REQUEST = "mixed_supported_unsupported"
    UNCERTAIN_CLASSIFICATION = "uncertain_classification"
    RULE_CONFLICT = "rule_conflict"
    NO_INTENT_EVIDENCE = "no_intent_evidence"
    POSSIBLE_UNSUPPORTED = "possible_unsupported_without_guard_evidence"
    MISSING_ENTITY = "missing_entity"
    AMBIGUOUS_IDENTITY = "ambiguous_identity"
    AMBIGUOUS_SLOT = "ambiguous_slot"
    UNKNOWN_ENTITY = "unknown_entity"
    CONFLICTING_SCOPE = "conflicting_scope"
    UNSUPPORTED_SCOPE = "unsupported_scope"
    UNSUPPORTED_FILTER = "unsupported_filter"
    TOO_MANY_ENTITIES = "too_many_entities"
    NO_MATCHING_RACE = "no_matching_race"
    MISSING_SCOPE = "missing_scope"
    INVALID_PARAMETERS = "invalid_parameters"
    CATALOG_UNAVAILABLE = "catalog_unavailable"
    MODEL_UNAVAILABLE = "model_unavailable"
    TEMPLATE_UNAVAILABLE = "template_unavailable"


class Classifier(Protocol):
    classifier_id: str
    version: str

    def classify(self, masked_text: str) -> IntentDecision: ...


@dataclass(frozen=True)
class ConversationContext:
    """Caller-owned snapshot of the last *answered* request (never mutated here)."""
    intent: L | None = None
    entities: ResolvedEntities | None = None
    semantics: RequestedSemantics | None = None


@dataclass(frozen=True)
class PredictionHandoff:
    """Partial identities/features for the editable prediction form. Never scored here."""
    driver: EntityRef | None
    race: object | None
    constructor: EntityRef | None
    features: tuple[FeatureMention, ...]
    unresolved: tuple[UnresolvedEntity, ...]
    note: str = "Review and press Predict in the prediction view; chat never scores automatically."


@dataclass(frozen=True)
class UnderstandingResult:
    status: Literal["ready", "clarification", "refused", "prediction_handoff", "component_error"]
    reason: Reason
    decision: IntentDecision | None           # raw classifier output (None on component error)
    effective_intent: L | None
    entities: ResolvedEntities
    masked_text: str | None
    context_mode: Literal["fresh", "followup", "new_intent", "pending_reply"]
    pending_disposition: Literal["none", "completed", "still_pending", "preserved", "superseded"]
    clarification: ClarificationRequest | None = None
    template_id: str | None = None
    parameters: dict | None = None
    semantics: RequestedSemantics = field(default_factory=RequestedSemantics)
    prediction: PredictionHandoff | None = None
    issues: tuple[Issue, ...] = ()
    slot_provenance: dict = field(default_factory=dict)
    scope_note: str | None = None
    scope_defaulted: bool = False
    detail: str = ""

    @property
    def proposed_context(self) -> ConversationContext | None:
        """What Stage 6 may cache after a successful answer; None = keep existing."""
        if self.status in ("ready", "prediction_handoff"):
            return ConversationContext(intent=self.effective_intent, entities=self.entities, semantics=self.semantics)
        return None


_ISSUE_REASON = {
    "missing_entity": Reason.MISSING_ENTITY, "ambiguous_identity": Reason.AMBIGUOUS_IDENTITY,
    "ambiguous_slot": Reason.AMBIGUOUS_SLOT, "unknown_entity": Reason.UNKNOWN_ENTITY,
    "conflicting_scope": Reason.CONFLICTING_SCOPE, "unsupported_scope": Reason.UNSUPPORTED_SCOPE,
    "unsupported_filter": Reason.UNSUPPORTED_FILTER, "too_many_entities": Reason.TOO_MANY_ENTITIES,
    "no_matching_race": Reason.NO_MATCHING_RACE, "missing_scope": Reason.MISSING_SCOPE,
}
# Clarification priority when several issues exist: show the most specific first.
_ISSUE_ORDER = ("unknown_entity", "ambiguous_identity", "ambiguous_slot", "conflicting_scope",
                "unsupported_scope", "unsupported_filter", "too_many_entities", "no_matching_race",
                "missing_entity", "missing_scope")

CAPABILITY_MENU = ("driver points/wins, driver podium counts, constructor points/wins/podiums, "
                   "teammate head-to-heads, race podiums, grid-to-finish gains, pit-stop durations, "
                   "drivers in a season, or a podium prediction")
_FIELD_QUESTIONS = {
    "driver": "Which driver?", "constructor": "Which constructor?", "season": "Which season (year)?",
    "scope": "Which season or year range?", "race": "Which Grand Prix (name or circuit) and year?",
    "driver_a": "Which two drivers should I compare?", "driver_b": "Which two drivers should I compare?",
    "intent": f"What would you like to know? I can answer about {CAPABILITY_MENU}.",
    "entity": "Which driver or constructor did you mean?", "circuit": "Which circuit?",
}


def _candidate_label(ref) -> str:
    date = getattr(ref, "race_date", None)
    return f"{ref.name} ({date.isoformat()})" if date else ref.name


def clarification_question(issues: tuple[Issue, ...], entities: ResolvedEntities, index=None,
                           intent=None, subject_kind=None) -> str:
    parts = []
    by_code = sorted(issues, key=lambda i: _ISSUE_ORDER.index(i.code))
    for issue in by_code:
        if issue.code == "ambiguous_identity":
            unresolved = next((u for u in entities.unresolved if issue.field in u.slots), None)
            if unresolved is not None and unresolved.candidates:
                names = ", ".join(
                    _candidate_label(c) + (" (constructor)" if index and
                        c.canonical_id in index.catalog.constructors and
                        index.catalog.constructors[c.canonical_id].name == c.name else " (driver)")
                    if set(unresolved.slots) == {"driver", "constructor"} else _candidate_label(c)
                    for c in unresolved.candidates)
                subject = "That" if unresolved.mention == "pronoun" else f"'{unresolved.mention}'"
                parts.append(f"{subject} could mean: {names}. Which one?")
                continue
        if issue.code == "ambiguous_slot":
            current = [r.name for r in (entities.driver_a, entities.driver_b) if r is not None]
            newcomer = next((u.candidates[0].name for u in entities.unresolved
                             if u.slots == ("driver_a", "driver_b") and u.candidates), "the new driver")
            if len(current) == 2:
                parts.append(f"Should {newcomer} replace {current[0]} or {current[1]}?")
                continue
        if issue.code == "unsupported_filter":
            parts.append(f"I can't apply that filter ({issue.detail.replace('_', ' ')}). Please rephrase the requested statistic or filter.")
            continue
        if issue.code == "missing_entity" and issue.field == "driver" and subject_kind is None \
                and intent in (L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS):
            parts.append("Which driver or constructor?")
            continue
        if issue.code in ("unknown_entity", "conflicting_scope", "unsupported_scope",
                          "unsupported_filter", "too_many_entities", "no_matching_race"):
            parts.append(f"I can't use that as asked ({issue.detail.replace('_', ' ')}). "
                         + _FIELD_QUESTIONS.get(issue.field, ""))
            continue
        parts.append(_FIELD_QUESTIONS.get(issue.field, f"Please specify the {issue.field}."))
    return " ".join(dict.fromkeys(p.strip() for p in parts if p.strip()))


def _request_id(original: str, message: str, intent, fields) -> str:
    payload = json.dumps([original, message, str(intent), list(fields)], ensure_ascii=False)
    return "clar-" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _strip_unresolved(entities: ResolvedEntities | None) -> ResolvedEntities:
    return replace(entities, unresolved=()) if entities is not None else ResolvedEntities()


class InputUnderstanding:
    def __init__(self, index: CatalogIndex | None, classifier: Classifier):
        self.index = index
        self.classifier = classifier

    @staticmethod
    def _statistical_intent(intent, analysis, base=None, base_intent=None, forced=None, base_statistics=()):
        """Select subject type using evidence, never the model's popularity choice."""
        stats = {L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS, L.CONSTRUCTOR_PERFORMANCE}
        if intent not in stats:
            return intent
        forced = forced or {}
        kind = analysis.subject_kind
        if "constructor" in forced:
            kind = "constructor"
        elif "driver" in forced:
            kind = "driver"
        if not kind:
            kinds = set().union(*(m.kinds & {"driver", "constructor"} for m in analysis.mentions))
            if kinds == {"constructor"}:
                kind = "constructor"
            elif kinds == {"driver"}:
                kind = "driver"
            elif base is not None and base_intent in stats:
                kind = "constructor" if base_intent == L.CONSTRUCTOR_PERFORMANCE else "driver"
        if kind == "constructor":
            return L.CONSTRUCTOR_PERFORMANCE
        if kind == "driver":
            at_circuit = any("location" in mention.kinds for mention in analysis.mentions)
            if at_circuit and intent == L.DRIVER_PODIUMS:
                return L.DRIVER_PODIUMS
            if re.search(r"\bpodiums?\b|\btop (?:3|three) finishes\b", analysis.message.casefold()):
                return L.DRIVER_SEASON_SUMMARY if analysis.temporal.kind == "season" else L.DRIVER_PODIUMS
            if not re.search(r"\b(?:points?|score\w*|wins?|won|victor\w*)\b", analysis.message.casefold()):
                if "podiums" in base_statistics or "podium_races" in base_statistics:
                    return base_intent if base_intent in (L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS) else L.DRIVER_PODIUMS
                if intent in (L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS):
                    return intent
                if base_intent in (L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS):
                    return base_intent
            return L.DRIVER_SEASON_SUMMARY
        return intent

    def _type_correction(self, analysis, context):
        """Recover a cross-kind name when a user says 'the constructor/driver'."""
        if not analysis.is_fragment or not analysis.subject_kind or not context or not context.entities:
            return analysis
        if any(m.kinds & {"driver", "constructor"} for m in analysis.mentions):
            return analysis
        base = context.entities
        ref = base.driver if analysis.subject_kind == "constructor" else base.constructor
        if ref is None:
            return analysis
        name = (self.index.catalog.drivers[ref.canonical_id].surname
                if analysis.subject_kind == "constructor" else ref.name)
        candidates = analyze(self.index, name).mentions
        cross = tuple(m for m in candidates if m.kinds == {"driver", "constructor"})
        return replace(analysis, mentions=analysis.mentions + cross)

    # ------------------------------------------------------------------ public
    def understand(self, message: str, *, context: ConversationContext | None = None,
                   pending: ClarificationRequest | None = None,
                   request_id: str | None = None) -> UnderstandingResult:
        if not isinstance(message, str) or not message.strip():
            raise ValueError("message must be a nonempty string")
        pending_none = "preserved" if pending is not None else "none"
        if self.index is None:
            return self._component_error(Reason.CATALOG_UNAVAILABLE, pending_none,
                                         "Entity catalog unavailable; this is not an unknown entity.")
        try:
            analysis = analyze(self.index, message)
            masked = mask_message(self.index, message)
        except CatalogUnavailable:
            return self._component_error(Reason.CATALOG_UNAVAILABLE, pending_none, "Entity catalog unavailable.")
        try:
            decision = self.classifier.classify(masked)
        except EmbeddingUnavailable as error:
            return self._component_error(Reason.MODEL_UNAVAILABLE, pending_none, str(error), masked)

        base_reason = decision.reason.split(":", 1)[0]
        if decision.status == "decided" and decision.label == L.OUT_OF_SCOPE:
            return UnderstandingResult(
                status="refused", reason=Reason(base_reason), decision=decision,
                effective_intent=L.OUT_OF_SCOPE, entities=ResolvedEntities(), masked_text=masked,
                context_mode="fresh", pending_disposition=pending_none,
                detail="Unsupported request; caller keeps existing context and pending clarification.")
        if base_reason == Reason.MIXED_REQUEST:
            return self._intent_clarification(decision, analysis, masked, message, request_id,
                                              Reason.MIXED_REQUEST, pending_none,
                                              question=("Your message mixes a supported question with an "
                                                        "unsupported one. Please ask the supported part on "
                                                        f"its own ({CAPABILITY_MENU})."))

        explicit = decision.status == "decided" and not analysis.is_fragment
        ctx_intent = context.intent if context is not None else None
        if ctx_intent == L.OUT_OF_SCOPE:
            ctx_intent = None

        if pending is None:
            analysis = self._type_correction(analysis, context)
        routed = self._statistical_intent(decision.label, analysis,
                                          context.entities if context else None, ctx_intent,
                                          base_statistics=context.semantics.statistics if context and context.semantics else ())
        if routed != decision.label:
            decision = replace(decision, label=routed, reason=f"explicit_intent:{routed}:subject_context")

        if pending is not None:
            pend_label = pending.decision.label
            reply_kinds = set().union(*(m.kinds & {"driver", "constructor"} for m in analysis.mentions))
            if analysis.subject_kind is None and reply_kinds not in ({"driver"}, {"constructor"}):
                original = analyze(self.index, pending.original_message)
                analysis = replace(analysis, subject_kind=original.subject_kind)
            routed = self._statistical_intent(decision.label, analysis, pending.entities, pend_label)
            if routed != decision.label:
                decision = replace(decision, label=routed, reason=f"explicit_intent:{routed}:pending_subject")
            from .operations_v3 import template_operation
            operation_changed = (explicit and template_operation(masked) !=
                                 template_operation(mask_message(self.index, pending.original_message)))
            if explicit and pend_label is not None and (decision.label != pend_label or "template" in pending.missing_fields or operation_changed):
                return self._resolve_and_finish(
                    decision.label, decision, analysis, masked, message, message, request_id,
                    base=context.entities if context else None,
                    reuse="followup" if ctx_intent == decision.label else ("new_intent" if ctx_intent else "none"),
                    mode="new_intent" if ctx_intent else "fresh", pending_disposition="superseded",
                    reason=Reason.EXPLICIT_INTENT)
            intent = pend_label if pend_label is not None else (decision.label if explicit else None)
            if intent is None:
                return self._intent_clarification(decision, analysis, masked, pending.original_message,
                                                  request_id, Reason(base_reason) if base_reason in Reason._value2member_map_
                                                  else Reason.NO_INTENT_EVIDENCE, "still_pending",
                                                  base=pending.entities)
            forced, carried = self._choose_from_pending(pending, analysis)
            intent = self._statistical_intent(intent, analysis, pending.entities, pend_label, forced,
                requested_semantics(intent, pending.original_message).statistics)
            # A race name without a year has no RaceRef yet. Preserve its
            # constraints until the reply supplies the missing year.
            if "season" in pending.missing_fields and not any(
                    m.kinds & {"location", "race_name"} for m in analysis.mentions):
                original = analyze(self.index, pending.original_message)
                race_mentions = tuple(m for m in original.mentions
                                      if m.kinds & {"location", "race_name"})
                analysis = replace(analysis, mentions=tuple(analysis.mentions) + race_mentions)
            effective = IntentDecision(classifier_id=decision.classifier_id,
                                       classifier_version=decision.classifier_version, status="decided",
                                       label=intent, reason=f"{Reason.PENDING_COMPLETION}:{pending.request_id}")
            return self._resolve_and_finish(
                intent, effective, analysis, masked, pending.original_message + " " + message, message,
                request_id, base=_strip_unresolved(pending.entities), reuse="followup", mode="pending_reply",
                pending_disposition="completed", reason=Reason.PENDING_COMPLETION, forced=forced,
                carried=carried, raw_decision=decision)

        if explicit:
            reuse = "followup" if ctx_intent == decision.label else ("new_intent" if ctx_intent else "none")
            return self._resolve_and_finish(
                decision.label, decision, analysis, masked, message, message, request_id,
                base=context.entities if context else None, reuse=reuse,
                mode="followup" if reuse == "followup" else ("new_intent" if ctx_intent else "fresh"),
                pending_disposition="none", reason=Reason.EXPLICIT_INTENT)

        if analysis.is_fragment and ctx_intent is not None:
            intent = self._statistical_intent(ctx_intent, analysis, context.entities, ctx_intent,
                base_statistics=context.semantics.statistics if context.semantics else ())
            effective = IntentDecision(classifier_id=decision.classifier_id,
                                       classifier_version=decision.classifier_version, status="decided",
                                       label=intent, reason=f"{Reason.CONTEXT_FOLLOWUP}:{intent}")
            return self._resolve_and_finish(
                intent, effective, analysis, masked, message, message, request_id,
                base=context.entities, reuse="followup", mode="followup", pending_disposition="none",
                reason=Reason.CONTEXT_FOLLOWUP, raw_decision=decision,
                inherited_semantics=(RequestedSemantics(statistics=("podiums",))
                    if ctx_intent == L.DRIVER_PODIUMS and intent == L.CONSTRUCTOR_PERFORMANCE
                    else context.semantics))

        reason = Reason(base_reason) if base_reason in Reason._value2member_map_ else Reason.UNCERTAIN_CLASSIFICATION
        if decision.status == "decided" and analysis.is_fragment:
            reason = Reason.NO_INTENT_EVIDENCE  # names/years only: never guess an intent without context
        return self._intent_clarification(decision, analysis, masked, message, request_id, reason, "none")

    # ----------------------------------------------------------------- helpers
    def _component_error(self, reason, pending_disposition, detail, masked=None):
        return UnderstandingResult(status="component_error", reason=reason, decision=None,
                                   effective_intent=None, entities=ResolvedEntities(), masked_text=masked,
                                   context_mode="fresh", pending_disposition=pending_disposition,
                                   detail=detail)

    def _generic_entities(self, analysis: MessageAnalysis, base: ResolvedEntities | None) -> ResolvedEntities:
        """Keep unambiguous mentions when the intent itself is unclear, for later resumption."""
        values = {} if base is None else {k: getattr(base, k) for k in
                                          ("driver", "constructor", "circuit", "race", "scope")}
        unresolved = list(base.unresolved) if base else []
        for m in analysis.mentions:
            if m.kinds == {"driver"} and len(m.ids("driver")) == 1:
                values["driver"] = driver_ref(self.index, m.ids("driver")[0])
            elif m.kinds == {"constructor"} and len(m.ids("constructor")) == 1:
                values["constructor"] = constructor_ref(self.index, m.ids("constructor")[0])
            elif m.kinds == {"location"} and len(m.ids("location")) == 1:
                values["circuit"] = circuit_ref(self.index, m.ids("location")[0])
            elif m.kinds == {"driver", "constructor"}:
                unresolved.append(UnresolvedEntity(
                    mention=m.text, slots=("driver", "constructor"), reason="ambiguous",
                    candidates=tuple(driver_ref(self.index, i) for i in m.ids("driver"))
                    + tuple(constructor_ref(self.index, i) for i in m.ids("constructor"))))
        from f1_assistant.contracts import TimeScope
        if analysis.temporal.kind == "season":
            values["scope"] = TimeScope(kind="season", source="message", season=analysis.temporal.season)
        return ResolvedEntities(**{k: v for k, v in values.items() if v is not None}, unresolved=tuple(unresolved))

    def _intent_clarification(self, decision, analysis, masked, original, request_id, reason,
                              pending_disposition, question=None, base=None):
        entities = self._generic_entities(analysis, base)
        effective = IntentDecision(classifier_id=decision.classifier_id,
                                   classifier_version=decision.classifier_version, status="clarification",
                                   label=None, reason=decision.reason, scores=decision.scores,
                                   margin=decision.margin)
        request = ClarificationRequest(
            request_id=request_id or _request_id(original, analysis.message, None, ("intent",)),
            original_message=original, question=question or _FIELD_QUESTIONS["intent"],
            decision=effective, entities=entities, missing_fields=("intent",))
        return UnderstandingResult(status="clarification", reason=reason, decision=decision,
                                   effective_intent=None, entities=entities, masked_text=masked,
                                   context_mode="fresh", pending_disposition=pending_disposition,
                                   clarification=request, issues=(Issue("missing_entity", "intent", str(reason)),))

    def _choose_from_pending(self, pending: ClarificationRequest, analysis: MessageAnalysis):
        """Map a reply onto the pending candidates. Returns (forced slots, still-unresolved)."""
        forced, carried = {}, []
        tokens = set(analysis.tokens)
        names, circuits, mention_ids = set(), set(), {"driver": set(), "constructor": set()}
        for m in analysis.mentions:
            names.update(m.ids("race_name"))
            circuits.update(m.ids("location"))
            mention_ids["driver"].update(m.ids("driver"))
            mention_ids["constructor"].update(m.ids("constructor"))
        base = pending.entities
        for u in pending.entities.unresolved:
            chosen = None
            if analysis.subject_kind and not analysis.mentions and analysis.subject_kind not in u.slots \
                    and set(u.slots) <= {"driver", "constructor"}:
                # A correction can reverse an earlier type choice. Recover the
                # original name's candidates, rather than keeping a stale list.
                original = analyze(self.index, pending.original_message)
                ids = {i for m in original.mentions if m.text == u.mention
                       for i in m.ids(analysis.subject_kind)}
                ref = constructor_ref if analysis.subject_kind == "constructor" else driver_ref
                candidates = tuple(ref(self.index, i) for i in sorted(ids))
                if len(candidates) == 1:
                    forced[analysis.subject_kind] = candidates[0]
                elif candidates:
                    carried.append(replace(u, slots=(analysis.subject_kind,), candidates=candidates))
                continue
            if u.slots == ("driver_a", "driver_b") and len(u.candidates) == 1:
                newcomer = replace(u.candidates[0], source="message")
                target = None
                for slot in ("driver_a", "driver_b"):
                    ref = getattr(base, slot)
                    if ref is not None and ref.canonical_id in mention_ids["driver"]:
                        target = slot
                if target is None and analysis.ordinal in (0, 1):
                    target = ("driver_a", "driver_b")[analysis.ordinal]
                if target is not None:
                    forced[target] = newcomer
                    other = "driver_b" if target == "driver_a" else "driver_a"
                    if getattr(base, other) is not None:
                        forced[other] = replace(getattr(base, other), source="cache")
                else:
                    carried.append(u)
                continue
            matches = []
            for c in u.candidates:
                kind = self._kind_of(c)
                if set(u.slots) == {"driver", "constructor"} and analysis.subject_kind and kind != analysis.subject_kind:
                    continue
                if set(u.slots) == {"driver", "constructor"} and analysis.subject_kind and not analysis.mentions:
                    matches.append(c)
                    continue
                if kind == "race":
                    race = self.index.catalog.races[c.canonical_id]
                    if (names and normalize_text(race.name) in names) or (circuits and race.circuit_id in circuits):
                        matches.append(c)
                elif kind == "driver" and (
                        c.canonical_id in mention_ids["driver"]
                        or normalize_text(self.index.catalog.drivers[c.canonical_id].forename) in tokens):
                    matches.append(c)
                elif kind == "constructor" and c.canonical_id in mention_ids["constructor"]:
                    matches.append(c)
                elif kind == "circuit" and c.canonical_id in circuits:
                    matches.append(c)
            if len(matches) != 1 and analysis.ordinal is not None and analysis.ordinal < len(u.candidates):
                matches = [u.candidates[analysis.ordinal]]
            if len(matches) == 1:
                chosen = replace(matches[0], source="message")
                kind = self._kind_of(chosen)
                if kind == "race":
                    forced["race"] = chosen
                    cid = self.index.catalog.races[chosen.canonical_id].circuit_id
                    forced["circuit"] = circuit_ref(self.index, cid)
                elif kind == "constructor":
                    forced["constructor"] = chosen
                elif kind == "driver":
                    forced[next(s for s in u.slots if s != "constructor")] = chosen
                elif kind == "circuit":
                    forced["circuit"] = chosen
            else:
                if analysis.subject_kind and set(u.slots) == {"driver", "constructor"} and len(matches) > 1:
                    carried.append(replace(u, slots=(analysis.subject_kind,), candidates=tuple(matches)))
                else:
                    carried.append(u)
        return forced, tuple(carried)

    def _kind_of(self, ref) -> str | None:
        """Candidate kind from the catalog (driver and constructor IDs overlap numerically)."""
        if hasattr(ref, "race_date"):
            return "race"
        driver = self.index.catalog.drivers.get(ref.canonical_id)
        if driver is not None and driver.name == ref.name:
            return "driver"
        team = self.index.catalog.constructors.get(ref.canonical_id)
        if team is not None and team.name == ref.name:
            return "constructor"
        circuit = self.index.catalog.circuits.get(ref.canonical_id)
        if circuit is not None and circuit.name == ref.name:
            return "circuit"
        return None

    def _resolve_and_finish(self, intent, decision, analysis, masked, semantics_text, message, request_id, *,
                            base, reuse, mode, pending_disposition, reason, forced=None, carried=(),
                            raw_decision=None, inherited_semantics=None):
        from .operations_v3 import missing_template, template_operation
        operation_id = template_operation(mask_message(self.index, semantics_text))
        if inherited_semantics is not None:
            operation_id = operation_id or getattr(inherited_semantics, 'operation', None)
        missing = missing_template(intent, mask_message(self.index, semantics_text))
        if missing:
            entities = self._generic_entities(analysis, base)
            request = ClarificationRequest(
                request_id=request_id or _request_id(message, message, intent, ("template",)),
                original_message=semantics_text, decision=decision, entities=entities,
                missing_fields=("template",),
                question=(f"That question is in domain, but the {missing} retrieval template is not "
                          "implemented yet. Please rephrase with another statistic."))
            return UnderstandingResult(status="clarification", reason=Reason.TEMPLATE_UNAVAILABLE,
                decision=raw_decision or decision, effective_intent=intent, entities=entities,
                masked_text=masked, context_mode=mode, pending_disposition=pending_disposition,
                clarification=request, detail=f"missing_template:{missing}")
        # A pending two-season question may supply its second year in the reply.
        if operation_id == 'season_team_changes' and len(set(analysis.temporal.years)) < 2:
            from f1_assistant.entities.temporal import extract_temporal
            analysis = replace(analysis, temporal=extract_temporal(semantics_text))
        resolution: Resolution = resolve(self.index, intent, analysis, base=base, reuse=reuse, forced=forced,
                                         operation_id=operation_id)
        entities, issues = resolution.entities, list(resolution.issues)
        for u in carried:  # unanswered pending ambiguity stays an ambiguity, not "missing"
            if not any(getattr(entities, slot, None) is not None for slot in u.slots):
                entities = replace(entities, unresolved=entities.unresolved + (u,))
                issues = [i for i in issues if not (i.code == "missing_entity" and i.field in u.slots)]
                code = "ambiguous_slot" if u.slots == ("driver_a", "driver_b") else "ambiguous_identity"
                issues.append(Issue(code, u.slots[0], "pending choice not answered"))
        semantics = inherited_semantics or requested_semantics(intent, semantics_text, operation_id=operation_id)
        common = dict(decision=raw_decision or decision, effective_intent=intent, entities=entities,
                      masked_text=masked, context_mode=mode, semantics=semantics,
                      slot_provenance=resolution.slot_provenance, scope_note=resolution.scope_note,
                      scope_defaulted=resolution.scope_defaulted)

        if intent == L.PODIUM_PREDICTION:
            handoff = PredictionHandoff(driver=entities.driver, race=entities.race,
                                        constructor=entities.constructor, features=analysis.features,
                                        unresolved=entities.unresolved)
            return UnderstandingResult(status="prediction_handoff", reason=reason, prediction=handoff,
                                       pending_disposition="completed" if mode == "pending_reply" else pending_disposition,
                                       issues=tuple(issues), **common)
        if issues:
            return self._entity_clarification(intent, decision, issues, entities, semantics_text,
                                              analysis, request_id, common, mode, pending_disposition)
        try:
            template_id, params = bound_parameters(intent, entities, semantics)
        except (ValueError, AttributeError, KeyError) as error:
            issue = Issue("missing_entity", "intent", f"invalid parameters: {error}")
            common_err = dict(common)
            return UnderstandingResult(status="clarification", reason=Reason.INVALID_PARAMETERS,
                                       clarification=ClarificationRequest(
                                           request_id=request_id or _request_id(message, message, intent, ("parameters",)),
                                           original_message=message,
                                           question="That combination can't be answered as asked; please rephrase "
                                                    "with distinct, specific drivers/teams and one valid period.",
                                           decision=decision, entities=entities, missing_fields=("parameters",)),
                                       pending_disposition="still_pending" if mode == "pending_reply" else "none",
                                       issues=(issue,), **common_err)
        return UnderstandingResult(status="ready", reason=reason, template_id=template_id, parameters=params,
                                   pending_disposition=pending_disposition, issues=(), **common)

    def _entity_clarification(self, intent, decision, issues, entities, message, analysis, request_id,
                              common, mode, pending_disposition):
        issues = tuple(issues)
        fields = tuple(dict.fromkeys(i.field for i in issues))
        ordered = sorted(issues, key=lambda i: _ISSUE_ORDER.index(i.code))
        reason = _ISSUE_REASON[ordered[0].code]
        effective = decision if decision.label == intent and decision.status == "decided" else IntentDecision(
            classifier_id=decision.classifier_id, classifier_version=decision.classifier_version,
            status="decided", label=intent, reason=decision.reason)
        # For a pending reply, ``message`` is original request + reply so semantics carry forward.
        request = ClarificationRequest(
            request_id=request_id or _request_id(message, analysis.message, intent, fields),
            original_message=message, question=clarification_question(issues, entities, self.index,
                                                                      intent, analysis.subject_kind),
            decision=effective, entities=entities, missing_fields=fields)
        disposition = "still_pending" if mode == "pending_reply" else pending_disposition
        return UnderstandingResult(status="clarification", reason=reason, clarification=request,
                                   pending_disposition=disposition, issues=issues, **common)
