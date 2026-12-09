"""Verify constructor aggregates against independent CSV facts using read-only Neo4j queries."""
import argparse
import csv
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

from neo4j import GraphDatabase

from f1_assistant.config import load_settings
from f1_assistant.retrieval.adapter import GraphRetriever
from f1_assistant.serialization import to_json_value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output file; verification evidence is preserved")
    root = Path(__file__).resolve().parents[1]
    settings = load_settings(project_root=root)
    if settings.neo4j is None:
        raise SystemExit("Neo4j is not configured")

    def table(name):
        with (settings.paths.data_dir / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    results, races, constructors = [table(name) for name in ("results", "races", "constructors")]
    race_map = {int(r["raceId"]): r for r in races}
    names = {int(c["constructorId"]): c["name"] for c in constructors}

    def oracle(params):
        selected = []
        for row in results:
            race = race_map[int(row["raceId"])]
            year = int(race["year"])
            if int(row["constructorId"]) != params["constructor_id"]:
                continue
            if params.get("start_year") is not None and year < params["start_year"]:
                continue
            if params.get("end_year") is not None and year > params["end_year"]:
                continue
            if params.get("circuit_id") is not None and int(race["circuitId"]) != params["circuit_id"]:
                continue
            selected.append(row)
        if not selected:
            return []
        podiums = {(r["raceId"], r["driverId"]) for r in selected if 1 <= int(r["positionOrder"]) <= 3}
        return [dict(Constructor=names[params["constructor_id"]],
            GP_Points=sum(float(r["points"]) for r in selected),
            Wins=len({r["raceId"] for r in selected if int(r["positionOrder"]) == 1}),
            Podium_Finishes=len(podiums), Podium_Races=len({r for r, _ in podiums}),
            Entries=len(selected), Races_With_Data=len({r["raceId"] for r in selected}))]

    cases = [dict(constructor_id=cid, start_year=start, end_year=end, circuit_id=circuit)
             for cid, start, end, circuit in (
                 (131, None, None, None), (1, None, None, None), (3, 1996, 1996, None),
                 (9, 2010, 2013, None), (131, 2021, 2021, 9), (6, 1950, 1965, None),
                 (15, 2023, 2023, None), (210, 2021, 2021, None), (37, 1976, 1976, None),
                 (32, None, None, None), (205, None, None, None), (208, None, None, None),
                 (131, 1950, 1950, None), (999999, None, None, None), (1, 1950, 2019, 9))]
    config = settings.neo4j
    reports = []
    with GraphDatabase.driver(config.uri, auth=(config.username, config.password),
                              connection_timeout=10, max_transaction_retry_time=0) as driver:
        def counts():
            with driver.session(database=config.database, default_access_mode="READ") as session:
                return session.execute_read(lambda tx: (
                    tx.run("MATCH (n) RETURN count(n)").single()[0],
                    tx.run("MATCH ()-[r]->() RETURN count(r)").single()[0]))

        before = counts()
        retriever = GraphRetriever(driver, database=config.database)
        for params in cases:
            actual = retriever.retrieve("constructor_performance", **params)
            expected = oracle(params)
            assert actual.status == ("success" if expected else "no_data"), params
            rows = to_json_value(actual.rows)
            assert len(rows) == len(expected), (params, rows, expected)
            for got, want in zip(rows, expected, strict=True):
                assert math.isclose(got["GP_Points"], want["GP_Points"], rel_tol=0, abs_tol=1e-7)
                assert {k: v for k, v in got.items() if k != "GP_Points"} == {
                    k: v for k, v in want.items() if k != "GP_Points"}, (params, rows, expected)
            assert actual.scope.observation_count == sum(r["Entries"] for r in expected)
            repeated = retriever.retrieve("constructor_performance", **params)
            assert actual.rows == repeated.rows
            reports.append(dict(parameters=params, passed=True, rows=rows, csv_expected=expected,
                                coverage_start=actual.scope.coverage_start, coverage_end=actual.scope.coverage_end))
        assert counts() == before, "Graph counts changed during read-only verification"
    report = dict(timestamp=datetime.now(timezone.utc).isoformat(), passed=len(reports),
                  cases=reports, graph_counts=before, method="Read-only Neo4j; independent source CSV comparison; repeated queries",
                  source_sha256={str(p.relative_to(root)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
                                 for p in [root / "src/f1_assistant/retrieval/templates.py",
                                           root / "src/f1_assistant/retrieval/adapter.py"]})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as f:
        json.dump(to_json_value(report), f, indent=2)
        f.write("\n")
    print(f"{len(reports)} constructor queries matched CSV facts and repeated unchanged.")


if __name__ == "__main__":
    main()
