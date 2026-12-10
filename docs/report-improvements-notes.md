# Improvements and historical evidence reserved for later report sections

These notes are separate from the submitted report's error analysis. That section describes only the evaluation run on 10 December 2026. Historical comparisons below are reserved for the improvements or before-and-after sections.

## Implemented changes with recorded evidence

### More precise missing-season clarification

- Question: "Podium of the Italian Grand Prix".
- Initial behavior: both `season` and `race` were reported missing, although the Grand Prix name was already supplied.
- Corrected behavior: `missing_scope`, with only `season` missing.
- Recorded entity-component results: 52/53 initially, then 53/53. The current run also passes 53/53.
- Evidence: `evaluation/results/stage4/entity-first.json`, `evaluation/results/stage4/checks-v1/entity-components.json`, and `evaluation/results/error-analysis-current-20261210-entities.json`.
- This was a clarification-detail fix, not a correction to a wrongly executed race query.

### Executable retrieval for recognized operations

- Initially, "Which drivers changed teams between 2020 and 2021?" selected `season_drivers` but could not execute because `season_team_changes` was missing.
- "How reliable was Williams between 2014 and 2021?" similarly identified an operation whose public retrieval template was missing.
- The implemented retrieval operations include primary-constructor changes and classified-finish reliability. The team-change query returns six drivers; distinct constructor IDs include renamed teams. The Williams query returns 266 classified finishes from 320 entries, or 83.125%.
- Current verification passes 24/24 extended retrieval cases and 44/44 application cases with live Neo4j retrieval.
- Evidence: `logs/9dc1109b-ffe4-4409-9dea-4c0ccadb4bd2.jsonl`, `docs/template-completion.md`, `evaluation/results/error-analysis-current-20261210-retrieval.json`, and `evaluation/results/error-analysis-current-20261210-flows.json`.
- Missing templates were integration limitations. Do not describe them as incorrect Cypher output or as remaining failures in the current run.

### Evaluation capture selection

- The conversation checker selected an older capture whose retrieval-source hashes no longer matched the current code.
- The checker now accepts `--capture`, defaults to the current v5 capture, and records the selected capture in its output.
- Generation preparation also accepts an explicit capture. A fresh capture was used for the current checks.
- This improves evaluation reproducibility; it is not an improvement to answer quality.

## Historical model observations, not implementation improvements

- The original 348-response comparison includes a GPT-OSS 120B answer changing Mercedes' coverage start from 2019-03-17 to 2020-03-17, despite correctly reporting 15 wins.
- It also includes a GPT-OSS 20B answer adding an unsupported scoring schedule to Red Bull's correct 498-point answer.
- The inspected new Red Bull answer did not contain that scoring schedule. It instead misread 38 driver entries as 38 races, despite 19 races being supplied separately.
- Output differences under identical prompts are observations across generation runs. No prompt or model change was applied between these runs, so these differences must not be presented as demonstrated implementation improvements.
- The probability-versus-log-odds threshold error appears in both inspected Sainz explanations. It remains an unresolved issue.
- The original audit, all 348 paired prompts/evidence, and production generation sources were verified. Its offline re-audit reproduced its results exactly. Keep those results separate from the 49 completed answers in the partial new generation run.
- Evidence: `evaluation/results/stage5/report-llm-v1-audit.json`, `evaluation/results/error-analysis-current-20261210-evidence-check.json`, and `evaluation/results/error-analysis-current-20261210-supplemental-audit.json`.

## Candidate improvements requiring a separate experiment

These are proposals, not implemented fixes or measured gains:

- Make probability thresholds and SHAP contribution units explicit as separate fields and prompt instructions.
- Label constructor entries as driver-result entries and distinguish them from distinct race counts.
- State that supporting graph facts are explanation context and are not scored model inputs unless they appear in the supplied feature list.
- Extend semantic checks to verify which statistic a number describes, rather than accepting any number present elsewhere in the evidence.

Freeze a baseline and the relevant cases before testing a selected change. Use the same models and evidence for its before-and-after measurement, and record provider failures separately from semantic errors.

## Measured grounding-prompt revision

The instruction-related proposals were implemented as `grounded-v2`; the evidence schema, examples, generation settings and automatic scoring rules were held fixed. All 348 revised responses completed on the same 58 cases as the baseline. Overall automatic faithfulness increased from 301/348 to 308/348 (+2.01 percentage points), with 11 fixes and four regressions. The largest gain was GPT-OSS 20B few-shot (+8.62 points); GPT-OSS 120B zero-shot declined by 1.72 points. Qwen was unchanged.

The completed experiment and limitations are documented in `docs/faithfulness-prompt-experiment.md` and the report's before-and-after section. Separate unit fields in the evidence schema and broader semantic validation remain proposals; those changes were not part of this prompt-only experiment. Remaining prediction errors include reconstruction from partial SHAP lists, so the prompt change must not be described as eliminating hallucination.
