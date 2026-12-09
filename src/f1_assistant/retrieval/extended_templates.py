"""Additional audited graph operations, separate from prediction-support queries.

All query text is static. Inputs are validated integer IDs, years and flags.
"""

COLUMNS = {
    'driver_circuit_podiums': ('Driver', 'Circuit', 'Podium_Races', 'Races_With_Data', '_coverage_start', '_coverage_end'),
    'driver_circuit_average_finish': ('Driver', 'Circuit', 'Starts', 'Avg_Finish', 'Wins', '_coverage_start', '_coverage_end'),
    'constructor_average_finish': ('Constructor', 'Entries', 'Avg_Finish', '_coverage_start', '_coverage_end'),
    'constructor_reliability': ('Constructor', 'Entries', 'Classified', 'Entries_Missing_Status', 'Reliability', '_coverage_start', '_coverage_end'),
    'teammate_points': ('Constructor_ID', 'Constructor', 'Shared_Races', 'Driver_A_GP_Points', 'Driver_B_GP_Points', '_coverage_start', '_coverage_end'),
    'race_finisher': ('Race', 'Date', 'Driver', 'Constructor', 'Finish', '_driver_race_path', '_constructor_path'),
    'circuit_location': ('Circuit', 'City', 'Country'),
    'circuit_race_count': ('Circuit', 'Races_Held', '_coverage_start', '_coverage_end'),
    'qualifying_pole': ('Race', 'Date', 'Driver', 'Constructor', 'Qualifying_Position', '_driver_race_path', '_constructor_path'),
    'qualifying_pole_totals': ('Driver', 'Recorded_Poles', 'Qualifying_Entries', '_coverage_start', '_coverage_end'),
    'qualifying_q3_recorded': ('Driver', 'Recorded_Q3_Times', 'Qualifying_Entries', '_coverage_start', '_coverage_end'),
    'pit_average_count': ('Race', 'Date', 'Entered_Drivers', 'Recorded_Stops', 'Average_Stops_Per_Entered_Driver'),
    'season_gp_points_leader': ('Season', 'Driver', 'GP_Points', 'Races_With_Data', '_coverage_start', '_coverage_end'),
    'season_team_changes': ('Season_A', 'Season_B', 'Driver', 'Old_Constructor_ID', 'Old_Constructor', 'New_Constructor_ID', 'New_Constructor', 'Drivers_Changed', '_evidence_paths'),
    'season_race_count': ('Season', 'Races_Held', '_coverage_start', '_coverage_end'),
    'race_fastest_lap': ('Race', 'Date', 'Driver', 'Fastest_Lap', 'Fastest_Lap_Time', 'Fastest_Lap_Speed', '_evidence_path'),
    'driver_biography': ('Driver', 'Date_Of_Birth', 'Nationality'),
}
COUNTS = {
    'driver_circuit_podiums': 'Races_With_Data', 'driver_circuit_average_finish': 'Starts',
    'constructor_average_finish': 'Entries', 'constructor_reliability': 'Entries', 'teammate_points': 'Shared_Races',
    'circuit_race_count': 'Races_Held', 'qualifying_pole_totals': 'Qualifying_Entries',
    'qualifying_q3_recorded': 'Qualifying_Entries', 'pit_average_count': 'Entered_Drivers',
    'season_gp_points_leader': 'Races_With_Data', 'season_race_count': 'Races_Held',
}


def build_templates(Template, year_range, gp_notes):
    starts = "NOT EXISTS { MATCH (r)-[:HAS_STATUS]->(status:Status) WHERE status.status IN ['Did not qualify', 'Did not prequalify', 'Withdrew'] }"
    qualifying_notes = ('Qualifying records cover only part of 1994–2024. These are recorded qualifying poles, not complete career totals or race-grid P1 counts.',)
    return {
        'driver_circuit_podiums': Template('''
MATCH (d:Driver {driverId:$driver_id})<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season),
      (race)-[:AT_CIRCUIT]->(c:Circuit {circuitId:$circuit_id})
WHERE ''' + year_range + '''
RETURN d.forename+' '+d.surname AS Driver, c.circuit_name AS Circuit,
       count(DISTINCT CASE WHEN r.positionOrder >= 1 AND r.positionOrder <= 3 THEN race END) AS Podium_Races,
       count(DISTINCT race) AS Races_With_Data, min(race.date) AS _coverage_start, max(race.date) AS _coverage_end
LIMIT 101
''', ('driver_id', 'circuit_id'), ('start_year', 'end_year'), ('Podiums count distinct driver/race records, including historical shared drives only once per race.',)),
        'driver_circuit_average_finish': Template('''
MATCH (d:Driver {driverId:$driver_id})<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season),
      (race)-[:AT_CIRCUIT]->(c:Circuit {circuitId:$circuit_id})
WHERE ''' + year_range + ' AND ' + starts + '''
RETURN d.forename+' '+d.surname AS Driver, c.circuit_name AS Circuit,
       count(DISTINCT race) AS Starts, avg(r.positionOrder) AS Avg_Finish,
       count(DISTINCT CASE WHEN r.positionOrder=1 THEN race END) AS Wins,
       min(race.date) AS _coverage_start, max(race.date) AS _coverage_end
LIMIT 101
''', ('driver_id', 'circuit_id'), ('start_year', 'end_year'), ('Starts exclude Did not qualify, Did not prequalify and Withdrew. Average uses positionOrder across all remaining Result nodes, including shared-drive records; it is race classification, not finishers-only.',)),
        'constructor_average_finish': Template('''
MATCH (c:Constructor {constructorId:$constructor_id})<-[:FOR_CONSTRUCTOR]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season)
WHERE ''' + year_range + ''' AND ''' + starts + '''
  AND ($circuit_id IS NULL OR EXISTS { MATCH (race)-[:AT_CIRCUIT]->(:Circuit {circuitId:$circuit_id}) })
RETURN c.constructor_name AS Constructor, count(r) AS Entries, avg(r.positionOrder) AS Avg_Finish,
       min(race.date) AS _coverage_start, max(race.date) AS _coverage_end
LIMIT 101
''', ('constructor_id',), ('start_year', 'end_year', 'circuit_id'), ('Average uses classified positionOrder across Result entries, excluding Did not qualify, Did not prequalify and Withdrew; it is not a finishers-only average.',)),
        'constructor_reliability': Template('''
MATCH (c:Constructor {constructorId:$constructor_id})<-[:FOR_CONSTRUCTOR]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season)
WHERE ''' + year_range + '''
  AND ($circuit_id IS NULL OR EXISTS { MATCH (race)-[:AT_CIRCUIT]->(:Circuit {circuitId:$circuit_id}) })
OPTIONAL MATCH (r)-[:HAS_STATUS]->(status:Status)
WITH c, race, r, count(status) AS statuses,
     max(CASE WHEN status.status='Finished' OR status.status STARTS WITH '+' THEN 1 ELSE 0 END) AS classified
RETURN c.constructor_name AS Constructor, count(r) AS Entries, sum(classified) AS Classified,
       sum(CASE WHEN statuses=0 THEN 1 ELSE 0 END) AS Entries_Missing_Status,
       toFloat(sum(classified))/count(r) AS Reliability,
       min(race.date) AS _coverage_start, max(race.date) AS _coverage_end
LIMIT 101
''', ('constructor_id',), ('start_year', 'end_year', 'circuit_id'), ('Reliability = Result entries with status Finished or starting + divided by all Result entries, including missing statuses. This is the M2 classified-entry measure, not a mechanical-failure rate. Constructor identities are not merged.',)),
        'teammate_points': Template('''
MATCH (a:Driver {driverId:$driver_a_id})<-[:BY_DRIVER]-(ra:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season),
      (ra)-[:FOR_CONSTRUCTOR]->(c:Constructor),
      (b:Driver {driverId:$driver_b_id})<-[:BY_DRIVER]-(rb:Result)-[:FOR_RACE]->(race), (rb)-[:FOR_CONSTRUCTOR]->(c)
WHERE ''' + year_range + ''' AND ($constructor_id IS NULL OR c.constructorId=$constructor_id)
WITH c, race,
     reduce(total=0.0, result IN collect(DISTINCT ra) | total+coalesce(result.points,0.0)) AS a_points,
     reduce(total=0.0, result IN collect(DISTINCT rb) | total+coalesce(result.points,0.0)) AS b_points
RETURN c.constructorId AS Constructor_ID, c.constructor_name AS Constructor, count(*) AS Shared_Races,
       sum(a_points) AS Driver_A_GP_Points, sum(b_points) AS Driver_B_GP_Points,
       min(race.date) AS _coverage_start, max(race.date) AS _coverage_end
ORDER BY Constructor, Constructor_ID LIMIT 101
''', ('driver_a_id', 'driver_b_id'), ('constructor_id', 'start_year', 'end_year'), gp_notes + ('Only races shared for the same constructor are counted. Each Result node contributes once before comparison, preventing join multiplication.',)),
        'race_finisher': Template('''
MATCH p=(d:Driver)<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race {raceId:$race_id}), q=(r)-[:FOR_CONSTRUCTOR]->(c:Constructor)
WHERE r.positionOrder=$finish_position
RETURN race.name AS Race, toString(race.date) AS Date, d.forename+' '+d.surname AS Driver,
       c.constructor_name AS Constructor, r.positionOrder AS Finish,
       p AS _driver_race_path, q AS _constructor_path
ORDER BY Driver, c.constructorId, r.resultId LIMIT 101
''', ('race_id', 'finish_position'), notes=('Finish means official race classification positionOrder, including classified retirements.',)),
        'circuit_location': Template('''
MATCH (c:Circuit {circuitId:$circuit_id})
RETURN c.circuit_name AS Circuit, c.circuit_loc AS City, c.circuit_country AS Country
LIMIT 101
''', ('circuit_id',)),
        'circuit_race_count': Template('''
MATCH (c:Circuit {circuitId:$circuit_id})
WHERE ($start_year IS NULL OR EXISTS { MATCH (s:Season) WHERE ''' + year_range + ''' })
OPTIONAL MATCH (race:Race)-[:AT_CIRCUIT]->(c), (race)-[:IN_SEASON]->(s:Season)
WHERE ''' + year_range + '''
RETURN c.circuit_name AS Circuit, count(DISTINCT race) AS Races_Held,
       min(race.date) AS _coverage_start, max(race.date) AS _coverage_end
LIMIT 101
''', ('circuit_id',), ('start_year', 'end_year'), ('Races held counts distinct recorded Race nodes, not driver entries.',)),
        'qualifying_pole': Template('''
MATCH p=(d:Driver)<-[:BY_DRIVER]-(q:Qualifying)-[:FOR_RACE]->(race:Race {raceId:$race_id}), team=(q)-[:FOR_CONSTRUCTOR]->(c:Constructor)
WHERE q.position=1
RETURN race.name AS Race, toString(race.date) AS Date, d.forename+' '+d.surname AS Driver,
       c.constructor_name AS Constructor, q.position AS Qualifying_Position,
       p AS _driver_race_path, team AS _constructor_path
ORDER BY Driver, c.constructorId, q.qualifyId LIMIT 101
''', ('race_id',), notes=qualifying_notes),
        'qualifying_pole_totals': Template('''
MATCH (d:Driver)<-[:BY_DRIVER]-(q:Qualifying)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season)
WHERE ''' + year_range + ''' AND ($driver_id IS NULL OR d.driverId=$driver_id)
  AND ($constructor_id IS NULL OR EXISTS { MATCH (q)-[:FOR_CONSTRUCTOR]->(:Constructor {constructorId:$constructor_id}) })
WITH d, count(DISTINCT CASE WHEN q.position=1 THEN race END) AS poles, count(DISTINCT q) AS entries,
     min(race.date) AS first_date, max(race.date) AS last_date
ORDER BY poles DESC, d.driverId
WITH collect({driver:d.forename+' '+d.surname, poles:poles, entries:entries, first_date:first_date, last_date:last_date}) AS records, max(poles) AS best
UNWIND records AS record
WITH record WHERE NOT $extreme_only OR record.poles=best
RETURN record.driver AS Driver, record.poles AS Recorded_Poles, record.entries AS Qualifying_Entries,
       record.first_date AS _coverage_start, record.last_date AS _coverage_end
ORDER BY Recorded_Poles DESC, Driver LIMIT 101
''', (), ('driver_id', 'constructor_id', 'start_year', 'end_year', 'extreme_only'), qualifying_notes),
        'qualifying_q3_recorded': Template('''
MATCH (d:Driver {driverId:$driver_id})<-[:BY_DRIVER]-(q:Qualifying)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season)
WHERE ''' + year_range + '''
RETURN d.forename+' '+d.surname AS Driver,
       count(DISTINCT CASE WHEN q.q3 IS NOT NULL THEN race END) AS Recorded_Q3_Times,
       count(DISTINCT q) AS Qualifying_Entries, min(race.date) AS _coverage_start, max(race.date) AS _coverage_end
LIMIT 101
''', ('driver_id',), ('start_year', 'end_year'), ('Only sessions with a recorded Q3 time are counted. Missing q3 does not prove the driver failed to reach Q3; qualifying coverage is partial.',)),
        'pit_average_count': Template('''
MATCH (race:Race {raceId:$race_id})
WHERE EXISTS { MATCH (:PitStop)-[:FOR_RACE]->(race) }
MATCH (d:Driver)<-[:BY_DRIVER]-(:Result)-[:FOR_RACE]->(race)
WHERE $driver_id IS NULL OR d.driverId=$driver_id
WITH DISTINCT race, d
OPTIONAL MATCH (d)<-[:BY_DRIVER]-(p:PitStop)-[:FOR_RACE]->(race)
WITH race, d, count(DISTINCT p) AS stops
RETURN race.name AS Race, toString(race.date) AS Date, count(d) AS Entered_Drivers,
       sum(stops) AS Recorded_Stops, avg(toFloat(stops)) AS Average_Stops_Per_Entered_Driver
LIMIT 101
''', ('race_id',), ('driver_id',), ('Average number of recorded pit stops per distinct entered driver, including zero-stop drivers. Races without any recorded PitStop nodes return no data rather than an inferred zero.',)),
        'season_gp_points_leader': Template('''
MATCH (d:Driver)<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season {year:$season})
WITH s, d, sum(r.points) AS points, count(DISTINCT race) AS entries, min(race.date) AS first_date, max(race.date) AS last_date
ORDER BY points DESC, d.driverId
WITH collect({season:s.year, driver:d.forename+' '+d.surname, points:points, entries:entries, first_date:first_date, last_date:last_date}) AS records, max(points) AS best
UNWIND records AS record
WITH record WHERE record.points=best
RETURN record.season AS Season, record.driver AS Driver, record.points AS GP_Points, record.entries AS Races_With_Data,
       record.first_date AS _coverage_start, record.last_date AS _coverage_end
ORDER BY Driver LIMIT 101
''', ('season',), notes=gp_notes + ('Every tied leader by summed Grand Prix Result.points is returned. This is not an official championship winner or leader.',)),
        'season_team_changes': Template('''
MATCH entry=(d:Driver)<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race)-[:IN_SEASON]->(s:Season), team=(r)-[:FOR_CONSTRUCTOR]->(c:Constructor)
WHERE s.year IN [$season_a, $season_b]
WITH d, s, c, r, race, entry, team ORDER BY race.date, race.raceId, r.resultId
WITH d, s, c, count(DISTINCT r) AS entries, head(collect([entry, team])) AS paths
ORDER BY d.driverId, s.year, entries DESC, c.constructorId
WITH d, s, head(collect({constructor:c, paths:paths})) AS primary
WITH d, collect({season:s.year, id:primary.constructor.constructorId, name:primary.constructor.constructor_name, paths:primary.paths}) AS teams
WHERE size(teams)=2
WITH d, head([t IN teams WHERE t.season=$season_a]) AS old_team, head([t IN teams WHERE t.season=$season_b]) AS new_team
WHERE old_team.id <> new_team.id
WITH d, old_team, new_team ORDER BY d.driverId
WITH collect({driver:d.forename+' '+d.surname, old_id:old_team.id, old_name:old_team.name, new_id:new_team.id, new_name:new_team.name, paths:old_team.paths+new_team.paths}) AS changed
WHERE EXISTS { MATCH (:Season {year:$season_a}) } AND EXISTS { MATCH (:Season {year:$season_b}) }
UNWIND CASE WHEN size(changed)=0 THEN [null] ELSE changed END AS record
RETURN $season_a AS Season_A, $season_b AS Season_B, record.driver AS Driver,
       record.old_id AS Old_Constructor_ID, record.old_name AS Old_Constructor,
       record.new_id AS New_Constructor_ID, record.new_name AS New_Constructor, size(changed) AS Drivers_Changed,
       coalesce(record.paths, []) AS _evidence_paths
ORDER BY Driver LIMIT 101
''', ('season_a', 'season_b'), notes=('Primary constructor is the one with most Result entries in each requested season; ties use lower constructorId. Only drivers entered in both seasons are compared. IDs are compared, so renamed teams count as changes.', 'The subgraph shows one representative entry for each selected primary constructor and season, not every race.',)),
        'season_race_count': Template('''
MATCH (s:Season {year:$season})
OPTIONAL MATCH (race:Race)-[:IN_SEASON]->(s)
RETURN s.year AS Season, count(DISTINCT race) AS Races_Held,
       min(race.date) AS _coverage_start, max(race.date) AS _coverage_end
LIMIT 101
''', ('season',)),
        'race_fastest_lap': Template('''
MATCH evidence=(d:Driver)<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race {raceId:$race_id})
WHERE (($driver_id IS NULL AND r.rank=1) OR d.driverId=$driver_id) AND r.fastestLapTime IS NOT NULL
RETURN race.name AS Race, toString(race.date) AS Date, d.forename+' '+d.surname AS Driver,
       r.fastestLap AS Fastest_Lap, r.fastestLapTime AS Fastest_Lap_Time, r.fastestLapSpeed AS Fastest_Lap_Speed,
       evidence AS _evidence_path
ORDER BY Driver, r.resultId LIMIT 101
''', ('race_id',), ('driver_id',), ('Race fastest lap uses Result.rank=1. With a driver filter, returns that driver’s recorded fastest lap. Speeds are km/h; these are not lap-by-lap records.',)),
        'driver_biography': Template('''
MATCH (d:Driver {driverId:$driver_id})
RETURN d.forename+' '+d.surname AS Driver, toString(d.dob) AS Date_Of_Birth, d.nationality AS Nationality
LIMIT 101
''', ('driver_id',)),
    }
