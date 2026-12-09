"""Per-message analysis shared by the resolver and both classifiers (pure)."""
from __future__ import annotations

from dataclasses import dataclass
import re

from .index import CatalogIndex, Mention, is_year_token
from .normalization import normalize_text, strip_accents
from .temporal import TemporalMention, extract_temporal

_DRIVER_PRONOUNS = frozenset({"he", "him", "his", "she", "her", "hers", "himself", "herself"})
_DRIVER_PRONOUN_PHRASES = (("that", "driver"), ("this", "driver"), ("same", "driver"))
_TEAM_PRONOUN_PHRASES = (("that", "team"), ("this", "team"), ("same", "team"),
                         ("that", "constructor"), ("same", "constructor"),
                         ("they",), ("them",), ("their",))
_RACE_PRONOUN_PHRASES = (("that", "race"), ("this", "race"), ("same", "race"),
                         ("that", "grand", "prix"), ("same", "grand", "prix"))
_REPLACE_CUES = (("instead", "of"), ("replace",), ("replacing",), ("swap",), ("in", "place", "of"),
                 ("rather", "than"), ("swap", "out"))
_ORDINALS = {"first": 0, "1": 0, "1st": 0, "second": 1, "2": 1, "2nd": 1, "third": 2, "3": 2, "3rd": 2}

# Tokens that carry no intent/operation on their own; used for fragment detection.
_FILLER = frozenset("""
and what about how in for the of then instead replace replacing swap with at ok okay please
he him his she her hers they them their that this same year season race grand prix one a an
is it was too also or whats hows by to i mean meant sorry yes no try do same instead rather than
before after since until up through from between during career ever lifetime all time
place out driver team constructor circuit first second third 1st 2nd 3rd 1 2 3 one
actually constructor manufacturer outfit squad
""".split())


@dataclass(frozen=True)
class FeatureMention:
    """An explicitly supplied prediction value; raw text and unit are preserved.

    Not validated here: range checks, eligibility and defaults are Stage 6.
    """
    feature: str
    value: float
    raw: str
    unit: str | None


# Documented explicit-value labels (see docs/stage4.md). Vague prose is ignored.
_FEATURE_PATTERNS = (
    ("grid_position", re.compile(r"\b(?:start(?:s|ing)?|starts? from|grid(?: position)?|lin(?:es|ing) up)\s+(?:from\s+|in\s+|on\s+|at\s+)?(?:p|position\s+)?(\d{1,2})(?:st|nd|rd|th)?\b"), None),
    ("grid_position", re.compile(r"\bfrom\s+p(\d{1,2})\b"), None),
    ("grid_penalty", re.compile(r"\b(-?\d{1,2})[\s-]*(?:place|position|grid)[\s-]*(?:grid\s+)?penalty\b"), "places"),
    ("grid_penalty", re.compile(r"\bgrid penalty of\s+(-?\d{1,2})\b"), "places"),
    ("q1_gap_to_fastest_pct", re.compile(r"\bq1 gap(?: to (?:the )?fastest)?(?: of)?\s+(\d+(?:\.\d+)?)\s*(%|percent)"), "percent"),
    ("driver_prev_points", re.compile(r"\b(?:driver (?:has|had|with|on)\s+)(\d+(?:\.\d+)?)\s+points\b"), "points"),
    ("driver_prev_standing", re.compile(r"\b(?:driver )?(?:standing|championship position|ranked)\s+(?:p|of\s+)?(\d{1,2})(?:st|nd|rd|th)?\b"), None),
    ("is_home", re.compile(r"\b(home (?:race|grand prix|gp))\b"), "flag"),
    ("pit_lane_start", re.compile(r"\b(pit[\s-]?lane start|starts? from (?:the )?pit[\s-]?lane)\b"), "flag"),
)


def extract_feature_mentions(message: str) -> tuple[FeatureMention, ...]:
    text = strip_accents(message).casefold()
    out, seen = [], set()
    for feature, pattern, unit in _FEATURE_PATTERNS:
        if feature in seen:
            continue
        match = pattern.search(text)
        if not match:
            continue
        raw = match.group(0)
        value = 1.0 if unit == "flag" else float(match.group(1))
        out.append(FeatureMention(feature=feature, value=value, raw=raw, unit=unit))
        seen.add(feature)
    return tuple(out)


@dataclass(frozen=True)
class MessageAnalysis:
    message: str
    tokens: tuple[str, ...]
    mentions: tuple[Mention, ...]
    temporal: TemporalMention
    driver_pronoun: bool
    team_pronoun: bool
    race_pronoun: bool
    replaced_mention_starts: frozenset[int]  # mentions introduced by "instead of"/"replace"
    ordinal: int | None
    unknown_names: tuple[str, ...]
    is_fragment: bool
    features: tuple[FeatureMention, ...]
    subject_kind: str | None = None


def _has_phrase(tokens, phrase) -> int | None:
    n = len(phrase)
    for i in range(len(tokens) - n + 1):
        if tuple(tokens[i:i + n]) == phrase:
            return i
    return None


_CAPITALIZED = re.compile(r"\b([A-Z][A-Za-z\u00c0-\u00ff]{2,}(?:\s+[A-Z][A-Za-z\u00c0-\u00ff]{2,})*)\b")
_NOT_NAMES = frozenset(normalize_text(w) for w in """
What Who Which How When Where Why Did Does Do Was Were Is Are Can Could Would Will Should Give List Show Tell Compare
Total Count Find Name Predict And The In At For Of On Please Now Then Also Grand Prix GP Formula One F1 Lap Pit Stop
Race Races Driver Drivers Team Teams Season Seasons Points Wins Podium Podiums Ferrari Okay Hey Hello Thanks Rank
Between From Since Before After Through Until Versus Against With Who's What's Replace Instead Swap Same That This
Championship Constructor Constructors Circuit Grid Stops Career History Monday Tuesday Wednesday Thursday Friday
Saturday Sunday January February March April May June July August September October November December English
Qualifying Sprint Weather Write Explain Translate Book Recommend Any Some Each Every Many Much Most Our Their His Her
""".split())


def analyze(index: CatalogIndex, message: str) -> MessageAnalysis:
    tokens, mentions = index.find(message)
    temporal = extract_temporal(message)
    driver_pronoun = bool(_DRIVER_PRONOUNS & set(tokens)) or any(
        _has_phrase(tokens, p) is not None for p in _DRIVER_PRONOUN_PHRASES)
    team_pronoun = any(_has_phrase(tokens, p) is not None for p in _TEAM_PRONOUN_PHRASES)
    race_pronoun = any(_has_phrase(tokens, p) is not None for p in _RACE_PRONOUN_PHRASES)

    replaced = set()
    for cue in _REPLACE_CUES:
        pos = _has_phrase(tokens, cue)
        if pos is None:
            continue
        after = pos + len(cue)
        for m in mentions:
            if m.start in (after, after + 1) and "driver" in m.kinds:  # allow one filler token
                replaced.add(m.start)
                break

    ordinal = None
    if len(tokens) <= 4:
        for t in tokens:
            if t in _ORDINALS:
                ordinal = _ORDINALS[t]
                break

    covered = {i for m in mentions for i in range(m.start, m.end)}
    # Entity words inside a matched name (e.g. Team Lotus) are not qualifiers.
    qualifiers = {t for i, t in enumerate(tokens) if i not in covered}
    team_hint = bool(qualifiers & {"team", "constructor", "manufacturer", "outfit", "squad"})
    driver_hint = bool(qualifiers & {"driver"}) or driver_pronoun
    subject_kind = "constructor" if team_hint and not driver_hint else (
        "driver" if driver_hint and not team_hint else None)
    unknown = []
    for match in _CAPITALIZED.finditer(message):
        if match.start() == 0:
            continue  # sentence-initial capitalization is not evidence of a name
        words = normalize_text(match.group(1)).split()
        if not words or any(w in _NOT_NAMES for w in words):
            continue
        positions = [i for i, t in enumerate(tokens) if t == words[0]]
        if positions and all(p in covered for p in positions):
            continue
        unknown.append(match.group(1))

    # Lowercase unknown subjects must behave like capitalized unknown subjects.
    normalized = " ".join(tokens)
    for pattern in (r"\b(?:did|does|has)\s+(.+?)\s+(?:score|earn|collect|have|win|won|get)\b",
                    r"\b(?:points|wins|podiums)\s+(?:for|of|by)\s+(.+?)(?=\s+(?:in|at|before|after|from|between|since)\b|$)",
                    r"^(.+?)\s+(?:points|wins|podiums)\b",
                    r"\b(?:what about|instead|use)\s+(.+?)(?=\s+(?:in|at|before|after|from|between|since)\b|$)"):
        match = re.search(pattern, normalized)
        if match:
            words = match.group(1).split()
            ignored = _FILLER | _NOT_NAMES | _DRIVER_PRONOUNS | {"they", "them", "their", "many", "much", "total", "did",
                "last", "next", "previous", "current", "recorded", "whole", "entire", "history", "data", "overall", "f1",
                "winning", "constructor", "manufacturer", "outfit", "squad", "result", "results",
                "teammate", "teammates", "mate", "mates", "shared", "comparison", "races", "race"}
            unknown_words = [w for w in words if w not in ignored and not is_year_token(w)
                             and not any(w in m.text.split() for m in mentions)]
            if unknown_words:
                name = " ".join(unknown_words)
                if not any(normalize_text(existing) == name for existing in unknown):
                    unknown.append(name)

    remaining = [t for i, t in enumerate(tokens)
                 if i not in covered and not is_year_token(t) and t not in _FILLER]
    return MessageAnalysis(
        message=message, tokens=tokens, mentions=tuple(mentions), temporal=temporal,
        driver_pronoun=driver_pronoun, team_pronoun=team_pronoun, race_pronoun=race_pronoun,
        replaced_mention_starts=frozenset(replaced), ordinal=ordinal,
        unknown_names=tuple(unknown), is_fragment=not remaining,
        features=extract_feature_mentions(message), subject_kind=subject_kind)
