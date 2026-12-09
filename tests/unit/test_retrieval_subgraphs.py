"""Retrieved graph paths stay tied to displayed records and out of answer rows."""
from neo4j.graph import Graph, Node, Path
import pytest

from f1_assistant.retrieval.adapter import GraphRetriever, evidence_graph, execution_query
from f1_assistant.serialization import to_json
from test_retrieval_adapter import driver_returning


def paths():
    graph = Graph()
    driver = Node(graph, 'driver:1', 1, ['Driver'], {'forename': 'Test', 'surname': 'Driver'})
    result = Node(graph, 'result:1', 2, ['Result'], {'positionOrder': 2})
    race = Node(graph, 'race:1', 3, ['Race'], {'name': 'Test GP'})
    team = Node(graph, 'team:1', 4, ['Constructor'], {'constructor_name': 'Test Team'})

    def edge(kind, number, source, target):
        relationship = graph.relationship_type(kind)(graph, f'edge:{number}', number, {})
        relationship._start_node, relationship._end_node = source, target
        return relationship

    return (Path(driver, edge('BY_DRIVER', 1, result, driver), edge('FOR_RACE', 2, result, race)),
            Path(result, edge('FOR_CONSTRUCTOR', 3, result, team)))


@pytest.mark.parametrize('field', ['_evidence_paths', '_driver_race_path'])
def test_merge_paths_preserves_direction_and_deduplicates(field):
    entry, team = paths()
    value = [entry, team] if field.endswith('_paths') else entry
    graph = evidence_graph([{field: value}, {field: value}])
    assert len(graph.nodes) == (4 if field.endswith('_paths') else 3)
    assert {(e.source, e.relationship, e.target) for e in graph.edges} >= {
        ('result:1', 'BY_DRIVER', 'driver:1'), ('result:1', 'FOR_RACE', 'race:1')}
    assert len(graph.edges) == (3 if field.endswith('_paths') else 2)


@pytest.mark.parametrize('template, parameters, field', [
    ('race_podium', {'race_id': 1}, '_driver_race_path'),
    ('race_finisher', {'race_id': 1, 'finish_position': 2}, '_driver_race_path'),
    ('qualifying_pole', {'race_id': 1}, '_driver_race_path'),
    ('race_fastest_lap', {'race_id': 1}, '_evidence_path'),
    ('grid_finish_gains', {'race_id': 1}, '_evidence_path'),
    ('fastest_pit_stops', {'race_id': 1}, '_evidence_path'),
    ('season_drivers', {'season': 2021}, '_evidence_path'),
    ('season_team_changes', {'season_a': 2020, 'season_b': 2021}, '_evidence_paths'),
])
def test_graph_fields_survive_query_wrapper_but_not_answer_rows(template, parameters, field):
    entry, team = paths()
    value = [entry, team] if field.endswith('_paths') else entry
    driver, _, _ = driver_returning(dict(rows=[{'Driver': 'Test Driver', field: value}], total=1, observations=1))
    result = GraphRetriever(driver).retrieve(template, **parameters)
    assert result.graph and result.rows == ({'Driver': 'Test Driver'},)
    assert field in execution_query(template)
    assert '_evidence_path' not in to_json(result.rows)
    assert result.scope.total_matching_rows == 1


def test_aggregates_and_empty_season_changes_do_not_invent_graphs():
    assert evidence_graph([]) is None
    assert evidence_graph([{'Wins': 3}]) is None
    assert evidence_graph([{'Drivers_Changed': 0, '_evidence_paths': []}]) is None
    assert evidence_graph([{'_evidence_path': None}]) is None
    with pytest.raises(TypeError, match='Neo4j path'):
        evidence_graph([{'_evidence_path': {'invented': 'relationship'}}])
