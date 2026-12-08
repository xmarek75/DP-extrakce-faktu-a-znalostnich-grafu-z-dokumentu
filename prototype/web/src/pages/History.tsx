import { eventTitle, participantSummary } from "../api";
import { useState } from "react";
import {
  Check,
  FileText,
  GitCompareArrows,
  GitMerge,
  History,
  Network,
  Play,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  api,
  stableStringify,
  date,
  post,
  roles,
  seconds,
  stages,
  types,
  entityTypes,
  entityTypeLabel,
  type Json,
} from "../api";
import {
  Badge,
  Confidence,
  Empty,
  ErrorBox,
  Heading,
  JsonView,
  Modal,
  Reader,
  useLoad,
} from "../ui";
import { useApp } from "../context";

export function HistoryPage() {
  const { runs, navigate, openStart } = useApp();
  const [selected, setSelected] = useState<string[]>([]);
  const [compare, setCompare] = useState(false);
  return (
    <>
      <Heading
        eyebrow="REPRODUKOVATELNÉ EXPERIMENTY"
        title="Historie experimentů"
        actions={
          <button className="primary" onClick={() => openStart()}>
            <Play size={16} />
            Nový experiment
          </button>
        }
      >
        Vrať se k použitým modelům, promptům a původním výsledkům.
      </Heading>
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>
              Uložené běhy <span className="count">{runs.length}</span>
            </h2>
            <p>Vyber dva experimenty nad stejným vstupem pro porovnání.</p>
          </div>
          <button
            className="secondary"
            disabled={selected.length !== 2}
            onClick={() => setCompare(true)}
          >
            <GitCompareArrows size={17} />
            Porovnat {selected.length ? `(${selected.length}/2)` : ""}
          </button>
        </div>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Výběr</th>
                <th>Experiment</th>
                <th>Vytvořeno</th>
                <th>Stav</th>
                <th>Dokumenty</th>
                <th>Entity / události</th>
                <th>Akce</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={run.id}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Porovnat ${run.id}`}
                      checked={selected.includes(run.id)}
                      disabled={
                        !selected.includes(run.id) && selected.length >= 2
                      }
                      onChange={(e) =>
                        setSelected(
                          e.target.checked
                            ? [...selected, run.id]
                            : selected.filter((id) => id !== run.id),
                        )
                      }
                    />
                  </td>
                  <td>
                    <button
                      className="text-button"
                      onClick={() => navigate("pipeline", run.id)}
                    >
                      {run.kind === "component"
                        ? stages[run.stage] || "Test komponenty"
                        : "Zpracování kolekce"}
                    </button>
                    <small>{run.id}</small>
                  </td>
                  <td>{date(run.created_at)}</td>
                  <td>
                    <Badge status={run.status} />
                  </td>
                  <td>
                    {run.document_ids?.length ?? run.summary?.documents ?? "—"}
                  </td>
                  <td>
                    {run.summary?.accepted_entities ?? "—"} /{" "}
                    {run.summary?.accepted_events ?? "—"}
                  </td>
                  <td>
                    <button
                      className="subtle"
                      onClick={() => navigate("pipeline", run.id)}
                    >
                      Otevřít detail
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!runs.length && (
          <Empty title="Historie je zatím prázdná">
            První spuštěný experiment se tu uloží automaticky.
          </Empty>
        )}
      </section>
      {compare && <Compare ids={selected} onClose={() => setCompare(false)} />}
    </>
  );
}

function Compare({ ids, onClose }: { ids: string[]; onClose: () => void }) {
  const { data: a, error: ea } = useLoad<Json>("/runs/" + ids[0]);
  const { data: b, error: eb } = useLoad<Json>("/runs/" + ids[1]);
  const { data: da } = useLoad<Json>(
    "/runs/" +
      ids[0] +
      "/artifact/" +
      (a?.kind === "component" ? "output.json" : "dataset.json"),
  );
  const { data: db } = useLoad<Json>(
    "/runs/" +
      ids[1] +
      "/artifact/" +
      (b?.kind === "component" ? "output.json" : "dataset.json"),
  );
  const hashesA = a?.audit?.source_hashes;
  const hashesB = b?.audit?.source_hashes;
  const sameSources =
    hashesA && hashesB
      ? JSON.stringify(Object.entries(hashesA).sort()) ===
        JSON.stringify(Object.entries(hashesB).sort())
      : a?.input &&
        b?.input &&
        JSON.stringify(a.input) === JSON.stringify(b.input);
  const docsA: Json[] = da?.documents || (da?.document ? [da.document] : []);
  const docsB: Json[] = db?.documents || (db?.document ? [db.document] : []);
  const records = (docs: Json[]) =>
    docs.flatMap((d) => [
      ...d.entities.map((e: Json) => ({
        document: d.id,
        kind: "entity",
        ...e,
      })),
      ...d.events.map((e: Json) => ({ document: d.id, kind: "event", ...e })),
    ]);
  const key = (record: Json) => stableStringify(record);
  const ra = records(docsA),
    rb = records(docsB);
  const ka = new Set(ra.map(key)),
    kb = new Set(rb.map(key));
  const differencesA = ra.filter((r) => !kb.has(key(r))),
    differencesB = rb.filter((r) => !ka.has(key(r)));
  const columns: [Json | undefined, Json | undefined, Json[], Json[]][] = [
    [a, da, docsA, differencesA],
    [b, db, docsB, differencesB],
  ];
  return (
    <Modal title="Porovnání experimentů" onClose={onClose} wide>
      <ErrorBox message={ea || eb} />
      <div className={`notice ${sameSources ? "success" : ""}`}>
        {sameSources
          ? "Vstupy mají shodný obsah. Lze porovnat chování konfigurací."
          : "Shodu původních vstupů se nepodařilo potvrdit. Rozdíly nevyjadřují samotný vliv modelu."}
      </div>
      <div className="notice">
        Počet entit ani kratší doba výpočtu samy o sobě neurčují kvalitu.
        Precision, recall a F1 vyžadují referenční anotace a shodný evaluační
        rozsah.
      </div>
      <div className="comparison-grid">
        {columns.map(([run, value, docs, diffs], i) => (
          <section className="panel comparison-column" key={i}>
            <h3>Experiment {i ? "B" : "A"}</h3>
            <small>{ids[i]}</small>
            {run && (
              <>
                <Badge status={run.status} />
                <dl className="definition-list">
                  <dt>Výpočet</dt>
                  <dd>{seconds(run.audit?.wall_seconds)}</dd>
                  <dt>Entity</dt>
                  <dd>
                    {docs.reduce(
                      (n: number, d: Json) => n + d.entities.length,
                      0,
                    )}
                  </dd>
                  <dt>Události</dt>
                  <dd>
                    {docs.reduce(
                      (n: number, d: Json) => n + d.events.length,
                      0,
                    )}
                  </dd>
                  <dt>Hrany grafu</dt>
                  <dd>{run.summary?.planned_edges ?? "—"}</dd>
                  <dt>Nevalidní modelové pokusy</dt>
                  <dd>
                    {run.audit?.calls?.filter(
                      (c: Json) => c.status === "invalid",
                    ).length ?? 0}
                  </dd>
                </dl>
                {roles.map((role) => (
                  <div className="model-comparison" key={role}>
                    <strong>{stages[role]}</strong>
                    <span>{run.config?.models?.[role]?.model || "—"}</span>
                    <small>
                      Prompt{" "}
                      {run.config?.models?.[role]?.prompt_version || "výchozí"}
                    </small>
                  </div>
                ))}
                <h3>Odlišné záznamy ({diffs.length})</h3>
                <JsonView value={diffs} />
                {!docs.length && value && <JsonView value={value} />}
              </>
            )}
          </section>
        ))}
      </div>
      <small>
        Rozdíly se porovnávají podle uloženého obsahu záznamů. Přejmenovaná
        lokální ID mohou vyžadovat ruční sémantické porovnání.
      </small>
    </Modal>
  );
}

export function Review() {
  const { runs, runId, setRunId, notify, navigate } = useApp();
  const available = runs.filter(
    (r) => r.kind !== "component" && r.summary?.planned_nodes,
  );
  const id = available.some((r) => r.id === runId) ? runId : available[0]?.id;
  const [version, setVersion] = useState(0);
  const [reviewer, setReviewer] = useState("");
  const [reader, setReader] = useState<Json | null>(null);
  const [tab, setTab] = useState("identity");
  const [typeModal, setTypeModal] = useState<Json | null>(null);
  const [recordModal, setRecordModal] = useState<Json | null>(null);
  const { data: revisions = [] } = useLoad<Json[]>(
    id ? `/runs/${id}/revisions` : null,
    version,
  );
  const last = revisions.at(-1)?.id;
  const { data: dataset, error } = useLoad<Json>(
    id ? `/runs/${id}/dataset${last ? "?revision=" + last : ""}` : null,
    version,
  );
  const { data: registry } = useLoad<Json>("/ontology", version);
  const entities = (ref: Json) =>
    dataset?.documents
      .find((d: Json) => d.id === ref.document_id)
      ?.entities.find((e: Json) => e.local_id === ref.entity_id);
  const quote = async (docId: string) => {
    try {
      setReader(await api(`/runs/${id}/source/${docId}`));
    } catch (e) {
      notify((e as Error).message, true);
    }
  };
  const decide = async (link: Json, accepted: boolean) => {
    try {
      const result = await post(`/runs/${id}/identity-review`, {
        link_id: link.local_id,
        accepted,
        reviewer,
      });
      setVersion((v) => v + 1);
      notify(
        "Revize byla uložena jako nový snapshot. Původní experiment zůstává zachovaný.",
      );
    } catch (e) {
      notify((e as Error).message, true);
    }
  };
  const candidates: Json[] =
    dataset?.documents.flatMap((d: Json) =>
      d.candidates.map((c: Json) => ({ ...c, document_id: d.id })),
    ) || [];
  return (
    <>
      <Heading eyebrow="LIDSKÁ KONTROLA" title="Revize návrhů">
        Potvrzuj identity a posuzuj nové typy s původními důkazy.
      </Heading>
      <ErrorBox message={error} />
      <div className="notice">
        Procenta jsou nekalibrovaný odhad modelu podle důkazů. Práh
        automatického přijetí nastavíš v Konfiguraci → Plánování a limity;
        použije se pro nové běhy. Chybějící skóre zůstává neuvedené. Nové typy
        vyžadují ruční schválení.
      </div>
      <section className="review-toolbar panel">
        <label className="field">
          Experiment
          <select
            value={id || ""}
            onChange={(e) => {
              setRunId(e.target.value);
              setVersion((v) => v + 1);
            }}
          >
            <option value="">Vyber dokončený běh…</option>
            {available.map((r) => (
              <option key={r.id} value={r.id}>
                {r.id}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          Jméno kontrolujícího
          <input
            value={reviewer}
            onChange={(e) => setReviewer(e.target.value)}
            placeholder="Uveď své jméno nebo identifikátor"
          />
        </label>
        {last && (
          <button
            className="secondary"
            onClick={() => {
              sessionStorage.setItem("kg-graph-revision", last);
              navigate("graph", id);
            }}
          >
            <Network size={16} />
            Otevřít revidovaný graf
          </button>
        )}
      </section>
      <div className="tabs">
        <button
          className={tab === "identity" ? "active" : ""}
          onClick={() => setTab("identity")}
        >
          <GitMerge size={16} />
          Propojení identit ({dataset?.identity_links?.length || 0})
        </button>
        <button
          className={tab === "types" ? "active" : ""}
          onClick={() => setTab("types")}
        >
          <ShieldCheck size={16} />
          Kandidátní informace ({candidates.length})
        </button>
        <button
          className={tab === "records" ? "active" : ""}
          onClick={() => setTab("records")}
        >
          Extrakce a tvrzení
        </button>
      </div>
      {tab === "identity" ? (
        <div className="review-grid">
          {dataset?.identity_links.map((link: Json) => (
            <section className="panel identity-card" key={link.local_id}>
              <div className="panel-heading">
                <h3>Návrh totožnosti</h3>
                <Badge status={link.status} />
              </div>
              <div className="identity-pair">
                {[link.left, link.right].map((ref: Json, i) => (
                  <div key={i}>
                    <span className={`type-dot ${entities(ref)?.type}`} />
                    <h3>{entities(ref)?.label}</h3>
                    <small>
                      {ref.document_id} · {ref.entity_id}
                    </small>
                    <button
                      className="text-button"
                      onClick={() => quote(ref.document_id)}
                    >
                      Otevřít zdroj
                    </button>
                  </div>
                ))}
              </div>
              <p>{link.reason}</p>
              <Confidence value={link.confidence_percent} />
              {link.reviewed_by && (
                <small>
                  Rozhodnutí:{" "}
                  {link.reviewed_by.startsWith("automatic:")
                    ? "Automatické pravidlo podle prahu"
                    : link.reviewed_by}
                </small>
              )}
              {link.evidence.map((ref: Json, i: number) => {
                const evidence = dataset.documents
                  .find((d: Json) => d.id === ref.document_id)
                  ?.evidence.find((e: Json) => e.local_id === ref.evidence_id);
                return (
                  <blockquote key={i}>
                    <small>{ref.document_id}</small>„{evidence?.text}“
                  </blockquote>
                );
              })}
              <div className="notice small-notice">
                Shodné jméno není důkaz totožnosti. Přijaté propojení vyžaduje
                přijaté entity a důkazy z obou dokumentů.
              </div>
              <div className="actions">
                <button
                  className="secondary danger"
                  disabled={!reviewer.trim()}
                  onClick={() => decide(link, false)}
                >
                  <X size={16} />
                  Zamítnout
                </button>
                <button
                  className="primary"
                  disabled={!reviewer.trim()}
                  onClick={() => decide(link, true)}
                >
                  <Check size={16} />
                  Potvrdit totožnost
                </button>
              </div>
            </section>
          ))}
          {!dataset?.identity_links.length && (
            <Empty title="Žádné návrhy totožnosti">
              Model může oprávněně vrátit prázdný seznam, pokud dokumenty
              nedokládají shodu.
            </Empty>
          )}
        </div>
      ) : tab === "records" ? (
        <div className="review-grid">
          {dataset?.documents.flatMap((doc: Json) =>
            ["entities", "events", "relations"].flatMap((kind) =>
              (doc[kind] || []).map((record: Json) => (
                <section
                  className="panel"
                  key={doc.id + kind + record.local_id}
                >
                  <div className="panel-heading">
                    <h3>
                      {record.label ||
                        record.relation_type ||
                        "Převod vlastnictví"}
                    </h3>
                    <Badge status={record.status} />
                  </div>
                  <small>
                    {doc.id} · {record.local_id}
                  </small>
                  {record.type && <p>{entityTypeLabel(record)}</p>}
                  {record.type_definition && <p>{record.type_definition}</p>}
                  {record.type === "Event" && <p>{eventTitle(record)}</p>}
                  {record.participants && <p>{participantSummary(record, doc.entities)}</p>}
                  {record.proposed_definition && <p>Návrh typu: {record.proposed_definition}</p>}
                  {record.source_entity && <p>{doc.entities.find((e: Json) => e.local_id === record.source_entity)?.label || record.source_entity} → {doc.entities.find((e: Json) => e.local_id === record.target_entity)?.label || record.target_entity}</p>}
                  <Confidence value={record.confidence_percent} />
                  {record.time && <p>{record.time.original_text}</p>}
                  {record.transferred_object && (
                    <p>
                      {doc.entities.find(
                        (e: Json) => e.local_id === record.former_owner,
                      )?.label || "Neuvedený převodce"}{" "}
                      →{" "}
                      {doc.entities.find(
                        (e: Json) => e.local_id === record.acquirer,
                      )?.label || "Neuvedený nabyvatel"}
                      <br />
                      {
                        doc.entities.find(
                          (e: Json) => e.local_id === record.transferred_object,
                        )?.label
                      }
                    </p>
                  )}
                  <div className="actions">
                    <button className="secondary" onClick={() => quote(doc.id)}>
                      Zdrojový text
                    </button>
                    <button
                      className="primary"
                      disabled={!reviewer.trim()}
                      onClick={() =>
                        setRecordModal({
                          document_id: doc.id,
                          kind,
                          record,
                          evidence: doc.evidence.filter((q: Json) =>
                            record.evidence_ids.includes(q.local_id),
                          ),
                        })
                      }
                    >
                      Posoudit záznam
                    </button>
                  </div>
                </section>
              )),
            ),
          )}
        </div>
      ) : (
        <>
          <div className="review-grid">
            {candidates.map((candidate) => (
              <section
                className="panel"
                key={candidate.document_id + candidate.local_id}
              >
                <div className="panel-heading">
                  <h3>{candidate.proposed_type}</h3>
                  <Badge status={candidate.status} />
                </div>
                <p>{candidate.description}</p>
                <Confidence value={candidate.confidence_percent} />
                <p className="muted">
                  Ruční posouzení významu a schématu; samotné skóre tento návrh
                  nepřijímá.
                </p>
                <small>
                  {candidate.document_id} ·{" "}
                  {candidate.kind === "type_proposal"
                    ? "Návrh nového typu"
                    : "Kandidátní tvrzení"}
                </small>
                <div className="actions">
                  <button
                    className="secondary"
                    onClick={() => quote(candidate.document_id)}
                  >
                    <FileText size={16} />
                    Zobrazit důkazy
                  </button>
                  {candidate.kind === "type_proposal" && (
                    <button
                      className="primary"
                      disabled={!reviewer.trim()}
                      onClick={() => setTypeModal(candidate)}
                    >
                      Posoudit typ
                    </button>
                  )}
                </div>
              </section>
            ))}
          </div>
          {!candidates.length && (
            <Empty title="Žádné kandidátní informace">
              Nepodporované typy se do hlavního grafu nepřidávají automaticky.
            </Empty>
          )}
          <section className="panel">
            <div className="panel-heading">
              <h2>Vlastní registr typů</h2>
            </div>
            {registry?.custom?.map((entry: Json) => (
              <details key={entry.id}>
                <summary>
                  {entry.name} · {entry.status} · {entry.registry_version}
                </summary>
                <JsonView value={entry} />
              </details>
            ))}
            {!registry?.custom?.length && (
              <p className="muted">
                Zatím nebyl schválen žádný vlastní typ vztahu.
              </p>
            )}
          </section>
        </>
      )}
      {reader && <Reader doc={reader} onClose={() => setReader(null)} />}{" "}
      {recordModal && (
        <RecordDecision
          value={recordModal}
          runId={id!}
          reviewer={reviewer}
          onClose={() => setRecordModal(null)}
          onSaved={() => {
            setRecordModal(null);
            setVersion((v) => v + 1);
          }}
        />
      )}
      {typeModal && (
        <TypeReview
          candidate={typeModal}
          reviewer={reviewer}
          runId={id!}
          registry={registry}
          onClose={() => setTypeModal(null)}
          onSaved={() => {
            setVersion((v) => v + 1);
            setTypeModal(null);
          }}
        />
      )}
    </>
  );
}

function TypeReview({
  candidate,
  reviewer,
  runId,
  registry,
  onClose,
  onSaved,
}: {
  candidate: Json;
  reviewer: string;
  runId: string;
  registry?: Json;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { notify } = useApp();
  const [name, setName] = useState(candidate.proposed_type);
  const [definition, setDefinition] = useState(candidate.description);
  const [source, setSource] = useState("Person");
  const [target, setTarget] = useState("Person");
  const [check, setCheck] = useState("");
  const [symmetric, setSymmetric] = useState(false);
  const [error, setError] = useState("");
  const save = async (accepted: boolean) => {
    try {
      await post("/ontology/review", {
        run_id: runId,
        document_id: candidate.document_id,
        candidate_id: candidate.local_id,
        accepted,
        reviewer,
        name,
        definition,
        source_types: [source],
        target_types: [target],
        symmetric,
        standard_check: check,
      });
      notify("Rozhodnutí o typu je uloženo ve vlastním verzovaném registru.");
      onSaved();
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <Modal title="Posouzení nového typu vztahu" onClose={onClose} wide>
      <ErrorBox message={error} />
      <div className="notice">
        Schválení definuje typ. Samotný kandidátní popis bez typovaných
        koncových bodů se tím nestává doloženou hranou grafu.
      </div>
      <label className="field">
        Název typu
        <input value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="field">
        Definice
        <textarea
          rows={3}
          value={definition}
          onChange={(e) => setDefinition(e.target.value)}
        />
      </label>
      <div className="form-grid">
        {[
          ["Zdrojový typ", source, setSource],
          ["Cílový typ", target, setTarget],
        ].map(([label, value, set], i) => (
          <label className="field" key={i}>
            {label as string}
            <select
              value={value as string}
              onChange={(e) => (set as (v: string) => void)(e.target.value)}
            >
              {Object.entries(types)
                .filter(([key]) =>
                  entityTypes.includes(key),
                )
                .map(([key, label]) => (
                  <option value={key} key={key}>
                    {label}
                  </option>
                ))}
            </select>
          </label>
        ))}
      </div>
      <label className="check-row">
        <input
          type="checkbox"
          checked={symmetric}
          onChange={(e) => setSymmetric(e.target.checked)}
        />
        Symetrický vztah
      </label>
      <details>
        <summary>Existující vztahy a jejich sémantika</summary>
        <JsonView value={registry?.standard?.relationships} />
      </details>
      <label className="field">
        Výsledek ověření CIDOC CRM a sémantických duplicit
        <textarea
          rows={4}
          value={check}
          onChange={(e) => setCheck(e.target.value)}
          placeholder="Proč nevyhovuje existující standardní pojem ani modelování událostí? Uveď prověřené pojmy a důvod vlastního typu."
        />
      </label>
      <footer>
        <button
          className="secondary danger"
          disabled={check.trim().length < 20}
          onClick={() => save(false)}
        >
          Zamítnout typ
        </button>
        <button
          className="primary"
          disabled={check.trim().length < 20}
          onClick={() => save(true)}
        >
          Schválit ve vlastním registru
        </button>
      </footer>
    </Modal>
  );
}

function RecordDecision({
  value,
  runId,
  reviewer,
  onClose,
  onSaved,
}: {
  value: Json;
  runId: string;
  reviewer: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const decide = async (accepted: boolean) => {
    setBusy(true);
    try {
      await post(`/runs/${runId}/record-review`, {
        document_id: value.document_id,
        kind: value.kind,
        local_id: value.record.local_id,
        accepted,
        reviewer,
        reason,
      });
      onSaved();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title="Lidská revize extrakce" onClose={onClose} wide>
      <ErrorBox message={error} />
      <div className="notice">
        Přijetí vyjadřuje shodu tvrzení s dokumentem. Povinné kontroly
        referencí, důkazů, modality a datace zůstávají platné.
      </div>
      <JsonView value={value.record} />
      {value.record.type === "Other" && (
        <div className="notice">
          Návrh typu {value.record.proposed_type} zůstává k revizi. Přijetí do
          hlavního grafu vyžaduje samostatné rozšíření schváleného registru.
        </div>
      )}
      <Confidence value={value.record.confidence_percent} />
      {value.evidence.map((q: Json) => (
        <blockquote key={q.local_id}>„{q.text}“</blockquote>
      ))}
      <label className="field">
        Důvod rozhodnutí
        <textarea
          rows={3}
          maxLength={200}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </label>
      <footer>
        <button
          className="secondary danger"
          disabled={busy || reason.trim().length < 5}
          onClick={() => decide(false)}
        >
          Zamítnout
        </button>
        <button
          className="primary"
          disabled={busy || reason.trim().length < 5 || value.record.type === "Other"}
          onClick={() => decide(true)}
        >
          Přijmout zdrojové tvrzení
        </button>
      </footer>
    </Modal>
  );
}
