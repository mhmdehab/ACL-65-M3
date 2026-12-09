import pytest
from f1_assistant.retrieval.templates import TEMPLATES, bind_template
from f1_assistant.contracts import IntentLabel


def test_exact_graph_intents():
    from f1_assistant.retrieval.extended_templates import COLUMNS
    assert set(TEMPLATES) - {"driver_statistics", "constructor_season_points"} - set(COLUMNS) == {x.value for x in IntentLabel} - {'out_of_scope', 'podium_prediction'}


@pytest.mark.parametrize('template_id', TEMPLATES)
def test_binding_keeps_query_fixed(template_id):
    t = TEMPLATES[template_id]
    params = {name: i + 1 for i, name in enumerate(t.required)}
    query, bound = bind_template(template_id, **params)
    assert query == t.query
    assert all(bound[name] == value for name, value in params.items())


@pytest.mark.parametrize('parameters', [
    {'driver_id': '1 MATCH (n) DELETE n', 'season': 2021},
    {'driver_id': True, 'season': 2021},
    {'driver_id': 1, 'season': 10000},
    {'driver_id': 1},
    {'driver_id': 1, 'season': 2021, 'query': 'RETURN 1'},
])
def test_invalid_inputs(parameters):
    with pytest.raises(ValueError):
        bind_template('driver_season_summary', **parameters)


def test_scope_and_extremum_validation():
    with pytest.raises(ValueError):
        bind_template('driver_podiums', driver_id=1, start_year=2024, end_year=2020)
    with pytest.raises(ValueError):
        bind_template('teammate_head_to_head', driver_a_id=1, driver_b_id=1)
    with pytest.raises(ValueError):
        bind_template('fastest_pit_stops', race_id=1, extreme_only=1)
    _, params = bind_template('fastest_pit_stops', race_id=1, extreme_only=True)
    assert params == {'race_id': 1, 'driver_id': None, 'extreme_only': True}
