"""Explicit preparation, provider preflight, benchmark execution and offline replay."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from f1_assistant.config import load_settings
from f1_assistant.contracts import LLMModelId
from f1_assistant.evaluation.generation_cases import graph_cases, prediction_cases
from f1_assistant.evaluation.llm import export_reviews, metrics, read_cases, review_metrics, run_matrix, write_cases
from f1_assistant.llm.groq_adapter import GroqAdapter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("validate", help="Verify frozen QA evidence and prompt example overlap offline")
    sub.add_parser("preflight", help="List approved IDs visible to the configured Groq account")
    prepare = sub.add_parser("prepare", help="Freeze generation inputs and completed prediction forms")
    prepare.add_argument("output", type=Path)
    prepare.add_argument("--with-graph-support", action="store_true", help="Query strict pre-race Neo4j support")
    prepare.add_argument("--capture", type=Path, help="Verified gold capture for the QA generation inputs")
    layout = sub.add_parser("plan-run", help="Initialize all cells for a new run offline")
    layout.add_argument("dataset", type=Path)
    layout.add_argument("run_file", type=Path)
    for name in ("smoke", "run"):
        call = sub.add_parser(name, help="Make real Groq requests using the supplied frozen dataset")
        if name == "run":
            call.add_argument("dataset", type=Path)
        call.add_argument("run_file", type=Path)
        call.add_argument("--resume", action="store_true")
    replay = sub.add_parser("replay", help="Recompute accounting from an existing run offline")
    replay.add_argument("run_file", type=Path)
    for name in ("ratings", "errors"):
        sheet = sub.add_parser(name)
        sheet.add_argument("run_file", type=Path)
        sheet.add_argument("output", type=Path)
    review = sub.add_parser("summarize-reviews", help="Aggregate manually completed reviews offline")
    review.add_argument("run_file", type=Path)
    review.add_argument("sheet", type=Path)
    review.add_argument("--type", choices=("ratings", "errors"), required=True)
    args = parser.parse_args()
    if args.action == "validate":
        cases = graph_cases(ROOT)
        print(f"Validated {len(cases)} QA turns and benchmark refusal items, source hashes and example text.")
        return 0
    if args.action == "prepare":
        if args.output.exists():
            parser.error("Choose a new output path to preserve frozen input")
        with ExitStack() as stack:
            support = None
            if args.with_graph_support:
                from neo4j import GraphDatabase
                from f1_assistant.retrieval.support import PredictionSupportRetriever
                settings = load_settings(project_root=ROOT).neo4j
                if settings is None:
                    parser.error("Neo4j is unconfigured")
                driver = stack.enter_context(GraphDatabase.driver(settings.uri, auth=(settings.username, settings.password),
                    connection_timeout=5, max_transaction_retry_time=0))
                support = PredictionSupportRetriever(driver, database=settings.database)
            cases = graph_cases(ROOT, capture_path=args.capture) + prediction_cases(ROOT, support)
            write_cases(args.output, cases, support_mode="requested" if support else "omitted_offline")
        print(f"Prepared {len(cases)} items, including {sum(c.qualitative for c in cases)} qualitative cases.")
        return 0
    if args.action == "replay":
        print(json.dumps(metrics(args.run_file), indent=2))
        return 0
    if args.action == "plan-run":
        print(json.dumps(run_matrix(args.run_file, read_cases(args.dataset), None, prepare_only=True)))
        return 0
    if args.action in ("ratings", "errors"):
        export_reviews(args.run_file, args.output, qualitative=args.action == "ratings")
        return 0
    if args.action == "summarize-reviews":
        print(json.dumps(review_metrics(args.run_file, args.sheet, qualitative=args.type=="ratings"), indent=2))
        return 0
    adapter = GroqAdapter.from_settings(load_settings(project_root=ROOT).groq)
    if adapter.client is None:
        print("Groq account check blocked: GROQ_API_KEY is not configured.")
        return 2
    with adapter.client:
        if args.action == "preflight":
            from groq import APIError
            try:
                available = {m.id for m in adapter.client.models.list().data}
            except APIError:
                print("API connection error")
                return 2
            visible = {m.value: m.value in available for m in LLMModelId}
            print(json.dumps(visible, indent=2))
            print("Check the account plan and organization limits in the Groq console before live experiments.")
            return 0 if all(visible.values()) else 2
        if args.action == "smoke":
            cases = [next(c for c in graph_cases(ROOT) if not c.skip and c.intent == "driver_season_summary")]
        else:
            cases = read_cases(args.dataset)
        counts = run_matrix(args.run_file, cases, adapter, resume=args.resume,
                            mode="live_smoke" if args.action == "smoke" else "live")
        print(json.dumps(counts, indent=2))
        if counts.get("retry_after_seconds"):
            print(f"Comparison paused. Resume this run with --resume in {counts['retry_after_seconds']} seconds.")
            return 2
        return 2 if counts.get("fallback") else 0


if __name__ == "__main__":
    raise SystemExit(main())
