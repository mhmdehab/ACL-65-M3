"""Deterministic text normalization and token-boundary phrase matching.

Shared by catalog indexes, mention extraction, classifiers and dataset overlap
checks. Pure functions only; no I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
import html
import re
import unicodedata

NORMALIZATION_VERSION = "stage4-norm-v2"

_POSSESSIVE = re.compile(r"(?<=\w)['’`]s\b")
_APOSTROPHE = re.compile(r"(?<=\w)['’`](?=\w)")
_NON_ALNUM = re.compile(r"[^0-9a-z]+")


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_text(text: str) -> str:
    """Case/accents/punctuation/spacing normalization.

    HTML entities in source names (``&amp;``) are decoded, possessive ``'s`` is
    dropped, inner apostrophes are removed (``o'connor`` -> ``oconnor``) and all
    other non-alphanumerics become single spaces.
    """
    if not isinstance(text, str):
        raise TypeError("normalize_text expects a string")
    value = strip_accents(html.unescape(text)).casefold()
    value = _POSSESSIVE.sub("", value)
    value = _APOSTROPHE.sub("", value)
    return _NON_ALNUM.sub(" ", value).strip()


def tokenize(text: str) -> tuple[str, ...]:
    normalized = normalize_text(text)
    return tuple(normalized.split()) if normalized else ()


def compact(text: str) -> str:
    """Spacing-insensitive key used for compact aliases such as ``redbull``."""
    return normalize_text(text).replace(" ", "")


@dataclass(frozen=True)
class Span:
    start: int  # token index, inclusive
    end: int    # token index, exclusive
    phrase: tuple[str, ...]


def longest_matches(tokens: tuple[str, ...], phrases: frozenset[tuple[str, ...]] | set,
                    max_len: int) -> list[Span]:
    """Greedy left-to-right, longest-first, non-overlapping token matches.

    Matching is on whole tokens, so ``rb`` never matches inside ``herbert`` and
    ``red bull ring`` wins over ``red bull`` at the same start position.
    """
    spans: list[Span] = []
    index = 0
    while index < len(tokens):
        for length in range(min(max_len, len(tokens) - index), 0, -1):
            candidate = tokens[index:index + length]
            if candidate in phrases:
                spans.append(Span(index, index + length, candidate))
                index += length
                break
        else:
            index += 1
    return spans
