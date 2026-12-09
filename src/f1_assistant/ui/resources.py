"""Explicit runtime resource factories. Streamlit caches these per session."""

import hashlib

from neo4j import GraphDatabase

from f1_assistant.classification.deployment import load_understanding
from f1_assistant.classification.understanding import UnderstandingResult, Reason
from f1_assistant.config import load_settings
from f1_assistant.contracts import ResolvedEntities
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config
from f1_assistant.llm.groq_adapter import GroqAdapter
from f1_assistant.retrieval.adapter import GraphRetriever
from f1_assistant.retrieval.support import PredictionSupportRetriever


class UnavailableUnderstanding:
    def understand(self, message, **kwargs):
        return UnderstandingResult(status="component_error", reason=Reason.MODEL_UNAVAILABLE,
            decision=None, effective_intent=None, entities=ResolvedEntities(), masked_text=None,
            context_mode="fresh", pending_disposition="preserved")


def runtime_revision(root):
    path = root / 'config/intent-classifier-v3.json'
    if not path.exists():
        path = root / 'config/intent-classifier.json'
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_runtime(root):
    settings = load_settings(project_root=root)
    catalog = load_catalog_from_source_csv(settings.paths.data_dir)
    index = CatalogIndex(catalog, load_alias_config(root / "config/entity-aliases.json"))
    try:
        understanding = load_understanding(root, index)
    except (ValueError, OSError):
        understanding = UnavailableUnderstanding()
    driver = None
    database = None
    if settings.neo4j:
        config = settings.neo4j
        driver = GraphDatabase.driver(config.uri, auth=(config.username, config.password),
            connection_timeout=5, max_transaction_retry_time=0)
        database = config.database
    return dict(settings=settings, catalog=catalog, index=index, understanding=understanding,
        retriever=GraphRetriever(driver, database=database),
        support=PredictionSupportRetriever(driver, database=database),
        adapter=GroqAdapter.from_settings(settings.groq), driver=driver)


def load_prediction_resources(runtime, root):
    from f1_assistant.prediction.artifacts import load_inference_models
    from f1_assistant.prediction.metadata import load_metadata, check_provenance
    from f1_assistant.preprocessing.cache import load_or_build_feature_tables
    paths = runtime["settings"].paths
    tables = load_or_build_feature_tables(paths.data_dir, paths.cache_dir)
    models = load_inference_models(paths.model_bundle)
    metadata = load_metadata(root / "artifacts/m1_inference_metadata.json")
    check_provenance(metadata, tables.source_hashes, next(iter(models.values())).bundle_sha256,
                     data_dir=paths.data_dir)
    return dict(tables=tables, models=models, metadata=metadata, explainers={})
