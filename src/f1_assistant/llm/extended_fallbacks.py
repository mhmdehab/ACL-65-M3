"""Direct readings of additional graph rows; no provider or external knowledge."""


def row_answer(context, row):
    intent = context['intent']
    if intent == 'driver_circuit_podiums':
        return f"{row['Driver']} recorded {row['Podium_Races']} podiums at {row['Circuit']} across {row['Races_With_Data']} races with data."
    if intent == 'driver_circuit_average_finish':
        return f"{row['Driver']} averaged classified position {row['Avg_Finish']:.3f} at {row['Circuit']}, with {row['Starts']} starts and {row['Wins']} wins."
    if intent == 'constructor_average_finish':
        return f"{row['Constructor']} averaged classified position {row['Avg_Finish']:.3f} across {row['Entries']} recorded entries."
    if intent == 'constructor_reliability':
        text = (f"{row['Constructor']} had {row['Classified']} classified finishes in {row['Entries']} race entries: "
                f"reliability {row['Reliability']:.5f} ({row['Reliability']:.3%}).")
        if row['Entries_Missing_Status']:
            text += f" {row['Entries_Missing_Status']} entries have no recorded status and remain in the denominator."
        return text
    if intent == 'teammate_points':
        a, b = (context['entities'][slot]['name'] for slot in ('driver_a', 'driver_b'))
        return (f"In {row['Shared_Races']} shared races for {row['Constructor']}, {a} scored "
                f"{row['Driver_A_GP_Points']} GP points and {b} scored {row['Driver_B_GP_Points']} GP points.")
    if intent == 'race_finisher':
        return f"{row['Race']} ({row['Date']}), P{row['Finish']}: {row['Driver']} ({row['Constructor']})."
    if intent == 'circuit_location':
        return f"{row['Circuit']} is in {row['City']}, {row['Country']}."
    if intent == 'circuit_race_count':
        return f"{row['Circuit']} hosted {row['Races_Held']} recorded races in this scope."
    if intent == 'qualifying_pole':
        return f"{row['Driver']} ({row['Constructor']}) qualified on pole at the {row['Race']} ({row['Date']})."
    if intent == 'qualifying_pole_totals':
        return f"{row['Driver']} had {row['Recorded_Poles']} recorded qualifying poles across {row['Qualifying_Entries']} qualifying records."
    if intent == 'qualifying_q3_recorded':
        return f"{row['Driver']} had {row['Recorded_Q3_Times']} sessions with a recorded Q3 time across {row['Qualifying_Entries']} qualifying records."
    if intent == 'pit_average_count':
        return (f"At the {row['Race']} ({row['Date']}), {row['Recorded_Stops']} recorded stops across "
                f"{row['Entered_Drivers']} entered drivers give {row['Average_Stops_Per_Entered_Driver']:.3f} stops per driver on average.")
    if intent == 'season_gp_points_leader':
        return f"{row['Driver']} led the {row['Season']} Grand Prix-only points totals with {row['GP_Points']} points."
    if intent == 'season_team_changes':
        if row['Driver'] is None:
            return 'No drivers changed primary constructor between these recorded seasons.'
        return f"{row['Driver']}: {row['Old_Constructor']} → {row['New_Constructor']}."
    if intent == 'season_race_count':
        return f"The {row['Season']} season has {row['Races_Held']} recorded races."
    if intent == 'race_fastest_lap':
        lap = f" on lap {row['Fastest_Lap']}" if row['Fastest_Lap'] is not None else ''
        speed = f", {row['Fastest_Lap_Speed']} km/h" if row['Fastest_Lap_Speed'] is not None else ''
        return f"{row['Driver']} recorded {row['Fastest_Lap_Time']}{lap}{speed} at the {row['Race']} ({row['Date']})."
    if intent == 'driver_biography':
        question = context['question'].casefold()
        parts = []
        if 'nationality' not in question or any(w in question for w in ('born', 'birth')):
            parts.append(f"{row['Driver']} was born on {row['Date_Of_Birth']}." if row['Date_Of_Birth'] else f"No birth date is recorded for {row['Driver']}.")
        if 'nationality' in question:
            parts.append(f"{row['Driver']}'s recorded nationality is {row['Nationality']}." if row['Nationality'] else f"No nationality is recorded for {row['Driver']}.")
        return ' '.join(parts)
    return None
