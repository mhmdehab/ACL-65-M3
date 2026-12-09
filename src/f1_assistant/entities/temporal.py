"""Explicit time-scope extraction from a message (pure; no catalog access).

Open bounds (``since 2018``) are recorded as open and closed later against the
catalog's season coverage, with a note, so the scope is never silently widened.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from .normalization import strip_accents

_Y = r"(19[5-9]\d|20\d\d)"
_RANGE_PATTERNS = (
    re.compile(rf"\b(?:from|between)\s+(?:the\s+)?(?:seasons?\s+)?{_Y}\s+(?:to|through|thru|until|till|and|-)\s+(?:the\s+)?{_Y}\b"),
    re.compile(rf"\b{_Y}\s*(?:-|–|—|to|through|thru|until|till)\s*{_Y}\b"),
)
_OPEN_PATTERNS = (
    (re.compile(rf"\bsince\s+(?:the\s+)?{_Y}\b"), "since"),
    (re.compile(rf"\bafter\s+(?:the\s+)?{_Y}\b"), "after"),
    (re.compile(rf"\bbefore\s+(?:the\s+)?{_Y}\b"), "before"),
    (re.compile(rf"\b(?:up to|up until)\s+(?:the\s+)?{_Y}\b"), "up_to"),
)
_CAREER = re.compile(r"\b(career|careers|all[\s-]time|ever|in history|entire (?:recorded )?(?:career|history)"
                     r"|whole (?:career|history)|lifetime|every season|all (?:his|her|their) seasons)\b")
_CACHED = re.compile(r"\b(?:that|the same|same)\s+(?:year|season)\b")
_RELATIVE = re.compile(r"\b(?:last|this|next|previous|current|upcoming|coming)\s+(?:year|season)s?\b"
                       r"|\b(?:last|this) (?:race|weekend)\b")
_YEAR = re.compile(rf"\b{_Y}\b")


@dataclass(frozen=True)
class TemporalMention:
    kind: str  # none | season | range | open_range | career | cached | relative | conflict
    season: int | None = None
    start_year: int | None = None
    end_year: int | None = None
    open_side: str | None = None   # since/after/before/up_to
    detail: str = ""
    years: tuple[int, ...] = ()


def extract_temporal(message: str) -> TemporalMention:
    text = strip_accents(message).casefold()
    text = text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    years = tuple(int(y) for y in _YEAR.findall(text))
    found = []
    consumed: list[tuple[int, int]] = []

    for pattern in _RANGE_PATTERNS:
        for match in pattern.finditer(text):
            if any(a <= match.start() < b for a, b in consumed):
                continue
            consumed.append(match.span())
            start, end = int(match.group(1)), int(match.group(2))
            found.append(("range", start, end, None))
    for pattern, side in _OPEN_PATTERNS:
        for match in pattern.finditer(text):
            if any(a <= match.start() < b for a, b in consumed):
                continue
            consumed.append(match.span())
            found.append(("open_range", int(match.group(1)), None, side))
    loose = [int(m.group(1)) for m in _YEAR.finditer(text)
             if not any(a <= m.start() < b for a, b in consumed)]
    career = bool(_CAREER.search(text))
    cached = bool(_CACHED.search(text))
    relative = bool(_RELATIVE.search(text))

    explicit_kinds = len(found) + (1 if loose else 0)
    if explicit_kinds > 1 or (found and loose) or len(set(loose)) > 1:
        return TemporalMention(kind="conflict", detail="multiple_time_scopes", years=years)
    if (career or relative or cached) and (found or loose):
        detail = "career_with_years" if career else "relative_with_years" if relative else "cached_with_years"
        return TemporalMention(kind="conflict", detail=detail, years=years)
    if found:
        kind, start, end, side = found[0]
        if kind == "range":
            if start > end:
                return TemporalMention(kind="conflict", detail="reversed_range", years=years)
            return TemporalMention(kind="range", start_year=start, end_year=end, years=years)
        return TemporalMention(kind="open_range", start_year=start, open_side=side, years=years)
    if loose:
        return TemporalMention(kind="season", season=loose[0], years=years)
    if career:
        return TemporalMention(kind="career")
    if relative:
        return TemporalMention(kind="relative", detail="relative_time_needs_explicit_year")
    if cached:
        return TemporalMention(kind="cached")
    return TemporalMention(kind="none")


def close_open_range(mention: TemporalMention, first_season: int, last_season: int):
    """Translate an open bound to catalog coverage; returns (start, end, note)."""
    y = mention.start_year
    side = mention.open_side
    if side == "since":
        start, end = y, last_season
    elif side == "after":
        start, end = y + 1, last_season
    elif side == "before":
        start, end = first_season, y - 1
    else:
        start, end = first_season, y
    note = (f"Open-ended '{side}' scope closed at recorded dataset coverage "
            f"({first_season}-{last_season}).")
    return start, end, note
