import { useRef, useState } from "react";
import {
  FileText,
  Network,
  Play,
  Plus,
  Search,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import { api, date, post, type Json } from "../api";
import { Badge, Empty, ErrorBox, Heading, Modal, Reader } from "../ui";
import { useApp } from "../context";

export function Documents() {
  const { documents, runs, refresh, notify, openStart, navigate } = useApp();
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [reader, setReader] = useState<Json | null>(null);
  const [paste, setPaste] = useState(false);
  const [name, setName] = useState("dokument.txt");
  const [text, setText] = useState("");
  const [synthetic, setSynthetic] = useState(false);
  const [deleting, setDeleting] = useState<Json | null>(null);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const upload = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    const data = new FormData();
    Array.from(files).forEach((file) => data.append("files", file));
    try {
      const docs = await api("/documents/upload", {
        method: "POST",
        body: data,
      });
      refresh();
      notify(`Nahráno ${docs.length} dokumentů.`);
      setError("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  };
  const addText = async () => {
    setBusy(true);
    try {
      await post("/documents", { name, text, synthetic });
      refresh();
      setPaste(false);
      setText("");
      notify("Dokument byl uložen.");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const loadExamples = async () => {
    setBusy(true);
    try {
      await post("/documents/examples", {});
      refresh();
      notify("Tři fiktivní ukázky jsou připravené.");
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setBusy(false);
    }
  };
  const open = async (doc: Json) => {
    try {
      const full = await api("/documents/" + doc.id);
      const run = runs.find(
        (r) =>
          r.document_ids?.includes(doc.id) &&
          ["complete", "partial"].includes(r.status),
      );
      if (run) {
        const source = await api(`/runs/${run.id}/source/${doc.id}`).catch(
          () => null,
        );
        if (source) full.evidence = source.evidence;
      }
      setReader(full);
    } catch (e) {
      notify((e as Error).message, true);
    }
  };
  const graph = (doc: Json) => {
    const run = runs.find(
      (r) =>
        r.document_ids?.includes(doc.id) &&
        r.kind === "pipeline" &&
        ["complete", "partial"].includes(r.status),
    );
    if (run) {
      sessionStorage.setItem("kg-graph-document", doc.id);
      navigate("graph", run.id);
    } else
      notify(
        "Dokument zatím nemá dokončený graf. Nejprve spusť pipeline.",
        true,
      );
  };
  const filtered = documents.filter((d) =>
    d.name.toLocaleLowerCase("cs").includes(search.toLocaleLowerCase("cs")),
  );
  return (
    <>
      <Heading
        eyebrow="ZDROJE ZNALOSTÍ"
        title="Dokumenty"
        actions={
          <>
            <button className="secondary" onClick={() => setPaste(true)}>
              <Plus size={16} />
              Vložit text
            </button>
            <button
              className="primary"
              onClick={() => input.current?.click()}
              disabled={busy}
            >
              <Upload size={16} />
              Nahrát dokumenty
            </button>
          </>
        }
      >
        Spravuj původní texty a vyber kolekci pro další experiment.
      </Heading>
      <ErrorBox message={error} />
      <input
        ref={input}
        hidden
        aria-label="Nahrát TXT nebo Markdown"
        type="file"
        multiple
        accept=".txt,.md,text/plain,text/markdown"
        onChange={(e) => upload(e.target.files)}
      />
      <div
        className={`dropzone ${drag ? "dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          upload(e.dataTransfer.files);
        }}
      >
        <span className="upload-icon">
          <Upload size={25} />
        </span>
        <div>
          <strong>
            {busy ? "Nahrávám dokumenty…" : "Přetáhni dokumenty sem"}
          </strong>
          <p>
            nebo{" "}
            <button
              className="text-button"
              disabled={busy}
              onClick={() => input.current?.click()}
            >
              vyber soubory ze zařízení
            </button>
          </p>
          <small>
            TXT a Markdown · UTF-8 · do 2 MiB za soubor, 4 MiB za dávku
          </small>
        </div>
        <button className="secondary" disabled={busy} onClick={loadExamples}>
          Načíst fiktivní ukázky
        </button>
      </div>
      <section className="panel">
        <div className="panel-heading">
          <div>
            <h2>
              Knihovna dokumentů{" "}
              <span className="count">{documents.length}</span>
            </h2>
            <p>Odstranění z knihovny zachová historické experimenty.</p>
          </div>
          <div className="search-input">
            <Search size={16} />
            <input
              aria-label="Hledat dokument"
              placeholder="Hledat dokument…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
        </div>
        {selected.length > 0 && (
          <div className="selection-toolbar">
            <strong>Vybráno {selected.length} dokumentů</strong>
            <button className="primary" onClick={() => openStart(selected)}>
              <Play size={15} />
              Zpracovat vybrané
            </button>
            <button className="subtle" onClick={() => setSelected([])}>
              Zrušit výběr
            </button>
          </div>
        )}
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>
                  <input
                    aria-label="Vybrat všechny dokumenty"
                    type="checkbox"
                    checked={
                      !!filtered.length &&
                      filtered.every((d) => selected.includes(d.id))
                    }
                    onChange={(e) =>
                      setSelected(
                        e.target.checked ? filtered.map((d) => d.id) : [],
                      )
                    }
                  />
                </th>
                <th>Dokument</th>
                <th>Stav</th>
                <th>Entity / vztahy / události</th>
                <th>Nahráno</th>
                <th>Akce</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((doc) => (
                <tr key={doc.id}>
                  <td>
                    <input
                      aria-label={`Vybrat ${doc.name}`}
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
                  </td>
                  <td>
                    <button className="document-name" onClick={() => open(doc)}>
                      <span className="file-icon">
                        <FileText size={21} />
                      </span>
                      <span>
                        <strong>{doc.name}</strong>
                        <small>
                          {(doc.size / 1024).toFixed(1)} kB ·{" "}
                          {doc.name.endsWith(".md") ? "Markdown" : "TXT"}{" "}
                          {doc.synthetic && "· fiktivní"}
                        </small>
                      </span>
                    </button>
                  </td>
                  <td>
                    <Badge status={doc.status} />
                  </td>
                  <td>
                    {doc.entities} <span className="muted">/</span>{" "}
                    {doc.relations} <span className="muted">/</span>{" "}
                    {doc.events}
                  </td>
                  <td className="muted">{date(doc.created_at)}</td>
                  <td>
                    <div className="actions">
                      <button
                        className="icon-button"
                        aria-label={`Zpracovat ${doc.name}`}
                        onClick={() => openStart([doc.id])}
                      >
                        <Play size={16} />
                      </button>
                      <button
                        className="icon-button"
                        aria-label={`Graf dokumentu ${doc.name}`}
                        onClick={() => graph(doc)}
                      >
                        <Network size={17} />
                      </button>
                      <button
                        className="icon-button danger"
                        aria-label={`Odstranit ${doc.name}`}
                        onClick={() => setDeleting(doc)}
                      >
                        <Trash2 size={16} />
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!filtered.length && (
          <Empty
            title={
              documents.length
                ? "Žádné odpovídající dokumenty"
                : "Přidej první dokument"
            }
          >
            Nahraj vlastní texty nebo načti tři fiktivní ukázky.
          </Empty>
        )}
      </section>
      {reader && (
        <Reader
          doc={reader}
          onClose={() => setReader(null)}
          onGraph={() => {
            graph(reader);
            setReader(null);
          }}
        />
      )}
      {paste && (
        <Modal title="Vložit text dokumentu" onClose={() => setPaste(false)}>
          <ErrorBox message={error} />
          <label className="field">
            Název souboru
            <input value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="field">
            Původní text
            <textarea
              rows={12}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Vlož původní text dokumentu…"
            />
          </label>
          <label className="check-row">
            <input
              type="checkbox"
              checked={synthetic}
              onChange={(e) => setSynthetic(e.target.checked)}
            />
            Fiktivní / syntetický testovací dokument
          </label>
          <footer>
            <button className="secondary" onClick={() => setPaste(false)}>
              Zrušit
            </button>
            <button
              className="primary"
              disabled={busy || !text.trim()}
              onClick={addText}
            >
              Uložit dokument
            </button>
          </footer>
        </Modal>
      )}
      {deleting && (
        <Modal
          title="Odstranit dokument z knihovny?"
          onClose={() => setDeleting(null)}
        >
          <p>
            Odstraníš <strong>{deleting.name}</strong>. Snapshoty experimentů,
            sdílené entity a jejich důkazy zůstanou zachované.
          </p>
          <footer>
            <button className="secondary" onClick={() => setDeleting(null)}>
              Zrušit
            </button>
            <button
              className="danger-button"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await api(`/documents/${deleting.id}?confirmed=true`, {
                    method: "DELETE",
                  });
                  setSelected((s) => s.filter((id) => id !== deleting.id));
                  setDeleting(null);
                  refresh();
                  notify("Dokument byl odstraněn z knihovny.");
                } catch (e) {
                  notify((e as Error).message, true);
                } finally {
                  setBusy(false);
                }
              }}
            >
              <Trash2 size={16} />
              Odstranit dokument
            </button>
          </footer>
        </Modal>
      )}
    </>
  );
}
