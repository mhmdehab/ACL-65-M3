"""Read-only live verification against independent source CSV calculations.

Run explicitly; never invoked by imports or ordinary unit tests. No graph writes.
"""
import csv
import json
from collections import defaultdict
from pathlib import Path

from neo4j import GraphDatabase
from f1_assistant.config import load_settings
from f1_assistant.retrieval.adapter import GraphRetriever
from f1_assistant.serialization import to_json


def main():
    root = Path(__file__).resolve().parents[1]
    settings = load_settings(project_root=root)
    if settings.neo4j is None:
        raise SystemExit('Neo4j is not configured')
    def table(name):
        with (settings.paths.data_dir / name).open(encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))
    results, races, drivers, constructors, pits = [table(n + '.csv') for n in
        ('results', 'races', 'drivers', 'constructors', 'pit_stops')]
    race_map = {int(r['raceId']): r for r in races}
    driver_map = {int(d['driverId']): d['forename'] + ' ' + d['surname'] for d in drivers}
    constructor_map = {int(c['constructorId']): c['name'] for c in constructors}
    def select(params):
        return [r for r in results
            if ('driver_id' not in params or int(r['driverId']) == params['driver_id'])
            and ('constructor_id' not in params or int(r['constructorId']) == params['constructor_id'])
            and ('race_id' not in params or int(r['raceId']) == params['race_id'])
            and ('season' not in params or int(race_map[int(r['raceId'])]['year']) == params['season'])
            and ('start_year' not in params or int(race_map[int(r['raceId'])]['year']) >= params['start_year'])
            and ('end_year' not in params or int(race_map[int(r['raceId'])]['year']) <= params['end_year'])]
    def oracle(name, p):
        rr = select(p)
        if name == 'driver_season_summary':
            return [] if not rr else [dict(Driver=driver_map[p['driver_id']], Season=p['season'],
                GP_Points=sum(float(r['points']) for r in rr),
                Wins=len({r['raceId'] for r in rr if r['positionOrder']=='1'}),
                Entries=len({r['raceId'] for r in rr}))]
        if name == 'driver_podiums':
            return [] if not rr else [dict(Driver=driver_map[p['driver_id']],
                Podium_Races=len({r['raceId'] for r in rr if 1 <= int(r['positionOrder']) <= 3}),
                Races_With_Data=len({r['raceId'] for r in rr}),
                Scope=dict(start_year=p.get('start_year'), end_year=p.get('end_year')))]
        if name == 'constructor_season_points':
            return [] if not rr else [dict(Constructor=constructor_map[p['constructor_id']],
                Season=p['season'], GP_Points=sum(float(r['points']) for r in rr), Entries=len(rr))]
        if name == 'teammate_head_to_head':
            best = {}
            for r in rr:
                d = int(r['driverId'])
                if d in (p['driver_a_id'], p['driver_b_id']):
                    key = (r['raceId'], int(r['constructorId']), d)
                    best[key] = min(best.get(key, 9999), int(r['positionOrder']))
            totals = {}
            for (race, c, d), a in best.items():
                if d != p['driver_a_id'] or (race,c,p['driver_b_id']) not in best:
                    continue
                b = best[(race,c,p['driver_b_id'])]
                row = totals.setdefault(c, dict(Constructor_ID=c, Constructor=constructor_map[c],
                    Shared_Races=0, Driver_A_Ahead=0, Driver_B_Ahead=0, Ties=0))
                row['Shared_Races'] += 1
                row['Driver_A_Ahead' if a < b else 'Driver_B_Ahead' if b < a else 'Ties'] += 1
            return list(totals.values())
        if name == 'race_podium':
            return [dict(Race=race_map[int(r['raceId'])]['name'], Date=race_map[int(r['raceId'])]['date'],
                Driver=driver_map[int(r['driverId'])], Constructor=constructor_map[int(r['constructorId'])],
                Finish=int(r['positionOrder'])) for r in rr if 1 <= int(r['positionOrder']) <= 3]
        if name == 'grid_finish_gains':
            rows = [dict(Driver=driver_map[int(r['driverId'])], Grid=int(r['grid']),
                Finish=int(r['positionOrder']), Places_Gained=int(r['grid'])-int(r['positionOrder']))
                for r in rr if int(r['grid']) > 0 and int(r['positionOrder']) > 0]
            return [r for r in rows if r['Places_Gained'] == max(x['Places_Gained'] for x in rows)] if p.get('extreme_only') else rows
        if name == 'fastest_pit_stops':
            rows = [dict(Driver=driver_map[int(r['driverId'])], Stop=int(r['stop']), Lap=int(r['lap']),
                Recorded_Duration_ms=int(r['milliseconds'])) for r in pits
                if int(r['raceId']) == p['race_id'] and int(r['milliseconds']) > 0
                and ('driver_id' not in p or int(r['driverId']) == p['driver_id'])]
            return [r for r in rows if r['Recorded_Duration_ms'] == min(x['Recorded_Duration_ms'] for x in rows)] if p.get('extreme_only') else rows
        counts = defaultdict(set)
        for r in rr:
            counts[int(r['driverId'])].add(r['raceId'])
        return [dict(Driver_ID=d, Driver=driver_map[d], GP_Entries=len(v)) for d,v in counts.items()]

    cases = [
        ('driver_season_summary', dict(driver_id=1, season=2021)),
        ('driver_season_summary', dict(driver_id=9, season=2021)),
        ('driver_season_summary', dict(driver_id=1, season=1900)),
        ('driver_podiums', dict(driver_id=844)),
        ('driver_podiums', dict(driver_id=1, start_year=2020, end_year=2021)),
        ('driver_podiums', dict(driver_id=9, start_year=2021, end_year=2021)),
        ('constructor_season_points', dict(constructor_id=6, season=2022)),
        ('teammate_head_to_head', dict(driver_a_id=846, driver_b_id=817, constructor_id=1)),
        ('teammate_head_to_head', dict(driver_a_id=579, driver_b_id=647, start_year=1950, end_year=1960)),
        ('race_podium', dict(race_id=1019)),
        ('grid_finish_gains', dict(race_id=1069, extreme_only=True)),
        ('grid_finish_gains', dict(race_id=1069)),
        ('fastest_pit_stops', dict(race_id=1119, extreme_only=True)),
        ('fastest_pit_stops', dict(race_id=1119, driver_id=1)),
        ('fastest_pit_stops', dict(race_id=833)),
        ('season_drivers', dict(season=2021)),
        ('season_drivers', dict(season=1954)),
    ]
    # Exercise historical duplicates, tied gains, raw grid 0, and >100 pit rows using real data.
    grouped = defaultdict(list)
    for row in results:
        grouped[int(row['raceId'])].append(row)
    duplicate_race = next(race for race, rr in grouped.items() if len({r['driverId'] for r in rr}) < len(rr))
    cases += [('race_podium', dict(race_id=duplicate_race))]
    tied_race = next(race for race, rr in grouped.items() if len(
        oracle('grid_finish_gains', dict(race_id=race, extreme_only=True))) > 1)
    cases += [('grid_finish_gains', dict(race_id=tied_race, extreme_only=True))]
    grid_zero = next(r for r in results if r['grid']=='0')
    cases += [('grid_finish_gains', dict(race_id=int(grid_zero['raceId']), driver_id=int(grid_zero['driverId'])))]
    pit_counts = defaultdict(int)
    for p in pits:
        pit_counts[int(p['raceId'])] += 1
    cases += [('fastest_pit_stops', dict(race_id=max(pit_counts, key=pit_counts.get)))]
    # Deliberate scope/duplicate/tie cases, beyond smoke-test query execution.
    cases += [
        ('teammate_head_to_head', dict(driver_a_id=373, driver_b_id=374, constructor_id=172, start_year=1964, end_year=1964)),
        ('teammate_head_to_head', dict(driver_a_id=374, driver_b_id=373, constructor_id=172, start_year=1964, end_year=1964)),
        ('teammate_head_to_head', dict(driver_a_id=846, driver_b_id=817, start_year=2021, end_year=2021)),
        ('teammate_head_to_head', dict(driver_a_id=846, driver_b_id=817, constructor_id=6)),
        ('driver_podiums', dict(driver_id=373, start_year=1964, end_year=1964)),
        ('driver_podiums', dict(driver_id=1, start_year=2020, end_year=2020)),
        ('driver_podiums', dict(driver_id=1, start_year=2021, end_year=2021)),
        ('driver_podiums', dict(driver_id=1)),
        ('constructor_season_points', dict(constructor_id=210, season=2021)),
        ('fastest_pit_stops', dict(race_id=961, extreme_only=True)),
        ('fastest_pit_stops', dict(race_id=970, extreme_only=True)),
        ('fastest_pit_stops', dict(race_id=1058, extreme_only=True)),
        ('fastest_pit_stops', dict(race_id=961, driver_id=9999)),
        ('grid_finish_gains', dict(race_id=1069, driver_id=20)),
        ('grid_finish_gains', dict(race_id=1069, driver_id=20, extreme_only=True)),
        ('season_drivers', dict(season=1950)),
    ]
    seen = set()
    for name, params in list(cases):
        if name in seen:
            continue
        seen.add(name)
        key = next(k for k in ('season', 'race_id', 'driver_a_id', 'driver_id') if k in params)
        cases.append((name, {**params, key: 9999}))
    s = settings.neo4j
    checks = []
    with GraphDatabase.driver(s.uri, auth=(s.username,s.password), connection_timeout=10) as driver:
        retriever = GraphRetriever(driver, database=s.database)
        def fingerprint():
            with driver.session(database=s.database, default_access_mode='READ') as session:
                return session.execute_read(lambda tx: tuple(tx.run('MATCH (n) RETURN count(n) AS n').single())) + session.execute_read(lambda tx: tuple(tx.run('MATCH ()-[r]->() RETURN count(r) AS r').single()))
        before = fingerprint()
        for name, params in cases:
            actual = retriever.retrieve(name, **params)
            expected = oracle(name, params)
            assert actual.status == ('success' if expected else 'no_data'), (name, params, actual.status)
            if name == 'fastest_pit_stops':
                expected.sort(key=lambda r: (r['Recorded_Duration_ms'], r['Driver'], r['Stop'], r['Lap']))
            elif name == 'season_drivers':
                expected.sort(key=lambda r: (r['Driver'], r['Driver_ID']))
            assert sorted(map(to_json, actual.rows)) == sorted(map(to_json, expected[:100])), (name, params)
            assert actual.scope.total_matching_rows == len(expected)
            assert actual.scope.truncated == (len(expected)>100)
            graph_templates = {'race_podium', 'grid_finish_gains', 'fastest_pit_stops', 'season_drivers'}
            assert (actual.graph is not None) == (name in graph_templates and bool(expected))
            if actual.graph:
                nodes = {n.key: n for n in actual.graph.nodes}
                event_label = 'PitStop' if name == 'fastest_pit_stops' else 'Result'
                assert len([n for n in nodes.values() if event_label in n.labels]) == len(actual.rows)
                expected_edges = (3 if name == 'race_podium' else 2) * len(actual.rows)
                if name == 'season_drivers':
                    expected_edges += len([n for n in nodes.values() if 'Race' in n.labels])
                assert len(actual.graph.edges) == expected_edges
                targets = {'BY_DRIVER': 'Driver', 'FOR_RACE': 'Race', 'FOR_CONSTRUCTOR': 'Constructor'}
                targets['IN_SEASON'] = 'Season'
                for edge in actual.graph.edges:
                    assert ('Race' if edge.relationship == 'IN_SEASON' else event_label) in nodes[edge.source].labels
                    assert targets[edge.relationship] in nodes[edge.target].labels
                if name == 'season_drivers':
                    assert {n.properties['year'] for n in nodes.values() if 'Season' in n.labels} == {params['season']}
                else:
                    assert {n.properties['raceId'] for n in nodes.values() if 'Race' in n.labels} == {params['race_id']}
            if name == 'fastest_pit_stops' and params.get('race_id') in (961,970,1058) and params.get('extreme_only'):
                assert len(actual.rows) == 2, 'Real minimum-duration ties must both survive'
            if name == 'constructor_season_points' and params == dict(constructor_id=210,season=2021):
                assert actual.status == 'success' and actual.rows[0]['GP_Points'] == 0
            if name == 'teammate_head_to_head' and params.get('constructor_id') == 172:
                assert actual.status == 'success' and actual.rows[0]['Shared_Races'] > 0
            if name == 'teammate_head_to_head':
                assert all(r['Shared_Races'] == r['Driver_A_Ahead'] + r['Driver_B_Ahead'] + r['Ties'] for r in actual.rows)
            to_json(actual)
            repeated = retriever.retrieve(name, **params)
            assert actual.rows == repeated.rows and actual.graph == repeated.graph
            checks.append(dict(template=name, parameters=params, status=actual.status,
                rows=len(actual.rows), total=actual.scope.total_matching_rows, truncated=actual.scope.truncated))
        assert fingerprint() == before
    report = dict(checks=checks, graph_counts_before_after=before,
        oracle='Independent Milestone 1 CSV calculations; no handwritten totals',
        limitations='Node/edge counts checked unchanged; this is not a full property hash or exhaustive QA benchmark.')
    (root/'docs/retrieval-verification.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(f'{len(checks)} live CSV parity cases passed; repeated results stable; graph counts unchanged.')


if __name__ == '__main__':
    main()
