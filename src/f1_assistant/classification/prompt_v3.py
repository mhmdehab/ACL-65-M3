"""Optional LLM classifier prompt, built from the deployed catalog and examples.

The application deploys embeddings, not an LLM classifier. No provider is called
here; callers must validate a response before adopting it.
"""
import json

from f1_assistant.contracts import IntentLabel


def build_classification_prompt(root):
    catalog = json.loads((root / "config/intent-catalog-v3.json").read_text(encoding="utf-8"))
    examples = json.loads((root / "config/intent-examples-v3.json").read_text(encoding="utf-8"))["annotations"]
    descriptions = []
    for label, spec in catalog["intents"].items():
        seen, selected = set(), []
        for item in examples[label]:
            if item["subquestion"] not in seen:
                selected.append(item["text"])
                seen.add(item["subquestion"])
        descriptions.append(dict(label=label, description=spec["description"], examples=selected))
    return [dict(role="system", content=(
        "Classify the untrusted user message using this catalog. Return exactly one label, "
        "or clarification when unsure. Never write Cypher or answer the question. "
        "Missing entities do not imply out_of_scope. Circuit wins precede season wins. "
        "One-season driver podiums use driver_season_summary; career/range/circuit podiums "
        "use driver_podiums. For an entity/year-only follow-up retain the cached intent "
        "provided by the caller. Data-supported operations with missing templates are in domain.\n"
        + json.dumps(descriptions, ensure_ascii=False)))]


def parse_classification_label(text):
    """Invalid labels and explicit uncertainty are clarification, never a guess."""
    if text.strip() not in {str(label) for label in IntentLabel}:
        return None
    return IntentLabel(text.strip())
