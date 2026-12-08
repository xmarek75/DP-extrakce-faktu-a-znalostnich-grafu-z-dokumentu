// @vitest-environment jsdom
import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom/vitest";
import { highlightedParts } from "./api";
import { Badge, Confidence, JsonView, Modal, Output, Reader, Result } from "./ui";

afterEach(cleanup);
it("zobrazí hodnotu, navržený název typu Other a stav revize", () => {
  render(<Result value={{ entities: [{
    local_id: "other1", type: "Other", label: "kolem poledne",
    proposed_type: "TimeExpression", type_definition: "Původní časový výraz.",
    status: "requires_review", evidence_ids: ["ev1"],
  }], events: [] }} />);
  expect(screen.getByText("kolem poledne")).toBeInTheDocument();
  expect(screen.getByText("Jiné · TimeExpression")).toBeInTheDocument();
  expect(screen.getByText("Původní časový výraz.")).toBeInTheDocument();
  expect(screen.getByText("Ke kontrole")).toBeInTheDocument();
});
it("zobrazí skutečný odhad včetně nuly; chybějící skóre nenahrazuje procentem", () => {
  const { rerender } = render(<Confidence value={87} />);
  expect(screen.getByText("Odhad modelu: 87 %")).toHaveAttribute(
    "title",
    expect.stringContaining("Nekalibrovaný"),
  );
  rerender(<Confidence value={0} />);
  expect(screen.getByText("Odhad modelu: 0 %")).toBeInTheDocument();
  rerender(<Confidence />);
  expect(screen.getByText("Jistota modelu neuvedena")).toBeInTheDocument();
  expect(document.body).not.toHaveTextContent("100 %");
});
describe("Důkazy a bezpečné vykreslení", () => {
  it("použije Unicode offsety včetně znaků mimo BMP", () => {
    const text = "📜 Český text";
    const result = highlightedParts(text, [
      { text: "Český", start: 2, end: 7 },
    ]);
    expect(result.find((p) => p.quote)?.text).toBe("Český");
    expect(result.map((p) => p.text).join("")).toBe(text);
  });
  it("nezvýrazní chybnou citaci nebo neověřenou pozici", () => {
    expect(
      highlightedParts("Původní text", [
        { text: "jiný", start: 0, end: 5 },
      ]).some((p) => p.quote),
    ).toBe(false);
  });
  it("zobrazí HTML jako text", () => {
    render(
      <Reader
        doc={{ id: "d1", text: "<script>alert(1)</script>", synthetic: true }}
        onClose={() => {}}
      />,
    );
    expect(screen.getByText("<script>alert(1)</script>")).toBeInTheDocument();
    expect(document.querySelector("script")).toBeNull();
    expect(screen.getByText("Fiktivní testovací dokument")).toBeInTheDocument();
  });
  it("JSON prohlížeč nepoužívá HTML vstupu", () => {
    render(<JsonView value={{ quote: "<img src=x onerror=alert(1)>" }} />);
    expect(document.querySelector("img")).toBeNull();
  });
});
describe("Ovládání a čitelné výsledky", () => {
  it("rozlišuje čekání, běh a chybu", () => {
    const { rerender } = render(<Badge status="running" />);
    expect(screen.getByText("Probíhá")).toBeInTheDocument();
    rerender(<Badge status="failed" />);
    expect(screen.getByText("Chyba")).toBeInTheDocument();
  });
  it("zobrazí entity ve výchozím přehledu a umožní přepnout JSON", () => {
    render(
      <Output
        value={{
          entities: [
            {
              local_id: "p1",
              label: "Matěj Kovář",
              type: "Person",
              status: "requires_review",
            },
          ],
        }}
      />,
    );
    expect(screen.getByText("Matěj Kovář")).toBeInTheDocument();
    fireEvent.click(screen.getByText("JSON"));
    expect(document.querySelector("pre")).toHaveTextContent("p1");
  });
  it("dialog reaguje na Escape", () => {
    let closed = false;
    render(
      <Modal
        title="Test"
        onClose={() => {
          closed = true;
        }}
      >
        Obsah
      </Modal>,
    );
    fireEvent.keyDown(document, { key: "Escape" });
    expect(closed).toBe(true);
  });
});

it("porovnání experimentů zachová rozdíly ve vnořené dataci", async () => {
  const { stableStringify } = await import("./api");
  expect(
    stableStringify({ id: "e1", time: { year: 1521, approximate: false } }),
  ).not.toBe(
    stableStringify({ id: "e1", time: { year: 1524, approximate: false } }),
  );
  expect(stableStringify({ b: 2, a: { z: 1, x: 2 } })).toBe(
    stableStringify({ a: { x: 2, z: 1 }, b: 2 }),
  );
});

it("graf vysvětlí vynechané události a nabídne jejich revizi", async () => {
  const { GraphReviewNotice } = await import("./ui");
  let opened = false;
  render(
    <GraphReviewNotice
      summary={{
        events_total: 3,
        events_accepted: 1,
        events_requiring_review: 2,
        events_rejected: 0,
        pending_identity_links: 1,
        other_candidates: 0,
      }}
      onReview={() => {
        opened = true;
      }}
    />,
  );
  expect(
    screen.getByText(/Události přijaté v experimentu: 1 z 3/),
  ).toBeInTheDocument();
  expect(
    screen.getByText(/Tyto zmínky se zatím zobrazují samostatně/),
  ).toBeInTheDocument();
  fireEvent.click(
    screen.getByRole("button", { name: "Otevřít revize návrhů" }),
  );
  expect(opened).toBe(true);
});

it("zobrazí město i doložené umístění objektu v přehledném výstupu", () => {
  render(
    <Output
      value={{
        entities: [
          {
            local_id: "obj1",
            type: "PhysicalThing",
            label: "dům U Modré hvězdy",
          },
          { local_id: "place1", type: "Place", label: "Brno" },
        ],
        relations: [
          {
            local_id: "loc1",
            relation_type: "HAS_FORMER_OR_CURRENT_LOCATION",
            source_entity: "obj1",
            target_entity: "place1",
            status: "requires_review",
          },
        ],
      }}
    />,
  );
  expect(screen.getByText("Místo")).toBeInTheDocument();
  expect(screen.getByText("Doložená poloha")).toBeInTheDocument();
  expect(screen.getByText("dům U Modré hvězdy → Brno")).toBeInTheDocument();
});

it("zobrazí obecnou událost s rolemi a návrh neznámého vztahu", () => {
  render(<Result value={{
    entities: [{ local_id: "p1", type: "Person", label: "Anna" },
               { local_id: "g1", type: "Organization", label: "Spolek zahradníků" }],
    events: [{ local_id: "evt1", type: "Event", event_type: "Joining", label: "Vstup do spolku",
      status: "requires_review", participants: [{ entity_id: "p1", role: "member" }, { entity_id: "g1", role: "group" }],
      time: { original_text: "Roku 1862" } }],
    relations: [{ local_id: "rel1", relation_type: "MENTORS", source_entity: "p1", target_entity: "g1",
      status: "requires_review", proposed_definition: "Výslovně popsané mentorství.",
      time: { original_text: "následujícího roku" } }],
  }} />);
  expect(screen.getByText("Vstup do spolku")).toBeInTheDocument();
  expect(screen.getByText("Člen: Anna · Skupina: Spolek zahradníků")).toBeInTheDocument();
  expect(screen.getByText("Roku 1862")).toBeInTheDocument();
  expect(screen.getByText("následujícího roku")).toBeInTheDocument();
  expect(screen.getByText("Návrh typu: Výslovně popsané mentorství.")).toBeInTheDocument();
  expect(screen.queryByText("Převod vlastnictví")).not.toBeInTheDocument();
});

it("ukáže nesouhlas v kontrole vztahu i při vysokém skóre modelu", () => {
  render(<Result value={{ entities: [], events: [], relations: [{
    local_id: "rel1", decision: "requires_review", reason: "Směr příbuzenství je prohozený.",
    relation_supported: false, time_supported: true, modality_preserved: true, confidence_percent: 100,
  }] }} />);
  expect(screen.getByText("Význam a směr: nesouhlasí")).toBeInTheDocument();
  expect(screen.getByText("Datace: odpovídá")).toBeInTheDocument();
  expect(screen.getByText("Modalita: odpovídá")).toBeInTheDocument();
  expect(screen.getByText("Směr příbuzenství je prohozený.")).toBeInTheDocument();
});
