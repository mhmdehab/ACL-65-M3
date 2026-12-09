"""Stage 4 commands: validation, catalog capture, encoder check, calibration, evaluation.

Calibration (development only) and held-out evaluation are separate commands.
Evaluation refuses to run unless every frozen artifact hash recorded at
calibration time still matches, and every output directory must be new.

    python scripts/stage4.py validate [--review-output PATH]
    python scripts/stage4.py catalog --source csv|live [--output PATH]
    python scripts/stage4.py verify-encoder
    python scripts/stage4.py rules-dev --output DIR
    python scripts/stage4.py calibrate --output DIR
    python scripts/stage4.py evaluate --output DIR
    python scripts/stage4.py replay --run DIR
    python scripts/stage4.py entity-suite --output PATH
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from f1_assistant.classification.capabilities import GUARD_VERSION, capability_guard  # noqa: E402
from f1_assistant.classification.embeddings import (  # noqa: E402
    EMBEDDING_CLASSIFIER_VERSION, EmbeddingClassifier, EmbeddingUnavailable, EncoderSettings,
    OfflineEncoder, PrototypeSet, Thresholds, decide,
)
from f1_assistant.classification.rules import RULES_VERSION, RuleClassifier  # noqa: E402
from f1_assistant.contracts import IntentLabel  # noqa: E402
from f1_assistant.entities.catalog import (  # noqa: E402
    CatalogUnavailable, catalog_to_json, load_catalog_from_graph, load_catalog_from_source_csv,
)
from f1_assistant.entities.index import CatalogIndex, load_alias_config, mask_message  # noqa: E402
from f1_assistant.entities.normalization import NORMALIZATION_VERSION  # noqa: E402
from f1_assistant.evaluation import intent as ev  # noqa: E402

DATA_DIR = ROOT / "Milestone 1/data"
ALIASES = ROOT / "config/entity-aliases.json"
PROTOTYPES = ROOT / "config/intent-examples-v2.json"
ENCODER = ROOT / "config/embedding-model.json"
CLASSIFIER_CONFIG = ROOT / "config/intent-classifier.json"
DEV = ROOT / "evaluation/datasets/intent-development-v1.json"
HELDOUT = ROOT / "evaluation/datasets/intent-heldout-v1.json"
QA = ROOT / "evaluation/datasets/qa-integration-v1.json"
ENTITY_SUITE = ROOT / "evaluation/datasets/entity-component-v2.json"
HF_CACHE = ROOT / ".cache/huggingface/hub"
PROTO_CACHE = ROOT / ".cache/stage4"

FROZEN_FILES = [
    "src/f1_assistant/contracts.py", "src/f1_assistant/retrieval/templates.py",
    "src/f1_assistant/evaluation/entity_suite.py", "src/f1_assistant/evaluation/qa_gold.py",
    "evaluation/datasets/entity-component-v2.json",
    "src/f1_assistant/classification/deployment.py",
    "src/f1_assistant/classification/capabilities.py", "src/f1_assistant/classification/rules.py",
    "src/f1_assistant/classification/embeddings.py", "src/f1_assistant/classification/understanding.py",
    "src/f1_assistant/entities/normalization.py", "src/f1_assistant/entities/index.py",
    "src/f1_assistant/entities/analysis.py", "src/f1_assistant/entities/temporal.py",
    "src/f1_assistant/entities/catalog.py", "src/f1_assistant/entities/resolver.py",
    "src/f1_assistant/entities/parameters.py", "src/f1_assistant/evaluation/intent.py",
    "config/entity-aliases.json", "config/intent-examples-v2.json", "config/embedding-model.json",
    "evaluation/datasets/intent-development-v1.json", "evaluation/datasets/intent-heldout-v1.json",
    "scripts/stage4.py",
]


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def build_index():
    catalog = load_catalog_from_source_csv(DATA_DIR)
    return CatalogIndex(catalog, load_alias_config(ALIASES))


def frozen_hashes():
    return {name: ev.sha256_file(ROOT / name) for name in FROZEN_FILES}


def embedding_classifier(index, thresholds=None):
    settings = EncoderSettings.from_file(ENCODER)
    return EmbeddingClassifier(encoder=OfflineEncoder(settings, HF_CACHE), prototypes=PrototypeSet.load(PROTOTYPES),
                               index=index, thresholds=thresholds, cache_dir=PROTO_CACHE)


def ensure_new_dir(path: Path):
    if path.exists():
        raise SystemExit(f"{path} already exists; choose a new run directory (frozen results are never overwritten)")


# ------------------------------------------------------------------ commands
def cmd_validate(args):
    dev, heldout, protos = load_json(DEV), load_json(HELDOUT), load_json(PROTOTYPES)
    dev_counts = ev.validate_development(dev)
    ho_counts = ev.validate_heldout(heldout)
    proto_texts = [t for examples in protos["examples"].values() for t in examples]
    overlap = ev.check_split_overlap(prototypes=proto_texts, development=[i["text"] for i in dev["items"]],
                                     heldout=[i["text"] for i in heldout["items"]], qa_dataset=load_json(QA))
    index = build_index()  # validates every alias target against the catalog
    qa_texts = [t["message"] for c in load_json(QA)["cases"] for t in c["turns"]]
    review = ev.lexical_similarity_review({
        "prototypes": proto_texts, "development": [i["text"] for i in dev["items"]],
        "heldout": [i["text"] for i in heldout["items"]], "qa_reserved": qa_texts})
    summary = {"development_counts": dict(dev_counts), "heldout_counts": dict(ho_counts),
               "prototype_counts": {k: len(v) for k, v in protos["examples"].items()},
               "overlap": overlap, "alias_version": index.aliases.version,
               "catalog_counts": dict(index.catalog.provenance.counts),
               "lexical_review_pairs_ge_0.6": len(review)}
    print(json.dumps(summary, indent=2))
    if args.review_output:
        ev.write_new_json(args.review_output, {
            "created_utc": ev.utc_now(), "summary": summary, "lexical_pairs": review,
            "method": "Exact normalized overlap is rejected automatically. Token Jaccard >= 0.6 pairs across "
                      "splits are listed for manual semantic review; the review decision is recorded in docs/stage4.md."})
        print("Wrote", args.review_output)


def cmd_catalog(args):
    if args.source == "csv":
        catalog = load_catalog_from_source_csv(DATA_DIR)
    else:
        from neo4j import GraphDatabase
        from f1_assistant.config import load_settings
        settings = load_settings(project_root=ROOT).neo4j
        if settings is None:
            raise SystemExit("BLOCKED: Neo4j is not configured on this machine (no credentials found). "
                             "No live catalog check was performed.")
        try:
            with GraphDatabase.driver(settings.uri, auth=(settings.username, settings.password),
                                      connection_timeout=10) as driver:
                catalog = load_catalog_from_graph(driver, database=settings.database)
        except CatalogUnavailable as error:
            raise SystemExit(f"BLOCKED: live catalog unavailable ({error}). This is an outage, not missing data.")
        csv_catalog = load_catalog_from_source_csv(DATA_DIR)
        same = catalog.provenance.content_sha256 == csv_catalog.provenance.content_sha256
        print(json.dumps({"live_counts": dict(catalog.provenance.counts),
                          "live_content_sha256": catalog.provenance.content_sha256,
                          "csv_content_sha256": csv_catalog.provenance.content_sha256,
                          "live_equals_csv_snapshot": same}, indent=2))
        if not same:
            raise SystemExit("Live graph catalog differs from the offline evaluation snapshot")
    print(json.dumps({"source": catalog.provenance.source, "counts": dict(catalog.provenance.counts),
                      "content_sha256": catalog.provenance.content_sha256,
                      "seasons": [catalog.seasons[0], catalog.seasons[-1]]}, indent=2))
    if args.output:
        ev.write_new_json(args.output, catalog_to_json(catalog))
        print("Wrote", args.output)


def cmd_verify_encoder(args):
    import numpy as np
    settings = EncoderSettings.from_file(ENCODER)
    encoder = OfflineEncoder(settings, HF_CACHE)
    try:
        vectors = encoder.encode(["How many points did Hamilton score?", "What is the weather?"])
    except EmbeddingUnavailable as error:
        print(json.dumps({"status": "unavailable", "error": str(error)}))
        raise SystemExit(2)
    print(json.dumps({"status": "ok", "shape": list(vectors.shape), "finite": bool(np.isfinite(vectors).all()),
                      "norms": [round(float(n), 6) for n in np.linalg.norm(vectors, axis=1)],
                      "revision": settings.revision}))


def _run(classifier, index, items, gold_key):
    predictions = []
    for item in items:
        masked = mask_message(index, item["text"])
        try:
            decision, error = classifier.classify(masked), None
        except EmbeddingUnavailable as exc:
            decision, error = None, str(exc)
        predictions.append(ev.prediction_record(item["id"], item["text"], item[gold_key], masked, decision, error))
    return predictions


def cmd_rules_dev(args):
    out = Path(args.output)
    ensure_new_dir(out)
    index = build_index()
    dev = load_json(DEV)
    preds = _run(RuleClassifier(), index, dev["items"], "gold")
    metrics = ev.compute_metrics(preds)
    ev.write_new_json(out / "rules-development-predictions.json", {"created_utc": ev.utc_now(),
                      "classifier": RuleClassifier.version, "predictions": preds})
    ev.write_new_json(out / "rules-development-metrics.json", {"metric_definitions": ev.METRIC_DEFINITIONS,
                      "metrics": metrics, "note": "Development diagnostics only; gold 'clarification' counted "
                      "correct when the classifier abstains."})
    print(json.dumps({k: metrics[k] for k in ("n", "correct", "accuracy", "clarification_rate",
                                              "wrong_acceptances", "unnecessary_clarifications")}, indent=2))


def cmd_calibrate(args):
    out = Path(args.output).resolve()
    ensure_new_dir(out)
    if CLASSIFIER_CONFIG.exists():
        raise SystemExit("config/intent-classifier.json already exists; thresholds are frozen. Use a new version.")
    index = build_index()
    dev = load_json(DEV)
    clf = embedding_classifier(index)
    started = time.perf_counter()
    try:
        masked = [mask_message(index, item["text"]) for item in dev["items"]]
        scores = clf.scores(masked)
    except EmbeddingUnavailable as error:
        raise SystemExit(f"BLOCKED: {error}")
    scored = []
    for item, m, s in zip(dev["items"], masked, scores):
        verdict = capability_guard(m)
        reason = None if verdict.reason is None else f"{verdict.reason}:{','.join(verdict.categories)}"
        scored.append({"id": item["id"], "text": item["text"], "masked_text": m, "gold": item["gold"],
                       "scores": {str(k): v for k, v in s.items()},
                       "guard_status": verdict.status, "guard_reason": reason})
    sims, margins = ev.threshold_grid()
    best, rows = ev.search_thresholds(scored, decide, sims, margins)
    thresholds = Thresholds(min_similarity=best["min_similarity"], min_margin=best["min_margin"])
    preds = []
    for item in scored:
        d = decide({IntentLabel(k): v for k, v in item["scores"].items()}, thresholds,
                   guard_status=item["guard_status"], guard_reason=item["guard_reason"],
                   classifier_version=clf.version)
        preds.append(ev.prediction_record(item["id"], item["text"], item["gold"], item["masked_text"], d, None))
    dev_metrics = ev.compute_metrics(preds)
    calibration = {
        "created_utc": ev.utc_now(), "split": "development", "dataset_id": dev["dataset_id"],
        "objective": "maximize development decision accuracy; ties -> fewer wrong acceptances -> fewer "
                     "unnecessary clarifications -> smaller min_similarity -> smaller min_margin",
        "grid": {"min_similarity": [sims[0], sims[-1], 0.01], "min_margin": [margins[0], margins[-1], 0.005]},
        "selected": best, "equality_semantics": "decided iff top >= min_similarity and margin >= min_margin",
        "prototype_cache_key": clf.cache_key, "prototype_cache_hit": clf.cache_hit,
        "calibration_wall_seconds_including_model_load_and_search": round(time.perf_counter() - started, 3),
        "environment": ev.environment_record(), "catalog": index.catalog.provenance.content_sha256,
    }
    ev.write_new_json(out / "calibration.json", calibration)
    ev.write_new_json(out / "threshold-search.json", {"rows": rows})
    ev.write_new_json(out / "development-scores.json", {"items": scored})
    ev.write_new_json(out / "embeddings-development-predictions.json", {"predictions": preds})
    ev.write_new_json(out / "embeddings-development-metrics.json", {"metrics": dev_metrics})
    settings = EncoderSettings.from_file(ENCODER)
    frozen = {
        "embedding": {"model_id": settings.model_id, "revision": settings.revision,
                      "min_similarity": thresholds.min_similarity, "min_margin": thresholds.min_margin,
                      "equality": "inclusive: decided iff top >= min_similarity and margin >= min_margin",
                      "prototypes": "config/intent-examples-v2.json",
                      "classifier_version": EMBEDDING_CLASSIFIER_VERSION},
        "rules_version": RULES_VERSION, "guard_version": GUARD_VERSION,
        "normalization_version": NORMALIZATION_VERSION,
        "catalog": {"source": index.catalog.provenance.source,
                    "content_sha256": index.catalog.provenance.content_sha256},
        "index_identity": index.identity,
        "calibration_run": str((out / "calibration.json").relative_to(ROOT)).replace("\\", "/"),
        "artifact_sha256": frozen_hashes(),
    }
    config = {"version": "intent-classifier-v1", "frozen": frozen,
              "frozen_sha256": ev.sha256_text(json.dumps(frozen, sort_keys=True)), "deployment": None}
    ev.write_new_json(CLASSIFIER_CONFIG, config)
    print(json.dumps({"selected_thresholds": best, "dev_metrics": {k: dev_metrics[k] for k in (
        "n", "correct", "accuracy", "clarification_rate", "wrong_acceptances")}}, indent=2))


def _verify_frozen(config):
    frozen = config["frozen"]
    if ev.sha256_text(json.dumps(frozen, sort_keys=True)) != config["frozen_sha256"]:
        raise SystemExit("Frozen configuration section was edited after calibration")
    changed = [name for name, digest in frozen["artifact_sha256"].items() if ev.sha256_file(ROOT / name) != digest]
    if changed:
        raise SystemExit(f"Frozen artifacts changed since calibration: {changed}. Re-calibrate as a new version.")


def cmd_evaluate(args):
    out = Path(args.output).resolve()
    ensure_new_dir(out)
    config = load_json(CLASSIFIER_CONFIG)
    _verify_frozen(config)
    if config.get("deployment") is not None:
        raise SystemExit("A deployment decision already exists for this frozen version; create a new version.")
    index = build_index()
    if index.identity != config["frozen"]["index_identity"]:
        raise SystemExit("Catalog/alias index identity differs from calibration")
    emb = config["frozen"]["embedding"]
    heldout = load_json(HELDOUT)
    started = ev.utc_now()
    rules_preds = _run(RuleClassifier(), index, heldout["items"], "gold_label")
    t0 = time.perf_counter()
    emb_clf = embedding_classifier(index, Thresholds(emb["min_similarity"], emb["min_margin"]))
    emb_preds = _run(emb_clf, index, heldout["items"], "gold_label")
    emb_seconds = time.perf_counter() - t0
    results = {"rules": ev.compute_metrics(rules_preds), "embeddings": ev.compute_metrics(emb_preds)}
    deployment = ev.select_deployment(results)
    provenance = {"started_utc": started, "finished_utc": ev.utc_now(), "dataset_id": heldout["dataset_id"],
                  "frozen_sha256": config["frozen_sha256"], "artifact_sha256": config["frozen"]["artifact_sha256"],
                  "catalog": config["frozen"]["catalog"], "model_revision": emb["revision"],
                  "thresholds": {"min_similarity": emb["min_similarity"], "min_margin": emb["min_margin"]},
                  "environment": ev.environment_record(),
                  "embedding_wall_seconds_including_model_load": round(emb_seconds, 3),
                  "prototype_cache_hit": emb_clf.cache_hit,
                  "first_run": True, "note": "Raw first-run results. Held-out results select deployment "
                  "(plan section 5); they were not used to tune thresholds, rules, aliases or prototypes."}
    ev.write_new_json(out / "rules-predictions.json", {"predictions": rules_preds})
    ev.write_new_json(out / "embeddings-predictions.json", {"predictions": emb_preds})
    ev.write_new_json(out / "metrics.json", {"metric_definitions": ev.METRIC_DEFINITIONS, "results": results})
    ev.write_new_json(out / "deployment.json", {**deployment, "provenance": provenance})
    ev.write_new_json(out / "provenance.json", provenance)
    config["deployment"] = {"selected_classifier": deployment["selected"], "decided_by": deployment["decided_by"],
                            "evidence": str((out / "deployment.json").relative_to(ROOT)).replace("\\", "/"),
                            "decided_utc": ev.utc_now()}
    CLASSIFIER_CONFIG.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    summary = {name: {k: m[k] for k in ("correct", "accuracy", "clarification_rate", "unsupported_acceptances",
                                         "unnecessary_clarifications", "wrong_acceptances", "component_errors")}
               for name, m in results.items()}
    print(json.dumps({"summary": summary, "deployment": deployment["selected"],
                      "decided_by": deployment["decided_by"]}, indent=2))


def cmd_replay(args):
    run = Path(args.run)
    saved = load_json(run / "metrics.json")["results"]
    for name in ("rules", "embeddings"):
        preds = load_json(run / f"{name}-predictions.json")["predictions"]
        if ev.compute_metrics(preds) != saved[name]:
            raise SystemExit(f"Replayed {name} metrics differ from the saved metrics")
    deployment = load_json(run / "deployment.json")
    if ev.select_deployment(saved)["selected"] != deployment["selected"]:
        raise SystemExit("Replayed deployment decision differs")
    print(f"Replayed metrics and deployment for {run} from saved predictions: identical.")


def cmd_regression(args):
    """Measure the current version on known v1 questions without relabeling history."""
    out = Path(args.output).resolve()
    ensure_new_dir(out)
    config = load_json(CLASSIFIER_CONFIG)
    _verify_frozen(config)
    index = build_index()
    emb = config["frozen"]["embedding"]
    classifiers = {"rules": RuleClassifier(), "embeddings": embedding_classifier(
        index, Thresholds(emb["min_similarity"], emb["min_margin"]))}
    heldout = load_json(HELDOUT)
    results = {}
    for name, classifier in classifiers.items():
        predictions = _run(classifier, index, heldout["items"], "gold_label")
        results[name] = ev.compute_metrics(predictions)
        ev.write_new_json(out / f"{name}-predictions.json", {"predictions": predictions})
    ev.write_new_json(out / "metrics.json", {"results": results,
        "note": "Regression on previously seen v1 questions with the constructor label migrated. Not an independent held-out evaluation of v2.",
        "frozen_sha256": config["frozen_sha256"]})
    print(json.dumps({name: {k: metrics[k] for k in ("correct", "n", "accuracy", "component_errors")}
                      for name, metrics in results.items()}, indent=2))


def cmd_entity_suite(args):
    from f1_assistant.evaluation.entity_suite import run_entity_suite
    index = build_index()
    suite = load_json(ENTITY_SUITE)
    report = run_entity_suite(suite, index, RuleClassifier())
    report["provenance"] = {"created_utc": ev.utc_now(), "suite_sha256": ev.sha256_file(ENTITY_SUITE),
                            "catalog": index.catalog.provenance.content_sha256,
                            "note": "Component suite (entities/scopes/context/binding) with an oracle intent; "
                                    "not end-to-end QA accuracy."}
    ev.write_new_json(args.output, report)
    print(json.dumps({k: report[k] for k in ("total", "passed", "failed")}, indent=2))
    for case in report["cases"]:
        if not case["passed"]:
            print("FAIL", case["id"], case["mismatch"])
    if report["failed"]:
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate"); p.add_argument("--review-output"); p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("catalog"); p.add_argument("--source", choices=["csv", "live"], required=True)
    p.add_argument("--output"); p.set_defaults(fn=cmd_catalog)
    p = sub.add_parser("verify-encoder"); p.set_defaults(fn=cmd_verify_encoder)
    p = sub.add_parser("rules-dev"); p.add_argument("--output", required=True); p.set_defaults(fn=cmd_rules_dev)
    p = sub.add_parser("calibrate"); p.add_argument("--output", required=True); p.set_defaults(fn=cmd_calibrate)
    p = sub.add_parser("evaluate"); p.add_argument("--output", required=True); p.set_defaults(fn=cmd_evaluate)
    p = sub.add_parser("replay"); p.add_argument("--run", required=True); p.set_defaults(fn=cmd_replay)
    p = sub.add_parser("regression"); p.add_argument("--output", required=True); p.set_defaults(fn=cmd_regression)
    p = sub.add_parser("entity-suite"); p.add_argument("--output", required=True); p.set_defaults(fn=cmd_entity_suite)
    args = parser.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
