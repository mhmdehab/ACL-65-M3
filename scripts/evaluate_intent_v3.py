"""Compare both classifiers on old and new frozen sets, with every error listed.

--runtime-root supports a source/config snapshot for the real pre-change baseline.
No thresholds, prototypes, rules or labels are changed by this script.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output path; results are immutable")
    runtime = args.runtime_root.resolve()
    sys.path.insert(0, str(runtime / "src"))
    from f1_assistant.classification.capabilities import capability_guard
    from f1_assistant.classification.embeddings import (EmbeddingClassifier, EncoderSettings, OfflineEncoder,
                                                       PrototypeSet, Thresholds, decide)
    from f1_assistant.classification.rules import RuleClassifier
    from f1_assistant.classification.understanding import InputUnderstanding
    from f1_assistant.entities.catalog import load_catalog_from_source_csv
    from f1_assistant.entities.index import CatalogIndex, load_alias_config, mask_message
    from f1_assistant.evaluation.intent import compute_metrics
    index = CatalogIndex(load_catalog_from_source_csv(ROOT / "Milestone 1/data"),
                         load_alias_config(runtime / "config/entity-aliases.json"))
    config_path = runtime / "config/intent-classifier-v3.json"
    if not config_path.exists():
        config_path = runtime / "config/intent-classifier.json"
    config = json.loads(config_path.read_text(encoding="utf-8"))
    emb = config["frozen"]["embedding"]
    encoder = OfflineEncoder(EncoderSettings.from_file(runtime / "config/embedding-model.json"), ROOT/".cache/huggingface/hub")
    thresholds = Thresholds(emb["min_similarity"], emb["min_margin"])
    classifier = EmbeddingClassifier(encoder=encoder, prototypes=PrototypeSet.load(runtime/emb["prototypes"]),
                                    index=index, thresholds=thresholds, cache_dir=ROOT/".cache/intent-v3-eval")
    rules = RuleClassifier()
    def record(item, decision, masked):
        # Legacy label migration is a view only; old dataset bytes are preserved.
        gold = item["gold_label"].replace("constructor_season_points", "constructor_performance")
        output = str(decision.label) if decision.status == "decided" else "clarification"
        return dict(id=item["id"], text=item["text"], subquestion=item.get("subquestion"), gold=gold,
                    output=output, correct=gold==output, reason=decision.reason, masked_text=masked,
                    scores={str(s.label):s.score for s in decision.scores}, margin=decision.margin)
    results = {}
    for name in ("intent-heldout-v1", "intent-heldout-v3"):
        data = json.loads((ROOT/f"evaluation/datasets/{name}.json").read_text(encoding="utf-8"))
        items = data["items"]
        masked = [mask_message(index, i["text"]) for i in items]
        raw_normalized = [" ".join(index.find(i["text"])[0]) for i in items]
        records = {"rules":[], "embeddings_deployed_hybrid":[], "embeddings_pure_masked":[], "embeddings_pure_unmasked":[]}
        # Pure unmasked experiment re-encodes training without entity masking.
        from f1_assistant.classification.embeddings import embedding_text, label_scores
        import numpy as np
        unmasked_protos = encoder.encode([" ".join(index.find(t)[0]) for t in classifier.prototypes.texts])
        unmasked_queries = encoder.encode(raw_normalized)
        unmasked_scores = [label_scores(row, classifier.prototypes.labels) for row in unmasked_queries @ unmasked_protos.T]
        scores = classifier.scores(masked)
        original_scores = classifier.scores
        score_cache = dict(zip(masked, scores))
        classifier.scores = lambda texts: [score_cache[t] if t in score_cache else original_scores([t])[0] for t in texts]
        for item, text, sc, usc in zip(items, masked, scores, unmasked_scores):
            verdict = capability_guard(text)
            reason = None if verdict.reason is None else f"{verdict.reason}:{','.join(verdict.categories)}"
            records["rules"].append(record(item, rules.classify(text), text))
            records["embeddings_deployed_hybrid"].append(record(item, classifier.classify(text), text))
            records["embeddings_pure_masked"].append(record(item, decide(sc, thresholds, guard_status=verdict.status, guard_reason=reason), text))
            records["embeddings_pure_unmasked"].append(record(item, decide(usc, thresholds, guard_status=verdict.status, guard_reason=reason), raw_normalized[items.index(item)]))
        classifier.scores = original_scores
        results[name] = {k:dict(metrics=compute_metrics(v), predictions=v,
                                   misclassifications=[i for i in v if not i["correct"]]) for k,v in records.items()}
        print(name, {k:round(v["metrics"]["accuracy"],4) for k,v in results[name].items()}, flush=True)
    data = json.loads((ROOT/"evaluation/datasets/intent-heldout-v3.json").read_text(encoding="utf-8"))
    diagnostics = {}
    for name, model in (("rules", rules), ("embeddings_deployed_hybrid", classifier)):
        engine = InputUnderstanding(index, model)
        rows = []
        for item in data["diagnostics"]:
            context, pending = None, None
            if item.get("previous"):
                first = engine.understand(item["previous"])
                context, pending = first.proposed_context, first.clarification
            response = engine.understand(item["text"], context=context, pending=pending)
            params = response.parameters
            passed = response.status == item["expected_status"]
            if item.get("expected_parameters"):
                passed &= params == item["expected_parameters"]
            if item["gold_label"] != "clarification":
                passed &= str(response.effective_intent) == item["gold_label"]
            rows.append(dict(id=item["id"], text=item["text"], previous=item.get("previous"), passed=bool(passed),
                expected=item, actual_status=response.status, effective_intent=str(response.effective_intent),
                parameters=params, template_id=response.template_id, reason=str(response.reason)))
        diagnostics[name] = dict(passed=sum(r["passed"] for r in rows), total=len(rows), cases=rows)
    source_hashes = {str(p.relative_to(runtime)):hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted((runtime/"src/f1_assistant/classification").glob("*.py"))}
    report = dict(runtime_root=str(runtime), prototype_file=emb["prototypes"], thresholds=emb,
        index_identity=index.identity, source_sha256=source_hashes, results=results, diagnostics=diagnostics,
        interpretation="Accuracy includes abstentions as errors. Core measures label only; missing entities are separate diagnostics. Old labels are unchanged on disk and migrated in memory. The old benchmark includes now-obsolete out_of_scope labels; raw old-set scores are compatibility, not clean capability accuracy. Deployed embeddings include pre-existing subject-aware operation rules; pure experiments report cosine plus guard alone. No tuning on either test set.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


if __name__ == "__main__":
    main()
