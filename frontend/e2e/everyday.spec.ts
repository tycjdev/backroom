import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test("search finds a ticket, a device and a person", async ({ page }) => {
  await signIn(page, "andrea");
  await page.keyboard.press("Control+k");
  await page.keyboard.type("bea villanueva");
  await expect(page.getByRole("option", { name: /Person.*Bea Villanueva/ })).toBeVisible();
  await page.getByPlaceholder(/Search tickets/).fill("SRV-ERP");
  await page.getByRole("option", { name: /SRV-ERP-01/ }).first().click();
  await expect(page).toHaveURL(/\/items\/\d+/);
});

test("an approver's home page shows what is waiting on them", async ({ page }) => {
  await signIn(page, "rafael");
  await expect(page.getByRole("heading", { name: "Waiting for your approval" })).toBeVisible();
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the menu opens, goes places and closes", async ({ page }) => {
    await signIn(page, "marisol");
    await page.getByRole("button", { name: "Open the menu" }).click();
    await page.getByRole("link", { name: /^Tickets/ }).click();
    await expect(page.getByRole("heading", { name: "Service desk" })).toBeVisible();
    await expect(page.getByRole("link", { name: /^Problems/ })).toBeHidden();
  });

  test("no main screen slides sideways", async ({ page }) => {
    await signIn(page, "marisol");
    for (const path of ["/", "/desk", "/desk/reports", "/problems", "/changes", "/devices", "/licences", "/software", "/agents", "/money", "/admin/audit"]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(extra, path).toBeLessThanOrEqual(1);
    }
  });
});
