"""Append the completed, measured LLM comparison to the standalone report."""
import argparse
import json
from pathlib import Path


def fraction(metric):
    return f"{metric['rate']:.2%} ({metric['passed']}/{metric['n']})" if metric["n"] else "Not measured"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    audit = json.loads(args.audit.read_text(encoding="utf-8"))
    if any(row["status"] == "pending" for row in audit["responses"]):
        raise SystemExit("The live comparison still has pending responses")
    original = args.report.read_text(encoding="utf-8")
    if "\n## LLM comparison\n" in original:
        raise SystemExit("The report already contains the LLM comparison")
    models = ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
    lookup = {(row["model"], row["style"]): row for row in audit["summary"]}
    groups = [lookup[(model, style)] for model in models for style in ["zero_shot", "few_shot"]]
    paired = len(audit["paired_case_ids"])
    paired_qa = groups[0]["correctness"]["n"]
    paired_refusal = groups[0]["refusal"]["n"]
    paired_prediction = groups[0]["fidelity"]["n"]
    lines = [
        "## LLM comparison", "", "### Experimental setup", "",
        "Three models were evaluated through Groq: `openai/gpt-oss-20b`, `openai/gpt-oss-120b` and `qwen/qwen3.8-27b`. Each model received the same question, retrieved context and serialized prompt within a prompt style. Both zero-shot and few-shot prompting were evaluated; the few-shot prompts added fictional worked examples while retaining the current case's evidence.", "",
        f"The comparison covers **{paired} completed cases: {paired_qa} QA cases, {paired_refusal} refusal cases and {paired_prediction} prediction forms**. Each case was answered by all three models using both prompt styles, giving **{paired*6} model responses**. All quality, latency and token-usage results below use these same cases. No synthetic answers are used in these results.", "",
        "The generation configuration used temperature 0 and a maximum of 4,096 completion tokens. Cases and prompts were frozen before generation. The 11 prediction forms used saved logistic regression, histogram gradient boosting and shallow neural network models. They include predicted podium and non-podium outcomes across six distinct driver/race combinations at the 2022 Saudi Arabian Grand Prix. SHAP contributions were computed for the scored rows, and supporting graph facts were restricted to dates strictly before the race.", "",
        "### Metric definitions", "",
        "Quality was measured with deterministic evidence checks. Two lexical feature-matching flags in this comparison were reviewed by the assistant against the supplied SHAP evidence and resolved as valid paraphrases. These figures are automatic audit results with that limited assistant adjudication, not independent human ratings:", "",
        "- **Answer correctness:** all requested QA names and numeric values must appear in the answer. Accents and numeric formatting are normalized. For season-entry lists, counts must be associated with the corresponding driver, including grouped lists. This measures requested-fact coverage; it does not guarantee that every sentence attaches every number to the correct statistic.",
        "- **Faithfulness:** extracted numerical claims and recognized driver/constructor names are checked against the supplied context. Displayed rounding, percentages, pit-duration conversions, collection sizes and verified odds/log-odds transformations are accepted. List indices and hypothetical follow-up offers are excluded. This check can miss unsupported prose or names outside the source catalog, so a passing result is not proof that the entire answer is faithful.",
        "- **Out-of-scope refusal:** the four benchmark-only refusal questions must receive a refusal without unsupported numeric or recognized-entity additions. These evaluate the LLM separately from the application's deterministic refusal path.",
        "- **Explanation fidelity:** the strongest supplied positive local feature and strongest supplied negative local feature must each be named with the correct direction. Missing positive or negative groups are omitted from that requirement. The check uses feature names, plain-language aliases, signed values and nearby direction words; it does not assess every feature claim or causal wording.",
        "- **Latency and tokens:** means use each completed response once. Latency is the measured wall time from the generation request to the completed answer. Input and output token counts are the provider's measurements. Completion counts include reasoning tokens where the provider includes them.", "",
        "Each quality entry below gives the pass rate and its numerator/denominator. Correctness is measured on the 43 QA cases, refusal on the four refusal cases, fidelity on the 11 prediction forms, and faithfulness across all 58 cases.", "",
        "### Quality results", "",
        "| Model | Prompt style | Answer correctness | Faithfulness | Out-of-scope refusal | Explanation fidelity |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in groups:
        lines.append("| `"+row["model"]+"` | "+row["style"].replace("_", "-")+" | "+" | ".join(fraction(row[m]) for m in ["correctness","faithfulness","refusal","fidelity"])+" |")
    lines.extend(["", "### Mean latency and token usage", "",
                  "| Model | Prompt style | Compared responses | Mean latency (s) | Mean input tokens | Mean output tokens |",
                  "| --- | --- | ---: | ---: | ---: | ---: |"])
    for row in groups:
        latency = row["latency_ms"]["mean"]
        lines.append(f"| `{row['model']}` | {row['style'].replace('_','-')} | {row['compared']} | {latency/1000:.3f} | {row['input_tokens']['mean']:.1f} | {row['output_tokens']['mean']:.1f} |")
    lines.extend(["", "### Observed errors and limitations", "",
                  "The evaluation exposed unsupported additions alongside correct requested facts. A few-shot GPT-OSS 20B answer about Red Bull's 2010 points introduced a numerical championship scoring schedule absent from its supplied evidence. A few-shot GPT-OSS 120B answer correctly stated Mercedes' 15 wins in 2019 but gave a coverage start in 2020, contradicting the supplied 2019 scope. These examples show why reproducing the requested number and avoiding unsupported additions are separate checks.", "",
                  "Prediction explanations also exposed a scale error: a zero-shot GPT-OSS 120B answer for Carlos Sainz treated the probability threshold of 0.235 as a log-odds value and converted it to about 56%. The supplied threshold was already a probability, equivalent to 23.5%. Naming the correct local features does not prevent this type of explanation error.", "",
                  "The benchmark uses authored questions rather than an independent sample of real users. Prediction explanations cover one Grand Prix, and the automatic checks measure specific aspects of correctness and grounding rather than complete semantic quality. In particular, the fidelity rate concerns the strongest contribution of each sign; it is not a human judgment of explanation fluency, completeness or causal language. Those limitations should be retained when interpreting differences between models and prompt styles.", ""])
    args.report.write_text(original.rstrip()+"\n\n"+"\n".join(lines),encoding="utf-8")
    print(f"Appended measured LLM comparison: {paired} completed cases and {paired*6} responses; six model/style groups.")


if __name__ == "__main__":
    main()
