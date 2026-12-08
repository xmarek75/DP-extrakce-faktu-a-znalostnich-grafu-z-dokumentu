import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { CircleHelp } from "lucide-react";
import { stages } from "./api";

type Scope = "document" | "collection";

const descriptions: Record<string, string> = {
  ingestion:
    "Načte původní text dokumentu a uloží jeho kopii pro tento běh. Zaznamená zdroj a délku textu, aby šlo zpracování zpětně dohledat.",
  entities:
    "Model hledá entity z aktivního výběru 20 typů napříč tématy dokumentů: osoby, organizace, skupiny, objekty, místa i výslovně uvedené pojmy. Připojuje doslovné důkazy a může vytvářet doložené vztahy objekt–místo. Aplikace kontroluje formát a odkazy; tvrzení tím ještě nejsou přijata.",
  events:
    "Model čte celý text a hledá vztahy i události napříč tématy: příbuzenství, členství, tvorbu, pohyb, životní děje i převody vlastnictví. Používá nalezené entity, určuje role, čas a modalitu. Neznámé typy zachovává strukturovaně k revizi.",
  review:
    "Model porovnává entity, události a vztahy s původním textem, kontroluje role událostí, význam a směr vztahů, dataci a modalitu a odhaduje jistotu. Aplikace podle nastavené politiky a povinných kontrol určí přijetí nebo nutnost revize. Neověřuje historickou pravdivost tvrzení.",
  identity:
    "Po zpracování dokumentů model porovnává entity všech dodaných typů napříč zdroji a navrhuje jejich totožnost. Používá také kontext přijatých vztahů a událostí. Porovnává stejné schválené typy a vynechává zamítnuté entity; důkazy musí patřit ke konkrétním koncům propojení. Opakování zachová dřívější rozhodnutí. Přijetí řídí nastavená politika; samotné shodné jméno není důkaz totožnosti.",
  validation:
    "Aplikace bez modelu ověří strukturu dokumentu, platnost odkazů a shodu citací s původním textem. Ověří a doplní pozice citací. Tato kontrola sama nepotvrzuje správnost významu tvrzení.",
  ontology:
    "Zpřístupní schválený registr typů a vztahů s jejich mapováním na CIDOC CRM nebo vlastní aplikační pojmy. Tento krok sám nepřidává nové typy ani neprovádí další modelovou extrakci.",
  graph:
    "Z přijatých entit, událostí, vztahů a identit sestaví plán uzlů a hran. Připojí zdrojové dokumenty a důkazy a uloží snapshot pro prohlížení. Do databáze se zapisuje až v kroku importu.",
  import:
    "Uloží připravený graf s přijatými informacemi a jejich důkazy do připojené Neo4j. Opakovaný import stejného datasetu a verze nevytváří duplicity. Pokud import nebyl zvolen, krok se přeskočí.",
};

export function StageHelp({
  stage,
  scope = "document",
}: {
  stage: string;
  scope?: Scope;
}) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({ left: 0, top: 0 });
  const trigger = useRef<HTMLButtonElement>(null);
  const tooltip = useRef<HTMLDivElement>(null);
  const timer = useRef<number | null>(null);
  const id = useId();
  const text =
    stage === "validation" && scope === "collection"
      ? "Aplikace bez modelu ověří celý dataset včetně odkazů mezi dokumenty, identit, schválených typů a důkazů. Spočítá kontrolní otisk datasetu. Jde o technickou kontrolu, nikoli nové posouzení významu tvrzení."
      : descriptions[stage];

  function cancelHide() {
    if (timer.current !== null) window.clearTimeout(timer.current);
  }
  function show() {
    cancelHide();
    setOpen(true);
  }
  function scheduleHide() {
    cancelHide();
    timer.current = window.setTimeout(() => {
      if (document.activeElement !== trigger.current) setOpen(false);
    }, 120);
  }

  useLayoutEffect(() => {
    if (!open) return;
    function place() {
      if (!trigger.current || !tooltip.current) return;
      const anchor = trigger.current.getBoundingClientRect();
      const box = tooltip.current.getBoundingClientRect();
      setPosition({
        left: Math.max(
          12,
          Math.min(
            anchor.left + anchor.width / 2 - box.width / 2,
            window.innerWidth - box.width - 12,
          ),
        ),
        top:
          anchor.bottom + box.height + 10 <= window.innerHeight - 12
            ? anchor.bottom + 10
            : Math.max(12, anchor.top - box.height - 10),
      });
    }
    function dismiss(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        setOpen(false);
      }
    }
    place();
    window.addEventListener("resize", place);
    document.addEventListener("scroll", place, true);
    document.addEventListener("keydown", dismiss, true);
    return () => {
      window.removeEventListener("resize", place);
      document.removeEventListener("scroll", place, true);
      document.removeEventListener("keydown", dismiss, true);
    };
  }, [open]);
  useEffect(() => () => cancelHide(), []);

  if (!text) return null;
  return (
    <span className="stage-help">
      <button
        ref={trigger}
        type="button"
        className="stage-help-trigger"
        aria-label={`Nápověda ke kroku: ${stages[stage] || stage}`}
        aria-describedby={open ? id : undefined}
        onMouseEnter={show}
        onMouseLeave={scheduleHide}
        onFocus={show}
        onBlur={() => {
          cancelHide();
          setOpen(false);
        }}
        onClick={(event) => {
          event.stopPropagation();
          show();
        }}
      >
        <CircleHelp size={15} aria-hidden="true" />
      </button>
      {open &&
        createPortal(
          <div
            ref={tooltip}
            id={id}
            role="tooltip"
            className="stage-help-tooltip"
            style={position}
            onMouseEnter={cancelHide}
            onMouseLeave={scheduleHide}
          >
            <strong>{stages[stage] || stage}</strong>
            <p>{text}</p>
          </div>,
          document.body,
        )}
    </span>
  );
}
