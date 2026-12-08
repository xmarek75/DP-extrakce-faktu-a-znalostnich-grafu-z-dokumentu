export type Json = Record<string, any>;
export async function api<T = any>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await fetch("/api" + path, {
    ...options,
    headers:
      options.body instanceof FormData
        ? options.headers
        : { "Content-Type": "application/json", ...options.headers },
  });
  if (!response.ok) {
    const error = await response
      .json()
      .catch(() => ({ detail: "Server není dostupný." }));
    const detail = Array.isArray(error.detail)
      ? error.detail
          .map((e: Json) => `${e.loc?.join(".")}: ${e.msg}`)
          .join("; ")
      : error.detail;
    throw new Error(detail || "Operaci se nepodařilo dokončit.");
  }
  return response.json();
}
export const post = (path: string, data: unknown) =>
  api(path, { method: "POST", body: JSON.stringify(data) });
export const stages: Record<string, string> = {
  ingestion: "Načtení textu",
  entities: "Extrakce entit",
  events: "Vztahy a události",
  review: "Kontrola tvrzení",
  identity: "Propojení identit",
  validation: "Validace",
  ontology: "Mapování ontologie",
  graph: "Tvorba grafu",
  import: "Import do Neo4j",
};
export const docStages = [
  "ingestion",
  "entities",
  "events",
  "review",
  "validation",
];
export const collectionStages = [
  "identity",
  "validation",
  "ontology",
  "graph",
  "import",
];
export const roles = ["entities", "events", "review", "identity"];
export const activeRunStatuses = ["queued", "running", "cancelling"];
export const entityLabels: Record<string, string> = {
  Person: "Osoba",
  PhysicalThing: "Fyzický objekt",
  Place: "Místo",
  Group: "Skupina",
  Organization: "Organizace",
  Family: "Rodina / rod",
  Building: "Stavba",
  LandParcel: "Pozemek",
  HumanMadeObject: "Vyrobený předmět",
  Collection: "Sbírka / fond",
  Manuscript: "Rukopis / exemplář",
  InformationObject: "Informační obsah / dílo",
  LegalDocument: "Právní dokument (obsah)",
  Occupation: "Povolání / úřad",
  Type: "Klasifikační pojem",
  Material: "Materiál",
  Language: "Jazyk",
  Currency: "Měna",
  MeasurementUnit: "Měrná jednotka",
  Identifier: "Identifikátor",
};
export const entityTypes = Object.keys(entityLabels);
export const extractionEntityTypes = [...entityTypes, "Other"];
export const types: Record<string, string> = {
  ...entityLabels,
  Other: "Jiné / vlastní typ (Other)",
  Acquisition: "Převod vlastnictví",
  Event: "Událost",
  RelationAssertion: "Časově vymezený vztah",
  TimeSpan: "Čas",
  Document: "Dokument",
  Evidence: "Důkaz",
};
export function entityTypeLabel(entity: Json) {
  return entity.type === "Other"
    ? `Jiné · ${entity.proposed_type || "návrh typu"}`
    : types[entity.type] || entity.type;
}
export const statusLabels: Record<string, string> = {
  configured: "Nastaveno",
  not_configured: "Klíč nenastaven",
  available: "Dostupné",
  unavailable: "Nedostupné",
  ready: "Připraveno",
  queued: "Ve frontě",
  waiting: "Čeká",
  unknown: "Nezaznamenáno",
  running: "Probíhá",
  complete: "Dokončeno",
  partial: "Částečně dokončeno",
  failed: "Chyba",
  interrupted: "Přerušeno",
  cancelling: "Zastavuje se",
  cancelled: "Zastaveno",
  requires_review: "Ke kontrole",
  accepted: "Přijato",
  rejected: "Zamítnuto",
  skipped: "Přeskočeno",
  unsupported_type: "Nepodporovaný typ",
};
export function seconds(value: number | undefined) {
  return value == null
    ? "—"
    : value < 60
      ? `${value.toFixed(1)} s`
      : `${Math.floor(value / 60)} min ${Math.floor(value % 60)} s`;
}
export function date(value?: string) {
  return value ? new Date(value).toLocaleString("cs-CZ") : "—";
}
export function duration(task: Json, tick = Date.now()) {
  return (
    task.elapsed_seconds ??
    (task.started_at
      ? (new Date(task.completed_at || tick).getTime() -
          new Date(task.started_at).getTime()) /
        1000
      : undefined)
  );
}
export function download(name: string, data: unknown) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
  );
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
// Python ukládá Unicode offsety. Array.from zachová jejich význam i pro znaky mimo BMP.
export function highlightedParts(text: string, quotes: Json[]) {
  const chars = Array.from(text);
  const valid = quotes.filter(
    (q) =>
      Number.isInteger(q.start) &&
      Number.isInteger(q.end) &&
      chars.slice(q.start, q.end).join("") === q.text,
  );
  const boundaries = [
    ...new Set([0, chars.length, ...valid.flatMap((q) => [q.start, q.end])]),
  ].sort((a, b) => a - b);
  return boundaries.slice(0, -1).map((start, i) => ({
    text: chars.slice(start, boundaries[i + 1]).join(""),
    quote: valid.find((q) => q.start <= start && q.end >= boundaries[i + 1]),
  }));
}

export function stableStringify(value: unknown): string {
  return JSON.stringify(value, (_key, item) =>
    item && typeof item === "object" && !Array.isArray(item)
      ? Object.fromEntries(
          Object.entries(item).sort(([a], [b]) => a.localeCompare(b)),
        )
      : item,
  );
}

export const eventLabels: Record<string, string> = {
  Activity: "Činnost", Birth: "Narození", Death: "Úmrtí", Production: "Výroba",
  Creation: "Tvorba", Move: "Přemístění", TransferOfCustody: "Předání do péče",
  Joining: "Vstup do skupiny", Leaving: "Odchod ze skupiny", Meeting: "Setkání",
  Marriage: "Sňatek", Employment: "Pracovní působení",
};
export function eventTitle(record: Json) {
  return record.type === "Acquisition" ? "Převod vlastnictví"
    : record.label || eventLabels[record.event_type] || record.event_type || record.local_id;
}
export function participantSummary(record: Json, entities: Json[]) {
  const labels: Record<string, string> = {
    person: "Osoba", mother: "Matka", father: "Otec", creator: "Tvůrce", product: "Výrobek",
    object: "Předmět", place: "Místo", participant: "Účastník", agent: "Jednající",
    origin: "Odkud", destination: "Kam", giver: "Předávající", recipient: "Příjemce",
    member: "Člen", group: "Skupina", spouse: "Manžel/manželka", witness: "Svědek",
    employee: "Zaměstnanec", employer: "Zaměstnavatel", occupation: "Povolání", work: "Dílo",
    subject: "Téma", material: "Materiál",
  };
  return (record.participants || []).map((p: Json) =>
    `${labels[p.role] || p.role}: ${entities.find((e: Json) => e.local_id === p.entity_id)?.label || p.entity_id}`
  ).join(" · ");
}
