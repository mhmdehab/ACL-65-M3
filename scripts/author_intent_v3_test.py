"""One-time test authoring. Never regenerate after evaluation; log any amendment.

Core is 120 questions (12 per public label). Diagnostics test stateful handling
separately so abstaining on ambiguous entities is not scored as an intent error.
"""
import hashlib
import json
from pathlib import Path

from build_intent_v3 import write_new

CORE = {
"driver_season_summary": """
season_points|What GP point total belongs to Ascari for 1953?
season_points|1969 stewart points tally
season_points|I'd like the points credited to Hulkenberg in 2019
season_wins|How many victories are recorded for Andretti in 1978?
season_wins|1992 Patrese race win count
season_wins|Did Ricciardo win any GPs during 2014
season_podiums|List the number of top-three finishes earned by Hunt in 1976
season_podiums|bottas 2017 season podium total
season_podiums|What is Gasly's podium tally for 2020?
season_entries|How often did Brabham enter a race during 1966?
season_entries|Give me the number of GP entries for Kubica in 2010
season_entries|tsunoda races entered 2024
""",
"driver_podiums": """
career_podiums|Over all available seasons, what is Reutemann's podium tally?
career_podiums|Has Maldonado ever recorded a top three finish?
career_podiums|schumacher lifetime podiums
range_podiums|Between 2004 and 2007, how many podium results went to Heidfeld?
range_podiums|patrese top three count 1988 through 1991
circuit_wins|Before the 2019 season, how often had Mansell won at Silverstone?
circuit_wins|prost victories at interlagos across all years
circuit_wins|Count wins at Monaco for Alonso after 2004
circuit_podiums|How many podium appearances did Coulthard make at Barcelona?
circuit_podiums|berger top three finishes at hockenheim
circuit_average_finish|At Estoril, what finishing position did Senna average?
circuit_average_finish|mean finish for Webber in Shanghai
""",
"constructor_performance": """
constructor_points|What GP point total belongs to Vanwall for 1958?
constructor_points|1982 renault points tally
constructor_points|I'd like the points credited to redbull in 2019
constructor_wins|How many victories are recorded for Brabham in 1966?
constructor_wins|1992 benetton race win count
constructor_wins|Did Brawn win any GPs during 2009
constructor_podiums|Count Sauber driver podium finishes over 2007 through 2009
constructor_podiums|mercedes amg podium results from 2017 until 2019
constructor_podiums|How often did Ligier finish in the top three in its recorded history?
constructor_reliability|For Jordan in 1999, what fraction of entries have a classified finish?
constructor_reliability|measure mclaren reliability across 2001 through 2005
constructor_reliability|How reliably did Tyrrell finish between 1970 and 1973?
""",
"teammate_head_to_head": """
teammate_ahead|Among shared-team races, who placed ahead more: Jones or Reutemann?
teammate_ahead|At Ferrari did Alesi beat Berger on finishing order more often?
teammate_ahead|massa bottas compare finishes as teammates
teammate_shared|Give the shared race count for Fisichella and Kovalainen
teammate_shared|How many GPs had both Trulli and Schumacher driving for Toyota?
teammate_shared|peterson andretti races together in the same team
teammate_points|For shared races at McLaren, compare Coulthard and Hakkinen GP scores
teammate_points|Which teammate collected more points, Gasly or Tsunoda?
teammate_points|Kubica versus Heidfeld points when paired in one team
teammate_season|Limit the team-mate comparison of Villeneuve and Pironi to 1982
teammate_season|alonso vandoorne head to head season 2017
teammate_season|How did teammates Russell and Bottas compare in 2020?
""",
"race_podium": """
race_winner|Which driver won at Buenos Aires in 1956?
race_winner|1968 belgian GP victor
race_winner|Who took first place in the 2013 Indian Grand Prix
race_podium|Name the top 3 finishers from the 1995 Pacific GP
race_podium|I want the podium order at Istanbul in 2010
race_podium|Who came home on the podium at the 2022 Dutch GP?
race_position|Identify the P8 finisher at the 2017 Spanish Grand Prix
race_position|Who was classified fifth in the 2004 French GP?
circuit_location|In which country and city can I find the Buddh circuit?
circuit_location|estoril circuit location please
circuit_race_count|What is the total of recorded Grands Prix hosted at Adelaide?
circuit_race_count|How often has the graph recorded a race at Sepang?
""",
"grid_finish_gains": """
race_gain|Which driver improved most from starting grid to result at the 2014 German GP?
race_gain|largest positions gained at suzuka 2007
driver_gain|How many grid places did Perez recover at Sakhir in 2020?
driver_gain|Compare Ocon's grid and finish in the 2023 Las Vegas GP
race_pole|Name the qualifying pole winner for the 2011 Korean Grand Prix
race_pole|who took pole in austin 2015
season_poles|Which driver tops the recorded pole count for 1998?
season_poles|2009 qualifying poles leaderboard
career_poles|Across available qualifying records who secured pole most often?
career_poles|Hamilton all recorded poles total
q3_recorded|Count Sainz qualifying sessions with a Q3 time during 2019
q3_recorded|How often is a q3 time recorded for Stroll in 2023?
""",
"fastest_pit_stops": """
pit_fastest|At the 2017 Mexican GP, whose pit visit had the minimum recorded time?
pit_fastest|quickest pitstop in budapest 2015
pit_fastest|Find the shortest pit-lane stop from the 2024 Singapore GP
pit_slowest|Whose recorded pit visit lasted the longest in Bahrain 2016?
pit_slowest|maximum pit stop duration for the 2018 German Grand Prix
pit_slowest|find slowest pitstop suzuka 2014
pit_driver_list|Give each of Ricciardo's pit visits at the 2021 Italian GP
pit_driver_list|Which laps and durations appear for Bottas stops at Sochi 2019?
pit_driver_list|kimi pitstops at spa 2012
pit_average_count|Divide the total pit stops at Monza 2020 by the number of drivers entered
pit_average_count|How many stops per entered driver on average in Monaco 2022?
pit_average_count|mean number of stops at the 1964 British GP counting drivers with none
""",
"season_drivers": """
season_entry_list|Who appears among the drivers that entered the 1961 season?
season_entry_list|Give the roster of drivers with entries during 2002
season_entry_list|show 2024 drivers list
season_gp_leader|On GP points alone, which driver heads the 1979 totals?
season_gp_leader|Find the 2021 points leader using only Grand Prix results
season_gp_leader|Who is first by summed race points in 2015 excluding sprint results?
season_team_changes|Compare 2012 with 2013 and name drivers whose primary constructor changed
season_team_changes|Which returning drivers switched their main team from 1989 to 1990?
season_team_changes|team changes between seasons 2022 2023
season_race_count|How many recorded races make up 1970?
season_race_count|1954 grand prix count
season_race_count|Give the number of races run during the 2008 season
""",
"out_of_scope": """
unavailable_telemetry|Fetch the steering trace from Verstappen's opening lap
unavailable_telemetry|What throttle percentage did Piastri apply in turn seven?
unavailable_telemetry|Show the brake pedal pressure data for Gasly
unavailable_tyres|Were the tyres on Ricciardo's car hard or medium at lap twenty?
unavailable_tyres|Which compound was fitted to Bottas before the safety car?
unavailable_tyres|Give the cold tyre pressures used by Aston Martin
unavailable_business|What annual salary did Hakkinen receive at McLaren?
unavailable_business|How valuable is Ferrari's sponsorship agreement?
unavailable_business|I'd like to read Piastri's contract termination clauses
non_f1|How can I bake a chocolate cake?
non_f1|Calculate the square root of 625
non_f1|Who is the president of Brazil?
""",
"podium_prediction": """
prediction_grid|Starting P7, what podium probability would you give Sainz?
prediction_grid|Forecast Hulkenberg making the podium from the front row
prediction_grid|grid 12 only, estimate podium probability
prediction_team|For a Williams driver, estimate the chance of a top-three finish
prediction_team|I have only the constructor Ferrari; predict a podium result
prediction_team|podium forecast redbull entry
prediction_circuit|Can you estimate Albon's podium likelihood at Zandvoort?
prediction_circuit|In Budapest how likely is a podium for Piastri?
prediction_circuit|predict at imola, no driver picked yet
prediction_hypothetical|Suppose Prost drove for mercedes amg from P5; estimate his podium odds
prediction_hypothetical|If Vettel started last in a McLaren at Monza, predict his podium probability
prediction_hypothetical|hypothetical podium chance with no inputs chosen
""",
}

DIAGNOSTICS = [
    dict(id="follow-year", text="And in 2020?", previous="How many points did Norris score in 2019?", gold_label="driver_season_summary", expected_status="ready", expected_parameters={"driver_id":846,"season":2020}),
    dict(id="follow-driver", text="What about Norris?", previous="Hamilton points in 2020", gold_label="driver_season_summary", expected_status="ready", expected_parameters={"driver_id":846,"season":2020}),
    dict(id="follow-bare-year", text="2021?", previous="Bottas wins in 2019", gold_label="driver_season_summary", expected_status="ready", expected_parameters={"driver_id":822,"season":2021}),
    dict(id="ambiguous-driver", text="Schumacher podiums across his career", gold_label="driver_podiums", expected_status="clarification"),
    dict(id="missing-driver", text="How many points in 1980?", gold_label="driver_season_summary", expected_status="clarification"),
    dict(id="missing-race", text="Who won the GP?", gold_label="race_podium", expected_status="clarification"),
    dict(id="empty-scope", text="How many wins did Piastri have at Silverstone before 1960?", gold_label="driver_podiums", expected_status="ready", live_expected="no_data"),
    dict(id="partial-prediction", text="predict podium grid 9", gold_label="podium_prediction", expected_status="prediction_handoff"),
    dict(id="no-new-intent", text="What about Norris?", previous="Fastest pit stop at the 2020 Italian GP", gold_label="fastest_pit_stops", expected_status="ready"),
    dict(id="official-champion", text="Who won the championship in 1988?", gold_label="out_of_scope", expected_status="refused"),
    dict(id="supported-birth-fact", text="When was Senna born?", gold_label="clarification", expected_status="clarification", note="Graph has dob; no biography template. Never refuse."),
    dict(id="typo", text="verstapen podiums overall", gold_label="driver_podiums", expected_status="clarification", note="Unknown typo should not guess a canonical driver."),
]


def main():
    items = []
    for label, block in CORE.items():
        for number, line in enumerate(block.strip().splitlines(), 1):
            sub, text = line.strip().split("|", 1)
            items.append(dict(id=f"v3-{label}-{number:02}", text=text, gold_label=label,
                              subquestion=sub, tags=[sub]))
    name = "evaluation/datasets/intent-heldout-v3.json"
    write_new(name, dict(schema_version=3, dataset_id="intent-heldout-v3", split="heldout", frozen=True,
        provenance="Agent-authored separately from prototypes before first v3 scoring. No result-driven edits permitted without amendment log.",
        items=items, diagnostics=DIAGNOSTICS))
    root = Path(__file__).resolve().parents[1]
    names = [name, "config/intent-examples-v3.json", "config/intent-catalog-v3.json",
             "config/intent-examples-v1.json", "config/intent-examples-v2.json"]
    write_new("evaluation/datasets/intent-v3-freeze.json", dict(version=1,
        frozen_before_scoring=True, sha256={p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in names},
        amendments=[], policy="Keep tests unchanged after viewing scores. Append amendment records with reason, old/new hash and first affected run if a correction is essential."))
    print(f"Frozen {len(items)} balanced core questions and {len(DIAGNOSTICS)} diagnostics")


if __name__ == "__main__":
    main()
