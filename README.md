# Huksha: Formula 1 Graph-RAG assistant

Milestone 3 submission branch: **`Milestone3`**.

Huksha combines question answering over the Milestone 2 Neo4j knowledge graph with podium prediction using the three saved Milestone 1 models. The Streamlit application compares grounded answers from two selected language models and provides editable prediction inputs with live SHAP explanations.

The completed report is available as [PDF](report/report.pdf) and [Markdown](report/report.md). It includes the system architecture, evaluation results, error analysis, prompting experiment, improvements, and remaining limitations.

## Install and configure

Run these commands from the repository root in **PowerShell**. The tested environment is **Windows x64, Python 3.12, CPU**. Python 3.13 is not supported by this dependency lock.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements/windows-py312-cpu.lock
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e .
.\.venv\Scripts\python.exe scripts/prepare_embedding.py
```

The final command downloads the pinned MiniLM embedding model into the local cache. Prepare it once with internet access; the application then loads the cached encoder offline. The first application run also builds derived feature caches from the supplied CSVs.

Preserve `Milestone 1/data/`, the complete `Milestone 1/models/` directory, `Milestone 2/data/`, and `artifacts/m1_inference_metadata.json`. Prediction loads `Milestone 1/models/final_inference_models.joblib` and checks its supplied companion artifacts. Starting the application does not train models or rebuild the graph.

Create the local configuration file if it does not already exist:

```powershell
if (-not (Test-Path -LiteralPath '.env')) {
    Copy-Item -LiteralPath '.env.example' -Destination '.env'
}
```

Edit `.env` to set `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD`, and, if needed, `NEO4J_DATABASE`. Uncomment the corresponding example lines. Set `GROQ_API_KEY` to enable generated answers. The configured comparison models are `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, and `qwen/qwen3.8-27b`; availability depends on the Groq account.

Configuration is resolved per field in this order: **process environment → root `.env` → `Milestone 2/config.txt`**. Existing M2 credentials can therefore be reused without copying them. Data, model, cache, and log locations can be overridden using the `F1_*` settings in [.env.example](.env.example). Keep actual credentials in the ignored local configuration files. See [configuration details](docs/configuration.md).

### Neo4j setup

Start Neo4j and connect to the populated Milestone 2 database. For a new database, copy [the legacy configuration example](config/neo4j.example.txt) to `Milestone 2/config.txt`, fill in its `URI`, `USERNAME`, `PASSWORD`, and optional `DATABASE`, then run the original importer:

```powershell
.\.venv\Scripts\python.exe "Milestone 2/Create_kg.py"
```

This is an explicit database population operation using the supplied M2 CSVs. Normal application startup and evaluation retrieval checks query the existing graph.

## Run the application

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local URL printed by Streamlit.

- **Chat:** select two answer models and ask a supported question, such as “How many wins did Lewis Hamilton have in 2020?” or “How many points did Ferrari score in 2022?” Inspect the retrieved rows, query, and supporting subgraph alongside the answers.
- **Podium Prediction:** request a prediction in Chat or open the prediction view. Review the 23 editable features, choose a saved model, and press **Predict**. The application shows probability, the saved decision threshold, SHAP contributions, and an explanation. Editing inputs invalidates the previous result.
- **Conversation:** follow-up questions can reuse resolved context. Ambiguous entities or missing required details trigger clarification. **New Chat** clears the current session context. Turn records and provider token counts are saved under ignored `logs/`; these files are audit records rather than automatic session restoration.

A missing Groq key or generation failure displays **API connection error** with a deterministic factual fallback. A Neo4j outage is reported separately. Saved-model prediction and SHAP can still operate without supporting graph facts.

## How pre-race features are computed

The [preprocessing module](src/f1_assistant/preprocessing/features.py) reproduces M1 feature construction from the supplied CSVs. Historical prediction rows cover the M1 modeling window, **2006–2024**. The model receives exactly **23 features** in the order defined in [contracts.py](src/f1_assistant/contracts.py).

| Feature group | Count | Computation |
| --- | --- | --- |
| Starting grid | 2 | Recorded positive grid position; grid zero is represented at the back of the field and marked as a pit-lane start. |
| Qualifying | 4 | Qualifying availability, grid position minus qualifying position, Q1 gap to the fastest recorded Q1 time as a percentage, and a missing-Q1 flag. |
| Previous standings | 8 | Driver and constructor points, rank, and wins from the previous race of the same season, plus availability flags. With no previous standing, points and wins are zero and availability is false; the missing rank remains missing. |
| Recent form | 8 | For driver and constructor: number of previous races used, podium rate, mean finish, and mechanical-DNF rate over up to three earlier races. Constructor entries are aggregated per race before shifting; rates use the number of entries in those earlier races. Form history can cross a season boundary. |
| Home race | 1 | Driver home-country mapping compared with the circuit country using M1 conventions. |

Q1 gap is `100 × (driver Q1 time / fastest Q1 time − 1)`. Where qualifying position is absent, grid position supplies the fallback used for the grid-penalty feature. Mechanical-DNF categories and country mappings follow the original M1 preprocessing.

Standings use the preceding race, and rolling form is shifted before aggregation, so the target race and a teammate's result in that race cannot enter the history. Current-race finish, points, laps, status, and other post-race outcomes are excluded from the feature matrix. The actual finish is retained separately for display and evaluation. Supporting graph facts for a prediction are restricted to races before its date.

Missing numeric measurements are handled by the saved M1 pipeline imputers. Availability flags and feature provenance distinguish observed inputs from missing values or hypothetical defaults. Manual scenarios use explicitly identified defaults. Logistic regression, histogram gradient boosting, and the shallow neural network reuse their saved preprocessing, weights, and thresholds; no fitting occurs in M3. See [M1 inference and leakage checks](docs/stage2.md).

## Graph schema and question scope

**The Milestone 2 graph schema is unchanged:** node labels, relationship names, and relationship directions are preserved. The labels are `Driver`, `Constructor`, `Circuit`, `Season`, `Race`, `Result`, `Qualifying`, `PitStop`, and `Status`. M3 adds application-side query templates and processing; it does not add standings nodes or change the graph structure. Prediction standings features come from CSVs.

Retrieval uses allowlisted, parameterized, read-only Cypher templates. The language model receives the retrieved evidence and does not generate or execute Cypher.

Supported questions include recorded driver statistics and biography, constructor performance, teammate comparisons, race results and fastest laps, circuit information, qualifying records, grid-to-finish gains, pit-stop records, season entries, and podium prediction. Coverage depends on the supplied dataset and implemented templates.

The system refuses questions outside those capabilities, including:

- Non-F1 requests, such as recipes or general knowledge.
- Salaries, contracts, sponsorship, budgets, and other information absent from the graph.
- Telemetry, tyre compounds or pressures, detailed stint strategy, and unsupported causal explanations of incidents or results.
- Live news, weather, and future schedules requiring an external live source.
- Official championship standings or champions where recorded Grand Prix points alone cannot establish the answer.

Statistical definitions matter: season points are recorded **Grand Prix result points**, excluding sprint points and championship adjustments; constructor identities remain separate across renames; recorded pit-stop durations describe pit-lane intervals rather than stationary tyre-change time. A recorded Q3 time is different from every Q3 appearance.

An unresolved or ambiguous name requests clarification rather than establishing that the topic is unsupported. A supported query with no matching rows reports no data; a database failure reports a connection problem. Name matching supports known names and aliases but remains sensitive to misspellings such as `Hamiliton`.

## Read or rebuild the report

Open [report/report.pdf](report/report.pdf) directly; this needs no Python setup, database, or API key. [report/report.md](report/report.md) is the editable report source.

To regenerate the PDF after editing the Markdown, install the optional export dependencies into the same environment. The exporter also requires desktop Chrome at `C:\Program Files\Google\Chrome\Application\chrome.exe` or Edge at `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`.

```powershell
.\.venv\Scripts\python.exe -m pip install PyMuPDF==1.26.7 playwright==1.65.3
.\.venv\Scripts\python.exe scripts/export_report_pdf.py --architecture report/figures/system-architecture-A4.pdf --output report/report.pdf
```

The exporter combines the Markdown, report figures, and supplied architecture source into one A4 portrait PDF. It embeds the architecture under a heading on the first page and removes its original heading and introductory subtitle in the exported report. It preserves the source files and makes no LLM calls. Rebuilding the PDF formats the recorded results; it does not rerun experiments.

## Evaluation scripts and test sets

| Test set | Purpose |
| --- | --- |
| [intent-heldout-v3.json](evaluation/datasets/intent-heldout-v3.json) | 120 intent questions and 12 clarification/follow-up diagnostics. |
| [entity-component-v1.json](evaluation/datasets/entity-component-v1.json) | 53 entity-extraction component cases with supplied intents. |
| [qa-integration-v2.json](evaluation/datasets/qa-integration-v2.json) | 44 application QA cases, covering 49 conversation turns. |
| [generation-report-v1.json](evaluation/datasets/generation-report-v1.json) | Original LLM comparison inputs; the report compares the 58 questions completed across all six model/style combinations. |
| [faithfulness-prompt-v2.json](evaluation/datasets/faithfulness-prompt-v2.json) | The same 58 paired questions and evidence for the revised-prompt experiment: 43 QA, 4 refusal, and 11 prediction questions. |

The comparison uses three models and both zero-shot and few-shot prompting on the same paired questions: **58 × 3 × 2 = 348 responses per experiment**. Saved outputs and audit files are under [evaluation/results/](evaluation/results/). The report explains metric definitions and limitations; the automatic faithfulness check is not a complete semantic assessment.

Run local checks with new output filenames to preserve the recorded evidence:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts/evaluate_intent_v3.py --output evaluation/results/recheck-classifiers.json
.\.venv\Scripts\python.exe scripts/stage4.py entity-suite --output evaluation/results/recheck-entities.json
.\.venv\Scripts\python.exe scripts/check_stage6.py --output evaluation/results/recheck-qa-offline.json
```

The offline QA command uses the frozen query capture `evaluation/results/qa-gold-v5.json`. The following checks additionally require the configured Neo4j graph and use read-only queries:

```powershell
.\.venv\Scripts\python.exe scripts/check_stage6.py --live --output evaluation/results/recheck-qa-live.json
.\.venv\Scripts\python.exe scripts/check_completed_templates.py --output evaluation/results/recheck-retrieval.json
```

These checks do not call the LLM service. To recompute the revised experiment's automatic metrics from its saved answers, without generating new answers:

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_report_llm.py evaluation/datasets/faithfulness-prompt-v2.json evaluation/results/stage5/faithfulness-prompt-v2.sqlite evaluation/results/stage5/recheck-v2-audit.json --reviews evaluation/results/stage5/faithfulness-v2-adjudications.json
```

The saved adjudications concern explanation fidelity and identify the exact saved answers; they are assistant reviews, not independent human ratings. They do not override faithfulness scores.

### Qualitative question-and-answer sheet

The following command exports saved responses into a readable CSV table containing the **question, model ID, prompt style, and answer**, with blank fields for two raters' fluency and causal-language assessments:

```powershell
.\.venv\Scripts\python.exe scripts/stage5.py ratings evaluation/results/stage5/report-llm-v1.sqlite evaluation/human_ratings/recheck-qualitative.csv
```

Open the CSV in a spreadsheet application and fill ratings by hand. This export makes no LLM calls and computes no scores. The existing [blank sheet](evaluation/human_ratings/report-llm-v1.csv) contains 240 answers: 40 questions × 3 models × 2 prompt styles. `scripts/qualitative_sheet.py` additionally prepares and prints blinded rating packets, validates completed sheets, and merges supplied ratings. Its blinded printout hides model IDs; the CSV export above retains them. The existing agent rating packets are AI-assisted assessments, not independent human reviews.

### Generate a fresh set of revised-prompt answers

This optional command **sends the frozen questions and evidence to Groq and consumes API quota**. It uses the current revised prompt and all six model/style combinations. Choose a new SQLite filename for a separate experiment; using the same compatible file resumes an interrupted run.

```powershell
.\.venv\Scripts\python.exe scripts/run_faithfulness_experiment.py evaluation/datasets/faithfulness-prompt-v2.json evaluation/results/stage5/recheck-prompt-v2.sqlite
```

Fresh generations require fresh scoring and review; ratings or adjudications for earlier answers must not be transferred to changed answers. The original prompts, frozen comparison plan, and recorded before-and-after results are preserved under `evaluation/results/stage5/` and described in [the experiment notes](docs/faithfulness-prompt-experiment.md).

## Repository contents

| Location | Submission component |
| --- | --- |
| `src/f1_assistant/preprocessing/` | CSV cleaning, historical pre-race features, and derived caches. |
| `src/f1_assistant/classification/`, `src/f1_assistant/entities/` | Intent recognition, scope checks, entity extraction, and clarification. |
| `src/f1_assistant/retrieval/` | Read-only Cypher templates, execution, graph evidence, and pre-race support. |
| `src/f1_assistant/llm/` | Groq language-model adapter, zero-shot/few-shot prompts, and fallbacks. |
| `src/f1_assistant/prediction/` | Saved M1 model loading, inference, input validation, and SHAP. |
| `app.py`, `src/f1_assistant/ui/`, `src/f1_assistant/session/` | Streamlit interface, conversation orchestration, and JSONL logs. |
| `scripts/`, `src/f1_assistant/evaluation/` | Evaluation, answer-sheet export, setup, and PDF-export scripts. |
| `evaluation/datasets/`, `evaluation/results/`, `evaluation/qualitative/` | Test sets, saved experiment evidence, and rating packets. |
| `tests/` | Unit, integration, artifact, and UI checks. |
| `report/` | Report source, final PDF, and figures including the architecture source. |
| `Milestone 1/`, `Milestone 2/` | Supplied data, saved prediction models, and original graph importer. |
| `config/`, `artifacts/`, `requirements/` | Pinned classifier/embedding configuration, inference metadata, and dependency locks. |

Local `.env` files, `.venv/`, `.cache/`, and runtime `logs/` are excluded from version control. Submit the source, test sets, report, and recorded evaluation artifacts on the `Milestone3` branch.
