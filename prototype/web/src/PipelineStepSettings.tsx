import { LockKeyhole } from "lucide-react";
import { type Json } from "./api";
import { ErrorBox, JsonView, useLoad } from "./ui";
import { type PipelineStep } from "./PipelineOverview";

type SettingsProps = {
  config: Json;
  onChange: (key: string, value: unknown) => void;
};

export function ConfidenceNote() {
  return (
    <div className="notice">
      Procenta jsou vlastní odhad modelu, který zatím není kalibrovaný na
      anotovaných datech. Práh 90 % nezaručuje 90% správnost. Nové ontologické
      typy se vždy schvalují ručně. Změna konfigurace platí pro nové běhy.
    </div>
  );
}

export function ReviewPolicy({ config, onChange }: SettingsProps) {
  return (
    <fieldset>
      <legend>Pravidla přijetí extrakcí</legend>
      <label className="field">
        Politika přijetí
        <select
          value={config.acceptance}
          onChange={(e) => onChange("acceptance", e.target.value)}
        >
          <option value="model_review">
            Modelová revize bez procentuálního prahu (původní režim)
          </option>
          <option value="confidence_threshold">
            Automaticky od zvoleného prahu jistoty
          </option>
          <option value="manual">Ruční revize všech extrakcí</option>
        </select>
      </label>
      {config.acceptance === "confidence_threshold" && (
        <label className="field">
          Práh pro entity, události a vztahy (%)
          <input
            type="number"
            min={0}
            max={100}
            step={1}
            value={config.confidence_threshold_percent ?? 90}
            onChange={(e) =>
              onChange("confidence_threshold_percent", Number(e.target.value))
            }
          />
          <small>
            Skóre alespoň na prahu, podporované rozhodnutí modelové revize a
            splněné povinné kontroly. Nižší nebo chybějící skóre čeká na
            člověka; zamítnuté záznamy zůstávají zamítnuté.
          </small>
        </label>
      )}
      <small>
        Politika platí pro celou pipeline. Ruční revize všech extrakcí vypíná
        také automatické přijetí identit.
      </small>
      <ConfidenceNote />
    </fieldset>
  );
}

export function IdentityPolicy({ config, onChange }: SettingsProps) {
  return (
    <fieldset>
      <legend>Kontext a přijetí identit</legend>
      <label className="field">
        Limit kontextu identit (znaky)
        <input
          type="number"
          min={1}
          value={config.max_identity_context_chars}
          onChange={(e) =>
            onChange("max_identity_context_chars", Number(e.target.value))
          }
        />
        <small>
          Při překročení limitu se modelové propojení odloží k revizi. Kontext
          se automaticky neořezává.
        </small>
      </label>
      {config.acceptance === "manual" && (
        <div className="notice">
          V kroku Kontrola tvrzení je zapnutá ruční revize všech extrakcí.
          Automatické přijímání identit je proto vypnuté.
        </div>
      )}
      <label className="check-row">
        <input
          type="checkbox"
          disabled={config.acceptance === "manual"}
          checked={config.identity_confidence_threshold_percent != null}
          onChange={(e) =>
            onChange(
              "identity_confidence_threshold_percent",
              e.target.checked ? 70 : null,
            )
          }
        />
        Automaticky přijímat doložené totožnosti podle samostatného prahu
      </label>
      {config.identity_confidence_threshold_percent != null && (
        <label className="field">
          Práh pro propojení identit (%)
          <input
            type="number"
            min={0}
            max={100}
            step={1}
            disabled={config.acceptance === "manual"}
            value={config.identity_confidence_threshold_percent}
            onChange={(e) =>
              onChange(
                "identity_confidence_threshold_percent",
                Number(e.target.value),
              )
            }
          />
          <small>
            Vyžaduje přijaté entity stejného typu, důkazy z obou dokumentů a
            modelové označení výslovného odkazu nebo jednoznačného
            identifikátoru. Kontextová shoda zůstává ruční.
          </small>
        </label>
      )}
      <ConfidenceNote />
    </fieldset>
  );
}

export function DeterministicSettings({
  step,
  config,
  onChange,
}: SettingsProps & { step: PipelineStep }) {
  const { data: components, error } = useLoad<Json>(
    step.stage === "ontology" ? "/components" : null,
  );
  return (
    <div className="config-editor deterministic-settings">
      <div className="notice">
        <LockKeyhole size={17} />
        Tento krok provádí aplikace podle pevných pravidel, bez volání modelu.
      </div>
      {step.stage === "ingestion" && (
        <>
          <label className="field">
            Limit délky dokumentu (znaky)
            <input
              type="number"
              min={1}
              value={config.max_document_chars}
              onChange={(e) =>
                onChange("max_document_chars", Number(e.target.value))
              }
            />
            <small>
              Delší text se automaticky nezkracuje ani nedělí. Limit se ověří
              před inferencí.
            </small>
          </label>
          <p className="muted">
            Dokumenty vybereš při spuštění pipeline. Podporované vstupy jsou TXT
            a Markdown v UTF-8; OCR ani načítání PDF tento krok neprovádí.
          </p>
        </>
      )}
      {step.stage === "validation" && (
        <>
          <h3>Povinné kontroly</h3>
          <ul className="pipeline-rules">
            <li>Struktura dat a povolené typy podle verzovaného schématu.</li>
            <li>Platné reference na entity, události a důkazy.</li>
            <li>Doslovná shoda citací s původním textem a ověřené pozice.</li>
            {step.scope === "collection" && (
              <li>
                Odkazy mezi dokumenty, propojení identit a kontrolní otisk
                datasetu.
              </li>
            )}
          </ul>
          <p className="muted">
            Tyto kontroly jsou vždy zapnuté. Ověřují technickou platnost a
            dohledatelnost; nepotvrzují historickou pravdivost tvrzení. Politiku
            při chybě najdeš ve společném plánování a limitech.
          </p>
        </>
      )}
      {step.stage === "ontology" && (
        <>
          <h3>Schválené mapování</h3>
          <p className="muted">
            Standardní registr je součástí aplikace. Vlastní typy se schvalují
            na stránce Revize návrhů; navržený typ se sám nestává hranou grafu.
          </p>
          <ErrorBox message={error} />
          {components ? (
            <details className="pipeline-registry">
              <summary>
                Standardní registr · verze{" "}
                {components.registry.registry_version} · CIDOC CRM{" "}
                {components.registry.crm_version}
              </summary>
              <JsonView value={components.registry} />
            </details>
          ) : (
            !error && <p>Načítám registr…</p>
          )}
          <details className="pipeline-registry">
            <summary>
              Vlastní schválené typy v této konfiguraci (
              {config.custom_registry?.length || 0})
            </summary>
            <JsonView value={config.custom_registry || []} />
          </details>
        </>
      )}
      {step.stage === "graph" && (
        <>
          <h3>Pravidla sestavení grafu</h3>
          <ul className="pipeline-rules">
            <li>
              Hlavní graf obsahuje přijatá tvrzení a jejich zdrojové důkazy.
            </li>
            <li>
              Nejasné identity zůstávají oddělené; propojení vyžaduje přijetí.
            </li>
            <li>Snapshot lze prohlížet i bez importu do databáze.</li>
          </ul>
          <p className="muted">
            Tento krok nemá další nastavitelné parametry. Přijetí tvrzení
            nastavíš v kroku Kontrola tvrzení a propojování v kroku Propojení
            identit.
          </p>
        </>
      )}
      {step.stage === "import" && (
        <>
          <h3>Volitelný import do Neo4j</h3>
          <p>
            Import zapneš volbou při spuštění pipeline. Tato volba se nastavuje
            pro konkrétní běh.
          </p>
          <ul className="pipeline-rules">
            <li>
              Připojení a přihlašovací údaje čte backend z lokálního .env nebo
              prostředí.
            </li>
            <li>Stejný dataset a verze se importují bez duplicit.</li>
            <li>
              Změněný obsah pod stejnou verzí se odmítne bez přepsání dat.
            </li>
          </ul>
        </>
      )}
    </div>
  );
}
