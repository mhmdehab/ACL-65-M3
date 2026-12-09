"""Canonical entity/scope resolution for a known intent, with explicit context.

Pure functions over an immutable ``CatalogIndex``. The caller supplies any prior
entities (``base``) and receives a new ``ResolvedEntities``; nothing supplied by
the caller is mutated. Ambiguity and missing inputs are returned as
``UnresolvedEntity`` records plus machine-readable ``Issue`` codes.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Literal

from f1_assistant.contracts import (
    EntityRef, IntentLabel as L, RaceRef, ResolvedEntities, TimeScope, UnresolvedEntity,
)
from .analysis import MessageAnalysis
from .index import CatalogIndex, Mention
from .normalization import normalize_text
from .temporal import close_open_range

SEASON_INTENTS = frozenset({L.SEASON_DRIVERS})
RANGE_INTENTS = frozenset({L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS, L.TEAMMATE_HEAD_TO_HEAD,
                           L.CONSTRUCTOR_PERFORMANCE})
RACE_INTENTS = frozenset({L.RACE_PODIUM, L.GRID_FINISH_GAINS, L.FASTEST_PIT_STOPS})
SINGLE_DRIVER_INTENTS = frozenset({L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS,
                                   L.GRID_FINISH_GAINS, L.FASTEST_PIT_STOPS, L.PODIUM_PREDICTION})

# Slots each intent may use; "required" drives clarification.
REQUIRED = {
    L.DRIVER_SEASON_SUMMARY: ("driver",),
    L.DRIVER_PODIUMS: ("driver",),
    L.CONSTRUCTOR_PERFORMANCE: ("constructor",),
    L.TEAMMATE_HEAD_TO_HEAD: ("driver_a", "driver_b"),
    L.RACE_PODIUM: ("race",),
    L.GRID_FINISH_GAINS: ("race",),
    L.FASTEST_PIT_STOPS: ("race",),
    L.SEASON_DRIVERS: ("season",),
    L.PODIUM_PREDICTION: (),
    L.OUT_OF_SCOPE: (),
}
ACCEPTS = {
    L.DRIVER_SEASON_SUMMARY: {"driver", "scope", "circuit"},
    L.DRIVER_PODIUMS: {"driver", "scope", "circuit"},
    L.CONSTRUCTOR_PERFORMANCE: {"constructor", "scope", "circuit"},
    L.TEAMMATE_HEAD_TO_HEAD: {"driver_a", "driver_b", "constructor", "scope"},
    L.RACE_PODIUM: {"race", "circuit"},
    L.GRID_FINISH_GAINS: {"race", "circuit", "driver"},
    L.FASTEST_PIT_STOPS: {"race", "circuit", "driver"},
    L.SEASON_DRIVERS: {"scope"},
    L.PODIUM_PREDICTION: {"driver", "race", "circuit", "constructor"},
    L.OUT_OF_SCOPE: set(),
}

# Cached slots an *explicit new* intent may reuse (section D compatibility table).
# Optional filters (constructor in head-to-head, driver in race lists) and the
# optional scope of podium/head-to-head intents are never inherited implicitly;
# "that year" or a pronoun is required for those.
COMPATIBLE_CACHE = {
    "driver": frozenset({L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS, L.PODIUM_PREDICTION}),
    "constructor": frozenset({L.CONSTRUCTOR_PERFORMANCE, L.PODIUM_PREDICTION}),
    "driver_a": frozenset({L.TEAMMATE_HEAD_TO_HEAD}),
    "driver_b": frozenset({L.TEAMMATE_HEAD_TO_HEAD}),
    "race": frozenset({L.RACE_PODIUM, L.GRID_FINISH_GAINS, L.FASTEST_PIT_STOPS, L.PODIUM_PREDICTION}),
    "circuit": frozenset({L.RACE_PODIUM, L.GRID_FINISH_GAINS, L.FASTEST_PIT_STOPS, L.PODIUM_PREDICTION,
                           L.CONSTRUCTOR_PERFORMANCE}),
    "season": frozenset(SEASON_INTENTS | RACE_INTENTS),
}

IssueCode = Literal[
    "missing_entity", "ambiguous_identity", "ambiguous_slot", "unknown_entity",
    "conflicting_scope", "unsupported_scope", "unsupported_filter", "too_many_entities",
    "no_matching_race", "missing_scope",
]


@dataclass(frozen=True)
class Issue:
    code: IssueCode
    field: str
    detail: str = ""


@dataclass(frozen=True)
class Resolution:
    entities: ResolvedEntities
    issues: tuple[Issue, ...]
    slot_provenance: dict[str, str]
    scope_note: str | None = None
    scope_defaulted: bool = False

    @property
    def missing_fields(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(issue.field for issue in self.issues))


# ------------------------------------------------------------------ helpers
def driver_ref(index: CatalogIndex, driver_id: int, source="message") -> EntityRef:
    return EntityRef(canonical_id=driver_id, name=index.catalog.drivers[driver_id].name, source=source)


def constructor_ref(index, cid, source="message") -> EntityRef:
    return EntityRef(canonical_id=cid, name=index.catalog.constructors[cid].name, source=source)


def circuit_ref(index, cid, source="message") -> EntityRef:
    return EntityRef(canonical_id=cid, name=index.catalog.circuits[cid].name, source=source)


def race_ref(index, rid, source="message") -> RaceRef:
    race = index.catalog.races[rid]
    return RaceRef(canonical_id=rid, name=f"{race.year} {race.name}", race_date=race.race_date,
                   source=source)


def _recache(ref, source="cache"):
    return None if ref is None else replace(ref, source=source)


def _scope_season(scope: TimeScope | None) -> int | None:
    if scope is None:
        return None
    if scope.kind == "season":
        return scope.season
    if scope.kind == "year_range" and scope.start_year == scope.end_year:
        return scope.start_year
    return None


@dataclass
class _State:
    slots: dict = field(default_factory=dict)          # slot -> EntityRef/RaceRef
    provenance: dict = field(default_factory=dict)     # slot -> text
    unresolved: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    scope: TimeScope | None = None
    scope_note: str | None = None
    scope_defaulted: bool = False
    race_awaiting_year: bool = False

    def issue(self, code, field_name, detail=""):
        self.issues.append(Issue(code, field_name, detail))


def _race_name_from_ref(index: CatalogIndex, ref: RaceRef) -> str:
    return normalize_text(index.catalog.races[ref.canonical_id].name)


# ------------------------------------------------------------------ resolution
def resolve(index: CatalogIndex, intent: L, analysis: MessageAnalysis, *,
            base: ResolvedEntities | None = None, base_intent: L | None = None,
            reuse: Literal["followup", "new_intent", "none"] = "none",
            forced: dict | None = None, operation_id: str | None = None) -> Resolution:
    """Resolve slots for ``intent`` from the message and (optionally) cached context.

    ``reuse='followup'`` keeps every cached slot of the same intent and changes
    only explicit ones; ``'new_intent'`` reuses compatible slots only; ``'none'``
    ignores the cache except for explicit pronouns/"that year". ``forced`` holds
    slot assignments already chosen from a pending clarification's candidates.
    """
    intent = L(intent)
    from .operation_profiles import PROFILES
    profile = PROFILES.get(operation_id)
    s = _State()
    base = base or ResolvedEntities()
    accepts = profile[1] if profile else ACCEPTS[intent]
    required = profile[0] if profile else REQUIRED[intent]
    scope_mode = profile[2] if profile else None
    forced = dict(forced or {})

    # 1. Seed from cache.
    if reuse != "none":
        for slot in ("driver", "driver_a", "driver_b", "constructor", "circuit", "race"):
            ref = getattr(base, slot)
            if ref is None or slot not in accepts:
                continue
            if reuse == "followup" or intent in COMPATIBLE_CACHE.get(slot, ()):
                s.slots[slot] = _recache(ref)
                s.provenance[slot] = "cache"
    base_season = _scope_season(base.scope)
    if base.race is not None and base_season is None:
        base_season = base.race.race_date.year

    # 2. Forced choices (pending clarification answers) take precedence.
    for slot, ref in forced.items():
        s.slots[slot] = ref
        s.provenance[slot] = "clarification_reply"

    # 3. Entities explicitly in this message.
    mentions = list(analysis.mentions)
    driver_mentions, team_mentions, loc_mentions, race_mentions, cross = [], [], [], [], []
    for m in mentions:
        kinds = m.kinds
        if kinds == {"driver", "constructor"}:
            cross.append(m)
        elif "driver" in kinds and kinds <= {"driver"}:
            driver_mentions.append(m)
        elif kinds <= {"constructor"}:
            team_mentions.append(m)
        elif kinds <= {"location"}:
            loc_mentions.append(m)
        elif kinds <= {"race_name"}:
            race_mentions.append(m)
        else:
            # Mixed location/name targets: keep as both race constraints.
            if "location" in kinds:
                loc_mentions.append(m)
            if "race_name" in kinds:
                race_mentions.append(m)
    wants_driver = bool(accepts & {"driver", "driver_a"})
    wants_team = "constructor" in accepts
    for m in cross:
        hint = analysis.subject_kind
        if not hint and operation_id in ('constructor_reliability', 'constructor_average_finish'):
            hint = 'constructor'
        if not hint and reuse != "none":
            if base.constructor is not None and intent == L.CONSTRUCTOR_PERFORMANCE:
                hint = "constructor"
            elif base.driver is not None and intent in (L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS):
                hint = "driver"
        if "constructor" in forced or "driver" in forced:
            continue
        if hint == "constructor":
            team_mentions.append(m)
        elif hint == "driver":
            driver_mentions.append(m)
        elif wants_team and wants_driver and intent == L.TEAMMATE_HEAD_TO_HEAD:
            need_drivers = 2 if intent == L.TEAMMATE_HEAD_TO_HEAD else 1
            if len(driver_mentions) >= need_drivers:
                team_mentions.append(m)
            else:
                s.unresolved.append(UnresolvedEntity(
                    mention=m.text, slots=("driver_a" if intent == L.TEAMMATE_HEAD_TO_HEAD else "driver",
                                           "constructor"), reason="ambiguous",
                    candidates=tuple(driver_ref(index, i) for i in m.ids("driver"))
                    + tuple(constructor_ref(index, i) for i in m.ids("constructor"))))
                s.issue("ambiguous_identity", "constructor", f"'{m.text}' is a driver and a constructor")
        else:
            for slot in ("driver", "constructor"):
                s.slots.pop(slot, None)
                s.provenance.pop(slot, None)
            s.unresolved.append(UnresolvedEntity(
                mention=m.text, slots=("driver", "constructor"), reason="ambiguous",
                candidates=tuple(driver_ref(index, i) for i in m.ids("driver"))
                + tuple(constructor_ref(index, i) for i in m.ids("constructor"))))
            s.issue("ambiguous_identity", "driver", f"'{m.text}' is a driver and a constructor")

    _assign_drivers(index, intent, analysis, driver_mentions, s, base, reuse, forced, accepts=accepts)
    if "constructor" not in forced:
        _assign_constructor(index, intent, team_mentions, s, analysis, base, accepts=accepts)
    _assign_scope(index, intent, analysis, s, base, base_season, reuse, scope_mode=scope_mode)
    _assign_race(index, intent, analysis, loc_mentions, race_mentions, s, base, base_season, forced,
                 accepts=accepts, circuit_only=bool(profile and 'circuit' in accepts and 'race' not in accepts))

    # 4. Unknown explicit names when a required person/team slot is still empty.
    for name in analysis.unknown_names:
        if any(slot in ("driver", "driver_a", "driver_b", "constructor") for slot in required):
            for slot in required:
                if slot in ("driver", "driver_a", "driver_b", "constructor"):
                    s.slots.pop(slot, None)
                    s.provenance.pop(slot, None)
            s.issue("unknown_entity", "entity", f"'{name}' is not in the catalog")

    # 5. Required-slot check.
    for slot in required:
        if slot == 'two_seasons':
            if (s.scope is None or s.scope.kind != 'year_range') and not any(i.field == 'scope' for i in s.issues):
                s.issue('missing_scope', 'scope', 'Specify two distinct seasons to compare')
            continue
        if slot == "race" and s.race_awaiting_year:
            continue
        if slot == "season":
            if _scope_season(s.scope) is None and not any(i.field == "season" for i in s.issues):
                s.issue("missing_scope", "season")
            continue
        if slot not in s.slots and not any(u for u in s.unresolved if slot in u.slots) \
                and not any(i.field == slot or i.code == "unknown_entity" for i in s.issues):
            s.issue("missing_entity", slot)

    entities = ResolvedEntities(
        driver=s.slots.get("driver"), driver_a=s.slots.get("driver_a"),
        driver_b=s.slots.get("driver_b"), constructor=s.slots.get("constructor"),
        circuit=s.slots.get("circuit"), race=s.slots.get("race"), scope=s.scope,
        unresolved=tuple(s.unresolved))
    return Resolution(entities=entities, issues=tuple(s.issues), slot_provenance=dict(s.provenance),
                      scope_note=s.scope_note, scope_defaulted=s.scope_defaulted)


def _ambiguous_driver(index, m: Mention, slots, s: _State):
    s.unresolved.append(UnresolvedEntity(
        mention=m.text, slots=tuple(slots), reason="ambiguous",
        candidates=tuple(driver_ref(index, i) for i in m.ids("driver"))))
    s.issue("ambiguous_identity", slots[0], f"'{m.text}' matches several drivers")


def _assign_drivers(index, intent, analysis, mentions, s: _State, base, reuse, forced, *, accepts=None):
    accepts = ACCEPTS[intent] if accepts is None else accepts
    if not ({"driver", "driver_a"} & accepts):
        if mentions:
            s.issue("unsupported_filter", "driver", "this question type does not filter by driver")
        return
    if intent == L.TEAMMATE_HEAD_TO_HEAD:
        _assign_pair(index, analysis, mentions, s, base, forced)
        return
    if "driver" in forced:
        return
    if len(mentions) > 1:
        ids = {m.ids("driver") for m in mentions}
        if len(ids) > 1:
            s.issue("too_many_entities", "driver", "this question type takes one driver")
            return
    if mentions:
        m = mentions[0]
        ids = m.ids("driver")
        if len(ids) == 1:
            s.slots["driver"] = driver_ref(index, ids[0])
            s.provenance["driver"] = "message"
        else:
            s.slots.pop("driver", None)  # an explicit ambiguous name beats the cache
            s.provenance.pop("driver", None)
            _ambiguous_driver(index, m, ("driver",), s)
        return
    if analysis.driver_pronoun and "driver" not in s.slots:
        if base.driver is not None:
            s.slots["driver"] = _recache(base.driver)
            s.provenance["driver"] = "cache_pronoun"
        elif base.driver_a is not None and base.driver_b is not None:
            s.unresolved.append(UnresolvedEntity(mention="pronoun", slots=("driver",), reason="ambiguous",
                                                 candidates=(_recache(base.driver_a), _recache(base.driver_b))))
            s.issue("ambiguous_identity", "driver", "the pronoun could refer to either compared driver")


def _assign_pair(index, analysis, mentions, s: _State, base, forced):
    if "driver_a" in forced or "driver_b" in forced:
        return
    replaced = [m for m in mentions if m.start in analysis.replaced_mention_starts]
    new = [m for m in mentions if m.start not in analysis.replaced_mention_starts]
    if len(new) > 2:
        s.issue("too_many_entities", "driver_a", "a head-to-head compares exactly two drivers")
        return
    if len(new) == 2:
        # Keep the other named teammate while clarifying an ambiguous surname.
        # The two mention positions identify the two slots unambiguously.
        for slot, mention in zip(('driver_a', 'driver_b'), new):
            ids = mention.ids('driver')
            if len(ids) == 1:
                s.slots[slot] = driver_ref(index, ids[0])
                s.provenance[slot] = 'message'
            else:
                s.slots.pop(slot, None)
                s.provenance.pop(slot, None)
                _ambiguous_driver(index, mention, (slot,), s)
        return
    resolved_new = []
    for m in new:
        ids = m.ids("driver")
        if len(ids) != 1:
            _ambiguous_driver(index, m, ("driver_a", "driver_b"), s)
            return
        resolved_new.append(driver_ref(index, ids[0]))
    if len(resolved_new) == 2:
        s.slots["driver_a"], s.slots["driver_b"] = resolved_new
        s.provenance.update(driver_a="message", driver_b="message")
        return
    if len(resolved_new) == 1:
        newcomer = resolved_new[0]
        cached = {slot: s.slots.get(slot) for slot in ("driver_a", "driver_b")}
        if replaced:
            target_ids = replaced[0].ids("driver")
            for slot, ref in cached.items():
                if ref is not None and ref.canonical_id in target_ids:
                    s.slots[slot] = newcomer
                    s.provenance[slot] = "message_replacement"
                    return
            s.issue("ambiguous_slot", "driver_a", "the replaced driver is not in the comparison")
            s.unresolved.append(UnresolvedEntity(mention=newcomer.name, slots=("driver_a", "driver_b"),
                                                 reason="ambiguous", candidates=(newcomer,)))
            return
        if any(ref is not None and ref.canonical_id == newcomer.canonical_id for ref in cached.values()):
            return  # already in the comparison; nothing changes
        if cached["driver_a"] is not None and cached["driver_b"] is not None:
            s.unresolved.append(UnresolvedEntity(mention=newcomer.name, slots=("driver_a", "driver_b"),
                                                 reason="ambiguous", candidates=(newcomer,)))
            s.issue("ambiguous_slot", "driver_a", "which compared driver should be replaced?")
            return
        slot = "driver_a" if cached["driver_a"] is None else "driver_b"
        s.slots[slot] = newcomer
        s.provenance[slot] = "message"


def _assign_constructor(index, intent, mentions, s: _State, analysis, base, *, accepts=None):
    accepts = ACCEPTS[intent] if accepts is None else accepts
    if not mentions:
        if analysis.team_pronoun and "constructor" in accepts and "constructor" not in s.slots \
                and base.constructor is not None:
            s.slots["constructor"] = _recache(base.constructor)
            s.provenance["constructor"] = "cache_pronoun"
        return
    if "constructor" not in accepts:
        s.issue("unsupported_filter", "constructor", "this question type does not filter by constructor")
        return
    ids = {m.ids("constructor") for m in mentions}
    if len(ids) > 1:
        s.issue("too_many_entities", "constructor", "one constructor at a time")
        return
    m = mentions[0]
    cids = m.ids("constructor")
    if len(cids) == 1:
        s.slots["constructor"] = constructor_ref(index, cids[0])
        s.provenance["constructor"] = "message"
    else:
        s.slots.pop("constructor", None)
        s.unresolved.append(UnresolvedEntity(mention=m.text, slots=("constructor",), reason="ambiguous",
                                             candidates=tuple(constructor_ref(index, i) for i in cids)))
        s.issue("ambiguous_identity", "constructor", f"'{m.text}' matches several constructors")


def _assign_scope(index, intent, analysis, s: _State, base, base_season, reuse, *, scope_mode=None):
    t = analysis.temporal
    if scope_mode == 'none':
        return
    if scope_mode == 'two_seasons':
        years = tuple(dict.fromkeys(t.years))
        if len(years) == 1 and base.scope is not None and base.scope.kind == 'season':
            years = tuple(dict.fromkeys((base.scope.season,) + years))
        if len(years) == 2:
            s.scope = TimeScope(kind='year_range', source='message', start_year=min(years), end_year=max(years))
            s.provenance['scope'] = 'message'
        elif not years and base.scope is not None and base.scope.kind == 'year_range' and reuse != 'none':
            s.scope = replace(base.scope, source='cache')
            s.provenance['scope'] = 'cache'
        elif len(years) == 1:
            s.scope = TimeScope(kind='season', source='message', season=years[0])
            s.issue('missing_scope', 'scope', 'Specify two distinct seasons to compare')
        else:
            s.issue('conflicting_scope' if len(years)>2 else 'missing_scope', 'scope', 'Specify exactly two distinct seasons to compare')
        return
    season_intent = scope_mode == 'season' if scope_mode else intent in SEASON_INTENTS
    range_intent = scope_mode == 'range' if scope_mode else intent in RANGE_INTENTS
    race_intent = scope_mode == 'race' if scope_mode else intent in RACE_INTENTS or intent == L.PODIUM_PREDICTION
    seasons = index.catalog.seasons
    first, last = seasons[0], seasons[-1]
    if race_intent:
        # Race year handled in _assign_race; validate only the scope form here.
        if t.kind in ("range", "open_range", "career") and not (t.kind == "range" and t.start_year == t.end_year):
            s.issue("unsupported_scope", "season", "a race question needs one specific year")
        elif t.kind == "conflict":
            s.issue("conflicting_scope", "season", t.detail)
        elif t.kind == "relative":
            s.issue("missing_scope", "season", t.detail)
        return
    if intent in (L.OUT_OF_SCOPE,):
        return

    def season_scope(year, source="message"):
        return TimeScope(kind="season", source=source, season=year)

    if t.kind == "conflict":
        s.issue("conflicting_scope", "season" if season_intent else "scope", t.detail)
        return
    if t.kind == "relative":
        s.issue("missing_scope", "season" if season_intent else "scope", t.detail)
        return
    if t.kind == "season":
        s.scope = season_scope(t.season)
        s.provenance["scope"] = "message"
        return
    if t.kind in ("range", "open_range"):
        start, end = t.start_year, t.end_year
        if t.kind == "open_range":
            start, end, s.scope_note = close_open_range(t, first, last)
            if start > end:
                s.issue("conflicting_scope", "scope", "open range outside recorded coverage")
                return
        if season_intent:
            if start == end:
                s.scope = season_scope(start)
                s.provenance["scope"] = "message"
            else:
                s.issue("unsupported_scope", "season", "this question type covers one season")
            return
        s.scope = (season_scope(start) if start == end else
                   TimeScope(kind="year_range", source="message", start_year=start, end_year=end))
        s.provenance["scope"] = "message"
        return
    if t.kind == "career":
        if season_intent:
            s.issue("unsupported_scope", "season", "career totals are not available for this question type")
            return
        s.scope = TimeScope(kind="career", source="message")
        s.provenance["scope"] = "message"
        return
    if t.kind == "cached":
        if base.scope is not None and (range_intent or _scope_season(base.scope) is not None):
            s.scope = replace(base.scope, source="cache")
            s.provenance["scope"] = "cache_reference"
        elif base_season is not None:
            s.scope = season_scope(base_season, "cache")
            s.provenance["scope"] = "cache_reference"
        else:
            s.issue("missing_scope", "season" if season_intent else "scope",
                    "'that year' has no cached year")
        return
    # No explicit time in this message.
    inherit = reuse == "followup" or (reuse == "new_intent" and (season_intent or intent == L.CONSTRUCTOR_PERFORMANCE))
    if inherit and base.scope is not None:
        if season_intent and _scope_season(base.scope) is None:
            return  # incompatible cached range/career; required-slot check asks
        s.scope = replace(base.scope, source="cache")
        s.provenance["scope"] = "cache"
        return
    if inherit and season_intent and base_season is not None:
        s.scope = season_scope(base_season, "cache")
        s.provenance["scope"] = "cache"
        return
    if range_intent:
        s.scope = TimeScope(kind="career", source="message")
        s.scope_defaulted = True
        s.scope_note = "No time restriction requested; using all recorded dataset coverage."
        s.provenance["scope"] = "default_all_recorded"


def _assign_race(index, intent, analysis, loc_mentions, race_mentions, s: _State, base,
                 base_season, forced, *, accepts=None, circuit_only=False):
    accepts = ACCEPTS[intent] if accepts is None else accepts
    if circuit_only or intent in (L.DRIVER_SEASON_SUMMARY, L.DRIVER_PODIUMS, L.CONSTRUCTOR_PERFORMANCE):
        if race_mentions:
            s.issue("unsupported_filter", "race", "use a circuit name for performance totals")
        if loc_mentions:
            circuits = set(loc_mentions[0].ids("location"))
            for mention in loc_mentions[1:]:
                circuits &= set(mention.ids("location"))
            if "circuit" in forced:
                return
            s.slots.pop("circuit", None)
            if len(circuits) == 1:
                s.slots["circuit"] = circuit_ref(index, next(iter(circuits)))
                s.provenance["circuit"] = "message"
            else:
                s.unresolved.append(UnresolvedEntity(
                    mention=loc_mentions[0].text, slots=("circuit",), reason="ambiguous",
                    candidates=tuple(circuit_ref(index, cid) for cid in sorted(circuits))))
                s.issue("ambiguous_identity" if circuits else "no_matching_race", "circuit",
                        "specify one unambiguous circuit")
        return
    if "race" not in accepts:
        if loc_mentions or race_mentions:
            s.issue("unsupported_filter", "race", "this question type does not filter by race or circuit")
        return
    if "race" in forced:
        return
    t = analysis.temporal
    message_year = t.season if t.kind == "season" else (
        t.start_year if t.kind == "range" and t.start_year == t.end_year else None)
    if t.kind == "cached":
        message_year = base_season
    names = set()
    for m in race_mentions:
        names.update(m.ids("race_name"))
    circuits = None
    for m in loc_mentions:
        ids = set(m.ids("location"))
        circuits = ids if circuits is None else circuits & ids
    cached_race = s.slots.get("race") if s.provenance.get("race") == "cache" else None
    explicit_change = bool(names or circuits is not None or message_year is not None)

    if not explicit_change:
        if analysis.race_pronoun and cached_race is None and base.race is not None and intent in RACE_INTENTS:
            s.slots["race"] = _recache(base.race)
            s.provenance["race"] = "cache_pronoun"
        return  # cached race (if any) stays

    # Any explicit change invalidates the cached race ID and recomputes it.
    year = message_year if message_year is not None else (
        cached_race.race_date.year if cached_race is not None else base_season)
    if not names and circuits is None and cached_race is not None:
        names = {_race_name_from_ref(index, cached_race)}
        derivation = "recomputed from cached race name with the new year"
    else:
        derivation = "message"
    s.slots.pop("race", None)
    s.slots.pop("circuit", None)
    if circuits is not None and len(circuits) == 1:
        s.slots["circuit"] = circuit_ref(index, next(iter(circuits)))
        s.provenance["circuit"] = "message"
    if year is None:
        if intent in RACE_INTENTS or names or circuits:
            s.issue("missing_scope", "season", "which year?")
            s.race_awaiting_year = bool(names or circuits)
        return
    s.scope = TimeScope(kind="season", source="message" if message_year is not None else "cache",
                        season=year)
    s.provenance["scope"] = "message" if message_year is not None else "cache"
    if not names and circuits is None:
        if intent in RACE_INTENTS:
            s.issue("missing_entity", "race", "which Grand Prix or circuit?")
        return
    candidates = sorted(
        r.race_id for r in index.catalog.races.values()
        if r.year == year and (not names or normalize_text(r.name) in names)
        and (circuits is None or r.circuit_id in circuits))
    if len(candidates) == 1:
        ref = race_ref(index, candidates[0], "message" if derivation == "message" or message_year else "cache")
        s.slots["race"] = ref
        s.provenance["race"] = derivation
        cid = index.catalog.races[candidates[0]].circuit_id
        s.slots["circuit"] = circuit_ref(index, cid, ref.source)
        s.provenance.setdefault("circuit", derivation)
    elif not candidates:
        s.issue("no_matching_race", "race", f"no matching race in {year}")
    else:
        s.unresolved.append(UnresolvedEntity(
            mention=" ".join(sorted(names)) or "circuit", slots=("race",), reason="ambiguous",
            candidates=tuple(race_ref(index, rid) for rid in candidates)))
        s.issue("ambiguous_identity", "race", f"{len(candidates)} races match in {year}")
