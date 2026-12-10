import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

from f1_assistant.contracts import LLMResult
from f1_assistant.evaluation.llm import read_cases, write_cases
from f1_assistant.llm.groq_adapter import Attempt, GenerationCall
from scripts import run_faithfulness_experiment as runner


ROOT = Path(__file__).resolve().parents[2]


def setup_run(tmp_path, monkeypatch):
    case = read_cases(ROOT / "evaluation/datasets/generation-report-v1.json")[0]
    dataset, database = tmp_path / "cases.json", tmp_path / "run.sqlite"
    write_cases(dataset, [case], support_mode="test_fixture")
    adapter = Mock()
    adapter.client = MagicMock()
    adapter.client._client.event_hooks = {"response": []}
    monkeypatch.setattr(runner.GroqAdapter, "from_settings", lambda settings: adapter)
    monkeypatch.setattr(runner, "load_settings", lambda **kwargs: SimpleNamespace(groq=None))
    monkeypatch.setattr(runner.sys, "argv", ["runner", str(dataset), str(database)])
    return adapter, database


def result(model, prompt, snapshot, fallback, *, failed=False):
    response = LLMResult(provider="groq", model_id=model, prompt=prompt,
        evidence=(snapshot.reference,), status="fallback" if failed else "generated",
        answer=fallback if failed else "A fixture answer.", latency_ms=1, usage=None,
        error_message="API connection error" if failed else None)
    return GenerationCall(response, (Attempt("rate_limit" if failed else "success", 1),),
                          retry_after_seconds=15 if failed else None)


def test_model_cooldown_preserves_real_attempts_and_resume_reuses_success(tmp_path, monkeypatch):
    adapter, database = setup_run(tmp_path, monkeypatch)
    clock = [100.0]
    monkeypatch.setattr(runner.time, "time", lambda: clock[0])
    monkeypatch.setattr(runner.time, "sleep", lambda delay: clock.__setitem__(0, clock[0] + delay))
    attempted = []

    def generate(model, prompt, snapshot, fallback):
        attempted.append(model.value)
        return result(model, prompt, snapshot, fallback, failed=len(attempted) == 1)

    adapter.generate.side_effect = generate
    assert runner.main() == 0
    assert len(attempted) == 7
    # Other models progress while the first model is cooling down.
    assert attempted[1] != attempted[0]
    with sqlite3.connect(database) as db:
        payloads = [json.loads(row[0]) for row in db.execute("SELECT payload FROM calls")]
    assert sum(p["result"]["status"] == "fallback" for p in payloads) == 1
    assert sum(p["result"]["status"] == "generated" for p in payloads) == 6
    adapter.generate.reset_mock()
    assert runner.main() == 0
    adapter.generate.assert_not_called()


def test_oversized_cell_is_recorded_and_not_retried_on_resume(tmp_path, monkeypatch):
    adapter, database = setup_run(tmp_path, monkeypatch)
    attempted = []

    def generate(model, prompt, snapshot, fallback):
        attempted.append(model.value)
        failed = len(attempted) == 1
        if failed:
            response = SimpleNamespace(status_code=429, headers={}, read=lambda: None,
                json=lambda: {"error": {"message": "Request too large: output tokens per minute (OTPM)."}})
            for observe in adapter.client._client.event_hooks["response"]:
                observe(response)
        return result(model, prompt, snapshot, fallback, failed=failed)

    adapter.generate.side_effect = generate
    assert runner.main() == 2
    assert len(attempted) == 6
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT reason FROM experiment_terminal").fetchall() == [("provider_request_size",)]
        assert db.execute("SELECT count(*) FROM calls").fetchone()[0] == 6
    adapter.generate.reset_mock()
    assert runner.main() == 2
    adapter.generate.assert_not_called()
