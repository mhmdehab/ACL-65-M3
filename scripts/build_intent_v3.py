"""Author the v3 design/training artifacts once. No evaluation imports or tuning.

The test authoring lives in a separate script. Existing files are never replaced.
"""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def write_new(name, data):
    path = ROOT / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


# sub-question: (template, implementation status, live graph evidence)
DESIGN = {
    "driver_season_summary": ("Driver performance", ["driver", "season"], 2, [1],
        "A driver's season GP points, wins, podiums or recorded race entries. Single-season podium totals belong here; career/range/circuit statistics use driver_podiums.", {
            "season_points": ("driver_season_summary", "existing", "Result.points"),
            "season_wins": ("driver_season_summary", "existing", "Result.positionOrder = 1"),
            "season_podiums": ("driver_podiums", "adaptation_needed", "Result.positionOrder in 1..3; season bounds"),
            "season_entries": ("driver_season_summary", "existing", "distinct Result-linked Race"),
        }),
    "driver_podiums": ("Driver performance", ["driver", "circuit?", "year_range?"], 2, [4],
        "A driver's recorded career/range podiums, circuit wins or podiums, and average finish at a circuit. Circuit filters take priority over generic win/season rules.", {
            "career_podiums": ("driver_podiums", "existing", "Result -> Race"),
            "range_podiums": ("driver_podiums", "existing", "Result -> Race -> Season"),
            "circuit_wins": ("driver_statistics", "existing", "Result -> Race -> Circuit"),
            "circuit_podiums": ("driver_circuit_podiums", "missing", "Result -> Race -> Circuit"),
            "circuit_average_finish": ("driver_circuit_average_finish", "missing", "Result.positionOrder and Status; M2 start exclusions"),
        }),
    "constructor_performance": ("Constructor performance", ["constructor", "year_range?", "circuit?"], 2, [2],
        "Constructor GP points, race wins, driver podium finishes or classified-entry reliability over recorded seasons/ranges. Constructor identity is an ID; renamed teams are separate.", {
            "constructor_points": ("constructor_performance", "existing", "Result.points"),
            "constructor_wins": ("constructor_performance", "existing", "distinct winning Race"),
            "constructor_podiums": ("constructor_performance", "existing", "driver/race podium finishes"),
            "constructor_reliability": ("constructor_reliability", "missing", "HAS_STATUS: Finished or starts with + / all Result entries"),
        }),
    "teammate_head_to_head": ("Head-to-head", ["driver_a", "driver_b", "constructor?", "year_range?"], 2, [3],
        "Two drivers in shared races for the same constructor: finishing comparison, shared-race count, GP points comparison or a one-season comparison.", {
            "teammate_ahead": ("teammate_head_to_head", "existing", "shared Race and Constructor, positionOrder"),
            "teammate_shared": ("teammate_head_to_head", "existing", "distinct shared Race"),
            "teammate_points": ("teammate_points", "missing", "Result.points restricted to shared team/race"),
            "teammate_season": ("teammate_head_to_head", "existing", "shared Race -> Season"),
        }),
    "race_podium": ("Race and circuit facts", ["race?", "circuit?", "season?", "position?"], 2, [],
        "GP winner, full podium, finisher at position N, circuit city/country, or count of races hosted by a circuit. Circuit facts do not require a race/year.", {
            "race_winner": ("race_podium", "existing", "Result.positionOrder = 1"),
            "race_podium": ("race_podium", "existing", "Result.positionOrder in 1..3"),
            "race_position": ("race_finisher", "missing", "Result.positionOrder; existing podium only returns P1..3"),
            "circuit_location": ("circuit_location", "missing", "Circuit.circuit_loc/circuit_country"),
            "circuit_race_count": ("circuit_race_count", "missing", "Race -> Circuit"),
        }),
    "grid_finish_gains": ("Qualifying and grid", ["race?", "driver?", "season?"], 2, [],
        "Race or driver grid-to-finish gains, qualifying pole sitter, recorded season/career poles, or recorded Q3-time appearances. Qualifying P1 is not grid P1; missing Q3 time does not prove non-appearance.", {
            "race_gain": ("grid_finish_gains", "existing", "Result.grid - Result.positionOrder; grid > 0"),
            "driver_gain": ("grid_finish_gains", "existing", "driver-filtered Result"),
            "race_pole": ("qualifying_pole", "missing", "Qualifying.position = 1; coverage 1994..2024, partial"),
            "season_poles": ("qualifying_pole_totals", "missing", "Qualifying -> Race -> Season"),
            "career_poles": ("qualifying_pole_totals", "missing", "recorded qualifying only, not true all-time record"),
            "q3_recorded": ("qualifying_q3_recorded", "missing", "Qualifying.q3 IS NOT NULL, timed Q3 records only"),
        }),
    "fastest_pit_stops": ("Pit stops and strategy", ["race", "driver?"], 1, [],
        "Fastest or slowest recorded pit-lane stop, a driver's stop list, or average number of stops per entered driver (including zero). Not stationary wheel-change time.", {
            "pit_fastest": ("fastest_pit_stops", "existing", "min PitStop.milliseconds > 0"),
            "pit_slowest": ("fastest_pit_stops", "existing", "max over complete race stop rows"),
            "pit_driver_list": ("fastest_pit_stops", "existing", "PitStop -> Driver and Race"),
            "pit_average_count": ("pit_average_count", "missing", "distinct Result drivers denominator; optional PitStop count"),
        }),
    "season_drivers": ("Season and history", ["season", "second_season?"], 2, [5],
        "Season entry list, GP-only points leader, primary-team changes between two seasons or number of races held. Official championship leader/winner cannot generally be recovered from this graph.", {
            "season_entry_list": ("season_drivers", "existing", "Result -> Race -> Season"),
            "season_gp_leader": ("season_gp_points_leader", "missing", "sum Result.points; explicitly excludes sprints/dropped-score rules"),
            "season_team_changes": ("season_team_changes", "missing", "most entries per driver/season, tie lower constructorId; M2 #5"),
            "season_race_count": ("season_race_count", "missing", "count distinct Race -> Season"),
        }),
    "out_of_scope": ("Required refusal", [], 0, [],
        "Explicit unavailable telemetry, tyre-compound data, business records, official championship standings or unrelated non-F1 requests. Missing entities, zero rows and low similarity require clarification, never refusal.", {
            "unavailable_telemetry": (None, "refusal", "no telemetry properties"),
            "unavailable_tyres": (None, "refusal", "no tyre/compound records"),
            "unavailable_business": (None, "refusal", "no salary/contract records"),
            "non_f1": (None, "refusal", "outside graph domain"),
        }),
    "podium_prediction": ("Required prediction", ["driver?", "team?", "circuit?", "grid?"], 0, [],
        "Podium probability from partial grid, team or circuit information, hypothetical scenarios, or an underspecified prediction. Route to the existing editable pre-race feature form; do not fabricate probabilities.", {
            "prediction_grid": (None, "handoff", "existing M1 form"),
            "prediction_team": (None, "handoff", "existing M1 form"),
            "prediction_circuit": (None, "handoff", "existing M1 form"),
            "prediction_hypothetical": (None, "handoff", "existing M1 form"),
        }),
}

TRAIN = {
"driver_season_summary": """
season_points|fangio points 1955
season_points|Could you give me Clark's GP score for 1963
season_points|How many Grand Prix points did Norris collect in 2021
season_wins|wins by Lauda during 1977
season_wins|What was Piquet's victory tally in the 1983 season?
season_wins|alonso 2006 wins please
season_podiums|How many podiums did Leclerc get in 2022?
season_podiums|russell podium count 2023
season_podiums|Count Prost's top three results for the 1985 season
season_entries|How many races did Moss enter in 1958?
season_entries|entries for Villeneuve in 1997
season_entries|How many GPs did he enter that season
""",
"driver_podiums": """
career_podiums|Across his recorded career, how often did Scheckter reach the podium?
career_podiums|berger lifetime podium total
career_podiums|How many podium results has she had overall
range_podiums|Count Hakkinen podiums from 1997 through 2000
range_podiums|Top three finishes for Perez between 2012 and 2016
circuit_wins|How many wins did Hamilton have at Silverstone before 2020?
circuit_wins|senna wins at monaco
circuit_wins|How many times has Vettel won at Monza since 2008
circuit_podiums|alonso podiums at suzuka over his career
circuit_podiums|Count Barrichello's podium results in Sao Paulo
circuit_average_finish|What was Button's average finish at Spa?
circuit_average_finish|raikkonen mean finishing position in melbourne
""",
"constructor_performance": """
constructor_points|mclaren points 1984
constructor_points|How many Grand Prix points did redbull collect in 2018
constructor_points|GP points for mercedes amg during 2020
constructor_wins|wins by ferrari during 1977
constructor_wins|What was Lotus's victory tally in the 1963 season?
constructor_wins|williams 1996 wins please
constructor_podiums|How many podiums did Cooper get between 1959 and 1960?
constructor_podiums|Count Renault driver podium finishes from 2003 to 2006
constructor_podiums|tyrrell podiums for all recorded years
constructor_reliability|How reliable was Williams between 2014 and 2021?
constructor_reliability|ferrari classified entry fraction 1998 to 2004
constructor_reliability|What share of mercedes amg entries finished in 2015?
""",
"teammate_head_to_head": """
teammate_ahead|Which teammate finished ahead more often: Prost or Lauda at McLaren?
teammate_ahead|senna berger ahead count as team mates
teammate_ahead|Compare the finishing order of Ocon and Alonso at Alpine
teammate_shared|How many races did Clark and Hill share as teammates?
teammate_shared|Shared starts for Vettel and Webber with redbull
teammate_shared|How often were Button and Barrichello in the same race for the same team?
teammate_points|Compare GP points for Hamilton and Rosberg in their shared Mercedes races
teammate_points|As teammates, did Sainz or Norris earn more points?
teammate_points|alonso massa team mate points comparison
teammate_season|In 1988 compare teammates Senna and Prost
teammate_season|perez verstappen head to head 2022 only
teammate_season|Show the 1996 Hill versus Villeneuve teammate record
""",
"race_podium": """
race_winner|who won the 1957 german GP
race_winner|Winner in Montreal in 2014 please
race_winner|Which driver took victory at the 1982 Monaco GP?
race_podium|Give the three podium finishers at the 1979 French Grand Prix
race_podium|suzuka 2000 podium line up
race_podium|Who occupied the podium in Baku in 2017?
race_position|Who finished in position 7 at the 2021 Bahrain GP?
race_position|sixth place at monza 1991
circuit_location|Where is the Kyalami circuit located?
circuit_location|Which city and country is Zandvoort in
circuit_race_count|How many races has Silverstone hosted in the graph?
circuit_race_count|count GPs held at imola
""",
"grid_finish_gains": """
race_gain|Who made the biggest grid to finish gain at the 1999 European GP?
race_gain|most places gained melbourne 2013
driver_gain|What was Alonso's grid to finish improvement in Valencia in 2012?
driver_gain|norris places gained at sochi 2020
race_pole|Who qualified on pole for the 2003 Malaysian GP?
race_pole|pole sitter suzuka 2018
season_poles|Who had the most recorded qualifying poles in 2007?
season_poles|rank drivers by pole positions in 2022
career_poles|Who has the most career poles in the recorded qualifying data?
career_poles|vettel lifetime recorded pole count
q3_recorded|How many recorded Q3 times did Ricciardo have in 2016?
q3_recorded|ocon timed q3 appearances 2021
""",
"fastest_pit_stops": """
pit_fastest|Which stop had the shortest recorded duration at the 2012 Canadian GP?
pit_fastest|fastest pitstop monza 2022
pit_fastest|quickest pit lane visit at the 2019 British GP
pit_slowest|Find the longest pit stop at the 2016 Chinese GP
pit_slowest|slowest stop in baku 2023
pit_slowest|Which driver spent longest on a recorded stop at the 2020 Austrian GP?
pit_driver_list|Show all Massa pit stops at the 2015 Brazilian GP
pit_driver_list|alonso pitstop list singapore 2013
pit_driver_list|When did Norris pit during the 2024 Miami GP?
pit_average_count|What was the average number of pit stops per entered driver in Bahrain 2018?
pit_average_count|Mean pit visits per driver at Spa in 2021 including zero stops
pit_average_count|average stops per driver at that GP
""",
"season_drivers": """
season_entry_list|Name everyone with a race entry in 1952
season_entry_list|drivers who raced in 1974
season_entry_list|Can I get the 1993 season entry list?
season_gp_leader|Who led on Grand Prix points alone in 1967?
season_gp_leader|2018 GP only points leader excluding sprints
season_gp_leader|Which driver scored the most GP points during 2023?
season_team_changes|Which drivers changed primary teams between 2020 and 2021?
season_team_changes|primary constructor changes 1995 to 1996
season_team_changes|Who switched teams from 2006 to 2007 in the recorded entries?
season_race_count|How many races were held in the 1950 season?
season_race_count|number of GPs in 1986
season_race_count|count races in that season
""",
"out_of_scope": """
unavailable_telemetry|Show throttle traces for Leclerc around Spa
unavailable_telemetry|How hard did Alonso brake into turn one at Monza?
unavailable_telemetry|Compare steering angle telemetry for the two cars
unavailable_tyres|Which tyre compounds did Norris use in Miami?
unavailable_tyres|redbull tyre pressures at silverstone
unavailable_tyres|How old were the soft tyres on Hamilton's final stint?
unavailable_business|What salary did Senna earn in 1993?
unavailable_business|How much sponsorship money does McLaren receive?
unavailable_business|Show the financial clauses in Russell's contract
non_f1|give me a lentil soup recipe
non_f1|Who won the tennis tournament yesterday?
non_f1|translate hello into Arabic
""",
"podium_prediction": """
prediction_grid|norris p4 predict podium
prediction_grid|What is Alonso's podium probability starting sixth?
prediction_grid|Estimate Leclerc's podium chance from grid 2
prediction_team|Predict a podium for a redbull driver
prediction_team|Can a mercedes amg entry make the top three? Give a probability
prediction_team|Podium likelihood for an Alpine car please
prediction_circuit|predict perez at monaco
prediction_circuit|How likely is Russell to reach the podium in Montreal?
prediction_circuit|Estimate podium probability for Suzuka with no driver specified
prediction_hypothetical|What if Button started third in a Ferrari, predict his podium chance
prediction_hypothetical|Hypothetically move Senna to Williams at Spa and predict a top three
prediction_hypothetical|poduim prediction with only grid 8 available
""",
}


def main():
    import sys
    if "--design-only" in sys.argv:
        intents = {}
        for label, (category, entities, hops, m2, description, operations) in DESIGN.items():
            intents[label] = dict(category=category, entities=entities, hops=hops, m2_queries=m2,
                wholly_new_vs_m2=not bool(m2), description=description,
                subquestions={key: dict(template_id=v[0], status=v[1], graph_evidence=v[2]) for key, v in operations.items()})
        write_new("config/intent-catalog-v3.json", dict(version="intent-catalog-v3", intents=intents,
            reliability_definition="Result-entry share whose Status.status is Finished or starts with +; not mechanical reliability",
            new_vs_m2_policy="Wholly new families exclude every family overlapping an M2 verification query; mixed families are reported separately."))
        return
    examples, annotations = {}, {}
    for label, block in TRAIN.items():
        rows = [line.strip().split("|", 1) for line in block.strip().splitlines()]
        examples[label] = [text for _, text in rows]
        annotations[label] = [dict(subquestion=sub, text=text) for sub, text in rows]
    write_new("config/intent-examples-v3.json", dict(version="intent-examples-v3", examples=examples,
        annotations=annotations, purpose="Balanced, sub-question-tagged design-authored training set; no benchmark scores used.",
        provenance="Written before v3 heldout evaluation. Same author designed both splits; independence is lexical, not independent human authorship.",
        entity_type_pairs=[dict(driver="wins by Lauda during 1977", constructor="wins by ferrari during 1977"),
            dict(driver="What was Piquet's victory tally in the 1983 season?", constructor="What was Lotus's victory tally in the 1963 season?")]))


if __name__ == "__main__":
    main()
