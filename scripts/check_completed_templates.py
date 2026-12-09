"""Execute every added operation through deployed understanding and live retrieval.

Cross-check graph answers against independently grouped source CSV data. No LLM
calls, graph writes, training changes or changes to frozen benchmarks.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

import pandas as pd
from neo4j import GraphDatabase

from f1_assistant.classification.deployment import load_understanding
from f1_assistant.config import load_settings
from f1_assistant.entities.catalog import load_catalog_from_graph
from f1_assistant.entities.index import CatalogIndex, load_alias_config
from f1_assistant.llm.evidence import qa_snapshot
from f1_assistant.llm.fallbacks import qa_answer
from f1_assistant.retrieval.adapter import GraphRetriever
from f1_assistant.retrieval.extended_templates import COLUMNS

ROOT = Path(__file__).resolve().parents[1]
PROBES = [
    ('circuit-podiums', 'Lewis Hamilton podiums at Silverstone', 'driver_circuit_podiums', 'success'),
    ('circuit-average', 'Lewis Hamilton average finish at Silverstone before 2020', 'driver_circuit_average_finish', 'success'),
    ('constructor-average', 'Ferrari average finish in 2021', 'constructor_average_finish', 'success'),
    ('reliability', 'How reliable was Williams between 2014 and 2021?', 'constructor_reliability', 'success'),
    ('teammate-points', 'Compare Lewis Hamilton and Valtteri Bottas teammate points between 2017 and 2021', 'teammate_points', 'success'),
    ('finisher', 'Who finished in position 11 at the 2022 Bahrain GP?', 'race_finisher', 'success'),
    ('location', 'where is Silverstone', 'circuit_location', 'success'),
    ('races-at-circuit', 'How many races has Silverstone hosted before 2020?', 'circuit_race_count', 'success'),
    ('race-pole', 'Who qualified on pole at the 2021 Italian GP?', 'qualifying_pole', 'success'),
    ('season-poles-tie', 'Who had the most recorded poles in 2021?', 'qualifying_pole_totals', 'success'),
    ('career-poles', 'Lewis Hamilton career pole count', 'qualifying_pole_totals', 'success'),
    ('q3', 'Lando Norris recorded Q3 times in 2021', 'qualifying_q3_recorded', 'success'),
    ('q3-zero', 'Robert Kubica recorded Q3 times in 2021', 'qualifying_q3_recorded', 'success'),
    ('average-stops', 'Average pit stops per entered driver at the 2021 Italian GP', 'pit_average_count', 'success'),
    ('gp-leader', 'Who scored the most GP points in 2021?', 'season_gp_points_leader', 'success'),
    ('team-changes', 'Which drivers changed teams between 2020 and 2021?', 'season_team_changes', 'success'),
    ('season-races', 'How many races were held in 2021?', 'season_race_count', 'success'),
    ('fastest-lap', 'Who set the fastest lap at the 2021 Italian GP?', 'race_fastest_lap', 'success'),
    ('birth', 'When was Lewis Hamilton born?', 'driver_biography', 'success'),
    ('nationality', 'What nationality is Lewis Hamilton?', 'driver_biography', 'success'),
    ('empty-result', 'Oscar Piastri podiums at Silverstone before 1960', 'driver_circuit_podiums', 'no_data'),
    ('missing-pit-records', 'Average pit stops per driver at the 2021 Belgian GP', 'pit_average_count', 'no_data'),
    ('missing-qualifying', 'Juan Manuel Fangio career pole count', 'qualifying_pole_totals', 'no_data'),
    ('unknown-seasons', 'Who changed teams between 2090 and 2091?', 'season_team_changes', 'no_data'),
]


class CsvOracle:
    def __init__(self):
        folder = ROOT/'Milestone 1/data'
        self.tables = {name:pd.read_csv(folder/f'{name}.csv', na_values=[r'\N']) for name in
                       ('results','races','drivers','constructors','circuits','status','qualifying','pit_stops')}
        self.results = self.tables['results'].merge(self.tables['races'][['raceId','year','circuitId']])
        self.results = self.results.merge(self.tables['status'], on='statusId', how='left')
        self.names = self.tables['drivers'].set_index('driverId').apply(lambda d:d.forename+' '+d.surname, axis=1).to_dict()

    def filtered(self, frame, parameters):
        frame = frame.copy()
        for key, column in (('driver_id','driverId'),('constructor_id','constructorId'),('circuit_id','circuitId'),('race_id','raceId')):
            if parameters.get(key) is not None:
                frame = frame.loc[frame[column] == parameters[key]]
        start, end = parameters.get('start_year'), parameters.get('end_year')
        if start is not None:
            frame = frame.loc[frame.year.between(start,end)]
        if parameters.get('season') is not None:
            frame = frame.loc[frame.year == parameters['season']]
        return frame

    def verify(self, template, parameters, rows):
        p = parameters
        data = self.filtered(self.results, p)
        def equal(actual, expected):
            return math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-10) if isinstance(expected,float) else actual == expected
        def subset(row, expected):
            assert all(equal(row[k], v) for k,v in expected.items()), (template, row, expected)
        first = rows[0]
        if template == 'constructor_reliability':
            classified = data.status.fillna('').str.match(r'^(Finished$|\+)')
            subset(first, dict(Entries=len(data), Classified=int(classified.sum()), Reliability=float(classified.mean())))
        elif template in ('driver_circuit_average_finish','constructor_average_finish'):
            eligible = data.loc[~data.status.isin(['Did not qualify','Did not prequalify','Withdrew'])]
            expected = dict(Avg_Finish=float(eligible.positionOrder.mean()))
            expected['Starts' if template.startswith('driver') else 'Entries'] = eligible.raceId.nunique() if template.startswith('driver') else len(eligible)
            subset(first, expected)
        elif template == 'driver_circuit_podiums':
            subset(first, dict(Podium_Races=data.loc[data.positionOrder.between(1,3)].raceId.nunique(), Races_With_Data=data.raceId.nunique()))
        elif template == 'teammate_points':
            totals = data.groupby(['driverId','constructorId','raceId']).points.sum().reset_index()
            a = totals.loc[totals.driverId == p['driver_a_id']]
            b = totals.loc[totals.driverId == p['driver_b_id']]
            shared = a.merge(b,on=['constructorId','raceId'],suffixes=('_a','_b'))
            expected = shared.groupby('constructorId').agg(shared=('raceId','size'),a=('points_a','sum'),b=('points_b','sum'))
            assert len(rows) == len(expected)
            for row in rows:
                match = expected.loc[row['Constructor_ID']]
                subset(row,dict(Shared_Races=int(match.shared),Driver_A_GP_Points=float(match.a),Driver_B_GP_Points=float(match.b)))
        elif template in ('race_finisher','race_fastest_lap'):
            if template == 'race_finisher':
                selected = data.loc[data.positionOrder == p['finish_position']]
            else:
                selected = data.loc[data['rank']==1] if p.get('driver_id') is None else data
                selected = selected.loc[selected.fastestLapTime.notna()]
            assert sorted(row['Driver'] for row in rows) == sorted(self.names[i] for i in selected.driverId)
            if template == 'race_fastest_lap':
                assert sorted(row['Fastest_Lap_Time'] for row in rows) == sorted(selected.fastestLapTime.tolist())
        elif template in ('circuit_location','circuit_race_count'):
            circuit = self.tables['circuits'].set_index('circuitId').loc[p['circuit_id']]
            if template == 'circuit_location':
                subset(first, dict(Circuit=circuit['name'],City=circuit.location,Country=circuit.country))
            else:
                races = self.filtered(self.tables['races'],p)
                subset(first,dict(Races_Held=races.raceId.nunique()))
        elif template.startswith('qualifying_'):
            q = self.tables['qualifying'].merge(self.tables['races'][['raceId','year','circuitId']])
            q = self.filtered(q,p)
            if template == 'qualifying_pole':
                selected = q.loc[q.position==1]
                assert sorted(row['Driver'] for row in rows) == sorted(self.names[i] for i in selected.driverId)
            elif template == 'qualifying_q3_recorded':
                subset(first,dict(Recorded_Q3_Times=q.loc[q.q3.notna()].raceId.nunique(),Qualifying_Entries=len(q)))
            else:
                expected = q.groupby('driverId').agg(entries=('qualifyId','size'),poles=('position',lambda v:int((v==1).sum())))
                if p.get('extreme_only'):
                    expected = expected.loc[expected.poles==expected.poles.max()]
                assert len(rows) == len(expected)
                actual = {r['Driver']:r['Recorded_Poles'] for r in rows}
                assert actual == {self.names[i]:int(v.poles) for i,v in expected.iterrows()}
        elif template == 'pit_average_count':
            stops = self.filtered(self.tables['pit_stops'],p)
            entries = data.driverId.nunique()
            subset(first,dict(Entered_Drivers=entries,Recorded_Stops=len(stops),Average_Stops_Per_Entered_Driver=float(len(stops)/entries)))
        elif template == 'season_gp_points_leader':
            scores = data.groupby('driverId').points.sum()
            leaders = scores.loc[scores==scores.max()]
            assert {r['Driver']:r['GP_Points'] for r in rows} == {self.names[i]:v for i,v in leaders.items()}
        elif template == 'season_team_changes':
            counts = self.results.loc[self.results.year.isin([p['season_a'],p['season_b']])].groupby(['driverId','year','constructorId']).size().rename('entries').reset_index()
            primary = counts.sort_values(['entries','constructorId'],ascending=[False,True]).drop_duplicates(['driverId','year'])
            matrix = primary.pivot(index='driverId',columns='year',values='constructorId').dropna()
            changed = matrix.loc[matrix[p['season_a']] != matrix[p['season_b']]]
            assert first['Drivers_Changed'] == len(changed)
            assert {r['Driver'] for r in rows if r['Driver'] is not None} == {self.names[i] for i in changed.index}
            for row in rows:
                if row['Driver']:
                    driver = next(i for i,n in self.names.items() if n==row['Driver'])
                    subset(row,dict(Old_Constructor_ID=int(changed.loc[driver,p['season_a']]),New_Constructor_ID=int(changed.loc[driver,p['season_b']])))
        elif template == 'season_race_count':
            subset(first,dict(Races_Held=len(self.tables['races'].loc[self.tables['races'].year==p['season']])))
        elif template == 'driver_biography':
            d = self.tables['drivers'].set_index('driverId').loc[p['driver_id']]
            subset(first,dict(Date_Of_Birth=d.dob,Nationality=d.nationality))
        else:
            raise AssertionError(f'No independent oracle for {template}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new immutable report path')
    settings = load_settings().neo4j
    oracle, records = CsvOracle(), []
    with GraphDatabase.driver(settings.uri,auth=(settings.username,settings.password)) as driver:
        index = CatalogIndex(load_catalog_from_graph(driver,database=settings.database),load_alias_config(ROOT/'config/entity-aliases.json'))
        engine = load_understanding(ROOT,index)
        retriever = GraphRetriever(driver,database=settings.database)
        for case_id, question, template, expected_status in PROBES:
            response = engine.understand(question)
            record = dict(id=case_id,question=question,expected_template=template,understanding_status=response.status,
                          template_id=response.template_id,parameters=response.parameters,passed=False)
            if response.status=='ready':
                result = retriever.retrieve(response.template_id,**response.parameters)
                record.update(status=result.status,rows=list(result.rows),answer=qa_answer(qa_snapshot(question,response.entities,response.semantics,result)))
                record['passed'] = result.template_id==template and result.status==expected_status
                if result.status=='success' and record['passed']:
                    try:
                        oracle.verify(template,response.parameters,result.rows)
                        record['csv_oracle']='passed'
                        graphical = template in {'race_finisher', 'qualifying_pole', 'race_fastest_lap', 'season_team_changes'}
                        has_records = any(row.get('Driver') for row in result.rows)
                        assert bool(result.graph) == (graphical and has_records)
                        if result.graph:
                            nodes = {node.key: node for node in result.graph.nodes}
                            expected_drivers = {row['Driver'] for row in result.rows}
                            actual_drivers = {node.properties['forename']+' '+node.properties['surname']
                                              for node in nodes.values() if 'Driver' in node.labels}
                            assert actual_drivers == expected_drivers
                            event_label = 'Qualifying' if template == 'qualifying_pole' else 'Result'
                            for edge in result.graph.edges:
                                source_label = 'Race' if edge.relationship == 'IN_SEASON' else event_label
                                assert source_label in nodes[edge.source].labels
                                target_label = {'BY_DRIVER':'Driver', 'FOR_RACE':'Race',
                                                'FOR_CONSTRUCTOR':'Constructor', 'IN_SEASON':'Season'}[edge.relationship]
                                assert target_label in nodes[edge.target].labels
                            if template == 'season_team_changes':
                                assert {n.properties['year'] for n in nodes.values() if 'Season' in n.labels} == {response.parameters['season_a'], response.parameters['season_b']}
                            else:
                                assert {n.properties['raceId'] for n in nodes.values() if 'Race' in n.labels} == {response.parameters['race_id']}
                            record['subgraph'] = dict(nodes=len(nodes), edges=len(result.graph.edges), verified=True)
                    except AssertionError as exc:
                        record.update(passed=False,csv_oracle='failed',mismatch=str(exc))
            records.append(record)
            print(case_id,record['passed'],flush=True)
    covered = {r['template_id'] for r in records if r['passed']}
    report = dict(passed=sum(r['passed'] for r in records),total=len(records),all_17_templates_covered=set(COLUMNS)<=covered,
        access='READ only; no LLM calls',classifier='deployed embedding hybrid with explicit operation routing',
        classifier_manifest_sha256=hashlib.sha256((ROOT/'config/intent-classifier-v3.json').read_bytes()).hexdigest(),cases=records)
    with args.output.open('x',encoding='utf-8') as handle:
        json.dump(report,handle,indent=2,ensure_ascii=False)
        handle.write('\n')
    print(f"{report['passed']}/{report['total']} live cases passed")
    raise SystemExit(0 if report['passed']==report['total'] and report['all_17_templates_covered'] else 1)


if __name__=='__main__':
    main()
