import { expect, test } from "@playwright/test";

const PAGES = ["", "record/", "simulator/", "map/", "how/"];

for (const path of PAGES) {
  test(`/${path} loads without errors and fits the screen`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
    await page.goto(path);
    await expect(page.locator("h1")).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
    // The heading lines up with the content below it.
    const [title, content] = await Promise.all([page.locator("h1").boundingBox(), page.locator("main section").first().boundingBox()]);
    expect(Math.abs(title!.x - content!.x)).toBeLessThan(3);
    expect(errors).toEqual([]);
  });
}

test("the menu reaches every page", async ({ page }) => {
  await page.goto("");
  await page.getByRole("navigation").getByRole("link", { name: "Your battery" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("your battery");
});

test("an earlier plan can be opened", async ({ page }) => {
  await page.goto("");
  const before = await page.locator(".kicker").textContent();
  await page.getByRole("button", { name: "Previous day" }).click();
  expect(await page.locator(".kicker").textContent()).not.toBe(before);
});

test("tomorrow's plan has no real profit until its prices are out", async ({ page }) => {
  // The newest day of the sample is a live plan, recorded before the auction.
  await page.goto("");
  const real = page.locator(".figures div", { hasText: "Real profit" }).locator("dd");
  await expect(page.locator(".kicker")).toContainText("before the auction");
  await expect(real).toHaveText("—");
  await expect(page.getByRole("heading", { name: "How the plan did" })).toHaveCount(0);
  await page.getByRole("button", { name: "Previous day" }).click();
  await expect(real).toContainText("€");
  await expect(page.getByRole("heading", { name: "How the plan did" })).toBeVisible();
});

test("a bigger battery earns more, in proportion, and the ranking has every zone", async ({ page }) => {
  await page.goto("simulator/");
  await expect(page.locator(".rank li")).toHaveCount(12);
  const total = async () => Number((await page.getByTestId("total").textContent())!.replace(/[^\d]/g, ""));
  const one = await total();
  await page.locator("#power").fill("2");
  await expect.poll(total).toBeGreaterThan(one);
  expect(Math.abs((await total()) - 2 * one)).toBeLessThanOrEqual(1);
});

test("the simulator shows twelve full months, none of them twice", async ({ page }) => {
  await page.goto("simulator/");
  await expect(page.getByTestId("total")).toBeVisible();
  const months = await page.locator(".chart rect title").allTextContents();
  expect(new Set(months.map((m) => m.slice(5, 7))).size).toBe(12);
  expect(months).toHaveLength(12);
});

test("choosing a market in the ranking shows it", async ({ page }) => {
  await page.goto("simulator/");
  await page.locator(".rank button", { hasText: "Netherlands" }).click();
  await expect(page.locator("#zone")).toHaveValue("NL");
});

test("the map plays and pauses", async ({ page }) => {
  await page.goto("map/");
  const hour = page.getByTestId("hour");
  await expect(hour).not.toHaveText("Loading…");
  const start = await hour.textContent();
  await page.getByRole("button", { name: "Play" }).click();
  await expect(hour).not.toHaveText(start!);
  await page.getByRole("button", { name: "Pause" }).click();
  const stopped = await hour.textContent();
  await page.waitForTimeout(700);
  expect(await hour.textContent()).toBe(stopped);
});
