"""Konfigurovatelná text → entity → události → revize → návrhy identit → graf."""

import hashlib
import json
import platform
import re
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import threading
from uuid import uuid4

from pydantic import BaseModel

from kg_pipeline import __version__
from kg_pipeline.entity_types import ACTOR_TYPES, PHYSICAL_TYPES, entity_type_matches
from kg_pipeline.extraction import prompts
from kg_pipeline.extraction.config import PipelineConfig, load_config
from kg_pipeline.extraction.cancellation import CancellationToken, PipelineCancelled
from kg_pipeline.extraction.identity import identity_request, validate_model_identity
from kg_pipeline.extraction.models import (
    DocumentReview, EntityExtraction, EventExtraction, IdentityResolution,
    InputDocument, InputManifest,
)
from kg_pipeline.extraction.ollama import ModelBackend, OllamaClient
from kg_pipeline.extraction.providers import ProviderRouter
from kg_pipeline.extraction.runner import StageRunner, write_json
from kg_pipeline.extraction.telemetry import TaskEvents, atomic_json, now, usage_summary
from kg_pipeline.graph import build_plan
from kg_pipeline.ingestion import validate_dataset, verify_evidence
from kg_pipeline.ontology import ENTITY_RELATION_TYPES, FACT_RELATION_TYPES, EVENT_ROLE_RELATIONS, RELATION_TYPES, compact_registry, registry_dict
from kg_pipeline.event_types import EVENT_TYPES
from kg_pipeline.schema import (
    Acquisition, Dataset, Document, IdentityLink, REGISTRY_VERSION, RunProvenance, SCHEMA_VERSION, require_unique,
)

POLICY_VERSION = "confidence-review-v4"


def source_passages(text: str) -> list[str]:
    return list(dict.fromkeys(line.strip() for line in text.splitlines() if line.strip()))


def evidence_schema(response_model: type[BaseModel], text: str) -> dict:
    """Důkazy se vybírají z původních řádků; LLM je nemusí opisovat."""
    schema = response_model.model_json_schema()
    passages = source_passages(text)
    if passages:
        schema["$defs"]["Quote"]["properties"]["text"]["enum"] = passages
    else:
        schema["properties"]["evidence"]["maxItems"] = 0
    return schema


def check_evidence_choices(doc: Document, text: str) -> None:
    allowed = set(source_passages(text))
    for quote in doc.evidence:
        if quote.text not in allowed:
            raise ValueError(f"{doc.id}/{quote.local_id}: vyber celý povolený zdrojový úsek beze změn.")


def event_schema(doc: Document, text: str) -> dict:
    """Při generování nabízej jen existující ID a typově přípustné strany převodu."""
    schema = evidence_schema(EventExtraction, text)
    # Navazující krok nesmí přepsat vztahy vytvořené extrakcí entit.
    # Kladný prefix funguje i v generátorech, které neumějí regexové výjimky.
    prefix = 'rel_new_'
    while any(relation.local_id.startswith(prefix) for relation in doc.relations):
        prefix = 'new_' + prefix
    schema['$defs']['ExtractedRelation']['properties']['local_id']['pattern'] = '^' + prefix + r'[A-Za-z0-9_.-]+$'
    entity_ids = [e.local_id for e in doc.entities if e.type != 'Other']
    if entity_ids:
        schema['$defs']['EventParticipant']['properties']['entity_id']['enum'] = entity_ids
        for field in ('source_entity', 'target_entity'):
            schema['$defs']['ExtractedRelation']['properties'][field]['enum'] = entity_ids
    else:
        schema['properties']['events']['maxItems'] = 0
        schema['properties']['relations']['maxItems'] = 0
    actors = [e.local_id for e in doc.entities if entity_type_matches(e.type, ACTOR_TYPES)]
    physical = [e.local_id for e in doc.entities if entity_type_matches(e.type, PHYSICAL_TYPES)]
    acquisition = schema['$defs']['ExtractedAcquisition']['properties']
    for field in ('acquirer', 'former_owner'):
        if actors:
            acquisition[field]['anyOf'][0]['enum'] = actors
        else:
            acquisition[field] = {'type': 'null'}
    if actors and physical:
        acquisition['transferred_object']['enum'] = physical
    else:
        schema['properties']['events']['items']['anyOf'] = [
            item for item in schema['properties']['events']['items']['anyOf']
            if item.get('$ref') != '#/$defs/ExtractedAcquisition']
    return schema


def entity_document(source: InputDocument, result: EntityExtraction, text: str) -> Document:
    entities = []
    for entity in result.entities:
        value = entity.model_dump()
        value["label"] = " ".join(unicodedata.normalize("NFC", entity.label).split())
        entities.append(value)
    doc = Document.model_validate({**source.model_dump(), "entities": entities,
                                   "evidence": [e.model_dump() for e in result.evidence], "events": [],
                                   "relations": [r.model_dump() for r in result.relations]})
    if any(r.relation_type not in ENTITY_RELATION_TYPES for r in doc.relations):
        raise ValueError("Extrakce entit smí vytvořit pouze schválené vztahy mezi objektem a místem.")
    verify_evidence(doc, text)
    check_evidence_choices(doc, text)
    return doc


def event_document(doc: Document, result: EventExtraction, text: str, custom_registry=()) -> Document:
    evidence = {quote.local_id: quote.model_dump() for quote in doc.evidence}
    require_unique([quote.local_id for quote in result.evidence], "nové důkazy událostí")
    for quote in result.evidence:
        if quote.local_id in evidence and evidence[quote.local_id]["text"] != quote.text:
            raise ValueError("Model změnil obsah již existujícího důkazu.")
        if quote.local_id not in evidence:
            evidence[quote.local_id] = quote.model_dump()
    value = doc.model_dump()
    relations = {r.local_id: r.model_dump() for r in doc.relations}
    for relation in result.relations:
        if relation.local_id in relations and relations[relation.local_id] != relation.model_dump():
            raise ValueError(
                f'{doc.id}/{relation.local_id}: Model změnil již existující vztah; '
                'pro jiný vztah použij nové lokální ID podle schématu. '
                'existing_relations aplikace zachová; jejich opakovaný výstup vynech.'
            )
        relations[relation.local_id] = relation.model_dump()
    value.update(events=[e.model_dump() for e in result.events], evidence=list(evidence.values()),
                 relations=list(relations.values()))
    extracted = Document.model_validate(value)
    for event in extracted.events:
        if isinstance(event, Acquisition) and event.acquirer is not None and event.acquirer == event.former_owner:
            raise ValueError(
                f"{event.local_id}: acquirer a former_owner mají stejné ID {event.acquirer}. "
                "Znovu ověř role podle konkrétní věty: kdo majetek získává a kdo jej převádí. "
                "Použij správná dodaná ID; jiné účastníky nevymýšlej. Pokud text skutečně "
                "neumožňuje odlišit strany, nepoužívej stejné ID v obou rolích. "
                "Zachovej jen doložené role povolené schématem, jinak tento záznam vynech."
            )
    approved = {entry.name: entry for entry in custom_registry}
    entities = {e.local_id: e for e in extracted.entities}
    for relation in extracted.relations:
        definition = RELATION_TYPES.get(relation.relation_type) if relation.relation_type in FACT_RELATION_TYPES else approved.get(relation.relation_type)
        if definition is None:
            if relation.relation_type in RELATION_TYPES:
                raise ValueError(
                    f'{doc.id}/{relation.local_id}: Technické hrany nelze použít jako extrahované vztahy. '
                    f'{relation.relation_type} nepatří do relations ani jako návrh typu. '
                    'Účast události vyjádři v events s odpovídajícími rolemi, čas v time; '
                    'nadbytečný technický vztah vynech, doložené tvrzení zachovej správným výstupním tvarem.'
                )
            if relation.proposed_definition and relation.status != 'accepted':
                continue
            raise ValueError('Neznámý vztah potřebuje proposed_definition a musí zůstat kandidátem.')
        if (not entity_type_matches(entities[relation.source_entity].type, definition.source_types)
                or not entity_type_matches(entities[relation.target_entity].type, definition.target_types)):
            raise ValueError("Vztah neodpovídá schválenému vlastnímu registru.")
    verify_evidence(extracted, text)
    check_evidence_choices(extracted, text)
    return extracted


def check_review(review: DocumentReview, doc: Document, *, require_explicit_checks: bool = False) -> None:
    for name in ("entities", "events", "relations"):
        decisions = getattr(review, name)
        require_unique([item.local_id for item in decisions], f"revize {name}")
        if {item.local_id for item in decisions} != {item.local_id for item in getattr(doc, name)}:
            raise ValueError(f"Revize musí obsahovat právě všechny záznamy {name}.")
    if require_explicit_checks:
        for decision in review.relations:
            if any(getattr(decision, field) is None for field in
                   ('relation_supported', 'time_supported', 'modality_preserved')):
                raise ValueError(f'{decision.local_id}: revize vztahu potřebuje explicitní kontroly významu, času a modality.')


def explicitly_approximate(expression: str, quotes: list[str]) -> bool:
    """Konzervativní jazyková pojistka vztažená k výrazu; sémantiku ověřuje revize."""
    qualifier = r'\b(?:kolem|asi|přibližně|cca|around|about|approximately|roughly|circa|ca\.|etwa|gegen|um|vers|environ)\s+'
    if re.match(qualifier, expression, flags=re.IGNORECASE):
        return True
    # Doslovné výskyty, nikoli libovolná jiná přibližná datace stejného roku.
    contexts = []
    for quote in quotes:
        for match in re.finditer(re.escape(expression), quote):
            prefix = quote[max(0, match.start() - 50):match.start()]
            contexts.append(bool(re.search(qualifier + r'(?:(?:roku|roce|year|the year|Jahr)\s+)?$', prefix, flags=re.IGNORECASE)))
    return bool(contexts) and all(contexts)


def review_schema(doc: Document) -> dict:
    """Model dostane stejnou kardinalitu, jakou potom vyžaduje kontrola revize."""
    schema = DocumentReview.model_json_schema()
    definition = schema['$defs']['RelationReview']
    for field in ('relation_supported', 'time_supported', 'modality_preserved'):
        definition['properties'][field] = {'type': 'boolean'}
        definition['required'].append(field)
    for field, definition in (("entities", "ReviewDecision"), ("events", "EventReview"), ("relations", "RelationReview")):
        records = getattr(doc, field)
        schema["properties"][field].update(minItems=len(records), maxItems=len(records))
        if records:
            schema["$defs"][definition]["properties"]["local_id"]["enum"] = [record.local_id for record in records]
    return schema


def review_context(doc: Document, text: str, custom_registry=()) -> dict:
    """Revizní model posuzuje obsah, nikoli dosavadní aplikační stavy kandidátů."""
    value = {"id": doc.id, "evidence": [quote.model_dump() for quote in doc.evidence]}
    for name in ("entities", "events"):
        value[name] = [item.model_dump(exclude={"status", "confidence_percent"}) for item in getattr(doc, name)]
    if doc.relations:
        value["relations"] = [item.model_dump(exclude={"status", "confidence_percent"}) for item in doc.relations]
    names = {relation.relation_type for relation in doc.relations}
    if doc.events:
        names |= EVENT_ROLE_RELATIONS
    return {"text": text, "extraction": value,
            "registry": compact_registry([entity.type for entity in doc.entities],
                                         include_events=bool(doc.events), relationship_names=names,
                                         custom_registry=custom_registry,
                                         event_type_names={e.event_type for e in doc.events if e.type == 'Event'})}


def apply_review(doc: Document, review: DocumentReview, acceptance: str,
                 confidence_threshold_percent: int = 90, *, human_review: bool = False,
                 custom_registry=()) -> tuple[Document, dict]:
    check_review(review, doc)
    value = doc.model_dump()
    def confidence_gates(record, decision):
        if decision.confidence_percent is not None:
            record["confidence_percent"] = decision.confidence_percent
        elif not human_review:
            record.pop("confidence_percent", None)
        if acceptance == "manual":
            return ["manual_policy"]
        if acceptance == "confidence_threshold":
            if decision.confidence_percent is None:
                return ["confidence_missing"]
            if decision.confidence_percent < confidence_threshold_percent:
                return ["confidence_below_threshold"]
        return []

    entity_decisions = {decision.local_id: decision for decision in review.entities}
    applied = {"entities": [], "events": [], "acceptance": acceptance,
               "confidence_threshold_percent": confidence_threshold_percent if acceptance == "confidence_threshold" else None,
               "decision_source": "human" if human_review else "model_policy"}
    for entity in value["entities"]:
        decision = entity_decisions[entity["local_id"]]
        gates = confidence_gates(entity, decision)
        if decision.decision != "supported":
            gates.append("review_not_supported")
        if entity['type'] == 'Other':
            gates.append('entity_type_requires_approval')
        entity["status"] = ("rejected" if decision.decision == "rejected" else
                            "requires_review" if gates else "accepted")
        applied["entities"].append({**decision.model_dump(), "status": entity["status"], "gates": gates})
    accepted_entities = {entity["local_id"] for entity in value["entities"] if entity["status"] == "accepted"}
    reviews = {decision.local_id: decision for decision in review.events}
    evidence = {quote.local_id: quote.text for quote in doc.evidence}
    def time_gates(record):
        result = []
        if record.get("time") and record["time"]["year"] is not None:
            dating = record["time"]
            if not re.search(rf"(?<!\d){dating['year']}(?!\d)", dating["original_text"] or ""):
                result.append("normalized_year_not_explicit")
            quotes = [evidence[eid] for eid in record["evidence_ids"]]
            approximate = explicitly_approximate(dating['original_text'] or '', quotes)
            if approximate and not dating["approximate"]:
                result.append("approximate_date_lost")
        return result

    for event in value["events"]:
        decision = reviews[event["local_id"]]
        gates = confidence_gates(event, decision)
        if decision.decision != "supported":
            gates.append("review_not_supported")
        if not all((decision.roles_supported, decision.time_supported, decision.modality_preserved)):
            gates.append("review_checks_failed")
        if event["assertion"] != "affirmed":
            gates.append("non_affirmed_assertion")
        if event['type'] == 'Acquisition':
            if event["acquirer"] is not None and event["acquirer"] == event["former_owner"]:
                gates.append("same_local_party_requires_review")
            participants = {event[key] for key in ("acquirer", "former_owner", "transferred_object") if event[key]}
        else:
            participants = {p['entity_id'] for p in event['participants']}
            if event['event_type'] not in EVENT_TYPES:
                gates.append('event_type_requires_approval')
        if not participants <= accepted_entities:
            gates.append("participants_not_accepted")
        gates.extend(time_gates(event))
        event["status"] = ("rejected" if decision.decision == "rejected" else
                           "requires_review" if gates else "accepted")
        applied["events"].append({**decision.model_dump(), "status": event["status"], "gates": gates})
    if doc.relations:
        decisions = {decision.local_id: decision for decision in review.relations}
        applied["relations"] = []
        for relation in value["relations"]:
            decision = decisions[relation["local_id"]]
            gates = confidence_gates(relation, decision)
            if decision.decision != "supported":
                gates.append("review_not_supported")
            checks = (decision.relation_supported, decision.time_supported, decision.modality_preserved)
            if any(value is False for value in checks):
                gates.append('review_checks_failed')
            if not human_review and any(value is None for value in checks):
                gates.append('review_checks_missing')
            if relation["assertion"] != "affirmed":
                gates.append("non_affirmed_assertion")
            if relation['relation_type'] not in FACT_RELATION_TYPES | {entry.name for entry in custom_registry}:
                gates.append('relation_type_requires_approval')
            gates.extend(time_gates(relation))
            if not {relation["source_entity"], relation["target_entity"]} <= accepted_entities:
                gates.append("participants_not_accepted")
            relation["status"] = "rejected" if decision.decision == "rejected" else "requires_review" if gates else "accepted"
            applied["relations"].append({**decision.model_dump(), "status": relation["status"], "gates": gates})
    return Document.model_validate(value), applied


def check_inventory(inventory: dict, config: PipelineConfig) -> dict[str, str]:
    available = {(item.get('provider', 'ollama'), item["name"]): item for item in inventory.get("models", [])}
    digests = {}
    for role, settings in config.models:
        name = settings.model
        normalized = name if ":" in name.rsplit("/", 1)[-1] else name + ":latest"
        model = available.get((settings.provider, name))
        if settings.provider == 'openrouter':
            if model is None:
                raise ValueError(f'OpenRouter model {name} pro roli {role} není v aktuálním katalogu.')
            if model.get('compatible') is not True:
                raise ValueError(f'OpenRouter model {name} nemá potvrzenou podporu textového JSON Schema.')
            digests[role] = 'unavailable:openrouter'
            continue
        model = model or available.get(('ollama', normalized))
        if model is None:
            raise ValueError(f"Chybí lokální model {name} pro roli {role}. Stáhni jej příkazem ollama pull {name}.")
        if model.get("remote_host") or model.get("remote_model"):
            raise ValueError("Model odkazuje na vzdálenou Ollama; pipeline povoluje pouze lokální inference.")
        digests[role] = model.get("digest", "unknown")
    return digests


def run_pipeline(manifest_path: Path, config_path: Path, output: Path | None = None,
                 backend: ModelBackend | None = None, progress=None, *,
                 config_override: PipelineConfig | None = None, on_event=None, run_id_override: str | None = None,
                 cancellation: CancellationToken | None = None) -> dict:
    from kg_pipeline.extraction.components import execute_component
    config = config_override or load_config(config_path)
    manifest = InputManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
    created_at = datetime.now(timezone.utc)
    run_id = run_id_override or created_at.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    root = output or Path("runs") / run_id
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    started = time.monotonic()
    events = TaskEvents(root, on_event)
    cancellation = cancellation or CancellationToken()
    runner = StageRunner(backend or ProviderRouter(config), config, root, events, cancellation)
    completed_results = {}
    audit_lock = threading.RLock()
    audit = {"run_id": run_id, "status": "running", "created_at": created_at.isoformat(),
             "pipeline_version": __version__, "prompt_version": prompts.PROMPT_VERSION,
             "acceptance_policy": config.acceptance + ":" + POLICY_VERSION,
             "python": platform.python_version(), "platform": platform.platform(),
             "hardware_cost_measured": False}

    def save_audit() -> None:
        audit.update(calls=runner.calls, wall_seconds=round(time.monotonic() - started, 3),
                     providers={role: settings.provider for role, settings in config.models},
                     **usage_summary(runner.calls))
        atomic_json(root / "run.json", audit)

    def report(message: str) -> None:
        if progress:
            progress(message)

    save_audit()
    try:
        report(f"Audit běhu: {root}")
        write_json(root / "config.json", config.model_dump())
        write_json(root / "input.json", manifest.model_dump())
        write_json(root / "registry.json", {**registry_dict(), "custom": [e.model_dump() for e in config.custom_registry]})
        texts = {}
        sources = []
        input_root = manifest_path.resolve().parent
        for source in manifest.documents:
            path = (input_root / source.source_file).resolve()
            if not path.is_relative_to(input_root):
                raise ValueError("Zdrojový text musí ležet uvnitř složky vstupního manifestu.")
            with events.task(source.id, "ingestion", {"source": source.model_dump()}) as task:
                text = path.read_bytes().decode("utf-8")
                if len(text) > config.max_document_chars and not config.continue_on_document_error:
                    raise ValueError(f"{source.id}: dokument překračuje max_document_chars; automatické chunkování zatím není implementováno.")
                task["output"] = {"characters": len(text)}
            texts[source.id] = text
            snapshot = "documents/" + source.id + ".txt"
            target = root / snapshot
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(text.encode("utf-8"))
            sources.append(source.model_copy(update={"source_file": snapshot}))
        audit["source_hashes"] = {key: hashlib.sha256(text.encode("utf-8")).hexdigest() for key, text in texts.items()}
        report("Ověřuji vybrané poskytovatele a dostupné modely.")
        cancellation.check()
        inventory = runner.backend.inventory()
        cancellation.check()
        write_json(root / ("ollama.json" if all(s.provider == 'ollama' for _, s in config.models) else "providers.json"), inventory)
        digests = check_inventory(inventory, config)
        provenance = RunProvenance(
            run_id=run_id, extraction_method=("ollama_pipeline" if all(s.provider == 'ollama' for _, s in config.models) else "llm_pipeline"), pipeline_version=__version__,
            prompt_version=prompts.PROMPT_VERSION, acceptance_policy=audit["acceptance_policy"],
            created_at=created_at.isoformat(), models={role: settings.model for role, settings in config.models},
            model_digests=digests, providers={role: settings.provider for role, settings in config.models},
        )
        dataset_meta = {"schema_version": SCHEMA_VERSION,
                        "custom_registry": [e.model_dump() for e in config.custom_registry], "registry_version": REGISTRY_VERSION,
                        "dataset_id": manifest.dataset_id, "dataset_version": manifest.dataset_version + "-" + run_id,
                        "provenance": provenance.model_dump()}
        extracted_documents = []
        reviewed_documents = []
        reviews = {}
        failures = {}

        def process_document(source):
            text = texts[source.id]
            data = {"source": source.model_dump(), "text": text}
            try:
                for stage in ("entities", "events", "review"):
                    cancellation.check()
                    report(f"{source.id}: " + {"entities": "extrakce entit", "events": "extrakce vztahů a událostí", "review": "nezávislá revize tvrzení"}[stage] + ".")
                    data = execute_component(stage, data, runner)
                    write_json(root / "documents" / (source.id + "." + stage + ".json"), data)
                    if stage == "events":
                        extracted = Document.model_validate(data["document"])
                        write_json(root / "documents" / (source.id + ".extracted.json"), extracted.model_dump())
                review_result = {"model_decisions": data["result"], "applied": data.get("applied", {})}
                cancellation.check()
                with events.task(source.id, "validation", data) as task:
                    data = execute_component("validation", data, runner)
                    task["output"] = data
                result = extracted, Document.model_validate(data["document"]), review_result
                with audit_lock:
                    completed_results[source.id] = result
                return result
            except PipelineCancelled:
                raise
            except Exception as exc:
                if events.tasks.get(source.id + ':' + stage, {}).get('status') != 'failed':
                    events.emit(source.id, stage, 'failed', error=str(exc))
                for pending in ('entities', 'events', 'review', 'validation'):
                    if source.id + ':' + pending not in events.tasks:
                        events.emit(source.id, pending, 'skipped', reason='Předchozí krok dokumentu selhal.')
                if not config.continue_on_document_error:
                    raise
                with audit_lock:
                    failures[source.id] = str(exc)
                return None

        # Každý worker je dokumentový řetězec závislostí; další fáze nečeká na jiné dokumenty.
        # Oddělené semafory omezují skutečné LLM požadavky nezávisle na počtu workerů.
        if config.max_concurrent_documents == 1:
            results = [process_document(source) for source in sources]
        else:
            with ThreadPoolExecutor(max_workers=config.max_concurrent_documents) as pool:
                results = list(pool.map(process_document, sources))
        for source, result in zip(sources, results):
            if result is not None:
                extracted, reviewed, review = result
                extracted_documents.append(extracted)
                reviewed_documents.append(reviewed)
                reviews[source.id] = review
        audit["document_failures"] = failures
        save_audit()
        cancellation.check()
        if not reviewed_documents:
            raise ValueError("Žádný dokument nebyl úspěšně zpracován; zkontroluj chyby jednotlivých úloh.")
        identity_dataset = Dataset.model_validate({**dataset_meta, "documents": reviewed_documents})
        identity_context, identity_schema, identity_mapping = identity_request(identity_dataset, texts)
        identity_context_chars = len(json.dumps(identity_context, ensure_ascii=False))
        proposals = []
        if len(reviewed_documents) < 2:
            audit["identity_status"] = "skipped_single_document"
            events.emit("collection", "identity", "skipped", reason="Jediný úspěšný dokument.")
        elif identity_context_chars > config.max_identity_context_chars:
            audit["identity_status"] = "deferred_context_limit"
            events.emit("collection", "identity", "requires_review",
                        reason=(f"Propojení identit nebylo spuštěno: kontext má {identity_context_chars} znaků, "
                                f"limit je {config.max_identity_context_chars}. "
                                "Uprav limit v konfiguraci kroku Propojení identit nebo vyber menší kolekci."),
                        context_chars=identity_context_chars, context_limit_chars=config.max_identity_context_chars)
        else:
            report("Posuzuji identity mezi dokumenty podle nastavené politiky přijetí.")

            def identity_links(result: IdentityResolution) -> list[IdentityLink]:
                return validate_model_identity(result, identity_mapping, identity_dataset, config)

            try:
                cancellation.check()
                write_json(root / "identity-reference-map.json", identity_mapping)
                identities = runner.call("identity", "collection", prompts.IDENTITY, identity_context,
                                         IdentityResolution, identity_links, identity_schema)
                proposals = identity_links(identities)
                audit["identity_status"] = "policy_applied" if any(p.status == "accepted" for p in proposals) else "proposed_requires_review"
            except PipelineCancelled:
                raise
            except Exception:
                if not config.continue_on_document_error:
                    raise
                audit["identity_status"] = "failed_requires_review"
        candidates = Dataset.model_validate({**dataset_meta, "documents": extracted_documents, "identity_links": [
            link.model_copy(update={"status": "requires_review", "reviewed_by": None}) for link in proposals]})
        dataset = Dataset.model_validate({**dataset_meta, "documents": reviewed_documents, "identity_links": proposals})
        successful_texts = {doc.id: texts[doc.id] for doc in reviewed_documents}
        cancellation.check()
        with events.task("collection", "validation", {"dataset": dataset.model_dump()}) as task:
            loaded = validate_dataset(dataset, successful_texts)
            task["output"] = {"valid": True, "fingerprint": loaded.fingerprint}
        cancellation.check()
        with events.task("collection", "ontology", {"registry_version": REGISTRY_VERSION}) as task:
            task["output"] = registry_dict()
        cancellation.check()
        with events.task("collection", "graph", {"dataset": dataset.model_dump()}) as task:
            plan = build_plan(loaded)
            task["output"] = plan.as_dict()
        write_json(root / "candidates.json", candidates.model_dump())
        write_json(root / "reviews.json", reviews)
        write_json(root / "dataset.json", dataset.model_dump())
        write_json(root / "graph-plan.json", plan.as_dict())
        summary = {"run_id": run_id, "output": str(root), "dataset": str(root / "dataset.json"),
                   "import_id": plan.import_id, "documents": len(reviewed_documents), "failed_documents": failures,
                   "accepted_entities": sum(e.status == "accepted" for d in dataset.documents for e in d.entities),
                   "accepted_events": sum(e.status == "accepted" for d in dataset.documents for e in d.events),
                   "accepted_relations": sum(r.status == "accepted" for d in dataset.documents for r in d.relations),
                   "events_requiring_review": sum(e.status == "requires_review" for d in dataset.documents for e in d.events),
                   "rejected_events": sum(e.status == "rejected" for d in dataset.documents for e in d.events),
                   "identity_proposals": len(proposals),
                   "accepted_identity_links": sum(link.status == "accepted" for link in proposals),
                   "pending_identity_links": sum(link.status == "requires_review" for link in proposals),
                   "record_recoveries": runner.recoveries,
                   "discarded_records": sum(r['discarded_records'] for r in runner.recoveries),
                   "warnings": (["Propojení identit nebylo dokončeno: " + audit["identity_status"]]
                                if audit["identity_status"] in {"failed_requires_review", "deferred_context_limit"} else [])
                               + [f"{r['scope']}/{r['stage']}: vyřazeno {r['discarded_records']} vadných položek; validní záznamy zachovány."
                                  for r in runner.recoveries], "planned_nodes": len(plan.nodes), "planned_edges": len(plan.edges)}
        audit.update(summary=summary, fingerprint=loaded.fingerprint)
        cancellation.check()
        audit.update(status="partial" if failures or summary["warnings"] else "complete")
        save_audit()
        return summary
    except PipelineCancelled as exc:
        events.cancel_pending()
        for source in sources:
            for stage in ("entities", "events", "review", "validation"):
                if source.id + ':' + stage not in events.tasks:
                    events.emit(source.id, stage, "cancelled", reason=str(exc), completed_at=now())
        for stage in ("identity", "validation", "ontology", "graph", "import"):
            if 'collection:' + stage not in events.tasks:
                events.emit('collection', stage, "cancelled", reason=str(exc), completed_at=now())
        # Publikují se jen celé dokončené dokumenty; rozpracované výstupy zůstanou v auditu.
        if completed_results and not (root / "dataset.json").exists():
            completed = [completed_results[key] for key in sorted(completed_results)]
            checkpoint = Dataset.model_validate({**dataset_meta, "documents": [result[1] for result in completed]})
            checkpoint_texts = {doc.id: texts[doc.id] for doc in checkpoint.documents}
            loaded_checkpoint = validate_dataset(checkpoint, checkpoint_texts)
            checkpoint_plan = build_plan(loaded_checkpoint)
            write_json(root / "dataset.json", checkpoint.model_dump())
            write_json(root / "graph-plan.json", checkpoint_plan.as_dict())
            write_json(root / "candidates.json", Dataset.model_validate({**dataset_meta,
                       "documents": [result[0] for result in completed]}).model_dump())
            write_json(root / "reviews.json", {key: value[2] for key, value in completed_results.items()})
            audit['summary'] = {'documents': len(completed), 'completed_document_ids': sorted(completed_results),
                'accepted_entities': sum(e.status == 'accepted' for d in checkpoint.documents for e in d.entities),
                'accepted_events': sum(e.status == 'accepted' for d in checkpoint.documents for e in d.events),
                'planned_nodes': len(checkpoint_plan.nodes), 'planned_edges': len(checkpoint_plan.edges)}
        audit.update(status="cancelled", cancellation_reason=str(exc))
        save_audit()
        raise
    except Exception as exc:
        audit.update(status="failed", error={"type": type(exc).__name__, "message": str(exc)})
        save_audit()
        raise
