import { expect, test } from "@playwright/test";
import { checkAccessible, open, signIn } from "./helpers";

test("public request becomes a delivered, paid order with a resolved ticket", async ({ browser, page }) => {
  test.setTimeout(240_000);

  // The buyer finishes the sentence on the landing page.
  await page.goto("/");
  await page.getByLabel("Quantity").fill("10");
  await page.getByLabel("Item").fill("Nitrile gloves");
  await page.getByLabel("Delivery city").fill("Goma");
  await page.getByRole("button", { name: "Continue the request" }).click();
  await expect(page.getByLabel("Item", { exact: true })).toHaveValue("Nitrile gloves");
  await page.getByLabel("Country").fill("Congo");
  await page.getByLabel("Company").fill("Demo Mining");
  await page.getByLabel("Your name").fill("Demo Buyer");
  await page.getByLabel("Email", { exact: true }).fill("client@demo-mining.example");
  await page.getByLabel(/You may email me/).check();
  await page.getByRole("button", { name: "Send request" }).click();
  await expect(page.getByRole("heading", { name: "We received your request" })).toBeVisible();
  const ref = await page.locator("main strong").innerText();
  expect(ref).toMatch(/^REQ-\d{4}-\d{6}$/);

  // Sales links the customer and quotes from stock.
  const sales = await signIn(browser, "admin@upkip.example");
  await sales.goto("/ops/rfqs");
  await sales.getByRole("link", { name: ref }).click();
  await expect(sales.getByLabel("Customer", { exact: false }).first()).toHaveValue(/.+/);
  await sales.getByRole("button", { name: "Link customer" }).click();
  await expect(sales.getByRole("heading", { name: "Which customer is this?" })).toBeHidden();
  const editor = await open(sales, "Prepare a quote");
  await editor.getByLabel("Filled from").selectOption("owned");
  await editor.getByLabel("Our unit cost, line 1").fill("73.19");
  await editor.getByLabel("Stock item, line 1").selectOption({ index: 1 });
  await editor.getByLabel("Customer unit price, line 1").fill("120");
  await editor.getByLabel("Freight charged to customer").fill("100");
  await editor.getByLabel("Terms shown to the customer").fill("Delivered to Goma.");
  await editor.getByLabel("Internal notes").fill("SENTINEL private");
  await editor.getByRole("button", { name: "Save draft" }).click();
  await sales.getByRole("button", { name: "Submit for approval" }).click();
  const quoteUrl = sales.url();

  const manager = await signIn(browser, "admin@upkip.example");
  await manager.goto(quoteUrl);
  await manager.getByRole("button", { name: "Approve and send to customer" }).click();
  await expect(manager.locator("header .status")).toHaveText("Sent");

  // The customer accepts through the secure link, without signing in.
  await sales.reload();
  await sales.getByRole("button", { name: "Show secure link" }).click();
  const link = await sales.getByRole("link", { name: /\/q\// }).innerText();
  await page.goto(link);
  await expect(page.getByText("R 1 300.00")).toBeVisible();
  expect(await page.content()).not.toMatch(/SENTINEL|73\.19/);
  await checkAccessible(page);
  await page.getByLabel("Your name").first().fill("Demo Buyer");
  await page.getByLabel("Your email").first().fill("client@demo-mining.example");
  await page.getByLabel("Purchase order number").fill("PO-501");
  await page.getByRole("button", { name: "Accept quote" }).click();
  await expect(page.getByText("You approved this quote.")).toBeVisible();
  const order = await page.locator(".notice.good strong").innerText();

  // The warehouse picks, packs, checks and dispatches.
  const warehouse = await signIn(browser, "admin@upkip.example");
  await warehouse.goto("/ops/tasks");
  await warehouse.getByRole("link", { name: order }).click();
  await (await open(warehouse, "Record picking")).getByRole("button").click();
  const pack = await open(warehouse, "Pack a package");
  for (const [label, value] of [["Weight in kg", "12.5"], ["Length in cm", "40"], ["Width in cm", "30"], ["Height in cm", "20"]]) await pack.getByLabel(label).fill(value);
  await pack.getByRole("button", { name: "Create package" }).click();
  await warehouse.getByRole("button", { name: "Pass quality check" }).click();
  const dispatch = await open(warehouse, "Dispatch packages");
  await dispatch.getByLabel("Carrier or driver").fill("Own truck 4");
  await dispatch.getByLabel("Tracking number").fill("TRK-501");
  await dispatch.getByRole("button", { name: "Dispatch" }).click();
  await expect(warehouse.getByText("tracking number TRK-501")).toBeVisible();
  const track = await open(warehouse, "Add a tracking update");
  await track.getByLabel("Status").selectOption("delivered");
  await track.getByRole("button", { name: "Save update" }).click();
  await expect(warehouse.locator("header .status")).toHaveText("Delivered");

  // The customer sees safe progress and opens a ticket on the order.
  const buyer = await signIn(browser, "client@demo-mining.example");
  await buyer.getByRole("link", { name: order }).click();
  await expect(buyer.locator('[aria-current="step"]')).toHaveText("Delivered");
  expect(await buyer.content()).not.toMatch(/SENTINEL|73\.19/);
  await checkAccessible(buyer);
  await buyer.screenshot({ path: "test-results/portal-order.png", fullPage: true });
  await buyer.getByRole("link", { name: "Get help with this order" }).click();
  await buyer.getByLabel(`Which part of order ${order}?`).selectOption({ label: "Nitrile gloves" });
  await buyer.getByLabel("Topic").selectOption("damaged_or_wrong_item");
  await buyer.getByLabel("Subject").fill("One box is torn");
  await buyer.getByLabel("What happened?").fill("Box 3 arrived open.");
  await buyer.getByRole("button", { name: "Open ticket" }).click();
  await expect(buyer.getByRole("heading", { name: "One box is torn" })).toBeVisible();

  const support = await signIn(browser, "admin@upkip.example");
  await support.goto("/ops/tickets");
  await support.getByRole("row", { name: /One box is torn/ }).getByRole("link").click();
  await expect(support.locator("dd", { hasText: "Nitrile gloves" })).toBeVisible();
  const note = await open(support, "Add an internal note");
  await note.getByLabel("Note").fill("SENTINEL check the shelf");
  await note.getByRole("button", { name: "Add note" }).click();
  await expect(support.getByText("SENTINEL check the shelf")).toBeVisible();
  const resolve = await open(support, "Resolve");
  await resolve.getByLabel("Outcome").selectOption("replaced");
  await resolve.getByLabel("Summary for the customer").fill("We are sending a new box.");
  await resolve.getByRole("button", { name: "Resolve ticket" }).click();
  await expect(support.locator("header .status")).toHaveText("Resolved");
  await buyer.reload();
  await expect(buyer.getByText("We are sending a new box.")).toBeVisible();
  expect(await buyer.content()).not.toContain("SENTINEL");

  // Finance invoices, and the customer makes a practice payment.
  const finance = await signIn(browser, "admin@upkip.example");
  await finance.goto(warehouse.url());
  await expect(finance.getByRole("heading", { level: 1, name: /ORD-/ })).toBeVisible();
  // Delivery already drafted it; a person checks and issues it.
  await expect(async () => {
    await finance.reload();
    await expect(finance.getByRole("link", { name: /^INV-/ })).toBeVisible({ timeout: 2000 });
  }).toPass({ timeout: 20_000 });
  await finance.getByRole("link", { name: /^INV-/ }).click();
  await finance.getByRole("button", { name: "Issue to customer" }).click();
  await expect(finance.locator("header .status")).toHaveText("Issued");
  await buyer.goto("/portal/invoices");
  await buyer.getByRole("link", { name: /^INV-/ }).click();
  await expect(buyer.getByRole("heading", { name: /^Pro forma invoice/ })).toBeVisible();
  await expect(async () => {
    await buyer.reload();
    await expect(buyer.getByRole("link", { name: "Pay this invoice" })).toBeVisible({ timeout: 2000 });
  }).toPass({ timeout: 20_000 });
  await buyer.getByRole("link", { name: "Pay this invoice" }).click();
  await buyer.getByRole("button", { name: "Simulate payment" }).click();
  await expect(buyer.getByText(/is paid/)).toBeVisible();

  // The whole process shows on the staff dashboard.
  await manager.goto("/ops");
  await manager.getByRole("button", { name: /Delivered/ }).click();
  await expect(manager.getByRole("table", { name: "Requests and their progress" }).getByRole("row", { name: /ORD-.*Demo Mining.*Delivered/ })).toBeVisible();
  await checkAccessible(manager);
  await manager.screenshot({ path: "test-results/dashboard.png", fullPage: true });
});
