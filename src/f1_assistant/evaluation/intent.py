"""Intent dataset validation, calibration, metrics, comparison and provenance.

Metric definitions (predeclared; also written into every result file):

* ``accuracy`` = items whose classifier output is ``decided`` with the gold
  label / all items. Clarifications (abstentions) and component errors count as
  incorrect; nothing is excluded from the denominator.
* Confusion matrix: one row per gold label (10), columns = 10 labels +
  ``clarification``. Component errors are reported separately and are not in
  the matrix, so row totals = gold count - component errors for that row.
* ``clarification_rate`` = clarifications / all items.
* ``unsupported_acceptances`` = gold ``out_of_scope`` items decided as any other
  label (accepted into a graph or prediction route).
* ``unnecessary_clarifications`` = clarifications on items with a definite gold
  label (every held-out item has one).
* ``wrong_acceptances`` = decided items whose label differs from gold.

Development calibration objective (predeclared before measuring): maximize
development decision accuracy, where a gold ``clarification`` diagnostic is
correct iff the classifier abstains. Ties -> fewer wrong acceptances -> fewer
unnecessary clarifications -> smaller min_similarity -> smaller min_margin.

Deployment rule (plan section 5): higher held-out accuracy; ties -> fewer
unsupported acceptances -> fewer unnecessary clarifications -> rules (simpler).
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import sys

from f1_assistant.contracts import IntentDecision, IntentLabel as L
from f1_assistant.evaluation.qa_gold import check_example_overlap, normalized_question

LABELS = tuple(str(label) for label in L)
CLARIFICATION = "clarification"
METRIC_DEFINITIONS = __doc__

# ----------------------------------------------------------------- datasets
def validate_development(dataset: dict, *, min_per_label: int = 10, min_clarification: int = 15) -> Counter:
    if dataset.get("schema_version") != 1 or dataset.get("split") != "development":
        raise ValueError("Unsupported development dataset schema")
    items = dataset["items"]
    _unique_ids(items)
    counts = Counter()
    for item in items:
        gold = str(L(item["gold"])) if item["gold"] != CLARIFICATION else CLARIFICATION
        if gold not in LABELS + (CLARIFICATION,):
            raise ValueError(f"Invalid development gold for {item['id']}")
        if not item["text"].strip() or not isinstance(item.get("tags"), list):
            raise ValueError(f"Malformed development item {item['id']}")
        counts[gold] += 1
    if any(counts[label] < min_per_label for label in LABELS):
        raise ValueError("Every label needs development coverage")
    if counts[CLARIFICATION] < min_clarification:
        raise ValueError("Development set needs clarification diagnostics")
    return counts


def validate_heldout(dataset: dict) -> Counter:
    if dataset.get("schema_version") != 1 or dataset.get("split") != "heldout":
        raise ValueError("Unsupported held-out dataset schema")
    items = dataset["items"]
    _unique_ids(items)
    counts = Counter(str(L(item["gold_label"])) for item in items)
    if len(items) != 60 or set(counts) != set(LABELS) or any(v != 6 for v in counts.values()):
        raise ValueError("Held-out set must contain exactly 60 items, six per label")
    for item in items:
        if not item["text"].strip() or not isinstance(item.get("tags"), list):
            raise ValueError(f"Malformed held-out item {item['id']}")
    return counts


def _unique_ids(items):
    ids = [item["id"] for item in items]
    if len(set(ids)) != len(ids):
        raise ValueError("Item IDs must be unique")
    texts = [normalized_question(item["text"]) for item in items]
    if len(set(texts)) != len(texts):
        raise ValueError("Duplicate normalized text within a split")


def check_split_overlap(*, prototypes: list[str], development: list[str], heldout: list[str],
                        qa_dataset: dict | None) -> dict:
    """Exact normalized overlap across all splits and against reserved QA messages."""
    groups = {"prototypes": prototypes, "development": development, "heldout": heldout}
    norm = {name: {normalized_question(t) for t in texts} for name, texts in groups.items()}
    names = list(groups)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            shared = norm[a] & norm[b]
            if shared:
                raise ValueError(f"Exact overlap between {a} and {b}: {sorted(shared)[:3]}")
    if qa_dataset is not None:
        for name, texts in groups.items():
            check_example_overlap(qa_dataset, texts)
    return {"exact_overlap": "none", "groups": {k: len(v) for k, v in groups.items()},
            "qa_reserved_checked": qa_dataset is not None}


def lexical_similarity_review(groups: dict[str, list[str]], threshold: float = 0.6, top: int = 25) -> list[dict]:
    """Token-Jaccard pairs across different splits for manual semantic-overlap review."""
    entries = [(name, text, set(normalized_question(text).split()))
               for name, texts in groups.items() for text in texts]
    pairs = []
    for i, (na, ta, sa) in enumerate(entries):
        for nb, tb, sb in entries[i + 1:]:
            if na == nb or not sa or not sb:
                continue
            jac = len(sa & sb) / len(sa | sb)
            if jac >= threshold:
                pairs.append({"a_split": na, "a": ta, "b_split": nb, "b": tb, "jaccard": round(jac, 3)})
    pairs.sort(key=lambda p: -p["jaccard"])
    return pairs[:top]


# ------------------------------------------------------------------ metrics
def prediction_record(item_id: str, text: str, gold: str, masked: str | None,
                      decision: IntentDecision | None, error: str | None) -> dict:
    gold = str(L(gold)) if gold != CLARIFICATION else CLARIFICATION
    if decision is None:
        output = "component_error"
    else:
        output = str(decision.label) if decision.status == "decided" else CLARIFICATION
    return {
        "id": item_id, "text": text, "gold": gold, "masked_text": masked, "output": output,
        "status": None if decision is None else decision.status,
        "reason": None if decision is None else decision.reason,
        "scores": None if decision is None else {str(s.label): s.score for s in decision.scores},
        "margin": None if decision is None else decision.margin,
        "classifier_version": None if decision is None else decision.classifier_version,
        "component_error": error,
    }


def compute_metrics(predictions: list[dict]) -> dict:
    # Retain the label names of immutable v1 experiments when replaying them.
    labels = tuple('constructor_season_points' if label == 'constructor_performance' else label
                   for label in LABELS) if any(p['gold'] == 'constructor_season_points' for p in predictions) else LABELS
    n = len(predictions)
    correct = sum(p["output"] == p["gold"] for p in predictions)
    errors = sum(p["output"] == "component_error" for p in predictions)
    clar = sum(p["output"] == CLARIFICATION for p in predictions)
    gold_labels = [g for g in labels if any(p["gold"] == g for p in predictions)]
    matrix = {g: {c: 0 for c in labels + (CLARIFICATION,)} for g in labels}
    for p in predictions:
        if p["gold"] in matrix and p["output"] in matrix[p["gold"]]:
            matrix[p["gold"]][p["output"]] += 1
    unsupported = sum(p["gold"] == "out_of_scope" and p["output"] in labels and p["output"] != "out_of_scope"
                      for p in predictions)
    unnecessary = sum(p["gold"] in labels and p["output"] == CLARIFICATION for p in predictions)
    wrong = sum(p["output"] in labels and p["output"] != p["gold"] for p in predictions)
    per_label = {}
    for label in labels:
        tp = sum(p["gold"] == label and p["output"] == label for p in predictions)
        fp = sum(p["gold"] != label and p["output"] == label for p in predictions)
        fn = sum(p["gold"] == label and p["output"] != label for p in predictions)
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        per_label[label] = {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall}
    return {
        "n": n, "correct": correct, "accuracy": correct / n if n else None,
        "clarifications": clar, "clarification_rate": clar / n if n else None,
        "component_errors": errors, "unsupported_acceptances": unsupported,
        "out_of_scope_items": sum(p["gold"] == "out_of_scope" for p in predictions),
        "unnecessary_clarifications": unnecessary, "wrong_acceptances": wrong,
        "confusion_matrix": {"rows": list(labels), "columns": list(labels) + [CLARIFICATION],
                             "counts": matrix, "row_totals": {g: sum(matrix[g].values()) for g in labels}},
        "gold_labels_present": gold_labels, "per_label": per_label,
    }


# -------------------------------------------------------------- calibration
def threshold_grid(sim_start=0.20, sim_stop=0.90, sim_step=0.01, margin_start=0.0, margin_stop=0.20,
                   margin_step=0.005):
    sims = [round(sim_start + i * sim_step, 4) for i in range(int(round((sim_stop - sim_start) / sim_step)) + 1)]
    margins = [round(margin_start + i * margin_step, 4)
               for i in range(int(round((margin_stop - margin_start) / margin_step)) + 1)]
    return sims, margins


def search_thresholds(scored: list[dict], decide_fn, sims, margins) -> tuple[dict, list[dict]]:
    """``scored`` items: {gold, scores: {label: float}, guard_status, guard_reason}."""
    from f1_assistant.classification.embeddings import Thresholds
    rows = []
    for tau in sims:
        for delta in margins:
            th = Thresholds(min_similarity=tau, min_margin=delta)
            preds = []
            for item in scored:
                d = decide_fn({L(k): v for k, v in item["scores"].items()}, th,
                              guard_status=item["guard_status"], guard_reason=item["guard_reason"])
                out = str(d.label) if d.status == "decided" else CLARIFICATION
                gold = str(L(item["gold"])) if item["gold"] != CLARIFICATION else CLARIFICATION
                preds.append({"gold": gold, "output": out})
            correct = sum(p["gold"] == p["output"] for p in preds)
            wrong = sum(p["output"] in LABELS and p["output"] != p["gold"] for p in preds)
            unnecessary = sum(p["gold"] in LABELS and p["output"] == CLARIFICATION for p in preds)
            rows.append({"min_similarity": tau, "min_margin": delta, "correct": correct,
                         "accuracy": correct / len(preds), "wrong_acceptances": wrong,
                         "unnecessary_clarifications": unnecessary})
    best = min(rows, key=lambda r: (-r["correct"], r["wrong_acceptances"], r["unnecessary_clarifications"],
                                    r["min_similarity"], r["min_margin"]))
    return best, rows


def select_deployment(results: dict[str, dict]) -> dict:
    """results: classifier name -> held-out metrics. Rules win exact ties (simpler)."""
    simplicity = {"rules": 0, "embeddings": 1}
    ranked = sorted(results.items(), key=lambda kv: (-kv[1]["correct"], kv[1]["unsupported_acceptances"],
                                                    kv[1]["unnecessary_clarifications"], simplicity[kv[0]]))
    winner, runner = ranked[0], ranked[1]
    keys = ("correct", "unsupported_acceptances", "unnecessary_clarifications")
    decided_by = next((k for k in keys if winner[1][k] != runner[1][k]), "simplicity_tie_break")
    return {"selected": winner[0], "decided_by": decided_by,
            "ranking": [{"classifier": name, **{k: m[k] for k in keys}, "accuracy": m["accuracy"]}
                        for name, m in ranked],
            "rule": "held-out accuracy; ties -> fewer unsupported acceptances -> fewer unnecessary "
                    "clarifications -> simpler rules"}


# --------------------------------------------------------------- provenance
def sha256_file(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def environment_record() -> dict:
    record = {"python": sys.version.split()[0], "platform": platform.platform()}
    from importlib import metadata
    for package in ("numpy", "torch", "sentence-transformers", "transformers", "neo4j"):
        try:
            record[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            record[package] = None
    return record


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_new_json(path, payload) -> None:
    """Exclusive creation: frozen evaluation artifacts are never overwritten."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
