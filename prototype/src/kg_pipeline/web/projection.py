"""Nedestruktivní kanonická projekce s důkazy konkrétních tvrzení."""

from kg_pipeline.ontology import RELATION_TYPES

LABELS = {'TRANSFERRED_TITLE_TO': 'Nabyvatel', 'TRANSFERRED_TITLE_FROM': 'Převodce',
          'TRANSFERRED_TITLE_OF': 'Předmět převodu', 'HAS_TIME_SPAN': 'Čas události',
          'SUPPORTED_BY': 'Doloženo pasáží', 'FOUND_IN': 'Zdrojový dokument', 'SAME_ENTITY_AS': 'Potvrzená totožnost',
          'HAS_FORMER_OR_CURRENT_LOCATION': 'Doložená poloha'}


def project_graph(plan: dict, document_ids: list[str] | None = None, limit: int = 300) -> dict:
    nodes = {node['id']: node for node in plan['nodes'] if node['label'] != 'KGImport'}
    edges = plan['edges']
    parent = {key: key for key in nodes}

    def find(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    for edge in edges:
        if edge['type'] == 'SAME_ENTITY_AS' and edge['source'] in parent and edge['target'] in parent:
            a, b = sorted((find(edge['source']), find(edge['target'])))
            parent[b] = a
    evidence = {}
    for key, node in nodes.items():
        if node['label'] == 'Evidence':
            evidence[key] = {'id': key, **node['properties']}
    supports: dict[str, list[dict]] = {}
    event_times = {edge['source']: nodes[edge['target']]['properties'].get('original_text') for edge in edges
                   if edge['type'] in {'HAS_TIME_SPAN', 'HAS_VALID_TIME'} and edge['target'] in nodes}
    for edge in edges:
        if edge['type'] == 'SUPPORTED_BY' and edge['target'] in evidence:
            supports.setdefault(edge['source'], []).append(evidence[edge['target']])
    for edge in edges:
        if edge['type'] == 'FOUND_IN' and edge['source'] in evidence:
            supports.setdefault(edge['target'], []).append(evidence[edge['source']])
    projected = {}
    for key, node in nodes.items():
        canonical = find(key)
        props = node['properties']
        quotes = supports.get(key, [])
        docs = sorted({q['document_id'] for q in quotes} | ({props['document_id']} if props.get('document_id') else set()))
        if node['label'] == 'Document':
            docs = [props['local_id']]
        mention = {'id': key, 'document_ids': docs, 'properties': props, 'evidence': quotes}
        value = projected.setdefault(canonical, {'id': canonical, 'type': node['label'],
            'label': props.get('label') or props.get('original_text') or
                     (('Převod · ' + event_times[key]) if node['label'] == 'Acquisition' and event_times.get(key) else 'Převod vlastnictví' if node['label'] == 'Acquisition' else
                      props.get('local_id') if node['label'] == 'Document' else
                      'Textový důkaz' if node['label'] == 'Evidence' else node['label']),
            'properties': props, 'mentions': [], 'evidence': [], 'document_ids': [], 'aliases': [], 'identity_links': []})
        value['mentions'].append(mention)
        value['document_ids'] = sorted(set(value['document_ids']) | set(docs))
        value['evidence'].extend(q for q in quotes if q['id'] not in {x['id'] for x in value['evidence']})
        if props.get('label') and props['label'] not in value['aliases']:
            value['aliases'].append(props['label'])
    for edge in edges:
        if edge['type'] == 'SAME_ENTITY_AS' and edge['source'] in parent and edge['target'] in parent:
            projected[find(edge['source'])]['identity_links'].append({
                'source_mention': edge['source'], 'target_mention': edge['target'],
                'reason': edge['properties'].get('reason'), 'reviewed_by': edge['properties'].get('reviewed_by'),
                'confidence_percent': edge['properties'].get('confidence_percent'),
                'evidence': [evidence[key] for key in edge['properties'].get('evidence_ids', []) if key in evidence],
            })
    selected = []
    # Potvrzené zmínky zachovají všechny názvy; pro objekt s oddělenou polohou
    # zobrazujeme jeho vlastní název z téhož zdrojového záznamu.
    location_labels = {}
    for edge in edges:
        if edge['type'] == 'HAS_FORMER_OR_CURRENT_LOCATION' and edge['source'] in parent:
            source_node = nodes[edge['source']]
            if source_node['properties'].get('label'):
                location_labels.setdefault(find(edge['source']), set()).add(source_node['properties']['label'])
    for canonical, labels in location_labels.items():
        projected[canonical]['label'] = min(labels, key=lambda label: (len(label), label))
    for value in projected.values():
        if document_ids and not set(document_ids) & set(value['document_ids']):
            continue
        selected.append(value)
    selected.sort(key=lambda n: (n['type'] in {'Evidence', 'Document', 'TimeSpan'}, n['label'], n['id']))
    total = len(selected)
    selected = selected[:limit]
    visible = {n['id'] for n in selected}
    output_edges = []
    for i, edge in enumerate(edges):
        if edge['source'] not in parent or edge['target'] not in parent or edge['type'] == 'SAME_ENTITY_AS':
            continue
        source, target = find(edge['source']), find(edge['target'])
        if source not in visible or target not in visible:
            continue
        if edge['type'] == 'FOUND_IN':
            quotes = [evidence[edge['source']]] if edge['source'] in evidence else []
        elif edge['type'] == 'SUPPORTED_BY':
            quotes = [evidence[edge['target']]] if edge['target'] in evidence else []
        elif edge['properties'].get('evidence_ids'):
            quotes = [evidence[key] for key in edge['properties']['evidence_ids'] if key in evidence]
        else:
            # Role patří tvrzení události; důkaz pouhé existence cílové osoby nestačí.
            quotes = supports.get(edge['source'], [])
        definition = RELATION_TYPES.get(edge['type'])
        output_edges.append({'id': 'edge-' + str(i), 'source': source, 'target': target,
            'type': edge['type'], 'label': (' · '.join(edge['properties']['roles']) if edge['properties'].get('roles')
                                          else LABELS.get(edge['type'], edge['type'])),
            'properties': edge['properties'], 'definition': definition.definition if definition else edge['properties'].get('definition', ''),
            'mapping': definition.crm_identifier if definition else None,
            'origin': definition.origin if definition else 'custom', 'evidence': quotes,
            'event_id': source if nodes[edge['source']]['label'] in {'Acquisition', 'Event', 'RelationAssertion'} else None})
    return {'nodes': selected, 'edges': output_edges, 'total_nodes': total, 'truncated': total > limit,
            'import_id': plan.get('import_id'), 'fingerprint': plan.get('fingerprint')}
