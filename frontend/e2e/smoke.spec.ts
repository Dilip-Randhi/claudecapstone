import { expect, test } from "@playwright/test";

test("login, map, store-day and chaos latest load against the real API with no console errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(String(e)));

  await page.goto("/login");
  await page.getByLabel("Username").fill("e2e");
  await page.getByLabel("Password").fill("e2e-password");
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByRole("heading", { name: "Store map" })).toBeVisible();
  await expect(page.getByRole("region", { name: /Map of stores/ })).toBeVisible();

  const first = page.getByRole("link", { name: /^S\d+ / }).first();
  await expect(first).toBeVisible();
  await first.click();
  await expect(page).toHaveURL(/\/stores\/S\d+\/\d{4}-\d{2}-\d{2}/);
  await expect(page.locator("main")).toContainText(/FINAL|PROVISIONAL|AWAITING|QUARANTINED/i);

  await page.goto("/head-office");
  await expect(page.getByRole("heading", { name: /Head office/ })).toBeVisible();
  await expect(page.getByText(/chaos/i).first()).toBeVisible();

  expect(errors, errors.join("\n")).toEqual([]);
});
