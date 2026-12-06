"""Stage 6 entry points. Caller owns retrieval, prediction, session state and logs."""
from dataclasses import dataclass

from f1_assistant.contracts import LLMModelId
from .evidence import Snapshot, prediction_snapshot, qa_snapshot
from .fallbacks import REFUSAL, prediction_answer, qa_answer
from .groq_adapter import GenerationCall
from .prompts import PromptTooLarge, build_prompt


@dataclass(frozen=True)
class GenerationOutput:
    status: str
    snapshot: Snapshot | None = None
    calls: tuple[GenerationCall, ...] = ()
    deterministic_answer: str | None = None

    @property
    def llm_results(self):
        return tuple(call.result for call in self.calls) or None


def _generate(snapshot, fallback, models, style, adapter):
    try:
        prompt = build_prompt(snapshot, style)
    except PromptTooLarge as error:
        return GenerationOutput("prompt_too_large", snapshot, deterministic_answer=f"{error} {fallback}")
    calls = tuple(adapter.generate(model, prompt, snapshot, fallback) for model in models)
    if any(call.result.status == "fallback" for call in calls):
        status = "api_fallback"
    else:
        status = "predicted" if snapshot.context["task"] == "prediction" else "answered"
    return GenerationOutput(status, snapshot, calls)


def answer_question(question, understanding, retrieval, models, *, adapter, style="zero_shot"):
    """Pass the exact UnderstandingResult and optional single RetrievalResult for this turn."""
    selected = tuple(LLMModelId(model) for model in models)
    if len(selected) != 2 or selected[0] == selected[1]:
        raise ValueError("Choose two distinct approved language models")
    if understanding.status != "ready":
        if retrieval is not None:
            raise ValueError("Only a ready graph request can carry retrieval evidence")
        if understanding.status == "clarification":
            message = understanding.clarification.question
        elif understanding.status == "prediction_handoff":
            message = understanding.prediction.note
        elif understanding.status == "refused":
            message = REFUSAL
        elif understanding.status == "component_error":
            message = "Input understanding is unavailable."
        else:
            raise ValueError("Unknown input understanding status")
        return GenerationOutput(understanding.status, deterministic_answer=message)
    if (retrieval is None or understanding.template_id != retrieval.template_id
            or understanding.parameters != retrieval.parameters):
        raise ValueError("Supply the retrieval for this resolved request")
    snapshot = qa_snapshot(question, understanding.entities, understanding.semantics, retrieval)
    fallback = qa_answer(snapshot)
    if retrieval.status != "success":
        return GenerationOutput(retrieval.status, snapshot, deterministic_answer=fallback)
    return _generate(snapshot, fallback, selected, style, adapter)


def explain_prediction(result, metadata, model, *, adapter, style="zero_shot", support=(),
                       constructor_id=None, circuit_id=None):
    selected = LLMModelId(model)
    snapshot = prediction_snapshot(result, metadata, support=support, constructor_id=constructor_id,
                                   circuit_id=circuit_id)
    return _generate(snapshot, prediction_answer(snapshot), (selected,), style, adapter)
