import { useEffect, useState } from "react";
import {
  Check,
  Clock3,
  FileText,
  GitBranch,
  Layers,
  LoaderCircle,
  Network,
  Play,
  RotateCcw,
} from "lucide-react";
import {
  api,
  activeRunStatuses,
  collectionStages,
  date,
  docStages,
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
import { StageHelp } from "../StageHelp";
import { CancelRunButton } from "../CancelRunButton";

function executionLabel(stage: string, task?: Json) {
  if (task?.model) return task.model;
  if (!roles.includes(stage)) return "Deterministický krok";
  if (
    !task?.started_at &&
    ["requires_review", "skipped"].includes(task?.status)
  )
    return "Model nebyl spuštěn";
  return "Modelový krok";
}

export function Monitor() {
  const { runId, setRunId, runs, navigate, openStart, notify, refresh } =
    useApp();
  const id = runId && runs.some((r) => r.id === runId) ? runId : runs[0]?.id;
  const {
    data: run,
    setData,
    error,
  } = useLoad<Json>(id ? "/runs/" + id : null);
  const [tick, setTick] = useState(Date.now());
  const [task, setTask] = useState<Json | null>(null);
  const [view, setView] = useState("matrix");
  useEffect(() => {
    const timer = setInterval(() => setTick(Date.now()), 500);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    if (!id) return;
    const source = new EventSource("/api/runs/" + id + "/events");
    source.addEventListener("snapshot", (e) => {
      const value = JSON.parse((e as MessageEvent).data);
      setData(value);
      if (!activeRunStatuses.includes(value.status)) source.close();
    });
    return () => source.close();
  }, [id]);
  const ids =
    run?.document_ids || run?.input?.documents?.map((d: Json) => d.id) || [];
  const tasks: Json[] = run?.tasks || [];
  const find = (scope: string, stage: string) =>
    tasks.find((t) => t.scope === scope && t.stage === stage);
  const terminal = run && !activeRunStatuses.includes(run.status);
  const component = run?.kind === "component";
  const done = ids.filter(
    (scope: string) => find(scope, "validation")?.status === "complete",
  ).length;
  const elapsed = run?.started_at
    ? duration(
        { started_at: run.started_at, completed_at: run.completed_at },
        tick,
      )
    : run?.audit?.wall_seconds;
  const retry = async () => {
    try {
      const next = await post(`/runs/${id}/retry`, {});
      refresh();
      setRunId(next.id);
      notify("Byl vytvořen nový auditovaný běh.");
    } catch (e) {
      notify((e as Error).message, true);
    }
  };
  return (
    <>
      <Heading
        eyebrow="ZPRACOVÁNÍ V REÁLNÉM ČASE"
        title="Pipeline monitor"
        actions={
          <button className="primary" onClick={() => openStart()}>
            <Play size={16} />
            Nové zpracování
          </button>
        }
      >
        Skutečné stavy výpočtu, časy a mezivýsledky každého dokumentu.
      </Heading>
      <ErrorBox message={error} />
      {!id || !run ? (
        <Empty title="Zatím žádný běh">
          Vyber dokumenty a spusť první pipeline.
        </Empty>
      ) : (
        <>
          <section className="run-toolbar">
            <div>
              <GitBranch size={21} />
              <select
                aria-label="Sledovaný běh"
                value={id}
                onChange={(e) => setRunId(e.target.value)}
              >
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.id} · {date(r.created_at)}
                  </option>
                ))}
              </select>
              <Badge status={run.status} />
            </div>
            <div className="actions">
              <CancelRunButton
                run={run}
                onUpdate={(value) =>
                  setData((current) => {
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
              {terminal && run.kind !== "legacy" && (
                <button className="secondary" onClick={retry}>
                  <RotateCcw size={15} />
                  Zopakovat
                </button>
              )}
              {run.summary?.planned_nodes && (
                <button
                  className="primary"
                  onClick={() => navigate("graph", id)}
                >
                  <Network size={16} />
                  Otevřít graf
                </button>
              )}
            </div>
          </section>
          <div className="monitor-summary">
            <div>
              <span className={`monitor-orb ${run.status}`}>
                <GitBranch size={23} />
              </span>
              <div>
                <strong>
                  {run.status === "cancelling"
                    ? "Zastavuji běh…"
                    : run.status === "cancelled"
                      ? "Běh byl zastaven"
                      : component
                        ? run.status === "complete"
                          ? "Test komponenty byl dokončen"
                          : run.status === "partial"
                            ? "Test komponenty byl dokončen částečně"
                            : run.status === "running"
                              ? "Probíhá test komponenty"
                              : "Stav testu komponenty"
                        : run.status === "running"
                          ? "Probíhá zpracování kolekce"
                          : run.status === "complete"
                            ? "Zpracování bylo dokončeno"
                            : run.status === "partial"
                              ? "Část kolekce je připravena"
                              : "Stav experimentu"}
                </strong>
                <p>
                  {component
                    ? stages[run.stage] || run.stage
                    : `${done} z ${ids.length} dokumentů dokončeno`}{" "}
                  · {date(run.created_at)}
                </p>
              </div>
            </div>
            <div className="elapsed">
              <Clock3 size={17} />
              <strong>{seconds(elapsed)}</strong>
              <span>celková doba</span>
            </div>
          </div>
          <ErrorBox
            message={
              typeof run.error === "string" ? run.error : run.error?.message
            }
          />
          {run.status === "cancelling" && (
            <p className="notice">
              Zastavuji rozpracované požadavky. Nové kroky se nespustí; čekám na
              uvolnění všech úloh.
            </p>
          )}
          {run.status === "cancelled" && (
            <p className="notice">
              Běh byl zastaven na žádost uživatele. Hotové výsledky, vstupy a
              audit zůstaly uložené. Běh nebo dostupný krok můžeš zopakovat.
            </p>
          )}
          {run.status === "partial" && (
            <div className="notice">
              {Object.keys(run.summary?.failed_documents || {}).length > 0 && (
                <p>
                  Některé dokumenty selhaly. Jejich vstupy a audit zůstaly
                  zachované; graf obsahuje pouze úspěšně dokončené dokumenty.
                </p>
              )}
              {run.summary?.discarded_records > 0 && (
                <p>
                  Vyřazeno vadných položek: {run.summary.discarded_records}.
                  Validní záznamy pokračovaly do dalších kroků; původní odpovědi
                  a důvody vyřazení najdeš v auditu příslušného kroku.
                </p>
              )}
              {!Object.keys(run.summary?.failed_documents || {}).length &&
                !run.summary?.discarded_records && (
                  <p>
                    Některé kroky kolekce nebyly dokončeny. Důvod najdeš u
                    příslušného kroku níže; dostupné výsledky a audit zůstaly
                    zachované.
                  </p>
                )}
            </div>
          )}
          {run.kind === "legacy" && !tasks.length && (
            <div className="notice">
              Tento starší běh neobsahuje strukturované události kroků. Doby
              fází nelze zpětně rekonstruovat; dostupný je původní audit níže.
            </div>
          )}
          {component ? (
            <ComponentResult key={id} runId={id} run={run} />
          ) : (
            <>
              <div className="tabs">
                <button
                  className={view === "matrix" ? "active" : ""}
                  onClick={() => setView("matrix")}
                >
                  <Layers size={16} />
                  Dokumenty a kroky
                </button>
                <button
                  className={view === "workflow" ? "active" : ""}
                  onClick={() => setView("workflow")}
                >
                  <GitBranch size={16} />
                  Přehled pipeline
                </button>
              </div>
              {view === "matrix" ? (
                <section className="panel">
                  <div className="panel-heading">
                    <div>
                      <h2>Zpracování dokumentů</h2>
                      <p>
                        Kliknutím na stav otevřeš uložený vstup a výstup úlohy.
                      </p>
                    </div>
                    <span className="live-label">
                      <span className="service-dot available" />
                      {terminal ? "Uložený snapshot" : "Živé události"}
                    </span>
                  </div>
                  <div className="table-scroll">
                    <table className="matrix">
                      <thead>
                        <tr>
                          <th>Dokument</th>
                          {docStages.map((stage) => (
                            <th key={stage}>
                              <span className="stage-label">
                                {stages[stage]}
                                <StageHelp stage={stage} />
                              </span>
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {ids.map((scope: string) => (
                          <tr key={scope}>
                            <td>
                              <FileText size={17} />
                              <span title={scope}>
                                {run.document_names?.[scope] || scope}
                              </span>
                            </td>
                            {docStages.map((stage) => {
                              const item = find(scope, stage);
                              return (
                                <td key={stage}>
                                  <button
                                    disabled={!item}
                                    className={`matrix-cell ${item?.status || "waiting"}`}
                                    onClick={() => setTask(item || null)}
                                  >
                                    <Badge
                                      status={
                                        item?.status ||
                                        (terminal ? "unknown" : "waiting")
                                      }
                                    />
                                    <small>
                                      {item
                                        ? seconds(
                                            item.status === "queued" &&
                                              item.queued_at
                                              ? (tick -
                                                  new Date(
                                                    item.queued_at,
                                                  ).getTime()) /
                                                  1000
                                              : duration(item, tick),
                                          )
                                        : "—"}
                                    </small>
                                  </button>
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {!ids.length && (
                    <Empty title="Běh neobsahuje seznam dokumentů">
                      Dostupné podklady najdeš v technických údajích
                      experimentu.
                    </Empty>
                  )}
                </section>
              ) : (
                <div className="workflow-grid">
                  {docStages.map((stage, i) => {
                    const current = tasks.filter(
                      (t) => t.stage === stage && t.scope !== "collection",
                    );
                    return (
                      <section className="workflow-card" key={stage}>
                        <div className="workflow-title">
                          <span className="step-icon">
                            {i === 0 ? (
                              <FileText size={19} />
                            ) : (
                              <GitBranch size={19} />
                            )}
                          </span>
                          <h3>{stages[stage]}</h3>
                          <StageHelp stage={stage} />
                        </div>
                        <strong>
                          {
                            current.filter((t) => t.status === "complete")
                              .length
                          }
                          <span> / {ids.length} dokončeno</span>
                        </strong>
                        {current
                          .filter(
                            (t) =>
                              t.status === "running" || t.status === "queued",
                          )
                          .map((t) => (
                            <button
                              className="workflow-running"
                              key={t.task_id}
                              onClick={() => setTask(t)}
                            >
                              <LoaderCircle size={14} className="spin" />
                              {run.document_names?.[t.scope] || t.scope}
                              <small>{seconds(duration(t, tick))}</small>
                            </button>
                          ))}
                        {current.some((t) => t.status === "failed") && (
                          <Badge status="failed" />
                        )}
                      </section>
                    );
                  })}
                </div>
              )}
              <section className="panel collection-panel">
                <div className="panel-heading">
                  <div>
                    <h2>Kroky celé kolekce</h2>
                    <p>
                      Čekají na dokončení všech dokumentových úloh. Přijetí
                      identit řídí nastavená politika a samostatný volitelný
                      práh jistoty.
                    </p>
                  </div>
                  <Layers size={21} />
                </div>
                <div className="collection-steps">
                  {collectionStages.map((stage) => {
                    const item = find("collection", stage);
                    return (
                      <div className="collection-step-item" key={stage}>
                        <button
                          className={`collection-step ${item?.status || ""}`}
                          disabled={!item}
                          onClick={() => setTask(item || null)}
                        >
                          <span className="step-status">
                            {item?.status === "complete" ? (
                              <Check size={19} />
                            ) : item?.status === "running" ? (
                              <LoaderCircle className="spin" size={19} />
                            ) : (
                              <GitBranch size={19} />
                            )}
                          </span>
                          <strong>{stages[stage]}</strong>
                          <Badge status={item?.status} />
                          <small>{executionLabel(stage, item)}</small>
                          <small>{seconds(item && duration(item, tick))}</small>
                          {item?.reason && <small>{item.reason}</small>}
                        </button>
                        <StageHelp stage={stage} scope="collection" />
                      </div>
                    );
                  })}
                </div>
              </section>
            </>
          )}
          {run.kind === "component" && (
            <section className="panel">
              <div className="panel-heading">
                <h2>Úlohy experimentu</h2>
              </div>
              {tasks.map((t) => (
                <div className="component-task-item" key={t.task_id}>
                  <button className="run-row" onClick={() => setTask(t)}>
                    <strong>{stages[t.stage]}</strong>
                    <Badge status={t.status} />
                    <small>{seconds(duration(t, tick))}</small>
                  </button>
                  <StageHelp
                    stage={t.stage}
                    scope={t.scope === "collection" ? "collection" : "document"}
                  />
                </div>
              ))}
            </section>
          )}
          <details className="panel technical">
            <summary>Technické údaje experimentu a konfigurace</summary>
            <JsonView
              value={{
                id: run.id,
                schema_version: run.schema_version,
                config: run.config,
                audit: run.audit,
              }}
            />
            <a
              className="secondary"
              href={`/api/runs/${id}/artifact/config.json`}
              download
            >
              Stáhnout konfiguraci
            </a>
          </details>
        </>
      )}
      {task && id && (
        <TaskDetail
          runId={id}
          task={tasks.find((t) => t.task_id === task.task_id) || task}
          onClose={() => setTask(null)}
        />
      )}
    </>
  );
}

function ComponentResult({ runId, run }: { runId: string; run: Json }) {
  const hasOutput = ["complete", "partial"].includes(run.status);
  const { data: output, error } = useLoad<Json>(
    hasOutput ? `/runs/${runId}/artifact/output.json` : null,
  );
  return (
    <section className="panel" aria-label="Výsledek komponenty">
      <div className="panel-heading">
        <div>
          <h2>Výsledek komponenty</h2>
          <p className="stage-label">
            {stages[run.stage] || run.stage}
            <StageHelp
              stage={run.stage}
              scope={run.input?.dataset ? "collection" : "document"}
            />
          </p>
        </div>
        {hasOutput && (
          <a
            className="secondary"
            href={`/api/runs/${runId}/artifact/output.json`}
            download
          >
            Stáhnout výstup JSON
          </a>
        )}
      </div>
      <p className="notice">
        Jde o samostatný test vybraného kroku. Navazující kroky pipeline se
        automaticky nespouštějí.
      </p>
      <ErrorBox message={error} />
      {output ? (
        <Output value={output} />
      ) : hasOutput ? (
        <p>
          {error
            ? "Výsledek se nepodařilo načíst. Uložený JSON můžeš otevřít odkazem výše."
            : "Načítám uložený výsledek…"}
        </p>
      ) : (
        <Empty
          title={
            run.status === "cancelled"
              ? "Test byl zastaven"
              : run.status === "failed" || run.status === "interrupted"
                ? "Test nebyl dokončen"
                : "Výsledek se připravuje"
          }
        >
          Vstup a dostupný audit najdeš v úlohách experimentu níže.
        </Empty>
      )}
    </section>
  );
}

function TaskDetail({
  runId,
  task,
  onClose,
}: {
  runId: string;
  task: Json;
  onClose: () => void;
}) {
  const { notify, refresh, navigate } = useApp();
  const [tab, setTab] = useState("output");
  const [artifact, setArtifact] = useState<Json | null>(null);
  const { data: files = [] } = useLoad<string[]>(`/runs/${runId}/artifacts`);
  const logs = files.filter((file) =>
    file.startsWith(`stages/${task.scope}/${task.stage}/`),
  );
  return (
    <Modal title={stages[task.stage] || task.stage} onClose={onClose} wide>
      <div className="task-meta">
        <StageHelp
          stage={task.stage}
          scope={task.scope === "collection" ? "collection" : "document"}
        />
        <Badge status={task.status} />
        <span>{executionLabel(task.stage, task)}</span>
        <span>Výpočet {seconds(duration(task))}</span>
        <span>
          Fronta{" "}
          {seconds(
            task.queue_seconds ??
              (task.status === "queued" && task.queued_at
                ? (Date.now() - new Date(task.queued_at).getTime()) / 1000
                : undefined),
          )}
        </span>
        {task.prompt_version && <span>Prompt {task.prompt_version}</span>}
      </div>
      <ErrorBox message={task.error} />
      {task.reason && <p className="notice">{task.reason}</p>}
      {task.recovery?.artifact && (
        <a
          className="secondary"
          href={`/api/runs/${runId}/artifact/${task.recovery.artifact}`}
          download
        >
          Vyřazené položky a důvody (JSON)
        </a>
      )}
      {![...activeRunStatuses, "skipped"].includes(task.status) && (
        <div className="actions">
          <button
            className="secondary"
            onClick={async () => {
              if (
                task.stage === "import" &&
                !confirm("Zopakovat import této kolekce do Neo4j?")
              )
                return;
              try {
                const next = await post(`/runs/${runId}/retry-stage`, {
                  scope: task.scope,
                  stage: task.stage,
                });
                refresh();
                onClose();
                navigate("pipeline", next.id);
              } catch (e) {
                notify((e as Error).message, true);
              }
            }}
          >
            <RotateCcw size={15} />
            Zopakovat pouze tento krok
          </button>
          <small>Vznikne samostatný experiment z uloženého vstupu.</small>
        </div>
      )}
      <div className="tabs">
        {[
          ["output", "Výstup"],
          ["input", "Vstup"],
          ["logs", "Audit a raw odpověď"],
        ].map(([key, label]) => (
          <button
            key={key}
            className={tab === key ? "active" : ""}
            onClick={() => setTab(key)}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "output" ? (
        task.output ? (
          <Output value={task.output} />
        ) : (
          <Empty
            title={
              task.status === "cancelled"
                ? "Krok byl zastaven"
                : task.status === "failed" || task.status === "interrupted"
                  ? "Validovaný výstup nevznikl"
                  : task.status === "requires_review" && !task.started_at
                    ? "Krok nebyl spuštěn"
                    : task.status === "skipped"
                      ? "Krok byl přeskočen"
                      : "Výstup zatím není dostupný"
            }
          >
            {task.status === "cancelled" ? (
              "Výstup tohoto kroku nevznikl, protože byl běh zastaven. Již uložené podklady jsou dostupné v záložce Vstup a v auditu."
            ) : task.status === "failed" || task.status === "interrupted" ? (
              <>
                Krok skončil chybou nebo byl přerušen. Dostupné odpovědi najdeš
                v záložce{" "}
                <button className="text-button" onClick={() => setTab("logs")}>
                  Audit a raw odpověď
                </button>
                .
              </>
            ) : task.status === "requires_review" && !task.started_at ? (
              "Výstup nevznikl. Před opakováním kroku vyřeš uvedený důvod odložení."
            ) : task.status === "skipped" ? (
              "Výstup nevznikl, protože byl krok přeskočen."
            ) : (
              "Úloha ještě neskončila."
            )}
          </Empty>
        )
      ) : tab === "input" ? (
        <JsonView value={task.input} />
      ) : (
        <>
          <p className="muted">
            Každý pokus obsahuje přesný prompt, syrovou odpověď a výsledek
            validace včetně tokenů.
          </p>
          <div className="artifact-list">
            {logs.map((file) => (
              <button
                className="secondary"
                key={file}
                onClick={async () =>
                  setArtifact(await api(`/runs/${runId}/artifact/${file}`))
                }
              >
                {file.split("/").at(-1)}
              </button>
            ))}
          </div>
          {artifact && <JsonView value={artifact} />}
          <small>ID úlohy: {task.task_id}</small>
        </>
      )}
    </Modal>
  );
}
