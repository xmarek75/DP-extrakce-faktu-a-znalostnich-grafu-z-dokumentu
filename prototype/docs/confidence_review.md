# Jistota modelu a automatické přijetí

Rozšíření 0.5 používá schéma meziformátu **1.4.0**, registr 1.1.0 a výchozí
prompty 1.3.0. Přidává `confidence_percent`, volitelné celé číslo 0–100;
`null` nebo chybějící pole znamená neuvedený odhad. Starší schémata 1.0–1.3
zůstávají čitelná a jejich serializace ani otisky se doplněním polí nemění.
Nová generovací schémata požadují explicitní číslo nebo `null`. Skóre
kontroluje Pydantic; desetinné hodnoty, text a čísla mimo rozsah odmítá.

## Co procenta vyjadřují

- U entity, události a typovaného vztahu skóre dodává **revizní model**:
  odhaduje shodu celého záznamu se zdrojem, včetně rolí, datace a modality.
- U identity skóre dodává **identitní model**: odhaduje totožnost obou zmínek.
- U nepodporovaného kandidáta skóre dodává **extrakční model událostí**:
  odhaduje oporu navržené informace ve zdroji. Neschvaluje tím nový typ.

Jde o vlastní **nekalibrovaný odhad**, nikoli empiricky změřenou
pravděpodobnost. I sebejistý model může chybovat. Skóre 95 % neznamená, že
95 ze 100 podobných záznamů je správných. Takové tvrzení by vyžadovalo
kalibraci a ověření na nezávislé anotované sadě. Historická pravdivost
tvrzení je navíc odlišná od věrnosti extrakce vůči dokumentu.

## Nastavení

Ve webu otevři **Konfigurace pipeline → Přehled pipeline → Kontrola tvrzení**,
vyber politiku a nastav práh extrakcí. Samostatný přepínač a práh identit je
v detailu kroku **Propojení identit**. Ulož novou verzi celé konfigurace
a při spuštění ji vyber.
Příklad stejného nastavení v TOML:

```toml
acceptance = "confidence_threshold"
confidence_threshold_percent = 90
identity_confidence_threshold_percent = 70
```

| Politika | Entity, události, schválené vztahy | Identity |
| --- | --- | --- |
| `confidence_threshold` | `supported` + skóre ≥ práh + povinné kontroly | Samostatný volitelný práh + kontroly |
| `model_review` | Původní `supported` + povinné kontroly, bez prahu | Samostatný volitelný práh + kontroly |
| `manual` | Všechny neodmítnuté záznamy čekají na člověka | Vždy ruční |

Dodávaný `pipeline.toml` používá 90 % pro extrakce a 70 % pro identity.
Uložené konfigurace se nepřepisují; ve webu ulož novou verzi s požadovaným prahem.
Starší konfigurace bez politiky
zachovají původní `model_review`. Chybějící identitní práh znamená ruční
kontrolu. Hranice je včetně: 90 % při prahu 90 % vyhoví, 89 % ne.

Například supported převod se skóre 94 % projde prahem 90 %, pokud projdou
i jeho účastníci, role, čas, modalita a důkazy. Pokud má jeho objekt skóre
80 % a čeká na revizi, zůstane k revizi také převod. `rejected` se vysokým
skóre nepřijme a `requires_review` od modelu zůstane k posouzení.

U identit automatika navíc vyžaduje důkazy z obou dokumentů, přijaté entity
stejného typu a `identity_basis` označené modelem jako `explicit_reference`
nebo `unique_identifier`. Hodnota `context_only` a neuvedený podklad vždy
vyžadují člověka. Ani tento modelový úsudek není zárukou sémantické správnosti.
Samotná shoda jmen, názvů nebo měst není jednoznačný identifikátor.

**Návrhy ontologických typů a nepodporované kandidáty se nepřijímají podle
procent.** Potřebují posoudit význam, důkazy a případně schválit schéma;
nestrukturovaný popis bez typovaných koncových bodů nelze importovat jako hranu.

## Audit a stávající výsledky

Práh aplikace nepředává modelu. Konfigurace, verze promptů, syrová odpověď,
modelové skóre a aplikované kontroly se uchovávají v auditu nového běhu.
`applied` u revize rozlišuje `confidence_missing`, `confidence_below_threshold`
a další blokující kontroly. Při automatické identitě `reviewed_by` obsahuje
`automatic:confidence-review-v4:identity>=…%`; rozhraní ji označuje jako pravidlo.
Starší zápisy v3 se nepřepisují. [Aktuální kontroly](general_review_identity.md).
Kandidátní dataset uchovává identity nepřijaté i při automatickém přijetí do
hlavního výsledku. Tím zůstává oddělen původní návrh od aplikované politiky.

V Neo4j se skóre ukládá u přijatých entit, událostí, přímých vztahů a
identitních hran. U více přímých záznamů sloučených do jedné hrany se zachová
minimum jejich skóre; pokud některý skóre nemá, souhrnné skóre se neuvede.
Nejde o statistické skládání pravděpodobností. Skóre původních záznamů
zůstávají v datasetu a auditu.

Změna prahu ovlivní **nové běhy**. Staré výsledky se nemění a procenta se
jim nedopočítávají. Pro získání skóre starších extrakcí je nutné spustit novou
modelovou revizi; uložený vlastní prompt lze obnovit tlačítkem pro výchozí
prompt. Ruční schválení vytváří novou revizi a zachovává původní modelový
odhad: člověk může přijmout i záznam s 80 %, nevytvoří tím modelové skóre 100 %.

Kalibrační experiment ani automatická volba optimálního prahu zatím nejsou
implementované. K vyhodnocení je potřeba zvlášť anotovat věrnost extrakce a
totožnost, měřit chyby podle pásem skóre a pokrytí automatickým přijetím.

## Ověření implementace

Prošlo 160 Python testů včetně pěti testů lokální Neo4j, 11 frontendových
testů, produkční build a dva Chromium testy nastavení a zobrazení procent.
Testy zahrnují přesnou hranici prahu, neuvedené a nevalidní skóre, blokující
kontroly i při 100 %, oddělení kandidátů od přijatých identit a ruční
schválení při zachování původního modelového skóre.

V prohlížečovém testu jsou procenta 95/80/96 % **syntetická testovací data**
z deterministické náhrady modelu. Náhled je na
[snímku revizní stránky](images/web-confidence-review.png).

Samostatná skutečná revize lokálním `qwen2.5:3b` nad fiktivním D001 má audit
`runs/20261120T013234Z-confidence-review-8ee96b/`: tři entity i převod dostaly
modelové skóre 100 % a byly přijaty prahem 90 %. Výstup, požadavek, odpověď,
konfigurace a `verification.json` jsou zachované. Jde o kontrolu funkčnosti
jedné komponenty na snadném příkladu, nikoli kalibraci ani měření přesnosti
celé pipeline. Tento ověřovací běh se neimportoval do Neo4j.
