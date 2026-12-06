"""Internal pre-race evidence, separate from the ten public intent labels.

All available graph history before the cutoff is used. These summaries are
supporting evidence, never M1 feature replacements or observed target outcomes.
"""
from datetime import date
from types import MappingProxyType

from f1_assistant.contracts import TimeScope
from .adapter import GraphRetriever
from .templates import Template

SUPPORT_TEMPLATES = MappingProxyType({
    'driver_circuit_record': Template('''
MATCH (d:Driver {driverId: $driver_id})<-[:BY_DRIVER]-(r:Result)-[:FOR_RACE]->(race:Race)-[:AT_CIRCUIT]->(c:Circuit {circuitId: $circuit_id})
WHERE race.date < $cutoff_date
WITH d, c, race, min(r.positionOrder) AS finish
RETURN d.forename + ' ' + d.surname AS Driver, c.circuit_name AS Circuit,
       count(*) AS Races_With_Data, count(finish) AS Races_With_Finish,
       sum(CASE WHEN finish = 1 THEN 1 ELSE 0 END) AS Wins,
       sum(CASE WHEN finish >= 1 AND finish <= 3 THEN 1 ELSE 0 END) AS Podium_Races,
       min(finish) AS Best_Finish, avg(finish) AS Mean_Finish,
       min(race.date) AS _coverage_start, max(race.date) AS _coverage_end
''', ('driver_id', 'circuit_id', 'cutoff_date'), notes=(
        'All recorded circuit history strictly before cutoff; duplicate driver/race results use the best positionOrder.',
        'Finish is race classification, not qualifying. Missing finishes are excluded from finish statistics.',)),
    'constructor_reliability': Template('''
MATCH (c:Constructor {constructorId: $constructor_id})<-[:FOR_CONSTRUCTOR]-(r:Result)-[:FOR_RACE]->(race:Race)
WHERE race.date < $cutoff_date
OPTIONAL MATCH (r)-[:HAS_STATUS]->(s:Status)
WITH c, race, r, count(s.status) > 0 AS known,
     max(CASE WHEN s.status = 'Finished' OR s.status STARTS WITH '+' THEN 1 ELSE 0 END) AS classified
WITH c, count(*) AS entries, sum(CASE WHEN known THEN 1 ELSE 0 END) AS known_entries,
     sum(classified) AS classified_entries, min(race.date) AS first_date, max(race.date) AS last_date
RETURN c.constructor_name AS Constructor, entries AS Entries,
       known_entries AS Entries_With_Status, entries - known_entries AS Entries_Missing_Status,
       classified_entries AS Classified_Finishes,
       CASE WHEN known_entries = 0 THEN null ELSE toFloat(classified_entries) / known_entries END AS Classified_Finish_Rate,
       first_date AS _coverage_start, last_date AS _coverage_end
''', ('constructor_id', 'cutoff_date'), notes=(
        'All recorded constructor result entries strictly before cutoff, including historical shared-drive records.',
        "Classified means Finished or status starting with +; this is not M1 mechanical-failure form.",
        'Rate denominator is entries with a recorded status. Missing statuses are counted separately; an entirely unknown rate is null.',)),
})
_COLUMNS = {
    'driver_circuit_record': ('Driver', 'Circuit', 'Races_With_Data', 'Races_With_Finish',
        'Wins', 'Podium_Races', 'Best_Finish', 'Mean_Finish', '_coverage_start', '_coverage_end'),
    'constructor_reliability': ('Constructor', 'Entries', 'Entries_With_Status',
        'Entries_Missing_Status', 'Classified_Finishes', 'Classified_Finish_Rate', '_coverage_start', '_coverage_end'),
}


def bind_support(template_id, **parameters):
    template = SUPPORT_TEMPLATES[template_id]
    if set(parameters) != set(template.required):
        raise ValueError('Provide exactly the required supporting-fact parameters')
    for name, value in parameters.items():
        if name == 'cutoff_date':
            if type(value) is not date:
                raise ValueError('cutoff_date must be a Python date')
        elif type(value) is not int or value < 1:
            raise ValueError(f'{name} must be a positive integer')
    fields = ', '.join(f'{name}: {name}' for name in _COLUMNS[template_id])
    count = 'Races_With_Data' if template_id == 'driver_circuit_record' else 'Entries'
    query = ('CALL () {\n' + template.query + '\n}\nWITH collect({' + fields +
             f'}}) AS records, sum({count}) AS observations\n' +
             'RETURN records[..100] AS rows, size(records) AS total, observations')
    return query, dict(parameters)


class PredictionSupportRetriever(GraphRetriever):
    """Use retrieve_support; public retrieve remains restricted to graph intents.

    Call only with reliable identity/date metadata. For hypothetical scenarios
    lacking that metadata, the caller omits support rather than inventing it.
    """
    def retrieve_support(self, template_id, **parameters):
        query, bound = bind_support(template_id, **parameters)
        scope = TimeScope(kind='before_date', source='message', cutoff_date=bound['cutoff_date'])
        return self._execute(template_id, bound, query, scope, SUPPORT_TEMPLATES[template_id].notes)
