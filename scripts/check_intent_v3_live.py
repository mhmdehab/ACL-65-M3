"""Verify new family routing, grounded answers and frozen empty-result diagnostic."""
import argparse
import json
from pathlib import Path

from neo4j import GraphDatabase
from f1_assistant.config import load_settings
from f1_assistant.classification.deployment import load_understanding
from f1_assistant.entities.catalog import load_catalog_from_graph
from f1_assistant.entities.index import CatalogIndex, load_alias_config
from f1_assistant.llm.evidence import qa_snapshot
from f1_assistant.llm.fallbacks import qa_answer
from f1_assistant.retrieval.adapter import GraphRetriever

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new evidence path")
    settings = load_settings().neo4j
    checks = []
    with GraphDatabase.driver(settings.uri, auth=(settings.username, settings.password)) as driver:
        index = CatalogIndex(load_catalog_from_graph(driver, database=settings.database), load_alias_config(ROOT/"config/entity-aliases.json"))
        engine = load_understanding(ROOT, index)
        retriever = GraphRetriever(driver, database=settings.database)
        # Fixed smoke probes, not added to training or the frozen benchmark.
        probes = [("course-example", "How many wins did Lewis Hamilton have at Silverstone before 2020?", "success"),
                  ("season-podiums", "Lando Norris podiums in 2024", "success"),
                  ("season-entries", "Lando Norris race entries in 2024", "success")]
        frozen = json.loads((ROOT/"evaluation/datasets/intent-heldout-v3.json").read_text(encoding="utf-8"))
        for diagnostic in frozen["diagnostics"]:
            if diagnostic.get("live_expected"):
                probes.append((diagnostic["id"], diagnostic["text"], diagnostic["live_expected"]))
        for name, question, expected in probes:
            response = engine.understand(question)
            retrieval, answer = None, None
            if response.status == "ready":
                retrieval = retriever.retrieve(response.template_id, **response.parameters)
                answer = qa_answer(qa_snapshot(question, response.entities, response.semantics, retrieval))
            passed = bool(retrieval and retrieval.status == expected)
            if name == "course-example":
                passed &= bool(retrieval and retrieval.rows[0]["Wins"] == 6 and "6 wins" in answer)
            checks.append(dict(id=name, text=question, passed=bool(passed), understanding=response.status,
                intent=str(response.effective_intent), template_id=response.template_id, parameters=response.parameters,
                retrieval_status=retrieval.status if retrieval else None,
                rows=list(retrieval.rows) if retrieval else [], answer=answer))
    report = dict(passed=sum(c["passed"] for c in checks), total=len(checks), access="read-only", cases=checks)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["passed"] == report["total"] else 1)


if __name__ == "__main__":
    main()
