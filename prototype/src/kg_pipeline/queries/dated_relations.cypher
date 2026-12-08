MATCH (claim:RelationAssertion {import_id: $import_id})-[:RELATION_SOURCE]->(source)
MATCH (claim)-[:RELATION_TARGET]->(target)
MATCH (claim)-[:HAS_VALID_TIME]->(time:TimeSpan)
MATCH (claim)-[:SUPPORTED_BY]->(evidence:Evidence)-[:FOUND_IN]->(doc:Document)
RETURN source.label AS source, claim.relation_type AS relation, target.label AS target,
       time.original_text AS time, time.year AS year, doc.local_id AS document, evidence.text AS evidence
ORDER BY document, year;
