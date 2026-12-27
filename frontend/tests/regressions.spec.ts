import { expect, test, type Page } from "@playwright/test";

async function customer(page: Page) {
  await page.goto("/");
  await page.getByLabel("Work email").fill("customer@resolve.test");
  await page
    .getByLabel("Password", { exact: true })
    .fill(process.env.QA_CUSTOMER!);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator("nav")).toBeVisible();
}

test("a written dollar amount opens customer confirmation in one turn", async ({
  page,
}) => {
  await customer(page);
  await page.goto("/assistant");
  const box = page.getByLabel("Message", { exact: true });
  await box.fill("Refund order 1009 for ten dollars");
  await box.press("Enter");
  const answer = page.locator(".bot").last();
  await expect(answer).toContainText("10.00 USD");
  await expect(answer).toContainText("confirm or cancel");
  await page.getByText("View request").first().click();
  await expect(page.getByText("Order #1009 · Customer #1")).toBeVisible();
  await expect(page.getByRole("heading", { name: "$10.00" })).toBeVisible();
  await page.getByLabel("Decision reason").fill("Review before confirming");
  await expect(
    page.getByRole("button", { name: "Confirm", exact: true }),
  ).toBeEnabled();
});

test("refund validation and corrected submission preserve only identical retry keys", async ({
  page,
}) => {
  await customer(page);
  await page.goto("/orders?id=1006");
  const amount = page.getByPlaceholder(/Full balance/);
  const submit = page.getByRole("button", { name: "Submit request" });
  await page.getByPlaceholder("Describe the issue").fill("Damaged parcel");
  for (const invalid of ["0", "999999", "1.001"]) {
    await amount.fill(invalid);
    await expect(submit).toBeDisabled();
    await expect(page.getByText(/Enter a positive amount/)).toBeVisible();
  }
  const keys: string[] = [];
  await page.route("**/v1/mock/refunds", async (route) => {
    keys.push(route.request().headers()["idempotency-key"]);
    // Simulate a definitive business refusal twice, then submit to FastAPI.
    if (keys.length <= 2) return route.fulfill({ json: { approval_id: null } });
    await route.continue();
  });
  await amount.fill("11");
  for (let i = 0; i < 2; i++) {
    await submit.click();
    await page.getByRole("button", { name: "Confirm", exact: true }).click();
    await expect(page.getByText(/No proposal created/)).toBeVisible();
    await page.getByRole("button", { name: "Back", exact: true }).click();
  }
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toEqual(keys[0]);
  await amount.fill("12");
  await submit.click();
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await expect(page).toHaveURL(/approvals\?id=/);
  expect(keys[2]).toBeTruthy();
  expect(keys[2]).not.toEqual(keys[0]);
});

test("chat cancels a staff review and confirms an eligible refund inline", async ({
  page,
}) => {
  await customer(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/assistant");
  const input = page.getByLabel("Message", { exact: true });
  const reply = page.locator(".bot").last();
  await input.fill("Refund $30 for order 1006");
  await input.press("Enter");
  await expect(reply).toContainText("Waiting for support review");
  const cancel = reply.getByRole("button", { name: "Cancel refund" });
  await expect(cancel).toBeEnabled();
  await expect(reply.getByRole("button", { name: /Confirm/ })).toHaveCount(0);
  await cancel.click();
  await expect(reply).toContainText("No refund was issued.");
  await expect(reply.locator(".badge")).toContainText("Cancelled");
  await expect(cancel).toHaveCount(0);
  await expect(page).toHaveURL(/\/assistant\?id=/);

  await input.fill("Refund order 1009 for eight dollars");
  await input.press("Enter");
  const confirm = reply.getByRole("button", { name: "Confirm $8.00 refund" });
  await expect(confirm).toBeEnabled();
  await expect(cancel).toBeEnabled();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth + 1,
    ),
  ).toBe(true);
  await page.reload();
  await expect(confirm).toBeEnabled();
  await confirm.click();
  await expect(reply).toContainText("completed for 8.00 USD");
  await expect(reply.getByText("View receipt", { exact: false })).toBeVisible();
  await expect(
    reply.getByRole("group", { name: /Refund for order/ }),
  ).toHaveCount(0);
  await expect(page).toHaveURL(/\/assistant\?id=/);
  await page.reload();
  await expect(reply).toContainText("completed for 8.00 USD");
  await expect(
    page.getByRole("button", { name: /Confirm .* refund|Cancel refund/ }),
  ).toHaveCount(0);
});

test("typed yes and no act only on the latest refund prompt", async ({
  page,
}) => {
  await customer(page);
  await page.goto("/assistant");
  const input = page.getByLabel("Message", { exact: true });
  const latest = page.locator(".bot").last();
  const hint = page.locator(".refundHint");
  const send = async (text: string) => {
    await input.fill(text);
    await input.press("Enter");
  };
  const decisions: string[] = [];
  page.on("request", (req) => {
    if (req.url().endsWith("/reply")) decisions.push(req.postDataJSON().answer);
  });
  await send("Refund $27 for order 1006");
  await expect(hint).toContainText("Reply no to cancel");
  await send("yes");
  await expect(page.getByText(/This action is unavailable/)).toBeVisible();
  await expect(latest).toContainText("Waiting for support review");
  await send("NO.");
  await expect(latest).toContainText("No refund was issued");
  await expect(hint).toHaveCount(0);
  await send("Refund $4 for order 1009");
  await expect(hint).toContainText("Reply yes to confirm or no to cancel");
  await send("yes if possible");
  await expect(page.getByText(/No action taken/)).toBeVisible();
  await expect(
    latest.getByRole("button", { name: "Confirm $4.00 refund" }),
  ).toBeEnabled();
  await send("Yes!");
  await expect(latest).toContainText("completed for 4.00 USD");
  await expect(hint).toHaveCount(0);
  await send("yes");
  await expect(page.getByText(/No current refund prompt/)).toBeVisible();
  expect(decisions).toEqual(["no", "yes"]);
  await page.reload();
  await expect(latest).toContainText("completed for 4.00 USD");
});

test("natural replies use the same refund safeguards as yes and no", async ({
  page,
}) => {
  await customer(page);
  await page.goto("/assistant");
  const input = page.getByLabel("Message", { exact: true });
  const hint = page.locator(".refundHint");
  const latest = page.locator(".bot").last();
  const decisions: string[] = [];
  page.on("request", (req) => {
    if (req.url().endsWith("/reply")) decisions.push(req.postDataJSON().answer);
  });
  async function send(text: string) {
    await input.fill(text);
    await input.press("Enter");
  }
  await send("Refund $26 for order 1006");
  await expect(hint).toContainText("Reply no to cancel");
  await send("go ahead");
  await expect(page.getByText(/This action is unavailable/)).toBeVisible();
  await send("No, thanks!");
  await expect(latest).toContainText("No refund was issued");
  await expect(hint).toHaveCount(0);
  for (const [amount, answer] of [
    ["2", "cancel it"],
    ["3", "Yes please"],
    ["5", "Go ahead!"],
  ]) {
    await send("Refund $" + amount + " for order 1006");
    await expect(hint).toContainText("Reply yes to confirm or no to cancel");
    if (answer === "cancel it") {
      await send("go ahead if possible");
      await expect(page.getByText(/No action taken/)).toBeVisible();
      await expect(hint).toBeVisible();
    }
    await send(answer);
    await expect(latest).toContainText(
      answer === "cancel it"
        ? "No refund was issued"
        : "completed for " + amount + ".00 USD",
    );
    await expect(hint).toHaveCount(0);
  }
  await send("yes please");
  await expect(page.getByText(/No current refund prompt/)).toBeVisible();
  expect(decisions).toEqual(["no", "no", "yes", "yes"]);
});

test("chat remembers the order and replaces the proposal before a decision", async ({
  page,
}) => {
  await customer(page);
  await page.goto("/assistant");
  const input = page.getByLabel("Message", { exact: true });
  const latest = page.locator(".bot").last();
  const send = async (text: string) => {
    await input.fill(text);
    await input.press("Enter");
  };
  await send("I want a refund for order 1006");
  await expect(latest).toContainText("exact USD amount");
  await send("no thanks");
  await expect(latest).toContainText("draft cancelled");
  await send("I need a refund for order 1006");
  await expect(latest).toContainText("exact USD amount");
  await send("two dollars");
  await expect(latest).toContainText("2.00 USD");
  await send("actually make it three");
  await expect(latest).toContainText("3.00 USD");
  await expect(
    page.getByRole("button", { name: "Confirm $2.00 refund" }),
  ).toHaveCount(0);
  await expect(page.locator(".refundHint")).toContainText("Reply yes");
  await send("no");
  await expect(latest).toContainText("No refund was issued");
  await send("yes");
  await expect(page.getByText(/No current refund prompt/)).toBeVisible();
});

test("refund size, stray details and conflicting orders keep only explicit choices", async ({
  page,
}) => {
  await customer(page);
  await page.goto("/assistant");
  const input = page.getByLabel("Message", { exact: true });
  const latest = page.locator(".bot").last();
  async function ask(text: string, expected: string) {
    await input.fill(text);
    await input.press("Enter");
    await expect(latest).toContainText(expected);
  }
  await ask("Refund order 1006", "full or partial");
  await expect(page.locator(".refundHint")).toHaveCount(0);
  await ask(
    "partial",
    "What exact USD amount should I request for order 1006?",
  );
  await ask("Never mind", "draft cancelled");
  await ask("ten dollars", "What would you like to do with $10.00");
  await expect(latest).not.toContainText("Support ticket");
  await page.getByRole("button", { name: "New conversation" }).click();
  await ask("1001", "What would you like to do with order 1001");
  await ask("I want a refund for order 1001", "exact USD amount");
  await ask(
    "1006 and two dollars",
    "Which order should I use for the $2.00 refund?",
  );
  await ask("1006", "refund requested for 2.00 USD");
  await expect(latest).toContainText("Order 1006");
  await expect(page.locator(".refundHint")).toContainText("Reply yes");
  await ask("No, I’ve changed my mind.", "No refund was issued");
  await expect(latest).not.toContainText("..");
});

test("a failed correction links to the original request without accepting a stale yes", async ({
  page,
}) => {
  await customer(page);
  await page.goto("/assistant");
  const input = page.getByLabel("Message", { exact: true });
  const send = async (text: string) => {
    await input.fill(text);
    await input.press("Enter");
  };
  await send("Refund $1 for order 1006");
  await expect(page.locator(".refundHint")).toContainText("Reply yes");
  await send("use order 1013 instead");
  const panel = page.getByRole("group", {
    name: "Original refund for order #1006",
  });
  await expect(panel).toContainText("$1.00");
  await expect(
    panel.getByRole("link", { name: "View original request" }),
  ).toHaveAttribute("href", /approvals\?id=/);
  await expect(panel.getByRole("button", { name: /Confirm/ })).toHaveCount(0);
  await send("Yes, that sounds good");
  await expect(page.getByText(/No current refund prompt/)).toBeVisible();
  await panel.getByRole("button", { name: "Cancel original request" }).click();
  await expect(panel.locator(".badge")).toContainText("Cancelled");
  await page.reload();
  await expect(panel.locator(".badge")).toContainText("Cancelled");
  await expect(panel.getByRole("button")).toHaveCount(0);
});

test("a qualified answer stays pending and a clear natural reply confirms once", async ({
  page,
}) => {
  await customer(page);
  await page.goto("/assistant");
  const input = page.getByLabel("Message", { exact: true });
  const send = async (text: string) => {
    await input.fill(text);
    await input.press("Enter");
  };
  await send("Refund $1.25 for order 1006");
  await expect(page.locator(".refundHint")).toContainText("Reply yes");
  await send("Sure, but only if it is free");
  await expect(page.getByText(/No action taken/)).toBeVisible();
  await expect(page.locator(".refundHint")).toBeVisible();
  await send("Sure, please proceed with the refund.");
  await expect(page.locator(".bot").last()).toContainText(
    "completed for 1.25 USD",
  );
  await send("Yes, that sounds good");
  await expect(page.getByText(/No current refund prompt/)).toBeVisible();
});

test("knowledge search sends literal text and resets pagination", async ({
  page,
}) => {
  await customer(page);
  await page.route("**/v1/articles?*", async (route) => {
    const p = new URL(route.request().url()).searchParams;
    const offset = Number(p.get("offset"));
    const search = p.get("search");
    const titles = search
      ? search === "orchard & 10%" && offset === 0
        ? ["Orchard & 10%"]
        : []
      : Array.from({ length: 25 }, (_, i) => "Notice " + (offset + i));
    await route.fulfill({
      json: titles.map((title, i) => ({
        id: String(i),
        title,
        version: 1,
        body: "Details",
        stage: "published",
      })),
    });
  });
  await page.goto("/knowledge");
  await page.getByText("Next editions").click();
  await expect(page.getByText("Previous editions")).toBeVisible();
  await page.getByPlaceholder("Search documents").fill("orchard & 10%");
  await expect(page.getByText("Orchard & 10%", { exact: true })).toBeVisible();
  await expect(page.getByText("Previous editions")).toHaveCount(0);
});
