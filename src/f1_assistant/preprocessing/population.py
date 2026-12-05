"""M1 modeling population (notebook steps 6, 7 and the population part of step 10).

Outcome columns produced here (best finish, podium, status, points, laps) are
labels or outcome records. They must never enter the predictor matrix.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from f1_assistant.preprocessing.sources import SourceTables

DRIVER_RACE_KEY = ["raceId", "driverId"]
EXCLUDE_INDIANAPOLIS_500 = True
MODEL_FIRST_YEAR, MODEL_LAST_YEAR = 2006, 2024
SPLIT_BOUNDARIES = {"train": (2006, 2019), "validation": (2020, 2021), "test": (2022, 2024)}
CUTOFF_KNOWN_NONSTART_STATUSES = ("Did not qualify", "Did not prequalify", "107% Rule", "Withdrew")


def select_population_candidates(tables: SourceTables,
                                 exclude_indianapolis: bool = EXCLUDE_INDIANAPOLIS_500) -> pd.DataFrame:
    """Return the step-6 candidate copy of results; only event identity affects scope."""
    results = tables["results"]
    races = tables["races"][["raceId", "year", "name"]].rename(columns={"name": "race_name"})
    scope = results[["resultId", "raceId"]].merge(
        races, on="raceId", how="left", validate="many_to_one", indicator="_match", sort=False)
    if not scope["_match"].eq("both").all() or scope["resultId"].tolist() != results["resultId"].tolist():
        raise ValueError("Every result must match exactly one race")
    is_indy = (scope["race_name"].eq("Indianapolis 500").fillna(False)
               & scope["year"].between(1950, 1960).fillna(False))
    keep = ~(is_indy & bool(exclude_indianapolis))
    selected_ids = scope.loc[keep.to_numpy(), "resultId"]
    return results.loc[results["resultId"].isin(selected_ids)].copy(deep=True)


def resolve_driver_race_entries(source: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return unique driver-race candidates and a separate attribution audit (step 7)."""
    required = ["resultId", *DRIVER_RACE_KEY, "grid", "constructorId", "positionOrder"]
    missing_columns = set(required) - set(source.columns)
    if missing_columns:
        raise ValueError(f"Missing columns: {sorted(missing_columns)}")
    if source.empty:
        raise ValueError("The selected population is empty.")
    if source[["resultId", *DRIVER_RACE_KEY]].isna().any().any():
        raise ValueError("Result IDs and driver-race keys must be complete.")
    if not source["resultId"].is_unique:
        raise ValueError("Duplicate resultId: source primary-key validation is required.")
    if source["positionOrder"].isna().any() or not source["positionOrder"].ge(1).all():
        raise ValueError("Complete positive positionOrder values are required for labels.")

    ordered = source[required].sort_values([*DRIVER_RACE_KEY, "resultId"])
    grouped = ordered.groupby(DRIVER_RACE_KEY, sort=True, observed=True)
    resolved = grouped["positionOrder"].min().rename("best_positionOrder").to_frame()
    audit = grouped.size().rename("source_row_count").to_frame()
    audit["source_result_ids"] = grouped["resultId"].agg(
        lambda values: tuple(int(value) for value in values))
    for field in ["grid", "constructorId"]:
        counts = grouped[field].count()
        distinct = grouped[field].nunique(dropna=True)
        complete_consensus = counts.eq(audit["source_row_count"]) & distinct.eq(1)
        resolved[field] = grouped[field].first().where(complete_consensus).astype("Int64")
        audit[field + "_rule"] = np.select(
            [complete_consensus, distinct.gt(1)],
            ["Complete agreement", "Conflicting values; set missing"],
            default="Incomplete evidence; set missing")
    resolved["podium"] = resolved["best_positionOrder"].le(3).astype("Int64")
    best_mask = ordered["positionOrder"].eq(grouped["positionOrder"].transform("min"))
    label_evidence = ordered.loc[best_mask].groupby(DRIVER_RACE_KEY, sort=True)
    audit["label_representative_resultId"] = label_evidence["resultId"].min().astype("Int64")
    audit["needs_attribution_review"] = resolved[["grid", "constructorId"]].isna().any(axis=1)
    resolved = resolved.reset_index()[
        [*DRIVER_RACE_KEY, "grid", "constructorId", "best_positionOrder", "podium"]
    ].astype("Int64")
    return resolved, audit.reset_index()


def build_race_calendar(tables: SourceTables) -> pd.DataFrame:
    """Races with recorded results, ordered by season and round (never raceId)."""
    held_race_ids = set(tables["results"]["raceId"].dropna())
    races = tables["races"]
    calendar = (
        races.loc[races["raceId"].isin(held_race_ids),
                  ["raceId", "year", "round", "date", "circuitId", "name"]]
        .rename(columns={"name": "race_name"})
        .sort_values(["year", "round"]).reset_index(drop=True))
    if not calendar.groupby("year")["date"].apply(lambda d: d.is_monotonic_increasing).all():
        raise ValueError("Round order and date order disagree inside a season.")
    calendar["prev_raceId_in_season"] = calendar.groupby("year")["raceId"].shift(1).astype("Int64")
    return calendar


@dataclass(frozen=True)
class ModelingPopulation:
    candidates: pd.DataFrame          # step-6 source result rows (all seasons, Indy excluded)
    unique_entrants: pd.DataFrame     # step-7 one row per driver-race (all seasons)
    resolution_audit: pd.DataFrame
    race_calendar: pd.DataFrame
    window_entrants: pd.DataFrame     # 2006-2024 before the non-starter filter
    excluded_nonstarters: pd.DataFrame
    population: pd.DataFrame          # final modeling population (7,893 rows for current data)


def build_modeling_population(tables: SourceTables) -> ModelingPopulation:
    candidates = select_population_candidates(tables)
    unique_entrants, audit = resolve_driver_race_entries(candidates)
    calendar = build_race_calendar(tables)

    window = unique_entrants.merge(calendar, on="raceId", how="left", validate="many_to_one")
    window = window.loc[window["year"].between(MODEL_FIRST_YEAR, MODEL_LAST_YEAR)].reset_index(drop=True)
    window_audit = audit.merge(window[DRIVER_RACE_KEY], on=DRIVER_RACE_KEY, how="inner",
                               validate="one_to_one")
    if not window_audit["source_row_count"].eq(1).all():
        raise ValueError("The modeling window contains combined duplicate groups.")
    if window_audit["needs_attribution_review"].any():
        raise ValueError("The modeling window contains unresolved grid/constructor attribution.")

    source_rows = candidates[
        ["resultId", *DRIVER_RACE_KEY, "statusId", "positionText", "points", "laps"]
    ].merge(tables["status"][["statusId", "status"]], on="statusId", how="left",
            validate="many_to_one")
    source_rows = source_rows.loc[source_rows["raceId"].isin(window["raceId"])]
    window = window.merge(source_rows, on=DRIVER_RACE_KEY, how="left", validate="one_to_one",
                          indicator="_source")
    if not window["_source"].eq("both").all():
        raise ValueError("Every window entrant must have one source result row")
    window = window.drop(columns="_source")

    # The filter uses the recorded status label only; it never becomes a predictor.
    window["excluded_known_nonstart"] = (
        window["status"].isin(list(CUTOFF_KNOWN_NONSTART_STATUSES)).fillna(False))
    excluded = window.loc[window["excluded_known_nonstart"]].reset_index(drop=True)
    if not excluded["podium"].eq(0).all():
        raise ValueError("A known non-starter carries a podium label")
    population = window.loc[~window["excluded_known_nonstart"]].reset_index(drop=True)
    return ModelingPopulation(
        candidates=candidates, unique_entrants=unique_entrants, resolution_audit=audit,
        race_calendar=calendar, window_entrants=window, excluded_nonstarters=excluded,
        population=population)
