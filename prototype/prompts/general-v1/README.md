# Obecný profil promptů 1.0.0

Samostatná experimentální varianta vychází z uživatelem dodaného obecného
návrhu čtyř promptů. Zachovává jeho rozdělení odpovědností a obecné instrukce;
na konci každého textu doplňuje kontrakt aktuální aplikace. Není novým
výchozím profilem a nepřepisuje starší konfigurace ani výsledky.

| Krok | Text | Výstup |
| --- | --- | --- |
| Entity | [entities.txt](entities.txt) | `entities`, `evidence`, prázdné `relations` |
| Vztahy a události | [events.txt](events.txt) | `events`, `relations`, `evidence` |
| Kontrola tvrzení | [review.txt](review.txt) | Rozhodnutí pro všechny entity, události a vztahy |
| Identity | [identity.txt](identity.txt) | `proposals` s referencemi a důkazy z obou dokumentů |

Ve webu vyber konfiguraci **Obecné prompty 1.0 – kompatibilní s aplikací**.
Úplný snapshot pro CLI je [general-prompts-v1.toml](../../examples/configs/general-prompts-v1.toml).
Obsahuje poskytovatele OpenRouter; jeho skutečné spuštění volá placené modely.
Základ tvoří konfigurace „Prompty 4.1.0 – všechny události a vztahy“.
Modely, parametry inference, aktivní typy, limity, vlastní registr i doplňující
instrukce byly zachovány. Prahy tvrzení i identit jsou 70 %; další kontroly
přijetí nadále platí. Modely pro entity a vztahy jsou `openai/gpt-5.4-mini`,
pro revizi a identity `anthropic/claude-sonnet-5.5`.

## Úpravy pro současný kontrakt

- Schéma 1.8.0 a registr 1.3.0 mají přednost před ilustrativními možnostmi
  obecného návrhu. Nevznikají libovolná pole vlastností, intervalů, cen ani
  samostatných textových `candidates`.
- V této variantě entity neextrahují polohy ani jiné vztahy. Všechny vztahy
  vytváří až krok `events`; to je rozdíl proti výchozímu promptu aplikace.
- Událost musí splnit role i povinné role svého konkrétního vzoru. Chybějící
  účastník se nesmí nahradit jinou entitou. Binární stav se bez důvodu
  neduplikuje jako činnost. Akvizice mají nadále vlastní výstupní formát.
- Nové důkazy se vybírají z povolených úseků, citace a ID se nepřepisují.
  Čas podporuje rok či neurčenou dataci, s původním výrazem a přibližností.
- Revize používá pouze `supported`, `requires_review`, `rejected` a všechny
  explicitní dílčí kontroly. Částečná podpora zůstává v `reason`; nejde o
  automatickou opravu nebo přijetí části tvrzení.
- Identity porovnávají stejný typ z různých dokumentů, používají modelové
  reference a povinné důkazy z obou stran. Rozdílnost znamená vynechat pozitivní
  návrh, nikoli vytvořit nepodporované pole `DIFFERENT_ENTITY`.

Aplikace navíc připojuje své povinné společné instrukce, u událostí výstupní
kontrakt a u identit pravidla referencí. Od aplikace 0.15.2 povinný základ
4.1.1 výslovně vyžaduje alespoň jednu doloženou stranu Acquisition, i při
negaci. Alternativní profil má vlastní verzi 1.0.0. Otisky zdroje, čtyř textů a exportu
jsou v [manifest.json](manifest.json). Webová konfigurace i TOML obsahují
snapshot textů; změna samostatného TXT je automaticky nepřepisuje.

Náhledy všech čtyř kroků byly ověřeny bez inference a TOML prošel zpětným
načtením konfigurace. To ověřuje zapojení a kompatibilitu nastavení, nikoli
schopnost modelu vytvořit správnou extrakci. Skutečné porovnání s výchozím
profilem zatím nebylo spuštěno. Tento profil nemění programové zpracování chyb.
Od aplikace 0.16.0 se po vyčerpání oprav používá [izolace vadných záznamů](../../docs/record_recovery.md);
globální chyby odpovědi mohou nadále způsobit selhání celého dokumentu.
