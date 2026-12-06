# Evaluation inputs and frozen evidence

## Stage 5 generation comparison

`datasets/generation-v2.json` freezes 68 items including 15 scored prediction forms with pre-race graph support. `results/stage5/smoke-v1.sqlite` contains six real Groq responses on one QA case. `human_ratings/stage5-template-v2.csv` links 240 planned responses to their v2 evidence and prompts. Export the sheet again from the completed live run to give the two human raters the actual answers. [Stage 5 evaluation guide](../docs/stage5.md)

## Stage 4 intent and entity evaluation

Stage 4 is complete; see [results and limitations](../docs/stage4.md) and
[verification](../docs/stage4-verification.json). MiniLM embeddings were selected:
55/60 held-out correct (91.67%), versus rules 51/60 (85%). Calibrated minimum
similarity is 0.70 and margin is 0.01. The shared guard has two false refusals on
supported teammate questions; the first-run errors remain in the saved evidence.

- `../config/intent-examples-v1.json`: 122 prototypes, separate from evaluation.
- `datasets/intent-development-v1.json`: 175 items, 15 per label and 25 deliberate
  clarification diagnostics; only this split selects thresholds.
- `datasets/intent-heldout-v1.json`: 60 items, six per label, used once by both
  frozen classifiers to compare/select deployment. Do not tune on its errors.
- `datasets/entity-component-v1.json`: 53 oracle-intent component cases for
  entities, scope, ambiguity, follow-ups, pending replies and parameter binding.
- `results/stage4/calibration-v1/`: raw development scores/predictions, all 2,911
  threshold pairs, selected thresholds and measured development metrics.
- `results/stage4/heldout-v1/`: raw predictions, confusion matrices, metrics,
  provenance and deployment rationale. `../config/intent-classifier.json` freezes
  the code/input hashes and deployment configuration.
- `results/stage4/catalog-live.json`: live catalog with provenance, matching the
  offline source catalog. `overlap-review.json` records exact overlap checks and
  nine lexical pairs reviewed in the Stage 4 documentation.
- `results/stage4/checks-v1/`: final command logs and 53/53 passing entity cases.
  `entity-first.json` preserves the initial 52/53 diagnostic run before fixes.

Exact normalized split/QA overlap is absent, but several questions share phrasing
or differ mainly by entities/year. Agent-authored data and masked-template
similarity limit generalization claims. Held-out selection is not an independent
post-selection accuracy estimate. Abstentions count incorrect on all held-out
items; component errors are separate and remain in accuracy denominators.

```powershell
.\.venv\Scripts\python.exe scripts/stage4.py validate
.\.venv\Scripts\python.exe scripts/stage4.py replay --run evaluation/results/stage4/heldout-v1
.\.venv\Scripts\python.exe scripts/stage4.py verify-encoder
.\.venv\Scripts\python.exe scripts/stage4.py entity-suite --output .cache/stage4/new-entity-check.json
.\.venv\Scripts\python.exe scripts/check_stage4.py --run-dir evaluation/results/stage4/checks-v2 --output .cache/stage4/verification-v2.json
```

Run commands from the repository root. All output destinations must be new.
Calibration and held-out execution are separate `stage4.py calibrate` and
`stage4.py evaluate` commands; v1 refuses recalibration/reevaluation once
frozen/deployed. Version new experiments instead of overwriting results. Replay
recomputes metrics offline from saved predictions. No LLM comparisons, human
ratings or end-to-end application QA were run here.

## Reserved QA fixtures and gold facts

Executable logic lives in `src/f1_assistant/evaluation/qa_gold.py`.

- `datasets/qa-integration-v1.json`: 44 reserved QA cases, with four direct
  questions per graph intent plus 12 edge/conversation cases. Each has an
  explicit starting state, messages and expected routing/parameters. The state
  fixture is declarative; Stage 6 must adapt it to the implemented session model.
- `results/qa-gold-v1.json`: 44 query-generated evidence snapshots across 49
  turns. Four clarification turns and one refusal turn have null evidence.
  These gold snapshots do not evaluate classifier/entity behavior, session
  transitions, LLM outputs or human ratings. Stage 4's separate datasets above
  evaluate input-understanding components only.
- `human_ratings/` holds the blank Stage 5 rating template. Human raters supply the scores.

The edge cases cover ambiguous surnames/races/driver slots, missing driver,
clarification resumption, year/driver/pronoun follow-ups, intent change, career
scope reset, refusal preserving a pending request, absent pit data and observed
zero points. Candidate IDs and query parameters were checked against the source
catalog; expected facts come only from executed templates.

Treat every message in this dataset as reserved evaluation content. Do not copy
it into classifier prototypes, development examples or few-shot prompts. This
is the QA set, not the separate required 60-question classifier test set.
`check_example_overlap` rejects exact normalized overlaps; Stage 4/5 must call it
for their actual examples and review semantic overlap as well. Those example
sets now exist for Stage 4: exact overlap validation passes and semantic
similarities are documented in docs/stage4.md. Stage 5 checks its fictional
worked examples against the reserved QA turns and held-out intent items.

## Capture and reuse

```powershell
# Offline integrity/provenance verification; no credentials or graph needed:
.\.venv\Scripts\python.exe scripts/capture_qa_gold.py --check evaluation/results/qa-gold-v1.json

# A later evaluation must use a NEW destination and freeze that run's evidence:
.\.venv\Scripts\python.exe scripts/capture_qa_gold.py --output evaluation/results/qa-gold-v2.json
```

Capture uses canonical expected query parameters, bypassing the future natural
language routing pipeline. It aborts without writing gold on any unexpected
retrieval status (including database failures). Existing output files cannot be
overwritten. Do not edit frozen snapshots; make a new version when the dataset,
queries or graph change. The graph node/edge counts are checked before/after;
this is not a full graph property fingerprint.

Each snapshot stores the executed query, parameters, named rows, status, scope
and optional actual podium graph. Random retrieval IDs are excluded from its
SHA-256 content hash. The capture stores the dataset content hash, UTC capture
time, code/source file hashes and graph counts. `--check` verifies these without
executing the graph. A rebuilt graph may have different element IDs even if its
facts are identical; capture a new version rather than editing old graph IDs.

For model comparisons, reuse the SAME snapshot and prompt version for all
models/styles for an item. A snapshot is a context/evidence input, not a model
answer or a successful end-to-end QA test. Skip live generation for no-data,
clarification and refused turns. Later benchmark runners must score actual
routing/session behavior separately and compare generated answers against the
requested facts within each stored snapshot, honoring scope and truncation.

On 6 December 2026, all 44 snapshot hashes matched across two independent live
captures. The frozen artifact passes offline validation. Seventeen QA artifact
tests cover coverage, malformed fixtures, altered evidence, missing/duplicate
entries, outage rejection, skipped behavioral turns, reserved-text overlap and
exclusive output creation. No provider calls were made.
