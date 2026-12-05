# Project context for a new chat

Last updated: **5 December 2026**, Africa/Cairo.

## Start here

**Stage 1 (contracts and setup) is complete. Stage 2 (reusable M1 inference) is next.**

This repository implements a Formula 1 Graph-RAG assistant with Streamlit views for grounded question answering and podium prediction with live SHAP explanations. The application itself is not implemented yet.

Read [plan.md](plan.md), [README.md](README.md), [docs/contracts.md](docs/contracts.md), [docs/configuration.md](docs/configuration.md), and [docs/stage1.md](docs/stage1.md). The plan is the requirements source; this file is a handoff snapshot. [docs/stage1-verification.json](docs/stage1-verification.json) contains measured completion evidence. Recheck actual files and Git status when resuming.

Suggested message for a new chat:

> Read context.md and the linked documentation, inspect the repository, and start Stage 2: extract M1 feature construction and validate saved-model inference without training or modifying the original artifacts. Do not guess unresolved requirements; ask me if clarification is needed.

## User preferences and confirmed choices

- Work incrementally and maintain a well-organized project structure.
- The user explicitly requested no assumptions and clarification when needed. Read existing evidence first; ask about genuinely unresolved requirements rather than inventing decisions or values.
- The user confirmed **Windows + Python 3.12 + CPU** for the dependency lock. Do not ask again.
- The user confirmed **process environment > root .env > Milestone 2/config.txt**, with per-field overrides. Do not ask again.
- The earlier conversational "step 2" meant creating the package structure in the setup checklist, not full-plan Stage 2. Setup is now finalized; full-plan Stage 2 has not started.
- Preserve original milestone files, data, graph schema, and saved models.
- No commits or pushes were performed by the assistant. Preserve all existing uncommitted work.
- Keep the repository private. Submission and the later visibility change remain user/team actions unless explicitly requested.

## Workspace

- Repository: `C:\Users\moheh\Documents\GitHub\ACL-65-M3`.
- Shell: PowerShell. Use `.venv\Scripts\python.exe`.
- Branch: `Milestone3`.
- Verified runtime: Windows x64 / **Python 3.12.6 / CPU**. The package requires Python >=3.12,<3.13.
- The machine's PowerShell script execution policy is Restricted. The setup/verification entrypoints are Python scripts; no policy change is needed.
- No applicable `AGENTS.md` was found during setup; recheck if instructions have since been added.
- Most implementation files remain untracked; `.gitignore` and `plan.md` are modified. Use `git status --short` for the current details.

## Completed structure

```text
src/f1_assistant/
    contracts.py          Shared typed records and structural validation
    serialization.py      Strict JSON normalization
    config.py             Explicit configuration loading
    preprocessing/        Placeholder for Stage 2 feature construction
    prediction/           Placeholder for inference/validation/SHAP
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

## Existing assets and Stage 2 starting point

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

The plan previously reported a 2006–2024 M1 population with 7,893 rows, graph coverage through 8 December 2024, and a reachable local graph. Those historical findings were not remeasured by Stage 1 tests. Reproduce relevant counts and features during Stage 2 instead of treating the synthetic setup fixture as historical gold.

## Next implementation task

Implement full-plan **Stage 2: reusable M1 inference**, primarily under `preprocessing/` and `prediction/`.

Extract the notebook's pure cleaning/feature logic without executing its training workflow. Preserve population exclusions, duplicate policy, feature names/order/types, missingness semantics, prior-race standings, three-race driver/constructor form, grid-0 encoding, qualifying fallback, and home-country mapping. Keep current-race outcomes separate.

Load all three final pipelines without fitting. Reconstruct modeling rows and compare held-out probabilities/classes against the saved CSV. Test leakage and the representative edge cases listed in plan sections 6 and 8. Recover the required fitting backgrounds/global XAI metadata and validate the model-specific SHAP setup. Do not claim parity until those measured checks pass.

Later stages cover graph retrieval, input understanding, grounded generation, UI/session integration, evaluations/human ratings, and the report. Technical Stage 1 completion does not claim human sign-offs by the Member 1–4 placeholders.

## Maintaining this handoff

Refresh this file after meaningful implementation steps. Record what exists, checks actually run, unresolved questions, and the next task. Distinguish historical plan findings from current measurements. Never include credentials, fabricated results, or claims that placeholder packages are implemented.
