import { useEffect, useRef, useState } from "react";
import { api, type Json } from "./api";
import { ErrorBox } from "./ui";

export function ModelPicker({
  settings,
  health,
  onChange,
}: {
  settings: Json;
  health: Json;
  onChange: (patch: Json) => void;
}) {
  const provider = settings.provider || "ollama";
  const [catalog, setCatalog] = useState<Json | null>(null);
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const previous = useRef<Json>({ [provider]: settings.model });
  const request = useRef(0);
  const load = async (refresh = false) => {
    const id = ++request.current;
    setLoading(true);
    setError("");
    try {
      const value = await api(
        `/providers/${provider}/models${refresh ? "?refresh=true" : ""}`,
      );
      if (id === request.current) setCatalog(value);
    } catch (e) {
      if (id === request.current) setError((e as Error).message);
    } finally {
      if (id === request.current) setLoading(false);
    }
  };
  useEffect(() => {
    setCatalog(null);
    setError("");
    setSearch("");
    if (provider === "openrouter") void load();
    return () => {
      request.current++;
    };
  }, [provider]);
  const local =
    (catalog?.provider === "ollama" ? catalog.models : health.ollama?.models) ||
    [];
  const models: Json[] =
    provider === "openrouter"
      ? catalog?.models || []
      : local.filter(
          (m: Json) =>
            !m.remote_host &&
            !m.remote_model &&
            !m.name.toLowerCase().includes("cloud"),
        );
  const selected = models.find((m) => (m.id || m.name) === settings.model);
  const visible = models.filter(
    (m) =>
      `${m.display_name || m.name} ${m.id || m.name}`
        .toLowerCase()
        .includes(search.toLowerCase()) && (m.id || m.name) !== settings.model,
  );
  const price = (value: unknown) =>
    value != null && Number.isFinite(Number(value))
      ? (Number(value) * 1_000_000).toLocaleString("cs-CZ", {
          maximumFractionDigits: 6,
        })
      : "neuvedeno";
  return (
    <>
      <div className="form-grid">
        <label className="field">
          Poskytovatel
          <select
            aria-label="Poskytovatel"
            value={provider}
            onChange={(e) => {
              previous.current[provider] = settings.model;
              onChange({
                provider: e.target.value,
                model: previous.current[e.target.value] || "",
              });
            }}
          >
            <option value="ollama">Ollama (lokální)</option>
            <option value="openrouter">OpenRouter</option>
          </select>
        </label>
        <label className="field">
          Model
          <select
            aria-label="Model"
            value={settings.model || ""}
            onChange={(e) => onChange({ model: e.target.value })}
          >
            <option value="">Vyber model…</option>
            {settings.model && (
              <option
                value={settings.model}
                disabled={
                  provider === "openrouter" && selected?.compatible === false
                }
              >
                {selected?.display_name || settings.model}
                {provider === "openrouter" && selected?.compatible === false
                  ? " · nepodporované JSON Schema"
                  : ""}
              </option>
            )}
            {visible.map((m) => (
              <option
                key={m.id || m.name}
                value={m.id || m.name}
                disabled={provider === "openrouter" && !m.compatible}
              >
                {m.display_name || m.name}
                {m.id ? ` · ${m.id}` : ""}
                {provider === "openrouter" && !m.compatible
                  ? " · nepodporované JSON Schema"
                  : ""}
              </option>
            ))}
          </select>
          <small>
            {provider === "ollama"
              ? health.ollama?.status === "available"
                ? "Modely načtené z místního serveru."
                : "Ollama je nedostupná; zobrazena uložená volba."
              : "Vyber model podporující strukturovaný textový výstup. Uložené ID se při výpadku katalogu zachová."}
          </small>
        </label>
      </div>
      {provider === "openrouter" && (
        <div className="notice">
          Tento krok odešle text dokumentu a svůj kontext externí službě
          OpenRouter. API klíč nastav na backendu jako OPENROUTER_API_KEY.
          {catalog && (
            <p>
              {catalog.key_configured
                ? "API klíč je nastaven; ověří se při volání."
                : "API klíč zatím není nastaven."}
            </p>
          )}
        </div>
      )}
      <div className="form-grid">
        <label className="field">
          Vyhledávání modelů
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Název nebo ID modelu"
          />
        </label>
        <button
          className="secondary"
          type="button"
          disabled={loading}
          onClick={() => void load(true)}
        >
          {loading ? "Načítám modely…" : "Obnovit seznam modelů"}
        </button>
      </div>
      <ErrorBox message={error} />
      {provider === "openrouter" && selected && (
        <div className="notice small-notice">
          <strong>
            {selected.display_name} · {selected.id}
          </strong>
          <p>
            Kontext:{" "}
            {selected.context_length?.toLocaleString("cs-CZ") || "neuvedeno"}{" "}
            tokenů.
          </p>
          <p>
            Cena za 1 milion tokenů: vstup {price(selected.pricing?.prompt)}{" "}
            USD; výstup {price(selected.pricing?.completion)} USD.
            {selected.pricing?.request != null &&
              ` Cena za požadavek: ${selected.pricing.request} USD.`}
          </p>
          <p>{selected.compatibility_note}</p>
        </div>
      )}
    </>
  );
}
