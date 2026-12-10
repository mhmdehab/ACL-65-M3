# Faithfulness prompt experiment status

The `grounded-v2` prompt adds concise-answer and evidence-grounding instructions. It distinguishes driver entries from races, probability thresholds from SHAP log-odds, and supporting graph facts from scored model inputs. It discourages unsupported background facts, speculative feature explanations and probability reconstruction from partial contribution lists.

## Frozen experimental controls

The baseline contains 58 fully paired cases: 43 QA cases, four model-refusal cases and 11 prediction forms. The revised experiment plans the same three models under zero-shot and few-shot prompting, giving 348 responses. All evidence, questions, examples and generation settings match the baseline. Only the system instructions and prompt version changed. The automatic faithfulness scorer is unchanged.

- Plan: `evaluation/results/stage5/faithfulness-v2-plan.json`
- Original prompt source: `evaluation/results/stage5/faithfulness-v2-baseline-prompts.txt`
- Control verification: `evaluation/results/stage5/faithfulness-v2-verification.json`
- Frozen inputs: `evaluation/datasets/faithfulness-prompt-v2.json`
- Resumable results: `evaluation/results/stage5/faithfulness-prompt-v2.sqlite`

## Completed results

All **348 revised responses** are complete: 116 per model, with 58 responses for each model/style. Resuming with the newly configured credential reused all 95 saved successful responses and generated the remaining 253. Temporary and output-size failures were retried without changing prompts, evidence or generation settings. Every case is fully paired; no case was excluded from the final comparison.

| Model | Style | Before | After | Change (pp) |
| --- | --- | ---: | ---: | ---: |
| openai/gpt-oss-20b | zero_shot | 48/58 | 49/58 | +1.72 |
| openai/gpt-oss-20b | few_shot | 46/58 | 51/58 | +8.62 |
| openai/gpt-oss-120b | zero_shot | 49/58 | 48/58 | -1.72 |
| openai/gpt-oss-120b | few_shot | 46/58 | 48/58 | +3.45 |
| qwen/qwen3.8-27b | zero_shot | 54/58 | 54/58 | +0.00 |
| qwen/qwen3.8-27b | few_shot | 58/58 | 58/58 | +0.00 |

Overall automatic faithfulness increased from 301/348 (86.49%) to 308/348 (88.51%), or 2.01 percentage points. Eleven responses changed from fail to pass and four from pass to fail. GPT-OSS 120B zero-shot regressed; both Qwen configurations were unchanged. All 40 remaining automatic faithfulness failures were prediction explanations.

The final audits retain the automatic QA correctness scores: 42/43 for GPT-OSS 20B zero-shot, 41/43 for GPT-OSS 120B few-shot, and 43/43 otherwise. The first two inspected coverage flags are valid wording variants; a third answer actually omitted gold constructor names. Refusal remains 4/4 in each group. Fidelity is 11/11 following three documented assistant reviews of lexical feature-name flags. No faithfulness score was overridden.

- Final raw audit: `evaluation/results/stage5/faithfulness-prompt-v2-audit-raw.json`
- Final reviewed audit: `evaluation/results/stage5/faithfulness-prompt-v2-audit.json`
- Paired comparison: `evaluation/results/stage5/faithfulness-prompt-v2-comparison.json`
- Fidelity-only adjudications: `evaluation/results/stage5/faithfulness-v2-adjudications.json`
- Targeted semantic review: `evaluation/results/stage5/faithfulness-v2-semantic-review-final.json`
- Completion verification: `evaluation/results/stage5/faithfulness-v2-completion.json`

The standalone report now contains the before-and-after experiment, including regressions, coverage-check limitations and remaining prediction errors. The earlier interim audit and eight-case interim comparison are preserved as historical checkpoints and are not the final results.

## Validation

The 31 existing Stage 5 tests pass. Two additional mocked-runner tests pass: model-specific cooldowns allow other models to continue, completed answers are reused on resume, and oversized requests are recorded without repeated calls on resume. The tests make no live API calls.

## Reproduction and saved results

The following command resumes the saved run. Because all cells are complete, it verifies the frozen configuration and reuses successful cells without new model calls.

```powershell
.\.venv\Scripts\python.exe -B scripts/run_faithfulness_experiment.py evaluation/datasets/faithfulness-prompt-v2.json evaluation/results/stage5/faithfulness-prompt-v2.sqlite
```

The final audit and comparison already exist. To recompute them, use new output filenames rather than overwriting these frozen results:

```powershell
.\.venv\Scripts\python.exe -B scripts/evaluate_report_llm.py evaluation/datasets/faithfulness-prompt-v2.json evaluation/results/stage5/faithfulness-prompt-v2.sqlite evaluation/results/stage5/faithfulness-prompt-v2-replay-audit.json --reviews evaluation/results/stage5/faithfulness-v2-adjudications.json
.\.venv\Scripts\python.exe -B scripts/compare_faithfulness.py evaluation/results/stage5/report-llm-v1-audit.json evaluation/results/stage5/faithfulness-prompt-v2-replay-audit.json evaluation/results/stage5/faithfulness-prompt-v2-replay-comparison.json
```

Review the semantic examples separately from the unchanged numerical/name audit. Preserve regressions as well as fixes, and do not transfer baseline human ratings to revised answers.
