"""Immutable phrase index over a catalog plus reviewed aliases; mention extraction.

Every phrase maps to *all* of its targets. Collisions (a surname shared by
several drivers, a name that is both a driver and a constructor, a city with
several circuits) stay as candidate sets for the resolver; nothing is chosen by
popularity or order here.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from types import MappingProxyType
from typing import Literal, Mapping

from .catalog import EntityCatalog
from .normalization import NORMALIZATION_VERSION, Span, compact, longest_matches, normalize_text, tokenize

TargetKind = Literal["driver", "constructor", "location", "race_name"]
PLACEHOLDERS = {
    frozenset({"driver"}): "{driver}",
    frozenset({"constructor"}): "{team}",
    frozenset({"driver", "constructor"}): "{driver_or_team}",
    frozenset({"location"}): "{circuit}",
    frozenset({"race_name"}): "{race}",
}
MIN_YEAR, MAX_YEAR = 1950, 2099


@dataclass(frozen=True, order=True)
class Target:
    kind: TargetKind
    key: int | str  # canonical integer ID, or normalized exact race name


@dataclass(frozen=True)
class Mention:
    text: str            # normalized phrase as matched
    start: int           # token index in the normalized message
    end: int
    targets: tuple[Target, ...]

    @property
    def kinds(self) -> frozenset[str]:
        return frozenset(t.kind for t in self.targets)

    def ids(self, kind: str) -> tuple:
        return tuple(sorted(t.key for t in self.targets if t.kind == kind))


@dataclass(frozen=True)
class AliasConfig:
    version: str
    sha256: str
    blocked: frozenset[str]
    drivers: Mapping[str, tuple[int, ...]]
    constructors: Mapping[str, tuple[int, ...]]
    locations: Mapping[str, tuple[int, ...]]
    race_names: Mapping[str, str]


def load_alias_config(path: str | Path) -> AliasConfig:
    raw = Path(path).read_bytes()
    data = json.loads(raw.decode("utf-8"))
    return parse_alias_config(data, hashlib.sha256(raw).hexdigest())


def parse_alias_config(data: dict, sha256: str = "inline") -> AliasConfig:
    def ids(section):
        out = {}
        for phrase, targets in data.get(section, {}).items():
            if not isinstance(targets, list) or not targets or any(type(t) is not int for t in targets):
                raise ValueError(f"Alias '{phrase}' must list canonical integer IDs")
            out[normalize_text(phrase)] = tuple(sorted(set(targets)))
        return MappingProxyType(out)
    return AliasConfig(
        version=data["version"], sha256=sha256,
        blocked=frozenset(normalize_text(t) for t in data["blocked_single_token_mentions"]["tokens"]),
        drivers=ids("drivers"), constructors=ids("constructors"), locations=ids("locations"),
        race_names=MappingProxyType({normalize_text(k): v for k, v in data.get("race_names", {}).items()}),
    )


class CatalogIndex:
    """Phrase -> targets lookup. Construct explicitly; no import-time I/O."""

    def __init__(self, catalog: EntityCatalog, aliases: AliasConfig):
        self.catalog = catalog
        self.aliases = aliases
        phrases: dict[tuple[str, ...], set[Target]] = defaultdict(set)
        explicit: set[tuple[str, ...]] = set()

        def add(text: str, target: Target, *, alias=False):
            key = tuple(normalize_text(text).split())
            if not key or all(t.isdigit() for t in key):
                return
            phrases[key].add(target)
            if alias:
                explicit.add(key)

        for d in catalog.drivers.values():
            target = Target("driver", d.driver_id)
            add(d.name, target)
            add(d.surname, target)
            add(d.driver_ref.replace("_", " "), target)
        for c in catalog.constructors.values():
            target = Target("constructor", c.constructor_id)
            add(c.name, target)
            add(c.constructor_ref.replace("_", " "), target)
        for c in catalog.circuits.values():
            target = Target("location", c.circuit_id)
            for text in (c.name, c.location, c.country):
                add(text, target)
        self.race_name_keys: dict[str, str] = {}
        for race in catalog.races.values():
            key = normalize_text(race.name)
            self.race_name_keys[key] = race.name
            add(race.name, Target("race_name", key))
            if key.endswith(" grand prix"):
                add(key[: -len(" grand prix")] + " gp", Target("race_name", key))

        def validated(mapping, table, kind):
            for phrase, targets in mapping.items():
                for target in targets:
                    if target not in table:
                        raise ValueError(f"Alias '{phrase}' targets unknown {kind} {target}")
                    add(phrase, Target(kind, target), alias=True)
        validated(aliases.drivers, catalog.drivers, "driver")
        validated(aliases.constructors, catalog.constructors, "constructor")
        validated(aliases.locations, catalog.circuits, "location")
        for phrase, race_name in aliases.race_names.items():
            key = normalize_text(race_name)
            if key not in self.race_name_keys:
                raise ValueError(f"Alias '{phrase}' targets unknown race name")
            add(phrase, Target("race_name", key), alias=True)

        # Compact forms preserve all collisions just like the spaced phrases.
        # They are indexed only from constructor names/aliases, never substrings.
        for key, targets in list(phrases.items()):
            teams = {t for t in targets if t.kind == "constructor"}
            if len(key) > 1 and teams:
                phrases[(compact(" ".join(key)),)].update(teams)
        contextual = {}
        for key in list(phrases):
            if len(key) == 1 and key[0] in aliases.blocked and key not in explicit:
                contextual[key] = tuple(sorted(phrases[key]))
                del phrases[key]
        self.contextual_phrases = MappingProxyType(contextual)
        self.phrases = MappingProxyType({k: tuple(sorted(v)) for k, v in phrases.items()})
        self._keys = frozenset(self.phrases)
        self.max_len = max(len(k) for k in self.phrases)
        self.identity = hashlib.sha256(json.dumps({
            "catalog": catalog.provenance.content_sha256, "aliases": aliases.sha256,
            "normalization": NORMALIZATION_VERSION}, sort_keys=True).encode()).hexdigest()

    def find(self, text: str) -> tuple[tuple[str, ...], list[Mention]]:
        tokens = tokenize(text)
        keys = set(self._keys)
        # Recover blocked names in entity positions, without matching dates or
        # ordinary language such as "in March", "top speed", or "a driver".
        before = {"did", "does", "has", "for", "of", "by", "driver", "constructor", "team", "about"}
        after = {"points", "wins", "podiums", "score", "scored", "earn", "earned", "have", "win", "won",
                 "team", "constructor", "driver"}
        generic = {"driver", "may"}
        for i, token in enumerate(tokens):
            key = (token,)
            if key in self.contextual_phrases and token not in generic and (
                    len(tokens) == 1 or i > 0 and tokens[i - 1] in before or i + 1 < len(tokens) and tokens[i + 1] in after):
                keys.add(key)
        mentions = [Mention(" ".join(s.phrase), s.start, s.end, self.phrases[s.phrase])
                    if s.phrase in self.phrases else
                    Mention(" ".join(s.phrase), s.start, s.end, self.contextual_phrases[s.phrase])
                    for s in longest_matches(tokens, keys, self.max_len)]
        return tokens, mentions

    def lookup(self, phrase: str) -> tuple[Target, ...]:
        return self.phrases.get(tuple(normalize_text(phrase).split()), ())


def is_year_token(token: str) -> bool:
    return len(token) == 4 and token.isdigit() and MIN_YEAR <= int(token) <= MAX_YEAR


def mask_message(index: CatalogIndex, text: str) -> str:
    """Delexicalized text shared by both classifiers.

    Recognized entity mentions become type placeholders and four-digit years
    become ``{year}``; everything else keeps its normalized tokens.
    """
    tokens, mentions = index.find(text)
    by_start = {m.start: m for m in mentions}
    out, i = [], 0
    while i < len(tokens):
        mention = by_start.get(i)
        if mention is not None:
            out.append(PLACEHOLDERS.get(mention.kinds, "{entity}"))
            i = mention.end
            continue
        out.append("{year}" if is_year_token(tokens[i]) else tokens[i])
        i += 1
    return " ".join(out)
