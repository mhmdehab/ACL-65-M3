"""Run frozen prompt experiments, respecting separate provider cooldowns per model.

Every real call is committed to the existing Stage 5 format. Successful cells
are reused on resume; quota failures are never counted as generated answers.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from f1_assistant.config import load_settings
from f1_assistant.evaluation.llm import _checked_output, _plan, read_cases, run_matrix
from f1_assistant.evaluation.qa_gold import digest
from f1_assistant.llm.groq_adapter import GroqAdapter
from f1_assistant.serialization import to_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("run_file", type=Path)
    args = parser.parse_args()
    cases = read_cases(args.dataset)
    run_matrix(args.run_file, cases, None, prepare_only=True,
               resume=args.run_file.exists())
    plan = list(_plan(cases))
    adapter = GroqAdapter.from_settings(load_settings(project_root=ROOT).groq)
    if adapter.client is None:
        raise SystemExit("Groq is not configured")
    diagnostic = {}

    def observe(response):
        if response.status_code != 429:
            return
        response.read()
        try:
            message = response.json().get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            message = ""
        if re.search(r"\b(TPD|RPD|tokens per day|requests per day)\b", message, re.I):
            category = "daily_quota"
        elif re.search(r"request too large", message, re.I):
            category = "request_size"
        else:
            category = "temporary_rate_limit"
        diagnostic.update(category=category, retry_after=response.headers.get("retry-after"),
            scopes=re.findall(r"(?:tokens|requests) per (?:minute|day)(?:\s*\([A-Z]+\))?", message, re.I))
        for field in ("limit", "used", "requested"):
            match = re.search(field + r"[:\s]+([\d.,]+)", message, re.I)
            if match:
                diagnostic[field] = match[1].rstrip(".,")

    adapter.client._client.event_hooks.setdefault("response", []).append(observe)
    with sqlite3.connect(args.run_file, timeout=120) as db, adapter.client:
        db.execute("CREATE TABLE IF NOT EXISTS experiment_model_state(model TEXT PRIMARY KEY, retry_at REAL)")
        db.execute("CREATE TABLE IF NOT EXISTS experiment_terminal(id TEXT PRIMARY KEY, reason TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS experiment_provider_events(seq INTEGER, model TEXT, details TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS experiment_runner(value TEXT)")
        runner_identity = digest(Path(__file__).read_text(encoding="utf-8"))
        stored = db.execute("SELECT value FROM experiment_runner").fetchone()
        if stored and stored[0] != runner_identity:
            raise ValueError("Experiment runner changed; preserve this run before using a different runner")
        if not stored:
            db.execute("INSERT INTO experiment_runner VALUES (?)", (runner_identity,))
        db.commit()

        def latest(key, spec):
            row = db.execute("SELECT payload,hash FROM calls WHERE id=? ORDER BY seq DESC LIMIT 1", (key,)).fetchone()
            return _checked_output(row, spec["identity"]) if row else None

        def status():
            counts = Counter()
            for key, _, model, _, spec in plan:
                saved = latest(key, spec)
                counts[(model.value, saved["result"]["status"] if saved else "pending")] += 1
            return {model: {state: count for (m, state), count in counts.items() if m == model}
                    for model in sorted({m for m, _ in counts})}

        while True:
            terminal = dict(db.execute("SELECT id,reason FROM experiment_terminal"))
            deadlines = dict(db.execute("SELECT model,retry_at FROM experiment_model_state"))
            pending = []
            for cell in plan:
                key, _, _, _, spec = cell
                saved = latest(key, spec)
                if not spec["skip"] and key not in terminal and not (saved and saved["result"]["status"] == "generated"):
                    pending.append(cell)
            if not pending:
                print(json.dumps(dict(finished=True, terminal_failures=terminal, status=status())), flush=True)
                return 2 if terminal else 0
            eligible = [cell for cell in pending if deadlines.get(cell[2].value, 0) <= time.time()]
            if not eligible:
                delay = min(deadlines.get(cell[2].value, 0) for cell in pending) - time.time()
                print(json.dumps(dict(wait_seconds=round(max(0, delay), 1), status=status())), flush=True)
                time.sleep(min(30, max(0.1, delay)))
                continue
            key, case, model, prompt, spec = eligible[0]
            diagnostic.clear()
            with db:
                db.execute("BEGIN IMMEDIATE")
                call = adapter.generate(model, prompt, case.snapshot, case.fallback)
                payload = dict(identity=spec["identity"], result=call.result, attempts=call.attempts)
                cursor = db.execute("INSERT INTO calls(id,payload,hash,at) VALUES (?,?,?,?)",
                    (key, to_json(payload), digest(payload), datetime.now(timezone.utc).isoformat()))
                categories = [attempt.category for attempt in call.attempts]
                if diagnostic:
                    db.execute("INSERT INTO experiment_provider_events VALUES (?,?,?)",
                               (cursor.lastrowid, model.value, json.dumps(diagnostic)))
                if call.result.status == "generated":
                    deadline = 0
                elif diagnostic.get("category") == "request_size":
                    db.execute("INSERT OR REPLACE INTO experiment_terminal VALUES (?,?)", (key, "provider_request_size"))
                    deadline = 0
                elif "rate_limit" in categories or call.retry_after_seconds is not None:
                    deadline = time.time() + max(15, call.retry_after_seconds or 60)
                elif any(category in categories for category in ("timeout", "connection", "transient_http")):
                    deadline = time.time() + 60
                else:
                    db.execute("INSERT OR REPLACE INTO experiment_terminal VALUES (?,?)", (key, ",".join(categories)))
                    deadline = 0
                db.execute("INSERT OR REPLACE INTO experiment_model_state VALUES (?,?)", (model.value, deadline))
            if call.result.status != "generated":
                print(json.dumps(dict(response_id=key, status=call.result.status, categories=categories,
                                      provider_limit=diagnostic)), flush=True)
            completed = db.execute("SELECT count(DISTINCT id) FROM calls WHERE json_extract(payload,'$.result.status')='generated'").fetchone()[0]
            if completed % 10 == 0 or call.result.status != "generated":
                print(json.dumps(dict(completed=completed, planned=len(plan), status=status())), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
