// Real browser/API + Gemini; report deliberately excludes tokens and raw network headers.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');

async function main() {
  const base = process.env.SCM_BASE_URL || 'http://127.0.0.1:5173';
  const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'chrome' } : {}) });
  const context = await browser.newContext({ viewport: { width: 1365, height: 950 } });
  const page = await context.newPage();
  const checks = [], errors = [];
  page.on('pageerror', error => errors.push(error.message));
  async function send(target, text, count) {
    await target.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill(text);
    const response = target.waitForResponse(x => x.url().endsWith('/api/v1/chat') && x.request().method() === 'POST', { timeout: 155000 });
    await target.getByRole('button', { name: 'Gửi', exact: true }).click();
    const reply = await response;
    assert.equal(reply.status(), 200);
    const body = await reply.json();
    await target.waitForFunction(expected => document.querySelectorAll('.message').length === expected, count, { timeout: 155000 });
    return body;
  }
  try {
    await page.goto(base);
    await page.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
    await page.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
    const first = await send(page, 'Giá khám tổng quát tại Trung Tâm?', 2);
    assert.equal(first.engine, 'query_understanding_v1');
    assert.match(first.answer, /180[.,]000/);
    assert(await page.locator('.sources details').count() > 0);
    checks.push('real_first_turn_price_and_sources');
    await page.reload();
    await page.waitForFunction(() => document.querySelectorAll('.message').length === 2);
    const second = await send(page, 'Còn ở Ven Sông?', 4);
    assert.equal(second.understanding.slots.branch.value, 'BR002');
    assert.equal(second.understanding.slots.service.value, 'SVC001');
    assert.match(second.answer, /190[.,]000/);
    checks.push('server_history_survives_reload_and_resolves_followup');
    const handoff = await send(page, 'Tôi cần nói chuyện với người hỗ trợ ngay.', 6);
    assert.equal(handoff.action, 'HUMAN_HANDOFF');
    assert.equal(handoff.diagnostics.executions.length, 0);
    await page.getByText('Cần nhân viên hỗ trợ', { exact: true }).waitFor();
    checks.push('handoff_action_without_false_transfer_confirmation');
    const other = await context.newPage();
    await other.goto(base);
    await other.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
    await other.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
    const unknown = await send(other, 'Giá bao nhiêu?', 2);
    assert.equal(unknown.action, 'ASK_FOLLOW_UP');
    assert(unknown.understanding.missing.includes('service'));
    assert.equal(unknown.sources.length, 0);
    checks.push('second_tab_does_not_inherit_first_tab_service');
    await other.close();
    await page.reload();
    await page.waitForFunction(() => document.querySelectorAll('.message').length === 6);
    assert.equal(await page.locator('.message.assistant .action-note').last().textContent(), 'Cần nhân viên hỗ trợ');
    checks.push('durable_action_after_reload');
    const output = path.resolve('test-results');fs.mkdirSync(output, { recursive: true });
    await page.screenshot({ path: path.join(output, 'understanding-desktop.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: path.join(output, 'understanding-mobile.png'), fullPage: true });
    checks.push('mobile_layout_without_horizontal_overflow');
    assert.deepEqual(errors, []);
    const report = { stage: 'M3.1', status: 'passed', checks, browser_errors: errors, real_generation_calls: 2,
      scope: 'Live browser smoke; direct handoff and clarification do not call Gemini' };
    fs.writeFileSync(path.resolve('../reports/understanding_e2e_m3.1.json'), JSON.stringify(report, null, 2) + '\n');
    process.stdout.write(JSON.stringify({ status: 'passed', checks: checks.length }) + '\n');
  } finally { await browser.close(); }
}
main().catch(error => { process.stderr.write(error.stack + '\n'); process.exitCode = 1; });
