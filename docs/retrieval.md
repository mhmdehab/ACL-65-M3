# Graph retrieval templates and adapter

The eight graph intents are implemented in `retrieval/templates.py` and
`retrieval/adapter.py`. The full Stage 3 implementation is now complete, including supporting-fact
helpers and versioned QA cases/gold snapshots. See [Stage 3](stage3.md) for
current status; the sections below record each completed checklist step.

## Calling retrieval

Supply a caller-owned Neo4j driver to `GraphRetriever(driver, database=...)`,
then call `retrieve(template_id, **parameters)`. Use the existing configuration
loader with an explicit project root to construct the driver. Close it at the
application boundary. Imports never connect or load credentials.

Canonical integer IDs are required. Entity-name/alias resolution belongs to
Stage 4. `season` specifies a single season. `start_year` and `end_year` must
both be supplied for an inclusive range, or both omitted for recorded career
coverage (a single year uses equal bounds). Optional constructor/driver filters
are supported where specified in the plan. `extreme_only=True` selects every
tied greatest gain or shortest recorded pit duration; the default returns
ordered matching records.

Queries execute in managed READ transactions with a 30-second transaction
 timeout. READ routing is complemented by the fixed, read-only allowlist;
callers cannot pass arbitrary Cypher. Use a read-only database account where
available. The optional database name is honored without hardcoding one.

The executed query is captured verbatim in RetrievalResult. Its fixed wrapper
counts matching output rows and observations before returning at most 100 rows.
It collects output groups server-side, so memory use depends on the matched
historical dataset; only bounded results cross the client boundary. Tied
extrema are preserved within the ceiling, with truncation disclosed. Counts
refer to entries/races for aggregate queries and matching records for lists.

Race podium includes actual retrieved paths normalized into EvidenceGraph:
unique nodes, directed edges and JSON-safe properties, including ISO dates.
Other queries return no invented graph. Coverage dates are populated for race
podiums; other templates explicitly report coverage dates unavailable rather
than infer observed dates from requested years. Requested time scope and all
canonical filter parameters remain attached.

Observed zero counts are successful results. Empty matches return no_data and
zero observations. Missing configuration or database/connection errors return
database_error with unknown observations and no evidence. Raw exceptions are
not copied to shared records. Invalid caller inputs raise before connecting;
normalization/programming errors are not silently converted into no-data.

## Measured verification

On 6 December 2026:

- 29 live cases matched independent calculations from the source M1 CSVs,
  including all eight templates and a no-data case for each.
- Checks include valid zero, ranges, repeated historical result records, tied
  gains, raw grid 0, absent pit data, units, driver filters, and real truncation.
- Every case was repeated with identical rows/subgraph. Node and relationship
  counts were unchanged (this is not a complete property-level graph hash).
- 50 focused retrieval/contract tests and 33 contract subtests passed.
- Actual podium graph records serialize successfully through the shared JSON
  boundary; driver failure behavior is verified with deterministic doubles.

Run the focused checks:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/unit/test_retrieval_templates.py tests/unit/test_retrieval_adapter.py tests/unit/test_contracts.py
.\.venv\Scripts\python.exe scripts/check_retrieval_live.py
```

The live script is explicitly invoked, reads existing credentials without
printing them, never writes the graph, and saves sanitized measurement metadata
to `docs/retrieval-verification.json`. CSV comparisons verify retrieval
implementation; they do not replace the planned query-generated QA gold set.

## Prediction supporting facts (step 3 complete)

`PredictionSupportRetriever` in `retrieval/support.py` provides a separate
`retrieve_support(template_id, **parameters)` entrypoint. These two internal
helpers do not add public intent labels. It uses the existing read-only adapter
and its distinct success/no_data/database_error states.

- `driver_circuit_record`: requires `driver_id`, `circuit_id`, `cutoff_date`.
  Returns recorded races, races with finish data, wins, podium races, best and
  mean finish. Each driver/race contributes once, using the best positionOrder
  when historical duplicate/shared-drive records exist.
- `constructor_reliability`: requires `constructor_id`, `cutoff_date`. Returns
  result-entry count, entries with/missing status, classified finishes, and
  classified-finish rate. A classified finish means exactly `Finished` or a
  status starting with `+`. The denominator is entries with recorded status;
  no known statuses yields a null rate. Historical shared-drive result entries
  remain separate, explicitly disclosed in the evidence notes.

Both use all available graph history **strictly before** the required Python
`date`. Strings, datetimes, missing dates and invalid IDs are rejected before
connecting. No recent-race or season window is implied. Actual observed minimum
and maximum history dates are included in the retrieval scope. These summaries
are explanation support, not replacements for M1 mechanical-failure features.
Neither helper retrieves the scored event's observed outcome.

For hypothetical scenarios without reliable identity/date metadata, callers
omit the relevant helper. A database failure returns no evidence and must not
prevent the eventual UI from displaying valid local prediction/SHAP results.
That UI integration remains a later stage.

Verification on 6 December 2026: 29 supporting-fact live cases matched independent
CSV calculations, including event-day/next-day boundaries, early/empty history,
unknown IDs and historical duplicates. Repeated results were stable and graph
node/relationship counts unchanged. The existing 29 live graph-query checks also
passed. Focused retrieval/support/contract tests: 63 passed plus 33 subtests.
Mocked adapter tests cover unknown-status and zero-rate representation; the
live source data comparisons are separate from those synthetic states.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/unit/test_prediction_support.py tests/unit/test_retrieval_adapter.py tests/unit/test_retrieval_templates.py tests/unit/test_contracts.py
.\.venv\Scripts\python.exe scripts/check_prediction_support.py
```

Measurement metadata is in `docs/prediction-support-verification.json`.
The Stage 3 QA cases and query-generated gold snapshots are now complete; see
[the evaluation guide](../evaluation/README.md).

## Broader retrieval verification (step 4 complete)

On 6 December 2026 the live public-query suite expanded from 29 to **45 cases**.
It verifies real tied minimum pit durations in three races, the 1964 historical
teammate duplicate-result case in both driver orders, constructor/year filters,
career versus year/range scopes, observed zero constructor points, and
normal/filtered extrema. Podium checks now assert actual Result-to-Driver,
Result-to-Race and Result-to-Constructor edge directions, endpoint labels,
result-node counts, and the requested race identity. CSV parity, repeatability,
row totals, truncation and unchanged graph counts continue to pass.

The source dataset has no nonpositive pit durations. To cover that gap without
modifying the database, `scripts/check_retrieval_edge_cases.py` feeds synthetic
maps through read-only `UNWIND` bindings in place of MATCH inputs. The production
WHERE clauses, reductions, sorting and result adapter remain in use. These
checks validate reduction behavior; real graph traversal is verified separately
by the CSV/live suite. They are not held-out QA examples or gold snapshots.

**13 synthetic Cypher cases passed**, covering:

- Null/zero/negative pit durations, valid tied minima, and all-invalid no data.
- 99, 100 and 101 tied records: exact totals and the 100-row display ceiling.
- Grid 0, missing/invalid positions, and tied greatest gains.
- Duplicate teammate results, equal best finishes, constructor separation and
  exclusion of an out-of-range season.
- Finished/+ status classification, mixed missing status, entirely unknown
  reliability, and an observed zero reliability rate.
- Circuit duplicate collapse, missing finish statistics, same-day exclusion,
  and invariance to changes in same-day/future finishes.

The **29 live support cases** and **63 focused tests plus 33 subtests** also pass.
No production query changes were needed. Verification uses no graph writes.
Node/relationship counts are checked before/after live cases; this remains a
count check rather than a full property-level mutation audit.

```powershell
.\.venv\Scripts\python.exe scripts/check_retrieval_live.py
.\.venv\Scripts\python.exe scripts/check_prediction_support.py
.\.venv\Scripts\python.exe scripts/check_retrieval_edge_cases.py
```

Evidence: `docs/retrieval-verification.json`,
`docs/prediction-support-verification.json`, and
`docs/retrieval-edge-cases.json`. The synthetic report identifies its test mode
and hashes the production query used for each case.

Checklist **step 5** is also complete: 44 QA cases and query-generated gold
facts are documented in [the evaluation guide](../evaluation/README.md).
Next is plan **Stage 4** (entity resolution and classification).
