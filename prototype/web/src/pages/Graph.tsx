import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape, { type Core } from "cytoscape";
import {
  Expand,
  FileText,
  Filter,
  Focus,
  GitMerge,
  Maximize2,
  Minimize2,
  Network,
  RotateCcw,
  Search,
  ZoomIn,
  ZoomOut,
  X,
} from "lucide-react";
import {
  api,
  post,
  date,
  download,
  types,
  entityTypes,
  type Json,
} from "../api";
import {
  Empty,
  Confidence,
  ErrorBox,
  GraphReviewNotice,
  Heading,
  JsonView,
  Reader,
  useLoad,
} from "../ui";
import { useApp } from "../context";

const colors: Record<string, string> = {
  Person: "#6281e5",
  PhysicalThing: "#c58a45",
  Place: "#cf756e",
  Group: "#576eae",
  Organization: "#4e86a6",
  Family: "#8b6db0",
  Building: "#ba7944",
  LandParcel: "#77934b",
  HumanMadeObject: "#b59a43",
  Collection: "#998050",
  Manuscript: "#b88c69",
  InformationObject: "#6e9a98",
  LegalDocument: "#648ba1",
  Occupation: "#9782b2",
  Type: "#8c87a1",
  Material: "#ad9375",
  Language: "#5c9e8d",
  Currency: "#b59c42",
  MeasurementUnit: "#9b955f",
  Identifier: "#7b8fa8",
  Acquisition: "#27a68e",
  Event: "#27a68e",
  RelationAssertion: "#6089bb",
  TimeSpan: "#a480d1",
  Document: "#74889d",
  Evidence: "#c5789d",
};
export function Graph() {
  const { runId, setRunId, runs, notify, refresh, navigate } = useApp();
  const available = runs.filter(
    (r) => r.kind !== "component" && r.summary?.planned_nodes,
  );
  const id = available.some((r) => r.id === runId)
    ? runId
    : runId === "reference"
      ? "reference"
      : available[0]?.id || "reference";
  const [revision, setRevision] = useState("");
  const [source, setSource] = useState("snapshot");
  const [selectedDoc, setSelectedDoc] = useState(
    sessionStorage.getItem("kg-graph-document") || "",
  );
  const [search, setSearch] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [relationFilter, setRelationFilter] = useState("");
  const [showEvidence, setShowEvidence] = useState(false);
  const [layout, setLayout] = useState("cose");
  const [selected, setSelected] = useState<Json | null>(null);
  const [tab, setTab] = useState("sources");
  const [reader, setReader] = useState<Json | null>(null);
  const [quote, setQuote] = useState<Json | null>(null);
  const [focus, setFocus] = useState("");
  const [expanded, setExpanded] = useState(false);
  useEffect(() => {
    if (!expanded) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExpanded(false);
    };
    window.addEventListener("keydown", close);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", close);
    };
  }, [expanded]);
  const container = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      cy.current?.resize();
      cy.current?.fit(undefined, 55);
    });
    return () => cancelAnimationFrame(frame);
  }, [expanded]);
  const { data: revisions = [] } = useLoad<Json[]>(
    id !== "reference" ? `/runs/${id}/revisions` : null,
  );
  const { data: graph, error } = useLoad<Json>(
    `/graph?run_id=${encodeURIComponent(id)}&source=${source}${revision ? "&revision=" + encodeURIComponent(revision) : ""}${selectedDoc ? "&document_ids=" + encodeURIComponent(selectedDoc) : ""}`,
  );
  useEffect(() => {
    setRevision(sessionStorage.getItem("kg-graph-revision") || "");
    sessionStorage.removeItem("kg-graph-revision");
    setSelected(null);
    setFocus("");
    setSelectedDoc(sessionStorage.getItem("kg-graph-document") || "");
    sessionStorage.removeItem("kg-graph-document");
  }, [id]);
  const allNodes: Json[] = graph?.nodes || [];
  const display = useMemo(() => {
    let nodes = allNodes.filter(
      (n) =>
        (showEvidence || !["Evidence", "Document"].includes(n.type)) &&
        (!typeFilter || n.type === typeFilter),
    );
    const matching = new Set(
      allNodes
        .filter(
          (n) =>
            n.label
              .toLocaleLowerCase("cs")
              .includes(search.toLocaleLowerCase("cs")) ||
            n.aliases.some((alias: string) =>
              alias
                .toLocaleLowerCase("cs")
                .includes(search.toLocaleLowerCase("cs")),
            ),
        )
        .map((n) => n.id),
    );
    if (search) {
      const expanded = new Set(matching);
      graph?.edges.forEach((e: Json) => {
        if (matching.has(e.source) || matching.has(e.target)) {
          expanded.add(e.source);
          expanded.add(e.target);
        }
      });
      nodes = nodes.filter((n) => expanded.has(n.id));
    }
    if (focus) {
      const related = new Set([focus]);
      graph?.edges.forEach((e: Json) => {
        if (e.source === focus || e.target === focus) {
          related.add(e.source);
          related.add(e.target);
        }
      });
      nodes = nodes.filter((n) => related.has(n.id));
    }
    const ids = new Set(nodes.map((n) => n.id));
    const edges: Json[] = (graph?.edges || []).filter(
      (e: Json) =>
        ids.has(e.source) &&
        ids.has(e.target) &&
        (!relationFilter || relationFilter === e.type),
    );
    return { nodes, edges };
  }, [graph, search, typeFilter, relationFilter, showEvidence, focus]);
  useEffect(() => {
    if (!container.current) return;
    const instance = cytoscape({
      container: container.current,
      elements: [
        ...display.nodes.map((n) => ({
          data: { ...n, color: colors[n.type] || "#74889d" },
        })),
        ...display.edges.map((e) => ({ data: e })),
      ],
      style: [
        {
          selector: "node",
          style: {
            "background-color": "data(color)",
            label: "data(label)",
            "font-size": 13,
            "font-family": "Inter, system-ui, sans-serif",
            color: "#546079",
            "text-valign": "bottom",
            "text-margin-y": 10,
            "text-wrap": "wrap",
            "text-max-width": "145px",
            width: 43,
            height: 43,
            "border-width": 5,
            "border-color": "data(color)",
            "border-opacity": 0.12,
          },
        },
        {
          selector: 'node[type="Acquisition"], node[type="Event"]',
          style: { shape: "round-rectangle", width: 48, height: 48 },
        },
        {
          selector: 'node[type="TimeSpan"]',
          style: { shape: "diamond", width: 36, height: 36 },
        },
        {
          selector: 'node[type="Place"]',
          style: { shape: "hexagon", width: 43, height: 43 },
        },
        {
          selector: "edge",
          style: {
            width: 1.5,
            "line-color": "#b2bece",
            "target-arrow-color": "#9aa9bf",
            "target-arrow-shape": "triangle",
            "curve-style": "bezier",
            label: "data(label)",
            "font-size": 10,
            color: "#63718a",
            "text-background-color": "#f8fafc",
            "text-background-opacity": 0.92,
            "text-background-padding": "3px",
            "text-rotation": "autorotate",
            "arrow-scale": 0.7,
          },
        },
        { selector: ".dim", style: { opacity: 0.16 } },
        {
          selector: ":selected",
          style: {
            "border-width": 4,
            "border-color": "#263d67",
            "border-opacity": 1,
            "overlay-opacity": 0.05,
          },
        },
        {
          selector: "edge:selected",
          style: {
            "line-color": "#263d67",
            "target-arrow-color": "#263d67",
            width: 3,
          },
        },
      ],
      layout: {
        name: layout,
        animate: false,
        padding: 55,
        ...(layout === "cose"
          ? {
              nodeRepulsion: () => 20000,
              idealEdgeLength: () => 160,
              componentSpacing: 110,
            }
          : {}),
      } as cytoscape.LayoutOptions,
      minZoom: 0.15,
      maxZoom: 3,
    });
    instance.on("tap", "node, edge", (e) => {
      const element = e.target;
      setSelected(element.data());
      setTab("sources");
      instance.elements().removeClass("dim");
      instance
        .elements()
        .difference(element.closedNeighborhood())
        .addClass("dim");
    });
    instance.on("tap", (e) => {
      if (e.target === instance) {
        instance.elements().removeClass("dim");
        setSelected(null);
      }
    });
    const resize = new ResizeObserver(() => {
      instance.resize();
    });
    resize.observe(container.current);
    cy.current = instance;
    return () => {
      resize.disconnect();
      instance.destroy();
      cy.current = null;
    };
  }, [display, layout]);
  const openSource = async (evidence: Json) => {
    try {
      setReader(await api(`/runs/${id}/source/${evidence.document_id}`));
      setQuote(evidence);
    } catch (e) {
      notify((e as Error).message, true);
    }
  };
  const selectedName = selected?.label || selected?.type;
  const neighbors: Json[] = selected?.source
    ? []
    : (graph?.edges || []).filter(
        (e: Json) => e.source === selected?.id || e.target === selected?.id,
      );
  const docOptions = [
    ...new Set(allNodes.flatMap((n) => n.document_ids)),
  ] as string[];
  return (
    <>
      <Heading
        eyebrow="PROZKOUMEJ SOUVISLOSTI"
        title="Znalostní graf"
        actions={
          <>
            <button
              className="secondary"
              disabled={!graph}
              onClick={() => download("znalostni-graf.json", graph)}
            >
              Exportovat graf
            </button>
            {id !== "reference" && (
              <button
                className="secondary"
                onClick={async () => {
                  if (
                    !confirm(
                      "Importovat tuto neměnnou verzi grafu do lokální Neo4j?",
                    )
                  )
                    return;
                  try {
                    await post(
                      `/runs/${id}/import${revision ? "?revision=" + encodeURIComponent(revision) : ""}`,
                      {},
                    );
                    refresh();
                    notify(
                      "Import byl spuštěn jako samostatný experiment. Výsledek najdeš v historii.",
                    );
                  } catch (e) {
                    notify((e as Error).message, true);
                  }
                }}
              >
                Importovat tuto verzi
              </button>
            )}
          </>
        }
      >
        Od osob a událostí až k přesné pasáži, která tvrzení dokládá.
      </Heading>
      <section className="graph-source-bar">
        <label>
          Experiment
          <select
            aria-label="Zdroj grafu"
            value={id}
            onChange={(e) => setRunId(e.target.value)}
          >
            <option value="reference">
              Fiktivní referenční ukázka · 3 dokumenty
            </option>
            {available.map((r) => (
              <option key={r.id} value={r.id}>
                {r.id} · {date(r.created_at)}
              </option>
            ))}
          </select>
        </label>
        {id !== "reference" && (
          <label>
            Verze grafu
            <select
              value={revision}
              onChange={(e) => setRevision(e.target.value)}
            >
              <option value="">Původní snapshot experimentu</option>
              {revisions.map((r) => (
                <option value={r.id} key={r.id}>
                  Revize · {date(r.created_at)}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          Úložiště
          <select value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="snapshot">Neměnný snapshot</option>
            <option value="neo4j">Neo4j · stejný import</option>
          </select>
        </label>
      </section>
      <ErrorBox message={error} />
      {id === "reference" && (
        <div className="notice">
          <FileText size={17} />
          Fiktivní ručně anotovaná data. Zobrazené identity byly přijaty v
          referenčním datasetu.
        </div>
      )}
      {graph?.truncated && (
        <div className="notice">
          Zobrazeno prvních 300 z {graph.total_nodes} uzlů. Omez graf na
          konkrétní dokument.
        </div>
      )}
      {id !== "reference" && (
        <GraphReviewNotice
          summary={graph?.review_summary}
          onReview={() => navigate("review", id)}
        />
      )}
      <section className={`graph-panel${expanded ? " graph-expanded" : ""}`}>
        <div className="graph-toolbar">
          <button
            className="secondary"
            aria-pressed={expanded}
            onClick={() => setExpanded((value) => !value)}
          >
            {expanded ? <Minimize2 size={17} /> : <Maximize2 size={17} />}
            {expanded ? "Zmenšit graf" : "Zvětšit graf"}
          </button>
          <div className="search-input">
            <Search size={17} />
            <input
              aria-label="Hledat entitu"
              placeholder="Hledat osobu, objekt, událost…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <select
            aria-label="Typ uzlu"
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
          >
            <option value="">Všechny typy</option>
            {Object.keys(types).map((type) => (
              <option value={type} key={type}>
                {types[type]}
              </option>
            ))}
          </select>
          <select
            aria-label="Typ vztahu"
            value={relationFilter}
            onChange={(e) => setRelationFilter(e.target.value)}
          >
            <option value="">Všechny vztahy</option>
            {[...new Set((graph?.edges || []).map((e: Json) => e.type))].map(
              (type) => (
                <option key={String(type)} value={String(type)}>
                  {String(type)}
                </option>
              ),
            )}
          </select>
          <select
            aria-label="Filtr dokumentu"
            value={selectedDoc}
            onChange={(e) => setSelectedDoc(e.target.value)}
          >
            <option value="">Všechny dokumenty</option>
            {[
              ...new Set([
                ...docOptions,
                ...(selectedDoc ? [selectedDoc] : []),
              ]),
            ].map((doc) => (
              <option key={doc} value={doc}>
                {doc}
              </option>
            ))}
          </select>
          <button
            className="icon-button"
            title="Resetovat filtry a pohled"
            onClick={() => {
              setSearch("");
              setFocus("");
              setTypeFilter("");
              setRelationFilter("");
              setSelectedDoc("");
              cy.current?.fit(undefined, 50);
            }}
          >
            <RotateCcw size={17} />
          </button>
        </div>
        {search && (
          <div
            className="graph-search-results"
            aria-label="Výsledky hledání entit"
          >
            {allNodes
              .filter((n) =>
                n.label
                  .toLocaleLowerCase("cs")
                  .includes(search.toLocaleLowerCase("cs")),
              )
              .map((n) => (
                <button
                  key={n.id}
                  className="secondary"
                  onClick={() => {
                    setSelected(n);
                    setTab("sources");
                    cy.current?.elements().removeClass("dim");
                    const element = cy.current?.getElementById(n.id);
                    element?.select();
                    element && cy.current?.center(element);
                  }}
                >
                  <span className={`type-dot ${n.type}`} />
                  {n.label} · {types[n.type] || n.type}
                </button>
              ))}
          </div>
        )}
        <div className={`graph-workspace${selected ? " has-selection" : ""}`}>
          <div className="graph-canvas-wrap">
            <div
              className="graph-canvas"
              ref={container}
              role="img"
              aria-label={`Interaktivní znalostní graf, ${display.nodes.length} uzlů a ${display.edges.length} vztahů`}
            />
            {!display.nodes.length && (
              <div className="canvas-empty">
                <Empty
                  title={
                    error
                      ? "Graf se nepodařilo načíst"
                      : "Žádné uzly pro zvolené filtry"
                  }
                >
                  Uprav filtry nebo zvol jiný experiment.
                </Empty>
              </div>
            )}
            <div className="graph-canvas-controls">
              <button
                className="icon-button"
                aria-label="Přiblížit graf"
                onClick={() => cy.current?.zoom(cy.current.zoom() * 1.2)}
              >
                <ZoomIn size={18} />
              </button>
              <button
                className="icon-button"
                aria-label="Oddálit graf"
                onClick={() => cy.current?.zoom(cy.current.zoom() / 1.2)}
              >
                <ZoomOut size={18} />
              </button>
              <button
                className="icon-button"
                aria-label="Přizpůsobit graf obrazovce"
                onClick={() => cy.current?.fit(undefined, 50)}
              >
                <Expand size={18} />
              </button>
              <select
                aria-label="Rozložení grafu"
                value={layout}
                onChange={(e) => setLayout(e.target.value)}
              >
                <option value="cose">Volné rozložení</option>
                <option value="circle">Kruh</option>
                <option value="breadthfirst">Hierarchie</option>
                <option value="grid">Mřížka</option>
              </select>
            </div>
            <div className="graph-legend">
              {Object.entries(types)
                .filter(([key]) =>
                  display.nodes.some((node) => node.type === key),
                )
                .map(([key, label]) => (
                  <span key={key}>
                    <i style={{ background: colors[key] }} />
                    {label}
                  </span>
                ))}
            </div>
          </div>
          <aside className="graph-detail">
            {!selected ? (
              <div className="graph-placeholder">
                <span className="detail-illustration">
                  <Network size={36} />
                </span>
                <h2>Každé propojení má zdroj</h2>
                <p>
                  Klikni na uzel nebo vztah v grafu. Tady najdeš jeho význam,
                  související dokumenty a doslovné důkazy.
                </p>
                <div className="hint">
                  <Focus size={18} />
                  Kolečkem přibližuj, tažením se pohybuj.
                </div>
                <label className="check-row">
                  <input
                    type="checkbox"
                    checked={showEvidence}
                    onChange={(e) => setShowEvidence(e.target.checked)}
                  />
                  Zobrazit dokumenty a důkazy
                </label>
              </div>
            ) : (
              <>
                <div className="entity-detail-heading">
                  <button
                    className="icon-button graph-detail-close"
                    aria-label="Zavřít detail"
                    onClick={() => {
                      setSelected(null);
                      cy.current?.elements().removeClass("dim").unselect();
                    }}
                  >
                    <X size={18} />
                  </button>
                  <span
                    className="type-icon"
                    style={{ background: colors[selected.type] || "#6281e5" }}
                  >
                    <Network size={22} />
                  </span>
                  <small>
                    {selected.source
                      ? "VZTAH"
                      : types[selected.type] || selected.type}
                  </small>
                  <h2>{selectedName}</h2>
                  {selected.mentions?.length > 1 && (
                    <span className="merge-label">
                      <GitMerge size={14} />
                      {selected.mentions.length} potvrzených zmínek · jeden uzel
                    </span>
                  )}
                  {selected.source && (
                    <p>
                      {allNodes.find((n) => n.id === selected.source)?.label} →{" "}
                      {allNodes.find((n) => n.id === selected.target)?.label}
                    </p>
                  )}
                </div>
                <div className="tabs compact">
                  {[
                    ["sources", "Důkazy"],
                    ["related", "Souvislosti"],
                    ["attrs", "Atributy"],
                  ].map(([key, label]) => (
                    <button
                      key={key}
                      onClick={() => setTab(key)}
                      className={tab === key ? "active" : ""}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <div className="graph-detail-content">
                  {tab === "sources" ? (
                    <>
                      {selected.source && (
                        <div className="relation-definition">
                          <strong>{selected.definition}</strong>
                          <small>
                            {selected.mapping
                              ? `CIDOC CRM 7.1.3 · ${selected.mapping}`
                              : "Vlastní aplikační vztah"}
                          </small>
                        </div>
                      )}
                      <h3>
                        Zdrojové pasáže{" "}
                        <span className="count">
                          {selected.evidence?.length || 0}
                        </span>
                      </h3>
                      {selected.evidence?.map((e: Json) => (
                        <div className="evidence-card" key={e.id}>
                          <span>
                            <FileText size={14} />
                            {e.document_name || e.document_id}
                          </span>
                          <blockquote>„{e.text}“</blockquote>
                          <small>
                            Ověřené offsety {e.start}–{e.end} · Unicode znaky
                          </small>
                          <button
                            className="text-button"
                            onClick={() => openSource(e)}
                          >
                            Otevřít v dokumentu
                          </button>
                        </div>
                      ))}
                      {!selected.evidence?.length && (
                        <div className="notice">
                          Pro tento prvek není dostupný konkrétní textový důkaz.
                        </div>
                      )}
                      {selected.aliases?.length > 1 && (
                        <p>Varianty názvu: {selected.aliases.join(", ")}</p>
                      )}
                      {selected.identity_links?.length > 0 && (
                        <details className="identity-proof">
                          <summary>Proč byly zmínky propojeny</summary>
                          {selected.identity_links.map(
                            (link: Json, i: number) => (
                              <div key={i}>
                                <p>{link.reason}</p>
                                <small>
                                  Rozhodnutí:{" "}
                                  {link.reviewed_by?.startsWith("automatic:")
                                    ? "Automatické pravidlo podle prahu"
                                    : link.reviewed_by}
                                </small>
                                <Confidence value={link.confidence_percent} />
                                {link.evidence.map((quote: Json) => (
                                  <div className="evidence-card" key={quote.id}>
                                    <small>{quote.document_id}</small>
                                    <blockquote>„{quote.text}“</blockquote>
                                    <button
                                      className="text-button"
                                      onClick={() => openSource(quote)}
                                    >
                                      Otevřít důkaz totožnosti
                                    </button>
                                  </div>
                                ))}
                              </div>
                            ),
                          )}
                        </details>
                      )}
                    </>
                  ) : tab === "related" ? (
                    <>
                      {neighbors.map((e) => {
                        const other = allNodes.find(
                          (n) =>
                            n.id ===
                            (e.source === selected.id ? e.target : e.source),
                        );
                        return (
                          <div className="related-item" key={e.id}>
                            <button
                              className="related-row"
                              onClick={() => {
                                setSelected(other || null);
                                cy.current
                                  ?.getElementById(other?.id || "")
                                  .select();
                              }}
                            >
                              <span
                                className="type-dot"
                                style={{ background: colors[other?.type] }}
                              />
                              <span>
                                <strong>{other?.label}</strong>
                                <small>
                                  {e.label} ·{" "}
                                  {e.source === selected.id
                                    ? "odchozí"
                                    : "příchozí"}{" "}
                                  vztah
                                </small>
                              </span>
                            </button>
                            <button
                              className="icon-button"
                              aria-label={`Zobrazit vztah ${e.label}`}
                              onClick={() => {
                                setSelected(e);
                                setTab("sources");
                                cy.current?.getElementById(e.id).select();
                              }}
                            >
                              <Network size={17} />
                            </button>
                          </div>
                        );
                      })}
                      {selected.event_id && (
                        <button
                          className="secondary"
                          onClick={() =>
                            setSelected(
                              allNodes.find(
                                (n) => n.id === selected.event_id,
                              ) || null,
                            )
                          }
                        >
                          Otevřít související událost
                        </button>
                      )}
                      {!selected.source && (
                        <button
                          className="secondary full-width"
                          onClick={() => setFocus(selected.id)}
                        >
                          <Focus size={16} />
                          Zobrazit pouze okolí uzlu
                        </button>
                      )}
                    </>
                  ) : (
                    <>
                      <small className="muted">Interní ID: {selected.id}</small>
                      <JsonView value={selected.properties} />
                      {selected.mentions?.map((m: Json) => (
                        <details key={m.id}>
                          <summary>
                            Zmínka · {m.document_ids.join(", ")}
                          </summary>
                          <JsonView value={m} />
                        </details>
                      ))}
                    </>
                  )}
                </div>
              </>
            )}
          </aside>
        </div>
        <footer className="graph-status">
          <span>
            <strong>{display.nodes.length}</strong> uzlů{" "}
            <span className="separator">/</span>
            <strong>{display.edges.length}</strong> vztahů{" "}
            <span className="separator">/</span>
            <strong>{docOptions.length}</strong> dokumentů
          </span>
          <label className="check-row">
            <input
              type="checkbox"
              checked={showEvidence}
              onChange={(e) => setShowEvidence(e.target.checked)}
            />
            Dokumenty a důkazy
          </label>
          <span>
            {revision ? "Revidovaný snapshot" : "Původní snapshot"} · žádné
            slučování podle jména
          </span>
        </footer>
      </section>
      {reader && (
        <Reader
          doc={reader}
          quotes={quote ? [quote] : []}
          onClose={() => setReader(null)}
          onGraph={(e) => {
            const node = allNodes.find(
              (n) =>
                n.evidence?.some(
                  (q: Json) => q.document_id === reader.id && q.text === e.text,
                ) && entityTypes.includes(n.type),
            );
            if (node) {
              setSelected(node);
              cy.current?.getElementById(node.id).select();
            }
            setReader(null);
          }}
        />
      )}
    </>
  );
}
