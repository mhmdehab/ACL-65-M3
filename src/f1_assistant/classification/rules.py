"""Versioned keyword/pattern rule classifier over delexicalized text.

Input is ``mask_message`` output: normalized tokens with entity placeholders
(``{driver}``, ``{team}``, ``{driver_or_team}``, ``{circuit}``, ``{race}``,
``{year}``). Patterns use whole-word boundaries.

Decision procedure (documented in docs/stage4.md):
1. Shared capability guard: unsupported -> ``out_of_scope``; mixed -> clarification.
2. Evaluate every label's patterns independently.
3. Prediction cues subsume all graph labels (prediction requests naturally
   mention podiums, grid slots and points as features).
4. ``season_drivers`` is the bare-participation intent: it is withdrawn when an
   operation word (podium, points, wins, gains, pit stops, head-to-head) matched
   another label.
5. Exactly one remaining label -> decided. None -> clarification
   (``no_intent_evidence``). Several -> clarification (``rule_conflict``); never
   first-match.
"""
from __future__ import annotations

import re

from f1_assistant.contracts import IntentDecision, IntentLabel as L, IntentScore
from .capabilities import GUARD_VERSION, capability_guard

RULES_VERSION = "rules-v3"

_TEAM_CONTEXT = r"(?:\{team\}|\bteams?\b|\bconstructors?\b|\bmanufacturers?\b|\boutfits?\b|\bsquads?\b)"
_DRIVER_CONTEXT = r"(?:\{driver\}|\bdrivers?\b|\bhe\b|\bshe\b|\bhis\b|\bher\b)"

PATTERNS: dict[L, tuple[str, ...]] = {
    L.PODIUM_PREDICTION: (
        r"\bpredict\w*\b", r"\bprobabilit\w*\b", r"\bchances?\b", r"\blikelihood\b", r"\bhow likely\b",
        r"\bodds of\b", r"\bforecast\b", r"\bhypothetical\b", r"\bscenario\b",
        r"\b(?:will|would|could)\s+(?:\{driver\}|he|she)\b(?:\s+\S+){0,6}\s+(?:podium|top (?:3|three))\b",
        r"\bif (?:\{driver\}|he|she) (?:starts?|started|qualif\w*|lines? up)\b",
    ),
    L.TEAMMATE_HEAD_TO_HEAD: (
        r"\bteam ?mates?\b", r"\bhead to head\b", r"\bh2h\b", r"\bversus\b", r"\bvs\b",
        r"\bfinish(?:ed|es)? ahead\b", r"\bahead of\b", r"\bbeat\w*\b", r"\boutscor\w*\b", r"\boutperform\w*\b",
        r"\bout ?finish\w*\b", r"\bcompar\w*\b",
        r"\{driver\} (?:or|and) \{driver\}(?:\s+\S+){0,6}\s+more (?:often|times|races)\b",
        r"\bmore often\b(?:\s+\S+){0,6}\s+\{driver\} (?:or|and) \{driver\}",
    ),
    L.RACE_PODIUM: (
        r"\b(?:who|which drivers?|list|name|show|give)\b(?:\s+\S+){0,6}\s+(?:on the )?(?:podium|top (?:3|three))\b(?!s)",
        r"\bpodium (?:finishers|places|positions|result|results|line ?up|order|sitters)\b",
        r"\bwho won\b", r"\bwinners? of\b", r"\bwho (?:finished|came|placed|was) (?:first|second|third|1st|2nd|3rd|on the podium)\b",
        r"\btop (?:3|three) (?:finishers|at|in)\b", r"\b(?:won|win) the \{race\}", r"\bpodium (?:at|in) (?:the )?(?:\{race\}|\{circuit\})",
        r"\b(?:\{race\}|\{circuit\})(?:\s+\S+){0,3}\s+podium\b(?!s)",
    ),
    L.DRIVER_PODIUMS: (
        r"\bpodiums\b", r"\bpodium (?:finishes|count|tally|total|appearances|visits)\b",
        r"\b(?:how many times|how often)\b(?:\s+\S+){0,6}\s+(?:on the )?podium\b",
        r"\b(?:how many|number of|count)\b(?:\s+\S+){0,3}\s+podium\b",
        r"\btop (?:3|three) finishes\b",
    ),
    L.CONSTRUCTOR_PERFORMANCE: (
        r"\bpoints\b(?:\s+\S+){0,8}" + _TEAM_CONTEXT, _TEAM_CONTEXT + r"(?:\s+\S+){0,8}\s+points\b",
        r"\b(?:wins|victor(?:y|ies)|podiums?)\b(?:\s+\S+){0,8}" + _TEAM_CONTEXT,
        _TEAM_CONTEXT + r"(?:\s+\S+){0,8}\s+(?:wins|victor(?:y|ies)|podiums?)\b",
        _TEAM_CONTEXT + r"(?:\s+\S+){0,6}\s+(?:score|scored|earn|earned|collect\w*|tally|haul|total)\b",
    ),
    L.DRIVER_SEASON_SUMMARY: (
        r"\bpoints\b", r"\bwins\b", r"\bvictor(?:y|ies)\b", r"\bwinning races\b",
        r"\bhow many (?:races|grands? prix|gps|times|grand prix)\b(?:\s+\S+){0,4}\s+(?:win|won)\b",
        r"\b(?:win|won) (?:how many|any)\b", r"\bseason (?:summary|record|stats|statistics|tally)\b",
    ),
    L.GRID_FINISH_GAINS: (
        r"\bgain\w*\b", r"\bplaces? (?:gained|made|lost|made up)\b", r"\bmade up\b", r"\bclimb\w*\b",
        r"\bmoved up\b", r"\bpositions? (?:gained|made up|lost|improved)\b", r"\bmost (?:places|positions)\b",
        r"\bgrid (?:to|vs|versus) (?:finish|flag)\b", r"\blost (?:the )?most\b", r"\bfrom the back\b",
        r"\bstart(?:ed|ing)? (?:position|slot|spot)s?\b(?:\s+\S+){0,6}\s+finish\w*\b",
        r"\bgrid (?:slot|spot|position)s?\b(?:\s+\S+){0,6}\s+(?:finish\w*|classif\w*)\b",
        r"\bfinish\w*\b(?:\s+\S+){0,6}\s+(?:compared|relative) to (?:the|their|his|her) (?:grid|start)\w*\b",
    ),
    L.FASTEST_PIT_STOPS: (
        r"\bpit ?stops?\b", r"\bpitstops?\b", r"\bstops? (?:durations?|times?|lengths?)\b",
        r"\bpit (?:work|crew|duration|times?|visits?)\b", r"\bin the pits\b", r"\bpitted\b", r"\bpit lane times?\b",
    ),
    L.SEASON_DRIVERS: (
        r"\bdrivers\b(?:\s+\S+){0,6}\s+(?:entries|participations|starts)\s+(?:in|during|for)\s+(?:the )?\{year\}",
        r"\b(?:which|what|list|all|name|show|who were the|how many|every)\b(?:\s+\S+){0,2}\s+drivers\b(?:\s+\S+){0,5}\s+(?:raced|race|racing|participated|competed|took part|entered|drove|started|were on the grid|in \{year\}|during \{year\}|of \{year\})",
        r"\bdrivers (?:in|of|from|during) (?:the )?\{year\}", r"\bentry list\b", r"\bwho (?:raced|competed|participated|drove) in \{year\}",
        r"\{year\} (?:drivers|grid|entry list|field|line ?up)\b", r"\bon the grid (?:in|during) \{year\}",
        r"\bfield of drivers\b", r"\bdriver line ?up\b",
    ),
}
_COMPILED = {label: tuple(re.compile(p) for p in pats) for label, pats in PATTERNS.items()}
_OPERATION_LABELS = frozenset({L.RACE_PODIUM, L.DRIVER_PODIUMS, L.CONSTRUCTOR_PERFORMANCE,
                               L.DRIVER_SEASON_SUMMARY, L.GRID_FINISH_GAINS, L.FASTEST_PIT_STOPS,
                               L.TEAMMATE_HEAD_TO_HEAD})
_TEAM_RE = re.compile(_TEAM_CONTEXT)
_DRIVER_RE = re.compile(_DRIVER_CONTEXT)


class RuleClassifier:
    classifier_id = "rules"
    version = f"{RULES_VERSION}+{GUARD_VERSION}"

    def matches(self, masked_text: str) -> dict[L, tuple[int, ...]]:
        found = {}
        for label, patterns in _COMPILED.items():
            hits = tuple(i for i, p in enumerate(patterns) if p.search(masked_text))
            if hits:
                found[label] = hits
        # The metric and subject type must agree. Cross-kind names keep a
        # provisional statistical family; the resolver MUST clarify identity.
        team, driver = bool(_TEAM_RE.search(masked_text)), bool(_DRIVER_RE.search(masked_text))
        statistics = {L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS}
        if team and not driver and statistics & found.keys():
            found[L.CONSTRUCTOR_PERFORMANCE] = found.get(L.CONSTRUCTOR_PERFORMANCE, (-1,))
            for label in statistics:
                found.pop(label, None)
        elif driver and not team:
            found.pop(L.CONSTRUCTOR_PERFORMANCE, None)
        return found

    def classify(self, masked_text: str) -> IntentDecision:
        verdict = capability_guard(masked_text)
        if verdict.status == "unsupported":
            return IntentDecision(classifier_id=self.classifier_id, classifier_version=self.version,
                                  status="decided", label=L.OUT_OF_SCOPE,
                                  reason=f"{verdict.reason}:{','.join(verdict.categories)}")
        if verdict.status == "mixed":
            return IntentDecision(classifier_id=self.classifier_id, classifier_version=self.version,
                                  status="clarification", label=None,
                                  reason=f"{verdict.reason}:{','.join(verdict.categories)}")
        from .operations_v3 import operation
        specific = operation(masked_text)
        if specific is not None:
            return IntentDecision(classifier_id=self.classifier_id, classifier_version=self.version,
                                  status="decided", label=specific.label,
                                  reason=f"explicit_intent:{specific.label}:subquestion={specific.subquestion}")
        found = self.matches(masked_text)
        if L.PODIUM_PREDICTION in found:
            found = {L.PODIUM_PREDICTION: found[L.PODIUM_PREDICTION]}
        if L.SEASON_DRIVERS in found and _OPERATION_LABELS & set(found):
            found.pop(L.SEASON_DRIVERS)
        scores = tuple(IntentScore(label=label, score=float(len(hits)))
                       for label, hits in sorted(found.items()))
        if len(found) == 1:
            label = next(iter(found))
            return IntentDecision(classifier_id=self.classifier_id, classifier_version=self.version,
                                  status="decided", label=label, scores=scores,
                                  reason=f"explicit_intent:{label}:patterns={list(found[label])}")
        if not found:
            return IntentDecision(classifier_id=self.classifier_id, classifier_version=self.version,
                                  status="clarification", label=None, reason="no_intent_evidence")
        return IntentDecision(classifier_id=self.classifier_id, classifier_version=self.version,
                              status="clarification", label=None, scores=scores,
                              reason="rule_conflict:" + ",".join(sorted(found)))
