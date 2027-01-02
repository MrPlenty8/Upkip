import { expect, test } from "@playwright/test";
import { open, signIn } from "./helpers";

test("an order bought after approval is sourced, received and picked", async ({ browser }) => {
  test.setTimeout(180_000);
  const buyer = await signIn(browser, "client@demo-mining.example");
  await buyer.goto("/portal/requests/new");
  await buyer.getByLabel("Item", { exact: true }).fill("Submersible pump");
  await buyer.getByLabel("Quantity").fill("4");
  await buyer.getByLabel("City").fill("Goma");
  await buyer.getByLabel("Country").fill("Congo");
  await buyer.getByLabel(/^Drawings/).setInputFiles({ name: "spec.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 spec") });
  await buyer.getByRole("button", { name: "Send request" }).click();
  await expect(buyer.getByRole("link", { name: "spec.pdf" })).toBeVisible();
  const ref = (await buyer.getByRole("heading", { level: 1 }).innerText()).replace("Request ", "");

  // Sourcing asks a supplier and records the offer.
  const sourcing = await signIn(browser, "admin@upkip.example");
  await sourcing.goto("/ops/rfqs");
  await sourcing.getByRole("link", { name: ref }).click();
  const ask = await open(sourcing, "Request a price");
  await ask.getByLabel("Supplier").selectOption({ label: "Example Pump Works" });
  await ask.getByRole("button", { name: "Send price request" }).click();
  const offer = await open(sourcing, "Record their offer");
  await offer.getByLabel("Unit cost: Submersible pump").fill("900");
  await offer.getByRole("button", { name: "Save offer" }).click();
  await expect(sourcing.getByRole("cell", { name: "R 900.00" })).toBeVisible();

  // The editor starts from that offer; naming the supplier to the customer is blocked.
  const editor = await open(sourcing, "Prepare a quote");
  await expect(editor.getByLabel("Our unit cost, line 1")).toHaveValue("900");
  await expect(editor.getByLabel("Customer unit price, line 1")).toHaveValue("1170"); // cost plus the usual 30%
  await editor.getByLabel("Customer unit price, line 1").fill("1300");
  await editor.getByLabel("Terms shown to the customer").fill("Made by Example Pump Works.");
  await editor.getByRole("button", { name: "Save draft" }).click();
  await sourcing.getByRole("button", { name: "Submit for approval" }).click();
  await expect(sourcing.getByText(/which is private/)).toBeVisible();
  const edit = await open(sourcing, "Edit this draft");
  await edit.getByLabel("Terms shown to the customer").fill("One year warranty.");
  await edit.getByRole("button", { name: "Save draft" }).click();
  await expect(sourcing.locator("section p.pre", { hasText: "One year warranty." })).toBeVisible();
  await sourcing.getByRole("button", { name: "Submit for approval" }).click();
  await expect(sourcing.locator("header .status")).toHaveText("Pending approval");

  const manager = await signIn(browser, "admin@upkip.example");
  await manager.goto(sourcing.url());
  await manager.getByRole("button", { name: "Approve and send to customer" }).click();
  await expect(manager.locator("header .status")).toHaveText("Sent");

  await buyer.goto("/portal");
  await buyer.getByRole("link", { name: /^QUO-/ }).first().click();
  await buyer.getByRole("button", { name: "Accept quote" }).click();
  await buyer.getByRole("link", { name: /^ORD-/ }).click();
  await expect(buyer.locator('[aria-current="step"]')).toHaveText("Approved");
  const order = (await buyer.getByRole("heading", { level: 1 }).innerText()).replace("Order ", "");

  // Buy, receive, and the order becomes ready to pick.
  await sourcing.goto("/ops/orders");
  await sourcing.getByRole("link", { name: order }).click();
  await expect(sourcing.getByRole("heading", { level: 1, name: new RegExp(order) })).toBeVisible();
  // Acceptance already drafted the purchase order from the offer; a person sends it.
  await expect(async () => {
    await sourcing.reload();
    await expect(sourcing.getByRole("button", { name: "Send to supplier" })).toBeVisible({ timeout: 2000 });
  }).toPass({ timeout: 20_000 });
  await expect(sourcing.getByRole("cell", { name: "R 900.00" })).toBeVisible();
  await sourcing.getByRole("button", { name: "Send to supplier" }).click();
  await expect(sourcing.getByRole("cell", { name: "Receive", exact: true })).toBeVisible();

  const warehouse = await signIn(browser, "admin@upkip.example");
  await warehouse.goto(sourcing.url());
  const receive = await open(warehouse, "Receive goods");
  await receive.getByRole("button", { name: "Record receipt" }).click();
  await expect(warehouse.getByRole("cell", { name: "Pick", exact: true })).toBeVisible();
  await buyer.reload();
  await expect(buyer.locator('[aria-current="step"]')).toHaveText("Preparing");
  expect(await buyer.content()).not.toMatch(/Example Pump Works|900\.00/);
});
