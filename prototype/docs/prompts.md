# Prompty jednotlivých kroků

Od aplikace **0.15.2** jsou výchozí prompty ve verzi **4.1.1**. Definice jsou
v `src/kg_pipeline/extraction/prompts.py`. Instrukce nepředpokládají český
historický text, konkrétní jména, roky ani tematiku demonstračního datasetu.
Obecnost je návrhová vlastnost; přesnost na různých žánrech je nutné měřit.

Verze 4.1.1 výslovně doplňuje do povinného kontraktu alespoň jednu doloženou
stranu Acquisition, i při negaci. Obě strany `null` byly již nevalidní v ukládaném
schématu; nyní je odmítne přímo extrakční model s ID události a konkrétním
návodem pro opravný pokus. Nedoložený účastník se nesmí doplnit z jiného převodu.
Kontrakt se připojuje i ke starším uloženým a alternativním obecným promptům.
Ukládané schéma ani podmínky přijetí se nemění.

Vedle výchozích promptů existuje samostatná konfigurace
**Obecné prompty 1.0 – kompatibilní s aplikací**, upravená z uživatelem
dodaného obecného návrhu. [Texty, export a rozdíly oproti výchozímu profilu](../prompts/general-v1/README.md).
Nemění výchozí instrukce ani modely a zachovává oba prahy 70 %.

Verze 4.1.0 rozšiřuje kontrolu pokrytí v kroku `events` na všechny nynější
schválené vzory událostí a skupiny vztahů. Vedle převodů výslovně uvádí
narození, úmrtí, výrobu, tvorbu, pohyb, předání do držby, vstup a odchod ze
skupiny, setkání, sňatek, pracovní působení i další doložené činnosti.
Kontroluje také samostatné vazby osob, míst, věcí a informačního obsahu.
Výčet není kvóta; rozhodují důkazy a aktivní registr. Povolání připomíná jako
vazbu osoby k pojmu povolání. Kontrola duplicit se vztahuje na všechny události.
Schéma, podmínky přijetí a modely se touto změnou nemění. Zlepšení pokrytí
skutečného modelu musí ověřit samostatný experiment.

Verze 4.0.0 ruší volné textové `candidates` v nové extrakci. Generovací
schéma i validátor přijímají jen `events`, `relations` a `evidence` a odmítnou
pole `candidates` i jako prázdný seznam. Povinné instrukce tento kontrakt
přidávají také ke starším uloženým promptům. Doporučené je přesto obnovit
výchozí prompt, aby vlastní instrukce neobsahovaly protichůdné pokyny.

Nejistota a připsání patří do `assertion` a přesného důkazu; chybějící
volitelné role či čas zůstávají `null`. Strukturované návrhy neznámých typů
s definicí stále vyžadují revizi. Nelze-li fakt vyjádřit validně s dostupnými
entitami, model nesmí vymyslet chybějícího účastníka. Zákaz textové větve
nezaručuje úplnost extrakce ani přijetí každého strukturovaného záznamu do grafu.
Ukládané schéma 1.8.0 zachovává čtení archivních kandidátů; starší experimenty
se nepřepisují. `candidates.json` zůstává názvem celého auditního snapshotu
před revizí. Následující popis verzí 3.x dokumentuje předchozí změny.

Verze 3.2.0 reaguje na ruční kontrolu experimentu
`web-a9377ff005f04527b39c`: vynechanou instituci příjemce, obrácené role darování,
duplicitní pádové tvary míst, opakované události a ukládání podporovaných
informací jen do kandidátů. Instrukce nepřebírají konkrétní jména ani očekávaná
ID ze sady D004–D006.

- Entity před odevzdáním kontrolují pokrytí výslovných účastníků podle rolí,
  včetně konkrétních institucí bez vlastního jména. Odlišují instituci,
  zástupce, budovu, obsah a fyzické exempláře; gramatické varianty stejného
  referenta nevytvářejí další identitu.
- Události ověřují směr daru, skutečného příjemce a převodce, dostupnost
  schváleného vztahu či vzoru události, duplicity a dosah negace.
  Ve verzi 3.x měl textový kandidát popsat chybějícího referenta; ve 4.0.0
  tato výstupní větev neexistuje.
- Polohy bez doložené datace platnosti zůstávají bez času. Místní výraz
  se nevkládá do časového pole.
- Revize má zamítnout prohozené role a zachovat soulad rozhodnutí,
  dílčích kontrol a skóre. Nejistota děje sama nezpochybňuje doložení zmíněné entity.

Schéma ukládaného meziformátu, registr a podmínky importu se nemění. Revize nadále pouze posuzuje
existující záznamy; automatické doplňování entit nebo opravná smyčka nejsou
součástí této změny. Instrukce pro kontrolu úplnosti samy nedokazují úplnost výstupu.

Verze 3.2.1 doplňuje rozlišení výstupních tvarů a kontrolu, že původní datace
je doslovně přítomná v důkazu konkrétního záznamu. Validační chyba datace nově
uvádí dokument, ID události/vztahu, časový výraz a použité evidence_ids. Stejná
kontrola nadále odmítá stejná nevalidní data; podrobnější zpráva pomáhá opravnému
pokusu najít konkrétní vadný záznam.

Verze 3.2.2–3.2.5 upravují také kontext a konkrétní generovací schéma:

- `registry.relationships` v extrakci událostí obsahuje jen vztahy, které
  mohou být výstupem `relations`. Technické hrany rolí a času vytváří aplikace;
  význam účastníků zůstává v definicích událostí a instrukcích pro Acquisition.
- Události upřednostňují pokrytí hlavních dějů. Opravný požadavek připomíná
  zachování ostatních podpořených záznamů, aby oprava neztratila jiný fakt.
- Pole referencí při generování dostávají enum existujících ID. U Acquisition
  se strany omezí na aktéry a předmět na fyzické entity. Bez dostupných aktérů
  nebo fyzických předmětů se tento tvar vůbec nenabízí; obecné události zůstávají
  dostupné. Bez entit jsou seznamy událostí a vztahů omezeny na prázdné.
- Nové vztahy mají při generování ID s prefixem, který se nepřekrývá
  s existujícími vztahy dokumentu. Model tak nemůže omylem přepsat starý vztah
  pod stejným ID. Původní vztahy zůstávají zachované; validace kolizí se neruší.
- Prompty a revize zdůrazňují, že nosič musí nést právě vybraný obsah.
  Jiný předávaný rukopis není náhradou chybějícího exempláře dohody.

Omezení referencí brání části strukturálních chyb při generování, nikoli
záměně dvou existujících entit stejného typu nebo vynechání děje. Kontrola
referencí a modelová revize proto zůstávají potřebné.

## Rozdělení odpovědnosti

| Krok | Úkol a předaný kontext |
| --- | --- |
| `entities` | Všechny doložené entity z `active_entity_types`; definice pouze aktivních kategorií. Vztah polohy je povolen jen při aktivním fyzickém typu a Place. Konkrétní entity lze získat i z dokumentu bez převodu vlastnictví. |
| `events` | Existující entity bez předchozích stavů a skóre, jejich důkazy, dosavadní vztahy, schválené typy událostí s definicemi rolí a povolené vztahy. Neznámé významy může zachovat jako strukturované návrhy. Role se určují podle významu textu, včetně zastoupení a svědků. Aplikace zachová původní důkazy a vztahy; model vrací nové. |
| `review` | Text, extrakce bez předchozích stavů/skóre a definice použitých typů i schválených vlastních vztahů. Kontrola věrnosti konkrétních důkazů, nikoli historické pravdivosti. Vrací právě jedno rozhodnutí pro každý záznam. |
| `identity` | Texty, entity, existující důkazy a definice porovnávaných kategorií. Jen doložené dvojice stejného typu z různých dokumentů. Dočasné reference nejsou čísla pramenů. Shodné jméno nestačí. |

Načtení, validace, sestavení grafu a import jsou deterministické kroky, nemají
vlastní LLM prompt. Technické hrany `SUPPORTED_BY`, `FOUND_IN` a `SAME_ENTITY_AS`
nepatří do seznamu vztahů určených k extrakci modely pro entity a události.

Společná pravidla zajišťují výstup podle schématu, nedůvěryhodnost obsahu dokumentů,
verbatim citace, zachování modality a zákaz domýšlení. Specifické instrukce
rozdělují úkoly. Požadavky na aktivní typy a definice vztahů se předávají jako data,
nikoli jako dlouhý výčet příkladů v promptu. U nových důkazů se stále vybírá celý
povolený úsek z `Quote.text.enum`, při odkazu na dřívější důkaz se používá jeho ID.
Doména a obor hodnot vztahu jsou v kontextu zúženy na dostupné kompatibilní typy
včetně dědičnosti. Tím se nemění definice v uloženém schváleném registru.

[Aktuální kontroly vztahů, kontext a opakování identit](general_review_identity.md).

## Rozsah a omezení

Vedle původní `Acquisition` se používají obecné `Event` s event_type a seznamem
účastníků s rolemi. Jednoduché vazby patří do relations, včetně volitelné datace.
[Schéma, registr a pravidla přijetí obecných faktů](general_facts.md). `Other` umožňuje návrh
doloženého neznámého typu, nesmí obcházet vypnutou známou kategorii. Nový typ ani
kandidáta model sám neschválí.

Čas události zůstává omezen existujícím schématem: původní výraz, číselně doložený
rok nebo `null`, přesnost `year`/`unknown` a přibližnost. Relativní datum se bez
normalizace uchová v původním znění. Den a měsíc mohou zůstat v `original_text`.
Souběh více modalit, který jediné pole `assertion` nezachytí, patří k revizi.

Limity délky dokumentu a kontextu identit nadále platí. Není implementováno
chunkování dlouhých dokumentů. Výběr důkazů po řádcích je reprodukovatelný,
ale dlouhé odstavce zvětšují schéma a shodné opakované řádky mohou mít nejednoznačné
offsety. Prompty samy tato omezení neodstraňují. Sémantická kontrola je modelová;
syntaktické validátory nejsou důkazem správnosti.

## Uložené konfigurace a audit

Nový výchozí profil používá nové prompty. Uložené konfigurace s explicitním
`prompt_text` se nepřepisují. Ve webovém editoru pro každý krok obnov výchozí
prompt a ulož novou konfiguraci, případně začni z výchozí konfigurace.
V CLI bez `prompt_text` se použijí aktuální výchozí instrukce.
`GET /api/health` nyní vrací také `backend.prompt_version`, takže lze ověřit
verzi načtenou běžícím procesem. Změny Python zdrojů vyžadují restart backendu
po dokončení aktivního experimentu.

Aplikace přidává povinná společná pravidla i k vlastnímu promptu, u identit také
pravidla referencí, u událostí kontrakt strukturovaného výstupu. Nový webový snapshot zahrnuje do revize promptu sestavené
instrukce i verzi povinných pravidel. Existující uložené konfigurace a běhy zůstávají
nezměněné. `prompt_sha256` v úlohách a validačním auditu každého pokusu je SHA-256
sestavených instrukcí před připojením dynamického schématu. `mandatory_prompt_version`
uvádí verzi společného základu. Úplný požadavek v `*.request.json` obsahuje také
přesné schéma, kontext a případné opravné zprávy.

## Ověření

`tests/test_prompt_context.py` ověřuje omezení kontextu na aktivní typy,
předání definic vlastních vztahů do revize, zachování důkazů a vztahů mezi kroky,
prázdné dokumenty, audit a zachování negovaných, připsaných a relativně datovaných
tvrzení. Používá ručně zadané odpovědi; neměří schopnost modelu je samostatně nalézt.

[Syntetická sada různých žánrů](../examples/prompt_regression/README.md) má ruční
kontrolní očekávání pro skutečné modelové běhy. Pro tvrzení o generalizaci je třeba
samostatná odložená sada různých dokumentů, anotace, více běhů a vyhodnocení chyb.

Lokální zkouška 8. 12. 2026 použila prompty 2.0.0 a `qwen2.5:3b`
(digest `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b`),
temperature 0, seed 42, kontext 16384, nejvýše 1800 výstupních tokenů a jeden
pokus na krok. Aktivní entity: Person, Organization, HumanMadeObject, Place.
Podkladem byla anglická syntetická zpráva `news`; kroky měly samostatné ručně
připravené vstupy, aby se chyba nepřenášela mezi nimi. Pro identity přibyl krátký
syntetický text výslovně odlišující jinou osobu stejného jména.

- Entity: model vynechal organizaci a předmět a přiřadil polohu osobě; validace odmítla výstup.
- Události: model dosadil stejnou osobu jako nabyvatele i převodce; validace odmítla výstup.
- Revize: správné ručně připravené záznamy označil jako podporované; důvody byly obecné a opakovaly se.
- Identity: správně vrátil prázdný seznam návrhů.

Tato jednotlivá zkouška není měřením precision/recall ani porovnáním se starými
prompty. Ukazuje omezení malého modelu a zachycení části chyb validací; správnost
arbitrárního výstupu ani generalizaci nepotvrzuje.
