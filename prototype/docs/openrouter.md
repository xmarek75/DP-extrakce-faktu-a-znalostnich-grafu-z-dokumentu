# OpenRouter a kombinace poskytovatelů

Od aplikace **0.9.0** lze pro entity, události, revizi i identity nezávisle
vybrat `ollama` nebo `openrouter`. Výchozí nastavení zůstává lokální Ollama;
starší konfigurace bez `provider` se načtou jako Ollama. Není zavedeno žádné
automatické přepínání při výpadku. Běh pouze přes OpenRouter Ollamu nepotřebuje.
Od verze 0.10.0 je výchozí souběh 8 dokumentů s odděleným limitem pro
Ollamu a OpenRouter; [plánování](scheduling.md) popisuje profily a čekání podle
Retry-After. Starší explicitní sériové limity se samy nezvyšují.

## Klíč a výběr modelu

1. Na backendu doplň `OPENROUTER_API_KEY` do `prototype/.env` nebo prostředí
   procesu. Příklad souboru obsahuje pouze prázdnou proměnnou. Skutečný klíč
   nepatří do TOML, promptu, repozitáře ani do formulářů prohlížeče.
2. Po změně prostředí restartuj Python backend. V nastavení konkrétního kroku
   zvol **OpenRouter**, vyhledej model podle názvu či ID a vyber jej.
3. Ulož novou konfiguraci. Lze kombinovat poskytovatele i použít různé modely
   OpenRouteru mezi kroky. Stejnou volbu podporuje izolovaný test komponenty.

OpenRouter je služba zpřístupňující různé modely, nikoli název jednoho modelu.
Aktuální katalog se načítá z `GET https://openrouter.ai/api/v1/models` přes
`GET /api/providers/openrouter/models`. Backend jej drží nejvýše pět minut;
tlačítko **Obnovit seznam modelů** vynutí nové načtení. Katalog lze načíst i
bez klíče; generování klíč vyžaduje. Informace „klíč nastaven“ nepotvrzuje
platnost klíče nebo dostatek kreditu.

Modely s textovým vstupem, textovým výstupem a deklarovanou podporou
`structured_outputs` jsou nabízeny jako kompatibilní. Pokud katalog uvádí
endpointy, vyžaduje se chat completions. Ostatní modely jsou v seznamu
označené a nelze je nově vybrat. Uložené ID se při výpadku, obnovení katalogu
ani filtrování nepřepisuje jiným modelem. Nedostupný nebo nově nekompatibilní
model při preflight kontrole selže s vysvětlením.

U modelu jsou uvedeny název, přesné ID, dostupná délka kontextu, cena za
**1 milion vstupních a výstupních tokenů v USD** a případná cena za požadavek.
Chybějící cena nebo kontext se neodhadují. Ceny v katalogu jsou informativní;
nejsou měřením celkové ceny konkrétního běhu.

## Data odesílaná externě

Volba OpenRouteru znamená, že daný krok odešle svůj vstup, dokumentový text,
instrukce a kontext externí službě. Identity mohou obsahovat více dokumentů.
Rozhraní to uvádí při konfiguraci, testování i při spuštění uložené cloudové
konfigurace. Výchozí lokální profil nic externě neposílá. Katalogový GET sám
neobsahuje dokumenty a nespouští generování.

## Přehled spotřeby a kreditu

Na stránce **Přehled** je panel **Spotřeba a limit klíče**:

- vstupní, výstupní a celkové tokeny ze všech uložených běhů;
- zaznamenané API výdaje projektu v USD včetně samostatných testů,
  opravných pokusů a volání v neúspěšných nebo zastavených bězích;
- zbývající část finančního limitu API klíče a jeho nastavený celkový limit.

Spotřeba se obnovuje po 8 sekundách. Dokončené pokusy aktivního běhu se
započtou ještě před uložením závěrečného auditu, každý právě jednou.
Částky vycházejí z `usage.cost`, nikoli z odhadu podle katalogových cen.
Neznámá cena není nula; u neúplného měření je uvedeno doložené minimum nebo
„Neznámé“. Cena provozu lokální Ollamy se neměří. Tokeny lokální inference
se zahrnují, pokud je poskytovatel vrátil.

Backend načítá pouze finanční údaje z
[GET /api/v1/key](https://openrouter.ai/docs/api/api-reference/api-keys/get-current-key)
a [GET /api/v1/credits](https://openrouter.ai/docs/api/api-reference/credits/get-remaining-credits).
Druhý endpoint podle dokumentace vyžaduje management klíč. Pokud je přístup
odmítnut, panel dál zobrazí dostupné údaje běžného klíče. V přehledu se ukazuje
pouze limit klíče; kredit celého účtu se nezobrazuje ani jako náhradní hodnota.
Klíč bez nastaveného limitu je označen „Bez limitu“; nedostupný údaj zůstává
neznámý. Limit klíče může být čerpán i jinými aplikacemi. Z peněz se
neodhaduje počet zbývajících tokenů.

Údaje o kreditu se drží v paměti nejvýše minutu, panel je obnovuje po minutě.
Tlačítko **Obnovit spotřebu a limit** vynutí nové načtení.
Klíč zůstává v backendovém prostředí; do prohlížeče se neposílá ani jeho
popisek nebo identifikátory účtu. Kontrola kreditu neposílá dokumenty
a nespouští generování. Lokální endpointy jsou `GET /api/usage` a
`GET /api/providers/openrouter/credits?refresh=true`.

## CLI

V samostatné kopii `pipeline.toml` změň konkrétní role, například:

```toml
[models.entities]
provider = "openrouter"
model = "poskytovatel/presne-id-z-katalogu"
num_predict = 4096

[models.events]
provider = "ollama"
model = "qwen2.5:3b"

[provider_limits]
openrouter = 2
ollama = 1
```

ID v příkladu je zástupné: zkopíruj skutečné ID z aktuálního katalogu. Kopie
musí obsahovat také role `review` a `identity`; pro čistě cloudový běh nastav
OpenRouter všem čtyřem rolím. Export uložené konfigurace z webu obsahuje
poskytovatele, ID modelů i limity, nikoli klíč.

Ze složky `prototype/`:

```bash
.venv/bin/python -m kg_pipeline doctor --config moje-pipeline.toml
.venv/bin/python -m kg_pipeline run examples/input.json --config moje-pipeline.toml
```

CLI načítá `.env` vedle TOML; `run --env-file cesta/.env` umožňuje explicitní
soubor. Již nastavené prostředí má přednost. API klíč nemá volbu v TOML.

## Požadavky, validace a chyby

Klient používá pevný endpoint `https://openrouter.ai/api/v1/chat/completions`,
Bearer autentizaci, `stream=false`, `response_format.type=json_schema`,
`strict=true` a `provider.require_parameters=true`. Požadavky se omezí na
endpointy podporující požadované parametry. Katalogová informace přesto
nenahrazuje skutečnou podporu konkrétního endpointu; odmítnutí schématu je chyba,
nikoli důvod přejít na volný text nebo jiného poskytovatele.

`num_predict` se mapuje na `max_tokens`; temperature a seed se posílají pouze
tehdy, když je model v katalogu uvádí. `num_ctx`, `think` a `keep_alive` jsou
parametry Ollamy a neposílají se do cloudového API. Kontext a reasoning řídí
zvolený vzdálený model. Při nepodporované kombinaci schématu či parametrů
je třeba opravit konfiguraci nebo zvolit jiný kompatibilní model.

Zůstávají všechny kontroly Pydantic, lokálních referencí, doslovných důkazů,
modality a přijímací politiky. Nevalidní či neúplný výstup nemůže být přijat.
Opravy výstupu mají stejný omezený počet pokusů. Chyby klíče, kreditu či
nepodporovaných požadavků se zbytečně neopakují; přechodné chyby a limit
požadavků respektují `max_attempts`. Rušení zavírá probíhající HTTP socket
a zastavuje i čekající workery.

HTTP 401 hlásí klíč, 402 kredit, 429 limit požadavků; chyby sítě, timeout,
odmítnutí modelu a chybějící výstup mají vlastní diagnostiku. Text chybové
odpovědi a autorizační hlavičky se neukládají. Bezpečné diagnostiky a vybraná
úspěšná metadata jsou součástí auditu.

## Reprodukovatelnost

Audit eviduje poskytovatele, požadované i skutečně vrácené ID modelu,
dostupného upstream poskytovatele, tokeny, časy a dostupnou cenu `usage.cost`.
Požadavky uložené v `*.request.json` obsahují nativní tělo bez autentizace.
OpenRouter neposkytuje lokální digest vah; audit tuto hodnotu označuje jako
nedostupnou, nevytváří zástupný digest z názvu modelu.

`api_cost_usd` je známý součet jen tehdy, když cenu vrátily všechny cloudové
pokusy. Jinak je `null`; `known_api_cost_usd` a `api_cost_complete` rozlišují
známou část od úplného součtu. Náklady serveru a elektřiny se neměří. Platit
mohou i opakované či nevalidní generace. U čistě lokálního běhu je cena API 0.

Schéma **1.7.0** rozšiřuje pouze provenienci o `providers` a metodu
`llm_pipeline` pro cloudové/smíšené běhy. Doménové typy, hrany a registr 1.2.0
zůstávají stejné. Starší schémata a otisky referenčních dat zůstávají čitelné.

## Ověření

```bash
.venv/bin/python -m pytest tests/test_openrouter.py tests/test_web.py
cd web
npm test
npm run build
```

Automatické testy používají syntetická data, mockovaný katalog a lokální
HTTP server. Nepotřebují kredit, platný klíč ani běžící Ollamu. Ověřují smíšené
i cloudové běhy, izolovaný krok bez nepoužité Ollamy, nevalidní extrakce,
export konfigurace, chyby a zrušení požadavků. Samostatně byl ověřen veřejný
katalog bez autentizace. Skutečná placená generace není součástí automatických
testů; případnou ruční zkoušku proveď s výslovně vybraným cloudovým modelem
a fiktivním dokumentem, následně zkontroluj audit i zůstatek služby.

Podklady: [katalog modelů](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties),
[strukturovaný výstup](https://openrouter.ai/docs/guides/features/structured-outputs),
[připojení k API](https://openrouter.ai/docs/quickstart).
