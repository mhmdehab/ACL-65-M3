"""Entity requirements for internal templates; public intent names stay fixed."""

# (required slots, accepted slots, scope mode)
PROFILES = {
    'driver_circuit_podiums': (('driver', 'circuit'), {'driver', 'circuit', 'scope'}, 'range'),
    'driver_circuit_average_finish': (('driver', 'circuit'), {'driver', 'circuit', 'scope'}, 'range'),
    'constructor_reliability': (('constructor',), {'constructor', 'circuit', 'scope'}, 'range'),
    'constructor_average_finish': (('constructor',), {'constructor', 'circuit', 'scope'}, 'range'),
    'teammate_points': (('driver_a', 'driver_b'), {'driver_a', 'driver_b', 'constructor', 'scope'}, 'range'),
    'race_finisher': (('race',), {'race', 'circuit'}, 'race'),
    'circuit_location': (('circuit',), {'circuit'}, 'none'),
    'circuit_race_count': (('circuit',), {'circuit', 'scope'}, 'range'),
    'qualifying_pole': (('race',), {'race', 'circuit'}, 'race'),
    'qualifying_pole_totals': ((), {'driver', 'constructor', 'scope'}, 'range'),
    'qualifying_q3_recorded': (('driver',), {'driver', 'scope'}, 'range'),
    'pit_average_count': (('race',), {'race', 'circuit', 'driver'}, 'race'),
    'season_gp_points_leader': (('season',), {'scope'}, 'season'),
    'season_team_changes': (('two_seasons',), {'scope'}, 'two_seasons'),
    'season_race_count': (('season',), {'scope'}, 'season'),
    'race_fastest_lap': (('race',), {'race', 'circuit', 'driver'}, 'race'),
    'driver_biography': (('driver',), {'driver'}, 'none'),
}
