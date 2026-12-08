import { useEffect, useRef, useState } from "react";
import {
  Braces,
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  FlaskConical,
  LockKeyhole,
  RotateCcw,
  Save,
  Settings2,
} from "lucide-react";
import {
  date,
  post,
  roles,
  stages,
  types,
  extractionEntityTypes,
  type Json,
} from "../api";
import { ErrorBox, Heading, Modal, useLoad } from "../ui";
import { useApp } from "../context";
import { TestBench } from "./Playground";
import { ModelPicker } from "../ModelPicker";
import {
  PipelineOverview,
  pipelineSteps,
  StepContext,
  type PipelineStep,
} from "../PipelineOverview";
import {
  DeterministicSettings,
  IdentityPolicy,
  ReviewPolicy,
} from "../PipelineStepSettings";

function stepFromLocation() {
  const id = new URLSearchParams(location.hash.split("?")[1]).get("step");
  return pipelineSteps.find((step) => step.id === id) || null;
}

export function Configuration() {
  const { configs, health, refresh, notify } = useApp();
  const { data: defaults, error } = useLoad<Json>("/config/default");
  const { data: promptHistory = [] } = useLoad<Json[]>(
    "/prompts",
    configs.length,
  );
  const [config, setConfig] = useState<Json | null>(null);
  const [role, setRole] = useState(() => {
    const step = stepFromLocation();
    return step && roles.includes(step.stage) ? step.stage : "entities";
  });
  const [activeStep, setActiveStep] = useState<PipelineStep | null>(
    stepFromLocation,
  );
  const pageTop = useRef<HTMLDivElement>(null);
  const [advanced, setAdvanced] = useState(false);
  const [tab, setTab] = useState("component");
  const [name, setName] = useState("Moje experimentální konfigurace");
  const [saved, setSaved] = useState("");
  const [testing, setTesting] = useState(false);
  const [testConfig, setTestConfig] = useState<Json | null>(null);
  const [saving, setSaving] = useState(false);
  const [limitsText, setLimitsText] = useState("{}");
  const [providerText, setProviderText] = useState("{}");
  useEffect(() => {
    const sync = () => {
      const step = stepFromLocation();
      setActiveStep(step);
      setAdvanced(false);
      setTab("component");
      if (step && roles.includes(step.stage)) setRole(step.stage);
    };
    window.addEventListener("hashchange", sync);
    window.addEventListener("popstate", sync);
    return () => {
      window.removeEventListener("hashchange", sync);
      window.removeEventListener("popstate", sync);
    };
  }, []);
  useEffect(() => {
    if (!config) return;
    pageTop.current?.focus({ preventScroll: true });
    pageTop.current?.scrollIntoView?.({ block: "start" });
  }, [activeStep?.id, config !== null]);
  useEffect(() => {
    if (defaults && !config) {
      setConfig(structuredClone(defaults));
      setLimitsText(JSON.stringify(defaults.model_limits || {}, null, 2));
      setProviderText(JSON.stringify(defaults.provider_limits || {}, null, 2));
    }
  }, [defaults]);
  if (!config)
    return (
      <>
        <Heading title="Konfigurace pipeline" />
        <ErrorBox message={error} />
        {error ? (
          <div className="notice">
            Konfiguraci se nepodařilo načíst. Pokud chyba po aktualizaci odmítá
            nové typy entit, restartuj Python backend a obnov stránku.
          </div>
        ) : (
          <p>Načítám výchozí konfiguraci…</p>
        )}
      </>
    );
  const settings = config.models[role];
  const selectStep = (step: PipelineStep | null) => {
    setActiveStep(step);
    setAdvanced(false);
    setTab("component");
    if (step && roles.includes(step.stage)) setRole(step.stage);
    window.history.pushState(
      null,
      "",
      step ? `#settings?step=${encodeURIComponent(step.id)}` : "#settings",
    );
  };
  const update = (key: string, value: unknown) => {
    setSaved("");
    setConfig({
      ...config,
      models: { ...config.models, [role]: { ...settings, [key]: value } },
    });
  };
  const global = (key: string, value: unknown) => {
    setSaved("");
    setConfig({ ...config, [key]: value });
  };
  const schedulingProfile = (cloud: boolean) => {
    const providers = { ollama: 1, openrouter: cloud ? 8 : 2 };
    setConfig({
      ...config,
      max_concurrent_documents: cloud ? 8 : 2,
      max_concurrent_llm_requests: cloud ? 8 : 2,
      provider_limits: providers,
      model_limits: {},
      retry_base_delay_seconds: 1.0,
      retry_max_delay_seconds: 30.0,
    });
    setProviderText(JSON.stringify(providers, null, 2));
    setLimitsText("{}");
    setSaved("");
  };
  const load = (value: Json) => {
    setSaved("");
    setConfig(structuredClone(value));
    setLimitsText(JSON.stringify(value.model_limits || {}, null, 2));
    setProviderText(JSON.stringify(value.provider_limits || {}, null, 2));
  };
  const save = async () => {
    setSaving(true);
    try {
      const value = {
        ...config,
        model_limits: JSON.parse(limitsText),
        provider_limits: JSON.parse(providerText),
      };
      const result = await post("/configs", { name, config: value });
      setConfig(result.config);
      setSaved(result.id);
      refresh();
      notify("Uložena nová neměnná verze konfigurace a promptů.");
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setSaving(false);
    }
  };
  const openTest = () => {
    try {
      setTestConfig({
        ...config,
        model_limits: JSON.parse(limitsText),
        provider_limits: JSON.parse(providerText),
      });
      setTesting(true);
    } catch {
      notify("Limity modelů a poskytovatelů musí obsahovat platný JSON.", true);
    }
  };
  return (
    <>
      <div className="configuration-page-top" ref={pageTop} tabIndex={-1} />
      {!activeStep && (
        <>
          <Heading
            eyebrow="NASTAVENÍ EXPERIMENTŮ"
            title="Konfigurace pipeline"
            actions={
              <>
                <button className="secondary" onClick={openTest}>
                  <FlaskConical size={16} />
                  Testovat konfiguraci
                </button>
                <button
                  className="primary"
                  disabled={saving || !name.trim()}
                  onClick={save}
                >
                  <Save size={16} />
                  {saving ? "Ukládám…" : "Uložit novou verzi"}
                </button>
              </>
            }
          >
            Projdi pipeline a kliknutím na krok nastav jeho chování. Každý
            experiment uchová vlastní snapshot.
          </Heading>
          <ErrorBox message={error} />
          <section className="config-presets panel">
            <label className="field">
              Název konfigurace
              <input
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  setSaved("");
                }}
              />
            </label>
            <label className="field">
              Načíst přednastavení
              <select
                defaultValue=""
                onChange={(e) => {
                  const item = configs.find((c) => c.id === e.target.value);
                  if (item) {
                    load(item.config);
                    setName(item.name);
                    setSaved(item.id);
                  } else if (e.target.value === "default") {
                    load(defaults!);
                    setName("Obecná extrakce");
                  } else if (
                    e.target.value === "historical" ||
                    e.target.value === "property"
                  ) {
                    const value = structuredClone(defaults!);
                    value.models.entities.additional_instructions =
                      e.target.value === "historical"
                        ? "Zachovej původní historická označení osob a varianty názvů. Rozlišuj totožnost od shodného jména."
                        : "Zaměř se na osoby a fyzické věci účastnící se převodu majetku.";
                    value.models.events.additional_instructions =
                      "Zachovej nabyvatele, převodce, předmět a nejistotu datace.";
                    load(value);
                    setName(
                      e.target.value === "historical"
                        ? "Historické dokumenty"
                        : "Převody vlastnictví",
                    );
                  }
                }}
              >
                <option value="">Vyber preset nebo uloženou verzi…</option>
                <option value="default">Obecná extrakce · výchozí</option>
                <option value="historical">Historické dokumenty</option>
                <option value="property">Převody vlastnictví</option>
                {configs.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} · {date(c.created_at)}
                  </option>
                ))}
              </select>
            </label>
            {saved && (
              <a
                className="secondary"
                href={`/api/configs/${saved}/toml`}
                download
              >
                <Download size={16} />
                Export pro CLI
              </a>
            )}
          </section>
          <div className="config-save-state" role="status">
            {saved ? (
              <>
                <Check size={15} />
                Tato verze konfigurace je uložená.
              </>
            ) : (
              <>
                Změny průběžně upravuješ v návrhu. Pro použití v experimentu
                zvol „Uložit novou verzi“.
              </>
            )}
          </div>
          <div className="tabs">
            <button
              className={tab === "component" ? "active" : ""}
              onClick={() => setTab("component")}
            >
              <Settings2 size={16} />
              Přehled pipeline
            </button>
            <button
              className={tab === "limits" ? "active" : ""}
              onClick={() => setTab("limits")}
            >
              Plánování a limity
            </button>
            <button
              className={tab === "versions" ? "active" : ""}
              onClick={() => setTab("versions")}
            >
              Verze promptů
            </button>
          </div>
          {tab === "component" ? (
            <PipelineOverview config={config} onSelect={selectStep} />
          ) : tab === "limits" ? (
            <section className="panel limits-panel">
              <div className="panel-heading">
                <div>
                  <h2>Společné plánování a limity</h2>
                  <p>
                    Nastavení platí pro celou pipeline. Modely, prompty a
                    pravidla přijetí najdeš v detailu příslušného kroku.
                  </p>
                </div>
              </div>
              <div className="actions">
                <button
                  className="secondary"
                  onClick={() => schedulingProfile(false)}
                >
                  Lokální profil
                </button>
                <button
                  className="secondary"
                  onClick={() => schedulingProfile(true)}
                >
                  Paralelní OpenRouter (8)
                </button>
              </div>
              <p className="muted">
                Profil nastaví souběh dokumentů a poskytovatelů a vyčistí
                volitelné limity modelů. Výběr poskytovatele a modelu v
                jednotlivých krocích uprav zvlášť.
              </p>
              <label className="field">
                Adresa místní Ollamy
                <input
                  value={config.base_url}
                  onChange={(e) => global("base_url", e.target.value)}
                />
                <small>
                  Lokální HTTP adresa, například http://127.0.0.1:11434.
                </small>
              </label>
              <div className="form-grid">
                {[
                  [
                    "max_concurrent_documents",
                    "Souběžně zpracovávané dokumenty",
                    1,
                    128,
                  ],
                  [
                    "max_concurrent_llm_requests",
                    "Současné LLM požadavky",
                    1,
                    128,
                  ],
                  ["max_attempts", "Maximální počet pokusů", 1, 3],
                  ["timeout_seconds", "Timeout požadavku (s)", 1, 3600],
                  [
                    "retry_base_delay_seconds",
                    "První prodleva při dočasné chybě (s)",
                    0.1,
                    60,
                    0.1,
                  ],
                  [
                    "retry_max_delay_seconds",
                    "Maximální základní prodleva (s)",
                    0.1,
                    300,
                    0.1,
                  ],
                ].map(([key, label, min, max, step = 1]) => (
                  <label className="field" key={key as string}>
                    {label}
                    <input
                      type="number"
                      min={min as number}
                      max={max as number}
                      step={step as number}
                      value={config[key as string]}
                      onChange={(e) =>
                        global(key as string, Number(e.target.value))
                      }
                    />
                  </label>
                ))}
              </div>
              <div className="notice">
                Nová konfigurace dovoluje 8 dokumentů souběžně: Ollama má limit
                1, OpenRouter 8. Při dočasném omezení externí službou aplikace
                počká; delší prodleva požadovaná serverem má přednost. V jednom
                dokumentu se entity, události a revize zpracovávají postupně.
              </div>
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={config.continue_on_document_error}
                  onChange={(e) =>
                    global("continue_on_document_error", e.target.checked)
                  }
                />
                Pokračovat s ostatními dokumenty při chybě
              </label>
              <label className="field">
                Limity podle modelu (JSON)
                <textarea
                  rows={4}
                  className="code-input"
                  value={limitsText}
                  onChange={(e) => {
                    setLimitsText(e.target.value);
                    setSaved("");
                  }}
                />
                <small>
                  Například {`{"qwen2.5:3b": 1}`}. Platí spolu s globálním
                  limitem.
                </small>
              </label>
              <label className="field">
                Limity poskytovatele (JSON)
                <textarea
                  rows={3}
                  className="code-input"
                  value={providerText}
                  onChange={(e) => {
                    setProviderText(e.target.value);
                    setSaved("");
                  }}
                />
                <small>
                  Například {`{"ollama": 1, "openrouter": 8}`}. Limit jednoho
                  poskytovatele neblokuje volnou kapacitu druhého.
                </small>
              </label>
            </section>
          ) : (
            <section className="panel">
              <div className="panel-heading">
                <div>
                  <h2>Uložené verze promptů</h2>
                  <p>
                    Každé ID odpovídá obsahu promptu; experiment uchovává
                    vlastní konfiguraci.
                  </p>
                </div>
              </div>
              {promptHistory.length ? (
                promptHistory.map((p) => (
                  <details className="prompt-version" key={p.prompt_id}>
                    <summary>
                      <span>
                        <strong>{p.prompt_name}</strong> · {stages[p.component]}
                        <small>
                          {p.prompt_version} · {date(p.created_at)}
                        </small>
                      </span>
                    </summary>
                    <div className="prompt-preview">{p.prompt_text}</div>
                    <p>{p.additional_instructions}</p>
                    <button
                      className="secondary"
                      onClick={() => {
                        setConfig({
                          ...config,
                          models: {
                            ...config.models,
                            [p.component]: {
                              ...config.models[p.component],
                              prompt_text: p.prompt_text,
                              additional_instructions:
                                p.additional_instructions,
                              prompt_name: p.prompt_name,
                              entity_types: p.entity_types,
                            },
                          },
                        });
                        setTab("component");
                        setSaved("");
                        selectStep(
                          pipelineSteps.find(
                            (step) => step.stage === p.component,
                          )!,
                        );
                      }}
                    >
                      Použít tuto verzi pro nový experiment
                    </button>
                  </details>
                ))
              ) : (
                <p className="muted">
                  Verze vzniknou po prvním uložení konfigurace.
                </p>
              )}
            </section>
          )}
        </>
      )}
      {activeStep && (
        <section
          key={activeStep.id}
          className="pipeline-step-page"
          aria-label={`Nastavení kroku · ${activeStep.title}`}
        >
          <a
            className="pipeline-back-link"
            href="#settings"
            onClick={(event) => {
              event.preventDefault();
              selectStep(null);
            }}
          >
            <ChevronLeft size={17} />
            Všechny kroky pipeline
          </a>
          <Heading
            eyebrow="KONFIGURACE PIPELINE"
            title={activeStep.title}
            actions={
              <>
                {roles.includes(activeStep.stage) && (
                  <button className="secondary" onClick={openTest}>
                    <FlaskConical size={16} />
                    Otestovat krok
                  </button>
                )}
                <button
                  className="primary"
                  disabled={saving || !name.trim()}
                  onClick={save}
                >
                  <Save size={16} />
                  {saving ? "Ukládám…" : "Uložit novou verzi"}
                </button>
              </>
            }
          >
            {name} · Nastavení tohoto kroku je součástí celé konfigurace.
          </Heading>
          <div className="panel pipeline-step-panel">
            <StepContext step={activeStep} />
            {roles.includes(activeStep.stage) ? (
              <section
                className="config-editor pipeline-model-editor"
                key={role}
              >
                <div className="panel-heading">
                  <div>
                    <h2>Model a prompt</h2>
                    <p>
                      {role === "identity"
                        ? "Nastav model i samostatná pravidla přijetí doložených totožností."
                        : "Instrukce komponenty podléhají výstupnímu schématu."}
                    </p>
                  </div>
                  <span className="tag">LLM KOMPONENTA</span>
                </div>
                {role === "review" && (
                  <ReviewPolicy config={config} onChange={global} />
                )}
                {role === "identity" && (
                  <IdentityPolicy config={config} onChange={global} />
                )}
                <ModelPicker
                  settings={settings}
                  health={health}
                  onChange={(patch) => {
                    setSaved("");
                    setConfig({
                      ...config,
                      models: {
                        ...config.models,
                        [role]: { ...settings, ...patch },
                      },
                    });
                  }}
                />
                <label className="field">
                  Název promptu
                  <input
                    value={settings.prompt_name}
                    onChange={(e) => update("prompt_name", e.target.value)}
                  />
                </label>
                {role === "entities" && (
                  <fieldset>
                    <legend>Aktivně hledané typy entit</legend>
                    <div className="actions">
                      {extractionEntityTypes.map((type) => (
                        <label className="check-row" key={type}>
                          <input
                            type="checkbox"
                            checked={settings.entity_types.includes(type)}
                            onChange={(e) =>
                              update(
                                "entity_types",
                                e.target.checked
                                  ? [...settings.entity_types, type]
                                  : settings.entity_types.filter(
                                      (t: string) => t !== type,
                                    ),
                              )
                            }
                          />
                          {types[type]}
                        </label>
                      ))}
                    </div>
                    <small>
                      Other umožní navrhnout chybějící typ a uložit doloženou
                      entitu k revizi. Nový typ se tím neschválí. Zúžení rozsahu
                      se uloží do experimentu. Počty výsledků pak nelze bez
                      dalšího porovnávat jako úplnost extrakce.
                    </small>
                  </fieldset>
                )}
                <label className="field">
                  Dodatečné uživatelské instrukce
                  <textarea
                    rows={5}
                    value={settings.additional_instructions}
                    onChange={(e) =>
                      update("additional_instructions", e.target.value)
                    }
                    placeholder="Upřesni zaměření komponenty…"
                  />
                </label>
                <div className="form-grid four">
                  {[
                    ["temperature", "Temperature", 0, 2, 0.1],
                    ["seed", "Seed", undefined, undefined, 1],
                    ["num_ctx", "Kontext (tokeny)", 4096, 131072, 1024],
                    ["num_predict", "Max. výstupních tokenů", 128, 16384, 128],
                  ].map(([key, label, min, max, step]) => (
                    <label className="field" key={key as string}>
                      {label}
                      <input
                        type="number"
                        disabled={
                          settings.provider === "openrouter" &&
                          key === "num_ctx"
                        }
                        min={min as number}
                        max={max as number}
                        step={step as number}
                        value={settings[key as string]}
                        onChange={(e) =>
                          update(key as string, Number(e.target.value))
                        }
                      />
                    </label>
                  ))}
                </div>
                <label className="field">
                  Režim think
                  <select
                    disabled={settings.provider === "openrouter"}
                    value={
                      settings.think == null
                        ? "default"
                        : String(settings.think)
                    }
                    onChange={(e) =>
                      update(
                        "think",
                        e.target.value === "default"
                          ? null
                          : e.target.value === "true",
                      )
                    }
                  >
                    <option value="default">Podle modelu</option>
                    <option value="true">Zapnuto</option>
                    <option value="false">Vypnuto</option>
                  </select>
                  {settings.provider === "openrouter" && (
                    <small>
                      Kontext a reasoning řídí vybraný vzdálený model. Parametry
                      Ollamy se neodesílají.
                    </small>
                  )}
                </label>
                <button
                  className="advanced-toggle"
                  onClick={() => setAdvanced(!advanced)}
                >
                  <Braces size={17} />
                  {advanced
                    ? "Skrýt pokročilý editor promptu"
                    : "Pokročilý editor promptu"}
                  <ChevronRight size={16} />
                </button>
                {advanced && (
                  <div className="advanced-editor">
                    <div className="notice">
                      <LockKeyhole size={17} />
                      Povinná systémová pravidla, výstupní schéma a validátory
                      jsou přidávány aplikací. Tento editor mění instrukce
                      konkrétního úkolu.
                    </div>
                    <label className="field">
                      Instrukce komponenty
                      <textarea
                        rows={18}
                        className="code-input"
                        spellCheck={false}
                        value={settings.prompt_text || ""}
                        onChange={(e) => update("prompt_text", e.target.value)}
                      />
                    </label>
                    <div className="actions">
                      <button
                        className="secondary"
                        onClick={() =>
                          update(
                            "prompt_text",
                            defaults!.models[role].prompt_text,
                          )
                        }
                      >
                        <RotateCcw size={15} />
                        Obnovit výchozí prompt
                      </button>
                      <button className="secondary" onClick={openTest}>
                        Náhled a test promptu
                      </button>
                    </div>
                    <small>
                      Verze se při uložení odvodí z obsahu promptu a dodatečných
                      instrukcí. Starší verze zůstávají neměnné.
                    </small>
                  </div>
                )}
              </section>
            ) : (
              <DeterministicSettings
                step={activeStep}
                config={config}
                onChange={global}
              />
            )}
            <div className="pipeline-detail-save">
              {saved
                ? "Tato verze je uložená."
                : "Změny jsou v návrhu konfigurace. Ulož je jako novou verzi pro další experiment."}
            </div>
            <footer className="pipeline-detail-footer">
              <div className="actions">
                <button
                  className="secondary"
                  disabled={activeStep.number === 1}
                  onClick={() =>
                    selectStep(pipelineSteps[activeStep.number - 2])
                  }
                >
                  <ChevronLeft size={16} />
                  Předchozí krok
                </button>
                <button
                  className="secondary"
                  disabled={activeStep.number === pipelineSteps.length}
                  onClick={() => selectStep(pipelineSteps[activeStep.number])}
                >
                  Další krok
                  <ChevronRight size={16} />
                </button>
              </div>
              <div className="actions">
                <button className="secondary" onClick={() => selectStep(null)}>
                  Zpět na pipeline
                </button>
              </div>
            </footer>
          </div>
        </section>
      )}
      {testing && (
        <Modal
          title={`Test konfigurace · ${stages[role]}`}
          onClose={() => setTesting(false)}
          wide
        >
          <TestBench fixedStage={role} config={testConfig || config} />
        </Modal>
      )}
    </>
  );
}
