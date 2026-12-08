import { expect, test } from "@playwright/test";

test("přehled ukáže spotřebu a zobrazí pouze limit klíče i na mobilu", async ({
  page,
}) => {
  let creditRequests = 0;
  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    let data: unknown = [];
    if (url.pathname === "/api/usage") {
      data = {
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
    } else if (url.pathname === "/api/providers/openrouter/credits") {
      creditRequests++;
      data = {
        status: "available",
        account_balance_usd: 80.5,
        key_remaining_usd: 2.5,
        key_usage_usd: 1.5,
      };
    } else if (url.pathname === "/api/health") {
      data = {
        backend: { status: "available" },
        ollama: { status: "available", models: [] },
        openrouter: { status: "configured" },
        neo4j: { status: "available" },
      };
    }
    await route.fulfill({ json: data });
  });
  await page.setViewportSize({ width: 1440, height: 1100 });
  await page.goto("/#dashboard");
  const panel = page.getByRole("region", { name: "Spotřeba a limit klíče" });
  await expect(panel.getByText("12 345", { exact: true })).toBeVisible();
  await expect(panel.getByText("0,125 USD", { exact: true })).toBeVisible();
  await expect(panel.getByText("2,50 USD", { exact: true })).toBeVisible();
  await expect(panel.getByText("80,50 USD", { exact: true })).toHaveCount(0);
  const before = creditRequests;
  await panel.getByRole("button", { name: "Obnovit spotřebu a limit" }).click();
  await expect.poll(() => creditRequests).toBeGreaterThan(before);
  await panel.screenshot({ path: "/tmp/kg-usage-desktop.png" });
  await page.setViewportSize({ width: 390, height: 844 });
  await panel.scrollIntoViewIfNeeded();
  await expect(panel.getByText("2,50 USD", { exact: true })).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await panel.screenshot({ path: "/tmp/kg-usage-mobile.png" });
});
