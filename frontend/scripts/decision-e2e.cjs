// M4.2 browser smoke: corrective evidence gates, SQL, session isolation, durable citations.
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
    const response = target.waitForResponse(x => x.url().endsWith('/api/v1/chat') && x.request().method() === 'POST', { timeout: 160000 });
    await target.getByRole('button', { name: 'Gửi', exact: true }).click();
    const reply = await response;
    assert.equal(reply.status(), 200);
    await target.waitForFunction(n => document.querySelectorAll('.message').length === n, count, { timeout: 160000 });
    return reply.json();
  }
  try {
    await page.goto(base);
    await page.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
    await page.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
    const first = await send(page, 'Giá khám tổng quát tại Trung Tâm?', 2);
    assert.equal(first.engine, 'decision_engine_v1');
    assert.equal(first.decision.action, 'ANSWER');
    assert.equal(first.decision.answer_threshold, 0.85);
    assert.equal(first.decision.threshold_status, 'provisional_not_validation_selected');
    assert.equal(first.confidence.status, 'assessed');
    assert.equal(first.confidence.components.grounding, 1);
    assert.equal(first.confidence.threshold_selected, false);
    assert(!('_confidence_record' in first));
    assert.equal(first.diagnostics.corrective.stop_reason, 'sufficient');
    assert.equal(first.diagnostics.corrective.semantic_http_calls, 0);
    assert.match(first.answer, /180[.,]000/);
    assert.deepEqual(first.diagnostics.executions[0].executed_channels, ['SQL']);
    checks.push('real_sql_price_without_dense_fallback');
    await page.reload();
    await page.waitForFunction(() => document.querySelectorAll('.message').length === 2);
    const second = await send(page, 'Còn ở Ven Sông?', 4);
    assert.match(second.answer, /190[.,]000/);
    assert.equal(second.understanding.slots.branch.value, 'BR002');
    checks.push('sql_followup_after_reload');
    const policy = await send(page, 'Quy định giờ làm việc của bộ phận hỗ trợ hành chính?', 6);
    assert(policy.sources.some(x => ['DOC-POL-012', 'DOC-FAQ-158'].includes(x.document_id)));
    assert(policy.diagnostics.executions.some(x => x.executed_channels.includes('BM25')));
    assert.equal(policy.diagnostics.corrective.stop_reason, 'sufficient');
    assert(policy.diagnostics.corrective.semantic_http_calls <= 2);
    const details = page.locator('.message.assistant').last().locator('.sources details').first();
    await details.locator('summary').click();
    assert((await details.locator('p').textContent()).length > 20);
    checks.push('hybrid_parent_evidence_expandable');
    const handoff = await send(page, 'Tôi cần nói chuyện với người hỗ trợ ngay.', 8);
    assert.equal(handoff.action, 'HUMAN_HANDOFF');
    assert.equal(handoff.decision.action, 'HUMAN_HANDOFF');
    assert.equal(handoff.confidence.status, 'not_applicable');
    await page.getByText('Cần nhân viên hỗ trợ', { exact: true }).waitFor();
    checks.push('handoff_no_false_transfer_confirmation');
    const other = await context.newPage();
    await other.goto(base);
    await other.getByRole('button', { name: 'Tạo phiên', exact: true }).click();
    await other.getByRole('heading', { name: 'Kết nối đã sẵn sàng' }).waitFor();
    const missing = await send(other, 'Giá bao nhiêu?', 2);
    assert.equal(missing.action, 'ASK_FOLLOW_UP');assert(missing.understanding.missing.includes('service'));
    assert.equal(missing.decision.action, 'ASK_CLARIFICATION');
    await other.close();checks.push('separate_tab_has_no_inherited_service');
    await page.reload();
    await page.waitForFunction(() => document.querySelectorAll('.message').length === 8);
    assert(await page.locator('.sources details').count() > 0);checks.push('durable_sources_and_action');
    fs.mkdirSync(path.resolve('test-results'), { recursive: true });
    await page.screenshot({ path: path.resolve('test-results/decision-desktop.png'), fullPage: true });
    await page.setViewportSize({ width: 390, height: 844 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: path.resolve('test-results/decision-mobile.png'), fullPage: true });
    checks.push('mobile_without_horizontal_overflow');assert.deepEqual(errors, []);
    const report = { stage: 'M4.2', status: 'passed', checks, browser_errors: errors,
      scope: 'Real browser/Gemini smoke, not an independent full QA assessment' };
    fs.writeFileSync(path.resolve('../reports/decision_e2e_m4.2.json'), JSON.stringify(report, null, 2) + '\n');
    process.stdout.write(JSON.stringify({ status: 'passed', checks: checks.length }) + '\n');
  } finally { await browser.close(); }
}
main().catch(error => { process.stderr.write(error.stack + '\n'); process.exitCode = 1; });
