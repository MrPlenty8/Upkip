import { expect, type Page, test } from "@playwright/test";
import { checkAccessible, noSidewaysScroll, open, signIn } from "./helpers";

const PHONE = { width: 375, height: 800 };
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==", "base64");

/** The newest ready message with this kind of link. Opens it, then marks the message as sent. */
async function readyLink(staff: Page, kind: string): Promise<string> {
  const pattern = new RegExp(`http://localhost:3100(/${kind}/\\S+)`);
  const message = staff.locator("section", { hasText: pattern }).first();
  await expect(async () => {
    await staff.goto("/ops/outbox");
    await expect(message).toBeVisible({ timeout: 2000 });
  }).toPass({ timeout: 20_000 });
  const path = (await message.locator("p.pre").innerText()).match(pattern)![1];
  await expect(message.getByRole("link", { name: "Open in WhatsApp" })).toHaveAttribute("href", /^https:\/\/wa\.me\/27821234567\?text=/);
  await message.getByRole("button", { name: "I sent it" }).click();
  await expect(staff.getByText(`http://localhost:3100${path}`)).toHaveCount(0);
  return path;
}

async function fitsPhone(page: Page) {
  await expect(page.getByText("Loading…")).toHaveCount(0);
  await checkAccessible(page);
  await noSidewaysScroll(page);
}

test("a customer without an account is served over WhatsApp, from enquiry to the driver's photo", async ({ browser, page }) => {
  test.setTimeout(180_000);
  await page.setViewportSize(PHONE);
  const staff = await signIn(browser, "admin@upkip.example");

  // Company details are filled in once.
  await staff.goto("/ops/business");
  await staff.getByLabel("Company name").fill("Upkip (Pty) Ltd");
  await staff.getByLabel("Bank details for payments").fill("Example Bank\nAccount 123456");
  await staff.getByRole("button", { name: "Save details" }).click();
  await staff.reload();
  await expect(staff.getByLabel("Bank details for payments")).toHaveValue("Example Bank\nAccount 123456");

  await page.goto("/request?item=Hard%20hats&quantity=50&city=Kitwe");
  await page.getByLabel("Country").fill("Zambia");
  await page.getByLabel("Company").fill("Copper Ridge");
  await page.getByLabel("Your name").fill("Ann Banda");
  await page.getByLabel("Email", { exact: true }).fill("ann@copper-ridge.example");
  await page.getByLabel(/You may email me/).check();
  await page.getByRole("button", { name: "Send request" }).click();
  const ref = await page.locator("main strong").innerText();

  // She only wants WhatsApp, so the contact is corrected and every message waits to be sent by hand.
  await staff.goto("/ops/rfqs");
  await staff.getByRole("link", { name: ref }).click();
  const contact = await open(staff, "Correct the contact details");
  await contact.getByLabel("Email").fill("");
  await contact.getByLabel("Phone").fill("+27821234567");
  await contact.getByLabel(/They agreed to WhatsApp/).check();
  await contact.getByRole("button", { name: "Save contact" }).click();
  await expect(staff.getByText("Ann Banda, +27821234567")).toBeVisible();
  await staff.getByRole("button", { name: "Link customer" }).click();

  // The quote opens filled in; only the cost is missing and the price follows it.
  const editor = await open(staff, "Prepare a quote");
  await editor.getByLabel("Our unit cost, line 1").fill("100");
  await expect(editor.getByLabel("Customer unit price, line 1")).toHaveValue("130.00");
  await editor.getByRole("button", { name: "Save and send to customer" }).click();
  await expect(staff.locator("header .status")).toHaveText("Sent");

  await page.goto(await readyLink(staff, "q"));
  await expect(page.getByText("Upkip (Pty) Ltd")).toBeVisible();
  await fitsPhone(page);
  await page.getByLabel("Your name").first().fill("Ann Banda");
  await page.getByLabel("Your email").first().fill("ann@copper-ridge.example");
  await page.getByRole("button", { name: "Accept quote" }).click();
  await page.getByRole("link", { name: "Follow your order" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Approved" })).toBeVisible();
  const tracking = new URL(page.url()).pathname;
  await fitsPhone(page);

  // The invoice went out ready to pay.
  await page.goto(await readyLink(staff, "i"));
  await expect(page.getByText("Account 123456")).toBeVisible();
  await fitsPhone(page);
  await page.screenshot({ path: "test-results/invoice-phone.png", fullPage: true });

  // A question from the tracking page lands on the order's own ticket.
  await page.goto("/track");
  await page.getByLabel("Tracking number").fill(tracking.split("/").pop()!.toLowerCase());
  await page.getByRole("button", { name: "Track order" }).click();
  await page.getByLabel("Your name").fill("Ann");
  await page.getByLabel("Message").fill("Which gate will you use?");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("Sent. We will answer you directly.")).toBeVisible();

  await staff.goto("/ops/orders");
  await staff.getByRole("row", { name: /Copper Ridge/ }).getByRole("link").first().click();
  await expect(staff.getByRole("heading", { level: 1, name: /^ORD-/ })).toBeVisible();
  const orderUrl = staff.url();
  await staff.getByRole("link", { name: /^TKT-/ }).click();
  await expect(staff.getByText("Which gate will you use?")).toBeVisible();
  const reply = staff.locator("form").filter({ has: staff.getByRole("button", { name: /Send/ }) }).first();
  await reply.getByRole("textbox").first().fill("The north gate.");
  await reply.getByRole("button", { name: /Send/ }).click();
  await page.goto(await readyLink(staff, "m"));
  await expect(page.getByText("The north gate.")).toBeVisible();
  await fitsPhone(page);

  // One step sends it with our own driver.
  await staff.goto(orderUrl);
  const send = await open(staff, "Send everything now");
  await send.getByLabel("Our own driver").fill("Sipho");
  await send.getByLabel("Driver's phone").fill("+27831112222");
  await send.getByRole("button", { name: "Send everything" }).click();
  await expect(staff.getByRole("link", { name: "Send link to driver on WhatsApp" })).toBeVisible();
  const order = await staff.context().request.get(`/api/ops/orders/${orderUrl.split("/").pop()}`);
  const driverUrl = (await order.json()).shipments[0].driver.url as string;
  await staff.screenshot({ path: "test-results/order-driver.png", fullPage: true });

  // The driver updates the customer from a phone, with no login.
  const driver = await (await browser.newContext({ viewport: PHONE })).newPage();
  await driver.goto(driverUrl);
  await expect(driver.getByText("Hard hats")).toBeVisible();
  expect(await driver.locator("main").innerText()).not.toMatch(/130|R \d/);
  await fitsPhone(driver);
  await driver.screenshot({ path: "test-results/driver-phone.png", fullPage: true });
  await driver.getByLabel(/Where are you now/).fill("Ndola");
  await driver.getByRole("button", { name: "I am on the road" }).click();
  await expect(driver.getByText("On the road, Ndola")).toBeVisible();
  await page.goto(tracking);
  await expect(page.getByRole("cell", { name: "Ndola" })).toBeVisible();
  await driver.getByLabel("Who received it?").fill("Mr Mwale");
  await driver.getByLabel(/Photo of the goods/).setInputFiles({ name: "door.png", mimeType: "image/png", buffer: PNG });
  await driver.getByRole("button", { name: "Finish delivery" }).click();
  await expect(driver.getByText("Received by Mr Mwale.")).toBeVisible();

  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "Delivered" })).toBeVisible();
  await page.screenshot({ path: "test-results/track-phone.png", fullPage: true });
  await staff.reload();
  await expect(staff.getByText(/received by Mr Mwale/)).toBeVisible();
  await expect(staff.getByRole("link", { name: "door.png" })).toBeVisible();
});

test("a wrong tracking number is explained", async ({ page }) => {
  await page.goto("/t/TRK-AAAAA-AAAAA");
  await expect(page.getByRole("heading", { name: "We do not know that number" })).toBeVisible();
});

test("the website's enquiry address reaches the app", async ({ request }) => {
  const res = await request.post("/intake/requests", { data: { any: "thing" } });
  expect(res.status()).toBe(503); // no shared key in this test run
});
