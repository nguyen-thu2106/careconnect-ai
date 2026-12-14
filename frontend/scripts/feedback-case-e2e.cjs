// Real M5.3 browser acceptance. Explicit complaint+human path creates a case without depending on Gemini quota.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
async function main() {
 const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'chrome' } : {}) });
 const context = await browser.newContext({ viewport: { width: 1365, height: 950 } });
 const page = await context.newPage(), checks = [], errors = [], results = [];
 const folder = path.resolve('../reports/feedback_decision_m5.3');
 page.on('pageerror', e => errors.push(e.message));
 async function send(target, text, count) {
  await target.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill(text);
  const pending = target.waitForResponse(r => r.url().endsWith('/api/v1/chat') && r.request().method() === 'POST', { timeout: 160000 });
  await target.getByRole('button', { name: 'Gửi', exact: true }).click();
  const response = await pending; assert.equal(response.status(), 200);
  await target.waitForFunction(n => document.querySelectorAll('.message').length === n, count, { timeout: 160000 });
  const r = await response.json();assert.equal(r.engine, 'feedback_decision_v1');results.push(r);return r;
 }
 try {
  await page.goto('http://127.0.0.1:5173');await page.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
  await page.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
  const first = await send(page, 'Tôi chờ quá lâu. Tôi muốn gặp nhân viên ngay', 2);
  assert.equal(first.action, 'HUMAN_HANDOFF');assert.equal(first.feedback_case.saved, true);assert.equal(first.feedback_case.completeness.ready, false);
  assert.equal(first.diagnostics.feedback_case.summary_http_calls, 0);checks.push('human_priority_saves_partial_case_without_model_wait');
  await page.getByRole('button', { name: 'Xem hồ sơ phản hồi', exact: true }).click();
  await page.getByLabel('Hồ sơ phản hồi', { exact: true }).waitFor();
  assert.match(await page.getByLabel('Hồ sơ phản hồi', { exact: true }).textContent(), /chưa rõ|Chưa có/);
  checks.push('customer_can_open_own_structured_case');
  await page.reload();await page.waitForFunction(() => document.querySelectorAll('.message').length === 2);
  await page.getByRole('button', { name: 'Xem hồ sơ phản hồi', exact: true }).click();await page.getByLabel('Hồ sơ phản hồi', { exact: true }).waitFor();
  checks.push('case_link_survives_reload');
  await page.screenshot({ path: path.join(folder, 'desktop.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.screenshot({ path: path.join(folder, 'mobile.png'), fullPage: true });checks.push('mobile_report_without_horizontal_overflow');
  const other = await context.newPage();await other.goto('http://127.0.0.1:5173');
  await other.getByRole('button', { name: 'Tạo phiên', exact: true }).click();await other.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
  assert.equal(await other.getByRole('button', { name: 'Xem hồ sơ phản hồi', exact: true }).count(), 0);checks.push('separate_session_has_no_inherited_case');
  const greeting = await send(other, 'Xin chào', 2);assert.equal(greeting.feedback_case, null);await other.close();checks.push('greeting_does_not_create_feedback_case');
  assert.deepEqual(errors, []);
  fs.writeFileSync(path.join(folder, 'browser.json'), JSON.stringify({ stage: 'M5.3', status: 'passed', checks, browser_errors: errors, results }, null, 2) + '\n');
  process.stdout.write(JSON.stringify({ status: 'passed', checks: checks.length }) + '\n');
 } finally { await browser.close(); }
}
main().catch(e => { process.stderr.write(e.stack + '\n');process.exitCode = 1; });
