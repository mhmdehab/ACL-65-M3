"""Specific operations precede the legacy broad patterns; no entity-name rules."""
from dataclasses import dataclass
import re

from f1_assistant.contracts import IntentLabel as L


@dataclass(frozen=True)
class Operation:
    label: L
    subquestion: str
    template_id: str | None = None


def operation(text: str) -> Operation | None:
    """Read normalized/masked text. Do not resolve names or invent missing facts."""
    def has(pattern):
        return bool(re.search(pattern, text))

    if has(r"\bpredict\w*\b|\bpoduim\b|\bprobabilit\w*\b|\blikelihood\b|\bchances?\b|\bhow likely\b|\bhypothetical\b|\bforecast\b|\bscenario\b|\bodds\b"):
        return Operation(L.PODIUM_PREDICTION, "prediction_hypothetical")
    if has(r"\bfastest laps?\b|\bfastest lap (?:time|speed)\b"):
        return Operation(L.RACE_PODIUM, "race_fastest_lap", "race_fastest_lap")
    if has(r"\bborn\b|\bbirthday\b|\bdate of birth\b|\bnationality\b"):
        return Operation(L.DRIVER_SEASON_SUMMARY, "driver_biography", "driver_biography")
    teammate = has(r"\bteam ?mates?\b|\bhead to head\b|\bshared (?:team |constructor )?races?\b|\bshared starts\b|\bpaired\b|\bsame (?:team|constructor)\b")
    if teammate:
        if has(r"\bpoints?\b|\bscores?\b"):
            return Operation(L.TEAMMATE_HEAD_TO_HEAD, "teammate_points", "teammate_points")
        sub = "teammate_shared" if has(r"\bhow many\b|\bcount\b|\bhow often were\b") else "teammate_ahead"
        return Operation(L.TEAMMATE_HEAD_TO_HEAD, sub)
    pit = has(r"\bpit\b|\bpitstops?\b|\bstops?\b")
    if pit and has(r"\baverage\b|\bmean\b|\bdivide\b|\bper (?:entered )?driver\b"):
        return Operation(L.FASTEST_PIT_STOPS, "pit_average_count", "pit_average_count")
    if pit:
        # Preserve legacy conflicts: 'podiums and pit stops' is not one operation.
        if has(r"\bpodiums?\b"):
            return None
        sub = "pit_slowest" if has(r"\bslowest\b|\blongest\b|\bmaximum\b") else "pit_fastest"
        if has(r"\ball\b|\blist\b|\beach\b|\bwhich laps\b|\bwhen did\b"):
            sub = "pit_driver_list"
        return Operation(L.FASTEST_PIT_STOPS, sub)
    if has(r"\bq3\b"):
        return Operation(L.GRID_FINISH_GAINS, "q3_recorded", "qualifying_q3_recorded")
    if has(r"\bpoles?\b|\bpole sitter\b"):
        if has(r"\bcareer\b|\blifetime\b|\ball recorded\b|\bacross available\b"):
            return Operation(L.GRID_FINISH_GAINS, "career_poles", "qualifying_pole_totals")
        if has(r"\bmost\b|\bcount\b|\brank\b|\bleaderboard\b|\btotal\b|\bpoles\b|\bhow many\b|\bnumber of\b"):
            return Operation(L.GRID_FINISH_GAINS, "season_poles", "qualifying_pole_totals")
        return Operation(L.GRID_FINISH_GAINS, "race_pole", "qualifying_pole")
    if has(r"\b(?:changed|changes|switched|switch|move[ds]?)\b") and has(r"\bteams?\b|\bconstructors?\b"):
        return Operation(L.SEASON_DRIVERS, "season_team_changes", "season_team_changes")
    if has(r"\bpoints?\b") and has(r"\bleader\b|\bled\b|\bmost\b|\bheads\b|\bfirst by\b") and "{driver}" not in text:
        return Operation(L.SEASON_DRIVERS, "season_gp_leader", "season_gp_points_leader")
    if has(r"\braces?\b|\bgps?\b|\bgrands? prix\b") and has(r"\bhost\w*\b|\bheld at\b|\brecorded a race at\b"):
        return Operation(L.RACE_PODIUM, "circuit_race_count", "circuit_race_count")
    if has(r"\blocat\w*\b|\bwhere is\b|\bcity\b|\bcountry\b") and has(r"\{circuit\}|\bcircuit\b"):
        return Operation(L.RACE_PODIUM, "circuit_location", "circuit_location")
    if has(r"\breliab\w*\b|\bclassified (?:entry|finish)\b|\b(?:share|fraction)\b.*\bentries\b"):
        return Operation(L.CONSTRUCTOR_PERFORMANCE, "constructor_reliability", "constructor_reliability")
    team = "{team}" in text or has(r"\bconstructor\b|\bsquad\b|\boutfit\b")
    driver = "{driver}" in text or has(r"\bhe\b|\bshe\b|\bdriver\b")
    circuit = "{circuit}" in text
    podium = has(r"\bpodiums\b|\bpodium (?:count|races|results?|total|tally|appearances?|finishes)\b|\btop (?:3|three) (?:results?|finishes|count)\b|\bever\b.*\btop three\b|\bfinish\w* in the top (?:3|three)\b")
    average_finish = has(r"\b(?:mean|average) (?:finishing? (?:position|place)|finish)\b|\bfinishing position\b.*\baverage\b")
    wins = has(r"\bwins?\b|\bwon\b|\bvictor\w*\b")
    if team and average_finish:
        return Operation(L.CONSTRUCTOR_PERFORMANCE, "constructor_average_finish", "constructor_average_finish")
    if average_finish:
        return Operation(L.DRIVER_PODIUMS, "circuit_average_finish", "driver_circuit_average_finish")
    if circuit and (driver or podium) and (podium or wins) and not team:
        return Operation(L.DRIVER_PODIUMS, "circuit_podiums" if podium else "circuit_wins",
                         "driver_circuit_podiums" if podium else None)
    if team and not driver and (podium or wins or has(r"\bpoints?\b")):
        sub = "constructor_podiums" if podium else ("constructor_wins" if wins else "constructor_points")
        return Operation(L.CONSTRUCTOR_PERFORMANCE, sub)
    if podium and not team:
        # Explicit ranges remain ranges even if start/end years are identical.
        season = text.count("{year}") == 1 and not has(r"\bcareer\b|\boverall\b|\blifetime\b|\bever\b|\bfrom\b|\bbetween\b|\bsince\b|\bbefore\b|\bafter\b")
        return Operation(L.DRIVER_SEASON_SUMMARY if season else L.DRIVER_PODIUMS,
                         "season_podiums" if season else "career_podiums")
    if driver and has(r"\bentr\w*\b|\braces entered\b") and not has(r"\b(?:gain|grid|pit)\b"):
        return Operation(L.DRIVER_SEASON_SUMMARY, "season_entries")
    if not driver and has(r"\bhow many\b|\bnumber\b|\bcount\b|\bmake up\b") and has(r"\braces?\b|\bgps?\b|\bgrand prix\b") and not wins and not has(r"\bpoints?\b|\bpodiums?\b|\bdrivers\b|\bentries\b"):
        return Operation(L.SEASON_DRIVERS, "season_race_count", "season_race_count")
    position = re.search(r"\b(?:p|position )(\d+)\b|\b(\d+)(?:st|nd|rd|th)\b", text)
    if position and int(position[1] or position[2]) > 3 or has(r"\b(?:fourth|fifth|sixth|seventh|eighth|ninth|tenth)\b"):
        return Operation(L.RACE_PODIUM, "race_position", "race_finisher")
    if has(r"\b(?:roster|drivers list)\b"):
        return Operation(L.SEASON_DRIVERS, "season_entry_list")
    return None


def template_operation(masked_text: str) -> str | None:
    op = operation(masked_text)
    return op.template_id if op else None


def missing_template(intent: L, masked_text: str) -> str | None:
    from f1_assistant.retrieval.templates import TEMPLATES
    template_id = template_operation(masked_text)
    return template_id if template_id and template_id not in TEMPLATES else None
