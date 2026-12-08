import {
  ArrowDown,
  ArrowRight,
  Boxes,
  Database,
  FileText,
  GitMerge,
  Network,
  ScanText,
  SearchCheck,
  ShieldCheck,
  Workflow,
} from "lucide-react";
import { collectionStages, docStages, roles, stages, type Json } from "./api";

const stageInfo = {
  ingestion: {
    icon: FileText,
    description: "Načte původní text a uchová kopii zdroje pro tento běh.",
    input: "Dokumenty TXT / Markdown v UTF-8",
    output: "Původní text a zdrojové údaje",
  },
  entities: {
    icon: ScanText,
    description:
      "Vyhledá entity zvolených typů, například osoby, organizace, objekty a místa, včetně doslovných důkazů.",
    input: "Původní text dokumentu",
    output: "Entity, doložené polohy objektů a citace",
  },
  events: {
    icon: Boxes,
    description:
      "Z textu a nalezených entit získá převody vlastnictví, jejich role a čas.",
    input: "Text a nalezené entity",
    output: "Strukturované události a vztahy",
  },
  review: {
    icon: SearchCheck,
    description:
      "Porovná extrakci s textem. Nastavená politika určí přijetí nebo předání k lidské revizi.",
    input: "Text, entity, události a vztahy",
    output: "Revidovaná tvrzení a odhady jistoty",
  },
  validation: {
    icon: ShieldCheck,
    description:
      "Ověří strukturu, reference a přesnou shodu textových důkazů se zdrojem.",
    input: "Revidovaná extrakce dokumentu a původní text",
    output: "Validovaný dokument s ověřenými citacemi",
  },
  identity: {
    icon: GitMerge,
    description:
      "Porovná zmínky napříč dokumenty a navrhne doložené totožnosti. Shodné jméno samo nestačí.",
    input: "Úspěšně zpracované dokumenty a jejich texty",
    output: "Návrhy propojení identit s důkazy",
  },
  ontology: {
    icon: Workflow,
    description:
      "Zpřístupní schválené typy a vztahy s mapováním na CIDOC CRM a vlastní aplikační pojmy.",
    input: "Schválený registr typů a vztahů",
    output: "Registr mapování pro tento běh",
  },
  graph: {
    icon: Network,
    description:
      "Z přijatých tvrzení sestaví uzly a hrany, zachová zdroje a uloží snapshot grafu.",
    input: "Validovaný dataset a schválené mapování",
    output: "Plán grafu a snapshot pro prohlížení",
  },
  import: {
    icon: Database,
    description:
      "Volitelně uloží připravený graf do Neo4j. Opakování stejného importu nevytváří duplicity.",
    input: "Plán grafu s přijatými tvrzeními a důkazy",
    output: "Uzly a hrany v Neo4j",
  },
};

export const pipelineSteps = [
  ...docStages.map((stage) => ({
    id: `document:${stage}`,
    stage,
    scope: "document" as const,
  })),
  ...collectionStages.map((stage) => ({
    id: `collection:${stage}`,
    stage,
    scope: "collection" as const,
  })),
].map((step, index) => ({
  ...step,
  ...stageInfo[step.stage as keyof typeof stageInfo],
  number: index + 1,
  title:
    step.stage === "validation"
      ? step.scope === "document"
        ? "Validace dokumentu"
        : "Validace kolekce"
      : stages[step.stage],
  ...(step.stage === "validation" && step.scope === "collection"
    ? {
        description:
          "Ověří celý dataset včetně odkazů mezi dokumenty, identit a důkazů. Spočítá kontrolní otisk dat.",
        input: "Dokumenty, návrhy identit a původní texty",
        output: "Validovaný dataset a jeho kontrolní otisk",
      }
    : {}),
}));

export type PipelineStep = (typeof pipelineSteps)[number];

function policySummary(stage: string, config: Json): string | null {
  if (stage === "review") {
    if (config.acceptance === "manual") return "Ruční přijetí extrakcí";
    if (config.acceptance === "confidence_threshold")
      return `Přijetí od ${config.confidence_threshold_percent} %`;
    return "Přijetí podle modelové revize";
  }
  if (stage === "identity")
    return config.acceptance !== "manual" &&
      config.identity_confidence_threshold_percent != null
      ? `Totožnosti od ${config.identity_confidence_threshold_percent} %`
      : "Totožnosti čekají na člověka";
  return null;
}

function summary(step: PipelineStep, config: Json): string {
  if (roles.includes(step.stage)) return config.models[step.stage].model;
  if (step.stage === "ingestion")
    return `Limit ${config.max_document_chars.toLocaleString("cs-CZ")} znaků`;
  if (step.stage === "import") return "Volba při spuštění běhu";
  if (step.stage === "ontology") return "CIDOC CRM + schválené vlastní typy";
  if (step.stage === "graph") return "Pouze přijatá tvrzení";
  return "Schéma · reference · důkazy";
}

export function PipelineOverview({
  config,
  onSelect,
}: {
  config: Json;
  onSelect: (step: PipelineStep) => void;
}) {
  return (
    <section
      className="pipeline-overview panel"
      aria-label="Vizuální konfigurace pipeline"
    >
      <div className="panel-heading">
        <div>
          <h2>Od dokumentu ke znalostnímu grafu</h2>
          <p>
            Vyber krok a otevři jeho nastavení. Šipky ukazují pořadí zpracování.
          </p>
        </div>
        <div className="pipeline-legend">
          <span>
            <i className="llm-dot" />
            Modelový krok
          </span>
          <span>
            <i />
            Deterministický krok
          </span>
        </div>
      </div>
      {(["document", "collection"] as const).map((scope) => (
        <div className="pipeline-group" key={scope}>
          {scope === "collection" && (
            <div className="pipeline-bridge">
              <ArrowDown size={17} />
              Po dokončení dokumentů pokračuje celá kolekce
            </div>
          )}
          <div className="pipeline-group-heading">
            <span className="eyebrow">
              {scope === "document"
                ? "01 / KAŽDÝ DOKUMENT"
                : "02 / CELÁ KOLEKCE"}
            </span>
            <small>
              {scope === "document"
                ? "Dokumenty mohou postupovat souběžně podle nastavených limitů."
                : "Společné propojení, kontrola a sestavení výsledku."}
            </small>
          </div>
          <ol className="pipeline-flow" start={scope === "document" ? 1 : 6}>
            {pipelineSteps
              .filter((step) => step.scope === scope)
              .map((step) => {
                const model = roles.includes(step.stage);
                const Icon = step.icon;
                return (
                  <li key={step.id}>
                    <button
                      type="button"
                      className={`pipeline-node ${model ? "model-node" : ""}`}
                      onClick={() => onSelect(step)}
                      aria-label={`Nastavit krok: ${step.title}`}
                    >
                      <span className="pipeline-node-top">
                        <span className="pipeline-node-icon">
                          <Icon size={20} />
                        </span>
                        <span className="pipeline-node-number">
                          {String(step.number).padStart(2, "0")}
                        </span>
                      </span>
                      <span className="pipeline-node-kind">
                        {model
                          ? "LOKÁLNÍ MODEL"
                          : step.stage === "import"
                            ? "VOLITELNÝ ZÁPIS"
                            : "PYTHON"}
                      </span>
                      <strong>{step.title}</strong>
                      <span className="pipeline-node-summary">
                        {summary(step, config)}
                        {policySummary(step.stage, config) && (
                          <span className="pipeline-node-policy">
                            {policySummary(step.stage, config)}
                          </span>
                        )}
                      </span>
                      <span className="pipeline-node-action">
                        Detail a nastavení
                        <ArrowRight size={14} />
                      </span>
                    </button>
                    <ArrowRight
                      className="pipeline-connector"
                      size={17}
                      aria-hidden="true"
                    />
                  </li>
                );
              })}
          </ol>
        </div>
      ))}
    </section>
  );
}

export function StepContext({ step }: { step: PipelineStep }) {
  return (
    <div className="pipeline-step-context">
      <div className="pipeline-detail-meta">
        <span className="tag">
          KROK {step.number} / {pipelineSteps.length}
        </span>
        <small>
          {step.scope === "document"
            ? "Samostatně pro každý dokument"
            : "Společně pro celou kolekci"}
        </small>
      </div>
      <p>{step.description}</p>
      <dl className="pipeline-io">
        <div>
          <dt>Vstup</dt>
          <dd>{step.input}</dd>
        </div>
        <div>
          <dt>Výstup</dt>
          <dd>{step.output}</dd>
        </div>
      </dl>
    </div>
  );
}
