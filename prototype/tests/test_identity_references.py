"""Překlad modelových odkazů a opravný pokus bez změny významu dvojice."""

import copy
import json

import pytest

from kg_pipeline.extraction.identity import (
    identity_request, restore_identity_references, validate_model_identity,
)
from kg_pipeline.extraction.models import IdentityResolution
from kg_pipeline.extraction.config import load_config
from kg_pipeline.extraction.components import execute_component
from kg_pipeline.extraction.runner import StageRunner, compose_prompt
from kg_pipeline.extraction import prompts
from kg_pipeline.schema import Dataset
from test_pipeline import FakeBackend, pipeline_config


def aliased_proposals(dataset, mapping):
    inverse = {value: key for key, value in mapping.items()}
    proposals = [link.model_dump(exclude={'status', 'reviewed_by'}) for link in dataset.identity_links]
    for proposal in proposals:
        for ref in [proposal['left'], proposal['right'], *proposal['evidence']]:
            ref['document_id'] = inverse[ref['document_id']]
    return IdentityResolution.model_validate({'proposals': proposals})


def test_aliases_are_deterministic_and_restore_exact_ids_without_mutating_input(loaded):
    before = loaded.dataset.model_dump()
    context, schema, mapping = identity_request(loaded.dataset, loaded.texts)
    assert set(mapping) == {'source_01', 'source_02', 'source_03'}
    assert {doc['document_id'] for doc in context['documents']} == set(mapping)
    for doc in context['documents']:
        assert doc['source_heading'] in loaded.texts[mapping[doc['document_id']]]
        assert all(entity['reference'] == {'document_id': doc['document_id'], 'entity_id': entity['local_id']}
                   for entity in doc['entities'])
    proposals = aliased_proposals(loaded.dataset, mapping)
    original_response = proposals.model_dump()
    restored = restore_identity_references(proposals, mapping)
    assert all(link.left.document_id in loaded.texts for link in restored.proposals)
    assert proposals.model_dump() == original_response
    assert loaded.dataset.model_dump() == before
    reversed_dataset = loaded.dataset.model_copy(update={'documents': list(reversed(loaded.dataset.documents))})
    assert identity_request(reversed_dataset, loaded.texts)[2] == mapping
    # Každá větev schématu dovoluje pouze existující ID v daném dokumentu.
    choices = schema['$defs']['EntityRef']['anyOf']
    assert choices[0]['properties']['document_id']['const'] == 'source_01'
    assert set(choices[0]['properties']['entity_id']['enum']) == {e.local_id for e in loaded.dataset.documents[0].entities}


def test_missing_evidence_reports_selected_people_and_missing_source_without_repair(loaded):
    _, _, mapping = identity_request(loaded.dataset, loaded.texts)
    proposals = aliased_proposals(loaded.dataset, mapping)
    proposal = proposals.proposals[0]
    proposal.left.document_id = 'source_03'
    before = proposals.model_dump()
    with pytest.raises(ValueError) as exc:
        validate_model_identity(proposals, mapping, loaded.dataset)
    message = str(exc.value)
    assert 'Matěj Kovář z Olomouce' in message
    assert "chybí ['source_03']" in message
    assert proposal.local_id in message
    assert 'nepřidávej nesouvisející důkaz' in message
    assert proposals.model_dump() == before


@pytest.mark.parametrize('bad_id', ['source_99', 'doc_001'])
def test_only_exact_model_aliases_are_accepted(loaded, bad_id):
    _, _, mapping = identity_request(loaded.dataset, loaded.texts)
    proposals = aliased_proposals(loaded.dataset, mapping)
    proposals.proposals[0].left.document_id = bad_id
    with pytest.raises(ValueError, match='neznámý document_id'):
        restore_identity_references(proposals, mapping)


@pytest.mark.parametrize('mutation', ['same_document', 'wrong_type', 'nonexistent_evidence'])
def test_alias_mapping_does_not_bypass_existing_guards(loaded, mutation):
    _, _, mapping = identity_request(loaded.dataset, loaded.texts)
    proposals = aliased_proposals(loaded.dataset, mapping)
    proposal = proposals.proposals[0]
    if mutation == 'same_document':
        proposal.right.document_id = proposal.left.document_id
    elif mutation == 'wrong_type':
        proposal.right.entity_id = 'obj1'
    else:
        proposal.evidence[0].evidence_id = 'nonexistent'
    with pytest.raises(ValueError):
        validate_model_identity(proposals, mapping, loaded.dataset)


def test_retry_receives_specific_error_and_output_preserves_persistent_ids(loaded, raw_dataset, pipeline_config, tmp_path):
    def mutate(role, value, count):
        if role == 'identity' and count == 1:
            value['proposals'][0]['left']['document_id'] = 'source_03'
        return value
    config = load_config(pipeline_config)
    backend = FakeBackend(copy.deepcopy(raw_dataset), mutate)
    runner = StageRunner(backend, config, tmp_path / 'identity')
    output = execute_component('identity', {'dataset': loaded.dataset.model_dump(), 'texts': loaded.texts}, runner)
    assert len(backend.requests) == 2
    repair = backend.requests[1]['messages'][-1]['content']
    assert 'source_03' in repair and 'Matěj Kovář z Olomouce' in repair
    dataset = Dataset.model_validate(output['dataset'])
    assert dataset.identity_links == loaded.dataset.identity_links  # Opakování zachová dřívější rozhodnutí.
    assert all(ref.document_id in loaded.texts for link in dataset.identity_links for ref in (link.left, link.right))
    mapping = json.loads((runner.root / 'identity-reference-map.json').read_text())
    assert mapping == output['identity_reference_map']
    assert 'source_01' not in {doc.id for doc in dataset.documents}


def test_reference_rules_apply_to_saved_custom_identity_prompts(pipeline_config):
    config = load_config(pipeline_config)
    config.models.identity.prompt_text = 'Vlastní uložený prompt.'
    rendered = compose_prompt(prompts.IDENTITY, config.models.identity)
    assert prompts.IDENTITY_REFERENCE_RULES in rendered
    assert 'Vlastní uložený prompt.' in rendered
