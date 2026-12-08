"""Schválené extrakční kategorie a jejich lokální dědičnost (nikoli OWL inference)."""

from types import MappingProxyType
from typing import Literal, get_args

RegisteredEntityType = Literal[
    "Person", "PhysicalThing", "Place", "Group", "Organization", "Family",
    "Building", "LandParcel", "HumanMadeObject", "Collection", "Manuscript",
    "InformationObject", "LegalDocument", "Occupation", "Type", "Material",
    "Language", "Currency", "MeasurementUnit", "Identifier",
]
EntityType = Literal[RegisteredEntityType, "Other"]
ENTITY_TYPES: tuple[str, ...] = get_args(RegisteredEntityType)
EXTRACTION_ENTITY_TYPES: tuple[str, ...] = get_args(EntityType)
LEGACY_ENTITY_TYPES = frozenset({"Person", "PhysicalThing", "Place"})
ENTITY_PARENTS = MappingProxyType({
    "Organization": "Group", "Family": "Group",
    "Building": "PhysicalThing", "LandParcel": "PhysicalThing",
    "HumanMadeObject": "PhysicalThing", "Collection": "PhysicalThing",
    "Manuscript": "HumanMadeObject", "LegalDocument": "InformationObject",
    "Occupation": "Type", "Material": "Type", "Language": "Type",
    "Currency": "MeasurementUnit", "MeasurementUnit": "Type",
})


def entity_ancestors(entity_type: str) -> tuple[str, ...]:
    parents = []
    while entity_type in ENTITY_PARENTS:
        entity_type = ENTITY_PARENTS[entity_type]
        parents.append(entity_type)
    return tuple(parents)


def entity_type_matches(entity_type: str, allowed_types: list[str] | tuple[str, ...]) -> bool:
    return entity_type in allowed_types or any(parent in allowed_types for parent in entity_ancestors(entity_type))


ACTOR_TYPES = tuple(t for t in ENTITY_TYPES if t == "Person" or t == "Group" or "Group" in entity_ancestors(t))
PHYSICAL_TYPES = tuple(t for t in ENTITY_TYPES if t == "PhysicalThing" or "PhysicalThing" in entity_ancestors(t))
