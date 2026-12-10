"""Explicitly activate v3 inputs and integrity hashes after implementation checks.

Does not change thresholds or choose the classifier from test accuracy.
"""
import hashlib
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def artifact_sha256(path):
    content = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(content).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-reason")
    args = parser.parse_args()
    from f1_assistant.entities.catalog import load_catalog_from_source_csv
    from f1_assistant.entities.index import CatalogIndex, load_alias_config
    path = ROOT / "config/intent-classifier-v3.json"
    source = path if path.exists() else ROOT / "config/intent-classifier.json"
    config = json.loads(source.read_text(encoding="utf-8"))
    if config["version"] == "intent-classifier-v3" and not args.refresh_reason:
        raise SystemExit("Already activated. Version or explicitly log any later runtime correction before re-freezing.")
    if args.refresh_reason:
        config.setdefault("implementation_refreshes", []).append(dict(reason=args.refresh_reason,
            previous_frozen_sha256=config["frozen_sha256"]))
    config["version"] = "intent-classifier-v3"
    frozen = config["frozen"]
    frozen["embedding"].update(prototypes="config/intent-examples-v3.json", classifier_version="embeddings-v3")
    frozen.update(rules_version="rules-v3", guard_version="capability-guard-v3")
    frozen["threshold_provenance"] = "Inherited v1 development thresholds 0.70/0.01. No v3 heldout calibration or model selection."
    names = list(frozen["artifact_sha256"]) + ["config/intent-examples-v3.json", "config/intent-catalog-v3.json",
        "src/f1_assistant/classification/scope_policy_v3.py", "src/f1_assistant/classification/operations_v3.py",
        "src/f1_assistant/classification/prompt_v3.py",
        "src/f1_assistant/retrieval/extended_templates.py", "src/f1_assistant/entities/operation_profiles.py",
        "src/f1_assistant/llm/extended_fallbacks.py", "src/f1_assistant/llm/evidence.py"]
    frozen["artifact_sha256"] = {name: artifact_sha256(name) for name in names}
    index = CatalogIndex(load_catalog_from_source_csv(ROOT/"Milestone 1/data"), load_alias_config(ROOT/"config/entity-aliases.json"))
    frozen["index_identity"] = index.identity
    config["frozen_sha256"] = hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()
    config["deployment"].update(decided_by="retain existing embeddings deployment before measuring frozen v3 test set",
        note="Embedding similarity retains statistical rules and explicit implemented-operation routing. Pure cosine experiments are reported separately.")
    config["runtime_patch"] = dict(id="intent-v3-templates", description="All 17 previously missing templates implemented with operation-specific entity resolution and grounded answers.",
        limitations="Strict six-new-family conflict remains; official standings and unrecorded qualifying/pit data remain unavailable.")
    path.write_text(json.dumps(config, indent=2)+"\n", encoding="utf-8")
    print("Activated v3; embeddings and thresholds retained without test-set selection")


if __name__ == "__main__":
    main()
