"""Frozen generation-only experiments. Each completed provider call commits separately."""
from collections import Counter, defaultdict
from contextlib import closing
import csv
from datetime import datetime, timezone
from importlib.metadata import version
import json
import math
from pathlib import Path
import platform
import sqlite3
from statistics import mean
import time

from f1_assistant.contracts import EvidenceReference, LLMModelId
from f1_assistant.evaluation.generation_cases import Case
from f1_assistant.evaluation.qa_gold import digest
from f1_assistant.llm.evidence import freeze
from f1_assistant.llm.prompts import build_prompt, PromptTooLarge
from f1_assistant.serialization import to_json, to_json_value

STYLES = ("zero_shot", "few_shot")


def read_cases(path):
    dataset = json.loads(Path(path).read_text(encoding="utf-8"))
    if dataset["version"] != 1 or dataset["sha256"] != digest(dataset["cases"]):
        raise ValueError("Comparison case digest or version differs")
    cases = []
    for item in dataset["cases"]:
        raw = item["snapshot"]
        if raw:
            ref = EvidenceReference(**raw["reference"])
            snapshot = freeze(json.loads(raw["context_json"]), json.loads(raw["trace_json"]),
                              retrieval_id=ref.retrieval_id, prediction_request_id=ref.prediction_request_id)
            if snapshot.reference != ref:
                raise ValueError("Snapshot hash mismatch")
            item["snapshot"] = snapshot
        cases.append(Case(**item))
    if len({case.case_id for case in cases}) != len(cases):
        raise ValueError("Duplicate case IDs")
    return cases


def write_cases(path, cases, *, support_mode):
    items = to_json_value(cases)
    payload = dict(version=1, scope="generation_only", support_mode=support_mode,
                   sha256=digest(items), cases=items)
    with Path(path).open("x", encoding="utf-8") as handle:
        handle.write(to_json(payload) + "\n")


def _manifest(cases, mode):
    package = Path(__file__).resolve().parents[1]
    files = [*sorted((package/"llm").glob("*.py")), Path(__file__),
             Path(__file__).with_name("generation_cases.py")]
    return dict(version=1, mode=mode, scope="generation_only", cases_hash=digest(cases),
                source_hashes={p.relative_to(package).as_posix(): digest(p.read_text(encoding="utf-8")) for p in files},
                python=platform.python_version(), groq_sdk=version("groq"),
                styles=STYLES, models=list(LLMModelId))


def _plan(cases):
    for case in cases:
        for style in STYLES:
            skip, prompt = case.skip, None
            if not skip:
                try:
                    prompt = build_prompt(case.snapshot, style)
                except PromptTooLarge:
                    skip = "prompt_too_large"
            for model in LLMModelId:
                key = f"{case.case_id}/{style}/{model.value}"
                evidence = case.snapshot.reference if case.snapshot else None
                identity = digest(dict(model=model, provider="groq", prompt=prompt, evidence=evidence))
                spec = dict(response_id=key, case_id=case.case_id, task=(
                    case.snapshot.context["task"] if case.snapshot else "qa"), intent=case.intent,
                    question=case.question, model=model, style=style, prompt=prompt, evidence=evidence,
                    qualitative=case.qualitative, skip=skip, identity=identity)
                yield key, case, model, prompt, spec


def _checked_output(row, identity):
    payload, checksum = row
    value = json.loads(payload)
    if digest(value) != checksum or value["identity"] != identity:
        raise ValueError("Saved response integrity check failed")
    return value


def run_matrix(path, cases, adapter, *, mode="live", resume=False, prepare_only=False):
    path = Path(path)
    manifest = to_json(_manifest(cases, mode))
    if not resume:
        # Exclusive creation even if two processes start simultaneously.
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(exist_ok=False)
    elif not path.is_file():
        raise FileNotFoundError(path)
    counts = Counter()
    with closing(sqlite3.connect(path, timeout=120)) as db:
        if not resume:
            with db:
                db.execute("CREATE TABLE manifest(value TEXT)")
                db.execute("CREATE TABLE cases(id TEXT PRIMARY KEY, value TEXT)")
                db.execute("CREATE TABLE cells(id TEXT PRIMARY KEY, spec TEXT)")
                db.execute("CREATE TABLE calls(id TEXT, seq INTEGER PRIMARY KEY, payload TEXT, hash TEXT, at TEXT)")
                db.execute("CREATE TABLE hits(id TEXT, at TEXT)")
                db.execute("CREATE TABLE cooldown(retry_at REAL NOT NULL)")
                db.execute("INSERT INTO cooldown VALUES (0)")
                db.execute("CREATE INDEX by_cell ON calls(id,seq)")
                db.execute("INSERT INTO manifest VALUES (?)", (manifest,))
                db.executemany("INSERT INTO cases VALUES (?,?)", [(c.case_id, to_json(c)) for c in cases])
                db.executemany("INSERT INTO cells VALUES (?,?)", [(k, to_json(spec)) for k, *_, spec in _plan(cases)])
        if db.execute("SELECT value FROM manifest").fetchone() != (manifest,):
            raise ValueError("Run configuration or evidence changed")
        if prepare_only:
            return {"planned": db.execute("SELECT count(*) FROM cells").fetchone()[0]}
        for key, case, model, prompt, spec in _plan(cases):
            if spec["skip"]:
                counts["skipped"] += 1
                continue
            with db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("SELECT payload,hash FROM calls WHERE id=? ORDER BY seq DESC LIMIT 1", (key,)).fetchone()
                if row and _checked_output(row, spec["identity"])["result"]["status"] == "generated":
                    counts["cache_hits"] += 1
                    db.execute("INSERT INTO hits VALUES (?,?)", (key, datetime.now(timezone.utc).isoformat()))
                    continue
                # The provider can limit the whole account. Check under the same
                # write lock as the call so concurrent resumes honor the deadline.
                retry_at, = db.execute("SELECT retry_at FROM cooldown").fetchone()
                remaining = retry_at - time.time()
                if remaining > 0:
                    return {**counts, "retry_after_seconds": math.ceil(remaining)}
                call = adapter.generate(model, prompt, case.snapshot, case.fallback)
                value = dict(identity=spec["identity"], result=call.result, attempts=call.attempts)
                db.execute("INSERT INTO calls(id,payload,hash,at) VALUES (?,?,?,?)",
                           (key, to_json(value), digest(value), datetime.now(timezone.utc).isoformat()))
                counts[call.result.status] += 1
                if call.retry_after_seconds:
                    db.execute("UPDATE cooldown SET retry_at = ?", (time.time() + call.retry_after_seconds,))
                    return {**counts, "retry_after_seconds": math.ceil(call.retry_after_seconds)}
    return dict(counts)


def records(path):
    """Read-only replay also exposes unattempted cells from an interrupted run."""
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        mode = json.loads(db.execute("SELECT value FROM manifest").fetchone()[0])["mode"]
        for key, raw in db.execute("SELECT id,spec FROM cells ORDER BY id"):
            spec = json.loads(raw)
            spec["cache_hits"] = db.execute("SELECT count(*) FROM hits WHERE id=?", (key,)).fetchone()[0]
            history = [_checked_output(row, spec["identity"]) for row in db.execute(
                "SELECT payload,hash FROM calls WHERE id=? ORDER BY seq", (key,))]
            yield mode, spec, history


def metrics(path):
    groups = defaultdict(list)
    for mode, spec, history in records(path):
        groups[(mode, spec["task"], spec["model"], spec["style"])].append((spec, history))
    output = []
    for (mode, task, model, style), cells in groups.items():
        calls = [h["result"] for _, history in cells for h in history]
        counts = Counter(r["status"] for r in calls)
        group = dict(mode=mode, task=task, model=model, style=style, cells=len(cells),
                     skips=sum(bool(s["skip"]) for s, _ in cells),
                     cache_hits=sum(s["cache_hits"] for s, _ in cells),
                     pending=sum(not s["skip"] and not h for s, h in cells), calls=dict(counts))
        attempts = [a for _, history in cells for call in history for a in call["attempts"]]
        group["attempts"] = dict(Counter(a["category"] for a in attempts))
        group["retry_wait_ms"] = sum(a["wait_ms"] for a in attempts)
        for label, accepted in (("successful_request", True), ("failed_request", False)):
            durations = [a["latency_ms"] for a in attempts if a["category"] != "missing_key"
                         and (a["category"] == "success") == accepted]
            group[label] = dict(mean_ms=mean(durations) if durations else None, n=len(durations))
        for status in ("generated", "fallback"):
            selected = [r for r in calls if r["status"] == status]
            values = dict(latency_ms=[r["latency_ms"] for r in selected],
                          input_tokens=[(r["usage"] or {}).get("input_tokens") for r in selected],
                          output_tokens=[(r["usage"] or {}).get("output_tokens") for r in selected])
            group[status] = {}
            for name, measurements in values.items():
                available = [n for n in measurements if n is not None]
                group[status][name] = dict(mean=mean(available) if available else None,
                                           n=len(available), missing=len(selected)-len(available))
        output.append(group)
    return output


RUBRIC = "1 unreadable, 2 difficult, 3 understandable with notable awkwardness, 4 clear with minor issues, 5 natural and precise"


def export_reviews(path, output, *, qualitative=True):
    fields = ["response_id", "case_id", "task", "intent", "question", "model", "style", "status",
              "evidence_id", "prompt_hash", "answer"]
    rating_fields = ["rubric", "rater1_fluency", "rater2_fluency", "rater1_causal", "rater2_causal"]
    review_fields = ["intent_stage", "entity_stage", "query_stage", "requested_facts_correct",
                     "unsupported_additions", "refusal_correct", "features_and_signs_correct",
                     "failure_category", "review_notes"]
    with Path(output).open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields + (rating_fields if qualitative else review_fields))
        writer.writeheader()
        for _, spec, history in records(path):
            if qualitative and not spec["qualitative"]:
                continue
            result = history[-1]["result"] if history else {}
            row = {k: spec[k] for k in fields[:7]}
            row.update(status=spec["skip"] or result.get("status", "pending"),
                       evidence_id=(spec["evidence"] or {}).get("snapshot_id", ""),
                       prompt_hash=digest(spec["prompt"]) if spec["prompt"] else "",
                       answer=result.get("answer", ""))
            if qualitative:
                row["rubric"] = RUBRIC
            else:
                row.update(intent_stage="not assessed", entity_stage="not assessed", query_stage="not assessed")
                if result.get("status") == "fallback":
                    row["failure_category"] = history[-1]["attempts"][-1]["category"]
            writer.writerow(row)


def review_metrics(path, sheet, *, qualitative):
    """Join human entries by response ID. Missing responses and assessments stay visible."""
    with Path(sheet).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    by_id = {row["response_id"]: row for row in rows}
    if len(by_id) != len(rows):
        raise ValueError("Duplicate review response ID")
    groups = defaultdict(list)
    for mode, spec, history in records(path):
        if qualitative and not spec["qualitative"]:
            continue
        eligible = bool(history and history[-1]["result"]["status"] == "generated")
        row = by_id.pop(spec["response_id"], {})
        if row and (row["model"] != spec["model"] or row["style"] != spec["style"] or
                    row["evidence_id"] != (spec["evidence"] or {}).get("snapshot_id", "") or
                    row["prompt_hash"] != (digest(spec["prompt"]) if spec["prompt"] else "") or
                    row["answer"] != (history[-1]["result"]["answer"] if history else "")):
            raise ValueError("Review belongs to a different response")
        groups[(mode, spec["model"], spec["style"], spec["task"])].append(row if eligible else None)
    if by_id:
        raise ValueError("Unrecognized response ID in review sheet")
    output = []
    for (mode, model, style, task), entries in groups.items():
        eligible = [r for r in entries if r is not None]
        group = dict(mode=mode, model=model, style=style, task=task, generated=len(eligible),
                     excluded=len(entries)-len(eligible))
        if qualitative:
            columns = ["rater1_fluency","rater2_fluency","rater1_causal","rater2_causal"]
        else:
            columns = (["requested_facts_correct","unsupported_additions"] if task=="qa" else
                       ["refusal_correct","unsupported_additions"] if task=="refusal" else
                       ["features_and_signs_correct","unsupported_additions"])
        parsed = {}
        for key in columns:
            allowed = {"1","2","3","4","5"} if key.endswith("fluency") else {"0","1"}
            values = [r.get(key, "").strip() for r in eligible]
            if any(v and v not in allowed for v in values):
                raise ValueError(f"Invalid human entry for {key}")
            parsed[key] = [int(v) if v else None for v in values]
            measured = [v for v in parsed[key] if v is not None]
            group[key] = dict(mean=mean(measured) if measured else None, n=len(measured),
                              missing=len(eligible)-len(measured))
            if key.endswith("causal"):
                group[key]["flagged"] = sum(measured)
        if qualitative:
            scores = [(a+b)/2 for a,b in zip(parsed[columns[0]],parsed[columns[1]],strict=True)
                      if a is not None and b is not None]
            flags = [a != b for a,b in zip(parsed[columns[2]],parsed[columns[3]],strict=True)
                     if a is not None and b is not None]
            group["paired_fluency"] = dict(mean=mean(scores) if scores else None, n=len(scores))
            group["causal_disagreements"] = dict(count=sum(flags), paired=len(flags))
        output.append(group)
    return output
