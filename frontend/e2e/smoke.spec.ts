import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, user: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill("e2e-password");
  await page.getByRole("button", { name: "Sign in" }).click();
}

function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}

test("both dashboards load against the real API with no console errors", async ({ page }) => {
  const errors = collectErrors(page);
  await signIn(page, "e2e");

  // Financial Dashboard is the landing page: clean figures and the held-back banner.
  await expect(page.getByRole("heading", { name: "Financial Dashboard" })).toBeVisible();
  await expect(page.getByText("Net sales").first()).toBeVisible();
  await expect(page.getByText(/quarantined and not in these totals|No store-days are held back/)).toBeVisible();

  // The date filter offers only dates that have data (6 seeded nights).
  const from = page.getByLabel("From");
  await expect(from.locator("option")).toHaveCount(6);
  await page.getByLabel("Group by").selectOption("week");
  await expect(page.getByRole("heading", { name: /Net sales by week/ })).toBeVisible();

  // Data Quality Dashboard pages.
  await page.getByRole("link", { name: "Overview Dashboard" }).click();
  await expect(page.getByRole("heading", { name: "Data Quality Overview" })).toBeVisible();
  await expect(page.getByText("Open anomalies")).toBeVisible();
  await page.getByRole("link", { name: "DQ Rules" }).click();
  await expect(page.getByText(/R08 No open conflicts/)).toBeVisible();
  await page.getByRole("link", { name: "Profiling" }).click();
  await expect(page.getByRole("tab", { name: "Statistical Profile" })).toBeVisible();
  await page.getByRole("link", { name: "DQ Scores" }).click();
  await expect(page.getByRole("heading", { name: "DQ Scores" })).toBeVisible();
  await page.getByRole("link", { name: "Monitoring & Trends" }).click();
  await expect(page.getByRole("heading", { name: /Monitoring/ })).toBeVisible();
  await page.getByRole("link", { name: "Pipeline Health" }).click();
  await expect(page.getByText("Run success rate")).toBeVisible();

  // Anomalies: an open issue links to its store-day.
  await page.getByRole("link", { name: "Anomalies" }).click();
  const firstId = page.getByRole("button", { name: /^Q-\d+$/ }).first();
  await expect(firstId).toBeVisible();
  await firstId.click();
  await expect(page.getByRole("link", { name: "Open the store-day" })).toBeVisible();

  // Map, a store-day and Head office still work.
  await page.getByRole("link", { name: "Store map" }).click();
  await expect(page.getByRole("heading", { name: "Store map" })).toBeVisible();
  const first = page.getByRole("link", { name: /^S\d+ / }).first();
  await expect(first).toBeVisible();
  await first.click();
  await expect(page).toHaveURL(/\/stores\/S\d+\/\d{4}-\d{2}-\d{2}/);
  await expect(page.locator("main")).toContainText(/FINAL|PROVISIONAL|AWAITING|QUARANTINED/i);
  await page.getByRole("link", { name: "Head office" }).click();
  await expect(page.getByRole("heading", { name: /Head office/ })).toBeVisible();

  expect(errors, errors.join("\n")).toEqual([]);
});

test("the approver sees a quarantined conflict and no override option", async ({ page }) => {
  const errors = collectErrors(page);
  await signIn(page, "e2e-approver");
  await page.getByRole("link", { name: /^Quarantine/ }).click();
  const caseLink = page.getByRole("link", { name: /^#\d+$/ }).first();
  await expect(caseLink).toBeVisible();
  await caseLink.click();
  await expect(page.getByText(/OVERRIDE_PUBLISH/)).toHaveCount(0);
  expect(errors, errors.join("\n")).toEqual([]);
});
