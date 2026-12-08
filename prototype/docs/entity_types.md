# Dvacet extrakčních kategorií

Od aplikace **0.7.0**, schématu **1.5.0**, registru **1.2.0** a výchozích
promptů **1.5.0** lze vybírat z dvaceti typů entit. Výběr je pracovní profil
pro různorodé historické dokumenty, nikoli statistický žebříček nejčastějších
typů: takový závěr vyžaduje anotovaný cílový korpus a měření četnosti.

Kategorie pokrývají aktéry, místa, majetek, kulturní obsahy i výslovně uvedené
pojmy. Nejde pouze o klasické NER vlastních jmen. Datum a událost zůstávají
samostatnými strukturami `time` a `events`; nejsou započteny do těchto dvaceti
typů. Peněžní částky a jiné číselné hodnoty tento krok nově nemodeluje.

## Registr a význam

Standardní mapování vycházejí z [CIDOC CRM 7.1.3](https://cidoc-crm.org/html/cidoc_crm_version_7.1.3_documentation_text.html).
Vlastní kategorie mají URI `urn:dp:<název>`, `origin=custom`,
`crm_identifier=null` a dokumentovanou **nadřazenou** standardní třídu v
`crm_superclass`. Nejsou prezentovány jako nové oficiální třídy CIDOC CRM ani
jako přesné ekvivalenty širší standardní třídy. Byly ručně zařazeny při tomto
rozšíření registru; LLM je nemůže samo doplňovat.

| Typ | Český význam | Mapování / standardní nadtřída |
|---|---|---|
| `Person` | Konkrétní osoba | E21 Person |
| `PhysicalThing` | Konkrétní fyzická věc; obecný záložní typ | E18 Physical Thing |
| `Place` | Geografické místo či poloha | E53 Place |
| `Group` | Konkrétní skupina jednající jako celek | E74 Group |
| `Organization` | Instituce, rada, cech, úřad jako kolektivní aktér | Vlastní podtyp E74 Group |
| `Family` | Výslovně uvedená rodina, rod nebo dynastie | Vlastní podtyp E74 Group |
| `Building` | Dům, kostel či jiná fyzická stavba | Vlastní podtyp E24 Physical Human-Made Thing |
| `LandParcel` | Fyzický pozemek, pole, zahrada, les | Vlastní podtyp E27 Site |
| `HumanMadeObject` | Vyrobený předmět, např. truhla nebo nástroj | E22 Human-Made Object |
| `Collection` | Spravovaná sbírka fyzických předmětů či fyzický fond | E78 Curated Holding |
| `Manuscript` | Fyzický exemplář rukopisu, kodexu či listiny | Vlastní podtyp E22 Human-Made Object |
| `InformationObject` | Identifikovatelný obsah, text, dílo či obraz mapy | E73 Information Object |
| `LegalDocument` | Právní obsah smlouvy, závěti či nařízení | Vlastní podtyp E31 Document |
| `Occupation` | Povolání nebo úřad jako výslovně uvedený pojem | Vlastní podtyp E55 Type |
| `Type` | Výslovný klasifikační pojem, např. právní postavení | E55 Type |
| `Material` | Materiál jako pojem | E57 Material |
| `Language` | Výslovně uvedený přirozený jazyk | E56 Language |
| `Currency` | Měna peněžního systému | E98 Currency |
| `MeasurementUnit` | Měrná jednotka | E58 Measurement Unit |
| `Identifier` | Výslovná signatura či jiný identifikátor | E42 Identifier |

Vlastní kategorie jsou užší doménové specializace: například `Organization`
nezastupuje všechny skupiny a `Occupation` nezastupuje všechny klasifikační
pojmy. `LegalDocument` je obsah, zatímco `Document` zůstává technickým záznamem
vstupního souboru s proveniencí. `Manuscript` označuje fyzický nosič. Vstupní
soubor se automaticky neduplikuje jako extrahovaná entita.

`Currency` má v lokální hierarchii rodiče `MeasurementUnit` a ten rodiče
`Type`, podle standardního vztahu E98 → E58 → E55. Samotný nominál mince
neprokazuje existenci samostatné měny; konkrétní mince může být fyzickým
předmětem. Nepřidáváme měnové kurzy ani převody historických měr.

## Extrakce a aktivní typy

Výchozí nová konfigurace hledá všech 20 typů. V nastavení **Extrakce entit**
lze jednotlivé kategorie vypnout. Pro CLI nastav stejnou podmnožinu v TOML:

```toml
[models.entities]
model = "qwen2.5:3b"
entity_types = ["Person", "Organization", "Building", "LandParcel", "Place"]
```

Model dostává definice aktivních typů, jejich rodiče a povolené vztahy.
Použije jeden nejkonkrétnější doložený aktivní typ pro referenta; nevytváří
současně tutéž budovu jako `Building` i `PhysicalThing`. Je-li užší typ
vypnutý, lze použít odpovídající aktivní nadřazený typ. Různé referenty,
například klášterní komunitu a její budovu, rozliší pouze při doložení v textu.

`Type` se nevytváří pro každé podstatné jméno. Příjmení Kovář nedokládá
povolání a samotná čeština vstupního textu nedokládá výslovnou zmínku jazyka.
Prázdné výsledky jsou přípustné; cílem není naplnit každou kategorii.

Každý záznam má lokální ID a doslovné důkazy. Citát se může sdílet mezi
entitou a vztahem, pokud dokládá oba. Širší výběr typů sám nezaručuje lepší
precision ani recall. Srovnání experimentů musí evidovat `entity_types`,
verze schématu, registru, promptů a datasetu. Při porovnání původních tří typů
s novým profilem lze výsledky vyhodnotit i po projekci podtypů na předky.

Uložené konfigurace a uživatelské prompty se automaticky nepřepisují. Pro nové
chování začni výchozí konfigurací, případně obnov výchozí prompt komponenty
a uprav aktivní typy; změnu ulož jako nový experimentální snapshot.

## Dopad na události a graf

- Nabyvatel i převodce: `Person`, `Group`, `Organization`, `Family`.
- Fyzický předmět převodu a zdroj polohy: `PhysicalThing`, `Building`,
  `LandParcel`, `HumanMadeObject`, `Collection`, `Manuscript`.
- Cíl `HAS_FORMER_OR_CURRENT_LOCATION`: nadále pouze `Place`.
- Obsah smlouvy, jazyk, povolání ani měna nejsou fyzickým předmětem převodu.

Rozšíření entit samo nepřidává vztahy. Od aplikace 0.12.0 jsou vedle
`Acquisition` implementovány také [obecné vztahy a události s rolemi](general_facts.md).
Jejich výchozí registr zahrnuje mimo jiné rodičovství, členství, tvorbu a pohyb;
nové neznámé typy stále vyžadují schválení. Vlastní schválené
vztahy respektují lokální dědičnost domény a oboru hodnot: povolený `Group`
zahrnuje `Organization`, ale `Person` ji nezahrnuje.

Neo4j dostává také labely lokálních předků, například
`:Manuscript:HumanMadeObject:PhysicalThing`. Stávající dotaz na předmět
`:PhysicalThing` tedy zahrne i rukopis nebo budovu. Dotaz `acquisitions`
vrací rovněž kolektivní aktéry. Graf z databáze rozpoznává konkrétní typ podle
`type_uri`; nespoléhá na pořadí labelů Neo4j. Totožnost nadále vyžaduje stejné
konkrétní typy a doložené schválení. Mezitypové identity zůstávají omezením.

## Ověřitelná syntetická ukázka

Adresář [examples/entity_types](../examples/entity_types) obsahuje **čtyři
výslovně fiktivní dokumenty**, vstupní manifest a ručně připravený referenční
JSON se všemi dvaceti kategoriemi. Dokládá i převod od rodiny organizaci,
dar skupině a převod pozemku. Zahrada v posledním dokumentu nemá vztah
polohy: název města v označení rady její polohu nedokládá. Shodná označení
aktérů napříč dokumenty zůstávají bez schválených identit oddělená.
Ukázka slouží k pokrytí kontraktu; není reprezentativním evaluačním korpusem.

Ze složky `prototype/`, bez LLM a bez databáze:

```bash
.venv/bin/python -m kg_pipeline validate examples/entity_types/reference.json
.venv/bin/python -m kg_pipeline plan examples/entity_types/reference.json
.venv/bin/python -m pytest tests/test_entity_types.py
```

Volitelně s nakonfigurovanou Neo4j:

```bash
.venv/bin/python -m kg_pipeline import examples/entity_types/reference.json
.venv/bin/python -m kg_pipeline query examples/entity_types/reference.json acquisitions
```

S lokální Ollama lze samostatně porovnat extrakci s referencí:

```bash
.venv/bin/python -m kg_pipeline run examples/entity_types/input.json --config pipeline.toml
```

Verze 1.0–1.4 zůstávají čitelné se svými původními registry a původní
referenční fingerprint se nemění. Nové typy vyžadují dvojici schéma 1.5.0 /
registr 1.2.0. Export je v [extraction-v1.5.schema.json](../schemas/extraction-v1.5.schema.json).
Import pod již použitou verzí datasetu s jiným obsahem zůstává zakázán;
při rozšíření dat zvyš `dataset_version`.

## Volitelné Other: vlastní návrh typu

Od aplikace **0.8.0**, schématu **1.6.0** a výchozích promptů **1.6.0** je
k dvaceti registrovaným kategoriím dostupná volba **Jiné / vlastní typ (Other)**.
Registr zůstává ve verzi 1.2.0: návrhy se nestávají jeho schválenou součástí.
Other je ve výchozím profilu vypnuté. Zapni checkbox v kroku Extrakce entit
nebo přidej `"Other"` do `models.entities.entity_types` v TOML.

Model může pojmenovat chybějící kategorii a vrátit konkrétní entitu. Například
z **fiktivní** věty „Zápis byl sepsán kolem poledne.“:

```json
{
  "local_id": "other1",
  "type": "Other",
  "label": "kolem poledne",
  "proposed_type": "TimeExpression",
  "type_definition": "Výslovný časový výraz se zachováním původní přesnosti.",
  "status": "requires_review",
  "evidence_ids": ["ev1"]
}
```

Citace `ev1` musí být přesným povoleným zdrojovým úsekem stejně jako u
registrovaných entit. Navržený název **typu** je `proposed_type`, konkrétní
hodnota či označení **entity** je `label`. Pro ostatní typy jsou nová pole
`proposed_type` a `type_definition` prázdná (`null` v generovacím kontraktu)
a v uložených známých entitách se vynechávají pro zachování starých otisků.

Časový výraz zůstává původním výrazem. Nevzniká automaticky přesná hodina,
datum, časové pásmo ani nový uzel typu `TimeExpression` v hlavním grafu.
Zavedená datace události v `time` zůstává samostatná. Other tak může evidovat
časovou zmínku, kterou současný entitní kontrakt jinak nepokrývá.

Výsledky jsou skutečné záznamy v `entities` a jsou vidět v náhledu komponenty,
revizi, surovém auditu, `candidates.json` a `dataset.json`. Zůstávají
`requires_review` i při modelovém rozhodnutí `supported` a skóre 100 %.
Model může návrh zamítnout. Přijetí záznamu přes lidskou revizi nemůže obejít
neschválený typ. Rozšíření schválených typů entit je zatím samostatná úprava
registru a kontraktů v kódu; UI pro schvalování vztahů ji nenahrazuje.

Other se neposílá jako použitelná entita do extrakce událostí ani do
propojování identit. Nesmí být koncem vztahu a neimportuje se do hlavního
grafu. Libovolný navržený název se nikdy nevkládá do Cypheru jako label.
Other neslouží k přejmenování existujícího typu nebo k obcházení vypnuté
kategorie. Jednoduchá validace odmítá shodné registrované názvy; sémantické
duplicity a překlady musí posoudit revize.

Nový export kontraktu je v [extraction-v1.6.schema.json](../schemas/extraction-v1.6.schema.json).
Soubory schémat 1.0–1.5 a původní referenční data se zachovávají. Other nelze
vložit do starší verze datového schématu.
