# Tests

- `unit/`: pure logic such as feature construction, input validation, classification decisions, entity resolution, session transitions, and fallback formatting.
- `integration/`: saved-model and feature parity, SHAP additivity, component integration, and read-only Neo4j retrieval.
- `ui/`: Streamlit application behavior, navigation, provenance display, and per-user state isolation.

Contract and configuration unit tests and two read-only saved-artifact integration tests are implemented. Integration checks cover the artifact schema and synthetic inference outputs measured before dependency setup. Configuration tests use temporary files with synthetic credentials and never connect to services. The UI directory remains a placeholder. Ordinary tests must not call live LLM providers; credentialed provider evaluation belongs in the evaluation workflow. Database integration tests must never rebuild or mutate the supplied graph.

Tests are unittest-compatible and run together with `python -m pytest -q` in the locked environment. Pytest discovery and the source import path are configured in `pyproject.toml`. The comprehensive Stage 1 entrypoint is `python scripts/check_stage1.py --embedding`; see [setup and verification](../docs/stage1.md). This also checks dependency consistency, imports, offline embeddings, synthetic plots/UI, and model-library compatibility. It does not implement or evaluate later-stage application behavior.
