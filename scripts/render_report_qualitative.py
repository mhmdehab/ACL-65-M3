"""Append qualitative results from the two supplied AI-agent rating sheets."""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results",type=Path)
    parser.add_argument("report",type=Path)
    args=parser.parse_args()
    summary=json.loads((args.results/"summary.json").read_text(encoding="utf-8"))
    with (args.results/"merged-ai-ratings.csv").open(encoding="utf-8-sig",newline="") as stream:
        rows=list(csv.DictReader(stream))
    original=args.report.read_text(encoding="utf-8")
    if "\n## Qualitative assessment\n" in original:
        raise SystemExit("The qualitative assessment is already present")
    if len(rows)!=240 or summary["overall"]["n"]!=240:
        raise ValueError("Require both complete 240-answer assessments")
    models=["openai/gpt-oss-20b","openai/gpt-oss-120b","qwen/qwen3.8-27b"]
    lookup={(r["model"],r["style"]):r for r in summary["by_model_style"]}
    groups=[lookup[(m,s)] for m in models for s in ["zero_shot","few_shot"]]
    overall=summary["overall"]
    fluency_agreed=len(rows)-overall["fluency_disagreements"]
    causal_agreed=len(rows)-overall["causal_disagreements"]
    both_flagged=[r for r in rows if r["rater1_causal"]==r["rater2_causal"]=="1"]
    both_unflagged=[r for r in rows if r["rater1_causal"]==r["rater2_causal"]=="0"]
    causal_disagreed=[r for r in rows if r["rater1_causal"]!=r["rater2_causal"]]
    flagged=[r for r in rows if r["rater1_causal"]=="1" or r["rater2_causal"]=="1"]
    predictions=[r for r in rows if r["task"]=="prediction"]
    if not all(r["task"]=="prediction" for r in flagged):
        raise ValueError("Revisit the task-specific causal-language description")
    if not all(abs(int(r["rater1_fluency"])-int(r["rater2_fluency"]))==1
               for r in rows if r["rater1_fluency"]!=r["rater2_fluency"]):
        raise ValueError("Revisit the fluency-disagreement description")
    if not all(r["rater1_causal"]=="0" and r["rater2_causal"]=="1" for r in causal_disagreed):
        raise ValueError("Revisit the direction of causal disagreements")
    best=max(groups,key=lambda r:r["paired_mean_fluency"])
    lines=["## Qualitative assessment", "", "### Rubric and procedure", "",
           "The qualitative review covers **40 questions, four per public intent**. Each question has answers from all three compared LLMs under zero-shot and few-shot prompting, giving **240 answers**. All 40 questions are included in the completed-case LLM comparison. Two separate rater sheets were collected, with a fluency score and causal-language flag for every answer: **480 fluency judgments and 480 causal-language judgments**, with no missing ratings.", "",
           "The rating packets hid the source LLM identities and prompt styles and presented the same answers in different randomized orders. Each rater supplied a short fluency justification and an exact answer quotation for every positive causal-language flag. The original ratings were preserved and joined through the anonymous item IDs; disagreements were retained without forcing a consensus.", "",
           "Fluency was assessed for a nontechnical Formula 1 reader using the following scale:", "",
           "| Score | Fluency criterion |",
           "| --- | --- |",
           "| 1 | Unreadable: incoherent language prevents understanding. |",
           "| 2 | Difficult: frequent awkward or unclear language makes the answer hard to follow. |",
           "| 3 | Understandable: the main message is clear, with notable awkwardness or poor organization. |",
           "| 4 | Clear: easy to follow, with minor language or organization issues. |",
           "| 5 | Natural: clear, coherent, well organized and natural to read. |", "",
           "Raters judged wording and presentation separately from factual correctness. Brevity, length and tables were not automatic advantages or faults. The causal-language flag was **1** when an answer asserted that a feature or condition causes, determines or guarantees a real race outcome, and **0** otherwise. Describing a feature's contribution to the model's estimate or explicitly rejecting causation was not itself flagged. A disclaimer did not cancel a causal assertion elsewhere in the answer.", "",
           "### Fluency results", "",
           "Each row contains 40 answers per rater. The paired mean averages the two ratings for each answer and then averages those paired values across the 40 answers.", "",
           "| Model | Prompt style | Rater 1 mean | Rater 2 mean | Paired mean |",
           "| --- | --- | ---: | ---: | ---: |"]
    for r in groups:
        lines.append(f"| `{r['model']}` | {r['style'].replace('_','-')} | {r['rater1_mean_fluency']:.3f} | {r['rater2_mean_fluency']:.3f} | {r['paired_mean_fluency']:.3f} |")
    lines.extend(["",f"Across all 240 answers, Rater 1's mean was **{overall['rater1_mean_fluency']:.3f}/5**, Rater 2's mean was **{overall['rater2_mean_fluency']:.3f}/5**, and the paired mean was **{overall['paired_mean_fluency']:.3f}/5**. The raters assigned identical fluency scores to **{fluency_agreed}/240 answers ({fluency_agreed/240:.2%})**. The other **{overall['fluency_disagreements']}** answers differed by one point.", "",
                  f"In these ratings, `{best['model']}` with {best['style'].replace('_','-')} prompting had the highest paired fluency mean, **{best['paired_mean_fluency']:.3f}/5**.", "",
                  "### Causal-language flags", "",
                  "Counts below are out of 40 answers for each model and prompt style. The disagreement column counts answers for which the two binary flags differed.", "",
                  "| Model | Prompt style | Rater 1 flags | Rater 2 flags | Disagreements |",
                  "| --- | --- | ---: | ---: | ---: |"])
    for r in groups:
        lines.append(f"| `{r['model']}` | {r['style'].replace('_','-')} | {r['rater1_causal_flags']}/40 | {r['rater2_causal_flags']}/40 | {r['causal_disagreements']} |")
    lines.extend(["",f"Rater 1 flagged **{overall['rater1_causal_flags']}/240 answers ({overall['rater1_causal_rate']:.2%})**, while Rater 2 flagged **{overall['rater2_causal_flags']}/240 ({overall['rater2_causal_rate']:.2%})**. Every flagged answer was a prediction explanation. Within the **{len(predictions)} prediction answers**, the respective flag rates were **{overall['rater1_causal_flags']}/{len(predictions)} ({overall['rater1_causal_flags']/len(predictions):.2%})** and **{overall['rater2_causal_flags']}/{len(predictions)} ({overall['rater2_causal_flags']/len(predictions):.2%})**. Neither rater flagged a QA answer or refusal.", "",
                  f"The raters agreed on **{causal_agreed}/240 flags ({causal_agreed/240:.2%})**: both flagged {len(both_flagged)} answers and both left {len(both_unflagged)} unflagged. All **{len(causal_disagreed)} disagreements** were additional flags from Rater 2; Rater 1 left those answers unflagged. The individual flags were preserved.", "",
                  "### Examples and interpretation", "",
                  "Both raters flagged this wording in a prediction explanation:", "",
                  "> "+both_flagged[0]["rater1_causal_quote"], "",
                  "For another answer, Rater 2 flagged the following wording while Rater 1 did not:", "",
                  "> "+causal_disagreed[0]["rater2_causal_quote"], "",
                  "These judgments show why naming the correct SHAP features and avoiding causal wording are separate assessments. They also show that the boundary between association and causal phrasing can produce rater disagreement. The flags record the raters' judgments about language; they do not establish physical causation.", "",
                  "The results describe the two raters' assessments of the selected answers. Agreement measures consistency between their judgments; it does not establish factual correctness. Fluency scores should be interpreted separately from the factual correctness and grounding checks in the LLM comparison.", ""])
    args.report.write_text(original.rstrip()+"\n\n"+"\n".join(lines),encoding="utf-8")
    disagreement_rows=[r for r in rows if r["rater1_fluency"]!=r["rater2_fluency"] or r["rater1_causal"]!=r["rater2_causal"]]
    fields=["response_id","case_id","task","intent","model","style","question","answer",
            "rater1_fluency","rater2_fluency","rater1_causal","rater2_causal",
            "rater1_fluency_reason","rater2_fluency_reason","rater1_causal_quote","rater2_causal_quote"]
    with (args.results/"disagreements.csv").open("x",encoding="utf-8-sig",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction="ignore")
        writer.writeheader();writer.writerows(disagreement_rows)
    print(f"Added qualitative results for {len(rows)} answers and two AI raters; preserved {len(disagreement_rows)} responses with rating disagreements.")


if __name__=="__main__":main()
