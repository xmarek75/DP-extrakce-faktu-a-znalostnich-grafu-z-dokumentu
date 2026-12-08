// @vitest-environment jsdom
import React from "react";
import { afterEach, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { StageHelp } from "./StageHelp";

afterEach(cleanup);

it("nápověda se zobrazí na hover a Escape ji zavře bez aktivace kroku", () => {
  let activated = false;
  render(
    <div
      onClick={() => {
        activated = true;
      }}
    >
      <StageHelp stage="entities" />
    </div>,
  );
  const trigger = screen.getByRole("button", {
    name: "Nápověda ke kroku: Extrakce entit",
  });
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  fireEvent.mouseEnter(trigger);
  const tooltip = screen.getByRole("tooltip");
  expect(trigger).toHaveAttribute("aria-describedby", tooltip.id);
  expect(tooltip).toHaveTextContent("doslovné důkazy");
  fireEvent.click(trigger);
  expect(activated).toBe(false);
  fireEvent.keyDown(trigger, { key: "Escape" });
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
});

it("funguje z klávesnice i vedle nespustitelného kroku a vysvětlí rozsah validace", () => {
  const { rerender } = render(
    <div>
      <button disabled>Validace</button>
      <StageHelp stage="validation" scope="collection" />
    </div>,
  );
  fireEvent.focus(
    screen.getByRole("button", { name: "Nápověda ke kroku: Validace" }),
  );
  expect(screen.getByRole("tooltip")).toHaveTextContent("celý dataset");
  fireEvent.blur(
    screen.getByRole("button", { name: "Nápověda ke kroku: Validace" }),
  );
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
  rerender(<StageHelp stage="validation" />);
  fireEvent.focus(
    screen.getByRole("button", { name: "Nápověda ke kroku: Validace" }),
  );
  expect(screen.getByRole("tooltip")).toHaveTextContent("strukturu dokumentu");
});
