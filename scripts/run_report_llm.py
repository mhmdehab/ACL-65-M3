"""Resume a frozen LLM comparison while honouring provider cooldowns."""
import argparse
import json
from pathlib import Path
import sys
import time
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from f1_assistant.config import load_settings
from f1_assistant.evaluation.llm import read_cases, run_matrix
from f1_assistant.llm.groq_adapter import GroqAdapter, GenerationCall


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("run_file", type=Path)
    args = parser.parse_args()
    cases = read_cases(args.dataset)
    adapter = GroqAdapter.from_settings(load_settings(project_root=ROOT).groq)
    if adapter.client is None:
        raise SystemExit("Groq is not configured")
    diagnostic = {}
    def observe(response):
        if response.status_code != 429:
            return
        response.read()
        try:
            body = response.json()
            message = body.get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            message = ""
        if re.search(r"\b(TPD|RPD|tokens per day|requests per day)\b", message, re.I):
            category = "daily_quota"
        elif re.search(r"request too large", message, re.I):
            category = "request_size"
        else:
            category = "temporary_rate_limit"
        diagnostic.clear()
        diagnostic.update(category=category, retry_after=response.headers.get("retry-after"))
        diagnostic["limit_scope"] = re.findall(r"(?:tokens|requests) per (?:minute|day)(?:\s*\([A-Z]+\))?",message,re.I)
        diagnostic["model"] = next((model for model in ["openai/gpt-oss-20b","openai/gpt-oss-120b","qwen/qwen3.8-27b"] if model in message),None)
        advice = re.search(r"Please (?:reduce|try|visit)[^.]+",message,re.I)
        if advice:
            diagnostic["advice"] = advice[0]
        for field in ["limit", "used", "requested"]:
            match = re.search(field+r"[:\s]+([\d.,]+)", message, re.I)
            if match:
                diagnostic[field] = match[1]
        delay = re.search(r"try again in ([^.]+(?:\.[0-9]+)?[a-z]*)", message, re.I)
        if delay:
            diagnostic["try_again_in"] = delay[1]
        print(json.dumps(dict(provider_limit=diagnostic)), flush=True)
    adapter.client._client.event_hooks.setdefault("response", []).append(observe)
    original_generate = adapter.generate
    def generate(model, prompt, snapshot, fallback):
        diagnostic.clear()
        call = original_generate(model, prompt, snapshot, fallback)
        if diagnostic.get("category") in ("request_size", "daily_quota"):
            # This cell cannot fit the provider's request limit. Preserve the
            # real failed attempts and proceed without changing frozen inputs.
            return GenerationCall(call.result, call.attempts, retry_after_seconds=None)
        return call
    adapter.generate = generate
    with adapter.client:
        while True:
            counts = run_matrix(args.run_file, cases, adapter, mode="live", resume=True)
            print(json.dumps(counts), flush=True)
            remaining = counts.get("retry_after_seconds", 0)
            if not remaining:
                return 2 if counts.get("fallback") else 0
            if diagnostic.get("category") in ("daily_quota", "request_size"):
                print("Provider limit needs resolution before this frozen comparison can resume.", flush=True)
                return 3
            deadline = time.monotonic() + max(15, remaining)
            while time.monotonic() < deadline:
                time.sleep(min(30, max(0, deadline - time.monotonic())))


if __name__ == "__main__":
    raise SystemExit(main())
