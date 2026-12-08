import { useState } from "react";
import { LoaderCircle, Square } from "lucide-react";
import { activeRunStatuses, post, type Json } from "./api";
import { useApp } from "./context";

export function CancelRunButton({
  run,
  onUpdate,
}: {
  run: Json;
  onUpdate?: (value: Json) => void;
}) {
  const [pending, setPending] = useState(false);
  const { notify, refresh } = useApp();
  if (!activeRunStatuses.includes(run.status) || run.kind === "legacy")
    return null;
  const stopping = pending || run.status === "cancelling";
  const cancel = async () => {
    setPending(true);
    try {
      const value = await post(`/runs/${run.id}/cancel`, {});
      onUpdate?.(value);
      refresh();
      notify(
        value.status === "cancelling"
          ? "Zastavuji běh. Hotové výsledky a audit zůstanou uložené."
          : "Běh už byl ukončen.",
      );
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setPending(false);
    }
  };
  return (
    <button className="secondary danger" disabled={stopping} onClick={cancel}>
      {stopping ? (
        <LoaderCircle size={16} className="spin" />
      ) : (
        <Square size={16} />
      )}
      {stopping ? "Zastavuji…" : "Zastavit běh"}
    </button>
  );
}
