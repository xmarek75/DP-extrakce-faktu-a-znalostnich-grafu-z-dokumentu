import { useEffect, useState } from "react";
import { Coins, RefreshCw, Wallet, Zap } from "lucide-react";
import { api, date, type Json } from "./api";
import { ErrorBox, useLoad } from "./ui";

const number = (value: number) => value.toLocaleString("cs-CZ");
function dollars(value: number) {
  if (value > 0 && value < 0.000001) return "< 0,000001 USD";
  return `${value.toLocaleString("cs-CZ", { minimumFractionDigits: 2, maximumFractionDigits: 6 })} USD`;
}

export function UsageOverview() {
  const [version, setVersion] = useState(0);
  const [creditVersion, setCreditVersion] = useState(0);
  const [credits, setCredits] = useState<Json | null>(null);
  const [loadingCredits, setLoadingCredits] = useState(false);
  const { data: usage, error } = useLoad<Json>("/usage", version);

  useEffect(() => {
    const timer = setInterval(() => setVersion((value) => value + 1), 8000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    let live = true;
    const load = async (force = false) => {
      setLoadingCredits(true);
      try {
        const value = await api<Json>(
          `/providers/openrouter/credits${force ? "?refresh=true" : ""}`,
        );
        if (live) setCredits(value);
      } catch {
        if (live)
          setCredits({
            status: "unavailable",
            message: "Kredit se nepodařilo načíst.",
          });
      } finally {
        if (live) setLoadingCredits(false);
      }
    };
    void load(creditVersion > 0);
    const timer = setInterval(() => void load(), 60000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, [creditVersion]);

  const incompleteTokens =
    usage && (!usage.tokens_complete || usage.unreadable_records > 0);
  const incompleteCost =
    usage && (!usage.api_cost_complete || usage.unreadable_records > 0);
  const costKnown =
    usage &&
    (usage.api_request_count === 0 ||
      usage.api_request_count > usage.missing_cost_calls);
  const keyRemaining = credits?.key_remaining_usd;

  return (
    <section className="panel usage-panel" aria-label="Spotřeba a limit klíče">
      <div className="panel-heading">
        <div>
          <h2>Spotřeba a limit klíče</h2>
          <p>
            Tokeny a API výdaje ze všech uložených běhů včetně testů a opravných
            pokusů.
          </p>
        </div>
        <button
          className="secondary"
          disabled={loadingCredits}
          onClick={() => {
            setVersion((value) => value + 1);
            setCreditVersion((value) => value + 1);
          }}
        >
          <RefreshCw size={15} className={loadingCredits ? "spin" : ""} />
          Obnovit spotřebu a limit
        </button>
      </div>
      <ErrorBox message={error} />
      <div className="usage-grid">
        <div className="stat-card">
          <div className="stat-top">
            <span>Spotřebované tokeny</span>
            <Zap size={18} />
          </div>
          <strong>
            {usage
              ? `${incompleteTokens ? "≥ " : ""}${number(usage.total_tokens)}`
              : "—"}
          </strong>
          <small>
            {usage
              ? `Vstup ${number(usage.prompt_tokens)} · výstup ${number(usage.completion_tokens)}`
              : "Načítám spotřebu…"}
          </small>
          {incompleteTokens && (
            <small>
              Část volání nemá údaje o tokenech. Zobrazen je pouze doložený
              součet.
            </small>
          )}
        </div>
        <div className="stat-card">
          <div className="stat-top">
            <span>API výdaje projektu</span>
            <Coins size={18} />
          </div>
          <strong>
            {!usage
              ? "—"
              : !costKnown
                ? "Neznámé"
                : `${incompleteCost ? "≥ " : ""}${dollars(usage.known_api_cost_usd)}`}
          </strong>
          <small>
            {usage
              ? `${number(usage.request_count)} volání · ${number(usage.runs_count)} běhů`
              : "Načítám výdaje…"}
          </small>
          {incompleteCost ? (
            <small>
              Část cen není dostupná; chybějící cena se nepočítá jako nulová.
            </small>
          ) : (
            <small>
              Skutečné ceny z odpovědí API. Provoz lokální Ollamy není oceněn.
            </small>
          )}
        </div>
        <div className="stat-card">
          <div className="stat-top">
            <span>Zbývá z limitu API klíče</span>
            <Wallet size={18} />
          </div>
          <strong>
            {keyRemaining != null
              ? dollars(keyRemaining)
              : credits?.status === "available" &&
                  credits.key_limit_usd === null
                ? "Bez limitu"
                : "—"}
          </strong>
          <small>
            {!credits
              ? "Načítám limit klíče…"
              : credits.status !== "available"
                ? credits.message
                : credits.key_limit_usd === null
                  ? "Klíč nemá nastavený finanční limit."
                  : keyRemaining == null
                    ? "Zbývající část limitu není dostupná."
                    : "Zbývající část finančního limitu klíče OpenRouter."}
          </small>
          {credits?.key_limit_usd != null && (
            <small>Nastavený limit: {dollars(credits.key_limit_usd)}.</small>
          )}
        </div>
      </div>
      <p className="usage-note muted">
        Spotřeba se obnovuje po 8 sekundách, limit klíče po minutě.
        {credits?.fetched_at && ` Limit ověřen ${date(credits.fetched_at)}.`}
        {usage?.unreadable_records > 0 &&
          " Některé auditní záznamy se nepodařilo načíst; součet je neúplný."}
      </p>
    </section>
  );
}
