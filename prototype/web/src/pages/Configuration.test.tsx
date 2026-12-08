// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { Context, type AppContext } from "../context";
import { roles, entityTypes, type Json } from "../api";
import { Configuration } from "./Configuration";

const defaults: Json = {
  base_url: "http://127.0.0.1:11434",
  max_document_chars: 8000,
  max_identity_context_chars: 18000,
  max_concurrent_documents: 2,
  max_concurrent_llm_requests: 1,
  max_attempts: 2,
  timeout_seconds: 300,
  retry_base_delay_seconds: 1.0,
  retry_max_delay_seconds: 30.0,
  acceptance: "confidence_threshold",
  confidence_threshold_percent: 90,
  identity_confidence_threshold_percent: null,
  continue_on_document_error: true,
  model_limits: {},
  provider_limits: {},
  custom_registry: [{ name: "APPROVED_TEST_RELATION", status: "approved" }],
  models: Object.fromEntries(
    roles.map((role) => [
      role,
      {
        model: "local-test:3b",
        prompt_name: `Prompt ${role}`,
        prompt_text: `Instrukce ${role}`,
        additional_instructions: "",
        entity_types: ["Person", "PhysicalThing", "Place"],
        temperature: 0,
        seed: 42,
        num_ctx: 16384,
        num_predict: 4096,
        think: null,
      },
    ]),
  ),
};

function mount(promptHistory: Json[] = []) {
  const saved: Json[] = [];
  const fetchMock = vi.fn(
    async (input: RequestInfo | URL, options?: RequestInit) => {
      const path = String(input);
      if (path === "/api/config/default")
        return new Response(JSON.stringify(defaults));
      if (path === "/api/prompts")
        return new Response(JSON.stringify(promptHistory));
      if (path === "/api/components")
        return new Response(
          JSON.stringify({
            registry: {
              registry_version: "1.1.0",
              crm_version: "7.1.3",
              nodes: [],
              relationships: [],
            },
          }),
        );
      if (path === "/api/configs" && options?.method === "POST") {
        const body = JSON.parse(String(options.body));
        saved.push(body);
        return new Response(JSON.stringify({ id: "saved-config", ...body }));
      }
      throw new Error(`Neočekávaný požadavek: ${path}`);
    },
  );
  vi.stubGlobal("fetch", fetchMock);
  const context: AppContext = {
    documents: [],
    runs: [],
    configs: [],
    health: {
      ollama: {
        status: "available",
        models: [
          { name: "another-local:7b" },
          { name: "remote-cloud", remote_host: "remote" },
        ],
      },
    },
    refresh: vi.fn(),
    notify: vi.fn(),
    navigate: vi.fn(),
    runId: "",
    setRunId: vi.fn(),
    openStart: vi.fn(),
  };
  render(
    <Context.Provider value={context}>
      <Configuration />
    </Context.Provider>,
  );
  return { saved, context };
}

async function openStep(title: string) {
  fireEvent.click(
    await screen.findByRole("button", { name: `Nastavit krok: ${title}` }),
  );
  return screen.getByRole("region", { name: `Nastavení kroku · ${title}` });
}

beforeEach(() => {
  window.history.replaceState(null, "", "#settings");
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("paralelní profil nahradí starý sériový limit a zachová modely", async () => {
  const { saved } = mount();
  fireEvent.click(
    await screen.findByRole("button", { name: "Plánování a limity" }),
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Paralelní OpenRouter (8)" }),
  );
  expect(screen.getByLabelText("Souběžně zpracovávané dokumenty")).toHaveValue(
    8,
  );
  expect(screen.getByLabelText("Současné LLM požadavky")).toHaveValue(8);
  fireEvent.click(screen.getByRole("button", { name: "Uložit novou verzi" }));
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0].config.provider_limits).toEqual({ ollama: 1, openrouter: 8 });
  expect(saved[0].config.model_limits).toEqual({});
  expect(saved[0].config.models.entities.model).toBe("local-test:3b");
});

it("nabízí 20 typů i Other a uloží jejich výběr v konfiguraci", async () => {
  const { saved } = mount();
  const detail = await openStep("Extrakce entit");
  const fieldset = within(detail).getByRole("group", {
    name: "Aktivně hledané typy entit",
  });
  expect(entityTypes).toHaveLength(20);
  expect(within(fieldset).getAllByRole("checkbox")).toHaveLength(21);
  const organization = within(fieldset).getByRole("checkbox", {
    name: "Organizace",
  });
  expect(organization).not.toBeChecked();
  fireEvent.click(organization);
  const other = within(fieldset).getByRole("checkbox", {
    name: "Jiné / vlastní typ (Other)",
  });
  expect(other).not.toBeChecked();
  fireEvent.click(other);
  fireEvent.click(screen.getByRole("button", { name: "Uložit novou verzi" }));
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0].config.models.entities.entity_types).toEqual([
    "Person",
    "PhysicalThing",
    "Place",
    "Organization",
    "Other",
  ]);
});

it("zobrazí celou pipeline a zachová změny několika kroků v jednom uloženém snapshotu", async () => {
  const { saved } = mount();
  expect(
    await screen.findAllByRole("button", { name: /^Nastavit krok:/ }),
  ).toHaveLength(10);
  expect(
    screen.queryByRole("combobox", { name: /^Model\b/ }),
  ).not.toBeInTheDocument();
  let detail = await openStep("Načtení textu");
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(
    screen.queryByRole("button", { name: "Přehled pipeline" }),
  ).not.toBeInTheDocument();
  expect(window.location.hash).toBe("#settings?step=document%3Aingestion");
  expect(
    within(detail).getByRole("button", { name: "Předchozí krok" }),
  ).toBeDisabled();
  fireEvent.change(
    within(detail).getByLabelText(/^Limit délky dokumentu \(znaky\)/),
    { target: { value: "12000" } },
  );
  fireEvent.click(within(detail).getByRole("button", { name: "Další krok" }));
  detail = screen.getByRole("region");
  fireEvent.change(within(detail).getByRole("combobox", { name: /^Model\b/ }), {
    target: { value: "another-local:7b" },
  });
  fireEvent.change(
    within(detail).getByLabelText("Dodatečné uživatelské instrukce"),
    { target: { value: "Zachovej historické varianty jmen." } },
  );
  fireEvent.change(within(detail).getByLabelText("Temperature"), {
    target: { value: "0.4" },
  });
  fireEvent.click(
    within(detail).getByRole("button", { name: "Pokročilý editor promptu" }),
  );
  fireEvent.change(within(detail).getByLabelText("Instrukce komponenty"), {
    target: { value: "Upravený úkol pro entity" },
  });
  fireEvent.click(within(detail).getByRole("button", { name: "Další krok" }));
  detail = screen.getByRole("region");
  expect(
    within(detail).getByLabelText("Dodatečné uživatelské instrukce"),
  ).toHaveValue("");
  fireEvent.change(
    within(detail).getByLabelText("Dodatečné uživatelské instrukce"),
    { target: { value: "Zachovej nejistotu datace." } },
  );
  fireEvent.click(
    within(detail).getByRole("button", { name: "Předchozí krok" }),
  );
  detail = screen.getByRole("region");
  expect(
    within(detail).getByLabelText("Dodatečné uživatelské instrukce"),
  ).toHaveValue("Zachovej historické varianty jmen.");
  expect(within(detail).getByLabelText("Temperature")).toHaveValue(0.4);
  fireEvent.click(
    within(detail).getByRole("button", { name: "Uložit novou verzi" }),
  );
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0].config).toMatchObject({
    max_document_chars: 12000,
    custom_registry: defaults.custom_registry,
    models: {
      entities: {
        model: "another-local:7b",
        temperature: 0.4,
        prompt_text: "Upravený úkol pro entity",
      },
      events: { additional_instructions: "Zachovej nejistotu datace." },
    },
  });
  fireEvent.click(
    within(detail).getByRole("button", { name: "Zpět na pipeline" }),
  );
  expect(
    await screen.findByRole("link", { name: "Export pro CLI" }),
  ).toHaveAttribute("href", "/api/configs/saved-config/toml");
  expect(screen.getByText("another-local:7b")).toBeInTheDocument();
});

it("přímá adresa otevře stránku kroku a navigace historií zachová rozepsanou konfiguraci", async () => {
  window.history.replaceState(null, "", "#settings?step=collection%3Aidentity");
  mount();
  const detail = await screen.findByRole("region", {
    name: "Nastavení kroku · Propojení identit",
  });
  expect(
    within(detail).getByRole("heading", {
      level: 1,
      name: "Propojení identit",
    }),
  ).toBeInTheDocument();
  fireEvent.change(within(detail).getByLabelText(/^Limit kontextu identit/), {
    target: { value: "24000" },
  });
  window.history.replaceState(null, "", "#settings");
  fireEvent.popState(window);
  expect(
    screen.queryByRole("region", { name: /^Nastavení kroku/ }),
  ).not.toBeInTheDocument();
  expect(
    screen.getAllByRole("button", { name: /^Nastavit krok:/ }),
  ).toHaveLength(10);
  const reopened = await openStep("Propojení identit");
  expect(
    within(reopened).getByLabelText(/^Limit kontextu identit/),
  ).toHaveValue(24000);
});

it("nastavuje přijetí u revize a identit, ruční politika vypne automatické identity", async () => {
  const { saved } = mount();
  let detail = await openStep("Kontrola tvrzení");
  fireEvent.change(
    within(detail).getByLabelText(/^Práh pro entity, události a vztahy \(%\)/),
    { target: { value: "93" } },
  );
  fireEvent.click(
    within(detail).getByRole("button", { name: "Zpět na pipeline" }),
  );
  expect(screen.getByText("Přijetí od 93 %")).toBeInTheDocument();
  detail = await openStep("Propojení identit");
  fireEvent.click(
    within(detail).getByLabelText(
      "Automaticky přijímat doložené totožnosti podle samostatného prahu",
    ),
  );
  fireEvent.change(
    within(detail).getByLabelText(/^Práh pro propojení identit \(%\)/),
    { target: { value: "97" } },
  );
  fireEvent.change(
    within(detail).getByLabelText(/^Limit kontextu identit \(znaky\)/),
    { target: { value: "20000" } },
  );
  fireEvent.click(
    within(detail).getByRole("button", { name: "Zpět na pipeline" }),
  );
  detail = await openStep("Kontrola tvrzení");
  fireEvent.change(within(detail).getByLabelText("Politika přijetí"), {
    target: { value: "manual" },
  });
  fireEvent.click(
    within(detail).getByRole("button", { name: "Zpět na pipeline" }),
  );
  expect(screen.getByText("Totožnosti čekají na člověka")).toBeInTheDocument();
  detail = await openStep("Propojení identit");
  expect(
    within(detail).getByLabelText(/^Práh pro propojení identit \(%\)/),
  ).toBeDisabled();
  expect(
    within(detail).getByLabelText(
      "Automaticky přijímat doložené totožnosti podle samostatného prahu",
    ),
  ).toBeDisabled();
  fireEvent.click(
    within(detail).getByRole("button", { name: "Uložit novou verzi" }),
  );
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0].config).toMatchObject({
    acceptance: "manual",
    confidence_threshold_percent: 93,
    identity_confidence_threshold_percent: 97,
    max_identity_context_chars: 20000,
  });
});

it("deterministické detaily rozliší obě validace a ukážou skutečné podmínky importu", async () => {
  mount();
  let detail = await openStep("Validace dokumentu");
  expect(
    within(detail).getByText("Validovaný dokument s ověřenými citacemi"),
  ).toBeInTheDocument();
  expect(
    within(detail).queryByRole("combobox", { name: /^Model\b/ }),
  ).not.toBeInTheDocument();
  fireEvent.click(
    within(detail).getByRole("button", { name: "Zpět na pipeline" }),
  );
  detail = await openStep("Validace kolekce");
  expect(
    within(detail).getByText("Validovaný dataset a jeho kontrolní otisk"),
  ).toBeInTheDocument();
  fireEvent.click(within(detail).getByRole("button", { name: "Další krok" }));
  expect(
    await screen.findByText(/Standardní registr · verze 1.1.0/),
  ).toBeInTheDocument();
  expect(
    screen.getByText(/Vlastní schválené typy v této konfiguraci \(1\)/),
  ).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Zpět na pipeline" }));
  detail = await openStep("Import do Neo4j");
  expect(
    within(detail).getByRole("button", { name: "Další krok" }),
  ).toBeDisabled();
  expect(
    within(detail).getByText(/Import zapneš volbou při spuštění pipeline/),
  ).toBeInTheDocument();
});

it("změny společných limitů zruší export staré verze a nevalidní JSON se neuloží", async () => {
  const { saved, context } = mount();
  await screen.findByRole("button", { name: "Přehled pipeline" });
  fireEvent.click(screen.getByRole("button", { name: "Uložit novou verzi" }));
  await screen.findByRole("link", { name: "Export pro CLI" });
  fireEvent.click(screen.getByRole("button", { name: "Plánování a limity" }));
  fireEvent.change(screen.getByLabelText(/^Limity podle modelu \(JSON\)/), {
    target: { value: "{broken" },
  });
  expect(
    screen.queryByRole("link", { name: "Export pro CLI" }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Uložit novou verzi" }));
  await waitFor(() =>
    expect(context.notify).toHaveBeenLastCalledWith(expect.any(String), true),
  );
  expect(saved).toHaveLength(1);
  fireEvent.change(screen.getByLabelText(/^Limity podle modelu \(JSON\)/), {
    target: { value: '{"another-local:7b":2}' },
  });
  fireEvent.click(screen.getByRole("button", { name: "Uložit novou verzi" }));
  await waitFor(() => expect(saved).toHaveLength(2));
  expect(saved[1].config.model_limits).toEqual({ "another-local:7b": 2 });
});

it("načtení verze promptu otevře příslušný krok a zachová model i ostatní nastavení", async () => {
  const { saved } = mount([
    {
      prompt_id: "old-prompt",
      component: "events",
      prompt_name: "Převody",
      prompt_text: "Starší instrukce událostí",
      additional_instructions: "Zachovej citace.",
      entity_types: ["Person"],
      prompt_version: "test",
      created_at: "2026-01-01",
    },
  ]);
  fireEvent.click(await screen.findByRole("button", { name: "Verze promptů" }));
  fireEvent.click(screen.getByText("Převody"));
  fireEvent.click(
    screen.getByRole("button", {
      name: "Použít tuto verzi pro nový experiment",
    }),
  );
  const detail = screen.getByRole("region", {
    name: "Nastavení kroku · Vztahy a události",
  });
  expect(
    within(detail).getByRole("combobox", { name: /^Model\b/ }),
  ).toHaveValue("local-test:3b");
  expect(within(detail).getByLabelText("Název promptu")).toHaveValue("Převody");
  fireEvent.click(
    within(detail).getByRole("button", { name: "Uložit novou verzi" }),
  );
  await waitFor(() => expect(saved).toHaveLength(1));
  expect(saved[0].config.models.events.prompt_text).toBe(
    "Starší instrukce událostí",
  );
  expect(saved[0].config.models.entities).toEqual(defaults.models.entities);
});
