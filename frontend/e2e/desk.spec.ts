import { expect, test } from "@playwright/test";
import { signIn, unique } from "./helpers";

test("an employee reports a problem and IT answers it", async ({ browser }) => {
  const title = unique("Laptop screen goes dark");
  const bea = await browser.newPage();
  await signIn(bea, "bea");
  await bea.getByRole("link", { name: "Get help" }).click();
  await bea.getByRole("link", { name: /something's broken|report/i }).first().click();
  await bea.getByLabel("What's happening?").fill(title);
  await bea.getByLabel("More detail").fill("Every few minutes, only on battery.");
  await bea.getByRole("button", { name: "Send to IT" }).click();
  await expect(bea).toHaveURL(/\/portal\/tickets\/\d+/);
  const number = bea.url().match(/tickets\/(\d+)/)![1];
  await expect(bea.getByRole("heading", { name: title })).toBeVisible();

  const marisol = await browser.newPage();
  await signIn(marisol, "marisol");
  await marisol.goto(`/desk/${number}`);
  await marisol.getByRole("button", { name: "Take it" }).click();
  await expect(marisol.getByText("Marisol Dizon").first()).toBeVisible();
  await marisol.getByLabel("Reply").fill("Can you try a different charger? I'll bring one up.");
  await marisol.getByRole("button", { name: "Send", exact: true }).click();
  await expect(marisol.getByText("I'll bring one up.")).toBeVisible();

  await bea.reload();
  await expect(bea.getByText("I'll bring one up.")).toBeVisible();
  // the internal side of the ticket never reaches the requester
  await expect(bea.getByText("Internal note")).toHaveCount(0);
});

test("a routing rule sends Wi-Fi trouble straight to Network", async ({ browser }) => {
  const title = unique("Wi-Fi drops in the Taal room");
  const paolo = await browser.newPage();
  await signIn(paolo, "paolo");
  await paolo.goto("/portal/report");
  await paolo.getByLabel("What's happening?").fill(title);
  await paolo.getByRole("button", { name: "Send to IT" }).click();
  await expect(paolo).toHaveURL(/\/portal\/tickets\/\d+/);
  const number = paolo.url().match(/tickets\/(\d+)/)![1];

  const joaquin = await browser.newPage();
  await signIn(joaquin, "joaquin");
  await joaquin.goto(`/desk/${number}`);
  await expect(joaquin.getByText("Routed by the rule")).toBeVisible();
  await expect(joaquin.getByText("Wi-Fi and VPN go to Network")).toBeVisible();
});

test("desk reports show the last 30 days and switch to a table", async ({ page }) => {
  await signIn(page, "marisol");
  await page.getByRole("link", { name: "Desk reports" }).click();
  await expect(page.getByRole("heading", { name: "Desk reports" })).toBeVisible();
  await expect(page.getByRole("img", { name: /raised and resolved per day/ })).toBeVisible();
  await page.getByRole("button", { name: "Show as table" }).click();
  await expect(page.getByRole("columnheader", { name: "Raised" })).toBeVisible();
  await page.getByRole("button", { name: "7 days" }).click();
  const daily = page.locator("section", { has: page.getByRole("heading", { name: "Coming in and going out" }) });
  await expect(daily.getByRole("row")).toHaveCount(8); // header + 7 days
});
