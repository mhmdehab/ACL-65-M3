"""Editable drafts, measured bounds and M1 availability semantics; no inference."""
from dataclasses import dataclass, field
import math
from uuid import uuid4

import pandas as pd

from f1_assistant.contracts import (
    FEATURE_NAMES, INTEGER_FEATURES, FeatureProvenance, FeatureValue,
    PredictionRequest, ValidationIssue,
)


def unavailable(values):
    missing = set()
    if values.get("q1_time_missing") == 1:
        missing.add("q1_gap_to_fastest_pct")
    for subject in ("driver", "constructor"):
        if values.get(f"{subject}_standing_available") == 0:
            missing.add(f"{subject}_prev_standing")
        if values.get(f"{subject}_form_races") == 0:
            missing.update(f"{subject}_form_{suffix}" for suffix in (
                "podium_rate", "mean_finish", "mech_dnf_rate"))
    return missing


@dataclass
class PredictionDraft:
    model_id: object
    values: dict
    provenance: dict
    driver: object = None
    race: object = None
    constructor_id: int | None = None
    circuit_id: int | None = None
    historical: bool = False
    field_size: int | None = None
    original_values: dict = field(default_factory=dict)
    revision: str = field(default_factory=lambda: uuid4().hex)

    def edit(self, name, value):
        if value != self.values[name]:
            self.values[name] = value
            self.provenance[name] = FeatureProvenance(source="user_edit", detail="Reviewed form edit")
            self.revision = uuid4().hex

    def request(self, metadata, request_id):
        issues = validate(self, metadata)
        if issues:
            return None, issues
        missing = unavailable(self.values)
        features = []
        for name in FEATURE_NAMES:
            p = self.provenance[name]
            if name in missing:
                p = FeatureProvenance(source=p.source, detail=p.detail + "; unavailable measurement imputed",
                                      imputed=True)
            features.append(FeatureValue(name=name, value=self.values[name], provenance=p))
        edited = self.values != self.original_values or any(
            p.source in ("user_edit", "chat") for p in self.provenance.values())
        return PredictionRequest(request_id=request_id, model_id=self.model_id,
            scenario="historical" if self.historical and not edited else "hypothetical",
            features=tuple(features), driver=self.driver, race=self.race,
            cutoff_date=self.race.race_date if self.race else None), ()


def build_draft(metadata, model_id, *, row=None, driver=None, race=None, mentions=(), previous=None):
    defaults = {**metadata["models"][str(model_id)]["imputation_values"],
                **metadata["binary_defaults"]["values"]}
    values, provenance = {}, {}
    for name in FEATURE_NAMES:
        observed = row is not None and not pd.isna(row[name])
        value = row[name] if observed else defaults[name]
        values[name] = int(value) if name in INTEGER_FEATURES else float(value)
        provenance[name] = FeatureProvenance(
            source="historical_pre_race" if observed else "training_default",
            detail="M1 pre-race CSV feature" if observed else f"Saved training default: {model_id}",
            imputed=row is not None and not observed)
    draft = PredictionDraft(model_id=model_id, values=values, provenance=provenance,
        driver=driver, race=race, historical=row is not None,
        constructor_id=int(row.constructorId) if row is not None else None,
        circuit_id=int(row.circuitId) if row is not None else None,
        field_size=int(row.field_size) if row is not None else None, original_values=dict(values))
    # On model changes retain explicit input; computed/defaulted fields refresh.
    if previous is not None:
        for name, p in previous.provenance.items():
            if p.source in ("chat", "user_edit"):
                draft.values[name], draft.provenance[name] = previous.values[name], p
    for mention in mentions:
        draft.values[mention.feature] = mention.value
        draft.provenance[mention.feature] = FeatureProvenance(source="chat",
            detail=f"{mention.raw} (unit: {mention.unit or 'dimensionless'})")
    return draft


def validate(draft, metadata):
    values, issues = draft.values, []
    def error(name, code, message):
        issues.append(ValidationIssue(field=name, code=code, message=message))
    for spec in metadata["feature_ranges"]["features"]:
        name, value = spec["name"], values.get(spec["name"])
        if type(value) not in (int, float) or not math.isfinite(value):
            error(name, "required", "Enter a finite number; blanks are not scored.")
        elif name in INTEGER_FEATURES and int(value) != value:
            error(name, "integer", "Enter a whole number.")
        elif not spec["min"] <= value <= spec["max"]:
            error(name, "range", f"Use {spec['min']} to {spec['max']} (observed M1 range).")
    if issues:
        return tuple(issues)
    defaults = metadata["models"][str(draft.model_id)]["imputation_values"]
    for name in unavailable(values):
        if values[name] != defaults[name]:
            error(name, "unavailable", f"Unavailable measurement: use saved default {defaults[name]}, or update its availability flag/count.")
    if values["has_quali_record"] == 0:
        if values["q1_time_missing"] != 1:
            error("q1_time_missing", "availability", "No qualifying record requires missing Q1 = 1.")
        if values["grid_penalty"] != 0:
            error("grid_penalty", "availability", "No qualifying record uses grid fallback, so penalty must be 0.")
    for subject in ("driver", "constructor"):
        if values[f"{subject}_standing_available"] == 0:
            for suffix in ("points", "wins"):
                name = f"{subject}_prev_{suffix}"
                if values[name] != 0:
                    error(name, "availability", "Unavailable standings require 0 points and wins.")
    if draft.field_size is not None and values["pit_lane_start"] == 1 and values["grid_position"] != draft.field_size:
        error("grid_position", "unranked", f"M1 grid 0 is encoded as this entry's field size ({draft.field_size}).")
    return tuple(issues)
