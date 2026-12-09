# Formula 1 Graph-RAG assistant

**Huksha is implemented as a two-view Streamlit application.** Chat compares two grounded answers; Podium Prediction provides 23 editable inputs, all three saved M1 models, live SHAP and an LLM explanation. Its charcoal interface uses red accents, a compact sidebar, and a bottom composer with both answer-model selectors. Stage 6 integration checks and known classifier failures are recorded in [the handoff](docs/stage6.md). The full live LLM comparison and human ratings remain Stage 7.

The constructor-performance revision fixes subject routing and clarification, keeps ten public intents, and passes all 44 application QA cases with both frozen evidence and live Neo4j. Earlier stage metrics below describe their original versions. [Current behavior and checks](docs/constructor-performance.md)

Milestone 3 combines grounded graph question answering with podium prediction and live SHAP explanations. [plan.md](plan.md) defines the requirements and implementation sequence.

## Current status

**Stage 1 (contracts and setup) is complete** on the `Milestone3` branch. Structure, shared contracts, serialization, configuration, a hashed dependency lock, and verification commands are implemented. All 46 tests pass in both the development environment and a clean offline installation. See the [Stage 1 checklist and evidence](docs/stage1.md).

**Stage 2 (reusable M1 inference) is complete.** M1 feature construction is extracted into `preprocessing/`, and the three saved pipelines plus their M1 SHAP setups are in `prediction/`. Reconstructed test probabilities match the saved M1 predictions exactly, with no fitting. See [Stage 2 documentation and evidence](docs/stage2.md).

Graph retrieval, pre-race support queries, entity resolution, both classifiers, grounded generation, session routing and JSONL persistence are implemented. Stage 4 selected MiniLM embeddings with 55/60 held-out correct (91.67%). Stage 6's live application QA passes 39/44 reserved cases; five classifier/entity failures are documented without changing the frozen deployment. [Stage 4 comparison](docs/stage4.md)

## Launch Huksha

From the repository root, using the existing Python 3.12 environment:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local URL printed by Streamlit. Configuration uses process environment, then root `.env`, then `Milestone 2/config.txt`, with per-field overrides. Configure Neo4j and optionally `GROQ_API_KEY` as described in [configuration](docs/configuration.md). A missing key shows **API connection error** with deterministic factual answers. Neo4j outages are shown separately; predictions and live SHAP remain usable without supporting graph facts.

Chat supports driver points/wins, podium counts, constructor points/wins/podiums, teammate comparisons, race podiums, grid-to-finish gains, recorded pit-stop durations and season entrants. Constructor performance covers a season, year range or all recorded history, with an optional circuit filter. The public set remains ten intents: `constructor_performance` replaces `constructor_season_points`. Unsupported questions receive a refusal. Ambiguous names such as McLaren prompt a driver/constructor choice; “team McLaren” and “Bruce McLaren” resolve directly. A prediction request opens the form; scoring only occurs after **Predict**. Inputs changed after scoring invalidate the displayed result. See [constructor handling and verification](docs/constructor-performance.md).

Historical fields come from M1 CSVs using prior-race standings and the previous three driver/constructor races. Missing numeric measurements use saved model imputation values, with truthful availability flags. Manual defaults are explicitly hypothetical. The graph schema and saved models remain unchanged. Actual finish is displayed separately and excluded from prediction and explanation inputs.

Conversation state is isolated per browser session. **New Chat** clears its context and draft; existing JSONL logs remain in ignored `logs/`. A page reload can start a new session; logs are audit records, not automatic session restoration. Save failures are displayed with a retry action.

Input and output token usage appears directly beneath each model's answer in Chat and beneath prediction explanations. Select a message under **This conversation** to review its saved counts. Counts come from the provider and include the full prompt, not just the user's text. Responses that skip the LLM display zero; missing provider counts display **unavailable**. Usage is also retained in each model result's `usage` field in the existing session JSONL logs.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/check_stage6.py --output .cache/stage6/qa-new.json
.\.venv\Scripts\python.exe scripts/check_stage6.py --live --output .cache/stage6/qa-live-new.json
```

Use fresh output paths. Both QA checks disable live LLM calls; the first uses frozen query-generated snapshots and the second queries Neo4j read-only. See [Stage 6](docs/stage6.md) for verification details and remaining acceptance work.

## Repository structure

```text
ACL-65-M3/
|-- src/
|   `-- f1_assistant/
|       |-- contracts.py       Shared typed records and structural validation
|       |-- serialization.py   Strict JSON normalization for evidence and logs
|       |-- config.py          Environment, credentials, and artifact configuration
|       |-- preprocessing/     M1 cleaning, pre-race features, and derived metadata
|       |-- classification/    Rules, embeddings, and capability checks
|       |-- entities/          Catalogs, aliases, and canonical entity resolution
|       |-- retrieval/         Neo4j templates, evidence, and supporting facts
|       |-- prediction/        Saved-model inference, validation, and SHAP
|       |-- llm/               Groq adapter, prompts, and deterministic fallbacks
|       |-- session/           Conversation state, routing, and JSONL turn logging
|       |-- evaluation/        Benchmark runners, metrics, and comparison logic
|       `-- ui/                Streamlit rendering and user interactions
|-- evaluation/
|   |-- datasets/              Versioned development and held-out inputs
|   |-- results/               Reproducible evidence, responses, and metrics
|   `-- human_ratings/         Rating templates and original human scores
|-- tests/
|   |-- unit/                  Pure logic checks
|   |-- integration/           Component, artifact, and Neo4j checks
|   |-- fixtures/              Measured synthetic inference baseline
|   `-- ui/                    Streamlit application checks
|-- docs/
|   |-- contracts.md           Contract formats, boundaries, and test commands
|   |-- configuration.md       Configuration sources, settings, and setup
|   |-- stage1.md              Setup instructions and completion checklist
|   |-- stage1-verification.json  Recorded versions, checks, and source hashes
|   |-- stage2.md              M1 inference extraction, parity results, commands
|   `-- stage2-verification.json  Measured Stage 2 parity evidence
|-- artifacts/
|   `-- m1_inference_metadata.json  Versioned feature ranges, defaults, imputation values, global SHAP
|-- config/
|   |-- neo4j.example.txt       Credential-free legacy configuration example
|   `-- embedding-model.json   Pinned MiniLM revision and CPU configuration
|-- requirements/              Artifact/platform constraints and hashed lock
|-- scripts/                   Setup, embedding cache, and verification commands
|-- .env.example               Credential-free environment settings example
|-- Milestone 1/               Supplied notebook, CSVs, and saved models
|-- Milestone 2/               Supplied graph creation script and CSVs
|-- pyproject.toml             Package metadata and test discovery configuration
|-- plan.md                    Implementation requirements
`-- .gitignore                Local secrets, environment, caches, and runtime logs
```

Python modules under `src/f1_assistant/evaluation/` implement evaluation logic; the root `evaluation/` directory holds its versioned inputs and outputs.

## Module boundaries

- `contracts.py` defines records exchanged between modules. Clarification is a processing status; the plan has exactly ten intent labels. [Contract documentation](docs/contracts.md) explains the formats and validation boundaries.
- `config.py` loads settings explicitly with environment > root `.env` > M2 config precedence. Importing modules must not read credentials, connect to services, load models, or rebuild the graph.
- `preprocessing` reproduces M1 feature construction without training. `prediction` loads the saved pipelines read-only, explains rows with the M1 SHAP setups, and exports metadata.
- `classification` and `entities` interpret requests. `retrieval` executes allowlisted, parameterised, read-only queries and returns serializable evidence.
- `llm` consumes supplied evidence and generates grounded text. It does not generate Cypher or retrieve facts itself.
- `session` coordinates conversation state and components without depending on Streamlit. `ui` renders results and binds per-user state to Streamlit.
- Core modules must not import `ui`; the UI calls core modules. Evaluation runners reuse the same core logic as the application.

## Existing assets and generated files

Use `Milestone 1/data/` as the feature source and `Milestone 1/models/final_inference_models.joblib` as the inference bundle. Preserve the supplied milestone folders and saved artifacts. Run `Milestone 2/Create_kg.py` only as an explicit database setup operation.

Local credentials remain outside version control, including `Milestone 2/config.txt`. Use the ignored `.cache/` directory for rebuildable derived data and `logs/` for application turn logs. Keep reproducible evaluation outputs in `evaluation/results/`, separate from runtime logs; sanitize them before committing.

## Development setup

The tested target is Windows x64, Python 3.12, and CPU. Follow the [installation instructions](docs/stage1.md#installation) to install the hashed lock and the local package. Runtime and development dependencies are declared in `pyproject.toml`; the complete tested resolution is in `requirements/windows-py312-cpu.lock`.

Run the setup verification with the cached embedding model:

```powershell
.\.venv\Scripts\python.exe scripts/check_stage1.py --embedding
```

For just the tests, run `.\.venv\Scripts\python.exe -m pytest -q`. The scripts also support explicit model download and clean offline installation; see [Stage 1 verification](docs/stage1.md#verification-commands).

Configuration automatically reuses the ignored `Milestone 2/config.txt`. For API credentials or overrides, use the root `.env` based on [.env.example](.env.example); follow the [configuration guide](docs/configuration.md). No local secrets file is created or overwritten by the loader. An absent Groq key enables deterministic fallback.

Verify Stage 2 (parity tests, metadata regeneration, evidence JSON; about 10 minutes on CPU):

```powershell
.\.venv\Scripts\python.exe scripts/check_stage2.py
```

Regenerate `artifacts/m1_inference_metadata.json` only when sources, models, or the feature builder change: `scripts/export_m1_metadata.py`.
