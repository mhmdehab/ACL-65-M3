# Evaluation assets

Keep executable evaluation logic in `src/f1_assistant/evaluation/`.

- `datasets/`: versioned classifier examples/development inputs, separately held-out intent questions, QA cases with initial session state, and prediction cases. Track their roles explicitly to prevent overlap with held-out questions.
- `results/`: query-derived gold evidence, frozen model responses, prompt/configuration versions, token usage, metrics, and before/after improvement results. Include input and evidence hashes for reproducibility.
- `human_ratings/`: rubric, blank rating sheets, and original scores from two human raters. Never fabricate ratings.

These directories are intentionally empty until the corresponding implementation stages. Do not store credentials or ordinary application logs here. Application logs belong in the ignored root `logs/` directory.
