# Milestone 3 implementation plan

**UI redesign, 7 December 2026:** the user approved the reference-based **Huksha** design. The former Pit Wall AI name is superseded. The implementation uses charcoal surfaces and red accents, compact navigation, and a bottom composer with both answer-model selectors. Desktop verification is in scope; mobile checks were explicitly skipped by the user. Functional requirements below remain unchanged.

**Stage 6 update, 7 December 2026:** the Streamlit application, session orchestration, validation and JSONL persistence are implemented. Offline and live application QA each pass 39/44 cases; five existing classifier/entity failures remain documented for Stage 7. The approved Huksha redesign passes desktop browser checks and three UI regression tests; mobile checks were skipped by request. See [Stage 6 handoff](docs/stage6.md), [integration verification](docs/stage6-verification.json), and [redesign verification](docs/huksha-ui-verification.json). Stages 7–8 remain outstanding; no human ratings or live LLM benchmark results were fabricated.

**Stages 1–5 are complete for their planned scope.** The malformed Groq `choices` fix preserves both chat columns and validated usage; both column orders pass real-SDK regression tests. Member 4 owns persistence of `prompt_too_large` and `component_error` during Stage 6. The six live smoke responses and earlier verification results remain preserved. [Review items and acceptance tests](docs/stage5.md#open-review-items) · [V3 verification](docs/stage5-verification-v3.json)

Stages 6–8 cover application integration, the full benchmark, the measured improvement experiment and submission. Prior stage records preserve the original classifier results and limitations. [Stage 1](docs/stage1.md) · [Stage 2](docs/stage2.md) · [Stage 3](docs/stage3.md) · [Stage 4](docs/stage4.md)

Planning baseline: finalized 2 December 2026 after reading all three milestone descriptions, inspecting the notebook and saved models, checking the live graph, and confirming the product choices with the user.

## 1. Objective and confirmed decisions

### Open follow-up: S4-01 — capability guard and evaluation generalization

Status: **open; deferred at the user's request on 6 December 2026**. Address during
Stage 7 improvement work, before final quality claims. Stage 4 deliverables are
complete, but this defect and evaluation limitation remain unresolved.

- [ ] Narrow the shared betting pattern in `classification/capabilities.py` so
  ordinary words such as "better" and "between" do not trigger refusal. The
  frozen comparison falsely refused two supported teammate questions in both
  classifiers (`ho-h2h-1`, `ho-h2h-6`).
- [ ] Add regression coverage for supported teammate wording and genuine betting
  requests; verify both classifiers use the corrected guard consistently.
- [ ] Strengthen evaluation with fresh, independently authored/reviewed questions
  and varied phrasing. Review overlap after entity/year masking as well as exact
  text overlap: some v1 questions become equivalent after masking, limiting
  claims about unfamiliar paraphrases.
- [ ] Preserve all v1 inputs, configuration and first-run results. Version the
  corrected implementation/configuration and evaluation artifacts. Treat v1 as
  regression evidence after its errors inform fixes; use a fresh held-out set
  for a new unbiased accuracy claim and report both versions honestly.

Acceptance: the false refusals are covered by passing regression tests, genuine
unsupported betting requests remain refused, and a versioned comparison records
accuracy, false refusals, unsupported acceptances, clarifications and dataset
limitations. No assignment accuracy threshold is specified; this does not imply
the current defect is acceptable or that 91.67% predicts real-world accuracy.

Evidence: [Stage 4 results and limitations](docs/stage4.md),
`evaluation/results/stage4/heldout-v1/`, and
`evaluation/results/stage4/overlap-review.json`.

Build a Formula 1 Graph-RAG assistant with two Streamlit views: grounded question answering and podium prediction with live explanations. Deliver the application, evaluation scripts and datasets, report, and run instructions by the assignment deadline of **10 December 2026, 23:59**.

| Decision         | Confirmed choice                                                                                                     |
| ---------------- | -------------------------------------------------------------------------------------------------------------------- |
| Intent count     | Eight graph question types, plus `out_of_scope` and `podium_prediction`: ten labels total.                           |
| Classification   | Compare rules against local embedding similarity on the same labels and test questions.                              |
| Podium models    | Let users select among all three main 23-feature M1 models.                                                          |
| LLM provider     | Groq free tier: `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`.                                     |
| Prediction modes | Historical entries from the M1 modeling window, plus manual hypothetical scenarios.                                  |
| Prefilling       | Use available pre-race records, then clearly marked training-derived defaults; the user reviews and presses Predict. |
| Ownership        | Member 1–4 placeholders following the M3 allocation.                                                                 |

**Intent-count interpretation:** M3 page 3 suggests ten retrieval types, but page 4 explicitly counts out-of-scope and prediction toward ten. The user selected page 4's interpretation. Do not silently increase the label count. Six of the eight retrieval types below are new relative to the M2 verification questions.

The application must preserve the existing graph schema and saved podium pipelines. Do not retrain models, refit preprocessing, generate Cypher with an LLM, or add standings to the graph. No photo, screenshot, voice, or natural-language chart-generation feature is required; the prescribed graph drawing and SHAP plots are required.

## 2. Verified starting point

### Existing assets

- `Milestone 1/acl-65-m1.ipynb` contains cleaning, feature construction, model selection, explanation setups, global SHAP findings, and inference examples.
- `Milestone 1/models/final_inference_models.joblib` contains the three final pipelines, ordered feature lists, three-race form window, and validation-selected thresholds. Use this bundle for application inference.
- The individual baseline bundles contain matching pipelines but retain threshold **0.5**. Their pipeline hashes match the final bundle; reuse their training-period metadata and XAI setup, not their thresholds.
- `Milestone 1/models/final_test_predictions.csv` provides saved prediction outputs for regression verification after reconstructing the input features.
- The separate `historical_1950` experiment uses 19 features and different splits. It is outside the selected application scope.
- The 14 CSVs under the two milestone folders are identical. Use the M1 data directory as the feature-construction source and preserve both supplied directories.
- `Milestone 2/Create_kg.py` supplies the exact graph labels, properties, and relationship directions. The configured local Neo4j database is reachable and has **51,113 nodes and 163,510 relationships**.
- Graph race results cover **13 May 1950 through 8 December 2024**. The main M1 modeling table covers **2006–2024**, with 7,893 driver–race rows and 23 predictors according to the notebook.
- The M2 `queries.txt` submission is absent. The five verification-question definitions in its PDF are sufficient to document which M3 intents are new; do not invent a claim that the original query file was inspected.

| Podium model                           | Final threshold | Fitting period                          | Live explanation                                                                        |
| -------------------------------------- | --------------: | --------------------------------------- | --------------------------------------------------------------------------------------- |
| Logistic regression                    |           0.235 | 2006–2019                               | Linear SHAP with the full transformed fitting background.                               |
| Histogram gradient boosting            |           0.410 | 2006–2019                               | TreeSHAP on the classifier's raw score.                                                 |
| Shallow neural network, early stopping |           0.280 | 2006–2017; stopping selection 2018–2019 | Permutation SHAP on logit probability, 100 transformed fitting-background rows, seed 0. |

All three explanations use **log-odds**, as in M1. For the NN, preserve `max_evals = 10 * (2 * 23 + 1) = 470`. Reorder transformed contributions back to the original feature order before display. Global SHAP findings use the original 2020–2021 validation rows.

The existing Python 3.12 environment loads the artifacts successfully. Record and pin the working artifact dependencies: scikit-learn 1.9.1, NumPy 2.5.5, pandas 3.1.2, joblib 1.6.0, and the remaining tested runtime dependencies. SHAP 0.54.1 and Neo4j driver 6.4.1 are installed. Resolve new UI/embedding/API dependencies around artifact compatibility, then record the tested versions.

## 3. Architecture and module boundaries

Use a small Python package with separate preprocessing, retrieval, prediction, LLM, session, and evaluation modules. Keep Streamlit rendering separate from business logic; a web backend or orchestration framework is unnecessary.

```mermaid
flowchart TD
    A[Chat message] --> B[Session and pending clarification]
    B --> C[Intent classification and entity resolution]
    C --> D{Route}
    D -->|Missing or ambiguous| E[Clarification in the same conversation]
    E --> B
    D -->|Unsupported| F[Refusal; preserve session cache]
    D -->|Graph question| G[Parameterised Cypher]
    KG[(Existing Neo4j graph)] --> G
    G --> H[Bounded evidence and retrieval trace]
    H --> I[Identical prompt/context to two selected LLMs]
    I --> J[Side-by-side answers or deterministic fallback]
    D -->|Prediction| K[Editable prefilled prediction form]
    CSV[(M1 CSVs and feature builder)] --> K
    M[Manual scenario] --> K
    K --> L[Validate and press Predict]
    L --> N[Selected saved pipeline and threshold]
    N --> O[Probability, class, and live SHAP]
    KG --> P[Supporting facts strictly before scored date]
    O --> Q[Grounded explanation and local plot]
    P --> Q
```

Define shared typed records before splitting implementation work:

- **Intent decision:** label or clarification status, classifier identity, scores/margin where applicable, and decision reason. Clarification is a processing status, not an eleventh intent.
- **Resolved entities:** canonical IDs and display names, driver slots for comparisons, constructor, circuit, race, season/date scope, and provenance (`message` or `cache`). Preserve unresolved candidates for clarification.
- **Retrieval result:** template ID, query, parameters, named rows, scope/coverage metadata, result status, and optional actual nodes/edges for graph rendering.
- **Prediction request/result:** the exact ordered 23-feature row, field provenance, selected ML model, optional race/driver identity and cutoff date; probability, threshold, class, SHAP base/contributions, and separately fetched actual finish.
- **LLM result/turn log:** provider/model ID, prompt version/style, answer, success/fallback status, latency, token usage, and links to the shared evidence snapshot.

Do not put database passwords or API credentials in any of these records. Normalize Neo4j dates, nodes, and relationships into explicit serializable values before prompting or logging. Persist application turn logs as JSONL; keep evaluation artifacts separate and version their inputs.

## 4. Graph intents and retrieval behavior

The examples below explain the routes; they are not the held-out evaluation set. Each intent must support at least four genuinely different questions with different entities or scopes.

| Label                       | Required inputs and supported scope                                             | Named output                                                    | Example                                                        | Relation to M2              |
| --------------------------- | ------------------------------------------------------------------------------- | --------------------------------------------------------------- | -------------------------------------------------------------- | --------------------------- |
| `driver_season_summary`     | Driver and season; requested points, wins, or both                              | Driver, Season, GP_Points, Wins, Entries                        | How many points did Hamilton score in 2021?                    | Reuses verification type 1. |
| `driver_podiums`            | Driver; career scope or explicitly requested year/range                         | Driver, Podium_Races, Races_With_Data, Scope                    | How many career podiums does Leclerc have in this dataset?     | New.                        |
| `constructor_season_points` | Constructor and season                                                          | Constructor, Season, GP_Points, Entries                         | How many points did Ferrari score in 2022?                     | New.                        |
| `teammate_head_to_head`     | Two drivers; optional constructor and year/range                                | Constructor, Shared_Races, Driver_A_Ahead, Driver_B_Ahead, Ties | Who finished ahead more often, Norris or Ricciardo at McLaren? | Reuses verification type 3. |
| `race_podium`               | Grand Prix name and year, or circuit and year resolving to one race             | Race, Date, Driver, Constructor, Finish                         | Who was on the 2019 German Grand Prix podium?                  | New.                        |
| `grid_finish_gains`         | Race identity; optional driver filter                                           | Driver, Grid, Finish, Places_Gained                             | Who gained the most places at Monza in 2021?                   | New.                        |
| `fastest_pit_stops`         | Race identity; optional driver filter                                           | Driver, Stop, Lap, Recorded_Duration_ms                         | What was the fastest recorded pit stop in Qatar in 2023?       | New.                        |
| `season_drivers`            | Season                                                                          | Driver_ID, Driver, GP_Entries                                   | Which drivers participated in 2021?                            | New.                        |
| `out_of_scope`              | A recognized unsupported request                                                | Fixed refusal; no graph trace                                   | What is the weather forecast?                                  | Required separate route.    |
| `podium_prediction`         | Supplied driver/race/features; unresolved fields handled by the prediction form | Prediction-view handoff                                         | Predict Norris at the 2024 Miami Grand Prix.                   | Required separate route.    |

This covers driver performance, constructor performance, head-to-head, race/circuit facts, qualifying/grid, pit stops, and season/history. At least three templates traverse two or more hops; driver season, constructor season, race podium, and season drivers naturally do so. Several types require multiple entities.

Retrieval rules:

- Use explicit M2 property names, including `constructor_name`, `circuit_name`, and `circuit_loc`. Preserve `(Result)-[:BY_DRIVER]->(Driver)`, fact-to-race directions, and race-to-season/circuit directions.
- Execute allowlisted, parameterised, read-only templates. Pass canonical IDs and typed date/year values; never concatenate user text into Cypher.
- Return named columns, stable ordering, and an aggregation or `LIMIT`. Use a bounded 100-row ceiling for list queries and expose truncation; compute aggregate totals before limiting display rows.
- Graph points are sums of Grand Prix `Result.points`; explicitly exclude sprints and do not describe the totals as official championship standings.
- Count driver podiums by distinct race with a qualifying podium result. Preserve the scope of the source graph, including historical shared drives; do not double-count a driver's race.
- For teammate comparisons, collapse duplicate result records to one best `positionOrder` per driver/race/constructor before comparing. Count only shared races for the same constructor and report ties separately.
- Grid gains use `grid - positionOrder` for recorded positive grid positions. Exclude raw grid 0 from this comparison and explain that exclusion. Use race classification, not qualifying position.
- Pit-stop answers describe the dataset's recorded duration in milliseconds/seconds. Do not equate this measure with stationary tyre-change time. Exclude missing/nonpositive durations.
- For maximum/minimum questions, preserve tied winners within the display ceiling and disclose any truncation. Do not arbitrarily drop a tied record.
- Distinguish zero events from no evidence: a driver's recorded season with zero wins is a valid zero; no matching driver-season result rows means no data. Carry an observation count through aggregate templates to make this distinction.
- A supported query with no results produces a deterministic no-data answer without calling the LLM. Unsupported capabilities, including unsupported F1 questions, produce an out-of-scope refusal without a retrieval trace.
- Return an actual bounded evidence subgraph for race-podium answers. Display its drawing, node table, edge table, and relationship statements as well as the answer rows. Scalar/aggregate answers show their values and rows without inventing a graph.
- Add internal supporting-fact templates for driver record at a circuit and constructor classified-finish reliability. These are prediction evidence helpers, not extra intent labels. Apply `Race.date < $cutoff_date` to every historical fact used for a prediction; define reliability as Finished or a status starting with `+`, separately from M1 mechanical-failure form.

## 5. Classification, entities, and conversation state

Member 1 implements the two classifiers and entity extraction; Member 4 owns session integration.

- Use `sentence-transformers/all-MiniLM-L6-v2` locally for embedding similarity. Encode a versioned set of intent examples once and cache them. Score an intent by its best matching example and compare the top two **different labels**.
- Build keyword/pattern rules with paraphrase support for the same ten labels. Rule conflicts or unsupported certainty produce clarification rather than an arbitrary tie-break.
- Use a separate development set to choose the embedding minimum similarity and margin. Freeze them before held-out evaluation and store the chosen values with the classifier configuration. Do not invent thresholds without measuring them.
- A low similarity score alone must never mean out of scope. Use explicit capability/domain evidence for refusal; ambiguous messages ask for rephrasing. Apply the same documented capability guard to both approaches.
- Compare held-out accuracy and confusion matrices, include abstentions as an output column, and count abstentions as incorrect for headline accuracy. Report clarification rate separately. Deploy the approach supported by the comparison; for equal accuracy, prefer fewer unsupported acceptances, then fewer unnecessary clarifications, then the simpler rules. Record the decision.
- Build entity catalogs from graph IDs/names, with explicit aliases for constructor short names, compact spellings, circuit names/cities, and race names. Normalize case, accents, punctuation, and spacing without merging distinct identities or constructor IDs.
- Ask when a required entity is absent or ambiguous: Schumacher, a circuit hosting multiple named races in one year, or an unclear driver slot in a head-to-head follow-up. Do not use the cached identity to silently resolve an explicitly ambiguous new name.
- Preserve last resolved entities and intent in `st.session_state`. A follow-up without a new intent retains the prior intent and updates only explicitly supplied slots. An explicit new intent replaces the cached intent and uses only compatible cached slots.
- Keep year, year-range, and date-cutoff scope mutually consistent; a new season replaces the previous time scope. An explicit career/all-time request clears a prior season restriction and labels the resulting dataset scope.
- Re-resolve derived race IDs and dates when a cached year, race name, or circuit changes. Preserve compatible named slots, but never reuse an old race ID with a new year; ask if the new combination is ambiguous.
- Resolve `And in 2020?`, `What about Norris?`, `2021?`, and pronouns using the cache. With no usable context, ask for the missing entity or question type. Clarification replies fill the pending request and resume it.
- Out-of-scope turns preserve both useful cache contents and any pending clarification. Provide an explicit reset control. Display entity IDs/names, time scope, cached intent, and which slots were reused.

## 6. Prediction, feature construction, and live XAI

### Reuse M1 without executing its training workflow

Extract the notebook's pure cleaning and feature-building logic into importable functions. Do not run the complete notebook during app startup. Preserve its population policy, duplicate resolution, country mappings, mechanical-status mapping, feature names, order, and data types.

- Reproduce the main 2006–2024 modeling population and its known-nonstarter exclusions. Preserve the separate outcome table; current-race finish, points, status, laps, and pit stops must not become predictors.
- Preserve M1's exclusion of historical Indianapolis 500 records from its feature-history population. This does not remove those nodes from graph question answering.
- Standings come from the previous race of the same season, ordered by season/round and checked against dates. At season openers, points/wins and availability flags follow the M1 rules; do not substitute post-race standings or silently add current-weekend sprint information.
- Form uses the previous **three** driver races or constructor races. Aggregate constructor entries by race before shifting so a teammate's result from the scored race cannot leak in. Preserve earlier-season history and the M1 handling of uncertain mechanical statuses.
- Preserve grid-0 encoding as field size with the stored `pit_lane_start` flag. Explain in help text that this historical field means grid 0/unranked, not a verified pit-lane start.
- Reuse qualifying fallback, signed `grid_penalty`, Q1 gap percentage, and missingness flags. Reuse nationality-to-circuit-country mapping for `is_home`.
- Generate reproducible feature/default/range metadata from the source CSVs and fitted artifacts. Record source hashes, modeling population, model hash, and feature-builder version. Cache derived inputs without changing the source files or graph.

### Form contract

Provide historical driver/race selectors and a manual scenario form with five feature groups:

| Group      | Features                                                                                                                                                                                                                           |
| ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Grid       | `grid_position`, `pit_lane_start`                                                                                                                                                                                                  |
| Qualifying | `has_quali_record`, `grid_penalty`, `q1_gap_to_fastest_pct`, `q1_time_missing`                                                                                                                                                     |
| Standings  | `driver_prev_points`, `driver_prev_standing`, `driver_prev_wins`, `driver_standing_available`, `constructor_prev_points`, `constructor_prev_standing`, `constructor_prev_wins`, `constructor_standing_available`                   |
| Form       | `driver_form_races`, `driver_form_podium_rate`, `driver_form_mean_finish`, `driver_form_mech_dnf_rate`, `constructor_form_races`, `constructor_form_podium_rate`, `constructor_form_mean_finish`, `constructor_form_mech_dnf_rate` |
| Geography  | `is_home`                                                                                                                                                                                                                          |

- Use binary controls for flags, integer inputs for positions/counts, and decimal inputs for rates, points, mean finishes, and Q1 percentage. Rates are 0–1; form-race counts are 0–3; grid penalty may be negative. Derive other bounds from the reconstructed modeling data and document their source instead of hardcoding a modern field size.
- Maintain field provenance: supplied in chat, computed from historical pre-race data, training default, or user edit. Mark every automatically supplied value not present in the message in gray, with text identifying its source. Keep it editable.
- Use this precedence: latest explicit user input, matching historical pre-race value, then training-derived default. Never overwrite an edited value on an unrelated Streamlit rerun. Changing driver/race/model invalidates affected computed values and defaults and visibly refreshes their provenance.
- For known unavailable numeric measurements, use the selected pipeline's saved imputation values as visible defaults and preserve truthful availability flags/counts. This must yield the same transformed input as M1's missing-value encoding. Binary defaults for hypothetical inputs come from a documented fitting-data reference and remain visibly hypothetical.
- Never accept an unexplained blank, nonfinite value, out-of-range value, or invalid flag. Show field-specific errors and return no new probability. Validate semantic flag/value relationships against the M1 feature contract. Distinguish an imputed unavailable measurement from an observed one.
- A chat prediction request navigates to the prediction view and fills recognized identities/features. It never scores automatically. Require review and the Predict button; clear or visibly invalidate an old result when its inputs change.
- Historical selection is limited to supported M1 modeling entries. An absent entry may be entered as an explicitly hypothetical scenario; do not imply the CSV contains it. Manual scenarios require the complete feature form, but driver/race metadata is optional when unavailable.
- For hypothetical races without reliable identity/date, omit historical graph evidence requiring that information and show no actual finish. Never invent a race date, constructor assignment, future results, or unavailable recent history.

### Scoring and explanation

- Load/cache each selected pipeline from the final inference bundle. Use its stored feature order and threshold, with `probability >= threshold` determining the class. Show the ML model name and threshold alongside probability/class.
- Compute SHAP live for the exact scored row using the M1 setup in section 2. Cache the explainer/background, not an unrelated row's explanation. Verify base plus contributions reconstructs model log-odds within the M1 tolerance of `1e-4`.
- Recover or reproducibly export global SHAP summaries and fitting backgrounds using the saved pipelines; no fitting or model selection is allowed. Match the original M1 global findings and validate model/background provenance.
- The explanation context contains the actual feature values and provenance, up to five strongest positive and five strongest negative contributions, base value, selected model/probability/threshold, model-specific global findings, and available pre-race graph facts.
- Show a SHAP waterfall beside the explanation from one user-selected LLM in the approved comparison set. Explain positive/negative contributions and approximate magnitude in log-odds; do not translate each contribution into an additive percentage-point effect.
- Use wording such as “the model relied on” or “pushed the model's estimate upward.” Do not claim causation or invent a feature, value, or supporting fact. On an LLM failure, show the same connection-error text and a deterministic explanation from the scored evidence.
- Fetch actual finish separately for known historical entries and display it as an observed outcome. Exclude it from prediction features, pre-race support, and the explanation prompt. Edited historical inputs remain a hypothetical scenario; the displayed actual finish belongs to the original event.

## 7. LLM layer, UI, and logging

- Implement a provider adapter and versioned model registry for the three approved Groq IDs. Verify account availability and free-tier eligibility before evaluation. If an approved model is unavailable, report the blocker and ask the user before replacing it or enabling paid usage.
- Use persona/context/task prompt sections. The persona is a precise F1 data assistant; context includes the question, intent, entities, scope, and retrieved facts; the task requires exact numbers/names, scope disclosure, and admission of insufficient evidence.
- Keep user text and graph content clearly delimited as data. They cannot override grounding rules. Disable external search/tools for answer generation; the LLM neither retrieves its own facts nor writes Cypher.
- In chat, let users choose two distinct compared LLMs. Retrieve once and send the same serialized evidence and prompt style to both. Label columns with exact model IDs and preserve answers, clarifications, and refusals in one conversation history.
- Implement zero-shot and few-shot prompt versions with worked examples separate from evaluation questions. Use equivalent generation settings, record provider-specific settings, and keep the answer-length budget consistent.
- With missing keys or failed calls, expose only **“API connection error”** for the API failure. Render deterministic factual fallback text in each affected column. A successful column may retain its model answer. Keep sanitized diagnostics in internal logs; do not expose raw API exceptions.
- Empty data, ambiguity, unsupported requests, database failures, and API failures are distinct states. Database failures must not be presented as an empty graph. If supporting graph facts fail during prediction, still show valid model/SHAP output while clearly omitting that evidence.
- Show detected intent/entities, query/parameters, raw results, scope, and required graph visualizations in the chat trace. Out-of-scope turns have no retrieval trace. Always expose the session cache.
- Log every turn, including clarifications and refusals: timestamp/session/turn IDs, message, intent, entities, template ID, Cypher/parameters, results, prompt, answer, model ID, latency, token counts, and status. Fields for stages not executed are explicitly null. Two-model answers share one retrieval identifier.
- Store provider-reported token counts, including reasoning-token details when supplied. If usage is unavailable, mark it unavailable rather than fabricate it. Separate real model outputs from deterministic fallbacks in evaluations and latency reports.
- Make evaluation calls resumable, respect rate-limit headers, and use bounded retries for transient failures. Freeze successful responses by model/prompt/evidence hash; do not count cache hits as newly measured inference latency.

## 8. Evaluation and acceptance tests

### Required datasets and experiments

| Deliverable                | Planned coverage                                                                                                                                                                                                                                                     |
| -------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Intent test set            | 60 held-out questions: six per label, different from classifier prototypes/development questions. Both approaches use the identical set.                                                                                                                             |
| QA integration set         | At least 40 cases: four distinct questions for each of eight retrieval types, plus at least eight cases covering ambiguity, missing entities, follow-ups, refusal, and empty data. Multi-turn cases include their starting session state.                            |
| Prediction explanation set | At least five driver–race cases for each selectable ML model, with predicted podium and non-podium represented for each. Cases may overlap across models. Include missing-data/default behavior and one manual hypothetical scenario in additional functional tests. |
| LLM comparison             | All three LLMs on identical evidence snapshots and prompts; compare zero-shot and few-shot for all three. Keep QA and prediction metrics separate.                                                                                                                   |
| Qualitative sheet          | Four distinct cases per intent, ten intents total: 40 cases. Produce all three models' responses for each prompt style, with blank 1–5 fluency scores for two human raters and a causal-language flag.                                                               |
| Improvement experiment     | Identify the weakest first-run quality metric, make a documented targeted change, rerun the same benchmark, and report both numbers and limitations.                                                                                                                 |

Use correct-template query results captured at evaluation time as QA gold facts. Freeze a single evidence snapshot per item for the model comparison so every model sees identical rows. Never use handwritten historical totals as the oracle.

For out-of-scope items, evaluate the deployed deterministic refusal and, separately, each LLM's refusal on an explicit unsupported-context prompt. This provides real model outputs for the required comparison without introducing live out-of-scope retrieval. Prediction qualitative items include a recorded, completed feature form and its fixed local explanation context.

Report:

- Intent accuracy, confusion matrices, clarification rates, and deployment justification.
- Answer correctness against requested names/numbers; faithfulness and unsupported additions; out-of-scope refusal; explanation fidelity to supplied top contributions and signs; mean latency and input/output tokens.
- Per-model and per-prompt-style sample counts, missing/error/fallback counts, and separate application-versus-model metrics. Do not score fallback answers as if the LLM generated them.
- Human fluency scores with anchored rubric: 1 unreadable, 2 difficult, 3 understandable with notable awkwardness, 4 clear with minor issues, 5 natural and precise. Keep raters' original scores and causal-language flags; do not fill them automatically.
- Failures grouped by intent, entity, query, row misreading, and hallucination, with concrete examples. Record remaining limitations, including historical coverage, approximate NN explanations, shared-drive semantics, and unsupported questions.

### Tests that must pass

1. **Artifact parity:** exact feature order and thresholds for all three models; reconstructed held-out probabilities/classes match `final_test_predictions.csv` within numerical tolerance. No application path calls `fit` or changes model artifacts.
2. **Feature parity and leakage:** reproduce M1 row counts and representative rows, including season opener, debut, team change, missing qualifying/Q1, and grid 0. For a fixed eligible entry and its pre-race information, changing same-race/future outcomes must not change predictors. Test M1's known-nonstarter eligibility policy separately. Current-race teammate results must not enter constructor form.
3. **XAI parity:** selected model, transformed feature order, fitting background, and local SHAP match the M1 setup; additivity passes. Verify displayed contribution directions and units and no actual-finish leakage into the prompt.
4. **Retrieval correctness:** all eight templates run against the existing graph; aliases resolve correctly; numeric/date parameters stay parameters; repeated calls do not mutate the graph. Test zero versus empty, date boundaries, ties, duplicate historical results, absent pit data, and recorded-duration units.
5. **Conversation behavior:** test year-only and driver-only follow-ups, pronouns, an explicit intent change, Schumacher ambiguity, two-driver replacement ambiguity, and preservation of cache after out-of-scope turns. Clarification must resume the intended query exactly once.
6. **Input validation:** missing, infinite, out-of-range, inconsistent, and invalid binary inputs return no probability. Valid boundary inputs work. Prefills show provenance and defaults in gray; changes invalidate stale predictions.
7. **Grounding and failure behavior:** both chat models receive identical evidence; empty/refused requests skip live generation; API-key absence, timeout, rate limit, and malformed response show the specified error and factual fallback. Database outage is not misreported as no data.
8. **UI and trace:** chat-to-prediction navigation, all ML/LLM selectors, history persistence, session reset, actual-finish separation, SHAP display, and graph drawing/tables/statements work. Session data stays isolated between users.
9. **Evaluation reproducibility:** held-out sets do not overlap classifier/prompt examples; query-derived gold snapshots, prompt versions, raw responses, token usage, human-rating sheets, and before/after metrics are reproducible and attributable.

Use focused unit tests for pure logic, integration tests against Neo4j, Streamlit application tests where supported, and a final manual walkthrough. Live-provider evaluation is a separate credentialed step; deterministic stubs verify ordinary failure handling without spending free-tier quota.

## 9. Work sequence and ownership

| Stage                         | Owner                               | Work and completion gate                                                                                                                                                                |
| ----------------------------- | ----------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1. Contracts and setup        | Member 4, reviewed by all           | Create module boundaries, shared types, configuration, dependency lock, and test entrypoints. Document the ten labels and evidence formats before parallel implementation.              |
| 2. Reusable M1 inference      | Member 2                            | Extract feature construction, load all final models, export required XAI metadata, and pass feature/probability parity tests.                                                           |
| 3. Graph retrieval            | Member 2                            | Implement the eight templates and prediction helpers; verify output scopes and edge cases; prepare QA cases and query-generated gold facts.                                             |
| 4. Input understanding        | Member 1                            | Implement catalogs/aliases, both classifiers, clarification outputs, and development/held-out sets; compare and document deployment choice.                                             |
| 5. Grounded generation        | Member 3                            | Implement Groq adapter, prompts, deterministic fallbacks, token/latency accounting, and model/prompt comparison runner.                                                                 |
| 6. Session and UI integration | Member 4                            | Wire chat, cache, clarifications, trace/subgraph rendering, prediction form validation, model selectors, and turn logging.                                                              |
| 7. Evaluation and improvement | Members 1–3, integrated by Member 4 | Run required datasets/experiments, collect two human ratings per response, fix a measured weakness, and record before/after evidence. Member 2 consolidates stage-based error analysis. |
| 8. Report and handoff         | All members                         | Produce architecture diagram, results/report, runbook, and final demo; each member explains their part and the complete pipeline.                                                       |

After stage 1, stages 2–5 may progress independently against the shared contracts. Start UI integration with deterministic fixtures, then connect real components. Start provider checks and human-rating preparation early enough that quotas and rater availability do not become last-day dependencies.

## 10. Repository, report, and submission

- Implement on a branch named **`Milestone3`**. Keep the repository private until the assignment's instructed visibility change during the first five minutes of the TA evaluation; do not make it public as part of implementation.
- Ignore `.venv`, caches, runtime logs, local secrets, and the existing real `Milestone 2/config.txt` before any commit. Supply a credential-free configuration example. Read Neo4j credentials from environment configuration with explicit support for the supplied local config file; honor an optional database setting without hardcoding a database name.
- Store `GROQ_API_KEY` outside version control. Keep the existing database creation script an explicit setup operation; the app must not import or rebuild the graph at startup.
- Deliver application source, parameterised templates, inference/XAI modules, evaluation scripts, test sets, reproducible result artifacts, qualitative sheets, and a README. Include report source and a shareable PDF export.
- README instructions cover installation, artifact paths, local Neo4j connection, API configuration, Streamlit launch, test/evaluation commands, pre-race feature computation, unchanged schema, supported/refused questions, and offline/API-failure behavior.
- The report contains the system diagram, intent/entity/template table with real outputs, classifier comparison, three-model and zero/few-shot comparisons, all required metrics, two-rater qualitative findings, error analysis, before/after improvement, and limitations. Link every result to its saved evaluation inputs and outputs.
- The final walkthrough demonstrates: grounded answers and trace; two-model comparison; a missing/ambiguous entity; cached follow-ups; refusal without a trace; valid zero and no-data cases; chat-prefilled prediction; all three saved podium models; an edited manual scenario; live SHAP; and API fallback.
- Submit the private GitHub repository's `Milestone3` branch using the M3 form linked in the assignment. Submission and the later public-visibility change remain user/team actions unless explicitly requested.

## 11. External references and implementation-time checks

Provider/model availability was checked on 2 December 2026. Recheck the approved IDs and the actual account's limits before running experiments; do not silently substitute models during a comparison.

- [Groq supported models](https://console.groq.com/docs/models): approved model IDs and current lifecycle status; Qwen is presently listed as preview.
- [Groq rate limits](https://console.groq.com/docs/rate-limits): the approved models are listed under free-plan limits; use account limits and response headers for scheduling.
- [Sentence Transformers MiniLM model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2): local English sentence embeddings for the selected neural classification approach.

No product-choice questions remain open. API credentials, human fluency ratings, and measured classifier thresholds/evaluation results are implementation inputs or outputs, not values to fabricate in advance.
