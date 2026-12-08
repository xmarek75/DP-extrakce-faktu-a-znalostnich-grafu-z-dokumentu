# Protokol ověření webové aplikace

Datum: **19. 11. 2026**. Ověřeno na Ubuntu, Python 3.12, Node.js 22.22.0,
Chromium 159 přes Playwright. Závislosti zachycují `requirements-web-lock.txt`
a `web/package-lock.json`. Všechna použitá dokumentová data jsou fiktivní.

## Automatizované kontroly

- `KG_RUN_INTEGRATION=1 .venv/bin/python -m pytest -q`: **113 úspěšných testů**,
  včetně čtyř testů se skutečnou Neo4j. Testy vytvářejí vlastní namespaces a
  neodstraňují ani nepřepisují existující data.
- `npm test`: **8 úspěšných frontendových testů** — Unicode offsety, odmítnutí
  chybné pozice důkazu, bezpečné zobrazení HTML jako textu, stavy, přehled výsledků,
  ovládání dialogu a rozlišení vnořené datace při porovnání experimentů.
- `npm run test:e2e`: **3 úspěšné scénáře v Chromiu** — vložení dokumentu,
  čtení, uložení konfigurace, mobilní navigace bez přetečení; referenční graf,
  výběr sjednocené osoby, význam konkrétní hrany a zvýrazněný důkaz; historický
  monitor s načtením raw požadavku a zachováním stavu po obnovení stránky.
- `npm run build`: TypeScript i produkční sestavení prošly.
- `git diff --check`, `python -m compileall` a `pip check`: bez zjištěných chyb.

API testy zahrnují uploady, limity, cestu souboru, místní Origin/Host,
potvrzení odstranění, ochranu aktivního dokumentu, neměnné konfigurace,
TOML roundtrip, prompty, historii, SSE snapshoty, artefakty, oddělené komponenty,
revize identit i extrakcí, restart, duplicitní spuštění, souběh a bariéru kolekce,
omezení inference, izolaci chyb a vlastní schválené typy. Kontroluje se také
atomické zveřejnění hotového JSON při zachování zákazu přepsání auditu.

V ověřeném prostředí vypisuje Starlette jedno upozornění na budoucí změnu
klienta používaného v `TestClient`. Testy i běžný server fungují; nejde o chybu
výsledků. Varování Playwrightu o `NO_COLOR` se týká pouze formátování terminálu.

## Skutečné služby a model

Místní Ollama hlásila verzi **0.40.16**, dostupný model **qwen2.5:3b**.
Neo4j byla dostupná s konfigurací z lokálního `.env`, která se nezveřejňuje.

Přes webové API byly načteny tři existující fiktivní dokumenty a spuštěna
celá pipeline s třemi dokumentovými workery a limitem **1 LLM požadavku**.
Běh **web-0712f2e4e3eb45a7b789** vytvořil:

| Výsledek | Počet |
|---|---:|
| Úspěšně zpracované dokumenty | 3 |
| Přijaté lokální entity | 9 |
| Přijaté události | 1 |
| Události vyžadující revizi | 2 |
| Návrhy identit vyžadující revizi | 1 |
| Uzly plánu včetně importního markeru | 22 |
| Hrany plánu | 29 |

Extrakční část trvala **479,301 s**. Audit uvádí 32 566 vstupních a 3 256
výstupních tokenů souhrnně za všechny pokusy. Cena hardwaru a elektřiny nebyla
měřena. Import do Neo4j prošel a `/api/graph` načetl příslušný graf jak ze
snapshotu, tak z databáze. Dvě události zůstaly k revizi; kvůli demonstraci
nebyla oslabena přijímací pravidla. Počty neprokazují historickou pravdivost
ani přesnost modelu.

Tento plný běh vznikl během implementace před zavedením volitelné vrstvy 1.2.0;
jeho audit proto správně zachovává tehdejší `pipeline_version=0.2.3`.
Ve finální verzi 0.3.0 se skutečným modelem prošlo také samostatné spuštění
kontroly tvrzení z uloženého mezivýsledku: **web-c07f29f170ef4d51a982**.
Vrstvu vlastních vztahů 1.2.0 ověřily deterministické modelové náhrady a skutečný
Neo4j import s vlastními důkazy a opakovaným importem bez duplicit.

Přímý test SSE přes lokální Uvicorn a skutečné HTTP spojení s řízenou náhradou
inference ověřil, že snapshot **running** dorazil ještě před dokončením práce;
po uvolnění výpočtu přišel **complete**. Test tím ověřuje streamování, nikoli
pouze načtení celé odpovědi po skončení.

## Rozsah a neověřené varianty

- Nebyl měřen přínos paralelní inference na více GPU ani při limitu LLM > 1.
  Souběžné požadavky a limity se ověřují řízenými testy; skutečný modelový
  běh používal konzervativní limit 1.
- Nebyl proveden celý nový reálný LLM běh s ručně schváleným vlastním typem.
  Jeho kontrakty, následná revize, evidence i databázový import jsou pokryté testy.
- Neproběhla kvalitativní evaluace precision/recall/F1, test skutečných
  historických pramenů ani vyhodnocení OCR/HTR.
- PDF, cloudoví poskytovatelé, veřejný provoz, distribuované workery a okamžité
  přerušení rozběhnutého inference požadavku nejsou součástí této implementace.

## Náhledy skutečného rozhraní

Monitor dokončeného skutečného modelového běhu:

![Pipeline monitor se skutečnými časy](images/web-monitor.png)

Přechod z vybrané hrany na přesný zdrojový důkaz ve fiktivním referenčním dokumentu:

![Zdrojový dokument se zvýrazněnou pasáží](images/web-evidence.png)

## Kontrola chybějících vztahů — 20. 11. 2026

Kontrola původního běhu ukázala skutečné chyby modelu: prodej roku 1524 měl
stejné ID nabyvatele a převodce a koupě zahrady byla označena jako nejistá,
ačkoli údajnost v dokumentu patří větě o přátelství. Revizní model obě extrakce
mylně označil jako podporované; Python je zablokoval v přijímacích kontrolách.
Původní dokončení a průchod testů tedy neprokazovaly správnost extrakce.

Doplněno: opravný pokus pro totožné účastníky v extrakci událostí, výchozí
prompty 1.1.1 s důrazem na role a lokální modalitu a přehled vynechaných návrhů
nad grafem. Cílené ověření: **58 backendových testů**, **9 frontendových testů**
a produkční sestavení prošly. Přijímací pravidla pro nejistá tvrzení se neoslabují.

Skutečný celý nový běh `20261120T004522Z-f578cbb0` vytvořil správně první dva
převody včetně prodeje Anně. Zastavil se při extrakci entit třetího dokumentu:
model opakovaně odkazoval z obj2 na neexistující důkaz. Výstupy a oba nevalidní
pokusy zůstávají uložené. Tento běh se nepovažuje za úspěšný průchod kolekcí.

Následný diagnostický experiment **20261120T005341Z-reused-stages-1db505**
znovu použil skutečné úspěšné výstupy prvních dvou dokumentů a dříve validované
entity třetího dokumentu. Znovu se skutečně volala extrakce událostí a revize
u třetího dokumentu a návrhy identit pro kolekci. Nečte se reference.json;
texty a důkazy se znovu validují. `reused-stages.json` a `experiment-script.py`
v adresáři tohoto běhu zachycují zdroje a postup. Nejde o nové úplné měření
celé pipeline a jeho čas ani tokeny nelze přímo porovnávat s úplným během.

Výsledek: **9 přijatých entit, 2 přijaté převody, 1 převod ke kontrole a
2 návrhy identit**. Graf obsahuje 8 přijatých hran převodů a času. Model stále
nesprávně označuje koupi zahrady za uncertain; změna promptu tuto chybu
neodstranila spolehlivě. Nový experiment nebyl importován do Neo4j. Původní
experiment ani jeho databázová verze se nepřepisovaly.

## Místa a propojení domu — 20. 11. 2026

Verze 0.4.0 doplnila Place/E53 a standardní P53 do celé cesty extrakce,
validace, revize, importu a zobrazení. Prošly všechny **131 backendové testy
(včetně pěti testů skutečné Neo4j)**, **10 frontendových testů**, build a nový
Chromium test domu s Brnem a jeho textovým důkazem.

Skutečný lokální model vytvořil a následně při revizi přijal Brno a vztah polohy.
Výsledný snapshot `20261120T011516Z-house-and-place-8f6964` znovu využívá dřívější
převody a obsahuje uživatelem požadované, výslovnou větou D002 doložené spojení
domu. Není to nové měření celé pipeline a nebyl automaticky importován do Neo4j.
Podrobnosti, zdrojové běhy a screenshot jsou v [návodu k místům a identitám](places_and_identities.md).

## Procentuální jistota a prahy — 20. 11. 2026

Verze 0.5.0 zavádí volitelné skóre modelu, přijímání podle prahu a samostatné
volitelné pravidlo pro identity. Schéma 1.4 zachovává otisky starších datasetů.
Prošlo **160 Python testů včetně pěti testů lokální Neo4j**, **11 frontendových
testů**, produkční build a **dva Chromium testy** nastavení/exportu prahů a
zobrazení procent v revizích. Ruční schválení podprahového záznamu zachovává
jeho původní modelové skóre i původní neměnný snapshot.

Skutečný lokální model byl ověřen jednou revizí fiktivního D001; výstup
obsahoval 100 % u všech čtyř záznamů. Nevzniká tím žádné měření kalibrace.
Prohlížečové příklady 95/80/96 % pocházejí z označených syntetických testů.
Přesný audit a omezení popisuje [dokumentace jistoty](confidence_review.md).

## Viditelný výsledek samostatného testu — 20. 11. 2026

Monitor nyní u samostatné komponenty načítá a přímo zobrazuje její uložený
`output.json` v sekci Výsledek komponenty. Nabízí přehled, úplný JSON a jeho
stažení. Prázdná dokumentová matice, údaj „0 z 0 dokumentů“ a nespouštěné
kroky celé kolekce se u komponenty nezobrazují; audit úloh zůstává dostupný.
Zobrazení celé pipeline se zachovalo.

Prošlo **15 frontendových testů**, z toho čtyři nové pro dokončenou komponentu,
běžící test, nedostupný výstup a zachování celé pipeline; prošel produkční
build. Chromium přímo na portu 8000 ověřil běh
`web-a06569ef30694efcac33`: dvě uložené události ve stavu `requires_review`,
úplný JSON se `source`, `text`, `document`, HTTP 200 u původního artefaktu a
přepnutí zpět na celou pipeline bez chyb prohlížeče. Nebyla opakována inference
ani měněn původní výsledek. Snímek je v
[images/web-component-result.png](images/web-component-result.png).

## Identitní reference a diagnostika — 20. 11. 2026

Verze 0.5.1 zavádí krátké modelové reference, omezené schéma platných odkazů,
auditovanou mapu na původní ID a konkrétní diagnostiku pro opravný pokus.
Prošlo **169 Python testů včetně pěti testů lokální Neo4j**, **16 frontendových
testů**, produkční build a Chromium kontrola zobrazení původně selhaného kroku.

Skutečný izolovaný test `web-dab9c6a4d326474da1a6` nad stejnými uloženými
výsledky už prošel kontrolou referencí na první pokus. Model však navrhl
také věcně chybné dvojice zahrada–dům a Olomouc–Brno. Žádné propojení nebylo
přijato ani importováno. Technické zlepšení tedy není dokladem správnosti
entity resolution. Podrobný výsledek a omezení jsou v
[dokumentaci referencí](identity_references.md).

## Nápovědy kroků monitoru — 20. 11. 2026

Otazníky vysvětlují všech devět druhů kroků v tabulce, přehledu pipeline,
krocích kolekce, výsledku samostatné komponenty i detailu úlohy. Popisky
odpovídají implementaci, rozlišují modelové a technické úkony i oba rozsahy
validace. Otevření nápovědy samo nespustí ani neotevře příslušnou úlohu.

Prošlo **18 frontendových testů** a produkční build. Chromium na portu 8000
ověřil hover, fokus, Escape, přehled pipeline, neaktivování kroku a umístění
tooltipu v obrazovce při rozměrech 1440 × 1000 a 390 × 844. Nápověda není
oříznutá posouvatelnou tabulkou. Snímek je v
[images/web-step-help.png](images/web-step-help.png).

## Zastavení pipeline a testu — 20. 11. 2026

Verze 0.6.0 přidává řízené zastavení, API `/api/runs/{id}/cancel` a stavy
`cancelling`/`cancelled`. Přeruší otevřená HTTP spojení vlastního běhu,
odblokuje fronty workerů a zachová dokončené dokumenty i audit. Běh skončí
teprve po uvolnění workerů; již rozběhlá atomická databázová operace se nechá
dokončit. Ovládání je v monitoru i testovacím Playgroundu.

Prošlo **178 Python testů včetně pěti testů lokální Neo4j**, **20 frontendových
testů** a produkční build. Nové testy ověřují zrušení před HTTP odpovědí i
uprostřed jejího těla na skutečném TCP spojení, fronty dokumentů, zachování
dokončeného dokumentu, zastavení ještě nezačatého běhu, opakované požadavky,
ukončení SSE a bezpečné dokončení již rozběhlého importu.

Chromium ověřil zastavení tří fiktivních dokumentů přes skutečný Ollama HTTP
klient s lokální pomalou testovací službou. Po kliknutí se čekající spojení
odpojilo a stav přešel na `cancelled` přibližně za sekundu; další modelové
volání se nespustilo. Nový lokální test poté úspěšně dokončil práci. Nešlo
o další generování skutečným LLM a uživatelův běžící model nebyl tímto testem
zatížen. Snímek je v [images/web-pipeline-cancelled.png](images/web-pipeline-cancelled.png).
