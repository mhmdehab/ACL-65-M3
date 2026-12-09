"""Validate the frozen v3 data and PDF rules; unmet requirements exit nonzero."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
LABELS = {"driver_season_summary", "driver_podiums", "teammate_head_to_head", "race_podium",
          "grid_finish_gains", "fastest_pit_stops", "season_drivers", "constructor_performance",
          "out_of_scope", "podium_prediction"}
CATEGORIES = {"Driver performance", "Constructor performance", "Head-to-head", "Race and circuit facts",
              "Qualifying and grid", "Pit stops and strategy", "Season and history"}


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def normalized(text):
    import unicodedata
    text = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", text))


def validate():
    catalog = read("config/intent-catalog-v3.json")["intents"]
    training = read("config/intent-examples-v3.json")
    heldout = read("evaluation/datasets/intent-heldout-v3.json")
    freeze = read("evaluation/datasets/intent-v3-freeze.json")
    errors, checks = [], {}

    def check(name, passed, details=None):
        checks[name] = dict(passed=bool(passed), details=details)
        if not passed:
            errors.append(name)

    check("exact_ten_unchanged_names", set(catalog) == set(training["examples"]) == LABELS and len(catalog) >= 10)
    check("all_seven_categories", CATEGORIES <= {v["category"] for v in catalog.values()})
    check("four_different_subquestions_per_intent", all(len(v["subquestions"]) >= 4 for v in catalog.values()))
    check("three_multihop_families", sum(v["hops"] >= 2 for v in catalog.values()) >= 3)
    check("two_multi_entity_families", sum(len(v["entities"]) >= 2 for v in catalog.values()) >= 2)
    new = [k for k, v in catalog.items() if v["wholly_new_vs_m2"]]
    check("six_wholly_new_vs_m2", len(new) >= 6, dict(count=len(new), labels=new,
        interpretation="Families with any overlap with the five actual M2 verification queries are mixed, not wholly new."))
    train_counts = {k: len(v) for k, v in training["examples"].items()}
    check("balanced_training", set(train_counts) == LABELS and set(train_counts.values()) == {12}, train_counts)
    check("subquestion_tags_match_training", all(
        [v["text"] for v in training["annotations"][k]] == training["examples"][k]
        and all(v["subquestion"] in catalog[k]["subquestions"] for v in training["annotations"][k])
        for k in LABELS))
    items = heldout["items"]
    test_counts = Counter(i["gold_label"] for i in items)
    check("balanced_test_at_least_80_and_four_per_label", len(items) >= 80 and set(test_counts) == LABELS
          and len(set(test_counts.values())) == 1 and min(test_counts.values()) >= 4, dict(test_counts))
    check("all_subquestions_in_both_splits", all(
        set(catalog[k]["subquestions"]) <= {a["subquestion"] for a in training["annotations"][k]}
        and set(catalog[k]["subquestions"]) <= {a["subquestion"] for a in items if a["gold_label"] == k}
        for k in LABELS))
    ids = [i["id"] for i in items + heldout["diagnostics"]]
    check("unique_ids", len(ids) == len(set(ids)))
    train = [t for values in training["examples"].values() for t in values]
    test = [i["text"] for i in items]
    check("no_normalized_duplicates", len({normalized(t) for t in train}) == len(train)
          and len({normalized(t) for t in test}) == len(test))
    overlap = set(map(normalized, train)) & set(map(normalized, test + [i["text"] for i in heldout["diagnostics"]]))
    check("zero_train_test_overlap", not overlap, sorted(overlap))
    historical = []
    for path in ("config/intent-examples-v1.json", "config/intent-examples-v2.json"):
        historical.extend(t for values in read(path)["examples"].values() for t in values)
    for path in ("evaluation/datasets/intent-heldout-v1.json", "evaluation/datasets/intent-development-v1.json"):
        historical.extend(i["text"] for i in read(path)["items"])
    for path in ROOT.glob("evaluation/datasets/qa-integration-v*.json"):
        historical.extend(t["message"] for c in json.loads(path.read_text(encoding="utf-8"))["cases"] for t in c["turns"])
    reused = set(map(normalized, train + test)) & set(map(normalized, historical))
    check("no_exact_reuse_of_legacy_examples_or_reserved_questions", not reused, sorted(reused))
    changed = [p for p, digest in freeze["sha256"].items() if hashlib.sha256((ROOT/p).read_bytes()).hexdigest() != digest]
    check("frozen_hashes_and_preserved_v1_v2", not changed, changed)
    check("freeze_has_change_log", freeze["frozen_before_scoring"] and isinstance(freeze["amendments"], list))
    # Jaccard is a review signal, not proof of semantic independence.
    near = []
    for a in train:
        sa = set(normalized(a).split())
        for b in test:
            sb = set(normalized(b).split())
            score = len(sa & sb) / len(sa | sb)
            if score >= .6:
                near.append(dict(training=a, test=b, jaccard=round(score, 3)))
    from f1_assistant.retrieval.templates import TEMPLATES
    from f1_assistant.retrieval.extended_templates import COLUMNS
    from f1_assistant.entities.operation_profiles import PROFILES
    missing = {k: {sub: op["template_id"] for sub, op in v["subquestions"].items()
                   if op['template_id'] is not None and op['template_id'] not in TEMPLATES}
               for k, v in catalog.items()}
    missing = {k:v for k,v in missing.items() if v}
    check("all_required_retrieval_operations_implemented", not missing, missing)
    check('all_extended_templates_have_resolution_and_output_contracts', set(COLUMNS) == set(PROFILES)
          and set(COLUMNS) <= set(TEMPLATES), sorted(COLUMNS))
    # Directly check runtime refusal evidence and embedding threshold behavior.
    from f1_assistant.classification.capabilities import capability_guard
    from f1_assistant.classification.embeddings import decide, Thresholds
    from f1_assistant.contracts import IntentLabel as L
    oos = training["examples"]["out_of_scope"] + [i["text"] for i in items if i["gold_label"] == "out_of_scope"]
    check("all_oos_has_explicit_absence_evidence", all(capability_guard(normalized(t)).status == "unsupported" for t in oos))
    check("supported_facts_never_blanket_refused", all(capability_guard(t).status == "pass" for t in (
        "pole position", "recorded q3 times", "constructor reliability", "average finish at circuit",
        "driver nationality", "driver birthday", "fastest lap time", "gp only points leader")))
    check("no_similarity_only_refusal", decide({L.OUT_OF_SCOPE:1., L.RACE_PODIUM:0.}, Thresholds(.7,.01)).status == "clarification")
    check("minimum_score_and_margin", all(decide(scores, Thresholds(.7,.01)).status == "clarification" for scores in (
        {L.RACE_PODIUM:.69,L.DRIVER_PODIUMS:.1}, {L.RACE_PODIUM:.9,L.DRIVER_PODIUMS:.899})))
    check("diagnostics_cover_context_and_missing_data", len(heldout["diagnostics"]) >= 10
          and any(i.get("previous") for i in heldout["diagnostics"])
          and any(i.get("live_expected") == "no_data" for i in heldout["diagnostics"]))
    return dict(passed=not errors, errors=errors, checks=checks, near_overlap_review=near,
        limitations="Metadata checks cannot prove genuinely different semantics or independent authorship. Catalog and high-similarity pairs require review. Known M2 novelty conflict and teammate template backlog must remain visible.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = validate()
    if args.output:
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
            handle.write("\n")
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
