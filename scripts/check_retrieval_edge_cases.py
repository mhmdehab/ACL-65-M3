"""Exercise production Cypher reduction logic with read-only in-memory rows.

Fixture bindings replace only MATCH inputs. WHERE/aggregation/order/limit and
adapter normalization remain production code. No fixture nodes are created.
This supplements, rather than replaces, real-graph relationship/CSV checks.
"""
import hashlib
import json
from datetime import date
from pathlib import Path
from unittest.mock import patch

from neo4j import GraphDatabase
from f1_assistant.config import load_settings
from f1_assistant.retrieval.adapter import GraphRetriever, execution_query
from f1_assistant.retrieval.support import PredictionSupportRetriever, bind_support
from f1_assistant.serialization import to_json


def main():
    root=Path(__file__).resolve().parents[1]
    settings=load_settings(project_root=root)
    s=settings.neo4j
    if s is None:
        raise SystemExit('Neo4j is not configured')
    checks=[]
    fixtures=[
        dict(d=dict(driverId=i,forename=f'Driver{i:03}',surname='Fixture'),
             p=dict(stop=1,lap=4,milliseconds=value,eventId=str(i)))
        for i,value in enumerate([None,0,-5,1500,1500,1700],1)]
    def replace_input(query, marker, bindings):
        start=query.index('MATCH ')
        end=query.index(marker,start)
        return query[:start]+'UNWIND $fixture_rows AS f\nWITH '+bindings+'\n'+query[end:]
    with GraphDatabase.driver(s.uri,auth=(s.username,s.password),connection_timeout=10) as driver:
        retriever=GraphRetriever(driver,database=s.database)
        support=PredictionSupportRetriever(driver,database=s.database)
        def run_public(case_id,name,p,fixture,bindings,marker='WHERE '):
            original=execution_query(name)
            # Synthetic maps exercise reductions, not Neo4j relationship paths.
            if name in {'fastest_pit_stops', 'grid_finish_gains'}:
                bindings += ', null AS evidence'
            query=replace_input(original,marker,bindings)
            # Inject fixture values into the transaction only, not the trace parameters.
            original_execute=retriever._execute
            def execute(template_id,bound,query_arg,scope,notes):
                return original_execute(template_id,{**bound,'fixture_rows':fixture},query_arg,scope,notes)
            with patch('f1_assistant.retrieval.adapter.execution_query',return_value=query), patch.object(retriever,'_execute',side_effect=execute):
                result=retriever.retrieve(name,**p)
            assert result.status != 'database_error', case_id
            checks.append(dict(case=case_id,rows=len(result.rows),total=result.scope.total_matching_rows,
                query_sha256=hashlib.sha256(original.encode()).hexdigest()))
            return result
        pit_args=dict(race_id=1,extreme_only=True)
        result=run_public('pit_null_zero_negative_and_ties','fastest_pit_stops',pit_args,fixtures,'f.d AS d, f.p AS p')
        assert [r['Recorded_Duration_ms'] for r in result.rows]==[1500,1500]
        result=run_public('pit_all_invalid_is_no_data','fastest_pit_stops',pit_args,fixtures[:3],'f.d AS d, f.p AS p')
        assert result.status=='no_data' and result.scope.observation_count==0
        for size in (99,100,101):
            tied=[dict(d=dict(driverId=i,forename=f'Driver{i:03}',surname='Fixture'),p=dict(stop=1,lap=4,milliseconds=1500,eventId=str(i))) for i in range(size)]
            result=run_public(f'pit_ties_display_boundary_{size}','fastest_pit_stops',pit_args,tied,'f.d AS d, f.p AS p')
            assert len(result.rows)==min(size,100) and result.scope.total_matching_rows==size
            assert result.scope.truncated==(size>100)
            assert all(r['Recorded_Duration_ms']==1500 for r in result.rows)
        gains=[dict(d=dict(driverId=i,forename=str(i),surname='Fixture'),r=dict(grid=grid,positionOrder=finish,resultId=i))
               for i,(grid,finish) in enumerate([(0,1),(None,2),(3,None),(3,0),(5,2),(6,3),(2,4)],1)]
        result=run_public('grid_missing_invalid_and_ties','grid_finish_gains',dict(race_id=1,extreme_only=True),gains,'f.d AS d, f.r AS r')
        assert len(result.rows)==2 and all(r['Places_Gained']==3 for r in result.rows)
        # Simulate the MATCH cartesian rows: duplicate A results must collapse
        # before comparing B, and constructor identities must stay separate.
        pairs=[]
        for race,constructor,a_values,b_values in [(1,1,[2,7],[3]),(2,1,[4],[4]),(3,1,[8],[2]),(4,2,[1],[3])]:
            for a in a_values:
                for b in b_values:
                    pairs.append(dict(c=dict(constructorId=constructor,constructor_name=f'Team{constructor}'),race=dict(raceId=race),s=dict(year=2020),ra=dict(positionOrder=a),rb=dict(positionOrder=b)))
        params=dict(driver_a_id=1,driver_b_id=2,start_year=2020,end_year=2020)
        result=run_public('head_to_head_duplicates_ties_and_constructor_scope','teammate_head_to_head',params,pairs,'f.c AS c, f.race AS race, f.s AS s, f.ra AS ra, f.rb AS rb')
        assert result.rows==(
            dict(Constructor_ID=1,Constructor='Team1',Shared_Races=3,Driver_A_Ahead=1,Driver_B_Ahead=1,Ties=1),
            dict(Constructor_ID=2,Constructor='Team2',Shared_Races=1,Driver_A_Ahead=1,Driver_B_Ahead=0,Ties=0))
        result=run_public('head_to_head_excludes_other_year','teammate_head_to_head',{**params,'start_year':2021,'end_year':2021},pairs,'f.c AS c, f.race AS race, f.s AS s, f.ra AS ra, f.rb AS rb')
        assert result.status=='no_data'

        def run_support(case_id,name,p,fixture):
            query,bound=bind_support(name,**p)
            original=query
            if name=='driver_circuit_record':
                query=replace_input(query,'WHERE ','f.d AS d, f.c AS c, f.r AS r, f.race AS race')
            else:
                query=replace_input(query,'WHERE ','f.c AS c, f.r AS r, f.race AS race, f.s AS s')
                query=query.replace('OPTIONAL MATCH (r)-[:HAS_STATUS]->(s:Status)\n','')
            with patch('f1_assistant.retrieval.support.bind_support',return_value=(query,{**bound,'fixture_rows':fixture})):
                result=support.retrieve_support(name,**p)
            assert result.status != 'database_error',case_id
            to_json(result)
            checks.append(dict(case=case_id,status=result.status,observations=result.scope.observation_count,
                query_sha256=hashlib.sha256(original.encode()).hexdigest()))
            return result
        cutoff=date(2024,1,2)
        reliability=[dict(c=dict(constructor_name='Team'),r=dict(resultId=i),race=dict(date=day),s=dict(status=status))
            for i,(day,status) in enumerate([(date(2024,1,1),'Finished'),(date(2024,1,1),'+1 Lap'),
                (date(2024,1,1),'Engine'),(date(2024,1,1),None),(cutoff,'Finished'),(date(2024,1,3),'Finished')])]
        p=dict(constructor_id=1,cutoff_date=cutoff)
        r=run_support('reliability_status_definition_missing_and_cutoff','constructor_reliability',p,reliability)
        assert r.rows[0]==dict(Constructor='Team',Entries=4,Entries_With_Status=3,Entries_Missing_Status=1,Classified_Finishes=2,Classified_Finish_Rate=2/3)
        r=run_support('reliability_all_unknown','constructor_reliability',p,[reliability[3]])
        assert r.status=='success' and r.rows[0]['Classified_Finish_Rate'] is None
        r=run_support('reliability_valid_zero','constructor_reliability',p,[reliability[2]])
        assert r.status=='success' and r.rows[0]['Classified_Finish_Rate']==0
        circuit=[dict(d=dict(forename='Driver',surname='Fixture'),c=dict(circuit_name='Circuit'),r=dict(positionOrder=finish),race=dict(raceId=race_id,date=day))
            for race_id,day,finish in [(1,date(2024,1,1),2),(1,date(2024,1,1),5),(2,date(2024,1,1),None),(3,cutoff,1),(4,date(2024,1,3),1)]]
        p=dict(driver_id=1,circuit_id=1,cutoff_date=cutoff)
        r=run_support('circuit_duplicates_missing_finish_and_cutoff','driver_circuit_record',p,circuit)
        assert r.rows[0]==dict(Driver='Driver Fixture',Circuit='Circuit',Races_With_Data=2,Races_With_Finish=1,Wins=0,Podium_Races=1,Best_Finish=2,Mean_Finish=2.0)
        baseline=r.rows
        circuit[-1]['r']['positionOrder']=99
        circuit[-2]['r']['positionOrder']=99
        r=run_support('same_day_future_outcome_changes_do_not_leak','driver_circuit_record',p,circuit)
        assert r.rows==baseline
    (root/'docs/retrieval-edge-cases.json').write_text(json.dumps(dict(
        mode='Read-only synthetic row bindings; production WHERE/reduction/ordering and adapter; no graph mutations',checks=checks),indent=2)+'\n',encoding='utf-8')
    print(f'{len(checks)} read-only synthetic Cypher edge cases passed.')


if __name__=='__main__':
    main()
