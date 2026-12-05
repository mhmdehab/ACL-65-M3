from __future__ import annotations

import csv
import math
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, Tuple

from neo4j import GraphDatabase
from neo4j.time import Date


ROOT_DIR = Path(__file__).resolve().parent
BATCH_SIZE = 1000
EXPECTED_TOTAL_NODES = 51_113
EXPECTED_TOTAL_RELATIONSHIPS = 163_510


def as_date(value: str) -> Date:
    return Date.from_native(date.fromisoformat(value))


def as_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("expected a finite number")
    return number


PropertySpec = Dict[str, Tuple[str, Callable[[str], Any]]]

PARENT_NODES: tuple[tuple[str, str, str, PropertySpec], ...] = (
    (
        "drivers.csv",
        "Driver",
        "driverId",
        {
            "driverId": ("driverId", int),
            "driverRef": ("driverRef", str),
            "number": ("number", int),
            "code": ("code", str),
            "forename": ("forename", str),
            "surname": ("surname", str),
            "dob": ("dob", as_date),
            "nationality": ("nationality", str),
        },
    ),
    (
        "constructors.csv",
        "Constructor",
        "constructorId",
        {
            "constructorId": ("constructorId", int),
            "constructorRef": ("constructorRef", str),
            "name": ("constructor_name", str),
            "nationality": ("constructor_nationality", str),
        },
    ),
    (
        "circuits.csv",
        "Circuit",
        "circuitId",
        {
            "circuitId": ("circuitId", int),
            "circuitRef": ("circuitRef", str),
            "name": ("circuit_name", str),
            "location": ("circuit_loc", str),
            "country": ("circuit_country", str),
            "lat": ("lat", as_float),
            "lng": ("lng", as_float),
            "alt": ("alt", int),
        },
    ),
    ("seasons.csv", "Season", "year", {"year": ("year", int)}),
    (
        "status.csv",
        "Status",
        "statusId",
        {"statusId": ("statusId", int), "status": ("status", str)},
    ),
    (
        "races.csv",
        "Race",
        "raceId",
        {
            "raceId": ("raceId", int),
            "year": ("year", int),
            "round": ("round", int),
            "name": ("name", str),
            "date": ("date", as_date),
            "time": ("time", str),
        },
    ),
)

FACT_NODES: tuple[tuple[str, str, str, PropertySpec, tuple[str, ...]], ...] = (
    (
        "results.csv",
        "Result",
        "resultId",
        {
            "resultId": ("resultId", int),
            "number": ("number", int),
            "grid": ("grid", int),
            "position": ("position", int),
            "positionText": ("positionText", str),
            "positionOrder": ("positionOrder", int),
            "points": ("points", as_float),
            "laps": ("laps", int),
            "time": ("time", str),
            "milliseconds": ("milliseconds", int),
            "fastestLap": ("fastestLap", int),
            "rank": ("rank", int),
            "fastestLapTime": ("fastestLapTime", str),
            "fastestLapSpeed": ("fastestLapSpeed", as_float),
        },
        ("raceId", "driverId", "constructorId", "statusId"),
    ),
    (
        "qualifying.csv",
        "Qualifying",
        "qualifyId",
        {
            "qualifyId": ("qualifyId", int),
            "number": ("number", int),
            "position": ("position", int),
            "q1": ("q1", str),
            "q2": ("q2", str),
            "q3": ("q3", str),
        },
        ("raceId", "driverId", "constructorId"),
    ),
    (
        "pit_stops.csv",
        "PitStop",
        "eventId",
        {
            "stop": ("stop", int),
            "lap": ("lap", int),
            "time": ("time", str),
            "duration": ("duration", str),
            "milliseconds": ("milliseconds", int),
        },
        ("raceId", "driverId", "stop"),
    ),
)

RELATIONSHIPS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "Race": (("AT_CIRCUIT", "Circuit", "circuitId"), ("IN_SEASON", "Season", "year")),
    "Result": (
        ("FOR_RACE", "Race", "raceId"),
        ("BY_DRIVER", "Driver", "driverId"),
        ("FOR_CONSTRUCTOR", "Constructor", "constructorId"),
        ("HAS_STATUS", "Status", "statusId"),
    ),
    "Qualifying": (
        ("FOR_RACE", "Race", "raceId"),
        ("BY_DRIVER", "Driver", "driverId"),
        ("FOR_CONSTRUCTOR", "Constructor", "constructorId"),
    ),
    "PitStop": (("FOR_RACE", "Race", "raceId"), ("BY_DRIVER", "Driver", "driverId")),
}


def read_config(path: Path) -> dict[str, str]:
    config: dict[str, str] = {}
    with path.open(encoding="utf-8-sig") as file:
        for line_number, raw_line in enumerate(file, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                raise ValueError(f"{path.name}:{line_number}: expected KEY=VALUE")
            key, value = (part.strip() for part in line.split("=", 1))
            key = key.upper()
            if not key:
                raise ValueError(f"{path.name}:{line_number}: config key cannot be empty")
            if key in config:
                raise ValueError(f"{path.name}:{line_number}: duplicate config key {key}")
            config[key] = value

    for key in ("URI", "USERNAME", "PASSWORD"):
        if not config.get(key):
            raise ValueError(f"{path.name}: missing required {key} value")
    if "DATABASE" in config and not config["DATABASE"]:
        raise ValueError(f"{path.name}: DATABASE is present but has no value")
    return config


def locate_csv_directory() -> Path:
    filenames = [
        filename
        for filename, _, _, _ in PARENT_NODES
    ] + [filename for filename, _, _, _, _ in FACT_NODES]
    for directory in (ROOT_DIR, ROOT_DIR / "data"):
        if all((directory / filename).is_file() for filename in filenames):
            return directory
    missing = [
        filename
        for filename in filenames
        if not (ROOT_DIR / filename).is_file()
        and not (ROOT_DIR / "data" / filename).is_file()
    ]
    raise FileNotFoundError(
        "Could not locate all required CSV files beside the script or in its data "
        f"subdirectory. Missing: {', '.join(missing)}"
    )


def required_columns(properties: PropertySpec, extra: tuple[str, ...] = ()) -> set[str]:
    return set(properties).union(extra)


def csv_batches(
    path: Path, columns: set[str]
) -> Any:
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None:
            raise ValueError(f"{path.name}: CSV has no header")
        missing_columns = columns.difference(reader.fieldnames)
        if missing_columns:
            raise ValueError(
                f"{path.name}: missing columns: {', '.join(sorted(missing_columns))}"
            )

        batch: list[tuple[int, dict[str, str | None]]] = []
        for line_number, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"{path.name}:{line_number}: too many CSV fields")
            if not any(value is not None for value in row.values()):
                continue
            batch.append((line_number, row))
            if len(batch) == BATCH_SIZE:
                yield batch
                batch = []
        if batch:
            yield batch


def is_missing(value: str | None) -> bool:
    return value is None or not value.strip() or value.strip() == r"\N"


def convert_properties(
    row: dict[str, str | None],
    properties: PropertySpec,
    filename: str,
    line_number: int,
) -> dict[str, Any]:
    converted: dict[str, Any] = {}
    for source_name, (property_name, converter) in properties.items():
        value = row.get(source_name)
        if is_missing(value):
            continue
        try:
            converted[property_name] = converter(value)
        except (TypeError, ValueError) as error:
            raise ValueError(
                f"{filename}:{line_number}: invalid value for {source_name}"
            ) from error
    return converted


def convert_integer_fields(
    row: dict[str, str | None], fields: tuple[str, ...], filename: str, line_number: int
) -> dict[str, int]:
    converted: dict[str, int] = {}
    for field in fields:
        value = row.get(field)
        if is_missing(value):
            raise ValueError(
                f"{filename}:{line_number}: required relationship field {field} is missing"
            )
        try:
            converted[field] = int(value)
        except (TypeError, ValueError) as error:
            raise ValueError(
                f"{filename}:{line_number}: invalid integer in {field}"
            ) from error
    return converted


def write_batch(tx: Any, query: str, rows: list[dict[str, Any]]) -> None:
    tx.run(query, rows=rows).consume()


def execute_write(session: Any, callback: Callable[..., Any], *args: Any) -> Any:
    execute = getattr(session, "execute_write", None)
    if execute is None:
        execute = session.write_transaction
    return execute(callback, *args)


def create_nodes(
    session: Any,
    csv_directory: Path,
    filename: str,
    label: str,
    key: str,
    properties: PropertySpec,
    extra_columns: tuple[str, ...] = (),
) -> int:
    path = csv_directory / filename
    query = (
        f"UNWIND $rows AS row "
        f"MERGE (node:{label} {{{key}: row.{key}}}) "
        "SET node = row"
    )
    count = 0
    for batch in csv_batches(path, required_columns(properties, extra_columns)):
        rows = []
        for line_number, raw_row in batch:
            row = convert_properties(raw_row, properties, filename, line_number)
            if key not in row:
                raise ValueError(f"{filename}:{line_number}: missing identifier {key}")
            rows.append(row)
        execute_write(session, write_batch, query, rows)
        count += len(rows)
    print(f"Loaded {count} {label} nodes")
    return count


def create_pit_stop_nodes(session: Any, csv_directory: Path) -> int:
    filename = "pit_stops.csv"
    path = csv_directory / filename
    _, label, _, properties, relation_fields = FACT_NODES[2]
    columns = required_columns(properties, relation_fields)
    query = (
        "UNWIND $rows AS row "
        "MERGE (node:PitStop {eventId: row.eventId}) "
        "SET node = row"
    )
    count = 0
    for batch in csv_batches(path, columns):
        rows = []
        for line_number, raw_row in batch:
            identity = convert_integer_fields(
                raw_row, relation_fields, filename, line_number
            )
            row = convert_properties(raw_row, properties, filename, line_number)
            row["eventId"] = (
                f"{identity['raceId']}:{identity['driverId']}:{identity['stop']}"
            )
            rows.append(row)
        execute_write(session, write_batch, query, rows)
        count += len(rows)
    print(f"Loaded {count} {label} nodes")
    return count


def create_relationships(
    session: Any,
    csv_directory: Path,
    filename: str,
    fact_label: str,
    fact_key: str,
    relation_fields: tuple[str, ...],
    properties: PropertySpec,
) -> int:
    path = csv_directory / filename
    relationships = RELATIONSHIPS[fact_label]
    query_parts = ["UNWIND $rows AS row"]
    query_parts.append(
        f"MATCH (fact:{fact_label} {{{fact_key}: row.factId}})"
    )
    for index, (_, label, field) in enumerate(relationships):
        query_parts.append(f"MATCH (parent{index}:{label} {{{field}: row.{field}}})")
    for index, (relationship, _, _) in enumerate(relationships):
        query_parts.append(
            f"MERGE (fact)-[:{relationship}]->(parent{index})"
        )
    query_parts.append("RETURN count(DISTINCT fact) AS linked")
    query = " ".join(query_parts)
    columns = required_columns(properties, relation_fields)
    count = 0

    for batch in csv_batches(path, columns):
        rows = []
        for line_number, raw_row in batch:
            identity = convert_integer_fields(
                raw_row, relation_fields, filename, line_number
            )
            if fact_label == "PitStop":
                fact_id = (
                    f"{identity['raceId']}:{identity['driverId']}:{identity['stop']}"
                )
            else:
                fact_id = convert_properties(
                    raw_row, properties, filename, line_number
                ).get(fact_key)
            if fact_id is None:
                raise ValueError(
                    f"{filename}:{line_number}: missing identifier {fact_key}"
                )
            rows.append({"factId": fact_id, **identity})

        result = execute_write(session, write_batch_and_count, query, rows)
        if result != len(rows):
            raise ValueError(
                f"{filename}: linked {result} of {len(rows)} rows; "
                "check that all referenced parent nodes exist and IDs are unique"
            )
        count += len(rows) * len(relationships)

    print(f"Created {count} relationships for {fact_label}")
    return count


def write_batch_and_count(
    tx: Any, query: str, rows: list[dict[str, Any]]
) -> int:
    result = tx.run(query, rows=rows).single()
    if result is None:
        return 0
    return result["linked"]


def verify_graph(session: Any, expected_nodes: dict[str, int], expected_edges: dict[str, int]) -> None:
    expected_node_total = sum(expected_nodes.values())
    expected_edge_total = sum(expected_edges.values())
    if expected_node_total != EXPECTED_TOTAL_NODES:
        raise RuntimeError(
            f"CSV node total does not match the milestone: expected "
            f"{EXPECTED_TOTAL_NODES}, found {expected_node_total}"
        )
    if expected_edge_total != EXPECTED_TOTAL_RELATIONSHIPS:
        raise RuntimeError(
            f"CSV relationship total does not match the milestone: expected "
            f"{EXPECTED_TOTAL_RELATIONSHIPS}, found {expected_edge_total}"
        )

    for label, expected in expected_nodes.items():
        actual = session.run(f"MATCH (node:{label}) RETURN count(node) AS count").single()[
            "count"
        ]
        if actual != expected:
            raise RuntimeError(
                f"Graph verification failed for {label}: expected {expected}, found {actual}"
            )

    for relationship, expected in expected_edges.items():
        actual = session.run(
            f"MATCH ()-[rel:{relationship}]->() RETURN count(rel) AS count"
        ).single()["count"]
        if actual != expected:
            raise RuntimeError(
                f"Graph verification failed for :{relationship}: "
                f"expected {expected}, found {actual}"
            )

    actual_node_total = session.run("MATCH (node) RETURN count(node) AS count").single()[
        "count"
    ]
    actual_edge_total = session.run(
        "MATCH ()-[relationship]->() RETURN count(relationship) AS count"
    ).single()["count"]
    if actual_node_total != EXPECTED_TOTAL_NODES:
        raise RuntimeError(
            f"Graph total node count does not match the milestone: expected "
            f"{EXPECTED_TOTAL_NODES}, found {actual_node_total}"
        )
    if actual_edge_total != EXPECTED_TOTAL_RELATIONSHIPS:
        raise RuntimeError(
            f"Graph total relationship count does not match the milestone: expected "
            f"{EXPECTED_TOTAL_RELATIONSHIPS}, found {actual_edge_total}"
        )

    print(
        f"Verified {actual_node_total} nodes and {actual_edge_total} relationships "
        "against the milestone totals"
    )


def main() -> None:
    config = read_config(ROOT_DIR / "config.txt")
    csv_directory = locate_csv_directory()
    expected_nodes: dict[str, int] = {}
    expected_edges: dict[str, int] = {}

    with GraphDatabase.driver(
        config["URI"], auth=(config["USERNAME"], config["PASSWORD"])
    ) as driver:
        driver.verify_connectivity()
        session_options = {}
        if "DATABASE" in config:
            session_options["database"] = config["DATABASE"]
        with driver.session(**session_options) as session:
            constraints = [
                (label, key)
                for _, label, key, _ in PARENT_NODES
            ] + [
                (label, key)
                for _, label, key, _, _ in FACT_NODES[:2]
            ] + [("PitStop", "eventId")]
            for label, key in constraints:
                constraint_name = f"{label.lower()}_{key.lower()}_unique"
                session.run(
                    f"CREATE CONSTRAINT {constraint_name} IF NOT EXISTS "
                    f"FOR (node:{label}) REQUIRE node.{key} IS UNIQUE"
                ).consume()

            for filename, label, key, properties in PARENT_NODES:
                extra = ()
                if label == "Race":
                    extra = ("circuitId",)
                expected_nodes[label] = create_nodes(
                    session,
                    csv_directory,
                    filename,
                    label,
                    key,
                    properties,
                    extra,
                )

            race_relationships = create_relationships(
                session,
                csv_directory,
                "races.csv",
                "Race",
                "raceId",
                ("raceId", "circuitId", "year"),
                PARENT_NODES[-1][3],
            )
            expected_edges["AT_CIRCUIT"] = race_relationships // 2
            expected_edges["IN_SEASON"] = race_relationships // 2

            for filename, label, key, properties, relation_fields in FACT_NODES:
                if label == "PitStop":
                    expected_nodes[label] = create_pit_stop_nodes(
                        session, csv_directory
                    )
                else:
                    expected_nodes[label] = create_nodes(
                        session,
                        csv_directory,
                        filename,
                        label,
                        key,
                        properties,
                        relation_fields,
                    )

            for filename, label, key, properties, relation_fields in FACT_NODES:
                edge_count = create_relationships(
                    session,
                    csv_directory,
                    filename,
                    label,
                    key,
                    relation_fields,
                    properties,
                )
                for relationship, _, _ in RELATIONSHIPS[label]:
                    expected_edges[relationship] = (
                        expected_edges.get(relationship, 0)
                        + edge_count // len(RELATIONSHIPS[label])
                    )

            verify_graph(session, expected_nodes, expected_edges)


if __name__ == "__main__":
    main()