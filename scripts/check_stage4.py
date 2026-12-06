"""Consolidate actual Stage 4 checks into an exclusive, reproducible report.

python scripts/check_stage4.py --run-dir evaluation/results/stage4/checks-v1 \
    --output docs/stage4-verification.json

Use a fresh run directory and report path on every rerun. This validates the
saved live capture; --live additionally rechecks the current graph read-only.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from f1_assistant.classification.deployment import load_understanding
from f1_assistant.entities.catalog import catalog_from_json, load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config
from f1_assistant.evaluation.intent import environment_record, sha256_file, utc_now, write_new_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.run_dir.exists() or args.output.exists():
        parser.error("Run directory and report must be new; existing evidence is never overwritten")
    args.run_dir.mkdir(parents=True)
    checks = []

    def run(name, *argv):
        command = [sys.executable, *map(str, argv)]
        started = utc_now()
        completed = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
        log = args.run_dir / f"{name}.txt"
        log.write_text(completed.stdout + completed.stderr, encoding="utf-8")
        checks.append({"name": name, "command": [".venv/Scripts/python.exe", *map(str, argv)],
                       "started_utc": started, "finished_utc": utc_now(),
                       "passed": completed.returncode == 0, "exit_code": completed.returncode,
                       "log": log.as_posix(), "log_sha256": sha256_file(log)})
        print(f"{name}: {'PASS' if completed.returncode == 0 else 'FAIL'}", flush=True)

    run("datasets", "scripts/stage4.py", "validate")
    run("regression-and-offline-encoder", "-m", "pytest", "-q", "tests/unit",
        "tests/integration/test_artifact_contract.py", "tests/integration/test_stage4_offline.py")
    run("qa-provenance", "scripts/capture_qa_gold.py", "--check", "evaluation/results/qa-gold-v1.json")
    run("entity-components", "scripts/stage4.py", "entity-suite", "--output", args.run_dir / "entity-components.json")
    run("heldout-replay", "scripts/stage4.py", "replay", "--run", "evaluation/results/stage4/heldout-v1")
    if args.live:
        run("live-catalog", "scripts/stage4.py", "catalog", "--source", "live",
            "--output", args.run_dir / "catalog-live.json")

    catalog_path = ROOT / "evaluation/results/stage4/catalog-live.json"
    try:
        live = catalog_from_json(json.loads(catalog_path.read_text(encoding="utf-8")))
        offline = load_catalog_from_source_csv(ROOT / "Milestone 1/data")
        assert live.provenance.source == "neo4j_live"
        assert live.provenance.content_sha256 == offline.provenance.content_sha256
        index = CatalogIndex(offline, load_alias_config(ROOT / "config/entity-aliases.json"))
        engine = load_understanding(ROOT, index)
        smoke = engine.understand("Points for Lewis Hamilton in 2018")
        assert smoke.status == "ready"
        assert smoke.parameters == {"driver_id": 1, "season": 2018}
        checks.append({"name": "frozen-deployment-and-live-snapshot", "passed": True,
                       "catalog_sha256": live.provenance.content_sha256,
                       "live_capture_utc": live.provenance.captured_at_utc,
                       "selected_classifier": engine.classifier.classifier_id})
    except (AssertionError, ValueError, OSError, KeyError) as error:
        checks.append({"name": "frozen-deployment-and-live-snapshot", "passed": False,
                       "error_type": type(error).__name__})

    artifacts = ["config/intent-classifier.json", "evaluation/results/stage4/catalog-live.json",
                 "evaluation/results/stage4/overlap-review.json", "evaluation/results/qa-gold-v1.json",
                 "evaluation/datasets/qa-integration-v1.json", "scripts/check_stage4.py",
                 "tests/unit/test_stage4.py", "tests/integration/test_stage4_offline.py"]
    for folder in ("calibration-v1", "heldout-v1", "rules-development-v1"):
        artifacts.extend(p.relative_to(ROOT).as_posix() for p in
                         sorted((ROOT / "evaluation/results/stage4" / folder).glob("*.json")))
    report = {"schema_version": 1, "stage": 4, "created_utc": utc_now(),
              "client_date": "2026-12-06", "client_timezone": "Africa/Cairo",
              "status": "passed" if all(c["passed"] for c in checks) else "incomplete",
              "environment": environment_record(), "checks": checks,
              "artifact_sha256": {p: sha256_file(ROOT / p) for p in artifacts},
              "limitations": ["Agent-authored small intent benchmark; overlapping wording is disclosed in docs/stage4.md.",
                              "Entity suite uses oracle intents; not end-to-end QA or session/UI accuracy.",
                              "Saved live catalog parity is a capture-time claim, not continuous graph availability."]}
    write_new_json(args.output, report)
    print(f"Stage 4 verification: {report['status']}; {args.output}")
    if report["status"] != "passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
