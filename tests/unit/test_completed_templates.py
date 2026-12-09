"""Routing and safety contracts for the completed graph operations."""
from pathlib import Path

import pytest

from f1_assistant.classification.rules import RuleClassifier
from f1_assistant.classification.understanding import InputUnderstanding
from f1_assistant.entities.catalog import load_catalog_from_source_csv
from f1_assistant.entities.index import CatalogIndex, load_alias_config
from f1_assistant.entities.operation_profiles import PROFILES
from f1_assistant.retrieval.extended_templates import COLUMNS
from f1_assistant.retrieval.templates import TEMPLATES, bind_template

ROOT = Path(__file__).resolve().parents[2]

CASES = [
    ('Lewis Hamilton podiums at Silverstone', 'driver_circuit_podiums'),
    ('Lewis Hamilton average finish at Silverstone', 'driver_circuit_average_finish'),
    ('Ferrari average finish in 2004', 'constructor_average_finish'),
    ('How reliable was Williams between 2014 and 2021?', 'constructor_reliability'),
    ('Hamilton and Bottas teammate points in 2019', 'teammate_points'),
    ('Who finished in position 12 at the 2021 Italian GP?', 'race_finisher'),
    ('where is Silverstone', 'circuit_location'),
    ('How many races has Silverstone hosted?', 'circuit_race_count'),
    ('Who qualified on pole at the 2021 Italian GP?', 'qualifying_pole'),
    ('Who had the most recorded poles in 2021?', 'qualifying_pole_totals'),
    ('Lando Norris q3 appearances in 2021', 'qualifying_q3_recorded'),
    ('average pit stops per entered driver at the 2021 Italian GP', 'pit_average_count'),
    ('Who scored the most GP points in 2021?', 'season_gp_points_leader'),
    ('Which drivers changed teams between 2020 and 2021?', 'season_team_changes'),
    ('How many races were held in 2021?', 'season_race_count'),
    ('Who set the fastest lap at the 2021 Italian GP?', 'race_fastest_lap'),
    ('When was Lewis Hamilton born?', 'driver_biography'),
]


@pytest.fixture(scope='module')
def engine():
    index = CatalogIndex(load_catalog_from_source_csv(ROOT/'Milestone 1/data'), load_alias_config(ROOT/'config/entity-aliases.json'))
    return InputUnderstanding(index, RuleClassifier())


def test_all_new_queries_are_registered_resolvable_and_bounded():
    assert set(COLUMNS) == set(PROFILES) == {template for _,template in CASES}
    for name in COLUMNS:
        assert name in TEMPLATES and TEMPLATES[name].query.rstrip().endswith('LIMIT 101')


@pytest.mark.parametrize('text,template', CASES)
def test_operation_routes_to_its_own_query(engine, text, template):
    response = engine.understand(text)
    if response.status == 'clarification' and response.entities.unresolved:
        # Hamilton is also Duncan Hamilton; never resolve by popularity.
        assert response.reason == 'ambiguous_identity'
        response = engine.understand('Lewis', pending=response.clarification)
    assert response.status == 'ready', (response.reason, response.issues)
    assert response.template_id == template
    assert response.semantics.operation == template


@pytest.mark.parametrize('text,missing', [
    ('where is the circuit located', 'circuit'),
    ('average finish at Silverstone', 'driver'),
    ('Lewis Hamilton average finish', 'circuit'),
    ('Who qualified on pole?', 'race'),
    ('Which drivers changed teams in 2020?', 'scope'),
])
def test_missing_entities_are_clarified(engine, text, missing):
    response = engine.understand(text)
    assert response.status == 'clarification'
    assert missing in response.clarification.missing_fields


def test_followups_keep_operation_and_replace_only_named_slots(engine):
    first = engine.understand('Lando Norris q3 appearances in 2020')
    year = engine.understand('2021?', context=first.proposed_context)
    assert year.template_id == 'qualifying_q3_recorded'
    assert year.parameters == dict(driver_id=846, start_year=2021, end_year=2021)
    driver = engine.understand('What about Bottas?', context=year.proposed_context)
    assert driver.template_id == year.template_id
    assert driver.parameters == dict(driver_id=822, start_year=2021, end_year=2021)


def test_two_seasons_can_be_completed_without_losing_first_year(engine):
    first = engine.understand('Who changed teams in 2020?')
    assert first.status == 'clarification'
    second = engine.understand('2021', pending=first.clarification)
    assert second.status == 'ready' and second.parameters == dict(season_a=2020, season_b=2021)


@pytest.mark.parametrize('text', ['Who finished 11th at the 2021 Italian GP?', 'Who finished P11 at Monza in 2021?'])
def test_arbitrary_finish_position_is_preserved(engine, text):
    response = engine.understand(text)
    assert response.status == 'ready' and response.parameters['finish_position'] == 11


@pytest.mark.parametrize('name', sorted(COLUMNS))
def test_new_query_parameters_reject_user_text(name):
    template = TEMPLATES[name]
    parameters = {key:2020+i if key.startswith('season') else i+1 for i,key in enumerate(template.required)}
    for key in template.required + template.optional:
        unsafe = dict(parameters, **{key:'1 MATCH (n) DELETE n'})
        with pytest.raises(ValueError):
            bind_template(name, **unsafe)


def test_equal_or_invalid_seasons_are_rejected():
    for years in [(2020,2020), (True,2021), (2020,10000)]:
        with pytest.raises(ValueError):
            bind_template('season_team_changes', season_a=years[0], season_b=years[1])
