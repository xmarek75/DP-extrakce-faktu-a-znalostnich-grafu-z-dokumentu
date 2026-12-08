import { test, expect } from "@playwright/test";

test("nastavení procentuálních prahů se uloží i exportuje", async ({
  page,
}) => {
  await page.goto("/#settings");
  await page
    .getByRole("navigation")
    .getByRole("button", { name: "Konfigurace pipeline" })
    .click();
  await page
    .getByRole("button", {
      name: "Nastavit krok: Kontrola tvrzení",
      exact: true,
    })
    .click();
  await page
    .getByLabel("Politika přijetí")
    .selectOption("confidence_threshold");
  await page.getByLabel("Práh pro entity, události a vztahy (%)").fill("93");
  await expect(
    page.getByText(/Práh 90 % nezaručuje 90% správnost/),
  ).toBeVisible();
  await page.getByRole("button", { name: "Zpět na pipeline" }).click();
  await page
    .getByRole("button", {
      name: "Nastavit krok: Propojení identit",
      exact: true,
    })
    .click();
  await page
    .getByLabel(
      "Automaticky přijímat doložené totožnosti podle samostatného prahu",
    )
    .check();
  await page.getByLabel("Práh pro propojení identit (%)").fill("97");
  const saved = page.waitForResponse(
    (r) => r.url().endsWith("/api/configs") && r.request().method() === "POST",
  );
  await page
    .getByRole("region", { name: "Nastavení kroku · Propojení identit" })
    .getByRole("button", { name: "Uložit novou verzi" })
    .click();
  const result = await (await saved).json();
  expect(result.config.confidence_threshold_percent).toBe(93);
  expect(result.config.identity_confidence_threshold_percent).toBe(97);
  const exported = await page.request.get(`/api/configs/${result.id}/toml`);
  expect(await exported.text()).toContain(
    '"confidence_threshold_percent" = 93',
  );
  await page.getByRole("button", { name: "Zpět na pipeline" }).click();
  await page
    .getByRole("button", {
      name: "Nastavit krok: Kontrola tvrzení",
      exact: true,
    })
    .click();
  await page.getByLabel("Politika přijetí").selectOption("manual");
  await page.getByRole("button", { name: "Zpět na pipeline" }).click();
  await page
    .getByRole("button", {
      name: "Nastavit krok: Propojení identit",
      exact: true,
    })
    .click();
  await expect(
    page.getByLabel("Práh pro propojení identit (%)"),
  ).toBeDisabled();
});

test("revize zobrazuje uložená procenta bez vymyšleného skóre", async ({
  page,
}) => {
  const runs = await (await page.request.get("/api/runs")).json();
  test.skip(
    !runs.some((r: { id: string }) => r.id === "confidence-ui-fixture"),
    "Vyžaduje oddělený syntetický běh confidence-ui-fixture.",
  );
  await page.goto("/#review");
  await page
    .getByRole("combobox", { name: "Experiment", exact: true })
    .selectOption("confidence-ui-fixture");
  await expect(page.getByText("Odhad modelu: 96 %").first()).toBeVisible();
  await expect(
    page
      .getByText("Automatické pravidlo podle prahu", { exact: false })
      .first(),
  ).toBeVisible();
  await page.getByRole("button", { name: "Extrakce a tvrzení" }).click();
  await expect(page.getByText("Odhad modelu: 80 %").first()).toBeVisible();
  await expect(
    page.getByText("Ke kontrole", { exact: true }).first(),
  ).toBeVisible();
  await page.screenshot({
    path: "/tmp/kg-confidence-review.png",
    fullPage: true,
  });
});
