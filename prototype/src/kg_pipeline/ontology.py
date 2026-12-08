"""Malý ručně schválený registr, nikoli implementace celé CIDOC CRM."""

from dataclasses import asdict, dataclass
from types import MappingProxyType

from kg_pipeline.schema import REGISTRY_VERSION
from kg_pipeline.entity_types import ACTOR_TYPES, ENTITY_TYPES, EXTRACTION_ENTITY_TYPES, PHYSICAL_TYPES, entity_ancestors, entity_type_matches
from kg_pipeline.event_types import EVENT_TYPES

CRM_VERSION = "7.1.3"
CRM_BASE = "http://www.cidoc-crm.org/cidoc-crm/"

# Hrany popisující role události jsou kontextem, nikoli výstupem relations.
EVENT_ROLE_RELATIONS = frozenset({
    "TRANSFERRED_TITLE_TO", "TRANSFERRED_TITLE_FROM", "TRANSFERRED_TITLE_OF", "HAS_TIME_SPAN",
    "HAS_PARTICIPANT",
})


@dataclass(frozen=True)
class TypeDefinition:
    name: str
    definition: str
    origin: str
    uri: str
    crm_identifier: str | None = None
    crm_version: str | None = None
    source_types: tuple[str, ...] = ()
    target_types: tuple[str, ...] = ()
    official_domain: str | None = None
    official_range: str | None = None
    direction: str = "source_to_target"
    symmetric: bool = False
    inverse: str | None = None
    synonyms: tuple[str, ...] = ()
    status: str = "approved"
    schema_version: str = REGISTRY_VERSION
    approved_on: str = "2026-11-18"
    compatibility: str = "Počáteční schéma 1.0.0; bez migrace starších dat."
    source: str = "knowledge_graph_prototype_design.md; AGENTS.md"
    custom_reason: str | None = None
    parent_types: tuple[str, ...] = ()
    crm_superclass: str | None = None


def crm(name: str, identifier: str, definition: str, **kwargs: object) -> TypeDefinition:
    return TypeDefinition(name, definition, "cidoc", CRM_BASE + identifier,
                          crm_identifier=identifier, crm_version=CRM_VERSION, **kwargs)


def custom(name: str, definition: str, **kwargs: object) -> TypeDefinition:
    return TypeDefinition(name, definition, "custom", "urn:dp:" + name,
                          custom_reason=kwargs.pop("custom_reason", definition), **kwargs)


def entity_crm(name: str, identifier: str, definition: str) -> TypeDefinition:
    return crm(name, identifier, definition, parent_types=entity_ancestors(name),
               approved_on="2026-12-08", compatibility="Od schématu 1.5.0 a registru 1.2.0.",
               source="https://cidoc-crm.org/html/cidoc_crm_version_7.1.3_documentation_text.html")


def entity_custom(name: str, superclass: str, definition: str) -> TypeDefinition:
    return custom(name, definition, parent_types=entity_ancestors(name), crm_superclass=superclass,
                  custom_reason=f"Užší doménová kategorie než {superclass}; standardní nadtřída se zachovává, nejde o tvrzení, že v CIDOC chybí širší reprezentace.",
                  crm_version=CRM_VERSION, approved_on="2026-12-08",
                  compatibility="Od schématu 1.5.0 a registru 1.2.0.",
                  source="docs/entity_types.md; CIDOC CRM 7.1.3")


def fact_crm(name: str, identifier: str, definition: str, **kwargs: object) -> TypeDefinition:
    return crm(name, identifier, definition, approved_on="2026-12-08",
               compatibility="Od schématu 1.8.0 a registru 1.3.0.",
               source="https://cidoc-crm.org/html/cidoc_crm_v7.1.3.html", **kwargs)


def fact_custom(name: str, definition: str, **kwargs: object) -> TypeDefinition:
    return custom(name, definition, approved_on="2026-12-08",
                  compatibility="Od schématu 1.8.0 a registru 1.3.0.",
                  source="docs/general_facts.md", **kwargs)


NODE_TYPES = MappingProxyType({entry.name: entry for entry in (
    crm("Person", "E21_Person", "Zmínka osoby; identita napříč dokumenty není automaticky sjednocena."),
    crm("PhysicalThing", "E18_Physical_Thing", "Fyzická věc uvedená ve zdroji."),
    crm("Place", "E53_Place", "Místo uvedené ve zdroji; bez automatického přiřazení souřadnic či identity podle názvu.",
        approved_on="2026-11-20", compatibility="Od schématu 1.3.0 a registru 1.1.0."),
    entity_crm("Group", "E74_Group", "Konkrétní skupina lidí jednající jako celek; nikoli pouhý výčet osob nebo obecná kategorie obyvatel."),
    entity_custom("Organization", "E74_Group", "Konkrétní organizace či instituce: městská rada, cech, klášterní komunita nebo úřad jako kolektivní aktér. Budova není organizace."),
    entity_custom("Family", "E74_Group", "Výslovně uvedená rodina, rod nebo dynastie jako skupina. Příjmení jednotlivce samo rodinu nedokládá."),
    entity_custom("Building", "E24_Physical_Human-Made_Thing", "Konkrétní stavba, například dům, kostel nebo mlýn jako budova; nikoli instituce v ní sídlící."),
    entity_custom("LandParcel", "E27_Site", "Konkrétní fyzický pozemek, pole, zahrada či les; nikoli abstraktní vlastnické právo nebo jen geografická poloha."),
    entity_crm("HumanMadeObject", "E22_Human-Made_Object", "Konkrétní člověkem vyrobený fyzický předmět, například truhla, pečeť, mince nebo nástroj. Měna není jednotlivá mince."),
    entity_crm("Collection", "E78_Curated_Holding", "Konkrétní spravovaná sbírka fyzických předmětů nebo archivní fond; nikoli libovolná množina věcí."),
    entity_custom("Manuscript", "E22_Human-Made_Object", "Konkrétní fyzický rukopis, kodex nebo exemplář listiny. Nehmotný obsah listiny patří do InformationObject či LegalDocument."),
    entity_crm("InformationObject", "E73_Information_Object", "Identifikovatelný nehmotný obsah či dílo: text, mapa, obrazový obsah nebo záznam. Odlišuj jej od fyzického nosiče i aplikačního Document."),
    entity_custom("LegalDocument", "E31_Document", "Identifikovatelný obsah právního dokumentu: smlouvy, závěti, privilegia či nařízení. Nejde o fyzický pergamen ani o technický záznam zdrojového dokumentu."),
    entity_custom("Occupation", "E55_Type", "Výslovně uvedené povolání či úřad jako pojem, například kovář nebo purkmistr. Neodvozuj povolání z příjmení Kovář ani dobu výkonu funkce."),
    entity_crm("Type", "E55_Type", "Výslovně tematizovaný klasifikační pojem, například právní postavení nebo druh předmětu. Nevytvářej pojem pro každé běžné podstatné jméno; upřednostni dostupný užší typ."),
    entity_crm("Material", "E57_Material", "Výslovně zmíněný materiál jako pojem, například stříbro, dřevo nebo pergamen; nikoli jednotlivý předmět z něj."),
    entity_crm("Language", "E56_Language", "Výslovně uvedený přirozený jazyk jako pojem. Jazyk dokumentu neodhaduj pouze podle jeho textu."),
    entity_crm("Currency", "E98_Currency", "Výslovně uvedená měna peněžního systému; nikoli číselná částka, konkrétní mince ani pouhý nominál mince. Měnu neodvozuj z názvu mince."),
    entity_crm("MeasurementUnit", "E58_Measurement_Unit", "Výslovně uvedená měrná jednotka, například loket, lán nebo libra. Pro doloženou měnu použij užší Currency, je-li aktivní. Neodvozuj moderní převodní koeficient."),
    entity_crm("Identifier", "E42_Identifier", "Výslovný identifikátor objektu, například signatura nebo inventární číslo. Nevytvářej identifikátor z běžného jména, data či čísla částky."),
    crm("Acquisition", "E8_Acquisition", "Dokumentem tvrzený převod vlastnického práva."),
    fact_custom("Event", "Dokumentem tvrzená událost s typem, rolemi účastníků a důkazy.", crm_superclass="E5_Event", crm_version=CRM_VERSION),
    fact_custom("RelationAssertion", "Časově vymezené tvrzení vztahu mezi dvěma entitami; oddělené od jiných tvrzení."),
    crm("TimeSpan", "E52_Time-Span", "Časové vymezení včetně původní formulace a nejistoty."),
    custom("Document", "Aplikační záznam dokumentu s původním textem a kontrolním součtem."),
    custom("Evidence", "Doslovná pasáž dokumentu s ověřenými textovými offsety."),
    custom("KGImport", "Technická metadata neměnného importu a kontrolní součet vstupu."),
)})

RELATION_TYPES = MappingProxyType({entry.name: entry for entry in (
    crm("TRANSFERRED_TITLE_TO", "P22_transferred_title_to", "Událost → nabyvatel práva.",
        source_types=("Acquisition",), target_types=ACTOR_TYPES,
        official_domain="E8_Acquisition", official_range="E39_Actor",
        inverse="P22i_acquired_title_through"),
    crm("TRANSFERRED_TITLE_FROM", "P23_transferred_title_from", "Událost → převodce práva.",
        source_types=("Acquisition",), target_types=ACTOR_TYPES,
        official_domain="E8_Acquisition", official_range="E39_Actor",
        inverse="P23i_surrendered_title_through"),
    crm("TRANSFERRED_TITLE_OF", "P24_transferred_title_of", "Událost → převáděná fyzická věc.",
        source_types=("Acquisition",), target_types=PHYSICAL_TYPES,
        official_domain="E8_Acquisition", official_range="E18_Physical_Thing",
        inverse="P24i_changed_ownership_through"),
    crm("HAS_TIME_SPAN", "P4_has_time-span", "Událost → časové vymezení.",
        source_types=("Acquisition", "Event"), target_types=("TimeSpan",),
        official_domain="E2_Temporal_Entity", official_range="E52_Time-Span",
        inverse="P4i_is_time-span_of"),
    crm("HAS_FORMER_OR_CURRENT_LOCATION", "P53_has_former_or_current_location",
        "Fyzická věc → doložená dřívější nebo současná poloha; bez tvrzení o dnešní poloze a přesné době umístění.",
        source_types=PHYSICAL_TYPES, target_types=("Place",),
        official_domain="E18_Physical_Thing", official_range="E53_Place",
        inverse="P53i_is_former_or_current_location_of", approved_on="2026-11-20",
        compatibility="Od schématu 1.3.0 a registru 1.1.0.",
        source="https://cidoc-crm.org/html/cidoc_crm_v7.1.3.html"),
    fact_crm("HAS_TYPE", "P2_has_type", "Entita → výslovně doložený klasifikační pojem.", source_types=ENTITY_TYPES, target_types=("Type",)),
    fact_crm("HAS_IDENTIFIER", "P1_is_identified_by", "Entita → doložený identifikátor; číslo musí skutečně identifikovat tuto entitu.", source_types=ENTITY_TYPES, target_types=("Identifier",)),
    fact_crm("CONSISTS_OF_MATERIAL", "P45_consists_of", "Fyzická věc → výslovně doložený materiál.", source_types=PHYSICAL_TYPES, target_types=("Material",)),
    fact_crm("HAS_PART", "P46_is_composed_of", "Fyzický celek → fyzická součást; společný soupis nestačí.", source_types=PHYSICAL_TYPES, target_types=PHYSICAL_TYPES),
    fact_crm("CARRIES", "P128_carries", "Fyzický nosič → nesený informační obsah.", source_types=PHYSICAL_TYPES, target_types=("InformationObject",)),
    fact_crm("DOCUMENTS", "P70_documents", "Právní dokument jako obsah → dokumentovaný referent.", source_types=("LegalDocument",), target_types=ENTITY_TYPES),
    fact_crm("REFERS_TO", "P67_refers_to", "Informační obsah → referent, na který obsah výslovně odkazuje.", source_types=("InformationObject",), target_types=ENTITY_TYPES),
    fact_crm("HAS_FORMER_OR_CURRENT_OWNER", "P51_has_former_or_current_owner", "Fyzická věc → doložený někdejší či současný vlastník; neurčuje dnešního vlastníka.", source_types=PHYSICAL_TYPES, target_types=ACTOR_TYPES),
    fact_crm("HAS_FORMER_OR_CURRENT_KEEPER", "P49_has_former_or_current_keeper", "Fyzická věc → doložený držitel či správce; neprokazuje vlastnictví.", source_types=PHYSICAL_TYPES, target_types=ACTOR_TYPES),
    fact_crm("HAS_RESIDENCE", "P74_has_current_or_former_residence", "Aktér → doložené někdejší či současné sídlo nebo bydliště; původ osoby nestačí.", source_types=ACTOR_TYPES, target_types=("Place",)),
    fact_crm("HAS_MEMBER", "P107_has_current_or_former_member", "Skupina → doložený člen; společná zmínka nestačí.", source_types=("Group",), target_types=ACTOR_TYPES),
    fact_crm("HAS_PARENT", "P152_has_parent", "Osoba → výslovně doložený rodič; neodvozuj biologické rodičovství z pouhého příbuzenství.", source_types=("Person",), target_types=("Person",)),
    fact_custom("HAS_OCCUPATION", "Osoba → výslovně uvedené povolání; neodvozuj z příjmení.", source_types=("Person",), target_types=("Occupation",)),
    fact_custom("HAS_LANGUAGE", "Informační obsah → výslovně doložený jazyk; jazyk vstupu sám nestačí.", source_types=("InformationObject",), target_types=("Language",), custom_reason="Aplikační profil nad širší E73; nejde o přesný ekvivalent P72 s doménou E33."),
    fact_custom("SPOUSE_OF", "Výslovně doložené manželství osob; pro uzavření sňatku použij událost Marriage.", source_types=("Person",), target_types=("Person",), symmetric=True),
    fact_custom("FRIEND_OF", "Výslovně tvrzené přátelství; společná zmínka, obchod či svědectví nestačí.", source_types=("Person",), target_types=("Person",), symmetric=True),
    fact_custom("HAS_PARTICIPANT", "Událost → entita; vlastnost roles nese její konkrétní role podle registru událostí.", source_types=("Event",), target_types=ENTITY_TYPES),
    fact_custom("RELATION_SOURCE", "Tvrzení vztahu → zdrojová entita.", source_types=("RelationAssertion",), target_types=ENTITY_TYPES),
    fact_custom("RELATION_TARGET", "Tvrzení vztahu → cílová entita.", source_types=("RelationAssertion",), target_types=ENTITY_TYPES),
    fact_custom("HAS_VALID_TIME", "Tvrzení vztahu → časová platnost jeho obsahu; nejde o datum zpracování zdroje.", source_types=("RelationAssertion",), target_types=("TimeSpan",)),
    custom("SUPPORTED_BY", "Doložená informace → doslovný textový důkaz.",
           source_types=(*ENTITY_TYPES, "Acquisition", "Event", "RelationAssertion", "TimeSpan"), target_types=("Evidence",)),
    custom("FOUND_IN", "Textový důkaz → zdrojový dokument.",
           source_types=("Evidence",), target_types=("Document",)),
    custom("SAME_ENTITY_AS", "Ručně přijatá totožnost dvou lokálních entit; neslučuje jejich záznamy.",
           source_types=ENTITY_TYPES, target_types=ENTITY_TYPES,
           symmetric=True),
)})

ENTITY_RELATION_TYPES = frozenset({"HAS_FORMER_OR_CURRENT_LOCATION"})
FACT_RELATION_TYPES = ENTITY_RELATION_TYPES | frozenset({
    'HAS_TYPE', 'HAS_IDENTIFIER', 'CONSISTS_OF_MATERIAL', 'HAS_PART', 'CARRIES', 'DOCUMENTS',
    'REFERS_TO', 'HAS_FORMER_OR_CURRENT_OWNER', 'HAS_FORMER_OR_CURRENT_KEEPER', 'HAS_RESIDENCE',
    'HAS_MEMBER', 'HAS_PARENT', 'HAS_OCCUPATION', 'HAS_LANGUAGE', 'SPOUSE_OF', 'FRIEND_OF',
})


def registry_dict() -> dict:
    return {"registry_version": REGISTRY_VERSION, "crm_version": CRM_VERSION,
            "entity_types": list(ENTITY_TYPES),
            "extraction_entity_types": list(EXTRACTION_ENTITY_TYPES),
            "event_types": [entry.as_dict() for entry in EVENT_TYPES.values()],
            "fact_relation_types": sorted(FACT_RELATION_TYPES),
            "nodes": [asdict(entry) for entry in NODE_TYPES.values()],
            "relationships": [asdict(entry) for entry in RELATION_TYPES.values()]}


def compact_registry(entity_types: list[str] | None = None, *, include_events: bool = True,
                     relationship_names: set[str] | frozenset[str] | None = None,
                     custom_registry=(), event_type_names: set[str] | None = None) -> dict:
    """Jen významy potřebné pro konkrétní krok; technické hrany vytváří aplikace."""
    active = set(ENTITY_TYPES if entity_types is None else entity_types)
    node_names = active | ({"Acquisition", "Event", "TimeSpan"} if include_events else set())
    names = (ENTITY_RELATION_TYPES | (EVENT_ROLE_RELATIONS if include_events else frozenset())
             if relationship_names is None else relationship_names)
    node_keys = ("name", "definition", "crm_identifier", "origin", "parent_types", "crm_superclass")
    relation_keys = ("name", "definition", "source_types", "target_types", "origin", "direction", "symmetric", "inverse")
    custom_names = {entry.name for entry in custom_registry}

    def scoped_relation(entry) -> dict:
        value = {key: getattr(entry, key) for key in relation_keys}
        for field in ("source_types", "target_types"):
            value[field] = sorted(kind for kind in node_names if entity_type_matches(kind, value[field]))
        return value

    return {
        "registry_version": REGISTRY_VERSION, "crm_version": CRM_VERSION,
        "other_entities_enabled": "Other" in active,
        "event_types": [entry.as_dict() for entry in EVENT_TYPES.values()
                        if event_type_names is None or entry.name in event_type_names] if include_events else [],
        "nodes": [{key: getattr(entry, key) for key in node_keys}
                  for entry in NODE_TYPES.values() if entry.name in node_names],
        "relationships": [scoped_relation(entry) for entry in RELATION_TYPES.values() if entry.name in names and entry.name not in custom_names],
        "custom_relationships": [scoped_relation(entry) for entry in custom_registry if entry.name in names],
    }
