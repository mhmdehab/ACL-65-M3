from unittest.mock import MagicMock
import pytest
from neo4j.exceptions import ServiceUnavailable, CypherSyntaxError
from neo4j.time import Date
from f1_assistant.retrieval.adapter import GraphRetriever, normalize
from f1_assistant.serialization import to_json


def driver_returning(payload):
    driver = MagicMock()
    session = driver.session.return_value.__enter__.return_value
    tx = MagicMock()
    tx.run.return_value.single.return_value = payload
    session.execute_read.side_effect = lambda work: work(tx)
    return driver, session, tx


def test_observed_zero_and_read_transaction():
    payload = dict(rows=[dict(Driver='Example', Season=2021, GP_Points=0.0, Wins=0, Entries=2)], total=1, observations=2)
    driver, session, tx = driver_returning(payload)
    result = GraphRetriever(driver, database='example').retrieve('driver_season_summary', driver_id=1, season=2021)
    assert result.status == 'success' and result.rows[0]['Wins'] == 0
    driver.session.assert_called_once_with(database='example', default_access_mode='READ')
    assert tx.run.call_args.args[1] == dict(driver_id=1, season=2021)
    assert '$driver_id' in result.query
    assert result.scope.requested.season == 2021
    assert result.scope.observation_count == 2
    to_json(result)


def test_no_data():
    driver, _, _ = driver_returning(dict(rows=[], total=0, observations=0))
    result = GraphRetriever(driver).retrieve('race_podium', race_id=9999)
    assert result.status == 'no_data'
    assert result.scope.observation_count == 0 and result.graph is None


@pytest.mark.parametrize('error', [ServiceUnavailable('secret server address'), CypherSyntaxError('secret'), OSError('secret')])
def test_database_failure_is_not_no_data(error):
    driver, session, _ = driver_returning(None)
    session.execute_read.side_effect = error
    result = GraphRetriever(driver).retrieve('season_drivers', season=2021)
    assert result.status == 'database_error'
    assert result.scope.observation_count is None and result.rows == ()
    assert 'secret' not in to_json(result)


def test_missing_driver():
    assert GraphRetriever(None).retrieve('season_drivers', season=2021).status == 'database_error'


def test_truncation_metadata_counts_all_observations():
    driver, _, _ = driver_returning(dict(rows=[dict(Driver_ID=i, Driver=str(i), GP_Entries=1) for i in range(100)], total=120, observations=120))
    result = GraphRetriever(driver).retrieve('season_drivers', season=1950)
    assert len(result.rows) == 100 and result.scope.truncated
    assert result.scope.total_matching_rows == result.scope.observation_count == 120


def test_invalid_request_never_connects():
    driver = MagicMock()
    with pytest.raises(ValueError):
        GraphRetriever(driver).retrieve('race_podium', race_id='1 RETURN 1')
    driver.session.assert_not_called()
    with pytest.raises(KeyError):
        GraphRetriever(driver).retrieve('out_of_scope')
    driver.session.assert_not_called()


def test_normalize_date_and_reject_nonfinite():
    assert normalize({'date': Date(2024, 1, 2)}) == {'date': '2024-01-02'}
    with pytest.raises(ValueError):
        normalize(float('nan'))


def test_partial_range_rejected_before_database():
    with pytest.raises(ValueError):
        GraphRetriever(None).retrieve('driver_podiums', driver_id=1, start_year=2020)


@pytest.mark.parametrize("wins", [0, 6])
def test_driver_statistics_preserves_observed_counts(wins):
    payload = dict(rows=[dict(Driver="Lewis Hamilton", GP_Points=206.0, Wins=wins, Entries=13)],
                   total=1, observations=13)
    driver, _, tx = driver_returning(payload)
    result = GraphRetriever(driver).retrieve("driver_statistics", driver_id=1, circuit_id=9,
                                             start_year=1950, end_year=2019)
    assert result.status == "success" and result.rows[0]["Wins"] == wins
    assert result.scope.observation_count == 13
    assert result.scope.requested.end_year == 2019
    assert tx.run.call_args.args[1]["circuit_id"] == 9
    assert "AT_CIRCUIT" in result.query and "count(DISTINCT CASE" in result.query
