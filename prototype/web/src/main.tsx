import React, { useEffect, useState, createContext, useContext } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  ArrowUpRight,
  Bell,
  BookOpen,
  Boxes,
  Check,
  ChevronRight,
  CircleHelp,
  FileText,
  FlaskConical,
  GitBranch,
  History,
  LayoutDashboard,
  Menu,
  Moon,
  Network,
  Play,
  Plus,
  Settings2,
  ShieldCheck,
  Sun,
  Upload,
  X,
} from "lucide-react";
import {
  api,
  activeRunStatuses,
  date,
  docStages,
  seconds,
  statusLabels,
  stages,
  post,
  type Json,
} from "./api";
import { Badge, Empty, ErrorBox, Heading, Modal, useLoad } from "./ui";
import { Documents } from "./pages/Documents";
import { Monitor } from "./pages/Monitor";
import { Graph } from "./pages/Graph";
import { Configuration } from "./pages/Configuration";
import { Playground } from "./pages/Playground";
import { HistoryPage, Review } from "./pages/History";
import { UsageOverview } from "./UsageOverview";
import "./style.css";

import { Context, useApp, type AppContext } from "./context";
const navigation = [
  { id: "dashboard", label: "Přehled", icon: LayoutDashboard },
  { id: "documents", label: "Dokumenty", icon: FileText },
  { id: "pipeline", label: "Pipeline monitor", icon: GitBranch },
  { id: "graph", label: "Znalostní graf", icon: Network },
  { id: "playground", label: "Playground", icon: FlaskConical },
  { id: "history", label: "Historie experimentů", icon: History },
  { id: "review", label: "Revize návrhů", icon: ShieldCheck },
  { id: "settings", label: "Konfigurace pipeline", icon: Settings2 },
];

function App() {
  const [page, setPage] = useState(
    location.hash.slice(1).split("?")[0] || "dashboard",
  );
  const [runId, setRunId] = useState(localStorage.getItem("kg-run") || "");
  const [version, setVersion] = useState(0);
  const [healthVersion, setHealthVersion] = useState(0);
  const [toast, setToast] = useState<{
    message: string;
    error: boolean;
  } | null>(null);
  const [theme, setTheme] = useState(
    localStorage.getItem("kg-theme") || "light",
  );
  const [menu, setMenu] = useState(false);
  const [start, setStart] = useState<string[] | null>(null);
  const docsLoad = useLoad<Json[]>("/documents", version, []);
  const runsLoad = useLoad<Json[]>("/runs", version, []);
  const configsLoad = useLoad<Json[]>("/configs", version, []);
  const healthLoad = useLoad<Json>("/health", healthVersion, {});
  useEffect(() => {
    const id = setInterval(() => setVersion((v) => v + 1), 8000);
    const h = setInterval(() => setHealthVersion((v) => v + 1), 20000);
    const fn = () =>
      setPage(location.hash.slice(1).split("?")[0] || "dashboard");
    window.addEventListener("hashchange", fn);
    return () => {
      clearInterval(id);
      clearInterval(h);
      window.removeEventListener("hashchange", fn);
    };
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("kg-theme", theme);
  }, [theme]);
  useEffect(() => {
    if (runId) localStorage.setItem("kg-run", runId);
  }, [runId]);
  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(null), 7000);
    return () => clearTimeout(id);
  }, [toast]);
  const navigate = (next: string, id?: string) => {
    if (id) setRunId(id);
    setPage(next);
    location.hash = next;
    setMenu(false);
  };
  const refresh = () => {
    setVersion((v) => v + 1);
    setHealthVersion((v) => v + 1);
  };
  const value: AppContext = {
    documents: docsLoad.data || [],
    runs: runsLoad.data || [],
    configs: configsLoad.data || [],
    health: healthLoad.data || {},
    refresh,
    notify: (message, error = false) => setToast({ message, error }),
    navigate,
    runId,
    setRunId,
    openStart: (ids = []) => setStart(ids),
  };
  const active = value.runs.find((r) => activeRunStatuses.includes(r.status));
  return (
    <Context.Provider value={value}>
      <div className="app-shell">
        <aside className={`sidebar ${menu ? "open" : ""}`}>
          <a className="brand" href="#dashboard">
            <span className="brand-mark">
              <Network size={24} />
            </span>
            <span>
              KG <b>EXPLORER</b>
              <small>Document Intelligence</small>
            </span>
          </a>
          <div className="workspace-label">PRACOVNÍ PROSTOR</div>
          <nav>
            {navigation.map((item) => (
              <button
                key={item.id}
                className={`nav-item ${page === item.id ? "active" : ""}`}
                onClick={() => navigate(item.id)}
              >
                <item.icon size={19} />
                {item.label}
                {item.id === "pipeline" && active && (
                  <span className="nav-live" />
                )}
              </button>
            ))}
          </nav>
          <div className="sidebar-bottom">
            <div className="local-note">
              <span className="status-dot" />
              Lokální pracovní prostředí
              <small>Dokumenty zůstávají na tvém zařízení</small>
            </div>
            <div className="project-avatar">
              <span>KG</span>
              <div>
                Diplomová práce<small>FIT VUT · Experimentální prototyp</small>
              </div>
            </div>
          </div>
        </aside>
        {menu && (
          <button
            className="menu-scrim"
            aria-label="Zavřít navigaci"
            onClick={() => setMenu(false)}
          />
        )}
        <div className="main-shell">
          <header className="topbar">
            <div className="breadcrumb">
              <button
                className="icon-button mobile-menu"
                aria-label="Otevřít navigaci"
                onClick={() => setMenu(!menu)}
              >
                <Menu size={20} />
              </button>
              <BookOpen size={16} />
              <span>Extrakce znalostí</span>
              <ChevronRight size={14} />
              <strong>{navigation.find((n) => n.id === page)?.label}</strong>
            </div>
            <div className="topbar-tools">
              <span className="local-pill">LOKÁLNÍ REŽIM</span>
              <button
                aria-label={theme === "dark" ? "Světlý režim" : "Tmavý režim"}
                className="icon-button"
                onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
              >
                {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
              </button>
              <a
                href="/docs"
                target="_blank"
                rel="noreferrer"
                className="icon-button"
                aria-label="Dokumentace API"
              >
                <CircleHelp size={18} />
              </a>
              <span className="avatar">MK</span>
            </div>
          </header>
          <main className={page === "graph" ? "graph-page" : undefined}>
            <ErrorBox
              message={docsLoad.error || runsLoad.error || configsLoad.error}
            />
            {page === "dashboard" ? (
              <Dashboard />
            ) : page === "documents" ? (
              <Documents />
            ) : page === "pipeline" ? (
              <Monitor />
            ) : page === "graph" ? (
              <Graph />
            ) : page === "playground" ? (
              <Playground />
            ) : page === "settings" ? (
              <Configuration />
            ) : page === "review" ? (
              <Review />
            ) : page === "history" ? (
              <HistoryPage />
            ) : (
              <Empty title="Stránka neexistuje">
                <button onClick={() => navigate("dashboard")}>
                  Otevřít přehled
                </button>
              </Empty>
            )}
          </main>
          <footer className="app-footer">
            <span>
              KG Explorer <span className="muted">/</span> Extrakce faktů a
              znalostních grafů z dokumentů
            </span>
            <span>Schéma 1.4 · CIDOC CRM 7.1.3</span>
          </footer>
        </div>
        {toast && (
          <div
            role={toast.error ? "alert" : "status"}
            className={`toast ${toast.error ? "error" : ""}`}
          >
            {toast.error ? <Bell size={18} /> : <Check size={18} />}
            <span>{toast.message}</span>
            <button
              className="icon-button"
              aria-label="Zavřít zprávu"
              onClick={() => setToast(null)}
            >
              <X size={16} />
            </button>
          </div>
        )}
        {start !== null && (
          <StartDialog initial={start} onClose={() => setStart(null)} />
        )}
      </div>
    </Context.Provider>
  );
}

function Dashboard() {
  const { documents, runs, health, navigate, openStart } = useApp();
  const latest = runs.find(
    (r) => ["complete", "partial"].includes(r.status) && r.kind !== "component",
  );
  const stats = latest?.summary || {};
  const { data: revisions = [] } = useLoad<Json[]>(
    latest ? `/runs/${latest.id}/revisions` : null,
  );
  const { data: latestDataset } = useLoad<Json>(
    latest
      ? `/runs/${latest.id}/dataset${revisions.at(-1)?.id ? "?revision=" + revisions.at(-1)!.id : ""}`
      : null,
  );
  const pending = latestDataset
    ? latestDataset.identity_links.filter(
        (link: Json) => link.status === "requires_review",
      ).length +
      latestDataset.documents.reduce(
        (sum: number, doc: Json) =>
          sum +
          [
            ...doc.entities,
            ...doc.events,
            ...(doc.relations || []),
            ...doc.candidates,
          ].filter((item: Json) =>
            ["requires_review", "unsupported_type"].includes(item.status),
          ).length,
        0,
      )
    : undefined;
  const active = runs.find((r) => activeRunStatuses.includes(r.status));
  return (
    <>
      <Heading
        eyebrow="VÍTEJ V PRACOVNÍM PROSTORU"
        title="Od dokumentů k souvislostem."
        actions={
          <button className="primary" onClick={() => openStart()}>
            <Play size={16} />
            Spustit pipeline
          </button>
        }
      >
        Vytěžuj fakta, sleduj jejich původ a objevuj propojení mezi dokumenty.
      </Heading>
      <section className="system-strip">
        <span className="strip-title">
          <Activity size={17} />
          Stav systému
        </span>
        {["backend", "ollama", "openrouter", "neo4j"].map((key) => (
          <div key={key}>
            <span
              className={`service-dot ${health[key]?.status || "loading"}`}
            />
            <strong>
              {key === "backend"
                ? "Backend API"
                : key === "ollama"
                  ? "Ollama"
                  : key === "openrouter"
                    ? "OpenRouter"
                    : "Neo4j"}
            </strong>
            <span className="muted">
              {health[key] ? statusLabels[health[key].status] : "Ověřuji…"}
            </span>
          </div>
        ))}
        <span className="system-models">
          {health.ollama?.models?.length ?? "—"} lokálních modelů
        </span>
      </section>
      <div className="stats-grid">
        {[
          {
            label: "Dokumenty v knihovně",
            value: documents.length,
            icon: FileText,
            color: "blue",
          },
          {
            label: "Přijaté entity",
            value: stats.accepted_entities ?? "—",
            icon: Boxes,
            color: "purple",
          },
          {
            label: "Události / hrany grafu",
            value:
              stats.accepted_events == null
                ? "—"
                : `${stats.accepted_events} / ${stats.planned_edges}`,
            icon: Network,
            color: "teal",
          },
          {
            label: "Návrhy ke kontrole",
            value: pending ?? "—",
            icon: ShieldCheck,
            color: "orange",
          },
        ].map((s) => (
          <div className="stat-card" key={s.label}>
            <div className="stat-top">
              <span>{s.label}</span>
              <span className={`stat-icon ${s.color}`}>
                <s.icon size={18} />
              </span>
            </div>
            <strong>{s.value}</strong>
            <small>
              {s.label === "Dokumenty v knihovně"
                ? "Připravené pro další experiment"
                : "Z posledního úspěšného běhu"}
            </small>
          </div>
        ))}
      </div>
      <UsageOverview />
      <section className="hero-panel">
        <div className="hero-copy">
          <span className="eyebrow">JEDEN PROCES. DOHLEDATELNÉ ZNALOSTI.</span>
          <h2>
            Každé tvrzení má svůj příběh.
            <br />A svůj zdroj.
          </h2>
          <p>
            Od původního textu přes extrakci až po znalostní graf. Prozkoumej
            osoby, události i důkazy v jediném pracovním prostoru.
          </p>
          <div className="actions">
            <button className="primary" onClick={() => navigate("documents")}>
              <Upload size={16} />
              Přidat dokumenty
            </button>
            <button
              className="secondary"
              onClick={() => navigate("graph", latest?.id || "reference")}
            >
              <Network size={16} />
              Prozkoumat graf
            </button>
          </div>
        </div>
        <div className="mini-graph" aria-hidden="true">
          <svg viewBox="0 0 400 260">
            <path d="M70 100L200 130L320 65M200 130L300 215M200 130L100 220M200 130L180 30" />
            <circle cx="70" cy="100" r="24" />
            <circle cx="320" cy="65" r="25" />
            <circle cx="300" cy="215" r="21" />
            <circle cx="100" cy="220" r="20" />
            <circle cx="180" cy="30" r="18" />
            <circle className="central" cx="200" cy="130" r="35" />
            <text x="70" y="104">
              osoba
            </text>
            <text x="320" y="69">
              objekt
            </text>
            <text x="300" y="219">
              důkaz
            </text>
            <text x="100" y="224">
              osoba
            </text>
            <text x="180" y="34">
              čas
            </text>
            <text x="200" y="134">
              událost
            </text>
          </svg>
          <span>ZNALOSTI S KONTEXTEM</span>
        </div>
      </section>
      <div className="dashboard-bottom">
        <section className="panel">
          <div className="panel-heading">
            <div>
              <h2>Poslední experimenty</h2>
              <p>Vstupy, modely a výsledky na jednom místě.</p>
            </div>
            <button className="subtle" onClick={() => navigate("history")}>
              Celá historie
            </button>
          </div>
          {!runs.length ? (
            <Empty title="První experiment teprve začíná">
              Nahraj dokumenty a spusť jejich zpracování.
            </Empty>
          ) : (
            runs.slice(0, 4).map((run) => (
              <button
                key={run.id}
                className="run-row"
                onClick={() => navigate("pipeline", run.id)}
              >
                <span className="run-icon">
                  <GitBranch size={19} />
                </span>
                <div>
                  <strong>
                    {run.kind === "component"
                      ? "Test komponenty"
                      : `Kolekce · ${run.summary?.documents ?? run.document_ids?.length ?? "?"} dokumentů`}
                  </strong>
                  <small>{date(run.created_at)}</small>
                </div>
                <Badge status={run.status} />
                <ChevronRight size={16} />
              </button>
            ))
          )}
        </section>
        <section className="panel next-panel">
          <span className="stat-icon teal">
            <ShieldCheck size={22} />
          </span>
          <h2>
            {active ? "Zpracování právě probíhá" : "Důvěra začíná u důkazu"}
          </h2>
          <p>
            {active
              ? "Monitor ukazuje skutečné stavy dokumentů a jednotlivých kroků."
              : "Přijetí extrakce vyjadřuje shodu s dokumentem. Historickou pravdivost tvrzení posuzuj samostatně."}
          </p>
          <button
            className="secondary"
            onClick={() => navigate(active ? "pipeline" : "review", active?.id)}
          >
            {active ? "Otevřít živý monitor" : "Otevřít revize"}
          </button>
          <small>
            Poslední zpracování:{" "}
            {latest
              ? date(latest.completed_at || latest.created_at)
              : "zatím žádné"}
          </small>
        </section>
      </div>
    </>
  );
}

function StartDialog({
  initial,
  onClose,
}: {
  initial: string[];
  onClose: () => void;
}) {
  const { documents, configs, notify, refresh, navigate } = useApp();
  const [selected, setSelected] = useState(initial);
  const [configId, setConfigId] = useState("");
  const [importGraph, setImportGraph] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const { data: defaultConfig } = useLoad<Json>(
    !configId ? "/config/default" : null,
  );
  const selectedConfig = configId
    ? configs.find((c) => c.id === configId)?.config
    : defaultConfig;
  const externalRoles = Object.entries(selectedConfig?.models || {})
    .filter(([, settings]) => (settings as Json).provider === "openrouter")
    .map(([role]) => stages[role]);
  const startRun = async () => {
    setBusy(true);
    try {
      const run = await post("/runs", {
        document_ids: selected,
        config_id: configId || null,
        import_graph: importGraph,
        request_key: crypto.randomUUID(),
      });
      refresh();
      onClose();
      navigate("pipeline", run.id);
      notify("Pipeline byla spuštěna. Průběh najdeš v monitoru.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title="Nové zpracování dokumentů" onClose={onClose}>
      <p className="muted">
        Vyber vstupy a uloženou konfiguraci. Každý běh uchová neměnné kopie
        dokumentů i nastavení.
      </p>
      <ErrorBox message={error} />
      <div className="panel-heading">
        <h3>
          Dokumenty{" "}
          <span className="count">
            {selected.length}/{documents.length}
          </span>
        </h3>
        <button
          className="subtle"
          onClick={() =>
            setSelected(
              selected.length === documents.length
                ? []
                : documents.map((d) => d.id),
            )
          }
        >
          Vybrat vše
        </button>
      </div>
      <div className="selection-list">
        {documents.map((doc) => (
          <label className="check-row" key={doc.id}>
            <input
              type="checkbox"
              checked={selected.includes(doc.id)}
              onChange={() =>
                setSelected(
                  selected.includes(doc.id)
                    ? selected.filter((id) => id !== doc.id)
                    : [...selected, doc.id],
                )
              }
            />
            <FileText size={18} />
            <span>
              {doc.name}
              <small>
                {doc.size} B {doc.synthetic ? "· fiktivní" : ""}
              </small>
            </span>
          </label>
        ))}
        {!documents.length && (
          <Empty title="Knihovna je prázdná">Nejprve přidej dokumenty.</Empty>
        )}
      </div>
      <label className="field">
        Konfigurace pipeline
        <select value={configId} onChange={(e) => setConfigId(e.target.value)}>
          <option value="">Výchozí z pipeline.toml</option>
          {configs.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} · {date(c.created_at)}
            </option>
          ))}
        </select>
      </label>
      <label className="check-row">
        <input
          type="checkbox"
          checked={importGraph}
          onChange={(e) => setImportGraph(e.target.checked)}
        />
        <span>
          Importovat přijaté informace do Neo4j
          <small>Graf lze prohlížet ze snapshotu i bez databáze.</small>
        </span>
      </label>
      {externalRoles.length > 0 && (
        <div className="notice">
          OpenRouter použijí kroky: {externalRoles.join(", ")}. Jejich vstupní
          text a kontext budou odeslány externí službě; volání může být
          zpoplatněno.
        </div>
      )}
      <footer>
        <button className="secondary" onClick={onClose}>
          Zrušit
        </button>
        <button
          className="primary"
          disabled={!selected.length || busy}
          onClick={startRun}
        >
          <Play size={16} />
          {busy ? "Spouštím…" : "Spustit pipeline"}
        </button>
      </footer>
    </Modal>
  );
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
