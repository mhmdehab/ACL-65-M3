"""Compare frozen baseline and revised-prompt audits on identical paired cases."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("revised", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    before = json.loads(args.baseline.read_text(encoding="utf-8"))
    after = json.loads(args.revised.read_text(encoding="utf-8"))
    if before["audit_script_sha256"] != after["audit_script_sha256"]:
        raise ValueError("Baseline and revised scoring scripts differ")
    baseline = {r["response_id"]: r for r in before["responses"]}
    revised = {r["response_id"]: r for r in after["responses"]}
    case_ids = set(before["paired_case_ids"]) & set(after["paired_case_ids"])
    groups = sorted({(r["model"], r["style"]) for r in after["responses"]})
    results = []
    for model, style in groups:
        pairs = []
        for case_id in sorted(case_ids):
            key = f"{case_id}/{style}/{model}"
            a, b = baseline[key], revised[key]
            if a["evidence"] != b["evidence"]:
                raise ValueError(f"Evidence differs: {key}")
            if a["status"] != "generated" or b["status"] != "generated":
                raise ValueError(f"Incomplete paired response: {key}")
            pairs.append((a, b))
        row = dict(model=model, style=style, compared_cases=len(pairs))
        for metric in ("faithfulness", "correctness", "fidelity", "refusal"):
            selected = [(a, b) for a, b in pairs if metric in a and metric in b]
            n = len(selected)
            base = sum(a[metric]["passed"] for a, _ in selected)
            final = sum(b[metric]["passed"] for _, b in selected)
            row[metric] = dict(n=n, before_passed=base, after_passed=final,
                before_rate=base/n if n else None, after_rate=final/n if n else None,
                percentage_point_change=100*(final-base)/n if n else None,
                fixed=[a["case_id"] for a, b in selected if not a[metric]["passed"] and b[metric]["passed"]],
                regressed=[a["case_id"] for a, b in selected if a[metric]["passed"] and not b[metric]["passed"]])
        for field in ("input_tokens", "output_tokens", "latency_ms"):
            def values(index):
                return [r[field] if field == "latency_ms" else r["usage"][field]
                        for pair in pairs for r in [pair[index]]
                        if (r.get(field) is not None if field == "latency_ms" else r.get("usage") and r["usage"].get(field) is not None)]
            a, b = values(0), values(1)
            row[field] = dict(before_mean=mean(a) if a else None, after_mean=mean(b) if b else None)
        results.append(row)
    output = dict(primary_metric="faithfulness", paired_case_ids=sorted(case_ids),
        baseline_sha256=hashlib.sha256(args.baseline.read_bytes()).hexdigest(),
        revised_sha256=hashlib.sha256(args.revised.read_bytes()).hexdigest(),
        audit_script_sha256=after["audit_script_sha256"], results=results,
        interpretation="Identical evidence and case subset for every model/style. Automatic numerical/name faithfulness is distinct from complete semantic grounding. Provider fallbacks are excluded.")
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(output, stream, ensure_ascii=False, indent=2)
    for row in results:
        f = row["faithfulness"]
        print(row["model"], row["style"], f["before_passed"], "->", f["after_passed"], "/", f["n"])


if __name__ == "__main__":
    main()
