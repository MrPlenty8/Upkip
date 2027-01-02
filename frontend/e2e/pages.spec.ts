import { expect, test } from "@playwright/test";
import { checkAccessible, noSidewaysScroll, signIn } from "./helpers";

const PUBLIC = ["/", "/request", "/login", "/forgot-password", "/track"];
const PORTAL = ["/portal", "/portal/requests", "/portal/requests/new", "/portal/quotes", "/portal/orders", "/portal/tickets", "/portal/invoices", "/portal/settings"];
const OPS = ["", "/rfqs", "/quotes", "/orders", "/tasks", "/inventory", "/suppliers", "/tickets", "/inbox", "/exceptions", "/returns", "/invoices", "/customers", "/failures", "/audit", "/staff", "/outbox", "/business"].map((p) => `/ops${p}`);

for (const [name, email, paths] of [["public", null, PUBLIC], ["portal", "client@demo-mining.example", PORTAL], ["staff", "admin@upkip.example", OPS]] as const)
  test(`${name} pages are accessible and fit a phone`, async ({ browser, page }) => {
    const p = email ? await signIn(browser, email) : page;
    const errors: string[] = [];
    p.on("pageerror", (e) => errors.push(e.message));
    for (const path of paths) {
      await test.step(path, async () => {
        await p.setViewportSize({ width: 1280, height: 900 });
        await p.goto(path);
        await expect(p.getByRole("heading", { level: 1 })).toBeVisible();
        await expect(p.getByText("Loading…")).toHaveCount(0);
        await checkAccessible(p);
        await p.setViewportSize({ width: 375, height: 800 });
        await noSidewaysScroll(p);
      });
    }
    expect(errors).toEqual([]);
  });

test("the logo is served by the built app", async ({ page }) => {
  await page.goto("/");
  const logo = page.getByRole("img", { name: "Upkip" });
  await expect.poll(() => logo.evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0);
});

test("signed-out and wrong-audience visitors are sent away", async ({ browser, page }) => {
  await page.goto("/ops/rfqs");
  await expect(page).toHaveURL(/\/login\?next=%2Fops%2Frfqs/);
  const buyer = await signIn(browser, "client@demo-mining.example");
  await buyer.goto("/ops/suppliers");
  await expect(buyer).toHaveURL(/\/portal$/);
  expect(await buyer.evaluate(async () => (await fetch("/api/ops/suppliers")).status)).toBe(403);
});

test("form errors point at the field and keep what was typed", async ({ page }) => {
  await page.goto("/request?item=Pump&quantity=2&city=Goma");
  await page.getByLabel("Country").fill("Congo");
  await page.getByLabel("Company").fill("Acme");
  await page.getByLabel("Your name").fill("Ann");
  await page.getByLabel("Email", { exact: true }).fill("ann@acme.example");
  await page.getByLabel("Phone").fill("082 123 4567");
  await page.getByLabel(/You may email me/).check();
  await page.getByRole("button", { name: "Send request" }).click();
  await expect(page.getByLabel("Phone")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByLabel("Item", { exact: true })).toHaveValue("Pump");
  await expect(page.getByRole("alert").first()).toBeFocused();
});

test("screenshots for review", async ({ browser, page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/");
  await page.screenshot({ path: "test-results/home.png", fullPage: true });
  await page.setViewportSize({ width: 375, height: 800 });
  await page.screenshot({ path: "test-results/home-phone.png", fullPage: true });
  const staff = await signIn(browser, "admin@upkip.example");
  await staff.screenshot({ path: "test-results/ops.png", fullPage: true });
});
