# Stage 4: input understanding

Stage 4 implements callable input understanding. **Deployment: MiniLM embeddings,
55/60 held-out correct (91.67%), similarity 0.70, margin 0.01.** Stage 5 owns generation and
Stage 6 owns execution, persistent sessions, forms, and Streamlit. The completion
evidence is [stage4-verification.json](stage4-verification.json).

## Public interface

```python
from pathlib import Path
from f1_assistant.classification.deployment import load_understanding
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config

root = Path.cwd()
# Deliberately choose the provenance-labelled offline snapshot; this is not
# an automatic fallback after a failed graph connection.
catalog = load_catalog_from_source_csv(root / "Milestone 1/data")
index = CatalogIndex(catalog, load_alias_config(root / "config/entity-aliases.json"))
understanding = load_understanding(root, index)
result = understanding.understand("Points for Lewis Hamilton in 2018")
assert result.status == "ready"
assert result.parameters == {"driver_id": 1, "season": 2018}
followup = understanding.understand("2019", context=result.proposed_context)
```

For explicit classifier experiments instantiate `InputUnderstanding(index,
RuleClassifier())` or inject an `EmbeddingClassifier`. Production selection uses
`load_understanding`: it verifies the frozen code/configuration hashes and index
identity, then loads the measured deployment. Changes require a deliberately
versioned calibration/comparison, never silent substitution.

`understand(message, context=None, pending=None, request_id=None)` returns:

- `ready`: canonical entities, validated template ID/parameters, requested
  statistics/finish positions/extremum and provenance. It does not query answers.
- `clarification`: structured reason, missing fields, all ambiguity candidates
  and a concise `ClarificationRequest`. Intent uncertainty remains separate from
  missing/ambiguous entities for an otherwise decided intent.
- `refused`: explicit shared capability/domain evidence; keep caller context and
  pending clarification. Low similarity alone never produces a refusal.
- `prediction_handoff`: partial identities, explicit feature mentions, raw text,
  units and unresolved candidates. Never score, infer defaults or eligibility.
- `component_error`: catalog/model unavailable, distinct from unknown names,
  unsupported requests or no graph rows.

Stage 6 maps its last answered request to `ConversationContext(intent, entities,
semantics)`. Use `result.proposed_context` so a year-only follow-up retains the
requested statistic or extremum. Adopt it only after successful application
execution. Pass the pending `ClarificationRequest` explicitly on replies; honor
`pending_disposition` (`completed`, `still_pending`, `preserved`, `superseded`,
`none`). No caller state is mutated. An explicit new intent reuses only slots in
`resolver.COMPATIBLE_CACHE`; ambiguous replacement names override cached choices.
Race name/circuit/year changes recompute race IDs/dates, and career scope clears
inherited year restrictions.

The caller should provide its own unique request IDs and own exactly-once
consumption/execution. Default `clar-...` IDs are deterministic content hashes,
not globally unique turn IDs. Store requested semantics with context; a legacy
context lacking semantics cannot preserve an earlier answer constraint.

Explicit prediction labels currently cover grid/start position, grid penalty,
Q1 percentage gap, driver previous points/standing, home race and pit-lane start.
Other predictors require Stage 6's editable form. Values are extracted, not
range-checked. Preserve `FeatureMention.raw` and `unit` for user review.

## Catalogs, normalization and availability

`load_catalog_from_graph(driver, database=..., page_size=500)` explicitly reads
Driver, Constructor, Circuit and Race/Season using the actual M2 properties and
relationships. Counts are checked against paginated rows; no fixture writes,
schema changes, graph rebuilding or answer queries occur. Catalog provenance
contains capture time, source, schema, counts and content hash, not credentials.
The saved live capture matched the CSV catalog exactly: 861 drivers, 212
constructors, 77 circuits and 1,125 races, spanning 1950–2024.

`load_catalog_from_source_csv` creates an explicitly labelled offline snapshot.
It cannot establish current graph health. The initial live attempts failed;
after the user made the graph available, capture and parity verification passed.
The runtime must surface live outages independently, even if an offline catalog
continues to resolve names. Both loaders are explicit; imports perform no I/O.

Normalization handles accents, case, punctuation and spacing, with whole-token
longest matches. Aliases are reviewed canonical IDs; collisions remain candidate
lists. Examples include `redbull`, `mercedes amg`, city/circuit names and distinct
historical Lotus constructor identities. Common-word single-token names are
blocked in `config/entity-aliases.json` to avoid false matches. This means some
historical names need full names or additional reviewed aliases; fuzzy spelling
correction is not implemented.

## Classification and calibration protocol

Both classifiers apply the same versioned capability guard: explicit unsupported
F1 operations and non-F1 requests are refused; mixed supported/unsupported clauses
ask for clarification. Missing entities and empty graph evidence never determine
intent refusal. Guard patterns are finite and can miss unfamiliar wording.

Rules examine all patterns, clarify conflicts and distinguish podium history
from prediction. Prediction cues can subsume feature words; bare season-driver
participation patterns yield to a specific supported operation. Rules are a
baseline with known paraphrase gaps, not a guarantee of natural-language coverage.

MiniLM uses the pinned `all-MiniLM-L6-v2` revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, CPU, Safetensors,
`local_files_only=True`, `token=False`, and no remote code. The prepared model
cache is `.cache/huggingface/hub`; prototype vectors use `.cache/stage4` with keys
covering model settings/revision, prototype content, normalization and catalog/
alias index identity. Vectors must be finite, normalized and 384-dimensional.
Missing model cache produces an actionable component error and no download or
rules fallback. Corrupt prototype caches are re-encoded from the offline model.

Each label score is its maximum prototype cosine similarity. The margin is
between the best two distinct labels. Threshold equality is inclusive. The
development search tested 2,911 pairs (similarity 0.20–0.90 by 0.01, margin
0–0.20 by 0.005), maximizing correct decisions; ties prefer fewer wrong
acceptances, fewer unnecessary clarifications, smaller similarity then margin.
The measured thresholds are **similarity 0.70 and margin 0.01**. Embeddings scored
151/175 development decisions correctly (86.29%); rules scored 141/175 (80.57%).
Development includes 25 deliberate clarification diagnostics, and correct
abstention on those counts as correct development behavior.

Prototype, development and held-out inputs were already present when this
completion work began. No held-out outcomes were used for implementation or
calibration. Pre-comparison fixes came from component checks/code inspection.
Raw first-run results are retained; the held-out set selects deployment, as the
plan explicitly requires. It is not an independent post-selection test set.

## Dataset review and limits

There are 122 prototypes, 175 development items (15 per each of ten labels plus
25 clarification diagnostics), 60 held-out items (six per label), and 53 separate
entity/context cases. Exact normalized overlap checks passed across intent
splits and every reserved QA message. The 53-case entity suite uses oracle
intents to isolate entity/scope/context/binding behavior; it is not end-to-end QA.

The saved `overlap-review.json` flags nine cross-split lexical pairs at token
Jaccard >=0.6. Review found ordinary shared task phrasing: fastest/quickest pit
stop questions, maximum gains, podium participants, constructor points, pronoun
statistics, and a year-only development fragment resembling a reserved QA reply.
Some prototype/held-out pairs differ mainly by entities/year and become identical
after masking. Retained datasets therefore measure familiar wording plus entity
variation as well as paraphrases; they do not establish unseen-template
generalization. No flagged QA text was copied into new examples or used to tune
code here. This review checks overlap, not evidence of independent authorship.
All data are agent-authored; no human ratings or perfect generalization claims
are made. The 15-per-label development balance and clarification diagnostics
cover the ten routes and uncertainty, but are too small for population estimates.

## Frozen first-run comparison

| Metric | Rules | MiniLM embeddings |
| --- | ---: | ---: |
| Correct / 60 | 51 | 55 |
| Accuracy (abstentions count incorrect) | 85.00% | 91.67% |
| Clarifications / 60 | 6 (10%) | 3 (5%) |
| Unsupported acceptances / 6 out-of-scope items | 0 | 0 |
| Unnecessary clarifications / 60 definite-label items | 6 | 3 |
| Wrong decided labels / 60 | 3 | 2 |
| Component errors / 60 | 0 | 0 |

MiniLM wins on held-out accuracy, so the configured tie-breaks were not needed.
Raw predictions, ten-by-eleven confusion matrices, configuration hashes,
environment, timing and deployment rationale are in
`evaluation/results/stage4/heldout-v1/`. Calibration scores and all 2,911 search
rows are in `calibration-v1/`; rules development evidence is in
`rules-development-v1/`. Metrics replay exactly from the saved raw predictions.
Component errors count incorrect in accuracy and are reported separately from
the confusion matrix; no errors occurred in this comparison.

Two supported teammate questions are falsely refused by the shared betting
pattern, which matches ordinary words beginning with `bet`. This affects both
classifiers and is preserved in the frozen first run. The other MiniLM misses
are a constructor-points tie (zero margin), a gains question just below the
similarity threshold, and a prediction paraphrase below that threshold. Rules
also miss several paraphrases and confuse one gains question with a teammate
comparison. These observed weaknesses were not used to revise v1. Correcting
them for a new unbiased claim requires versioned rules/guard inputs and a fresh
held-out dataset; the current 60 questions are now selection/evaluation evidence.

The initial entity run passed 52/53; `entity-first.json` is retained. Before
classifier freezing, the missing-race-year clarification was fixed, along with
year-reply constraint preservation, follow-up extremum preservation and pit
duration extremum direction. The final entity suite passes all 53 cases;
additional unit tests cover these regressions separately.

Consolidated verification passed **196 tests and 60 subtests**, including the
real pinned offline encoder and existing unit/artifact regression suite. The
only warning is the installed Sentence Transformers API's dimension-method
deprecation; dependencies were not upgraded. All 44 reserved QA cases and
44 frozen query snapshots validate unchanged. Catalog verification and saved
deployment loading also passed; no graph data or M1 artifacts were changed.

## Reproduction

Run from the repository root with the existing Python 3.12 environment:

```powershell
.\.venv\Scripts\python.exe scripts/stage4.py validate
.\.venv\Scripts\python.exe scripts/stage4.py verify-encoder
.\.venv\Scripts\python.exe scripts/stage4.py catalog --source live --output .cache/stage4/new-live-catalog.json
.\.venv\Scripts\python.exe scripts/stage4.py entity-suite --output .cache/stage4/new-entity-check.json
.\.venv\Scripts\python.exe scripts/stage4.py replay --run evaluation/results/stage4/heldout-v1
.\.venv\Scripts\python.exe scripts/check_stage4.py --run-dir evaluation/results/stage4/checks-v2 --output .cache/stage4/verification-v2.json
```

Every output destination must be new. Original calibration used
`stage4.py calibrate --output evaluation/results/stage4/calibration-v1`, then
`stage4.py evaluate --output evaluation/results/stage4/heldout-v1`. Calibration
refuses an existing frozen configuration; comparison refuses changed frozen
hashes or an already selected deployment. For a new experiment, introduce new
versioned inputs/configuration and preserve v1; do not delete frozen evidence to
rerun it. `replay` recomputes metrics and selection from saved predictions without
model inference. Recorded timings include model load and are not cache-hit
inference benchmarks.

Use `--live` on the consolidated checker for a fresh graph check; its default
verifies the saved live capture against the source catalog. The checker records
actual subprocess results/log hashes and artifact hashes, regression results,
offline encoder behavior, frozen deployment loading, dataset validation,
entity cases and unchanged QA provenance. It never reruns held-out inference or
recalibrates automatically. Expensive M1 historical parity is not rerun because
shared preprocessing, prediction and dependencies were not changed.

## Remaining application work

Stage 5: Groq adapter, identical-evidence prompts, deterministic fallbacks,
token/latency accounting and model/prompt comparison runner. Verify approved
provider IDs/account eligibility before experiments; no provider calls occurred
in Stage 4.

Stage 6: session/reset and exactly-once clarification lifecycle, routing,
trace/subgraph display, prediction eligibility/defaults/validation, form review,
model selectors and JSONL logs. Preserve statistics, winner constraints and
extrema in the answer layer. A minimum gain or maximum pit duration request uses
the list template; if evidence is truncated, the answer layer must not claim a
global extremum from incomplete rows. Stage 4 does not establish UI/session or
full QA behavior. The numeric-prefill policy remains the recorded Stage 6 issue.

Stage 7: real full QA/model experiments, two human raters and a measured
improvement experiment. Stage 8: final report, runbook and demo.
