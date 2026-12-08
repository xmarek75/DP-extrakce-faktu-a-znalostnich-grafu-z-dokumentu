"""Schválené aplikační vzory událostí; role nejsou dynamické typy Neo4j hran."""

from dataclasses import asdict, dataclass
from types import MappingProxyType

from kg_pipeline.entity_types import ACTOR_TYPES, ENTITY_TYPES, PHYSICAL_TYPES


@dataclass(frozen=True)
class EventDefinition:
    name: str
    definition: str
    roles: dict[str, tuple[str, ...]]
    required_roles: tuple[str, ...] = ()
    crm_identifier: str | None = None
    origin: str = 'cidoc'

    @property
    def uri(self) -> str:
        return ('http://www.cidoc-crm.org/cidoc-crm/' + self.crm_identifier
                if self.crm_identifier else 'urn:dp:event:' + self.name)

    def as_dict(self) -> dict:
        return {**asdict(self), 'uri': self.uri, 'status': 'approved',
                'crm_version': '7.1.3' if self.crm_identifier else None,
                'registry_version': '1.3.0', 'schema_version': '1.8.0',
                'approved_on': '2026-12-08', 'compatibility': 'Obecné události od schématu 1.8.0.',
                'source': 'https://cidoc-crm.org/html/cidoc_crm_v7.1.3.html' if self.crm_identifier else 'docs/general_facts.md',
                'custom_reason': None if self.crm_identifier else 'Vlastní aplikační vzor činnosti s konkrétními rolemi; nejde o novou třídu CIDOC CRM.'}


EVENT_TYPES = MappingProxyType({entry.name: entry for entry in (
    EventDefinition('Activity', 'Doložená činnost; použij užší schválený typ, pokud odpovídá.',
        {'agent': ACTOR_TYPES, 'participant': ACTOR_TYPES, 'object': PHYSICAL_TYPES,
         'subject': ENTITY_TYPES, 'place': ('Place',)}, crm_identifier='E7_Activity'),
    EventDefinition('Birth', 'Narození osoby; rodiče uváděj pouze při doložení jejich rolí.',
        {'person': ('Person',), 'mother': ('Person',), 'father': ('Person',), 'place': ('Place',)},
        ('person',), 'E67_Birth'),
    EventDefinition('Death', 'Úmrtí osoby.', {'person': ('Person',), 'place': ('Place',)}, ('person',), 'E69_Death'),
    EventDefinition('Production', 'Vznik fyzického vyrobeného předmětu.',
        {'creator': ACTOR_TYPES, 'product': PHYSICAL_TYPES, 'material': ('Material',), 'place': ('Place',)},
        ('product',), 'E12_Production'),
    EventDefinition('Creation', 'Vznik nehmotného obsahu či díla, nikoli jeho fyzického exempláře.',
        {'creator': ACTOR_TYPES, 'work': ('InformationObject',), 'place': ('Place',)}, ('work',), 'E65_Creation'),
    EventDefinition('Move', 'Přemístění fyzického předmětu; samo nedokládá změnu vlastnictví.',
        {'object': PHYSICAL_TYPES, 'agent': ACTOR_TYPES, 'origin': ('Place',), 'destination': ('Place',)},
        ('object',), 'E9_Move'),
    EventDefinition('TransferOfCustody', 'Předání fyzické věci do péče či držby; samo nedokládá změnu vlastnictví.',
        {'object': PHYSICAL_TYPES, 'giver': ACTOR_TYPES, 'recipient': ACTOR_TYPES, 'place': ('Place',)},
        ('object',), 'E10_Transfer_of_Custody'),
    EventDefinition('Joining', 'Vstup aktéra do skupiny.',
        {'member': ACTOR_TYPES, 'group': ('Group',), 'place': ('Place',)}, ('member', 'group'), 'E85_Joining'),
    EventDefinition('Leaving', 'Odchod aktéra ze skupiny.',
        {'member': ACTOR_TYPES, 'group': ('Group',), 'place': ('Place',)}, ('member', 'group'), 'E86_Leaving'),
    EventDefinition('Meeting', 'Výslovně doložené setkání; společná zmínka účastníků nestačí.',
        {'participant': ACTOR_TYPES, 'place': ('Place',)}, ('participant',), origin='custom'),
    EventDefinition('Marriage', 'Uzavření manželství, nikoli pouhá společná zmínka dvou osob.',
        {'spouse': ('Person',), 'witness': ACTOR_TYPES, 'place': ('Place',)}, ('spouse',), origin='custom'),
    EventDefinition('Employment', 'Doložené pracovní působení s výslovnými rolemi zaměstnance a zaměstnavatele.',
        {'employee': ('Person',), 'employer': ACTOR_TYPES, 'occupation': ('Occupation',), 'place': ('Place',)},
        ('employee', 'employer'), origin='custom'),
)})
