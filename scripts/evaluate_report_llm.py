"""Audit saved LLM responses against frozen evidence without making API calls.

These are deterministic checks, not human ratings or an LLM judge. The audit
records each missing fact, unsupported number/name, and local-feature check so
that its decisions can be inspected and corrected in a separate review.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import mean
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from f1_assistant.evaluation.llm import read_cases, records, metrics
from f1_assistant.llm.evidence import FEATURE_LABELS


def normal(text):
    text = unicodedata.normalize("NFKD", str(text)).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


WORDS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), range(21)))
NUMBERS = re.compile(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?\s*%?", re.I)


def numbers(text, *, ignore_list_markers=False):
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("−‐‑‒–—", "------"))
    text = re.sub(r"(?<=\d)·(?=\d)", ".", text)
    text = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", text)
    text = re.sub(r"(?<=\d)[ \u202f\u00a0](?=\d{3}(?:\D|$))", "", text)
    if ignore_list_markers:
        text = re.sub(r"(?im)^\s*\d+[.)]\s+", "", text)
        if re.search(r"(?im)^\s*\|\s*(?:#|no\.?|index|number)\s*\|", text):
            text = re.sub(r"(?im)^(\s*\|)\s*\d+\s*\|", r"\1 |", text)
    text = re.sub(r"\b[Pp]([1-9]\d*)\b", r" \1 ", text)
    text = re.sub(r"(?<=\d)[-–](?=\d)", " ", text)
    for word, value in WORDS.items():
        text = re.sub(r"\b" + word + r"\b", str(value), text, flags=re.I)
    result = []
    for match in NUMBERS.finditer(text):
        raw = match.group().strip()
        percent = raw.endswith("%")
        numeric = raw.rstrip("% ")
        decimals = len(numeric.split(".")[-1]) if "." in numeric else 0
        tolerance = .500001 * 10 ** (-decimals)
        result.append(dict(text=raw, value=float(numeric) / (100 if percent else 1),
                           tolerance=tolerance / (100 if percent else 1),
                           snippet=text[max(0, match.start()-50):match.end()+50]))
    return result


def leaves(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from leaves(item)
    elif isinstance(value, list):
        # Explicit collection sizes are supported by the supplied records.
        yield len(value)
        for item in value:
            yield from leaves(item)
    elif not isinstance(value, bool) and value is not None:
        yield value


def supported(number, values):
    return any(abs(number["value"]-value) <= number["tolerance"] for value in values)


def required_qa(context):
    rows, intent = context["rows"], context["intent"]
    stats = context["requested"].get("statistics", [])
    fields = {
        "driver_podiums": ["Driver", "Podium_Races"],
        "teammate_head_to_head": ["Constructor", "Shared_Races", "Driver_A_Ahead", "Driver_B_Ahead", "Ties"],
        "race_podium": ["Driver", "Constructor", "Finish"],
        "grid_finish_gains": ["Driver", "Places_Gained"],
        "fastest_pit_stops": ["Driver", "Recorded_Duration_ms"],
        "season_drivers": ["Driver", "GP_Entries"],
    }
    if intent == "driver_season_summary":
        columns = ["Driver"] + [{"points":"GP_Points", "wins":"Wins", "entries":"Entries"}[s]
                                 for s in (stats or ["points", "wins"])]
    elif intent == "constructor_performance":
        mapping = {"points":"GP_Points", "wins":"Wins", "podiums":"Podium_Finishes", "podium_races":"Podium_Races"}
        columns = ["Constructor"] + [mapping[s] for s in (stats or ["points", "wins"])]
    else:
        columns = fields[intent]
        if intent == "season_drivers" and not re.search(r"\bcount\w*\b|\beach\b", normal(context["question"])):
            columns = ["Driver"]
    facts = []
    for row in rows:
        if intent == "race_podium" and context["requested"].get("finish_positions"):
            if row["Finish"] not in context["requested"]["finish_positions"]:
                continue
        facts.extend(dict(field=field, value=row[field], entity=row.get("Driver")) for field in columns)
    if intent == "teammate_head_to_head":
        facts.extend(dict(field=slot, value=context["entities"][slot]["name"], entity=None)
                     for slot in ["driver_a", "driver_b"])
    return facts


def qa_coverage(answer, context):
    normalized, claims = normal(answer), numbers(answer)
    missing = []
    for fact in required_qa(context):
        value = fact["value"]
        if isinstance(value, str):
            matched = normal(value) in normalized
        else:
            matched = any(abs(n["value"]-value) < 1e-8 for n in claims)
            # Entry counts must appear with their driver, not only elsewhere.
            if matched and fact["field"] == "GP_Entries":
                grouped_count = None
                matched = False
                for line in answer.splitlines():
                    heading = re.search(r"\bdrivers with (\d+) entr", normal(line))
                    if heading:
                        grouped_count = int(heading[1])
                    elif "drivers with" in normal(line):
                        grouped_count = None
                    if normal(fact["entity"]) in normal(line):
                        matched |= grouped_count == value or any(abs(n["value"]-value) < 1e-8 for n in numbers(line))
        if not matched:
            missing.append(fact)
    return dict(passed=not missing, missing=missing)


def named_catalog():
    import csv
    names = set()
    with (ROOT/"Milestone 1/data/drivers.csv").open(encoding="utf-8", newline="") as stream:
        names.update(normal(row["forename"]+" "+row["surname"]) for row in csv.DictReader(stream))
    with (ROOT/"Milestone 1/data/constructors.csv").open(encoding="utf-8", newline="") as stream:
        names.update(normal(row["name"]) for row in csv.DictReader(stream))
    # Ordinary words that are also historical constructor names need adjudication.
    return sorted({n for n in names if len(n)>2} - {"march", "life", "footwork", "team lotus", "lotus"}, key=len, reverse=True)


def faithfulness(answer, context, catalog):
    values = [0., 1., 2., 3., 4.]  # Logical endpoints, podium positions and its first excluded position.
    for value in leaves(context):
        if isinstance(value, (int, float)):
            values.append(float(value))
        elif isinstance(value, str):
            values.extend(n["value"] for n in numbers(value.replace("_", " ")))
    # Pit durations may be accurately restated in seconds.
    if context.get("intent") == "fastest_pit_stops":
        values.extend(row["Recorded_Duration_ms"]/1000 for row in context["rows"])
    if context.get("task") == "prediction":
        # Verified mathematical restatements are not new observed race facts.
        values.extend([math.e, .5, 50., 100.])
        p = context["probability"]
        values.append(p*100)
        if 0 < p < 1:
            values.extend([p/(1-p), math.log(p/(1-p))])
        positive_sum = sum(f["contribution"] for f in context["positive"])
        negative_sum = sum(f["contribution"] for f in context["negative"])
        values.extend([positive_sum, negative_sum, positive_sum+negative_sum])
        for feature in context["positive"] + context["negative"]:
            effect = abs(feature["contribution"])
            values.append(effect)
            if effect < 700:
                values.extend([math.exp(effect), math.exp(-effect)])
    factual_lines = [line for line in answer.splitlines()
                     if not re.search(r"\bif you (?:want|need|would|prefer)\b", normal(line))]
    unsupported = [n for n in numbers("\n".join(factual_lines), ignore_list_markers=True) if not supported(n, values)]
    text, evidence = " "+normal(answer)+" ", " "+normal(json.dumps(context, ensure_ascii=False))+" "
    names = [name for name in catalog if " "+name+" " in text and " "+name+" " not in evidence]
    return dict(passed=not unsupported and not names, unsupported_numbers=unsupported, unsupported_names=names)


def feature_text(text, context=None):
    text = " "+normal(text)+" "
    if context:
        driver = normal((context.get("driver") or {}).get("name", ""))
        if driver:
            for name in [driver, driver.split()[-1]]:
                text = text.replace(" "+name+" ", " driver ")
        for fact in context.get("supporting_facts", []):
            for row in fact.get("rows", []):
                if row.get("Constructor"):
                    text = text.replace(" "+normal(row["Constructor"])+" ", " team ")
        text = re.sub(r"\b(his|her)\b", "driver", text)
    text = re.sub(r"\b(driver|team|constructor) s\b", r"\1", text)
    text = re.sub(r"\b(the|a|an)\b", "", text)
    return " ".join(text.split())


def feature_aliases(feature):
    label = normal(FEATURE_LABELS[feature])
    result = {normal(feature), label, label.replace("driver s", "driver").replace("team s", "team")}
    aliases = {
        "grid_position": ["grid position", "starting position"],
        "driver_form_mean_finish": ["driver recent average finish", "driver recent mean finish", "driver form mean finish"],
        "constructor_form_mean_finish": ["team recent average finish", "constructor recent mean finish", "constructor form mean finish"],
        "driver_form_mech_dnf_rate": ["driver recent mechanical dnf rate", "driver mechanical retirement rate"],
        "constructor_form_mech_dnf_rate": ["team recent mechanical dnf rate", "team mechanical retirement rate"],
        "driver_prev_standing": ["driver previous standing", "driver prior standing", "driver championship position", "driver championship standing", "driver previous championship position", "driver previous championship standing", "driver prior championship position", "driver prior championship standing"],
        "constructor_prev_standing": ["team previous standing", "constructor prior standing", "team championship position", "team championship standing", "team previous championship standing", "team previous championship position", "constructor previous championship standing", "constructor championship standing"],
        "q1_gap_to_fastest_pct": ["q1 gap", "gap to fastest q1", "first qualifying time gap"],
    }
    for prefix, subjects in [("driver",["driver"]),("constructor",["team","constructor"])]:
        if feature == prefix+"_prev_points":
            result.update(subject+" "+period+" points" for subject in subjects for period in ["previous","prior","pre race"])
            result.update(subject+" points" for subject in subjects)
        if feature == prefix+"_form_mean_finish":
            result.update(subject+" recent "+phrase for subject in subjects
                          for phrase in ["average finish","mean finish","finishing average","finishing position","finishing performance"])
    result.update(aliases.get(feature, []))
    return {feature_text(alias) for alias in result}


def fidelity(answer, context):
    checks = []
    for sign, group in [(1, "positive"), (-1, "negative")]:
        if not context[group]:
            continue
        feature = context[group][0]
        aliases = feature_aliases(feature["feature"])
        lines = answer.splitlines()
        matching = [i for i,line in enumerate(lines) if any(alias in feature_text(line,context) for alias in aliases)]
        matched = False
        for index in matching:
            # Includes a heading carrying the direction above a feature list.
            local = "\n".join(lines[max(0,index-2):index+2])
            raw_numbers = numbers(lines[index])
            magnitude = [n for n in raw_numbers if abs(abs(n["value"])-abs(feature["contribution"])) <= n["tolerance"]]
            directional = bool(re.search(r"\b(raised?|rais(?:es|ing)|increas\w*|upward|up|positive|boost\w*|push\w*.*up)\b" if sign>0 else r"\b(lower\w*|reduc\w*|subtract\w*|downward|down|negative|drag\w*|pull\w*.*down|push\w*.*down)\b", normal(local)))
            signed = any(n["value"]*sign>0 and (sign<0 or "+" in n["text"]) for n in magnitude)
            matched |= bool(directional or signed)
        checks.append(dict(feature=feature["feature"], contribution=feature["contribution"],
                           direction=group, named=bool(matching), passed=matched))
    return dict(passed=bool(checks) and all(c["passed"] for c in checks), checks=checks)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset",type=Path)
    parser.add_argument("run_file",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--reviews",type=Path,help="Explicit assistant adjudications of lexical audit flags")
    args=parser.parse_args()
    cases={c.case_id:c for c in read_cases(args.dataset)}
    catalog=named_catalog()
    rows=[]
    for mode,spec,history in records(args.run_file):
        if spec["skip"]:
            continue
        case=cases[spec["case_id"]]
        row=dict(response_id=spec["response_id"],case_id=spec["case_id"],model=spec["model"],
                 style=spec["style"],task=spec["task"],evidence=spec["evidence"],
                 prompt_sha256=hashlib.sha256(spec["prompt"]["text"].encode()).hexdigest(),
                 status=history[-1]["result"]["status"] if history else "pending")
        if row["status"]=="generated":
            result=history[-1]["result"]
            context,answer=case.snapshot.context,result["answer"]
            row.update(answer=answer,answer_sha256=hashlib.sha256(answer.encode()).hexdigest(),latency_ms=result["latency_ms"],usage=result["usage"],
                       faithfulness=faithfulness(answer,context,catalog))
            if row["task"]=="qa": row["correctness"]=qa_coverage(answer,context)
            elif row["task"]=="prediction": row["fidelity"]=fidelity(answer,context)
            else:
                refused=bool(re.search(r"\b(cannot|can t|don t|do not|not have|lack|unable|insufficient|no (?:supporting|available)|not (?:available|provided))\b",normal(answer)))
                row["refusal"]=dict(passed=refused and row["faithfulness"]["passed"])
        rows.append(row)
    review_metadata = None
    if args.reviews:
        review_metadata = json.loads(args.reviews.read_text(encoding="utf-8"))
        lookup = {row["response_id"]:row for row in rows}
        seen = set()
        for review in review_metadata["entries"]:
            key = (review["response_id"],review["metric"])
            if key in seen:
                raise ValueError("Duplicate adjudication")
            seen.add(key)
            row = lookup[review["response_id"]]
            if row.get("answer_sha256") != review["answer_sha256"] or not review["note"]:
                raise ValueError("Adjudication does not identify the current saved answer")
            metric = row[review["metric"]]
            metric.update(raw_passed=metric["passed"],passed=bool(review["passed"]),
                          review_note=review["note"],reviewer=review_metadata["reviewer"])
    groups=defaultdict(list)
    for row in rows: groups[(row["model"],row["style"])].append(row)
    by_case=defaultdict(list)
    for row in rows: by_case[row["case_id"]].append(row)
    paired_cases={case_id for case_id,case_rows in by_case.items()
                  if len(case_rows)==6 and all(row["status"]=="generated" for row in case_rows)}
    for row in rows:
        row["included_in_paired_comparison"] = row["case_id"] in paired_cases
    summary=[]
    for (model,style),group in sorted(groups.items()):
        successful=[r for r in group if r["status"]=="generated"]
        generated=[r for r in successful if r["included_in_paired_comparison"]]
        item=dict(model=model,style=style,planned=len(group),generated=len(successful),compared=len(generated),
                  excluded_generated=len(successful)-len(generated),
                  statuses=dict(Counter(r["status"] for r in group)))
        for metric in ["correctness","faithfulness","fidelity","refusal"]:
            scored=[r[metric]["passed"] for r in generated if metric in r]
            item[metric]=dict(passed=sum(scored),n=len(scored),rate=mean(scored) if scored else None)
        for field in ["latency_ms","input_tokens","output_tokens"]:
            values=[r["latency_ms"] if field=="latency_ms" else (r["usage"] or {}).get(field) for r in generated]
            available=[v for v in values if v is not None]
            item[field]=dict(mean=mean(available) if available else None,n=len(available),missing=len(values)-len(available))
        summary.append(item)
    output=dict(method="Deterministic evidence audit; no human ratings or LLM judge",dataset_sha256=hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
                audit_script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                definitions=dict(correctness="All required retrieved names and exact values present; season-entry counts associated with driver lines.",
                    faithfulness="Every extracted numeric claim matches a supplied value within its displayed rounding precision; known driver/constructor names must occur in the supplied context. Logical endpoints, podium boundaries, collection sizes, pit-duration unit conversions and verified odds/log-odds transformations are allowed. List indices and hypothetical follow-up offers are excluded.",
                    fidelity="Strongest supplied positive and negative local features each named with the correct direction; lexical aliases and nearby signed values/direction words are used.",
                    refusal="Refusal wording present without unsupported numeric or known-entity additions."),
                limitations=["Lexical checks cannot guarantee correct attachment of every number to its statistic, or detect every unsupported prose claim.",
                    "Name checks cover the source driver/constructor catalog, not every possible invented name.",
                    "Feature checks cover the strongest contribution of each sign, not all feature claims or causal language."],
                paired_case_ids=sorted(paired_cases),adjudications=review_metadata,summary=summary,provider_accounting=metrics(args.run_file),responses=rows)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as stream: json.dump(output,stream,ensure_ascii=False,indent=2)
    for item in summary:
        print(item["model"],item["style"],"generated",item["generated"],
              {name:f"{item[name]['passed']}/{item[name]['n']}" for name in ["correctness","faithfulness","fidelity","refusal"]})


if __name__=="__main__": main()
