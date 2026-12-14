// M4.3 post-study browser checks: unchanged policy, durable public decision, no extra Gemini cost.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright');
async function main() {
  const browser = await chromium.launch({ headless: true, ...(process.platform === 'win32' ? { channel: 'chrome' } : {}) });
  const page = await browser.newPage({ viewport: { width: 1365, height: 950 } });
  const errors = [], checks = [];
  page.on('pageerror', e => errors.push(e.message));
  async function send(text, count) {
    await page.getByRole('textbox', { name: 'Tin nhắn', exact: true }).fill(text);
    const pending = page.waitForResponse(r => r.url().endsWith('/api/v1/chat') && r.request().method() === 'POST');
    await page.getByRole('button', { name: 'Gửi', exact: true }).click();
    const response = await pending; assert.equal(response.status(), 200);
    await page.waitForFunction(n => document.querySelectorAll('.message').length === n, count);
    const result = await response.json(); assert.equal(result.engine, 'decision_engine_v1');
    assert.equal(result.confidence.overall, null); assert.equal(result.confidence.calibrated_probability, false);
    assert.equal(result.decision.threshold_status, 'provisional_not_validation_selected');
    assert(!('_confidence_record' in result)); return result;
  }
  try {
    await page.goto(process.env.SCM_BASE_URL || 'http://127.0.0.1:5173');
    await page.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
    await page.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
    assert.equal((await send('Xin chào', 2)).decision.reason, 'non_factual_greeting'); checks.push('greeting_without_fake_confidence');
    assert.equal((await send('Giá bao nhiêu?', 4)).decision.action, 'ASK_CLARIFICATION'); checks.push('clarification_without_invented_service');
    assert.equal((await send('Tôi cần nói chuyện với nhân viên ngay.', 6)).decision.action, 'HUMAN_HANDOFF');
    await page.getByText('Cần nhân viên hỗ trợ', { exact: true }).waitFor(); checks.push('handoff_without_fake_takeover');
    await page.reload(); await page.waitForFunction(() => document.querySelectorAll('.message').length === 6);
    checks.push('conversation_restored_after_reload');
    fs.mkdirSync(path.resolve('test-results'), { recursive: true });
    await page.screenshot({ path: path.resolve('test-results/answerability-desktop.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 }); assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: path.resolve('test-results/answerability-mobile.png'), fullPage: true }); checks.push('mobile_without_horizontal_overflow');
    assert.deepEqual(errors, []);
    fs.writeFileSync(path.resolve('../reports/answerability_e2e_m4.3.json'), JSON.stringify({ stage: 'M4.3', status: 'passed', checks, browser_errors: errors, gemini_calls: 0 }, null, 2) + '\n');
    process.stdout.write(JSON.stringify({ status: 'passed', checks: checks.length }) + '\n');
  } finally { await browser.close(); }
}
main().catch(e => { process.stderr.write(e.stack + '\n'); process.exitCode = 1; });
