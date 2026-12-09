"""Fixed Cypher registry. Entity resolution must supply canonical integer IDs.

Queries return up to 101 rows: adapters display 100 and use the extra row to
report truncation. Aggregate totals are computed before that limit. Ranked
queries return every tied extremum (within that bound) when extreme_only=True.
"""
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class Template:
    query: str
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


_RANGE = '($start_year IS NULL OR s.year >= $start_year) AND ($end_year IS NULL OR s.year <= $end_year)'
_GP = ('Grand Prix points exclude sprints and are not official championship standings.',)

TEMPLATES = MappingProxyType({
    'driver_season_summary': Template('''
MATCH (d:Driver {driverId: $driver_id})<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season {year: $season})
RETURN d.forename + ' ' + d.surname AS Driver, s.year AS Season,
       sum(r.points) AS GP_Points,
       count(DISTINCT CASE WHEN r.positionOrder = 1 THEN race END) AS Wins,
       count(DISTINCT race) AS Entries
LIMIT 101
''', ('driver_id', 'season'), notes=_GP),
    'driver_statistics': Template('''
MATCH (d:Driver {driverId: $driver_id})<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season)
WHERE ''' + _RANGE + '''
  AND ($circuit_id IS NULL OR EXISTS { MATCH (race)-[:AT_CIRCUIT]->(:Circuit {circuitId: $circuit_id}) })
RETURN d.forename + ' ' + d.surname AS Driver,
       sum(r.points) AS GP_Points,
       count(DISTINCT CASE WHEN r.positionOrder = 1 THEN race END) AS Wins,
       count(DISTINCT race) AS Entries
LIMIT 101
''', ('driver_id',), ('start_year', 'end_year', 'circuit_id'), _GP),
    'driver_podiums': Template('''
MATCH (d:Driver {driverId: $driver_id})<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season)
WHERE ''' + _RANGE + '''
RETURN d.forename + ' ' + d.surname AS Driver,
       count(DISTINCT CASE WHEN r.positionOrder >= 1 AND r.positionOrder <= 3 THEN race END) AS Podium_Races,
       count(DISTINCT race) AS Races_With_Data,
       {start_year: $start_year, end_year: $end_year} AS Scope
LIMIT 101
''', ('driver_id',), ('start_year', 'end_year'), ('Career means recorded dataset coverage; shared drives count once per driver/race.',)),
    'constructor_performance': Template('''
MATCH (c:Constructor {constructorId: $constructor_id})<-[:FOR_CONSTRUCTOR]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season),
      (r)-[:BY_DRIVER]->(d:Driver)
WHERE ''' + _RANGE + '''
  AND ($circuit_id IS NULL OR EXISTS { MATCH (race)-[:AT_CIRCUIT]->(:Circuit {circuitId: $circuit_id}) })
WITH c, race, d.driverId AS driver_id, sum(r.points) AS points,
     min(r.positionOrder) AS finish, count(r) AS entries
RETURN c.constructor_name AS Constructor, sum(points) AS GP_Points,
       count(DISTINCT CASE WHEN finish = 1 THEN race END) AS Wins,
       count(CASE WHEN finish >= 1 AND finish <= 3 THEN driver_id END) AS Podium_Finishes,
       count(DISTINCT CASE WHEN finish >= 1 AND finish <= 3 THEN race END) AS Podium_Races,
       sum(entries) AS Entries, count(DISTINCT race) AS Races_With_Data,
       min(race.date) AS _coverage_start, max(race.date) AS _coverage_end
LIMIT 101
''', ('constructor_id',), ('start_year', 'end_year', 'circuit_id'), _GP + (
    'Wins count distinct winning Grand Prix races. Podium finishes count each driver once per constructor/race; podium races count each race once.',
    'Constructor identities are separate; predecessor and successor teams are not merged.',)),
    # Replay-only template for previously captured evidence, not a public intent.
    'constructor_season_points': Template('''
MATCH (c:Constructor {constructorId: $constructor_id})<-[:FOR_CONSTRUCTOR]-(r:Result)-[:FOR_RACE]->(:Race)-[:IN_SEASON]->(s:Season {year: $season})
RETURN c.constructor_name AS Constructor, s.year AS Season,
       sum(r.points) AS GP_Points, count(r) AS Entries
LIMIT 101
''', ('constructor_id', 'season'), notes=_GP),
    'teammate_head_to_head': Template('''
MATCH (a:Driver {driverId: $driver_a_id})<-[:BY_DRIVER]-(ra:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season),
      (ra)-[:FOR_CONSTRUCTOR]->(c:Constructor),
      (b:Driver {driverId: $driver_b_id})<-[:BY_DRIVER]-(rb:Result)-[:FOR_RACE]->(race),
      (rb)-[:FOR_CONSTRUCTOR]->(c)
WHERE ($constructor_id IS NULL OR c.constructorId = $constructor_id)
  AND ra.positionOrder IS NOT NULL AND rb.positionOrder IS NOT NULL
  AND ''' + _RANGE + '''
WITH c, race, min(ra.positionOrder) AS pa, min(rb.positionOrder) AS pb
RETURN c.constructorId AS Constructor_ID, c.constructor_name AS Constructor,
       count(*) AS Shared_Races,
       sum(CASE WHEN pa < pb THEN 1 ELSE 0 END) AS Driver_A_Ahead,
       sum(CASE WHEN pb < pa THEN 1 ELSE 0 END) AS Driver_B_Ahead,
       sum(CASE WHEN pa = pb THEN 1 ELSE 0 END) AS Ties
ORDER BY Constructor, Constructor_ID LIMIT 101
''', ('driver_a_id', 'driver_b_id'), ('constructor_id', 'start_year', 'end_year')),
    'race_podium': Template('''
MATCH p=(d:Driver)<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race {raceId: $race_id}),
      q=(r)-[:FOR_CONSTRUCTOR]->(c:Constructor)
WHERE r.positionOrder >= 1 AND r.positionOrder <= 3
RETURN race.name AS Race, toString(race.date) AS Date,
       d.forename + ' ' + d.surname AS Driver,
       c.constructor_name AS Constructor, r.positionOrder AS Finish,
       p AS _driver_race_path, q AS _constructor_path
ORDER BY Finish, d.driverId, c.constructorId, r.resultId LIMIT 101
''', ('race_id',)),
    'grid_finish_gains': Template('''
MATCH evidence=(d:Driver)<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race {raceId: $race_id})
WHERE r.grid > 0 AND r.positionOrder > 0
  AND ($driver_id IS NULL OR d.driverId = $driver_id)
WITH d, r, evidence, r.grid - r.positionOrder AS gain
ORDER BY gain DESC, d.driverId, r.resultId
WITH collect({Driver: d.forename + ' ' + d.surname, Grid: r.grid,
              Finish: r.positionOrder, Places_Gained: gain, path: evidence}) AS records, max(gain) AS best
UNWIND records AS row
WITH row, best WHERE NOT $extreme_only OR row.Places_Gained = best
RETURN row.Driver AS Driver, row.Grid AS Grid, row.Finish AS Finish, row.Places_Gained AS Places_Gained,
       row.path AS _evidence_path
ORDER BY Places_Gained DESC, Driver, Grid, Finish LIMIT 101
''', ('race_id',), ('driver_id', 'extreme_only'), ('Grid 0 is excluded; gains use race classification, not qualifying.',)),
    'fastest_pit_stops': Template('''
MATCH evidence=(d:Driver)<-[:BY_DRIVER]-(p:PitStop)-[:FOR_RACE]->(:Race {raceId: $race_id})
WHERE p.milliseconds > 0 AND ($driver_id IS NULL OR d.driverId = $driver_id)
WITH d, p, evidence ORDER BY p.milliseconds, d.driverId, p.stop, p.eventId
WITH collect({Driver: d.forename + ' ' + d.surname, Stop: p.stop,
              Lap: p.lap, Recorded_Duration_ms: p.milliseconds, path: evidence}) AS records,
     min(p.milliseconds) AS best
UNWIND records AS row
WITH row, best WHERE NOT $extreme_only OR row.Recorded_Duration_ms = best
RETURN row.Driver AS Driver, row.Stop AS Stop, row.Lap AS Lap,
       row.Recorded_Duration_ms AS Recorded_Duration_ms, row.path AS _evidence_path
ORDER BY Recorded_Duration_ms, Driver, Stop, Lap LIMIT 101
''', ('race_id',), ('driver_id', 'extreme_only'), ('Recorded duration is milliseconds, not stationary tyre-change time.',)),
    'season_drivers': Template('''
MATCH evidence=(d:Driver)<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(:Season {year: $season})
WITH d, race, r, evidence ORDER BY race.date, race.raceId, r.resultId
RETURN d.driverId AS Driver_ID, d.forename + ' ' + d.surname AS Driver,
       count(DISTINCT race) AS GP_Entries, head(collect(evidence)) AS _evidence_path
ORDER BY Driver, Driver_ID LIMIT 101
''', ('season',), notes=('The subgraph shows one representative race entry per driver; GP_Entries counts all recorded races in the season.',)),
})

from .extended_templates import build_templates
TEMPLATES = MappingProxyType({**TEMPLATES, **build_templates(Template, _RANGE, _GP)})


def bind_template(template_id: str, **parameters) -> tuple[str, dict]:
    """Reject unknown parameters and unsafe types before a database call."""
    template = TEMPLATES[template_id]
    if set(parameters) - set(template.required + template.optional):
        raise ValueError('Unexpected retrieval parameter')
    bound = {name: parameters.get(name) for name in template.required + template.optional}
    for name, value in bound.items():
        if name == 'extreme_only':
            if name not in parameters:
                bound[name] = False
            elif type(value) is not bool:
                raise ValueError('extreme_only must be boolean')
        elif value is None and name in template.optional:
            continue
        elif type(value) is not int or value < 1:
            raise ValueError(f'{name} must be a positive integer')
        elif name in ('season', 'season_a', 'season_b', 'start_year', 'end_year') and value > 9999:
            raise ValueError('Invalid calendar year')
    if ('start_year' in bound and (bound['start_year'] is None) != (bound['end_year'] is None)):
        raise ValueError('Supply both year bounds or neither')
    if bound.get('start_year') and bound.get('end_year') and bound['start_year'] > bound['end_year']:
        raise ValueError('Year range must be ordered')
    if 'driver_a_id' in bound and bound['driver_a_id'] == bound['driver_b_id']:
        raise ValueError('Head-to-head requires distinct drivers')
    if 'season_a' in bound and bound['season_a'] == bound['season_b']:
        raise ValueError('Team changes require two distinct seasons')
    return template.query, bound
