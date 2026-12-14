// M5.1 real browser: feedback receipt, mixed verified QA, reload, isolation and mobile.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
async function main() {
  const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'chrome' } : {}) });
  const context = await browser.newContext({ viewport: { width: 1365, height: 950 } });
  const page = await context.newPage(), checks = [], errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const folder = path.resolve('../reports/feedback_m5.1');
  const results = [];
  async function send(target, text, count) {
    await target.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill(text);
    const pending = target.waitForResponse(r => r.url().endsWith('/api/v1/chat') && r.request().method() === 'POST', { timeout: 160000 });
    await target.getByRole('button', { name: 'Gửi', exact: true }).click();
    const response = await pending; assert.equal(response.status(), 200);
    await target.waitForFunction(n => document.querySelectorAll('.message').length === n, count, { timeout: 160000 });
    const result = await response.json(); results.push(result); return result;
  }
  try {
    await page.goto(process.env.SCM_BASE_URL || 'http://127.0.0.1:5173');
    await page.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
    await page.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
    const receipt = await send(page, 'Tôi chờ quá lâu. Nhân viên quát tôi', 2);
    assert.equal(receipt.engine, 'feedback_router_v1');
    assert.deepEqual(receipt.feedback.categories, ['waiting_time', 'staff_attitude']);
    assert.equal(receipt.confidence.status, 'not_applicable');assert.equal(receipt.sources.length, 0);
    assert.match(await page.locator('.message.assistant').last().textContent(), /Tôi đã nhận/);
    checks.push('multiple_categories_one_receipt_without_false_resolution');
    const mixed = await send(page, 'Website bị lỗi. Giá khám tổng quát tại Trung Tâm bao nhiêu?', 4);
    assert.equal(mixed.feedback.route, 'MIXED');assert.match(mixed.answer, /Tôi đã nhận/);
    if (mixed.action === 'ANSWER') { assert.match(mixed.answer, /180[.,]000/);assert.equal(mixed.confidence.components.grounding, 1); }
    else assert(['HUMAN_HANDOFF', 'ASK_FOLLOW_UP'].includes(mixed.action));
    checks.push('mixed_receipt_and_qa_obey_existing_verification_gate');
    await page.reload();await page.waitForFunction(() => document.querySelectorAll('.message').length === 4);
    assert.match(await page.locator('.message.assistant').last().textContent(), /Tôi đã nhận/);
    checks.push('durable_receipt_and_qa_after_reload');
    const human = await send(page, 'Tôi muốn gặp nhân viên ngay', 6);
    assert.equal(human.action, 'HUMAN_HANDOFF');assert.equal(human.feedback.status, 'bypassed');
    await page.getByText('Cần nhân viên hỗ trợ', { exact: true }).waitFor();
    checks.push('human_priority_without_claiming_staff_takeover');
    const other = await context.newPage();await other.goto('http://127.0.0.1:5173');
    await other.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
    await other.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
    const uncertain = await send(other, 'Tôi chưa hài lòng', 2);
    assert.equal(uncertain.action, 'ASK_FOLLOW_UP');assert.deepEqual(uncertain.feedback.categories, []);
    assert.equal(await other.locator('.message').count(), 2);await other.close();
    checks.push('uncertain_not_other_and_separate_session');
    await page.screenshot({ path: path.join(folder, 'desktop.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: path.join(folder, 'mobile.png'), fullPage: true });
    checks.push('mobile_without_horizontal_overflow');assert.deepEqual(errors, []);
    fs.writeFileSync(path.join(folder, 'browser.json'), JSON.stringify({ stage: 'M5.1', status: 'passed', checks, browser_errors: errors, results }, null, 2) + '\n');
    process.stdout.write(JSON.stringify({ status: 'passed', checks: checks.length }) + '\n');
  } finally { await browser.close(); }
}
main().catch(error => { process.stderr.write(error.stack + '\n'); process.exitCode = 1; });
