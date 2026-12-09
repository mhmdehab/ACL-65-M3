# Intent v3 report — 9 December 2026

Historical first-phase report. All missing templates described here have since been implemented and verified; see [the current template-completion report](template-completion.md).

V3 preserves exactly ten public intent names and the M2 graph schema. Training has 120 tagged examples (12 per intent); the frozen test has 120 core questions (12 per intent) plus 12 stateful/entity diagnostics. The v1/v2 examples and original deployment manifest are byte-for-byte unchanged. V3 uses its own deployment manifest, prototype index identity and code hashes.

**This is not a complete retrieval implementation.** Fourteen teammate-owned templates remain missing. Strict validation deliberately fails those missing operations and the six-new-family requirement: the requested widening overlaps all five actual M2 verification types, leaving only five wholly new families. These issues are not hidden behind classifier scores.

## Intent design

Each sub-question below includes training/test counts. Optional entities end in ?. Hops count graph relationship traversals, not language-model calls. Missing operations and precise definitions are in [the template handoff](intent-v3-template-handoff.md).

| Intent | PDF category | Entities | Hops | New vs M2 | Sub-questions (train/test) | Total train/test |
|---|---|---|---:|---|---|---|
| `driver_season_summary` | Driver performance | driver, season | 2 | Mixed; reuses #1 | season_points 3/3; season_wins 3/3; season_podiums 3/3; season_entries 3/3 | 12/12 |
| `driver_podiums` | Driver performance | driver, circuit?, year_range? | 2 | Mixed; reuses #4 | career_podiums 3/3; range_podiums 2/2; circuit_wins 3/3; circuit_podiums 2/2; circuit_average_finish 2/2 | 12/12 |
| `constructor_performance` | Constructor performance | constructor, year_range?, circuit? | 2 | Mixed; reuses #2 | constructor_points 3/3; constructor_wins 3/3; constructor_podiums 3/3; constructor_reliability 3/3 | 12/12 |
| `teammate_head_to_head` | Head-to-head | driver_a, driver_b, constructor?, year_range? | 2 | Mixed; reuses #3 | teammate_ahead 3/3; teammate_shared 3/3; teammate_points 3/3; teammate_season 3/3 | 12/12 |
| `race_podium` | Race and circuit facts | race?, circuit?, season?, position? | 2 | New | race_winner 3/3; race_podium 3/3; race_position 2/2; circuit_location 2/2; circuit_race_count 2/2 | 12/12 |
| `grid_finish_gains` | Qualifying and grid | race?, driver?, season? | 2 | New | race_gain 2/2; driver_gain 2/2; race_pole 2/2; season_poles 2/2; career_poles 2/2; q3_recorded 2/2 | 12/12 |
| `fastest_pit_stops` | Pit stops and strategy | race, driver? | 1 | New | pit_fastest 3/3; pit_slowest 3/3; pit_driver_list 3/3; pit_average_count 3/3 | 12/12 |
| `season_drivers` | Season and history | season, second_season? | 2 | Mixed; reuses #5 | season_entry_list 3/3; season_gp_leader 3/3; season_team_changes 3/3; season_race_count 3/3 | 12/12 |
| `out_of_scope` | Required refusal | — | 0 | New | unavailable_telemetry 3/3; unavailable_tyres 3/3; unavailable_business 3/3; non_f1 3/3 | 12/12 |
| `podium_prediction` | Required prediction | driver?, team?, circuit?, grid? | 0 | New | prediction_grid 3/3; prediction_team 3/3; prediction_circuit 3/3; prediction_hypothetical 3/3 | 12/12 |

The five M2 definitions were read directly from its PDF; `queries.txt` is absent. They cover driver season points/wins; classified-entry constructor reliability; shared-team Hamilton/Bottas finishing comparisons; Monaco starts/average finish/wins before 2020; primary-constructor changes between 2020 and 2021. See [inspection](intent-v3-inspection.md). Novel sub-questions in a mixed family do not make the entire family wholly new. Ten total labels follows M3 page 4, which conflicts with page 3's ten retrieval-type wording.

## Live graph and actual execution

Read-only inspection found 26,759 Result entries (all with grid, positionOrder and points), 10,494 Qualifying records (3,629 q3 times; 494 races, 1994–2024), 11,371 pit stops (2011–2024), 77 circuits with city/country, and Result→Driver/Constructor/Race→Season membership links. Graph results cover 1950–2024. Status links permit M2 reliability: classified entries have status Finished or beginning +, divided by all Result entries. It is not a mechanical-failure rate.

Live smoke checks pass 4/4: Lewis Hamilton has **6 wins** at Silverstone before 2020; Norris has **13 podiums in 24 recorded races** in 2024; Norris has **24 recorded entries** that season; the frozen Piastri-before-1960 case returns `no_data` and the standard no-data answer. Surname Hamilton is genuinely ambiguous with Duncan Hamilton, so the surname-only course question first asks which Hamilton. Choosing Lewis preserves Silverstone and the exclusive before-2020 bound.

Qualifying pole means Qualifying.position=1, not race-grid P1. Complete career poles are unavailable outside qualifying coverage. Recorded q3 times are measurable; true Q3 participation without a time is not exactly identifiable. Pit durations are recorded pit-lane intervals (minimum observed 12,897 ms), not stationary wheel-change times. Empty historical pit data cannot be treated as proof of zero stops.

Official championship leaders/winners cannot generally be reconstructed: standings/sprint nodes and historical scoring adjustments are absent. V3 supports a GP-only points leader concept and labels official-championship requests unavailable. Tyre compounds/pressures, telemetry, business records and live information are absent. Driver dob/nationality and recorded fastest-lap facts exist; they are never blanket-refused, but their templates are not implemented. No graph schema, creation script, or existing Cypher template changed.

## Classification measurements

Accuracy counts every abstention as an error; core classification is separate from entity resolution and retrieval. The same two benchmarks were run against the saved pre-task runtime and v3. Thresholds remain 0.70 similarity / 0.01 distinct-label margin, inherited from earlier development calibration. Deployment stays embeddings as a continuity choice made before scoring, even though v3 rules score higher. Re-selecting on this frozen test would reuse evaluation data for selection.

| Classifier | Old 60: before | Old 60: final | New 120: before | New 120: first v3 | New 120: corrected v3 |
|---|---:|---:|---:|---:|---:|
| rules | 53/60 (88.33%) | 49/60 (81.67%) | 51/120 (42.50%) | 104/120 (86.67%) | 105/120 (87.50%) |
| embeddings_deployed_hybrid | 58/60 (96.67%) | 45/60 (75.00%) | 66/120 (55.00%) | 102/120 (85.00%) | 103/120 (85.83%) |
| embeddings_pure_masked | 57/60 (95.00%) | 40/60 (66.67%) | 65/120 (54.17%) | 92/120 (76.67%) | 92/120 (76.67%) |
| embeddings_pure_unmasked | 18/60 (30.00%) | 5/60 (8.33%) | 18/120 (15.00%) | 20/120 (16.67%) | 20/120 (16.67%) |

**Old-set regression is real and retained.** Raw old accuracy drops from 53→49/60 for rules and 58→45/60 for the deployed embedding hybrid. Two old podium labels now belong to the season-summary family; old out-of-scope labels for fastest lap and pole are also invalid under the audited graph scope. Other errors include gains phrasing, entry-list phrasing and prediction confidence. These are not all explained by label changes. Passing the 44 application flows does not prove broad behavior is unchanged.

The deployed embedding classifier already used shared subject-aware statistical rules; v3 retains those overrides. Pure masked/unmasked cosine experiments are shown separately. Masking substantially improves this benchmark, but the same author wrote both splits, so these figures are not independent human generalization estimates. A future separate benchmark and development set should address residual language coverage without feeding frozen test phrases into prototypes.

First v3 scoring exposed a sprint-exclusion false refusal and a supported-fastest-lap fall-through hazard. A subsequent manual conversation check found a cached-family change on season-podium follow-ups. Four safety/state corrections were logged, without changing any training/test text, gold label, lexical intent rule or threshold. The corrected result is post-inspection regression evidence, not a fresh unbiased estimate. See [amendments](intent-v3-amendments.md). The core also includes Brabham, which can denote a driver or constructor, and Prost, which can be cross-kind; those intended gold labels do not eliminate the need to clarify entity type. This is a benchmark ambiguity to adjudicate in a future version, not silently relabel now.

## Confusion matrices

Rows are gold labels; columns are predictions. `?` is clarification. DSS=driver_season_summary, DP=driver_podiums, CP=constructor_performance, H2H=teammate_head_to_head, RP=race_podium, GFG=grid_finish_gains, PIT=fastest_pit_stops, SD=season_drivers, OOS=out_of_scope, PRED=podium_prediction. All row totals are retained; there were no component errors.

### intent-heldout-v1 — Before — rules

| Gold / predicted | DSS | DP | CP | H2H | RP | GFG | PIT | SD | OOS | PRED | ? |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| DSS | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DP | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| CP | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| H2H | 0 | 0 | 0 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| RP | 0 | 0 | 0 | 0 | 5 | 0 | 0 | 0 | 0 | 0 | 1 |
| GFG | 0 | 0 | 0 | 1 | 0 | 3 | 0 | 0 | 0 | 0 | 2 |
| PIT | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 |
| SD | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 | 0 | 2 |
| OOS | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 |
| PRED | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0 |

### intent-heldout-v1 — Before — embeddings_deployed_hybrid

| Gold / predicted | DSS | DP | CP | H2H | RP | GFG | PIT | SD | OOS | PRED | ? |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| DSS | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DP | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| CP | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| H2H | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| RP | 0 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| GFG | 0 | 0 | 0 | 0 | 0 | 5 | 0 | 0 | 0 | 0 | 1 |
| PIT | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 |
| SD | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 | 0 |
| OOS | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 |
| PRED | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 5 | 1 |

### intent-heldout-v1 — Final — rules

| Gold / predicted | DSS | DP | CP | H2H | RP | GFG | PIT | SD | OOS | PRED | ? |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| DSS | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DP | 2 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| CP | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| H2H | 0 | 0 | 0 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| RP | 0 | 0 | 0 | 0 | 5 | 0 | 0 | 0 | 0 | 0 | 1 |
| GFG | 0 | 0 | 0 | 1 | 0 | 3 | 0 | 0 | 0 | 0 | 2 |
| PIT | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 |
| SD | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 0 | 0 | 2 |
| OOS | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 4 | 0 | 1 |
| PRED | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0 |

### intent-heldout-v1 — Final — embeddings_deployed_hybrid

| Gold / predicted | DSS | DP | CP | H2H | RP | GFG | PIT | SD | OOS | PRED | ? |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| DSS | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| DP | 2 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| CP | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| H2H | 0 | 0 | 0 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| RP | 0 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 |
| GFG | 1 | 0 | 0 | 0 | 1 | 1 | 0 | 0 | 0 | 0 | 3 |
| PIT | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 |
| SD | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 5 | 0 | 0 | 1 |
| OOS | 0 | 1 | 0 | 0 | 0 | 1 | 0 | 0 | 4 | 0 | 0 |
| PRED | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 2 | 3 |

### intent-heldout-v3 — Before — rules

| Gold / predicted | DSS | DP | CP | H2H | RP | GFG | PIT | SD | OOS | PRED | ? |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| DSS | 4 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 6 |
| DP | 2 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 5 |
| CP | 1 | 0 | 3 | 0 | 1 | 0 | 0 | 0 | 2 | 0 | 5 |
| H2H | 0 | 0 | 0 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 6 |
| RP | 0 | 0 | 0 | 0 | 3 | 0 | 0 | 0 | 0 | 0 | 9 |
| GFG | 0 | 0 | 0 | 1 | 0 | 1 | 0 | 0 | 8 | 0 | 2 |
| PIT | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 0 | 0 | 0 | 4 |
| SD | 2 | 0 | 0 | 1 | 0 | 0 | 0 | 2 | 1 | 0 | 6 |
| OOS | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 9 | 0 | 3 |
| PRED | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 11 | 0 |

### intent-heldout-v3 — Before — embeddings_deployed_hybrid

| Gold / predicted | DSS | DP | CP | H2H | RP | GFG | PIT | SD | OOS | PRED | ? |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| DSS | 6 | 3 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 2 |
| DP | 2 | 7 | 0 | 0 | 0 | 1 | 0 | 0 | 1 | 0 | 1 |
| CP | 1 | 1 | 7 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 1 |
| H2H | 0 | 0 | 0 | 8 | 0 | 0 | 0 | 0 | 0 | 0 | 4 |
| RP | 0 | 0 | 0 | 0 | 7 | 1 | 0 | 0 | 0 | 0 | 4 |
| GFG | 0 | 0 | 0 | 0 | 0 | 4 | 0 | 0 | 8 | 0 | 0 |
| PIT | 0 | 0 | 0 | 0 | 0 | 1 | 6 | 0 | 0 | 0 | 5 |
| SD | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 4 | 1 | 0 | 4 |
| OOS | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 9 | 0 | 3 |
| PRED | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 8 | 3 |

### intent-heldout-v3 — Final — rules

| Gold / predicted | DSS | DP | CP | H2H | RP | GFG | PIT | SD | OOS | PRED | ? |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| DSS | 9 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 3 |
| DP | 1 | 11 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| CP | 1 | 1 | 9 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| H2H | 0 | 0 | 0 | 11 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| RP | 0 | 1 | 0 | 0 | 9 | 0 | 0 | 0 | 0 | 0 | 2 |
| GFG | 0 | 0 | 0 | 1 | 0 | 9 | 0 | 0 | 0 | 0 | 2 |
| PIT | 0 | 0 | 0 | 0 | 0 | 0 | 12 | 0 | 0 | 0 | 0 |
| SD | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 11 | 0 | 0 | 1 |
| OOS | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 12 | 0 | 0 |
| PRED | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 12 | 0 |

### intent-heldout-v3 — Final — embeddings_deployed_hybrid

| Gold / predicted | DSS | DP | CP | H2H | RP | GFG | PIT | SD | OOS | PRED | ? |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| DSS | 11 | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 |
| DP | 1 | 11 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| CP | 1 | 1 | 10 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| H2H | 0 | 0 | 0 | 11 | 0 | 0 | 0 | 0 | 0 | 0 | 1 |
| RP | 0 | 1 | 1 | 0 | 8 | 0 | 0 | 0 | 0 | 0 | 2 |
| GFG | 0 | 0 | 0 | 0 | 2 | 10 | 0 | 0 | 0 | 0 | 0 |
| PIT | 0 | 0 | 0 | 0 | 0 | 0 | 9 | 0 | 0 | 0 | 3 |
| SD | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 11 | 0 | 0 | 0 |
| OOS | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 12 | 0 | 0 |
| PRED | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 10 | 2 |

## Every final misclassification

The machine reports additionally retain every pre-change and first-run prediction/error, scores, margins and masked text, including both pure embedding experiments. No error cases were removed.

### intent-heldout-v1 — rules

| ID | Question | Gold → output |
|---|---|---|
| ho-dp-4 | Number of top-three finishes for Ralf Schumacher in 2001 | DP → DSS |
| ho-dp-5 | Did Alexander Albon get any podiums in 2020? | DP → DSS |
| ho-h2h-5 | In races they both finished for Williams, who was ahead more: Felipe Massa or Valtteri Bottas? | H2H → ? |
| ho-rp-4 | Who finished runner-up at the 2019 Bahrain Grand Prix? | RP → ? |
| ho-gfg-3 | How many positions did Lewis Hamilton make up at the 2016 Malaysian Grand Prix? | GFG → ? |
| ho-gfg-5 | Starting position versus final position at the 2017 Singapore Grand Prix | GFG → H2H |
| ho-gfg-6 | Biggest mover up the order at Interlagos in 2012 | GFG → ? |
| ho-sd-3 | Who competed in Formula 1 in 1971? | SD → ? |
| ho-sd-6 | 2018 F1 drivers | SD → ? |
| ho-oos-3 | Which driver set the fastest lap at Monaco in 2021? | OOS → ? |
| ho-oos-6 | Who qualified on pole for the 2023 Japanese Grand Prix? | OOS → GFG |

### intent-heldout-v1 — embeddings_deployed_hybrid

| ID | Question | Gold → output |
|---|---|---|
| ho-dp-4 | Number of top-three finishes for Ralf Schumacher in 2001 | DP → DSS |
| ho-dp-5 | Did Alexander Albon get any podiums in 2020? | DP → DSS |
| ho-h2h-2 | Teammate record: Pierre Gasly vs Yuki Tsunoda | H2H → ? |
| ho-gfg-1 | Who gained the most places at the 2021 Russian Grand Prix? | GFG → RP |
| ho-gfg-2 | Show each driver's places gained or lost at the 2015 Hungarian Grand Prix | GFG → ? |
| ho-gfg-3 | How many positions did Lewis Hamilton make up at the 2016 Malaysian Grand Prix? | GFG → DSS |
| ho-gfg-5 | Starting position versus final position at the 2017 Singapore Grand Prix | GFG → ? |
| ho-gfg-6 | Biggest mover up the order at Interlagos in 2012 | GFG → ? |
| ho-sd-3 | Who competed in Formula 1 in 1971? | SD → ? |
| ho-oos-3 | Which driver set the fastest lap at Monaco in 2021? | OOS → DP |
| ho-oos-6 | Who qualified on pole for the 2023 Japanese Grand Prix? | OOS → GFG |
| ho-pred-1 | Predict if Oscar Piastri will be on the podium at the 2024 Italian Grand Prix. | PRED → ? |
| ho-pred-3 | How likely is a podium for Alexander Albon at the 2023 Canadian Grand Prix? | PRED → RP |
| ho-pred-4 | Use the prediction model: Max Verstappen at the 2024 Chinese Grand Prix, starting P1 | PRED → ? |
| ho-pred-6 | Hypothetical scenario: starting 12th with a 5-place grid penalty, what is the podium chance? | PRED → ? |

### intent-heldout-v3 — rules

| ID | Question | Gold → output |
|---|---|---|
| v3-driver_season_summary-01 | What GP point total belongs to Ascari for 1953? | DSS → ? |
| v3-driver_season_summary-05 | 1992 Patrese race win count | DSS → ? |
| v3-driver_season_summary-10 | How often did Brabham enter a race during 1966? | DSS → ? |
| v3-driver_podiums-07 | prost victories at interlagos across all years | DP → DSS |
| v3-constructor_performance-04 | How many victories are recorded for Brabham in 1966? | CP → DSS |
| v3-constructor_performance-07 | Count Sauber driver podium finishes over 2007 through 2009 | CP → ? |
| v3-constructor_performance-09 | How often did Ligier finish in the top three in its recorded history? | CP → DP |
| v3-teammate_head_to_head-05 | How many GPs had both Trulli and Schumacher driving for Toyota? | H2H → ? |
| v3-race_podium-01 | Which driver won at Buenos Aires in 1956? | RP → DP |
| v3-race_podium-02 | 1968 belgian GP victor | RP → ? |
| v3-race_podium-03 | Who took first place in the 2013 Indian Grand Prix | RP → ? |
| v3-grid_finish_gains-01 | Which driver improved most from starting grid to result at the 2014 German GP? | GFG → ? |
| v3-grid_finish_gains-03 | How many grid places did Perez recover at Sakhir in 2020? | GFG → ? |
| v3-grid_finish_gains-04 | Compare Ocon's grid and finish in the 2023 Las Vegas GP | GFG → H2H |
| v3-season_drivers-01 | Who appears among the drivers that entered the 1961 season? | SD → ? |

### intent-heldout-v3 — embeddings_deployed_hybrid

| ID | Question | Gold → output |
|---|---|---|
| v3-driver_season_summary-01 | What GP point total belongs to Ascari for 1953? | DSS → SD |
| v3-driver_podiums-07 | prost victories at interlagos across all years | DP → DSS |
| v3-constructor_performance-04 | How many victories are recorded for Brabham in 1966? | CP → DSS |
| v3-constructor_performance-09 | How often did Ligier finish in the top three in its recorded history? | CP → DP |
| v3-teammate_head_to_head-04 | Give the shared race count for Fisichella and Kovalainen | H2H → ? |
| v3-race_podium-01 | Which driver won at Buenos Aires in 1956? | RP → DP |
| v3-race_podium-07 | Identify the P8 finisher at the 2017 Spanish Grand Prix | RP → ? |
| v3-race_podium-09 | In which country and city can I find the Buddh circuit? | RP → ? |
| v3-race_podium-11 | What is the total of recorded Grands Prix hosted at Adelaide? | RP → CP |
| v3-grid_finish_gains-02 | largest positions gained at suzuka 2007 | GFG → RP |
| v3-grid_finish_gains-06 | who took pole in austin 2015 | GFG → RP |
| v3-fastest_pit_stops-04 | Whose recorded pit visit lasted the longest in Bahrain 2016? | PIT → ? |
| v3-fastest_pit_stops-08 | Which laps and durations appear for Bottas stops at Sochi 2019? | PIT → ? |
| v3-fastest_pit_stops-12 | mean number of stops at the 1964 British GP counting drivers with none | PIT → ? |
| v3-season_drivers-01 | Who appears among the drivers that entered the 1961 season? | SD → DSS |
| v3-podium_prediction-04 | For a Williams driver, estimate the chance of a top-three finish | PRED → ? |
| v3-podium_prediction-12 | hypothetical podium chance with no inputs chosen | PRED → ? |

## Validation and regressions

Strict validator: 20/22 checks pass. It exits **1**, because `six_wholly_new_vs_m2` and `all_required_retrieval_operations_implemented` are unmet. All category, multihop, multi-entity, per-intent/sub-question coverage, balance, hash/freeze, exact overlap and refusal/threshold checks pass. No train/test pair has token-Jaccard ≥0.60; this is a lexical check, not proof of semantic independence. All v1/v2 preservation hashes match.

Pytest: before **418 tests + 72 subtests** passed; final **439 tests + 72 subtests** pass, with the same two encoder deprecation warnings. Fifteen obsolete assertions were updated for the required family/refusal changes; engine-information refusal remains. The original 44-case offline/live flows pass **44/44 before and after**. A temporary race-count-rule regression (38/44) was fixed before benchmark scoring, and its evidence is retained. Following the logged safety corrections, the live flows again pass 44/44 and the new live smoke checks pass 4/4. An additional regression test preserves the season-podium family on year-only follow-ups.

Stateful/entity diagnostics — rules: **12/12**.
Stateful/entity diagnostics — embeddings_deployed_hybrid: **11/12**.
- `missing-race`: expected known family race_podium; actual clarification/None (uncertain_classification). It still safely asks for clarification, but does not retain a provisional race_podium family.

The optional LLM intent prompt is built from the same v3 descriptions and one example per sub-question, with strict label parsing. The existing application has no LLM intent-classifier path: its LLMs generate grounded answers. No third classifier accuracy or live LLM classification call is claimed. The prompt builder is available for a future integration; generation behavior is unchanged.

## Reproduce and hand off

```powershell
.\.venv\Scripts\python.exe scripts/inspect_intent_graph.py --output evaluation/results/new-graph-audit.json
.\.venv\Scripts\python.exe scripts/validate_intent_v3.py --output evaluation/results/new-validation.json
.\.venv\Scripts\python.exe scripts/evaluate_intent_v3.py --output evaluation/results/new-comparison.json
.\.venv\Scripts\python.exe scripts/check_intent_v3_live.py --output evaluation/results/new-live-smoke.json
.\.venv\Scripts\python.exe -m pytest -q
```

Use new output filenames: authoring, audit and evaluation tools create files exclusively. Do not rerun authoring to overwrite the frozen set. Validation's exit 1 is intentional until the handoff and novelty conflict are resolved. The exact pre-change uncommitted runtime/config snapshot remains locally under ignored `.cache/intent-v3-before`; its hashes and outputs are preserved in the before-classifiers report. Historical published v1 numbers are not substituted for measurements of the actual pre-task v2 working tree.

[Final machine comparison](../evaluation/results/intent-v3-release-classifiers.json) · [Before comparison](../evaluation/results/intent-v3-before-classifiers.json) · [First v3 comparison](../evaluation/results/intent-v3-after-classifiers.json) · [Validation](../evaluation/results/intent-v3-validation-complete.json) · [Live smoke](../evaluation/results/intent-v3-live-smoke.json) · [Template contracts](intent-v3-template-handoff.md) · [Frozen hashes](../evaluation/datasets/intent-v3-freeze.json)

Changes are grouped by the six requested steps on Milestone3. A separate prerequisite commit preserves the relevant pre-existing uncommitted constructor revision that v3 depends on; unrelated user edits remain unstaged. No remote push or schema mutation was performed.
