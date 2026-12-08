import { test, expect } from "@playwright/test";

test("přehled, dokumenty, konfigurace a mobilní navigace", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Od dokumentů k souvislostem." }),
  ).toBeVisible();
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Dokumenty", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Dokumenty", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Vložit text" }).click();
  await page.getByLabel("Název souboru").fill("browser-test.txt");
  await page
    .getByLabel("Původní text")
    .fill("FIKTIVNÍ TESTOVACÍ DOKUMENT\nRoku 1600 prodal Adam truhlu Evě.");
  await page.getByLabel("Fiktivní / syntetický testovací dokument").check();
  await page
    .getByRole("button", { name: "Uložit dokument", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: /browser-test.txt/ }).first(),
  ).toBeVisible();
  await page
    .getByRole("button", { name: /browser-test.txt/ })
    .first()
    .click();
  await expect(page.getByRole("dialog")).toContainText(
    "Roku 1600 prodal Adam truhlu Evě.",
  );
  await page.keyboard.press("Escape");
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Konfigurace pipeline" })
    .click();
  await page
    .getByRole("button", { name: "Nastavit krok: Extrakce entit", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Extrakce entit", exact: true }),
  ).toBeVisible();
  await page
    .getByLabel("Dodatečné uživatelské instrukce")
    .fill("Zachovej historické označení osob.");
  await page
    .getByRole("button", { name: "Pokročilý editor promptu", exact: true })
    .click();
  await expect(page.getByLabel("Instrukce komponenty")).toBeVisible();
  await page
    .getByRole("region", { name: "Nastavení kroku · Extrakce entit" })
    .getByRole("button", { name: "Uložit novou verzi" })
    .click();
  await page.getByRole("button", { name: "Zpět na pipeline" }).click();
  await expect(
    page.getByRole("link", { name: "Export pro CLI" }),
  ).toBeVisible();
  await page.screenshot({
    path: "/tmp/kg-explorer-configuration.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Otevřít navigaci" }).click();
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Přehled", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Od dokumentů k souvislostem." }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.waitForTimeout(300);
  await page.screenshot({
    path: "/tmp/kg-explorer-mobile.png",
    fullPage: true,
  });
  expect(errors).toEqual([]);
});

test("referenční graf, filtry a přechod k důkazu", async ({ page }) => {
  await page.goto("/#graph");
  await page.getByLabel("Zdroj grafu").selectOption("reference");
  await expect(
    page.getByRole("img", { name: /Interaktivní znalostní graf/ }),
  ).toBeVisible();
  await expect(
    page.getByText("Fiktivní ručně anotovaná data.", { exact: false }),
  ).toBeVisible();
  await page.getByLabel("Hledat entitu").fill("Matěj");
  await page
    .getByRole("button", { name: "Přizpůsobit graf obrazovce" })
    .click();
  await page.screenshot({ path: "/tmp/kg-explorer-graph.png", fullPage: true });
  // Canvas má přístupný ekvivalent: vyhledané entity lze vybrat i klávesnicí.
  await page
    .getByRole("button", { name: /Matěj Kovář · Osoba/ })
    .first()
    .click();
  await expect(
    page.getByRole("heading", { name: "Matěj Kovář", exact: true }),
  ).toBeVisible();
  await expect(page.getByText(/2 potvrzených zmínek/)).toBeVisible();
  await page
    .getByRole("button", { name: "Otevřít v dokumentu" })
    .first()
    .click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.locator("mark").first()).toBeVisible();
  await page.screenshot({
    path: "/tmp/kg-explorer-evidence.png",
    fullPage: true,
  });
});

test("historický monitor zachová stavy, časy a audit", async ({
  page,
  request,
}) => {
  const runs = await (await request.get("/api/runs")).json();
  const run = runs.find(
    (r: any) => r.kind !== "component" && r.summary?.planned_nodes,
  );
  test.skip(!run, "Vyžaduje dokončený běh v odděleném testovacím úložišti.");
  await page.goto("/#pipeline");
  await page.getByLabel("Sledovaný běh").selectOption(run.id);
  await expect(page.locator("table.matrix tbody tr")).toHaveCount(3);
  await expect(
    page.getByRole("button", { name: "Otevřít graf" }),
  ).toBeVisible();
  await page
    .locator("table.matrix tbody tr")
    .first()
    .getByRole("button")
    .nth(1)
    .click();
  await expect(page.getByRole("dialog")).toContainText("Extrakce entit");
  await page.getByRole("button", { name: "Audit a raw odpověď" }).click();
  await expect(
    page.getByRole("button", { name: "attempt-1.request.json" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "attempt-1.request.json" }).click();
  await expect(page.locator(".json-view")).toContainText("qwen2.5:3b");
  await page.keyboard.press("Escape");
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({
    path: "/tmp/kg-explorer-monitor.png",
    fullPage: true,
  });
  await page.reload();
  await expect(page.locator("table.matrix tbody tr")).toHaveCount(3);
});
