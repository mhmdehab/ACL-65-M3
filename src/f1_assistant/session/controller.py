"""UI-independent orchestration. One execution for each caller-issued request ID."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from f1_assistant.classification.understanding import ConversationContext
from .records import TurnLog
from f1_assistant.llm.generation import answer_question
from .logging import PersistenceError


@dataclass
class Session:
    session_id: str = field(default_factory=lambda: str(uuid4()))
    context: ConversationContext = field(default_factory=ConversationContext)
    pending: object = None
    prediction_handoff: object = None
    turns: dict = field(default_factory=dict)
    understanding: dict = field(default_factory=dict)
    unsaved: set = field(default_factory=set)
    persistence_error: str | None = None

    def record(self, turn, store):
        self.turns[turn.turn_id] = turn
        self.unsaved.add(turn.turn_id)
        self.save(store)

    def save(self, store):
        try:
            for turn_id in tuple(self.unsaved):
                store.append(self.turns[turn_id])
                self.unsaved.remove(turn_id)
            self.persistence_error = None
        except PersistenceError as error:
            self.persistence_error = str(error)


def chat(state, message, request_id, models, *, understanding, retriever, adapter, store,
         style="zero_shot"):
    if request_id in state.turns:
        return state.turns[request_id]
    result = understanding.understand(message, context=state.context, pending=state.pending,
                                     request_id=request_id)
    retrieval = retriever.retrieve(result.template_id, **result.parameters) if result.status == "ready" else None
    output = answer_question(message, result, retrieval, models, adapter=adapter, style=style)
    turn = TurnLog(timestamp=datetime.now(timezone.utc), session_id=state.session_id,
        turn_id=request_id, message=message, status=output.status, intent=result.decision,
        entities=result.entities, clarification=result.clarification, retrieval=retrieval,
        llm_results=output.llm_results, deterministic_answer=output.deterministic_answer,
        evidence=output.snapshot.reference if output.snapshot else None)
    if result.pending_disposition in ("completed", "superseded"):
        state.pending = None
    if result.status == "clarification":
        state.pending = result.clarification
    if result.proposed_context is not None and (
            result.status == "prediction_handoff" or retrieval and retrieval.status != "database_error"):
        state.context = result.proposed_context
    if result.status == "prediction_handoff":
        state.prediction_handoff = result.prediction
    state.understanding[request_id] = result
    state.record(turn, store)
    return turn
