import { test, expect } from "@playwright/test";

test("potvrzený dům tvoří jeden uzel a má doloženou polohu Brno", async ({
  page,
  request,
}) => {
  const runs = await (await request.get("/api/runs")).json();
  let selected = "";
  for (const run of runs.filter((r: any) => r.summary?.accepted_relations)) {
    const response = await request.get(
      `/api/graph?run_id=${encodeURIComponent(run.id)}`,
    );
    if (response.ok()) {
      const graph = await response.json();
      if (
        graph.nodes.some(
          (n: any) => n.type === "Place" && n.label === "Brno",
        ) &&
        graph.nodes.some(
          (n: any) => n.type === "PhysicalThing" && n.mentions.length === 2,
        )
      ) {
        selected = run.id;
        break;
      }
    }
  }
  test.skip(
    !selected,
    "Vyžaduje připravený fiktivní experiment s místem a potvrzenou totožností domu.",
  );
  await page.goto("/#graph");
  await page.getByLabel("Zdroj grafu").selectOption(selected);
  await page.getByLabel("Hledat entitu").fill("Modré");
  const house = page.getByRole("button", {
    name: "dům U Modré hvězdy · Fyzický objekt",
    exact: true,
  });
  await expect(house).toHaveCount(1);
  await house.click();
  await expect(
    page.getByText("2 potvrzených zmínek · jeden uzel"),
  ).toBeVisible();
  await page.getByRole("button", { name: "Souvislosti", exact: true }).click();
  await page
    .getByRole("button", {
      name: "Zobrazit vztah Doložená poloha",
      exact: true,
    })
    .click();
  await expect(
    page.getByText(/P53_has_former_or_current_location/),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Otevřít v dokumentu", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toContainText(
    "dům U Modré hvězdy v Brně",
  );
  await expect(page.locator("mark")).toContainText("dům U Modré hvězdy v Brně");
  await page.keyboard.press("Escape");
  await page.getByLabel("Hledat entitu").fill("Brno");
  await page.getByRole("button", { name: "Brno · Místo", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Brno", exact: true }),
  ).toBeVisible();
  await page.getByLabel("Hledat entitu").fill("");
  await page.evaluate(() => scrollTo(0, 0));
  await page.screenshot({
    path: "/tmp/kg-house-and-place.png",
    fullPage: true,
  });
});
