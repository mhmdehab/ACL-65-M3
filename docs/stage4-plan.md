# Stage 4 implementation plan: input understanding

Status: complete, 6 December 2026. See [Stage 4 results and limitations](stage4.md) and [measured verification](stage4-verification.json). Checked items indicate implemented and verified responsibilities, not perfect classifier accuracy or completed application integration.
Prepared: 6 December 2026, Africa/Cairo.

## 1. Objective and handoff

Implement Stage 4 completely: graph-derived entity catalogs and aliases, deterministic entity extraction/resolution, rule-based and local MiniLM intent classifiers, structured clarification outputs, separate development and held-out datasets, measured threshold selection, and a reproducible comparison that selects the deployed classifier.

The result must be callable Python components that Stage 6 can integrate without duplicating classification or resolution logic. It is not a Streamlit application. Stage 5 owns LLM generation; Stage 6 owns mutable session state, routing/execution, clarification lifecycle, prediction-form validation, and UI.

Suggested instruction for the implementing agent:

> Read docs/stage4-plan.md and its prerequisite files, inspect the current code and Git status, then implement the checklist in order. Preserve all existing work and reserved evaluation artifacts. Measure thresholds and results rather than inventing them. Finish with reproducible verification, documentation, and an honest completion report. Ask only about requirements that remain unresolved after inspecting existing decisions.

Read before editing:

- `context.md`, `plan.md` (especially sections 4, 5, 8 and 9), `README.md`, and `M3_description.pdf`.
- `src/f1_assistant/contracts.py`, `docs/contracts.md`, and `docs/configuration.md`.
- `src/f1_assistant/retrieval/{templates,adapter,support}.py` and `docs/retrieval.md`.
- `src/f1_assistant/evaluation/qa_gold.py`, `evaluation/README.md`, and `docs/stage3.md`.
- `config/embedding-model.json`, `scripts/prepare_embedding.py`, and existing tests.
- Any applicable `AGENTS.md` added since this plan was written.

The current working tree contains uncommitted Stage 3 work. Do not reset, overwrite, or discard it. The root plan is the requirements source; historical progress entries in context.md can be stale.

## 2. Fixed requirements and boundaries

- Exactly ten `IntentLabel` values: eight existing public graph intents, `out_of_scope`, and `podium_prediction`. Clarification is a processing status, never an eleventh label.
- Use the pinned `sentence-transformers/all-MiniLM-L6-v2` revision in `config/embedding-model.json`, CPU and Safetensors. Reuse the prepared offline cache. Do not silently download a different revision or upgrade dependencies.
- Use `.venv/Scripts/python.exe`, Windows/Python 3.12, and existing configuration precedence. Do not print secrets or introduce import-time I/O, model loading, database connections, or environment mutation.
- Catalog reads must be explicit, parameterised where inputs are used, read-only, and use the existing graph schema. No graph rebuild, schema extension, training, or saved-model modification.
- Both classifiers must share the same documented capability guard and label set. Low embedding similarity alone must never produce `out_of_scope`.
- Do not call Groq or any paid service for Stage 4.
- Do not implement a second session manager inside classification/entities. Accept explicit context and return proposed resolutions/clarifications without mutating caller-owned state.
- Do not change frozen QA data, gold snapshots, or files covered by their provenance merely to simplify implementation. Prefer new Stage 4 modules. If a genuinely necessary shared-contract fix changes provenance, document the incompatibility and use a new artifact version; never rewrite old gold to make checks pass.
- No numerical accuracy target is specified by the assignment. Completion requires correct behavior, honest measurement, justified deployment, and documented weaknesses—not fabricated perfect scores.

## 3. Proposed deliverables

Names below are suggested; preserve the responsibilities if a better local organization is chosen.

| Location | Deliverable |
| --- | --- |
| `src/f1_assistant/entities/catalog.py` | Explicit graph catalog loader, snapshot identity, immutable lookup indexes |
| `src/f1_assistant/entities/normalization.py` | Shared normalization and token-boundary matching |
| `src/f1_assistant/entities/resolver.py` | Mention extraction, canonical resolution, scopes, ambiguity and missing-field output |
| `src/f1_assistant/entities/parameters.py` | Resolved entities to validated existing-template parameters |
| `src/f1_assistant/classification/capabilities.py` | Shared capability/scope guard and refusal reasons |
| `src/f1_assistant/classification/rules.py` | Versioned rules and conflict handling |
| `src/f1_assistant/classification/embeddings.py` | Offline encoder, cached prototype vectors, per-label similarity and margin |
| `src/f1_assistant/classification/understanding.py` | Public orchestration interface and deployed-classifier selection |
| `src/f1_assistant/evaluation/intent.py` | Dataset validation, calibration, metrics, comparison and provenance |
| `config/entity-aliases.json` | Reviewed explicit aliases referencing canonical identities |
| `config/intent-examples-v1.json` | Versioned embedding examples; not evaluation questions |
| `config/intent-classifier.json` | Measured frozen thresholds, selected classifier, configuration and artifact references |
| `evaluation/datasets/intent-development-v1.json` | Development/calibration questions |
| `evaluation/datasets/intent-heldout-v1.json` | Exactly 60 held-out questions, six per label |
| `evaluation/results/stage4/` | Calibration record, raw predictions, confusion matrices, metrics and deployment decision |
| `scripts/check_stage4.py` and evaluation CLI | Repeatable checks and separate calibration/evaluation commands |
| `tests/unit/` and `tests/integration/` | Focused entity, classifier, offline embedding and graph-catalog checks |
| `docs/stage4.md`, `docs/stage4-verification.json` | Usage, measured evidence, limitations, integration instructions |

Derived catalog/embedding caches belong under ignored `.cache/`; version evaluation inputs and results. Human-rating artifacts are not Stage 4 deliverables.

## 4. Implementation checklist

### A. Establish the public interface and dataset protocol

- [x] Inspect existing contracts and reuse `IntentDecision`, `IntentScore`, `EntityRef`, `RaceRef`, `TimeScope`, `ResolvedEntities`, `UnresolvedEntity`, and `ClarificationRequest`.
- [x] Document a public call accepting a message, explicitly supplied prior intent/entities, and optional pending-clarification context. Return the classifier decision, resolved/unresolved entities, required clarification, validated retrieval parameters when ready, and prediction-handoff information when applicable.
- [x] Keep classifier uncertainty separate from missing/ambiguous entities. A clear intent with an unresolved name must not become a wrong intent or a refusal.
- [x] Define structured reasons for explicit intent, context-only follow-up, unsupported capability, uncertain classification, missing entity, ambiguous identity, ambiguous slot, and catalog/model unavailability.
- [x] Use local Stage 4 result types for information absent from shared contracts, such as requested statistic or partial numeric feature mentions. Do not force unsupported data into an unrelated entity field.
- [x] Specify the dataset schema, metrics, threshold-search objective and deployment tie-breaks before measuring held-out results.

The public interface must expose what Stage 6 needs without executing Cypher answer queries, scoring a podium model, making LLM calls, or persisting session state. Clarification request IDs and lifecycle must have a documented ownership boundary; Stage 6 owns exactly-once resumption.

### B. Build graph-derived catalogs and alias matching

- [x] Load canonical driver IDs/full names/surnames, constructor IDs/names, circuit IDs/names/cities, and race IDs/names/dates/years/circuit relationships from the existing graph.
- [x] Read the actual M2 schema before choosing properties. Preserve distinct constructor IDs across historical identities.
- [x] Support bounded batches/pagination where needed without silently truncating the catalog. Record counts, relevant hashes, schema version, and capture time. Do not persist credentials or raw driver objects.
- [x] Build deterministic normalization for Unicode accents, case, punctuation, and spacing. Use token boundaries and longest relevant matches to avoid substring false positives.
- [x] Add explicit reviewed aliases, including compact constructor names such as `redbull` and `mercedes amg`, and circuit city names. Validate every alias target against the catalog.
- [x] Preserve collisions as candidate lists. Never resolve a surname such as Schumacher by popularity, first match, or an old cached identity.
- [x] Resolve a race from GP name/year or circuit/year only when the match is unique. Multiple races at the same circuit/year require clarification.
- [x] Handle a missing catalog/database explicitly. An offline frozen catalog may be used only with documented provenance/availability semantics; an outage must not be presented as an unknown entity or no data.

Catalog indexes and test fixtures must be injectable so unit tests need neither Neo4j nor model downloads. Live catalog verification is a separate integration command.

### C. Implement entities, scopes and template binding

Use the existing template binder as the final authority for parameter shapes:

| Intent | Required resolved inputs | Optional/scope handling |
| --- | --- | --- |
| `driver_season_summary` | driver, season | Preserve whether points, wins, or both were requested |
| `driver_podiums` | driver | Career or explicit season/year range; translate season to equal year bounds |
| `constructor_season_points` | constructor, season | GP points only, never official standings |
| `teammate_head_to_head` | two distinct ordered driver slots | constructor and paired year bounds |
| `race_podium` | unique race ID | Name/year or circuit/year resolution |
| `grid_finish_gains` | unique race ID | driver filter and explicit extremum versus list semantics |
| `fastest_pit_stops` | unique race ID | driver filter and explicit extremum versus list semantics |
| `season_drivers` | season | Participation, not team-change history |
| `out_of_scope` | none | No retrieval parameters or query execution |
| `podium_prediction` | partial identities/features allowed | Handoff to editable form; never score automatically |

- [x] Extract supplied entities and supported time scopes, retaining message/cache provenance.
- [x] Preserve unfilled slots and all ambiguity candidates. Unsupported scope requests must not be silently dropped to produce a broader answer.
- [x] Preserve requested answer semantics. For example, “fastest” binds `extreme_only=True`; do not rely on its default False. Questions asking winners can use podium evidence with the requested finish constraint represented for the later answer layer.
- [x] Produce concise clarification questions and machine-readable missing fields. Unknown names must not be silently replaced by a cached entity; distinguish no catalog match from a catalog outage.
- [x] Recompute derived race IDs/dates when the year, circuit, or race-name constraints change. Never reuse an incompatible cached race ID.
- [x] Recognize explicit career/all-time scope and clear an inherited year restriction. Reject reversed/conflicting scopes or ask for clarification.
- [x] Extract unambiguous explicitly supplied prediction feature values through documented labels/aliases, preserving raw mentions and units. Do not infer all 23 features from vague prose, fill defaults, resolve eligibility, or apply form validation here. Those remain Stage 6 responsibilities.
- [x] Test that every ready graph request passes `bind_template` and carries no arbitrary user text as Cypher.

### D. Support context without implementing session persistence

- [x] Define a compatibility table for cached slots across intent changes.
- [x] A fragment without a new intent retains the supplied prior intent and changes only explicit slots. With no usable context it asks for missing information.
- [x] An explicit new intent replaces the old intent and reuses only compatible slots.
- [x] Resolve pronouns only when their referent is unambiguous. A one-driver mention in a two-driver comparison must not arbitrarily replace one slot.
- [x] An explicitly ambiguous new name takes precedence over a cached resolved name and triggers clarification.
- [x] Return a refusal without modifying the supplied useful context or pending clarification.
- [x] Given pending context, interpret a clarification reply as proposed slot completion. Return a ready request or further clarification; leave execution and pending-state consumption to Stage 6.
- [x] Document how Stage 6 maps its future session state into this interface and preserves cached/requested scope provenance.

These are pure input/output tests. They do not establish that Streamlit history, persistence, reset, or exactly-once query execution works.

### E. Implement the shared capability guard and rule classifier

- [x] Enumerate supported operations/scopes from the existing eight templates and prediction route. Recognize unsupported F1 capabilities as well as non-F1 requests.
- [x] Refuse on explicit domain/capability evidence, not low cosine similarity, missing entities, missing graph rows, or merely an unfamiliar phrasing.
- [x] Ask for clarification on vague or conflicting supported requests; do not partially answer a multi-intent request while silently ignoring the rest.
- [x] Use the same guard and reasons for rules and embeddings. Document how a high-scoring unsupported question is prevented from entering a vaguely related template.
- [x] Implement keyword/pattern rules with paraphrase coverage and token boundaries. Distinguish historical podium queries from requests to predict a podium.
- [x] Rule conflicts produce clarification instead of an arbitrary first-match result. Version the rule set and include meaningful reasons in predictions.

### F. Implement offline MiniLM classification and calibration

- [x] Load the exact configured revision explicitly with `local_files_only=True`, CPU, no remote code and no implicit credentials. A missing cache yields an actionable component error; it must not trigger automatic network access or a fabricated classifier result.
- [x] Embed normalized versioned prototypes once. Cache using model revision, prototype content hash, normalization version and relevant encoder settings; validate vector shapes and finite values.
- [x] Normalize embeddings and compute cosine similarity. Each label score is the maximum similarity of its examples; compute margin between the top two different labels.
- [x] Apply minimum similarity and margin thresholds with documented equality semantics. If either fails, return clarification. Refusal still requires the shared capability guard.
- [x] Evaluate threshold pairs on development data only, using a reproducible search and predeclared objective/tie-break. Save the search results and measured selected values.
- [x] Freeze prototypes, rules, guard, normalization, aliases and thresholds before held-out execution. Save their hashes. Do not silently fall back to rules when evaluating embeddings; record component failures separately.

### G. Create independent datasets and run the comparison

- [x] Create distinct prototype, development and held-out inputs. Include spelling/alias variation, competing keywords, different entities/scopes, unsupported F1 questions, non-F1 questions, missing entities and paraphrases.
- [x] The held-out intent set has 60 questions, six per label. Each has a stable ID, text, gold label and useful tags. Keep classifier label correctness separate from entity-resolution completeness.
- [x] Put genuinely ambiguous or context-dependent diagnostic inputs in separately identified tests with explicit context/expected clarification. Do not manufacture a unique gold label for an ambiguous standalone fragment.
- [x] Include sufficiently varied development cases for all ten labels and uncertainty/capability diagnostics. Record counts and justify coverage; no guessed thresholds.
- [x] Run exact normalized overlap checks across splits and against every reserved QA message using `check_example_overlap`. Review semantic overlap as well. Log the review and limitations of agent-authored data.
- [x] Do not use reserved QA questions, held-out examples, or their failure patterns to build rules, aliases, prototypes or prompt examples. If the held-out set later informs changes, disclose that and introduce a fresh held-out version for a new unbiased claim.
- [x] Run both frozen classifiers on the identical 60 items. Save actual label/clarification, reason, scores/margin where applicable, gold label, component-error status and configuration hashes for every item.
- [x] Report accuracy with abstentions counted incorrect, a ten-row confusion matrix with ten label columns plus a clarification column, clarification rate, unsupported acceptances, and unnecessary clarifications. Define the denominators explicitly. Report component failures separately and do not exclude them to inflate accuracy.
- [x] Report entity/parameter correctness and ambiguity handling in a separate component suite. Do not label these results end-to-end QA accuracy.
- [x] Select deployment by held-out accuracy; ties prefer fewer unsupported acceptances, then fewer unnecessary clarifications, then the simpler rules. Save the rationale and selected configuration without tuning on held-out results.

The plan explicitly uses held-out comparison for deployment selection; describe that selection role honestly. Preserve raw first-run results and do not present a later optimized score as untouched holdout performance.

## 5. Required acceptance tests

| Area | Required checks |
| --- | --- |
| Normalization | Accents/case/punctuation/spacing; compact aliases; boundaries; duplicate identities remain separate |
| Driver resolution | Full names, unique surnames, ambiguous surnames, unknown explicit names, two ordered driver slots |
| Race resolution | GP/year; circuit/city/year; multiple races at one circuit; missing year; changed year invalidates race ID/date |
| Scope and binding | Season/range/career; reversed/conflicting range; required slots; optional constructor/driver; extremum flags |
| Context | Year-only, driver-only, pronoun, no-context fragment, explicit intent change, ambiguous comparison replacement, career reset |
| Clarification | Missing input, ambiguous candidates, completion using supplied pending context, no caller-state mutation |
| Capabilities | Weather/general requests, unsupported F1 operations, vague F1 phrasing, supported questions with no records |
| Rules | All ten labels, paraphrases, conflicts, prediction versus historical podium |
| Embeddings | Real pinned offline encoder, finite normalized 384-dimensional output, per-label max, distinct-label margin, threshold boundaries, cache invalidation, missing-cache error |
| Isolation | Imports perform no I/O; no Cypher generation, provider calls, model fitting, prediction scoring or session writes |
| Evaluation | Split counts/labels, overlap rejection, abstention/error accounting, matrix totals, deterministic deployment tie-break, saved artifact integrity |
| Regression | Existing unit/artifact tests and frozen QA provenance checks remain passing |

Use synthetic score fixtures for precise threshold/margin boundary tests and a real offline MiniLM smoke/integration check for the encoder path. Use injected catalog fixtures for edge cases and at least one explicit live read-only catalog verification against the configured graph. Never claim a blocked live check passed.

## 6. Verification and artifact requirements

Baseline commands already available:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/unit tests/integration/test_artifact_contract.py
.\.venv\Scripts\python.exe scripts/capture_qa_gold.py --check evaluation/results/qa-gold-v1.json
```

Implement and document commands for:

1. Dataset/schema/overlap validation.
2. Explicit catalog capture/validation.
3. Development-only calibration.
4. Frozen held-out comparison into a new output directory.
5. Stage 4 focused tests and offline encoder verification.
6. Consolidated verification report generation from actual outputs.

Keep calibration and held-out execution separate so the comparison cannot accidentally tune thresholds. New results must use a fresh run/version directory or refuse overwrite. Record input/code/configuration hashes, catalog identity, model revision, environment, run time, metric definitions and raw outputs. Allow offline replay of metrics from saved predictions. Do not claim a cache hit measures new inference latency.

Run broader M1 parity checks only if shared preprocessing/prediction code or dependencies change. Stage 4 should not require those changes. Retain existing test evidence; historical test counts in documents are not the current total.

## 7. Completion gate and final handoff

Stage 4 is complete only when all of the following are true:

- [x] Both classifiers and shared capability handling are real implementations, not stubs.
- [x] Catalogs, aliases, entity resolution, supported scopes and validated template binding work with explicit ambiguity/missing-input outputs.
- [x] Context-aware pure helpers cover the specified follow-ups and clarification replies without owning mutable session state.
- [x] MiniLM runs from the pinned offline cache, and thresholds were measured on development data.
- [x] The separate 60-question held-out comparison, confusion matrices, raw predictions and deployment rationale are saved and reproducible.
- [x] Required entity/capability/uncertainty edge cases and regression checks pass; any unavailable live dependency is disclosed rather than marked complete.
- [x] `docs/stage4.md` includes callable examples, catalog/embedding cache behavior, result locations, limitations, and the Stage 6 interface contract.
- [x] `docs/stage4-verification.json` records actual measured checks and references their artifacts.
- [x] README, context.md and the progress summary in plan.md reflect the new state accurately; update evaluation/README.md for the new splits and commands.
- [x] Existing frozen QA artifacts remain unchanged and validate successfully, unless a separately justified version migration is explicitly documented.
- [x] The final handoff names the deployed classifier and measured thresholds, summarizes results and unresolved limitations, and lists exact next-stage tasks.

Do not mark Stages 5–7 complete because Stage 4 exposes their interfaces. LLM prompts/fallbacks, actual session transitions, UI, form defaults/validation, application logs, full QA behavior, human ratings, and final experiments remain outstanding. The previously recorded numeric prediction-prefill decision is a Stage 6 issue and does not block Stage 4.
