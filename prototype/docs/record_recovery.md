# Izolace vadných záznamů místo vyřazení celého dokumentu

Od aplikace **0.16.0** se po vyčerpání opravných pokusů v krocích `entities`,
`events` a `review` provádí deterministické oddělení vadných položek.
Politika se jmenuje `record-isolation-v1`. Nemění schéma 1.8.0, registr 1.3.0,
prahy ani podmínky přijetí tvrzení do grafu. Neprovádí další volání modelu.

## Průchod a závislosti

1. Použije se pouze kompletní JSON posledního dokončeného pokusu, se známými
   kolekcemi a správnou obálkou. Odpovědi různých pokusů se neskládají dohromady.
2. Nejprve se zkontrolují důkazy, potom entity a následně události a vztahy.
   Každá ponechaná položka projde Pydantic validací i původní kontrolou
   dokumentu, přesných citací, referencí, typů a registru.
3. Vadné položky se oddělí celé; fakta ani datace se automaticky nepřepisují.
   Nové odkazy na vyřazený důkaz se také oddělí. Událost či vztah s odkazem
   na vyřazenou entitu neprojde standardní kontrolou referencí.
4. Všechny výskyty duplicitního lokálního ID v jedné kolekci se oddělí;
   program svévolně nevybere jednu konfliktní variantu. Dříve validované
   vstupní dokumentové záznamy zůstávají zachované.
5. Zbylý výstup se znovu validuje jako celek a pokračuje do dalších kroků.
   Jeho strukturální validita nezaručuje věcnou správnost; revize a podmínky
   přijetí do grafu nadále platí.

Pokud model revize nevrátí validní rozhodnutí pro některý vstupní záznam,
aplikace jej ponechá `requires_review`, bez vymyšleného skóre, s nesplněnými
dílčími kontrolami a výslovným důvodem označeným jako aplikační pojistka.
Ostatní validní rozhodnutí se zachovají. Chybějící přijetí entity stále
blokuje automatické přijetí závislé události či vztahu. Pojistka nedoplňuje
historická tvrzení ani nepředstírá rozhodnutí modelu.

## Audit a web

Původní `*.request.json`, `*.response.json` a `*.validation.json` se nemění.
Nový `stages/<dokument>/<krok>/attempt-N.recovery.json` obsahuje:

- verzi politiky, pokus a stav `partial`;
- `quarantined`: původní vadnou položku, její kolekci, index, lokální ID a chyby;
- počty ponechaných a vyřazených položek;
- kompletní validovaný výstup po oddělení.

Krok a experiment dostanou stav `partial`. Souhrn obsahuje `record_recoveries`,
`discarded_records` a u celé pipeline také slovní upozornění. Monitor ukáže
počet vadných položek; v detailu kroku je odkaz **Vyřazené položky a důvody
(JSON)**. Samostatný test komponenty rovněž zpřístupní částečný výstup.
Oddělené položky nejsou vrácením textové větve `candidates` ani novou vrstvou
historických faktů: jde o diagnostický audit původní nevalidní odpovědi.

## Kdy krok stále selže

Nečitelný nebo neúplný JSON, nepodporovaná obálka či pole, uříznutá odpověď,
chyba poskytovatele nebo nevalidní vstupní dokument se touto politikou
neobcházejí. Pokud extrakce entit nezachová ani jednu validní entitu, selže;
prázdný dokument nesmí maskovat neúspěšnou extrakci. V kroku událostí lze
zachovat původní validní entity a vztahy i při vyřazení všech nových dějů.
Zrušení požadavku se vždy respektuje. Propojování identit touto změnou
nedostává nové opravné nebo přijímací pravidlo.

Politika se použije v nových bězích i novém opakování kroku. Staré neměnné
experimenty se automaticky nepřepisují. Testy používají mocky; archivované
selhané odpovědi lze lokálně přehrát bez placené inference.
