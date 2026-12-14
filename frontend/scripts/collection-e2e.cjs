const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
async function main() {
 const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'chrome' } : {}) });
 const context = await browser.newContext({ viewport: { width: 1365, height: 950 } });
 const page = await context.newPage(), results = [], checks = [], errors = [];
 const folder = path.resolve('../reports/collection_m5.2');
 page.on('pageerror', e => errors.push(e.message));
 async function send(target, text, count) {
  await target.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill(text);
  const pending = target.waitForResponse(r => r.url().endsWith('/api/v1/chat') && r.request().method() === 'POST', { timeout: 160000 });
  await target.getByRole('button', { name: 'Gửi', exact: true }).click();
  const response = await pending; assert.equal(response.status(), 200);
  await target.waitForFunction(n => document.querySelectorAll('.message').length === n, count, { timeout: 160000 });
  const r = await response.json();results.push(r);assert.equal(r.engine, 'information_collection_v1');return r;
 }
 try {
  await page.goto('http://127.0.0.1:5173');
  await page.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
  await page.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
  const first = await send(page, 'Hôm qua tôi đã đặt lịch trước và phải chờ 90 phút', 2);
  assert(first.collection.collection_turns <= 4);
  checks.push(first.collection.extraction_status === 'valid' ? 'feedback_missing_branch_question' : 'extraction_failure_safe_notice');
  await page.reload();await page.waitForFunction(() => document.querySelectorAll('.message').length === 2);
  assert(await page.locator('.message.assistant').last().textContent());checks.push('reload_preserves_conversation');
  let count = 2;
  if (first.collection.pending_slot === 'branch') {
   const reply = await send(page, 'Trung Tâm', count += 2);
   assert.equal(reply.feedback.categories[0], 'waiting_time');
   if (reply.collection.extraction_status === 'valid') assert.equal(reply.collection.status, 'READY_FOR_REVIEW');
   checks.push('short_reply_after_reload_uses_pending_slot');
  }
  const human = await send(page, 'Tôi muốn gặp nhân viên ngay', count += 2);
  assert.equal(human.action, 'HUMAN_HANDOFF');assert.equal(human.collection.status, 'NEEDS_HUMAN');
  assert.equal(human.diagnostics.collection.extraction_http_calls, 0);assert.equal(human.diagnostics.collection.question_http_calls, 0);
  checks.push('human_stops_collection_without_more_questions');
  const other = await context.newPage();await other.goto('http://127.0.0.1:5173');
  await other.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
  await other.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
  const greeting = await send(other, 'Xin chào', 2);assert.equal(greeting.collection.status, 'IDLE');
  assert.equal(greeting.collection.draft_id, null);await other.close();checks.push('other_session_does_not_inherit_draft');
  await page.screenshot({ path: path.join(folder, 'desktop.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.screenshot({ path: path.join(folder, 'mobile.png'), fullPage: true });
  checks.push('mobile_without_horizontal_overflow');assert.deepEqual(errors, []);
  fs.writeFileSync(path.join(folder, 'browser.json'), JSON.stringify({ stage: 'M5.2', status: 'passed', checks, browser_errors: errors, results }, null, 2) + '\n');
  process.stdout.write(JSON.stringify({ status: 'passed', checks: checks.length }) + '\n');
 } finally { await browser.close(); }
}
main().catch(e => { process.stderr.write(e.stack + '\n');process.exitCode = 1; });
