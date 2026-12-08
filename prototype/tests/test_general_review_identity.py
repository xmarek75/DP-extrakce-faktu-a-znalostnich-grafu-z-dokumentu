"""Obecná kontrola faktů a identit; modelové odpovědi jsou ruční testovací anotace."""

import copy
import json
from pathlib import Path

import pytest

from kg_pipeline.entity_types import ENTITY_TYPES
from kg_pipeline.extraction.components import execute_component
from kg_pipeline.extraction.config import load_config
from kg_pipeline.extraction.identity import identity_request, merge_identity_links, validate_identity
from kg_pipeline.extraction.models import DocumentReview, IdentityResolution
from kg_pipeline.extraction.pipeline import apply_review, check_review, review_context, review_schema
from kg_pipeline.extraction.runner import StageRunner
from kg_pipeline.ingestion import load_dataset
from kg_pipeline.schema import Dataset, Document, IdentityLink, SCHEMA_VERSION, REGISTRY_VERSION
from test_confidence import review_for
from test_pipeline import FakeBackend, pipeline_config


@pytest.fixture
def general():
    return load_dataset(Path(__file__).resolve().parents[1] / 'examples/general_facts/reference.json')


def identity_dataset(kind='Person'):
    docs=[]
    for name in ('left', 'right'):
        text=f'FIKTIVNÍ TEST: Referent v záznamu {name} je výslovně označen jako X.'
        docs.append({'id':name, 'source_file':name+'.txt', 'synthetic':True,
            'entities':[{'local_id':'ent1','type':kind,'label':'X','status':'accepted','evidence_ids':['ev1']}],
            'events':[], 'evidence':[{'local_id':'ev1','text':text}, {'local_id':'noise','text':'Nesouvisející technická poznámka.'}]})
    return Dataset.model_validate({'schema_version':SCHEMA_VERSION, 'registry_version':REGISTRY_VERSION,
        'dataset_id':'synthetic-identities', 'dataset_version':'1', 'documents':docs})


def proposal():
    return IdentityResolution.model_validate({'proposals':[{'local_id':'same1', 'left':{'document_id':'left','entity_id':'ent1'},
        'right':{'document_id':'right','entity_id':'ent1'}, 'reason':'Ručně zadaný syntetický kandidát; neověřuje přesnost modelu.',
        'evidence':[{'document_id':doc,'evidence_id':'ev1'} for doc in ('left','right')],
        'confidence_percent':100, 'identity_basis':'context_only'}]})


@pytest.mark.parametrize('kind', ENTITY_TYPES)
def test_identity_contract_works_for_every_registered_category(kind):
    dataset=identity_dataset(kind)
    links=validate_identity(proposal(),dataset)
    assert len(links)==1 and links[0].status=='requires_review'
    context,schema,_=identity_request(dataset,{d.id:d.evidence[0].text for d in dataset.documents})
    assert all(d['entities'][0]['type']==kind for d in context['documents'])
    assert all(d['entities'][0]['supporting_evidence_ids']==['ev1'] for d in context['documents'])
    assert schema['$defs']['EntityRef']['anyOf']


@pytest.mark.parametrize('status', ['rejected','unsupported_type'])
def test_rejected_entities_are_not_offered_or_accepted(status):
    dataset=identity_dataset()
    dataset.documents[0].entities[0].status=status
    context,schema,_=identity_request(dataset,{d.id:d.evidence[0].text for d in dataset.documents})
    assert context['documents'][0]['entities']==[]
    assert schema['properties']['proposals']['maxItems']==0
    with pytest.raises(ValueError,match='nezpůsobilá'):
        validate_identity(proposal(),dataset)


def test_two_source_citations_are_not_enough_when_they_do_not_support_the_endpoints():
    dataset=identity_dataset()
    value=proposal()
    value.proposals[0].evidence[0].evidence_id='noise'
    with pytest.raises(ValueError,match='konkrétní konec'):
        validate_identity(value,dataset)


def test_identity_can_cite_accepted_fact_but_not_unaccepted_fact_instead_of_entity_mention():
    dataset=identity_dataset('Organization')
    doc=dataset.documents[0]
    raw=doc.model_dump()
    raw['entities'].append({'local_id':'p1','type':'Person','label':'P','status':'accepted','evidence_ids':['noise']})
    raw['relations']=[{'local_id':'member','relation_type':'HAS_MEMBER','source_entity':'ent1','target_entity':'p1',
                      'assertion':'affirmed','status':'accepted','evidence_ids':['noise']}]
    dataset.documents[0]=Document.model_validate(raw)
    value=proposal()
    value.proposals[0].evidence[0].evidence_id='noise'
    assert validate_identity(value,dataset)
    context,_,_=identity_request(dataset,{d.id:d.evidence[0].text for d in dataset.documents})
    assert context['documents'][0]['facts']['relations'][0]['relation_type']=='HAS_MEMBER'
    dataset.documents[0].relations[0].status='requires_review'
    with pytest.raises(ValueError,match='konkrétní konec'):
        validate_identity(value,dataset)


def test_identity_receives_generic_role_and_relation_context_without_scores(general):
    context,_,_=identity_request(general.dataset,general.texts)
    biography=next(d for d in context['documents'] if d['source_file'].endswith('biography.txt'))
    assert biography['facts']['events'][0]['event_type']=='Birth'
    assert biography['facts']['events'][0]['participants'][0]['role']=='person'
    assert biography['facts']['relations'][0]['relation_type']=='HAS_PARENT'
    assert {e['name'] for e in context['registry']['event_types']}=={'Birth','Joining','Creation','Production','Move'}
    assert not any('confidence_percent' in record or 'status' in record for field in biography['facts'].values() for record in field)
    last=next(d for d in context['documents'] if d['source_file'].endswith('relations.txt'))
    assert last['facts']['events']==[]  # Neschválený typ není oporou identity.


@pytest.mark.parametrize('status',['accepted','rejected','requires_review'])
def test_repeat_identity_preserves_existing_decisions_and_empty_results(status, tmp_path, pipeline_config):
    dataset=identity_dataset()
    old=IdentityLink.model_validate({**proposal().proposals[0].model_dump(),'status':status,
                                   'reviewed_by':'synthetic-reviewer' if status=='accepted' else None})
    dataset.identity_links=[old]
    assert merge_identity_links(dataset,[])==[old]
    changed=old.model_copy(update={'status':'requires_review','reviewed_by':None})
    assert merge_identity_links(dataset,[changed])==[old]
    texts={d.id:d.evidence[0].text+'\nNesouvisející technická poznámka.' for d in dataset.documents}
    class Backend:
        def chat(self,payload):
            return {'done':True,'message':{'content':'{"proposals":[]}'}}
    runner=StageRunner(Backend(),load_config(pipeline_config),tmp_path)
    result=execute_component('identity',{'dataset':dataset.model_dump(),'texts':texts},runner)
    assert Dataset.model_validate(result['dataset']).identity_links==[old]
    request=json.loads((tmp_path/'stages/collection/identity/attempt-1.request.json').read_text())
    previous=json.loads(request['messages'][1]['content'])['existing_identity_links']
    assert previous[0]['status']==status and previous[0]['left']['document_id'].startswith('source_')


def test_new_pair_cannot_reuse_an_old_link_id():
    dataset=identity_dataset()
    old=IdentityLink.model_validate({**proposal().proposals[0].model_dump(),'status':'requires_review'})
    dataset.identity_links=[old]
    third=dataset.documents[1].model_copy(update={'id':'third','source_file':'third.txt'})
    dataset.documents.append(third)
    new=old.model_copy(update={'right':old.right.model_copy(update={'document_id':'third'})})
    with pytest.raises(ValueError,match='jiné dvojici'):
        merge_identity_links(dataset,[new])


@pytest.mark.parametrize('doc_index,event_index,wrong_person',[(0,0,'p2'),(0,1,'p2'),(1,0,'p2'),(1,2,'p1')])
def test_wrong_roles_in_generic_events_stay_pending_even_with_confidence_100(general,doc_index,event_index,wrong_person):
    raw=general.dataset.documents[doc_index].model_dump()
    event=raw['events'][event_index]
    event['participants'][0]['entity_id']=wrong_person
    event['status']='requires_review'
    doc=Document.model_validate(raw)
    review=review_for(doc,100)
    review.events[event_index].roles_supported=False
    result,audit=apply_review(doc,review,'confidence_threshold')
    assert result.events[event_index].status=='requires_review'
    assert 'review_checks_failed' in audit['events'][event_index]['gates']


@pytest.mark.parametrize('doc_index,relation_index',[(0,0),(0,1),(1,0),(2,0)])
@pytest.mark.parametrize('field',['relation_supported','time_supported','modality_preserved'])
def test_each_relation_check_blocks_acceptance_for_varied_facts(general,doc_index,relation_index,field):
    doc=general.dataset.documents[doc_index]
    review=review_for(doc,100)
    setattr(review.relations[relation_index],field,False)
    result,audit=apply_review(doc,review,'confidence_threshold')
    assert result.relations[relation_index].status=='requires_review'
    assert 'review_checks_failed' in audit['relations'][relation_index]['gates']


def test_legacy_relation_review_is_readable_but_not_automatically_reused(general):
    doc=general.dataset.documents[0]
    value=review_for(doc).model_dump()
    for decision in value['relations']:
        for field in ('relation_supported','time_supported','modality_preserved'):
            decision.pop(field)
    review=DocumentReview.model_validate(value)
    with pytest.raises(ValueError,match='explicitní'):
        check_review(review,doc,require_explicit_checks=True)
    result,audit=apply_review(doc,review,'model_review')
    assert result.relations[0].status=='requires_review'
    assert 'review_checks_missing' in audit['relations'][0]['gates']
    properties=review_schema(doc)['$defs']['RelationReview']['properties']
    assert properties['time_supported']=={'type':'boolean'}


def test_review_context_only_supplies_used_event_types_and_custom_definitions(general):
    doc=general.dataset.documents[0]
    value=review_context(doc,general.texts[doc.id])
    assert {entry['name'] for entry in value['registry']['event_types']}=={'Birth','Joining'}
    assert len(value['extraction']['relations'])==2
    assert all('status' not in e and 'confidence_percent' not in e for e in value['extraction']['events'])


@pytest.mark.parametrize('expression,source,approximate,expected',[
    ('Roku 1865','Roku 1865 Marie napsala kroniku. Kolem roku 1865 Petr vyrobil vázu.',False,'accepted'),
    ('In 1865','In 1865 Marie wrote a book. Around 1865 Petr made a vase.',False,'accepted'),
    ('1865','Around 1865 Marie wrote a book.',False,'requires_review'),
    ('around 1865','Marie wrote a book around 1865.',False,'requires_review'),
    ('1865','Um 1865 schrieb Marie ein Buch.',False,'requires_review'),
    ('1865','Around 1865 Marie wrote a book.',True,'accepted'),
])
def test_date_guard_is_local_to_the_expression(general,expression,source,approximate,expected):
    raw=general.dataset.documents[1].model_dump()
    raw['events']=raw['events'][:1]
    raw['events'][0]['time'].update(original_text=expression,approximate=approximate)
    raw['evidence'][0]['text']=source
    doc=Document.model_validate(raw)
    result,_=apply_review(doc,review_for(doc,100),'confidence_threshold')
    assert result.events[0].status==expected


def test_component_retries_incomplete_relation_checks_instead_of_accepting(general,pipeline_config,tmp_path):
    doc=general.dataset.documents[0]
    review=review_for(doc,100).model_dump()
    requests=[]
    class Backend:
        def chat(self,payload):
            requests.append(payload)
            result=copy.deepcopy(review)
            if len(requests)==1:
                for field in ('relation_supported','time_supported','modality_preserved'):
                    result['relations'][0].pop(field)
            return {'done':True,'message':{'content':json.dumps(result)}}
    runner=StageRunner(Backend(),load_config(pipeline_config),tmp_path)
    data={'source':{'id':doc.id,'source_file':doc.source_file,'synthetic':True},
          'text':general.texts[doc.id],'document':doc.model_dump()}
    result=execute_component('review',data,runner)
    assert len(requests)==2
    assert 'explicitní' in requests[1]['messages'][-1]['content']
    assert result['document']['relations'][0]['status']=='accepted'


def test_isolated_identity_preserves_legacy_custom_registry_profile(loaded,pipeline_config,tmp_path):
    from kg_pipeline.schema import ApprovedRelation
    raw=loaded.dataset.model_dump()
    raw['schema_version']='1.2.0'
    definition=ApprovedRelation(name='FRIEND_OF',uri='urn:dp:legacyFriend',definition='Starší explicitně schválené přátelství.',
        source_types=['Person'],target_types=['Person'],registry_version='legacy',approved_on='2026-11-18',reviewer='test',
        standard_check='Starší aplikační profil.',custom_reason='Test kompatibility.',compatibility='1.2.0',crm_version='7.1.3')
    raw['custom_registry']=[definition.model_dump()]
    raw['documents'][0]['relations']=[{'local_id':'r1','relation_type':'FRIEND_OF','source_entity':'p1','target_entity':'p2',
                                      'assertion':'affirmed','status':'accepted','evidence_ids':['ev1']}]
    dataset=Dataset.model_validate(raw)
    context,_,_=identity_request(dataset,loaded.texts)
    assert not any(e['name']=='FRIEND_OF' for e in context['registry']['relationships'])
    assert context['registry']['custom_relationships'][0]['definition']==definition.definition
    class Backend:
        def chat(self,payload):
            return {'done':True,'message':{'content':'{"proposals":[]}'}}
    result=execute_component('identity',{'dataset':dataset.model_dump(),'texts':loaded.texts},
                             StageRunner(Backend(),load_config(pipeline_config),tmp_path))
    output=Dataset.model_validate(result['dataset'])
    assert output.custom_registry==dataset.custom_registry and output.identity_links==dataset.identity_links
    assert output.schema_version=='1.7.0' and output.registry_version=='1.2.0'
