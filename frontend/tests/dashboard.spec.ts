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
      path:
        (process.env.QA_SCREENSHOTS || "../docs/screenshots") +
        "/" +
        name +
        ".png",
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
  await send("Full refund order 1001 for damage.");
  await expect(c.locator(".bot").last()).toContainText(
    "Waiting for support review",
  );
  await c.getByText("View request").first().click();
  await expect(c.getByText("Order #1001 · Customer #1")).toBeVisible();
  const s = await login("support");
  await expect(s.getByText("Case details")).toBeVisible();
  await inspect(s, "inbox");
  // Phase 1 inbox workflow: select customer 1's order #1004 ticket (so customer can verify isolation & reopen)
  await s.getByLabel("Search tickets").fill("1004");
  await s.locator(".ticketList .case").first().click();
  await expect(s.getByText("Order #1004").first()).toBeVisible();
  await s.getByLabel("Ticket priority").selectOption("urgent");
  await s.getByRole("button", { name: "Save priority" }).click();
  await expect(s.locator(".badge.urgent").first()).toBeVisible();
  const supportEmail = "support@resolve.test";
  await s
    .getByLabel("Ticket assignee")
    .selectOption({ label: supportEmail + " (Support)" });
  await s.getByRole("button", { name: "Save assignee" }).click();
  await expect(s.locator("dl").getByText(supportEmail)).toBeVisible();
  await s.getByRole("button", { name: "Internal note (staff only)" }).click();
  const internalText = "Staff-only triage note XYZ-77";
  await s.getByLabel("Internal note (hidden from customer)").fill(internalText);
  await s.getByRole("button", { name: "Add internal note" }).click();
  await expect(s.getByText(internalText)).toBeVisible();
  await expect(
    s.locator("dl").getByText("Pending", { exact: true }),
  ).toBeVisible();
  await s.getByRole("button", { name: "Public reply" }).click();
  const publicText = "We received your ticket and are checking now.";
  await s.getByLabel("Reply to ticket").fill(publicText);
  await s.getByRole("button", { name: "Send reply" }).click();
  await expect(s.getByText(publicText)).toBeVisible();
  await expect(
    s.locator("dl").getByText("Pending", { exact: true }),
  ).toHaveCount(0);
  await s.getByRole("button", { name: "Resolve ticket" }).click();
  await s.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(s.locator(".badge.closed").first()).toBeVisible();
  // Manual SLA due date set in the past -> overdue check, then reset to default
  await s.getByLabel("SLA due date").fill("2025-01-01T10:00");
  await s.getByRole("button", { name: "Save SLA" }).click();
  await expect(s.getByText("(manual)")).toBeVisible();
  await s.getByRole("button", { name: "Reset SLA to default" }).click();
  await expect(s.getByText("(default)")).toBeVisible();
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
  // Customer verifies public reply is visible, internal note & staff controls are hidden, and replying reopens ticket
  await c.keyboard.press("Escape");
  await c.getByRole("button", { name: /Notifications/ }).click();
  const notices = c.getByRole("dialog", { name: "Notifications" });
  await expect(notices.getByText(/Refund approved/)).toBeVisible();
  await expect(notices.getByText(/Ticket escalated/).first()).toBeVisible();
  await expect(notices.getByText(internalText)).toHaveCount(0);
  await c.keyboard.press("Escape");
  await go(c, "Support Inbox");
  await c.getByLabel("Search tickets").fill("1004");
  await c.locator(".ticketList .case").first().click();
  await expect(c.getByText(publicText)).toBeVisible();
  await expect(c.getByText(internalText)).toHaveCount(0);
  await expect(
    c.getByRole("button", { name: "Internal note (staff only)" }),
  ).toHaveCount(0);
  await expect(c.getByLabel("Ticket assignee")).toHaveCount(0);
  await expect(c.getByLabel("Ticket priority")).toHaveCount(0);
  await expect(
    c.getByText("Sending a reply will reopen this resolved ticket."),
  ).toBeVisible();
  const customerFollowup = "Thanks, please confirm when it ships.";
  await c.getByLabel("Reply to ticket").fill(customerFollowup);
  await c.getByRole("button", { name: "Send reply" }).click();
  await expect(c.getByText(customerFollowup)).toBeVisible();
  await expect(c.locator(".panel .badge.open").first()).toBeVisible();
  const proof = await (
    await request.get("http://127.0.0.1:8193/__qa/proof")
  ).json();
  expect(proof).toEqual({
    requests: 1,
    refunds: 1,
    operations: 1,
    messages: 3,
    total_operations: 4,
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

test("shows clear login error on invalid credentials", async ({ page }) => {
  await page.goto("/", { timeout: 90000 });
  await page.getByLabel("Work email").fill("customer@resolve.test");
  await page
    .getByLabel("Password", { exact: true })
    .fill("incorrect-password-12345");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("alert")).toContainText(
    "Invalid email, password, or workspace ID.",
  );
});

test("customer claims, protected actions and synthetic cancellation", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByLabel("Work email").fill("customer@resolve.test");
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.QA_CUSTOMER!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator("nav")).toBeVisible();
  await page.goto("/inbox");
  await page.getByRole("button", { name: "Open a ticket" }).click();
  await page
    .getByLabel("Subject", { exact: true })
    .fill("New shipping question");
  await page
    .getByLabel("Describe the issue")
    .fill("Can I collect the package?");
  await page.getByRole("button", { name: "Submit ticket" }).click();
  await expect(
    page.getByText("Can I collect the package?").first(),
  ).toBeVisible();
  await page.goto("/orders?id=1006");
  await page.getByText("Return or replace", { exact: true }).click();
  await expect(page.getByRole("button", { name: "Cancel order" })).toHaveCount(
    0,
  );
  await page.getByLabel("Request type").selectOption("replacement");
  await page.getByLabel("Describe the issue").fill("Cracked housing");
  await page.getByLabel("Damage photo").setInputFiles({
    name: "damage.png",
    mimeType: "image/png",
    buffer: await page.screenshot({
      clip: { x: 0, y: 0, width: 32, height: 32 },
    }),
  });
  await page.getByRole("button", { name: "Submit ticket" }).click();
  const download = page.waitForEvent("download");
  await page.getByText("Download damage photo").click();
  expect((await download).suggestedFilename()).toMatch(/damage-\d+.jpg/);
  await page.goto("/orders?id=1003");
  await page.getByRole("button", { name: "Cancel order" }).click();
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(
    page.getByRole("dialog").getByText("Cancelled").first(),
  ).toBeVisible();
  await page.goto("/users");
  await expect(
    page.getByRole("heading", { name: /Welcome back/ }),
  ).toBeVisible();
});

test("local signup prompt and scoped workspace publishing", async ({
  browser,
}) => {
  const member = await browser.newPage();
  const manager = await browser.newPage();
  try {
    await member.goto("/");
    await member.getByText("Create customer account", { exact: true }).click();
    await member.getByLabel("Account email").fill("reader@resolve.test");
    await member.getByText("Send code", { exact: true }).click();
    await expect(member.getByLabel("Verification code")).toBeVisible();
    await member.keyboard.press("Escape");
    for (const [role, p] of [
      ["customer", member],
      ["manager", manager],
    ] as const) {
      await p.goto("/");
      await p.getByLabel("Work email").fill(role + "@resolve.test");
      await p
        .getByLabel("Password", { exact: true })
        .fill(process.env["QA_" + role.toUpperCase()]!);
      await p.getByRole("button", { name: "Sign in" }).click();
      await expect(p.locator("nav")).toBeVisible();
      await p.goto("/knowledge");
    }
    await manager.getByText("New article", { exact: true }).click();
    await manager.getByLabel("Article title").fill("Store opening hours");
    await manager.getByLabel("Upload text or Markdown").setInputFiles({
      name: "hours.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("We open at nine."),
    });
    await expect(manager.getByLabel("Article content")).toHaveValue(
      "We open at nine.",
    );
    await manager.getByText("Save draft").click();
    await manager.getByText("Store opening hours").click();
    await manager.getByRole("button", { name: "Publish", exact: true }).click();
    await manager.getByRole("button", { name: "Confirm", exact: true }).click();
    await expect(manager.getByText("Published", { exact: true })).toBeVisible();
    await member.reload();
    await member.getByText("Store opening hours").click();
    await expect(member.getByText("We open at nine.")).toBeVisible();
    await expect(member.getByText("Edit article")).toHaveCount(0);
    await expect(member.getByText("New article")).toHaveCount(0);
  } finally {
    await member.context().close();
    await manager.context().close();
  }
});

test("mobile streamed chat, soft delete and restricted notifications", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByLabel("Work email").fill("customer@resolve.test");
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.QA_CUSTOMER!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByLabel("Account menu")).toBeVisible();
  await page.goto("/assistant");
  const box = page.getByLabel("Message", { exact: true });
  await box.fill("Where is order 1001?");
  const response = page.waitForResponse((r) =>
    r.url().endsWith("/chat/stream"),
  );
  await box.press("Enter");
  expect((await response).headers()["content-type"]).toContain(
    "application/x-ndjson",
  );
  await expect(page.locator(".bot").last()).toContainText("delivered");
  await box.fill("Can I still cancel that one?");
  await box.press("Enter");
  await expect(page.locator(".bot").last()).toContainText(
    "No cancellation was performed",
  );
  const manage = page.getByLabel("Manage conversation", { exact: true });
  await manage.click();
  await page.getByLabel("Conversation name").fill("Shipment check");
  await page.getByText("Save name").click();
  await expect(page.getByText("Conversation renamed")).toBeVisible();
  for (const width of [390, 768]) {
    await page.setViewportSize({ width, height: 844 });
    await page.getByRole("button", { name: /Notifications/ }).click();
    await expect(
      page.getByRole("dialog", { name: "Notifications" }),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.keyboard.press("Escape");
  }
  await manage.click();
  page.once("dialog", (d) => d.accept());
  await page.getByText("Remove conversation").click();
  await expect(page.getByText("Conversation removed")).toBeVisible();
  await page.getByLabel("Conversation history").click();
  await expect(page.getByText("Shipment check")).toHaveCount(0);
});
