# Project context for a new chat

Last updated: **7 December 2026**, Africa/Cairo.

**UI redesign, 7 December 2026:** the user approved an imagegen mockup and renamed the assistant **Huksha**. The UI now follows the supplied reference with charcoal surfaces, red glow and a local orbital emblem, compact navigation, three suggestion cards, and a bottom composer with both model selectors. Prediction, evidence and session behavior remain connected to the existing implementation. Desktop review is scoped to this redesign; the user explicitly skipped mobile checks. See [Stage 6](docs/stage6.md) for verification and remaining functional limitations.

## Start here

**Stage 6 application integration is implemented (7 December 2026).** Launch with `.\.venv\Scripts\python.exe -m streamlit run app.py`. Read [docs/stage6.md](docs/stage6.md) and [verification](docs/stage6-verification.json) first; older “application not implemented” and “Stage 6 next” statements below are historical. Both offline-snapshot and live Neo4j application QA runs pass 39/44 cases. Five frozen classifier/entity failures remain for Stage 7, alongside S4-01. No live Groq calls were made during Stage 6. The approved Huksha redesign passes desktop browser checks and three UI regression tests; [redesign verification](docs/huksha-ui-verification.json) supersedes the earlier blocked desktop screenshot retry. Mobile review was skipped at the user's request.

Implemented: isolated session state, pending clarification consumption, two-model chat, trace/actual graph rendering, historical/manual prediction drafts, semantic validation, all three saved models and live SHAP, separate actual outcomes, and atomic/idempotent JSONL logs. Numeric prefilling follows the Stage 6 proposal accepted through implementation: preserve historical values, impute only missing historical measurements, and use selected-model defaults for unspecified manual values. Explicit edits survive unrelated reruns and model changes; changing historical identity refreshes the draft.

Application `session.records.TurnLog` extends the frozen Stage 1 record with schema version 2 and `prompt_too_large`/`component_error`. The original `contracts.py` stays byte-identical because deployment checks its hash. The metadata verifier now optionally checks LF/CRLF equivalence against explicitly supplied source files, while rejecting actual content changes. Source files, saved models and frozen experiment artifacts were not rewritten.

**Stage 5 generation is complete.** Malformed Groq choices now produce a sanitized factual fallback without losing either chat column or validated usage. V3 offline verification passes 225 tests and 60 subtests, all 372 synthetic generation cells and their cached replay. The six authorized Groq smoke calls remain preserved; no new live provider calls were needed for this fix. The v2 dataset contains 15 scored prediction forms with 27 populated pre-race graph results and three verified empty histories. Its matching two-rater template contains 240 rows. Stage 6 owns session/UI integration and persistence of `prompt_too_large` and `component_error`; the full live comparison and human ratings belong to Stage 7. [Stage 5 handoff](docs/stage5.md) · [V3 verification](docs/stage5-verification-v3.json)

This repository implements a Formula 1 Graph-RAG assistant with Streamlit views for grounded question answering and podium prediction with live SHAP explanations. See the Stage 6 entry above for the current application status.

Read [plan.md](plan.md), [README.md](README.md), [docs/contracts.md](docs/contracts.md), [docs/configuration.md](docs/configuration.md), [docs/stage1.md](docs/stage1.md), [docs/stage2.md](docs/stage2.md), and [docs/stage3.md](docs/stage3.md). The plan is the requirements source; this file is a handoff snapshot. [docs/stage1-verification.json](docs/stage1-verification.json) and [docs/stage2-verification.json](docs/stage2-verification.json) contain measured completion evidence. Recheck actual files and Git status when resuming.

Suggested message for a new chat:

> Read the Stage 4 and Stage 5 handoffs before integrating chat or prediction. Use one resolved request and retrieval for both chat columns. Pass the completed scored form to the selected explanation model. Preserve the original evidence and smoke results.

## User preferences and confirmed choices

- Work incrementally and maintain a well-organized project structure.
- The user explicitly requested no assumptions and clarification when needed. Read existing evidence first; ask about genuinely unresolved requirements rather than inventing decisions or values.
- The user confirmed **Windows + Python 3.12 + CPU** for the dependency lock. Do not ask again.
- The user confirmed **process environment > root .env > Milestone 2/config.txt**, with per-field overrides. Do not ask again.
- The earlier conversational "step 2" meant creating the package structure in the setup checklist, not full-plan Stage 2. Setup is finalized; full-plan Stage 2 is now complete.
- Preserve original milestone files, data, graph schema, and saved models.
- No commits or pushes were performed by the assistant. Preserve all existing uncommitted work.
- Keep the repository private. Submission and the later visibility change remain user/team actions unless explicitly requested.

## Workspace

- Current repository: `C:\Users\moheh\Documents\GitHub\ACL-65-M3`. Earlier Stage 2 work also used `C:\Users\admin\Desktop\ACL-65-M3`.
- Shell: PowerShell. Use `.venv\Scripts\python.exe`.
- Branch: `Milestone3`.
- Verified runtime: Windows x64 / CPU. Stage 4 completion ran Python **3.12.6**; the earlier Stage 2 machine used user-accepted 3.12.7. The package requires Python >=3.12,<3.13.
- The machine's PowerShell script execution policy is Restricted. The setup/verification entrypoints are Python scripts; no policy change is needed.
- No applicable `AGENTS.md` was found during setup; recheck if instructions have since been added.
- Stage 4 completion has uncommitted source/documentation changes and new evaluation artifacts/tests. Use `git status --short` for current details; preserve existing work.

## Initial Stage 1 structure (historical snapshot)

```text
src/f1_assistant/
    contracts.py          Shared typed records and structural validation
    serialization.py      Strict JSON normalization
    config.py             Explicit configuration loading
    preprocessing/        Stage 2: M1 typing, population, features, cache
    prediction/           Stage 2: model loading, SHAP, metadata (validation: Stage 6)
    classification/       Placeholder for rules and embeddings
    entities/             Placeholder for catalogs and resolution
    retrieval/            Placeholder for allowlisted Neo4j queries
    llm/                  Placeholder for Groq/prompts/fallbacks
    session/              Placeholder for state/routing/turn logging
    evaluation/           Placeholder for executable benchmark logic
    ui/                   Placeholder for Streamlit rendering
evaluation/
    datasets/             Empty versioned benchmark inputs
    results/              Empty reproducible evaluation outputs
    human_ratings/        Empty rating sheets
tests/
    unit/test_contracts.py
    unit/test_config.py
    integration/test_artifact_contract.py
    fixtures/synthetic_inference_baseline.json
    ui/                   Placeholder
config/
    neo4j.example.txt      Credential-free legacy format
    embedding-model.json  Pinned public MiniLM revision
requirements/
    artifact-constraints.txt
    platform-constraints.txt
    windows-py312-cpu.lock
scripts/
    resolve_dependencies.py
    prepare_embedding.py
    check_stage1.py
    check_clean_install.py
docs/
    contracts.md
    configuration.md
    stage1.md
    stage1-verification.json
```

Keep Streamlit separate from business logic. Imports must not read secrets, load models, connect to services, or rebuild the graph. Root `evaluation/` holds data/artifacts; `src/f1_assistant/evaluation/` holds code.

## Stage 1 implementation

### Shared contracts

`contracts.py` implements keyword-only frozen records and enums for the ten intent labels, decisions/scores, entities and scope, unresolved candidates/clarifications, retrieval traces and graphs, feature provenance, prediction/SHAP results, separate observed outcomes, prompt/evidence references, token usage, LLM results, and turn logs.

Checks cover original feature order, finite numbers, flags/rates/form counts, log-odds SHAP additivity within `1e-4`, inclusive probability thresholds, and shared evidence/prompts for model comparisons. Valid zero, no data, and database failure are distinct. Clarification is a processing status, not an extra label.

`serialization.py` provides deterministic JSON with explicit nulls and ISO dates, rejecting unsupported objects, nonfinite values, and common credential fields. It is not a JSONL writer or a universal secret detector. Adapters must normalize Neo4j objects and NumPy scalars.

These are structural interfaces, not complete business logic. Data-derived bounds, availability semantics, historical eligibility, session transitions, prompt construction, and real inference remain future work. Frozen outer records still contain mutable dictionaries. Never send an entire `TurnLog` to an LLM because it may contain display-only actual outcomes.

### Configuration and secrets

`load_settings` loads the confirmed source precedence, without network calls, graph/model loading, directory creation, or environment mutation. Settings hide passwords/API keys from repr and must never enter prompts or turn logs.

Supported names: `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, optional `NEO4J_DATABASE`, optional `NEO4J_CONFIG_FILE`, `GROQ_API_KEY`, `F1_DATA_DIR`, `F1_MODEL_BUNDLE`, `F1_CACHE_DIR`, and `F1_LOG_DIR`. Relative paths resolve against the project root.

The existing M2 file uses `URI`, `USERNAME`, and `PASSWORD`; optional `DATABASE` is supported without hardcoding a name. Missing services are allowed; partial credentials and malformed existing files produce sanitized errors. Explicit blanks override lower-priority values. An absent Groq key leaves the future LLM layer available for deterministic fallback.

The ignored real `Milestone 2/config.txt` was not overwritten. [.env.example](.env.example) and [config/neo4j.example.txt](config/neo4j.example.txt) contain placeholders only. See the configuration guide for exact parsing rules.

Ignore rules cover virtual environments, `config.txt` and the requested typo `cofig.txt`, secrets, caches, packaging output, and runtime logs. Source datasets, notebooks, models, and credential-free examples remain eligible for version control.

### Dependencies and embedding cache

`pyproject.toml` declares runtime/development dependencies and package/test discovery. The hashed lock contains **95 packages** for the confirmed Windows/Python 3.12 CPU target. Artifact constraints preserve the working scientific versions. The platform constraint identifies the exact official PyTorch CPU wheel and its hash.

Representative tested versions: NumPy 2.5.5, pandas 3.1.2, SciPy 1.18.1, scikit-learn 1.9.1, joblib 1.6.0, SHAP 0.54.1, Neo4j 6.4.1, Streamlit 1.68.0, Sentence Transformers 6.3.0, Transformers 5.26.0, PyTorch 2.15.0+cpu, and Groq 1.7.0. The lock/report contain all transitive versions. Do not upgrade them without renewed compatibility checks.

The exact `sentence-transformers/all-MiniLM-L6-v2` revision is pinned in `config/embedding-model.json` and cached under ignored `.cache/huggingface/`. Setup downloads Safetensors weights explicitly with remote code and implicit credentials disabled. Ordinary verification uses this cache offline.

## Stage 1 checks completed

- **46 tests and 60 subtests passed in both environments**: 44 unit tests plus 2 artifact integration tests.
- All **95 locked installed versions** match; `pip check` passes.
- A fresh environment was created under `.cache/stage1/`, installed offline from hashed cached wheels, and verified with the built project wheel.
- Editable installation, wheel build, and source-distribution build succeeded.
- Model IDs, feature order, binary fields, three-race window, artifact hash, stored thresholds, and measured synthetic-row probabilities/classes match for all three models.
- All required imports, CPU tensor execution, a synthetic graph drawing, a synthetic SHAP waterfall, a minimal Streamlit AppTest, and offline Groq client construction pass.
- The pinned MiniLM model produces finite normalized `(2, 384)` embeddings on CPU offline.
- **47 original milestone files** covered by the pre-setup snapshot are byte-for-byte unchanged.
- The local config loads without exposing credentials; default M1 source/model paths exist.
- Completion evidence is saved in `docs/stage1-verification.json`; detailed local logs/reports and the clean environment remain under ignored `.cache/stage1/`.

These checks are setup compatibility, not historical feature/probability parity, model-specific live SHAP parity, graph correctness, provider availability, classifier evaluation, human ratings, or completed application UI behavior. No database queries, Groq API calls, or retraining were performed.

During setup, automatic approval review hit a usage limit. The user ran the network commands manually. A transient editable-install WinError 2 was not reproduced; the verified offline retry succeeded. All setup work is now completed; no approval or installation question remains pending.

Recheck locally:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/check_stage1.py --embedding
```

For installation, lock regeneration, explicit embedding download, and fresh offline verification, use [docs/stage1.md](docs/stage1.md). Do not automatically reinstall or rerun expensive setup when the existing checks already pass and no dependencies changed.

## Confirmed product requirements

Read the full plan before implementing a component.

- Exactly eight graph intents: `driver_season_summary`, `driver_podiums`, `constructor_season_points`, `teammate_head_to_head`, `race_podium`, `grid_finish_gains`, `fastest_pit_stops`, `season_drivers`; plus `out_of_scope` and `podium_prediction`.
- Compare rules with local MiniLM embedding similarity. Measure development thresholds and keep held-out inputs separate; do not fabricate them.
- Use existing graph schema and pipelines. No retraining, preprocessing refits, LLM-generated Cypher, app-startup graph rebuild, or new standings nodes.
- Queries are allowlisted, parameterised, read-only, and bounded. Grand Prix points exclude sprints and are not official championship standings.
- Predictions support eligible historical M1 entries and explicitly hypothetical manual scenarios. Require user review and Predict; chat requests never score automatically.
- Preserve field provenance. Actual finishes stay out of predictors, pre-race facts, and explanation prompts. Supporting facts satisfy `Race.date < cutoff_date`.
- Chat compares two distinct selected LLMs on identical prompts/evidence. Approved Groq IDs: `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`. Availability/free-tier eligibility remains an implementation-time check before experiments; ask before substitutions or paid usage.
- API failures expose exactly `API connection error` plus deterministic fallback. Do not misreport database errors as no data.
- Runtime logs go in ignored `logs/`, derived caches in ignored `.cache/`, reproducible evaluation artifacts in versioned `evaluation/`.
- Human ratings, measured thresholds, and evaluation results must never be invented.
- The plan's deadline is **10 December 2026, 23:59**; reassess scheduling if resuming after it.

## Existing assets

- Notebook: `Milestone 1/acl-65-m1.ipynb`.
- Feature source: `Milestone 1/data/`; preserve the duplicate M2 data directory.
- Final inference bundle: `Milestone 1/models/final_inference_models.joblib`.
- Historical regression reference: `Milestone 1/models/final_test_predictions.csv`.
- Graph schema/setup source: `Milestone 2/Create_kg.py`; do not import it into the app.
- The separate `historical_1950` experiment is outside application scope.

| Exact bundle key | Stored threshold | Planned SHAP setup |
| --- | --- | --- |
| `Logistic regression` | 0.235 | Linear SHAP, full transformed fitting background |
| `Histogram gradient boosting` | 0.410 | TreeSHAP, raw classifier score |
| `Shallow neural network (early stopping)` | 0.280 | Permutation SHAP on logit probability, 100 background rows, seed 0, max_evals 470 |

All models share the ordered 23 predictors in `FEATURE_NAMES`. Load thresholds from the final bundle; individual baseline bundles retain 0.5 and are not the threshold source. The plan specifies each model's fitting period and original validation/global SHAP setup.

The plan previously reported a 2006–2024 M1 population with 7,893 rows, graph coverage through 8 December 2024, and a reachable local graph. Stage 2 remeasured the M1 population (7,893 rows) and feature/probability parity. The graph counts and coverage have not been remeasured on this machine.

## Stage 2 implementation (complete)

Modules: `preprocessing/sources.py` (exact M1 typing, source hashes), `mappings.py` (home country, mechanical status), `population.py` (Indy 1950-1960 exclusion, duplicate resolution, calendar, 2006-2024 window, known non-starters), `features.py` (23 features in `FEATURE_NAMES` order; outcomes separate), `cache.py` (parquet cache under `.cache/`); `prediction/artifacts.py` (read-only loader; final vs baseline pipeline hash check), `explain.py` (LR linear, HGB tree, NN permutation SHAP; original order; 1e-4 additivity), `metadata.py`. Scripts: `export_m1_metadata.py [--check]`, `check_stage2.py`. Tests: `tests/unit/test_m1_preprocessing.py`, `tests/integration/test_m1_parity.py`.

User decisions (5 December 2026): versioned metadata at `artifacts/m1_inference_metadata.json`; binary defaults = one shared reference, the 2006-2019 training mode; ranges = observed min/max over all 7,893 modeling rows; input validation waits for Stage 6; probability parity tolerance 1e-9; current environment accepted. Still open for Stage 6: whether all 17 numeric fields prefill from the selected model's medians or only unavailable measurements (medians for all 17 are exported).

Measured: test probabilities max difference 0.0 for all three models (4,062 rows), classes identical; validation AP difference 0.0; training-row imputer/scaler statistics reproduced; all M1 counts; notebook example and case rows; brute-force edge cases; leakage test; global SHAP equals the M1 output (NN additivity error 3.807e-09, identical to M1). Details: docs/stage2.md and docs/stage2-verification.json.

Notes: pandas 3 `Series.map(dict)` converts tuples to lists (handled in the home mapping). A single live NN SHAP row restarts the seeded permutation sequence, so values can differ slightly from batch values; additivity holds.

## Next implementation task

Stage 5: implement the Groq adapter, shared-evidence prompts, deterministic fallbacks, usage/latency accounting and comparison runner. Stage 4 is complete; use `classification.deployment.load_understanding(root, index)` for the selected classifier. Stage 6 owns session persistence, pending-request consumption, execution and UI. See docs/stage4.md and the latest entry below.

## Maintaining this handoff

Refresh this file after meaningful implementation steps. Record what exists, checks actually run, unresolved questions, and the next task. Distinguish historical plan findings from current measurements. Never include credentials, fabricated results, or claims that placeholder packages are implemented.

## Stage 3 progress: eight-template implementation complete

The eight templates and read-only execution adapter are implemented in
`src/f1_assistant/retrieval/`. See `docs/retrieval.md` for the interface and
limitations and `docs/retrieval-verification.json` for measured checks.

On 6 December 2026, 29 live cases matched independent source-CSV calculations,
including all eight templates, no-data cases, observed zero, tied gains,
historical duplicates, grid 0, absent pit data, and real truncation. Repeated
results/subgraphs were stable; node/relationship counts were unchanged. Fifty
focused retrieval/contract tests and 33 subtests passed. Race podium evidence
normalizes actual graph paths. Database failures are distinct from no data.
The executed wrapper returns at most 100 rows with exact total/truncation
metadata. Non-podium coverage dates remain explicitly unavailable.

The prediction supporting-fact helpers are also complete (see below). Stage 3
is not complete: QA cases and query-generated gold snapshots remain (edge-case verification is
now complete; see the latest entry below).
Entity/alias resolution remains Stage 4. No model, source dataset, graph schema,
or existing graph data was changed.

## Prediction supporting-fact helpers complete

`retrieval/support.py` implements a separate internal allowlist and
PredictionSupportRetriever.retrieve_support. Driver circuit record uses one best
classification per driver/race; constructor reliability counts source result
entries with Finished/+ statuses. Its rate denominator is known-status entries;
missing statuses are counted separately, with null rate if all are unknown.
Both helpers use all recorded history strictly before a required Python date,
return actual coverage dates, and preserve no-data/database-error distinctions.
They do not retrieve target outcomes or change the ten public intent labels.

Measured on 6 December 2026: 29 live support cases passed CSV parity, including
same-day exclusion/next-day inclusion, early history, unknown IDs and historical
duplicates. Repeated results and graph counts were stable. All 29 existing live
retrieval cases still pass. Focused tests: 63 passed and 33 subtests passed.
See docs/retrieval.md, docs/prediction-support-verification.json and
scripts/check_prediction_support.py. UI/LLM integration remains future work.

Next: finish Stage 3 with QA cases whose gold facts are generated by the queries,
rather than handwritten totals. Broader edge-case verification is now complete.

## Checklist step 4 complete: broader retrieval verification

On 6 December 2026, the public-query CSV parity suite expanded to 45 live cases,
including meaningful historical duplicate teammate records (1964), reverse
comparison slots, real fastest-pit ties, scope/filter cases, observed zero
points, and directed podium graph validation. All 29 live support cases still
pass. No production query changes were needed.

Added scripts/check_retrieval_edge_cases.py: 13 read-only synthetic Cypher cases
passed. It substitutes UNWIND fixture inputs for MATCH and runs production
filter/reduction/sort logic plus the adapter, without writing fixture graph
nodes. Covers missing/nonpositive pit durations (absent from source data), ties
at 99/100/101 rows, duplicate/tied teammates, missing statuses/finishes, valid
zero and unknown reliability, exclusive cutoff and future-outcome invariance.
Evidence: docs/retrieval-edge-cases.json. The existing focused suite remains
63 tests plus 33 subtests passing. See docs/retrieval.md for distinctions between
synthetic reduction checks, live traversal checks and count-only mutation checks.

Next is checklist step 5: prepare QA cases and query-generated gold facts.
Overall plan Stage 3 is still incomplete until that work is done. Do not confuse
checklist step 4 with plan Stage 4 (classification/entity resolution).

## Checklist step 5 and overall Stage 3 complete

The earlier progress entries describe intermediate states. Current status:
all five graph-retrieval tasks are complete. See docs/stage3.md and
 docs/stage3-verification.json for consolidated evidence.

Added evaluation/datasets/qa-integration-v1.json: 44 cases, four direct questions
per graph intent plus 12 edge/conversation cases with explicit starting states.
Added evaluation/results/qa-gold-v1.json: 44 query-generated snapshots across
49 turns; four clarification turns and one refusal turn have null evidence.
Captured facts are not handwritten totals. Two live captures produced identical
hashes for all 44 query snapshots. No LLM calls or behavior scoring occurred.

src/f1_assistant/evaluation/qa_gold.py validates datasets, captures normalized
query evidence and hashes, rejects unexpected statuses/altered artifacts, and
protects existing captures from overwrite. scripts/capture_qa_gold.py supports
new capture destinations and offline provenance validation. Seventeen new QA
tests pass; the combined focused suite is 80 tests and 33 subtests. Existing
live evidence is 45 public cases, 29 support cases and 13 synthetic Cypher cases.

QA behavior fixtures are specifications, not passed conversation tests. Actual
aliases/classifiers, session transitions and LLM responses remain later-stage
work. Reserve QA messages from classifier development/prototypes and few-shot
prompts; the separate 60-question classifier held-out set remains to be built.
Use check_example_overlap on future example sets and review semantic overlap.

Next: plan Stage 4 (input understanding), not another retrieval checklist step.
No source datasets/models, graph schema/data, credentials or provider settings
were changed. No commits or pushes were performed.


## Stage 4 complete: input understanding

**Open issue S4-01 (deferred by user, 6 December 2026):** fix the shared betting
guard's false refusals and strengthen evaluation generalization. Track the
unchecked work and acceptance criteria in [plan.md](plan.md#open-follow-up-s4-01--capability-guard-and-evaluation-generalization).
The broad betting pattern also matches ordinary words such as "better" and
"between", falsely refusing two supported teammate items in both classifiers.
Add regression tests for these cases and genuine betting requests. Some v1
evaluation wording becomes equivalent across splits after entity/year masking;
use fresh independently authored/reviewed questions and review masked overlap.
Schedule this for Stage 7 improvement work before final quality claims. Preserve
frozen v1 evidence, version the fix/configuration/results, and use a fresh held-out
set for new unbiased accuracy claims. This issue has been recorded, not fixed.

Completion on 6 December 2026 is recorded in docs/stage4.md and
 docs/stage4-verification.json. Earlier "Stage 4 next" entries above are historical.
Catalogs/aliases, rules, shared capability guard, offline MiniLM, entity/scope
resolution, validated binding, pure context/pending helpers, prediction handoff,
and the deployment loader are implemented. No application session or UI exists.

Measured development calibration: similarity 0.70, margin 0.01, selected from
2,911 pairs on 175 questions (15 per label plus 25 clarification diagnostics).
Embeddings achieved 151/175 development decisions; rules 141/175. Frozen first-run
held-out comparison (60 items, six per label): embeddings 55/60 (91.67%) versus
rules 51/60 (85%). Deployment is embeddings. Clarifications: 3 versus 6;
unsupported acceptances and component errors: zero for both. Two supported
teammate questions are falsely refused by the shared betting pattern. Do not tune
v1 on these held-out errors; a new unbiased claim needs a fresh held-out version.

Prototype/development/held-out exact overlap and reserved QA overlap checks pass.
Semantic review found shared wording, including entity-substitution templates;
these agent-authored results do not establish unseen-template generalization.
Raw predictions, confusion matrices, search rows, provenance and decisions are
in evaluation/results/stage4/. The original 52/53 entity run is retained; fixes
before freezing yielded 53/53 and added regression coverage. Final verification:
196 tests and 60 subtests pass, real offline 384-dimensional MiniLM works,
metrics replay exactly and all 44 QA gold snapshots validate unchanged.

The initial live graph connection failed; after the user made it available,
read-only capture passed and matched the CSV catalog content hash exactly:
861 drivers, 212 constructors, 77 circuits, 1,125 races (1950-2024).
The runtime explicitly chooses live versus provenance-labelled offline catalogs;
there is no silent fallback masking database outages. Imports perform no I/O.

Stage 6 should use load_understanding(root, index), preserve proposed_context
including requested semantics, pass pending ClarificationRequest explicitly,
and own request IDs/consumption/execution. Never score on a prediction handoff.
Stage 5 is next: provider adapter, shared-evidence prompts, deterministic fallback,
usage/latency and comparison runner. Stages 6-8, provider experiments, human
ratings and the numeric-prefill decision remain outstanding.

No commits/pushes, provider calls, dependency upgrades, model fitting, graph
writes or changes to frozen QA artifacts were performed.
