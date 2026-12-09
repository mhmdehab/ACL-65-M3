"""Read-only live capability audit. Never imports the graph creation script."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from neo4j import GraphDatabase
from f1_assistant.config import load_settings

# Static audit queries; no natural-language input reaches Cypher.
QUERIES = {
    "nodes": "MATCH (n) UNWIND labels(n) AS label RETURN label, count(*) AS count, collect(DISTINCT keys(n)) AS property_sets ORDER BY label",
    "relationships": "MATCH (a)-[r]->(b) RETURN labels(a) AS source, type(r) AS relationship, labels(b) AS target, count(*) AS count ORDER BY source, relationship, target",
    "results": "MATCH (r:Result)-[:FOR_RACE]->(race:Race) RETURN count(r) AS entries, count(r.grid) AS grid, count(r.positionOrder) AS finishing_order, count(r.points) AS points, min(race.year) AS first_year, max(race.year) AS last_year",
    "qualifying": "MATCH (q:Qualifying)-[:FOR_RACE]->(race:Race) RETURN count(q) AS entries, count(q.position) AS position, count(q.q3) AS recorded_q3_times, min(race.year) AS first_year, max(race.year) AS last_year, count(DISTINCT race) AS races",
    "pit_stops": "MATCH (p:PitStop)-[:FOR_RACE]->(race:Race) RETURN count(p) AS stops, count(p.milliseconds) AS durations, min(p.milliseconds) AS min_ms, max(p.milliseconds) AS max_ms, min(race.year) AS first_year, max(race.year) AS last_year",
    "status": "MATCH (r:Result)-[:HAS_STATUS]->(s:Status) RETURN s.status AS status, count(r) AS entries ORDER BY entries DESC",
    "circuit": "MATCH (c:Circuit) RETURN count(c) AS circuits, count(c.circuit_loc) AS locations, count(c.circuit_country) AS countries",
    "driver_team_season": "MATCH (r:Result)-[:BY_DRIVER]->(d:Driver), (r)-[:FOR_CONSTRUCTOR]->(c:Constructor), (r)-[:FOR_RACE]->(:Race)-[:IN_SEASON]->(s:Season) RETURN count(r) AS linked_entries, count(DISTINCT d) AS drivers, count(DISTINCT c) AS teams, min(s.year) AS first_year, max(s.year) AS last_year",
    "course_example": "MATCH (d:Driver {driverId:$driver_id})<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race)-[:AT_CIRCUIT]->(c:Circuit {circuitId:$circuit_id}) WHERE race.year < $before_year RETURN d.forename+' '+d.surname AS driver, c.circuit_name AS circuit, count(DISTINCT CASE WHEN r.positionOrder=1 THEN race END) AS wins",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new evidence path")
    settings = load_settings().neo4j
    if settings is None:
        raise SystemExit("Neo4j is not configured")
    results = {}
    with GraphDatabase.driver(settings.uri, auth=(settings.username, settings.password), connection_timeout=10) as driver:
        with driver.session(database=settings.database, default_access_mode="READ") as session:
            for name, query in QUERIES.items():
                params = dict(driver_id=1, circuit_id=9, before_year=2020) if name == "course_example" else {}
                results[name] = {"query": query, "parameters": params,
                                 "rows": session.execute_read(lambda tx: tx.run(query, params).data())}
    report = {"captured_utc": datetime.now(timezone.utc).isoformat(), "access": "READ", "results": results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    print(json.dumps({k: v["rows"] for k, v in results.items() if k not in ("nodes", "relationships", "status")}, indent=2))


if __name__ == "__main__":
    main()
