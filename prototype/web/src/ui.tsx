import { eventTitle, participantSummary } from "./api";
import { useEffect, useState, useRef, type ReactNode } from "react";
import {
  AlertCircle,
  Check,
  Clock3,
  Download,
  LoaderCircle,
  X,
  Braces,
  FileText,
  Search,
} from "lucide-react";
import {
  api,
  date,
  download,
  highlightedParts,
  statusLabels,
  types,
  entityTypeLabel,
  type Json,
} from "./api";

export function useLoad<T>(path: string | null, refresh = 0, fallback?: T) {
  const [data, setData] = useState<T | undefined>(fallback);
  const [error, setError] = useState("");
  const previousPath = useRef(path);
  useEffect(() => {
    let live = true;
    if (path !== previousPath.current) {
      setData(fallback);
      setError("");
      previousPath.current = path;
    }
    if (path)
      api<T>(path)
        .then((value) => {
          if (live) {
            setData(value);
            setError("");
          }
        })
        .catch((e) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [path, refresh]);
  return { data, setData, error };
}
export function Badge({ status }: { status?: string }) {
  const value = status || "waiting";
  return (
    <span className={`badge ${value}`}>
      {value === "running" || value === "cancelling" ? (
        <LoaderCircle className="spin" size={13} />
      ) : value === "complete" || value === "accepted" ? (
        <Check size={13} />
      ) : value === "failed" ? (
        <AlertCircle size={13} />
      ) : (
        <span className="status-dot" />
      )}
      {statusLabels[value] || value}
    </span>
  );
}
export function Confidence({ value }: { value?: number | null }) {
  const valid =
    typeof value === "number" &&
    Number.isInteger(value) &&
    value >= 0 &&
    value <= 100;
  return (
    <span
      className="confidence-score"
      title="Nekalibrovaný odhad modelu podle důkazů. Nevyjadřuje ověřenou pravděpodobnost správnosti ani historickou pravdivost."
    >
      {valid ? `Odhad modelu: ${value} %` : "Jistota modelu neuvedena"}
    </span>
  );
}
export function Empty({
  title,
  children,
}: {
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <Search size={28} />
      <h3>{title}</h3>
      <div>{children}</div>
    </div>
  );
}
export function ErrorBox({ message }: { message?: string }) {
  return message ? (
    <div role="alert" className="error-box">
      <AlertCircle size={18} />
      {message}
    </div>
  ) : null;
}

export function GraphReviewNotice({
  summary,
  onReview,
}: {
  summary?: Json;
  onReview: () => void;
}) {
  if (
    !summary ||
    (summary.events_total === summary.events_accepted &&
      !summary.pending_identity_links &&
      !summary.other_candidates)
  )
    return null;
  return (
    <div className="notice graph-review-notice">
      <div>
        <strong>Graf obsahuje pouze přijatá tvrzení.</strong>
        <p>
          Události přijaté v experimentu: {summary.events_accepted} z{" "}
          {summary.events_total}. Ke kontrole: {summary.events_requiring_review}
          . Zamítnuté: {summary.events_rejected}.
        </p>
        {summary.pending_identity_links > 0 && (
          <p>
            Na potvrzení čeká {summary.pending_identity_links} propojení
            identit. Tyto zmínky se zatím zobrazují samostatně.
          </p>
        )}
        {summary.other_candidates > 0 && (
          <p>
            Další kandidátní informace mimo hlavní graf:{" "}
            {summary.other_candidates}.
          </p>
        )}
      </div>
      <button className="secondary" onClick={onReview}>
        Otevřít revize návrhů
      </button>
    </div>
  );
}
export function Heading({
  eyebrow,
  title,
  children,
  actions,
}: {
  eyebrow?: string;
  title: string;
  children?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="page-heading">
      <div>
        {eyebrow && <div className="eyebrow">{eyebrow}</div>}
        <h1>{title}</h1>
        {children && <p>{children}</p>}
      </div>
      <div className="actions">{actions}</div>
    </div>
  );
}
export function Modal({
  title,
  onClose,
  children,
  wide = false,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const modalRef = useRef<HTMLElement>(null);
  useEffect(() => {
    const top = () =>
      Array.from(document.querySelectorAll('[role="dialog"]')).at(-1) ===
      modalRef.current;
    const fn = (e: KeyboardEvent) => {
      if (e.key === "Escape" && top()) {
        e.stopImmediatePropagation();
        closeRef.current();
      }
    };
    document.addEventListener("keydown", fn);
    const previous = document.activeElement as HTMLElement;
    const dialog = modalRef.current;
    dialog?.focus();
    const trap = (e: KeyboardEvent) => {
      if (e.key !== "Tab" || !dialog || !top()) return;
      const elements = Array.from(
        dialog.querySelectorAll<HTMLElement>(
          "button,input,select,textarea,a[href]",
        ),
      ).filter((el) => !el.hasAttribute("disabled"));
      const first = elements[0],
        last = elements.at(-1);
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last?.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first?.focus();
      }
    };
    document.addEventListener("keydown", trap);
    return () => {
      document.removeEventListener("keydown", fn);
      document.removeEventListener("keydown", trap);
      previous?.focus();
    };
  }, []);
  return (
    <div
      className="modal-backdrop"
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <section
        ref={modalRef}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        className={`modal ${wide ? "wide" : ""}`}
      >
        <header>
          <h2>{title}</h2>
          <button className="icon-button" aria-label="Zavřít" onClick={onClose}>
            <X size={20} />
          </button>
        </header>
        {children}
      </section>
    </div>
  );
}
export function JsonView({ value }: { value: unknown }) {
  const text = JSON.stringify(value, null, 2) ?? "null";
  const tokens = text.split(
    /("(?:\\.|[^"\\])*"\s*:|"(?:\\.|[^"\\])*"|\b(?:true|false|null)\b|-?\b\d+(?:\.\d+)?\b)/g,
  );
  return (
    <pre className="json-view">
      {tokens.map((token, i) => (
        <span
          key={i}
          className={
            token.endsWith(":")
              ? "json-key"
              : token.startsWith('"')
                ? "json-string"
                : /^(true|false|null|-?\d)/.test(token)
                  ? "json-value"
                  : ""
          }
        >
          {token}
        </span>
      ))}
    </pre>
  );
}
export function FactChecks({ value }: { value: Json }) {
  const checks = [
    ["roles_supported", "Účastníci a role"],
    ["relation_supported", "Význam a směr"],
    ["time_supported", "Datace"],
    ["modality_preserved", "Modalita"],
  ].filter(([key]) => key in value);
  if (!checks.length) return null;
  return <div className="fact-checks">{checks.map(([key, label]) =>
    <small key={key}>{label}: {value[key] === true ? "odpovídá" : value[key] === false ? "nesouhlasí" : "neposouzeno"}</small>
  )}</div>;
}

export function Result({ value }: { value: Json }) {
  const doc = value.document || value.result?.document || value.result || value;
  const entities = doc.entities || [];
  const events = doc.events || [];
  const relations = doc.relations || [];
  const proposals = doc.proposals || [];
  return (
    <div className="readable-result">
      {entities.length > 0 && (
        <>
          <h3>
            Nalezené entity <span className="count">{entities.length}</span>
          </h3>
          <div className="entity-list">
            {entities.map((e: Json, i: number) => (
              <div className="entity-row" key={i}>
                <span className={`type-dot ${e.type}`} />
                <div>
                  <strong>{e.label || e.local_id}</strong>
                  <small>{e.type ? entityTypeLabel(e) : e.reason || e.decision}</small>
                  {e.type_definition && <small>{e.type_definition}</small>}
                </div>
                {e.status && <Badge status={e.status} />}
                <Confidence value={e.confidence_percent} />
              </div>
            ))}
          </div>
        </>
      )}
      {events.length > 0 && (
        <>
          <h3>
            Události <span className="count">{events.length}</span>
          </h3>
          {events.map((e: Json, i: number) => (
            <div className="result-event" key={i}>
              <strong>{eventTitle(e)}</strong>
              {e.status && <Badge status={e.status} />}
              <Confidence value={e.confidence_percent} />
              <FactChecks value={e} />
              <p>{e.time?.original_text || e.reason || "Datace neuvedena"}</p>
              {e.participants && <small>{participantSummary(e, entities)}</small>}
              {e.proposed_definition && <p>Návrh typu: {e.proposed_definition}</p>}
              {e.transferred_object && (
                <small>
                  Nabyvatel:{" "}
                  {entities.find((x: Json) => x.local_id === e.acquirer)
                    ?.label ||
                    e.acquirer ||
                    "neuveden"}{" "}
                  · Převodce:{" "}
                  {entities.find((x: Json) => x.local_id === e.former_owner)
                    ?.label ||
                    e.former_owner ||
                    "neuveden"}{" "}
                  · Předmět:{" "}
                  {entities.find(
                    (x: Json) => x.local_id === e.transferred_object,
                  )?.label || e.transferred_object}
                </small>
              )}
            </div>
          ))}
        </>
      )}
      {relations.length > 0 && (
        <>
          <h3>
            Vztahy <span className="count">{relations.length}</span>
          </h3>
          {relations.map((relation: Json, i: number) => (
            <div className="result-event" key={i}>
              <strong>
                {relation.relation_type === "HAS_FORMER_OR_CURRENT_LOCATION"
                  ? "Doložená poloha"
                  : relation.relation_type || relation.local_id}
              </strong>
              {relation.status && <Badge status={relation.status} />}
              <Confidence value={relation.confidence_percent} />
              <FactChecks value={relation} />
              {relation.time && <p>{relation.time.original_text}</p>}
              {relation.proposed_definition && <p>Návrh typu: {relation.proposed_definition}</p>}
              <p>
                {entities.find(
                  (entity: Json) => entity.local_id === relation.source_entity,
                )?.label || relation.source_entity}{" "}
                →{" "}
                {entities.find(
                  (entity: Json) => entity.local_id === relation.target_entity,
                )?.label || relation.target_entity}
              </p>
              {relation.reason && <small>{relation.reason}</small>}
            </div>
          ))}
        </>
      )}
      {proposals.map((p: Json, i: number) => (
        <div className="result-event" key={i}>
          <strong>
            {p.left.document_id}/{p.left.entity_id} ↔ {p.right.document_id}/
            {p.right.entity_id}
          </strong>
          <p>{p.reason}</p>
          <Badge status="requires_review" />
          <Confidence value={p.confidence_percent} />
        </div>
      ))}
      {!entities.length &&
        !events.length &&
        !relations.length &&
        !proposals.length &&
        (doc.valid ? (
          <div className="notice success">
            <Check size={18} />
            Struktura a důkazy prošly validací.
          </div>
        ) : (
          <JsonView value={doc} />
        ))}
      {doc.candidates?.length > 0 && (
        <div className="notice">
          {doc.candidates.length} dalších kandidátních informací zůstává k
          revizi.
        </div>
      )}
    </div>
  );
}
export function Output({
  value,
  title = "Výstup",
}: {
  value: Json;
  title?: string;
}) {
  const [tab, setTab] = useState("result");
  return (
    <div>
      <div className="panel-heading">
        <h3>{title}</h3>
        <button
          className="subtle"
          onClick={() => download("vysledek.json", value)}
        >
          <Download size={15} />
          Export
        </button>
      </div>
      <div className="tabs">
        <button
          className={tab === "result" ? "active" : ""}
          onClick={() => setTab("result")}
        >
          <FileText size={15} />
          Přehled
        </button>
        <button
          className={tab === "json" ? "active" : ""}
          onClick={() => setTab("json")}
        >
          <Braces size={15} />
          JSON
        </button>
      </div>
      {tab === "result" ? <Result value={value} /> : <JsonView value={value} />}
    </div>
  );
}
export function Reader({
  doc,
  onClose,
  quotes = [],
  onGraph,
}: {
  doc: Json;
  onClose: () => void;
  quotes?: Json[];
  onGraph?: (quote: Json) => void;
}) {
  const all = quotes.length ? quotes : doc.evidence || [];
  return (
    <Modal title={doc.name || doc.id} onClose={onClose} wide>
      <div className="reader-meta">
        <FileText size={16} />
        <span>{doc.id}</span>
        {doc.synthetic && (
          <span className="tag">Fiktivní testovací dokument</span>
        )}
      </div>
      {all.length > 0 && (
        <div className="notice">
          Zvýrazněné pasáže mají ověřenou doslovnou shodu s původním textem.
          {onGraph && " Kliknutím otevřeš příslušný uzel v grafu."}
        </div>
      )}
      <article className="document-text">
        {highlightedParts(doc.text, all).map((part, i) =>
          part.quote ? (
            <mark
              key={i}
              onClick={() => onGraph?.(part.quote!)}
              title={onGraph ? "Zobrazit v grafu" : "Ověřený textový důkaz"}
            >
              {part.text}
            </mark>
          ) : (
            <span key={i}>{part.text}</span>
          ),
        )}
      </article>
      <footer>
        <Clock3 size={15} />
        {doc.created_at ? date(doc.created_at) : "Neměnný zdrojový snapshot"}
      </footer>
    </Modal>
  );
}
