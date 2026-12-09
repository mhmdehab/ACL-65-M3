from datetime import date, datetime
from unittest.mock import MagicMock
import pytest
from neo4j.exceptions import ServiceUnavailable
from neo4j.time import Date
from f1_assistant.retrieval.support import SUPPORT_TEMPLATES, PredictionSupportRetriever, bind_support
from f1_assistant.retrieval.templates import TEMPLATES
from f1_assistant.serialization import to_json


@pytest.mark.parametrize('value', [None, '2024-01-01', datetime(2024,1,1), 2024, True])
def test_requires_typed_cutoff(value):
    driver=MagicMock()
    with pytest.raises(ValueError):
        PredictionSupportRetriever(driver).retrieve_support('constructor_reliability', constructor_id=1, cutoff_date=value)
    driver.session.assert_not_called()


@pytest.mark.parametrize('params', [dict(constructor_id=True,cutoff_date=date(2024,1,1)),
    dict(constructor_id=1), dict(constructor_id=1,cutoff_date=date(2024,1,1),race_id=1)])
def test_invalid_parameters(params):
    with pytest.raises(ValueError):
        bind_support('constructor_reliability',**params)


def test_separate_internal_allowlist():
    from f1_assistant.retrieval.extended_templates import COLUMNS
    assert len(TEMPLATES)==10+len(COLUMNS)
    # Public reliability follows M2's all-entry denominator; prediction support
    # retains its original cutoff and known-status denominator for replay.
    assert set(TEMPLATES) & set(SUPPORT_TEMPLATES) == {'constructor_reliability'}
    assert TEMPLATES['constructor_reliability'].query != SUPPORT_TEMPLATES['constructor_reliability'].query
    with pytest.raises(ValueError):
        PredictionSupportRetriever(None).retrieve('constructor_reliability')
    with pytest.raises(ValueError):
        PredictionSupportRetriever(None).retrieve('constructor_reliability', constructor_id=1, cutoff_date=date(2024,1,1))
    for name,t in SUPPORT_TEMPLATES.items():
        p={k: date(2024,1,1) if k=='cutoff_date' else 1 for k in t.required}
        query,bound=bind_support(name,**p)
        assert 'race.date < $cutoff_date' in query
        assert '2024' not in query and bound==p


def fake(payload):
    driver=MagicMock()
    session=driver.session.return_value.__enter__.return_value
    tx=MagicMock()
    tx.run.return_value.single.return_value=payload
    session.execute_read.side_effect=lambda work:work(tx)
    return driver,session,tx


@pytest.mark.parametrize('classified,known,rate', [(0,2,0.0),(0,0,None),(1,2,0.5)])
def test_zero_unknown_and_mixed_reliability(classified,known,rate):
    driver,_,tx=fake(dict(rows=[dict(Constructor='Example', Entries=2, Entries_With_Status=known,
        Entries_Missing_Status=2-known, Classified_Finishes=classified, Classified_Finish_Rate=rate,
        _coverage_start=Date(2023,1,1),_coverage_end=Date(2023,2,1))],total=1,observations=2))
    result=PredictionSupportRetriever(driver).retrieve_support('constructor_reliability',constructor_id=1,cutoff_date=date(2023,3,1))
    assert result.status=='success' and result.rows[0]['Classified_Finish_Rate']==rate
    assert result.scope.coverage_end==date(2023,2,1)
    assert result.scope.requested.kind=='before_date'
    assert result.scope.observation_count==2
    assert '_coverage_start' not in result.rows[0]
    assert tx.run.call_args.args[1]['cutoff_date']==date(2023,3,1)
    to_json(result)


def test_empty_and_database_failure_remain_distinct():
    driver,session,_=fake(dict(rows=[],total=0,observations=0))
    r=PredictionSupportRetriever(driver)
    params=dict(driver_id=1,circuit_id=9,cutoff_date=date(2024,1,1))
    empty=r.retrieve_support('driver_circuit_record',**params)
    assert empty.status=='no_data' and empty.scope.observation_count==0
    session.execute_read.side_effect=ServiceUnavailable('secret connection details')
    failed=r.retrieve_support('driver_circuit_record',**params)
    assert failed.status=='database_error' and failed.scope.observation_count is None
    assert 'secret' not in to_json(failed)
