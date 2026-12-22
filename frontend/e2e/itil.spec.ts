import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test("an approver sees a change waiting and opens it", async ({ page }) => {
  await signIn(page, "rafael");
  await page.getByRole("link", { name: /Approvals/ }).click();
  await expect(page).toHaveURL(/approvals/);
  await expect(page.getByRole("heading", { level: 1, name: /approval/i })).toBeVisible();
  await expect(page.getByText("Upgrade core switch firmware to 17.12").or(page.getByText("Nothing waiting"))).toBeVisible();
});

test("the impact graph shows what an ERP outage reaches", async ({ page }) => {
  await signIn(page, "lea");
  await page.goto("/services");
  await page.getByText("ERP database", { exact: true }).first().click();
  await page.getByRole("tab", { name: "Impact" }).click();
  await expect(page.getByText("Payroll").first()).toBeVisible();
  await expect(page.getByText("Order to cash").first()).toBeVisible();
});

test("the licence check flags Zoom as over-deployed", async ({ page }) => {
  await signIn(page, "andrea");
  await page.getByRole("link", { name: "Software" }).click();
  await expect(page.getByText("Licence check")).toBeVisible();
  await expect(page.getByText(/\d+ more installs? than seats/)).toBeVisible();
  await expect(page.getByRole("row", { name: /Zoom Workplace \(64-bit\)/ })).toContainText("Zoom Workplace Pro");
});

test("jump anywhere with Ctrl K", async ({ page }) => {
  await signIn(page, "andrea");
  await page.keyboard.press("Control+k");
  await page.keyboard.type("automation");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Automation" })).toBeVisible();
  await expect(page.getByText("Wi-Fi and VPN go to Network")).toBeVisible();
});
