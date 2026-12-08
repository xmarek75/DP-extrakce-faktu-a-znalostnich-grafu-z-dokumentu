# Fiktivní testovací dokumenty

Všechny zdejší ukázky jsou **syntetické**, nikoli historické prameny.
Jména a děje ve vyprávění nedokládají skutečné historické poměry.

## Sady pro spuštění

| Manifest | Dokumenty | Použití |
|---|---|---|
| `input.json` | D001–D003 | Původní krátká ukázka; má ručně připravený `reference.json`. |
| `input-longer.json` | D004–D006 | Tři nové navazující texty, přibližně 240–275 slov každý. |
| `input-all.json` | D001–D006 | Všechny krátké i delší ukázky společně. |
| `input-non-property.json` | D001–D003 a D007 | Původní trojice doplněná školní kronikou bez majetkových dějů; verze 1.0.0. |
| `entity_types/input.json` | Čtyři samostatné ukázky | Pokrytí 20 kategorií, s vlastním referenčním JSON. |
| `general_facts/input.json` | Tři anotované ukázky | Obecné vztahy, události, role, datace a neschválené návrhy; vlastní `reference.json`. |
| `prompt_regression/input.json` | Pět různých žánrů | Anglická zpráva, dopis, inventář, zápis a technická zkouška; [ruční očekávání](prompt_regression/README.md). |

Původní manifest, referenční JSON i jeho verze zůstávají zachované. Delší
sada má vlastní `dataset_id=synthetic-longer` a `dataset_version=1.0.0`;
společná sada má `dataset_id=synthetic-expanded` a `dataset_version=1.0.0`.

Ze složky `prototype/` lze nové texty spustit příkazem:

```bash
.venv/bin/python -m kg_pipeline run examples/input-longer.json --config pipeline.toml
```

Pro všech šest dokumentů použij místo toho `examples/input-all.json`.
Vybraná konfigurace určuje poskytovatele a model; uvedený příkaz spouští
skutečnou extrakci. Dokumenty jednotlivě zůstávají pod výchozím limitem
`max_document_chars`. Velikost souhrnného kontextu identit závisí také na
množství extrahovaných entit a důkazů; případné odložení kroku je v auditu.

Ve webu tlačítko **Načíst fiktivní ukázky** načte všech sedm textů ze složky
`documents/`. Opakované načtení nevytváří další kopie shodných textů.
Před spuštěním můžeš vybrat jen D004–D006.

## Návaznost bez majetkových dějů: D007

[D007 – školní kronika](documents/doc_007.txt) obsahuje setkání, pracovní
působení, povolání, bydliště, sňatek, narození, rodičovství, vstup do spolku,
odchod ze spolku a vznik českého textu. Neobsahuje převod majetku.
Výslovně propojuje Matěje Kováře, Annu Malou a Václava Svobodu s D001–D002
a Jana Dlouhého s D003. Olomouckého Matěje naopak od brněnského odlišuje.

Při ruční kontrole očekávej zejména:

- setkání v Brně roku 1532 a pracovní působení učitele Matěje v městské škole;
- sňatek Anny a Václava roku 1528, narození Kateřiny roku 1529 a oba rodiče;
- Václavův vstup do Bratrstva svaté Cecílie roku 1532 a odchod roku 1534;
- Annu jako autorku Školního řádu brněnských žáků roku 1533, s jazykem čeština;
- zrušené setkání roku 1535 jako negované, nikoli uskutečněné;
- explicitní totožnosti s původními zápisy a oddělení obou Matějů;
- žádnou novou akvizici odvozenou pouze z odkazů na D001–D003.

Jde o kontrolní očekávání, nikoli úplnou referenční anotaci nebo naměřenou
přesnost. Starší manifesty a referenční JSON zůstávají nezměněné.
Ve webu lze vybrat D001–D003 a D007; CLI používá `input-non-property.json`.
Spuštění extrakce volá modely podle vybrané konfigurace.

## Kontrolní body delších dokumentů

| Dokument | Hlavní obsah | Co při kontrole hlídat |
|---|---|---|
| [D004](documents/doc_004.txt) | Koupě domu U Kamenného zvonu radou od Anežky Králové roku 1552. | Organizace jako nabyvatel; písař a svědek nejsou strany převodu; název domu není typ provozovny; nabídnutá zahrada nebyla koupena. |
| [D005](documents/doc_005.txt) | Dar truhly a rukopisu cechem městské škole kolem roku 1553. | Příjemcem je škola, učitel ji zastupuje; oddělit školu od její budovy; zachovat přibližnost roku, rozlišit obsah dohody a fyzické exempláře. |
| [D006](documents/doc_006.txt) | Prodej téhož domu radou rodině Bílých roku 1554 a svědecká výpověď o zahradě. | Výslovné propojení domu i rady s D004; rodina jako nabyvatel; stejně pojmenovanou svědkyni nesloučit bez dokladu; tvrzení svědka nepřijmout jako ověřenou koupi. |

Další očekávané chování:

- Dům a místa Lipovice se modelují odděleně; truhla má v D005 doložené
  umístění v Lipovicích. Zahrada nemá doloženou polohu. Podhájí a Nová Lhota
  patří k označení svědků a samy polohu zahrady nedokládají.
- Neuskutečněná koupě mlýna v D006 nezakládá kladný převod vlastnictví.
  Samostatná kladná věta o poloze mlýna v Dolním Břehu se posuzuje odděleně.
- Údajné či připsané koupě zahrady v D005 a D006 se zachovají jako oddělená
  zdrojová tvrzení k revizi. Nelze bez důkazů rozhodnout o jejich pravdivosti,
  totožnosti účastníků nebo návaznosti převodů.
- Signatury označují konkrétní exempláře listin či rukopisu, nikoli jejich
  právní obsah, osoby nebo převáděný dům. Dva opisy nejsou jeden fyzický nosič.
- Z množství grošů se neodvozuje konkrétní měnový systém. Z historické měrné
  jednotky se nepočítá nedoložený moderní přepočet.
- Výraz „v minulém roce“ se zachová jako relativní datace. Současný prototyp
  jej nemá převádět na normalizovaný rok bez explicitního číselného dokladu.
- Je-li zapnuto `Other`, výraz „kolem poledne“ umožňuje vyzkoušet kandidátní
  typ `TimeExpression`; nemá se změnit na přesnou hodinu ani automaticky
  schválený typ v hlavním grafu.

Tyto body jsou pomůckou k ruční kontrole. D004–D006 zatím nemají úplné
referenční anotace v JSON ani naměřené precision/recall. Stávající automatické
testy s mockovanými modely nadále používají svou původní anotovanou sadu.
