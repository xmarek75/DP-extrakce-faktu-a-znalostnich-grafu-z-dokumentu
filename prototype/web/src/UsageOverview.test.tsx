// @vitest-environment jsdom
import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { UsageOverview } from "./UsageOverview";

const usage = {
  total_tokens: 12345,
  prompt_tokens: 12000,
  completion_tokens: 345,
  tokens_complete: true,
  api_cost_complete: true,
  known_api_cost_usd: 0.125,
  api_request_count: 2,
  missing_cost_calls: 0,
  request_count: 3,
  runs_count: 2,
  unreadable_records: 0,
};
const credits = {
  status: "available",
  account_balance_usd: 8.5,
  key_remaining_usd: 2.5,
  key_limit_usd: 4,
  key_usage_usd: 1.5,
};

function mount(totals = usage, balance: Record<string, any> = credits) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const path = String(input);
    if (path === "/api/usage") return new Response(JSON.stringify(totals));
    if (path.startsWith("/api/providers/openrouter/credits"))
      return new Response(JSON.stringify(balance));
    throw new Error(`Neočekávaný požadavek ${path}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  render(<UsageOverview />);
  return fetchMock;
}
function card(label: string) {
  return within(screen.getByText(label).closest(".stat-card") as HTMLElement);
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("zobrazí tokeny, cenu projektu a pouze limit klíče i při dostupném kreditu účtu", async () => {
  mount();
  expect(await screen.findByText("12 345")).toBeInTheDocument();
  expect(
    card("Spotřebované tokeny").getByText("Vstup 12 000 · výstup 345"),
  ).toBeInTheDocument();
  expect(
    card("API výdaje projektu").getByText("0,125 USD"),
  ).toBeInTheDocument();
  expect(
    card("Zbývá z limitu API klíče").getByText("2,50 USD"),
  ).toBeInTheDocument();
  expect(
    card("Zbývá z limitu API klíče").getByText("Nastavený limit: 4,00 USD."),
  ).toBeInTheDocument();
});

it("limit klíče nenazve kreditem účtu a zachová nulový zůstatek", async () => {
  mount(usage, { ...credits, account_balance_usd: null, key_remaining_usd: 0 });
  await screen.findByText("Zbývá z limitu API klíče");
  expect(
    card("Zbývá z limitu API klíče").getByText("0,00 USD"),
  ).toBeInTheDocument();
  expect(screen.queryByText("Zbývající kredit účtu")).not.toBeInTheDocument();
  expect(screen.queryByText("8,50 USD")).not.toBeInTheDocument();
});

it("chybějící měření označí a neukáže neznámou cenu ani kredit jako nulu", async () => {
  mount(
    {
      ...usage,
      tokens_complete: false,
      api_cost_complete: false,
      known_api_cost_usd: 0,
      missing_cost_calls: 2,
    },
    { status: "unavailable", message: "Kredit se nepodařilo načíst." },
  );
  expect(await screen.findByText("≥ 12 345")).toBeInTheDocument();
  expect(card("API výdaje projektu").getByText("Neznámé")).toBeInTheDocument();
  expect(card("Zbývá z limitu API klíče").getByText("—")).toBeInTheDocument();
  expect(screen.getByText("Kredit se nepodařilo načíst.")).toBeInTheDocument();
});

it("částečná cena ukazuje doložené minimum a klíč bez limitu nevymyslí zůstatek", async () => {
  mount(
    { ...usage, api_cost_complete: false, missing_cost_calls: 1 },
    { ...credits, account_balance_usd: null, key_remaining_usd: null },
  );
  expect(await screen.findByText("≥ 0,125 USD")).toBeInTheDocument();
  expect(card("Zbývá z limitu API klíče").getByText("—")).toBeInTheDocument();
});

it("ruční obnovení načte novou spotřebu a obejde cache kreditu", async () => {
  const fetchMock = mount();
  await screen.findByText("2,50 USD");
  fireEvent.click(
    screen.getByRole("button", { name: "Obnovit spotřebu a limit" }),
  );
  await vi.waitFor(() => {
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/providers/openrouter/credits?refresh=true",
      expect.anything(),
    );
    expect(
      fetchMock.mock.calls.filter(([path]) => path === "/api/usage"),
    ).toHaveLength(2);
  });
});

it("při neznámém limitu nepoužije dostupný kredit účtu", async () => {
  mount(usage, {
    ...credits,
    key_remaining_usd: null,
    key_limit_usd: undefined,
  });
  await screen.findByText("Zbývající část limitu není dostupná.");
  expect(card("Zbývá z limitu API klíče").getByText("—")).toBeInTheDocument();
  expect(screen.queryByText("8,50 USD")).not.toBeInTheDocument();
});

it("klíč bez nastaveného limitu označí jako neomezený", async () => {
  mount(usage, { ...credits, key_remaining_usd: null, key_limit_usd: null });
  expect(await screen.findByText("Bez limitu")).toBeInTheDocument();
  expect(screen.queryByText("8,50 USD")).not.toBeInTheDocument();
});
