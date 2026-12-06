# Stage 3: graph retrieval complete

Completed 6 December 2026. The five-task retrieval checklist is complete:

1. Existing Neo4j connectivity was confirmed and exercised by live checks.
2. Eight allowlisted read-only templates and a normalized retrieval adapter.
3. Two internal prediction helpers with strictly pre-cutoff history.
4. Broader scope/edge-case verification against real data and synthetic rows.
5. Versioned QA cases with query-generated, frozen gold evidence.

See [retrieval implementation and checks](retrieval.md) and
[QA dataset/capture instructions](../evaluation/README.md).

## Evidence

- 45 public retrieval cases match independent source CSV calculations.
- 29 prediction-support cases match source CSV calculations and exclusive dates.
- 13 read-only synthetic Cypher cases cover absent/invalid values, ties,
  duplicate reduction, truncation boundaries and temporal leakage.
- 44 QA cases: 32 core questions (four per graph intent) plus 12 edge cases.
  Their 49 turns have 44 query-generated snapshots and five intentionally
  unexecuted clarification/refusal turns without graph evidence.
- All 44 query snapshot hashes matched across two independent live captures;
  offline artifact and code/source provenance verification passes.
- Focused retrieval, support, contracts and QA tests: 80 passed, 33 subtests.

Measured reports: `retrieval-verification.json`,
`prediction-support-verification.json`, `retrieval-edge-cases.json`, and
`stage3-verification.json`. Frozen QA evidence is in
`evaluation/results/qa-gold-v1.json`.

## Remaining application work

Stage 3 completion does not mean end-to-end QA acceptance has passed. Entity
catalogs/aliases and classifiers are Stage 4; prompts/LLMs are Stage 5; actual
session transitions, resuming a clarification exactly once, UI and logging are
Stage 6. The QA conversation fixtures specify expected behavior for those
components but have not executed it. Provider evaluation, human ratings and
improvement experiments remain later work. No runnable Streamlit app exists.

Next is **plan Stage 4: input understanding**. Preserve the reserved QA messages
when preparing distinct classifier examples/development inputs and the separate
60-question held-out intent set. Measure embedding thresholds; do not invent
classifier thresholds, accuracy or human ratings.
