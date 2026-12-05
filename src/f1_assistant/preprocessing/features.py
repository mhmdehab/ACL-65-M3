"""M1 pre-race feature construction (notebook steps 10 and 12), without fitting.

The output keeps the notebook's row order (date, raceId, driverId), feature
order (``FEATURE_NAMES``), nullable dtypes and missing-value rules. Outcomes
live only in ``FeatureTables.outcomes``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from f1_assistant.contracts import FEATURE_NAMES
from f1_assistant.preprocessing.mappings import (
    circuit_country_lookup, classify_home_country, driver_country_lookup,
    mechanical_status_mapping,
)
from f1_assistant.preprocessing.population import (
    DRIVER_RACE_KEY, SPLIT_BOUNDARIES, ModelingPopulation, build_modeling_population,
)
from f1_assistant.preprocessing.sources import SourceTables

FEATURE_BUILDER_VERSION = "m1-features-1"
FORM_WINDOW = 3
MODEL_KEY_COLUMNS = [*DRIVER_RACE_KEY, "constructorId", "circuitId", "year", "date", "partition"]
MODEL_TARGET = "podium"
STEP10_FEATURE_COLUMNS = [
    "grid_position", "pit_lane_start", "field_size",
    "quali_position", "has_quali_record", "grid_penalty", "q1_gap_to_fastest_pct", "q1_time_missing",
    "round", "driver_prev_points", "driver_prev_standing", "driver_prev_wins",
    "driver_standing_available", "constructor_prev_points", "constructor_prev_standing",
    "constructor_prev_wins", "constructor_standing_available",
]
FORM_FEATURES = [
    "driver_form_races", "driver_form_podium_rate", "driver_form_mean_finish",
    "driver_form_mech_dnf_rate", "constructor_form_races", "constructor_form_podium_rate",
    "constructor_form_mean_finish", "constructor_form_mech_dnf_rate",
]
# M1 FE_FEATURE_GROUPS (step 12), in FEATURE_NAMES order.
FEATURE_GROUPS: dict[str, tuple[str, ...]] = {
    "grid": ("grid_position", "pit_lane_start"),
    "qualifying": ("has_quali_record", "grid_penalty", "q1_gap_to_fastest_pct", "q1_time_missing"),
    "standings": ("driver_prev_points", "driver_prev_standing", "driver_prev_wins",
                  "driver_standing_available", "constructor_prev_points",
                  "constructor_prev_standing", "constructor_prev_wins",
                  "constructor_standing_available"),
    "form": tuple(FORM_FEATURES),
    "geography": ("is_home",),
}
if tuple(name for group in FEATURE_GROUPS.values() for name in group) != FEATURE_NAMES:
    raise AssertionError("FEATURE_GROUPS must cover FEATURE_NAMES in order")
# Retained context columns; not predictors (field_size explains the grid-0 encoding).
CONTEXT_COLUMNS = ["field_size", "quali_position", "round"]
FORBIDDEN_PREDICTORS = frozenset({
    "podium", "best_positionOrder", "positionOrder", "position", "positionText", "points",
    "laps", "time", "milliseconds", "fastestLap", "rank", "fastestLapTime", "fastestLapSpeed",
    "statusId", "status", "is_mechanical", "mechanical_class", "grid", "mechanical", "finish",
})


def _attach_previous_standings(frame: pd.DataFrame, standings: pd.DataFrame,
                               entity_key: str, prefix: str) -> pd.DataFrame:
    """Snapshot after the previous race of the same season; absent -> 0 points/wins, rank missing."""
    snapshot = standings[["raceId", entity_key, "points", "position", "wins"]].rename(columns={
        "raceId": "prev_raceId_in_season", "points": f"{prefix}_prev_points",
        "position": f"{prefix}_prev_standing", "wins": f"{prefix}_prev_wins"})
    merged = frame.merge(snapshot, on=["prev_raceId_in_season", entity_key], how="left",
                         validate="many_to_one", indicator="_standing")
    merged[f"{prefix}_standing_available"] = merged["_standing"].eq("both").astype("Int64")
    merged[f"{prefix}_prev_points"] = merged[f"{prefix}_prev_points"].fillna(0).astype("Float64")
    merged[f"{prefix}_prev_wins"] = merged[f"{prefix}_prev_wins"].fillna(0).astype("Int64")
    return merged.drop(columns="_standing")


def build_step10_table(tables: SourceTables, population: ModelingPopulation) -> pd.DataFrame:
    """Grid, qualifying and standings features with keys, partition and target."""
    features = population.population[
        [*DRIVER_RACE_KEY, "constructorId", "circuitId", "year", "round", "date",
         "prev_raceId_in_season", "grid", "podium"]].copy()
    # Grid 0 is unranked: placed at the back of this race's post-exclusion field.
    features["field_size"] = features.groupby("raceId")["driverId"].transform("size").astype("Int64")
    features["pit_lane_start"] = features["grid"].eq(0).astype("Int64")
    features["grid_position"] = features["grid"].where(
        features["grid"].gt(0), features["field_size"]).astype("Int64")

    qualifying = tables["qualifying"]
    qualifying_features = qualifying[[*DRIVER_RACE_KEY, "position", "q1"]].rename(
        columns={"position": "quali_position_recorded"})
    race_fastest_q1 = qualifying.groupby("raceId")["q1"].min().rename("race_fastest_q1")
    features = features.merge(
        qualifying_features, on=DRIVER_RACE_KEY, how="left", validate="one_to_one",
        indicator="_quali").merge(race_fastest_q1, on="raceId", how="left", validate="many_to_one")
    features["has_quali_record"] = features["_quali"].eq("both").astype("Int64")
    features["quali_position"] = features["quali_position_recorded"].fillna(
        features["grid_position"]).astype("Int64")
    features["grid_penalty"] = (features["grid_position"] - features["quali_position"]).astype("Int64")
    features["q1_gap_to_fastest_pct"] = (
        100 * (features["q1"] / features["race_fastest_q1"] - 1)).astype("Float64")
    features["q1_time_missing"] = features["q1_gap_to_fastest_pct"].isna().astype("Int64")

    features = _attach_previous_standings(features, tables["driver_standings"], "driverId", "driver")
    features = _attach_previous_standings(
        features, tables["constructor_standings"], "constructorId", "constructor")

    features["partition"] = pd.Series(pd.NA, index=features.index, dtype="string")
    for partition_name, (first_year, last_year) in SPLIT_BOUNDARIES.items():
        features.loc[features["year"].between(first_year, last_year), "partition"] = partition_name
    return features[[*MODEL_KEY_COLUMNS, MODEL_TARGET, *STEP10_FEATURE_COLUMNS]].sort_values(
        ["date", "raceId", "driverId"]).reset_index(drop=True)


def build_form_history(tables: SourceTables, population: ModelingPopulation) -> pd.DataFrame:
    """All unique entrants of every season, in season/round order, with outcome history."""
    history = population.unique_entrants[
        [*DRIVER_RACE_KEY, "constructorId", "best_positionOrder", "podium"]
    ].merge(population.race_calendar[["raceId", "year", "round"]], on="raceId", how="inner",
            validate="many_to_one")
    status_map = mechanical_status_mapping(tables["status"])
    mechanical = (
        population.candidates[[*DRIVER_RACE_KEY, "statusId"]]
        .merge(status_map[["statusId", "mechanical_class"]], on="statusId", how="left",
               validate="many_to_one")
        .assign(mechanical=lambda f: f["mechanical_class"].eq("mechanical").fillna(False))
        .groupby(DRIVER_RACE_KEY)["mechanical"].any().astype(int).reset_index())
    history = history.merge(mechanical, on=DRIVER_RACE_KEY, how="left", validate="one_to_one")
    if history["mechanical"].isna().any():
        raise ValueError("Mechanical history is incomplete")
    return history.assign(
        finish=history["best_positionOrder"].astype(float),
        podium=history["podium"].astype(float),
        mechanical=history["mechanical"].astype(float),
    ).sort_values(["year", "round", "driverId"]).reset_index(drop=True)


def _previous_events_sum(frame: pd.DataFrame, group_col: str, value_col: str,
                         window: int | None) -> pd.Series:
    """Sum over the previous ``window`` events of each group, excluding the current one."""
    shifted = frame.groupby(group_col, sort=False)[value_col].shift(1)
    grouped = shifted.groupby(frame[group_col], sort=False)
    if window is None:
        return grouped.cumsum()
    return grouped.rolling(window, min_periods=1).sum().reset_index(level=0, drop=True)


def build_form_features(history: pd.DataFrame, keys: pd.DataFrame,
                        window: int | None = FORM_WINDOW) -> pd.DataFrame:
    """Driver and constructor form from strictly earlier races for the rows in ``keys``."""
    h = history.assign(one=1.0)
    races = _previous_events_sum(h, "driverId", "one", window)
    driver = pd.DataFrame({
        "raceId": h["raceId"], "driverId": h["driverId"],
        "driver_form_races": races.fillna(0),
        "driver_form_podium_rate": _previous_events_sum(h, "driverId", "podium", window) / races,
        "driver_form_mean_finish": _previous_events_sum(h, "driverId", "finish", window) / races,
        "driver_form_mech_dnf_rate": _previous_events_sum(h, "driverId", "mechanical", window) / races,
    })
    # Team races are aggregated before shifting so a same-race teammate result cannot leak.
    team = (h.dropna(subset=["constructorId"])
            .groupby(["constructorId", "year", "round", "raceId"], as_index=False)
            .agg(entries=("podium", "size"), podiums=("podium", "sum"), finish_sum=("finish", "sum"),
                 mech=("mechanical", "sum"))
            .sort_values(["constructorId", "year", "round"]).reset_index(drop=True)
            .assign(one=1.0, entries=lambda f: f["entries"].astype(float)))
    entries = _previous_events_sum(team, "constructorId", "entries", window)
    constructor = pd.DataFrame({
        "raceId": team["raceId"], "constructorId": team["constructorId"],
        "constructor_form_races": _previous_events_sum(team, "constructorId", "one", window).fillna(0),
        "constructor_form_podium_rate": _previous_events_sum(team, "constructorId", "podiums", window) / entries,
        "constructor_form_mean_finish": _previous_events_sum(team, "constructorId", "finish_sum", window) / entries,
        "constructor_form_mech_dnf_rate": _previous_events_sum(team, "constructorId", "mech", window) / entries,
    })
    out = keys[[*DRIVER_RACE_KEY, "constructorId"]].merge(
        driver, on=DRIVER_RACE_KEY, how="left", validate="one_to_one"
    ).merge(constructor, on=["raceId", "constructorId"], how="left", validate="many_to_one")
    if len(out) != len(keys):
        raise ValueError("Form join changed the row count")
    return out.drop(columns="constructorId")


def home_flags(tables: SourceTables, keys: pd.DataFrame) -> pd.Series:
    """Nullable 0/1 home flag at (raceId, driverId) grain using the M1 conventions."""
    frame = keys[[*DRIVER_RACE_KEY, "circuitId"]].merge(
        driver_country_lookup(tables["drivers"])[["driverId", "home_countries"]],
        on="driverId", how="left", validate="many_to_one"
    ).merge(circuit_country_lookup(tables["circuits"])[["circuitId", "circuit_country"]],
            on="circuitId", how="left", validate="many_to_one")
    flags = pd.array([
        classify_home_country(countries, country)
        for countries, country in zip(frame["home_countries"], frame["circuit_country"])
    ], dtype="boolean")
    return pd.Series(flags, index=keys.index).astype("Int64")


@dataclass(frozen=True)
class FeatureTables:
    """``modeling`` = keys, target, 23 predictors in order, plus context columns."""

    modeling: pd.DataFrame
    outcomes: pd.DataFrame
    population: ModelingPopulation | None   # None when loaded from the derived cache
    source_hashes: dict[str, str]
    builder_version: str = FEATURE_BUILDER_VERSION

    def feature_matrix(self, rows: pd.DataFrame | None = None) -> pd.DataFrame:
        """Predictors exactly as M1 passed them to the pipelines (float64, NaN for missing)."""
        frame = self.modeling if rows is None else rows
        return frame[list(FEATURE_NAMES)].astype("Float64").astype("float64")


def build_feature_tables(tables: SourceTables) -> FeatureTables:
    population = build_modeling_population(tables)
    step10 = build_step10_table(tables, population)
    history = build_form_history(tables, population)
    form = build_form_features(history, step10)
    modeling = step10.merge(form, on=DRIVER_RACE_KEY, how="left", validate="one_to_one")
    modeling["is_home"] = home_flags(tables, modeling)
    if modeling["is_home"].isna().any():
        raise ValueError("Unresolved home-country rows inside the modeling window")
    if set(FEATURE_NAMES) & FORBIDDEN_PREDICTORS:
        raise AssertionError("An outcome column is registered as a predictor")
    modeling = modeling[[*MODEL_KEY_COLUMNS, MODEL_TARGET, *FEATURE_NAMES, *CONTEXT_COLUMNS]]

    status_map = mechanical_status_mapping(tables["status"])
    outcomes = population.population[
        [*DRIVER_RACE_KEY, "resultId", "best_positionOrder", "statusId", "status",
         "positionText", "points", "laps"]
    ].merge(status_map[["statusId", "mechanical_class", "is_mechanical"]], on="statusId",
            how="left", validate="many_to_one").sort_values(DRIVER_RACE_KEY).reset_index(drop=True)
    return FeatureTables(modeling=modeling, outcomes=outcomes, population=population,
                         source_hashes=dict(tables.file_hashes))
