// Run against the local Vite frontend (or set SCM_BASE_URL for another server).
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

async function main() {
  const base = process.env.SCM_BASE_URL || "http://127.0.0.1:5173";
  const browser = await chromium.launch({
    headless: true,
    ...(process.platform === "win32" ? { channel: "chrome" } : {}),
  });
  const context = await browser.newContext({
    viewport: { width: 1365, height: 900 },
  });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  let polls = 0;
  page.on("request", (request) => {
    if (request.method() === "GET" && request.url().includes("/messages?"))
      polls += 1;
  });
  const getSession = () =>
    page.evaluate(() =>
      JSON.parse(sessionStorage.getItem("careconnect.scm.session")),
    );
  const waitCount = (count) =>
    page.waitForFunction(
      (expected) => document.querySelectorAll(".message").length === expected,
      count,
      { timeout: 20000 },
    );
  try {
    await page.goto(base);
    await page.getByRole("button", { name: "Tạo phiên", exact: true }).click();
    await page.getByRole("heading", { name: "Kết nối đã sẵn sàng" }).waitFor();
    await page
      .getByRole("textbox", { name: "Tin nhắn", exact: true })
      .fill("Xin chào từ trình duyệt");
    await page.getByRole("button", { name: "Gửi", exact: false }).click();
    await waitCount(2);
    console.log(
      "PASS: create session, send message, receive fixed reply through polling",
    );

    await page
      .getByRole("button", { name: "Đóng cửa sổ chat", exact: true })
      .click();
    await page.waitForTimeout(150);
    const before = polls;
    await page.waitForTimeout(3200);
    assert.equal(polls, before, "Polling must stop while chat is closed");
    const resumed = page.waitForRequest(
      (request) =>
        request.method() === "GET" && request.url().includes("/messages?"),
    );
    await page
      .getByRole("button", { name: "Mở cửa sổ chat", exact: true })
      .first()
      .click();
    await resumed;
    await waitCount(2);
    console.log(
      "PASS: closing pauses polling, reopening resumes without duplicate messages",
    );

    await context.setOffline(true);
    await page
      .getByText("Mất kết nối · đang thử lại", { exact: true })
      .waitFor({ timeout: 20000 });
    await context.setOffline(false);
    await page
      .getByText("Đang kết nối", { exact: true })
      .waitFor({ timeout: 20000 });
    await waitCount(2);
    console.log("PASS: network interruption recovers automatically");

    let lostResponse = false;
    await page.route("**/api/v1/conversations/*/messages", async (route) => {
      if (route.request().method() === "POST" && !lostResponse) {
        lostResponse = true;
        const result = await route.fetch();
        assert.equal(result.status(), 200);
        await route.abort("failed"); // Server committed, but browser cannot see acknowledgement.
      } else await route.continue();
    });
    await page
      .getByRole("textbox", { name: "Tin nhắn", exact: true })
      .fill("Kiểm tra gửi lại an toàn");
    await page.getByRole("button", { name: "Gửi", exact: false }).click();
    await page.getByRole("alert").waitFor();
    await page.getByRole("button", { name: "Gửi lại", exact: false }).click();
    await page.waitForFunction(
      () => !document.querySelector("#message").disabled,
    );
    await waitCount(4);
    await page.unroute("**/api/v1/conversations/*/messages");
    console.log(
      "PASS: lost POST response can be retried without duplicating customer or assistant messages",
    );

    const session = await getSession();
    const another = await context.request.post(`${base}/api/v1/conversations`);
    assert.equal(another.status(), 201);
    const otherSession = await another.json();
    const forbidden = await context.request.get(
      `${base}/api/v1/conversations/${session.conversation_id}/messages`,
      {
        headers: { Authorization: `Bearer ${otherSession.session_token}` },
      },
    );
    assert.equal(forbidden.status(), 403);
    const unauthenticated = await context.request.get(
      `${base}/api/v1/conversations/${session.conversation_id}/state`,
    );
    assert.equal(unauthenticated.status(), 401);
    const ownMessages = await context.request.get(
      `${base}/api/v1/conversations/${session.conversation_id}/messages`,
      {
        headers: { Authorization: `Bearer ${session.session_token}` },
      },
    );
    assert.equal((await ownMessages.json()).messages.length, 4);
    assert.equal(ownMessages.headers()["cache-control"], "no-store");
    console.log(
      "PASS: session isolation, missing-token rejection, no-store headers and message count",
    );

    await page.reload();
    await waitCount(4);
    assert.equal((await getSession()).conversation_id, session.conversation_id);
    console.log("PASS: reload restores session and transcript");
    const output = path.resolve(__dirname, "../test-results");
    fs.mkdirSync(output, { recursive: true });
    await page.screenshot({
      path: path.join(output, "scm-desktop.png"),
      fullPage: true,
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(150);
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      "Mobile layout must not overflow",
    );
    await page.screenshot({
      path: path.join(output, "scm-mobile.png"),
      fullPage: true,
    });
    assert.deepEqual(errors, [], "No unhandled browser errors");
    console.log("PASS: mobile layout and no unhandled browser errors");
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
