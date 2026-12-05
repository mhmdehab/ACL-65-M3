# Stage 1: contracts and setup

**Status: complete, 5 December 2026.** This stage establishes the interfaces and reproducible development environment.
It does not implement retrieval, classifiers, model feature construction, live
SHAP parity, LLM generation, or the final Streamlit application.

## Confirmed setup choices

- Branch: `Milestone3`.
- Target: **Windows x64, CPython 3.12, CPU**. The user explicitly selected CPU
  embeddings for this environment.
- Configuration: process environment overrides root `.env`, which overrides
  the existing `Milestone 2/config.txt`; overrides apply per field.
- Existing M1/M2 data, graph schema, notebooks, and saved models stay intact.
- Saved-model compatibility takes priority over upgrading scientific packages.

## Completion checklist

Every technical requirement below has passed. The [verification record](stage1-verification.json)
contains the measured versions, artifact hashes, and reports from both environments.

| Requirement | Implementation / evidence |
| --- | --- |
| Organized module boundaries | `src/f1_assistant/` separates core logic, UI, session, and evaluation responsibilities; see the root README. |
| Shared typed records | `contracts.py` and `serialization.py`; see `docs/contracts.md`. |
| Exactly ten labels and evidence formats | Intent enum, contract docs, and the plan's intent/output table. Clarification is a processing status. |
| Explicit configuration and safe examples | `config.py`, `.env.example`, `config/neo4j.example.txt`, and `docs/configuration.md`. |
| Dependency lock | `pyproject.toml`, artifact compatibility constraints, and `requirements/windows-py312-cpu.lock`. |
| Test entrypoint | `python scripts/check_stage1.py`; includes pytest, dependency consistency, imports, and dependency smoke checks. |
| Saved-model setup compatibility | The integration suite verifies model keys/features and a measured synthetic prediction baseline, without fitting models. |
| Local embedding setup | Pinned model revision in `config/embedding-model.json`; explicit download and offline smoke commands. |
| Handoff | `context.md` states current progress, verified results, and the next stage. |

## Installation

Use Python 3.12 on Windows x64. From the repository root, create `.venv` if it
does not already exist:

```powershell
py -3.12 -m venv .venv
```

Install the locked runtime, build, and test dependencies, then install this
project without re-resolving them:

```powershell
.\.venv\Scripts\python.exe -m pip install --require-hashes --only-binary=:all: -r requirements/windows-py312-cpu.lock
.\.venv\Scripts\python.exe -m pip install --no-deps --no-build-isolation -e .
```

The lock is specific to the confirmed platform. Do not claim Linux/macOS,
other Python versions, or GPU compatibility without producing and testing a
separate lock. Extra notebook packages already in a developer's environment
are not application dependencies; `pip check` still checks their consistency.

For configuration, follow [the configuration guide](configuration.md).
There is no application launch command yet: later stages implement the app.

## Verification commands

```powershell
.\.venv\Scripts\python.exe scripts/check_stage1.py
```

This runs without database or LLM API calls. It checks locked installed
versions, pip consistency, tests, imports, CPU tensor execution, a synthetic
graph drawing, a synthetic SHAP waterfall, a minimal Streamlit test app, and
Groq client construction without sending a request. The synthetic UI/plots
exercise dependencies; they are not the application's completed features.

To download the pinned public embedding model explicitly, then verify it
entirely offline:

```powershell
.\.venv\Scripts\python.exe scripts/prepare_embedding.py
.\.venv\Scripts\python.exe scripts/check_stage1.py --embedding
```

The model cache stays under ignored `.cache/huggingface/`. The script requests
Safetensors weights, disables remote code execution and implicit credentials,
and uses the exact revision in the manifest. It does not train or tune a
classifier. The model's 384-dimensional output is documented in its
[official model card](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2).

The verifier writes its report to `.cache/stage1/check-report.json` by default.
A missing cached embedding model fails the `--embedding` check instead of
silently reaching the network.

## Lock maintenance

The explicit setup helper combines lock resolution, installation, caching of
the exact wheels for offline verification, and the pinned embedding download:

```powershell
.\.venv\Scripts\python.exe scripts/resolve_dependencies.py
```

After it succeeds, build the project and verify a fresh environment using only
the downloaded distributions:

```powershell
.\.venv\Scripts\python.exe -m build --no-isolation
.\.venv\Scripts\python.exe scripts/check_clean_install.py
```

Keep the tested M1 versions pinned in `pyproject.toml` and
`requirements/artifact-constraints.txt`. Resolve updates using the locked
pip-tools version, then reinstall and rerun the full setup checks:

```powershell
.\.venv\Scripts\python.exe -m piptools compile pyproject.toml --extra dev --generate-hashes --allow-unsafe --resolver backtracking --no-build-isolation --index-url https://pypi.org/simple --constraint requirements/artifact-constraints.txt --constraint requirements/platform-constraints.txt --output-file requirements/windows-py312-cpu.lock
```

The lock includes transitive dependencies and distribution hashes. The
compile workflow follows the [pip-tools documentation](https://pip-tools.pypa.io/en/stable/reference/pip-compile/).
The CPU distribution comes from the official PyTorch index; see
[PyTorch setup](https://docs.pytorch.org/get-started/).

## Verification results

- **95 hashed dependency pins** verified on Windows x64 / Python 3.12.6 / CPU.
- **46 tests and 60 subtests passed in each environment**: the development
  environment and a newly created environment installed offline from cached
  locked wheels. This includes 44 unit tests and 2 artifact integration tests.
- `pip check` passes in both environments. All required runtime imports pass.
- All three saved pipelines reproduce their measured pre-setup synthetic-row
  probabilities and classes; feature order, thresholds, and artifact hash match.
- CPU tensor operations, synthetic NetworkX/Matplotlib graph rendering, a
  synthetic SHAP waterfall, a minimal Streamlit AppTest, and offline Groq
  client construction pass in both environments.
- The pinned MiniLM revision produces finite normalized `(2, 384)` embeddings
  on CPU with network access disabled in both environments.
- Editable installation and wheel/source-distribution builds succeed. The
  clean environment installs the project wheel, not the editable checkout.
- **47 original milestone files** in the pre-setup snapshot are byte-for-byte
  unchanged. Local secrets remain excluded from version control.

The user ran the network setup commands after the automatic approval service
hit a usage limit. An editable-install WinError 2 was not reproducible on the
offline retry, which succeeded; the setup helper now uses that verified offline
editable command and supports `--resume-downloads`. No setup blocker remains.

The [machine-readable evidence](stage1-verification.json) records all 95 package
versions and the two verification timestamps. Representative runtime versions:

| Component | Tested version |
| --- | --- |
| scikit-learn / NumPy / pandas | 1.9.1 / 2.5.5 / 3.1.2 |
| SciPy / joblib / SHAP | 1.18.1 / 1.6.0 / 0.54.1 |
| Neo4j driver | 6.4.1 |
| Streamlit | 1.68.0 |
| Sentence Transformers / Transformers | 6.3.0 / 5.26.0 |
| PyTorch | 2.15.0+cpu |
| Groq SDK | 1.7.0 |

This is the technical verification record for the team to review; it does not
claim that the Member 1–4 placeholders represent completed human sign-offs.

## Next stage

Stage 2 extracts the notebook's pure feature construction and validates
historical feature/probability and SHAP parity using the saved pipelines.
The synthetic setup regression test does not replace those acceptance tests.
Live-provider availability and quotas, graph correctness, classifier
evaluation, human ratings, and UI integration remain their later-stage work.
