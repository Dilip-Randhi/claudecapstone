import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, user: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password", { exact: true }).fill("e2e-password");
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

  // Overview is the landing page: clean figures and the held-back banner.
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByText("Net sales").first()).toBeVisible();
  await expect(page.getByText(/store-days? held back|No store-days are held back/)).toBeVisible();

  // The date filter offers only dates that have data (6 seeded nights).
  const from = page.getByLabel("From");
  await expect(from.locator("option")).toHaveCount(6);
  await page.getByRole("group", { name: "Grain" }).getByRole("button", { name: "Week" }).click();
  await expect(page.getByRole("heading", { name: /Net sales by week/ })).toBeVisible();

  // Data Engineering area pages.
  await page.getByRole("link", { name: "Data Engineering" }).click();
  await expect(page.getByRole("heading", { name: "Data health" })).toBeVisible();
  await expect(page.getByText("Open anomalies")).toBeVisible();
  await page.getByRole("link", { name: "Rules", exact: true }).click();
  await expect(page.getByText(/R08 No open conflicts/)).toBeVisible();
  await page.getByRole("link", { name: "Profiling" }).click();
  await expect(page.getByRole("tab", { name: "Statistical Profile" })).toBeVisible();
  await page.getByRole("link", { name: "Quality scores" }).click();
  await expect(page.getByRole("heading", { name: "Quality scores" })).toBeVisible();
  await page.getByRole("link", { name: "Trends" }).click();
  await expect(page.getByRole("heading", { name: "Trends" })).toBeVisible();
  await page.getByRole("link", { name: "Pipeline", exact: true }).click();
  await expect(page.getByText("Run success rate")).toBeVisible();
  await page.getByRole("link", { name: "Ingestion" }).click();
  await expect(page.getByRole("heading", { name: "Ingestion" })).toBeVisible();
  await expect(page.getByText("Replays ignored")).toBeVisible();
  await page.getByRole("link", { name: "Resilience" }).click();
  await expect(page.getByRole("heading", { name: "Resilience" })).toBeVisible();

  // Anomalies: an open issue links to its store-day.
  await page.getByRole("link", { name: "Anomalies" }).click();
  const firstId = page.getByRole("button", { name: /^Q-\d+$/ }).first();
  await expect(firstId).toBeVisible();
  await firstId.click();
  await expect(page.getByRole("link", { name: "Open the store-day" })).toBeVisible();

  // Stores keeps its place when a store-day is opened and the user comes back; Restatements lists changes.
  await page.getByRole("link", { name: "Finance" }).click();
  await page.getByRole("navigation", { name: "Finance pages" }).getByRole("link", { name: "Stores" }).click();
  await expect(page.getByRole("heading", { name: "Stores" })).toBeVisible();
  await page.getByRole("button", { name: "Table" }).click();
  await page.getByRole("button", { name: /^Final/ }).click();
  const stateUrl = page.url();
  const first = page.getByRole("link", { name: /^S\d+ / }).first();
  await expect(first).toBeVisible();
  await first.click();
  await expect(page).toHaveURL(/\/stores\/S\d+\/\d{4}-\d{2}-\d{2}/);
  await expect(page.locator("main")).toContainText(/FINAL|PROVISIONAL|AWAITING|QUARANTINED/i);
  await page.getByRole("navigation", { name: "Breadcrumb" }).getByRole("link", { name: "Stores" }).click();
  await expect(page).toHaveURL(stateUrl);
  await expect(page.getByRole("heading", { name: "Stores" })).toBeVisible();
  await page.getByRole("navigation", { name: "Finance pages" }).getByRole("link", { name: "Restatements" }).click();
  await expect(page.getByRole("heading", { name: "Restatements" })).toBeVisible();
  await expect(page.getByText("FINAL days changed")).toBeVisible();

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
