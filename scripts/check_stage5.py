"""Measure Stage 5 offline and replay the saved six-call provider smoke experiment."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"src"))
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config, mask_message
from f1_assistant.evaluation.generation_cases import graph_cases, read_json, validate_sources
from f1_assistant.evaluation.llm import export_reviews, metrics, read_cases, records, run_matrix
from f1_assistant.evaluation.qa_gold import file_hash
from f1_assistant.llm.groq_adapter import GroqAdapter
from f1_assistant.llm.prompts import EXAMPLES


def overlaps():
    dataset = read_json(ROOT/"evaluation/datasets/qa-integration-v1.json")
    heldout = read_json(ROOT/"evaluation/datasets/intent-heldout-v1.json")
    reserved = [(f"{c['case_id']}.{i}", t["message"]) for c in dataset["cases"]
                for i,t in enumerate(c["turns"])]
    reserved += [(x["id"], x["text"]) for x in heldout["items"]]
    index = CatalogIndex(load_catalog_from_source_csv(ROOT/"Milestone 1/data"),
                         load_alias_config(ROOT/"config/entity-aliases.json"))
    masked = [(key, mask_message(index,text)) for key,text in reserved]
    results = []
    for examples in EXAMPLES.values():
        for example,_ in examples:
            question = example["question"]
            query_mask = mask_message(index,question)
            ratio, key = max((SequenceMatcher(None,query_mask,text).ratio(), key) for key,text in masked)
            if ratio == 1:
                raise ValueError("Exact masked prompt overlap")
            results.append(dict(example=question, nearest_reserved_id=key, masked_text_similarity=ratio))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new verification report path")
    data = ROOT/"evaluation/datasets/generation-v2.json"
    template = ROOT/"evaluation/human_ratings/stage5-template-v2.csv"
    smoke_path = ROOT/"evaluation/results/stage5/smoke-v1.sqlite"
    gold = read_json(ROOT/"evaluation/results/qa-gold-v1.json")
    current_qa = graph_cases(ROOT)
    cases = read_cases(data)
    if cases[:len(current_qa)] != current_qa:
        raise ValueError("Frozen generation QA and verified query inputs differ")
    prediction = [c.snapshot.context for c in cases if c.intent == "podium_prediction"]
    smoke = []
    for _,spec,history in records(smoke_path):
        last = history[-1]["result"]
        smoke.append(dict(model=spec["model"], style=spec["style"], status=last["status"],
                          latency_ms=last["latency_ms"], usage=last["usage"],
                          evidence_hash=spec["evidence"]["content_hash"]))
    cache = ROOT/".cache"
    cache.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=cache) as tmp:
        folder = Path(tmp)
        tests = subprocess.run([sys.executable,"-m","pytest","-q","-p","no:cacheprovider",
            "--basetemp",str(folder/"pytest"),"tests/unit","tests/integration/test_artifact_contract.py"],
            cwd=ROOT, capture_output=True, text=True, env={**os.environ,"PYTHONPATH":str(ROOT/"src")})
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(usage=None, choices=[
            SimpleNamespace(message=SimpleNamespace(content="Offline verification fixture."), finish_reason="stop")])
        run = folder/"fixture.sqlite"
        adapter = GroqAdapter(client)
        run_matrix(run, cases, None, mode="fixture", prepare_only=True)
        export_reviews(run, folder/"planned-ratings.csv")
        with template.open(encoding="utf-8-sig", newline="") as saved, (folder/"planned-ratings.csv").open(
                encoding="utf-8-sig", newline="") as planned:
            template_matches = list(csv.reader(saved)) == list(csv.reader(planned))
        counts = run_matrix(run, cases, adapter, mode="fixture", resume=True)
        resumed = run_matrix(run, cases, adapter, mode="fixture", resume=True)
        groups = metrics(run)
        export_reviews(run, folder/"ratings.csv")
        with (folder/"ratings.csv").open(encoding="utf-8-sig") as f:
            sheet = list(csv.DictReader(f))
    report = dict(recorded_at=datetime.now(timezone.utc).isoformat(), python=platform.python_version(),
        tests=dict(exit_code=tests.returncode, summary=tests.stdout.strip().splitlines()[-1:]),
        original_source_hashes=validate_sources(ROOT,gold), example_overlap=overlaps(),
        dataset=data.relative_to(ROOT).as_posix(), dataset_sha256=file_hash(data),
        rating_template=template.relative_to(ROOT).as_posix(), rating_template_matches=template_matches,
        prepared_items=len(cases), prediction_forms=len(prediction),
        prediction_support_statuses=dict(Counter(f["status"] for c in prediction for f in c["supporting_facts"])),
        qualitative_cases=dict(Counter(c.intent for c in cases if c.qualitative)),
        fixture_matrix=counts, fixture_resume=resumed, fixture_groups=len(groups),
        rating_rows=len(sheet), blank_scores=all(not r["rater1_fluency"] and not r["rater2_fluency"] for r in sheet),
        live_smoke_file_sha256=file_hash(smoke_path), replayed_live_smoke=smoke)
    report["passed"] = (tests.returncode == 0 and counts == {"generated":372, "skipped":36}
        and resumed == {"cache_hits":372, "skipped":36} and report["blank_scores"]
        and template_matches and report["prediction_support_statuses"] == {"success":27, "no_data":3}
        and len(sheet)==240 and len(smoke)==6 and all(r["status"]=="generated" for r in smoke))
    with args.output.open("x",encoding="utf-8") as stream:
        json.dump(report,stream,indent=2)
        stream.write("\n")
    print(json.dumps({k:report[k] for k in ("passed","tests","fixture_matrix","fixture_resume","rating_rows")}))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
