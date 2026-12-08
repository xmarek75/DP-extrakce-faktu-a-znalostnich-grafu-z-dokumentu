MATCH (event:KGNode:Event {import_id: $import_id})
OPTIONAL MATCH (event)-[role:HAS_PARTICIPANT]->(participant)
WITH event, collect({entity: participant.label, local_id: participant.local_id, roles: role.roles}) AS participants
OPTIONAL MATCH (event)-[:HAS_TIME_SPAN]->(time:TimeSpan)
MATCH (event)-[:SUPPORTED_BY]->(evidence:Evidence)-[:FOUND_IN]->(doc:Document)
RETURN event.local_id AS event, event.event_type AS event_type, event.label AS label,
       participants, time.original_text AS time, time.year AS year,
       doc.local_id AS document, evidence.text AS evidence
ORDER BY document, event;
