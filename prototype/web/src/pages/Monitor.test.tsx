// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { Context, type AppContext } from "../context";
import type { Json } from "../api";
import { Monitor } from "./Monitor";

const component: Json = {
  id: "component-test",
  kind: "component",
  stage: "events",
  status: "complete",
  document_ids: [],
  created_at: "2026-11-20T00:00:00Z",
  tasks: [],
};
const output = {
  source: { id: "d1", source_file: "fiction.txt", synthetic: true },
  text: "Fiktivní příklad: Roku 1600 koupila Eva truhlu.",
  document: {
    id: "d1",
    entities: [
      {
        local_id: "p1",
        type: "Person",
        label: "Eva",
        status: "requires_review",
      },
      {
        local_id: "obj1",
        type: "PhysicalThing",
        label: "truhla",
        status: "requires_review",
      },
    ],
    events: [
      {
        local_id: "e1",
        type: "Acquisition",
        status: "requires_review",
        acquirer: "p1",
        transferred_object: "obj1",
        time: { original_text: "Roku 1600" },
      },
    ],
    candidates: [],
    evidence: [],
  },
};

function mount(run = component, artifactStatus = 200) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const path = String(input);
    if (path.endsWith("/artifact/output.json")) {
      return new Response(
        JSON.stringify(
          artifactStatus === 200 ? output : { detail: "Výstup není dostupný." },
        ),
        { status: artifactStatus },
      );
    }
    if (path === `/api/runs/${run.id}`)
      return new Response(JSON.stringify(run));
    if (path === `/api/runs/${run.id}/artifacts`) return new Response("[]");
    throw new Error(`Neočekávaný požadavek ${path}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  const context: AppContext = {
    documents: [],
    runs: [run],
    configs: [],
    health: {},
    runId: run.id,
    refresh: vi.fn(),
    notify: vi.fn(),
    navigate: vi.fn(),
    setRunId: vi.fn(),
    openStart: vi.fn(),
  };
  render(
    <Context.Provider value={context}>
      <Monitor />
    </Context.Provider>,
  );
  return fetchMock;
}

beforeEach(() => {
  vi.stubGlobal(
    "EventSource",
    class {
      addEventListener() {}
      close() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("dokončený test ukáže uložený výsledek i úplný JSON bez prázdné pipeline", async () => {
  mount();
  expect(await screen.findByText("Roku 1600")).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "Výsledek komponenty" }),
  ).toBeInTheDocument();
  expect(screen.queryByText(/0 z 0 dokumentů/)).not.toBeInTheDocument();
  expect(
    screen.queryByRole("heading", { name: "Kroky celé kolekce" }),
  ).not.toBeInTheDocument();
  expect(
    screen.getByRole("link", { name: "Stáhnout výstup JSON" }),
  ).toHaveAttribute("href", "/api/runs/component-test/artifact/output.json");
  fireEvent.click(screen.getByRole("button", { name: "JSON" }));
  expect(document.querySelector("pre")).toHaveTextContent('"source"');
  expect(document.querySelector("pre")).toHaveTextContent('"document"');
  expect(document.querySelector("pre")).toHaveTextContent('"e1"');
});

it("běžící test nepožaduje ještě neexistující výstup", async () => {
  const fetchMock = mount({ ...component, status: "running" });
  expect(
    await screen.findByRole("heading", { name: "Výsledek se připravuje" }),
  ).toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(1);
  expect(
    screen.queryByRole("link", { name: "Stáhnout výstup JSON" }),
  ).not.toBeInTheDocument();
});

it("částečný test ukáže zachované výsledky a počet vyřazených položek", async () => {
  mount({ ...component, status: "partial", summary: { discarded_records: 2 } });
  expect(await screen.findByText("Roku 1600")).toBeInTheDocument();
  expect(screen.getByText(/Vyřazeno vadných položek: 2/)).toBeInTheDocument();
  expect(
    screen.getByRole("link", { name: "Stáhnout výstup JSON" }),
  ).toBeInTheDocument();
  expect(
    screen.queryByText(/Některé dokumenty selhaly/),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByText(/Některé kroky kolekce nebyly dokončeny/),
  ).not.toBeInTheDocument();
});

it("chyba načtení výsledku nezůstane ve stavu načítání", async () => {
  mount(component, 404);
  expect(await screen.findByText("Výstup není dostupný.")).toBeInTheDocument();
  expect(
    screen.queryByText("Načítám uložený výsledek…"),
  ).not.toBeInTheDocument();
});

it("celá pipeline si zachová přehled dokumentů a kolekce", async () => {
  mount({ ...component, kind: "pipeline" });
  expect(
    await screen.findByRole("heading", { name: "Zpracování dokumentů" }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("heading", { name: "Kroky celé kolekce" }),
  ).toBeInTheDocument();
  expect(
    screen.queryByRole("heading", { name: "Výsledek komponenty" }),
  ).not.toBeInTheDocument();
});

it("odložené identity ukážou důvod bez tvrzení o selhání dokumentů nebo běhu modelu", async () => {
  const reason = "Překročen limit kontextu identit.";
  mount({
    ...component,
    kind: "pipeline",
    status: "partial",
    summary: { failed_documents: {} },
    tasks: [
      {
        task_id: "deferred-identity",
        scope: "collection",
        stage: "identity",
        status: "requires_review",
        reason,
      },
    ],
  });
  const identity = await screen.findByRole("button", {
    name: /^Propojení identit/,
  });
  expect(identity).toHaveTextContent(reason);
  expect(identity).toHaveTextContent("Model nebyl spuštěn");
  expect(identity).not.toHaveTextContent("Deterministický krok");
  expect(
    screen.queryByText(/Některé dokumenty selhaly/),
  ).not.toBeInTheDocument();
  expect(
    screen.getByText(/Některé kroky kolekce nebyly dokončeny/),
  ).toBeInTheDocument();
  fireEvent.click(identity);
  expect(
    await screen.findByRole("heading", { name: "Krok nebyl spuštěn" }),
  ).toBeInTheDocument();
  expect(screen.queryByText("Úloha ještě neskončila.")).not.toBeInTheDocument();
});

it("částečný běh se selhaným dokumentem zachová vysvětlení selhání dokumentů", async () => {
  mount({
    ...component,
    kind: "pipeline",
    status: "partial",
    summary: { failed_documents: { d1: "Nevalidní extrakce." } },
  });
  expect(
    await screen.findByText(/Některé dokumenty selhaly/),
  ).toBeInTheDocument();
});

it("selhaný krok vysvětlí, že validovaný výstup nevznikl", async () => {
  mount({
    ...component,
    stage: "identity",
    status: "failed",
    tasks: [
      {
        task_id: "failed-identity",
        scope: "collection",
        stage: "identity",
        status: "failed",
        error: "Návrh identity potřebuje důkazy z obou dokumentů.",
      },
    ],
  });
  fireEvent.click(
    await screen.findByRole("button", { name: /^Propojení identit/ }),
  );
  expect(
    await screen.findByRole("heading", { name: "Validovaný výstup nevznikl" }),
  ).toBeInTheDocument();
  expect(screen.queryByText("Úloha ještě neskončila.")).not.toBeInTheDocument();
});
