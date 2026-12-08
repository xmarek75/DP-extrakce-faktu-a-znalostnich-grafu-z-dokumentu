# Reference dokumentů při propojování identit

Aktuální rozšíření 0.13.0 s kontextem obecných faktů, kontrolou důkazů a zachováním
rozhodnutí je popsáno v [obecné revizi a identitách](general_review_identity.md).
Následující text dokumentuje původní opravu a její experimenty.

V běhu `web-1bcfedb541424ed79cea` model vybral levou entitu z D003 a pravou
z D002, ale dodal důkazy z D001 a D002. V opravném pokusu nesoulad ponechal
a přidal obdobně chybný návrh propojení zahrady s domem. Proto validace
odmítla celý výstup identity. Původní odpovědi v `stages/collection/identity/`
zůstávají zachované, stejně jako dokončené dokumentové výsledky.

Z auditu nelze spolehlivě určit vnitřní příčinu chyby modelu. Dlouhá technická
ID, lokální `p1` opakované v každém dokumentu a obecná opravná hláška však
byly zbytečně obtížné části vstupního kontraktu.

## Oprava od verze 0.5.1

Společný modul `extraction/identity.py` používá celá pipeline i izolovaný
test identity. Před voláním modelu připraví:

- krátké dočasné reference dokumentů `source_01`, `source_02` atd.;
- zdrojový soubor, první neprázdný řádek jako popisek a celý původní text;
- u každé entity konkrétní dvojici `reference.document_id` a `entity_id`;
- generovací schéma povolující jen existující kombinace dokumentu a lokálního
  ID entity či důkazu.

Číslo dočasné reference neurčuje označení pramene. Například `source_01`
může podle stabilního pořadí technických ID odpovídat D003. Model to musí
zjistit z obsahu, nikoli odhadnout podle pořadí.

Překlad na původní ID je zaznamenán v `identity-reference-map.json`.
Aplikace jej používá pouze pro přesný překlad; nemění modelu zvolenou osobu,
objekt ani lokální ID. Syrová odpověď obsahuje dočasné reference.
Normalizovaný výstup a dataset používají původní ID. Samostatný test přidává
mapu také do `output.json`.

Při chybě opravný pokus dostane ID návrhu, obě vybrané entity včetně názvů,
seznam zdrojů dodaných důkazů a konkrétní chybějící dokument. Instrukce
zakazuje přidat nesouvisející důkaz pouze ke splnění validace. Referenční
pravidla se přidávají i k dříve uloženým vlastním identitním promptům;
ostatní části jejich zadání zůstávají zachované.

Promptová pravidla mají verzi 1.4.0. Datový model zůstává 1.4.0 a registr
1.1.0, protože persistentní formát identit ani přijímací pravidla se nemění.
Staré experimenty a jejich konfigurace se nepřepisují.

## Omezení

Platný odkaz ještě neprokazuje správnou interpretaci textu. Model může zvolit
existující, ale významově nesprávnou dvojici. Zůstávají proto kontroly typů,
důkazů z obou dokumentů, stavů entit a původní přijímací pravidla. Ani 100 %
žádnou kontrolu neobchází. Samotná shoda jména neumožňuje automatické sloučení.

Oprava nepovoluje automatické přijetí kontextových shod a neopravuje zpětně
chybná ID v původních odpovědích. Neřeší samostatné chyby extrakce, například
nedoložené místo ve výstupu entity. Izolovaný test vytváří nový výsledek;
nepřepisuje původní dataset ani jeho databázový import.

## Ověření

Devět nových Python testů ověřuje stabilní překlad, zachování původních dat,
odmítnutí neznámých referencí, typové a důkazové kontroly, konkrétní opravný
pokus a pravidla u vlastního promptu. Celkem prošlo 169 Python testů včetně
pěti testů lokální Neo4j, 16 frontendových testů a produkční build.
Monitor při selhání uvádí „Validovaný výstup nevznikl“ a odkazuje na audit.

Ověření skutečným lokálním `qwen2.5:3b` nad stejným datasetem je uloženo jako
samostatný test `web-dab9c6a4d326474da1a6`. Po jednom volání prošly reference
validací a původní ID se správně obnovila. Tento průchod ale **nepotvrdil
sémantickou správnost identit**: model navrhl Matěje z D003 s Matějem z D002
(80 %, pouze podle jména), zahradu s domem (70 %) a Olomouc s Brnem (60 %).
Poslední dvě dvojice jsou zjevně chybné; model také nesprávně označil některé
podklady za výslovné ztotožnění. Vše zůstalo `requires_review`, protože
automatické přijímání identit je v dané konfiguraci vypnuté. Žádná z těchto
identit se neimportovala ani nepřipsala k původnímu grafu.

Oprava tedy řeší předávání a validaci referencí. Pro použitelné automatické
propojování je dále nutné experimentálně ověřit sémantické rozhodování:
porovnání konkrétních dvojic, oddělené posouzení jejich důkazů a případně
jiný model. Zvýšení počtu pokusů nebo snížení přijímacího prahu tento
ověřený problém samo neřeší.
