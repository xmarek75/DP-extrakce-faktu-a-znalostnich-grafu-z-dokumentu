# Pojmenované objekty, místa a jejich totožnost

Od verze aplikace **0.4.0**, schématu **1.3.0** a registru **1.1.0** pipeline
podporuje také entity `Place` a doložené vztahy fyzických objektů k místům.
Starší vstupy a experimenty 1.0–1.2 zůstávají načitatelné. Jejich data,
fingerprinty ani grafové snapshoty se zpětně nepřepisují.

## Příklad

Ve fiktivním textu „dům U Modré hvězdy v Brně“ se oddělují:

- `PhysicalThing`: **dům U Modré hvězdy** — pojmenovaný fyzický objekt;
- `Place`: **Brno** — místo, zde označující město;
- `HAS_FORMER_OR_CURRENT_LOCATION`: objekt → místo, s vlastním důkazem.

Jméno domu samo neprokazuje, že jde o hostinec, firmu nebo organizaci. Takový
podtyp se bez dalšího dokladu nepřidává. U Brna se nevymýšlejí souřadnice,
hranice ani administrativní klasifikace. `Place` pokrývá také jiné druhy míst;
samostatný aplikační typ `City` tato verze nezavádí.

Mapování používá **E53 Place** a **P53 has former or current location** z
[oficiální CIDOC CRM 7.1.3](https://cidoc-crm.org/html/cidoc_crm_v7.1.3.html).
P53 má doménu E18 Physical Thing a obor hodnot E53 Place. Netvrdí, že jde
o dnešní polohu objektu, ani samo nevyjadřuje přesné období jeho umístění.
Proto se zde nepoužívá P55 „has current location“.

Příklad ukládacího vztahu:

```json
{
  "local_id": "loc1",
  "relation_type": "HAS_FORMER_OR_CURRENT_LOCATION",
  "source_entity": "obj1",
  "target_entity": "place1",
  "assertion": "affirmed",
  "status": "requires_review",
  "evidence_ids": ["ev1"]
}
```

Poloha je součástí existujícího pole `relations`, ale její definice je
standardní CIDOC CRM, nikoli vlastní návrh typu. Kontrolují se lokální odkazy,
zdroj PhysicalThing, cíl Place a důkazy. Do hlavního grafu smí přejít až po
revizi a přijetí obou koncových entit. Model nesmí vyplnit `accepted`.

## Proč stejný název automaticky neslučuje dva objekty

Více domů může nést stejné označení. Samotná shoda názvu není důkaz totožnosti,
a to ani po odstranění přípony „v Brně“. Pojmenovaný objekt a jeho zmínky
v různých dokumentech zůstávají oddělené, dokud není totožnost potvrzena.

V této fiktivní sadě je navíc výslovný důkaz v D002:

> Tento Matěj Kovář i tento dům jsou totožní s kupcem a domem ze zápisu D001 z roku 1521.

Takový odkaz podporuje konkrétní propojení domu mezi D001 a D002. Po přijetí
se průzkumník opře o `SAME_ENTITY_AS` a zobrazí jeden kanonický uzel, dvě
původní zmínky, obě události a všechny důkazy. V detailu lze otevřít samostatnou
sekci **Proč byly zmínky propojeny** s důvodem, kontrolujícím a důkazy identity.
Tyto důkazy se nezaměňují s důkazy samotné polohy nebo jednotlivého převodu.

Entity Resolution nyní dostává pokyny porovnat také fyzické objekty a místa;
nesmí skončit po nalezení shody osoby. Běžné modelové návrhy zůstávají ve stavu
`requires_review`. Žádné obecné slučování osob, domů ani měst podle názvu
nebylo zapnuto. U nejednoznačných míst zůstávají samostatné uzly.

## Použití

1. Restartuj backend, pokud běžel při úpravě zdrojů.
2. Pro nové extrakce použij výchozí konfiguraci nebo obnov výchozí prompt
   komponenty Entity Extraction a zaškrtni **Místo**. Starší preset může mít
   uloženou instrukci místa nevytvářet i starý seznam aktivních typů.
3. Spusť pipeline. Samostatné testování entit vrací rovněž kandidátní polohy;
   jejich seznam se zachová při navazující extrakci událostí.
4. V grafu zvol nově vzniklý experiment. Starý snapshot nebude obsahovat
   dodatečně vymyšlené město nebo upravenou identitu.

## Skutečné ověření na fiktivních dokumentech

- `20261120T010648Z-place-probe-83c986`: skutečný model `qwen2.5:3b`
  vytvořil samostatný název domu, `Place` Brno a vztah P53 s doslovnou citací.
- `20261120T010914Z-house-place-6cdff9`: skutečný model při samostatné revizi
  přijal novou entitu i polohu. Ostatní převody pocházejí z dřívějších skutečných
  mezivýsledků a jejich původ je zaznamenán; nejde o nové měření celé pipeline.
- **`20261120T011516Z-house-and-place-8f6964`**: výsledný auditovaný snapshot
  s požadovaným propojením konkrétního domu a výslovnou citací totožnosti z D002.
  Obsahuje jeden zobrazený dům se dvěma zmínkami a samostatné Brno.
  `identity-review.json` zachycuje uživatelské zadání a důkazy;
  `experiment-script.py` a odkazy na zdrojové běhy zachycují postup.

Původní experimenty a jejich importy nebyly přepsány. Nový snapshot není
automaticky importován do Neo4j; lze použít **Importovat tuto verzi**.
Nejistý převod zahrady a dosud nepotvrzená totožnost osoby zůstávají k revizi.
Nejde o tvrzení, že se tím vyřešily všechny dřívější chyby modelu.

## Ověření implementace

Dne 20. 11. 2026 prošlo **131 backendových testů včetně pěti integračních
s lokální Neo4j**, **10 frontendových testů**, produkční build a jeden nový
Chromium scénář pro společný uzel domu, Brno, P53 a zvýraznění vlastního důkazu.
Testy ověřují i zachování původního fingerprintu referenčních dat, odmítnutí
nesprávného směru vztahu, nepřijatého místa a chybějících důkazů. Stejné názvy
bez přijatého propojení zůstávají oddělené. Samotné testy neprokazují obecnou
kvalitu extrakce libovolných historických dokumentů.

![Jeden dům, obě události a samostatné Brno s citací](images/web-house-and-place.png)
