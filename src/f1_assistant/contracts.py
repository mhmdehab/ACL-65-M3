"""Shared application records; independent of UI, providers, and model libraries.

Only structural and plan-defined invariants belong here. Data-derived feature
bounds, semantic availability rules, routing, and inference belong in their
own modules. Construct records with normalized Python values, never credentials
or raw Neo4j objects. See docs/contracts.md for the interchange conventions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
import math
from typing import Literal

type JSONValue = None | bool | int | float | str | list[JSONValue] | dict[str, JSONValue]
type QueryValue = JSONValue | date | list[QueryValue] | dict[str, QueryValue]


class IntentLabel(StrEnum):
    DRIVER_SEASON_SUMMARY = "driver_season_summary"
    DRIVER_PODIUMS = "driver_podiums"
    CONSTRUCTOR_PERFORMANCE = "constructor_performance"
    TEAMMATE_HEAD_TO_HEAD = "teammate_head_to_head"
    RACE_PODIUM = "race_podium"
    GRID_FINISH_GAINS = "grid_finish_gains"
    FASTEST_PIT_STOPS = "fastest_pit_stops"
    SEASON_DRIVERS = "season_drivers"
    OUT_OF_SCOPE = "out_of_scope"
    PODIUM_PREDICTION = "podium_prediction"

    @classmethod
    def _missing_(cls, value):
        # Read historical logs/evaluations without adding an eleventh label.
        if value == "constructor_season_points":
            return cls.CONSTRUCTOR_PERFORMANCE


class MLModelId(StrEnum):
    """Exact keys inspected in the final M1 inference bundle."""

    LOGISTIC_REGRESSION = "Logistic regression"
    HISTOGRAM_GRADIENT_BOOSTING = "Histogram gradient boosting"
    NEURAL_NETWORK = "Shallow neural network (early stopping)"


class LLMModelId(StrEnum):
    """Approved IDs from the plan; account availability is checked separately."""

    GPT_OSS_20B = "openai/gpt-oss-20b"
    GPT_OSS_120B = "openai/gpt-oss-120b"
    QWEN = "qwen/qwen3.8-27b"


# Exact feature_columns order verified against all three saved pipelines.
FEATURE_NAMES: tuple[str, ...] = (
    "grid_position", "pit_lane_start",
    "has_quali_record", "grid_penalty", "q1_gap_to_fastest_pct", "q1_time_missing",
    "driver_prev_points", "driver_prev_standing", "driver_prev_wins",
    "driver_standing_available", "constructor_prev_points",
    "constructor_prev_standing", "constructor_prev_wins",
    "constructor_standing_available", "driver_form_races",
    "driver_form_podium_rate", "driver_form_mean_finish",
    "driver_form_mech_dnf_rate", "constructor_form_races",
    "constructor_form_podium_rate", "constructor_form_mean_finish",
    "constructor_form_mech_dnf_rate", "is_home",
)
BINARY_FEATURES = frozenset({
    "pit_lane_start", "has_quali_record", "q1_time_missing",
    "driver_standing_available", "constructor_standing_available", "is_home",
})
RATE_FEATURES = frozenset({
    "driver_form_podium_rate", "driver_form_mech_dnf_rate",
    "constructor_form_podium_rate", "constructor_form_mech_dnf_rate",
})
FORM_COUNT_FEATURES = frozenset({"driver_form_races", "constructor_form_races"})
INTEGER_FEATURES = BINARY_FEATURES | FORM_COUNT_FEATURES | frozenset({
    "grid_position", "grid_penalty", "driver_prev_standing", "driver_prev_wins",
    "constructor_prev_standing", "constructor_prev_wins",
})

type EntitySource = Literal["message", "cache"]
type EntitySlot = Literal["driver", "driver_a", "driver_b", "constructor", "circuit", "race"]
type FeatureSource = Literal["chat", "historical_pre_race", "training_default", "user_edit"]


def _finite(name: str, value: int | float) -> None:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite Python number")


def _choice(name: str, value: str, choices: tuple[str, ...]) -> None:
    if value not in choices:
        raise ValueError(f"{name} must be one of {choices}")


def _count(name: str, value: int) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")


@dataclass(frozen=True, kw_only=True)
class IntentScore:
    label: IntentLabel
    score: float

    def __post_init__(self) -> None:
        IntentLabel(self.label)
        _finite("intent score", self.score)


@dataclass(frozen=True, kw_only=True)
class IntentDecision:
    classifier_id: str
    classifier_version: str
    status: Literal["decided", "clarification"]
    label: IntentLabel | None
    reason: str
    scores: tuple[IntentScore, ...] = ()
    margin: float | None = None

    def __post_init__(self) -> None:
        _choice("intent status", self.status, ("decided", "clarification"))
        if self.label is not None:
            IntentLabel(self.label)
        if self.status == "decided" and self.label is None:
            raise ValueError("A decided intent requires a label")
        if len({score.label for score in self.scores}) != len(self.scores):
            raise ValueError("Intent scores must represent distinct labels")
        if self.margin is not None:
            _finite("intent margin", self.margin)
            if self.margin < 0:
                raise ValueError("Intent margin cannot be negative")


@dataclass(frozen=True, kw_only=True)
class TimeScope:
    """One time restriction; cutoff_date is exclusive for pre-race evidence."""

    kind: Literal["season", "year_range", "career", "before_date"]
    source: EntitySource
    season: int | None = None
    start_year: int | None = None
    end_year: int | None = None
    cutoff_date: date | None = None

    def __post_init__(self) -> None:
        _choice("scope kind", self.kind, ("season", "year_range", "career", "before_date"))
        _choice("scope source", self.source, ("message", "cache"))
        present = (self.season is not None, self.start_year is not None,
                   self.end_year is not None, self.cutoff_date is not None)
        expected = {
            "season": (True, False, False, False),
            "year_range": (False, True, True, False),
            "career": (False, False, False, False),
            "before_date": (False, False, False, True),
        }
        if present != expected[self.kind]:
            raise ValueError("Time scope fields must match exactly one scope kind")
        for year in (self.season, self.start_year, self.end_year):
            if year is not None and (type(year) is not int or not 1 <= year <= 9999):
                raise ValueError("Scope years must be valid calendar years")
        if self.kind == "year_range" and self.start_year > self.end_year:
            raise ValueError("Year range must be ordered")
        if self.cutoff_date is not None and type(self.cutoff_date) is not date:
            raise ValueError("cutoff_date must be a Python date")


@dataclass(frozen=True, kw_only=True)
class EntityRef:
    canonical_id: int
    name: str
    source: EntitySource

    def __post_init__(self) -> None:
        _choice("entity source", self.source, ("message", "cache"))
        if type(self.canonical_id) is not int:
            raise ValueError("Entity IDs must be canonical integer graph IDs")


@dataclass(frozen=True, kw_only=True)
class RaceRef(EntityRef):
    race_date: date

    def __post_init__(self) -> None:
        super().__post_init__()
        if type(self.race_date) is not date:
            raise ValueError("race_date must be a Python date")


@dataclass(frozen=True, kw_only=True)
class UnresolvedEntity:
    """Keep all candidates, including ambiguous driver replacement slots."""

    mention: str
    slots: tuple[EntitySlot, ...]
    reason: Literal["missing", "ambiguous"]
    candidates: tuple[EntityRef, ...] = ()

    def __post_init__(self) -> None:
        _choice("unresolved reason", self.reason, ("missing", "ambiguous"))
        if not self.slots:
            raise ValueError("An unresolved entity requires at least one target slot")
        for slot in self.slots:
            _choice("entity slot", slot,
                    ("driver", "driver_a", "driver_b", "constructor", "circuit", "race"))


@dataclass(frozen=True, kw_only=True)
class ResolvedEntities:
    driver: EntityRef | None = None
    driver_a: EntityRef | None = None
    driver_b: EntityRef | None = None
    constructor: EntityRef | None = None
    circuit: EntityRef | None = None
    race: RaceRef | None = None
    scope: TimeScope | None = None
    unresolved: tuple[UnresolvedEntity, ...] = ()


@dataclass(frozen=True, kw_only=True)
class ClarificationRequest:
    """A pending processing step, never an additional intent label."""

    request_id: str
    original_message: str
    question: str
    decision: IntentDecision
    entities: ResolvedEntities
    missing_fields: tuple[str, ...]


@dataclass(frozen=True, kw_only=True)
class EvidenceNode:
    """key is an explicit evidence-local identifier, not a driver object."""

    key: str
    labels: tuple[str, ...]
    properties: dict[str, JSONValue]


@dataclass(frozen=True, kw_only=True)
class EvidenceEdge:
    key: str
    source: str
    target: str
    relationship: str
    properties: dict[str, JSONValue] = field(default_factory=dict)


@dataclass(frozen=True, kw_only=True)
class EvidenceGraph:
    nodes: tuple[EvidenceNode, ...]
    edges: tuple[EvidenceEdge, ...]

    def __post_init__(self) -> None:
        keys = {node.key for node in self.nodes}
        if len(keys) != len(self.nodes):
            raise ValueError("Evidence node keys must be unique")
        if len({edge.key for edge in self.edges}) != len(self.edges):
            raise ValueError("Evidence edge keys must be unique")
        if any(edge.source not in keys or edge.target not in keys for edge in self.edges):
            raise ValueError("Evidence edges must reference supplied nodes")


@dataclass(frozen=True, kw_only=True)
class RetrievalScope:
    requested: TimeScope | None
    description: str
    coverage_start: date | None
    coverage_end: date | None
    observation_count: int | None
    truncated: bool = False
    total_matching_rows: int | None = None
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for name in ("observation_count", "total_matching_rows"):
            value = getattr(self, name)
            if value is not None:
                _count(name, value)
        if (self.coverage_start is not None and self.coverage_end is not None
                and self.coverage_start > self.coverage_end):
            raise ValueError("Coverage dates must be ordered")


@dataclass(frozen=True, kw_only=True)
class RetrievalResult:
    retrieval_id: str
    template_id: str
    query: str
    parameters: dict[str, QueryValue]
    status: Literal["success", "no_data", "database_error"]
    rows: tuple[dict[str, JSONValue], ...]
    scope: RetrievalScope
    graph: EvidenceGraph | None = None

    def __post_init__(self) -> None:
        _choice("retrieval status", self.status, ("success", "no_data", "database_error"))
        if len(self.rows) > 100:
            raise ValueError("Retrieval rows exceed the 100-row display ceiling")
        if self.status == "success":
            if not self.rows or self.scope.observation_count in (None, 0):
                raise ValueError("Successful retrieval requires rows and observed evidence")
        else:
            if self.rows or self.graph is not None:
                raise ValueError("Failed or empty retrieval cannot contain evidence")
            expected = 0 if self.status == "no_data" else None
            if self.scope.observation_count != expected:
                raise ValueError("No-data and database-error observation counts must differ")


@dataclass(frozen=True, kw_only=True)
class FeatureProvenance:
    source: FeatureSource
    detail: str
    imputed: bool = False

    def __post_init__(self) -> None:
        _choice("feature source", self.source,
                ("chat", "historical_pre_race", "training_default", "user_edit"))
        if not self.detail.strip():
            raise ValueError("Feature provenance requires a source description")


@dataclass(frozen=True, kw_only=True)
class FeatureValue:
    name: str
    value: int | float
    provenance: FeatureProvenance

    def __post_init__(self) -> None:
        if self.name not in FEATURE_NAMES:
            raise ValueError(f"Unknown prediction feature: {self.name}")
        _finite(self.name, self.value)
        if self.name in INTEGER_FEATURES and int(self.value) != self.value:
            raise ValueError(f"{self.name} must be integer-valued")
        if self.name in BINARY_FEATURES and self.value not in (0, 1):
            raise ValueError(f"{self.name} must be 0 or 1")
        if self.name in RATE_FEATURES and not 0 <= self.value <= 1:
            raise ValueError(f"{self.name} must be between 0 and 1")
        if self.name in FORM_COUNT_FEATURES and not 0 <= self.value <= 3:
            raise ValueError(f"{self.name} must be between 0 and 3")


@dataclass(frozen=True, kw_only=True)
class ValidationIssue:
    field: str
    code: str
    message: str


@dataclass(frozen=True, kw_only=True)
class PredictionRequest:
    """Complete numeric row; population/bounds checks and user review precede scoring."""

    request_id: str
    model_id: MLModelId
    scenario: Literal["historical", "hypothetical"]
    features: tuple[FeatureValue, ...]
    driver: EntityRef | None = None
    race: RaceRef | None = None
    cutoff_date: date | None = None

    def __post_init__(self) -> None:
        MLModelId(self.model_id)
        _choice("prediction scenario", self.scenario, ("historical", "hypothetical"))
        if tuple(feature.name for feature in self.features) != FEATURE_NAMES:
            raise ValueError("Prediction requires all 23 features in the saved bundle order")
        if self.cutoff_date is not None and type(self.cutoff_date) is not date:
            raise ValueError("cutoff_date must be a Python date")
        if self.scenario == "historical" and (
                self.driver is None or self.race is None or self.cutoff_date is None):
            raise ValueError("Historical predictions require driver, race, and cutoff date")
        if self.race is not None and self.cutoff_date != self.race.race_date:
            raise ValueError("A known race requires its date as the pre-race cutoff")


@dataclass(frozen=True, kw_only=True)
class SHAPExplanation:
    """Contributions use original feature order and log-odds, never percentages."""

    feature_names: tuple[str, ...]
    base_value: float
    contributions: tuple[float, ...]
    model_output_log_odds: float
    method: Literal["linear", "tree", "permutation"]
    background_id: str
    model_artifact_hash: str
    units: Literal["log_odds"] = "log_odds"

    def __post_init__(self) -> None:
        _choice("SHAP method", self.method, ("linear", "tree", "permutation"))
        if self.units != "log_odds":
            raise ValueError("SHAP units must be log_odds")
        if self.feature_names != FEATURE_NAMES or len(self.contributions) != 23:
            raise ValueError("SHAP contributions must follow all 23 original features")
        for value in (self.base_value, self.model_output_log_odds, *self.contributions):
            _finite("SHAP value", value)
        if abs(self.base_value + math.fsum(self.contributions)
               - self.model_output_log_odds) > 1e-4:
            raise ValueError("SHAP additivity exceeds the M1 tolerance of 1e-4")


@dataclass(frozen=True, kw_only=True)
class PredictionResult:
    request: PredictionRequest
    probability: float
    threshold: float
    predicted_podium: bool
    explanation: SHAPExplanation

    def __post_init__(self) -> None:
        for name in ("probability", "threshold"):
            value = getattr(self, name)
            _finite(name, value)
            if not 0 <= value <= 1:
                raise ValueError(f"{name} must be between 0 and 1")
        if type(self.predicted_podium) is not bool:
            raise ValueError("predicted_podium must be boolean")
        if self.predicted_podium != (self.probability >= self.threshold):
            raise ValueError("Predicted class must use probability >= stored threshold")


@dataclass(frozen=True, kw_only=True)
class ObservedOutcome:
    """Display-only outcome of the original event, excluded from prediction evidence."""

    driver_id: int
    race_id: int
    actual_finish: int
    source: str


@dataclass(frozen=True, kw_only=True)
class EvidenceReference:
    snapshot_id: str
    content_hash: str
    retrieval_id: str | None = None
    prediction_request_id: str | None = None


@dataclass(frozen=True, kw_only=True)
class PromptRecord:
    version: str
    style: Literal["zero_shot", "few_shot"]
    text: str
    generation_settings: dict[str, JSONValue]

    def __post_init__(self) -> None:
        _choice("prompt style", self.style, ("zero_shot", "few_shot"))


@dataclass(frozen=True, kw_only=True)
class TokenUsage:
    """None means unavailable; values must come from the provider."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    reasoning_tokens: int | None = None
    total_tokens: int | None = None

    def __post_init__(self) -> None:
        for name in ("input_tokens", "output_tokens", "reasoning_tokens", "total_tokens"):
            value = getattr(self, name)
            if value is not None:
                _count(name, value)


@dataclass(frozen=True, kw_only=True)
class LLMResult:
    provider: Literal["groq"]
    model_id: LLMModelId
    prompt: PromptRecord
    evidence: tuple[EvidenceReference, ...]
    answer: str
    status: Literal["generated", "fallback"]
    latency_ms: float | None
    usage: TokenUsage | None
    cache_hit: bool = False
    error_message: Literal["API connection error"] | None = None

    def __post_init__(self) -> None:
        if self.provider != "groq":
            raise ValueError("Only the approved Groq provider is supported")
        LLMModelId(self.model_id)
        _choice("LLM status", self.status, ("generated", "fallback"))
        if self.latency_ms is not None:
            _finite("latency_ms", self.latency_ms)
            if self.latency_ms < 0:
                raise ValueError("Latency cannot be negative")
        if self.cache_hit and self.latency_ms is not None:
            raise ValueError("Cache hits must not claim newly measured inference latency")
        expected = "API connection error" if self.status == "fallback" else None
        if self.error_message != expected:
            raise ValueError("API failures must use only the specified connection-error text")


@dataclass(frozen=True, kw_only=True)
class TurnLog:
    """One turn; comparison answers share the single retrieval/evidence snapshot."""

    timestamp: datetime
    session_id: str
    turn_id: str
    message: str
    status: Literal[
        "answered", "clarification", "refused", "no_data", "database_error",
        "api_fallback", "prediction_handoff", "predicted", "validation_error",
    ]
    intent: IntentDecision | None = None
    entities: ResolvedEntities | None = None
    clarification: ClarificationRequest | None = None
    retrieval: RetrievalResult | None = None
    prediction: PredictionResult | None = None
    observed_outcome: ObservedOutcome | None = None
    llm_results: tuple[LLMResult, ...] | None = None
    deterministic_answer: str | None = None
    validation_issues: tuple[ValidationIssue, ...] | None = None
    schema_version: str = field(default="1", init=False)

    def __post_init__(self) -> None:
        _choice("turn status", self.status, (
            "answered", "clarification", "refused", "no_data", "database_error",
            "api_fallback", "prediction_handoff", "predicted", "validation_error",
        ))
        if self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None:
            raise ValueError("Turn timestamps must include a timezone")
        if self.status == "refused" or (
                self.intent is not None and self.intent.label == IntentLabel.OUT_OF_SCOPE):
            if self.retrieval is not None or self.llm_results is not None:
                raise ValueError("Live refusals must skip retrieval and LLM generation")
        if self.status == "no_data" and self.llm_results is not None:
            raise ValueError("No-data turns must skip LLM generation")
        if self.retrieval is not None and self.llm_results:
            for result in self.llm_results:
                linked_ids = {ref.retrieval_id for ref in result.evidence
                              if ref.retrieval_id is not None}
                if linked_ids != {self.retrieval.retrieval_id}:
                    raise ValueError("Chat answers must link to this turn's shared retrieval")
            snapshots = {tuple(result.evidence) for result in self.llm_results}
            if len(snapshots) > 1:
                raise ValueError("Chat answers must share identical evidence references")
            first_prompt = self.llm_results[0].prompt
            if any(result.prompt != first_prompt for result in self.llm_results[1:]):
                raise ValueError("Chat comparisons must use the same prompt and settings")
