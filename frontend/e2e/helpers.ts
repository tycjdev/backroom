import { expect, type Page } from "@playwright/test";

export const PASSWORD = "Backroom-demo-1";

/** Signs in through the real form, the way a person would. */
export async function signIn(page: Page, who: string) {
  await page.goto("/");
  await page.getByLabel("Email").fill(`${who}@tycjdev.example`);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: /sign in/i }).click();
  await expect(page.locator(".topbar")).toBeVisible();
}

export const unique = (what: string) => `${what} ${Date.now().toString(36)}`;
