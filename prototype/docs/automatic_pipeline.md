# Automatická pipeline s lokální Ollama

Tento návod popisuje výchozí lokální profil. Od verze 0.9.0 lze pro jednotlivé
kroky zvolit také [OpenRouter](openrouter.md), včetně smíšeného běhu a běhu
bez Ollamy. Způsob validace a přijímání tvrzení zůstává stejný.

Vstupem je [manifest dokumentů](../examples/input.json), nikoli anotovaný
referenční JSON. Výstup vzniká z textů skutečnými modelovými voláními.
`reference.json` se při běhu pipeline nečte. Slouží pouze jako ručně známá
reference pro testy a budoucí evaluaci.

## Příprava a spuštění

Všechny příkazy spouštěj ze složky `prototype/`, s nainstalovaným Python
balíčkem podle [hlavního návodu](../README.md).

Pokud již Ollama běží na `http://127.0.0.1:11434`, není potřeba spouštět další
server. Modely stáhni běžným `ollama pull qwen2.5:3b`. Alternativně lze použít
projektový Docker profil:

```bash
docker compose --profile llm up -d --wait ollama
docker compose exec ollama ollama pull qwen2.5:3b
.venv/bin/python -m kg_pipeline doctor --config pipeline.toml
```

Při prvním použití se stahuje Docker image a model, což vyžaduje několik GB
disku a odpovídající čas. Projektová služba používá CPU a vypíná Ollama cloud.
Případné použití NVIDIA GPU vyžaduje odpovídající konfiguraci hostitele
a kontejneru podle [oficiálního návodu](https://docs.ollama.com/docker).
Pipeline může používat i nativní lokální Ollama s již funkční GPU podporou.

Příprava grafové databáze, pokud neběží:

```bash
docker compose up -d --wait neo4j
```

Automatický průchod všemi modelovými kroky a import přijatých informací:

```bash
.venv/bin/python -m kg_pipeline run examples/input.json --config pipeline.toml --import
```

Bez `--import` vzniknou všechny JSON výstupy a plán grafu bez zápisu do databáze.
Příkaz vypisuje průběh na stderr, souhrnný JSON na stdout. Výstupní složka
je standardně `runs/<UTC-čas>-<náhodné-ID>/`. Lze ji zadat přes `--output`;
již existující složku příkaz odmítne, aby nepřepsal audit nebo data.

Pokud není přijata žádná událost, `--import` zápis přeskočí a uvede
`skipped_no_accepted_events`. Není vhodné kvůli tomu automaticky oslabovat
kontroly; podrobnosti rozhodnutí jsou v `reviews.json`.

## Kroky a rozdělení modelů

| Krok | Vstup | Výstup | Konfigurace |
|---|---|---|---|
| Načtení | Manifest a UTF-8 texty | Neměnné kopie a SHA-256 | Python |
| Entity | Text a schválený registr | Osoby, fyzické věci, citace | `models.entities` |
| Události | Text, entity a důkazy | Strukturované události a vztahy s důkazy | `models.events` |
| Revize | Původní text a extrakce | Rozhodnutí pro každou entitu a událost | `models.review` |
| Identity | Dokumenty, entity a důkazy | Návrhy totožnosti mezi dokumenty | `models.identity` |
| Přijetí a graf | Revize a validované záznamy | Typované uzly a hrany | Python + Neo4j |

Modely **vracejí data**, nemají nástroje pro spouštění kódu, změnu registru
nebo přímý zápis do databáze. CLI i web používají stejný plánovač se souběhem
stejných funkcí. Není potřeba agentní framework ani další databáze.

Role lze v [pipeline.toml](../pipeline.toml) nastavit jednotlivě. Například
po stažení dalšího modelu může revize používat jiné váhy než extrakce:

```toml
[models.entities]
model = "qwen2.5:3b"

[models.events]
model = "qwen2.5:3b"

[models.review]
model = "qwen2.5:7b"

[models.identity]
model = "qwen2.5:7b"
```

Jde o příklad konfigurace, nikoli experimentálně ověřenou nejlepší kombinaci.
Výchozí soubor používá jeden menší model pro všechny role, aby pro první
spuštění stačilo stáhnout jeden model. Oddělené prompty umožňují odlišné úkoly;
chyby stejného modelu mohou být mezi extrakcí a revizí korelované.

Pro každou roli lze nastavit `temperature`, `seed`, `num_ctx`, `num_predict`
a případně `think`. Podpora `think` záleží na zvoleném modelu; výchozí nastavení
pole neposílá. Klient používá Ollama `/api/chat`, `stream=false` a JSON Schema
v poli `format` podle [oficiální dokumentace](https://docs.ollama.com/capabilities/structured-outputs).

## Přijetí, nejistota a ontologie

Konfigurace `pipeline.toml` od verze 0.5 používá `acceptance = "confidence_threshold"`
a `confidence_threshold_percent = 90`. Podporované zdrojové tvrzení přijme
jen při skóre modelové revize alespoň 90 % a následujících kontrolách.
Nižší nebo chybějící skóre zůstává k revizi. Původní `model_review` lze nadále
zvolit bez procentuálního prahu; při chybějícím klíči v historické konfiguraci
se zachovává toto původní chování.

1. Výstup odpovídá Pydantic schématu; model sám nesmí vyplnit stav `accepted`.
2. Reference, typy entit a doslovné důkazy jsou validní vůči původnímu textu.
3. Model revize posoudí každou entitu a událost právě jednou.
4. U události musí být podpořeny role, čas i modalita a přijati její účastníci.
5. Negovaná, údajná nebo připsaná událost se automaticky nepřijme.
6. Normalizovaný rok musí být číselně uveden v původní dataci. Základní kontrola
   navíc blokuje ztrátu přibližnosti u výrazů „kolem“, „asi“, „přibližně“, „cca“.
7. Shodné lokální ID nabyvatele a převodce nyní vrací extrakci událostí
   do omezeného opravného pokusu. Pokud zdroj opravdu neumožňuje oddělit
   strany, model smí použít pouze doložené známé role a volitelné ponechat
   `null`; nevalidní převod nesmí vynucovat. Textová větev `candidates` již
   není povolena. Po vyčerpání oprav se vadné záznamy oddělí do auditu a validní
   část pokračuje dál se stavem `partial`. Nečitelný JSON nebo jiné globální
   selhání může stále vyřadit dokument; web pokračuje s ostatními dokumenty.
   Starší uložené události stále blokuje přijímací kontrola. Jde o zjednodušení
   tohoto MVP, nikoli obecné omezení CIDOC CRM.

Od verze 0.16.0 se [izolace vadných záznamů](record_recovery.md) používá také
pro nevalidní reference, typy, důkazy a jednotlivá rozhodnutí revize.
Nejde o oslabení podmínek přijetí ani automatickou opravu významu tvrzení.

`acceptance = "manual"` ponechá všechny neodmítnuté záznamy k lidské revizi.
Lidskou revizi nabízí lokální web; každé rozhodnutí vytváří nový snapshot. `accepted` znamená přijaté **tvrzení zdroje**,
nikoli nezávisle ověřený historický fakt. Modelová revize může chybovat;
deterministické kontroly neprokazují správnost všech rolí a významů.

Revizní model dostává původní text a extrahovaný obsah bez dosavadních
aplikačních stavů `accepted`/`requires_review`. Ověřuje pouze shodu s dokumentem,
včetně fiktivního testovacího textu. Ověřování historické pravdivosti,
skutečné existence osob a totožnosti mezi dokumenty jsou odlišné úlohy.

Důkazy pro extrakci entit i událostí se vybírají z celých neprázdných řádků
zdrojového textu. Jejich doslovná znění jsou v `enum` pole `Quote.text`
generovacího schématu, které je uložené i v auditu požadavku. Model tak
nemusí citaci vytvářet zpaměti a nemůže při generování zkrátit časový nebo
negovaný kontext uvnitř řádku. Python nezávisle kontroluje výběr celého
povoleného úseku i přesnou shodu se zdrojem;
nepoužívá se oprava velikosti písmen ani přibližné párování citací.

Schéma předané reviznímu modelu omezuje počty záznamů a jejich ID podle
konkrétní extrakce; důvody mají nejvýše 200 znaků. U generovacího schématu
se vynechává pomocný neukotvený regex `\S`, který používaná Ollama nepodporuje.
Neprázdnost, délku i další omezení nadále nezávisle kontroluje Pydantic.

Návrhy identit standardně dostanou `requires_review`. Volitelný klíč
`identity_confidence_threshold_percent = 95` dovolí automatické přijetí při
skóre alespoň 95 %, přijatých entitách stejného typu a důkazech z obou dokumentů.
Navíc model musí uvést `identity_basis = "explicit_reference"` (výslovné ztotožnění)
nebo `"unique_identifier"` (společný jednoznačný identifikátor). Kontextové
shody, neuvedený podklad nebo chybějící skóre zůstávají k ruční revizi;
`acceptance = "manual"` blokuje i tuto automatizaci. Automatické rozhodnutí
je označené v `reviewed_by` jako pravidlo, nikoli jako člověk.
Stejné jméno nestačí. Model nesmí schválit nové vztahy;
nepodporované informace zůstanou v `candidates`. Existující malý schválený
registr a parametrizovaný import se používají společně s referenčním demem.

`confidence_percent` je nekalibrovaný odhad modelu, že celý záznam odpovídá
důkazu (u identity že jde o stejný objekt). Nejde o jistotu rozhodnutí
„zamítnout“ ani o ověření historické pravdivosti. Práh se modelu nepředává.
Skóre nezmění `rejected` ani `requires_review` rozhodnutí revize na podporované
tvrzení a neobejde kontroly rolí, důkazů, referencí a modality. Návrhy nových
typů a nepodporované kandidáty vyžadují ruční posouzení i při skóre 100 %.
Práh 90 % neposkytuje záruku 90% správnosti; ta by vyžadovala kalibraci a
vyhodnocení na nezávislých anotovaných datech. Podrobněji viz
[pravidla jistoty a prahů](confidence_review.md).

## Výstupy, audit a další import

Každá složka běhu obsahuje:

```text
run.json                     # Stav, verze, hash vstupů, tokeny a časy
input.json                   # Původní vstupní manifest
config.json                  # Skutečně použitá nastavení rolí
registry.json                # Snapshot schváleného registru
ollama.json                  # Verze serveru, modely a jejich digesty
documents/*.txt              # Přesné kopie původních textů
documents/*.extracted.json   # Validovaná extrakce před revizí
stages/.../*.request.json    # Přesné modelové požadavky včetně promptu a schématu
stages/.../*.response.json   # Syrové odpovědi, včetně nevalidních pokusů
stages/.../*.validation.json # Kontroly a důvody neúspěchu jednotlivých pokusů
candidates.json              # Celý strukturovaný výstup před revizí (historický název)
reviews.json                 # Modelová rozhodnutí a aplikační kontroly
dataset.json                 # Finální dataset se stavy; import filtruje accepted
graph-plan.json              # Deterministický plán uzlů a hran
import.json                  # Výsledek volitelného importu
```

Generovací kontrakt vyžaduje u každého nenulového `time` pole `original_text`,
`year`, `precision` a `approximate`. Původní formulace je povinná citace;
aplikace ji za model nedoplňuje. Při chybějícím časovém údaji model vrací
`time=null`, při doložené neurčité formulaci může použít `year=null` a `precision=unknown`.
Ukládací schéma zůstává zpětně kompatibilní se staršími daty.

Nevalidní výstup se může nejvýše `max_attempts`krát opravit. Opravný pokus
dostane původní zadání, nevalidní odpověď i konkrétní validační chyby včetně
cesty k poli. Každý pokus zůstane uložený. Po vyčerpání limitu konzole vypíše
poslední důvod odmítnutí. Při výchozí politice CLI běh skončí s chybou, `run.json` obsahuje
`failed` a nepřipraví se finální dataset pro import. Aplikace nedělá tichý
fallback na ruční referenční fakta.

Při chybě HTTP spojení nebo timeoutu se opakuje stejný modelový požadavek.
Diagnostika spojení zůstává v auditu a nevkládá se modelu jako chyba
extrahovaných dat. Počet všech pokusů je stále omezený `max_attempts`.

`dataset.json` je samostatně načitatelný stávajícími příkazy; cesty k textům
vedou na snapshoty uvnitř složky běhu:

```bash
.venv/bin/python -m kg_pipeline validate runs/ID/dataset.json
.venv/bin/python -m kg_pipeline import runs/ID/dataset.json
.venv/bin/python -m kg_pipeline query runs/ID/dataset.json acquisitions
.venv/bin/python -m kg_pipeline query runs/ID/dataset.json provenance
```

Každý nový extrakční běh dostane vlastní verzi datasetu, aby se výsledky
různých modelů nebo promptů nepřepisovaly. Opakovaný import téhož výsledku
je idempotentní. V Neo4j Browseru použij vypsané `import_id`:

```cypher
MATCH (n:KGNode {import_id: 'SEM_VLOZ_IMPORT_ID_Z_VYSTUPU'})
OPTIONAL MATCH (n)-[r]->(m:KGNode)
RETURN n, r, m;
```

## Omezení první verze

- Vstupy jsou UTF-8 texty; PDF, OCR a HTR zatím nemají vlastní načítací krok.
- Výběr důkazů používá celé řádky; tvrzení přes více řádků může potřebovat
  několik důkazů. Opakovaný totožný úsek bez rozlišené pozice zůstává
  nejednoznačný a validátor ho odmítne. Segmentace složitějších dokumentů
  a výběr konkrétního výskytu jsou další krok.
- Automatické chunkování není implementováno. Delší dokument se odmítne podle
  `max_document_chars`; text se tiše nezkracuje. Při velké kolekci se přeskočí
  návrhy identit s výslovným stavem `deferred_context_limit` v auditu.
  Monitor u odloženého kroku zobrazuje důvod; nové běhy také skutečný počet
  znaků kontextu a nastavený limit. Kontext zahrnuje texty, entity, důkazy
  a související přijatá tvrzení, nikoli pouze délku vstupních dokumentů.
  V konfiguraci kroku **Propojení identit** lze upravit **Limit kontextu identit
  (znaky)** nebo spustit menší kolekci. Limit je aplikační kontrola délky,
  nikoli velikost tokenového okna modelu. Po změně ulož novou konfiguraci;
  předchozí běh a jeho výsledky zůstávají zachované.
- Kvalitu odpovědí, úplnost extrakce a vhodnost modelů je potřeba vyhodnotit.
  Průchod JSON validací ani souhlas dvou modelových kroků nezaručuje správnost.
- Normalizují se jen mezery a Unicode v zobrazovaných názvech. Citace i
  originální texty zůstávají zachované. Pokročilá normalizace není hotová.
- Časový model podporuje rok, přibližnost a neznámou dataci; další granularity
  a alternativní historické kalendáře vyžadují rozšíření schématu.
- Automatické vyhledávání v celé CIDOC CRM není hotové. Web nabízí lidskou
  revizi a nedestruktivní kanonickou projekci; fyzické slučování uzlů neprovádí.
- Audit počítá tokeny a časy všech pokusů. U čistě lokálního běhu je cena API nula;
  u OpenRouteru se evidují vrácené náklady a chybějící cena je označena jako neznámá;
  náklady na hardware a elektřinu se neměří.
- Ollama akceptuje jen lokální HTTP endpoint a odmítá vzdálené modely.
  Volitelný OpenRouter používá pevný HTTPS endpoint. Klienti nepoužívají
  proxy z prostředí a nenásledují přesměrování.

Unit testy používají náhrady modelů. Integrační testy s `KG_RUN_INTEGRATION=1`
ověřují také skutečný import výstupu pipeline do Neo4j; samotné LLM volání
v těchto automatických testech je záměrně nahrazené. Skutečný modelový běh
se provádí příkazem `run` a má vlastní audit v `runs/`.

## Web, souběh a volitelná rozšíření od verze 0.3

Stejnou orchestraci nyní používá [lokální webová aplikace](web_application.md).
CLI zůstává ve výchozím stavu sekvenční a končí při první chybě; volitelná pole
`max_concurrent_documents`, `max_concurrent_llm_requests`, `model_limits`,
`provider_limits` a `continue_on_document_error` zpřístupňují omezený souběh.
Od verze 0.10.0 je výchozí limit 8 požadavků, Ollama 1 a OpenRouter 8;
[podrobnosti a profily](scheduling.md). Collection-level identity čekají na dokončení všech
samostatných dokumentových řetězců.

Vedle dosavadních souborů vznikají `events.jsonl`, `tasks/` a znovupoužitelné
JSON mezivýsledky jednotlivých dokumentů. Prompty lze nastavit v `ModelConfig`
pomocí `prompt_text` a `additional_instructions`; povinná pravidla i schéma
přidává aplikace. Webový export TOML je načitatelný stejným `--config`.
Snapshot schválených vlastních typů a typované vztahy jsou volitelné rozšíření
1.2.0. Webové revize vytvářejí nové verze datasetu, nikoli přepis původního běhu.

## Diagnostika chybějících vztahů v grafu

Samostatně přijaté osoby a objekty nezakládají vztah mezi nimi. Pokud extrakce
události nebo její revize selže, mohou v grafu zůstat izolované entity.
Průzkumník nyní zobrazuje počet přijatých událostí proti celkovému počtu
extrahovaných událostí, počet položek k revizi a neschválených identit.
Přesný důvod blokace najdeš v `reviews.json` pod `applied.events[].gates`;
modelové chyby a opravy v `stages/.../*.validation.json`.

Prompty **3.1.0** (aplikace 0.13.0) jsou nezávislé na konkrétních ukázkách,
žánru a jazyku dokumentu. Zachovávají kontrolu rolí, přesných důkazů i modality
jednotlivých tvrzení. Kontext každého kroku obsahuje jeho potřebné definice,
včetně schválených vlastních vztahů v revizi. Nejde o záruku správnosti modelu.
Starší běhy a uložené explicitní prompty se zpětně nemění. Pro nový pokus vyber
výchozí konfiguraci nebo obnov výchozí prompty a ulož novou konfiguraci.
[Rozdělení úkolů, audit a omezení](prompts.md),
[syntetická kontrola různých žánrů](../examples/prompt_regression/README.md).

Obecné události s rolemi, vztahy a strukturované návrhy nových typů jsou popsány
v [návodu obecných faktů](general_facts.md). Starší Acquisition zůstává podporována.

Revize vztahů nyní vyžaduje tři explicitní kontroly; kontext, důkazy a zachování
identit popisuje [obecná kontrola tvrzení](general_review_identity.md).
