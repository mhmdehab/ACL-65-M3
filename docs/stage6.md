# Stage 6: Huksha

Implemented on 7 December 2026. The two-view Streamlit application connects the existing classifier, entity resolver, graph retrieval, saved podium models, SHAP and generation layer. Launch from the root:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Delivered behavior

- Chat renders a single conversation with two distinct approved model selectors, fixed historical answer labels, shared retrieval/prompt evidence, clarifications and refusals. Refusals have no retrieval trace. Missing API keys preserve facts and show exactly `API connection error` in affected columns.
- The sidebar exposes context, IDs, scope, reused slots, pending clarification and actual current-session history. New Chat resets context and drafts. Conversation state and inference resources are owned by each Streamlit session.
- `session.controller.chat` honors proposed context and pending disposition. Reusing an action ID returns the existing turn without understanding, retrieval, generation or another log record. Ordinary UI reruns render stored answers; prediction handoffs never score automatically.
- Evidence panels show intent/entities, scope, Cypher, parameters and raw rows. Race-podium results additionally render the actual retrieved graph, node and edge tables, and relationship statements.
- Prediction offers historical M1 entries and manual hypothetical forms, all 23 editable features in five groups, all three ML models, and one selected explanation LLM. Available historical values take precedence over defaults. Missing measurements use the selected model's saved imputer values with truthful flags/counts. Manual numeric defaults use that model's medians; binary defaults retain the shared training-mode reference.
- Explicit form edits survive navigation and unrelated reruns. Changing only the ML model refreshes computed/default fields and preserves explicit edits. Changing historical identity refreshes the entry's fields. Any feature, ML model, explanation model or prompt-style change invalidates the current prediction display.
- Validation rejects blanks, nonfinite numbers, out-of-range/integer/binary inputs, inconsistent missingness/standings/form flags and the historical grid-0 encoding mismatch. Errors name individual fields and prevent scoring.
- Predict uses the exact reviewed row and saved threshold. Live SHAP reconstructs log-odds; a cumulative waterfall shows all contributions with teal positive and blue negative bars. Actual finish is fetched separately from the outcomes table and never passed into generation. Edited historical inputs are hypothetical and keep the original event's outcome clearly labelled.
- Missing graph support leaves model and SHAP results available. Manual scenarios without reliable identities/date omit support rather than inventing metadata. Recognized partial handoff identities remain visible in hypothetical mode.

## Persistence and compatibility

`session.records.TurnLog` is a version-2 subclass of the frozen Stage 1 record. It adds the two required statuses, `prompt_too_large` and `component_error`, plus a shared evidence reference and supporting retrievals. This intentionally leaves `contracts.py` byte-identical: the deployed classifier and gold snapshots verify its original hash. Production session code uses the extended class.

Prompt overflow preserves completed retrieval or prediction and the deterministic displayed answer, with null `llm_results`. Input-understanding component errors retain available decisions, with retrieval/prediction/generation null. The writer retains explicit nulls, exact prompts/answers, provider usage and latency when available. Schema-1 records still reload as JSON.

Each session writes its own UUID-named JSONL file under configured `F1_LOG_DIR` (default ignored `logs/`). Writes use a temporary file, flush/fsync, and atomic replacement. Repeated identical turn IDs are idempotent; conflicting IDs are rejected. Failed saves remain queued in memory with a visible retry control. This is audit persistence, not automatic recovery of browser session state after process restart.

The existing M1 metadata export used CRLF sources while this checkout uses LF. `check_provenance(..., data_dir=...)` verifies raw loaded-file hashes and permits only proven LF/CRLF equivalence with the frozen export. It still rejects changed values, a substituted model, or an unrelated supplied hash. No source CSV, model or frozen result was rewritten. Streamlit plots use the noninteractive Agg backend to avoid Tk failures on worker threads.

## Verification and QA findings

See [machine-readable verification](stage6-verification.json), [offline QA](stage6-qa-offline.json), and [live QA](stage6-qa-live.json). The QA runner uses the production controller and frozen deployed classifier. Provider calls are disabled; answers use the real missing-key fallback. Repeated action IDs and JSONL reload counts are checked for every turn.

Final regression suite: **268 tests and 72 subtests passed** in 54.12 seconds. The only warning is the existing Sentence Transformers dimension-method deprecation. The JUnit report is saved locally under `.cache/stage6/tests-final.xml`; its checksum is in the verification summary.

Both QA runs pass **39/44 cases**. Live results for correctly routed queries match the frozen query-generated rows. The same five failures occur offline and live:

| Case | Observed failure |
| --- | --- |
| `constructor_season_points-04` | Williams is interpreted as driver Jonathan Williams (ID 395), selecting driver-season retrieval instead of constructor ID 3. |
| `season_drivers-01` through `season_drivers-04` | The frozen classifier/entity path asks for a missing entity rather than listing season entrants. |

These are retained regression findings, not a new generalization claim. They were not used to recalibrate or silently modify the frozen deployment. Stage 7 should address them with versioned evaluation alongside deferred S4-01 (ordinary words beginning with `bet` can trigger refusal).

Focused tests cover clarification/refusal/pending consumption, idempotency, session isolation, persistence retry, both new statuses, old-log reload, malformed input and semantic validation, newline/content integrity, all three model predictions with missing historical inputs and manual inputs, SHAP parity, observed-outcome separation, prompt overflow after scoring, chat handoff, navigation/edit invalidation, reset, paired fallback columns, actual graph rendering and unchanged historical model labels after selector changes.

Neo4j was initially unavailable ([probe](stage6-graph-probe.json)); after the user restored it, the full live 44-case run completed. No live Groq requests, training, graph writes, dependency-lock changes, commits or pushes occurred.

## Visual checks and remaining acceptance

The original browser attempts under `.cache/stage6/visual/` predate the approved redesign and were not final visual acceptance. On 7 December the user supplied the reference image, approved an imagegen preview, selected the name **Huksha**, and authorized implementation. The approved interface has charcoal surfaces, red lighting and an orbital emblem, a compact sidebar, clickable suggestion cards, and a bottom composer containing both model selectors. The prediction form, result cards, graph drawing and SHAP plot use the same visual system. Existing session, retrieval and prediction logic was preserved.

Desktop verification is recorded in [Huksha UI verification](huksha-ui-verification.json). Headless Edge passed at 1440×1000 and 1366×768 for the welcome layout, with no composer overlap or horizontal overflow. The walkthrough also checked keyboard navigation focus, sidebar collapse/reopen, a suggestion-card submission, paired fallback answers and evidence, chat-to-prediction handoff, and a reviewed prediction with live SHAP and a separate historical outcome. No Streamlit exceptions or live provider calls occurred. Screenshots under `.cache/stage6/visual-huksha/` were captured after Streamlit reported `notRunning`; the welcome, conversation, form and results were visually inspected. All three existing UI regression tests pass (14.56 seconds), covering reset, edited-input invalidation, refusal versus database outage, paired answers, graph rendering, and historical answer preservation when selectors change.

Mobile visual checks were explicitly skipped at the user's request. Stage 6's five known QA failures remain open; this UI redesign does not alter the frozen classifier. Stage 7 owns the full live three-model/prompt-style comparison, two human raters and measured improvement. Stage 8 owns the report/submission deliverables.

## Reproduce

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/check_stage6.py --output .cache/stage6/qa-new.json
.\.venv\Scripts\python.exe scripts/check_stage6.py --live --output .cache/stage6/qa-live-new.json
```

Use new output filenames to preserve first-run evidence. Optional browser verification requires Playwright and an installed Microsoft Edge, separate from runtime dependencies: `python scripts/check_stage6_visual.py --desktop-only`. That script creates an isolated local server/browser, explicitly blanks the Groq key, records screenshots under `.cache/stage6/visual-huksha/`, and stops its server afterwards. This workspace's existing Playwright tools are under `.cache/browser-check`; set `PYTHONPATH` to that directory when using them. `--output` selects another screenshot directory; `--home-only` checks just the shell and welcome layout.

Broader demonstration checks still include missing/ambiguous entities and follow-ups, refusal/cache preservation, observed zero versus empty results, all three models, edited hypothetical rows and save retry. The redesign's desktop walkthrough and focused regression tests are not a new full QA benchmark. Record actual observations; do not fill in unperformed checks.
