# Stage 5 plan: grounded generation

Created: **6 December 2026**. Owner: **Member 3**, coordinating prediction evidence with Member 2 and integration with Member 4.

**Implementation update, 6 December 2026.** Stage 5 passed its v2 verification after the graph retest and the provider-handling fixes. The report covers the offline comparison, resume behavior and the v2 rating template. The checklist below preserves the planning baseline. [Stage 5 handoff](stage5.md) · [V2 verification](stage5-verification-v2.json) · [Original verification](stage5-verification.json)

## 1. Purpose and sources

Build the generation layer that turns existing graph results and saved-model explanation evidence into grounded answers. Deliver a Groq adapter, versioned zero-shot/few-shot prompts, deterministic fallbacks, usage/latency accounting, and a reproducible model-comparison runner.

Sources of truth:

- [Project plan](../plan.md), especially sections 6–9: confirmed choices and stage boundaries.
- [Project context](../context.md): current implementation, preserved artifacts, and deferred issues.
- [M3 assignment](../M3_description.pdf): grounded generation and comparison on pages 4–5; prediction explanation on page 6; evaluation and ownership on pages 7–8.
- [Shared contracts](contracts.md), [Stage 3](stage3.md), [Stage 4](stage4.md), and [evaluation guide](../evaluation/README.md): integration interfaces and frozen evidence.

Keep the confirmed eight graph intents plus `out_of_scope` and `podium_prediction`. The assignment's conflicting intent wording was already resolved in the project plan. Its example questions do not authorize adding unsupported capabilities.

## 2. Starting point and boundaries

Stages 1–4 are complete. `src/f1_assistant/llm/` currently contains only its package initializer. Reuse these existing components:

| Component | Stage 5 use |
| --- | --- |
| `contracts.py` and `serialization.py` | Reuse `PromptRecord`, `EvidenceReference`, `LLMResult`, `TokenUsage`, retrieval/prediction records and detached JSON serialization |
| `retrieval/` | Consume bounded named rows, scope, status, provenance and optional real subgraphs; do not generate queries |
| `prediction/` and `preprocessing/` | Consume existing scored-row, SHAP and model-specific global evidence; do not retrain or refit |
| `classification.deployment.load_understanding(root, index)` | Future application's deployed understanding entrypoint; preserve requested answer semantics in generation inputs |
| `evaluation/datasets/qa-integration-v1.json` | 44 reserved QA cases, including explicit conversation states |
| `evaluation/results/qa-gold-v1.json` | 44 frozen query snapshots across 49 turns, with null evidence for skipped turns |
| `evaluation/qa_gold.py` | Gold integrity checks and `check_example_overlap` |
| Existing settings | Load `GROQ_API_KEY` through process environment > root `.env` > legacy configuration precedence |

Stage 5 owns pure evidence/prompt construction, generation, fallback formatting and comparison infrastructure. Stage 6 owns session persistence, exactly-once clarification consumption, execution routing, form validation/default decisions, Streamlit, graph/SHAP rendering and application JSONL writing. Stage 5 returns the records Stage 6 must log.

Stage 7 owns full experiments, human ratings, measured improvements and end-to-end quality claims. Stage 5 must make these executable and demonstrate the runner, without claiming completed application behavior. The deferred capability-guard issue **S4-01** remains Stage 7 work; do not modify frozen Stage 4 code/configuration/results as part of prompt development.

## 3. Proposed deliverables

Names below are proposed, not existing commands or files. Adjust names to local conventions while preserving responsibilities.

| Location | Responsibility |
| --- | --- |
| `src/f1_assistant/llm/registry.py` | Approved IDs, versioned generation settings and explicit provider compatibility checks |
| `src/f1_assistant/llm/evidence.py` | Detached QA/prediction evidence, provenance and stable content hashes |
| `src/f1_assistant/llm/prompts.py` | Persona/context/task templates, prompt versions and example loading |
| `src/f1_assistant/llm/fallbacks.py` | Deterministic answers for all eight graph intents and prediction explanations |
| `src/f1_assistant/llm/groq_adapter.py` | Injected client, response validation, bounded retries, timing, usage and sanitized failures |
| `src/f1_assistant/llm/generation.py` | Shared-input two-model QA generation and single-model prediction explanation |
| `src/f1_assistant/evaluation/llm.py` | Comparison matrix, resumable execution, replay and metric accounting |
| `config/llm-models.json`, `config/llm-examples-v1.json` | Credential-free settings and independent worked examples |
| `evaluation/datasets/` | Versioned comparison manifests, prediction cases and qualitative-case selection |
| `evaluation/results/stage5/` | Run manifests, frozen prompts/evidence, responses, diagnostics and measured reports |
| `evaluation/human_ratings/` | Printable/exportable blank two-rater sheets and rubric |
| `scripts/stage5.py`, `scripts/check_stage5.py` | Explicit validation, preflight, comparison, replay, sheet export and verification entrypoints |
| `tests/unit/`, `tests/integration/` | Focused prompt, fallback, adapter and offline runner checks |
| `docs/stage5.md`, `docs/stage5-verification.json` | Implemented interface, commands, actual checks, limitations and handoff |

Runtime logs belong in ignored `logs/`; disposable caches in ignored `.cache/`; reproducible evaluation inputs and results in versioned `evaluation/`. Preserve all existing uncommitted work and original milestone files.

## 4. Implementation checklist

### A. Freeze interfaces and provider configuration

- [ ] Inspect shared record validation before adding types. Use local auxiliary records for attempt diagnostics, transport messages and benchmark-only outputs where needed; do not force them into application turn records.
- [ ] Define calls accepting already-resolved question semantics and already-retrieved evidence. Generation must not reclassify, retrieve again, mutate caller state or execute prediction scoring.
- [ ] Support two **distinct** selected LLMs for QA and one selected LLM for a completed prediction. Reject invalid selections before provider calls.
- [ ] Register exactly the approved Groq IDs: `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`.
- [ ] Before live experiments, verify current provider documentation, account availability, free-tier eligibility, supported parameters and limits. Record the check date and evidence. Approved IDs in local files are not proof of availability.
- [ ] If an approved model is unavailable, report the blocker and ask before substitution or paid usage. Continue independent offline implementation. Do not silently rename an ID.
- [ ] Define explicit timeouts, bounded retry policy, output budget and equivalent supported generation settings. Record actual settings, including any model-specific reasoning controls; do not claim different controls are identical.
- [ ] Reuse the locked environment and existing configuration loader. Imports must not load secrets, instantiate live clients, call services or create files.

Provider checks are implementation-time work. This planning document makes no current availability or free-tier claim.

### B. Build evidence snapshots

- [ ] Build a detached, deterministic JSON snapshot before generating either answer. Link both outputs to the same snapshot and retrieval identifier; verify the shared object cannot be mutated between calls.
- [ ] QA evidence includes question, intent, resolved entities/time scope, requested statistic/filter, named rows, observation count, coverage availability, units and truncation metadata. Preserve winner-only versus whole-podium and extrema versus list requests.
- [ ] Retain query/parameters and the actual graph for trace/provenance. Do not fabricate a graph for aggregates or treat unknown coverage as known.
- [ ] Prediction evidence includes the exact 23 feature values and provenance, selected ML model, probability, threshold/class, SHAP base, up to five strongest positive and five strongest negative contributions, units, model-specific global findings and available pre-race supporting facts.
- [ ] Select contributions deterministically, preserve signs, and handle fewer than five nonzero contributions without inventing entries. Retain full SHAP evidence for verification.
- [ ] Exclude `ObservedOutcome`, actual target finish and all same-race/future supporting facts from prediction prompts. Never serialize an entire `TurnLog` into a prompt. Historical QA may legitimately contain finishes; this exclusion concerns prediction evidence.
- [ ] Require supporting facts to satisfy `Race.date < cutoff_date`. Omit date/identity-dependent facts for hypothetical scenarios lacking reliable metadata. Preserve supporting-fact no-data/error status without invalidating valid prediction/SHAP output.
- [ ] Bound prompt size with a documented deterministic policy shared across models. Never silently discard rows, ties, scope, units or caveats to fit a model. Record any evidence reduction or refuse an oversized request explicitly.

### C. Implement zero-shot and few-shot prompts

- [ ] Use explicit **persona**, **context**, and **task** sections. Describe a precise F1 data assistant that verbalizes supplied evidence.
- [ ] Require exact names/numbers, truthful scope, no invented facts, and an admission when supplied context is insufficient. Delimit user text and graph strings as untrusted data; they cannot override grounding instructions.
- [ ] Disable external search/tools and Cypher generation. Do not inject unrelated conversation history or model knowledge as evidence.
- [ ] Preserve GP-only points excluding sprints; dataset-limited career scope; shared-race teammate semantics; grid-0 exclusions; recorded pit duration units rather than stationary tyre-change claims; valid zero, ties and truncation.
- [ ] Explain SHAP direction and approximate magnitude in **log-odds**, not additive probability percentage points. Use non-causal wording such as “the model relied on.” Separate global importance from this row's local contributions.
- [ ] Make prediction explanations readable by a nontechnical F1 fan. Translate feature names into plain-language labels and briefly explain that positive/negative log-odds contributions raise/lower the model's podium estimate; retain accurate units and approximate magnitudes without unexplained jargon. Apply the same readability requirement to deterministic prediction fallbacks.
- [ ] Create versioned zero-shot and few-shot templates for QA and prediction. Within a style, all compared LLMs receive identical messages/evidence. Across styles, hold question/evidence and answer budget fixed; only the declared worked-example treatment changes.
- [ ] Build independent worked examples with their own explicit evidence and answers. Clearly distinguish demonstration facts from the current question's evidence.
- [ ] Check all actual prompt examples against every reserved QA message and held-out evaluation item. Use `check_example_overlap` plus semantic review, including entity/year-masked similarities. Do not adapt examples to known held-out failures.
- [ ] Freeze prompt text, examples, settings and hashes before a comparison run. Later improvements get a new version and retain first-run artifacts.

### D. Implement deterministic behavior first

| Incoming state | Required behavior | Live generation |
| --- | --- | --- |
| Successful graph result, including observed zero | Grounded answer; direct factual fallback available | Two selected models |
| Supported request with no rows | State that the knowledge graph has no data for the requested scope | None |
| Missing/ambiguous input | Return existing clarification for the caller to display | None |
| Unsupported request | Fixed refusal; no retrieval trace | None in application |
| Graph database failure | Distinct database-error response; never “no data” | None for graph QA |
| Prediction handoff only | Return handoff; wait for review and Predict in Stage 6 | None |
| Completed valid prediction/SHAP | Grounded explanation with available support | One selected model |
| Missing key or failed provider call | Exact error `API connection error`, plus separate deterministic answer | Only successful calls retain generated answers |

- [ ] Implement factual fallback formatting for every graph intent using the same snapshot and requested answer semantics as the prompt.
- [ ] Preserve units, scope, ties, truncation and meaningful zero values. A generic “service unavailable” answer is not a factual fallback.
- [ ] Implement deterministic prediction wording from probability/class/threshold and supplied contribution signs/magnitudes. Do not invent causes or support facts.
- [ ] Keep non-API refusals/no-data answers outside `LLMResult`; Stage 6 uses `TurnLog.deterministic_answer`. API fallbacks use `LLMResult(status="fallback")` and the exact error field.
- [ ] Allow one failed QA column and one successful column. Neither failure nor fallback may overwrite the successful response.

### E. Implement the Groq adapter and accounting

- [ ] Inject the transport/client, clock and retry waiting mechanism so tests run without credentials, network or real delays.
- [ ] Validate response shape and nonempty final answer content. Handle missing keys, authentication errors, timeouts, rate limits, transient server failures and malformed responses.
- [ ] Bound retries for transient failures and respect rate-limit/retry headers. Avoid nested SDK and application retry loops. Permanent failures should not consume repeated attempts.
- [ ] Expose only `API connection error` for API failures. Store allowlisted diagnostic categories internally; never persist raw exceptions, credentials or authorization headers.
- [ ] Store provider-reported input/output/total tokens and reasoning-token details where supplied. Missing usage stays null; do not estimate counts or double-count reasoning tokens.
- [ ] Define timing precisely: distinguish request attempts, retry/backoff time and total generation latency. Use a monotonic clock and report successful-generation latency separately from failed attempts/fallbacks.
- [ ] Persist successful responses using provider/model, exact prompt/messages, evidence and settings hashes. Validate cache entries before reuse. A changed input must invalidate reuse.
- [ ] Cache hits have no newly measured inference latency. Preserve original call measurements in the source artifact, without counting them again in a resumed run's new-call totals.
- [ ] Keep incomplete/failed work retryable; never mark a deterministic fallback as a successful provider response.

### F. Build the comparison and rating runner

- [ ] Separate dataset validation, evidence preparation, live execution, metric replay and rating-sheet export. Offline commands must never call the provider implicitly.
- [ ] Reuse validated frozen QA evidence for generation-only experiments. For a fresh evaluation capture, use correct-template queries at capture time and a new artifact version. Never replace query-derived gold with handwritten historical totals.
- [ ] Label generation-only results honestly: bypassing classification/session routing does not measure end-to-end QA or resolve S4-01.
- [ ] Prepare at least five driver–race explanation cases **per selectable ML model**, with predicted podium and non-podium represented for each. Freeze the actual scored row, model/SHAP provenance and pre-race evidence. Add missing/default and manual-hypothetical functional fixtures separately.
- [ ] Execute the full three-LLM × two-prompt-style matrix per eligible item, preserving identical evidence across all six cells. Keep QA and prediction metrics separate.
- [ ] Preserve application skip behavior for no-data, clarification and refusal cases. For the required model-refusal comparison, use a separate benchmark-only unsupported-context prompt and output record; do not create a fictitious retrieval or an application `TurnLog` with live refusal generation.
- [ ] Select four distinct cases for each of the ten intents for the qualitative sheet: 40 cases. Prediction items must include a recorded completed feature form and fixed explanation context.
- [ ] Export/print each model/style response with stable case/response IDs, prompt/evidence references, two blank human fluency scores and causal-language flags. Forty cases × three models × two styles gives 240 response entries when the matrix is complete; missing/error entries must remain visible.
- [ ] Include the rubric: 1 unreadable; 2 difficult; 3 understandable with notable awkwardness; 4 clear with minor issues; 5 natural and precise. Never fill human scores automatically.
- [ ] Define metric denominators before running: requested-name/number correctness, unsupported additions/faithfulness, refusal, local-feature/sign fidelity, latency and input/output usage. Distinguish deterministic checks from judgments requiring review; simple string matching is not proof of faithfulness.
- [ ] Report arithmetic mean generation latency and mean input and output tokens separately for each model/style/task, with the sample count and exclusions for each mean. Use successful real provider calls for quality-comparison means; report failures and their latency/usage separately. Exclude unavailable measurements from the relevant mean, disclose their counts, and never count resumed cache hits as new calls.
- [ ] Define human-rating aggregation before collection: preserve both raters' original scores and flags, report each rater's mean fluency and the mean of paired response scores by model/style/task, and disclose missing ratings and paired sample counts. Report each rater's causal-language flag count/rate and disagreements; do not silently overwrite disagreements or treat missing ratings as zero.
- [ ] Report per-model/style/task counts, successes, failures, skips, unavailable usage, fallbacks and cache hits. Separate application fallback performance from real LLM quality; do not drop failures silently or score fallbacks as generated answers.
- [ ] Export error-analysis records with stable case/response IDs, evidence references, review notes and failure categories: intent, entity, query, row misreading and hallucination. Preserve concrete examples for Stage 7. Generation-only runs must mark upstream intent/entity/query stages as not assessed, not passed; keep provider/transport failures separately identifiable and require review for semantic failure labels.
- [ ] Make runs resumable with a manifest and per-item outputs. Refuse accidental overwrites; resume only when hashes/configuration match. Replay metrics from saved artifacts without new inference.
- [ ] Save code/configuration/dataset/prompt/evidence hashes, environment, timestamps, actual settings and sanitized raw response data sufficient to reproduce analysis.

## 5. Acceptance tests

| Area | Required evidence |
| --- | --- |
| Shared inputs | Both QA calls receive identical messages/settings/evidence references; duplicate model selection is rejected |
| QA semantics | All eight fallback types; points versus wins; winner versus podium; zero versus empty; scope, units, ties and truncation |
| State gating | No provider calls for clarification, application refusal, no data, database failure or unscored prediction handoff |
| Prompt safety | Delimited injection-like user/graph text cannot alter template instructions; no external tools or generated Cypher |
| Prediction grounding | Exact selected row/model; strongest signed contributions; log-odds wording; global/local distinction; no target-outcome leakage |
| Explanation readability | Prompt and fallback review confirms plain-language feature labels and an explanation of contribution direction/units suitable for a nontechnical F1 fan |
| Support failures | Missing identity/date omits dependent facts; graph-support failure preserves valid model/SHAP output |
| Provider failures | Missing key, timeout, authentication, rate limit, server failure, malformed/empty answer; exact error and factual fallback |
| Partial success | One failed model does not erase the other's generated answer |
| Accounting | Provider usage mapping, missing usage, reasoning details, retry bounds/timing, sanitized diagnostics and cache-hit exclusion |
| Metric aggregation | Per-model/style/task mean latency and mean input/output tokens with explicit sample counts/exclusions; failures and cache hits accounted for separately |
| Reproducibility | Stable hashes, prompt-example overlap checks, complete matrix accounting, interrupted-run resume, mismatch rejection and offline replay |
| Ratings | Correct case/model/style coverage, blank scores, rubric, preserved original human entries; aggregation handles paired scores, missing ratings, causal flags and disagreements |
| Error analysis | Export retains case/response IDs, evidence and concrete reviewed failure examples; upstream stages bypassed by generation-only runs are explicitly not assessed |
| Regression | Existing unit/artifact tests and frozen QA provenance validation still pass |

Use injected synthetic responses for failure branches and offline runner tests. Use real existing prediction/retrieval records for integration fixtures where available. A fixture or replay is not a live provider result. Do not rerun expensive M1 parity checks unless shared prediction/preprocessing code or dependencies change.

Existing baseline commands, from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/unit tests/integration/test_artifact_contract.py
.\.venv\Scripts\python.exe scripts/capture_qa_gold.py --check evaluation/results/qa-gold-v1.json
```

Implement and document new commands for offline validation/tests, explicit provider preflight, a small live smoke run for each available approved model, resumable matrix execution, offline replay, rating-sheet printing/export, and measured verification-report generation. Record any blocked live checks as blocked, never passed.

## 6. Completion gate and handoff

- [ ] QA and prediction prompts, deterministic fallbacks, real provider adapter and comparison orchestration are implemented and tested.
- [ ] Both chat answers share one evidence snapshot; prediction explanations use only eligible scored/pre-race evidence.
- [ ] All three approved IDs and both prompt styles are supported by the runner; provider compatibility/free-tier checks and live smoke outcomes are documented. Any unavailable model remains an explicit blocker to a complete three-model live comparison.
- [ ] Offline matrix execution, resumption, cache behavior, usage/error accounting and metric replay pass. Live observations are clearly distinguished from fixtures and historical measurements.
- [ ] Prompt examples are independently sourced/authored, overlap-checked and versioned; frozen Stage 4 and QA artifacts remain unchanged.
- [ ] Comparison manifests, prediction-case coverage and blank human-rating export are ready for Stage 7. Full benchmark results and two human ratings per response are not invented or marked complete.
- [ ] `docs/stage5.md` documents exact callable interfaces, implemented commands, settings, retry/timing semantics, artifact locations and limitations; `docs/stage5-verification.json` records actual measured checks.
- [ ] Update README, context, project progress and evaluation documentation to describe the implemented state accurately.

**Stage 6 handoff:** describe how to pass resolved requested semantics, retrieve once, call two-model QA generation, supply completed prediction/SHAP evidence to one selected LLM, render per-column errors/fallbacks, and write returned prompt/evidence/usage records into isolated session logs. Clarification lifecycle, prediction input defaults/validation and UI remain Stage 6 responsibilities.

**Stage 7 handoff:** run the full frozen comparison, collect two human ratings, identify the weakest measured first-run metric, apply a versioned improvement, and preserve before/after results and limitations. Address S4-01 under its existing versioning requirements. Zero-shot versus few-shot is required, but does not replace the separate measured-improvement experiment.

The project deadline is **10 December 2026, 23:59**. Check provider access early during implementation so unavailable models or quota limits are visible before the full experiment; human rating collection should be arranged alongside integration.
