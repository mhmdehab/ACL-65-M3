"""Explicit read-only execution; caller owns the driver lifecycle."""
from datetime import date
from uuid import uuid4

from neo4j import READ_ACCESS, unit_of_work
from neo4j.exceptions import Neo4jError, DriverError
from neo4j.graph import Path
from neo4j.time import Date

from f1_assistant.contracts import (
    EvidenceNode, EvidenceEdge, EvidenceGraph, RetrievalResult, RetrievalScope, TimeScope,
)
from f1_assistant.serialization import to_json_value
from .templates import TEMPLATES, bind_template

_COLUMNS = {
    'constructor_performance': ('Constructor', 'GP_Points', 'Wins', 'Podium_Finishes', 'Podium_Races',
                                'Entries', 'Races_With_Data', '_coverage_start', '_coverage_end'),
    'driver_statistics': ('Driver', 'GP_Points', 'Wins', 'Entries'),
    'driver_season_summary': ('Driver', 'Season', 'GP_Points', 'Wins', 'Entries'),
    'driver_podiums': ('Driver', 'Podium_Races', 'Races_With_Data', 'Scope'),
    'constructor_season_points': ('Constructor', 'Season', 'GP_Points', 'Entries'),
    'teammate_head_to_head': ('Constructor_ID', 'Constructor', 'Shared_Races', 'Driver_A_Ahead', 'Driver_B_Ahead', 'Ties'),
    'race_podium': ('Race', 'Date', 'Driver', 'Constructor', 'Finish', '_driver_race_path', '_constructor_path'),
    'grid_finish_gains': ('Driver', 'Grid', 'Finish', 'Places_Gained', '_evidence_path'),
    'fastest_pit_stops': ('Driver', 'Stop', 'Lap', 'Recorded_Duration_ms', '_evidence_path'),
    'season_drivers': ('Driver_ID', 'Driver', 'GP_Entries', '_evidence_path'),
}
_COUNTS = {'constructor_performance': 'Entries', 'driver_statistics': 'Entries', 'driver_season_summary': 'Entries', 'driver_podiums': 'Races_With_Data',
           'constructor_season_points': 'Entries', 'teammate_head_to_head': 'Shared_Races',
           'season_drivers': 'GP_Entries'}

from .extended_templates import COLUMNS, COUNTS
_COLUMNS.update(COLUMNS)
_COUNTS.update(COUNTS)


def execution_query(template_id):
    """Count all output groups/observations before the 100-row display slice.

    Only fixed registry strings are composed here, never caller-supplied Cypher.
    The graph is historical and bounded; collection occurs server-side.
    """
    body = TEMPLATES[template_id].query.rsplit('LIMIT 101', 1)[0]
    fields = ', '.join(f'{name}: {name}' for name in _COLUMNS[template_id])
    count = _COUNTS.get(template_id, '1')
    return ('CALL () {\n' + body + '\n}\nWITH collect({' + fields + '}) AS records, '
            + f'sum({count}) AS observations\n'
            + 'RETURN records[..100] AS rows, size(records) AS total, observations')


def normalize(value):
    if isinstance(value, Date):
        return value.iso_format()
    if isinstance(value, dict):
        return to_json_value({key: normalize(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return [normalize(item) for item in value]
    return to_json_value(value)


def evidence_graph(records):
    """Merge actual paths from displayed rows, keeping graph fields out of answer rows."""
    nodes, edges = {}, {}
    for row in records:
        paths = []
        for name, value in row.items():
            if name.startswith('_') and name.endswith('_path') and value is not None:
                paths.append(value)
            elif name.startswith('_') and name.endswith('_paths') and value is not None:
                paths.extend(value)
        for path in paths:
            if not isinstance(path, Path):
                raise TypeError('Expected a retrieved Neo4j path')
            for node in path.nodes:
                nodes[node.element_id] = EvidenceNode(
                    key=node.element_id, labels=tuple(sorted(node.labels)),
                    properties=normalize(dict(node)))
            for edge in path.relationships:
                edges[edge.element_id] = EvidenceEdge(
                    key=edge.element_id, source=edge.start_node.element_id,
                    target=edge.end_node.element_id, relationship=edge.type,
                    properties=normalize(dict(edge)))
    return (EvidenceGraph(nodes=tuple(nodes[k] for k in sorted(nodes)),
                          edges=tuple(edges[k] for k in sorted(edges))) if nodes else None)


def requested_scope(parameters):
    if 'season_a' in parameters:
        return TimeScope(kind='year_range', source='message', start_year=min(parameters['season_a'], parameters['season_b']),
                         end_year=max(parameters['season_a'], parameters['season_b']))
    if 'season' in parameters:
        return TimeScope(kind='season', source='message', season=parameters['season'])
    if 'start_year' in parameters:
        start, end = parameters['start_year'], parameters['end_year']
        if start is None and end is None:
            return TimeScope(kind='career', source='message')
        return TimeScope(kind='year_range', source='message', start_year=start, end_year=end)
    return None


class GraphRetriever:
    def __init__(self, driver, *, database=None, timeout=30.0):
        if timeout <= 0:
            raise ValueError('Query timeout must be positive')
        self.driver, self.database, self.timeout = driver, database, timeout

    def retrieve(self, template_id, **parameters):
        _, bound = bind_template(template_id, **parameters)
        scope = requested_scope(bound)
        query = execution_query(template_id)
        return self._execute(template_id, bound, query, scope, TEMPLATES[template_id].notes)

    def _execute(self, template_id, bound, query, scope, notes):
        common = dict(retrieval_id=str(uuid4()), template_id=template_id,
                      query=query, parameters=bound)
        description = f'{template_id}: recorded dataset evidence for the supplied canonical IDs and scope'
        try:
            if self.driver is None:
                raise DriverError('Database unconfigured')
            options = {'default_access_mode': READ_ACCESS}
            if self.database is not None:
                options['database'] = self.database
            with self.driver.session(**options) as session:
                def read(tx):
                    record = tx.run(query, bound).single(strict=True)
                    return dict(record)
                result = session.execute_read(unit_of_work(timeout=self.timeout)(read))
        except (Neo4jError, DriverError, OSError):
            return RetrievalResult(**common, status='database_error', rows=(),
                scope=RetrievalScope(requested=scope, description=description,
                    coverage_start=None, coverage_end=None, observation_count=None,
                    notes=notes))
        raw = result['rows']
        total, observations = result['total'], result['observations']
        graph = evidence_graph(raw)
        rows = tuple(normalize({k: v for k, v in row.items() if not k.startswith('_')}) for row in raw)
        dates = [date.fromisoformat(row['Date']) for row in rows if 'Date' in row]
        dates += [date.fromisoformat(normalize(row[key])) for row in raw
                  for key in ('_coverage_start', '_coverage_end') if row.get(key) is not None]
        # Use observed dates only; never infer coverage from requested years.
        return RetrievalResult(**common, status='success' if rows else 'no_data', rows=rows, graph=graph,
            scope=RetrievalScope(requested=scope, description=description,
                coverage_start=min(dates) if dates else None,
                coverage_end=max(dates) if dates else None,
                observation_count=observations, total_matching_rows=total,
                truncated=total > 100, notes=notes + (() if dates else ('Coverage dates were not returned by this template.',))))
