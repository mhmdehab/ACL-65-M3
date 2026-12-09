# Shared data contracts

The public records live in `src/f1_assistant/contracts.py`; strict JSON conversion lives in `src/f1_assistant/serialization.py`. They use the Python 3.12 standard library and do not import Streamlit, Neo4j, model libraries, or API clients.

## Sources of truth

- Intent labels, statuses, provenance categories, retrieval limits, SHAP units/tolerance, and logging requirements come from sections 3–7 of [the implementation plan](../plan.md).
- `MLModelId`, `FEATURE_NAMES`, and binary feature names were checked against all three entries in `Milestone 1/models/final_inference_models.joblib`. The artifact contract test repeats that check.
- Approved LLM identifiers are copied from the plan. This does not claim current provider/account availability.
- Thresholds remain values supplied by the saved model loader; contracts do not replace artifact metadata with guessed defaults. Classifier similarity thresholds, data-derived bounds, and API generation settings have no invented values.

## Records and interchange rules

| Record | Responsibility |
| --- | --- |
| `IntentDecision`, `IntentScore` | Exactly ten labels, including `constructor_performance` (points/wins/podiums); decision or clarification status; classifier/version, scores for distinct labels, optional margin, and reason. Historical `constructor_season_points` values deserialize to the new label. |
| `EntityRef`, `RaceRef`, `TimeScope` | Canonical integer IDs, display names, message/cache provenance, race date, and one time restriction. |
| `ResolvedEntities`, `UnresolvedEntity` | Separate single-driver and comparison slots, constructor/circuit/race, scope, unresolved mentions, candidates, and possible replacement slots. |
| `ClarificationRequest` | Original request, pending question, decision, entities, and missing fields needed to resume. |
| `RetrievalResult`, `RetrievalScope` | Retrieval/template identifiers, parameterised query and typed parameters, named rows, coverage, observations, truncation, and status. |
| `EvidenceGraph`, `EvidenceNode`, `EvidenceEdge` | Explicit normalized node/edge data with valid endpoint links; never raw Neo4j objects. |
| `FeatureValue`, `FeatureProvenance` | Finite numeric value, source description, and whether a missing measurement was imputed. |
| `PredictionRequest`, `ValidationIssue` | Complete ordered feature row, selected saved model, scenario, optional identities/cutoff; field-specific errors are separate from scored output. |
| `PredictionResult`, `SHAPExplanation` | Probability, supplied threshold, inclusive decision, model/background provenance, original-order contributions, and log-odds additivity. |
| `ObservedOutcome` | Actual finish for the original driver/race, held separately from prediction and explanation evidence. |
| `PromptRecord`, `EvidenceReference`, `LLMResult`, `TokenUsage` | Versioned prompt/settings, shared evidence references, provider/model, answer/fallback status, latency, and provider-reported usage. |
| `TurnLog` | Versioned record for every turn, including skipped stages as null, deterministic responses, and separate observed outcomes. |

Records are keyword-only frozen dataclasses. Nested dictionaries are ordinary Python dictionaries: callers must not mutate shared evidence after capture. Serialization creates a detached JSON-safe snapshot.

### Time and entity handling

An unspecified time scope is `None`. An explicit career request has a career scope with no residual season/range. A pre-race cutoff is exclusive: retrieval must apply `Race.date < cutoff_date`. A known prediction race uses its race date as the cutoff.

Contracts preserve unresolved candidates; they do not select aliases, resolve ambiguity, or implement cache transitions. Race re-resolution after a season change belongs to entity/session logic.

### Retrieval states

Successful retrieval requires rows and a positive observation count. A scalar value of zero remains a successful result when source observations exist. A no-data result has empty rows and observation count zero; a database failure has empty rows and unknown (`None`) observations.

The row ceiling is 100. Retrieval producers must set truncation metadata accurately, preserve tied results within that ceiling, and bound actual subgraphs. Aggregate counts are calculated before limiting display rows. No graph is attached to scalar results unless it represents actual retrieved evidence.

### Prediction boundaries

A request requires exactly the 23 saved feature names in order. Contracts reject unknown/duplicate/missing/reordered features, nonfinite values, invalid flags, fractional counts/positions, rates outside 0–1, and form counts outside 0–3. Signed grid penalties are allowed.

Dataset-derived ranges, M1 availability/flag relationships, eligibility, imputation equivalence, and user review are validated by the future preprocessing/prediction/UI modules. A valid contract alone does not authorize scoring or establish historical eligibility.

SHAP contributions must reconstruct the supplied model log-odds within `1e-4`. The scorer must verify that this output and background belong to the selected pipeline and exact row. Thresholds must be loaded from that same pipeline's final bundle entry.

Actual finishes are display-only records and must never be included in prediction prompts. Do not serialize an entire `TurnLog` as an LLM context.

### LLM and logging states

A generated answer and an API fallback have different statuses. API fallbacks expose exactly `API connection error` and keep the deterministic answer separately from that error message. Non-API deterministic refusals/no-data answers belong in `TurnLog.deterministic_answer`, not a fabricated model response.

Unavailable token counts are null. Cache hits carry no newly measured inference latency. Two chat model responses link to the same retrieval and evidence snapshot and use identical prompts/settings. Out-of-scope and no-data turns cannot contain live generation results.

### JSON boundary

`to_json_value(record)` creates JSON-safe values; `to_json(record)` produces deterministic, single-line JSON suitable for a future JSONL writer. Null fields remain present, enum values become strings, dates use ISO format, and datetimes require a timezone.

Adapters must explicitly normalize Neo4j dates/nodes/relationships and NumPy scalars. Unsupported objects, non-string object keys, nonfinite numbers, and common credential fields are rejected. This key guard is not a general secret detector: upstream adapters must sanitize diagnostics and avoid copying configuration or credentials into records.

## Verification

From the repository root in PowerShell:

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) "src"
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -v
.\.venv\Scripts\python.exe -m unittest discover -s tests/integration -v
```

Unit tests use synthetic fixtures. The integration tests read the trusted local artifact, check its schema/hash, and reproduce synthetic prediction outputs measured before dependency setup; they do not fit models or change artifacts. Full historical feature/probability parity, live retrieval, provider calls, and application UI behavior are later implementation work. The complete environment check is documented in [Stage 1 setup](stage1.md).
