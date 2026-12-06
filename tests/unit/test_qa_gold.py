from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import Mock
import pytest
from f1_assistant.contracts import RetrievalResult, RetrievalScope
from f1_assistant.evaluation.qa_gold import (
    capture_gold, check_example_overlap, digest, validate_capture, validate_dataset, write_capture,
)

ROOT=Path(__file__).resolve().parents[2]


@pytest.fixture
def dataset():
    return json.loads((ROOT/'evaluation/datasets/qa-integration-v1.json').read_text(encoding='utf-8'))


@pytest.fixture
def frozen():
    return json.loads((ROOT/'evaluation/results/qa-gold-v1.json').read_text(encoding='utf-8'))


def test_versioned_dataset_and_real_gold(dataset,frozen):
    validate_dataset(dataset)
    validate_capture(dataset,frozen)
    assert len(dataset['cases'])==44
    assert sum(e['snapshot'] is not None for e in frozen['entries'])==44
    assert sum(e['expected_action']!='retrieve' for e in frozen['entries'])==5
    zero=next(e['snapshot'] for e in frozen['entries'] if e['case_id']=='edge-zero-points')
    assert zero['status']=='success' and zero['rows'][0]['GP_Points']==0
    empty=next(e['snapshot'] for e in frozen['entries'] if e['case_id']=='edge-empty-pits')
    assert empty['status']=='no_data' and empty['rows']==[]


@pytest.mark.parametrize('change', ['duplicate_case','missing_state','missing_intent_coverage','invalid_id','unexpected_error'])
def test_invalid_datasets_fail(dataset,change):
    if change=='duplicate_case':dataset['cases'][1]['case_id']=dataset['cases'][0]['case_id']
    elif change=='missing_state':dataset['cases'][0]['starting_state']={}
    elif change=='missing_intent_coverage':dataset['cases'][0]['tags']=['edge']
    elif change=='invalid_id':dataset['cases'][0]['turns'][0]['expected']['parameters']['driver_id']='1 RETURN 1'
    else:dataset['cases'][0]['turns'][0]['expected']['retrieval_status']='database_error'
    with pytest.raises(ValueError):validate_dataset(dataset)


@pytest.mark.parametrize('change', ['rows','missing_entry','duplicate_entry','question','fake_behavior','clarification_evidence'])
def test_tampered_gold_fails(dataset,frozen,change):
    if change=='rows':frozen['entries'][0]['snapshot']['rows'][0]['Wins']=-1
    elif change=='missing_entry':frozen['entries'].pop()
    elif change=='duplicate_entry':frozen['entries'].append(deepcopy(frozen['entries'][0]))
    elif change=='question':dataset['cases'][0]['turns'][0]['message']='Changed question'
    elif change=='fake_behavior':frozen['entries'][0]['behavioral_execution']='passed'
    else:
        entry=next(e for e in frozen['entries'] if e['expected_action']=='clarify')
        entry['snapshot']=frozen['entries'][0]['snapshot']
    with pytest.raises(ValueError):validate_capture(dataset,frozen)


def test_outage_aborts_capture_without_gold(dataset):
    retriever=Mock()
    retriever.retrieve.return_value=RetrievalResult(retrieval_id='failed',template_id='driver_season_summary',query='fixed',parameters={},
        status='database_error',rows=(),scope=RetrievalScope(requested=None,description='failure',coverage_start=None,coverage_end=None,observation_count=None))
    with pytest.raises(ValueError,match='Unexpected retrieval status'):
        capture_gold(dataset,retriever,{})
    assert retriever.retrieve.call_count==1


def test_frozen_output_never_overwritten(tmp_path):
    path=tmp_path/'gold.json'
    write_capture(path,{'original':True})
    before=path.read_bytes()
    with pytest.raises(FileExistsError):write_capture(path,{'original':False})
    assert path.read_bytes()==before


def test_reserved_questions_overlap_guard(dataset):
    text=dataset['cases'][0]['turns'][0]['message']
    with pytest.raises(ValueError):check_example_overlap(dataset,[text.upper()+'!!!'])
    check_example_overlap(dataset,['An unrelated development example'])


def test_hash_ignores_dictionary_insertion_order():
    assert digest({'a':1,'b':2})==digest({'b':2,'a':1})


def test_capture_skips_behavioral_turns_and_uses_returned_evidence(dataset):
    def retrieve(template_id,**params):
        # Derive the expected empty-case parameters from the fixture, not a guessed race ID.
        expected_empty=next(c for c in dataset['cases'] if c['case_id']=='edge-empty-pits')['turns'][0]['expected']
        empty=template_id==expected_empty['template_id'] and params==expected_empty['parameters']
        from f1_assistant.retrieval.templates import bind_template
        query,bound=bind_template(template_id,**params)
        return RetrievalResult(retrieval_id='ephemeral',template_id=template_id,query=query,parameters=bound,
            status='no_data' if empty else 'success',rows=() if empty else ({'From_Query':7},),
            scope=RetrievalScope(requested=None,description='stub evidence',coverage_start=None,coverage_end=None,observation_count=0 if empty else 1))
    retriever=Mock()
    retriever.retrieve.side_effect=retrieve
    capture=capture_gold(dataset,retriever,{})
    validate_capture(dataset,capture)
    assert retriever.retrieve.call_count==44
    assert capture['entries'][0]['snapshot']['rows']==[{'From_Query':7}]
    assert 'retrieval_id' not in capture['entries'][0]['snapshot']
    assert all(e['snapshot'] is None for e in capture['entries'] if e['expected_action']!='retrieve')
