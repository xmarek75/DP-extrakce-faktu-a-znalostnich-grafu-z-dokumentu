# Lokální webová aplikace KG Explorer

Web používá stejné validační, extrakční a importní funkce jako CLI. Není to druhá pipeline.
Rozhraní je české, podporuje světlý a tmavý režim, TXT a Markdown v UTF-8.
PDF ani automatické OCR/chunkování tato verze nezavádí.

## Spuštění na Ubuntu

Požadavky: Python 3.11+, Node.js 20.19+ nebo 22.12+, npm;
pro lokální inference Ollama, pro cloudové kroky [OpenRouter](openrouter.md).
Neo4j je potřeba pouze pro databázový import a čtení. Z kořene repozitáře:

```bash
cd prototype
python3 -m venv .venv                  # pokud prostředí ještě neexistuje
.venv/bin/python -m pip install -e '.[dev,web]'
cd web
npm ci
npm run build
cd ..
.venv/bin/python -m kg_pipeline.web
```

Otevři **http://127.0.0.1:8000**. Backend obsluhuje sestavený frontend i API.
Přesné Python závislosti z ověřeného prostředí jsou v
`requirements-web-lock.txt`; Node závislosti zamyká `web/package-lock.json`.
Pro opakování prostředí lze před instalací balíčku použít
`.venv/bin/python -m pip install -r requirements-web-lock.txt`.

OpenAPI dokumentace je na **http://127.0.0.1:8000/docs**.
Server se váže pouze na loopback a musí běžet s jedním workerem.
Při běžící jiné instanci nad stejným úložištěm start odmítne souborový zámek.

Ollama a Neo4j se konfigurují stejně jako v
[existujícím návodu](automatic_pipeline.md). Heslo čte pouze backend z lokálního
`prototype/.env` nebo prostředí; do prohlížeče se neposílá.
Pokud už služby běží, nespouštěj druhou instanci.

Pro vývoj frontend spustíš ve druhém terminálu:

```bash
cd prototype/web
npm run dev
```

Vite vypíše lokální adresu (obvykle http://127.0.0.1:5173), API proxy směřuje
na port 8000. Backend musí současně běžet. Po úpravě frontendových zdrojů je
pro obsluhu přes port 8000 potřeba znovu `npm run build`.
Pro vývoj lze nově použít `.venv/bin/python -m kg_pipeline.web --reload`:
změna Python zdrojů pak server znovu načte. Tento režim používej při vývoji
bez aktivního extrakčního experimentu, protože restart přeruší jeho běh.

### Konfigurace hlásí neznámou politiku, nepovolený klíč nebo staré typy entit

Pokud se po aktualizaci objeví například
`acceptance: Input should be 'model_review' or 'manual'` a
`confidence_threshold_percent: Extra inputs are not permitted`, případně
`entity_types: Input should be 'Person', 'PhysicalThing' or 'Place'`, stále běží
starší Python backend, který nezná novou konfiguraci. Tento server automaticky
nenačítá změny Python kódu. Po dokončení aktivních úloh jej v jeho terminálu
ukonči pomocí `Ctrl+C` a z adresáře `prototype` znovu spusť:

```bash
.venv/bin/python -m kg_pipeline.web
```

Potom obnov stránku prohlížeče. `GET /api/config/default` má vracet HTTP 200;
aktuální výchozí konfigurace obsahuje 20 kategorií a politiku `confidence_threshold`.
`GET /api/components` uvádí 21 extrakčních možností včetně volitelného Other;
`GET /api/health` uvádí verzi načteného backendu, schématu a registru.
Uložené experimenty a jejich původní konfigurace se restartem nepřevádějí
na nové schéma. Tato chyba nevyžaduje mazání dokumentů, konfigurací ani grafu.

## První průchod

1. V **Dokumentech** zvol „Načíst fiktivní ukázky“. Opakování této akce
   nezakládá druhé kopie shodných ukázek. Vlastní TXT/MD lze nahrát dávkou,
   přetažením nebo vložit jako text. Upload má limit 2 MiB na soubor,
   4 MiB na HTTP požadavek; délka pro inference má samostatný limit v konfiguraci.
2. V **Konfiguraci pipeline** nastav čtyři skutečné modelové role: entity,
   události, kontrolu tvrzení a propojení identit. U každé role lze nezávisle
   zvolit Ollamu nebo OpenRouter. Cloudový katalog se načítá přes backend,
   umožňuje vyhledávání a uvádí podporu schématu, kontext a ceny. Cloudové
   kroky jsou výslovně označeny jako odeslání vstupů externí službě.
3. Ulož konfiguraci pod názvem. Každé uložení vytváří novou neměnnou verzi.
   Presety pro historické texty a převody jsou pracovní instrukce, ne ověřené
   nejlepší nastavení. Export TOML lze předat stávajícímu CLI přes `--config`.
4. Klikni na **Spustit pipeline**, vyber dokumenty a konfiguraci. Import do Neo4j
   je výslovná volba. Bez něho je graf přístupný z uloženého snapshotu.
5. **Monitor** ukazuje matici dokumentů a kroků, vytížení jednotlivých fází
   a zvlášť kroky celé kolekce. Časy vznikají z událostí backendu; procenta se
   nesimulují. Detail úlohy obsahuje vstup, výstup, frontu, pokusy a raw odpovědi.
   Otazník u názvu kroku vysvětluje jeho skutečnou činnost. Nápověda se zobrazí
   po najetí myší, při zaměření klávesnicí nebo klepnutí; Escape ji zavře.
   Je dostupná i u dosud nespustitelných kroků. Validace dokumentu a celé
   kolekce mají samostatná vysvětlení.
6. Po dokončení otevři **Znalostní graf**. Klikni na uzel nebo hranu, případně
   vyhledej osobu a zvol ji v seznamu výsledků. V detailu přejdi na zdrojovou
   pasáž a otevři dokument se zvýrazněným ověřeným důkazem.

Výchozí referenční graf je vždy výslovně označená fiktivní, ručně anotovaná
ukázka. Není vydáván za modelový výsledek. Výběr experimentu přepíná na jeho
vlastní neměnný graf; databázový pohled je omezen na odpovídající `import_id`.

## Prompty a Component Playground

### Vizuální konfigurace pipeline

**Konfigurace pipeline → Přehled pipeline** zobrazuje dvě navazující řady:
načtení, entity, události, kontrolu tvrzení a validaci každého dokumentu;
potom propojení identit, validaci kolekce, ontologii, tvorbu grafu a volitelný
import. Na menší obrazovce se kroky řadí svisle. Přehled rozlišuje modelové
a deterministické kroky, ukazuje vybrané modely a pravidla přijetí.

Kliknutí na kartu otevře **samostatnou stránku detailu kroku** s jeho účelem,
vstupem a výstupem:

- **Načtení textu:** limit délky dokumentu.
- **Extrakce entit / událostí:** model, prompt, doplňující instrukce, parametry
  inference a pokročilý editor; u entit také aktivně hledané typy.
- **Kontrola tvrzení:** modelová nastavení a politika přijetí včetně prahu jistoty.
- **Propojení identit:** modelová nastavení, limit kontextu a samostatný práh
  přijetí identit. Ruční politika z kontroly tvrzení automatické přijetí vypíná.
- **Validace, ontologie, graf a import:** povinné kontroly, aktuální registr
  a pravidla sestavení či uložení grafu. Kroky bez dalších parametrů to výslovně
  uvádějí. Import se zapíná až při spuštění konkrétního běhu.

Tlačítka **Předchozí krok / Další krok** umožní projít celou pipeline.
**Zpět na pipeline**, odkaz **Všechny kroky pipeline** i tlačítka historie
prohlížeče zachovají změny při přechodu mezi přehledem a detaily. Každý detail
má vlastní adresu, například `/#settings?step=document%3Aentities`.
Obnovení stránky neuložený návrh zahodí a přímá adresa načte výchozí konfiguraci.
**Uložit novou verzi**
v přehledu i v detailu ukládá celou konfiguraci; teprve tuto verzi lze vybrat
pro experiment a exportovat do TOML. Detail modelového kroku nabízí také
**Otestovat krok** se současným návrhem, bez nutnosti předchozího uložení.

Záložka **Plánování a limity** obsahuje společnou adresu místní Ollamy,
souběh, timeouty, opakované pokusy a chování při chybě dokumentu. **Verze
promptů** zachovávají historii; použití starší verze otevře odpovídající krok.
Datový formát konfigurace ani způsob vykonávání pipeline se tím nemění.

Jednoduchý editor nabízí inference parametry, aktivně hledané typy entit
(20 kategorií včetně `Person`, `Organization`, `Building`, `Place`; viz
[přehled typů](entity_types.md)) a doplňující instrukce. Pokročilý editor mění
instrukce úkolu. Povinná systémová pravidla, JSON schéma, kontroly referencí
ani ověřování důkazů tím nelze vypnout. Dokument se předává jako oddělená
uživatelská datová zpráva; ochrana promptem sama není důkaz odolnosti modelu.

„Testovat konfiguraci“ otevře izolovaný test konkrétní role s náhledem přesně
sestaveného systémového promptu, schématu, vstupu a inference parametrů.
Test se ukládá automaticky jako experiment. Porovnání dvou uložených testů
nebo běhů je v Historii; ukazuje modely, verze promptů, časy, počty a rozdílné
záznamy. Počty nejsou metrikou správnosti; precision/recall/F1 nejsou zatím
počítány. Porovnání lokálních ID je strukturální a nemusí zachytit sémanticky
shodné extrakce s jinak přidělenými ID.

Dokončený samostatný test má v **Pipeline monitoru** hned pod souhrnem sekci
**Výsledek komponenty** s přehledem, záložkou **JSON** a odkazem **Stáhnout
výstup JSON**. Zobrazuje celý uložený `output.json`, tedy také `source`,
`text` a `document` pro další dokumentový krok. Pod výsledkem zůstává seznam
úloh s detaily vstupů a auditem. Test komponenty nezobrazuje prázdnou tabulku
dokumentů ani čekající kroky celé kolekce; tyto kroky se samy nespouštějí.
Pro výsledek již dokončeného testu není potřeba opakovat inferenci.

Playground spouští také deterministické kroky samostatně. Přijímá:

- Načtení/Entity: `{"source":{"id":"test","source_file":"test.txt","synthetic":true},"text":"…"}`.
- Události/Revize/Validace dokumentu: navíc `document` podle ukládacího schématu.
- Identity/Validace kolekce/Ontologie/Graf/Import: `{"dataset":{…},"texts":{"document_id":"původní text"}}`.

Režim **Mezivýsledek** sestaví tento vstup z uloženého běhu. Výstup můžeš
předat následujícímu kroku jako JSON. Události a revize potřebují předchozí
extrakci; samostatné spuštění ji automaticky znovu nevolá. Mapování ontologie
zobrazuje skutečný schválený registr; normalizace názvů je součást extrakce
entit a nemá předstíraný samostatný modelový krok.

V detailu úlohy je **Zopakovat pouze tento krok**. Vzniká nový izolovaný
experiment z uložených vstupů, bez automatického přepisování navazujících
výsledků. Celý běh lze zopakovat také po odstranění dokumentu z knihovny:
zdrojem jsou jeho neměnné kopie. Nedokončené vstupy, které se nestihly uložit,
nelze zrekonstruovat.

## Plánování a životní cyklus

- Jeden backend přijme nejvýše jeden aktivní experiment (pipeline nebo test).
  Opakování stejného `request_key` vrátí existující úlohu. Server neblokuje
  HTTP požadavky dlouhou inferencí.
- Dokumenty mají samostatné řetězce závislostí ve frontě `ThreadPoolExecutor`.
  Po dokončení kroku může dokument ihned pokračovat; nečeká na dokončení
  celé jiné pipeline. Nový výchozí profil používá až 8 dokumentových workerů.
- Výchozí souběh je **8** požadavků celkem, s limity **Ollama 1 / OpenRouter 8**.
  Atomická rezervace kapacity a sdílené pauzy Retry-After oddělují poskytovatele.
  Nastavení i postup pro starší sériové konfigurace popisuje
  [plánování a limity](scheduling.md). Systém neměří VRAM ani automaticky nepředpokládá zrychlení.
  `keep_alive=5m` umožňuje znovupoužití načteného modelu; plánovač neslibuje
  optimální pořadí přepínání vah. Limity se vztahují k tomuto procesu,
  nikoli k jiným klientům stejné Ollamy.
- Globální Entity Resolution čeká na všechny dokumentové úlohy a pracuje
  s explicitní kolekcí úspěšných dokumentů. Identitní návrhy standardně zůstávají
  k revizi; automatické přijetí má samostatný volitelný procentuální práh.
  Překročení kontextu se zaznamená; text se tiše neořezává.
- Web pokračuje při chybě jednotlivého dokumentu; ostatní výsledky zachová.
  CLI má ve výchozí konfiguraci původní chování: první chyba běh ukončí.
  `continue_on_document_error` umožňuje tuto politiku výslovně změnit.
- Stav i hotové výsledky jsou trvalé. Po tvrdém restartu se rozpracované webové
  úlohy označí `interrupted`; nepředstírají další běh ani se automaticky
  nespustí podruhé. Běžné ukončení serveru požádá aktivní běh o zastavení a
  počká na uvolnění jeho workerů.

### Zastavení běhu

Od verze 0.6.0 lze běžící pipeline i samostatný test ukončit tlačítkem
**Zastavit běh** v monitoru; tlačítko je také u výsledku testu v Playgroundu.
Po kliknutí se zobrazí **Zastavuje se** a nakonec **Zastaveno**. Zastavení
nevyžaduje čekat na celou odpověď modelu: klient přeruší otevřené HTTP
požadavky tohoto běhu, uvolní čekající fronty a nespustí další modelové pokusy.
Ostatní klienty Ollamy ani její proces tím nevypíná.

Vstupy, hotové mezivýsledky, syrové odpovědi a audit zůstávají zachované.
Pokud některé dokumenty dokončily celý řetězec až po validaci, uloží se
dataset a plán grafu této dokončené podmnožiny. Rozpracované dokumenty
zůstávají pouze v mezivýsledcích, nevydávají se za dokončené. Běh nebo dostupný
krok lze zopakovat jako nový experiment. Zastavení a čas požadavku jsou
zaznamenány ve stavu úlohy a v auditu.

Nový běh je možné spustit až po uvolnění všech úloh předchozího běhu.
Připojování HTTP může doběhnout do krátkého připojovacího timeoutu (nejvýše
3 sekundy). Již běžící atomická transakce Neo4j se nechá dokončit; její
případně uložená data se zpětně nemažou. Ostatní krátké lokální operace se
zastavují na hranicích kroků. U jiného backendu bez podpory přerušení může
zastavení čekat na návrat jeho aktuálního volání.

API: **POST `/api/runs/{id}/cancel`**. Požadavek je idempotentní. SSE monitor
zůstává připojený během `cancelling` a končí až při `cancelled`; zastavený běh
zůstává v historii. Staré CLI audity nejsou webovým backendem řízené a toto
tlačítko pro ně není dostupné.

## Plocha znalostního grafu

Průzkumník využívá celou dostupnou šířku stránky a plocha grafu má výšku podle
velikosti okna. Postranní detail se otevře až po výběru uzlu nebo vztahu;
tlačítkem **Zavřít detail** jej lze opět skrýt.
Tlačítko **Zvětšit graf** otevře průzkumník přes téměř celé okno. Filtry,
přibližování a důkazy zůstávají dostupné. Zpět se vrátíš tlačítkem
**Zmenšit graf** nebo klávesou **Escape**. Změna velikosti nic neextrahuje
ani nemění uložená data.

## Revize, identity a vlastní ontologie

Od verze 0.5.1 dostává identitní model krátké dočasné reference dokumentů a
omezený seznam existujících referencí. Původní ID se zachovávají v datasetu;
překlad i přesná diagnostika chyb jsou auditované. Podrobnosti a omezení
popisuje [oprava referencí identit](identity_references.md).

Přijatá totožnost vytváří v průzkumníku jeden kanonický uzel pomocí tranzitivního
uzávěru `SAME_ENTITY_AS`. Jména nikdy nerozhodují o sjednocení. Zůstávají
všechny původní uzly, varianty názvu, dokumenty a důkazy. Nejednoznačný Matěj
z Olomouce zůstává samostatně. Role převodu čerpají důkazy ze zdrojové události,
nikoli z pouhé existence účastníka. Vlastní přímé vztahy nesou své vlastní důkazy.

Stránka **Revize návrhů** umožní přijmout/zamítnout identitu i konkrétní extrakci.
U entit, událostí, vztahů, identit a kandidátů zobrazuje uložený odhad modelu
v procentech. Starší výsledky bez něj mají text „Jistota modelu neuvedena“.
V **Konfigurace pipeline → Přehled pipeline → Kontrola tvrzení** vyber politiku
„Automaticky od zvoleného prahu jistoty“ a nastav hranici pro extrakce.
Spojování identit má samostatný přepínač a práh v detailu **Propojení identit**;
ruční režim vypíná obě
automatizace. Nastavení ulož jako novou verzi a vyber ji při dalším spuštění.
Starší běhy se automaticky nepřehodnocují. Procenta jsou nekalibrované odhady,
nikoli změřená pravděpodobnost správnosti; všechny povinné kontroly zůstávají.
Viz [význam skóre a pravidla přijetí](confidence_review.md).

Zadej kontrolujícího; u extrakce také důvod. Nelze přijmout událost s odmítnutým
účastníkem, ztracenou přibližností datace nebo negovanou modalitou. Odmítnutí
entity vrátí závislé přijaté události a identity k revizi.

Každé rozhodnutí vytváří `revisions/<revision>/dataset.json`, nový plán grafu
a audit rozhodnutí. Původní `dataset.json` ani již importovaná verze se
nepřepisuje. Graf má výslovný výběr původního či revidovaného snapshotu.
**Importovat tuto verzi** uloží revidovaná data pod novým `import_id` do Neo4j.

Schválení nového typu je oddělené od přijetí tvrzení. Formulář vyžaduje definici,
doménu, obor hodnot, směr a lidský záznam kontroly CIDOC CRM a duplicit;
podobné standardní vztahy jsou dostupné k porovnání. MVP neprovádí automatické
sémantické vyhledávání v celé CIDOC CRM. Schválený typ se ukládá pod `urn:dp:`
do verzovaného vlastního registru. Neschválené návrhy nikdy nejsou nové hrany.

Současné rozšíření **1.2.0** přidává volitelné `custom_registry` a dokumentové
`relations`: typ, dva lokální koncové body, assertion, důkazy a aplikační stav.
Pro toto malé rozšíření jsou koncovými typy `Person` a `PhysicalThing`.
Existující soubory 1.0/1.1 zůstávají podporované a prázdná nová pole se do jejich
serializace nepřidávají, aby zůstaly zachované původní fingerprinty.

Při dalším webovém zpracování se schválené definice přiloží do konfigurace,
promptu a schématu extrakce vztahů. Návrh vztahu musí projít vlastní modelovou
revizí a deterministickou kontrolou typu, domény/oboru, koncových bodů a důkazů.
Schválení samotného starého textového kandidáta bez koncových bodů nevytvoří
hranu. TOML export obsahuje snapshot vlastních definic pro další použití v CLI.

## Uložená data a API

```text
prototype/web-data/
  documents/       # knihovna zdrojů pod generovanými ID
  configs/         # neměnné pojmenované konfigurace
  prompts/         # obsahově identifikované verze promptů
  jobs/            # trvalý stav webových úloh
  ontology/        # lidská rozhodnutí o vlastních typech
  inputs/          # vstupní manifesty webových běhů
prototype/runs/<run_id>/
  run.json, config.json, input.json, registry.json, ...  # dosavadní formát
  events.jsonl             # strukturované změny stavu
  tasks/<scope>/<stage>.json  # trvalé snapshoty úloh
  documents/*.entities.json, *.events.json, *.review.json  # znovupoužitelné vstupy
  output.json              # výstup izolovaného experimentu
  revisions/               # neměnné lidské revize
```

Původní CLI běhy se načítají z `runs/`. Starší běhy bez telemetry mají dostupný
původní audit, nikoli vymyšlené historické časy jednotlivých fází.
Web prohledává nejvýše 500 položek historie a vrací nejvýše 2 000 odkazů
na artefakty jednoho běhu. Graf standardně zobrazí nejvýše 300 uzlů, API umožňuje
1 000. Neo4j pohled načte nejvýše 10 000 uzlů jednoho importu pro konzistentní
projekci identit; větší import odmítne s doporučením použít omezený snapshot.

Hlavní REST skupiny: `/api/documents`, `/api/configs`, `/api/prompts`,
`/api/models`, `/api/components/preview`, `/api/components/run`, `/api/runs`,
`/api/runs/{id}/events` (SSE), `/api/runs/{id}/retry-stage`, `/api/graph`,
`/api/runs/{id}/source/{doc}`, `/api/runs/{id}/identity-review`,
`/api/runs/{id}/record-review`, `/api/ontology/review`.
Detaily a vstupní modely jsou v OpenAPI dokumentaci.

Volitelné proměnné: `KG_PROJECT_DIR`, `KG_WEB_DATA`, `KG_RUNS_DIR` umožní
oddělit pracovní či testovací úložiště. Při prvním spuštění jsou adresáře
vytvořeny lokálně a nejsou verzované. Aplikace nemá veřejnou autentizaci;
nenasazuj tento vývojový server na veřejné rozhraní.

## Testování

```bash
cd prototype
.venv/bin/python -m pytest
# Ověření s lokální Neo4j; používá nové namespaces a nic nemaže:
KG_RUN_INTEGRATION=1 .venv/bin/python -m pytest tests/test_integration.py
cd web
npm test
npm run build
# Jednorázová příprava testovacího prohlížeče:
npx playwright install chromium
# Proti již spuštěné aplikaci, ideálně s oddělenými KG_WEB_DATA/KG_RUNS_DIR:
npm run test:e2e
```

Testy prohlížeče vytvářejí fiktivní dokument a konfiguraci. Test historického
monitoru se přeskočí, pokud testovací úložiště nemá dokončený běh. Pro testy
API a orchestrace se inference nahrazuje lokálním deterministickým backendem.
Skutečný modelový průchod má vlastní audit a není požadavkem běžných unit testů.

Konkrétní ověření při implementaci je zaznamenané v
[protokolu ověření](web_verification.md).

### Proč mohou v grafu chybět vztahy

Nad grafem je uvedeno, kolik vytěžených událostí bylo přijato, kolik čeká
na revizi a kolik propojení identit není potvrzeno. Počet vytěžených událostí
není zárukou úplnosti vůči původnímu textu. Samostatná přijatá entita může
zůstat bez hran, pokud odpovídající událost neprošla kontrolou.

U původního testovacího běhu `web-0712f2e4e3eb45a7b789` byly přítomné chyby
modelu: u prodeje se nabyvatel rovnal převodci a u koupě zahrady se přenesla
nejistota z jiné věty. Proto hlavní graf obsahoval jen jeden ze tří převodů.
Původní data se neopravují přepsáním. Výchozí prompty 1.1.1 a opravná kontrola
rolí platí pro nová spuštění; uložený preset s vlastním textem promptu zachová
svou původní verzi, dokud jej výslovně nezměníš.

### Místa a pojmenované objekty od verze 0.4

Aktivní typy nově zahrnují `Place`; dům a město se extrahují samostatně.
Doložená poloha se ukládá jako standardní P53 a v grafu má popisek
„Doložená poloha“. Rozšíření používá schéma 1.3.0 a registr 1.1.0;
starší schémata 1.0–1.2 jsou nadále podporovaná. Schválené vlastní vztahy
mohou v nové verzi používat i Place jako koncový typ. Podrobnosti, omezení
a konkrétní nový výstup popisuje [návod k místům a identitám](places_and_identities.md).
