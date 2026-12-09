# Intent v3 inspection (9 December 2026)

Read both local assignment PDFs: M3 pages 2–4 and M2 pages 2–4. No `queries.txt` submission exists in this checkout. The five M2 verification definitions are:

1. Per-driver 2021 GP points and wins.
2. Constructor reliability in 2014–2021, at least 100 entries: classified status `Finished` or beginning `+`, divided by all Result entries.
3. Hamilton/Bottas shared-constructor races and finishing head-to-head.
4. Monaco before 2020: distinct starts (exclude Did not qualify, Did not prequalify, Withdrew), average positionOrder and wins over remaining Result nodes; at least five starts.
5. Primary-constructor changes from 2020 to 2021. Most Result entries determines primary team; ties use lower constructorId; compare IDs including renamed teams.

Live read-only audit: `evaluation/results/intent-v3-graph-audit.json`, reproducible with `scripts/inspect_intent_graph.py`. Qualifying.position and q3 exist; a recorded q3 time is measurable, but missing q3 does not prove failure to reach Q3. Qualifying pole and race grid P1 are different statistics. Qualifying coverage is partial, so career poles always mean recorded qualifying data. PitStop milliseconds measure recorded pit-lane duration, not stationary wheel-change time. Status-based reliability follows M2's explicit definition, not mechanical failure rate. Team membership can be inferred per race and grouped per season.

There are no standings, sprint-result or lap-time nodes. Result includes fastestLapTime, fastestLapSpeed and rank: fastest-lap questions must not be blanket-labelled unsupported. Official championship standings cannot generally be reconstructed from GP-only points (sprints, dropped scores and historical rules). Only a GP-only points leader is supported without adding data. Telemetry, tyre compounds, salaries, live schedules and incident narratives are absent. Driver birth dates and nationality exist and must not be called unavailable.

The request's widened families overlap five M2 types: driver_season_summary (1), constructor_performance (2), teammate_head_to_head (3), driver_podiums (4), season_drivers (5). Thus only five families are wholly new, counting the required prediction and refusal families. Eight graph families have new sub-questions, but this is not six wholly new families. Validation must expose this conflict. M3 page 3 says ten question types while page 4 counts prediction/refusal within ten; retain exactly the ten names as requested.

Initial baseline: 418 pytest tests and 72 subtests pass, with two encoder deprecation warnings. Offline and live 44-case flows are captured separately. The working tree already had extensive uncommitted constructor/entity/runtime changes. Initial sources/config were copied to the ignored `.cache/intent-v3-before` for faithful before/after measurement; no credentials copied. Historical v1/v2 artifacts remain untouched.
