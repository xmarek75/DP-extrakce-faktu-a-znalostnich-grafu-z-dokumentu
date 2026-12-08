"""Explicitně zapínané testy; vytvářejí vlastní namespace, nic nemažou."""

import os
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from neo4j import GraphDatabase

from conftest import save_dataset
from kg_pipeline.cli import connection_settings
from kg_pipeline.graph import build_plan, import_plan
from kg_pipeline.ingestion import load_dataset, validate_dataset

pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.environ.get("KG_RUN_INTEGRATION") != "1",
                                 reason="Nastav KG_RUN_INTEGRATION=1 pro testy se skutečnou Neo4j.")]


@pytest.fixture
def database():
    load_dotenv(".env", override=False)
    uri, user, password, name = connection_settings()
    with GraphDatabase.driver(uri, auth=(user, password)) as driver:
        driver.verify_connectivity()
        yield driver, name


def query(driver, name, plan, query_name):
    cypher = files("kg_pipeline").joinpath("queries", query_name + ".cypher").read_text(encoding="utf-8")
    with driver.session(database=name) as session:
        return session.execute_read(lambda tx: tx.run(cypher, import_id=plan.import_id).data())


def test_expanded_entities_import_idempotently_and_query_collective_actors(database):
    driver, name = database
    loaded = load_dataset(Path(__file__).resolve().parents[1] / 'examples/entity_types/reference.json')
    dataset = loaded.dataset.model_copy(update={'dataset_version': 'test-' + uuid4().hex})
    plan = build_plan(validate_dataset(dataset, loaded.texts))
    import_plan(driver, name, plan)
    repeated = import_plan(driver, name, plan)
    assert repeated['created_data_nodes'] == repeated['created_edges'] == 0
    rows = query(driver, name, plan, 'acquisitions')
    assert {(r['document'], r['buyer'], r['seller'], r['object']) for r in rows} == {
        ('actors', 'rada města Dubovce', 'rodina Zelených', 'dům U Lípy'),
        ('terms', 'skupina tří vyslanců', 'Jan Veselý', 'truhla'),
        ('land', 'Jan Veselý', 'rada města Dubovce', 'zahrada Za Potokem'),
    }
    with driver.session(database=name) as session:
        houses = session.run('MATCH (n:KGNode:Building:PhysicalThing {import_id:$id}) '
                             'RETURN n.label AS label, n.type_uri AS uri', id=plan.import_id).data()
    assert houses == [{'label': 'dům U Lípy', 'uri': 'urn:dp:Building'}]


def test_real_import_idempotence_queries_and_provenance(database, dataset_path, raw_dataset):
    driver, name = database
    raw_dataset["dataset_version"] = "test-" + uuid4().hex
    save_dataset(dataset_path, raw_dataset)
    plan = build_plan(load_dataset(dataset_path))
    import_plan(driver, name, plan)
    before = query(driver, name, plan, "counts")
    repeated = import_plan(driver, name, plan)
    assert repeated["created_data_nodes"] == repeated["created_edges"] == 0
    assert query(driver, name, plan, "counts") == before == [{"nodes": len(plan.nodes), "edges": len(plan.edges)}]
    rows = query(driver, name, plan, "acquisitions")
    assert [(r["document"], r["buyer"], r["seller"], r["object"], r["year"], r["approximate"]) for r in rows] == [
        ("doc_001", "Matěj Kovář", "Václav Svoboda", "dům U Modré hvězdy v Brně", 1521, False),
        ("doc_002", "Anna Malá", "Matěj Kovář", "dům U Modré hvězdy v Brně", 1524, False),
        ("doc_003", "Matěj Kovář z Olomouce", "Jan Dlouhý", "zahrada", 1530, True),
    ]
    provenance = query(driver, name, plan, "provenance")
    assert len(provenance) == 3
    assert all(row["evidence"] == row["verified_text"] and row["synthetic"] for row in provenance)
    links = query(driver, name, plan, "cross_document")
    assert len(links) == 2
    assert all({r["document_a"], r["document_b"]} == {"doc_001", "doc_002"} for r in links)


def test_changed_input_is_refused_atomically(database, dataset_path, raw_dataset):
    driver, name = database
    raw_dataset["dataset_version"] = "test-" + uuid4().hex
    save_dataset(dataset_path, raw_dataset)
    original = build_plan(load_dataset(dataset_path))
    import_plan(driver, name, original)
    raw_dataset["documents"][0]["entities"][0]["label"] = "Nesmí přepsat původní uzel"
    save_dataset(dataset_path, raw_dataset)
    with pytest.raises(ValueError, match="jiná data"):
        import_plan(driver, name, build_plan(load_dataset(dataset_path)))
    assert query(driver, name, original, "acquisitions")[0]["buyer"] == "Matěj Kovář"
    assert query(driver, name, original, "counts") == [{"nodes": len(original.nodes), "edges": len(original.edges)}]


def test_pipeline_dataset_import_and_model_metadata(database, dataset_path, raw_dataset, tmp_path):
    from kg_pipeline.extraction.pipeline import run_pipeline
    from test_pipeline import FakeBackend

    config = tmp_path / "pipeline.toml"
    config.write_text("\n".join(f'[models.{role}]\nmodel = "{role}-model:local"\n'
                                for role in ("entities", "events", "review", "identity")))
    result = run_pipeline(dataset_path.parent / "input.json", config, tmp_path / "automatic", FakeBackend(raw_dataset))
    plan = build_plan(load_dataset(tmp_path / "automatic" / "dataset.json"))
    driver, name = database
    import_plan(driver, name, plan)
    assert len(query(driver, name, plan, "acquisitions")) == result["accepted_events"] == 3
    assert query(driver, name, plan, "cross_document") == []
    with driver.session(database=name) as session:
        marker = session.execute_read(lambda tx: tx.run(
            "MATCH (m:KGImport {id: $id}) RETURN m.extraction_method AS method, m.run_id AS run_id",
            id=plan.import_id,
        ).single().data())
    assert marker == {"method": "ollama_pipeline", "run_id": result["run_id"]}


def test_approved_custom_relation_import_is_idempotent_and_keeps_claim_evidence(database, loaded):
    from kg_pipeline.schema import ApprovedRelation, Dataset
    from kg_pipeline.ingestion import validate_dataset
    data = loaded.dataset.model_dump()
    data['dataset_version'] = 'custom-test-' + uuid4().hex
    data['schema_version'] = '1.2.0'
    definition = ApprovedRelation(name='APPEARS_WITH', uri='urn:dp:APPEARS_WITH',
        definition='Pomocná společná zmínka osob, nikoli sociální vztah.', source_types=['Person'], target_types=['Person'],
        registry_version='custom-test-v1', approved_on='2026-11-19', reviewer='Integrační test',
        standard_check='Vlastní analytická vazba; nepředstavuje převod ani sociální vztah.',
        custom_reason='Ověření importu rozšíření.', compatibility='Volitelná vrstva 1.2.0.', crm_version='7.1.3')
    data['custom_registry'] = [definition.model_dump()]
    data['documents'][0]['relations'] = [{'local_id':'r1','relation_type':'APPEARS_WITH',
        'source_entity':'p1','target_entity':'p2','assertion':'affirmed','status':'accepted','evidence_ids':['ev1']}]
    plan = build_plan(validate_dataset(Dataset.model_validate(data), loaded.texts))
    driver, name = database
    import_plan(driver, name, plan)
    assert import_plan(driver, name, plan)['created_edges'] == 0
    with driver.session(database=name) as session:
        rows = session.run('MATCH (s:KGNode {import_id:$id})-[r:APPEARS_WITH]->(t) '
                           'UNWIND r.evidence_ids AS eid MATCH (e:Evidence {id:eid}) '
                           'RETURN s.label AS source, t.label AS target, e.text AS quote', id=plan.import_id).data()
    assert rows == [{'source':'Matěj Kovář','target':'Václav Svoboda','quote':loaded.dataset.documents[0].evidence[0].text}]


def test_place_import_provenance_and_idempotence(database, raw_dataset, loaded):
    from test_places import add_places
    from kg_pipeline.schema import Dataset
    from kg_pipeline.ingestion import validate_dataset
    value = add_places(raw_dataset)
    value['dataset_version'] = 'places-test-' + uuid4().hex
    plan = build_plan(validate_dataset(Dataset.model_validate(value), loaded.texts))
    driver, name = database
    import_plan(driver, name, plan)
    repeated = import_plan(driver, name, plan)
    assert repeated['created_edges'] == repeated['created_data_nodes'] == 0
    with driver.session(database=name) as session:
        rows = session.run('MATCH (o:PhysicalThing {import_id:$id})-[r:HAS_FORMER_OR_CURRENT_LOCATION]->(p:Place) '
                           'UNWIND r.evidence_ids AS eid MATCH (e:Evidence {id:eid}) '
                           'RETURN p.label AS place, p.crm_identifier AS mapping, r.type_uri AS relation, e.text AS proof',
                           id=plan.import_id).data()
    assert len(rows) == 2
    assert all(row['place'] == 'Brno' and row['mapping'] == 'E53_Place' and row['relation'].endswith('P53_has_former_or_current_location') for row in rows)
    assert all('v Brně' in row['proof'] for row in rows)


def test_general_event_roles_dated_relations_provenance_and_idempotence(database):
    loaded = load_dataset(Path(__file__).resolve().parents[1] / 'examples/general_facts/reference.json')
    dataset = loaded.dataset.model_copy(update={'dataset_version': 'general-test-' + uuid4().hex})
    plan = build_plan(validate_dataset(dataset, loaded.texts))
    driver, name = database
    import_plan(driver, name, plan)
    repeated = import_plan(driver, name, plan)
    assert repeated['created_data_nodes'] == repeated['created_edges'] == 0
    with driver.session(database=name) as session:
        roles = session.run(
            'MATCH (e:Event {import_id:$id, event_type:"Joining"})-[r:HAS_PARTICIPANT]->(p) '
            'MATCH (e)-[:SUPPORTED_BY]->(q:Evidence)-[:FOUND_IN]->(d:Document) '
            'RETURN p.label AS participant, r.roles AS roles, q.text AS proof, d.local_id AS document', id=plan.import_id).data()
        years = session.run(
            'MATCH (r:RelationAssertion {import_id:$id, relation_type:"SPOUSE_OF"})-[:HAS_VALID_TIME]->(t) '
            'RETURN t.year AS year ORDER BY year', id=plan.import_id).data()
    assert {(r['participant'], tuple(r['roles'])) for r in roles} == {('Anna', ('member',)), ('Spolek zahradníků', ('group',))}
    assert all(r['document'] == 'biography' and 'Roku 1862' in r['proof'] for r in roles)
    assert years == [{'year': 1868}, {'year': 1870}]
