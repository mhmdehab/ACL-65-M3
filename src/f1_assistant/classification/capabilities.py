"""Shared capability guard used identically by the rule and embedding classifiers.

Refusal requires explicit evidence of an unsupported capability or a non-F1
request. Low similarity, missing entities, missing graph rows, or unfamiliar
phrasing never trigger refusal here. The guard reads the delexicalized text
(entity names replaced by placeholders) so catalog names cannot trip patterns.

If one clause asks for a supported operation and another clause asks for an
unsupported one, the verdict is ``mixed``: callers must ask for clarification
instead of silently answering only the supported part.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal

GUARD_VERSION = "capability-guard-v3"

# Supported operations (eight public graph families plus prediction).
SUPPORTED_OPERATIONS = (
    "driver season Grand Prix points and wins",
    "driver podium count (career, season or year range)",
    "constructor Grand Prix points, wins and podium counts (all recorded, season, year range; optional circuit)",
    "teammate head-to-head finishing comparison",
    "race podium / winner for one race",
    "grid-to-finish places gained for one race",
    "recorded pit-stop durations for one race",
    "drivers with entries in one season",
    "handoff to the podium prediction form",
)

UNSUPPORTED_F1 = {
    "finishing_statistics": r"\b(?:average|mean|best|worst) (?:finishing? (?:position|place)|finish|result|position)s?\b",
    "lap_times": r"\bfastest laps?\b|\blap times?\b|\blap records?\b|\bquickest laps?\b|\blap speeds?\b",
    "qualifying": r"\bpole(?: positions?)?\b|\bpoles\b|\bqualifying\b|\bqualif(?:y|ied|ier)\b|\bq[123]\b|\boutqualif\w*\b",
    "standings": (r"\bstandings?\b|\bchampionship (?:positions?|leaders?|lead|winners?|titles?|tables?|battles?|race|order)\b"
                  r"|\b(?:world|drivers|constructors) (?:champions?|championships?|titles?)\b"
                  r"|\b(?:won|win|wins|winning|clinch\w*) the (?:\w+ )?(?:championship|title)\b|\bchampions?\b|\btitles?\b"),
    "sprint": r"\bsprints?\b",
    "strategy_tyres": r"\btyres?\b|\btires?\b|\bcompounds?\b|\bstrateg\w*\b|\bundercut\b|\bovercut\b",
    "telemetry": r"\btelemetry\b|\btop speeds?\b|\bspeed traps?\b|\bthrottle\b|\bbraking\b|\bsector times?\b|\bdrs\b|\bg ?forces?\b",
    "biography": (r"\bborn\b|\bbirthday\b|\bhow old\b|\bage\b|\bnationality\b|\bhow tall\b|\bheight\b|\bmarried\b"
                  r"|\bwife\b|\bgirlfriend\b|\bbiography\b|\bhometown\b|\bchildren\b"),
    "business": r"\bsalar(?:y|ies)\b|\bcontracts?\b|\bnet worth\b|\bsponsors?\b|\bbudgets?\b|\bcost cap\b|\bearn(?:s|ed)? (?:per|a) year\b|\bpaid\b",
    "news": r"\bnews\b|\brumou?rs?\b|\btransfers?\b|\bsigning\b|\bannounce\w*\b|\blatest\b|\bheadlines?\b",
    "schedule_media": (r"\bnext race\b|\bcalendar\b|\bschedule\b|\btickets?\b|\bwatch\b|\bstream\w*\b|\btv\b"
                       r"|\bbroadcast\w*\b|\bupcoming\b|\bstart time\b|\bwhat time\b|\bwhen is\b"),
    "technical": (r"\bengines?\b|\bpower units?\b|\baerodynamic\w*\b|\bdownforce\b|\bchassis\b|\bhorsepower\b"
                  r"|\bregulations?\b|\brules?\b|\bhow does\b|\bexplain\b|\bwhat does \w+ mean\b|\bsuspension\b|\bgearbox\w*\b"),
    "opinion": (r"\bgreatest\b|\bgoat\b|\bbest drivers?\b|\bbest teams?\b|\bfavou?rite\b|\bdo you think\b|\byour opinion\b"
                r"|\boverrated\b|\bunderrated\b|\bshould\b|\bwho is better\b|\bwho was better\b|\btalented\b"),
    "causal": r"\bwhy\b|\breason (?:for|why)\b",
    "incidents": (r"\bcrash\w*\b|\bcollisions?\b|\bcollided\b|\baccidents?\b|\bpenalt(?:y|ies)\b|\binvestigations?\b"
                  r"|\bdisqualif\w*\b|\bsafety cars?\b|\bred flags?\b|\byellow flags?\b|\bincidents?\b|\bstewards?\b"),
    "retirements": r"\bretire\w*\b|\bdnfs?\b|\bdid not finish\b|\bmechanical\b|\bfailures?\b|\breliab\w*\b|\bbroke down\b",
    "laps_overtakes": r"\bovertak\w*\b|\blaps led\b|\bled the most laps\b|\bhow many laps\b|\blapped\b|\blaps completed\b",
    "field_forecast": r"\bwho will (?:win|be on the podium|finish)\b|\bwho is going to win\b",
    "other_series": r"\bformula (?:e|2|3|two|three)\b|\bf2\b|\bf3\b|\bindycar\b|\bmotogp\b|\bnascar\b|\bwec\b|\b24 hours\b|\brally\b|\bkarting\b",
    "betting": r"\b(?:bets?|betting|bettors?|betted)\b|\bbookmakers?\b|\bwager\w*\b",
    "attendance": r"\battendance\b|\bspectators\b|\bcrowd\b",
}

NON_F1 = {
    "weather": r"\bweather\b|\btemperatures?\b|\brain(?:ing|y|fall)?\b|\bsunny\b|\bhumidity\b|\bsnow\w*\b",
    "cooking": r"\brecipes?\b|\bcook\w*\b|\bbak(?:e|ing)\b|\bingredients?\b|\bcakes?\b|\bpasta\b|\bdinner\b",
    "finance": r"\bstocks?\b|\bshare prices?\b|\bbitcoin\b|\bcrypto\w*\b|\bexchange rates?\b|\binvest\w*\b|\bmortgages?\b|\binterest rates?\b",
    "other_sport": (r"\bfootball\b|\bsoccer\b|\bnba\b|\bnfl\b|\bbasketball\b|\btennis\b|\bcricket\b|\bgolf\b|\bbaseball\b"
                    r"|\bpremier league\b|\bworld cup\b|\bolympics?\b|\bhockey\b|\bboxing\b|\bufc\b|\bmarathon\b"),
    "programming": r"\bpython\b|\bjavascript\b|\bsql\b|\bsource code\b|\bscript\b|\bdebug\w*\b|\bprogramming\b|\bcypher\b|\bcompile\w*\b",
    "writing": (r"\bwrite\b|\bpoems?\b|\bpoetry\b|\bstory\b|\bessay\b|\blyrics\b|\bsongs?\b|\bjokes?\b|\bemails?\b"
                r"|\bcover letter\b|\bhaiku\b|\bslogan\b|\bsummari[sz]e this\b"),
    "translation": r"\btranslat\w*\b|\bin (?:french|spanish|german|arabic|italian|japanese) please\b",
    "general_knowledge": (r"\bcapital of\b|\bpresidents?\b|\bprime minister\b|\bpopulation\b|\bwho invented\b"
                          r"|\bmeaning of life\b|\bdefine\b|\bdistance (?:from|between)\b|\bspeed of light\b"),
    "travel": r"\bflights?\b|\bhotels?\b|\brestaurants?\b|\bbook (?:a|me)\b|\bdirections\b|\bnear me\b|\bvacation\b|\bholiday\b",
    "health": r"\bdiet\b|\bworkout\b|\bexercises?\b|\bdoctor\b|\bmedicine\b|\bsymptoms?\b|\bsleep\b",
    "math": r"\bsolve\b|\bequations?\b|\bintegrals?\b|\bderivatives?\b|\bsquare root\b|\bmultiply\b|\bdivided by\b",
    "entertainment": r"\bmovies?\b|\bfilms?\b|\bnetflix\b|\bdrive to survive\b|\bvideo games?\b|\btv shows?\b|\bnovels?\b",
    "shopping": r"\bbuy\b|\bprice of\b|\bmerch\w*\b|\bshopping\b|\bdiscount\b",
    "assistant_meta": r"\bwho are you\b|\bwhat are you\b|\bwhat can you do\b|\bare you (?:an? )?(?:ai|human|robot)\b",
}

_PREDICTION_CONTEXT = re.compile(r"\bpredict\w*\b|\bprobabilit\w*\b|\bchances?\b|\blikelihood\b|\bhow likely\b|\bscenario\b|\bhypothetical\b")
# F1 vocabulary that is a *feature* of a podium-prediction request, not an unsupported query.
_PREDICTION_FEATURE_CATEGORIES = frozenset({"qualifying", "standings", "incidents", "retirements", "race_control"})

SUPPORTED_LEXICON = re.compile(
    r"\bpoints?\b|\bwins\b|\bvictor\w*\b|\bpodiums?\b|\bteam ?mates?\b|\bhead to head\b|\bahead\b|\bgain\w*\b"
    r"|\bplaces\b|\bpit ?stops?\b|\bpitstops?\b|\bdrivers\b|\bpredict\w*\b|\bentries\b|\braced\b|\bparticipat\w*\b|\bwon\b"
    r"|\bpoles?\b|\bq3\b|\breliab\w*\b|\bcircuit\b|\bclassified\b")
_CLAUSE_SPLIT = re.compile(r"\b(?:and also|and then|and|also|plus|as well as)\b|[?;]")

from .scope_policy_v3 import audited_unsupported
UNSUPPORTED_F1 = audited_unsupported(UNSUPPORTED_F1)
_COMPILED_F1 = {k: re.compile(v) for k, v in UNSUPPORTED_F1.items()}
_COMPILED_NON_F1 = {k: re.compile(v) for k, v in NON_F1.items()}


@dataclass(frozen=True)
class GuardVerdict:
    status: Literal["pass", "unsupported", "mixed"]
    reason: str | None = None          # unsupported_capability | non_f1_request | mixed_supported_unsupported
    categories: tuple[str, ...] = ()


def _categories(text: str, prediction_context: bool) -> tuple[list[str], list[str]]:
    # An explicit exclusion is not a request to retrieve absent sprint data.
    text = re.sub(r"\b(?:excluding|exclude|without) sprints?(?: (?:points|results))?\b", "", text)
    f1 = [k for k, p in _COMPILED_F1.items() if p.search(text)
          and not (prediction_context and k in _PREDICTION_FEATURE_CATEGORIES)]
    other = [k for k, p in _COMPILED_NON_F1.items() if p.search(text)]
    return f1, other


def capability_guard(masked_text: str) -> GuardVerdict:
    """Evaluate delexicalized, normalized text (see ``mask_message``)."""
    text = masked_text.replace("{", " ").replace("}", " ")
    prediction_context = bool(_PREDICTION_CONTEXT.search(text))
    f1, other = _categories(text, prediction_context)
    if not f1 and not other:
        return GuardVerdict("pass")
    clauses = [c.strip() for c in _CLAUSE_SPLIT.split(text) if c and c.strip()]
    supported_only = False
    for clause in clauses:
        c_f1, c_other = _categories(clause, prediction_context)
        if not c_f1 and not c_other and SUPPORTED_LEXICON.search(clause):
            supported_only = True
    categories = tuple(f1 + other)
    if supported_only:
        return GuardVerdict("mixed", "mixed_supported_unsupported", categories)
    return GuardVerdict("unsupported", "non_f1_request" if other and not f1 else "unsupported_capability",
                        categories)
