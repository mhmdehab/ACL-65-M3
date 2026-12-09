"""Render the report from preserved measurements; never reruns/tunes classifiers."""
from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8"))


def main():
    before = read("evaluation/results/intent-v3-before-classifiers.json")
    first = read("evaluation/results/intent-v3-after-classifiers.json")
    final = read("evaluation/results/intent-v3-release-classifiers.json")
    catalog = read("config/intent-catalog-v3.json")["intents"]
    training = read("config/intent-examples-v3.json")
    test = read("evaluation/datasets/intent-heldout-v3.json")
    validation = read("evaluation/results/intent-v3-validation-complete.json")
    lines = ["# Intent v3 report — 9 December 2026", "",
        "V3 preserves exactly ten public intent names and the M2 graph schema. Training has 120 tagged examples (12 per intent); the frozen test has 120 core questions (12 per intent) plus 12 stateful/entity diagnostics. The v1/v2 examples and original deployment manifest are byte-for-byte unchanged. V3 uses its own deployment manifest, prototype index identity and code hashes.", "",
        "**This is not a complete retrieval implementation.** Fourteen teammate-owned templates remain missing. Strict validation deliberately fails those missing operations and the six-new-family requirement: the requested widening overlaps all five actual M2 verification types, leaving only five wholly new families. These issues are not hidden behind classifier scores.", "",
        "## Intent design", "",
        "Each sub-question below includes training/test counts. Optional entities end in ?. Hops count graph relationship traversals, not language-model calls. Missing operations and precise definitions are in [the template handoff](intent-v3-template-handoff.md).", "",
        "| Intent | PDF category | Entities | Hops | New vs M2 | Sub-questions (train/test) | Total train/test |",
        "|---|---|---|---:|---|---|---|" ]
    for label, spec in catalog.items():
        train_counts = Counter(a["subquestion"] for a in training["annotations"][label])
        test_counts = Counter(a["subquestion"] for a in test["items"] if a["gold_label"] == label)
        subs = "; ".join(f"{sub} {train_counts[sub]}/{test_counts[sub]}" for sub in spec["subquestions"])
        novelty = "New" if spec["wholly_new_vs_m2"] else "Mixed; reuses #" + ", #".join(map(str,spec["m2_queries"]))
        lines.append(f"| `{label}` | {spec['category']} | {', '.join(spec['entities']) or '—'} | {spec['hops']} | {novelty} | {subs} | 12/12 |")
    lines += ["", "The five M2 definitions were read directly from its PDF; `queries.txt` is absent. They cover driver season points/wins; classified-entry constructor reliability; shared-team Hamilton/Bottas finishing comparisons; Monaco starts/average finish/wins before 2020; primary-constructor changes between 2020 and 2021. See [inspection](intent-v3-inspection.md). Novel sub-questions in a mixed family do not make the entire family wholly new. Ten total labels follows M3 page 4, which conflicts with page 3's ten retrieval-type wording.", "",
        "## Live graph and actual execution", "",
        "Read-only inspection found 26,759 Result entries (all with grid, positionOrder and points), 10,494 Qualifying records (3,629 q3 times; 494 races, 1994–2024), 11,371 pit stops (2011–2024), 77 circuits with city/country, and Result→Driver/Constructor/Race→Season membership links. Graph results cover 1950–2024. Status links permit M2 reliability: classified entries have status Finished or beginning +, divided by all Result entries. It is not a mechanical-failure rate.", "",
        "Live smoke checks pass 4/4: Lewis Hamilton has **6 wins** at Silverstone before 2020; Norris has **13 podiums in 24 recorded races** in 2024; Norris has **24 recorded entries** that season; the frozen Piastri-before-1960 case returns `no_data` and the standard no-data answer. Surname Hamilton is genuinely ambiguous with Duncan Hamilton, so the surname-only course question first asks which Hamilton. Choosing Lewis preserves Silverstone and the exclusive before-2020 bound.", "",
        "Qualifying pole means Qualifying.position=1, not race-grid P1. Complete career poles are unavailable outside qualifying coverage. Recorded q3 times are measurable; true Q3 participation without a time is not exactly identifiable. Pit durations are recorded pit-lane intervals (minimum observed 12,897 ms), not stationary wheel-change times. Empty historical pit data cannot be treated as proof of zero stops.", "",
        "Official championship leaders/winners cannot generally be reconstructed: standings/sprint nodes and historical scoring adjustments are absent. V3 supports a GP-only points leader concept and labels official-championship requests unavailable. Tyre compounds/pressures, telemetry, business records and live information are absent. Driver dob/nationality and recorded fastest-lap facts exist; they are never blanket-refused, but their templates are not implemented. No graph schema, creation script, or existing Cypher template changed.", "",
        "## Classification measurements", "",
        "Accuracy counts every abstention as an error; core classification is separate from entity resolution and retrieval. The same two benchmarks were run against the saved pre-task runtime and v3. Thresholds remain 0.70 similarity / 0.01 distinct-label margin, inherited from earlier development calibration. Deployment stays embeddings as a continuity choice made before scoring, even though v3 rules score higher. Re-selecting on this frozen test would reuse evaluation data for selection.", "",
        "| Classifier | Old 60: before | Old 60: final | New 120: before | New 120: first v3 | New 120: corrected v3 |", "|---|---:|---:|---:|---:|---:|" ]
    for name in ("rules", "embeddings_deployed_hybrid", "embeddings_pure_masked", "embeddings_pure_unmasked"):
        def cell(report, dataset):
            m = report["results"][dataset][name]["metrics"]
            return f"{m['correct']}/{m['n']} ({m['accuracy']:.2%})"
        lines.append(f"| {name} | {cell(before,'intent-heldout-v1')} | {cell(final,'intent-heldout-v1')} | {cell(before,'intent-heldout-v3')} | {cell(first,'intent-heldout-v3')} | {cell(final,'intent-heldout-v3')} |")
    lines += ["", "**Old-set regression is real and retained.** Raw old accuracy drops from 53→49/60 for rules and 58→45/60 for the deployed embedding hybrid. Two old podium labels now belong to the season-summary family; old out-of-scope labels for fastest lap and pole are also invalid under the audited graph scope. Other errors include gains phrasing, entry-list phrasing and prediction confidence. These are not all explained by label changes. Passing the 44 application flows does not prove broad behavior is unchanged.", "",
        "The deployed embedding classifier already used shared subject-aware statistical rules; v3 retains those overrides. Pure masked/unmasked cosine experiments are shown separately. Masking substantially improves this benchmark, but the same author wrote both splits, so these figures are not independent human generalization estimates. A future separate benchmark and development set should address residual language coverage without feeding frozen test phrases into prototypes.", "",
        "First v3 scoring exposed a sprint-exclusion false refusal and a supported-fastest-lap fall-through hazard. A subsequent manual conversation check found a cached-family change on season-podium follow-ups. Four safety/state corrections were logged, without changing any training/test text, gold label, lexical intent rule or threshold. The corrected result is post-inspection regression evidence, not a fresh unbiased estimate. See [amendments](intent-v3-amendments.md). The core also includes Brabham, which can denote a driver or constructor, and Prost, which can be cross-kind; those intended gold labels do not eliminate the need to clarify entity type. This is a benchmark ambiguity to adjudicate in a future version, not silently relabel now.", "",
        "## Confusion matrices", "",
        "Rows are gold labels; columns are predictions. `?` is clarification. DSS=driver_season_summary, DP=driver_podiums, CP=constructor_performance, H2H=teammate_head_to_head, RP=race_podium, GFG=grid_finish_gains, PIT=fastest_pit_stops, SD=season_drivers, OOS=out_of_scope, PRED=podium_prediction. All row totals are retained; there were no component errors.", "" ]
    abbr = dict(zip(["driver_season_summary","driver_podiums","constructor_performance","teammate_head_to_head","race_podium","grid_finish_gains","fastest_pit_stops","season_drivers","out_of_scope","podium_prediction","clarification"], ["DSS","DP","CP","H2H","RP","GFG","PIT","SD","OOS","PRED","?"]))
    for dataset in ("intent-heldout-v1", "intent-heldout-v3"):
        for runtime_name, report in (("Before", before), ("Final", final)):
            for name in ("rules", "embeddings_deployed_hybrid"):
                matrix = report["results"][dataset][name]["metrics"]["confusion_matrix"]
                columns = matrix["columns"]
                lines += [f"### {dataset} — {runtime_name} — {name}", "",
                          "| Gold / predicted | " + " | ".join(abbr[c] for c in columns) + " |",
                          "|---|" + "---:|"*len(columns)]
                for gold in matrix["rows"]:
                    lines.append("| " + abbr[gold] + " | " + " | ".join(str(matrix["counts"][gold][c]) for c in columns) + " |")
                lines.append("")
    lines += ["## Every final misclassification", "",
              "The machine reports additionally retain every pre-change and first-run prediction/error, scores, margins and masked text, including both pure embedding experiments. No error cases were removed.", ""]
    for dataset in ("intent-heldout-v1", "intent-heldout-v3"):
        for name in ("rules", "embeddings_deployed_hybrid"):
            lines += [f"### {dataset} — {name}", "", "| ID | Question | Gold → output |", "|---|---|---|"]
            for row in final["results"][dataset][name]["misclassifications"]:
                lines.append(f"| {row['id']} | {row['text']} | {abbr[row['gold']]} → {abbr[row['output']]} |")
            lines.append("")
    lines += ["## Validation and regressions", "",
        f"Strict validator: {len(validation['checks'])-len(validation['errors'])}/{len(validation['checks'])} checks pass. It exits **1**, because `six_wholly_new_vs_m2` and `all_required_retrieval_operations_implemented` are unmet. All category, multihop, multi-entity, per-intent/sub-question coverage, balance, hash/freeze, exact overlap and refusal/threshold checks pass. No train/test pair has token-Jaccard ≥0.60; this is a lexical check, not proof of semantic independence. All v1/v2 preservation hashes match.", "",
        "Pytest: before **418 tests + 72 subtests** passed; final **439 tests + 72 subtests** pass, with the same two encoder deprecation warnings. Fifteen obsolete assertions were updated for the required family/refusal changes; engine-information refusal remains. The original 44-case offline/live flows pass **44/44 before and after**. A temporary race-count-rule regression (38/44) was fixed before benchmark scoring, and its evidence is retained. Following the logged safety corrections, the live flows again pass 44/44 and the new live smoke checks pass 4/4. An additional regression test preserves the season-podium family on year-only follow-ups.", "" ]
    for name, report in final["diagnostics"].items():
        lines.append(f"Stateful/entity diagnostics — {name}: **{report['passed']}/{report['total']}**.")
        for row in report["cases"]:
            if not row["passed"]:
                lines.append(f"- `{row['id']}`: expected known family {row['expected']['gold_label']}; actual {row['actual_status']}/{row['effective_intent']} ({row['reason']}). It still safely asks for clarification, but does not retain a provisional race_podium family.")
    lines += ["", "The optional LLM intent prompt is built from the same v3 descriptions and one example per sub-question, with strict label parsing. The existing application has no LLM intent-classifier path: its LLMs generate grounded answers. No third classifier accuracy or live LLM classification call is claimed. The prompt builder is available for a future integration; generation behavior is unchanged.", "",
        "## Reproduce and hand off", "", "```powershell",
        r".\.venv\Scripts\python.exe scripts/inspect_intent_graph.py --output evaluation/results/new-graph-audit.json",
        r".\.venv\Scripts\python.exe scripts/validate_intent_v3.py --output evaluation/results/new-validation.json",
        r".\.venv\Scripts\python.exe scripts/evaluate_intent_v3.py --output evaluation/results/new-comparison.json",
        r".\.venv\Scripts\python.exe scripts/check_intent_v3_live.py --output evaluation/results/new-live-smoke.json",
        r".\.venv\Scripts\python.exe -m pytest -q", "```", "",
        "Use new output filenames: authoring, audit and evaluation tools create files exclusively. Do not rerun authoring to overwrite the frozen set. Validation's exit 1 is intentional until the handoff and novelty conflict are resolved. The exact pre-change uncommitted runtime/config snapshot remains locally under ignored `.cache/intent-v3-before`; its hashes and outputs are preserved in the before-classifiers report. Historical published v1 numbers are not substituted for measurements of the actual pre-task v2 working tree.", "",
        "[Final machine comparison](../evaluation/results/intent-v3-release-classifiers.json) · [Before comparison](../evaluation/results/intent-v3-before-classifiers.json) · [First v3 comparison](../evaluation/results/intent-v3-after-classifiers.json) · [Validation](../evaluation/results/intent-v3-validation-complete.json) · [Live smoke](../evaluation/results/intent-v3-live-smoke.json) · [Template contracts](intent-v3-template-handoff.md) · [Frozen hashes](../evaluation/datasets/intent-v3-freeze.json)", "",
        "Changes are grouped by the six requested steps on Milestone3. A separate prerequisite commit preserves the relevant pre-existing uncommitted constructor revision that v3 depends on; unrelated user edits remain unstaged. No remote push or schema mutation was performed.", "" ]
    if (ROOT/'docs/template-completion.md').exists():
        lines[2:2] = ['Historical first-phase report. All missing templates described here have since been implemented and verified; see [the current template-completion report](template-completion.md).', '']
    (ROOT/"docs/intent-v3-report.md").write_text("\n".join(lines), encoding="utf-8")
    print("Rendered docs/intent-v3-report.md")


if __name__ == "__main__":
    main()
