"""Version 2 turn record extends the frozen Stage 1 contract without changing it.

The deployed classifier checks the original contracts.py byte hash. Keeping this
additive application schema separate preserves that deployment and QA evidence.
"""
from dataclasses import dataclass, field, fields
from typing import Literal
from f1_assistant.contracts import TurnLog as BaseTurnLog, EvidenceReference, RetrievalResult


@dataclass(frozen=True, kw_only=True)
class TurnLog(BaseTurnLog):
    status: Literal["answered", "clarification", "refused", "no_data", "database_error",
                    "api_fallback", "prediction_handoff", "predicted", "validation_error",
                    "prompt_too_large", "component_error"]
    evidence: EvidenceReference | None = None
    supporting_retrievals: tuple[RetrievalResult, ...] | None = None
    schema_version: str = field(default="2", init=False)

    def __post_init__(self):
        if self.status in ("prompt_too_large", "component_error"):
            if self.llm_results is not None or not self.deterministic_answer:
                raise ValueError("Skipped generation requires a deterministic answer and null LLM results")
            if self.status == "component_error" and (self.retrieval is not None or self.prediction is not None):
                raise ValueError("Component errors cannot carry executed evidence")
            # Validate all remaining original invariants without mutating a frozen record.
            values = {f.name: getattr(self, f.name) for f in fields(BaseTurnLog) if f.init}
            values["status"] = "answered"
            BaseTurnLog(**values)
        else:
            super().__post_init__()
