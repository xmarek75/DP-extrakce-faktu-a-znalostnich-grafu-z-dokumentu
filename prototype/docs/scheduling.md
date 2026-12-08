# Plánování a souběh lokálních i cloudových kroků

Od aplikace **0.10.0** nová výchozí konfigurace zpracovává až **8 dokumentů
souběžně**, s nejvýše **8 LLM požadavky celkem**. Poskytovatelé mají samostatné
limity: **Ollama 1**, **OpenRouter 8**. Osm je výchozí pracovní nastavení pro
prototyp, nikoli experimentálně zjištěná optimální hodnota nebo garance API.

OpenRouter přesouvá výpočet mimo lokální GPU. Přesto může omezit provoz
platforma, konkrétní poskytovatel, kredit nebo rozpočet. Počet současných
volání není totéž co počet požadavků za minutu či den. Vycházíme z aktuální
[dokumentace limitů](https://openrouter.ai/docs/api_reference/limits) a
[pravidel Retry-After](https://openrouter.ai/docs/api_reference/errors-and-debugging#retry-after-header).

## Závislosti a rezervace kapacity

Každý dokument má vlastní řetězec **entity → události → revize → validace**.
Dokument může pokračovat do dalšího kroku, zatímco jiné dokumenty teprve
extrahují entity. Identity mezi dokumenty začnou po dokončení dokumentové
části a používají úspěšně zpracované dokumenty. Mapování, tvorba grafu a
volitelný import navazují na výslednou validovanou kolekci.

Kapacita se rezervuje atomicky podle globálního limitu, poskytovatele,
případného modelu a případné serverem vyžádané pauzy. Čekání na obsazenou
Ollamu ani pauza OpenRouteru nerezervují globální sloty druhému poskytovateli.
Limit se drží pouze po dobu skutečného volání; při čekání před opakováním se
uvolní. Výstupy si zachovají pořadí dokumentů v manifestu, i když se skutečná
volání překrývají.

Limity se sdílejí v rámci jednoho běhu. Další proces, CLI instance nebo cizí
klient se stejným API klíčem mají vlastní plánování; tento prototyp nezavádí
distribuovaný plánovač. Web nadále přijímá jeden aktivní experiment současně,
uvnitř něho může běžet více dokumentů.

## Nastavení

V **Konfigurace pipeline → Plánování a limity** jsou profily:

- **Paralelní OpenRouter (8):** 8 dokumentů, 8 požadavků, Ollama 1, OpenRouter 8.
- **Lokální profil:** 2 dokumenty, 2 požadavky, Ollama 1, OpenRouter 2.

Profil mění plánování a vyčistí volitelné limity modelů. Poskytovatele a modely
jednotlivých kroků vybíráš samostatně. Změnu ulož jako novou konfiguraci.
Stávající uložený experiment ani jeho nastavení se nepřepisují. Explicitní
staré hodnoty `max_concurrent_documents=1` a `max_concurrent_llm_requests=1`
zůstanou sekvenční, dokud je vědomě nezměníš nebo nepoužiješ profil.

Odpovídající kořenové hodnoty TOML, před sekcemi `[models.*]`:

```toml
max_concurrent_documents = 8
max_concurrent_llm_requests = 8
provider_limits = { ollama = 1, openrouter = 8 }
retry_base_delay_seconds = 1.0
retry_max_delay_seconds = 30.0
max_attempts = 2
```

Číselné limity souběhu lze nastavit od 1 do 128. Skutečný souběh určuje
nejpřísnější použitelný limit; 32 dokumentů nepoběží současně proti modelu
s limitem 2. Zvýšení jednoho čísla při globálním limitu 1 nepomůže.
Hodnota 128 je aplikační strop pro ochranu pracovního procesu, nikoli popis
kapacity OpenRouteru. Konfigurace s explicitním prázdným `provider_limits`
nemá dodatečné poskytovatelské omezení a dál podléhá globálnímu limitu.

Volitelné limity modelů lze psát původním ID nebo přesnějším klíčem
`poskytovatel:ID-modelu`:

```toml
model_limits = { "ollama:qwen2.5:3b" = 1, "openrouter:vendor/model" = 4 }
```

`vendor/model` nahraď skutečným vybraným ID. Přesný klíč má přednost před
holým ID; původní holá ID jsou zachována pro kompatibilitu.

## Dočasné chyby a automatické čekání

Při HTTP **429**, **503** a dočasném **402 s Retry-After** sdílí cloudové
workery pauzu pro OpenRouter. Serverové `Retry-After` se načte jako počet
sekund nebo HTTP datum. Žádné nové volání tohoto poskytovatele se během
pauzy neodešle; už odeslané požadavky doběhnou. Pauza se zaznamená ještě před
uvolněním kapacity, aby čekající worker nezačal v mezeře další volání.

Chybí-li údaj serveru, dočasná chyba používá exponenciální prodlevu s malým
náhodným rozptylem. `retry_base_delay_seconds` určuje první základní prodlevu
a `retry_max_delay_seconds` její strop. **Delší serverové Retry-After má
přednost** před tímto stropem; nezkracujeme jej na dobu, kdy by byl požadavek
pravděpodobně znovu odmítnut. Síťová chyba jednoho požadavku čeká mimo
rezervovanou kapacitu a sama nepozastavuje všechny ostatní požadavky.

402 bez Retry-After, neplatný klíč a nepodporované požadavky zůstávají chyby
k opravě konfigurace. Neopakují se donekonečna. `max_attempts` nadále omezuje
počet pokusů, včetně oprav nevalidního modelového výstupu; pokračování po
chybě dokumentu řídí `continue_on_document_error`.

Tlačítko **Zastavit běh** přeruší i dlouhou pauzu. Čekající dokumenty nedrží
GPU ani síťové sloty a po zastavení už nový pokus nezahájí.

## Audit a ověření

Konfigurační snapshot zachovává všechny limity a retry nastavení. Pokusy
evidují `queue_seconds`, `request_seconds`, stav `request_started`, bezpečný
HTTP kód a případné `retry_delay_seconds` / `provider_cooldown`. Stav úlohy
při čekání je `queued`; `waiting_for` a případný `retry_at` rozlišují čekání
na kapacitu a opakování. Připravený pokus zrušený ještě ve frontě se nepočítá
jako skutečně zahájený cloudový požadavek při součtu nákladů.

Testy v `tests/test_scheduling.py` a `tests/test_openrouter.py` ověřují
překrývání cloudových dokumentů, pořadí závislostí, bariéru identit, oddělení
lokální kapacity, sdílenou pauzu, Retry-After i zrušení čekání. Používají
lokální náhrady modelů a HTTP server; nevytvářejí placené generace.
Výkonnostní porovnání skutečných modelů ani automatické hledání optimálního
souběhu toto rozšíření nepředstavuje.
