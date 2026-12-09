# All graph templates implemented

The two reported questions now retrieve graph facts and produce grounded answers:

- **Which drivers changed teams between 2020 and 2021?** Six drivers changed primary constructor: Carlos Sainz (McLaren → Ferrari), Daniel Ricciardo (Renault → McLaren), Esteban Ocon (Renault → Alpine F1 Team), Lance Stroll (Racing Point → Aston Martin), Sebastian Vettel (Ferrari → Aston Martin), and Sergio Pérez (Racing Point → Red Bull).
- **How reliable was Williams between 2014 and 2021?** 266 classified finishes / 320 Result entries = **0.83125 (83.125%)**. Classified means status exactly `Finished` or beginning `+`; this is not a mechanical-failure rate.

All eight public graph intent families now have executable Cypher for their catalogued sub-questions. There are **27 registered public retrieval templates: the original ten (including two helpers/replay templates) plus 17 new operations**. The two remaining public labels retain their existing routes: out_of_scope refuses without querying absent data, and podium_prediction uses the saved M1 models and pre-race support queries. No placeholder Cypher is used for those routes.

The **Evidence & query** expander displays actual retrieved subgraphs for `race_podium`, `race_finisher`, `qualifying_pole`, `race_fastest_lap`, `grid_finish_gains`, `fastest_pit_stops`, `season_drivers`, and `season_team_changes`. Each includes a drawing, node and edge tables, and relationship statements. Paths travel with the displayed rows and are excluded from the answer's scalar columns; aggregate counts, averages, rates and comparisons remain values/tables. Season participation shows one representative race entry per driver; team changes show one entry for each selected primary constructor and season. Both scopes are labeled explicitly, and their totals still use all matching records. No relationships are inferred from matching names.

The broader subgraphs were checked against the live database and source CSVs: 45 base retrieval cases, 24 extended-template cases ([report](../evaluation/results/subgraph-template-verified.json)), and 13 synthetic reduction edge cases. Classifier rules, prototypes, thresholds and frozen test data were unchanged; the v3 deployment manifest records updated retrieval implementation hashes.

Generation evaluation now uses the fresh `evaluation/results/qa-gold-v5.json` capture for the same 44 QA cases, with current query paths and provenance. Earlier captures are preserved.

| Public intent | Available templates |
|---|---|
| driver_season_summary | driver_season_summary, driver_statistics; driver_podiums for one-season podiums; driver_biography for birth/nationality facts |
| driver_podiums | driver_podiums, driver_statistics for circuit wins, driver_circuit_podiums, driver_circuit_average_finish |
| constructor_performance | constructor_performance, constructor_reliability, constructor_average_finish; legacy constructor_season_points retained |
| teammate_head_to_head | teammate_head_to_head, teammate_points |
| race_podium | race_podium, race_finisher, circuit_location, circuit_race_count, race_fastest_lap |
| grid_finish_gains | grid_finish_gains, qualifying_pole, qualifying_pole_totals, qualifying_q3_recorded |
| fastest_pit_stops | fastest_pit_stops, pit_average_count |
| season_drivers | season_drivers, season_gp_points_leader, season_team_changes, season_race_count |

The implementations are in [extended_templates.py](../src/f1_assistant/retrieval/extended_templates.py). All are fixed, parameterized, read-only queries with named output columns and bounded display. IDs, years, finish positions and flags are validated before database access. User messages never become Cypher text.

## Integration

Operation-specific entity profiles allow circuit facts without a race/year, aggregate qualifying queries without a specific GP, and team changes across exactly two seasons. Missing entities and ambiguous surnames still clarify. Constructor-only reliability semantics resolve Williams as the constructor, while surname-only driver queries retain ambiguity. Teammate surname clarification now keeps the other named driver rather than dropping that slot.

An internal operation is retained in requested semantics, so year-only and driver-only follow-ups keep the statistic and replace the appropriate entities. Parameters are bound through the registry, checked again when constructing evidence, and read by deterministic answers or the unchanged grounded-generation prompt. Explicit implemented-operation rules extend the deployed embedding hybrid; the optional pure-cosine comparison remains separate.

Streamlit compares the current deployment-manifest hash with the session's runtime revision and reloads stale runtime resources without deleting the conversation. This addresses sessions created before these templates existed. UI tests exercise both reported questions and verify that a runtime refresh preserves history.

Public constructor_reliability uses **all entries** as its denominator. The prediction-support query with the same internal name keeps its original **known-status entries** denominator and strict pre-race cutoff. The registries and binders remain separate, and public retrieval rejects cutoff parameters. Existing prediction behavior and saved models are unchanged.

## Data definitions and edge cases

- Primary team = constructor with the most Result entries for a driver in each of the two seasons. Ties use lower constructorId. Only drivers entered in both seasons are compared; renamed constructor IDs count as changes, as required by M2.
- Driver circuit starts are distinct driver/race pairs after excluding Did not qualify, Did not prequalify and Withdrew. Average finish uses the remaining Result.positionOrder values, including shared-drive records and classified retirements.
- Teammate points are aggregated per driver/race/constructor before comparison; join multiplicity does not multiply points.
- Qualifying poles use Qualifying.position=1, not Result.grid=1. Tied leaders are selected before truncation. Only recorded qualifying coverage is claimed.
- Q3 counts mean sessions with a recorded q3 time. A missing Q3 time does not prove failure to reach Q3. A known qualifying sample with zero recorded Q3 times returns zero; no qualifying records returns no data.
- Average pit stops divide recorded stops by distinct entered drivers, including zero-stop drivers. A race with no PitStop records returns no data rather than an inferred zero. The 2021 Italian GP independently verifies 22 stops / 20 drivers = 1.1 stops per driver.
- The season points leader is explicitly GP-only. Official championship standings/winners remain unavailable from this schema; absent sprints and historical scoring rules are not invented.
- Unknown seasons and empty driver/circuit ranges return no data. All new queries use the original M2 labels, properties and relationship directions; no schema or graph write was performed.

## Verification

[Live report](../evaluation/results/template-completion-live-oracle.json): **24/24** end-to-end checks pass through the deployed understanding component, parameter binding, Neo4j retrieval, evidence construction and deterministic answers. Every new template is covered. Successful numeric/name results also pass independently grouped CSV checks, including reliability, primary-team tie rules, teammate sums, tied pole leaders, average-stop denominator, and recorded-zero Q3 counts. Four probes verify unavailable data returns no data.

The original 44-case application flows pass **44/44 offline and 44/44 live**. The new [qa-gold-v4 capture](../evaluation/results/qa-gold-v4.json) records current retrieval-source hashes; its legacy snapshot rows are identical to v3. V1/v2 examples, the frozen v3 catalog/training/test data and all earlier evidence remain unchanged. Old tests asserting that templates were unavailable were updated to require the matching executable template, not another statistic.

The full suite passes **503 tests plus 72 subtests**, including the two Streamlit regressions; [pytest evidence](../evaluation/results/template-completion-tests.xml) is retained. The only remaining strict PDF validation failure is the previously documented **six wholly new intent families** conflict. [Current validation](../evaluation/results/template-completion-validation.json) passes **22/23 checks**; every required retrieval operation and all 17 resolution/output contracts pass. The catalog's original `missing` status fields are frozen historical design data; the validator now checks the actual executable registry and profiles rather than those old status strings.

| Classifier | Prior v3, 120 questions | After template integration, same 120 questions | Old 60-question set after integration |
|---|---:|---:|---:|
| Rules | 105/120 (87.50%) | 105/120 (87.50%) | 49/60 (81.67%) |
| Deployed embedding hybrid | 103/120 (85.83%) | 108/120 (90.00%) | 45/60 (75.00%) |
| Pure masked embeddings | 92/120 (76.67%) | 92/120 (76.67%) | 40/60 (66.67%) |

[Updated classifier results](../evaluation/results/template-completion-classifiers.json) include confusion matrices, every prediction/error, and unchanged thresholds. These are continuing regression measurements after the explicit template-completion request, not a fresh independent generalization estimate. The frozen tests and prototypes were not edited. Stateful diagnostics remain 12/12 for rules and 11/12 for the hybrid; the latter safely clarifies a missing-race question without assigning a provisional family. Existing old-benchmark limitations and regressions remain documented in the [historical v3 report](intent-v3-report.md).

Run from the repository root, using new output paths:

```powershell
.\.venv\Scripts\python.exe scripts/check_completed_templates.py --output evaluation/results/new-template-live-check.json
.\.venv\Scripts\python.exe scripts/check_stage6.py --live --output evaluation/results/new-legacy-flow-check.json
.\.venv\Scripts\python.exe scripts/validate_intent_v3.py --output evaluation/results/new-template-validation.json
.\.venv\Scripts\python.exe -m pytest -q
```

Validation still exits 1 for the unrelated strict novelty conflict. Live checks require the configured Neo4j database and make no LLM calls. Output files are created exclusively; existing frozen results are never overwritten.
