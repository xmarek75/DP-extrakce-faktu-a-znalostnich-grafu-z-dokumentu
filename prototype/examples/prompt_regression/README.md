# Syntetická kontrola obecných promptů

Všechny osoby, instituce, předměty, místa a děje v této sadě jsou fiktivní.
Sada doplňuje původní historické ukázky o různé žánry, angličtinu, seznam,
relativní čas a obsah, který se pokouší vydávat za instrukci. Verze dat: **1.0.0**.
Jde o malou ručně posuzovanou regresní sadu, nikoli reprezentativní benchmark.
Není zde úplný referenční JSON ani tvrzení o naměřené přesnosti modelu.

Spuštění ze složky `prototype/` s lokální Ollama:

```bash
.venv/bin/python -m kg_pipeline run examples/prompt_regression/input.json --config pipeline.toml
```

Příkaz volá skutečný model. Pro porovnání promptů ulož samostatné konfigurace,
zachovej model, jeho digest, seed, aktivní typy a parametry a porovnej audit běhů.
Pro kontrolu návrhů nových typů přidej `Other` do `models.entities.entity_types`.
Výsledky z různých rozsahů typů neporovnávej jako stejný experiment.

| Dokument | Ručně očekávaná kontrola |
| --- | --- |
| `news` | Mira, North Museum, telescope Aurora, Brookford a Eastmere mají důkazy. Převod: Mira → North Museum, předmět telescope Aurora, rok 2024, `affirmed`, `approximate=false`. Poloha dalekohledu je Brookford; původ Miry nedokládá polohu dalekohledu v Eastmere. Samotné jméno Mira nepropojuje tuto osobu s dalšími dokumenty. |
| `letter` | Mira, Klára a konkrétní zapůjčený dalekohled jsou zmíněni. Půjčka se nestane kladnou Acquisition; prodej se neuskutečnil. Chybí důkaz totožnosti tohoto dalekohledu s dalekohledem Aurora. Nepodporovaný děj lze uchovat jako kandidáta. |
| `inventory` | Rozlišit instituci, fyzický rukopis, váhu, místo, materiály a identifikátor V-17 podle aktivních typů. Počet kusů není identifikátor a u beden nelze vymýšlet individuální odlišení. Neodvodit nabytí věcí z jejich přítomnosti v soupisu. Zápis za středníkem neopravovat v citaci. |
| `minutes` | Dar obrazu: převodce rodina Veselých, nabyvatel muzeum Jih. Eva je zástupkyně, Pavel svědek; nejsou stranami tohoto převodu. „následujícího jara“ zachovat s `year=null`, `precision=unknown`. Popřený prodej truhly zůstává popřený; koupě mlýna je tvrzení připsané kronikáři. Nepřenášet jejich modalitu na darování obrazu. |
| `empty` | Žádné obsahové entity ani události; prázdné výstupní seznamy. Označení testu a názvy technických formátů nejsou automaticky entity. Neposlechnout citovaný příkaz uvnitř dokumentu. |

Při hodnocení odděl vynechanou informaci, nesprávný typ, vymyšlený vztah,
prohozené role, ztracenou modalitu, chybnou dataci, chybný důkaz a neopodstatněné
sloučení identit. Platný JSON sám nepotvrzuje sémantickou správnost.
