"""Direct readings of the same evidence used by grounded prompts."""
from .evidence import Snapshot


REFUSAL = "I do not have the knowledge to answer that question."
NO_DATA = "The knowledge graph has no data for the requested scope."
DATABASE_ERROR = "The knowledge graph could not be queried."


def selection(context):
    """Return requested rows and any limitation on interpreting that selection."""
    rows, request = context["rows"], context["requested"]
    if positions := request["finish_positions"]:
        selected = [row for row in rows if row["Finish"] in positions]
        missing = sorted(set(positions) - {row["Finish"] for row in selected})
        note = "No returned finish for " + ", ".join(f"P{p}" for p in missing) + "." if missing else ""
        return selected, note
    if rows and request["extremum"]:
        if context["scope"]["truncated"] and not context["parameters"]["extreme_only"]:
            return [], "The returned list is incomplete, so the requested extreme cannot be established."
        column = "Places_Gained" if context["intent"] == "grid_finish_gains" else "Recorded_Duration_ms"
        choose = max if request["extremum"] == "maximum" else min
        extreme = choose(row[column] for row in rows)
        return [row for row in rows if row[column] == extreme], ""
    return rows, ""


def _row(context, row):
    from .extended_fallbacks import row_answer
    extended = row_answer(context, row)
    if extended is not None:
        return extended
    intent = context["intent"]
    if intent in ("driver_season_summary", "driver_statistics"):
        wanted = context["requested"]["statistics"] or ("points", "wins")
        stats = []
        if "points" in wanted:
            stats.append(f"{row['GP_Points']} Grand Prix points")
        if "wins" in wanted:
            stats.append(f"{row['Wins']} wins")
        if "entries" in wanted:
            stats.append(f"{row['Entries']} race entries")
        prefix = f"In {row['Season']}, " if "Season" in row else ""
        circuit = context["entities"].get("circuit")
        location = f" at {circuit['name']}" if circuit else ""
        return f"{prefix}{row['Driver']} recorded {' and '.join(stats)}{location}."
    if intent == "driver_podiums":
        return f"{row['Driver']} recorded {row['Podium_Races']} podiums across {row['Races_With_Data']} recorded races."
    if intent == "constructor_performance":
        wanted = context["requested"]["statistics"] or ("points", "wins")
        columns = {"points": ("GP_Points", "Grand Prix points"), "wins": ("Wins", "wins"),
                   "podiums": ("Podium_Finishes", "driver podium finishes"),
                   "podium_races": ("Podium_Races", "races with a podium")}
        stats = [f"{row[columns[name][0]]} {columns[name][1]}" for name in wanted]
        circuit = context["entities"].get("circuit")
        location = f" at {circuit['name']}" if circuit else ""
        return f"{row['Constructor']} recorded {' and '.join(stats)}{location}."
    if intent == "constructor_season_points":
        return f"In {row['Season']}, {row['Constructor']} scored {row['GP_Points']} Grand Prix points across {row['Entries']} entries."
    if intent == "teammate_head_to_head":
        a, b = (context["entities"][slot]["name"] for slot in ("driver_a", "driver_b"))
        return (f"In {row['Shared_Races']} shared races for {row['Constructor']}, "
                f"{a} finished ahead {row['Driver_A_Ahead']} times and {b} finished ahead "
                f"{row['Driver_B_Ahead']} times, with {row['Ties']} ties.")
    if intent == "race_podium":
        return f"{row['Race']} ({row['Date']}), P{row['Finish']}: {row['Driver']} ({row['Constructor']})."
    if intent == "grid_finish_gains":
        return f"{row['Driver']} went from grid {row['Grid']} to P{row['Finish']} ({row['Places_Gained']:+} places)."
    if intent == "fastest_pit_stops":
        return f"{row['Driver']} recorded {row['Recorded_Duration_ms']} ms at stop {row['Stop']} on lap {row['Lap']}."
    if intent == "season_drivers":
        return f"{row['Driver']} ({row['GP_Entries']} Grand Prix entries)."
    raise ValueError("Unsupported graph intent")


def qa_answer(snapshot: Snapshot) -> str:
    context = snapshot.context
    if context["status"] == "no_data":
        return NO_DATA
    if context["status"] == "database_error":
        return DATABASE_ERROR
    rows, limitation = selection(context)
    parts = []
    params, scope = context["parameters"], context["scope"]
    if params.get("start_year") is not None:
        parts.append(f"Seasons {params['start_year']} through {params['end_year']}.")
    elif "start_year" in params:
        parts.append("Across all recorded data." if not context["intent"].startswith('driver_')
                     else "Across the recorded career data.")
    if context["intent"] == "season_drivers":
        parts.append(f"Drivers in {params['season']}:")
    if context['intent'] == 'season_team_changes' and rows:
        parts.append(f"Between {params['season_a']} and {params['season_b']}, {rows[0]['Drivers_Changed']} drivers changed primary constructor.")
    if context["intent"] in ("fastest_pit_stops", "grid_finish_gains"):
        race = context["entities"]["race"]
        parts.append(f"{race['name']} ({race['race_date']}):")
    parts.extend(_row(context, row) for row in rows)
    if limitation:
        parts.append(limitation)
    if scope["truncated"]:
        parts.append(f"The retrieval returned {len(context['rows'])} of {scope['total_matching_rows']} matching rows.")
    parts.extend(scope["notes"])
    return " ".join(parts)


def prediction_answer(snapshot: Snapshot) -> str:
    c = snapshot.context
    outcome = "podium" if c["predicted_podium"] else "non-podium"
    parts = [f"{c['model']} estimated a {c['probability']:.2%} chance of a podium. "
             f"With its {c['threshold']:.2%} threshold, the prediction is {outcome}."]
    for key, direction in (("positive", "raised"), ("negative", "lowered")):
        if c[key]:
            factors = ", ".join(f"{x['label']} ({x['contribution']:+.3g})" for x in c[key])
            parts.append(f"These features {direction} the model's estimate: {factors}.")
    if c["positive"] or c["negative"]:
        parts.append("The numbers are changes on the model's log-odds scale. "
                     "Larger absolute values mean a stronger push in that direction.")
    else:
        parts.append("Every local feature contribution was zero.")
    return " ".join(parts)
