// Real local backend + Gemini. Never logs session tokens.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

async function main() {
  const base = process.env.SCM_BASE_URL || 'http://127.0.0.1:5173';
  const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'chrome' } : {}) });
  const context = await browser.newContext({ viewport: { width: 1365, height: 950 } });
  const page = await context.newPage();
  const errors = [], checks = [];
  page.on('pageerror', error => errors.push(error.message));
  let polls = 0;
  page.on('request', request => { if (request.method() === 'GET' && request.url().includes('/messages?')) polls++; });
  const getSession = () => page.evaluate(() => JSON.parse(sessionStorage.getItem('careconnect.scm.session')));
  const waitMessages = count => page.waitForFunction(expected => document.querySelectorAll('.message').length === expected, count, { timeout: 130000 });
  try {
    await page.goto(base);
    await page.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
    await page.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
    await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill('Tôi gửi yêu cầu đặt lịch qua chat thì lịch đã được xác nhận chưa?');
    await page.getByRole('button', { name: 'Gửi', exact: true }).click();
    await waitMessages(2);
    assert(await page.locator('.message.assistant .sources details').count() > 0);
    await page.locator('.message.assistant .sources summary').first().click();
    assert(await page.locator('.sources details[open] p').first().isVisible());
    checks.push('real_rag_answer_and_expandable_sources');
    await page.getByRole('button', { name: 'Đóng cửa sổ chat', exact: true }).click();
    await page.waitForTimeout(200);
    const before = polls;
    await page.waitForTimeout(3000);
    assert.equal(polls, before);
    await page.getByRole('button', { name: 'Mở cửa sổ chat', exact: true }).first().click();
    await waitMessages(2);
    checks.push('close_reopen_polling_without_duplicate');
    await context.setOffline(true);
    await page.getByText('Mất kết nối · đang thử lại', { exact: true }).waitFor({ timeout: 25000 });
    await context.setOffline(false);
    await page.getByText('Đang kết nối', { exact: true }).waitFor({ timeout: 25000 });
    checks.push('offline_recovery');
    let dropped = false, droppedResolve;
    const committedButLost = new Promise(resolve => { droppedResolve = resolve; });
    await page.route('**/api/v1/chat', async route => {
      if (route.request().method() !== 'POST' || dropped) return route.continue();
      const response = await route.fetch({ timeout: 125000 });
      if (response.status() !== 200) return route.fulfill({ response });
      dropped = true;
      await route.abort('failed');
      droppedResolve();
    });
    await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill('Giá khám tổng quát ban đầu ở chi nhánh Trung Tâm là bao nhiêu?');
    await page.getByRole('button', { name: 'Gửi', exact: true }).click();
    let deadline;
    try {
      await Promise.race([committedButLost, new Promise((_, reject) => { deadline = setTimeout(() => reject(new Error('No committed response to drop')), 130000); })]);
    } finally { clearTimeout(deadline); }
    await page.reload();
    await waitMessages(4);
    await page.waitForFunction(() => !document.querySelector('#message').disabled);
    assert.equal(await page.evaluate(() => sessionStorage.getItem('careconnect.rag.pending')), null);
    assert.equal(await page.locator('.message.assistant').count(), 2);
    checks.push('lost_ack_reload_recovers_pending_id_and_single_reply');
    await page.unroute('**/api/v1/chat');
    const session = await getSession();
    const another = await context.request.post(`${base}/api/v1/conversations`);
    assert.equal(another.status(), 201);
    const other = await another.json();
    const forbidden = await context.request.get(`${base}/api/v1/conversations/${session.conversation_id}/messages`, { headers: { Authorization: `Bearer ${other.session_token}` } });
    assert.equal(forbidden.status(), 403);
    const missing = await context.request.post(`${base}/api/v1/chat`, { data: { conversation_id: session.conversation_id, client_message_id: '00000000-0000-0000-0000-000000000001', content: 'Q' } });
    assert.equal(missing.status(), 401);
    checks.push('session_isolation_and_missing_token');
    await page.reload();
    await waitMessages(4);
    assert(await page.locator('.message.assistant .sources details').count() > 0);
    await page.locator('.sources summary').last().click();
    const output = path.resolve(__dirname, '../test-results');
    fs.mkdirSync(output, { recursive: true });
    await page.screenshot({ path: path.join(output, 'rag-desktop.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.waitForTimeout(200);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: path.join(output, 'rag-mobile.png'), fullPage: true });
    checks.push('durable_sources_reload_and_mobile_layout');
    assert.deepEqual(errors, []);
    fs.writeFileSync(path.resolve(__dirname, '../../reports/rag_e2e_m2.2.json'), JSON.stringify({ status: 'passed', checks, browser_errors: errors }, null, 2));
    console.log(JSON.stringify({ status: 'passed', checks }, null, 2));
  } finally { await browser.close(); }
}
main().catch(error => { console.error(error.message); process.exitCode = 1; });
