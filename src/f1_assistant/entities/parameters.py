"""Resolved entities + requested semantics -> validated template parameters.

``bind_template`` from the retrieval registry is the final authority; this module
only maps canonical IDs and typed years and never passes user text.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from f1_assistant.contracts import IntentLabel as L, ResolvedEntities
from f1_assistant.retrieval.templates import bind_template
from .normalization import normalize_text

_WINS = re.compile(r"\b(wins?|won|victor(?:y|ies)|winning)\b")
_POINTS = re.compile(r"\b(points?|scored?|scoring)\b")
_MAX = re.compile(r"\b(most|biggest|largest|greatest|best|top|fastest|quickest|shortest|max(?:imum)?|record)\b")
_MIN = re.compile(r"\b(least|fewest|lowest|smallest|worst|slowest|longest|min(?:imum)?|lost (?:the )?most)\b")
_FIRST = re.compile(r"\b(won|win|winner|victor|first place|p1|1st)\b")
_SECOND = re.compile(r"\b(second|p2|2nd|runner up)\b")
_THIRD = re.compile(r"\b(third|p3|3rd)\b")


@dataclass(frozen=True)
class RequestedSemantics:
    """Answer-layer requirements that template parameters cannot express."""
    statistics: tuple[str, ...] = ()          # requested performance measures
    extreme_only: bool | None = None           # gains / pit stops
    extremum: str | None = None                # "maximum" | "minimum" | None (list)
    finish_positions: tuple[int, ...] = ()     # race_podium subset (e.g. winner)


def requested_semantics(intent: L, message: str) -> RequestedSemantics:
    text = normalize_text(message)
    if intent == L.DRIVER_PODIUMS and _WINS.search(text) and not re.search(r"\bpodiums?\b", text):
        return RequestedSemantics(statistics=("wins",))
    if intent in (L.DRIVER_SEASON_SUMMARY, L.CONSTRUCTOR_PERFORMANCE):
        stats = tuple(name for name, pat in (("points", _POINTS), ("wins", _WINS)) if pat.search(text))
        if intent == L.DRIVER_SEASON_SUMMARY:
            if re.search(r"\bpodiums?\b|\btop (?:3|three)\b", text):
                stats += ("podiums",)
            if re.search(r"\bentr\w*\b|\bhow many (?:races|gps|grand prix)\b", text) and not _WINS.search(text):
                stats += ("entries",)
        if intent == L.CONSTRUCTOR_PERFORMANCE and re.search(r"\b(?:podiums?|top (?:3|three))\b", text):
            stats += ("podium_races" if re.search(r"\bpodium races\b|\braces with (?:a |at least one )?podium\b", text)
                      else "podiums",)
        return RequestedSemantics(statistics=stats or ("points", "wins"))
    if intent in (L.GRID_FINISH_GAINS, L.FASTEST_PIT_STOPS):
        if intent == L.GRID_FINISH_GAINS and _MIN.search(text):
            # The template ranks only the maximum gain; a minimum needs the full list.
            return RequestedSemantics(extreme_only=False, extremum="minimum")
        if intent == L.FASTEST_PIT_STOPS and re.search(r"\b(slowest|longest)\b", text):
            return RequestedSemantics(extreme_only=False, extremum="maximum")
        if _MAX.search(text):
            return RequestedSemantics(extreme_only=True, extremum=(
                "minimum" if intent == L.FASTEST_PIT_STOPS else "maximum"))
        return RequestedSemantics(extreme_only=False, extremum=None)
    if intent == L.RACE_PODIUM:
        positions = tuple(p for p, pat in ((1, _FIRST), (2, _SECOND), (3, _THIRD)) if pat.search(text))
        return RequestedSemantics(finish_positions=positions)
    return RequestedSemantics()


def _bounds(scope):
    if scope is None or scope.kind == "career":
        return None, None
    if scope.kind == "season":
        return scope.season, scope.season
    if scope.kind == "year_range":
        return scope.start_year, scope.end_year
    raise ValueError("Unsupported scope kind for this template")


def template_parameters(intent: L, entities: ResolvedEntities,
                        semantics: RequestedSemantics) -> dict:
    """Build raw parameters; raises KeyError/ValueError when slots are incomplete."""
    e = entities
    # Historical captures retain their original fixed template and parameters.
    if intent == "constructor_season_points":
        return {"constructor_id": e.constructor.canonical_id, "season": e.scope.season}
    if intent in (L.DRIVER_SEASON_SUMMARY, "driver_statistics"):
        if intent != "driver_statistics" and e.scope.kind == "season" and e.circuit is None:
            return {"driver_id": e.driver.canonical_id, "season": e.scope.season}
        start, end = _bounds(e.scope)
        return {"driver_id": e.driver.canonical_id, "start_year": start, "end_year": end,
                "circuit_id": e.circuit.canonical_id if e.circuit else None}
    if intent == L.DRIVER_PODIUMS:
        start, end = _bounds(e.scope)
        params = {"driver_id": e.driver.canonical_id}
        if start is not None:
            params.update(start_year=start, end_year=end)
        return params
    if intent == L.CONSTRUCTOR_PERFORMANCE:
        start, end = _bounds(e.scope)
        return {"constructor_id": e.constructor.canonical_id, "start_year": start, "end_year": end,
                "circuit_id": e.circuit.canonical_id if e.circuit else None}
    if intent == L.TEAMMATE_HEAD_TO_HEAD:
        params = {"driver_a_id": e.driver_a.canonical_id, "driver_b_id": e.driver_b.canonical_id}
        if e.constructor is not None:
            params["constructor_id"] = e.constructor.canonical_id
        start, end = _bounds(e.scope)
        if start is not None:
            params.update(start_year=start, end_year=end)
        return params
    if intent == L.RACE_PODIUM:
        return {"race_id": e.race.canonical_id}
    if intent in (L.GRID_FINISH_GAINS, L.FASTEST_PIT_STOPS):
        params = {"race_id": e.race.canonical_id, "extreme_only": bool(semantics.extreme_only)}
        if e.driver is not None:
            params["driver_id"] = e.driver.canonical_id
        return params
    if intent == L.SEASON_DRIVERS:
        return {"season": e.scope.season}
    raise ValueError(f"{intent} has no graph template")


def bound_parameters(intent: L, entities: ResolvedEntities, semantics: RequestedSemantics):
    """Return (template_id, bound parameters) validated by ``bind_template``."""
    if intent == L.DRIVER_SEASON_SUMMARY and "podiums" in semantics.statistics:
        # Existing range-capable podium template already answers season totals.
        params = template_parameters(L.DRIVER_PODIUMS, entities, semantics)
        _, bound = bind_template("driver_podiums", **params)
        return "driver_podiums", bound
    if intent == L.DRIVER_PODIUMS and "wins" in semantics.statistics and entities.circuit is not None:
        params = template_parameters(L.DRIVER_SEASON_SUMMARY, entities, semantics)
        _, bound = bind_template("driver_statistics", **params)
        return "driver_statistics", bound
    params = template_parameters(intent, entities, semantics)
    template_id = str(intent)
    if intent == L.DRIVER_SEASON_SUMMARY and "season" not in params:
        template_id = "driver_statistics"
    _, bound = bind_template(template_id, **params)
    return template_id, bound
