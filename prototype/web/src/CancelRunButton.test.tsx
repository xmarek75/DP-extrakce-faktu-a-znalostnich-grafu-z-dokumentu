// @vitest-environment jsdom
import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { CancelRunButton } from "./CancelRunButton";
import { Context, type AppContext } from "./context";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
function setup(status = "running") {
  const onUpdate = vi.fn();
  const context: AppContext = {
    documents: [],
    runs: [],
    configs: [],
    health: {},
    runId: "run-stop",
    refresh: vi.fn(),
    notify: vi.fn(),
    navigate: vi.fn(),
    setRunId: vi.fn(),
    openStart: vi.fn(),
  };
  const view = (next: string) => (
    <Context.Provider value={context}>
      <CancelRunButton
        run={{ id: "run-stop", kind: "pipeline", status: next }}
        onUpdate={onUpdate}
      />
    </Context.Provider>
  );
  const result = render(view(status));
  return {
    context,
    onUpdate,
    rerender: (next: string) => result.rerender(view(next)),
  };
}

it("pošle stop, zabrání opakovanému kliknutí a ukáže zastavování až do ukončení", async () => {
  let resolve!: (value: Response) => void;
  const fetchMock = vi.fn(
    (_input: RequestInfo | URL, _options?: RequestInit) =>
      new Promise<Response>((done) => {
        resolve = done;
      }),
  );
  vi.stubGlobal("fetch", fetchMock);
  const { onUpdate, context, rerender } = setup();
  fireEvent.click(screen.getByRole("button", { name: "Zastavit běh" }));
  expect(screen.getByRole("button", { name: "Zastavuji…" })).toBeDisabled();
  resolve(
    new Response(JSON.stringify({ id: "run-stop", status: "cancelling" })),
  );
  await waitFor(() =>
    expect(onUpdate).toHaveBeenCalledWith({
      id: "run-stop",
      status: "cancelling",
    }),
  );
  expect(fetchMock.mock.calls[0][0]).toBe("/api/runs/run-stop/cancel");
  expect(context.refresh).toHaveBeenCalled();
  rerender("cancelling");
  expect(screen.getByRole("button", { name: "Zastavuji…" })).toBeDisabled();
  rerender("cancelled");
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});

it("při chybě API umožní požadavek zopakovat", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(JSON.stringify({ detail: "Server není dostupný." }), {
          status: 503,
        }),
    ),
  );
  const { context, onUpdate } = setup("queued");
  fireEvent.click(screen.getByRole("button", { name: "Zastavit běh" }));
  await waitFor(() =>
    expect(context.notify).toHaveBeenCalledWith("Server není dostupný.", true),
  );
  expect(screen.getByRole("button", { name: "Zastavit běh" })).toBeEnabled();
  expect(onUpdate).not.toHaveBeenCalled();
});
