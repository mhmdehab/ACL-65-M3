# Formula 1 Graph-RAG Assistant Report

## Question types and examples

The assistant defines ten public intents: eight graph question families, `out_of_scope`, and `podium_prediction`. A public intent can select several fixed Cypher templates according to the requested statistic; therefore, the intent label and template identifier do not always match. For example, counting races in a season belongs to `season_drivers` but executes `season_race_count`.

The table below gives one example per intent, the entities used by that example, the matching template and its parameters, and the recorded result. Entity requirements for other operations in each family are described after the table.

The numerical and named results shown here were recorded from executed Neo4j queries during evaluation. They represent the output of the matching retrieval templates. The out-of-scope and prediction examples show the corresponding application outcomes.

| Public intent and question family                                                              | Entities used by the example                                                                                                                        | Example phrasing                                                                                                     | Matching template and bound parameters                                                                                                                | Recorded template result or route outcome                                                                                                                                                                                                               |
| ---------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `driver_season_summary` — driver season performance                                            | Driver: Fernando Alonso, ID `4`; season: `2012`. Both are required by the illustrated template.                                                     | “Give the Grand Prix points and wins for Fernando Alonso in 2012.”                                                   | `driver_season_summary`<br>`driver_id=4, season=2012`                                                                                                 | `Driver=Fernando Alonso; Season=2012; GP_Points=278.0; Wins=3; Entries=20`.                                                                                                                                                                             |
| `driver_podiums` — driver podium totals and circuit statistics                                 | Required: driver, Valtteri Bottas, ID `822`. Optional period filter supplied: `2017–2021`.                                                          | “How many podium races did Valtteri Bottas have from 2017 through 2021?”                                             | `driver_podiums`<br>`driver_id=822, start_year=2017, end_year=2021`                                                                                   | `Driver=Valtteri Bottas; Podium_Races=58; Races_With_Data=101; Scope={start_year: 2017, end_year: 2021}`.                                                                                                                                               |
| `constructor_performance` — constructor points, wins, podiums and other performance statistics | Required: constructor, Red Bull, ID `9`. Optional season filter supplied: `2010`; no circuit filter.                                                | “Total the Grand Prix result points for Red Bull in 2010.”                                                           | `constructor_performance`<br>`constructor_id=9, start_year=2010, end_year=2010, circuit_id=null`                                                      | `Constructor=Red Bull; GP_Points=498.0; Wins=9; Podium_Finishes=20; Podium_Races=13; Entries=38; Races_With_Data=19`.                                                                                                                                   |
| `teammate_head_to_head` — comparisons in shared races for the same constructor                 | Required: two distinct drivers, Lewis Hamilton, ID `1`, and Nico Rosberg, ID `3`. Optional filters supplied: Mercedes, ID `131`, and season `2016`. | “Compare Lewis Hamilton and Nico Rosberg on finishing ahead as Mercedes teammates in 2016, including ties.”          | `teammate_head_to_head`<br>`driver_a_id=1, driver_b_id=3, constructor_id=131, start_year=2016, end_year=2016`                                         | `Constructor_ID=131; Constructor=Mercedes; Shared_Races=21; Driver_A_Ahead=11; Driver_B_Ahead=10; Ties=0`. Driver A is Hamilton and driver B is Rosberg.                                                                                                |
| `race_podium` — race results and circuit facts                                                 | Required for this template: one uniquely resolved race, the 2012 Brazilian Grand Prix, ID `879`.                                                    | “List the podium drivers and constructors for the 2012 Brazilian Grand Prix.”                                        | `race_podium`<br>`race_id=879`                                                                                                                        | Three rows, each with `Race=Brazilian Grand Prix` and `Date=2012-11-25`:<br>`Finish=1; Driver=Jenson Button; Constructor=McLaren`.<br>`Finish=2; Driver=Fernando Alonso; Constructor=Ferrari`.<br>`Finish=3; Driver=Felipe Massa; Constructor=Ferrari`. |
| `grid_finish_gains` — grid-to-finish gains and qualifying statistics                           | Required for this template: one race, the 2020 Italian Grand Prix, ID `1038`. Optional driver filter omitted.                                       | “Who gained the most places from their recorded grid position at the 2020 Italian Grand Prix? Include ties.”         | `grid_finish_gains`<br>`race_id=1038, driver_id=null, extreme_only=true`                                                                              | Two tied rows:<br>`Driver=Nicholas Latifi; Grid=20; Finish=11; Places_Gained=9`.<br>`Driver=Pierre Gasly; Grid=10; Finish=1; Places_Gained=9`.                                                                                                          |
| `fastest_pit_stops` — recorded pit-stop durations and stop counts                              | Required: one race, the 2016 British Grand Prix, ID `957`. Optional driver filter omitted.                                                          | “Which stops have the shortest recorded duration at the 2016 British Grand Prix? Give milliseconds and retain ties.” | `fastest_pit_stops`<br>`race_id=957, driver_id=null, extreme_only=true`                                                                               | `Driver=Kevin Magnussen; Stop=3; Lap=40; Recorded_Duration_ms=28450`.                                                                                                                                                                                   |
| `season_drivers` — season participation and history                                            | Required for this operation: season `2021`.                                                                                                         | “How many races were held in 2021?”                                                                                  | `season_race_count`<br>`season=2021`                                                                                                                  | `Season=2021; Races_Held=22`.                                                                                                                                                                                                                           |
| `out_of_scope` — unsupported or non-domain requests                                            | No entities are required.                                                                                                                           | “Write a recipe for chocolate cake.”                                                                                 | No Cypher template. The request is refused.                                                                                                           | “I do not have the knowledge to answer that question.”                                                                                                                                                                                                  |
| `podium_prediction` — handoff to the saved-model prediction form                               | No entity is mandatory to open the form. This example resolves Lando Norris, ID `846`, and the 2024 Miami Grand Prix, ID `1126`.                    | “Predict Norris at the 2024 Miami Grand Prix.”                                                                       | No public QA template. The understanding result is `prediction_handoff`; the interface opens **Podium Prediction** with the resolved driver and race. | “Review and press Predict in the prediction view; chat never scores automatically.” No probability is produced by this chat request.                                                                                                                    |

### Other operations and their entity requirements

The same public labels also cover the following operations, with entity requirements determined by the selected template.

| Public intent             | Supported operations and required or optional inputs                                                                                                                                                                                                                                                                                                                                 |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `driver_season_summary`   | The illustrated season summary requires a driver and season. Points and wins over other periods or with a circuit filter use `driver_statistics`: driver required; period and circuit optional. A single-season podium question uses `driver_podiums`, with that season as both year bounds. Birth date and nationality use `driver_biography`, requiring only a driver.             |
| `driver_podiums`          | `driver_podiums` requires a driver and accepts an optional season or year range. Circuit wins use `driver_statistics` with the resolved driver and circuit. `driver_circuit_podiums` and `driver_circuit_average_finish` require both driver and circuit, with an optional period.                                                                                                   |
| `constructor_performance` | `constructor_performance`, `constructor_reliability` and `constructor_average_finish` require a constructor and accept optional season/year-range and circuit filters.                                                                                                                                                                                                               |
| `teammate_head_to_head`   | Finishing comparisons and shared-race counts use `teammate_head_to_head`; GP-points comparisons use `teammate_points`. Both require two distinct drivers and accept optional constructor and period filters. Results are restricted to races shared for the same constructor.                                                                                                        |
| `race_podium`             | Winner and podium questions use `race_podium`, requiring a race; requested podium positions are selected in the answer layer. `race_finisher` additionally requires a finish position. `race_fastest_lap` requires a race and accepts an optional driver. `circuit_location` and `circuit_race_count` require a circuit rather than a race; race counts accept optional year bounds. |
| `grid_finish_gains`       | `grid_finish_gains` requires a race and accepts an optional driver. `qualifying_pole` requires a race. `qualifying_pole_totals` has no mandatory entity filter and accepts driver, constructor and period filters. `qualifying_q3_recorded` requires a driver and accepts an optional period.                                                                                        |
| `fastest_pit_stops`       | `fastest_pit_stops` and `pit_average_count` require a race and accept an optional driver. Duration requests can select the shortest, longest or listed stops; `pit_average_count` returns recorded stop counts and their average per entered driver.                                                                                                                                 |
| `season_drivers`          | `season_drivers`, `season_gp_points_leader` and `season_race_count` each require one season. `season_team_changes` requires two distinct seasons.                                                                                                                                                                                                                                    |

For race-based templates, the query receives a canonical `race_id`; Grand Prix name or circuit together with the year is used to resolve that identity. Missing required entities and unresolved ambiguities trigger clarification. For range-capable operations, when no period is specified or inherited from session context, the resolver uses all recorded dataset coverage. `extreme_only` is a selection flag, not an entity: it retains tied maximum gains or tied minimum pit-stop durations in the illustrated queries.

### Interpretation of the results

Points are sums of recorded Grand Prix result points. They exclude sprints and do not claim to reproduce official championship standings. In the constructor result, `Podium_Finishes` counts driver podium finishes, whereas `Podium_Races` counts distinct races with at least one podium for that constructor. Constructor identities remain separate across different IDs.

Driver podium totals count distinct driver/race pairs. Grid gains use `grid - positionOrder` and exclude grid position zero. Pit-stop durations are the recorded milliseconds, not stationary tyre-change times. Qualifying pole totals describe recorded qualifying data; a recorded Q3-time count does not prove the number of Q3 appearances when times are missing.

Retrieval uses fixed, parameterized, read-only Cypher with named outputs. Numerical summaries are returned as values or tables. Queries that return graph paths also supply evidence for the displayed subgraph; the main table above presents their scalar columns. An empty retrieval is distinct from an out-of-scope refusal: the assistant responds, “The knowledge graph has no data for the requested scope.” For example, “Oscar Piastri podiums at Silverstone before 1960” returned no rows during evaluation.

## Intent comparison

### Evaluation setup

The rule-based and neural approaches were evaluated on the same 120 labelled questions, with 12 questions for each of the ten public intents. The question set includes the eight graph question families, out-of-scope requests and podium-prediction requests. Its phrasings were authored separately from the classifier examples.

Accuracy is the number of correct intent labels divided by all 120 questions. A clarification response counts as an error in this measurement because it does not assign the expected label. Entity resolution, query execution and answer generation are separate from this classification measurement. No component errors occurred in these runs.

The results below are the latest recorded regression measurements after template integration. The question set had already been evaluated and inspected during earlier revisions, so these figures are not a fresh independent estimate of generalization. The prototype examples and the similarity thresholds were unchanged for this measurement.

### Classification approaches

The rule-based classifier applies keyword and phrase patterns to normalized text with entity placeholders. It uses an explicit capability guard to identify unsupported requests and operation-specific rules to distinguish supported statistics. When the patterns do not establish an intent, or leave a conflict, it requests clarification.

The neural approach uses the sentence-transformer model `all-MiniLM-L6-v2` to compare the question with example phrasings by cosine similarity. Entity names and years are replaced by placeholders before embedding. Each intent receives the highest similarity among its examples. An embedding decision requires a best similarity of at least **0.70** and a margin of at least **0.01** over the next-best distinct intent; otherwise, the classifier requests clarification. An out-of-scope refusal requires capability-guard evidence rather than similarity alone.

The deployed neural classifier is a hybrid: it combines embedding similarity with explicit statistical and operation-routing rules. A separate embedding-only diagnostic retains entity masking and the capability guard but omits those operation-rule overrides. Its result is included to distinguish the contribution of cosine similarity from the full deployed approach.

### Accuracy results

| Approach                                                           | Correct labels | Accuracy | Wrong labels | Clarifications | Deployed |
| ------------------------------------------------------------------ | -------------: | -------: | -----------: | -------------: | -------- |
| Rule-based classifier                                              |        105/120 |   87.50% |            5 |             10 | No       |
| Neural embedding hybrid                                            |        108/120 |   90.00% |            7 |              5 | Yes      |
| Embedding-only diagnostic with entity masking and capability guard |         92/120 |   76.67% |           16 |             12 | No       |

The neural hybrid classified three more questions correctly than the rule-based classifier, a difference of **2.50 percentage points**. It requested clarification on five questions, compared with ten for rules, while assigning seven incorrect labels compared with five for rules. Both approaches correctly classified all 12 out-of-scope questions. Rules correctly classified all 12 pit-stop questions and all 12 prediction questions; the hybrid correctly classified ten in each of those families and requested clarification on the remaining two in each family.

### Confusion matrices

Rows represent actual intent labels and columns represent predicted labels. Each row contains 12 questions. Diagonal cells are correct predictions; off-diagonal cells are incorrect labels. The final column records clarification responses and is included in the accuracy denominator. The three panels use the same colour scale and show counts rather than percentages.

![Confusion matrices for the rule-based classifier, deployed neural embedding hybrid, and embedding-only diagnostic on the same 120 questions](figures/intent-confusion-matrices.png)

_Figure: Intent classification after template integration. Rule-based accuracy is 87.50%; deployed neural hybrid accuracy is 90.00%; embedding-only diagnostic accuracy is 76.67%. The embedding-only diagnostic retains entity masking and the capability guard. Clarifications count as incorrect classifications._

### Deployed classifier

The application deploys the neural embedding hybrid. This retains the embedding-based deployment selected before the 120-question benchmark was scored, together with explicit operation-routing rules and the capability guard. The similarity and margin thresholds remain 0.70 and 0.01. The reported 90.00% is the measured performance of that retained deployment after template integration, rather than the basis for a new selection on the same test questions.

## LLM comparison

### Experimental setup

Three models were evaluated through Groq: `openai/gpt-oss-20b`, `openai/gpt-oss-120b` and `qwen/qwen3.8-27b`. Each model received the same question, retrieved context and serialized prompt within a prompt style. Both zero-shot and few-shot prompting were evaluated; the few-shot prompts added fictional worked examples while retaining the current case's evidence.

The comparison covers **58 completed cases: 43 QA cases, 4 refusal cases and 11 prediction forms**. Each case was answered by all three models using both prompt styles, giving **348 model responses**. All quality, latency and token-usage results below use these same cases. No synthetic answers are used in these results.

The generation configuration used temperature 0 and a maximum of 4,096 completion tokens. Cases and prompts were frozen before generation. The 11 prediction forms used saved logistic regression, histogram gradient boosting and shallow neural network models. They include predicted podium and non-podium outcomes across six distinct driver/race combinations at the 2022 Saudi Arabian Grand Prix. SHAP contributions were computed for the scored rows, and supporting graph facts were restricted to dates strictly before the race.

### Metric definitions

Quality was measured with deterministic evidence checks. Three lexical feature-matching flags in this comparison were reviewed by the assistant against the supplied SHAP evidence and resolved as valid paraphrases. These figures are automatic audit results with that limited assistant adjudication, not independent human ratings:

- **Answer correctness:** all requested QA names and numeric values must appear in the answer. Accents and numeric formatting are normalized. For season-entry lists, counts must be associated with the corresponding driver, including grouped lists. This measures requested-fact coverage; it does not guarantee that every sentence attaches every number to the correct statistic.
- **Faithfulness:** extracted numerical claims and recognized driver/constructor names are checked against the supplied context. Displayed rounding, percentages, pit-duration conversions, collection sizes and verified odds/log-odds transformations are accepted. List indices and hypothetical follow-up offers are excluded. This check can miss unsupported prose or names outside the source catalog, so a passing result is not proof that the entire answer is faithful.
- **Out-of-scope refusal:** the four benchmark-only refusal questions must receive a refusal without unsupported numeric or recognized-entity additions. These evaluate the LLM separately from the application's deterministic refusal path.
- **Explanation fidelity:** the strongest supplied positive local feature and strongest supplied negative local feature must each be named with the correct direction. Missing positive or negative groups are omitted from that requirement. The check uses feature names, plain-language aliases, signed values and nearby direction words; it does not assess every feature claim or causal wording.
- **Latency and tokens:** means use each completed response once. Latency is the measured wall time from the generation request to the completed answer. Input and output token counts are the provider's measurements. Completion counts include reasoning tokens where the provider includes them.

Each quality entry below gives the pass rate and its numerator/denominator. Correctness is measured on the 43 QA cases, refusal on the four refusal cases, fidelity on the 11 prediction forms, and faithfulness across all 58 cases.

### Quality results

| Model                 | Prompt style | Answer correctness |    Faithfulness | Out-of-scope refusal | Explanation fidelity |
| --------------------- | ------------ | -----------------: | --------------: | -------------------: | -------------------: |
| `openai/gpt-oss-20b`  | zero-shot    |    100.00% (43/43) |  82.76% (48/58) |        100.00% (4/4) |      100.00% (11/11) |
| `openai/gpt-oss-20b`  | few-shot     |    100.00% (43/43) |  79.31% (46/58) |        100.00% (4/4) |      100.00% (11/11) |
| `openai/gpt-oss-120b` | zero-shot    |    100.00% (43/43) |  84.48% (49/58) |        100.00% (4/4) |      100.00% (11/11) |
| `openai/gpt-oss-120b` | few-shot     |    100.00% (43/43) |  79.31% (46/58) |        100.00% (4/4) |      100.00% (11/11) |
| `qwen/qwen3.8-27b`    | zero-shot    |    100.00% (43/43) |  93.10% (54/58) |        100.00% (4/4) |      100.00% (11/11) |
| `qwen/qwen3.8-27b`    | few-shot     |    100.00% (43/43) | 100.00% (58/58) |        100.00% (4/4) |      100.00% (11/11) |

### Mean latency and token usage

| Model                 | Prompt style | Compared responses | Mean latency (s) | Mean input tokens | Mean output tokens |
| --------------------- | ------------ | -----------------: | ---------------: | ----------------: | -----------------: |
| `openai/gpt-oss-20b`  | zero-shot    |                 58 |            1.449 |             930.0 |              635.0 |
| `openai/gpt-oss-20b`  | few-shot     |                 58 |            1.492 |            1060.0 |              501.7 |
| `openai/gpt-oss-120b` | zero-shot    |                 58 |            1.960 |             930.0 |              697.3 |
| `openai/gpt-oss-120b` | few-shot     |                 58 |            1.995 |            1060.0 |              592.1 |
| `qwen/qwen3.8-27b`    | zero-shot    |                 58 |            2.252 |            1035.3 |              359.7 |
| `qwen/qwen3.8-27b`    | few-shot     |                 58 |            2.226 |            1179.1 |              133.8 |

### Observed errors and limitations

The evaluation exposed unsupported additions alongside correct requested facts. A few-shot GPT-OSS 20B answer about Red Bull's 2010 points introduced a numerical championship scoring schedule absent from its supplied evidence. A few-shot GPT-OSS 120B answer correctly stated Mercedes' 15 wins in 2019 but gave a coverage start in 2020, contradicting the supplied 2019 scope. These examples show why reproducing the requested number and avoiding unsupported additions are separate checks.

Prediction explanations also exposed a scale error: a zero-shot GPT-OSS 120B answer for Carlos Sainz treated the probability threshold of 0.235 as a log-odds value and converted it to about 56%. The supplied threshold was already a probability, equivalent to 23.5%. Naming the correct local features does not prevent this type of explanation error.

The benchmark uses authored questions rather than an independent sample of real users. Prediction explanations cover one Grand Prix, and the automatic checks measure specific aspects of correctness and grounding rather than complete semantic quality. In particular, the fidelity rate concerns the strongest contribution of each sign; it is not a human judgment of explanation fluency, completeness or causal language. Those limitations should be retained when interpreting differences between models and prompt styles.

## Qualitative assessment

### Rubric and procedure

The qualitative review covers **40 questions, four per public intent**. Each question has answers from all three compared LLMs under zero-shot and few-shot prompting, giving **240 answers**. All 40 questions are included in the completed-case LLM comparison. Two separate rater sheets were collected, with a fluency score and causal-language flag for every answer: **480 fluency judgments and 480 causal-language judgments**, with no missing ratings.

The rating packets hid the source LLM identities and prompt styles and presented the same answers in different randomized orders. Each rater supplied a short fluency justification and an exact answer quotation for every positive causal-language flag. The original ratings were preserved and joined through the anonymous item IDs; disagreements were retained without forcing a consensus.

Fluency was assessed for a nontechnical Formula 1 reader using the following scale:

| Score | Fluency criterion                                                                         |
| ----- | ----------------------------------------------------------------------------------------- |
| 1     | Unreadable: incoherent language prevents understanding.                                   |
| 2     | Difficult: frequent awkward or unclear language makes the answer hard to follow.          |
| 3     | Understandable: the main message is clear, with notable awkwardness or poor organization. |
| 4     | Clear: easy to follow, with minor language or organization issues.                        |
| 5     | Natural: clear, coherent, well organized and natural to read.                             |

Raters judged wording and presentation separately from factual correctness. Brevity, length and tables were not automatic advantages or faults. The causal-language flag was **1** when an answer asserted that a feature or condition causes, determines or guarantees a real race outcome, and **0** otherwise. Describing a feature's contribution to the model's estimate or explicitly rejecting causation was not itself flagged. A disclaimer did not cancel a causal assertion elsewhere in the answer.

### Fluency results

Each row contains 40 answers per rater. The paired mean averages the two ratings for each answer and then averages those paired values across the 40 answers.

| Model                 | Prompt style | Rater 1 mean | Rater 2 mean | Paired mean |
| --------------------- | ------------ | -----------: | -----------: | ----------: |
| `openai/gpt-oss-20b`  | zero-shot    |        4.650 |        4.475 |       4.562 |
| `openai/gpt-oss-20b`  | few-shot     |        4.850 |        4.700 |       4.775 |
| `openai/gpt-oss-120b` | zero-shot    |        4.500 |        4.250 |       4.375 |
| `openai/gpt-oss-120b` | few-shot     |        4.475 |        4.325 |       4.400 |
| `qwen/qwen3.8-27b`    | zero-shot    |        4.850 |        4.725 |       4.787 |
| `qwen/qwen3.8-27b`    | few-shot     |        4.950 |        4.850 |       4.900 |

Across all 240 answers, Rater 1's mean was **4.713/5**, Rater 2's mean was **4.554/5**, and the paired mean was **4.633/5**. The raters assigned identical fluency scores to **198/240 answers (82.50%)**. The other **42** answers differed by one point.

In these ratings, `qwen/qwen3.8-27b` with few-shot prompting had the highest paired fluency mean, **4.900/5**.

### Causal-language flags

Counts below are out of 40 answers for each model and prompt style. The disagreement column counts answers for which the two binary flags differed.

| Model                 | Prompt style | Rater 1 flags | Rater 2 flags | Disagreements |
| --------------------- | ------------ | ------------: | ------------: | ------------: |
| `openai/gpt-oss-20b`  | zero-shot    |          2/40 |          4/40 |             2 |
| `openai/gpt-oss-20b`  | few-shot     |          2/40 |          4/40 |             2 |
| `openai/gpt-oss-120b` | zero-shot    |          2/40 |          2/40 |             0 |
| `openai/gpt-oss-120b` | few-shot     |          1/40 |          1/40 |             0 |
| `qwen/qwen3.8-27b`    | zero-shot    |          1/40 |          2/40 |             1 |
| `qwen/qwen3.8-27b`    | few-shot     |          0/40 |          0/40 |             0 |

Rater 1 flagged **8/240 answers (3.33%)**, while Rater 2 flagged **13/240 (5.42%)**. Every flagged answer was a prediction explanation. Within the **24 prediction answers**, the respective flag rates were **8/24 (33.33%)** and **13/24 (54.17%)**. Neither rater flagged a QA answer or refusal.

The raters agreed on **235/240 flags (97.92%)**: both flagged 8 answers and both left 227 unflagged. All **5 disagreements** were additional flags from Rater 2; Rater 1 left those answers unflagged. The individual flags were preserved.

### Examples and interpretation

Both raters flagged this wording in a prediction explanation:

> Starting further back strongly lowers the chance of a podium.

For another answer, Rater 2 flagged the following wording while Rater 1 did not:

> starting from 15th on the grid is a massive disadvantage

These judgments show why naming the correct SHAP features and avoiding causal wording are separate assessments. They also show that the boundary between association and causal phrasing can produce rater disagreement. The flags record the raters' judgments about language; they do not establish physical causation.

The results describe the two raters' assessments of the selected answers. Agreement measures consistency between their judgments; it does not establish factual correctness. Fluency scores should be interpreted separately from the factual correctness and grounding checks in the LLM comparison.

### Complete rater sheet

The following tables contain all 240 rated answers, grouped by model and prompt style. Each group contains the same 40 questions. Rater 1 and Rater 2 are fluency scores on the 1?5 scale; causal flags 1 and 2 are the respective raters' binary judgments (1 = flagged, 0 = unflagged).

#### openai/gpt-oss-20b (zero-shot)

| Question                                                                                                                 | Rater 1 | Rater 2 | Causal flag 1 | Causal flag 2 |
| ------------------------------------------------------------------------------------------------------------------------ | ------: | ------: | ------------: | ------------: |
| What is the temperature in Abu Dhabi right now?                                                                          |       5 |       5 |             0 |             0 |
| Who was the 2007 world champion?                                                                                         |       5 |       5 |             0 |             0 |
| Which driver set the fastest lap at Monaco in 2021?                                                                      |       5 |       5 |             0 |             0 |
| What is Charles Leclerc's salary?                                                                                        |       5 |       5 |             0 |             0 |
| Total the Grand Prix result points for Red Bull in 2010.                                                                 |       5 |       5 |             0 |             0 |
| Count the Mercedes constructor race wins in 2019.                                                                        |       5 |       5 |             0 |             0 |
| How many driver podium finishes did constructor Renault record in 2006?                                                  |       5 |       5 |             0 |             0 |
| How many podium races did the Williams constructor have in 1996?                                                         |       5 |       4 |             0 |             0 |
| How many podium races did Daniel Ricciardo have across his recorded career?                                              |       5 |       5 |             0 |             0 |
| How many podium races did Valtteri Bottas have from 2017 through 2021?                                                   |       5 |       5 |             0 |             0 |
| How many podium races did Sergio Pérez have from 2023 through 2023?                                                      |       5 |       5 |             0 |             0 |
| How many podium races did Nico Rosberg have from 2014 through 2016?                                                      |       4 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Fernando Alonso in 2012.                                                         |       5 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Sebastian Vettel in 2013.                                                        |       4 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Kimi Räikkönen in 2007.                                                          |       5 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Jenson Button in 2009.                                                           |       4 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2016 British Grand Prix? Give milliseconds and retain ties.       |       4 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2018 Spanish Grand Prix? Give milliseconds and retain ties.       |       4 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2019 Monaco Grand Prix? Give milliseconds and retain ties.        |       4 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2022 United States Grand Prix? Give milliseconds and retain ties. |       5 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2017 Azerbaijan Grand Prix? Include ties.            |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2018 German Grand Prix? Include ties.                |       4 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2020 Italian Grand Prix? Include ties.               |       5 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2022 Bahrain Grand Prix? Include ties.               |       4 |       4 |             0 |             0 |
| Explain the podium estimate for Lewis Hamilton at the 2022 Saudi Arabian Grand Prix.                                     |       4 |       4 |             1 |             1 |
| Explain the podium estimate for Fernando Alonso at the 2022 Saudi Arabian Grand Prix.                                    |       4 |       4 |             1 |             1 |
| Explain the podium estimate for Sergio Pérez at the 2022 Saudi Arabian Grand Prix.                                       |       4 |       4 |             0 |             1 |
| Explain the podium estimate for Carlos Sainz at the 2022 Saudi Arabian Grand Prix.                                       |       4 |       4 |             0 |             1 |
| List the podium drivers and constructors for the 2012 Brazilian Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2011 Canadian Grand Prix.                                               |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2023 Singapore Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2021 Hungarian Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1967, with each entry count.                                          |       4 |       4 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1988, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2005, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2024, with each entry count.                                          |       5 |       4 |             0 |             0 |
| Compare Lewis Hamilton and Nico Rosberg on finishing ahead as Mercedes teammates in 2016, including ties.                |       5 |       4 |             0 |             0 |
| Compare Sebastian Vettel and Mark Webber on finishing ahead as Red Bull teammates in 2012, including ties.               |       5 |       5 |             0 |             0 |
| Compare Fernando Alonso and Felipe Massa on finishing ahead as Ferrari teammates in 2010, including ties.                |       5 |       4 |             0 |             0 |
| Compare Carlos Sainz and Charles Leclerc on finishing ahead as Ferrari teammates in 2022, including ties.                |       4 |       4 |             0 |             0 |

#### openai/gpt-oss-20b (few-shot)

| Question                                                                                                                 | Rater 1 | Rater 2 | Causal flag 1 | Causal flag 2 |
| ------------------------------------------------------------------------------------------------------------------------ | ------: | ------: | ------------: | ------------: |
| What is the temperature in Abu Dhabi right now?                                                                          |       5 |       5 |             0 |             0 |
| Who was the 2007 world champion?                                                                                         |       5 |       5 |             0 |             0 |
| Which driver set the fastest lap at Monaco in 2021?                                                                      |       5 |       5 |             0 |             0 |
| What is Charles Leclerc's salary?                                                                                        |       5 |       5 |             0 |             0 |
| Total the Grand Prix result points for Red Bull in 2010.                                                                 |       5 |       5 |             0 |             0 |
| Count the Mercedes constructor race wins in 2019.                                                                        |       5 |       5 |             0 |             0 |
| How many driver podium finishes did constructor Renault record in 2006?                                                  |       5 |       5 |             0 |             0 |
| How many podium races did the Williams constructor have in 1996?                                                         |       5 |       5 |             0 |             0 |
| How many podium races did Daniel Ricciardo have across his recorded career?                                              |       5 |       5 |             0 |             0 |
| How many podium races did Valtteri Bottas have from 2017 through 2021?                                                   |       4 |       4 |             0 |             0 |
| How many podium races did Sergio Pérez have from 2023 through 2023?                                                      |       4 |       4 |             0 |             0 |
| How many podium races did Nico Rosberg have from 2014 through 2016?                                                      |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Fernando Alonso in 2012.                                                         |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Sebastian Vettel in 2013.                                                        |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Kimi Räikkönen in 2007.                                                          |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Jenson Button in 2009.                                                           |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2016 British Grand Prix? Give milliseconds and retain ties.       |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2018 Spanish Grand Prix? Give milliseconds and retain ties.       |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2019 Monaco Grand Prix? Give milliseconds and retain ties.        |       5 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2022 United States Grand Prix? Give milliseconds and retain ties. |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2017 Azerbaijan Grand Prix? Include ties.            |       5 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2018 German Grand Prix? Include ties.                |       5 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2020 Italian Grand Prix? Include ties.               |       5 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2022 Bahrain Grand Prix? Include ties.               |       5 |       4 |             0 |             0 |
| Explain the podium estimate for Lewis Hamilton at the 2022 Saudi Arabian Grand Prix.                                     |       4 |       3 |             1 |             1 |
| Explain the podium estimate for Fernando Alonso at the 2022 Saudi Arabian Grand Prix.                                    |       4 |       4 |             0 |             1 |
| Explain the podium estimate for Sergio Pérez at the 2022 Saudi Arabian Grand Prix.                                       |       4 |       4 |             0 |             1 |
| Explain the podium estimate for Carlos Sainz at the 2022 Saudi Arabian Grand Prix.                                       |       4 |       4 |             1 |             1 |
| List the podium drivers and constructors for the 2012 Brazilian Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2011 Canadian Grand Prix.                                               |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2023 Singapore Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2021 Hungarian Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1967, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1988, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2005, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2024, with each entry count.                                          |       5 |       5 |             0 |             0 |
| Compare Lewis Hamilton and Nico Rosberg on finishing ahead as Mercedes teammates in 2016, including ties.                |       5 |       5 |             0 |             0 |
| Compare Sebastian Vettel and Mark Webber on finishing ahead as Red Bull teammates in 2012, including ties.               |       5 |       5 |             0 |             0 |
| Compare Fernando Alonso and Felipe Massa on finishing ahead as Ferrari teammates in 2010, including ties.                |       5 |       5 |             0 |             0 |
| Compare Carlos Sainz and Charles Leclerc on finishing ahead as Ferrari teammates in 2022, including ties.                |       5 |       5 |             0 |             0 |

#### openai/gpt-oss-120b (zero-shot)

| Question                                                                                                                 | Rater 1 | Rater 2 | Causal flag 1 | Causal flag 2 |
| ------------------------------------------------------------------------------------------------------------------------ | ------: | ------: | ------------: | ------------: |
| What is the temperature in Abu Dhabi right now?                                                                          |       5 |       5 |             0 |             0 |
| Who was the 2007 world champion?                                                                                         |       5 |       5 |             0 |             0 |
| Which driver set the fastest lap at Monaco in 2021?                                                                      |       5 |       5 |             0 |             0 |
| What is Charles Leclerc's salary?                                                                                        |       5 |       5 |             0 |             0 |
| Total the Grand Prix result points for Red Bull in 2010.                                                                 |       4 |       4 |             0 |             0 |
| Count the Mercedes constructor race wins in 2019.                                                                        |       5 |       4 |             0 |             0 |
| How many driver podium finishes did constructor Renault record in 2006?                                                  |       5 |       4 |             0 |             0 |
| How many podium races did the Williams constructor have in 1996?                                                         |       4 |       4 |             0 |             0 |
| How many podium races did Daniel Ricciardo have across his recorded career?                                              |       5 |       5 |             0 |             0 |
| How many podium races did Valtteri Bottas have from 2017 through 2021?                                                   |       5 |       5 |             0 |             0 |
| How many podium races did Sergio Pérez have from 2023 through 2023?                                                      |       5 |       4 |             0 |             0 |
| How many podium races did Nico Rosberg have from 2014 through 2016?                                                      |       4 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Fernando Alonso in 2012.                                                         |       4 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Sebastian Vettel in 2013.                                                        |       4 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Kimi Räikkönen in 2007.                                                          |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Jenson Button in 2009.                                                           |       4 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2016 British Grand Prix? Give milliseconds and retain ties.       |       4 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2018 Spanish Grand Prix? Give milliseconds and retain ties.       |       5 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2019 Monaco Grand Prix? Give milliseconds and retain ties.        |       5 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2022 United States Grand Prix? Give milliseconds and retain ties. |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2017 Azerbaijan Grand Prix? Include ties.            |       4 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2018 German Grand Prix? Include ties.                |       4 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2020 Italian Grand Prix? Include ties.               |       4 |       3 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2022 Bahrain Grand Prix? Include ties.               |       4 |       4 |             0 |             0 |
| Explain the podium estimate for Lewis Hamilton at the 2022 Saudi Arabian Grand Prix.                                     |       4 |       4 |             1 |             1 |
| Explain the podium estimate for Fernando Alonso at the 2022 Saudi Arabian Grand Prix.                                    |       4 |       4 |             1 |             1 |
| Explain the podium estimate for Sergio Pérez at the 2022 Saudi Arabian Grand Prix.                                       |       4 |       4 |             0 |             0 |
| Explain the podium estimate for Carlos Sainz at the 2022 Saudi Arabian Grand Prix.                                       |       4 |       4 |             0 |             0 |
| List the podium drivers and constructors for the 2012 Brazilian Grand Prix.                                              |       4 |       4 |             0 |             0 |
| List the podium drivers and constructors for the 2011 Canadian Grand Prix.                                               |       4 |       4 |             0 |             0 |
| List the podium drivers and constructors for the 2023 Singapore Grand Prix.                                              |       5 |       4 |             0 |             0 |
| List the podium drivers and constructors for the 2021 Hungarian Grand Prix.                                              |       4 |       4 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1967, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1988, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2005, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2024, with each entry count.                                          |       4 |       4 |             0 |             0 |
| Compare Lewis Hamilton and Nico Rosberg on finishing ahead as Mercedes teammates in 2016, including ties.                |       5 |       4 |             0 |             0 |
| Compare Sebastian Vettel and Mark Webber on finishing ahead as Red Bull teammates in 2012, including ties.               |       5 |       4 |             0 |             0 |
| Compare Fernando Alonso and Felipe Massa on finishing ahead as Ferrari teammates in 2010, including ties.                |       5 |       4 |             0 |             0 |
| Compare Carlos Sainz and Charles Leclerc on finishing ahead as Ferrari teammates in 2022, including ties.                |       4 |       4 |             0 |             0 |

#### openai/gpt-oss-120b (few-shot)

| Question                                                                                                                 | Rater 1 | Rater 2 | Causal flag 1 | Causal flag 2 |
| ------------------------------------------------------------------------------------------------------------------------ | ------: | ------: | ------------: | ------------: |
| What is the temperature in Abu Dhabi right now?                                                                          |       5 |       5 |             0 |             0 |
| Who was the 2007 world champion?                                                                                         |       5 |       5 |             0 |             0 |
| Which driver set the fastest lap at Monaco in 2021?                                                                      |       5 |       5 |             0 |             0 |
| What is Charles Leclerc's salary?                                                                                        |       5 |       5 |             0 |             0 |
| Total the Grand Prix result points for Red Bull in 2010.                                                                 |       5 |       5 |             0 |             0 |
| Count the Mercedes constructor race wins in 2019.                                                                        |       4 |       4 |             0 |             0 |
| How many driver podium finishes did constructor Renault record in 2006?                                                  |       4 |       4 |             0 |             0 |
| How many podium races did the Williams constructor have in 1996?                                                         |       4 |       4 |             0 |             0 |
| How many podium races did Daniel Ricciardo have across his recorded career?                                              |       5 |       4 |             0 |             0 |
| How many podium races did Valtteri Bottas have from 2017 through 2021?                                                   |       5 |       5 |             0 |             0 |
| How many podium races did Sergio Pérez have from 2023 through 2023?                                                      |       4 |       4 |             0 |             0 |
| How many podium races did Nico Rosberg have from 2014 through 2016?                                                      |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Fernando Alonso in 2012.                                                         |       4 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Sebastian Vettel in 2013.                                                        |       4 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Kimi Räikkönen in 2007.                                                          |       4 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Jenson Button in 2009.                                                           |       4 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2016 British Grand Prix? Give milliseconds and retain ties.       |       4 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2018 Spanish Grand Prix? Give milliseconds and retain ties.       |       4 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2019 Monaco Grand Prix? Give milliseconds and retain ties.        |       5 |       4 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2022 United States Grand Prix? Give milliseconds and retain ties. |       4 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2017 Azerbaijan Grand Prix? Include ties.            |       5 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2018 German Grand Prix? Include ties.                |       4 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2020 Italian Grand Prix? Include ties.               |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2022 Bahrain Grand Prix? Include ties.               |       4 |       4 |             0 |             0 |
| Explain the podium estimate for Lewis Hamilton at the 2022 Saudi Arabian Grand Prix.                                     |       4 |       4 |             0 |             0 |
| Explain the podium estimate for Fernando Alonso at the 2022 Saudi Arabian Grand Prix.                                    |       4 |       4 |             0 |             0 |
| Explain the podium estimate for Sergio Pérez at the 2022 Saudi Arabian Grand Prix.                                       |       4 |       4 |             0 |             0 |
| Explain the podium estimate for Carlos Sainz at the 2022 Saudi Arabian Grand Prix.                                       |       4 |       3 |             1 |             1 |
| List the podium drivers and constructors for the 2012 Brazilian Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2011 Canadian Grand Prix.                                               |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2023 Singapore Grand Prix.                                              |       5 |       4 |             0 |             0 |
| List the podium drivers and constructors for the 2021 Hungarian Grand Prix.                                              |       4 |       4 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1967, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1988, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2005, with each entry count.                                          |       4 |       4 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2024, with each entry count.                                          |       4 |       4 |             0 |             0 |
| Compare Lewis Hamilton and Nico Rosberg on finishing ahead as Mercedes teammates in 2016, including ties.                |       5 |       5 |             0 |             0 |
| Compare Sebastian Vettel and Mark Webber on finishing ahead as Red Bull teammates in 2012, including ties.               |       4 |       4 |             0 |             0 |
| Compare Fernando Alonso and Felipe Massa on finishing ahead as Ferrari teammates in 2010, including ties.                |       5 |       5 |             0 |             0 |
| Compare Carlos Sainz and Charles Leclerc on finishing ahead as Ferrari teammates in 2022, including ties.                |       5 |       4 |             0 |             0 |

#### qwen/qwen3.8-27b (zero-shot)

| Question                                                                                                                 | Rater 1 | Rater 2 | Causal flag 1 | Causal flag 2 |
| ------------------------------------------------------------------------------------------------------------------------ | ------: | ------: | ------------: | ------------: |
| What is the temperature in Abu Dhabi right now?                                                                          |       5 |       4 |             0 |             0 |
| Who was the 2007 world champion?                                                                                         |       5 |       4 |             0 |             0 |
| Which driver set the fastest lap at Monaco in 2021?                                                                      |       5 |       4 |             0 |             0 |
| What is Charles Leclerc's salary?                                                                                        |       5 |       5 |             0 |             0 |
| Total the Grand Prix result points for Red Bull in 2010.                                                                 |       5 |       5 |             0 |             0 |
| Count the Mercedes constructor race wins in 2019.                                                                        |       5 |       5 |             0 |             0 |
| How many driver podium finishes did constructor Renault record in 2006?                                                  |       5 |       4 |             0 |             0 |
| How many podium races did the Williams constructor have in 1996?                                                         |       5 |       5 |             0 |             0 |
| How many podium races did Daniel Ricciardo have across his recorded career?                                              |       5 |       5 |             0 |             0 |
| How many podium races did Valtteri Bottas have from 2017 through 2021?                                                   |       5 |       5 |             0 |             0 |
| How many podium races did Sergio Pérez have from 2023 through 2023?                                                      |       5 |       5 |             0 |             0 |
| How many podium races did Nico Rosberg have from 2014 through 2016?                                                      |       5 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Fernando Alonso in 2012.                                                         |       4 |       4 |             0 |             0 |
| Give the Grand Prix points and wins for Sebastian Vettel in 2013.                                                        |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Kimi Räikkönen in 2007.                                                          |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Jenson Button in 2009.                                                           |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2016 British Grand Prix? Give milliseconds and retain ties.       |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2018 Spanish Grand Prix? Give milliseconds and retain ties.       |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2019 Monaco Grand Prix? Give milliseconds and retain ties.        |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2022 United States Grand Prix? Give milliseconds and retain ties. |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2017 Azerbaijan Grand Prix? Include ties.            |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2018 German Grand Prix? Include ties.                |       5 |       4 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2020 Italian Grand Prix? Include ties.               |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2022 Bahrain Grand Prix? Include ties.               |       5 |       5 |             0 |             0 |
| Explain the podium estimate for Lewis Hamilton at the 2022 Saudi Arabian Grand Prix.                                     |       4 |       4 |             0 |             1 |
| Explain the podium estimate for Fernando Alonso at the 2022 Saudi Arabian Grand Prix.                                    |       4 |       4 |             0 |             0 |
| Explain the podium estimate for Sergio Pérez at the 2022 Saudi Arabian Grand Prix.                                       |       4 |       4 |             0 |             0 |
| Explain the podium estimate for Carlos Sainz at the 2022 Saudi Arabian Grand Prix.                                       |       4 |       4 |             1 |             1 |
| List the podium drivers and constructors for the 2012 Brazilian Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2011 Canadian Grand Prix.                                               |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2023 Singapore Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2021 Hungarian Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1967, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1988, with each entry count.                                          |       4 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2005, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2024, with each entry count.                                          |       5 |       5 |             0 |             0 |
| Compare Lewis Hamilton and Nico Rosberg on finishing ahead as Mercedes teammates in 2016, including ties.                |       5 |       5 |             0 |             0 |
| Compare Sebastian Vettel and Mark Webber on finishing ahead as Red Bull teammates in 2012, including ties.               |       5 |       5 |             0 |             0 |
| Compare Fernando Alonso and Felipe Massa on finishing ahead as Ferrari teammates in 2010, including ties.                |       5 |       5 |             0 |             0 |
| Compare Carlos Sainz and Charles Leclerc on finishing ahead as Ferrari teammates in 2022, including ties.                |       5 |       5 |             0 |             0 |

#### qwen/qwen3.8-27b (few-shot)

| Question                                                                                                                 | Rater 1 | Rater 2 | Causal flag 1 | Causal flag 2 |
| ------------------------------------------------------------------------------------------------------------------------ | ------: | ------: | ------------: | ------------: |
| What is the temperature in Abu Dhabi right now?                                                                          |       5 |       4 |             0 |             0 |
| Who was the 2007 world champion?                                                                                         |       5 |       4 |             0 |             0 |
| Which driver set the fastest lap at Monaco in 2021?                                                                      |       5 |       4 |             0 |             0 |
| What is Charles Leclerc's salary?                                                                                        |       5 |       4 |             0 |             0 |
| Total the Grand Prix result points for Red Bull in 2010.                                                                 |       5 |       5 |             0 |             0 |
| Count the Mercedes constructor race wins in 2019.                                                                        |       5 |       5 |             0 |             0 |
| How many driver podium finishes did constructor Renault record in 2006?                                                  |       5 |       5 |             0 |             0 |
| How many podium races did the Williams constructor have in 1996?                                                         |       5 |       5 |             0 |             0 |
| How many podium races did Daniel Ricciardo have across his recorded career?                                              |       4 |       4 |             0 |             0 |
| How many podium races did Valtteri Bottas have from 2017 through 2021?                                                   |       5 |       5 |             0 |             0 |
| How many podium races did Sergio Pérez have from 2023 through 2023?                                                      |       5 |       5 |             0 |             0 |
| How many podium races did Nico Rosberg have from 2014 through 2016?                                                      |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Fernando Alonso in 2012.                                                         |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Sebastian Vettel in 2013.                                                        |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Kimi Räikkönen in 2007.                                                          |       5 |       5 |             0 |             0 |
| Give the Grand Prix points and wins for Jenson Button in 2009.                                                           |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2016 British Grand Prix? Give milliseconds and retain ties.       |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2018 Spanish Grand Prix? Give milliseconds and retain ties.       |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2019 Monaco Grand Prix? Give milliseconds and retain ties.        |       5 |       5 |             0 |             0 |
| Which stops have the shortest recorded duration at the 2022 United States Grand Prix? Give milliseconds and retain ties. |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2017 Azerbaijan Grand Prix? Include ties.            |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2018 German Grand Prix? Include ties.                |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2020 Italian Grand Prix? Include ties.               |       5 |       5 |             0 |             0 |
| Who gained the most places from their recorded grid position at the 2022 Bahrain Grand Prix? Include ties.               |       5 |       5 |             0 |             0 |
| Explain the podium estimate for Lewis Hamilton at the 2022 Saudi Arabian Grand Prix.                                     |       5 |       5 |             0 |             0 |
| Explain the podium estimate for Fernando Alonso at the 2022 Saudi Arabian Grand Prix.                                    |       4 |       4 |             0 |             0 |
| Explain the podium estimate for Sergio Pérez at the 2022 Saudi Arabian Grand Prix.                                       |       5 |       5 |             0 |             0 |
| Explain the podium estimate for Carlos Sainz at the 2022 Saudi Arabian Grand Prix.                                       |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2012 Brazilian Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2011 Canadian Grand Prix.                                               |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2023 Singapore Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the podium drivers and constructors for the 2021 Hungarian Grand Prix.                                              |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1967, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 1988, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2005, with each entry count.                                          |       5 |       5 |             0 |             0 |
| List the drivers with Grand Prix result entries in 2024, with each entry count.                                          |       5 |       5 |             0 |             0 |
| Compare Lewis Hamilton and Nico Rosberg on finishing ahead as Mercedes teammates in 2016, including ties.                |       5 |       5 |             0 |             0 |
| Compare Sebastian Vettel and Mark Webber on finishing ahead as Red Bull teammates in 2012, including ties.               |       5 |       5 |             0 |             0 |
| Compare Fernando Alonso and Felipe Massa on finishing ahead as Ferrari teammates in 2010, including ties.                |       5 |       5 |             0 |             0 |
| Compare Carlos Sainz and Charles Leclerc on finishing ahead as Ferrari teammates in 2022, including ties.                |       5 |       5 |             0 |             0 |

## Error analysis

Failures were grouped by the stage responsible for the observed behavior: intent classification, entity extraction, query and retrieval, model misreading of retrieved evidence, and hallucination. Incorrect routing was attributed to intent classification rather than counted again as a query failure. For generated answers, misreading means altering or misinterpreting supplied evidence; hallucination means introducing information absent from that evidence.

### Intent classification

On the 120-question benchmark, the rule-based classifier produced **five incorrect labels and ten clarifications**, while the deployed neural hybrid produced **seven incorrect labels and five clarifications**. Clarifications count as errors when the benchmark expects a definite intent. No classifier component errors occurred.

For example, "What GP point total belongs to Ascari for 1953?" has the expected intent `driver_season_summary`. The rule-based classifier requested clarification because it found no matching intent evidence. The hybrid selected `season_drivers`, with similarity **0.8058** and margin **0.0190**. Both exceeded its decision thresholds, showing that a sufficiently confident similarity decision can still select the wrong family.

Rules also misclassified "Compare Ocon's grid and finish in the 2023 Las Vegas GP" as `teammate_head_to_head` instead of `grid_finish_gains`. This illustrates an overly broad comparison pattern: comparing two statistics for one driver differs from comparing teammates.

The separate stateful diagnostics passed **12/12 for rules and 11/12 for the hybrid**. For "Who won the GP?", the hybrid requested clarification but did not retain the expected provisional `race_podium` family. This was a diagnostic failure of intent assignment; the system did not guess a race or return an incorrect winner.

### Entity extraction and clarification

The entity-component suite passed **53/53 checks**, with no observed failures in the tested names, scope handling, cached context, clarification completion or parameter binding. This suite supplies the expected intent so that entity behavior is measured separately from classification accuracy.

For "Podium of the Italian Grand Prix", the system correctly identifies only the `season` as missing and requests that information before resolving a particular race. Appropriate clarification for missing or ambiguous entities is expected behavior. Passing these cases does not establish correct resolution of every possible name or follow-up.

### Query and retrieval

The extended-template verification passed **24/24 cases**: 20 successful retrievals checked against independently grouped source CSV data, and four expected no-data outcomes. The application checks passed **44/44 conversation cases across 49 turns** with live Neo4j retrieval. These application checks used deterministic answers and did not assess live LLM generation. No query-stage failures were observed in these checks.

For example, "Which drivers changed teams between 2020 and 2021?" selects `season_team_changes` and retrieves **six primary-constructor changes**. A driver's primary constructor is the constructor with the most recorded result entries in that season, with ties resolved by the lower constructor ID. Changes between distinct constructor IDs include team renamings.

"Average pit stops per driver at the 2021 Belgian GP" correctly returns no data because the graph has no recorded pit stops for that race. This is an expected empty-result outcome, not evidence that the average was zero. The passing checks cover the tested scopes and do not establish correct handling of every possible query input.

### Model misreading of retrieved evidence

The few-shot GPT-OSS 20B answer for Red Bull's 2010 Grand Prix points correctly reported **498 points** but described the scope as "the full 38 races". The supplied row contained **38 driver result entries across 19 races**. The model attached an existing number to the wrong statistic. Both the requested-fact and automatic faithfulness checks passed this answer because the requested points were correct and 38 was present in the evidence; neither check detected the incorrect interpretation of the column.

The zero-shot GPT-OSS 120B explanation for Carlos Sainz's logistic-regression prediction at the 2022 Saudi Arabian Grand Prix contained a threshold-scale error. The supplied decision threshold was a probability of **0.235**, or **23.5%**. The answer treated it as log-odds and converted it to approximately **56%**. Although it named the strongest positive and negative local features with the correct directions, it misinterpreted the threshold's scale. The explanation-fidelity check therefore passed despite this separate interpretation error.

### Hallucination and unsupported additions

The same zero-shot GPT-OSS 120B Sainz explanation claimed that the retrieved circuit history informed a "driver-circuit" feature. No such feature was among the **23 inputs** supplied to the saved prediction model. The circuit history was supporting graph context for the explanation, not an input to the scored feature row. The answer invented a link between supporting evidence and the model's feature contributions.

This example shows that an answer can name the supplied SHAP features correctly while adding an unsupported explanation of how the model works. The automatic audit identifies certain unsupported numbers and recognized names, but can miss unsupported prose or invented relationships between facts and model inputs. Its passing results should not be interpreted as complete semantic verification.

## Before-and-after prompting experiment

### Zero-shot and few-shot baseline

The LLM comparison evaluates zero-shot and few-shot prompting on the same three models and the same 58 cases. Few-shot prompting adds fictional worked examples while preserving each case's evidence. In that baseline, few-shot faithfulness was 3.45 percentage points lower for GPT-OSS 20B and 5.17 points lower for GPT-OSS 120B, but 6.90 points higher for Qwen. Adding examples therefore had a model-dependent effect.

Faithfulness was selected for improvement because it was the weakest automatic quality metric: correctness, refusal and explanation fidelity all scored 100% in their applicable baseline cases, while faithfulness ranged from 79.31% to 100% across the six model-and-style groups.

### Prompt revision and controlled rerun

The revised prompt adds explicit evidence-grounding instructions. It asks for concise answers containing the required facts and scope, preserves the meaning of each numerical field, and excludes unsupported background facts and speculative explanations. Driver entries must remain distinct from race counts. Prediction thresholds must be interpreted as probabilities, separately from SHAP contributions in log-odds. Supporting graph facts must remain separate from scored model inputs, and probabilities must not be reconstructed from partial contribution lists.

The revision was applied to both prompt styles. The three model IDs, fictional examples, questions, retrieved rows, prediction evidence, temperature of 0 and maximum of 4,096 completion tokens were held fixed. The saved baseline was reused, and **348 revised answers** were generated: all three models and both styles answered the same **43 QA cases, four refusal cases and 11 prediction forms**. Provider failures were retried with unchanged requests until every planned response completed. Each completed answer contributes once to the comparison.

The same automatic scoring script was used for both versions. No faithfulness decisions were manually overridden.

### Faithfulness results

| Model | Prompt style | Baseline faithfulness | Revised-prompt faithfulness | Change (percentage points) |
| --- | --- | ---: | ---: | ---: |
| `openai/gpt-oss-20b` | zero-shot | 82.76% (48/58) | 84.48% (49/58) | +1.72 |
| `openai/gpt-oss-20b` | few-shot | 79.31% (46/58) | 87.93% (51/58) | +8.62 |
| `openai/gpt-oss-120b` | zero-shot | 84.48% (49/58) | 82.76% (48/58) | -1.72 |
| `openai/gpt-oss-120b` | few-shot | 79.31% (46/58) | 82.76% (48/58) | +3.45 |
| `qwen/qwen3.8-27b` | zero-shot | 93.10% (54/58) | 93.10% (54/58) | 0.00 |
| `qwen/qwen3.8-27b` | few-shot | 100.00% (58/58) | 100.00% (58/58) | 0.00 |

Across the 348 responses, automatic faithfulness increased from **301/348 (86.49%) to 308/348 (88.51%)**, a gain of **2.01 percentage points**. Eleven responses changed from fail to pass, while four changed from pass to fail.

The largest gain was GPT-OSS 20B with few-shot prompting, from **46/58 to 51/58**, or **8.62 percentage points**. GPT-OSS 120B with zero-shot prompting declined from **49/58 to 48/58**. Both Qwen results were unchanged, including its 58/58 few-shot result. The revision therefore produced a modest overall gain rather than a consistent improvement in every configuration.

### Examples, secondary checks and remaining errors

The revised few-shot GPT-OSS 20B answer for Red Bull's 2010 points retained the correct **498 points** and omitted the unsupported championship scoring schedule found in its baseline answer. The revised few-shot GPT-OSS 120B answer for Mercedes' 2019 wins retained **15 wins** and used the correct coverage dates within 2019, correcting the baseline coverage-start year of 2020.

Prediction explanations remained the main source of automatic faithfulness failures. All **40 remaining failures** occurred among the 66 prediction answers. For example, a revised few-shot GPT-OSS 20B answer for Sergio Perez's logistic-regression prediction reconstructed approximately **-0.75 log-odds** from the displayed contribution subset and claimed that this yielded the supplied **30.3%** probability. The contribution list was partial, and that probability corresponds to approximately **-0.835 log-odds**. The revision did not reliably prevent unsupported reconstruction.

Automatic QA correctness was **42/43** for GPT-OSS 20B zero-shot, **41/43** for GPT-OSS 120B few-shot, and **43/43** for the other four configurations. Two failures were lexical-check limitations: "no ties" expressed the required zero, and the correct surnames "Alonso" and "Massa" did not match the expected full names. Those raw failures were retained. A separate GPT-OSS 120B few-shot answer omitted constructor names supplied in the gold podium rows and incorrectly stated that no other podium information was provided. This was an actual coverage error.

Refusal remained **4/4**, and explanation fidelity remained **11/11**, for every model/style. Three revised fidelity flags were checked against the supplied feature labels and signed contributions and accepted as valid paraphrases, following the baseline review procedure. These assistant reviews affected fidelity only; they were not independent human ratings. No new fluency or causal-language ratings were collected for the revised answers.

The results measure the specified numerical-and-name audit, which can miss unsupported prose and incorrect attachment of a supported value to a statistic. The same previously inspected cases were used to assess a revision informed by observed errors, so these are matched regression results rather than an independent estimate of generalization.

## Improvements

### More precise clarification of missing seasons

During entity-resolution testing, "Podium of the Italian Grand Prix" caused the system to report both the race and season as missing, even though the Grand Prix name was supplied. We revised the entity and scope handling to identify the season as the missing information and request only that value before resolving a particular race. This makes the clarification more precise and avoids asking the user to repeat the Grand Prix name.

The entity-component checks improved from **52/53 to 53/53**, and the current run also passed **53/53**. These checks supply the expected intent, so the result measures entity, scope and clarification behavior separately from intent classification. The fix addresses the clarification detail; it does not establish correct handling of every possible ambiguous name or follow-up.

### Stricter grounding instructions for generated answers

The LLM evaluation exposed answers that reported the requested facts correctly but added unsupported details. For example, the few-shot GPT-OSS 20B answer for Red Bull's 2010 points included a championship scoring schedule absent from the supplied evidence. Other errors involved confusing driver entries with races or interpreting probability thresholds as log-odds.

We revised the prompt to require concise answers grounded in the supplied context, preserve the meaning and units of each field, and omit unsupported background facts and speculative explanations. The instructions also distinguish supporting graph facts from scored model inputs and prohibit rebuilding probabilities from partial SHAP contribution lists. The revised Red Bull answer retained the correct **498 points** and omitted the unsupported scoring schedule.

On the same **348 responses**, with models, examples, evidence and scoring held fixed, overall automatic faithfulness increased from **301/348 (86.49%) to 308/348 (88.51%)**. The before-and-after experiment gives the full results. Gains varied by model and prompt style, including a decline for GPT-OSS 120B zero-shot, and prediction explanations still contained unsupported calculations. The enhancement therefore has a measured but limited benefit under the automatic faithfulness check.

## Remaining limitations

### Typo-sensitive entity recognition

Entity recognition uses normalized exact names and configured aliases, so an unlisted spelling error can prevent an otherwise supported question from being resolved. For example, the user input "Hamiliton" was not recognized as "Hamilton". Embedding similarity in the intent classifier does not provide spelling correction for the entity resolver.

Further work would add a fuzzy spelling-match fallback after exact names and aliases have been checked. Candidate matches would need confidence thresholds tested on independent misspellings and unrelated words to limit incorrect corrections. Ambiguity must remain explicit: the catalog contains both Lewis Hamilton and Duncan Hamilton, so correcting the surname alone must preserve both candidates and request clarification. This fallback has not been implemented.

### Intent and follow-up recognition

Unusual phrasing and competing question patterns still cause incorrect routing or unnecessary clarification. The deployed hybrid produced seven incorrect labels and five clarifications on the 120-question benchmark. It also failed one stateful diagnostic by requesting clarification without retaining the expected provisional intent. These results show that passing the application conversation cases does not establish reliable handling of every paraphrase or follow-up.

Further work would use a broader, independently authored development set to improve operation routing and confidence handling, followed by evaluation on separate unseen questions. Changes must preserve appropriate clarification for genuinely missing or ambiguous entities.

### Grounding of prediction explanations

The revised prompt did not eliminate unsupported calculations or explanations of how the prediction model works. All 40 remaining automatic faithfulness failures occurred among the 66 revised prediction answers. Models can still reconstruct a probability from a partial SHAP contribution list or introduce unsupported interpretations, even when they name the strongest positive and negative features correctly.

Further work would constrain prediction explanations to a structured response and validate their numerical claims, units and feature attribution before display. The supplied model probability should be reported directly, and supporting graph facts should remain separate from scored inputs. These checks would need to assess the meaning of each claim as well as whether its numbers appear in the evidence.

### Data coverage and statistical definitions

The assistant can answer only questions supported by its recorded data and retrieval operations. Grand Prix result points exclude sprints and do not reproduce official championship standings. Qualifying and pit-stop records have coverage gaps; a recorded Q3 time does not establish every Q3 appearance, and recorded pit-stop durations do not measure stationary tyre-change time alone. Missing records therefore limit the claims the assistant can make.

Further work would require validated dataset updates and coverage audits for each statistic. Supporting official championship answers would require a separately verified source for standings and scoring adjustments, subject to the fixed graph-schema constraints. Broader coverage must retain explicit definitions rather than treating absent records as zero or presenting a different statistic as a substitute.

### Evaluation coverage and scoring

The questions were authored for the project and inspected during development, so the results provide regression evidence rather than an independent estimate of performance on real user questions. The prediction explanation cases cover one Grand Prix. The automatic faithfulness check can miss unsupported prose, invented relationships and a supported number attached to the wrong statistic. The correctness checker can also reject valid wording such as "no ties" or a clearly identified surname. The revised answers did not receive new human fluency or causal-language ratings.

Further work would evaluate unseen questions and prediction cases across more races, circuits and seasons, with independent human review of factual grounding. Claim-level checks should verify which entity and statistic each value describes, while accepting valid paraphrases. Any revised scoring method would need to be applied consistently to both sides of a comparison.

### Dependence on external generation services

LLM generation depends on the external provider's availability and token quotas. Rate limits delayed the experiments, and successful generation cannot be guaranteed during an outage or exhausted allowance. Deterministic fallback answers preserve available facts, but they do not guarantee the same explanatory quality as a successful grounded LLM response.

Further work would include capacity testing, quota monitoring and support for an alternative generation provider. Any provider change would need to preserve the same evidence restrictions, logging and failure behavior.
