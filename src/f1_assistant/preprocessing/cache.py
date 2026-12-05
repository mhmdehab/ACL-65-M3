"""Derived-feature cache under the ignored cache directory (parquet + JSON, no pickle).

The cache key combines the feature-builder version and the SHA-256 of every
source CSV, so any source or builder change forces a rebuild. Source files are
never modified. A cached load returns only the modeling and outcome tables.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

from f1_assistant.preprocessing.features import (
    FEATURE_BUILDER_VERSION, FeatureTables, build_feature_tables,
)
from f1_assistant.preprocessing.sources import hash_source_files, load_source_tables


def cache_key(source_hashes: dict[str, str]) -> str:
    payload = json.dumps({"builder": FEATURE_BUILDER_VERSION, "sources": source_hashes},
                         sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()[:24]


def load_or_build_feature_tables(data_dir: str | Path, cache_dir: str | Path | None) -> FeatureTables:
    """Return feature tables, reusing a matching cache entry when one exists."""
    data_dir = Path(data_dir)
    if cache_dir is None:
        return build_feature_tables(load_source_tables(data_dir))
    hashes = hash_source_files(data_dir)
    entry = Path(cache_dir) / "m1_features" / cache_key(hashes)
    manifest_path = entry / "manifest.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("source_hashes") == hashes and manifest.get("builder") == FEATURE_BUILDER_VERSION:
            return FeatureTables(
                modeling=pd.read_parquet(entry / "modeling.parquet"),
                outcomes=pd.read_parquet(entry / "outcomes.parquet"),
                population=None, source_hashes=hashes)
    tables = build_feature_tables(load_source_tables(data_dir))
    entry.mkdir(parents=True, exist_ok=True)
    tables.modeling.to_parquet(entry / "modeling.parquet", index=False)
    tables.outcomes.to_parquet(entry / "outcomes.parquet", index=False)
    manifest_path.write_text(json.dumps(
        {"builder": FEATURE_BUILDER_VERSION, "source_hashes": hashes}, sort_keys=True, indent=2),
        encoding="utf-8")
    return tables
