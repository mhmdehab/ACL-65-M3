"""Load and semantically type the M1 source CSVs (notebook steps 2 and 4).

Only the tables needed for pre-race feature construction are loaded. Parsing
rules are copied from the M1 notebook so the typed values, nullable dtypes,
and missing-marker handling match exactly. Source files are only read.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

# Exact M1 schema for the tables this package uses (notebook cell 33).
SEMANTIC_SCHEMA: dict[str, dict[str, str]] = {
    "circuits": {
        "integer": "circuitId", "number": "lat lng alt",
        "text": "circuitRef name location country url",
    },
    "constructors": {
        "integer": "constructorId", "text": "constructorRef name nationality url",
    },
    "drivers": {
        "integer": "driverId number", "date": "dob",
        "text": "driverRef code forename surname nationality url",
    },
    "races": {
        "integer": "raceId year round circuitId", "text": "name url",
        "date": "date fp1_date fp2_date fp3_date quali_date sprint_date",
        "clock_time": "time fp1_time fp2_time fp3_time quali_time sprint_time",
    },
    "status": {"integer": "statusId", "text": "status"},
    "results": {
        "integer": "resultId raceId driverId constructorId number grid position positionOrder laps fastestLap rank statusId",
        "number": "points fastestLapSpeed", "text": "positionText",
        "milliseconds": "milliseconds", "duration_seconds": "fastestLapTime",
        "mixed_result_time": "time",
    },
    "qualifying": {
        "integer": "qualifyId raceId driverId constructorId number position",
        "duration_seconds": "q1 q2 q3",
    },
    "driver_standings": {
        "integer": "driverStandingsId raceId driverId position wins",
        "number": "points", "text": "positionText",
    },
    "constructor_standings": {
        "integer": "constructorStandingsId raceId constructorId position wins",
        "number": "points", "text": "positionText",
    },
}
REQUIRED_TABLES: tuple[str, ...] = tuple(SEMANTIC_SCHEMA)


def normalized_text(series: pd.Series) -> pd.Series:
    """Trim text and normalize only recognized missing markers; preserve zero/codes."""
    return series.astype("string").str.strip().replace({r"\N": pd.NA, "": pd.NA})


def duration_to_seconds(series: pd.Series) -> pd.Series:
    """Parse nonnegative seconds, M:SS, or H:MM:SS; reject clock/gap syntax."""
    values = normalized_text(series)
    seconds = pd.Series(np.nan, index=series.index, dtype="float64")
    plain = values.str.fullmatch(r"\d+(?:\.\d+)?", na=False)
    minutes = values.str.fullmatch(r"\d+:[0-5]\d(?:\.\d+)?", na=False)
    hours = values.str.fullmatch(r"\d+:[0-5]\d:[0-5]\d(?:\.\d+)?", na=False)
    seconds.loc[plain] = pd.to_numeric(values.loc[plain], errors="coerce")
    seconds.loc[minutes] = pd.to_timedelta(
        "00:" + values.loc[minutes], errors="coerce"
    ).dt.total_seconds()
    seconds.loc[hours] = pd.to_timedelta(values.loc[hours], errors="coerce").dt.total_seconds()
    return seconds.where(np.isfinite(seconds))


def parse_semantic_column(series: pd.Series, semantic_type: str) -> pd.Series:
    values = normalized_text(series)
    if semantic_type in {"integer", "milliseconds", "number"}:
        parsed = pd.to_numeric(values, errors="coerce")
        parsed = parsed.where(np.isfinite(parsed))
        if semantic_type in {"integer", "milliseconds"}:
            integral = parsed.mod(1).eq(0)
            in_range = parsed.ge(-(2**63)) & parsed.lt(2**63)
            parsed = parsed.where(integral & in_range).astype("Int64")
        else:
            parsed = parsed.astype("Float64")
        return parsed
    if semantic_type == "date":
        valid_format = values.str.fullmatch(r"\d{4}-\d{2}-\d{2}", na=False)
        return pd.to_datetime(values.where(valid_format), format="%Y-%m-%d", errors="coerce")
    if semantic_type == "duration_seconds":
        return duration_to_seconds(values)
    if semantic_type == "clock_time":
        valid_format = values.str.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d", na=False)
        return pd.to_datetime(
            values.where(valid_format), format="%H:%M:%S", errors="coerce"
        ).dt.time
    if semantic_type in {"text", "mixed_result_time"}:
        return values
    raise ValueError(f"Unknown semantic type: {semantic_type}")


@dataclass(frozen=True)
class SourceTables:
    """Typed tables plus SHA-256 hashes of the exact CSV files read."""

    tables: dict[str, pd.DataFrame]
    file_hashes: dict[str, str]

    def __getitem__(self, name: str) -> pd.DataFrame:
        return self.tables[name]


def hash_source_files(data_dir: Path) -> dict[str, str]:
    data_dir = Path(data_dir)
    return {
        f"{name}.csv": hashlib.sha256((data_dir / f"{name}.csv").read_bytes()).hexdigest()
        for name in REQUIRED_TABLES
    }


def load_source_tables(data_dir: str | Path) -> SourceTables:
    """Read and type the required CSVs; raise if any value is lost during typing."""
    data_dir = Path(data_dir)
    missing = [name for name in REQUIRED_TABLES if not (data_dir / f"{name}.csv").is_file()]
    if missing:
        raise FileNotFoundError(f"Missing M1 source CSVs in {data_dir}: {missing}")
    hashes = hash_source_files(data_dir)
    tables: dict[str, pd.DataFrame] = {}
    for name, groups in SEMANTIC_SCHEMA.items():
        raw = pd.read_csv(data_dir / f"{name}.csv", keep_default_na=False, low_memory=False)
        declared = [column for columns in groups.values() for column in columns.split()]
        if len(declared) != len(set(declared)) or set(declared) != set(raw.columns):
            raise ValueError(f"{name}: columns differ from the M1 schema")
        typed = raw.copy(deep=True)
        for semantic_type, columns in groups.items():
            for column in columns.split():
                available = normalized_text(raw[column]).notna()
                parsed = parse_semantic_column(raw[column], semantic_type)
                if int((available & parsed.isna()).sum()):
                    raise ValueError(f"{name}.{column}: values lost during semantic typing")
                typed[column] = parsed
        tables[name] = typed
    # The CSVs must not change while being read.
    if hash_source_files(data_dir) != hashes:
        raise RuntimeError("Source CSVs changed while loading")
    return SourceTables(tables=tables, file_hashes=hashes)
