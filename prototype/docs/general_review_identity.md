# Obecná kontrola tvrzení a propojování identit

Aplikace **0.13.0**, prompty **3.1.0**, přijímací politika **confidence-review-v4**.
Schéma datasetu zůstává **1.8.0**, registr **1.3.0**. Mění se kontext a kontrakt
modelových kroků, nikoli význam už uložených dat. Původní běhy se nepřepisují.

## Kontrola tvrzení

Revize dostává celý původní text, důkazy a entity, události i vztahy bez dřívějších
stavů a skóre. Definice událostí jsou omezeny na skutečně použité event_type;
registr obsahuje význam použitých vztahů, včetně schválených vlastních definic.
Neznámé návrhy mají vlastní proposed_definition a revize je sama neschvaluje.

Každý vstupní záznam musí dostat právě jedno rozhodnutí pod stejným ID.
Události se ověřují podle skutečných účastníků a rolí: narození, tvorba,
pohyb či členství nejsou posuzovány jen jako varianty převodu majetku.
Model kontroluje také odkazy zájmen, směr nesymetrické vazby, význam obou konců,
příslušnost času ke konkrétnímu ději a dosah negace či připsání tvrzení.

U události jsou explicitní kontroly `roles_supported`, `time_supported`
a `modality_preserved`. U každého vztahu nově:

| Pole | Co posuzuje |
| --- | --- |
| `relation_supported` | Význam, oba konkrétní referenty a směr vazby podle důkazů. |
| `time_supported` | Příslušnost datace, původní formulaci, rok a přibližnost; správně chybějící čas je v pořádku. |
| `modality_preserved` | Shodu assertion s formulací právě tohoto tvrzení. |

V novém generování jsou všechny tři hodnoty povinné booleany. Chybějící
kontroly způsobí opravný pokus. Hodnota false blokuje přijetí i při supported
a skóre 100 %. Starší revizní JSON bez polí lze načíst, ale pro automatické
použití má blokaci `review_checks_missing`. Ruční revize nadále potřebuje
explicitní rozhodnutí člověka a ostatní povinné kontroly aplikace.

Správně extrahovaný negovaný nebo připsaný děj může dostat supported jako věrný
popis zdroje, ale jeho assertion jej dál ponechá mimo automaticky přijatý graf.
Neznámé typy ani entity Other se nepřijímají jen na základě procent.

Pojistka ztracené přibližnosti nyní zkoumá doslovný časový výraz a jeho bezprostřední
kontext v citovaných úsecích. Samotný výskyt přibližné datace stejného roku
u jiného děje nemá blokovat správný záznam. Podporované jazykové obraty jsou
heuristika, nikoli úplná normalizace všech kalendářů; sémantiku ověřuje revizní model.

## Propojování identit

Identity se stále navrhují mezi entitami různých dokumentů, pouze stejného
konkrétního schváleného typu. Rozsah není omezen na osoby a majetek: testovací
kontrakty pokrývají všech 20 kategorií, včetně organizací, obsahů, materiálů,
jazyků, měn či identifikátorů. Entity Other, rejected a unsupported_type se
modelu nenabízejí. Requires_review lze porovnat, ale automatické přijetí identity
vyžaduje přijaté entity na obou koncích.

Model dostává:

- celý původní text, zdrojový popisek a dočasné reference source_01 atd.;
- entity s přesnými referencemi a jejich důkazy;
- související přijaté vztahy a události s rolemi, bez jejich skóre a stavových polí;
- význam použitých typů faktů;
- seznam dosavadních identitních rozhodnutí, aby je znovu nenavrhoval.

Přijatý fakt je kontextovou pomůckou, nikoli nezávislým historickým pramenem.
Jeho obsah je stále třeba ověřit v textu. Podobná účast, stejné jméno nebo
sousedství v dokumentu samy totožnost neprokazují. U předmětů je třeba odlišovat
exempláře, u identifikátorů autoritu a rozsah platnosti a u pojmů definici.

Každá entita má `supporting_evidence_ids`: vlastní důkazy a důkazy přijatých
faktů, v nichž vystupuje. Návrh identity potřebuje z každého koncového dokumentu
alespoň jednu takovou citaci. Důkaz výslovného propojení může přidat jako další
citát. Libovolná nesouvisející citace ze správného dokumentu nestačí. Tato
strukturální kontrola ale stále nepotvrzuje sémantickou totožnost.

Při opakovaném spuštění samostatné komponenty se stávající identity zachovají:
accepted, rejected i requires_review včetně jejich důvodů a důkazů. Nové dvojice
se přidávají; opakovaný návrh téže neuspořádané dvojice nepřepisuje starý záznam.
ID patřící jiné dvojici vyvolá opravu. Změnu rozhodnutí je nutné provést explicitní
revizí. I prázdný výstup modelu zachová existující propojení.

Automatické identity zůstávají volitelné a ve výchozí konfiguraci vypnuté.
Práh, accepted konce a modelové identity_basis explicit_reference/unique_identifier
jsou podmínky, nikoli záruka pravdy. Context_only vyžaduje člověka.

## Kompatibilita a omezení

Nový běh celé pipeline používá dataset 1.8.0. Izolovaná identita nad starším
datasetem povýší formát na 1.7.0 / registr 1.2.0, který umí skóre i podklad
identity a zachovává vlastní definice staršího registru. Dataset 1.8.0 zůstává
v profilu 1.3.0. Starší vlastní vztah se nepřemapuje jen proto, že má nyní
stejný název jako položka nového výchozího registru.

Identity různých konkrétních typů (např. Building a PhysicalThing), slučování
událostí mezi zdroji, dávkování kontextu a automatická kalibrace zatím nejsou
implementované. Limit společného kontextu identit stále platí; rozšířený kontext
může vést k dřívějšímu odložení velké kolekce. Vynechaný referent z extrakce
nelze v tomto kroku doplnit. Ani validní reference či skóre 100 % nevylučují
chybný výklad modelu.

Pro nové chování použij výchozí konfiguraci nebo obnov výchozí instrukce kroků
**Kontrola tvrzení** a **Propojení identit** a ulož novou konfiguraci. Povinná
pravidla referencí a výstupní schéma aplikace přidává i k vlastnímu promptu.

Testy `test_general_review_identity.py` obsahují ručně připravené odpovědi a
ověřují kontrakty, přijetí, kontext, opravný pokus, příslušnost důkazů a zachování
rozhodnutí. Nejde o měření kvality konkrétního LLM. Pro to je nutná samostatná
anotovaná sada různých dokumentů a identitních dvojic.
