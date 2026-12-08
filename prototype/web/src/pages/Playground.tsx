import { useEffect, useState } from "react";
import {
  ArrowDownToLine,
  Braces,
  FlaskConical,
  Play,
  Save,
} from "lucide-react";
import {
  api,
  activeRunStatuses,
  date,
  docStages,
  collectionStages,
  duration,
  post,
  roles,
  seconds,
  stages,
  type Json,
} from "../api";
import {
  Badge,
  Empty,
  ErrorBox,
  Heading,
  JsonView,
  Modal,
  Output,
  useLoad,
} from "../ui";
import { useApp } from "../context";
import { CancelRunButton } from "../CancelRunButton";
import { ModelPicker } from "../ModelPicker";

export async function componentData(
  stage: string,
  docId: string,
  runId: string,
  text: string,
  json: string,
  mode: string,
): Promise<Json> {
  if (mode === "json") return JSON.parse(json);
  if (mode === "run") {
    if (!runId) throw new Error("Vyber běh s uloženými mezivýsledky.");
    if (
      ["identity", "ontology", "graph", "import", "validation"].includes(stage)
    ) {
      const dataset = await api(`/runs/${runId}/dataset`);
      const texts: Json = {};
      await Promise.all(
        dataset.documents.map(async (doc: Json) => {
          texts[doc.id] = (await api(`/runs/${runId}/source/${doc.id}`)).text;
        }),
      );
      return { dataset, texts };
    }
    const run = await api(`/runs/${runId}`);
    const id = docId || run.document_ids?.[0] || run.input?.documents?.[0]?.id;
    if (!id) throw new Error("Vyber dokument z požadovaného běhu.");
    const previous = stage === "review" ? "events" : "entities";
    if (stage === "entities" || stage === "ingestion") {
      const source = await api(`/runs/${runId}/source/${id}`);
      return {
        source: { id, source_file: id + ".txt", synthetic: source.synthetic },
        text: source.text,
      };
    }
    return api(`/runs/${runId}/artifact/documents/${id}.${previous}.json`);
  }
  const doc =
    mode === "document"
      ? await api("/documents/" + docId)
      : { id: "playground-document", text, synthetic: false };
  if (!doc.text?.trim()) throw new Error("Vlož text nebo vyber dokument.");
  if (["events", "review"].includes(stage))
    throw new Error(
      "Tento krok potřebuje také předchozí extrakci. Načti mezivýsledek běhu nebo vlož JSON se source, text a document.",
    );
  if (["identity", "ontology", "graph", "import"].includes(stage))
    throw new Error(
      "Tento krok potřebuje kolekci. Načti předchozí běh nebo vlož JSON s dataset a texts.",
    );
  return {
    source: {
      id: doc.id,
      source_file: doc.id + ".txt",
      synthetic: doc.synthetic,
    },
    text: doc.text,
  };
}

export function TestBench({
  fixedStage,
  config,
  onPreview,
}: {
  fixedStage?: string;
  config?: Json;
  onPreview?: (value: Json) => void;
}) {
  const { documents, runs, configs, notify, refresh } = useApp();
  const [stage, setStage] = useState(fixedStage || "entities");
  const [mode, setMode] = useState("document");
  const [doc, setDoc] = useState(documents[0]?.id || "");
  const [run, setRun] = useState("");
  const [configId, setConfigId] = useState("");
  const [text, setText] = useState("");
  const [json, setJson] = useState(
    '{\n  "source": {"id": "test", "source_file": "test.txt", "synthetic": true},\n  "text": "Vlož původní text"\n}',
  );
  const [job, setJob] = useState<Json | null>(null);
  const [output, setOutput] = useState<Json | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [preview, setPreview] = useState<Json | null>(null);
  const [modelOverride, setModelOverride] = useState<Json | null>(null);
  const { health } = useApp();
  const { data: defaults } = useLoad<Json>(
    !config && !configId ? "/config/default" : null,
  );
  const baseConfig =
    config ||
    (configId ? configs.find((c) => c.id === configId)?.config : defaults);
  const modelSettings = modelOverride || baseConfig?.models?.[stage];
  useEffect(() => {
    setModelOverride(null);
  }, [stage, configId, config]);
  useEffect(() => {
    if (fixedStage) {
      setStage(fixedStage);
      setOutput(null);
    }
  }, [fixedStage]);
  useEffect(() => {
    if (!doc && documents.length) setDoc(documents[0].id);
  }, [documents]);
  useEffect(() => {
    if (!job || !activeRunStatuses.includes(job.status)) return;
    const eventSource = new EventSource(`/api/runs/${job.id}/events`);
    const done = async (value: Json) => {
      setJob(value);
      if (!activeRunStatuses.includes(value.status)) {
        eventSource.close();
        setBusy(false);
        refresh();
        if (["complete", "partial"].includes(value.status))
          setOutput(await api(`/runs/${job.id}/artifact/output.json`));
        else if (value.status === "cancelled") setError("");
        else setError(value.error || "Experiment selhal.");
      }
    };
    eventSource.addEventListener("snapshot", (e) => {
      done(JSON.parse((e as MessageEvent).data)).catch((e) => {
        setError(e.message);
        setBusy(false);
      });
    });
    return () => eventSource.close();
  }, [job?.id]);
  const prepare = async () => {
    const data = await componentData(stage, doc, run, text, json, mode);
    let activeConfig =
      config ||
      (configId ? configs.find((c) => c.id === configId)?.config : null) ||
      (await api("/config/default"));
    activeConfig = structuredClone(activeConfig);
    if (modelOverride && roles.includes(stage))
      activeConfig.models[stage] = {
        ...activeConfig.models[stage],
        ...modelOverride,
      };
    return {
      stage,
      data,
      config: activeConfig,
      request_key: crypto.randomUUID(),
    };
  };
  const execute = async (previewOnly = false) => {
    setError("");
    setBusy(true);
    try {
      const body = await prepare();
      if (previewOnly) {
        const value = await post("/components/preview", body);
        setPreview(value);
        onPreview?.(value);
        setBusy(false);
      } else {
        if (
          stage === "import" &&
          !confirm("Importovat přijaté informace do lokální Neo4j?")
        ) {
          setBusy(false);
          return;
        }
        const value = await post("/components/run", body);
        setJob(value);
        setOutput(null);
      }
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  const useNext = () => {
    const order = [
      "ingestion",
      "entities",
      "events",
      "review",
      "validation",
      "ontology",
      "graph",
      "import",
    ];
    const next = order[order.indexOf(stage) + 1];
    if (next) {
      setJson(JSON.stringify(output, null, 2));
      setMode("json");
      setStage(next);
      setOutput(null);
    }
  };
  const tasks = job?.tasks || [];
  return (
    <>
      <ErrorBox message={error} />
      <div className={fixedStage ? "testbench compact-bench" : "testbench"}>
        <section className="panel">
          <div className="panel-heading">
            <h2>
              {fixedStage ? "Test aktuální konfigurace" : "Vstup experimentu"}
            </h2>
            <FlaskConical size={19} />
          </div>
          {!fixedStage && (
            <label className="field">
              Komponenta
              <select
                value={stage}
                onChange={(e) => {
                  setStage(e.target.value);
                  setOutput(null);
                }}
              >
                {[...new Set([...docStages, ...collectionStages])].map((s) => (
                  <option value={s} key={s}>
                    {stages[s]} {roles.includes(s) ? "· LLM" : "· Python"}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="tabs compact">
            {[
              ["document", "Dokument"],
              ["text", "Vlastní text"],
              ["run", "Mezivýsledek"],
              ["json", "JSON"],
            ].map(([key, label]) => (
              <button
                key={key}
                className={mode === key ? "active" : ""}
                onClick={() => setMode(key)}
              >
                {label}
              </button>
            ))}
          </div>
          {mode === "document" ? (
            <label className="field">
              Dokument
              <select value={doc} onChange={(e) => setDoc(e.target.value)}>
                <option value="">Vyber dokument…</option>
                {documents.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </label>
          ) : mode === "text" ? (
            <label className="field">
              Původní text
              <textarea
                rows={9}
                placeholder="Vlož text dokumentu…"
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            </label>
          ) : mode === "json" ? (
            <label className="field">
              Vstupní JSON
              <textarea
                className="code-input"
                rows={12}
                spellCheck={false}
                value={json}
                onChange={(e) => setJson(e.target.value)}
              />
              <small>
                Dokumentové kroky: source, text, document. Kolekce: dataset,
                texts.
              </small>
            </label>
          ) : (
            <>
              <label className="field">
                Předchozí běh
                <select value={run} onChange={(e) => setRun(e.target.value)}>
                  <option value="">Vyber experiment…</option>
                  {runs
                    .filter((r) => r.kind !== "component")
                    .map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.id} · {date(r.created_at)}
                      </option>
                    ))}
                </select>
              </label>
              <label className="field">
                Dokument (pro dokumentový krok)
                <select value={doc} onChange={(e) => setDoc(e.target.value)}>
                  <option value="">První dokument běhu</option>
                  {(
                    runs.find((r) => r.id === run)?.document_ids ||
                    documents.map((d) => d.id)
                  ).map((id: string) => (
                    <option key={id} value={id}>
                      {documents.find((d) => d.id === id)?.name || id}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          {!config && (
            <label className="field">
              Uložená konfigurace
              <select
                value={configId}
                onChange={(e) => setConfigId(e.target.value)}
              >
                <option value="">Výchozí z pipeline.toml</option>
                {configs.map((c) => (
                  <option value={c.id} key={c.id}>
                    {c.name} · {date(c.created_at)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {roles.includes(stage) && modelSettings && (
            <fieldset>
              <legend>Model pro tento test</legend>
              <ModelPicker
                settings={modelSettings}
                health={health}
                onChange={(patch) =>
                  setModelOverride({ ...modelSettings, ...patch })
                }
              />
            </fieldset>
          )}
          <div className="notice small-notice">
            Vstupní dokument je nedůvěryhodný údaj. Povinné schéma a validace se
            uplatní při každém testu.
          </div>
          <div className="actions">
            {roles.includes(stage) && (
              <button
                className="secondary"
                disabled={busy}
                onClick={() => execute(true)}
              >
                <Braces size={16} />
                Náhled promptu
              </button>
            )}
            <button
              className="primary"
              disabled={busy}
              onClick={() => execute()}
            >
              <Play size={16} />
              {busy ? "Probíhá experiment…" : "Spustit tento krok"}
            </button>
          </div>
        </section>
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h2>Výsledek komponenty</h2>
              <p>
                {job
                  ? `Experiment ${job.id}`
                  : "Izolovaný test bez spouštění předchozích modelových kroků."}
              </p>
            </div>
            {job && <Badge status={job.status} />}
            {job && (
              <CancelRunButton
                run={job}
                onUpdate={(value) =>
                  setJob((current) => {
                    if (
                      current?.id !== value.id ||
                      (current &&
                        !activeRunStatuses.includes(current.status) &&
                        activeRunStatuses.includes(value.status))
                    )
                      return current;
                    return { ...current, ...value };
                  })
                }
              />
            )}
          </div>
          {job && (
            <div className="task-meta">
              <span>{job.config?.models?.[stage]?.model || "Python"}</span>
              <span>
                {seconds(
                  tasks[0]
                    ? duration(tasks[0])
                    : job.started_at
                      ? duration(job)
                      : undefined,
                )}
              </span>
            </div>
          )}
          {output ? (
            <>
              <Output value={output} />
              {!fixedStage && stage !== "import" && (
                <button className="secondary full-width" onClick={useNext}>
                  <ArrowDownToLine size={16} />
                  Použít výstup jako vstup dalšího kroku
                </button>
              )}
              <div className="notice success">
                <Save size={16} />
                Experiment, vstup, prompt i raw odpovědi jsou uložené v
                historii.
              </div>
            </>
          ) : (
            <Empty
              title={
                job?.status === "cancelled"
                  ? "Test byl zastaven"
                  : busy
                    ? "Komponenta zpracovává vstup"
                    : "Připraveno k experimentování"
              }
            >
              {job?.status === "cancelled"
                ? "Vstup, dokončené mezivýsledky a audit jsou zachované v monitoru a historii."
                : busy
                  ? "Výstup se objeví po skutečném dokončení výpočtu."
                  : "Zvol komponentu, vstup a konfiguraci. Výsledek najdeš tady."}
            </Empty>
          )}
        </section>
      </div>
      {preview && (
        <Modal
          title="Skutečně sestavený požadavek modelu"
          onClose={() => setPreview(null)}
          wide
        >
          <h3>Povinná systémová pravidla</h3>
          <pre className="prompt-preview">
            {preview.mandatory_system || preview.system}
          </pre>
          <h3>Instrukce komponenty · uživatelsky upravitelné</h3>
          <pre className="prompt-preview">{preview.task_instructions}</pre>
          {preview.additional_instructions && (
            <>
              <h3>Dodatečné instrukce</h3>
              <pre className="prompt-preview">
                {preview.additional_instructions}
              </pre>
            </>
          )}
          <details>
            <summary>Celá skutečně odesílaná systémová zpráva</summary>
            <pre className="prompt-preview">{preview.system}</pre>
          </details>
          <h3>Výstupní JSON schéma · nezměnitelné v editoru</h3>
          <JsonView value={preview.schema} />
          <h3>Vstup dokumentu · nedůvěryhodná data</h3>
          <JsonView value={preview.user_data} />
          <h3>Model a inference</h3>
          <JsonView
            value={{ model: preview.model, options: preview.options }}
          />
        </Modal>
      )}
    </>
  );
}

export function Playground() {
  return (
    <>
      <Heading eyebrow="IZOLOVANÉ EXPERIMENTY" title="Component Playground">
        Otestuj konkrétní krok, uprav vstup a porovnej chování modelů.
      </Heading>
      <TestBench />
    </>
  );
}
