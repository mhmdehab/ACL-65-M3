# Stage 5 grounded generation

**Stage 5 is complete for its planned scope as of 7 December 2026.** The generation layer accepts one resolved graph request or one scored prediction. The three-model Groq smoke run succeeded on 6 December 2026. V3 verification passes 225 tests and 60 subtests, generates 372 synthetic comparison cells (36 skipped), replays all 372 from cache, and validates the 240-row blank rating template. Earlier verification and live smoke evidence remain unchanged. [V3 verification](stage5-verification-v3.json)

## Open review items

### Stage 5 — isolate malformed Groq replies (Member 3, complete)

A simulated HTTP 200 with body `{"choices": {}}` previously reached `reply.choices[0]` in `GroqAdapter.generate` and raised `KeyError`. Regression tests reproduced the loss of either chat column before the fix. The adapter now validates the choices shape before indexing it.

- [x] Validate that the SDK returned a nonempty list of choices before accessing index zero in `src/f1_assistant/llm/groq_adapter.py`. Invalid shapes use the existing `malformed_response` branch, preserve validated usage, and return the factual fallback with exactly `API connection error`, without exposing the provider body.
- [x] Add real-SDK regressions using `httpx.MockTransport` in `tests/unit/test_stage5.py`. Empty/nonempty objects, an empty list, null and a string are tested in both column orders. All ten cases verify both calls ran, the failed column contains the exact fallback and sanitized error, usage is retained, and the successful column retains its answer.

### Stage 6 — persist deterministic turn outcomes (Member 4)

`GenerationOutput` can return `prompt_too_large` or `component_error`. Stage 6 now persists both using the version-2 application record described below. The frozen base record remains unchanged for deployment-hash compatibility. See [Stage 6 verification](stage6-verification.json).

- [x] Add both status values to the `TurnLog.status` type and validator through the version-2 subclass in `src/f1_assistant/session/records.py`. Persist the original status and exact displayed `deterministic_answer`, with null `llm_results`. This additive extension preserves the original `contracts.py` hash checked by the frozen classifier.
- [x] For `prompt_too_large`, preserve completed retrieval or scored prediction and its evidence reference. For input-understanding `component_error`, retain available decision information with retrieval and prediction null.
- [x] Exercise both outcomes through the Stage 6 writer and JSONL reload, including overflow after scoring with all three models. Verify idempotent records and schema-1 record reload.

## Application interface

Import `answer_question` and `explain_prediction` from `f1_assistant.llm.generation`. Create the adapter explicitly with `GroqAdapter.from_settings(load_settings().groq)`.

```python
decision = understanding.understand(message, context=context, pending=pending)
retrieval = None
if decision.status == "ready":
    retrieval = retriever.retrieve(decision.template_id, **decision.parameters)
output = answer_question(message, decision, retrieval, [left_model, right_model],
                         adapter=adapter, style="zero_shot")

# After the user reviews the form and the saved pipeline scores and explains it
prediction_output = explain_prediction(scored_result, metadata, selected_llm,
                                       adapter=adapter, style="few_shot",
                                       support=support_results, constructor_id=constructor_id,
                                       circuit_id=circuit_id)
```

Stage 6 renders `output.deterministic_answer` for clarification, refusal, prediction handoff, empty data, component failure and database failure. For generated or API-fallback turns it renders each `output.llm_results` entry independently, including its exact `error_message` when present. `output.calls` carries per-attempt diagnostics. Save the shared snapshot and original retrieval alongside the prompt and result records. Session ownership, procedure for consuming a clarification, Streamlit and turn-log persistence belong to Stage 6.

The snapshot stores canonical JSON strings. Its SHA-256 covers the current evidence and trace. The model receives the question, requested fields, entities, parameters, rows and scope. The trace retains the query and actual graph for display. Winner-only requests, ties, observed zeroes and incomplete extrema have explicit fallback behavior. A 32,768-byte cap applies to the entire serialized message list including demonstrations. Oversized requests return `prompt_too_large` and the factual answer. Stage 6 can display that answer and record the over-budget reason.

Prediction context contains all 23 ordered feature values and their provenance, probability, threshold, predicted class, SHAP base, model-specific global findings and up to five contributions of each sign. Ties retain feature order. The trace preserves the full local explanation. The builder checks the model bundle, background, method and threshold. Supporting facts must match the selected identities and cutoff. Successful support needs a coverage end strictly before the race. A failed support query contributes its status. The observed finish is a separate display record.

## Provider behavior

The user confirmed the free tier. Account preflight found all three exact IDs and the six-call smoke used both prompt styles on one frozen item. Groq's published table lists these IDs at 30 requests/minute, 1,000 requests/day, 8,000 tokens/minute and 200,000 tokens/day. Account limits can differ. [Supported models](https://console.groq.com/docs/models) · [Groq limits](https://console.groq.com/docs/rate-limits) · [API reference](https://console.groq.com/docs/api-reference)

| Setting | Measured run configuration |
| --- | --- |
| Models | `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b` |
| Prompt | `grounded-v1`, system persona/task and role-separated JSON context |
| Sampling and budget | Temperature 0, maximum 1,024 completion tokens, provider-default reasoning controls, no tools requested |
| Timeout and retries | 30-second SDK timeout, SDK retries disabled, up to three application attempts |
| Backoff | The adapter uses 1 and 2 seconds by default and accepts `Retry-After` as seconds or an HTTP date. It waits up to 8 seconds per retry. |
| Timing | Monotonic wall time around each call, measured sleep time, and total elapsed generation time including retries. Missing credentials have no inference latency. |
| Usage | Provider prompt, completion, total and optional reasoning counts. Reasoning counts are part of completions. Missing measurements remain null. |

Invalid JSON or an invalid `choices` shape from the SDK gives the affected column its factual fallback and the public message `API connection error`. Validated usage is retained and the other column can still return its successful answer.

If a rate limit exhausts retries or a transient failure requests a longer wait, the comparison runner saves the attempted cell and a cooldown deadline in the same SQLite transaction. It pauses the entire run because the limit may apply to the account. The CLI prints the remaining seconds and exits with status 2. Resume the same file with `--resume` after that delay. An early resume checks the stored deadline before issuing a request. Completed responses remain available for replay during the cooldown.

The smoke results include the six actual answers, prompts, settings, identifiers, attempts and usage. The question requested Alonso's 2012 points and wins. All six reported 278 points and 3 wins. One answer also claimed that no filtering was applied despite the driver and season filters. This is a concrete item for faithfulness review. One shared question gives insufficient coverage to rank models. [Original smoke run](../evaluation/results/stage5/smoke-v1.sqlite)

## Comparison data and commands

The frozen dataset contains 49 QA turns from validated query gold, four benchmark-only model refusals, and 15 scored prediction forms. Each saved M1 model has two predicted podiums and three predicted non-podiums. The first capture recorded a Neo4j outage. The live retest produced 27 populated support results and three confirmed empty histories, one per model for Hülkenberg at the 2022 Saudi Arabian Grand Prix. All 30 results matched the source CSVs under the strict pre-race cutoff. All 15 feature rows, predictions and full local SHAP explanations matched the first capture. Use v2 for comparisons with live graph evidence. [Generation v2](../evaluation/datasets/generation-v2.json) · [Live verification](stage5-neo4j-retest.json) · [Original capture](../evaluation/datasets/generation-v1.json)

From the repository root, use the existing Windows Python environment. The following commands operate offline.

```powershell
.\.venv\Scripts\python.exe scripts/stage5.py validate
.\.venv\Scripts\python.exe scripts/stage5.py replay evaluation/results/stage5/smoke-v1.sqlite
.\.venv\Scripts\python.exe scripts/stage5.py plan-run evaluation/datasets/generation-v2.json .cache/new-comparison.sqlite
.\.venv\Scripts\python.exe scripts/stage5.py ratings .cache/new-comparison.sqlite .cache/new-ratings.csv
.\.venv\Scripts\python.exe scripts/check_stage5.py --output .cache/new-stage5-verification.json
```

Explicit service commands follow. `prepare` uses local M1 models and CSVs. Its optional graph flag fetches pre-race facts. `smoke` runs six live model/style cells. `run` executes the full experiment and consumes provider quota.

```powershell
.\.venv\Scripts\python.exe scripts/stage5.py preflight
.\.venv\Scripts\python.exe scripts/stage5.py prepare .cache/new-generation.json --with-graph-support
.\.venv\Scripts\python.exe scripts/stage5.py smoke .cache/new-smoke.sqlite
.\.venv\Scripts\python.exe scripts/stage5.py run evaluation/datasets/generation-v2.json .cache/new-comparison.sqlite --resume
```

Use a fresh destination for a new dataset or run. The SQLite manifest freezes input and code hashes, model IDs, styles and runtime versions. Cells record the exact messages and settings. Each completed call commits independently. Resume validates configuration and response checksums, reuses successes, and appends new attempts after failures. A cache hit records no new latency or tokens. Replay reads historical runs offline, including runs produced by earlier code revisions.

## Evaluation and human review

The full layout has 408 cells. Clarification, application refusal and empty evidence skip 36 cells. The other 372 are eligible for live generation. The verification command exercised all 372 with synthetic transport and then replayed the run. Stage 7 owns the full real comparison, human ratings and before/after experiment. Intent classification, entity resolution and query execution are outside this generation-only benchmark.

The 40-case qualitative selection covers four cases per intent and gives 240 model/style responses. The v2 sheet has pending answers and blank ratings. The verifier compares every CSV field with a fresh export from the planned v2 run. Export again from the completed live run to distribute its answers. Each rater supplies a 1–5 fluency score and a 0/1 causal-language flag. The aggregator checks the prompt hash and evidence identifier before accepting a review and reports the per-rater means, paired mean, missing counts and flag disagreements. [V2 rating template](../evaluation/human_ratings/stage5-template-v2.csv)

```powershell
.\.venv\Scripts\python.exe scripts/stage5.py ratings .cache/new-comparison.sqlite .cache/fluency.csv
.\.venv\Scripts\python.exe scripts/stage5.py errors .cache/new-comparison.sqlite .cache/error-review.csv
.\.venv\Scripts\python.exe scripts/stage5.py summarize-reviews .cache/new-comparison.sqlite .cache/fluency.csv --type ratings
.\.venv\Scripts\python.exe scripts/stage5.py summarize-reviews .cache/new-comparison.sqlite .cache/error-review.csv --type errors
```

For semantic review, open the identified case's context and the exact response. Enter 1 or 0 for correctness of all requested facts, presence of unsupported additions, correct refusal, or correct named local features and directions, as applicable. Record row misreading or hallucination with the concrete claim in the notes. The denominator for each quality metric is generated responses with that assessment, grouped by task/model/style. Missing assessments and excluded responses are reported separately. Replay reports mean input/output tokens and latency for successful and failed calls separately, with each measurement's sample count and missing count. Historical successful calls enter those means once.

The examples were independently authored using fictional demonstration cards. The Azure tally and Elm/Reed tie demonstrate how to report a recorded zero and a numerical tie. The other demonstrations use invented feature effects and an unsupported sponsor question. The verification report records nearest reserved items after entity/year masking alongside the exact overlap check. The graph gold and Stage 4 artifacts retain their original contents. Stage 5 reproduces the capture's original source hashes in memory using the recorded line-ending variants. The earlier raw-byte verifier remains checkout-sensitive.
