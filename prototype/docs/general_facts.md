# Obecná extrakce vztahů a událostí

Aplikace **0.13.0**, schéma **1.8.0**, registr **1.3.0**, prompty **3.1.0**.
Aktuální revize a identity: [obecná kontrola tvrzení a propojení](general_review_identity.md).
Krok `events` nyní čte celý text a extrahuje vztahy i události všech témat.
Jeho technický název se zachoval pro kompatibilitu uložených konfigurací.
Výstup navazuje na existující entity; tento krok nové entity nevytváří.

Od aplikace **0.15.0** a promptů **4.0.0** není v nové extrakci povolena
samostatná textová větev `candidates`. Všechny vrácené fakty musí mít některou
z níže uvedených strukturovaných podob. Revizní stavy, modalita a schvalování
nových typů zůstávají zachovány. Archivní datasety jsou nadále čitelné.

## Tři podoby faktu

1. `relations`: vazba dvou entit s typem, směrem, modalitou, důkazy a volitelným časem.
2. `events` s `type="Event"`: děj se seznamem účastníků a jejich rolí. Počet není omezen na dvě osoby.
3. `events` s `type="Acquisition"`: zachovaný původní formát převodu vlastnictví.

Příklad obecné události z **fiktivního** textu:

```json
{
  "local_id": "evt1", "type": "Event", "event_type": "Joining",
  "label": "Vstup Anny do spolku",
  "participants": [
    {"entity_id": "p1", "role": "member"},
    {"entity_id": "org1", "role": "group"}
  ],
  "time": {"original_text": "Roku 1862", "year": 1862, "precision": "year", "approximate": false},
  "assertion": "affirmed", "evidence_ids": ["ev2"], "status": "requires_review"
}
```

Role jsou vlastnosti účasti, nikoli libovolné typy databázových hran.
Stejná role může mít více účastníků a jedna entita více různých rolí.
Dvojice `(entity_id, role)` se nesmí opakovat. Povinné role a jejich typy
ověřuje registr; odkaz na chybějící entitu či nesprávný typ je chyba.

## Výchozí registr

Vedle `Acquisition` jsou schváleny vzory `Activity`, `Birth`, `Death`,
`Production`, `Creation`, `Move`, `TransferOfCustody`, `Joining`, `Leaving`,
`Meeting`, `Marriage`, `Employment`. Jejich definice, požadované role a typy
účastníků jsou v `src/kg_pipeline/event_types.py`. Nedoložené účastníky
nevytváříme; například neznámý druhý manžel nezíská vymyšlené ID.

Vztahy mezi entitami zahrnují:

- polohu, bydliště, někdejší či současné vlastnictví a držbu;
- rodičovství, členství, manželství, výslovné přátelství a povolání;
- materiál, fyzické součásti a nesení informačního obsahu;
- identifikátory, klasifikaci, dokumentování, odkazy a jazyk.

Přesné názvy a domény jsou v `ontology.py` a exportu `kg_pipeline registry`.
Výchozí nabídka má 17 typů vztahů mezi entitami. Ke kroku se předává podmnožina
s dostupnými kompatibilními koncovými typy a všechny schválené vlastní definice
z konfigurace. Výběr tematických skupin zatím není implementován.

Jde o vlastní aplikační profil inspirovaný CIDOC CRM 7.1.3, nikoli úplnou
implementaci standardu. Typy a vztahy s přesným standardním významem mají
mapování; ostatní zůstávají v `urn:dp:`. Obecné role používají vlastní hranu
`HAS_PARTICIPANT`; nepředstírají, že název role je vlastností CIDOC.
Například `HAS_LANGUAGE` má širší aplikační doménu než standardní P72,
a proto je výslovně vlastní vazbou. Vlastní Meeting/Marriage/Employment
jsou pracovní vzory činností, nikoli tvrzení, že v širším CRM nelze význam vyjádřit.

## Nové typy a kontrola přijetí

Model může do `relations` vrátit neznámý `relation_type` nebo do obecné události
neznámý `event_type`, pokud připojí `proposed_definition`, odkazy a důkazy.
Takový záznam zůstává strukturovaným kandidátem. Bez definice se odmítne.
Názvy technických hran aplikace nelze takto použít jako nové typy faktů.

Revizní model ověřuje i tyto záznamy, ale `supported` ani confidence 100 %
neschvalují nový typ. Do hlavního grafu se neznámý typ nedostane. Totéž platí
při lidském potvrzení samotného faktu: nejprve je nutné schválit a registrovat typ.
Vlastní vztahy lze přidávat stávajícím registrem konfigurace; nový vzor události
se nyní registruje v kódu. Automatické rozšiřování ontologie se neprovádí.
Pouhá přítomnost typu v registru také nepřijímá starší textové kandidáty.

Rozlišují se chyba struktury, neznámý typ a nedoložený význam. Modalita negated,
uncertain nebo attributed zůstává k revizi. Datum musí být doloženo důkazem
konkrétního záznamu. Požadavky na aktivní entity, prázdné výstupy a důkazy
z povolených zdrojových úseků zůstávají zachované.

## Graf a dotazování

Schválená obecná událost má pevný label `Event` a vlastnosti `event_type`,
`label`, `event_type_uri`. `HAS_PARTICIPANT` vede k entitám; seznam `roles`
zachová i více rolí jedné entity. `HAS_TIME_SPAN` připojuje dataci a
`SUPPORTED_BY` přesné důkazy. Žádné názvy vygenerované modelem se nevkládají do Cypheru.

Nedatované vztahy zachovávají přímé hrany. Datovaný vztah vytváří samostatný
`RelationAssertion` s `relation_type`, `RELATION_SOURCE`, `RELATION_TARGET`,
`HAS_VALID_TIME` a `SUPPORTED_BY`. Dvě tvrzení stejné vazby v různých letech
se neslijí. `HAS_VALID_TIME` je vlastní aplikační vztah pro platnost obsahu.
Dotazovací komponenta musí znát oba způsoby reprezentace z aktuálního registru.

Ze složky `prototype/`:

```bash
.venv/bin/python -m kg_pipeline validate examples/general_facts/reference.json
.venv/bin/python -m kg_pipeline run examples/general_facts/input.json --config pipeline.toml
.venv/bin/python -m kg_pipeline import examples/general_facts/reference.json
.venv/bin/python -m kg_pipeline query examples/general_facts/reference.json events
.venv/bin/python -m kg_pipeline query examples/general_facts/reference.json dated_relations
```

`run` volá nakonfigurované modely, `import` a `query` vyžadují Neo4j. Validace
referenčního JSON je lokální. Reference obsahuje tři jasně označené syntetické
texty s narozením, členstvím, tvorbou, výrobou, přepravou, datovaným manželstvím
a návrhy dosud neregistrovaného typu vztahu i události. Není reprezentativním benchmarkem.

## Kompatibilita a známá omezení

Starší schémata 1.0–1.7 zůstávají čitelná a původní referenční fingerprint se
nemění. Nové záznamy vyžadují schéma 1.8.0 / registr 1.3.0. Uložené konfigurace
s vlastním starým promptem je potřeba aktualizovat: obnov výchozí instrukce kroku
událostí i revize a ulož novou konfiguraci. Staré běhy se nepřepisují.

Toto rozšíření umožňuje obecný formát; nezaručuje úplnost ani věcnou správnost
LLM. Jednotkové testy s připravenými odpověďmi ověřují průchod a validaci,
nikoli kvalitu extrakce modelu. Limity délky textů, závislost na nalezených
entitách, omezená normalizace času a chybějící chunkování nadále platí.
