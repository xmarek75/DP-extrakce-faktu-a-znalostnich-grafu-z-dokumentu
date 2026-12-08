// @vitest-environment jsdom
import React, { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { ModelPicker } from "./ModelPicker";
import { type Json } from "./api";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const models = [
  {
    id: "vendor/text",
    display_name: "Text Model",
    compatible: true,
    context_length: 32000,
    pricing: { prompt: "0.000001", completion: "0.000003" },
    compatibility_note: "JSON Schema podporováno v katalogu.",
  },
  { id: "vendor/image", display_name: "Image Model", compatible: false },
];
function Wrapper({
  initial = { provider: "ollama", model: "local-test:3b" },
}: {
  initial?: Json;
}) {
  const [settings, setSettings] = useState(initial);
  return (
    <>
      <ModelPicker
        settings={settings}
        health={{
          ollama: {
            status: "available",
            models: [
              { name: "local-test:3b" },
              { name: "remote-cloud", remote_host: "remote" },
            ],
          },
        }}
        onChange={(patch) => setSettings({ ...settings, ...patch })}
      />
      <output data-testid="settings">{JSON.stringify(settings)}</output>
    </>
  );
}
it("volí poskytovatele výslovně a načítá katalog s cenami, kontextem a podporou schématu", async () => {
  const fetcher = vi.fn(
    async () =>
      new Response(
        JSON.stringify({
          provider: "openrouter",
          models,
          key_configured: false,
        }),
      ),
  );
  vi.stubGlobal("fetch", fetcher);
  render(<Wrapper />);
  expect(fetcher).not.toHaveBeenCalled();
  expect(
    screen.queryByRole("option", { name: /remote-cloud/ }),
  ).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Poskytovatel"), {
    target: { value: "openrouter" },
  });
  expect(screen.getByLabelText("Model")).toHaveValue("");
  await screen.findByRole("option", { name: /Text Model/ });
  expect(fetcher).toHaveBeenCalledWith(
    "/api/providers/openrouter/models",
    expect.anything(),
  );
  expect(screen.getByText(/odešle text dokumentu/)).toBeInTheDocument();
  expect(screen.getByRole("option", { name: /Image Model/ })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Model"), {
    target: { value: "vendor/text" },
  });
  expect(screen.getByText(/32.000 tokenů/)).toBeInTheDocument();
  expect(screen.getByText(/vstup 1 USD/)).toHaveTextContent("výstup 3 USD");
  fireEvent.change(screen.getByLabelText("Vyhledávání modelů"), {
    target: { value: "vendor/image" },
  });
  expect(screen.getByRole("option", { name: /Image Model/ })).toBeDisabled();
  expect(screen.getByLabelText("Model")).toHaveValue("vendor/text");
  fireEvent.change(screen.getByLabelText("Poskytovatel"), {
    target: { value: "ollama" },
  });
  expect(screen.getByLabelText("Model")).toHaveValue("local-test:3b");
});

it("výpadek katalogu ani jeho obnova nepřepíše uložený model", async () => {
  const fetcher = vi.fn(
    async () =>
      new Response(JSON.stringify({ detail: "Katalog je nedostupný." }), {
        status: 503,
      }),
  );
  vi.stubGlobal("fetch", fetcher);
  render(
    <Wrapper
      initial={{ provider: "openrouter", model: "vendor/saved-model" }}
    />,
  );
  await screen.findByText("Katalog je nedostupný.");
  expect(screen.getByLabelText("Model")).toHaveValue("vendor/saved-model");
  fireEvent.click(
    screen.getByRole("button", { name: "Obnovit seznam modelů" }),
  );
  await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
  expect(screen.getByTestId("settings")).toHaveTextContent(
    '"model":"vendor/saved-model"',
  );
  expect(fetcher).toHaveBeenLastCalledWith(
    "/api/providers/openrouter/models?refresh=true",
    expect.anything(),
  );
});
