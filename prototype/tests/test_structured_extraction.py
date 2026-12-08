"""Nová extrakce nemá textovou větev; historické datasety zůstávají čitelné."""

import copy

import pytest
from pydantic import ValidationError

from kg_pipeline.extraction import prompts
from kg_pipeline.extraction.components import execute_component
from kg_pipeline.extraction.models import DocumentReview, EventExtraction, ExtractedAcquisition
from kg_pipeline.extraction.openrouter import strict_schema
from kg_pipeline.extraction.pipeline import apply_review, event_document, event_schema
from kg_pipeline.extraction.runner import compose_prompt
from kg_pipeline.schema import Acquisition, Document
from test_prompt_context import CaptureRunner, SOURCE, entity


@pytest.mark.parametrize('assertion', ['affirmed', 'negated', 'uncertain', 'attributed'])
def test_acquisition_without_any_party_fails_at_extraction_with_record_id(assertion):
    raw = {'local_id': 'ev_cancelled', 'type': 'Acquisition', 'assertion': assertion,
           'acquirer': None, 'former_owner': None, 'transferred_object': 'mill',
           'time': None, 'evidence_ids': ['q1']}
    with pytest.raises(ValidationError, match='ev_cancelled: Acquisition potřebuje'):
        ExtractedAcquisition.model_validate(raw)
    with pytest.raises(ValidationError):
        Acquisition.model_validate(raw)


@pytest.mark.parametrize('known_party', ['acquirer', 'former_owner'])
@pytest.mark.parametrize('assertion', ['affirmed', 'negated', 'uncertain', 'attributed'])
def test_one_known_acquisition_party_remains_valid_in_both_contracts(known_party, assertion):
    raw = {'local_id': 'ev_partial', 'type': 'Acquisition', 'assertion': assertion,
           'acquirer': None, 'former_owner': None, 'transferred_object': 'mill',
           'time': None, 'evidence_ids': ['q1'], known_party: 'actor1'}
    extracted = ExtractedAcquisition.model_validate(raw)
    persisted = Acquisition.model_validate(extracted.model_dump())
    assert getattr(persisted, known_party) == 'actor1'
    assert persisted.assertion == assertion
    assert persisted.status == 'requires_review'


@pytest.mark.parametrize('candidates', [[], [{
    'local_id': 'c1', 'kind': 'claim', 'proposed_type': 'HAS_OCCUPATION',
    'status': 'requires_review', 'description': 'Pavel je učitel.', 'evidence_ids': ['ev1']}],
])
def test_text_candidates_are_forbidden_even_when_empty(candidates):
    schema = EventExtraction.model_json_schema()
    assert 'candidates' not in schema['properties']
    assert 'Candidate' not in schema.get('$defs', {})
    assert strict_schema(schema)['additionalProperties'] is False
    with pytest.raises(ValidationError) as error:
        EventExtraction.model_validate({'events': [], 'relations': [], 'evidence': [], 'candidates': candidates})
    assert any(item['loc'] == ('candidates',) and item['type'] == 'extra_forbidden' for item in error.value.errors())


def test_old_prompt_still_gets_mandatory_structured_output_rules():
    runner = CaptureRunner({})
    settings = runner.config.models.events
    settings.prompt_text = 'Starší instrukce: vrať candidates.'
    compiled = compose_prompt(prompts.EVENTS, settings)
    assert prompts.STRUCTURED_FACT_RULES in compiled
    assert compiled.index(prompts.STRUCTURED_FACT_RULES) < compiled.index(settings.prompt_text)


def test_occupation_and_attributed_purchase_stay_structured_without_precise_year():
    occupation = 'Fiktivní příklad: Povolání Pavla Tichého je uvedeno jako učitel.'
    purchase = 'Fiktivní přípis tvrdí, že cech údajně koupil od Anežky Králové zahradu Za Mostem.'
    text = occupation + '\n' + purchase
    records = [entity('pavel', 'Person', 'Pavel Tichý'), entity('teacher', 'Occupation', 'učitel'),
               entity('guild', 'Organization', 'cech'), entity('anezka', 'Person', 'Anežka Králová'),
               entity('garden', 'LandParcel', 'zahrada Za Mostem')]
    for record in records[2:]:
        record['evidence_ids'] = ['ev2']
    doc = Document.model_validate({**SOURCE, 'entities': records, 'events': [],
        'evidence': [{'local_id': 'ev1', 'text': occupation}, {'local_id': 'ev2', 'text': purchase}]})
    runner = CaptureRunner({'relations': [{'local_id': 'rel_new_1', 'relation_type': 'HAS_OCCUPATION',
        'source_entity': 'pavel', 'target_entity': 'teacher', 'assertion': 'affirmed', 'evidence_ids': ['ev1']}],
        'events': [{'local_id': 'purchase1', 'type': 'Acquisition', 'assertion': 'attributed',
            'acquirer': 'guild', 'former_owner': 'anezka', 'transferred_object': 'garden',
            'time': None, 'evidence_ids': ['ev2']}], 'evidence': []})
    output = execute_component('events', {'source': SOURCE, 'text': text, 'document': doc.model_dump()}, runner)
    assert 'candidates' not in runner.schema['properties']
    extracted = Document.model_validate(output['document'])
    review = DocumentReview.model_validate({
        'entities': [{'local_id': e.local_id, 'decision': 'supported', 'reason': 'Ruční syntetická anotace.'}
                     for e in doc.entities],
        'events': [{'local_id': 'purchase1', 'decision': 'supported', 'reason': 'Věrně připsané tvrzení.',
                    'roles_supported': True, 'time_supported': True, 'modality_preserved': True}],
        'relations': [{'local_id': 'rel_new_1', 'decision': 'supported', 'reason': 'Výslovně uvedené povolání.',
                       'relation_supported': True, 'time_supported': True, 'modality_preserved': True}]})
    reviewed, _ = apply_review(extracted, review, 'model_review')
    assert reviewed.relations[0].status == 'accepted'
    assert reviewed.events[0].assertion == 'attributed'
    assert reviewed.events[0].status == 'requires_review'
    assert reviewed.events[0].time is None
    assert reviewed.events[0].evidence_ids == ['ev2']
    assert reviewed.candidates == []


def test_reprocessing_archived_document_does_not_remove_legacy_candidates(raw_dataset):
    raw = copy.deepcopy(next(doc for doc in raw_dataset['documents'] if doc.get('candidates')))
    doc = Document.model_validate(raw)
    legacy = [item.model_dump() for item in doc.candidates]
    text = '\n'.join(quote.text for quote in doc.evidence)
    result = EventExtraction.model_validate({'events': [], 'relations': [], 'evidence': []})
    processed = event_document(doc, result, text)
    assert [item.model_dump() for item in processed.candidates] == legacy
    assert 'candidates' not in event_schema(doc, text)['properties']
