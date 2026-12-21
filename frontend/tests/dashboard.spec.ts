import { test, expect, type Page } from "@playwright/test";
import { randomBytes } from "node:crypto";
test("authenticated support and settlement across isolated sessions", async ({
  browser,
  request,
}) => {
  const errors: string[] = [];
  const sizes = [
    [1440, 900],
    [1920, 1080],
    [1366, 768],
    [768, 1024],
    [390, 844],
  ];
  async function inspect(p: Page, name: string) {
    console.log("Inspect", name);
    await p.evaluate(() => document.fonts.ready);
    await p.waitForTimeout(280);
    const overflow = await p.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect.soft(overflow, name + " overflow").toBe(false);
    await p.screenshot({
      path: "../docs/screenshots/" + name + ".png",
      animations: "disabled",
      fullPage: true,
    });
  }
  async function login(role: string) {
    const p = await browser.newPage({
      viewport: { width: 1440, height: 900 },
      reducedMotion: "reduce",
    });
    p.on("pageerror", (e) =>
      errors.push(e.name + ": " + e.message.slice(0, 120)),
    );
    p.on("console", (m) => {
      if (["error", "warning"].includes(m.type()))
        errors.push(m.type() + ": " + m.text().slice(0, 150));
    });
    p.on("response", (r) => {
      if (r.status() >= 400)
        errors.push(r.status() + " " + new URL(r.url()).pathname);
    });
    p.setDefaultTimeout(18000);
    await p.goto("/", { timeout: 90000 });
    if (role === "customer") await inspect(p, "login");
    await p.getByLabel("Work email").fill(role + "@resolve.test");
    await p
      .getByLabel("Password", { exact: true })
      .fill(process.env["QA_" + role.toUpperCase()]!);
    await p.getByRole("button", { name: "Sign in" }).click();
    await expect(p.locator("nav")).toBeVisible();
    return p;
  }
  const go = async (p: Page, name: string) => {
    await p.locator("nav").getByRole("link", { name, exact: true }).click();
  };
  const c = await login("customer");
  await expect(c.getByText("Mechanical Keyboard").first()).toBeVisible();
  await inspect(c, "customer");
  await c.reload();
  await expect(c.locator("nav")).toBeVisible();
  await c.goto("/users");
  await expect(c.getByRole("heading", { name: /Welcome back/ })).toBeVisible();
  await expect(c.locator("nav").getByText("Users")).toHaveCount(0);
  await go(c, "Orders");
  await c.getByText("Wireless Headphones").first().click();
  await expect(c.getByText("$79.99 available")).toBeVisible();
  await inspect(c, "order");
  await c.keyboard.press("Escape");
  await go(c, "Payments");
  await expect(c.getByText("Wireless Headphones")).toBeVisible();
  await go(c, "Knowledge Base");
  await expect(c.getByText("Returns and refunds")).toBeVisible();
  await inspect(c, "knowledge");
  await c.getByText("Tool inventory").click();
  await expect(c.getByText("get_order_status")).toBeVisible();
  await go(c, "AI Assistant");
  const send = async (text: string) => {
    const box = c.getByLabel("Message", { exact: true });
    await box.fill(text);
    await box.press("Enter");
  };
  await send("Where is my order 1001?");
  await expect(c.locator(".bot").last()).toContainText("delivered");
  await send("Can I return it?");
  await expect(c.locator(".bot").last()).toContainText("return-t0-v2");
  await c.getByTitle("Execution details").click();
  await inspect(c, "assistant");
  await send("Refund order 1001 for damage.");
  await expect(c.locator(".bot").last()).toContainText(
    "Waiting for support review",
  );
  await c.getByText("View request").first().click();
  await expect(c.getByText("Order #1001 · Customer #1")).toBeVisible();
  const s = await login("support");
  await expect(s.getByText("Case details")).toBeVisible();
  await inspect(s, "inbox");
  await go(s, "Approvals");
  await s.getByRole("button", { name: "Review order 1001" }).first().click();
  await expect(s.getByRole("button", { name: "Reject" })).toBeDisabled();
  await expect(s.getByRole("button", { name: "Approve" })).toBeDisabled();
  await expect(s.getByText("Wireless Headphones")).toBeVisible();
  await inspect(s, "approval");
  await s.setViewportSize({ width: 390, height: 844 });
  await inspect(s, "approval-mobile");
  await s.setViewportSize({ width: 1440, height: 900 });
  await s
    .getByLabel("Decision reason")
    .fill("Reviewed synthetic delivery and payment evidence");
  await s.getByRole("button", { name: "Approve" }).click();
  const confirm = s.getByRole("button", { name: "Confirm", exact: true });
  await confirm.click();
  await expect(s.getByText(/^Receipt #/)).toBeVisible();
  await expect(s.getByRole("button", { name: "Approve" })).toHaveCount(0);
  await expect(c.getByText(/^Receipt #/)).toBeVisible();
  await c.reload();
  await expect(c.getByText(/^Receipt #/)).toBeVisible();
  await inspect(c, "receipt");
  const proof = await (
    await request.get("http://127.0.0.1:8193/__qa/proof")
  ).json();
  expect(proof).toEqual({
    requests: 1,
    refunds: 1,
    operations: 1,
    events: 1,
    refunded: "79.99",
  });
  const m = await login("manager");
  await expect(m.getByText(/Receipt #/).first()).toBeVisible();
  await inspect(m, "manager");
  await go(m, "Analytics");
  await expect(m.getByText(/Approved value.*79.99/)).toBeVisible();
  await expect(m.getByText(/No live model requests recorded/)).toBeVisible();
  await inspect(m, "analytics");
  await m.setViewportSize({ width: 390, height: 844 });
  await inspect(m, "analytics-mobile");
  await m.setViewportSize({ width: 1440, height: 900 });
  await go(m, "Agent Activity");
  await expect(m.getByText(/No live model requests recorded/)).toBeVisible();
  await m.locator("tbody button").first().click();
  await expect(m.getByText("Recorded steps")).toBeVisible();
  await inspect(m, "activity");
  await m.keyboard.press("Escape");
  await go(m, "Audit Logs");
  await expect(m.getByText(/Receipt #/).first()).toBeVisible();
  const a = await login("administrator");
  await go(a, "Users");
  await expect(a.getByText("customer@resolve.test")).toBeVisible();
  await inspect(a, "admin");
  await expect(a.locator("nav").getByText("Approvals")).toHaveCount(0);
  await a.getByText("Add user").click();
  await a.getByLabel("Email", { exact: true }).fill("reviewer@resolve.test");
  await a.getByLabel(/Initial password/).fill(randomBytes(24).toString("hex"));
  await a.getByText("Create account").click();
  await a.getByText("reviewer@resolve.test").click();
  await a.getByRole("button", { name: "Disable account", exact: true }).click();
  await a.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(a.getByText("Disabled", { exact: true })).toBeVisible();
  await go(a, "Audit Logs");
  await expect(a.getByText("account.disabled")).toBeVisible();
  await c.keyboard.press("Escape");
  await go(c, "Settings");
  await c.getByRole("button", { name: "Dark theme" }).last().click();
  await expect(c.locator("html")).toHaveAttribute("data-theme", "dark");
  await inspect(c, "settings-dark");
  for (const [width, height] of sizes) {
    await c.setViewportSize({ width, height });
    await c.goto("/");
    await expect(c.getByText("Recent orders")).toBeVisible();
    await inspect(c, "dashboard-" + width);
  }
  await c.getByLabel("Open menu").click();
  await inspect(c, "mobile-menu");
  await go(c, "AI Assistant");
  await expect(c.getByLabel("Send message")).toBeVisible();
  await inspect(c, "assistant-mobile");
  await c.getByLabel("Open menu").click();
  await c.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(c.getByRole("button", { name: "Sign in" })).toBeVisible();
  console.log([...new Set(errors)]);
  expect([...new Set(errors)]).toEqual([]);
  for (const p of [a, c, m, s]) await p.context().close();
});
