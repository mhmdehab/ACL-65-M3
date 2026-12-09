"""Live-audited refusal evidence, independent of similarity and missing templates."""


def audited_unsupported(previous: dict[str, str]) -> dict[str, str]:
    patterns = dict(previous)
    # These broad v2 families included facts present in the live graph.
    for key in ("finishing_statistics", "qualifying", "biography", "incidents", "retirements",
                "laps_overtakes", "field_forecast", "causal", "lap_times", "schedule_media"):
        patterns.pop(key, None)
    patterns.update({
        "biography_private": r"\bmarried\b|\bwife\b|\bgirlfriend\b|\bheight\b|\bhow tall\b|\bchildren\b",
        "lap_by_lap": r"\b(?:every|each|all) lap times?\b|\blap by lap\b",
        "race_control": r"\bsafety cars?\b|\bred flags?\b|\byellow flags?\b|\bpenalt(?:y|ies)\b|\bstewards?\b",
        "overtake_events": r"\bovertak\w*\b|\blaps led\b",
        "live_schedule_media": r"\bnext race\b|\bupcoming\b|\blive schedule\b|\btickets?\b|\bbroadcast\w*\b|\bwhere (?:can|to) (?:i )?watch\b",
        "telemetry": patterns["telemetry"] + r"|\bsteering\b|\bbrak\w*\b",
        "business": patterns["business"] + r"|\bsponsor\w*\b",
        "strategy_tyres": patterns["strategy_tyres"] + r"|\btyre pressures?\b|\btire pressures?\b",
    })
    # The standings rule remains: no standings/sprint nodes, no complete official
    # scoring rules. Explicit GP-only points rankings are graph-supported.
    patterns["standings"] = (
        r"\bofficial (?:championship |drivers |constructors )?(?:standings|champion|points leader)\b"
        r"|\b(?:world|drivers|constructors) (?:champions?|championships?|titles?)\b"
        r"|\b(?:won|win|wins|winning|clinch\w*) the (?:\w+ )?(?:championship|title)\b"
        r"|\bchampionship (?:winners?|positions?|tables?|titles?)\b"
    )
    return patterns
