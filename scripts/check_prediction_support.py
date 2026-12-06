"""Explicit read-only CSV parity and exclusive-cutoff verification."""
import csv
import json
from datetime import date, timedelta
from pathlib import Path
from neo4j import GraphDatabase
from f1_assistant.config import load_settings
from f1_assistant.retrieval.support import PredictionSupportRetriever
from f1_assistant.serialization import to_json


def main():
    root = Path(__file__).resolve().parents[1]
    settings = load_settings(project_root=root)
    if settings.neo4j is None:
        raise SystemExit('Neo4j is not configured')
    def read(name):
        with (settings.paths.data_dir / (name+'.csv')).open(encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))
    results = read('results')
    races = {int(r['raceId']): r for r in read('races')}
    drivers = {int(d['driverId']): d['forename']+' '+d['surname'] for d in read('drivers')}
    circuits = {int(c['circuitId']): c['name'] for c in read('circuits')}
    constructors = {int(c['constructorId']): c['name'] for c in read('constructors')}
    statuses = {r['statusId']: r['status'] for r in read('status')}
    def expected(name, p):
        rr = [r for r in results if date.fromisoformat(races[int(r['raceId'])]['date']) < p['cutoff_date']]
        if name == 'driver_circuit_record':
            rr = [r for r in rr if int(r['driverId']) == p['driver_id'] and int(races[int(r['raceId'])]['circuitId']) == p['circuit_id']]
        else:
            rr = [r for r in rr if int(r['constructorId']) == p['constructor_id']]
        if not rr:
            return (), None, None
        dates = [date.fromisoformat(races[int(r['raceId'])]['date']) for r in rr]
        if name == 'driver_circuit_record':
            finishes = {}
            for r in rr:
                key = r['raceId']
                value = int(r['positionOrder'])
                finishes[key] = min(finishes.get(key,value),value)
            values = list(finishes.values())
            row = dict(Driver=drivers[p['driver_id']], Circuit=circuits[p['circuit_id']],
                Races_With_Data=len(values), Races_With_Finish=len(values), Wins=values.count(1),
                Podium_Races=sum(1 <= f <= 3 for f in values), Best_Finish=min(values), Mean_Finish=sum(values)/len(values))
        else:
            known = [statuses[r['statusId']] for r in rr if r['statusId'] in statuses]
            classified = sum(s == 'Finished' or s.startswith('+') for s in known)
            row = dict(Constructor=constructors[p['constructor_id']], Entries=len(rr), Entries_With_Status=len(known),
                Entries_Missing_Status=len(rr)-len(known), Classified_Finishes=classified,
                Classified_Finish_Rate=classified/len(known) if known else None)
        return (row,), min(dates), max(dates)
    cases=[]
    # Same event day and following day: the first excludes the entire target race;
    # the second includes it. No target result is ever submitted as an input.
    for race_id, driver_id, constructor_id in [(1019,1,131), (1119,846,1), (1,1,1), (833,1,1), (880,1,131)]:
        race=races[race_id]
        for cutoff in (date.fromisoformat(race['date']), date.fromisoformat(race['date'])+timedelta(days=1)):
            cases.append(('driver_circuit_record', dict(driver_id=driver_id, circuit_id=int(race['circuitId']), cutoff_date=cutoff)))
            cases.append(('constructor_reliability', dict(constructor_id=constructor_id, cutoff_date=cutoff)))
    for cutoff in (date(1900,1,1),date(1950,5,13),date(1950,5,14)):
        cases += [('driver_circuit_record', dict(driver_id=579,circuit_id=9,cutoff_date=cutoff)),
                  ('constructor_reliability', dict(constructor_id=6,cutoff_date=cutoff))]
    cases += [('driver_circuit_record',dict(driver_id=9999,circuit_id=9,cutoff_date=date(2024,1,1))),
              ('constructor_reliability',dict(constructor_id=9999,cutoff_date=date(2024,1,1)))]
    # Explicit historical duplicate driver/race case.
    seen=set()
    for duplicate in results:
        key = (duplicate['driverId'], duplicate['raceId'])
        if key in seen:
            break
        seen.add(key)
    else:
        raise AssertionError('Expected historical duplicate source records')
    race=races[int(duplicate['raceId'])]
    cases.append(('driver_circuit_record',dict(driver_id=int(duplicate['driverId']),circuit_id=int(race['circuitId']),cutoff_date=date.fromisoformat(race['date'])+timedelta(days=1))))
    checks=[]
    s=settings.neo4j
    with GraphDatabase.driver(s.uri,auth=(s.username,s.password),connection_timeout=10) as driver:
        retriever=PredictionSupportRetriever(driver,database=s.database)
        def counts():
            with driver.session(database=s.database,default_access_mode='READ') as session:
                return [session.execute_read(lambda tx: tx.run('MATCH (n) RETURN count(n)').single()[0]),
                        session.execute_read(lambda tx: tx.run('MATCH ()-[r]->() RETURN count(r)').single()[0])]
        before=counts()
        for name,p in cases:
            result=retriever.retrieve_support(name,**p)
            rows,start,end=expected(name,p)
            assert result.status == ('success' if rows else 'no_data'), (name,p,result.status)
            actual=[dict(r) for r in result.rows]
            reference=[dict(r) for r in rows]
            if rows:
                key='Mean_Finish' if name=='driver_circuit_record' else 'Classified_Finish_Rate'
                a,b=actual[0].pop(key),reference[0].pop(key)
                assert a == b or abs(a-b)<1e-12
            assert actual == reference, (name,p,actual,reference)
            assert result.scope.coverage_start == start and result.scope.coverage_end == end
            assert end is None or end < p['cutoff_date']
            assert result.scope.requested.cutoff_date == p['cutoff_date']
            assert result.graph is None
            to_json(result)
            repeat=retriever.retrieve_support(name,**p)
            assert repeat.rows == result.rows
            checks.append(dict(template=name,parameters={k:v.isoformat() if type(v) is date else v for k,v in p.items()},
                status=result.status,observations=result.scope.observation_count,coverage_end=end.isoformat() if end else None))
        assert counts()==before
    (root/'docs/prediction-support-verification.json').write_text(json.dumps(dict(checks=checks,
        graph_counts_before_after=before,oracle='Independent source CSV calculations; exclusive date comparison'),indent=2)+'\n',encoding='utf-8')
    print(f'{len(checks)} live supporting-fact cases passed; exclusive cutoff and CSV parity verified; graph counts unchanged.')


if __name__ == '__main__':
    main()
