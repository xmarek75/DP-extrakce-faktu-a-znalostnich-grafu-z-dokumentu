"""Odhad modelu a konfigurovatelná politika; skóre nenahrazuje validaci."""

import copy
import json
import tomllib

import pytest
from pydantic import ValidationError

from kg_pipeline.extraction.components import validate_identity
from kg_pipeline.extraction.config import PipelineConfig, load_config
from kg_pipeline.extraction.models import DocumentReview, IdentityResolution, ReviewDecision
from kg_pipeline.extraction.pipeline import apply_review, review_context, run_pipeline
from kg_pipeline.ingestion import load_dataset
from kg_pipeline.schema import Dataset, Document, SCHEMA_VERSION, REGISTRY_VERSION
from kg_pipeline.web.app import to_toml
from test_pipeline import FakeBackend, pipeline_config
from test_places import add_places


def review_for(doc, score=90):
    data = {}
    for field in ('entities', 'events', 'relations'):
        data[field] = []
        for item in getattr(doc, field):
            decision = dict(local_id=item.local_id, decision='supported', reason='Doloženo citací.', confidence_percent=score)
            if field == 'events':
                decision.update(roles_supported=True, time_supported=True, modality_preserved=True)
            elif field == 'relations':
                decision.update(relation_supported=True, time_supported=True, modality_preserved=True)
            data[field].append(decision)
    return DocumentReview.model_validate(data)


@pytest.mark.parametrize('score,expected', [(89, 'requires_review'), (90, 'accepted'), (100, 'accepted'), (None, 'requires_review'), (0, 'requires_review')])
def test_threshold_is_inclusive_and_missing_score_stays_manual(raw_dataset, score, expected):
    doc = Document.model_validate(raw_dataset['documents'][0])
    review = review_for(doc)
    review.events[0].confidence_percent = score
    result, applied = apply_review(doc, review, 'confidence_threshold', 90)
    assert result.events[0].status == expected
    assert result.events[0].confidence_percent == score
    assert applied['confidence_threshold_percent'] == 90
    assert applied['events'][0]['gates'] == ([] if expected == 'accepted' else [
        'confidence_missing' if score is None else 'confidence_below_threshold'])


@pytest.mark.parametrize('score', [-1, 101, 90.5, '90', True])
def test_confidence_is_strict_integer_percent(score):
    with pytest.raises(ValidationError):
        ReviewDecision(local_id='p1', decision='supported', reason='Doloženo.', confidence_percent=score)


@pytest.mark.parametrize('gate', ['roles', 'modality', 'decision', 'rejected', 'participant', 'manual', 'approximate'])
def test_hundred_percent_cannot_override_other_gates(raw_dataset, gate):
    value = copy.deepcopy(raw_dataset['documents'][0])
    if gate == 'modality':
        value['events'][0].update(assertion='uncertain', status='requires_review')
    doc = Document.model_validate(value)
    review = review_for(doc, 100)
    event_review = review.events[0]
    acceptance = 'confidence_threshold'
    if gate == 'roles':
        event_review.roles_supported = False
    elif gate == 'decision':
        event_review.decision = 'requires_review'
    elif gate == 'rejected':
        event_review.decision = 'rejected'
    elif gate == 'participant':
        review.entities[0].confidence_percent = 80
    elif gate == 'manual':
        acceptance = 'manual'
    elif gate == 'approximate':
        doc.evidence[0].text = doc.evidence[0].text.replace('Roku 1521', 'Kolem roku 1521')
        doc.events[0].time.original_text = 'Kolem roku 1521'
    result, applied = apply_review(doc, review, acceptance, 90)
    assert result.events[0].status != 'accepted'
    assert applied['events'][0]['gates']


def test_location_and_dependent_event_require_accepted_entities(raw_dataset):
    doc = Document.model_validate(add_places(raw_dataset)['documents'][0])
    review = review_for(doc)
    review.entities[-1].confidence_percent = 89
    result, applied = apply_review(doc, review, 'confidence_threshold', 90)
    assert result.relations[0].status == 'requires_review'
    assert 'participants_not_accepted' in applied['relations'][0]['gates']
    review.entities[-1].confidence_percent = 90
    result, _ = apply_review(doc, review, 'confidence_threshold', 90)
    assert result.relations[0].status == 'accepted'
    review.relations[0].confidence_percent = 89
    result, _ = apply_review(doc, review, 'confidence_threshold', 90)
    assert result.relations[0].status == 'requires_review'


def proposals_for(dataset, score=95, basis='explicit_reference'):
    return IdentityResolution.model_validate({'proposals': [
        {**link.model_dump(exclude={'status', 'reviewed_by'}), 'confidence_percent': score, 'identity_basis': basis}
        for link in dataset.identity_links]})


@pytest.mark.parametrize('score,basis,expected', [(95, 'explicit_reference', 'accepted'),
    (95, 'unique_identifier', 'accepted'), (94, 'explicit_reference', 'requires_review'),
    (None, 'explicit_reference', 'requires_review'), (100, 'context_only', 'requires_review'),
    (100, None, 'requires_review')])
def test_identity_threshold_requires_specific_basis(raw_dataset, pipeline_config, score, basis, expected):
    dataset = Dataset.model_validate(raw_dataset)
    config = load_config(pipeline_config)
    config.identity_confidence_threshold_percent = 95
    links = validate_identity(proposals_for(dataset, score, basis), dataset, config)
    assert all(link.status == expected for link in links)
    if expected == 'accepted':
        assert all(link.reviewed_by.startswith('automatic:') for link in links)


def test_identity_controls_and_disabled_policy(raw_dataset, pipeline_config):
    dataset = Dataset.model_validate(raw_dataset)
    proposals = proposals_for(dataset, 100)
    config = load_config(pipeline_config)
    assert all(link.status == 'requires_review' for link in validate_identity(proposals, dataset, config))
    config.identity_confidence_threshold_percent = 95
    config.acceptance = 'manual'
    assert all(link.status == 'requires_review' for link in validate_identity(proposals, dataset, config))
    config.acceptance = 'confidence_threshold'
    dataset.documents[0].entities[0].status = 'requires_review'
    dataset.documents[0].events[0].status = 'requires_review'
    assert validate_identity(proposals, dataset, config)[0].status == 'requires_review'
    proposals.proposals[0].evidence = proposals.proposals[0].evidence[:1]
    with pytest.raises(ValueError, match='obou dokumentů'):
        validate_identity(proposals, dataset, config)


def test_legacy_serialization_preserves_fingerprint_and_manual_scores(raw_dataset, loaded):
    assert 'confidence_percent' not in json.dumps(Dataset.model_validate(raw_dataset).model_dump())
    assert loaded.fingerprint == 'a15a9010b877ba812bf661a048174654b9c6a6987ac264b0c9fd1cdcfa64258a'
    doc = Document.model_validate(raw_dataset['documents'][0])
    doc.entities[0].confidence_percent = 60
    review = review_for(doc, None)
    result, applied = apply_review(doc, review, 'model_review', human_review=True)
    assert result.entities[0].confidence_percent == 60
    assert result.entities[0].status == 'accepted'
    assert applied['decision_source'] == 'human'
    assert 'confidence_percent' not in review_context(doc, 'text')['extraction']['entities'][0]
    raw_dataset['documents'][0]['entities'][0]['confidence_percent'] = 60
    with pytest.raises(ValidationError, match='1.4.0'):
        Dataset.model_validate(raw_dataset)


def test_complete_pipeline_keeps_scores_and_separates_accepted_identities_from_candidates(dataset_path, raw_dataset, pipeline_config, tmp_path):
    def scores(role, data, call):
        if role == 'review':
            for field in ('entities', 'events', 'relations'):
                for decision in data.get(field, []):
                    decision['confidence_percent'] = 95
        elif role == 'identity':
            for proposal in data['proposals']:
                proposal.update(confidence_percent=96, identity_basis='explicit_reference')
        return data
    config = load_config(pipeline_config)
    config.acceptance = 'confidence_threshold'
    config.identity_confidence_threshold_percent = 95
    backend = FakeBackend(raw_dataset, scores)
    output = tmp_path / 'scored-run'
    summary = run_pipeline(dataset_path.parent / 'input.json', pipeline_config, output, backend, config_override=config)
    assert summary['accepted_events'] == 3
    dataset = load_dataset(output / 'dataset.json').dataset
    assert dataset.schema_version == SCHEMA_VERSION
    assert all(link.status == 'accepted' for link in dataset.identity_links)
    assert all(entity.confidence_percent == 95 for doc in dataset.documents for entity in doc.entities)
    from kg_pipeline.graph import build_plan
    plan = build_plan(load_dataset(output / 'dataset.json'))
    assert all(node.properties['confidence_percent'] == 95 for node in plan.nodes if node.label in {'Person', 'PhysicalThing', 'Acquisition'})
    assert all(edge.properties['confidence_percent'] == 96 for edge in plan.edges if edge.type == 'SAME_ENTITY_AS')
    assert all(not doc.candidates for doc in dataset.documents)
    candidates = json.loads((output / 'candidates.json').read_text())
    assert all(link['status'] == 'requires_review' for link in candidates['identity_links'])
    saved = json.loads((output / 'config.json').read_text())
    assert saved['confidence_threshold_percent'] == 90 and saved['identity_confidence_threshold_percent'] == 95
    assert PipelineConfig.model_validate(tomllib.loads(to_toml(config.model_dump()))) == config
    assert all('confidence_threshold_percent' not in request['messages'][1]['content'] for request in backend.requests)
    review_request = next(request for request in backend.requests if request['model'].startswith('review-'))
    assert 'confidence_percent' in review_request['format']['$defs']['EventReview']['required']


def test_threshold_missing_scores_keeps_all_records_for_review(dataset_path, raw_dataset, pipeline_config, tmp_path):
    config = load_config(pipeline_config)
    config.acceptance = 'confidence_threshold'
    summary = run_pipeline(dataset_path.parent / 'input.json', pipeline_config, tmp_path / 'no-score',
                           FakeBackend(raw_dataset), config_override=config)
    assert summary['accepted_events'] == 0 and summary['accepted_entities'] == 0
