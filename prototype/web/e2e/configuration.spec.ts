import { test, expect } from "@playwright/test";

test("vizuální pipeline uchová nastavení kroků a je ovladatelná na mobilu", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto("/#settings");
  await expect(
    page.getByRole("button", { name: /^Nastavit krok:/ }),
  ).toHaveCount(10);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.screenshot({
    path: "/tmp/kg-pipeline-config-overview.png",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Nastavit krok: Načtení textu", exact: true })
    .click();
  await page.getByLabel("Limit délky dokumentu (znaky)").fill("12000");
  await page.getByRole("button", { name: "Další krok" }).click();
  await expect(page).toHaveURL(/#settings\?step=document%3Aentities$/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.goBack();
  await expect(page.getByLabel("Limit délky dokumentu (znaky)")).toHaveValue(
    "12000",
  );
  await page.goForward();
  await expect(
    page.getByRole("heading", { level: 1, name: "Extrakce entit" }),
  ).toBeVisible();
  await page
    .getByLabel("Dodatečné uživatelské instrukce")
    .fill("Zachovej původní jména.");
  await page.getByLabel("Temperature").fill("0.3");
  await page.getByRole("button", { name: "Další krok" }).click();
  await expect(page.getByLabel("Dodatečné uživatelské instrukce")).toHaveValue(
    "",
  );
  await page.getByRole("button", { name: "Předchozí krok" }).click();
  await expect(page.getByLabel("Dodatečné uživatelské instrukce")).toHaveValue(
    "Zachovej původní jména.",
  );
  await expect(page.getByLabel("Temperature")).toHaveValue("0.3");
  await page
    .getByRole("button", { name: "Pokročilý editor promptu", exact: true })
    .click();
  await expect(page.getByLabel("Instrukce komponenty")).toBeVisible();
  await page
    .getByRole("button", { name: "Náhled a test promptu", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toHaveCount(1);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("button", { name: "Zpět na pipeline" }).click();
  await page
    .getByRole("button", {
      name: "Nastavit krok: Kontrola tvrzení",
      exact: true,
    })
    .click();
  await page
    .getByLabel("Politika přijetí")
    .selectOption("confidence_threshold");
  await page.getByLabel("Práh pro entity, události a vztahy (%)").fill("92");
  await page
    .getByRole("region", { name: "Nastavení kroku · Kontrola tvrzení" })
    .screenshot({ path: "/tmp/kg-pipeline-config-detail.png" });
  await page.getByRole("button", { name: "Zpět na pipeline" }).click();
  await expect(
    page.getByText("Přijetí od 92 %", { exact: true }),
  ).toBeVisible();
  const response = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/configs") &&
      response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Uložit novou verzi" }).click();
  const saved = await (await response).json();
  expect(saved.config.max_document_chars).toBe(12000);
  expect(saved.config.models.entities.temperature).toBe(0.3);
  expect(saved.config.confidence_threshold_percent).toBe(92);
  await expect(
    page.getByRole("link", { name: "Export pro CLI" }),
  ).toBeVisible();
  await page.reload();
  await page.getByLabel("Načíst přednastavení").selectOption(saved.id);
  await page
    .getByRole("button", { name: "Nastavit krok: Extrakce entit", exact: true })
    .click();
  await expect(page.getByLabel("Dodatečné uživatelské instrukce")).toHaveValue(
    "Zachovej původní jména.",
  );
  await page.getByRole("button", { name: "Zpět na pipeline" }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator(".sidebar")).not.toBeInViewport();
  await expect(
    page.getByRole("button", { name: /^Nastavit krok:/ }),
  ).toHaveCount(10);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "/tmp/kg-pipeline-config-mobile.png",
    fullPage: true,
  });
  await page
    .getByRole("button", {
      name: "Nastavit krok: Propojení identit",
      exact: true,
    })
    .click();
  await page.getByLabel("Limit kontextu identit (znaky)").fill("22000");
  await page.getByRole("button", { name: "Zpět na pipeline" }).click();
  await page
    .getByRole("button", {
      name: "Nastavit krok: Propojení identit",
      exact: true,
    })
    .click();
  await expect(page.getByLabel("Limit kontextu identit (znaky)")).toHaveValue(
    "22000",
  );
  expect(
    await page
      .getByRole("region", { name: "Nastavení kroku · Propojení identit" })
      .evaluate((element) => element.scrollWidth <= element.clientWidth),
  ).toBeTruthy();
  await page.getByRole("button", { name: "Zpět na pipeline" }).click();
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.getByRole("button", { name: "Tmavý režim", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.screenshot({
    path: "/tmp/kg-pipeline-config-dark.png",
    fullPage: true,
  });
  expect(errors).toEqual([]);
});

test("přímá adresa otevře stránku konkrétního kroku", async ({ page }) => {
  await page.goto("/#settings?step=collection%3Avalidation");
  await expect(
    page.getByRole("heading", { level: 1, name: "Validace kolekce" }),
  ).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: /^Nastavit krok:/ }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Předchozí krok" }).click();
  await expect(
    page.getByRole("heading", { level: 1, name: "Propojení identit" }),
  ).toBeVisible();
  await expect(page.getByLabel("Limit kontextu identit (znaky)")).toBeVisible();
  await page.goBack();
  await expect(
    page.getByRole("heading", { level: 1, name: "Validace kolekce" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Všechny kroky pipeline" }).click();
  await expect(page).toHaveURL(/#settings$/);
  await expect(
    page.getByRole("button", { name: /^Nastavit krok:/ }),
  ).toHaveCount(10);
});
