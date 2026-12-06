# QA evaluation fixtures and gold facts

Executable logic lives in `src/f1_assistant/evaluation/qa_gold.py`.

- `datasets/qa-integration-v1.json`: 44 reserved QA cases, with four direct
  questions per graph intent plus 12 edge/conversation cases. Each has an
  explicit starting state, messages and expected routing/parameters. The state
  fixture is declarative; Stage 6 must adapt it to the implemented session model.
- `results/qa-gold-v1.json`: 44 query-generated evidence snapshots across 49
  turns. Four clarification turns and one refusal turn have null evidence.
  No classifier, entity resolver, session transitions, LLM outputs or human
  ratings have been evaluated or fabricated.
- `human_ratings/`: remains empty until rating preparation. Ratings must be
  supplied by human raters.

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
sets do not exist yet, so no completed disjointness claim is made.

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
