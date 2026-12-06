"""Canonical entity catalogs derived from the existing M2 graph schema.

Two explicit sources exist and are never mixed silently:

* ``load_catalog_from_graph`` - live, read-only, paginated reads of the Neo4j
  graph (``Driver``, ``Constructor``, ``Circuit``, ``Race``/``Season``).
* ``load_catalog_from_source_csv`` - an offline snapshot built from the same
  M1/M2 source CSVs that ``Milestone 2/Create_kg.py`` loaded into the graph.
  Its provenance says so; it is not a claim about the live database.

Catalog outages raise ``CatalogUnavailable``; callers must surface that as an
availability problem, never as "unknown entity" or "no data".
"""
from __future__ import annotations

import csv
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from types import MappingProxyType
from typing import Literal, Mapping

CATALOG_SCHEMA_VERSION = "stage4-catalog-v1"
GRAPH_SCHEMA_REFERENCE = "Milestone 2/Create_kg.py (Driver, Constructor, Circuit, Race, Season)"


class CatalogUnavailable(RuntimeError):
    """The catalog source could not be read; not an unknown-entity result."""


@dataclass(frozen=True, kw_only=True)
class DriverRecord:
    driver_id: int
    forename: str
    surname: str
    driver_ref: str

    @property
    def name(self) -> str:
        return f"{self.forename} {self.surname}"


@dataclass(frozen=True, kw_only=True)
class ConstructorRecord:
    constructor_id: int
    name: str
    constructor_ref: str


@dataclass(frozen=True, kw_only=True)
class CircuitRecord:
    circuit_id: int
    name: str
    location: str
    country: str


@dataclass(frozen=True, kw_only=True)
class RaceRecord:
    race_id: int
    year: int
    round: int
    name: str
    race_date: date
    circuit_id: int


@dataclass(frozen=True, kw_only=True)
class CatalogProvenance:
    source: Literal["neo4j_live", "source_csv_snapshot", "fixture"]
    schema_version: str
    graph_schema_reference: str
    captured_at_utc: str
    counts: Mapping[str, int]
    content_sha256: str
    source_detail: Mapping[str, str] = field(default_factory=dict)
    availability_note: str = ""


@dataclass(frozen=True, kw_only=True)
class EntityCatalog:
    drivers: Mapping[int, DriverRecord]
    constructors: Mapping[int, ConstructorRecord]
    circuits: Mapping[int, CircuitRecord]
    races: Mapping[int, RaceRecord]
    provenance: CatalogProvenance

    @property
    def seasons(self) -> tuple[int, ...]:
        return tuple(sorted({race.year for race in self.races.values()}))


def _records_payload(drivers, constructors, circuits, races) -> dict:
    return {
        "drivers": [asdict(drivers[k]) for k in sorted(drivers)],
        "constructors": [asdict(constructors[k]) for k in sorted(constructors)],
        "circuits": [asdict(circuits[k]) for k in sorted(circuits)],
        "races": [{**asdict(races[k]), "race_date": races[k].race_date.isoformat()}
                  for k in sorted(races)],
    }


def content_hash(drivers, constructors, circuits, races) -> str:
    payload = _records_payload(drivers, constructors, circuits, races)
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _validate(drivers, constructors, circuits, races) -> None:
    for race in races.values():
        if race.circuit_id not in circuits:
            raise ValueError(f"Race {race.race_id} references a missing circuit")
    for table in (drivers, constructors, circuits, races):
        for key, record in table.items():
            if type(key) is not int:
                raise ValueError("Catalog IDs must be canonical integers")
    if not drivers or not constructors or not circuits or not races:
        raise ValueError("Catalog tables must be nonempty")


def build_catalog(*, drivers, constructors, circuits, races, source, source_detail=None,
                  availability_note="", captured_at_utc=None) -> EntityCatalog:
    """Validate records and attach provenance; used by all loaders and fixtures."""
    drivers = {r.driver_id: r for r in drivers}
    constructors = {r.constructor_id: r for r in constructors}
    circuits = {r.circuit_id: r for r in circuits}
    races = {r.race_id: r for r in races}
    _validate(drivers, constructors, circuits, races)
    provenance = CatalogProvenance(
        source=source, schema_version=CATALOG_SCHEMA_VERSION,
        graph_schema_reference=GRAPH_SCHEMA_REFERENCE,
        captured_at_utc=captured_at_utc or datetime.now(timezone.utc).isoformat(),
        counts=MappingProxyType({"drivers": len(drivers), "constructors": len(constructors),
                                 "circuits": len(circuits), "races": len(races)}),
        content_sha256=content_hash(drivers, constructors, circuits, races),
        source_detail=MappingProxyType(dict(source_detail or {})),
        availability_note=availability_note,
    )
    return EntityCatalog(drivers=MappingProxyType(drivers),
                         constructors=MappingProxyType(constructors),
                         circuits=MappingProxyType(circuits), races=MappingProxyType(races),
                         provenance=provenance)


# --------------------------------------------------------------------------- CSV
def _csv_rows(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        yield from csv.DictReader(handle)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_catalog_from_source_csv(data_dir: str | Path) -> EntityCatalog:
    """Offline snapshot from the graph's source CSVs (explicit file reads)."""
    data_dir = Path(data_dir)
    names = ("drivers", "constructors", "circuits", "races")
    paths = {name: data_dir / f"{name}.csv" for name in names}
    try:
        drivers = [DriverRecord(driver_id=int(r["driverId"]), forename=r["forename"],
                                surname=r["surname"], driver_ref=r["driverRef"])
                   for r in _csv_rows(paths["drivers"])]
        constructors = [ConstructorRecord(constructor_id=int(r["constructorId"]), name=r["name"],
                                          constructor_ref=r["constructorRef"])
                        for r in _csv_rows(paths["constructors"])]
        circuits = [CircuitRecord(circuit_id=int(r["circuitId"]), name=r["name"],
                                  location=r["location"], country=r["country"])
                    for r in _csv_rows(paths["circuits"])]
        races = [RaceRecord(race_id=int(r["raceId"]), year=int(r["year"]), round=int(r["round"]),
                            name=r["name"], race_date=date.fromisoformat(r["date"]),
                            circuit_id=int(r["circuitId"]))
                 for r in _csv_rows(paths["races"])]
        detail = {f"{name}.csv": _sha256(path) for name, path in paths.items()}
    except (OSError, KeyError, ValueError) as error:
        raise CatalogUnavailable("Source CSV catalog could not be read") from error
    return build_catalog(
        drivers=drivers, constructors=constructors, circuits=circuits, races=races,
        source="source_csv_snapshot", source_detail=detail,
        availability_note=("Offline snapshot from the CSV files loaded by Create_kg.py. "
                           "It is not a live graph read; live parity is checked separately."))


# ------------------------------------------------------------------------- Neo4j
_GRAPH_QUERIES = MappingProxyType({
    "drivers": ("MATCH (d:Driver) RETURN count(d) AS n",
                "MATCH (d:Driver) RETURN d.driverId AS id, d.forename AS forename, "
                "d.surname AS surname, d.driverRef AS ref ORDER BY id SKIP $skip LIMIT $limit"),
    "constructors": ("MATCH (c:Constructor) RETURN count(c) AS n",
                     "MATCH (c:Constructor) RETURN c.constructorId AS id, c.constructor_name AS name, "
                     "c.constructorRef AS ref ORDER BY id SKIP $skip LIMIT $limit"),
    "circuits": ("MATCH (c:Circuit) RETURN count(c) AS n",
                 "MATCH (c:Circuit) RETURN c.circuitId AS id, c.circuit_name AS name, "
                 "c.circuit_loc AS location, c.circuit_country AS country "
                 "ORDER BY id SKIP $skip LIMIT $limit"),
    "races": ("MATCH (r:Race) RETURN count(r) AS n",
              "MATCH (r:Race)-[:AT_CIRCUIT]->(c:Circuit) MATCH (r)-[:IN_SEASON]->(s:Season) "
              "RETURN r.raceId AS id, r.name AS name, r.date AS date, r.round AS round, "
              "s.year AS year, c.circuitId AS circuit_id ORDER BY id SKIP $skip LIMIT $limit"),
})


def _to_date(value) -> date:
    if hasattr(value, "to_native"):
        value = value.to_native()
    if type(value) is not date:
        raise ValueError("Race date is not a date")
    return value


def load_catalog_from_graph(driver, *, database: str | None = None,
                            page_size: int = 500, timeout: float = 30.0) -> EntityCatalog:
    """Paginated read-only catalog capture; refuses partial/truncated reads."""
    if type(page_size) is not int or page_size < 1:
        raise ValueError("page_size must be a positive integer")
    from neo4j import READ_ACCESS, unit_of_work
    from neo4j.exceptions import DriverError, Neo4jError

    rows: dict[str, list[dict]] = {}
    expected: dict[str, int] = {}
    try:
        if driver is None:
            raise DriverError("Database unconfigured")
        options = {"default_access_mode": READ_ACCESS}
        if database is not None:
            options["database"] = database
        with driver.session(**options) as session:
            for table, (count_query, page_query) in _GRAPH_QUERIES.items():
                def count(tx, q=count_query):
                    return tx.run(q).single(strict=True)["n"]
                expected[table] = session.execute_read(unit_of_work(timeout=timeout)(count))
                rows[table] = []
                skip = 0
                while True:
                    def page(tx, q=page_query, s=skip):
                        return [dict(r) for r in tx.run(q, skip=s, limit=page_size)]
                    batch = session.execute_read(unit_of_work(timeout=timeout)(page))
                    rows[table].extend(batch)
                    if len(batch) < page_size:
                        break
                    skip += page_size
    except (Neo4jError, DriverError, OSError) as error:
        raise CatalogUnavailable("Graph catalog could not be read") from error
    for table, total in expected.items():
        if len(rows[table]) != total:
            raise CatalogUnavailable(f"Graph catalog read for {table} was incomplete")
    try:
        catalog = build_catalog(
            drivers=[DriverRecord(driver_id=r["id"], forename=r["forename"], surname=r["surname"],
                                  driver_ref=r["ref"]) for r in rows["drivers"]],
            constructors=[ConstructorRecord(constructor_id=r["id"], name=r["name"],
                                            constructor_ref=r["ref"]) for r in rows["constructors"]],
            circuits=[CircuitRecord(circuit_id=r["id"], name=r["name"], location=r["location"],
                                    country=r["country"]) for r in rows["circuits"]],
            races=[RaceRecord(race_id=r["id"], year=r["year"], round=r["round"], name=r["name"],
                              race_date=_to_date(r["date"]), circuit_id=r["circuit_id"])
                   for r in rows["races"]],
            source="neo4j_live",
            source_detail={f"graph_{k}_count": str(v) for k, v in expected.items()},
            availability_note="Live read-only paginated graph capture.")
    except (TypeError, ValueError) as error:
        raise CatalogUnavailable("Graph catalog contained unexpected values") from error
    return catalog


# ---------------------------------------------------------------------- Snapshot
def catalog_to_json(catalog: EntityCatalog) -> dict:
    p = catalog.provenance
    return {
        "provenance": {"source": p.source, "schema_version": p.schema_version,
                       "graph_schema_reference": p.graph_schema_reference,
                       "captured_at_utc": p.captured_at_utc, "counts": dict(p.counts),
                       "content_sha256": p.content_sha256, "source_detail": dict(p.source_detail),
                       "availability_note": p.availability_note},
        **_records_payload(catalog.drivers, catalog.constructors, catalog.circuits, catalog.races),
    }


def catalog_from_json(payload: dict) -> EntityCatalog:
    """Rebuild a saved snapshot and verify its content hash (no silent drift)."""
    prov = payload["provenance"]
    catalog = build_catalog(
        drivers=[DriverRecord(**r) for r in payload["drivers"]],
        constructors=[ConstructorRecord(**r) for r in payload["constructors"]],
        circuits=[CircuitRecord(**r) for r in payload["circuits"]],
        races=[RaceRecord(**{**r, "race_date": date.fromisoformat(r["race_date"])})
               for r in payload["races"]],
        source=prov["source"], source_detail=prov["source_detail"],
        availability_note=prov["availability_note"], captured_at_utc=prov["captured_at_utc"])
    if catalog.provenance.content_sha256 != prov["content_sha256"]:
        raise ValueError("Catalog snapshot content hash mismatch")
    return catalog
